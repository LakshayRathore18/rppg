"""Run one bounded Stage 3.2 CUDA tracking-stability configuration."""

import argparse
import json
from pathlib import Path

import cv2

from src.stage31_runner import run
from src.stage32_diagnostics import StabilityDiagnostics
from src.tracking_repair import RepairConfig


PROJECT = Path(__file__).resolve().parent
STAGE_ROOT = PROJECT / "outputs/stage3_2"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--variant", choices=("baseline", "propagation_repair"), required=True)
    parser.add_argument("--max-frames", type=int, choices=(30, 150), required=True)
    parser.add_argument("--start-frame", type=int, choices=(0, 700), default=0)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--hole-size-exclusive", type=int, default=25)
    parser.add_argument("--min-supported-pixels", type=int, default=100)
    parser.add_argument("--min-supported-fraction", type=float, default=0.60)
    args = parser.parse_args()
    if not args.output_dir.resolve().is_relative_to(STAGE_ROOT.resolve()) or args.output_dir.resolve() == STAGE_ROOT.resolve():
        parser.error("Choose a fresh run directory inside outputs/stage3_2")
    if args.start_frame and args.max_frames != 150:
        parser.error("The nonzero segment uses 150 frames")
    args.video = PROJECT.parent / "vid.avi"
    args.flow_backend = "cuda"
    args.diagnostics = "minimal"
    args.refresh_interval = 5
    repair = RepairConfig(hole_size_exclusive=args.hole_size_exclusive,
                          min_supported_pixels=args.min_supported_pixels,
                          min_supported_fraction=args.min_supported_fraction)
    samples = {0, 1, args.max_frames // 2, args.max_frames - 1}
    cv2.setNumThreads(4)
    report = run(args, StabilityDiagnostics(repair, samples))
    print(json.dumps({k: report[k] for k in ("status", "backend", "frames", "processing_fps")}), flush=True)


if __name__ == "__main__":
    main()
