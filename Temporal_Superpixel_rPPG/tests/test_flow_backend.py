import unittest
from unittest.mock import patch

import cv2
import numpy as np

from src.flow_backend import FlowBackend
from src.temporal_propagation import estimate_bidirectional


class FlowBackendTests(unittest.TestCase):
    @unittest.skipUnless(cv2.cuda.getCudaEnabledDeviceCount() > 0 and hasattr(cv2.cuda, "FarnebackOpticalFlow"),
                         "Requires the isolated CUDA-enabled OpenCV build")
    def test_cuda_executes_known_translation_and_matches_cpu(self):
        rng = np.random.default_rng(31)
        image = cv2.GaussianBlur(rng.integers(0, 256, (120, 160), np.uint8), (5, 5), 0)
        first = cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
        second = cv2.warpAffine(first, np.float32([[1, 0, 2], [0, 1, 1]]), (160, 120))
        gpu, cpu = FlowBackend("cuda"), FlowBackend("cpu")
        gpu.start(first); cpu.start(first)
        actual, expected = gpu.step(second), cpu.step(second)
        for a, e, sign in zip(actual, expected, (1, -1)):
            interior = a[30:-30, 30:-30]
            np.testing.assert_allclose(np.median(interior, axis=(0, 1)), np.array([2, 1])*sign, atol=.25)
            self.assertLess(float(np.linalg.norm(interior-e[30:-30, 30:-30], axis=2).mean()), .5)
        self.assertEqual(gpu.backend, "cuda")
        self.assertIsNone(gpu.fallback_reason)

    def test_explicit_cuda_failure_never_falls_back(self):
        with patch.object(cv2.cuda, "getCudaEnabledDeviceCount", return_value=0):
            with self.assertRaisesRegex(RuntimeError, "Explicit CUDA flow unavailable"):
                FlowBackend("cuda")

    def test_auto_reports_fallback_reason(self):
        with patch.object(cv2.cuda, "getCudaEnabledDeviceCount", return_value=0):
            backend = FlowBackend("auto")
        self.assertEqual(backend.backend, "cpu")
        self.assertIn("no CUDA devices", backend.fallback_reason)

    def test_rejects_unverified_opencl(self):
        with self.assertRaises(ValueError):
            FlowBackend("opencl")

    def test_cpu_equivalent_to_original_and_preserves_input(self):
        rng = np.random.default_rng(12)
        frames = [rng.integers(0, 256, (64, 80, 3), dtype=np.uint8) for _ in range(3)]
        copies = [f.copy() for f in frames]
        flow = FlowBackend("cpu")
        flow.start(frames[0])
        for i in range(1, 3):
            actual = flow.step(frames[i])
            expected = estimate_bidirectional(frames[i-1], frames[i])
            for a, e in zip(actual, expected):
                np.testing.assert_array_equal(a, e)
        for a, e in zip(frames, copies):
            np.testing.assert_array_equal(a, e)

    def test_requires_start_and_matching_dimensions(self):
        flow = FlowBackend("cpu")
        with self.assertRaises(ValueError):
            flow.step(np.zeros((64, 80, 3), np.uint8))
        flow.start(np.zeros((64, 80, 3), np.uint8))
        with self.assertRaises(ValueError):
            flow.step(np.zeros((60, 80, 3), np.uint8))
