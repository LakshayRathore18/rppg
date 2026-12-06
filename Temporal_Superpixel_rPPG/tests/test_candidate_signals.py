"""Stage 5 synthetic checks with independent direct-formula reconstructions."""

import unittest

import numpy as np
from scipy.signal import butter, filtfilt

from src.candidate_signals import Extractor, Settings, check_timing, chrom_projection, pos_projection
from stage5 import SavedStream, availability, summarize


class CandidateSignalsTest(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(30)
        self.extractor = Extractor(self.settings)
        self.frames = np.arange(720)

    def pulse_rgb(self):
        time = self.frames / self.settings.fps
        pulse = np.sin(2 * np.pi * 1.25 * time)
        lights = 1 + 0.1 * np.sin(2 * np.pi * 0.18 * time)
        colors = [145, 112, 81] * (1 + pulse[:, None] * np.array([0.006, 0.017, -0.004]))
        return colors * lights[:, None] + np.random.default_rng(123).normal(0, .08, colors.shape)

    def extract(self, rgb, frames=None, status=None, regular=True):
        if frames is None:
            frames = np.arange(len(rgb))
        if status is None:
            status = ["valid"] * len(rgb)
        return self.extractor.extract(frames, rgb, status, regular)

    def test_projection_order(self):
        rgb = np.array([[1.1, 0.9, 1.3], [0.7, 1.2, 0.9]])
        np.testing.assert_allclose(pos_projection(rgb), [[-.4, .3], [0, .7]], atol=1e-15)
        np.testing.assert_allclose(chrom_projection(rgb), [[1.5, -.3], [.6, .9]], atol=1e-15)

    def test_reference_reconstruction_pulse_and_repeatability(self):
        rgb = self.pulse_rgb()
        _, _, actual = self.extract(rgb)
        _, _, repeated = self.extract(rgb)
        length = self.settings.length
        b, a = butter(3, [.7, 3.5], fs=30, btype="bandpass")
        for method, stride in (("pos", 1), ("chrom", length // 2)):
            expected = np.zeros(len(rgb))
            weights = np.zeros(len(rgb))
            counts = np.zeros(len(rgb))
            for start in range(0, len(rgb) - length + 1, stride):
                segment = slice(start, start + length)
                block = rgb[segment]
                r, g, b_channel = (block / np.mean(block, axis=0)).T
                if method == "pos":
                    projection = np.array([[0, 1, -1], [-2, 1, 1]]) @ np.stack((r, g, b_channel))
                    first, second = projection
                    values = first + np.std(first) / np.std(second) * second
                    values = values - np.mean(values)
                    weight = np.ones(length)
                else:
                    # Direct transfer-function filtering provides an independent comparison to SOS.
                    x = filtfilt(b, a, 3 * r - 2 * g)
                    y = filtfilt(b, a, 1.5 * r + g - 1.5 * b_channel)
                    values = x - np.std(x) / np.std(y) * y
                    weight = np.hanning(length)
                expected[segment] += weight * values
                weights[segment] += weight
                counts[segment] += weight > 0
            expected[weights == 0] = np.nan
            result = actual[method]
            np.testing.assert_allclose(result.values, expected, rtol=0, atol=2e-10)
            np.testing.assert_allclose(result.weight, weights, rtol=0, atol=1e-14)
            np.testing.assert_array_equal(result.count, counts)
            np.testing.assert_array_equal(result.values, repeated[method].values)
            interior = result.values[60:660]
            spectrum = np.abs(np.fft.rfft(interior * np.hanning(len(interior))))
            frequency = np.fft.rfftfreq(len(interior), 1 / 30)[np.argmax(spectrum)]
            self.assertAlmostEqual(frequency, 1.25)

    def test_flat_zero_and_common_illumination(self):
        illumination = 1 + .2 * np.sin(self.frames / 5)
        for colors, reason in ((np.full((720, 3), 100.), "degenerate_projection"),
                               (np.tile([60, 0, 100], (720, 1)), "near_zero_channel_mean")):
            _, _, result = self.extract(colors)
            for method in result.values():
                self.assertTrue(np.isnan(method.values).all())
                self.assertGreater(method.windows[reason], 0)
                self.assertTrue(all(status == reason for _, status in method.rejected_windows))
        nearly_flat = 100 + 1e-12 * illumination[:, None] * np.array([1, 2, 3])
        _, _, result = self.extract(nearly_flat)
        self.assertTrue(all(np.isnan(method.values).all() for method in result.values()))
        _, _, result = self.extract(illumination[:, None] * np.array([145, 112, 81]))
        self.assertTrue(np.isnan(result["pos"].values).all())
        self.assertTrue(np.isnan(result["chrom"].values).all())
        self.assertGreater(result["chrom"].windows["degenerate_candidate"], 0)

    def test_gaps_invalid_rows_and_edges(self):
        length = self.settings.length
        rgb = self.pulse_rgb()[:2 * length + 4]
        frames = np.arange(len(rgb))
        frames[length + 2:] += 1
        status = ["valid"] * len(rgb)
        status[length + 1] = "unsupported_observation"
        rgb[-1, 0] = 256
        clean_status, runs, result = self.extract(rgb, frames, status)
        self.assertEqual(runs, [slice(0, length + 1), slice(length + 2, len(rgb) - 1)])
        self.assertEqual(clean_status[-1], "rgb_out_of_range_or_nonfinite")
        self.assertEqual(result["pos"].count[0], 1)
        self.assertEqual(result["chrom"].status[0], "zero_hann_weight")
        self.assertEqual(result["chrom"].status[length - 1], "zero_hann_weight")
        self.assertEqual(result["chrom"].status[length], "tail_without_complete_window")
        self.assertEqual(result["chrom"].status[length + 1], "unsupported_observation")
        self.assertTrue(np.isnan(result["chrom"].values[length - 1:length + 2]).all())
        _, _, short = self.extract(rgb[:length - 1])
        self.assertTrue(all(np.all(method.status == "run_too_short") for method in short.values()))

    def test_padding_irregular_clock_and_duration(self):
        self.extractor = Extractor(Settings(30, seconds=.4))
        rgb = self.pulse_rgb()[:40]
        _, segments, result = self.extract(rgb)
        self.assertGreater(result["pos"].windows["usable"], 0)
        self.assertGreater(result["chrom"].windows["filter_padding"], 0)
        self.assertFalse(check_timing({0: 0, 1: 1 / 30, 2: .08}, 30)["regular"])
        self.assertTrue(check_timing({100: 100 / 30, 101: 101 / 30, 103: 103 / 30}, 30)["regular"])
        _, _, invalid = self.extract(rgb, regular=False)
        self.assertTrue(all(np.all(method.status == "irregular_timing") for method in invalid.values()))
        self.assertEqual(availability(segments, 40 / 30, np.arange(40) / 30, 30), (True, False))

    def test_birth_confidence_and_duplicate_keys(self):
        stream = SavedStream("fixture", "test", "full_region")
        for i, (r, g, b) in enumerate(self.pulse_rgb()[:48]):
            stream.append(7, {"frame_index": i, "decoder_timestamp_seconds": i / 30,
                              "nominal_timestamp_seconds": i / 30, "mean_r": r,
                              "mean_g": g, "mean_b": b, "input_status": "valid",
                              "match_status": "birth" if i == 0 else "inherited",
                              "tracking_confidence": .8 if i else None,
                              "correspondence_score_available": bool(i)})
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            stream.append(7, {"frame_index": 47, "decoder_timestamp_seconds": 47 / 30,
                              "nominal_timestamp_seconds": 47 / 30})
        track = stream.tracks[7]
        frames = np.arange(48)
        status, segments, result = self.extract([row[3:6] for row in track])
        summary = summarize(track, 7, frames, frames / 30, status, segments, result, 30)
        self.assertEqual(summary["unavailable_correspondence_samples"], 1)
        self.assertEqual(summary["pos_usable_samples"], 48)
        self.assertEqual(summary["chrom_usable_samples"], 46)
        self.assertEqual(summary["joint_usable_samples"], 46)


if __name__ == "__main__":
    unittest.main()
