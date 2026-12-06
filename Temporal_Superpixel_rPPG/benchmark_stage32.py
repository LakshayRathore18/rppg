"""Run the Stage 3.2 smoke or one matched CUDA pair with preservation evidence."""

import argparse
import csv
import json
from pathlib import Path
import sys

from benchmark_stage31 import run_with_telemetry
from src.label_storage import sha256_file
from stage3 import write_json
from stage3_2 import PROJECT, STAGE_ROOT


PRIOR = PROJECT / "outputs"
PRIOR_BENCH = PRIOR / "stage3_1/benchmarks150_20261201"
PROVENANCE = (
    "stage1/metadata_summary.json", "stage2/first_frame.png", "stage2/first_frame_labels.npy",
    "stage3/label_maps/manifest.json", "stage3/region_tracking_metadata.csv",
    "stage3/track_lifetimes.csv", "stage3_1/cuda_kernel_smoke.json",
    "stage3_1/benchmarks150_20261201/benchmark_comparison.csv",
    "stage3_1/benchmarks150_20261201/cuda_baseline_r5_repeat1/run_summary.json",
    "stage3_1/benchmarks150_20261201/cuda_propagation_r5_repeat1/region_tracking_metadata.csv",
    "stage4/stage4_verification_report.md", "stage4/stage4_summary.json", "stage4/track_rgb_summary.csv",
    "stage4/rgb_observations.csv.gz", "stage4/plots/track_00068_raw_rgb.png",
    "stage4/plots/track_00052_raw_rgb.png", "stage4/plots/track_00076_raw_rgb.png",
)


def preservation():
    inventory = {}
    for stage in ("stage1", "stage2", "stage3", "stage3_1", "stage4"):
        for path in sorted((PRIOR / stage).rglob("*")):
            if path.is_file():
                stat = path.stat()
                inventory[path.relative_to(PRIOR).as_posix()] = [stat.st_size, stat.st_mtime_ns]
    hashes = {path: sha256_file(PRIOR / path) for path in PROVENANCE}
    return {"stat_inventory": inventory, "selected_sha256": hashes}


def run_case(root, label, variant, frames, start):
    folder = root / label
    command = [sys.executable, "-B", "stage3_2.py", "--variant", variant, "--max-frames", str(frames),
               "--start-frame", str(start), "--output-dir", str(folder)]
    print(f"{label}: source frames {start}–{start + frames - 1}", flush=True)
    result = run_with_telemetry(PROJECT, root, label, command, folder)
    if result["backend"] != "cuda" or result["fallback_reason"] is not None:
        raise RuntimeError("Stage 3.2 requires explicit CUDA flow with no fallback")
    write_json(root / f"{label}_result.json", result)
    return result


def prior_periodic():
    with (PRIOR_BENCH / "cuda_propagation_r5_repeat1/region_tracking_metadata.csv").open(newline="", encoding="utf-8") as stream:
        tiny_births = sum(row["match_status"] == "birth" and int(row["area_pixels"]) < 25
                          for row in csv.DictReader(stream))
    with (PRIOR_BENCH / "benchmark_comparison.csv").open(newline="", encoding="utf-8") as stream:
        prior = next(row for row in csv.DictReader(stream) if row["name"] == "cuda_propagation_r5_repeat1")
    return {"tiny_births": tiny_births, "all_births_after_initial": int(prior["births_after_initial"]),
            "definition": "All post-initial births under 25 px; prior files cannot distinguish true invalid-hole births from other tiny births."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("smoke", "prefix", "motion"))
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    root = args.output_dir.resolve()
    if root == STAGE_ROOT.resolve() or not root.is_relative_to(STAGE_ROOT.resolve()):
        parser.error("Select a run directory inside outputs/stage3_2")
    root.mkdir(parents=True, exist_ok=True)
    before_path = root / "prior_artifacts_before.json"
    if not before_path.exists():
        if args.phase != "smoke":
            parser.error("Complete the 30-frame smoke phase first")
        write_json(before_path, preservation())
    if args.phase != "smoke" and not (root / "smoke_repair_result.json").exists():
        parser.error("Complete the 30-frame smoke phase first")
    if args.phase == "motion":
        review_path = root / "prefix_decision.json"
        if not review_path.exists() or json.loads(review_path.read_text(encoding="utf-8")).get("run_motion_segment") is not True:
            parser.error("Motion segment requires a favorable prefix review")
    frames, start = {"smoke": (30, 0), "prefix": (150, 0), "motion": (150, 700)}[args.phase]
    cases = [("smoke_repair", "propagation_repair")] if args.phase == "smoke" else [
        (f"{args.phase}_baseline", "baseline"), (f"{args.phase}_repair", "propagation_repair")]
    if any((root / label).exists() or (root / f"{label}_execution.txt").exists() for label, _ in cases):
        parser.error("Refusing to overwrite an attempted benchmark phase")
    original = json.loads(before_path.read_text(encoding="utf-8"))
    if original != preservation():
        raise RuntimeError("Prior Stage 1–4 artifacts changed before this run")
    try:
        results = [run_case(root, label, variant, frames, start) for label, variant in cases]
        if len(results) == 2:
            a, b = results
            if (a["stage32"]["decoded_bgr_frame_sha256"] != b["stage32"]["decoded_bgr_frame_sha256"]
                    or a["stage32"]["artifact_sha256"]["initial_labels.npy"] != b["stage32"]["artifact_sha256"]["initial_labels.npy"]):
                raise RuntimeError("Decoded source frames or initial SLIC labels differ across the pair")
            write_json(root / f"{args.phase}_matched_runs.json",
                       {"matched_decoded_frames_and_initial_labels": True, "runs": results})
        print(f"Finished {args.phase}", flush=True)
    finally:
        after = preservation()
        write_json(root / f"prior_artifacts_after_{args.phase}.json",
                   {"unchanged": original == after, "artifact_count": len(after["stat_inventory"]), **after})
        if original != after:
            raise RuntimeError("Prior Stage 1–4 artifacts changed during Stage 3.2")


if __name__ == "__main__":
    main()
