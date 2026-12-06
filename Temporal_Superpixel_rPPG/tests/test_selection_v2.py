"""Stage 13.2 structural fixtures and illustrative dependence stress cases."""

from math import fsum
import unittest

import numpy as np
from scipy.signal import periodogram

from src.heart_rate import validate_window
from src.pulsatility import Config, Window
from src.region_selection import SelectionConfig
from src.selection_v2 import (EvidenceConfig, candidate_evidence, common_mode,
                              connected_components, half_support, variants)
from src.signal_fusion import FusionConfig, fuse


SETTINGS = EvidenceConfig()
GROUPS = SelectionConfig()


def tone(t, hz):
    return np.sin(2 * np.pi * hz * t)


def evidence_row(n=600, **changes):
    return dict(expected_samples=n, spectral_status="valid", candidate_frequency_hz=1.5, band_power=.5,
                peak_concentration=.5, periodicity_correlation=.8, area_step_count=n-1,
                area_step_gt25_fraction=.1, confidence_count=n-1, confidence_mean=.9,
                harmonic_ambiguous=False, gate_pass=False) | changes


def group_row(pid, frequency, q=.5):
    return dict(persistent_id=pid, candidate_frequency_hz=frequency, quality_q=q, q_eligible=True)


def synthetic_groups(case):
    rng = np.random.default_rng(132)
    shared = tone(np.arange(600) / 30, 1.1)
    shifted = np.cos(2 * np.pi * 1.1 * np.arange(600) / 30)
    diverse = {pid: rng.normal(size=600) for pid in (1, 2, 3, 4)}
    if case == "independent":
        rows = [group_row(pid, 1.5) for pid in diverse]
        traces = diverse
    elif case == "correlated_pulse":
        rows = [group_row(pid, 1.5) for pid in diverse]
        traces = dict.fromkeys(diverse, shared)
    else:
        rows = [group_row(pid, 1.5) for pid in diverse] + [group_row(pid, 1.1) for pid in range(10, 22)]
        traces = diverse | {pid: shared if case != "phase_shift" or pid % 2 == 0 else shifted
                            for pid in range(10, 22)}
    raw = {pid: common_mode(100 + np.tile(trace[:, None], (1, 3)), 1e-12) for pid, trace in traces.items()}
    return variants(rows, raw, GROUPS, SETTINGS)


class SelectionV2Tests(unittest.TestCase):
    def test_half_support_arithmetic_and_scope(self):
        for fps, n, offset in ((30., 300, 0.), (29.91989, 299, 1.), (24., 251, 3.)):
            with self.subTest(fps=fps, samples=n, clock_offset=offset):
                t = offset + np.arange(n) / fps
                trace = tone(t, 1.5) + 2 * tone(t, 2.6)
                spectral = Config(fps)
                for target in (.71, 1.5, 3.49):
                    got = half_support(trace, target, spectral, SETTINGS)
                    grid, power = periodogram(trace, fs=fps, window="hann", detrend="linear")
                    band = (grid >= .7) & (grid <= 3.5)
                    grid, watts = grid[band], power[band] * fps / n
                    radius = max(.10, fps / n)
                    def mass(center):
                        return sum(p for f, p in zip(grid, watts, strict=True)
                                   if abs(f - center) <= radius + 1e-12)
                    self.assertAlmostEqual(got["numerator"], mass(target), places=12)
                    self.assertAlmostEqual(got["denominator"], max(map(mass, grid)), places=12)
                    self.assertEqual(got["radius_hz"], radius)
                    self.assertTrue(0 <= got["support"] <= 1)

    def test_temporal_support_and_invalid_samples(self):
        t = np.arange(600) / 30
        stable = tone(t, 1.5)
        mixed = stable + 2 * tone(t, 2.6)
        inconsistent = np.r_[stable[:300], tone(t[300:], 2.6)]
        good = candidate_evidence(evidence_row(), stable, 300, Config(30), SETTINGS)
        weak = candidate_evidence(evidence_row(), mixed, 300, Config(30), SETTINGS)
        split = candidate_evidence(evidence_row(), inconsistent, 300, Config(30), SETTINGS)
        self.assertGreater(good["H"], .99)
        self.assertTrue(split["H"] < .001 < weak["H"] < good["H"])
        partial = candidate_evidence(evidence_row(), np.r_[stable[:300], np.zeros(300)], 300, Config(30), SETTINGS)
        self.assertEqual(partial["H"], 0)
        self.assertFalse(partial["available_second_half"])
        contaminated = stable.copy()
        contaminated[12] = np.nan
        for wave in (contaminated, stable[:-1]):
            self.assertFalse(candidate_evidence(evidence_row(), wave, 300, Config(30), SETTINGS)["q_eligible"])
        unresolved = evidence_row(spectral_status="unresolved_band_edge", candidate_frequency_hz=None)
        self.assertFalse(candidate_evidence(unresolved, stable, 300, Config(30), SETTINGS)["q_eligible"])

    def test_known_missing_and_clipped_components(self):
        row = evidence_row(peak_concentration=1.1, periodicity_correlation=-.8, area_step_count=0,
                           confidence_count=0, harmonic_ambiguous=None)
        result = candidate_evidence(row, tone(np.arange(600) / 30, 1.5), 300, Config(30), SETTINGS)
        self.assertEqual([result[k] for k in "SPGT"], [1., 0, 0, 0])
        self.assertTrue(result["available_p"])
        self.assertFalse(any(result[k] for k in ("available_g", "available_t", "harmonic_known")))
        self.assertAlmostEqual(result["quality_q"], (.30 + .25 * result["H"]) * .8)
        self.assertTrue(result["recovered_from_v1"])
        self.assertEqual(half_support(np.zeros(12), 1.5, Config(30), SETTINGS)["support"], 0)

    def test_duplicate_memberships_ties_chain_and_order(self):
        rows = [group_row(5, 1.5), group_row(4, 1.55), group_row(3, 2.4), group_row(2, 2.45)]
        traces = {pid: (x, "") for pid, x in enumerate(np.eye(8)[2:6], 2)}
        forward = variants(rows, traces, GROUPS, SETTINGS)
        self.assertEqual(forward, variants(rows[::-1], traces, GROUPS, SETTINGS))
        for groups, decision, weights in forward[0].values():
            self.assertEqual(len(groups), 2)
            self.assertIn("ambiguous_competing_groups", decision["reason"])
            self.assertEqual(weights, {})
        self.assertEqual(connected_components([1, 2, 3, 4], [(1, 2), (2, 3)]), [[1, 2, 3], [4]])

    def test_unsupported_competitor_and_singleton(self):
        bad, reason = common_mode(np.ones((20, 3)), 1e-12)
        self.assertIsNone(bad)
        rows = [group_row(1, 1.5), group_row(2, 1.5), group_row(3, 2.2, .45), group_row(4, 2.2, .45)]
        traces = {1: (np.eye(8)[1], ""), 2: (np.eye(8)[2], ""),
                  3: (bad, reason), 4: (np.eye(8)[4], "")}
        b = variants(rows, traces, GROUPS, SETTINGS)[0]["V2-B"][1]
        self.assertIn("unresolved_unsupported_competitor", b["reason"])
        results, _, _ = variants(rows[:1], traces, GROUPS, SETTINGS)
        self.assertTrue(all(not record[1]["selected_ids"] for record in results.values()))

    def test_cluster_cap_and_sign(self):
        t = np.arange(600) / 30
        first, second = tone(t, 2.), tone(t, 3.)
        rows = [group_row(1, 1.5, .6), group_row(2, 1.5, .3), group_row(3, 1.5, .4)]
        variants_out, pairs, clusters = variants(rows, {1: (first, ""), 2: (-first, ""), 3: (second, "")},
                                                GROUPS, SETTINGS)
        _, decision, weights = variants_out["V2-B"]
        self.assertEqual(decision["selected_ids"], [1, 3, 2])
        self.assertEqual([x["size"] for x in clusters], [2, 1])
        self.assertEqual([p["sign"] for p in pairs if p["edge"]], [-1])
        self.assertAlmostEqual(fsum(w for _, w in weights.values()), 1)
        self.assertAlmostEqual(weights[1][1] + weights[2][1], .6)
        self.assertAlmostEqual(weights[1][1] / weights[2][1], 2)

    def test_stress_examples_and_log_outcomes(self):
        results = {}
        for case in ("independent", "duplicated_nuisance", "correlated_pulse", "phase_shift"):
            out, _, _ = synthetic_groups(case)
            results[case] = [d["selected_group_center_hz"] for _, d, _ in out.values()]
            print(f"Synthetic {case}: " + ", ".join(
                f"{variant}={decision['selected_group_center_hz'] or decision['reason']} "
                f"(best scores {[round(g['sum_q'], 3) for g in groups[:2]]})"
                for variant, (groups, decision, _) in out.items()), flush=True)
        self.assertEqual(results, {"independent": [1.5, 1.5], "duplicated_nuisance": [1.1, 1.5],
                                   "correlated_pulse": [1.5, None], "phase_shift": [1.1, 1.5]})
        _, pairs, _ = synthetic_groups("phase_shift")
        self.assertTrue(any(p["left_id"] >= 10 and p["right_id"] >= 10 and not p["edge"] for p in pairs))

    def test_fusion_and_invalid_clock(self):
        t = np.arange(20) / 10
        source = [dict(persistent_id=1, quality_q=.5, suggested_weight=.5, values=tone(t, 1.5), input_reason=""),
                  dict(persistent_id=2, quality_q=.5, suggested_weight=.5, values=None, input_reason="missing")]
        stats, *_, waveforms, _ = fuse(source, 20, FusionConfig())
        self.assertEqual(stats["fusion_status"], "rejected")
        self.assertNotIn("primary", waveforms)
        clock = {i: (x, x) for i, x in enumerate(t)}
        rows = [dict(frame_index=i, decoder_timestamp_seconds=x, nominal_timestamp_seconds=x,
                     valid=False, status="rejected", reason="missing", primary_value=None)
                for i, x in enumerate(t)]
        self.assertIsNone(validate_window(Window(0, 0., 2., 0, 20), rows, clock, "rejected", "missing"))
        rows[-1]["decoder_timestamp_seconds"] += .01
        with self.assertRaises(ValueError):
            validate_window(Window(0, 0., 2., 0, 20), rows, clock, "rejected", "missing")

    def test_valid_fusion_reaches_the_frozen_estimator(self):
        from stage13_2 import compress_fusion

        t = np.arange(600) / 30
        clock = {i: (x, x) for i, x in enumerate(t)}
        picks = {1: (.6, .5, 1), 2: (.6, .5, 2)}
        waves = {i: tone(t, 1.5) for i in picks}
        hr, samples, _, masses, _ = compress_fusion(
            {}, Window(0, 0., 20., 0, len(t)), picks, waves,
            dict(availability="available", reason="", selected_group_center_hz=1.5),
            clock, Config(30), FusionConfig(), {"estimator_tie_rtol": 1e-12})
        self.assertEqual(hr["estimate_status"], "valid_estimate")
        self.assertEqual(hr["candidate_bpm"], 90)
        self.assertEqual(sum(s["valid"] for s in samples), len(t))
        self.assertEqual(sum(m["final_mass"] for m in masses), 1)
