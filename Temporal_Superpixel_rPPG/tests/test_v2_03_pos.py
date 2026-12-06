import tempfile
import unittest
from pathlib import Path

import numpy as np
from scipy.signal import sosfiltfilt

from src.candidate_signals import Extractor, Settings, pos_projection
from src.colour_grouping import group_traces
from src.v2_01_synthetic import fixture
from src.v2_03_pos import ProjectionPOS, intersect_interior
from v2_01 import WORKSPACE, read_boundary, unique, write_json


class TestProjectionPOS(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(30.)
        self.frames = np.arange(210)
        time = self.frames / self.settings.fps
        self.rgb = (np.array([145., 110., 92.])
                    + np.sin(2 * np.pi * 1.4 * time[:, None]) * [.22, .9, -.17]
                    + np.cos(2 * np.pi * .4 * time[:, None]) * [3., -1., .5])
        self.status = np.full(len(self.frames), "valid")

    def test_p0_unchanged_without_mutation(self):
        before = self.rgb.copy()
        a = Extractor(self.settings).extract(self.frames, self.rgb, self.status)[2]["pos"]
        b = ProjectionPOS(self.settings, False).extract(self.frames, self.rgb, self.status)[2]["pos"]
        np.testing.assert_array_equal(a.values, b.values)
        np.testing.assert_array_equal(a.status, b.status)
        np.testing.assert_array_equal(before, self.rgb)
        np.testing.assert_array_equal(self.status, "valid")

    def test_projection_filter_matches_scalar(self):
        extractor = ProjectionPOS(self.settings, True)
        trace = extractor.extract(self.frames, self.rgb, self.status)[2]["pos"]
        length = self.settings.length
        expected = np.zeros(len(self.frames))
        alpha = []
        for n in range(len(self.frames) - length + 1):
            rgb = self.rgb[n:n+length]
            x, y = (sosfiltfilt(extractor.sos, q, padlen=extractor.padlen)
                    for q in pos_projection(rgb / rgb.mean(axis=0)))
            a = x.std() / y.std()
            alpha.append(a)
            pulse = x + a * y
            expected[n:n+length] += pulse - pulse.mean()
        np.testing.assert_allclose(trace.values, expected, rtol=0, atol=1e-13)
        np.testing.assert_allclose(extractor.blocks[0][:, 6], alpha, rtol=0, atol=1e-13)

    def test_padding_invalid_and_gaps(self):
        short = ProjectionPOS(Settings(12.), True)
        trace = short.extract(self.frames, self.rgb, self.status)[2]["pos"]
        self.assertTrue(np.all(trace.status == "filter_padding"))
        extractor = ProjectionPOS(self.settings, True)
        status = self.status.copy()
        status[85:120] = "invalid_rgb_support"
        trace = extractor.extract(self.frames, self.rgb, status)[2]["pos"]
        self.assertTrue(np.isnan(trace.values[85:120]).all())
        trace = extractor.extract(self.frames, np.ones_like(self.rgb), self.status)[2]["pos"]
        self.assertTrue(np.isnan(trace.values).all())

    def test_support_intersection_stays_contiguous(self):
        edge = np.full(60, 100)
        edge[19:24] = 0
        self.assertEqual(intersect_interior(edge, 9, 51), slice(24, 51))
        self.assertEqual(intersect_interior(edge, 19, 24), slice(19, 19))
        self.assertEqual(intersect_interior(edge, 27, 31), slice(27, 31))

    def test_group_order_does_not_require_ids(self):
        frames, clock, _, _ = fixture("distinct_background")
        centres, _, groups = group_traces(frames, clock, 100)
        permuted, _, other = group_traces([(rgb[::-1], area[::-1]) for rgb, area in frames], clock, 100)
        np.testing.assert_array_equal(centres, permuted)
        for branch in groups:
            for a, b in zip(groups[branch], other[branch], strict=True):
                np.testing.assert_array_equal(a, b)

    def test_prediction_boundary_and_exact_keys(self):
        with tempfile.TemporaryDirectory() as directory:
            with read_boundary(set(), Path(directory)) as (reads, denied):
                with self.assertRaises(PermissionError):
                    (WORKSPACE / "ground_truth.txt").open("rb")
            self.assertFalse(reads)
            self.assertEqual(denied["ground_truth.txt"], 1)
        a = dict(grid="primary", first_frame=0, last_frame=599)
        b = a | {"grid": "secondary"}
        self.assertEqual(len(unique([a, b], ("grid", "first_frame", "last_frame"))), 2)
        with self.assertRaises(ValueError):
            unique([a, a], ("grid", "first_frame", "last_frame"))

    def test_prediction_seal_rejects_missing_and_modified_files(self):
        from v2_03 import prediction_seal

        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            write_json(out / "prediction_freeze.json", {"state": "incomplete"})
            with self.assertRaisesRegex(ValueError, "incomplete"):
                prediction_seal(out)
            files = dict.fromkeys((
                "registration.json", "frozen_config.json", "planned_windows.json", "predictions.csv",
                "groups.csv", "prediction_access_receipt.json", "input_receipt.json", "replay_receipt.json",
                "synthetic_predictions.csv", "regression_results.txt",
            ), "invalid")
            for name in files:
                (out / name).write_text("contents", encoding="utf-8")
            write_json(out / "prediction_freeze.json", dict(
                state="complete", planned_variant_rows=330, reference_values_accessed=False, files=files))
            with self.assertRaisesRegex(ValueError, "seal mismatch"):
                prediction_seal(out)
