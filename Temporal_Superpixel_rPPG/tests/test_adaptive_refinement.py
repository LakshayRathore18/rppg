import unittest

import cv2
import numpy as np

from src.adaptive_refinement import AdaptiveRefiner, RefinementConfig, geometry
from src.region_tracker import RegionTracker
from src.temporal_propagation import warp_persistent_labels


class AdaptiveRefinementTests(unittest.TestCase):
    def setUp(self):
        self.frame = np.full((80, 100, 3), 100, np.uint8)
        self.labels = np.zeros((80, 100), np.int32)
        self.labels[:, 50:] = 1
        self.zero = np.zeros((80, 100, 2), np.float32)

    def test_stationary_labels_and_anchors_preserved(self):
        refiner = AdaptiveRefiner()
        refiner.observe(self.frame, self.labels)
        warped = warp_persistent_labels(self.labels, self.zero, self.zero)
        labels, rows, gated, reasons = refiner.refine(self.frame, self.frame, self.labels, warped, self.zero, 1)
        np.testing.assert_array_equal(labels, self.labels)
        self.assertTrue(gated.valid.all())
        self.assertFalse(reasons)

    def test_occlusion_rejects_old_ids_and_reappearance_cannot_reconnect(self):
        refiner = AdaptiveRefiner()
        tracker = RegionTracker()
        ids, _, _ = tracker.initialize(self.labels, geometry(self.labels))
        refiner.observe(self.frame, ids)
        hidden = np.full_like(self.frame, 250)
        warp = warp_persistent_labels(ids, self.zero, self.zero)
        local, regions, gated, reasons = refiner.refine(self.frame, hidden, ids, warp, self.zero, 1)
        self.assertFalse(gated.valid.any())
        self.assertIn("appearance_change", reasons)
        ids, rows, _, _ = tracker.update(local, regions, gated, 1, 1., 1.)
        self.assertTrue(all(r["persistent_id"] >= 2 for r in rows))
        refiner.observe(hidden, ids)
        warp = warp_persistent_labels(ids, self.zero, self.zero)
        local, regions, gated, _ = refiner.refine(hidden, self.frame, ids, warp, self.zero, 2)
        new, rows, _, _ = tracker.update(local, regions, gated, 2, 2., 2.)
        self.assertFalse(any(r["persistent_id"] in (0, 1) for r in rows))

    def test_border_holes_are_partitioned_but_invalid(self):
        refiner = AdaptiveRefiner(RefinementConfig(min_flow_fraction=.8))
        refiner.observe(self.frame, self.labels)
        f = self.zero.copy(); f[..., 0] = 2
        b = -f
        warp = warp_persistent_labels(self.labels, f, b)
        local, regions, gated, reasons = refiner.refine(self.frame, self.frame, self.labels, warp, b, 1)
        self.assertFalse(gated.valid[:, :2].any())
        self.assertTrue((local >= 0).all())
        self.assertEqual(local.dtype, np.int32)
        self.assertEqual(sum(r["area_pixels"] for r in regions), local.size)
        for value in np.unique(local):
            self.assertEqual(cv2.connectedComponents((local == value).astype(np.uint8), connectivity=4)[0], 2)

    def test_periodic_refresh_is_recorded_and_repeats(self):
        refiner = AdaptiveRefiner()
        refiner.observe(self.frame, self.labels)
        warp = warp_persistent_labels(self.labels, self.zero, self.zero)
        for index in (5, 10, 15):
            _, _, _, reasons = refiner.refine(self.frame, self.frame, self.labels, warp, self.zero, index)
            self.assertIn("periodic", reasons)

    def test_gradual_change_does_not_reset_birth_anchor(self):
        refiner = AdaptiveRefiner(RefinementConfig(max_pixel_lab_change=100, max_anchor_lab_change=8))
        refiner.observe(self.frame, self.labels)
        anchor = refiner.anchors[0].copy()
        changed = np.full_like(self.frame, 140)
        refiner.observe(changed, self.labels)
        np.testing.assert_array_equal(refiner.anchors[0], anchor)
        warp = warp_persistent_labels(self.labels, self.zero, self.zero)
        _, _, gated, reasons = refiner.refine(self.frame, changed, self.labels, warp, self.zero, 1)
        self.assertFalse(gated.valid.any())
        self.assertIn("area_or_anchor_degradation", reasons)
