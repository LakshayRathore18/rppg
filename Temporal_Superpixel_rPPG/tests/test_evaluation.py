from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from src.evaluation import POLICIES, collapse_duplicates, compare, errors, evaluate_rows, reference_windows, summarize, time_weighted
from src.ground_truth_loader import load_ground_truth
from src.pulsatility import Config, Window
from stage10 import metric_rows, validate_handoff


class EvaluationTests(unittest.TestCase):
    def test_constant_and_linear_heart_rate_at_irregular_timestamps(self):
        times = np.array([0., .08, .22, .47, .6, .72, .89, 1.])
        for intercept, slope in ((90., 0.), (80., 10.)):
            result = time_weighted(times, intercept + slope * times, .05, .91, .26)
            self.assertEqual(result["reference_status"], "available")
            self.assertAlmostEqual(result["reference_bpm"], intercept + slope * (.05 + .91) / 2)
            self.assertAlmostEqual(result["bracket_start_after_seconds"], .03)
            self.assertAlmostEqual(result["bracket_end_before_seconds"], .02)

    def test_duplicate_policy_and_exact_half_open_boundary(self):
        raw_t = np.array([0., .25, .5, .5, .75, 1.])
        raw_hr = np.array([90., 94., 95., 105., 104., 108.])
        raw_copy = raw_hr.copy()
        times, averaged, duplicates = collapse_duplicates(raw_t, raw_hr)
        np.testing.assert_array_equal(times, [0., .25, .5, .75, 1.])
        np.testing.assert_array_equal(averaged, [90., 94., 100., 104., 108.])
        np.testing.assert_array_equal(raw_hr, raw_copy)
        self.assertEqual(duplicates[0]["raw_sample_indices"], [2, 3])
        self.assertEqual(duplicates[0]["raw_hr_bpm"], [95., 105.])
        w = Window(0, .25, .75, 1, 4)
        references, _ = reference_windows([w], {"timestamps": raw_t, "heart_rate": raw_hr}, .25, 6)
        first = references[0, POLICIES[0]]
        self.assertEqual(first["raw_timestamp_sample_count"], 3)
        self.assertEqual(first["unique_timestamp_sample_count"], 2)
        self.assertEqual(first["boundary_end_bpm"], 104.)
        self.assertEqual(first["bracket_end_before_seconds"], 0.)
        self.assertAlmostEqual(first["reference_bpm"], 99.5)
        self.assertAlmostEqual(references[0, POLICIES[1]]["reference_bpm"], (94 + 95 + 105) / 3)
        self.assertAlmostEqual(references[0, POLICIES[2]]["reference_bpm"], (94 + 95 + 105) / 3)

    def test_missing_coverage_long_gaps_and_nonfinite(self):
        t = np.array([0., .1, .2, .6, .7, 1.])
        ref = np.array([91., 92., 93., 94., 95., 96.])
        for start, end, reason in ((-.1, .2, "outside_reference_support"), (.8, 1.02, "outside_reference_support"),
                                   (.15, .61, "reference_gap_exceeds_limit"),
                                   (.3, .4, "reference_gap_exceeds_limit")):
            outcome = time_weighted(t, ref, start, end, .25)
            self.assertEqual(outcome["reference_reason"], reason)
            self.assertIsNone(outcome["reference_bpm"])
        ref[1] = np.nan
        self.assertEqual(time_weighted(t, ref, .05, .19, .25)["reference_reason"], "nonfinite_hr_in_window_support")
        self.assertTrue(np.isnan(collapse_duplicates([0., .1, .1, .2], [80., np.nan, 78., 84.])[1][1]))
        by_policy, _ = reference_windows([Window(0, 0., .7, 0, 5)],
                                         {"timestamps": t, "heart_rate": ref}, .25, 7)
        self.assertIsNone(by_policy[0, POLICIES[0]]["reference_bpm"])
        self.assertIsNotNone(by_policy[0, POLICIES[1]]["reference_bpm"])
        self.assertIsNone(by_policy[0, POLICIES[2]]["reference_bpm"])

    def test_signed_errors_metrics_and_insufficient_denominators(self):
        rows = []
        for pred in (96., 103., None):
            rows.append(dict(predicted_bpm=pred, reference_status="available",
                             estimate_status="valid_estimate" if pred is not None else "selection_rejected",
                             evaluable=pred is not None) | errors(pred, 100.))
        result = summarize(rows)
        self.assertEqual(result["planned_windows"], 3)
        self.assertEqual(result["evaluable_windows"], 2)
        self.assertAlmostEqual(result["mae_bpm"], 3.5)
        self.assertAlmostEqual(result["rmse_bpm"], np.sqrt(12.5))
        self.assertAlmostEqual(result["signed_bias_bpm"], -.5)
        self.assertEqual(summarize(rows[:1])["mae_bpm"], summarize(rows[:1])["rmse_bpm"])
        self.assertIsNone(summarize(rows[2:])["mae_bpm"])
        self.assertIsNone(rows[-1]["signed_error_bpm"])
        self.assertEqual(result["inference_status"], "insufficient_data_single_recording")
        self.assertNotIn("pearson_r", result)

    def test_loader_schema_and_clock_failures(self):
        fixtures = ("1 2\n80 82\n", "1 2\n80\n0 .13\n", "1 2\n80 82\n.1 0\n",
                    "1 2\n80 invalid\n0 .13\n")
        with TemporaryDirectory() as folder:
            path = Path(folder) / "synthetic_reference.txt"
            for fixture in fixtures:
                path.write_text(fixture, encoding="utf-8")
                with self.assertRaises(ValueError):
                    load_ground_truth(path)
        with self.assertRaises(ValueError):
            collapse_duplicates([0., -.01, .1], [80., 83., 85.])

    def test_frozen_handoff_mismatch(self):
        w = Window(0, 0., 20., 0, 600)
        config = Config(30)
        decision = dict(window_index=0, method="pos", population="native", first_decoder_seconds=0.,
                        valid_samples=600, fusion_status="valid", fusion_reason=None)
        row = decision | dict(waveform_sha256="mock", center_seconds=10., frequency_resolution_hz=.05, bpm_resolution=3.,
                              estimate_status="valid_estimate", estimate_reason=None, peak_hz=1.25, candidate_bpm=75.)
        identity = (0, "pos", "native")
        self.assertIn(identity, validate_handoff([row], {identity: decision}, [w], config, "mock"))
        for strip in ({"first_decoder_seconds": .02}, {"candidate_bpm": 76.}, {"population": "paired"},
                      {"waveform_sha256": "other"}, {"peak_hz": 1.247, "candidate_bpm": 74.82}):
            with self.assertRaises(ValueError):
                validate_handoff([row | strip], {identity: decision}, [w], config, "mock")

    def test_synthetic_smoke(self):
        windows = [Window(0, 0., 1., 0, 10), Window(1, .5, 1.5, 5, 15), Window(2, 1., 2., 10, 20)]
        times = np.linspace(0, 2, 21)
        references, _ = reference_windows(windows, {"timestamps": times, "heart_rate": 100 + 2*times}, .25, 21)
        predictions = []
        for w in windows:
            for method in ("pos", "chrom"):
                for pop in ("native", "paired"):
                    bpm = (100. if method == "pos" else 110.) if w.index == 2 else (
                        99. if w.index == 0 and (method, pop) == ("pos", "native") else None)
                    predictions.append(dict(
                        source="stage4", run="synthetic", stream="full_region", window_index=w.index,
                        start_seconds=w.start, end_seconds=w.end, method=method, population=pop,
                        expected_samples=w.count, valid_samples=w.count if bpm is not None else 0, candidate_bpm=bpm,
                        estimate_status="valid_estimate" if bpm is not None else "selection_rejected",
                        estimate_reason=None if bpm is not None else "synthetic_abstention", confidence_flag=None,
                        first_frame=w.first_frame, last_frame=w.stop_frame - 1, first_decoder_seconds=w.start,
                        last_decoder_seconds=w.end - .1, first_nominal_seconds=w.start, last_nominal_seconds=w.end - .1,
                        waveform_sha256="synthetic",
                    ))
        rows, sensitivity = evaluate_rows(predictions, references)
        paired, matched = compare(rows, windows[1:])
        metrics = metric_rows(rows, windows[1:], matched)
        self.assertEqual(len(rows), 12)
        self.assertEqual(len(sensitivity), 24)
        self.assertFalse(paired[0]["matched_evaluable"])
        self.assertIsNone(paired[0]["pos_minus_chrom_absolute_error_bpm"])
        self.assertAlmostEqual(paired[1]["pos_signed_error_bpm"], -3.)
        self.assertAlmostEqual(paired[1]["chrom_signed_error_bpm"], 7.)
        self.assertAlmostEqual(paired[1]["pos_minus_chrom_absolute_error_bpm"], -4.)
        self.assertEqual([r["evaluable_windows"] for r in metrics], [2, 1, 1, 1, 1, 1])
        self.assertEqual([len(matched[m]) for m in ("pos", "chrom")], [1, 1])
        one_missing = [r | dict(predicted_bpm=None, evaluable=False) if
                       (r["window_index"], r["method"], r["population"]) == (2, "chrom", "paired") else r for r in rows]
        self.assertFalse(compare(one_missing, windows[1:])[0][1]["matched_evaluable"])


if __name__ == "__main__":
    unittest.main()
