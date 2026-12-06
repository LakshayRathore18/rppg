"""Spatial-label invariants and the explicitly selected installed SLIC API."""

import unittest
from unittest.mock import patch

import cv2
import numpy as np

from src.superpixel_segmentation import (
    boundary_mask, boundary_overlay, connected_label_components, id_overlay,
    region_adjacency, region_metadata, segment_frame, validate_segmentation,
)


class SuperpixelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.previous_threads = cv2.getNumThreads()
        cv2.setNumThreads(1)

    @classmethod
    def tearDownClass(cls):
        cv2.setNumThreads(cls.previous_threads)

    def check_result(self, frame, result):
        labels = result.labels
        self.assertEqual(labels.shape, frame.shape[:2])
        self.assertEqual(labels.dtype, np.int32)
        self.assertTrue(np.all(labels >= 0))
        np.testing.assert_array_equal(np.unique(labels), np.arange(len(result.regions)))
        self.assertEqual(sum(region["area_pixels"] for region in result.regions), labels.size)
        self.assertEqual(result.validation["assigned_pixel_percentage"], 100)
        for region in result.regions:
            region_id = region["local_id"]
            ys, xs = np.where(labels == region_id)
            self.assertAlmostEqual(region["centroid_x_pixels"], xs.mean())
            self.assertAlmostEqual(region["centroid_y_pixels"], ys.mean())
            self.assertEqual(region["bbox_x_min_pixels"], xs.min())
            self.assertEqual(region["bbox_x_max_exclusive_pixels"], xs.max() + 1)
            self.assertEqual(region["bbox_y_min_pixels"], ys.min())
            self.assertEqual(region["bbox_y_max_exclusive_pixels"], ys.max() + 1)
            self.assertEqual(cv2.connectedComponents((labels == region_id).astype(np.uint8), connectivity=4)[0], 2)
            np.testing.assert_allclose(
                [region["mean_r_0_255"], region["mean_g_0_255"], region["mean_b_0_255"]],
                frame[ys, xs].mean(axis=0)[::-1])
            self.assertNotIn(region_id, result.adjacency[region_id])
            for neighbour in result.adjacency[region_id]:
                self.assertIn(region_id, result.adjacency[neighbour])

    def test_synthetic_colour_blocks_full_coverage_and_unmodified_input(self):
        frame = np.zeros((96, 128, 3), dtype=np.uint8)
        frame[:48, :64] = (10, 20, 230)
        frame[:48, 64:] = (10, 220, 20)
        frame[48:, :64] = (230, 20, 10)
        frame[48:, 64:] = (180, 180, 180)
        original = frame.copy()
        result = segment_frame(frame, target_count=24)
        self.check_result(frame, result)
        np.testing.assert_array_equal(frame, original)
        self.assertEqual(result.parameters["algorithm_enum"], cv2.ximgproc.SLIC)
        self.assertEqual(result.parameters["region_size_pixels"], 23)

    def test_uniform_image_and_rgb_channel_order(self):
        frame = np.full((64, 64, 3), (10, 20, 200), dtype=np.uint8)
        result = segment_frame(frame, target_count=16)
        self.check_result(frame, result)
        for region in result.regions:
            self.assertEqual([region["mean_r_0_255"], region["mean_g_0_255"], region["mean_b_0_255"]], [200, 20, 10])

    def test_repeatability_in_installed_single_thread_configuration(self):
        frame = np.random.default_rng(47).integers(0, 256, (64, 80, 3), dtype=np.uint8)
        first = segment_frame(frame, target_count=20)
        second = segment_frame(frame, target_count=20)
        np.testing.assert_array_equal(first.labels, second.labels)
        self.assertEqual(first.regions, second.regions)

    def test_explicit_component_split_uses_four_not_eight_connectivity(self):
        original = np.array([[7, 3], [3, 7]], dtype=np.int32)
        labels, handling = connected_label_components(original)
        self.assertEqual(handling["disconnected_labels_before_split"], 2)
        self.assertEqual(handling["regions_added_by_component_split"], 2)
        self.assertEqual(np.unique(labels).size, 4)
        # Each new region must come from exactly one original label.
        for region_id in np.unique(labels):
            self.assertEqual(np.unique(original[labels == region_id]).size, 1)
        frame = np.zeros((2, 2, 3), dtype=np.uint8)
        regions, graph = region_metadata(frame, labels)
        self.assertEqual(validate_segmentation(labels, regions, graph)["disconnected_label_count"], 0)

    def test_id_remapping_preserves_connected_assignments(self):
        original = np.array([[8, 8, 42], [8, 42, 42]], dtype=np.int64)
        labels, handling = connected_label_components(original)
        self.assertEqual(handling["regions_added_by_component_split"], 0)
        np.testing.assert_array_equal(labels == 0, original == 8)
        np.testing.assert_array_equal(labels == 1, original == 42)

    def test_adjacency_exact_shared_edges_and_no_diagonal_only_edges(self):
        labels = np.array([[0, 1], [2, 3]], dtype=np.int32)
        self.assertEqual(region_adjacency(labels), {0: [1, 2], 1: [0, 3], 2: [0, 3], 3: [1, 2]})

    def test_validation_rejects_disconnected_labels_and_bad_graph(self):
        labels = np.array([[0, 1], [1, 0]], dtype=np.int32)
        frame = np.zeros((2, 2, 3), dtype=np.uint8)
        regions, graph = region_metadata(frame, labels)
        with self.assertRaisesRegex(RuntimeError, "validation failed"):
            validate_segmentation(labels, regions, graph)
        labels = np.array([[0, 0], [1, 1]], dtype=np.int32)
        regions, graph = region_metadata(frame, labels)
        graph[0] = []
        with self.assertRaisesRegex(RuntimeError, "validation failed"):
            validate_segmentation(labels, regions, graph)

    def test_overlays_preserve_nonboundary_pixels_and_do_not_modify_source(self):
        frame = np.full((64, 64, 3), (15, 40, 180), dtype=np.uint8)
        original = frame.copy()
        result = segment_frame(frame, target_count=16)
        mask = boundary_mask(result.labels)
        overlay = boundary_overlay(frame, result.labels)
        np.testing.assert_array_equal(overlay[~mask], frame[~mask])
        np.testing.assert_array_equal(overlay[mask], np.tile([0, 255, 0], (mask.sum(), 1)))
        self.assertEqual(id_overlay(frame, result).shape, frame.shape)
        np.testing.assert_array_equal(frame, original)

    def test_invalid_frame_inputs(self):
        for frame in (None, [], np.zeros((0, 10, 3), np.uint8), np.zeros((1, 10, 3), np.uint8),
                      np.zeros((32, 32), np.uint8), np.zeros((32, 32, 4), np.uint8),
                      np.zeros((32, 32, 3), np.float32)):
            with self.subTest(frame_type=type(frame)), self.assertRaises(ValueError):
                segment_frame(frame)

    def test_invalid_parameters(self):
        frame = np.zeros((32, 32, 3), dtype=np.uint8)
        cases = [
            {"target_count": 0}, {"target_count": -1}, {"target_count": 1025},
            {"target_count": 2.5}, {"target_count": True},
            {"compactness": 0}, {"compactness": -10}, {"compactness": float("nan")},
            {"compactness": float("inf")}, {"compactness": "10"}, {"compactness": True},
            {"compactness": 10 + 0j},
            {"iterations": 0}, {"iterations": 1.5}, {"iterations": True},
            {"min_element_size": -1}, {"min_element_size": 101}, {"min_element_size": 25.0},
        ]
        for kwargs in cases:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                segment_frame(frame, **kwargs)
        with self.assertRaisesRegex(ValueError, "larger than a frame dimension"):
            segment_frame(np.zeros((2, 100, 3), np.uint8), target_count=1)

    def test_invalid_label_arrays_and_noncontiguous_metadata(self):
        for labels in (np.zeros((2, 2), float), np.full((2, 2), -1, np.int32), np.zeros((0, 2), np.int32)):
            with self.assertRaises(ValueError):
                connected_label_components(labels)
        with self.assertRaisesRegex(ValueError, "contiguous"):
            region_metadata(np.zeros((2, 2, 3), np.uint8), np.full((2, 2), 4, np.int32))

    def test_api_failure_is_reported_without_algorithm_fallback(self):
        frame = np.zeros((32, 32, 3), dtype=np.uint8)
        with patch("src.superpixel_segmentation.cv2.ximgproc.createSuperpixelSLIC", side_effect=cv2.error("test API failure")) as factory:
            with self.assertRaises(cv2.error):
                segment_frame(frame, target_count=16)
            self.assertEqual(factory.call_count, 1)
            self.assertEqual(factory.call_args.kwargs["algorithm"], cv2.ximgproc.SLIC)


if __name__ == "__main__":
    unittest.main()
