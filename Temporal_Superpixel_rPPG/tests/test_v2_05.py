"""Exercise the V2.05 transfer without decoding or reading physiological inputs."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import numpy as np

from src import colour_grouping as grouping
from src.pulsatility import Config
from src.v2_03_synthetic import cases
from v2_01 import OUTPUTS, read_boundary, read_json, write_json
from v2_02 import check_boundary
from v2_02_evaluate import validate_seal as validate_base_seal
from v2_05 import (AREA, FACE, GEOMETRY, REFERENCE, VARIANTS, V203, check_population,
                   compute, extract, load_cache, plan_windows, save_cache)
from v2_05_evaluate import joined


class TransferTests(unittest.TestCase):
    def test_native_plan_exact_population_and_target_join(self):
        fps = 29.932847
        clock = np.repeat((np.arange(2046) / fps)[:, None], 2, axis=1)
        windows = plan_windows(clock, fps, {"spectral": vars(Config(fps=fps))})["windows"]
        self.assertEqual([w["start_seconds"] for w in windows], [0, 10, 20, 30, 40, 1, 11, 21, 31, 41])
        for row in windows:
            self.assertEqual(row["fps"], fps)
            self.assertEqual(row["last_frame"] + 1, np.searchsorted(clock[:, 0], row["end_seconds"]))
        row = windows[0]
        rates = [row | dict(variant=v, branch=b, weighting=w, predicted_bpm=None, reason="no_support")
                 for v, b, w in VARIANTS]
        check_population([row], rates)
        with self.assertRaisesRegex(ValueError, "population"):
            check_population([row], rates[:-1])
        from src.v2_01_evaluation import TARGETS
        targets = [row | dict(target=t, reference_bpm=None) for t in TARGETS]
        self.assertTrue(all(r["signed_error_bpm"] is None for r in joined(rates, targets, [row])))
        with self.assertRaisesRegex(ValueError, "window plan"):
            list(joined(rates, targets[:-1], [row]))

    def test_read_boundary_denies_raw_and_historical_reference(self):
        paths = [REFERENCE, OUTPUTS / "stage14_1e_04/waveform_reference_targets.csv"]
        with TemporaryDirectory() as folder:
            with read_boundary(set(), Path(folder)) as (reads, denied):
                check_boundary(paths)
        self.assertFalse(reads)
        self.assertEqual(list(denied.values()), [1, 1])

    def test_cache_load_and_corruption(self):
        with TemporaryDirectory() as folder:
            out = Path(folder)
            fps = 29.932847
            clock = np.repeat((np.arange(30) / fps)[:, None], 2, axis=1)
            frames = [(np.array([[10., 20., 30.]]), np.array([AREA]))] * len(clock)
            face = [dict(roi_status="no_detection", mean_r=None, mean_g=None, mean_b=None)] * len(clock)
            provenance = dict(video_sha256="video", intake_count=len(clock), intake_fps=fps)
            write_json(out / "input_provenance.json", provenance)
            save_cache(out, frames, clock, face, provenance, "config")
            loaded, loaded_clock, observations = load_cache(out, provenance, "config")
            np.testing.assert_array_equal(loaded_clock, clock)
            np.testing.assert_array_equal(loaded[0][0], frames[0][0])
            self.assertEqual(observations[1]["roi_status"], "no_detection")
            (out / "face_cache.npz").write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                load_cache(out, provenance, "config")

    def test_incomplete_prediction_seal_is_rejected(self):
        with TemporaryDirectory() as folder:
            out = Path(folder)
            write_json(out / "prediction_freeze.json", {"files": {}, "reference_values_accessed": False})
            with self.assertRaisesRegex(ValueError, "seal incomplete"):
                validate_base_seal(out)

    def test_native_single_pass_and_same_frame_for_worker(self):
        fps = 29.932847
        image = np.zeros((*GEOMETRY, 3), dtype=np.uint8)
        detector = Mock(identity={"threads": 1})
        detector.detect.return_value = [], None

        def frames(*args, **kwargs):
            for index in range(30):
                yield image, dict(frame_index=index, frame_count_metadata=30, fps_metadata=fps,
                                  decoder_backend="MSMF", decoder_timestamp_seconds=index / fps,
                                  nominal_timestamp_seconds=index / fps)

        def spatial(frame):
            self.assertIs(frame, image)
            return None, np.array([AREA]), np.array([[0., 0., 0.]]), 0.

        with (
            TemporaryDirectory() as folder,
            patch("v2_05.sequential_video_frames", side_effect=frames) as decoder,
            patch("v2_05.open_worker", return_value=(detector, None)),
            patch("v2_05.extract_frame", side_effect=spatial) as extract_spatial,
            patch("src.region_tracker.track_regions", create=True, side_effect=AssertionError("Tracking invoked")),
            patch("cv2.calcOpticalFlowFarneback", side_effect=AssertionError("Flow invoked")),
        ):
            frames_out, _, _, info = extract(Path("synthetic.avi"),
                                             dict(frame_count=30, fps=fps, backend="MSMF"), {}, Path(folder))
            self.assertEqual(info["decoded_frames"], 30)
            self.assertEqual(len(frames_out), 30)
            self.assertEqual(extract_spatial.call_count, 30)
            decoder.assert_called_once()
            self.assertIs(detector.detect.call_args.args[0], image)

    def test_frozen_predictions_repeat_and_keep_missing_support(self):
        config = read_json(V203 / "frozen_config.json")
        config = config | {f: config[f] | {"fps": 30.0} for f in ("spectral", "candidate")}
        face_config = read_json(FACE)
        fixture_set = {r[0]: r[1:4] for r in cases()}
        for label in ("clean", "missing"):
            frames, clock, row = fixture_set[label]
            _, _, traces = grouping.group_traces(frames, clock, 100)
            face = [dict(frame_index=i, decoder_timestamp_seconds=t, nominal_timestamp_seconds=n,
                         roi_status="no_detection", mean_r=np.nan, mean_g=np.nan, mean_b=np.nan)
                    for i, (t, n) in enumerate(clock)]
            outputs = [compute([row], clock[:, 0], traces, config, face, face_config) for _ in range(2)]
            self.assertEqual(outputs[0][0], outputs[1][0])
            first = {r["variant"]: r for r in outputs[0][0] if (r["branch"], r["weighting"]) == ("G2", "bounded")}
            if label == "clean":
                self.assertAlmostEqual(first["P1"]["predicted_bpm"], 89.4)
            else:
                self.assertIsNone(first["P1"]["predicted_bpm"])
                self.assertTrue(first["P1"]["reason"])


if __name__ == "__main__":
    unittest.main()
