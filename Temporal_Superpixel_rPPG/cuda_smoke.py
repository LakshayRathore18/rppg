"""Require actual CUDA Farneback execution and synthetic displacement/parity."""
import argparse
import json
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np

from src.flow_backend import FlowBackend


def verify_cuda_flow():
    """Execute real GPU kernels and reject incorrect displacement or CPU parity."""
    rng = np.random.default_rng(2026)
    texture = cv2.GaussianBlur(rng.integers(0, 256, (480, 640), np.uint8), (5, 5), 0)
    original = cv2.cvtColor(texture, cv2.COLOR_GRAY2BGR)
    gpu, cpu = FlowBackend("cuda"), FlowBackend("cpu")
    evidence = {"device": gpu.device, "opencv": cv2.__version__, "build": cv2.getBuildInformation(),
                "tolerances": {"interior_median_displacement_error_pixels": 0.25,
                               "interior_cpu_gpu_mean_endpoint_difference_pixels": 0.5}, "pairs": []}
    start = perf_counter()
    for stationary in (True, False):
        gpu.start(original)
        cpu.start(original)
        for i in range(1, 11):
            dx, dy = (0, 0) if stationary else (i, i)
            current = cv2.warpAffine(original, np.float32([[1, 0, dx], [0, 1, dy]]), (640, 480))
            actual, expected = gpu.step(current), cpu.step(current)
            vectors = (0, 0) if stationary else (1, 1)
            record = {"stationary": stationary, "pair": i, "gpu_times": gpu.timings, "directions": []}
            for flow, reference, sign in zip(actual, expected, (1, -1)):
                interior, ref = flow[50:-50, 50:-50], reference[50:-50, 50:-50]
                median = np.median(interior, axis=(0, 1))
                displacement_error = float(np.linalg.norm(median - np.array(vectors) * sign))
                parity_error = float(np.mean(np.linalg.norm(interior - ref, axis=2)))
                if displacement_error > 0.25 or parity_error > 0.5:
                    raise RuntimeError(f"Synthetic CUDA flow rejected: displacement={displacement_error}, parity={parity_error}")
                record["directions"].append({"sign": sign, "median": median.tolist(),
                                               "displacement_error": displacement_error, "cpu_gpu_mean_endpoint_difference": parity_error})
            evidence["pairs"].append(record)
    evidence.update(passed=True, wall_seconds_including_cpu_comparison=perf_counter() - start,
                    proof="CUDA Farneback calc, stream synchronization, float32 download and displacement assertions; no fallback")
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a fresh evidence output path")
    evidence = verify_cuda_flow()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(evidence, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"passed": True, "pairs": len(evidence["pairs"]), "device": evidence["device"]}))


if __name__ == "__main__":
    main()
