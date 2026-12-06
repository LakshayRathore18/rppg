"""Explicit CPU/CUDA Farneback backends with synchronized, reusable buffers."""
from dataclasses import asdict
import csv
import subprocess
from time import perf_counter

import cv2
import numpy as np

from .temporal_propagation import FlowConfig
from .superpixel_segmentation import validate_frame


class FlowBackend:
    def __init__(self, backend="cuda", config=FlowConfig()):
        config.validate()
        if backend not in ("cpu", "cuda", "auto"):
            raise ValueError("Supported flow backends: cpu, cuda, auto; OpenCL is unverified")
        self.config, self.previous = config, None
        self.fallback_reason = None
        try:
            if backend == "cpu":
                self.backend = "cpu"
            else:
                self._initialize_cuda()
                self.backend = "cuda"
        except (RuntimeError, cv2.error) as exc:
            if backend != "auto":
                raise RuntimeError(f"Explicit CUDA flow unavailable: {exc}") from exc
            self.backend, self.fallback_reason = "cpu", str(exc)
        self.timings = {}

    def _initialize_cuda(self):
        count = cv2.cuda.getCudaEnabledDeviceCount()
        if count < 1:
            raise RuntimeError("OpenCV reports no CUDA devices; use the isolated CUDA build")
        # OpenCV's Python DeviceInfo omits the const-char* name() binding.
        # Match NVIDIA model identity to CUDA devices through their PCI address;
        # nvidia-smi ordinals are not assumed to equal CUDA ordinals.
        try:
            query = subprocess.run(
                ["nvidia-smi", "--query-gpu=name,pci.bus_id", "--format=csv,noheader"],
                capture_output=True, text=True, check=True, timeout=15)
        except (OSError, subprocess.SubprocessError) as exc:
            raise RuntimeError(f"Cannot identify CUDA target using NVIDIA PCI identity: {exc}") from exc
        identities = {}
        for row in csv.reader(query.stdout.splitlines()):
            if len(row) != 2 or "RTX 3050" not in row[0]:
                continue
            try:
                address = tuple(int(part, 16) for part in row[1].strip().split(".")[0].split(":"))
            except ValueError as exc:
                raise RuntimeError(f"Invalid NVIDIA PCI address: {row[1]}") from exc
            identities[address] = row[0].strip()
        targets = []
        for i in range(count):
            info = cv2.cuda.DeviceInfo(i)
            address = (info.pciDomainID(), info.pciBusID(), info.pciDeviceID())
            if address in identities:
                targets.append((i, info, identities[address]))
        if len(targets) != 1:
            raise RuntimeError(f"Expected one CUDA RTX 3050 by identity, found {len(targets)}")
        self.device_index, info, name = targets[0]
        if not info.isCompatible():
            raise RuntimeError("CUDA binary is incompatible with selected GPU")
        cv2.cuda.setDevice(self.device_index)
        self.device = {"cuda_index": self.device_index, "name": name,
                       "pci_bus_id": f"{info.pciDomainID():08X}:{info.pciBusID():02X}:{info.pciDeviceID():02X}.0",
                       "compute_capability": [info.majorVersion(), info.minorVersion()]}
        factory = getattr(cv2.cuda, "FarnebackOpticalFlow", None)
        if factory is None:
            raise RuntimeError("CUDA Farneback Python binding missing")
        c = self.config
        self.forward_engine = factory.create(c.levels, c.pyr_scale, False, c.winsize,
                                              c.iterations, c.poly_n, c.poly_sigma, c.flags)
        self.backward_engine = factory.create(c.levels, c.pyr_scale, False, c.winsize,
                                               c.iterations, c.poly_n, c.poly_sigma, c.flags)
        self.previous_gpu, self.current_gpu = cv2.cuda_GpuMat(), cv2.cuda_GpuMat()
        self.forward_gpu, self.backward_gpu = cv2.cuda_GpuMat(), cv2.cuda_GpuMat()

    def start(self, frame):
        validate_frame(frame)
        self.previous = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        if self.backend == "cuda":
            self.previous_gpu.upload(self.previous)
            cv2.cuda.Stream.Null().waitForCompletion()

    def step(self, frame):
        if self.previous is None:
            raise ValueError("Call start with the immediately preceding frame first")
        validate_frame(frame)
        if frame.shape[:2] != self.previous.shape:
            raise ValueError("Consecutive dimensions must match")
        start = perf_counter()
        current = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        grayscale = perf_counter() - start
        t = perf_counter()
        if self.backend == "cuda":
            self.current_gpu.upload(current)
            cv2.cuda.Stream.Null().waitForCompletion()
            upload = perf_counter() - t
            t = perf_counter()
            self.forward_gpu = self.forward_engine.calc(self.previous_gpu, self.current_gpu, self.forward_gpu)
            self.backward_gpu = self.backward_engine.calc(self.current_gpu, self.previous_gpu, self.backward_gpu)
            cv2.cuda.Stream.Null().waitForCompletion()
            compute = perf_counter() - t
            t = perf_counter()
            forward, backward = self.forward_gpu.download(), self.backward_gpu.download()
            cv2.cuda.Stream.Null().waitForCompletion()
            download = perf_counter() - t
            self.previous_gpu, self.current_gpu = self.current_gpu, self.previous_gpu
        else:
            params = asdict(self.config)
            params.pop("fb_threshold_pixels")
            forward = cv2.calcOpticalFlowFarneback(self.previous, current, None, **params)
            backward = cv2.calcOpticalFlowFarneback(current, self.previous, None, **params)
            compute, upload, download = perf_counter() - t, 0.0, 0.0
        self.previous = current
        for flow in (forward, backward):
            if flow.dtype != np.float32 or flow.shape != (*current.shape, 2) or not np.isfinite(flow).all():
                raise RuntimeError("Flow backend returned invalid/nonfinite float32 vectors")
        self.timings = {"grayscale_seconds": grayscale, "upload_seconds": upload,
                        "synchronized_compute_seconds": compute, "download_seconds": download,
                        "total_seconds": perf_counter() - start}
        return forward, backward
