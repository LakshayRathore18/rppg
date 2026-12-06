import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from src.pulsatility import Config, Window
from src.signal_fusion import FusionConfig, check_weights, extract_candidate, fuse, normalize, reconstruct
from stage8 import export_tables, process_windows, validate_saved_outputs, verify_handoff


SETTINGS = FusionConfig()


def candidate(pid, weight, values, reason=""):
    return dict(persistent_id=pid, suggested_weight=weight, quality_q=weight, values=values, input_reason=reason)


def orthogonal_signals(n=600):
    """An orthogonal pair after the exact linear detrend used by fusion."""
    t = np.arange(n) / 30
    a = normalize(np.sin(2 * np.pi * 1.25 * t), SETTINGS.scale_floor)[0]
    b = normalize(np.cos(2 * np.pi * 1.05 * t), SETTINGS.scale_floor)[0]
    b -= np.mean(a * b) * a
    return a, b / np.std(b)


class SignalFusionTests(unittest.TestCase):
    def test_weighted_sum_after_sign_and_explicit_rejection(self):
        a, b = orthogonal_signals()
        linear = .7 * a + np.sqrt(1 - .7**2) * b
        weak = -.1 * a + np.sqrt(1 - .1**2) * b
        out, rows, _, signed, waves, matrix = fuse(
            [candidate(4, .5, 2 * a + 7 + .01 * np.arange(len(a))),
             candidate(3, .3, -linear), candidate(5, .2, weak)], len(a), SETTINGS)
        self.assertEqual(out["fusion_status"], "valid")
        self.assertEqual(out["retained_ids"], [4, 3])
        self.assertEqual(rows[3]["polarity_sign"], -1)
        self.assertEqual(rows[5]["fusion_stage_reason"], "below_anchor_correlation_gate")
        self.assertIsNone(rows[5]["final_weight"])
        self.assertAlmostEqual(rows[4]["trend_intercept_at_first_sample"], 7.)
        self.assertAlmostEqual(rows[4]["trend_slope_per_sample"], .01)
        self.assertAlmostEqual(rows[4]["detrended_population_std"], 2.)
        np.testing.assert_allclose(waves["primary"], .625 * signed[4] + .375 * signed[3])
        np.testing.assert_allclose(waves["uniform"], .5 * (signed[4] + signed[3]))
        np.testing.assert_allclose(waves["unaligned"], .5 * a - .3 * linear + .2 * weak, atol=1e-12)
        self.assertAlmostEqual(out["cancellation_ratio"], np.sqrt(.625**2 + .375**2 + 2*.625*.375*.7))
        self.assertAlmostEqual(out["effective_region_count"], 1 / (.625**2 + .375**2))
        self.assertAlmostEqual(out["weighted_prealignment_pairwise_correlation"], -.7)
        self.assertAlmostEqual(out["weighted_postalignment_pairwise_correlation"], .7)
        self.assertAlmostEqual(next(r for i, j, r in matrix if (i, j) == (4, 3)), -.7)

    def test_inclusive_gate_and_deterministic_weight_tie(self):
        a, b = orthogonal_signals()
        ratio = .2
        c = ratio * a + np.sqrt(1 - ratio**2) * b
        rows = [candidate(7, .5, c), candidate(2, .5, a)]
        for order in (rows, rows[::-1]):
            stats, regions, *_ = fuse(order, len(a), SETTINGS)
            self.assertEqual(stats["anchor_id"], 2)
            self.assertEqual(stats["fusion_status"], "valid")
            self.assertAlmostEqual(regions[7]["anchor_correlation"], .2)

    def test_degenerate_missing_nonfinite_and_no_anchor_fallback(self):
        a, _ = orthogonal_signals()
        rows = [candidate(1, .3, np.zeros(len(a))), candidate(2, .25, np.ones(len(a))),
                candidate(3, .2, np.full(len(a), np.nan)), candidate(4, .15, None, "missing_candidate_frames"),
                candidate(5, .1, a)]
        out, regions, _, _, variants, matrix = fuse(rows, len(a), SETTINGS)
        self.assertEqual(out["fusion_status"], "rejected")
        self.assertEqual(out["fusion_reason"], "insufficient_coherent_candidates")
        self.assertEqual(out["retained_ids"], [5])
        self.assertEqual(out["anchor_id"], 5)
        self.assertFalse(variants)
        self.assertIsNone(dict(((a, b), r) for a, b, r in matrix)[5, 1])
        self.assertEqual(regions[1]["fusion_stage_reason"], "degenerate_detrended_scale")
        self.assertEqual(regions[2]["fusion_stage_reason"], "degenerate_detrended_scale")
        self.assertEqual(regions[3]["fusion_stage_reason"], "nonfinite_candidate_samples")
        self.assertEqual(regions[4]["fusion_stage_reason"], "missing_candidate_frames")
        self.assertIsNone(regions[5]["final_weight"])

    def test_weight_validation_and_roundoff(self):
        for bad in ([.3, .5], [-.1, 1.1], [float("inf")], [float("nan")]):
            with self.assertRaises(ValueError):
                check_weights(bad, SETTINGS.weight_tolerance)
        check_weights([.3, .7 + 1e-13], SETTINGS.weight_tolerance)

    def test_inverted_and_shared_motion(self):
        a, _ = orthogonal_signals()
        for projected in (a, -a):
            out, _, _, _, variants, _ = fuse([candidate(1, .5, a), candidate(2, .5, projected)], len(a), SETTINGS)
            self.assertEqual(out["fusion_status"], "valid")
            self.assertAlmostEqual(out["cancellation_ratio"], 1)
            np.testing.assert_allclose(variants["primary"], a, atol=1e-12)
        self.assertAlmostEqual(out["unaligned_rms"], 0)

    def test_exact_candidate_frames_and_timestamps(self):
        clock = {0: (0., 0.), 1: (.1, .1)}
        first = [0, clock[0], [1., None], [True, False]]
        second = [1, clock[1], [2., 4.], [True, True]]
        self.assertEqual(extract_candidate([second, first], range(2), clock, 0), ([1., 2.], ""))
        self.assertEqual(extract_candidate([first], range(2), clock, 0)[1], "missing_candidate_frames")
        self.assertEqual(extract_candidate([first, second], range(2), clock, 1)[1], "invalid_candidate_samples")
        with self.assertRaises(ValueError):
            extract_candidate([first, [1, (.1, .1001), [2., 4.], [True, True]]], range(2), clock, 0)
        with self.assertRaises(ValueError):
            extract_candidate([first, first], range(2), clock, 0)

    def test_timeline_gap_touching_and_overlap(self):
        clock = {i: (i / 30, i / 30) for i in range(8)}
        a, b, c = Window(0, 0, 1, 0, 2), Window(1, 1, 2, 2, 4), Window(2, 2, 3, 3, 6)
        touching = reconstruct(clock, [(a, [1., 2.]), (b, [3., 4.])])
        self.assertEqual([r["segment_id"] for r in touching], [1, 1, 2, 2, None, None, None, None])
        overlap = reconstruct(clock, [(b, [3., 4.]), (c, [5., 6., 7.])])
        self.assertEqual(overlap[3]["status"], "overlapping_windows_unmerged")
        self.assertIsNone(overlap[3]["fused_value"])
        self.assertEqual(overlap[3]["contributing_windows"], [1, 2])
        self.assertNotEqual(overlap[2]["segment_id"], overlap[4]["segment_id"])

    def test_synthetic_smoke(self):
        source = dict(source="stage4", run="synthetic", stream="full_region")
        a, b = orthogonal_signals()
        clock = {i: (i / 30, i / 30) for i in range(603)}
        window = Window(0, 0., 20., 0, 600)
        decisions, prior, selections, tracks, inventory = [], [], [], {}, {}
        ids_by_stream = {("pos", "native"): [1, 2], ("pos", "paired"): [1, 3],
                         ("chrom", "native"): [], ("chrom", "paired"): []}
        for (method, pop), ids in ids_by_stream.items():
            common = source | dict(window_index=0, method=method, population=pop, start_seconds=0., end_seconds=20.)
            decisions.append(common | dict(
                eligible_count=len(ids), expected_samples=600, selected_count=len(ids), selected_ids=json.dumps(ids),
                status="selected" if ids else "no_reliable_selection", reason=None if ids else "synthetic_unavailable",
                availability="available" if ids else "unavailable", leader_group_id=1 if ids else None,
                selection_confidence_mean_q=.5 if ids else None, selected_group_center_hz=None))
            prior.append(common | dict(population_ids=len(ids), expected_video_samples=600))
            for order, pid in enumerate(ids, 1):
                selections.append(common | dict(persistent_id=pid, selection_order=order, suggested_weight=.5,
                                                quality_q=.5, selected_group_id=1))
                inventory[0, method, pid] = source | dict(eligible=True, paired_eligible=True,
                    expected_first_frame=0, expected_last_frame=599, expected_samples=600, candidate_valid_rows=600)
        for pid, values in ((1, a), (2, -a), (3, .45 * a + np.sqrt(1 - .45**2) * b)):
            tracks[pid] = [[i, clock[i], [value, np.nan], [True, False]] for i, value in enumerate(values)]
        kwargs = (prior, inventory, [window], source, SETTINGS)
        with self.assertRaises(ValueError):
            verify_handoff(decisions, selections[:-1] + [selections[-1] | {"population": "other"}], *kwargs)
        indexed, selected = verify_handoff(decisions, selections, *kwargs)
        tables = process_windows(source, [window], indexed, selected, tracks, clock, SETTINGS, Config(30))
        self.assertEqual([r["fusion_status"] for r in tables["summary"]],
                         ["valid", "valid", "algorithmically_unavailable", "algorithmically_unavailable"])
        self.assertNotEqual(tables["signals"][0]["primary_value"], tables["signals"][600]["primary_value"])
        self.assertIsNone(tables["signals"][1200]["primary_value"])
        with TemporaryDirectory() as directory:
            output = Path(directory)
            export_tables(output, tables)
            check = validate_saved_outputs(output, [window], clock, indexed, selected, SETTINGS)
        self.assertEqual(check["signals_rows"], 2400)
        self.assertEqual(check["timeline_rows"], 2412)


if __name__ == "__main__":
    unittest.main()
