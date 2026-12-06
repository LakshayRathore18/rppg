import unittest
from unittest.mock import patch

import cv2
import numpy as np

from src.colour_grouping import group_traces, verify_clock
from src.spatial_rgb import RGB_ATOL, extract_frame, partition_overlap
from src.superpixel_segmentation import connected_label_components


class SpatialRGBTests(unittest.TestCase):
    def test_native_reduction_deterministic_without_flow(self):
        image = np.random.default_rng(403).integers(0, 256, size=(72, 96, 3), dtype=np.uint8)
        with patch.object(cv2, "calcOpticalFlowFarneback", side_effect=AssertionError("Unexpected flow")):
            first, second = extract_frame(image), extract_frame(image)
        labels, areas, rgb, error = first
        self.assertEqual(areas.sum(), 72 * 96)
        self.assertLessEqual(error, RGB_ATOL)
        for a, b in zip(first[:3], second[:3], strict=True):
            np.testing.assert_array_equal(a, b)
        for i, mean in enumerate(rgb):
            np.testing.assert_allclose(mean, image[labels == i].mean(axis=0)[::-1], atol=RGB_ATOL, rtol=0)

    def test_partitions_respect_components_and_ignore_renaming(self):
        original = np.array([[2, 9, 9], [9, 2, 9], [9, 9, 9]], dtype=np.int32)
        components, info = connected_label_components(original)
        self.assertEqual(info["regions_added_by_component_split"], 1)
        self.assertEqual(partition_overlap(components, 10 + 5 * components), (True, 1., 1.))
        exact, forward, reverse = partition_overlap(components, original)
        self.assertFalse(exact)
        self.assertNotEqual(forward, reverse)

    def test_calibration_order_and_native_clock(self):
        time = np.arange(120) / 29.5
        clock = np.column_stack((time, time))
        verify_clock(clock, 29.5, len(time))
        gap = clock.copy()
        gap[65:, 0] += .5
        with self.assertRaisesRegex(ValueError, "Irregular"):
            verify_clock(gap, 29.5, len(time))
        rgb = np.array([[180., 90., 100.], [70., 90., 190.], [120., 150., 80.]])
        areas = np.array([30., 30., 40.])
        forward = group_traces([(rgb, areas)] * len(time), clock, 100)
        reverse = group_traces([(rgb[::-1], areas[::-1])] * len(time), clock, 100)
        self.assertEqual(forward[1], 59)
        np.testing.assert_array_equal(forward[0], reverse[0])
        for branch in forward[2]:
            for a, b in zip(forward[2][branch], reverse[2][branch], strict=True):
                np.testing.assert_array_equal(a, b)


