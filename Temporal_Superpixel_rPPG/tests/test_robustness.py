from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

import stage12
from src import robustness as rb
from src.face_roi_baseline import HaarProcess, guard_reference, roi_observation
from src.pulsatility import Config, plan_windows
from src.rgb_extraction import OBSERVATION_FIELDS


class RobustnessTests(unittest.TestCase):
    def test_transforms_deterministic_and_bounded(self):
        frame = np.arange(21 * 25 * 3, dtype=np.uint8).reshape(21, 25, 3)
        original = frame.copy()
        for condition in rb.CONDITIONS:
            zero, _ = rb.transform(frame, condition, 0)
            np.testing.assert_array_equal(zero, frame)
            first, first_stats = rb.transform(frame, condition, 8.1)
            second, second_stats = rb.transform(frame, condition, 8.1)
            self.assertEqual(rb.pixel_hash(first), rb.pixel_hash(second))
            self.assertEqual(first_stats, second_stats)
            self.assertEqual((first.shape, first.dtype), (frame.shape, np.dtype("uint8")))
            self.assertTrue(0 <= first_stats["clipped_channel_fraction"] <= 1)
        np.testing.assert_array_equal(frame, original)
        white = np.full((10, 10, 3), 255, dtype=np.uint8)
        self.assertEqual(rb.transform(white, "illumination", .5)[1]["clipped_channel_fraction"], 1)
        blocked, stats = rb.transform(white, "occlusion", 7)
        self.assertEqual(stats["occluded_pixels"], 6)
        self.assertEqual(int(np.sum(blocked[:, :, 0] == 128)), 6)
        np.testing.assert_array_equal(rb.transform(white, "occlusion", 12)[0], white)

    def test_same_frame_order_and_clocks(self):
        frame = np.zeros((10, 10, 3), dtype=np.uint8)
        clock = [dict(frame_index=i, decoder_timestamp_seconds=i / 30,
                      nominal_timestamp_seconds=i / 30) for i in range(5)]
        original = [(frame, info) for info in clock]
        for mode in rb.CONDITIONS:
            transformed = list(rb.condition_frames(original, mode))
            self.assertEqual([sample[1] for sample in transformed], clock)
            self.assertTrue(all(sample[2]["source_sha256"] == rb.pixel_hash(frame) for sample in transformed))
        with self.assertRaises(ValueError):
            list(rb.condition_frames(original[1:], "clean"))

    def test_explicit_cpu_backend_and_worker_transport(self):
        cfg = stage12.read_configuration()
        with self.assertRaises(ValueError):
            rb.CpuTracker(cfg | {"tracking_backend": "cuda"}, (64, 64))
        detector = cfg["detector"]
        frame = np.zeros((64, 64, 3), dtype=np.uint8)
        with HaarProcess(detector["interpreter"], detector["xml"], 64, 64) as haar:
            detections, digest = haar.detect(frame, 0)
            self.assertEqual(digest, rb.pixel_hash(frame))
            self.assertEqual(detections, [])
            self.assertEqual(roi_observation(frame, detections)["roi_status"], "no_detection")
            with self.assertRaisesRegex(ValueError, "identity mismatch"):
                haar.detect(frame, 3)

    def test_frozen_grid_rejects_mismatch_and_incomplete_window(self):
        nominal = np.arange(650) / 30
        decoder = nominal + .001
        primary, rejected, _ = plan_windows(np.arange(650), decoder, nominal, Config(30))
        self.assertEqual([(w.start, w.end) for w in primary], [(0, 20)])
        self.assertEqual(rejected[0]["reason"], "incomplete_timeline")
        secondary, rejected, _ = plan_windows(np.arange(650), decoder, nominal, Config(30), anchor_seconds=1)
        self.assertEqual([(w.start, w.end) for w in secondary], [(1, 21)])
        # A clock perturbation just around the first boundary changes the half-open membership.
        shifted = nominal.copy()
        shifted[30] -= .0001
        windows, rejected, _ = plan_windows(np.arange(650), shifted, nominal, Config(30), anchor_seconds=1)
        self.assertFalse(windows)
        self.assertEqual(rejected[0]["reason"], "clock_window_membership_disagreement")

    def test_mock_rgb_runs_four_frozen_pipelines(self):
        count, fps = 650, 30
        time = np.arange(count) / fps
        clock = dict(enumerate(zip(time.tolist(), time.tolist(), strict=True)))
        signal = np.sin(2 * np.pi * 1.2 * time)
        observations, roi = [], []
        for i, pulse in enumerate(signal):
            row = dict(frame_index=i, decoder_timestamp_seconds=time[i], nominal_timestamp_seconds=time[i],
                       mean_r=140 + .9*pulse, mean_g=110 + 1.7*pulse, mean_b=85 + .2*pulse)
            roi.append(row | dict(roi_status="valid"))
            for pid in (0, 1):
                observations.append(dict.fromkeys(OBSERVATION_FIELDS) | row |
                                    dict(persistent_id=pid, area_pixels=100, centroid_x_pixels=20 + 20 * pid,
                                         centroid_y_pixels=20, observation_valid=True, local_id=pid,
                                         birth_frame=0, age=i+1, match_status="inherited" if i else "initial",
                                         spatial_valid=True, temporal_match_valid=bool(i),
                                         correspondence_score_available=bool(i),
                                         decoder_backend="MSMF", tracking_confidence=.9 if i else None,
                                         motion_median_pixels=0 if i else None, valid_flow_coverage=1 if i else None))
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            stage12.write_json(folder / "roi_rgb.json", roi)
            # Mock the typed Stage 4 cache reader and verify there is one read for both methods.
            with patch.object(rb, "iter_rgb_observations", return_value=iter(observations)) as cache:
                result, waveforms, details = rb.predictions(folder, clock, fps, stage12.read_configuration())
            cache.assert_called_once_with(folder / "rgb.csv.gz")
            self.assertEqual(details["rgb_observations"], count * 2)
            self.assertEqual(len(result), 8)
            self.assertTrue(waveforms)
            index = {(row["grid"], row["pipeline"]): row for row in result}
            self.assertEqual(index["primary", "superpixel_chrom"]["estimate_reason"], "chrom_hann_zero_endpoint")
            self.assertEqual(index["primary", "face_roi_chrom"]["candidate_failure_counts"], {"zero_hann_weight": 1})
            for method in rb.PIPELINES:
                self.assertAlmostEqual(rb.resolved_bpm(index["secondary", method]), 72)
            # Removing a single face detection must not change any superpixel prediction.
            roi[35].update(roi_status="no_detection", mean_r=None, mean_g=None, mean_b=None)
            stage12.write_json(folder / "roi_rgb.json", roi)
            with patch.object(rb, "iter_rgb_observations", return_value=iter(observations)):
                changed, _, _ = rb.predictions(folder, clock, fps, stage12.read_configuration())
            signature = lambda rows: [(row["pipeline"], row["estimate_status"], row.get("candidate_bpm"))
                                      for row in rows if row["pipeline"].startswith("superpixel")]
            self.assertEqual(signature(result), signature(changed))
            self.assertTrue(any(row["estimate_status"] == "detection_or_input_failure" for row in changed))

    def test_reference_guard_and_freeze(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            reference = folder / "reference.txt"
            reference.write_text("0 0 0\n60 70 80\n0 0.1 0.2\n", encoding="utf-8")
            record = dict(reference=str(reference), reference_sha256=rb.sha256_file(reference),
                          reference_format="ubfc_three_rows_ppg_hr_seconds", reference_clock="documented_shared_zero")
            windows = [dict(grid="primary", start_seconds=0, end_seconds=.2)]
            with self.assertRaises(PermissionError):
                rb.evaluate_reference(folder, None, record, windows, .25)
            with guard_reference(reference, folder / "prior_reference"):
                with self.assertRaises(PermissionError):
                    reference.read_text()
            config, predictions = (folder / name for name in ("stage12_config.json", "predictions.json"))
            for path in (config, predictions):
                path.write_text("{}", encoding="utf-8")
            digest = rb.freeze(folder, [config, predictions])
            with self.assertRaises(FileExistsError):
                rb.freeze(folder, [config, predictions])
            refs, _ = rb.evaluate_reference(folder, digest, record, windows, .25)
            self.assertEqual(refs["primary", 0, .2]["reference_bpm"], 70)
            with patch.object(rb, "load_ground_truth") as load:
                refs, _ = rb.evaluate_reference(folder, digest, record | {"reference_clock": None}, windows, .25)
                self.assertIsNone(refs["primary", 0, .2]["reference_bpm"])
                load.assert_not_called()
            predictions.write_text("[]", encoding="utf-8")
            with self.assertRaises(ValueError):
                rb.evaluate_reference(folder, digest, record, windows, .25)

    def test_native_and_paired_metrics(self):
        rows = []
        context = dict(recording_id="r", grid="primary", start_seconds=0, end_seconds=20,
                       expected_samples=600, valid_samples=600)
        reference = {("primary", 0, 20): dict(reference_status="available", reference_reason="", reference_bpm=72.)}
        for condition, values in (("clean", [70, 71, 74, None]), ("translation", [None, 75, 76, 72])):
            for pipeline, bpm in zip(rb.PIPELINES, values, strict=True):
                rows.append(context | dict(condition=condition, pipeline=pipeline, candidate_bpm=bpm,
                                           estimate_status=rb.RESOLVED if bpm else "unresolved_spectrum",
                                           estimate_reason="" if bpm else "test_missing"))
        rows = rb.evaluate_predictions(rows, reference)
        pairs = rb.matched(rows, {"pos": [rb.PIPELINES[0], rb.PIPELINES[2]], "all": rb.PIPELINES})
        self.assertEqual([row["matched"] for row in pairs], [True, False, False, False])
        native = rb.native_metrics(rows)
        self.assertEqual(len(native), 8)
        self.assertEqual(native[0]["mae_bpm"], 2)
        self.assertEqual(native[3]["window_coverage"], 0)
        self.assertEqual(native[3]["sample_coverage"], 1)
        self.assertIsNone(native[3]["mae_bpm"])
        deltas = rb.perturbation_deltas(rows, "translation")
        self.assertEqual(sum(row["lost"] for row in deltas), 1)
        self.assertEqual(sum(row["gained"] for row in deltas), 1)
        self.assertEqual(deltas[1]["bpm_shift"], 4)
        self.assertEqual(deltas[1]["absolute_error_delta"], 2)
        with self.assertRaises(ValueError):
            rb.native_metrics(rows + rows[:1])
        abstained = [row | dict(predicted_bpm=None, signed_error_bpm=None, absolute_error_bpm=None,
                                estimate_status="algorithmically_unavailable") for row in rows]
        self.assertTrue(all(row["mae_bpm"] is None for row in rb.native_metrics(abstained)))
        self.assertFalse(any(row["matched"] for row in rb.matched(abstained, {"all": rb.PIPELINES})))

    def test_output_boundary_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(stage12, "OUTPUTS", Path(tmp)):
            prior = Path(tmp) / "stage11"
            prior.mkdir()
            marker = prior / "existing"
            marker.write_text("unchanged", encoding="utf-8")
            path = stage12.reserve("test_run")
            self.assertEqual(path, Path(tmp) / "stage12" / "test_run")
            with self.assertRaises(FileExistsError):
                stage12.reserve("test_run")
            with self.assertRaises(ValueError):
                stage12.reserve("../stage11")
            self.assertEqual(marker.read_text(encoding="utf-8"), "unchanged")
