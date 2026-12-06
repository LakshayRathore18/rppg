import unittest
from unittest.mock import patch

import numpy as np
from scipy.signal import detrend, periodogram

from src.heart_rate import estimate, paired_comparison, validate_window
from src.pulsatility import Config, Window, features
from stage9 import diagnose_saved_uniform, estimate_windows


FPS = 29.609362
CONFIG = Config(FPS)
COUNT = 592
SPACING = FPS / COUNT
TIMELINE = np.arange(COUNT) / FPS


def sine(hz):
    return np.sin(2 * np.pi * hz * TIMELINE)


class HeartRateTests(unittest.TestCase):
    def test_bin_aligned_and_off_bin_frequency(self):
        for offset in (0, .33):
            signal = sine((26 + offset) * SPACING)
            result, _, peaks = estimate(signal, CONFIG)
            self.assertEqual(result["estimate_status"], "valid_estimate")
            self.assertAlmostEqual(result["peak_hz"], 26 * SPACING)
            self.assertAlmostEqual(result["candidate_bpm"], 60 * 26 * SPACING)
            self.assertAlmostEqual(60 * SPACING, 3.001, places=3)
            self.assertEqual(sum(peak["dominant"] for peak in peaks), 1)

    def test_shared_stage6_and_direct_psd_agree(self):
        signal = sine(1.25) + .22 * sine(1.72) + .003 * np.arange(COUNT)
        estimate9, spectrum9, _ = estimate(signal, CONFIG)
        evidence6, spectrum6 = features(signal, COUNT // 2, CONFIG)
        for observed, existing in zip(spectrum9, spectrum6, strict=True):
            np.testing.assert_array_equal(observed, existing)
        direct = periodogram(detrend(signal, type="linear"), fs=FPS, window="hann", detrend=False,
                             scaling="density", nfft=COUNT, return_onesided=True)
        for observed, recomputed in zip(spectrum9, direct, strict=True):
            np.testing.assert_array_equal(observed, recomputed)
        self.assertEqual(estimate9["peak_concentration"], evidence6["peak_concentration"])
        self.assertEqual(estimate9["periodicity_correlation"], evidence6["periodicity_correlation"])

    def test_constant_near_zero_and_nonfinite(self):
        fixtures = ((np.ones(COUNT), "constant_or_degenerate"),
                    (1e-14 * sine(1.25), "constant_or_degenerate"),
                    (np.full(COUNT, np.nan), "nonfinite_samples"),
                    (np.full(COUNT, np.inf), "nonfinite_samples"))
        for waveform, reason in fixtures:
            result, spectrum, peaks = estimate(waveform, CONFIG)
            self.assertEqual(result["estimate_status"], "unresolved_spectrum")
            self.assertEqual(result["estimate_reason"], reason)
            self.assertIsNone(result["candidate_bpm"])
            self.assertIsNone(spectrum)
            self.assertFalse(peaks)

    def test_harmonic_ambiguity_preserves_dominant_bin(self):
        signal = sine(25 * SPACING) + .75 * sine(50 * SPACING)
        result, _, peaks = estimate(signal, CONFIG)
        self.assertEqual(result["confidence_flag"], "low_confidence_harmonic_ambiguity")
        self.assertTrue(result["harmonic_ambiguous"])
        self.assertAlmostEqual(result["peak_hz"], 25 * SPACING)
        self.assertAlmostEqual(result["harmonic_competitor_hz"], 50 * SPACING)
        self.assertEqual(sum(p["harmonic_competitor"] for p in peaks), 1)

    def test_ties_are_unresolved_and_ordered(self):
        frequency = np.linspace(0, 4, 41)
        power = np.full(len(frequency), .01)
        power[[13, 18]] = 1.
        with patch("src.pulsatility._spectrum", return_value=("valid", (sine(1.25), frequency, power))):
            result, _, peaks = estimate(sine(1.25), CONFIG)
        self.assertEqual(result["estimate_reason"], "unresolved_tied_dominant_bins")
        self.assertEqual(result["tied_dominant_bin_count"], 2)
        self.assertEqual([p["frequency_hz"] for p in peaks if p["tied_for_maximum"]], [1.3, 1.8])
        self.assertIsNone(result["peak_hz"])

    def test_edge_low_power_and_no_peak_have_explicit_reasons(self):
        first_in_band = np.ceil(CONFIG.low_hz / SPACING) * SPACING
        self.assertEqual(estimate(sine(first_in_band), CONFIG)[0]["estimate_reason"], "unresolved_band_edge")
        low_power = estimate(sine(5.), Config(FPS, band_fraction_floor=.001))[0]
        self.assertEqual(low_power["estimate_reason"], "near_zero_band_power")
        with patch("src.pulsatility.find_peaks", return_value=(np.array([], dtype=int), {})):
            result, _, _ = estimate(sine(1.25), CONFIG)
        self.assertEqual(result["estimate_reason"], "unresolved_local_peak")
        self.assertIsNone(result["candidate_bpm"])

    def test_exact_frame_and_timestamp_validation(self):
        window = Window(0, 0., 20., 0, 3)
        clock = {i: (i / FPS, i / FPS) for i in range(3)}
        rows = [dict(frame_index=i, decoder_timestamp_seconds=clock[i][0], nominal_timestamp_seconds=clock[i][1],
                     valid=True, status="valid", reason=None, primary_value=float(i)) for i in range(3)]
        np.testing.assert_array_equal(validate_window(window, rows, clock, "valid", None), [0., 1., 2.])
        fixtures = (rows[:-1], [rows[0], rows[0], rows[2]], rows[::-1],
                    [rows[0], rows[1] | {"nominal_timestamp_seconds": .05}, rows[2]],
                    [rows[0], rows[1] | {"primary_value": None}, rows[2]],
                    [rows[0], rows[1] | {"primary_value": np.nan}, rows[2]])
        for invalid in fixtures:
            with self.assertRaises(ValueError):
                validate_window(window, invalid, clock, "valid", None)
        abstained = [row | dict(valid=False, status="selection_rejected", reason="stage7_abstained",
                                primary_value=None) for row in rows]
        self.assertIsNone(validate_window(window, abstained, clock, "selection_rejected", "stage7_abstained"))
        with self.assertRaises(ValueError):
            validate_window(window, abstained, clock, "selection_rejected", "wrong_reason")

    def test_synthetic_smoke(self):
        windows = [Window(0, 0., 20., 0, COUNT), Window(1, 10., 30., 296, 296 + COUNT),
                   Window(2, 20., 40., 593, 593 + COUNT)]
        left, right = sine(25 * SPACING), sine(32 * SPACING)
        decisions, waveforms, grouped = {}, {}, {}
        for w in windows:
            for method in ("pos", "chrom"):
                for pop in ("native", "paired"):
                    identity = w.index, method, pop
                    ok = w.index == 2 or (w.index == 0 and (method, pop) == ("pos", "native"))
                    waveform = (left if method == "pos" else right) if ok else None
                    status = "valid" if ok else ("algorithmically_unavailable" if w.index == 0 else "selection_rejected")
                    decisions[identity] = dict(
                        window_index=w.index, method=method, population=pop, fusion_status=status,
                        fusion_reason=None if ok else "frozen_abstention", valid_samples=w.count if ok else 0,
                    )
                    waveforms[identity] = waveform
                    grouped[identity] = [{"uniform_value": v} for v in (right if method == "pos" else left)]
        estimates, _, _ = estimate_windows(windows, decisions, waveforms, CONFIG, "synthetic")
        paired = paired_comparison(windows, estimates, (1, 2))
        self.assertEqual(len(estimates), 12)
        self.assertEqual(sum(row["candidate_bpm"] is not None for row in estimates), 5)
        self.assertEqual(paired[0]["common_valid_waveform_samples"], 0)
        self.assertIsNone(paired[0]["absolute_bpm_difference"])
        self.assertEqual(paired[1]["common_valid_waveform_samples"], COUNT)
        self.assertAlmostEqual(paired[1]["absolute_bpm_difference"], 7 * SPACING * 60)
        self.assertEqual(estimates[8]["candidate_bpm"], estimates[9]["candidate_bpm"])
        scores_before = [row["candidate_bpm"] for row in estimates]
        diagnostic = diagnose_saved_uniform(grouped, estimates, CONFIG)
        self.assertEqual(scores_before, [row["candidate_bpm"] for row in estimates])
        self.assertTrue(all(row["quality_candidate_bpm"] != row["uniform_candidate_bpm"] for row in diagnostic))


if __name__ == "__main__":
    unittest.main()
