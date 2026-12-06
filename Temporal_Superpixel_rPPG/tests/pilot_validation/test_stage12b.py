import csv
import gzip
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

import stage12
import stage12b
from stage12b import checkpoint, inspect_reference_metadata, verified_checkpoint
from src import robustness as rb
from src import stage12b_analysis as analysis
from src.face_roi_baseline import guard_reference
from src.rgb_extraction import OBSERVATION_FIELDS


class Stage12bTests(unittest.TestCase):
    def test_inventory_treats_non_numeric_signal_tokens_as_opaque(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "reference.txt"
            path.write_text("opaque data tokens\nsealed HR values\n0 .1 .1\n", encoding="utf-8")
            meta = inspect_reference_metadata(path)
            self.assertTrue(meta["equal_reference_lengths"])
            self.assertEqual(meta["duplicate_reference_timestamps"], 1)
            self.assertEqual(meta["nonfinite_reference_timestamps"], 0)
            self.assertIsNone(meta.get("heart_rate_bpm"))

    def test_checkpoints_validate_bytes_and_preserve_failed_attempts(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            first = analysis.attempt(folder, "prediction")
            path = first / "file.txt"
            path.write_text("complete", encoding="utf-8")
            entry = checkpoint(folder, "prediction", [path], {"recording_id": "a"})
            self.assertEqual(verified_checkpoint(folder, "prediction"), entry)
            with self.assertRaises(FileExistsError):
                checkpoint(folder, "prediction", [path], {})
            second = analysis.attempt(folder, "prediction")
            self.assertNotEqual(first, second)
            self.assertEqual(path.read_text(encoding="utf-8"), "complete")
            path.write_text("changed", encoding="utf-8")
            with self.assertRaises(ValueError):
                verified_checkpoint(folder, "prediction")

    def test_complete_cache_resumes_with_separate_command_provenance(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "batch" / "recording_02"
            folder.mkdir(parents=True)
            manifest = folder / "recording_manifest.json"
            config_path = folder / "stage12_config.json"
            stage12.write_json(manifest, {"recording_id": "recording_02"})
            frozen = {"command": "Stage 12A preparation", "opencv_threads": 12}
            stored = frozen | {"command": "Stage 12B extraction", "recording_id": "recording_02",
                               "extraction_source_sha256": "verified legacy wrapper"}
            stage12.write_json(config_path, stored)
            cache = folder / "cached.txt"
            cache.write_text("frozen", encoding="utf-8")
            checkpoint(folder, "extraction", [cache], dict(
                directory="extraction_01", recording_id="recording_02",
                manifest_sha256=rb.sha256_file(manifest), config_sha256=rb.sha256_file(config_path)))
            args = SimpleNamespace(batch="batch", recording="recording_02", phase="extract", resume=True)
            with patch.object(stage12b, "ROOT", root), patch.object(stage12, "validated_protocol",
                    return_value=(frozen, {})), patch.object(stage12b, "extract") as extract:
                stage12b.run(args)
                extract.assert_not_called()
                stage12.write_json(config_path, stored | {"opencv_threads": 4})
                with self.assertRaisesRegex(ValueError, "frozen baseline"):
                    stage12b.run(args)

    def test_frozen_full_downstream_and_conditional_evaluation(self):
        config = stage12.read_configuration()
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            source = folder / "extraction"
            predictions = folder / "predictions"
            evaluation = folder / "evaluation"
            for child in (source, predictions, evaluation):
                child.mkdir()
            fps, count = 30., 650
            times = np.arange(count) / fps
            clock = {i: (t, t) for i, t in enumerate(times.tolist())}
            roi = []
            with gzip.open(source / "rgb.csv.gz", "wt", newline="", encoding="utf-8") as stream:
                writer = csv.DictWriter(stream, OBSERVATION_FIELDS)
                writer.writeheader()
                for i, t in enumerate(times.tolist()):
                    pulse = np.sin(2 * np.pi * 1.2 * t)
                    context = dict(frame_index=i, decoder_timestamp_seconds=t, nominal_timestamp_seconds=t,
                                   mean_r=140 + .9*pulse, mean_g=110 + 1.7*pulse, mean_b=85 + .2*pulse)
                    roi.append(context | dict(roi_status="valid"))
                    for pid in (0, 1):
                        writer.writerow(dict.fromkeys(OBSERVATION_FIELDS) | context | dict(
                            persistent_id=pid, local_id=pid, birth_frame=0, birth_timestamp_seconds=0,
                            consecutive_age_frames=i + 1, area_pixels=100, centroid_x_pixels=20 + 20*pid,
                            centroid_y_pixels=20, bbox_x_min_pixels=0, bbox_y_min_pixels=0,
                            bbox_x_max_exclusive_pixels=10, bbox_y_max_exclusive_pixels=10,
                            match_status="inherited" if i else "initial", spatial_valid=True,
                            temporal_match_valid=bool(i), observation_valid=True, decoder_backend="MSMF",
                            tracking_confidence=.9 if i else None, current_support=.9 if i else None,
                            motion_median_pixels=0 if i else None, valid_flow_coverage=1 if i else None,
                            correspondence_score_available=bool(i)))
            stage12.write_json(source / "roi_rgb.json", roi)
            reference = folder / "reference.txt"
            reference.write_text("\n".join((" ".join(["1"]*count), " ".join(["70"]*count),
                                            " ".join(map(str, times.tolist())))), encoding="utf-8")
            record = dict(recording_id="mock_a", condition=None, fps=fps, reference=str(reference),
                          reference_sha256=rb.sha256_file(reference), reference_clock=None,
                          reference_format="ubfc_three_rows_ppg_hr_seconds") | inspect_reference_metadata(reference)
            stage12.write_json(predictions / "stage12_config.json", config)
            with guard_reference(reference, folder / "reference_values"):
                analysis.produce(predictions, source, clock, record, config, dict(
                    inherited=2*(count-1), retirements=0, births=0, detection_status={"valid": count}))
            with self.assertRaises(PermissionError):
                analysis.evaluate(predictions, None, evaluation, record, clock, config)
            digest = rb.freeze(predictions, analysis.receipt_paths(predictions))
            rows, metrics, matched, timing, policy = analysis.evaluate(predictions, digest, evaluation, record, clock, config)
            self.assertEqual(policy, analysis.ACCURACY_POLICY)
            self.assertEqual(timing["reason"], "unsupported_format_or_unverified_clock")
            self.assertEqual({r["recording_id"] for r in rows}, {"mock_a"})
            self.assertEqual(len(rows), 8)
            for item in metrics:
                if item["grid"] == "secondary":
                    self.assertAlmostEqual(item["mae_bpm"], 2)
                    self.assertEqual(item["evaluable_windows"], 1)
            both = analysis.read_rows(evaluation / "robustness_metrics.csv")
            self.assertTrue(all(not item["mae_bpm"] for item in both if item["evaluation_policy"] == "strict"))
            self.assertEqual(next(row["matched_windows"] for row in matched
                                  if row["grid"] == "secondary" and row["comparison"] == "all_four"), 1)
            with self.assertRaisesRegex(ValueError, "another recording"):
                analysis.evaluate(predictions, digest, evaluation, record | {"recording_id": "mock_b"}, clock, config)
            plots = evaluation / "plots"
            plots.mkdir()
            analysis.accuracy_plots(plots, rows, metrics, policy)
            analysis.signal_plots(plots, predictions)
            self.assertEqual(len(list(plots.glob("*.png"))), 3)

    def test_timeline_hash_join_rejects_corrupted_worker_frame(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "provenance.csv"
            row = dict(frame_index=0, decoder_backend="MSMF", fps_metadata=30,
                       source_sha256="original", worker_bgr_sha256="modified", bgr_sha256="original",
                       decoder_timestamp_seconds=0, nominal_timestamp_seconds=0)
            stage12.write_csv(path, [row])
            with self.assertRaisesRegex(ValueError, "provenance mismatch"):
                analysis.read_clock(path, dict(frame_count=1, fps=30))
