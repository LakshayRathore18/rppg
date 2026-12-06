"""Deterministic Stage 13.6 controls and arithmetic regressions."""

import unittest

import numpy as np

from src.candidate_signals import Extractor, Settings, runs
from src.pulsatility import Config
from src.tracklet_spectra import (GRID, anchors, combine, extract, intervals, pool_anchor,
                                  shared_interior, spectrum)


FPS = 30
CFG = Config(fps=FPS)


def wave(frequency, frames, phase=0, scale=1):
    return scale * np.sin(2*np.pi*frequency*np.arange(frames)/FPS + phase)


def controls():
    n = 120
    rng = np.random.default_rng(136)
    noise = rng.normal(0, .05, (5, n))
    nuisance = wave(2.25, n)
    pulse = np.stack([wave(1.25, n, scale=.05) for _ in range(5)]) + noise * .25
    polarity = np.stack([wave(1.25, n, i*.7, -.05 if i % 2 else .05) for i in range(5)]) + noise*.25
    empty = np.zeros((5, n))
    fixtures = {
        "fragmented": (pulse, nuisance, 75.),
        "phase_polarity": (polarity, nuisance, 75.),
        "periodic_nuisance_with_pulse": (pulse + nuisance, nuisance, 75.),
        "periodic_nuisance_pulse_free": (np.tile(nuisance, (5, 1)), nuisance, None),
        "constant": (empty+2, np.ones(n)*2, None),
        "numerical_noise": (noise * 1e-13, noise[0] * 1e-13, None),
        "white_noise": (noise, noise[0], None),
        "illumination": (np.tile(wave(1.5, n), (5, 1)), wave(1.5, n), None),
        "band_edge": (np.tile(wave(.73, n), (5, 1)), wave(.73, n), 43.8),
        "changing_rate": (np.stack([wave(f, n) for f in (1.25, 1.25, 1.75, 1.75, 2.)]),
                          wave(2.25, n), None),
    }
    table, spectra = [], {}
    for name, (short, background, target) in fixtures.items():
        for branch in ("T-long", "T-all", "T-new"):
            accepted = {}
            for j, values in enumerate(short):
                left, stop = j*n, (j+1)*n
                long_ids = [(i, background, False) for i in range(2)]
                short_ids = [(i+10+10*j, values, True) for i in range(8)]
                members = (long_ids if branch == "T-long" else short_ids if branch == "T-new" else
                           long_ids + short_ids)
                local = {}
                for pid, waveform, added in members:
                    _, psd = spectrum(waveform, CFG)
                    if psd is not None:
                        local[pid] = psd, left, stop, added
                segment = pool_anchor(local, 5*n, "equal")
                if segment is not None:
                    accepted[j] = segment
            decision, power, _ = combine(accepted, np.full(5*n, 1/FPS), 20)
            expected_null = name in ("periodic_nuisance_pulse_free", "constant", "numerical_noise",
                                     "white_noise", "illumination")
            table.append(dict(fixture=name, branch=branch, target_bpm=target, pulse_free=expected_null,
                              false_positive=expected_null and decision["predicted_bpm"] is not None,
                              **decision))
            if power is not None:
                spectra[f"{name}_{branch}"] = power
    return table, spectra


class TrackletTests(unittest.TestCase):
    def test_half_open_anchors_and_frame_exposure(self):
        clock = np.arange(601)/FPS
        schedule = list(anchors(clock, 0))
        self.assertIn((8, 4, 120, 360), schedule)
        self.assertIn((4, 16, 480, 600), schedule)
        self.assertAlmostEqual(intervals(clock, 0, 120, 0, 3.99).sum(), 3.99)

    def test_probability_mass_resolution_and_invariant_polarity(self):
        _, short = spectrum(wave(1.25, 120), CFG)
        _, long = spectrum(-wave(1.25, 240), CFG)
        self.assertEqual((short.spacing, long.spacing), (.25, .125))
        for result in (short, long):
            self.assertAlmostEqual(result.mass.sum(), 1)
            self.assertAlmostEqual(result.common.sum(), 1)
            self.assertTrue((result.common >= 0).all())
            self.assertTrue((result.common[GRID < result.frequency[0]] == 0).all())
            self.assertAlmostEqual(result.peak["predicted_bpm"], 75)

    def test_rgb_gap_and_chrom_endpoint_loss_are_preserved(self):
        frames = np.arange(300)
        signal = wave(1.2, len(frames))
        rgb = 100 + signal[:, None] * [1, -2, 3]
        rgb[150] = np.nan
        extracted = extract(Extractor(Settings(fps=FPS)), frames, rgb, CFG)
        self.assertEqual(len(runs(frames, np.isfinite(rgb[:, 0]))), 2)
        for _, filtered, _ in extracted.values():
            self.assertTrue(np.isnan(filtered[150]))
        chrom, _, _ = extracted["chrom"]
        self.assertEqual(chrom.status[0], "zero_hann_weight")
        self.assertEqual(chrom.status[149], "tail_without_complete_window")
        selected, supported = shared_interior(extracted, 115, 185, 56)
        self.assertFalse(supported)
        self.assertTrue(selected.stop <= 150 or selected.start > 150)

    def test_noise_floor_constant_and_edge(self):
        for values in (np.ones(120), wave(1.25, 120, scale=1e-14)):
            self.assertIsNone(spectrum(values, CFG)[1])
        _, edge = spectrum(wave(.73, 120), CFG)
        self.assertEqual(edge.peak["reason"], "band_edge")

    def test_overlap_split_order_duplicate_and_coverage(self):
        _, psd = spectrum(wave(1.25, 120), CFG)
        left = {1: (psd, 0, 3, False), 2: (psd, 0, 3, True)}
        right = {1: (psd, 2, 4, False), 2: (psd, 2, 4, True)}
        a, b = (pool_anchor(items, 4, "equal") for items in (left, right))
        result, aggregate, weights = combine({0: a, 2: b}, np.ones(4), 4)
        self.assertEqual(weights, {0: .625, 2: .375})
        self.assertAlmostEqual(aggregate[0].sum(), 1)
        self.assertAlmostEqual(result["added_weight"], .5)
        self.assertAlmostEqual(result["effective_ids"], 2)
        duplicates = dict((1, left[1]) for _ in range(3))
        self.assertIsNone(pool_anchor(duplicates, 4, "equal"))
        reverse = pool_anchor(dict(reversed(list(left.items()))), 4, "equal")
        np.testing.assert_array_equal(reverse["total"], a["total"])
        blocked, _, _ = combine({0: a}, np.ones(4), 6)
        self.assertEqual(blocked["reason"], "below_60_percent_target_support")
        b["frame_seconds"] = np.array([0., 0., 1., .5])
        split, _, weights = combine({2: b, 0: a}, np.ones(4), 4)
        self.assertAlmostEqual(split["coverage"], .875)
        self.assertAlmostEqual(weights[2], 1/3.5)

    def test_distinct_ids_per_supported_interval_and_weight_bounds(self):
        _, p = spectrum(wave(1.25, 120), CFG)
        _, q = spectrum(wave(2.25, 120), CFG)
        items = {8: (p, 0, 3, False), 2: (q, 2, 4, True)}
        pooled = pool_anchor(items, 4, "bounded")
        np.testing.assert_array_equal(pooled["support"], [False, False, True, False])
        weight = list(pooled["weights"].values())
        self.assertLessEqual(max(weight)/min(weight), 2)

    def test_fragmentation_gain_and_recorded_false_positives(self):
        table, _ = controls()
        by_key = {(r["fixture"], r["branch"]): r for r in table}
        for fixture in ("fragmented", "phase_polarity"):
            self.assertAlmostEqual(by_key[fixture, "T-all"]["predicted_bpm"], 75)
            self.assertAlmostEqual(by_key[fixture, "T-long"]["predicted_bpm"], 135)
        for fixture in ("periodic_nuisance_pulse_free", "illumination"):
            self.assertTrue(by_key[fixture, "T-all"]["false_positive"])
        self.assertIsNone(by_key["constant", "T-all"]["predicted_bpm"])


if __name__ == "__main__":
    unittest.main()
