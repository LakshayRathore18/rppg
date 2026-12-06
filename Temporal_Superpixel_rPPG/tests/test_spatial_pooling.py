"""Fixed-seed Stage 13.3 tests for grouping, extraction and failure modes."""

import unittest

import numpy as np

from src.candidate_signals import Extractor, Settings
from src.pulsatility import Config
from src.spatial_pooling import adjacency, contiguous_context, fixed_rgb, leave_group_out, measure, memberships, overlaps


class SpatialPoolingTests(unittest.TestCase):
    def setUp(self):
        self.fps = 30.
        self.time = np.arange(720) / self.fps
        self.pulse = np.sin(2 * np.pi * 1.65 * self.time)
        self.nuisance = np.sin(2 * np.pi * .95 * self.time)
        self.tint = np.array([.45, 1., -.6])
        self.base = np.array([125., 100., 80.])
        self.extractor = Extractor(Settings(self.fps))
        self.spectral = Config(self.fps)

    def candidates(self, rgb):
        return self.extractor.extract(np.arange(len(rgb)), rgb, ["valid"] * len(rgb))[2]

    def scores(self, rgb):
        return {method: measure(signal.values[60:660], 300, self.spectral, .1)[0]
                for method, signal in self.candidates(rgb).items()}

    def test_edges_persistence_order_deduplication_and_missing_neighbors(self):
        grid = np.array([[3, 0, 2], [3, 0, 2], [4, 1, 5]])
        alternate = np.array([[3, 0, 2], [3, 0, 2], [4, 7, 5]])
        ranked = adjacency([grid, alternate, grid], set(range(8)))
        self.assertEqual(ranked[0], [(2, 3, 6), (3, 3, 6), (1, 2, 2)])
        self.assertNotIn(4, [entry[0] for entry in ranked[0]])
        self.assertEqual(ranked[6], [])
        self.assertEqual(ranked, adjacency([alternate, grid, grid], set(reversed(range(8)))))
        triangle = {i: [(j, 3, 2) for j in range(3) if i != j] for i in range(3)}
        links, groups = memberships(triangle)
        self.assertEqual(groups[(0, 1, 2)], [0, 1, 2])
        self.assertIsNone(links[0, 5])
        self.assertIn((0, 3, 1, 1 / 3), list(overlaps(list(groups))))

    def test_gap_context_matching_and_hann_phase(self):
        valid = np.ones(720, dtype=bool)
        valid[[8, 31, 693, 715]] = False
        self.assertEqual(contiguous_context(valid, 60, 660), (32, 693))
        valid[415] = False
        self.assertIsNone(contiguous_context(valid, 60, 660))
        rng = np.random.default_rng(33)
        rgb = self.base + 2 * self.pulse[:, None] * self.tint + rng.normal(0, .15, (720, 3))
        full = self.candidates(rgb)
        cropped = self.candidates(rgb[32:693])
        self.assertEqual(full["chrom"].status[0], "zero_hann_weight")
        self.assertEqual(cropped["chrom"].status[0], "zero_hann_weight")
        self.assertTrue(np.isfinite(cropped["pos"].values[0]))
        np.testing.assert_allclose(cropped["pos"].values[48:613], full["pos"].values[80:645], atol=1e-13)
        self.assertGreater(np.max(np.abs(cropped["chrom"].values[28:628] - full["chrom"].values[60:660])), 1e-6)
        matched, _ = fixed_rgb(rgb[None, 32:693], np.ones((1, 600)))
        np.testing.assert_equal(self.candidates(matched)["chrom"].values, cropped["chrom"].values)
        for method in ("pos", "chrom"):
            self.assertAlmostEqual(self.scores(rgb)[method]["candidate_frequency_hz"], 1.65)

    def test_fixed_weight_rgb_and_full_exclusion(self):
        area = np.array([[1., 3., 5.], [7., 5., 3.]])
        rgb = np.broadcast_to(np.array([[[100., 80., 60.]], [[60., 80., 100.]]]), (2, 3, 3))
        pooled, weights = fixed_rgb(rgb, area)
        np.testing.assert_allclose(weights, [.375, .625])
        np.testing.assert_allclose(pooled, np.tile([75., 80., 85.], (3, 1)))
        self.assertGreater(np.ptp(np.einsum("mt,mtc->tc", area, rgb)[:, 0] / area.sum(axis=0)), 0.)
        prolonged, _ = fixed_rgb(np.tile(rgb, (1, 240, 1)), np.tile(area, (1, 240)))
        for signal in self.candidates(prolonged).values():
            self.assertFalse(np.isfinite(signal.values).any())
        outside_truth = np.broadcast_to([60., 70., 80.], (3, 3))
        area_total = np.array([10., 9., 8.])
        totals = np.einsum("mt,mtc->tc", area, rgb) + outside_truth * (area_total - area.sum(axis=0))[:, None]
        outside = leave_group_out(totals, area_total, rgb, area)
        np.testing.assert_equal(outside[:2], outside_truth[:2])
        self.assertTrue(np.isnan(outside[2]).all())

    def test_independent_noise_vs_coherent_nuisance(self):
        rng = np.random.default_rng(133)
        clean = self.base + 1.8 * self.pulse[:, None] * self.tint
        noisy = clean + rng.normal(0, 2.8, (5, 720, 3))
        pooled, _ = fixed_rgb(noisy, np.ones((5, 600)))
        self.assertLess(np.std(pooled - clean), .55 * np.std(noisy - clean))
        individual = [self.scores(rgb) for rgb in noisy]
        for method, pooled_score in self.scores(pooled).items():
            self.assertAlmostEqual(pooled_score["candidate_frequency_hz"], 1.65)
            self.assertGreater(pooled_score["peak_concentration"],
                               np.median([score[method]["peak_concentration"] for score in individual]))
        nuisance = noisy + 4 * self.nuisance[None, :, None] * self.tint
        pooled, _ = fixed_rgb(nuisance, np.ones((5, 600)))
        for score in self.scores(pooled).values():
            self.assertAlmostEqual(score["candidate_frequency_hz"], .95)

    def test_adjacent_mixed_patches_dilute_and_cancel(self):
        labels = np.array([[1, 0, 2], [3, 0, 4], [3, 0, 4]])
        _, groups = memberships(adjacency([labels] * 3, set(range(5))))
        group = (0, 1, 2, 3, 4)
        self.assertEqual(groups[group], [0])
        rng = np.random.default_rng(13)
        shared = .13 * rng.normal(size=(720, 3))
        pulse = 2.1 * self.pulse[:, None] * self.tint
        nuisance = 1.1 * self.nuisance[:, None] * self.tint
        patches = np.array([self.base + pulse + shared, self.base - pulse + shared,
                            self.base + nuisance + shared, self.base + nuisance + shared,
                            self.base + nuisance + shared])
        pooled, _ = fixed_rgb(patches[list(group)], np.ones((5, 600)))
        for method, score in self.scores(pooled).items():
            self.assertAlmostEqual(self.scores(patches[0])[method]["candidate_frequency_hz"], 1.65)
            self.assertAlmostEqual(score["candidate_frequency_hz"], .95)

    def test_distinct_ranked_peak_grid_and_half_support(self):
        time = self.time[:600]
        values = sum(a * np.sin(2 * np.pi * f * time)
                     for a, f in [(2, 1.15), (1, 1.55), (.6, 2.05), (.3, 2.55)])
        score, peaks = measure(values, 300, self.spectral, .10)
        np.testing.assert_allclose([p["frequency_hz"] for p in peaks], [1.15, 1.55, 2.05])
        self.assertTrue(peaks[0]["dominant"])
        self.assertGreater(score["half_support"], .95)
        self.assertTrue(all(0 < p["relative_band_power"] < 1 for p in peaks))
