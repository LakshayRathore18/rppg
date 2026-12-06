import unittest
from dataclasses import replace
from math import fsum
from pathlib import Path

import numpy as np

from src.pulsatility import Config, Window, features, plan_windows
from src.region_selection import SelectionConfig, frequency_groups, overlap, rank, score, select
from stage7 import calculate_inventory, prevent_reference_access, run_selection, score_populations


CONFIG = SelectionConfig()


def observation(pid, frequency=1.25, **overrides):
    return dict(persistent_id=pid, candidate_frequency_hz=frequency, spectral_status="valid",
                peak_concentration=.65, periodicity_correlation=.7,
                first_half_frequency_hz=frequency, second_half_frequency_hz=frequency,
                first_half_status="valid", second_half_status="valid", area_step_gt25_fraction=.02,
                area_step_count=599, confidence_mean=.9, confidence_count=599, harmonic_ambiguous=False,
                window_index=0, method="pos", paired_eligible=False) | overrides


def quality(pid, frequency=1.25, **overrides):
    return score(observation(pid, frequency, **overrides), CONFIG)


class RegionSelectionTests(unittest.TestCase):
    def test_strong_synthetic_candidates_against_noise(self):
        fps = 30
        time = np.arange(600) / fps
        random = np.random.default_rng(23)
        pulse = np.sin(2 * np.pi * 1.25 * time)
        signals = [pulse + .15 * random.normal(size=len(time)) for _ in range(3)]
        signals.append(random.normal(size=len(time)))
        rows = [score(observation(pid) | features(signal, 300, Config(fps))[0], CONFIG)
                for pid, signal in enumerate(signals)]
        groups, decision = select(rows, CONFIG)
        self.assertFalse(rows[-1]["gate_pass"])
        self.assertEqual(set(decision["selected_ids"]), {0, 1, 2})
        self.assertEqual(groups[0]["size"], 3)
        self.assertEqual((groups, decision), select(list(reversed(rows)), CONFIG))

    def test_inconsistent_halves_and_weak_periodicity(self):
        drift = quality(1, second_half_frequency_hz=1.9)
        weak = quality(2, peak_concentration=.95, periodicity_correlation=.04)
        self.assertIn("half_difference_above_maximum", drift["rejection_reasons"])
        self.assertIn("periodicity_below_minimum", weak["rejection_reasons"])
        self.assertEqual(rank([drift, weak], "peak_concentration"), {2: 1, 1: 2})
        self.assertTrue(quality(3, second_half_frequency_hz=1.50, peak_concentration=.15,
                                periodicity_correlation=.10)["gate_pass"])

    def test_geometry_and_harmonic_penalty(self):
        clean = quality(1)
        jumps = quality(2, area_step_gt25_fraction=.72)
        harmonic = quality(3, harmonic_ambiguous=True)
        self.assertAlmostEqual(clean["base_q"] - jumps["base_q"], .07)
        self.assertTrue(jumps["gate_pass"])
        self.assertAlmostEqual(harmonic["quality_q"], clean["quality_q"] * .8)
        self.assertEqual(harmonic["candidate_frequency_hz"], clean["candidate_frequency_hz"])
        self.assertTrue(harmonic["harmonic_penalty_applied"])

    def test_unavailable_data_never_imputed(self):
        row = quality(1, area_step_count=0, confidence_count=0, harmonic_ambiguous=None,
                      second_half_status="unresolved_band_edge", periodicity_correlation=float("nan"))
        self.assertIsNone(row["quality_q"])
        self.assertEqual(set(row["rejection_reasons"].split("|")), {
            "area_step_unavailable", "tracking_confidence_unavailable", "harmonic_status_unavailable",
            "half_peaks_unavailable", "periodicity_unavailable"})
        self.assertFalse(row["gate_pass"])
        for frequency in (.7, 3.5):
            self.assertFalse(quality(2, frequency)["resolved_peak"])

    def test_group_memberships_ties_and_no_transitive_chain(self):
        rows = [quality(4, 1.27), quality(3, 1.18), quality(2, 1.09), quality(1, 1.0)]
        groups = frequency_groups(rows, CONFIG)
        self.assertEqual([g["member_ids"] for g in groups], [(1, 2, 3), (2, 3, 4), (1, 2), (3, 4)])
        identical = frequency_groups([quality(3, 1.1), quality(2, 1.0)], CONFIG)
        self.assertEqual([(g["center_hz"], g["member_ids"]) for g in identical], [(1., (2, 3))])
        _, decision = select(rows, CONFIG)
        self.assertEqual(decision["selected_ids"], [1, 2, 3])
        self.assertIsNone(decision["disjoint_dominance"])

    def test_ambiguous_disjoint_and_overlapping_groups(self):
        groups, decision = select([quality(1), quality(2), quality(3, 2), quality(4, 2)], CONFIG)
        self.assertEqual(decision["disjoint_dominance"], 1)
        self.assertIn("ambiguous_competing_groups", decision["reason"])
        self.assertEqual(groups[0]["center_hz"], 1.25)
        # Two distinct three-member groups share only ID 3.
        rows = [quality(i, hz) for i, hz in enumerate((1., 1.09, 1.18, 1.27, 1.36), 1)]
        groups, decision = select(rows, replace(CONFIG, ambiguity_jaccard_below=.5))
        self.assertTrue(any(g["ambiguity_alternative"] and g["jaccard_with_leader"] == .2
                            for g in groups))
        self.assertEqual(decision["selected_ids"], [])

    def test_singletons_empty_and_motion_limitation(self):
        self.assertEqual(select([], CONFIG)[1]["reason"], "no_candidates")
        self.assertEqual(select([quality(1)], CONFIG)[1]["reason"], "no_group_with_minimum_distinct_ids")
        t = np.arange(600) / 30
        shared_motion = np.sin(2 * np.pi * 1.6 * t)
        rows = [score(observation(pid, area_step_gt25_fraction=.8)
                      | features(shared_motion, 300, Config(30))[0], CONFIG) for pid in (1, 2, 3)]
        self.assertEqual(select(rows, CONFIG)[1]["selected_ids"], [1, 2, 3])
        self.assertEqual(overlap(set(), set()), (0, 0, None))

    def test_native_and_paired_recompute_peers_and_normalize_weights(self):
        source = dict(source="stage4", run="original_cpu_stage3", stream="full_region")
        w = Window(1, 10, 30, 300, 900)
        rows = [observation(1, 1.25), observation(2, 1.29, paired_eligible=True),
                observation(3, 1.28, paired_eligible=True), observation(2, 2., method="chrom", paired_eligible=True),
                observation(3, 2.03, method="chrom", paired_eligible=True)]
        features_by_id = {i: row | {"window_index": 1} for i, row in enumerate(rows)}
        parts = score_populations(features_by_id, [w], CONFIG, Config(30))
        self.assertEqual(parts[1, "pos", "native"][1]["resolved_peers"], 2)
        self.assertEqual(parts[1, "pos", "paired"][0]["resolved_peers"], 1)
        summaries, groups, selected, _ = run_selection(parts, [w], source, {1: (600, {(2, 3)})}, CONFIG, Config(30))
        self.assertEqual([row["selected_count"] for row in summaries], [3, 2, 2, 2])
        self.assertFalse(summaries[1]["cross_method_centers_within_tolerance"])
        for pop in ("paired", "native"):
            for method in ("pos", "chrom"):
                weights = [row["suggested_weight"] for row in selected
                           if row["population"] == pop and row["method"] == method]
                self.assertTrue(all(0 <= weight <= 1 for weight in weights))
                self.assertAlmostEqual(fsum(weights), 1.)
        self.assertTrue(any(group["touching_pairs_count"] == 1 for group in groups))

    def test_chrom_endpoint_and_clock_disagreement(self):
        fps = 10
        config = Config(fps)
        indices = np.arange(401)
        nominal = indices / fps
        decoder = nominal.copy()
        decoder[1] -= 1e-8
        primary, _, _ = plan_windows(indices, decoder, nominal, config)
        _, dropped, _ = plan_windows(indices, decoder, nominal, config, anchor_seconds=1/fps)
        self.assertEqual(dropped[0]["reason"], "clock_window_membership_disagreement")
        window = primary[0]
        clock = dict(enumerate(zip(decoder, nominal)))
        tracks = {42: [[i, clock[i], [], [True, i > 0], [], (i > 0, .8 if i else None)]
                       for i in range(window.count)]}
        inv, confidence = calculate_inventory(tracks, clock, [window], {})
        self.assertTrue(inv[0, "pos", 42]["eligible"])
        self.assertFalse(inv[0, "chrom", 42]["eligible"])
        self.assertFalse(inv[0, "pos", 42]["paired_eligible"])
        self.assertEqual(confidence[0, 42], (window.count - 1, .8))

    def test_reference_audit_guard(self):
        # Exercise the audit hook directly without opening any reference file.
        with self.assertRaises(PermissionError):
            prevent_reference_access("open", (Path("GROUND_TRUTH.TXT"), "r", 0))
        prevent_reference_access("open", ("candidate_signals.csv.gz", "r", 0))


if __name__ == "__main__":
    unittest.main()
