"""Stage 1 command-line inspection; no rPPG extraction or region selection."""

import argparse
import hashlib
import json
from pathlib import Path
import sys

import cv2
import matplotlib
import numpy as np

from src.ground_truth_loader import load_ground_truth, save_ground_truth_plots
from src.video_loader import inspect_video


PROJECT_DIR = Path(__file__).resolve().parent


def default_input(filename: str) -> Path:
    candidates = (PROJECT_DIR / "dataset" / "subject1" / filename,
                  PROJECT_DIR.parent / "dataset" / "subject1" / filename,
                  PROJECT_DIR.parent / filename)
    return next((path for path in candidates if path.is_file()), candidates[0])


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_synchronization(video: dict, ground_truth: dict) -> dict:
    count = video["frame_count_decoded"]
    gt_count = ground_truth["sample_counts"]["ppg"]
    gt_span = ground_truth["duration_first_to_last_seconds"]
    nominal_span = video["nominal_first_to_last_span_seconds"]
    span_difference = nominal_span - gt_span
    interval = 1.0 / video["fps_metadata"]
    discrepancies = [
        "Equal sample counts or similar durations alone cannot verify synchronization.",
        "A shared acquisition clock, start offset, and per-frame pairing are not established by these files.",
        "Reference data is used only for inspection/evaluation; no extraction or selection is performed.",
    ]
    if count != gt_count:
        discrepancies.append(f"Video has {count} decoded frames but ground truth has {gt_count} samples.")
    if abs(span_difference) > interval:
        discrepancies.append("Video nominal span and ground-truth span differ by more than one nominal frame interval.")
    if video["frame_count_metadata"] != count:
        discrepancies.append("Video metadata frame count differs from actual decoded count.")
    if ground_truth["warnings"]:
        discrepancies.extend(ground_truth["warnings"])
    return {
        "status": "not_verified",
        "video_frame_count": count, "ground_truth_sample_count": gt_count,
        "video_minus_ground_truth_sample_count": count - gt_count,
        "sample_counts_equal": count == gt_count,
        "video_duration_frame_count_over_fps_seconds": video["estimated_duration_seconds"],
        "video_nominal_first_to_last_span_seconds": nominal_span,
        "ground_truth_first_to_last_span_seconds": gt_span,
        "video_duration_minus_ground_truth_span_seconds": video["estimated_duration_seconds"] - gt_span,
        "video_nominal_span_minus_ground_truth_span_seconds": span_difference,
        "video_timestamp_span_minus_ground_truth_span_seconds": video["first_to_last_timestamp_span_seconds"] - gt_span,
        "nominal_video_interval_seconds": interval,
        "nominal_span_difference_exceeds_one_frame_interval": abs(span_difference) > interval,
        "ground_truth_start_minus_video_timestamp_start_seconds": ground_truth["timestamp_start_seconds"] - video["timestamps_seconds"][0],
        "discrepancies_and_uncertainties": discrepancies,
        "alignment_operations": "none: no truncation, padding, interpolation, or time shifting",
    }


def run(video_path: Path, ground_truth_path: Path, output_dir: Path, video_backend: str = "auto") -> dict:
    video_path = video_path.resolve()
    ground_truth_path = ground_truth_path.resolve()
    output_dir = output_dir.resolve()
    for path in (video_path, ground_truth_path):
        if not path.is_file():
            raise ValueError(f"Input file does not exist: {path}")
    if video_path == ground_truth_path:
        raise ValueError("Video and ground-truth paths must identify separate files")
    output_names = [f"frame_{index:02d}.png" for index in range(1, 6)] + [
        "ground_truth_ppg.png", "ground_truth_hr.png", "ground_truth_ppg_10sec.png", "metadata_summary.json"]
    for name in output_names:
        target = output_dir / name
        if target.resolve() in (video_path, ground_truth_path) or (
            target.exists() and any(target.samefile(source) for source in (video_path, ground_truth_path))
        ):
            raise ValueError(f"Output path would overwrite original input: {target}")
    before = {str(path): sha256(path) for path in (video_path, ground_truth_path)}
    print("Validating ground-truth format...", flush=True)
    data, gt_metadata = load_ground_truth(ground_truth_path)
    print("Decoding video and saving representative full-resolution frames...", flush=True)
    video_metadata = inspect_video(video_path, output_dir, video_backend)
    plot_paths = save_ground_truth_plots(data, output_dir)
    sync = check_synchronization(video_metadata, gt_metadata)
    after = {str(path): sha256(path) for path in (video_path, ground_truth_path)}
    if before != after:
        raise RuntimeError("An original dataset file changed during inspection; check for external writes")
    summary = {
        "stage": 1, "video": video_metadata, "ground_truth": gt_metadata,
        "synchronization": sync,
        "input_integrity": {"algorithm": "SHA256", "before": before,
                            "after": after, "unchanged": True},
        "software": {"python": sys.version.split()[0], "opencv": cv2.__version__,
                     "numpy": np.__version__, "matplotlib": matplotlib.__version__},
        "outputs": {"directory": str(output_dir), "plots": plot_paths},
    }
    summary_path = output_dir / "metadata_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    # Keep per-frame arrays in JSON, while printing every other statistic for inspection.
    console_video = {key: value for key, value in video_metadata.items()
                     if key not in ("timestamps_seconds", "decoder_timestamps_seconds")}
    print(json.dumps({"video": console_video, "ground_truth": gt_metadata,
                      "synchronization": sync, "input_files_unchanged": True}, indent=2, allow_nan=False))
    print(f"Summary saved: {summary_path}")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage 1: inspect video and UBFC reference measurements")
    parser.add_argument("--video", type=Path, default=default_input("vid.avi"))
    parser.add_argument("--ground-truth", type=Path, default=default_input("ground_truth.txt"))
    parser.add_argument("--output-dir", type=Path, default=PROJECT_DIR / "outputs" / "stage1")
    parser.add_argument("--video-backend", choices=("auto", "any", "msmf", "ffmpeg"), default="auto",
                        help="auto uses Media Foundation on Windows, OpenCV default elsewhere")
    args = parser.parse_args()
    try:
        run(args.video, args.ground_truth, args.output_dir, args.video_backend)
    except (OSError, ValueError, RuntimeError, cv2.error) as exc:
        print(f"Stage 1 failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
