import tempfile
import unittest
from pathlib import Path

import numpy as np

from src.v2_01_evaluation import TARGETS, joined_errors
from v2_01 import digest, write_json
from v2_02_evaluate import validate_seal
from v2_02_transfer import planned_windows


class TransferTests(unittest.TestCase):
    def test_half_open_native_plans_and_tail_exclusion(self):
        time = np.arange(2020) / 29.590537
        clock = np.column_stack((time, time))
        windows, tails, _ = planned_windows(clock, 29.590537, {"spectral": {}})
        self.assertEqual(len(windows), 10)
        for row in windows:
            indices = np.flatnonzero((time >= row["start_seconds"]) & (time < row["end_seconds"]))
            self.assertEqual((row["first_frame"], row["last_frame"]), (indices[0], indices[-1]))
        self.assertEqual(tails["primary"][0]["start_seconds"], 50.)
        self.assertEqual(tails["secondary"][0]["start_seconds"], 51.)

    def test_exact_reference_join_rejects_shifted_frame_and_keeps_missing(self):
        row = dict(recording="synthetic", grid="primary", window_index=0, start_seconds=0.,
                   end_seconds=20., first_frame=0, last_frame=599)
        predictions = [row | dict(method="chrom", branch="G2", weighting="bounded",
                                  duration=20, predicted_bpm=None)]
        targets = [row | dict(target=target, reference_bpm=84.) for target in TARGETS]
        joined = list(joined_errors(predictions, targets, [row]))
        self.assertEqual(len(joined), len(TARGETS))
        self.assertTrue(all(r["signed_error_bpm"] is None for r in joined))
        targets[0]["last_frame"] = 598
        with self.assertRaisesRegex(ValueError, "join mismatch"):
            list(joined_errors(predictions, targets, [row]))

    def test_evaluation_rejects_tampered_prediction_before_reference(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            names = ("predictions.csv", "planned_windows.json", "input_provenance.json",
                     "prediction_access_receipt.json", "spatial_cache.npz", "face_cache.npz")
            for name in names:
                (root / name).write_bytes(b"sealed")
            write_json(root / "prediction_freeze.json", dict(
                reference_values_accessed=False, files={name: digest(root / name) for name in names}))
            validate_seal(root)
            (root / "predictions.csv").write_bytes(b"modified")
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                validate_seal(root)

