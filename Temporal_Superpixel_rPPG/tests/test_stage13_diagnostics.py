"""Synthetic verification of the Stage 13.1 diagnostics."""

import unittest

import numpy as np
from scipy import signal

from src import stage13_diagnostics as diag


class DiagnosticsTests(unittest.TestCase):
    def test_partition_and_leave_one_out(self):
        first = np.array([[150., 60., 30.], [60., 30., 0.]])
        second = np.array([[20., 30., 40.], [50., 90., 10.]])
        areas = np.array([2, 4])
        scene = np.array([diag.area_weighted_rgb(np.array([area, 6 - area]), np.stack([a, b]), 6)
                          for area, a, b in zip(areas, first, second, strict=True)])
        np.testing.assert_allclose(diag.leave_one_out_rgb(scene, first, areas, 6), second, atol=1e-12)
        with self.assertRaises(ValueError):
            diag.area_weighted_rgb(np.array([2, 3]), first, 6)

    def test_multi_segment_coherence_and_missingness(self):
        fps = 30
        t = np.arange(600) / fps
        tone = np.sin(2 * np.pi * 1.5 * t)
        shifted = np.cos(2 * np.pi * 1.5 * t)
        coupled = diag.coupling(tone, shifted, fps, 1.5)
        self.assertEqual(coupled["welch_segments"], 9)
        self.assertEqual(coupled["coherence_resolution_hz"], .25)
        self.assertGreater(coupled["coherence"], .99)
        self.assertLess(abs(coupled["pearson_detrended"]), .01)
        rng = np.random.default_rng(220)
        self.assertLess(diag.coupling(tone, rng.normal(size=len(t)), fps, 1.5)["coherence"], .5)
        mixed = .3 * tone + rng.normal(size=len(t))
        frequency, expected = signal.coherence(tone, mixed, fs=fps, window="hann", nperseg=120,
                                                noverlap=60, detrend="linear")
        self.assertAlmostEqual(diag.coupling(tone, mixed, fps, 1.5)["coherence"],
                               expected[np.argmin(abs(frequency - 1.5))], places=12)
        self.assertIsNone(diag.coupling(tone[:120], shifted[:120], fps, 1.5)["coherence"])
        shifted[30] = np.nan
        self.assertIsNone(diag.coupling(tone, shifted, fps, 1.5)["coherence"])

    def test_spectral_and_rgb_relationships(self):
        fps = 30
        t = np.arange(600) / fps
        theta = 2 * np.pi * 1.5 * t
        red, green, blue = np.sin(theta), 2 * np.cos(theta), np.sin(theta)
        features = diag.rgb_features(100 + np.column_stack([red, green, blue]), fps, 1.5)
        self.assertAlmostEqual(features["g_relative_target_power"], 2 / 3, places=4)
        self.assertAlmostEqual(features["rg_phase_radians"], -np.pi / 2, places=4)
        self.assertAlmostEqual(features["rb_correlation"], 1)
        self.assertEqual(features["valid_samples"], 600)
        freq, psd = diag.spectrum(green, fps)
        expected_frequency, expected_power = signal.periodogram(green, fs=fps, window="hann", detrend="linear")
        np.testing.assert_allclose(freq, expected_frequency, atol=1e-12)
        np.testing.assert_allclose(psd, expected_power, atol=1e-12)
        out = diag.spectral_summary(freq, psd, 1.5)
        self.assertAlmostEqual(out["peak_hz"], 1.5)
        self.assertGreater(out["target_band_fraction"], .99)
        self.assertEqual(len(diag.spectrum(np.ones(20), fps)[0]), 0)

    def test_gate_counts_and_oracle_denominators(self):
        rows = [{"rejection_reasons": item} for item in
                ("periodicity_unavailable", "periodicity_below_minimum|half_difference_above_maximum",
                 "half_difference_above_maximum", "")]
        counts = {row["gate"]: row for row in diag.gate_counts(rows)}
        periodicity = counts["periodicity_below_minimum"]
        self.assertEqual((periodicity["evaluated"], periodicity["failed_independent"],
                          periodicity["failed_sequential"], periodicity["multiple"]), (3, 1, 1, 1))
        half = counts["half_difference_above_maximum"]
        self.assertEqual((half["failed_independent"], half["failed_sequential"], half["exclusive"]), (2, 1, 1))
        self.assertEqual(half["remaining_sequential"], 1)
        samples = [{"candidate_bpm": v} for v in (None, 60, 63, 65, 70, 71)]
        oracle = diag.oracle_counts(samples, 60)
        self.assertEqual((oracle["eligible"], oracle["resolved"], oracle["evaluated"]), (6, 5, 5))
        self.assertEqual([oracle[f"within_{n}_bpm"] for n in (3, 5, 10)], [2, 3, 4])
        strict = diag.oracle_counts(samples, None)
        self.assertEqual(strict["evaluated"], 0)
        self.assertIsNone(strict["within_5_bpm"])
