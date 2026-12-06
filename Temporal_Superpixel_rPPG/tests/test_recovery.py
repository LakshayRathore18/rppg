import unittest

import numpy as np

from src.candidate_signals import Extractor, Settings
from src.heart_rate import estimate
from src.pulsatility import Config, features, plan_windows
from src.recovery import asf, asf_block, candidate, combine, harmonic_score, postfilter, psd_rate, weight_vector
from src.region_selection import SelectionConfig, score, select


class RecoveryControls(unittest.TestCase):
    def setUp(self):
        self.config = Config(fps=32.)
        self.t = np.arange(640) / 32
        self.rng = np.random.default_rng(134)
        self.tie = 1e-12

    def tone(self, hz):
        return np.sin(2 * np.pi * hz * self.t)

    def item(self, trace):
        _, spec, _, got = candidate(trace, self.config, self.tie, 1e-10)
        return (spec, *got) if got is not None else None

    def test_asf_roundtrip_and_amplitude_conjugacy(self):
        t = self.t[:128]
        pulse = np.sin(2 * np.pi * 1.25 * t)
        artifact = np.sin(2 * np.pi * 2.5 * t)
        block = (1 + .001 * pulse[:, None] * [1, 2, 3] + .02 * artifact[:, None]) * [120, 90, 65]
        np.testing.assert_allclose(asf_block(block, np.inf), block, atol=5e-14, rtol=0)
        actual = asf_block(block)
        before = np.fft.rfft(block, axis=0)
        after = np.fft.rfft(actual, axis=0)
        np.testing.assert_allclose(after[0], before[0], rtol=1e-14)
        np.testing.assert_allclose(after[5], before[5], atol=1e-12)
        np.testing.assert_allclose(after[10] / before[10], .01, atol=1e-13)
        constant = np.full((128, 3), 100.)
        np.testing.assert_array_equal(asf_block(constant), constant)
        print("ASF block artifact amplitude ratio=0.01, weak pulse/DC preserved", flush=True)

    def test_rgb_controls(self):
        extractor = Extractor(Settings(fps=32.))
        pulse = self.tone(1.25)[:, None] * [.0006, .0017, .0003]
        intensity = self.tone(2.5)[:, None] * np.ones(3) * .025
        colored = intensity * [1, .85, 1.12]
        same = self.tone(1.25)[:, None] * [.025, .02125, .028]
        n = len(self.t)
        results = {}
        for case, modulation, scale in (("weak + noise", pulse, .003), ("shared adjacent pulse", pulse, .0001),
                ("pure common-mode + noise", intensity, .00001), ("common-mode with chromatic leakage", colored, .0001),
                ("pulse and stronger artifact", pulse + colored, .0001), ("same-frequency mixture", pulse + same, .0001)):
            for branch in ("F0", "F1", "A"):
                by_method = {"pos": {}, "chrom": {}}
                rows = {"pos": [], "chrom": []}
                for pid in range(5):
                    noise = np.random.default_rng(100 + pid).normal(0, scale, (n, 3))
                    rgb = (1 + modulation + noise) * [120, 90, 65]
                    if branch == "A":
                        rgb, _ = asf(rgb)
                    _, _, signals = extractor.extract(np.arange(n), rgb, np.full(n, "valid"))
                    for method, output in signals.items():
                        values = output.values
                        if branch != "F0":
                            values, _ = postfilter(values, self.config)
                        values = values[32:-32]
                        item = self.item(values)
                        if item is not None:
                            by_method[method][pid] = item
                        measure, _ = features(values, len(values) // 2, self.config)
                        rows[method].append(score(measure | dict(persistent_id=pid, area_step_count=1,
                            area_step_gt25_fraction=0., confidence_count=1, confidence_mean=1.), SelectionConfig()))
                for method, items in by_method.items():
                    h = {mode: combine(items, mode, self.config, self.tie)[0]["candidate_bpm"]
                         for mode in ("H1", "H2", "H3")}
                    results[case, branch, method] = h
                    _, v1 = select(rows[method], SelectionConfig())
                    print(case, branch, method, "V1 gates", sum(r["gate_pass"] for r in rows[method]),
                          "selected", len(v1["selected_ids"]), "H-BPM", h, flush=True)
        for case in ("weak + noise", "shared adjacent pulse"):
            for method in ("pos", "chrom"):
                self.assertAlmostEqual(results[case, "F1", method]["H3"], 75., delta=4.)
        self.assertAlmostEqual(results["same-frequency mixture", "F1", "pos"]["H3"], 75., delta=4.)

    def test_band_limited_noise_and_edge_trend(self):
        correlations = []
        accepts = []
        for _ in range(24):
            noise = self.rng.normal(size=len(self.t))
            filtered, _ = postfilter(noise, self.config)
            raw = estimate(noise, self.config)[0]
            smooth = estimate(filtered, self.config)[0]
            if raw["periodicity_correlation"] is not None and smooth["periodicity_correlation"] is not None:
                correlations.append((raw["periodicity_correlation"], smooth["periodicity_correlation"]))
            if smooth["candidate_bpm"] is not None:
                accepts.append(round(smooth["candidate_bpm"], 2))
        print("Broadband vs filtered-noise median autocorrelation", np.median(correlations, axis=0),
              "resolved", len(accepts), "frequencies BPM", accepts, flush=True)
        self.assertGreater(len(accepts), 0)
        trend = 5 * self.t + 2 * self.tone(.55) + .05 * self.tone(1.25)
        filtered, _ = postfilter(trend, self.config)
        for trace in (trend, filtered):
            measurement = estimate(trace, self.config)[0]
            print("Edge trend", measurement["spectral_status"], measurement["candidate_bpm"], flush=True)

    def test_gap_short_runs_and_exact_clock(self):
        trace = self.tone(1.25)
        trace[100:110] = np.nan
        trace[-20:] = np.nan
        trace[-28:-20] = 123
        filtered, distances = postfilter(trace, self.config)
        np.testing.assert_array_equal(filtered, postfilter(trace, self.config)[0])
        self.assertTrue(np.isnan(filtered[100:110]).all())
        self.assertEqual(distances[110], 0)
        broken = trace.copy()
        broken[-29] = np.nan
        self.assertTrue(np.isnan(postfilter(broken, self.config)[0][-28:]).all())
        result, blocks = asf(np.column_stack([100 + trace] * 3))
        self.assertTrue(np.isnan(result[:110]).all())
        self.assertEqual(blocks[110], 1)
        times = np.arange(1000) / 32
        windows, _, _ = plan_windows(np.arange(len(times)), times, times, self.config, anchor_seconds=1.)
        self.assertEqual((windows[0].first_frame, windows[0].stop_frame), (32, 672))
        np.testing.assert_array_equal(times[32:672], 1 + self.t)

    def test_polarity_floor_harmonic_ties_and_psd_equivalence(self):
        pulse = self.tone(1.25)
        a, b = self.item(pulse), self.item(-pulse)
        canceled = combine({1: a, 2: b}, "H1", self.config, self.tie)
        self.assertIsNone(canceled[0]["candidate_bpm"])
        self.assertAlmostEqual(np.max(np.abs(canceled[1])), 0., places=15)
        rate, wave, spectrum, peaks, weights = combine({2: b, 1: a}, "H3", self.config, self.tie)
        self.assertEqual(rate["candidate_bpm"], 75.)
        self.assertIsNone(wave)
        np.testing.assert_array_equal(spectrum[1], combine({1: a, 2: b}, "H3", self.config, self.tie)[2][1])
        self.assertEqual(weights, {1: .5, 2: .5})
        self.assertTrue(peaks[0]["dominant"])
        self.assertIsNone(combine({1: a}, "H1", self.config, self.tie)[0]["candidate_bpm"])
        self.assertIsNone(self.item(np.ones(len(pulse))))
        self.assertFalse(self.item(self.tone(2.25))[2]["harmonic_available"])
        harmonic = estimate(pulse * .55 + self.tone(2.5), self.config)[0]
        self.assertEqual(harmonic["candidate_bpm"], 150.)
        self.assertTrue(harmonic["harmonic_ambiguous"])
        freq = np.arange(14, 71) / 20
        for index, expected in ((0, "unresolved_band_edge"), (10, "unresolved_tied_dominant_bins")):
            power = np.zeros(len(freq))
            power[index] = 1
            if index:
                power[20] = 1
            self.assertEqual(psd_rate(freq, power, self.config, self.tie)[0]["spectral_status"], expected)
        power[:] = 0
        power[10] = 1
        self.assertTrue(harmonic_score(freq, power, freq[10], self.config)["floor_saturated"])
        scores = [{"log_ratio": -27.}, {"log_ratio": 27.}]
        self.assertLess(weight_vector(scores, 10)[0], weight_vector(scores, 1)[0])
        print("Opposite polarity H1 cancels, H3 resolves 75 BPM; dominant harmonic retained at 150 BPM", flush=True)
