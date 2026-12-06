"""Stage 3.1 bounded tracking and environment diagnostics with real CUDA checks.

Diagnostics use synthetic images and never read video/reference inputs.
"""
import argparse
import csv
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
from time import perf_counter

import cv2
import numpy as np


def command(args):
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=30)
        return {"command": args, "returncode": result.returncode,
                "stdout": result.stdout, "stderr": result.stderr}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"command": args, "returncode": None, "error": str(exc)}


def select_target(query):
    """Choose by identity, never assume nvidia-smi or CUDA ordinal zero."""
    rows = list(csv.DictReader(io.StringIO(query)))
    matches = [{k.strip(): v.strip() for k, v in row.items()} for row in rows
               if "RTX 3050" in row.get(" name", row.get("name", ""))]
    if len(matches) != 1:
        raise RuntimeError(f"Expected exactly one RTX 3050, found {len(matches)}")
    return matches[0]


def collect():
    start = perf_counter()
    query = command(["nvidia-smi", "--query-gpu=index,name,uuid,pci.bus_id,compute_cap,driver_version,memory.total,memory.free,utilization.gpu", "--format=csv"])
    result = {"status": "blocked_pending_gpu_setup", "python": sys.version,
              "executable": sys.executable, "opencv": cv2.__version__,
              "numpy": np.__version__, "opencv_path": cv2.__file__,
              "build_information": cv2.getBuildInformation(), "gpu_query": query,
              "nvidia_smi": command(["nvidia-smi"]),
              "required_gpu_query": command(["nvidia-smi", "--query-gpu=index,name,driver_version,memory.total,memory.free,utilization.gpu", "--format=csv"]),
              "adapters": command(["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_VideoController | Select-Object Name,PNPDeviceID,DriverVersion,AdapterRAM | ConvertTo-Json"]),
              "nvcc": command(["nvcc", "--version"]),
              "tools_on_path": {k: shutil.which(k) for k in ("nvcc", "cl", "cmake")},
              "slic_available": hasattr(cv2, "ximgproc") and hasattr(cv2.ximgproc, "createSuperpixelSLIC"),
              "cuda_device_count": cv2.cuda.getCudaEnabledDeviceCount(),
              "cuda_farneback_bindings": [k for k in dir(cv2.cuda) if "Farneback" in k],
              "gpu_kernel_verified": False, "flow_backend_resolved": None,
              "fallback_performed": False}
    try:
        result["target_device"] = select_target(query.get("stdout", ""))
    except RuntimeError as exc:
        result["device_selection_error"] = str(exc)
    try:
        gpu = cv2.cuda_GpuMat()
        gpu.upload(np.zeros((32, 32), np.uint8))
        result["cuda_upload"] = "succeeded; upload alone is not a flow kernel test"
    except cv2.error as exc:
        result["cuda_upload_error"] = str(exc)
    result["opencl"] = {"available": cv2.ocl.haveOpenCL(), "enabled": False,
                        "flow_kernel_verified": False}
    if result["opencl"]["available"]:
        try:
            cv2.ocl.setUseOpenCL(True)
            result["opencl"]["enabled"] = cv2.ocl.useOpenCL()
            if result["opencl"]["enabled"]:
                device = cv2.ocl.Device_getDefault()
                result["opencl"].update(device=device.name(), vendor=device.vendorName(),
                                        driver=device.driverVersion())
        except cv2.error as exc:
            result["opencl"]["error"] = str(exc)
    try:
        from cuda_smoke import verify_cuda_flow
        proof = verify_cuda_flow()
        result.update(status="gpu_ready", gpu_kernel_verified=True, flow_backend_resolved="cuda",
                      cuda_flow_verification=proof)
    except (RuntimeError, cv2.error) as exc:
        result["cuda_flow_error"] = str(exc)
    result["diagnostics_wall_seconds"] = perf_counter() - start
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--diagnostics-only", action="store_true")
    parser.add_argument("--flow-backend", choices=("cpu", "cuda", "auto"), default="cuda")
    parser.add_argument("--variant", choices=("baseline", "propagation"), default="baseline")
    parser.add_argument("--diagnostics", choices=("minimal", "full"), default="minimal")
    parser.add_argument("--max-frames", type=int, default=60)
    parser.add_argument("--start-frame", type=int, default=0)
    parser.add_argument("--refresh-interval", type=int, choices=(5, 10, 15), default=5)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--video", type=Path, default=Path(__file__).resolve().parents[1] / "vid.avi")
    parser.add_argument("--output-dir", type=Path, default=Path(__file__).resolve().parent / "outputs/stage3_1")
    args = parser.parse_args()
    if not args.diagnostics_only:
        from src.stage31_runner import run
        if args.threads < 1:
            parser.error("--threads must be positive")
        cv2.setNumThreads(args.threads)
        summary = run(args)
        print(json.dumps({k: summary[k] for k in ("status", "backend", "frames", "processing_fps")}))
        return 0
    args.output_dir.mkdir(parents=True, exist_ok=True)
    paths = [args.output_dir / f"gpu_diagnostics.{suffix}" for suffix in ("json", "txt")]
    if any(p.exists() for p in paths):
        parser.error("Refusing to overwrite diagnostics; select a fresh output directory")
    result = collect()
    serialized = json.dumps(result, indent=2, allow_nan=False) + "\n"
    paths[0].write_text(serialized, encoding="utf-8")
    paths[1].write_text(serialized, encoding="utf-8")
    if result["gpu_kernel_verified"]:
        print("READY: CUDA Farneback execution, displacement and CPU parity verified. Diagnostics saved.")
        return 0
    print("BLOCKED: CUDA flow kernel not verified. Diagnostics saved; no CPU fallback, tracking or benchmark run.")
    return 2


if __name__ == "__main__":
    sys.exit(main())
