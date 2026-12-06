"""Device selection checks do not require hardware or change CUDA settings."""
import unittest
from unittest.mock import patch
from stage3_1 import collect, select_target


class DeviceSelectionTests(unittest.TestCase):
    def test_selects_target_by_identity_at_nonzero_index(self):
        target = select_target("index, name\n0, Another GPU\n3, NVIDIA GeForce RTX 3050 6GB Laptop GPU\n")
        self.assertEqual(target["index"], "3")

    def test_missing_target_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "found 0"):
            select_target("index, name\n0, Another GPU\n")

    def test_ambiguous_target_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "found 2"):
            select_target("index, name\n0, RTX 3050\n1, RTX 3050\n")

    def test_cuda_diagnostics_do_not_require_opencl(self):
        query = {"stdout": "index, name\n0, NVIDIA GeForce RTX 3050 6GB Laptop GPU\n"}
        with patch("stage3_1.command", return_value=query), \
             patch("stage3_1.cv2.ocl.haveOpenCL", return_value=False), \
             patch("stage3_1.cv2.ocl.Device_getDefault") as opencl_device, \
             patch("cuda_smoke.verify_cuda_flow", return_value={"passed": True}):
            result = collect()
        opencl_device.assert_not_called()
        self.assertEqual(result["status"], "gpu_ready")
        self.assertTrue(result["gpu_kernel_verified"])
        self.assertFalse(result["opencl"]["available"])

    def test_failed_flow_verification_keeps_diagnostics_blocked(self):
        query = {"stdout": "index, name\n0, NVIDIA GeForce RTX 3050 6GB Laptop GPU\n"}
        with patch("stage3_1.command", return_value=query), \
             patch("stage3_1.cv2.ocl.haveOpenCL", return_value=False), \
             patch("cuda_smoke.verify_cuda_flow", side_effect=RuntimeError("incorrect flow")):
            result = collect()
        self.assertEqual(result["status"], "blocked_pending_gpu_setup")
        self.assertFalse(result["gpu_kernel_verified"])
        self.assertEqual(result["cuda_flow_error"], "incorrect flow")
