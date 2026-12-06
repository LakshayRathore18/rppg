"""Stage 11 regressions using synthetic pixels, clocks and physiology-free signals."""
import gzip
from pathlib import Path
import tempfile
import unittest

import numpy as np

from src.candidate_signals import Extractor, Settings, runs
from src.evaluation import errors
from src.face_roi_baseline import extract_candidates, guard_reference, roi_observation, score_window
from src.heart_rate import estimate
from src.label_storage import sha256_file
from src.pulsatility import Config, Window, plan_windows
from src.signal_fusion import normalize
from src.stage11_comparison import match_windows, metric
from stage7 import write_json
from stage11 import BASELINE_FILES, validate_freeze


def synthetic_rows(count=640, fps=30):
    t = np.arange(count) / fps
    pulse = np.sin(2 * np.pi * 1.5 * t)
    return [dict(frame_index=i, decoder_timestamp_seconds=seconds, nominal_timestamp_seconds=seconds,
                 roi_status="valid", mean_r=140 + p, mean_g=115 + 2 * p, mean_b=90 + .2 * p)
            for i, (seconds, p) in enumerate(zip(t, pulse, strict=True))]


class FaceRoiBaselineTests(unittest.TestCase):
    def test_roi_rounding_clipping_and_color_order(self):
        frame = np.arange(12 * 14 * 3, dtype=np.uint8).reshape(12, 14, 3)
        row = roi_observation(frame, [[-3, -2, 16, 15]])
        self.assertEqual(row["roi_xyxy"], [0, 0, 10, 11])
        self.assertEqual(row["roi_pixels"], 110)
        expected = frame[:11, :10].mean(axis=(0, 1), dtype=np.float64)[::-1]
        np.testing.assert_array_equal([row[k] for k in ("mean_r", "mean_g", "mean_b")], expected)

    def test_conservative_detection_and_degenerate_roi(self):
        frame = np.full((20, 20, 3), 100, np.uint8)
        for boxes, reason in (([], "no_detection"), ([[0, 0, 5, 5]] * 2, "multiple_detections"),
                              ([[20, 20, 1, 1]], "invalid_roi"), ([[1, 1, 0, 1]], "invalid_roi")):
            with self.subTest(reason=reason):
                result = roi_observation(frame, boxes)
                self.assertEqual(result["roi_status"], reason)
                self.assertEqual(result["detections"], boxes)
                self.assertIsNone(result["mean_r"])
                self.assertEqual(result["roi_pixels"], 0)

    def test_shared_saved_rgb_parity_with_stage5_and_chrom_endpoint(self):
        rows = synthetic_rows()
        settings = Settings(30)
        _, actual, _ = extract_candidates(rows, settings)
        rgb = np.array([[r[k] for k in ("mean_r", "mean_g", "mean_b")] for r in rows])
        _, _, expected = Extractor(settings).extract(np.arange(len(rows)), rgb, ["valid"] * len(rows))
        for method in ("pos", "chrom"):
            np.testing.assert_array_equal(actual[method].values, expected[method].values)
            np.testing.assert_array_equal(actual[method].count, expected[method].count)
            np.testing.assert_array_equal(actual[method].status, expected[method].status)
        self.assertEqual(actual["chrom"].status[0], "zero_hann_weight")
        self.assertEqual(actual["chrom"].weight[0], 0)
        self.assertTrue(np.isnan(actual["chrom"].values[0]))

    def test_roi_gaps_and_index_gaps_split_runs(self):
        rows = synthetic_rows(130)
        rows[60].update(roi_status="no_detection", mean_r=None, mean_g=None, mean_b=None)
        segments, candidates, _ = extract_candidates(rows, Settings(30))
        self.assertEqual(segments, [slice(0, 60), slice(61, 130)])
        self.assertTrue(np.isnan(candidates["pos"].values[60]))
        self.assertEqual(candidates["chrom"].status[61], "zero_hann_weight")
        self.assertEqual(runs(np.array([0, 1, 3, 4]), [True] * 4), [slice(0, 2), slice(2, 4)])

    def test_exact_window_membership_and_stage9_parity(self):
        rows = synthetic_rows()
        t = [r["decoder_timestamp_seconds"] for r in rows]
        config = Config(30)
        windows, dropped, _ = plan_windows(np.arange(len(rows)), t, t, config)
        self.assertEqual(windows, [Window(0, 0, 20, 0, 600)])
        self.assertTrue(dropped)
        _, results, _ = extract_candidates(rows, Settings(30))
        output, waveform, spectrum = score_window(windows[0], rows, results["pos"], config, 1e-10)
        normalized, _, _ = normalize(results["pos"].values[:600], 1e-10)
        expected, expected_psd, _ = estimate(normalized, config)
        self.assertEqual(expected["estimate_status"], "valid_estimate")
        self.assertEqual({k: output[k] for k in expected}, expected)
        np.testing.assert_array_equal(waveform, normalized)
        np.testing.assert_array_equal(spectrum, expected_psd)
        rows[599]["nominal_timestamp_seconds"] = 20.0
        with self.assertRaisesRegex(ValueError, "membership"):
            score_window(windows[0], rows, results["pos"], config, 1e-10)

    def test_missing_candidate_windows_remain_unavailable(self):
        rows = synthetic_rows()
        rows[300].update(roi_status="no_detection", mean_r=None, mean_g=None, mean_b=None)
        _, candidates, _ = extract_candidates(rows, Settings(30))
        result, waveform, spectrum = score_window(Window(0, 0, 20, 0, 600), rows, candidates["chrom"], Config(30), 1e-10)
        self.assertEqual(result["detector_missing_samples"], 1)
        self.assertGreater(result["candidate_missing_samples"], 0)
        self.assertIsNone(result["candidate_bpm"])
        self.assertIsNone(waveform)
        self.assertIsNone(spectrum)

    def test_reference_guard_covers_path_open_and_gzip(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            reference = root / "reference.txt"
            reference.write_text("synthetic")
            evaluation = root / "stage10"
            evaluation.mkdir()
            table = evaluation / "reference.csv.gz"
            with gzip.open(table, "wt") as stream:
                stream.write("synthetic")
            with guard_reference(reference, evaluation):
                with self.assertRaises(PermissionError):
                    reference.read_text()
                with self.assertRaises(PermissionError):
                    gzip.open(table).close()
            self.assertEqual(reference.read_text(), "synthetic")

    def test_prediction_digest_mismatch_stops_evaluation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            output = {}
            for name in BASELINE_FILES:
                (root / name).write_text("frozen")
                output[name] = sha256_file(root / name)
            write_json(root / "baseline_prediction_freeze.json", dict(phase="predictions_frozen",
                                                                         input_sha256={}, output_sha256=output))
            validate_freeze(root)
            (root / BASELINE_FILES[0]).write_text("changed")
            with self.assertRaisesRegex(ValueError, "Hash mismatch"):
                validate_freeze(root)

    def test_exact_matched_intersection_and_one_or_zero_errors(self):
        rows = []
        for key, index, value in (("roi", 0, 72), ("superpixel", 0, None), ("roi", 1, 68), ("superpixel", 1, 73)):
            rows.append(dict(pipeline=key, window_index=index, start_seconds=index * 10, end_seconds=index * 10 + 20,
                             reference_status="available", reference_primary_bpm=70, reference_reason=None,
                             estimate_status="valid_estimate" if value is not None else "algorithmically_unavailable",
                             estimate_reason=None, predicted_bpm=value, evaluable=value is not None,
                             **errors(value, 70)))
        evidence, selected = match_windows(rows, ("roi", "superpixel"), [0, 1], "test")
        self.assertEqual([r["window_index"] for r in selected["roi"]], [1])
        self.assertEqual(evidence[-1]["absolute_error_differences_bpm"], {"roi_minus_superpixel": -1})
        one = metric("roi", "test", selected["roi"], 2)
        self.assertEqual((one["mae_bpm"], one["rmse_bpm"], one["signed_bias_bpm"]), (2, 2, -2))
        _, empty = match_windows(rows, ("roi", "superpixel"), [0], "test")
        self.assertIsNone(metric("roi", "test", empty["roi"], 1)["mae_bpm"])
