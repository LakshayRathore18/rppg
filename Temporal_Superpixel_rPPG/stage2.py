"""Stage 2 CLI: independent whole-frame SLIC, with no ground-truth input."""

import argparse
from contextlib import closing
import csv
import hashlib
import json
from pathlib import Path
import sys

import cv2
import matplotlib
import numpy as np

from src.superpixel_segmentation import (
    boundary_overlay, id_overlay, region_colour_image, segment_frame,
)
from src.video_loader import frame_for_matplotlib, sampled_video_frames


PROJECT_DIR = Path(__file__).resolve().parent
SAMPLE_INDICES = [0, 341, 683, 1025, 1367]
STUDY_TARGETS = [100, 150, 250, 400]


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def directory_hashes(directory: Path) -> dict:
    return {str(path.relative_to(directory)): file_hash(path)
            for path in sorted(directory.rglob("*")) if path.is_file()}


def save_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def save_image(path: Path, bgr: np.ndarray) -> None:
    if not cv2.imwrite(str(path), bgr):
        raise OSError(f"Could not write {path}")


def save_csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        for row in rows:
            writer.writerow({key: json.dumps(value) if isinstance(value, list) else value
                             for key, value in row.items()})


def result_summary(result) -> dict:
    return {"parameters": result.parameters, "validation": result.validation,
            "connectivity": result.connectivity, "timing": result.timing}


def study_row(result) -> dict:
    validation = result.validation
    return {"target_count": result.parameters["target_count"],
            "region_size_pixels": result.parameters["region_size_pixels"],
            "actual_region_count": validation["unique_label_count"],
            **{f"area_{name}_pixels": value for name, value in validation["region_area_pixels"].items()},
            "assigned_pixel_percentage": validation["assigned_pixel_percentage"],
            "disconnected_labels_before_explicit_split": result.connectivity["disconnected_labels_before_split"],
            "disconnected_labels_after_explicit_split": validation["disconnected_label_count"],
            "slic_seconds": result.timing["slic_seconds"],
            "total_segmentation_seconds": result.timing["total_segmentation_seconds"]}


def write_report(summary: dict, path: Path) -> None:
    """Write measured results; external tests and visual review are added after execution."""
    first = summary["first_frame"]
    validation = first["validation"]
    lines = [
        "# Stage 2 Verification Report", "", "## Scope and execution", "",
        "Only whole-frame spatial SLIC initialization and independent sampled-frame tests were performed. "
        "Stage 3 was not implemented. Ground truth was not an input, read, or used for tuning.", "",
        f"Video: `{summary['video_path']}`. Output directory: `{summary['output_directory']}`.", "",
        f"Resolution: {summary['resolution']['width']} x {summary['resolution']['height']}; "
        f"backend: {first['decoder_backend']}; first index: {first['frame_index']}; "
        f"timestamp: {first['timestamp_seconds']:.9f} s.", "",
        "Command (from the project directory):", "", "```powershell", summary["command"], "```", "",
        f"Environment: `{json.dumps(summary['software'])}`.", "",
        "## Algorithm and parameters", "",
        f"`{json.dumps(first['parameters'])}`", "",
        "The original uint8 BGR frame is converted once per segmentation to OpenCV uint8 CIELAB: "
        "L* scaled from 0..100 to 0..255; a*/b* stored with a 128 offset. No blur or enhancement is applied. "
        "The algorithm is explicitly cv2.ximgproc.SLIC, rather than default SLICO. "
        "iterate() precedes enforceLabelConnectivity(min_element_size=25 by default), which uses a percentage, not pixels. "
        "Any remaining disconnected labels are explicitly split into separate 4-connected components. "
        "IDs are made contiguous without merging unrelated components. Target counts are approximate.", "",
        "The provisional default target is 150, an experimental starting point rather than a physiological optimum.", "",
        "## First-frame four-count parameter study", "",
        "All settings use the same original first frame and fixed compactness, iterations and connectivity percentage. "
        "A study entry is reused for default first-frame initialization when its target matches the CLI default.", "",
        "| Target | Region size (px) | Actual | Area min / median / mean / max (px) | Coverage | Disconnected before / after split | SLIC / total (s) |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in summary["parameter_study"]:
        lines.append(f"| {row['target_count']} | {row['region_size_pixels']} | {row['actual_region_count']} | "
                     f"{row['area_minimum_pixels']} / {row['area_median_pixels']:.1f} / {row['area_mean_pixels']:.3f} / {row['area_maximum_pixels']} | "
                     f"{row['assigned_pixel_percentage']:.1f}% | {row['disconnected_labels_before_explicit_split']} / {row['disconnected_labels_after_explicit_split']} | "
                     f"{row['slic_seconds']:.6f} / {row['total_segmentation_seconds']:.6f} |")
    lines.extend([
        "", "Timing definition: " + first["timing"]["definition"] + ". "
        "Single measured runs, without warm-up or repeats; first-call initialization and system load may affect timings.", "",
        "## Initialization-label verification", "",
        f"Shape/dtype: `{validation['shape']}` / `{validation['dtype']}`. "
        f"Unique local IDs: 0..{validation['unique_label_count'] - 1}. "
        f"Valid pixels: {validation['valid_pixel_count']}; area sum: {validation['area_sum_pixels']}; "
        f"coverage: {validation['assigned_pixel_percentage']}%; disconnected labels: {validation['disconnected_label_count']}.", "",
        f"Full validation: `{json.dumps(validation)}`", "",
        f"Explicit connectivity handling split {first['connectivity']['disconnected_labels_before_split']} disconnected input label(s), "
        f"adding {first['connectivity']['regions_added_by_component_split']} local region(s). "
        "The OpenCV-to-local mapping is stored in the JSON.", "",
        f"Saved .npy reload is pixel-exact: **{summary['saved_label_reload_exact']}**. "
        f"Saved original-frame PNG reload is pixel-exact: **{summary['saved_first_frame_reload_exact']}**.", "",
        "Region metadata contains area (pixels), centroid (x=column, y=row, zero-based pixel coordinates), "
        "bounding box [xmin,xmax) x [ymin,ymax), mean RGB in original 0..255 intensity units, "
        "and sorted 4-boundary neighbour IDs. RGB means come from the unchanged original BGR pixels. "
        "Adjacency is symmetric and excludes self-neighbours. No mean Lab measurements are exported. "
        "The colour-map PNG uses deterministic cosmetic colours and is not the label map.", "",
        "## Independent representative-frame segmentations", "",
        "Repeated label numbers are local to each image; they do not represent temporal correspondences. "
        "Only the first-frame .npy/CSV/adjacency are initialization artifacts for Stage 3.", "",
        "| Frame index | Timestamp (s) | Actual regions | Area sum | Coverage | Disconnected | SLIC / total (s) |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ])
    for sample in summary["samples"]:
        val = sample["validation"]
        lines.append(f"| {sample['frame_index']} | {sample['timestamp_seconds']:.9f} | {val['unique_label_count']} | "
                     f"{val['area_sum_pixels']} | {val['assigned_pixel_percentage']:.1f}% | {val['disconnected_label_count']} | "
                     f"{sample['timing']['slic_seconds']:.6f} / {sample['timing']['total_segmentation_seconds']:.6f} |")
    lines.extend([
        "", "Video timestamps are decoder-reported CAP_PROP_POS_MSEC when valid, with nominal index/FPS recorded separately. "
        "They do not prove actual acquisition timing or reference synchronization. No clock correction was attempted.", "",
        "## Input integrity and Stage 1 preservation", "",
        f"Video SHA256 before/after: `{summary['input_integrity']['video_sha256_before']}` / "
        f"`{summary['input_integrity']['video_sha256_after']}`. "
        f"Matches available Stage 1 video baseline: `{summary['input_integrity']['matches_stage1_video_baseline']}`.", "",
        f"Stage 1 output manifest unchanged: `{summary['input_integrity']['stage1_outputs_unchanged']}`. "
        "Original video and reference files were not written. The original reference file is not opened by Stage 2.", "",
        "## Output files", "", "```text", *summary["outputs"], "```", "",
        "## Tests, visual review and limitations", "",
        "This executable report records the runtime checks above. Separate unittest regression results, "
        "independent overlay checks, and visual observations are recorded in the post-execution review below when available. "
        "Whole-frame regions intentionally include background, clothing and other scene content. "
        "No face detection, landmarks, skin segmentation, cropping, resizing, normalization, filtering, temporal tracking, "
        "optical flow, RGB time series, pulse extraction, HR estimation, or ground-truth-driven tuning was performed. "
        "The earlier FFmpeg failure remains outside scope; the working MSMF backend is reused. "
        "Spatial validity does not establish temporal stability or physiological usefulness.", "",
        "The first-frame label map and spatial region metadata pass the implemented initialization checks. "
        "Stage 3 must validate tracking separately. Stage 2 does not claim persistent IDs or physiological quality.", "",
    ])
    path.write_text("\n".join(lines), encoding="utf-8")


def run(args) -> dict:
    video = args.video.resolve()
    output = args.output_dir.resolve()
    stage1_dir = (PROJECT_DIR / "outputs" / "stage1").resolve()
    if output == stage1_dir or stage1_dir in output.parents or output in stage1_dir.parents:
        raise ValueError("Stage 2 output directory must not overlap Stage 1 outputs")
    if not video.is_file():
        raise ValueError(f"Video does not exist: {video}")
    before_manifest = directory_hashes(stage1_dir)
    video_before = file_hash(video)
    baseline = None
    expected_samples = None
    if args.stage1_summary.is_file():
        # Read video fields only; PPG, HR and reference timestamps are never used.
        previous = json.loads(args.stage1_summary.read_text(encoding="utf-8"))
        baseline = previous.get("input_integrity", {}).get("after", {}).get(str(video))
        if previous.get("video", {}).get("path") == str(video):
            expected_samples = previous["video"]["representative_frames"]
            if [item["frame_index"] for item in expected_samples] != SAMPLE_INDICES:
                raise ValueError("Stage 1 indices do not match the specified Stage 2 smoke-test indices")
    if baseline is not None and video_before != baseline:
        raise ValueError("Original video hash differs from its Stage 1 baseline")
    output.mkdir(parents=True, exist_ok=True)
    samples_dir = output / "samples"
    samples_dir.mkdir(exist_ok=True)
    output_names = ["first_frame.png", "first_frame_boundaries.png", "first_frame_regions.png",
                    "first_frame_ids.png", "first_frame_labels.npy", "first_frame_regions.csv",
                    "first_frame_adjacency.json", "segmentation_comparison.png", "parameter_study.csv",
                    "stage2_summary.json", "stage2_verification_report.md"]
    output_paths = [output / name for name in output_names] + [
        samples_dir / f"frame_{index:04d}_boundaries.png" for index in SAMPLE_INDICES]
    for target in output_paths:
        if target.resolve() == video or (target.exists() and target.samefile(video)):
            raise ValueError(f"Output would overwrite the original video: {target}")
    study = []
    study_details = []
    samples = []
    first = None
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(2, 2, figsize=(12.8, 9.6), layout="constrained")
    try:
        with closing(sampled_video_frames(video, SAMPLE_INDICES, args.video_backend)) as frames:
            for frame, info in frames:
                index = info["frame_index"]
                print(f"Segmenting independent frame {index}...", flush=True)
                if expected_samples is not None:
                    expected = next(item for item in expected_samples if item["frame_index"] == index)
                    if not np.isclose(info["timestamp_seconds"], expected["timestamp_seconds"], atol=1e-6, rtol=0):
                        raise ValueError(f"Frame {index} timestamp differs from Stage 1")
                if index == 0:
                    default = None
                    for axis, target_count in zip(axes.ravel(), STUDY_TARGETS):
                        result = segment_frame(frame, target_count, args.compactness, args.iterations, args.min_element_size)
                        study.append(study_row(result))
                        study_details.append(result_summary(result))
                        axis.imshow(frame_for_matplotlib(boundary_overlay(frame, result.labels)))
                        axis.set_title(f"Target {target_count}; actual {len(result.regions)}; size {result.parameters['region_size_pixels']} px")
                        axis.axis("off")
                        if target_count == args.target_count:
                            default = result
                    if default is None:
                        default = segment_frame(frame, args.target_count, args.compactness, args.iterations, args.min_element_size)
                    save_image(output / "first_frame.png", frame)
                    save_image(output / "first_frame_boundaries.png", boundary_overlay(frame, default.labels))
                    save_image(output / "first_frame_regions.png", region_colour_image(default.labels))
                    save_image(output / "first_frame_ids.png", id_overlay(frame, default))
                    np.save(output / "first_frame_labels.npy", default.labels, allow_pickle=False)
                    reloaded = np.load(output / "first_frame_labels.npy", allow_pickle=False)
                    label_reload = bool(np.array_equal(reloaded, default.labels) and reloaded.dtype == default.labels.dtype)
                    frame_reload = bool(np.array_equal(cv2.imread(str(output / "first_frame.png")), frame))
                    if not label_reload or not frame_reload:
                        raise RuntimeError("Saved original image or lossless labels failed exact reload")
                    save_csv(output / "first_frame_regions.csv", default.regions)
                    save_json(output / "first_frame_adjacency.json", {
                        "frame_index": 0, "id_scope": "first-frame local initialization IDs only",
                        "neighbour_definition": "shared horizontal or vertical pixel boundary (4-neighbours)",
                        "coordinate_convention": "zero-based x=column, y=row; bbox [xmin,xmax) x [ymin,ymax)",
                        "csv_units": "area: pixels; centroids/bounds: pixels; mean RGB: original uint8 0..255 units",
                        "adjacency": default.adjacency,
                    })
                    first = {**info, **result_summary(default)}
                    result = default
                    height, width = frame.shape[:2]
                else:
                    if frame.shape != (height, width, 3) or frame.dtype != np.uint8:
                        raise ValueError(f"Frame dimensions/dtype changed at {index}")
                    result = segment_frame(frame, args.target_count, args.compactness, args.iterations, args.min_element_size)
                target_path = samples_dir / f"frame_{index:04d}_boundaries.png"
                save_image(target_path, boundary_overlay(frame, result.labels))
                samples.append({**info, **result_summary(result),
                                "id_scope": "independent spatial segmentation; not persistent across frames",
                                "boundary_image": str(target_path)})
        fig.suptitle("Independent first-frame SLIC comparison; full frame, same display scale")
        fig.savefig(output / "segmentation_comparison.png", dpi=120)
    finally:
        plt.close(fig)
    save_csv(output / "parameter_study.csv", study)
    video_after = file_hash(video)
    after_manifest = directory_hashes(stage1_dir)
    if video_before != video_after or before_manifest != after_manifest:
        raise RuntimeError("Input video or Stage 1 outputs changed during Stage 2")
    summary = {
        "stage": 2, "execution_status": "success", "video_path": str(video), "output_directory": str(output),
        "command": "..\\.venv\\Scripts\\python.exe stage2.py " + " ".join(args.command_arguments),
        "resolution": {"width": width, "height": height}, "first_frame": first,
        "parameter_study": study, "parameter_study_details": study_details, "samples": samples,
        "sample_indices_verified_against_stage1": expected_samples is not None,
        "saved_label_reload_exact": label_reload, "saved_first_frame_reload_exact": frame_reload,
        "input_integrity": {"video_sha256_before": video_before, "video_sha256_after": video_after,
                            "matches_stage1_video_baseline": video_before == baseline if baseline else None,
                            "stage1_outputs_unchanged": before_manifest == after_manifest,
                            "stage1_output_sha256_before": before_manifest, "stage1_output_sha256_after": after_manifest},
        "software": {"python": sys.version.split()[0], "opencv_runtime": cv2.__version__,
                     "numpy": np.__version__, "matplotlib": matplotlib.__version__},
        "ground_truth_used": False, "temporal_tracking_performed": False,
        "warnings": ["Target counts are approximate; 150 is provisional, not an optimum.",
                     "Video timestamps may represent nominal container timing, not acquisition times.",
                     "All sampled maps are independent; only first-frame labels are Stage 3 initialization.",
                     "Single-run wall-clock runtimes are not controlled performance benchmarks."],
        "outputs": [str(path) for path in output_paths],
    }
    save_json(output / "stage2_summary.json", summary)
    write_report(summary, output / "stage2_verification_report.md")
    print(json.dumps({"parameter_study": study, "first_frame_validation": first["validation"],
                      "sample_region_counts": [sample["validation"]["unique_label_count"] for sample in samples],
                      "summary": str(output / "stage2_summary.json")}, indent=2))
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage 2: full-frame SLIC, independent of reference measurements")
    candidates = [PROJECT_DIR / "dataset" / "subject1" / "vid.avi",
                  PROJECT_DIR.parent / "dataset" / "subject1" / "vid.avi", PROJECT_DIR.parent / "vid.avi"]
    parser.add_argument("--video", type=Path, default=next((path for path in candidates if path.is_file()), candidates[0]))
    parser.add_argument("--output-dir", type=Path, default=PROJECT_DIR / "outputs" / "stage2")
    parser.add_argument("--video-backend", choices=("auto", "any", "msmf", "ffmpeg"), default="auto")
    parser.add_argument("--stage1-summary", type=Path, default=PROJECT_DIR / "outputs" / "stage1" / "metadata_summary.json")
    parser.add_argument("--target-count", type=int, default=150)
    parser.add_argument("--compactness", type=float, default=10.0)
    parser.add_argument("--iterations", type=int, default=10)
    parser.add_argument("--min-element-size", type=int, default=25, help="connectivity threshold percent, 0..100")
    args = parser.parse_args()
    import shlex
    args.command_arguments = [shlex.quote(argument) for argument in sys.argv[1:]]
    try:
        run(args)
    except (OSError, ValueError, RuntimeError, cv2.error) as exc:
        print(f"Stage 2 failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
