"""Deterministic score-level verification on hand-specified spectra and Fourier coefficients."""

import unittest

import numpy as np

from src.tracklet_spectra import GRID, Spectrum, peaks
from src.v2_04_selection import Group, components, grid_index, score_window, select


FREQUENCY = np.array([.8, 1., 1.3, 1.6, 2., 2.2])


def spectrum(mass):
    power = np.array(mass, dtype=float)
    return Spectrum(FREQUENCY, power, np.zeros_like(GRID), .05, 0., peaks(FREQUENCY, power), 1.)


def group(full, first, second, area=False):
    psd = spectrum(full)
    result = Group(psd, slice(0, 600), "valid_psd", (spectrum(first), spectrum(second)), ("valid", "valid"))
    if area:
        result.area_fft = np.array([0., 1., 0., 0., 0., 0.])
        result.pulse_fft = result.area_fft.copy()
    return result


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.full = [.025, .5, .025, .025, .4, .025]
        self.stable = [0., .2, 0., 0., .8, 0.]
        self.unstable = [0., 0., 0., 0., 1., 0.]
        self.aggregate = np.interp(GRID, FREQUENCY, self.full, left=0, right=0)
        self.rate = peaks(GRID, self.aggregate) | dict(
            coverage=1., group_weights={0: .5, 1: .5}, effective_groups=2)

    def test_formula_and_area(self):
        data = group(self.full, self.stable, self.stable, area=True)
        result = components(data, .5, 1.)
        self.assertAlmostEqual(result["persistence"], .2)
        self.assertEqual(result["area_association"], 1.)
        self.assertAlmostEqual(result["s1"], .5 * .5 * .6)
        self.assertAlmostEqual(result["s2"], result["s1"] * .5)
        result = components(data, .5, 2.)
        self.assertIsNone(result["area_association"])
        self.assertEqual(result["s1"], result["s2"])

    def test_stable_secondary_and_permutation(self):
        evidence = {g: group(self.full, self.stable, self.unstable) for g in (0, 1)}
        rates, rows = score_window(self.rate, [self.aggregate], evidence)
        self.assertEqual(rates["S0"]["predicted_bpm"], 60.)
        self.assertEqual(rates["S1"]["predicted_bpm"], 120.)
        self.assertEqual((rates, rows), score_window(self.rate, [self.aggregate], dict(reversed(list(evidence.items())))))

    def test_area_correlated_nuisance_and_constant_area(self):
        evidence = {g: group(self.full, self.stable, self.stable, area=True) for g in (0, 1)}
        low_persistence = [0., .5, 0., 0., .5, 0.]
        for data in evidence.values():
            data.halves = (spectrum(low_persistence), spectrum(low_persistence))
        rates, _ = score_window(self.rate, [self.aggregate], evidence)
        self.assertEqual(rates["S1"]["predicted_bpm"], 60.)
        self.assertEqual(rates["S2"]["predicted_bpm"], 120.)
        for data in evidence.values():
            data.area_fft = None
        rates, _ = score_window(self.rate, [self.aggregate], evidence)
        self.assertEqual(rates["S1"], rates["S2"])

    def test_tie_and_grid_rounding(self):
        self.assertEqual(grid_index((GRID[10] + GRID[11]) / 2), 10)
        values = [dict(frequency_hz=f, s1=.25) for f in (1., 1.05)]
        self.assertEqual(select(values, "S1")["reason"], "tied_candidate_scores")

    def test_missing_half_and_invalid_group(self):
        data = group(self.full, self.stable, self.stable)
        data.halves = (data.halves[0], None)
        self.assertEqual(components(data, .5, 1.)["persistence"], 0.)
        invalid = Group(None, slice(0, 0), "incomplete_anchor_rgb")
        evidence = {0: data, 1: data, 2: invalid}
        rates, rows = score_window(self.rate, [self.aggregate], evidence)
        self.assertEqual(rates["S1"]["reason"], "all_persistence_unavailable")
        self.assertTrue(all(2 not in row["components"] for row in rows))
        rates, rows = score_window(dict(reason="fewer_than_two_eligible_groups"), None, {})
        self.assertEqual(rates["S2"]["reason"], "fewer_than_two_eligible_groups")
        self.assertEqual(rows, [])


if __name__ == "__main__":
    unittest.main()
