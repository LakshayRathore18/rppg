"""Arithmetic, cache integrity, signal support and seal-boundary regressions."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

from src import colour_grouping as group
from src.v2_01_evaluation import TARGETS, joined_errors, metric
from src.v2_01_synthetic import fixture
from v2_01 import PROJECT, read_boundary


class ColourGroupingTests(unittest.TestCase):
    def setUp(self):
        self.rgb = np.array([[150., 94., 80.], [73., 91., 136.], [164., 105., 89.]])
        self.area = np.array([20., 45., 35.])
        self.centres = group.fit_centres(self.rgb, self.area)

    def test_area_conservation_and_raw_rgb(self):
        expected = (self.rgb * self.area[:, None]).sum(axis=0) / 100
        direct, mass, kish, valid, excluded = group.pool(self.rgb, self.area, self.centres, "G0", 100)
        np.testing.assert_allclose(direct[0], expected, rtol=0, atol=1e-13)
        self.assertEqual((mass.tolist(), valid, excluded), ([100], 1, 0))
        self.assertAlmostEqual(kish[0], 100 ** 2 / (self.area @ self.area))
        for branch in ("G1", "G2"):
            weights = group.memberships(self.rgb, self.centres, branch)
            np.testing.assert_allclose(weights.sum(axis=1), 1)
            self.assertTrue(np.all(weights >= 0))
            traces, mass, *_ = group.pool(self.rgb, self.area, self.centres, branch, 100)
            self.assertAlmostEqual(mass.sum(), 100)
            np.testing.assert_allclose(mass @ traces / 100, expected)

    def test_repeatability_order_identity_and_empty_centres(self):
        perm = [2, 0, 1]
        np.testing.assert_array_equal(self.centres, group.fit_centres(self.rgb[perm], self.area[perm]))
        for branch in group.VARIANTS:
            original = group.pool(self.rgb, self.area, self.centres, branch, 100)
            shuffled = group.pool(self.rgb[perm], self.area[perm], self.centres, branch, 100)
            for a, b in zip(original, shuffled, strict=True):
                np.testing.assert_array_equal(a, b)
        self.assertEqual(len(group.fit_centres(np.repeat(self.rgb[:1], 20, axis=0), np.ones(20))), 1)
        self.assertEqual(len(group.fit_centres(np.empty((0, 3)), np.empty(0))), 0)

    def cache(self, ids, invalid=None, corrupt=None):
        clock = np.column_stack([np.arange(3) / 30] * 2)
        maps, rows = [], []
        for frame, stamp in enumerate(clock[:, 0]):
            labels = np.repeat(ids[frame], self.area.astype(int)).reshape(10, 10)
            maps.append((frame, labels, stamp, stamp))
            for local in np.roll(np.arange(3), frame):
                rows.append(dict(frame_index=frame, local_id=int(local), persistent_id=int(ids[frame][local]),
                                 area_pixels=self.area[local], decoder_timestamp_seconds=stamp,
                                 nominal_timestamp_seconds=stamp, observation_valid=(frame, local) != invalid,
                                 mean_r=self.rgb[local, 0], mean_g=self.rgb[local, 1], mean_b=self.rgb[local, 2]))
        if corrupt is not None:
            corrupt(rows)
        with patch.object(group, "iter_rgb_observations", return_value=iter(rows)):
            return group.read_frames("mock", clock, 100, iter(maps)), clock

    def test_disappearing_region_ids_and_permutation(self):
        original, clock = self.cache([[1, 2, 3]] * 3)
        changing, _ = self.cache([[8, 9, 4], [7, 21, 22], [22, 8, 7]])
        _, _, a = group.group_traces(original, clock, 100)
        _, _, b = group.group_traces(changing, clock, 100)
        for branch in group.VARIANTS:
            for first, second in zip(a[branch], b[branch], strict=True):
                np.testing.assert_array_equal(first, second)

    def test_missing_invalid_and_timestamp_checks(self):
        ids = [[1, 2, 3]] * 3
        frames, clock = self.cache(ids, invalid=(1, 0))
        _, _, traces = group.group_traces(frames, clock, 100)
        for branch, (rgb, _, _, valid, _) in traces.items():
            self.assertTrue(np.isnan(rgb[1]).all(), branch)
            self.assertEqual(valid[1], .8)
        with self.assertRaisesRegex(ValueError, "frame 1"):
            self.cache(ids, corrupt=lambda rows: rows.__setitem__(slice(3, 6), []))
        with self.assertRaisesRegex(ValueError, "Invalid RGB row"):
            self.cache(ids, corrupt=lambda rows: rows[3].update(decoder_timestamp_seconds=.035))
        with self.assertRaisesRegex(ValueError, "Invalid RGB row"):
            self.cache(ids, corrupt=lambda rows: rows.insert(0, rows[0].copy()))
        with self.assertRaises(ValueError):
            group.verify_clock(clock[[0, 0, 2]], 30, 3)

    def test_black_rgb_g0_and_group_support(self):
        data = np.vstack((self.rgb, np.zeros(3)))
        area = np.r_[self.area, 2]
        for branch in group.VARIANTS:
            rgb, _, _, valid, excluded = group.pool(data, area, self.centres, branch, 102)
            self.assertEqual(valid, 1)
            self.assertEqual(excluded, 0 if branch == "G0" else 2)
            self.assertTrue(np.isfinite(rgb).any())
        rgb, *_ = group.pool(self.rgb[:1], self.area[:1], self.centres[:1], "G2", 20)
        self.assertTrue(np.isnan(rgb).all())

    def test_t20_gap_and_window_membership(self):
        frames, clock, window, _ = fixture("distinct_background")
        _, _, traces = group.group_traces(frames, clock, 100)
        traces["G0"][0][100] = np.nan
        rates, features, _, _ = group.predict_windows([window], clock[:, 0], traces, {}, {})
        self.assertEqual(len(rates), 10)
        self.assertTrue(all(r["predicted_bpm"] is None for r in rates if r["branch"] == "G0"))
        self.assertTrue(all(r["spectrum_status"] == "incomplete_anchor_rgb"
                            for r in features if r["branch"] == "G0"))
        with self.assertRaisesRegex(ValueError, "T20 clock/membership"):
            group.predict_windows([window | {"last_frame": 598}], clock[:, 0], traces, {}, {})

    def test_flat_and_absent_groups(self):
        for case in ("flat_rgb", "absent_groups"):
            frames, clock, window, _ = fixture(case)
            _, _, traces = group.group_traces(frames, clock, 100)
            rates, _, _, _ = group.predict_windows([window], clock[:, 0], traces, {}, {})
            if case == "flat_rgb":
                self.assertTrue(all(r["predicted_bpm"] is None for r in rates))
            else:
                self.assertTrue(np.isnan(traces["G1"][0][90:]).any())

    def test_prediction_allowlist_and_read_only_inputs(self):
        with TemporaryDirectory(dir=PROJECT) as location:
            folder = Path(location)
            allowed = folder / "clock.csv"
            forbidden = folder / "reference.csv"
            output = folder / "new_run"
            output.mkdir()
            allowed.write_text("allowed")
            forbidden.write_text("blocked")
            with read_boundary({allowed}, output) as (reads, denied):
                self.assertEqual(allowed.read_text(), "allowed")
                with self.assertRaises(PermissionError):
                    forbidden.read_text()
                with self.assertRaises(PermissionError):
                    allowed.write_text("overwrite")
                (output / "receipt.json").write_text("{}")
            self.assertEqual((sum(reads.values()), sum(denied.values())), (1, 2))

    def test_exact_target_joins_and_denominators(self):
        _, _, window, _ = fixture("flat_rgb")
        rates = [window | dict(method="pos", branch="G0", weighting="single", duration=20, predicted_bpm=None)]
        targets = [window | dict(target=policy, reference_bpm=75.) for policy in TARGETS]
        self.assertTrue(all(r["signed_error_bpm"] is None for r in joined_errors(rates, targets, [window])))
        altered = targets[:-1] + [targets[-1] | {"last_frame": 598}]
        with self.assertRaisesRegex(ValueError, "Target clock/window/frame join mismatch"):
            list(joined_errors(rates, altered, [window]))
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            list(joined_errors(rates, targets + targets[:1], [window]))
        self.assertEqual(metric([2.0], 3, 2)["within_5_over_resolved"], .5)
        self.assertEqual(metric([2.0], 3, 2)["within_5_over_planned"], 1/3)

