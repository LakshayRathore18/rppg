"""Controlled motion, support and signal fixtures for Stage 13.5."""

import unittest

import cv2
import numpy as np

from src.candidate_signals import Extractor, Settings
from src.pulsatility import Config, _peak
from src.stable_pixel_support import advance, bilinear, dense_geometry, enough, interior, seed
from src.temporal_propagation import estimate_bidirectional


class StableSupportTests(unittest.TestCase):
    def test_known_displacement_and_bilinear_sampling(self):
        y, x = np.indices((40, 60))
        image = np.stack((x, y, x+y), axis=-1)
        xy = np.array([[4.25, 7.5], [25, 19]], dtype=np.float32)
        motion = np.broadcast_to(np.float32([1.5, -.25]), (40, 60, 2))
        moved, lost, error = advance(xy, motion, -motion)
        np.testing.assert_allclose(moved, xy + [1.5, -.25])
        np.testing.assert_allclose(bilinear(image, moved), [[5.75, 7.25, 13], [26.5, 18.75, 45.25]])
        self.assertFalse(lost.any())
        self.assertFalse(error.any())

    def test_estimated_translation_on_textured_patch(self):
        rng = np.random.default_rng(135)
        texture = cv2.GaussianBlur(rng.integers(20, 230, (96, 128), dtype=np.uint8), (5, 5), 1.0)
        previous = cv2.cvtColor(texture, cv2.COLOR_GRAY2BGR)
        moved = cv2.warpAffine(previous, np.float32([[1, 0, 2], [0, 1, -1]]), (128, 96))
        fwd, back = estimate_bidirectional(previous, moved)
        y, x = np.mgrid[20:75:5, 20:105:5]
        xy = np.column_stack((x.ravel(), y.ravel())).astype(np.float32)
        result, loss, _ = advance(xy, fwd, back)
        self.assertLess(float(np.median(np.linalg.norm(result - xy - [2, -1], axis=1))), .15)
        self.assertFalse(loss.any())

    def test_invalid_points_never_reenter(self):
        fwd = np.broadcast_to(np.float32([3, 0]), (20, 20, 2))
        back = -fwd.copy()
        back[7, 8] = [5, 0]
        points = np.float32([[18, 5], [5, 7], [10, 10]])
        next_points, failed, residual = advance(points, fwd, back)
        np.testing.assert_array_equal(failed, [1, 2, 0])
        self.assertGreater(residual[1], 1.5)
        result, _, _ = advance(next_points, np.zeros_like(fwd), np.zeros_like(back))
        self.assertTrue(np.isnan(result[:2]).all())
        self.assertFalse(enough(0, 3))

    def test_moving_boundary_with_no_pulse(self):
        y, x = np.indices((24, 36))
        motion = np.broadcast_to(np.float32([1, 0]), (24, 36, 2))
        fixed = np.float32([[10, 6], [12, 13], [13, 17]])
        whole, supported = [], []
        for i in range(240):
            shift = i % 10 if i % 20 < 10 else 10 - i % 10
            frame = np.where((x < 19+shift)[..., None], [151, 91, 70], [130, 45, 81])
            whole.append(frame[(x >= 16) & (x < 31)].mean(axis=0))
            translated = fixed.copy()
            for _ in range(shift):
                translated, _, _ = advance(translated, motion, -motion)
            supported.append(bilinear(frame, translated).mean(axis=0))
        self.assertGreater(np.std(np.asarray(whole)[:, 1]), 8)
        self.assertFalse(np.std(np.asarray(supported), axis=0).any())
        result = Extractor(Settings(30)).extract(np.arange(240), whole, np.full(240, "valid"))[2]["pos"]
        self.assertAlmostEqual(_peak(result.values, Config(30))[0]["candidate_frequency_hz"], 1.5)

    def test_weak_pulse_in_translating_textured_material(self):
        rng = np.random.default_rng(17)
        material = rng.uniform(60, 160, (30, 50, 3))
        xy = np.float32([[6, 6], [14, 12], [22, 20], [32, 15]])
        frames = np.arange(600)
        rgb = []
        for t in frames:
            shift = int(t % 6)
            pulse = np.sin(2*np.pi*1.25*t/30)
            current = np.roll(material + pulse*np.array([-.10, .28, -.17]), shift, axis=1)
            rgb.append(bilinear(current, xy + [shift, 0]).mean(axis=0))
        pulses = Extractor(Settings(30)).extract(frames, rgb, np.full(600, "valid"))[2]
        for method in pulses:
            frequency = _peak(pulses[method].values[48:-48], Config(30))[0]["candidate_frequency_hz"]
            self.assertLess(abs(frequency - 1.25), .06)

    def test_constant_and_illumination_only(self):
        frames = np.arange(300)
        illumination = 1 + .1*np.sin(2*np.pi*1.2*frames/30)
        for scale in (np.ones(len(frames)), illumination):
            rgb = scale[:, None] * [150, 95, 65]
            pulses = Extractor(Settings(30)).extract(frames, rgb, np.full(len(frames), "valid"))[2]
            self.assertTrue(all(np.isnan(pulse.values).all() for pulse in pulses.values()))

    def test_changed_labels_and_noise_floor(self):
        y, x = np.indices((30, 60))
        labels = (x >= 30).astype(np.int32)
        changed = (x >= 25).astype(np.int32)
        flow = np.zeros((30, 60, 2), dtype=np.float32)
        grid = np.stack((x, y), axis=-1).astype(np.float32)
        audit = dense_geometry(labels, changed, flow, flow, grid, 2)
        np.testing.assert_array_equal(audit["forward_matched"], [750, 900])
        np.testing.assert_array_equal(audit["warped_area"], [900, 900])
        points, _ = seed(labels, interior(labels))
        advected, _, _ = advance(points, flow, flow)
        np.testing.assert_array_equal(advected, points)
        rng = np.random.default_rng(5)
        noise = rng.normal(size=(20000, 64))
        for n in (4, 16, 64):
            self.assertLess(abs(noise[:, :n].mean(axis=1).std() - 1/np.sqrt(n)), .009)
        self.assertTrue(enough(16, 64))
        self.assertFalse(enough(15, 40))
        self.assertFalse(enough(16, 65))


if __name__ == "__main__":
    unittest.main()
