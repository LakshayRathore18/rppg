"""Stage 11 entry points for detector smoke, prediction freeze and evaluation."""

import argparse
from collections import Counter
from contextlib import closing
import csv
from dataclasses import asdict
import gzip
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import sys
from time import perf_counter

import cv2
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import scipy

from src.candidate_signals import Extractor, Settings
from src.face_roi_baseline import (CASCADE, CLOCK_FIELDS, DETECTOR, METHODS, ROI, HaarProcess,
                                   extract_candidates, guard_reference, roi_observation, score_window)
from src.heart_rate import TIE_RELATIVE_TOLERANCE
from src.label_storage import sha256_file
from src.pulsatility import plan_windows
from src.video_loader import sequential_video_frames
from stage7 import read_json, write_csv, write_json
from stage8 import read_csv
from stage10 import load_handoff

PROJECT = Path(__file__).resolve().parent
OUTPUTS = PROJECT / "outputs"
VIDEO = PROJECT.parent / "vid.avi"
REFERENCE = PROJECT.parent / "ground_truth.txt"
DETECTOR_PYTHON = PROJECT.parent / ".venv/Scripts/python.exe"
XML = PROJECT.parent / ".venv/Lib/site-packages/cv2/data" / CASCADE
EXAMPLES = (0, 296, 592, 683, 888, 1367)
ORIGINAL_STAGE_DIRS = tuple(OUTPUTS / f"stage{s}" for s in (1, 2, 3, "3_1", "3_2", 4, 5, 6, 7, 8, 9, 10))
BASELINE_FILES = (
    "stage11_config.json", "baseline_roi_rgb.csv.gz", "baseline_candidate_signals.csv.gz",
    "baseline_heart_rate_windows.csv", "detection_diagnostics.json", "test_results.txt",
)
PIPELINES = ("face_roi_pos", "face_roi_chrom", "superpixel_pos", "superpixel_chrom")
COMPARISONS = {
    "roi_vs_superpixel_pos": (PIPELINES[0], PIPELINES[2]),
    "roi_vs_superpixel_chrom": (PIPELINES[1], PIPELINES[3]),
    "roi_pos_vs_chrom": PIPELINES[:2],
    "superpixel_pos_vs_chrom": PIPELINES[2:],
    "all_four": PIPELINES,
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def command():
    return subprocess.list2cmdline([sys.executable, "-B", *sys.argv])


def environment():
    return dict(interpreter=sys.executable, python=platform.python_version(), platform=platform.platform(),
                cpu=platform.processor(), opencv=cv2.__version__, numpy=np.__version__,
                scipy=scipy.__version__, matplotlib=matplotlib.__version__)


def prior_stats():
    return {p.as_posix(): (p.stat().st_size, p.stat().st_mtime_ns)
            for root in ORIGINAL_STAGE_DIRS for p in root.rglob("*") if p.is_file()}


def digests(paths):
    return {str(p.resolve()): sha256_file(p) for p in sorted(set(paths))}


def verify_hashes(records, root=PROJECT):
    for name, digest in records.items():
        path = root / name
        require(sha256_file(path) == digest, f"Hash mismatch: {path}")


def validate_freeze(folder):
    manifest = read_json(folder / "baseline_prediction_freeze.json")
    require(manifest["phase"] == "predictions_frozen", "The prediction phase is incomplete")
    records = manifest["output_sha256"]
    require(set(BASELINE_FILES) <= records.keys(), "Prediction freeze is missing required outputs")
    require(all((folder / name).resolve().is_relative_to(folder.resolve()) for name in records),
            "Frozen manifest contains an external path")
    verify_hashes(records, folder)
    verify_hashes(manifest["input_sha256"])
    return manifest


def write_gzip(path, rows):
    with gzip.open(path, "wt", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, tuple(rows[0]))
        writer.writeheader()
        for row in rows:
            writer.writerow({k: json.dumps(v) if isinstance(v, (tuple, list, dict)) else v
                             for k, v in row.items()})


def video_inputs():
    metadata_path = OUTPUTS / "stage1/metadata_summary.json"
    stage4_path = OUTPUTS / "stage4/stage4_summary.json"
    stage3_path = OUTPUTS / "stage3/stage3_summary.json"
    metadata, stage4, stage3 = map(read_json, (metadata_path, stage4_path, stage3_path))
    video = metadata["video"]
    archived = metadata["input_integrity"]["before"]
    require(Path(video["path"]).resolve() == VIDEO and Path(stage4["input_video"]).resolve() == VIDEO,
            "Source path disagrees with Stage 1/4")
    require(Path(stage4["source_stage3"]).resolve() == stage3_path.parent
            and stage4["frames"] == video["frame_count_decoded"] == stage3["processed_frames"]
            and stage4["shape"] == [video["height"], video["width"]] == stage3["shape"]
            and stage4["fps_metadata"] == video["fps_metadata"] == stage3["fps_metadata"]
            and stage4["decoder_backend"] == video["decoder_backend"] == stage3["backend"] == "MSMF",
            "Stage 1/3/4 source geometry or clock disagreement")
    require((stage4["first_decoder_seconds"], stage4["last_decoder_seconds"])
            == (video["decoder_timestamps_seconds"][0], video["decoder_timestamps_seconds"][-1]),
            "Stage 4 decoder endpoints disagree with Stage 1")
    records = stage4["integrity"]["input_sha256_before"]
    require(records == stage4["integrity"]["input_sha256_after"]
            and records[str(VIDEO)] == archived[str(VIDEO)]
            == metadata["input_integrity"]["after"][str(VIDEO)]
            == stage3["integrity"]["video_sha256_before"] == stage3["integrity"]["video_sha256_after"],
            "Source video digest disagrees across manifests")
    verify_hashes(records)
    return video, stage4, set(map(Path, records)) | {stage4_path}


def checked_frame(frame, info, video, index):
    require(frame.shape == (video["height"], video["width"], 3)
            and info["frame_index"] == index
            and info["decoder_backend"] == video["decoder_backend"]
            and info["fps_metadata"] == video["fps_metadata"]
            and info["frame_count_metadata"] == video["frame_count_decoded"]
            and info[CLOCK_FIELDS[0]] == video["decoder_timestamps_seconds"][index]
            and info[CLOCK_FIELDS[1]] == index / video["fps_metadata"],
            f"Native decoder handoff disagrees at frame {index}")


def write_examples(folder, featured):
    fig, axes = plt.subplots(len(featured), 2, figsize=(8, 2.55 * len(featured)), squeeze=False)
    for (row, original, overlay), (left, right) in zip(featured, axes, strict=True):
        index = row["frame_index"]
        for axis, name, image in ((left, "original", original), (right, "overlay", overlay)):
            path = folder / f"frame_{index:04d}_{name}.png"
            require(cv2.imwrite(str(path), image), f"Failed to save {path}")
            axis.imshow(image[..., ::-1])
            axis.set_title(f"Frame {index} · {name}" if name == "original"
                           else f"Frame {index} · {row['roi_status']} ({row['detection_count']} faces)")
            axis.axis("off")
    fig.tight_layout()
    fig.savefig(folder / "roi_examples.png", dpi=130)
    plt.close(fig)


def frame_overlay(frame, row):
    overlay = frame.copy()
    for x, y, width, height in row["detections"]:
        cv2.rectangle(overlay, (x, y), (x + width - 1, y + height - 1), (0, 210, 255), 2)
    if row["roi_xyxy"] is not None:
        left, top, right, bottom = row["roi_xyxy"]
        cv2.rectangle(overlay, (left, top), (right - 1, bottom - 1), (44, 235, 80), 2)
    return overlay


def extract_video(folder, video, stage4, detector_python, cascade, limit=None):
    saved = {entry["frame_index"]: Path(entry["path"]) for entry in video["representative_frames"]}
    stage4_checks = stage4["validation"]["independent_original_pixel_checks"]
    map_root = OUTPUTS / "stage3/label_maps"
    chunks = read_json(map_root / "manifest.json")["chunks"]
    inputs = set(saved.values())
    diagnostics = dict(stage1_lossless_frame_checks=[], stage4_original_region_mean_checks=[])
    rows, examples = [], []
    first_failure = None
    measure_seconds = Counter()
    total = video["frame_count_decoded"]
    with HaarProcess(detector_python, cascade, video["height"], video["width"]) as detector:
        diagnostics["detector"] = detector.identity
        diagnostics["worker_command"] = subprocess.list2cmdline(detector.command)
        with closing(sequential_video_frames(VIDEO, "msmf", max_frames=limit, expected_count=total,
                                             expected_timestamps=video["decoder_timestamps_seconds"])) as frames:
            while True:
                tick = perf_counter()
                item = next(frames, None)
                measure_seconds["msmf_decode"] += perf_counter() - tick
                if item is None:
                    break
                index = len(rows)
                frame, info = item
                checked_frame(frame, info, video, index)
                tick = perf_counter()
                boxes, fingerprint = detector.detect(frame, index)
                measure_seconds["raw_pipe_and_detection"] += perf_counter() - tick
                tick = perf_counter()
                row = info | dict(pixel_sha256=fingerprint) | roi_observation(frame, boxes)
                rows.append(row)
                failed = row["roi_status"] != "valid"
                is_first_failure = failed and first_failure is None
                if is_first_failure:
                    first_failure = index
                if index in EXAMPLES or is_first_failure or (limit is not None and index == limit - 1):
                    examples.append((row, frame.copy(), frame_overlay(frame, row)))
                if index in saved:
                    previous = cv2.imread(str(saved[index]), cv2.IMREAD_COLOR)
                    require(np.array_equal(frame, previous), f"Stage 1 lossless pixels differ at frame {index}")
                    diagnostics["stage1_lossless_frame_checks"].append(index)
                region_checks = [entry for entry in stage4_checks if entry["frame_index"] == index]
                if region_checks:
                    entry = next(c for c in chunks if c["first_frame"] <= index <= c["last_frame"])
                    chunk = map_root / entry["filename"]
                    expected = stage4["integrity"]["map_chunk_sha256"][chunk.name]
                    verify_hashes({chunk: expected})
                    inputs.add(chunk)
                    with np.load(chunk, allow_pickle=False) as archive:
                        offset = index - entry["first_frame"]
                        require(int(archive["frame_indices"][offset]) == index
                                and archive["decoder_timestamps"][offset] == info[CLOCK_FIELDS[0]]
                                and archive["nominal_timestamps"][offset] == info[CLOCK_FIELDS[1]],
                                "Stage 4 RGB spot-check map disagrees with frame clock")
                        labels = archive["maps"][offset]
                    for spot in region_checks:
                        pixels = frame[labels == spot["persistent_id"]]
                        require(len(pixels) == spot["area_pixels"]
                                and np.array_equal(pixels.mean(axis=0, dtype=np.float64)[::-1], spot["direct_rgb"]),
                                f"Stage 4 original region pixels disagree at frame {index}")
                        diagnostics["stage4_original_region_mean_checks"].append(
                            [index, spot["persistent_id"], len(pixels)])
                measure_seconds["measurement_and_checks"] += perf_counter() - tick

    require(len(rows) == (limit or total), "Unexpected decoded frame count")
    flags = np.asarray([row["roi_status"] == "valid" for row in rows])
    transitions = np.flatnonzero(np.diff(np.r_[False, ~flags, False]))
    areas = [row["roi_pixels"] for row in rows if row["roi_status"] == "valid"]
    diagnostics.update(
        actual_decoded_frames=len(rows), expected_source_frames=total, verified_read_termination=limit is None,
        dimensions=[video["width"], video["height"]], decoder_backend=video["decoder_backend"],
        fps=video["fps_metadata"], decoder_span_s=rows[-1][CLOCK_FIELDS[0]] - rows[0][CLOCK_FIELDS[0]],
        nominal_span_s=rows[-1][CLOCK_FIELDS[1]] - rows[0][CLOCK_FIELDS[1]],
        statuses=dict(Counter(r["roi_status"] for r in rows)),
        detection_counts=dict(Counter(str(r["detection_count"]) for r in rows)),
        valid_roi_frames=int(flags.sum()), detector_frame_denominator=len(rows),
        first_failure=first_failure, roi_area_pixels=dict(min=min(areas), median=float(np.median(areas)),
                                                          max=max(areas)) if areas else None,
        invalid_frame_runs_half_open=transitions.reshape(-1, 2).tolist(),
        runtime_seconds=dict(measure_seconds), exact_worker_payload_verified=len(rows),
    )
    write_gzip(folder / "baseline_roi_rgb.csv.gz", rows)
    write_examples(folder / "plots", examples)
    return diagnostics, inputs


def estimate_all(folder, rows, settings, spectral, floor, windows):
    segments, results, timing = extract_candidates(rows, settings)
    candidates = []
    for i, row in enumerate(rows):
        entry = {k: row[k] for k in ("frame_index", *CLOCK_FIELDS, "roi_status")}
        for method, out in results.items():
            valid = out.status[i] == "valid"
            entry.update({f"{method}_{k}": v for k, v in dict(
                candidate=float(out.values[i]) if valid else None, valid=valid, status=str(out.status[i]),
                contributions=int(out.count[i]), overlap_weight=float(out.weight[i])).items()})
        candidates.append(entry)
    write_gzip(folder / "baseline_candidate_signals.csv.gz", candidates)

    hr_rows = []
    fig, wave_axes = plt.subplots(2, 1, figsize=(10, 5), sharex=True, layout="constrained")
    psd_fig, psd_axes = plt.subplots(2, len(windows), figsize=(12, 5), layout="constrained", squeeze=False)
    diagnostics_fields = ("peak_psd", "peak_prominence_psd", "peak_concentration", "local_ratio_db",
                          "ratio_status", "harmonic_ambiguous", "harmonic_competitor_hz", "periodicity_correlation",
                          "periodicity_lag_samples", "band_power", "normalized_spectral_entropy",
                          "competing_peak_count", "strongest_competing_peak_hz", "strongest_competing_peak_psd",
                          "tied_dominant_bin_count", "normalization_stats")
    for j, (method, out) in enumerate(results.items()):
        axis = wave_axes[j]
        axis.plot([r[CLOCK_FIELDS[0]] for r in rows], out.values, lw=.7, color="0.62",
                  label="Per-frame candidate")
        for k, window in enumerate(windows):
            first, last = rows[window.first_frame], rows[window.stop_frame - 1]
            result, waveform, spectrum = score_window(window, rows, out, spectral, floor)
            if waveform is not None:
                samples = rows[window.first_frame:window.stop_frame]
                axis.plot([r[CLOCK_FIELDS[0]] for r in samples], waveform, lw=.7,
                          label=f"[{window.start:g}, {window.end:g}) detrended / scaled")
            target = psd_axes[j, k]
            target.set(title=f"{method.upper()} [{window.start:g}, {window.end:g}) s",
                       xlabel="Hz", ylabel="PSD", xlim=(spectral.low_hz, spectral.high_hz))
            if spectrum is None:
                target.text(.5, .55, "Unavailable", ha="center", transform=target.transAxes)
                target.text(.5, .36, result["estimate_reason"].replace("|", "\n"), ha="center",
                            fontsize=7, transform=target.transAxes)
            else:
                target.plot(*spectrum)
                if result["peak_hz"] is not None:
                    target.axvline(result["peak_hz"], color="#b54858", linestyle="--")
                elif result["estimate_reason"]:
                    target.text(.5, .95, result["estimate_reason"], ha="center", va="top",
                                fontsize=7, transform=target.transAxes)
            base = dict(source="stage11", run="haar_face_roi", stream="central_face", window_index=window.index,
                        start_seconds=window.start, end_seconds=window.end, method=method, population="native",
                        first_frame=window.first_frame, last_frame=window.stop_frame - 1,
                        first_decoder_seconds=first[CLOCK_FIELDS[0]], last_decoder_seconds=last[CLOCK_FIELDS[0]],
                        first_nominal_seconds=first[CLOCK_FIELDS[1]], last_nominal_seconds=last[CLOCK_FIELDS[1]],
                        frequency_resolution_hz=spectral.fps / window.count,
                        bpm_resolution=60 * (spectral.fps / window.count), candidate_sha256=sha256_file(folder / "baseline_candidate_signals.csv.gz"),
                        waveform_sha256=None)
            # Hash actual normalized samples, rather than labeling an upstream candidate file as a waveform.
            if waveform is not None:
                base["waveform_sha256"] = hashlib.sha256(waveform.astype("<f8").tobytes()).hexdigest()
            hr_rows.append(base | dict.fromkeys(diagnostics_fields) | result)
        axis.set_ylabel(method.upper())
        axis.legend(loc="upper right", fontsize=7)
    wave_axes[-1].set_xlabel("Decoder time (s)")
    fig.savefig(folder / "plots/baseline_waveforms.png", dpi=145)
    psd_fig.savefig(folder / "plots/baseline_psd.png", dpi=145)
    plt.close(fig)
    plt.close(psd_fig)
    write_csv(folder / "baseline_heart_rate_windows.csv", hr_rows)
    return dict(timing=timing, segments=[[s.start, s.stop] for s in segments],
                candidate_coverage={m: dict(valid_samples=int((r.status == "valid").sum()), denominator=len(rows),
                                            statuses=dict(Counter(r.status.tolist())), processing_windows=dict(r.windows),
                                            extractor_seconds=r.seconds) for m, r in results.items()})


def smoke(args, output):
    start = perf_counter()
    video, stage4, _ = video_inputs()
    output.mkdir()
    (output / "plots").mkdir()
    data, _ = extract_video(output, video, stage4, args.detector_python, args.cascade, limit=24)
    require(data["valid_roi_frames"] > 0, "Haar smoke did not yield an ROI to validate crop geometry")
    data.update(command=command(), environment=environment(), wall_seconds=perf_counter() - start)
    write_json(output / "smoke_summary.json", data)
    print(f"Haar smoke passed on {data['actual_decoded_frames']} MSMF frames.")


def predict(args, output):
    start = perf_counter()
    prior = prior_stats()
    video, stage4, inputs = video_inputs()
    directories = argparse.Namespace(stage8=OUTPUTS / "stage8", stage9=OUTPUTS / "stage9")
    input_hashes, stage8, stage9, frozen_windows, common, _, clock, _, _ = load_handoff(directories)
    inputs.update(input_hashes)
    s5_path, s6_path = OUTPUTS / "stage5/stage5_summary.json", OUTPUTS / "stage6/stage6_summary.json"
    s5, s6 = read_json(s5_path), read_json(s6_path)
    for manifest in (s5, s6, stage8):
        verify_hashes(manifest["input_sha256"])
        inputs.update(PROJECT / name for name in manifest["input_sha256"])
    s6_table = OUTPUTS / "stage6/window_summary.csv"
    verify_hashes({s6_table: s6["output_sha256"][s6_table.name]})
    inputs.update((s5_path, s6_path, s6_table))
    cfg8 = read_json(OUTPUTS / "stage8/stage8_config.json")
    cfg9 = stage9["configuration"]
    from src.pulsatility import Config
    spectral = Config(**cfg9["spectral_config"])
    require(s6["configuration"] == asdict(spectral)
            and stage8["source"] == s6["source"] == dict(source="stage4", run="original_cpu_stage3", stream="full_region"),
            "Stage 6/8/9 spectral or tracking provenance differs")
    settings = Settings(**{k: s5["configuration"][k] for k in Settings.__dataclass_fields__})
    require(settings.fps == spectral.fps == video["fps_metadata"]
            and settings.length == s5["configuration"]["window_samples"] == 48
            and s5["configuration"]["pos_stride"] == 1
            and s5["configuration"]["chrom_stride"] == settings.length // 2
            and s5["configuration"]["chrom_padlen"] == Extractor(settings).padlen
            and s5["configuration"]["std_ddof"] == 0
            and cfg9["dominant_power_tie_rtol"] == TIE_RELATIVE_TOLERANCE and cfg9["dominant_power_tie_atol"] == 0,
            "Saved Stage 5 or 9 settings disagree with the baseline")
    count = video["frame_count_decoded"]
    frames = list(range(count))
    decoder, nominal = zip(*(clock[i] for i in frames), strict=True)
    require(list(decoder) == video["decoder_timestamps_seconds"] and list(nominal) == [i / settings.fps for i in frames],
            "Stage 1 decoder and nominal clocks disagree with frozen Stage 8/9")
    windows, dropped, timing = plan_windows(frames, decoder, nominal, spectral)
    require(windows == frozen_windows and [(w.start, w.end, w.count) for w in windows]
            == [(0, 20, 593), (10, 30, 592), (20, 40, 592)], "Stage 6/9 primary window grid mismatch")
    planned = {w.index: (w.start, w.end, w.count) for w in windows}
    stage6_rows = read_csv(s6_table)
    require(len(stage6_rows) == 12 and all(planned[r["window_index"]] ==
            (r["start_seconds"], r["end_seconds"], r["expected_video_samples"]) for r in stage6_rows),
            "Stage 6 table differs from the primary grid")
    smoke_path = args.smoke / "smoke_summary.json"
    smoke_data = read_json(smoke_path)
    require(Path(smoke_data["detector"]["interpreter"]).resolve() == args.detector_python.resolve()
            and Path(smoke_data["detector"]["xml"]).resolve() == args.cascade.resolve()
            and smoke_data["detector"]["xml_sha256"] == sha256_file(args.cascade)
            and smoke_data["actual_decoded_frames"] == 24 and smoke_data["valid_roi_frames"] > 0,
            "The checked Haar smoke does not match the planned detector")
    test_text = args.test_results.read_text(encoding="utf-8-sig")
    require(test_text.strip().endswith("OK"), "A passing regression log is required")

    inputs.update((Path(__file__), PROJECT / "src/face_roi_baseline.py", PROJECT / "src/stage11_comparison.py",
                   PROJECT / "tests/test_face_roi_baseline.py", PROJECT / "README.md",
                   PROJECT.parent / "stages/stage_11_baseline_comparison_prompt.md",
                   smoke_path, args.test_results, args.cascade, args.detector_python))
    inputs.update(PROJECT / f"src/{name}.py" for name in
                  ("video_loader", "candidate_signals", "signal_fusion", "heart_rate", "pulsatility", "evaluation"))
    inputs.update(Path(entry["path"]) for entry in video["representative_frames"])
    for index in {spot["frame_index"] for spot in stage4["validation"]["independent_original_pixel_checks"]}:
        maps = OUTPUTS / "stage3/label_maps"
        chunk = next(entry for entry in read_json(maps / "manifest.json")["chunks"]
                     if entry["first_frame"] <= index <= entry["last_frame"])
        inputs.add(maps / chunk["filename"])
    before = digests(inputs)
    config = dict(protocol="Stage 11 Markdown and user-approved detector compatibility amendment",
                  retrospective=True, detector=smoke_data["detector"] | DETECTOR,
                  detector_amendment="CUDA OpenCV 5.1.0 disables xobjdetect, objdetect and cudaobjdetect. "
                  "Haar worker uses existing .venv. MSMF and analysis use unchanged .venv-cuda.",
                  decoder=dict(backend="MSMF", dtype="uint8", order="BGR", transfer="raw with per-frame SHA-256",
                               width=video["width"], height=video["height"], count=count, fps=settings.fps),
                  roi=dict(relative_percent_xy=ROI, lower="floor", upper="ceil", clip=True,
                           policy="accept one face only", mean="float64 RGB from native decoded pixels"),
                  missing="No tracking, fill, interpolation, bridging or shortened windows",
                  preview_frame_indices=EXAMPLES, stage5=s5["configuration"],
                  stage8_normalization=cfg8["normalization"], normalization_floor=cfg8["fusion"]["scale_floor"],
                  stage9=cfg9, windows=[asdict(w) for w in windows], dropped_windows=dropped,
                  clock_checks=timing, common_window_indices=[w.index for w in common],
                  planned_comparisons=COMPARISONS, expected_trailing_frames=count - windows[-1].stop_frame,
                  reference_guard="Python audit hook blocks original reference and all Stage 10 paths",
                  environment=environment(), input_sha256=before)
    output.mkdir()
    (output / "plots").mkdir()
    write_json(output / "stage11_config.json", config)
    (output / "test_results.txt").write_text(test_text, encoding="utf-8")
    extraction_start = perf_counter()
    data, checked_inputs = extract_video(output, video, stage4, args.detector_python, args.cascade)
    require(data["detector"] == smoke_data["detector"] and checked_inputs <= inputs,
            "Detector or checked decoder artifacts changed after config freeze")
    extract_seconds = perf_counter() - extraction_start
    rows = read_csv(output / "baseline_roi_rgb.csv.gz")
    require(all((row[CLOCK_FIELDS[0]], row[CLOCK_FIELDS[1]]) == clock[row["frame_index"]] for row in rows),
            "Saved RGB clock differs from frozen Stage 9 time basis")
    estimate_start = perf_counter()
    candidate_data = estimate_all(output, rows, settings, spectral, config["normalization_floor"], windows)
    estimate_seconds = perf_counter() - estimate_start
    write_json(output / "detection_diagnostics.json", data | candidate_data)
    verify_hashes(before)
    require(prior == prior_stats(), "Prior output inventory changed during prediction")
    input_after = digests(inputs)
    require(before == input_after, "Prediction inputs changed")
    frozen_outputs = {p.relative_to(output).as_posix(): sha256_file(p)
                      for p in sorted(output.rglob("*")) if p.is_file()}
    write_json(output / "baseline_prediction_freeze.json", dict(
        phase="predictions_frozen", command=command(), smoke=smoke_data,
        runtime_seconds=dict(full_prediction=perf_counter() - start, extraction_and_images=extract_seconds,
                             candidates_estimation_and_plots=estimate_seconds),
        input_sha256=before, input_sha256_after=input_after, output_sha256=frozen_outputs,
        previous_output_files_stat_checked=len(prior), reference_read=False, stage10_read=False,
    ))
    print(f"Froze baseline predictions in {output}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("smoke", "predict", "evaluate"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--detector-python", type=Path, default=DETECTOR_PYTHON)
    parser.add_argument("--cascade", type=Path, default=XML)
    parser.add_argument("--smoke", type=Path)
    parser.add_argument("--test-results", type=Path)
    parser.add_argument("--roi-review", default="Fixed-index overlays are available in the ROI examples plot.")
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to(OUTPUTS) or any(output.is_relative_to(p) for p in ORIGINAL_STAGE_DIRS):
        parser.error("Output must be under outputs/ and separate from Stages 1–10")
    if args.phase == "evaluate":
        from src.stage11_comparison import evaluate
        evaluate(output, args.roi_review)
    else:
        if args.phase == "predict" and (args.smoke is None or args.test_results is None):
            parser.error("predict requires --smoke and --test-results")
        with guard_reference(REFERENCE, OUTPUTS / "stage10"):
            (smoke if args.phase == "smoke" else predict)(args, output)


if __name__ == "__main__":
    main()
