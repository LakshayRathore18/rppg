"""Focused checks for format failures and duration interpretation."""

from pathlib import Path
import tempfile
import unittest

import cv2
import numpy as np

from main import check_synchronization
from src.ground_truth_loader import load_ground_truth
from src.video_loader import frame_for_matplotlib, inspect_video


class GroundTruthTests(unittest.TestCase):
    def load_text(self, content):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "ground_truth.txt"
            path.write_text(content, encoding="utf-8")
            return load_ground_truth(path)

    def test_irregular_intervals_and_original_values(self):
        data, meta = self.load_text("1 2 3\n60 70 80\n5 5.03 5.10\n")
        np.testing.assert_array_equal(data["ppg"], [1, 2, 3])
        self.assertAlmostEqual(meta["duration_first_to_last_seconds"], 0.1)
        self.assertAlmostEqual(meta["effective_sampling_frequency_hz"], 20)
        self.assertTrue(meta["warnings"])

    def test_rejects_unexpected_formats(self):
        cases = [
            ("1 2\n60 70\n", "exactly three"),
            ("1 2\n60\n0 1\n", "sample counts differ"),
            ("1 bad\n60 70\n0 1\n", "Nonnumeric"),
            ("1 2\n60 70\n0 0\n", "no positive recording span"),
            ("1 2\n60 70\n1 0\n", "Timestamps decrease"),
            ("1 2\n60 70\n0 nan\n", "nonfinite"),
            ("1 2\n\n0 1\n", "row is empty"),
        ]
        for content, message in cases:
            with self.subTest(content=content), self.assertRaisesRegex(ValueError, message):
                self.load_text(content)

    def test_reports_nonfinite_measurements_without_filling(self):
        data, meta = self.load_text("1 nan inf\n60 nan 80\n0 1 2\n")
        self.assertTrue(np.isnan(data["ppg"][1]))
        self.assertEqual(meta["nonfinite_values"]["ppg"]["nonfinite"], 2)
        self.assertEqual(meta["heart_rate_bpm"]["mean"], 70)

    def test_duplicate_timestamps_reported_and_retained(self):
        data, meta = self.load_text("1 2 3 4\n60 70 80 90\n0 1 1 2\n")
        np.testing.assert_array_equal(data["timestamps"], [0, 1, 1, 2])
        self.assertFalse(meta["timestamps_strictly_increasing"])
        self.assertEqual(meta["zero_length_interval_count"], 1)
        self.assertEqual(meta["duplicate_timestamp_pairs"][0]["sample_indices_zero_based"], [1, 2])
        self.assertEqual(meta["effective_sampling_frequency_hz"], 1.5)


class VideoTests(unittest.TestCase):
    def test_short_video_full_frames_and_rgb_conversion(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "short.avi"
            writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 10, (64, 48))
            self.assertTrue(writer.isOpened())
            try:
                for value in (20, 80, 140):
                    writer.write(np.full((48, 64, 3), value, dtype=np.uint8))
            finally:
                writer.release()
            metadata = inspect_video(path, Path(folder) / "outputs")
            self.assertEqual(metadata["frame_count_decoded"], 3)
            self.assertEqual([item["frame_index"] for item in metadata["representative_frames"]], [0, 1, 2])
            self.assertAlmostEqual(metadata["estimated_duration_seconds"], 0.3)
            self.assertAlmostEqual(metadata["nominal_first_to_last_span_seconds"], 0.2)
            for item in metadata["representative_frames"]:
                self.assertEqual(cv2.imread(item["path"]).shape, (48, 64, 3))
        np.testing.assert_array_equal(frame_for_matplotlib(np.array([[[10, 20, 30]]], dtype=np.uint8)), [[[30, 20, 10]]])

    def test_unreadable_video(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "empty.avi"
            path.touch()
            with self.assertRaisesRegex(ValueError, "could not open|no readable"):
                inspect_video(path, Path(folder) / "outputs")


class SynchronizationTests(unittest.TestCase):
    def test_equal_counts_do_not_verify_sync_or_confuse_duration_with_span(self):
        video = {"frame_count_decoded": 3, "frame_count_metadata": 3,
                 "fps_metadata": 10, "estimated_duration_seconds": 0.3,
                 "nominal_first_to_last_span_seconds": 0.2,
                 "first_to_last_timestamp_span_seconds": 0.2, "timestamps_seconds": [0, 0.1, 0.2]}
        gt = {"sample_counts": {"ppg": 3}, "duration_first_to_last_seconds": 0.2,
              "timestamp_start_seconds": 0, "warnings": []}
        result = check_synchronization(video, gt)
        self.assertEqual(result["status"], "not_verified")
        self.assertEqual(result["video_nominal_span_minus_ground_truth_span_seconds"], 0)
        self.assertAlmostEqual(result["video_duration_minus_ground_truth_span_seconds"], 0.1)


if __name__ == "__main__":
    unittest.main()
