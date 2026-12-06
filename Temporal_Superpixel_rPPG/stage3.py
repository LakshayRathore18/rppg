"""Video-only temporal superpixel baseline. Not IBIS or physiological extraction."""

import argparse
from collections import Counter
from contextlib import ExitStack, closing
import csv
from dataclasses import asdict
import gzip
import json
from pathlib import Path
import shlex
import shutil
import sys
from time import perf_counter

import cv2
import numpy as np

from src.label_storage import LabelChunkWriter, iter_label_maps, sha256_file
from src.region_tracker import MatchConfig, RegionTracker
from src.superpixel_segmentation import boundary_overlay, region_metadata, segment_frame, validate_segmentation
from src.temporal_propagation import FlowConfig, estimate_bidirectional, warp_persistent_labels
from src.tracking_analysis import distribution, enrich_frame_metrics, quantitative_review, validate_persisted_tracking
from src.tracking_visualization import save_tracking_plots, tracking_overlay
from src.video_loader import _open_video, sampled_video_frames, sequential_video_frames


PROJECT_DIR = Path(__file__).resolve().parent
BASE_SAMPLES = {0, 1, 2, 30, 149, 341, 683, 1025, 1367}
SEGMENTATION = {"target_count": 150, "compactness": 10.0, "iterations": 10, "min_element_size": 25}


def write_json(path, data):
    Path(path).write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def preserved_manifest():
    return {str(path.relative_to(PROJECT_DIR)): sha256_file(path)
            for stage in ("stage1", "stage2")
            for path in sorted((PROJECT_DIR / "outputs" / stage).rglob("*")) if path.is_file()}


class CSVStream:
    def __init__(self, stream):
        self.stream, self.writer = stream, None

    def write(self, row):
        if self.writer is None:
            self.writer = csv.DictWriter(self.stream, fieldnames=list(row))
            self.writer.writeheader()
        self.writer.writerow({key: json.dumps(value) if isinstance(value, (list, dict)) else value for key, value in row.items()})


def open_visualization(output, width, height, fps):
    for filename, codec in (("temporal_superpixels.mp4", "mp4v"), ("temporal_superpixels.avi", "MJPG")):
        path = output / filename
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*codec), fps, (width, height))
        if writer.isOpened():
            return writer, path, {"codec": codec, "backend": writer.getBackendName(), "fps_requested": fps}
        writer.release()
    raise RuntimeError("Neither MP4/mp4v nor AVI/MJPG VideoWriter opened")


def verify_visualization(path, expected_count, shape):
    capture = _open_video(path, "msmf")
    count = 0
    try:
        fps = float(capture.get(cv2.CAP_PROP_FPS))
        while True:
            ok, frame = capture.read()
            if not ok:
                break
            if frame is None or frame.shape[:2] != shape:
                raise RuntimeError("Visualization decoded with invalid dimensions")
            count += 1
    finally:
        capture.release()
    if count != expected_count:
        raise RuntimeError(f"Visualization contains {count} decoded frames, expected {expected_count}")
    return {"decoded_frames": count, "fps_reported": fps, "dimensions_verified": True}


def save_sample(output, frame, ids, rows, info, counts, prefix="frame"):
    index = info["frame_index"]
    clean = output / "samples" / f"{prefix}_{index:04d}_boundaries.png"
    fixed = output / "samples" / f"{prefix}_{index:04d}_fixed_ids.png"
    for path, image in ((clean, boundary_overlay(frame, ids)),
                        (fixed, tracking_overlay(frame, ids, rows, index, info["decoder_timestamp_seconds"], counts))):
        if not cv2.imwrite(str(path), image):
            raise OSError(f"Failed to write {path}")
    return [str(clean), str(fixed)]


def motion_triplets(output, video, frames, backend):
    """Select two high-motion transitions, separated >=30 frames; illustrative only."""
    centres = []
    for row in sorted(frames[1:-1], key=lambda r: (-r["motion_p95_pixels"], r["frame_index"])):
        index = row["frame_index"]
        if all(abs(index - selected) >= 30 for selected in centres):
            centres.append(index)
        if len(centres) == 2:
            break
    selected = sorted({i for centre in centres for i in (centre-1, centre, centre+1)})
    if not selected:
        return []
    metadata = {}
    with (output / "region_tracking_metadata.csv").open(newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            index = int(row["frame_index"])
            if index in selected:
                metadata.setdefault(index, []).append({"persistent_id": int(row["persistent_id"]),
                    "centroid_x_pixels": float(row["centroid_x_pixels"]), "centroid_y_pixels": float(row["centroid_y_pixels"])})
    maps = {}
    for index, labels, _, _ in iter_label_maps(output / "label_maps", verify_hashes=False):
        if index in selected:
            maps[index] = labels.copy()
    images = {}
    with closing(sampled_video_frames(video, selected, backend)) as sampled:
        for frame, info in sampled:
            index = info["frame_index"]
            counts = {"active": frames[index]["active_count"], "inherited": frames[index]["inherited_count"], "births": frames[index]["births"]}
            save_sample(output, frame, maps[index], metadata[index], {
                "frame_index": index, "decoder_timestamp_seconds": info["timestamp_seconds"]}, counts, prefix="motion")
            images[index] = tracking_overlay(frame, maps[index], metadata[index], index, info["timestamp_seconds"], counts)
    episodes = []
    for number, centre in enumerate(centres, 1):
        path = output / "samples" / f"motion_episode_{number:02d}_triplet.png"
        cv2.imwrite(str(path), np.concatenate([images[i] for i in (centre-1, centre, centre+1)], axis=1))
        episodes.append({"centre_frame": centre, "frame_indices": [centre-1, centre, centre+1],
                         "motion_p95_pixels": frames[centre]["motion_p95_pixels"], "path": str(path),
                         "selection": "highest valid-pixel backward-motion p95 transitions, >=30 frames apart; not annotated motion/accuracy"})
    return episodes


def write_report(summary, path):
    q = summary["quantitative_review"]
    lines = ["# Stage 3 Verification Report", "", "## Scope, inputs and commands", "",
        "This is a Farneback + current-frame SLIC + overlap-association baseline, not an exact IBIS implementation. "
        "Persistent IDs are correspondence hypotheses, not proof of identical tissue. No physiological extraction or reference evaluation was performed.", "",
        f"Video: `{summary['video']}`. Initialization: `{summary['initial_labels']}`.", "",
        "```powershell", summary["command"], "```", "",
        f"Run status: **{summary['status']}**. Frames: **{summary['processed_frames']}**, "
        f"indices **0..{summary['processed_frames']-1}**, transitions **{q['transition_count']}**. "
        f"First/last raw decoder timestamps: {summary['first_decoder_timestamp_seconds']:.9f} / {summary['last_decoder_timestamp_seconds']:.9f} s. "
        f"Last nominal timestamp: {summary['last_nominal_timestamp_seconds']:.9f} s. "
        f"Backend: {summary['backend']}; full resolution {summary['shape']}; metadata FPS {summary['fps_metadata']}.", "",
        f"Environment: `{json.dumps(summary['software'])}`. Dependencies were reused without installation or upgrades.", "",
        "## Motion, segmentation and assignment", "",
        f"Flow parameters: `{json.dumps(summary['flow_config'])}`. Units: pixels per consecutive frame pair, not pixels/s.", "",
        f"SLIC parameters: `{json.dumps(summary['segmentation_config'])}`. Explicit cv2.ximgproc.SLIC on uint8 Lab once per call; original BGR retained. "
        "Every current SLIC label is 4-connected after Stage 2 connectivity handling. Its local IDs are separate from persistent IDs.", "",
        f"Association parameters: `{json.dumps(summary['match_config'])}`.", "",
        "For each current pixel q, p=q+B(q). Previous int32 IDs use direct nearest-neighbour indexing floor(p+0.5), after continuous-coordinate bounds checks. "
        "Only forward vectors F(p) are bilinearly interpolated. Invalid/out-of-bounds/nonfinite or FB error >1.5px (default) samples become -1 in the temporary warp. "
        "Final maps have no negative/unassigned pixels. Consistency cannot prove visibility, particularly under occlusion/low texture.", "",
        "Candidate I is valid overlap, A_c is full current-region area and A_p is valid warped previous-region area. "
        "IoU=I/(A_c+A_p-I); current support=I/A_c; previous support=I/A_p; coverage=all valid warped pixels in the current region/A_c. "
        "Pair mean/median FB errors and median backward motion are computed over that pair's valid overlapping pixels. No appearance gate is used.", "",
        "Gates are inclusive. Only eligible candidates enter mutual-best IoU ranking in both directions. "
        "Equal IoU ties within 1e-12 are rejected even with zero requested margin. Otherwise top-minus-second eligible IoU must meet the margin in both directions; "
        "without a second eligible candidate the margin gate is inapplicable. Ascending opposite-side IDs define deterministic sort order, not arbitrary tie acceptance. "
        "No forced matches; at most one child/predecessor inherits. Births use monotone fresh int32 IDs; unmatched previous IDs retire immediately and cannot return across gaps.", "",
        "Potential splits/merges require >=10 overlap pixels and both supports >=0.10 by default. These overlap diagnostics are not proven lineage. "
        "Accepted/rejected positive-overlap candidate evidence is saved in candidate_matches.csv.gz. "
        "Confidence for accepted pairs is IoU * current support * valid coverage; it is a geometric heuristic, not a calibrated probability or physiological score. "
        "Initial/birth IoU, supports, predecessor and confidence are blank (unavailable), not perfect matches. "
        "Spatial validity and temporal match validity are distinct. Units and half-open bounding boxes follow Stage 2.", "",
        "## Quantitative tracking results", "",
        f"Active regions min / mean / max: {q['active_regions']['minimum']} / {q['active_regions']['mean']:.6f} / {q['active_regions']['maximum']}. "
        f"Distinct IDs: {q['distinct_ids']}. Births including initial / after frame zero: {q['births_including_initial']} / {q['births_after_initialization']}. "
        f"Retired IDs: {q['retired_ids']}; end-censored: {q['end_censored_ids']}; initial IDs still active finally: {q['initial_ids_active_at_final_frame']}/{q['initial_ids']}.", "",
        f"Accepted inherited observations: {q['accepted_inherited_observations']}; unmatched current observations: {q['unmatched_current_observations']}; "
        f"unmatched previous observations: {q['unmatched_previous_observations']}; current observation opportunities excluding frame zero: {q['current_observation_opportunities_excluding_frame_zero']}. "
        f"Transitions with zero inherited IDs: {q['frames_with_no_inherited_ids_excluding_zero']}.", "",
        "| Metric | Count | Mean | Median | p05 | p25 | p75 | p95 | p99 | Min / max |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    distributions = {"Retention inherited/previous": q["retention_per_transition"],
                     "Inherited/current fraction": q["inherited_fraction_of_current_regions"],
                     "All-pixel valid flow per transition": q["all_pixel_valid_flow_fraction_per_transition"],
                     **{f"Accepted {key}": value for key, value in q["accepted_match_distributions"].items()},
                     "Observed lifetime (frames)": q["lifetime_consecutive_observations"],
                     "Observed lifetime (nominal seconds)": q["lifetime_nominal_span_seconds"],
                     "Observed lifetime (decoder seconds)": q["lifetime_decoder_span_seconds"]}
    def fmt(value):
        return "unavailable" if value is None else f"{value:.6f}"
    for name, values in distributions.items():
        lines.append(f"| {name} | {values['count']} | " + " | ".join(fmt(values[key]) for key in ("mean", "median", "p05", "p25", "p75", "p95", "p99")) + f" | {fmt(values['minimum'])} / {fmt(values['maximum'])} |")
    lines += ["", q["denominators"], "", f"Pooled inherited/previous-active ratio: {q['pooled_retention_inherited_over_previous']}. "
              "Accepted-only IoU must be interpreted alongside unmatched counts and retention.", "",
              "### Observed long tracks and windows", "", "| Minimum observed span | Nominal count / % all IDs | Decoder count / % all IDs |", "| --- | --- | --- |"]
    for seconds, values in q["tracks_at_least_seconds"].items():
        lines.append(f"| {seconds} s | {values['nominal_count']} / {values['nominal_percentage_all_ids']:.6f}% | {values['decoder_count']} / {values['decoder_percentage_all_ids']:.6f}% |")
    lines += ["", q["window_definition"], "", "```json", json.dumps(q["twenty_second_windows_50_percent_overlap"], indent=2), "```", "",
              "Retrospective fraction of pixels in >=20s observed nominal tracks, across all frames: "
              + json.dumps(q["pixel_fraction_in_tracks_observed_at_least_20_nominal_seconds"]["distribution_over_frames"]) + ". "
              "Per-frame fractions are in the summary. End-censored observed durations are lower bounds, not known eventual lifetimes.", "",
              f"Event counts: `{json.dumps(q['event_counts'])}`. Candidate decisions: `{json.dumps(q['candidate_decision_counts'])}`.", "",
              "## Structural validation, storage and runtime", "",
              f"Initialization: `{json.dumps(summary['initialization_validation'])}`. Frame zero is the exact saved Stage 2 map; initial IDs equal local IDs, with no temporal match score.", "",
              f"Persisted full-sequence audit: `{json.dumps(summary['persisted_validation'])}`. "
              "It rechecks every compressed map, every active region's 4-connectivity/area/centroid/bounds, observation ages and gap-free lifecycles. "
              "Every chunk was compared pixel-exact to its in-memory maps immediately after writing. Chunk/file/map hashes are stored in label_maps/manifest.json.", "",
              f"Storage manifest: {summary['label_storage']['total_frames']} maps in {len(summary['label_storage']['chunks'])} chunks; "
              f"compressed map bytes {summary['label_storage']['compressed_bytes']}; uncompressed map bytes {summary['label_storage']['uncompressed_map_bytes']}. "
              f"Available disk bytes before run: {summary['disk_free_bytes_before']}. "
              "Only a bounded chunk (default 50 maps), consecutive frames and flows are buffered; no complete decoded-video/flow sequence is retained.", "",
              "Reload numeric maps with `from src.label_storage import iter_label_maps`; "
              "`for frame_index, labels, decoder_seconds, nominal_seconds in iter_label_maps('outputs/stage3/label_maps'): ...`. "
              "The lossy cosmetic video is never the label data.", "",
              f"Visualization: `{json.dumps(summary['visualization'])}`. Fixed ID colours use a deterministic integer hash. "
              "Original frames are the background; green boundaries, optional ID text and a header are drawing only. Writer success and exact decoded output count were checked.", "",
              f"Per-phase accumulated seconds: `{json.dumps(summary['runtime_phase_seconds'])}`. "
              f"Processing wall seconds / measured processing FPS: {summary['processing_wall_seconds']:.6f} / {summary['processing_fps']:.6f}. "
              f"Postprocessing seconds: {summary['postprocessing_seconds']:.6f}; wall seconds through final validation (excluding final JSON/report serialization): {summary['total_wall_seconds']:.6f}. "
              "Decode, flow, segmentation, association, and storage/visualization are timed separately; initialization and bookkeeping can add overhead. "
              "Storage/visualization includes CSV evidence, encoding, PNGs and chunk flush/reload. Postprocessing includes plots, persistence audit, motion-triplet replay and visualization decoding. No real-time claim.", "",
              f"Total output bytes excluding nested debug artifacts: {summary['output_bytes_before_final_report']}; this is measured before the final JSON/report write, "
              "so final exact file/byte totals are recorded by the post-execution review.", "",
              "## Preservation, tests and visual review", "",
              f"Input video SHA256 before / after: `{summary['integrity']['video_sha256_before']}` / `{summary['integrity']['video_sha256_after']}`. "
              f"Baseline matched: {summary['integrity']['matches_stage1_video_baseline']}. Stage 1/2 output manifest unchanged: {summary['integrity']['previous_outputs_unchanged']}.", "",
              "The ground-truth file was not opened, including for hashing. Prior-stage JSON is used only for video metadata/init/integrity. "
              "No face detector, landmarks, skin threshold, deep learning, crop/resize, RGB trace, CHROM, pulsatility, signal fusion, HR estimation or reference evaluation exists in this stage.", "",
              "Motion-episode selections (illustrative, not annotated tracking accuracy):", "", "```json", json.dumps(summary["motion_episodes"], indent=2), "```", "",
              "All automated and independent-review tests, example/sample paths, actual visual findings and any debugging deviations are documented in the post-execution addendum. "
              "The 25-longest-track plot is deliberately selected and must not substitute for aggregate all-ID statistics.", "",
              "## Readiness and limitations", "",
              f"Research readiness: {q['research_ready_for_stage4']}. {q['readiness_rule']} "
              "This baseline recomputes SLIC independently and can jitter, drift, fragment or mismatch regions; no annotation-based ID-switch rate or tissue accuracy can be inferred. "
              "Consistent flow and long IDs do not establish physiological validity. Low-texture background can appear stable while useful moving structures fragment. "
              "Reference synchronization is unchanged and unverified. No Stage 4 implementation was performed.", "",
              "## Output inventory", "", "```text", *summary["outputs"], "```", ""]
    Path(path).write_text("\n".join(lines), encoding="utf-8")


def run(args):
    started = perf_counter()
    args.flow.validate(); args.match.validate()
    if args.max_frames is not None and args.max_frames < 1:
        raise ValueError("max_frames must be positive")
    if args.chunk_size < 1:
        raise ValueError("chunk_size must be positive")
    output = args.output_dir.resolve()
    video = args.video.resolve()
    for stage in ("stage1", "stage2"):
        previous_dir = (PROJECT_DIR / "outputs" / stage).resolve()
        if output == previous_dir or previous_dir in output.parents or output in previous_dir.parents:
            raise ValueError("Stage 3 outputs must not overlap earlier-stage directories")
    if (output / "stage3_summary.json").exists() or (output / "label_maps").exists():
        raise ValueError("Output already contains a Stage 3 run; choose a fresh directory to preserve artifacts")
    before = preserved_manifest()
    stage1 = json.loads(args.stage1_summary.read_text(encoding="utf-8"))
    stage2 = json.loads(args.stage2_summary.read_text(encoding="utf-8"))
    expected = stage1["video"]
    video_hash = sha256_file(video)
    baseline = stage1["input_integrity"]["after"].get(str(video))
    if baseline is None or video_hash != baseline or str(video) != stage2["video_path"]:
        raise ValueError("Video path/hash does not match the verified Stage 1/2 initialization")
    init_labels = np.load(args.init_labels, allow_pickle=False)
    expected_shape = (expected["height"], expected["width"])
    if init_labels.shape != expected_shape or init_labels.dtype != np.int32:
        raise ValueError("Stage 2 initialization labels have the wrong shape/dtype")
    stage2_png = cv2.imread(str(args.init_labels.parent / "first_frame.png"), cv2.IMREAD_UNCHANGED)
    if stage2_png is None:
        raise ValueError("Cannot read the Stage 2 initialization image")
    if stage2["first_frame"]["parameters"]["algorithm"] != "cv2.ximgproc.SLIC" or any(
        stage2["first_frame"]["parameters"][key] != value for key, value in {
            "target_count": 150, "region_size_pixels": 45, "compactness_ruler": 10.0,
            "iterations": 10, "min_element_size_percent": 25}.items()):
        raise ValueError("Stage 2 initialization settings differ from this baseline")
    if args.init_labels.resolve() != (PROJECT_DIR / "outputs" / "stage2" / "first_frame_labels.npy").resolve():
        if sha256_file(args.init_labels) != sha256_file(PROJECT_DIR / "outputs" / "stage2" / "first_frame_labels.npy"):
            raise ValueError("Initialization labels differ from the exact Stage 2 default map")
    target_frames = min(args.max_frames or expected["frame_count_decoded"], expected["frame_count_decoded"])
    free = shutil.disk_usage(PROJECT_DIR).free
    raw_bytes = target_frames * int(np.prod(expected_shape)) * 4
    if free < raw_bytes + 256 * 1024 * 1024:
        raise OSError(f"Insufficient conservative disk budget: {free} free, {raw_bytes} uncompressed label bytes plus reserve")
    output.mkdir(parents=True, exist_ok=True); (output / "samples").mkdir(exist_ok=True)
    chunks = LabelChunkWriter(output / "label_maps", expected_shape, args.chunk_size)
    tracker = RegionTracker(args.match)
    metrics = []; accepted_metrics = {key: [] for key in ("iou", "current_support", "previous_support", "valid_flow_coverage", "motion_median_pixels", "fb_error_mean_pixels", "fb_error_median_pixels", "tracking_confidence")}
    event_counts, candidate_reasons = Counter(), Counter()
    phase_totals = {key: 0.0 for key in ("decoding", "flow", "segmentation", "association", "storage_visualization")}
    previous_frame = ids = None
    visualization = None
    processing_start = perf_counter()
    with ExitStack() as stack:
        writers = {name: CSVStream(stack.enter_context((output / name).open("w", newline="", encoding="utf-8")))
                   for name in ("frame_tracking_metrics.csv", "region_tracking_metadata.csv", "tracking_events.csv")}
        evidence = CSVStream(stack.enter_context(gzip.open(output / "candidate_matches.csv.gz", "wt", newline="", encoding="utf-8")))
        stream = stack.enter_context(closing(sequential_video_frames(video, args.video_backend, args.max_frames,
            expected["frame_count_decoded"], expected["decoder_timestamps_seconds"])))
        try:
            while True:
                frame_start = perf_counter(); phase = {key: 0.0 for key in phase_totals}
                t = perf_counter()
                try:
                    frame, info = next(stream)
                except StopIteration:
                    break
                phase["decoding"] = perf_counter() - t
                index = info["frame_index"]; timestamp = info["decoder_timestamp_seconds"]; nominal = info["nominal_timestamp_seconds"]
                if frame.shape[:2] != expected_shape or not np.isclose(info["fps_metadata"], expected["fps_metadata"], atol=1e-9, rtol=0):
                    raise ValueError("Decoded video dimensions/FPS differ from Stage 1")
                previous_count = len(tracker.active_ids)
                warped = None
                if index == 0:
                    t = perf_counter()
                    if not np.array_equal(frame, stage2_png):
                        raise ValueError("Decoded first-frame pixels differ from the Stage 2 initialization image")
                    regions, adjacency = region_metadata(frame, init_labels)
                    initialization = validate_segmentation(init_labels, regions, adjacency)
                    if initialization["unique_label_count"] != stage2["first_frame"]["validation"]["unique_label_count"]:
                        raise ValueError("Initial region count differs from Stage 2")
                    with (args.init_labels.parent / "first_frame_regions.csv").open(newline="", encoding="utf-8") as saved_stream:
                        saved_regions = list(csv.DictReader(saved_stream))
                    saved_adjacency = json.loads((args.init_labels.parent / "first_frame_adjacency.json").read_text(encoding="utf-8"))["adjacency"]
                    if len(saved_regions) != len(regions) or saved_adjacency != {str(key): value for key, value in adjacency.items()}:
                        raise ValueError("Initialization does not agree with Stage 2 region/adjacency artifacts")
                    for current_region, saved_region in zip(regions, saved_regions):
                        for key, value in current_region.items():
                            if key == "neighbour_ids":
                                agrees = value == json.loads(saved_region[key])
                            else:
                                agrees = np.isclose(float(saved_region[key]), value, atol=1e-9, rtol=0)
                            if not agrees:
                                raise ValueError(f"Initialization metadata differs from Stage 2: ID {current_region['local_id']}, {key}")
                    initialization.update(first_frame_pixels_exact=True, stage2_csv_and_adjacency_exact=True)
                    ids, rows, events = tracker.initialize(init_labels, regions, timestamp, nominal)
                    if not np.array_equal(ids, init_labels):
                        raise RuntimeError("Frame-zero IDs differ from exact Stage 2 map")
                    candidates = []
                    phase["association"] = perf_counter() - t
                    visualization, viz_path, viz_info = open_visualization(output, expected_shape[1], expected_shape[0], info["fps_metadata"])
                else:
                    t = perf_counter()
                    forward, backward = estimate_bidirectional(previous_frame, frame, args.flow)
                    warped = warp_persistent_labels(ids, forward, backward, args.flow.fb_threshold_pixels)
                    phase["flow"] = perf_counter() - t
                    t = perf_counter()
                    segmentation = segment_frame(frame, **SEGMENTATION)
                    phase["segmentation"] = perf_counter() - t
                    t = perf_counter()
                    ids, rows, events, candidates = tracker.update(segmentation.labels, segmentation.regions, warped, index, timestamp, nominal)
                    phase["association"] = perf_counter() - t
                if ids.dtype != np.int32 or ids.shape != expected_shape or np.any(ids < 0) or np.unique(ids).size != len(rows) or sum(row["area_pixels"] for row in rows) != ids.size:
                    raise RuntimeError(f"Persistent-map spatial invariant failed at {index}")
                inherited_rows = [row for row in rows if row["match_status"] == "inherited"]
                inherited = len(inherited_rows); births = len(rows) - inherited
                retirements = sum(event["event"] == "retirement" for event in events)
                for row in inherited_rows:
                    for key in accepted_metrics:
                        accepted_metrics[key].append(row[key])
                counts = {"active": len(rows), "inherited": inherited, "births": births}
                if warped is None:
                    flow_fraction = motion_median = motion_p95 = fb_mean = None
                    forward_finite = backward_finite = None
                    invalid_backward = invalid_forward = inconsistent = None
                else:
                    flow_fraction = warped.diagnostics["valid_flow_fraction"]
                    motion = warped.motion[warped.valid]
                    motion_median = float(np.median(motion)) if motion.size else None
                    motion_p95 = float(np.percentile(motion, 95)) if motion.size else 0.0
                    fb_mean = float(np.mean(warped.fb_error[warped.valid])) if motion.size else None
                    forward_finite = warped.diagnostics["forward_finite_fraction"]
                    backward_finite = warped.diagnostics["backward_finite_fraction"]
                    invalid_backward = warped.diagnostics["out_of_bounds_or_nonfinite_backward_pixels"]
                    invalid_forward = warped.diagnostics["unsupported_forward_samples"]
                    inconsistent = warped.diagnostics["inconsistent_pixels"]
                t = perf_counter()
                for row in rows:
                    writers["region_tracking_metadata.csv"].write(row)
                for event in events:
                    event_counts[event["event"]] += 1
                    writers["tracking_events.csv"].write({"frame_index": index, "decoder_timestamp_seconds": timestamp, **event})
                for candidate in candidates:
                    candidate_reasons[candidate["reason"]] += 1
                    evidence.write({"frame_index": index, **candidate})
                chunks.append(ids, index, timestamp, nominal)
                video_image = tracking_overlay(frame, ids, rows, index, timestamp, counts, draw_ids=False)
                visualization.write(video_image)
                if index in BASE_SAMPLES:
                    save_sample(output, frame, ids, rows, info, counts)
                phase["storage_visualization"] = perf_counter() - t
                metric = {"frame_index": index, "decoder_timestamp_seconds": timestamp, "nominal_timestamp_seconds": nominal,
                          "active_count": len(rows), "previous_active_count": previous_count, "inherited_count": inherited,
                          "births": births, "retirements": retirements, "retention": inherited / previous_count if index else None,
                          "inherited_fraction_current": inherited / len(rows) if index else None, "valid_flow_fraction": flow_fraction,
                          "accepted_iou_mean": float(np.mean([row["iou"] for row in inherited_rows])) if inherited_rows else None,
                          "motion_median_pixels": motion_median, "motion_p95_pixels": motion_p95, "fb_error_mean_pixels": fb_mean,
                          "forward_finite_fraction": forward_finite, "backward_finite_fraction": backward_finite,
                          "out_of_bounds_or_nonfinite_backward_pixels": invalid_backward,
                          "unsupported_forward_samples": invalid_forward, "inconsistent_pixels": inconsistent,
                          "area_sum_pixels": ids.size, "spatial_valid": True,
                          **{key + "_seconds": value for key, value in phase.items()},
                          "frame_total_seconds": perf_counter() - frame_start}
                metrics.append(metric); writers["frame_tracking_metrics.csv"].write(metric)
                for key in phase_totals:
                    phase_totals[key] += phase[key]
                previous_frame = frame
                if index % 30 == 0:
                    print(f"frame {index}/{target_frames-1}: active={len(rows)} inherited={inherited} births={births} retention={metric['retention']}", flush=True)
        finally:
            if visualization is not None:
                visualization.release()
    if len(metrics) != target_frames:
        raise RuntimeError(f"Processed {len(metrics)} frames, expected {target_frames}")
    t = perf_counter(); label_manifest = chunks.close(); phase_totals["storage_visualization"] += perf_counter() - t
    processing_seconds = perf_counter() - processing_start
    post_start = perf_counter()
    full = len(metrics) == expected["frame_count_decoded"]
    lifetimes = tracker.lifetimes("end_of_video" if full else "max_frames_prefix")
    with (output / "track_lifetimes.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = CSVStream(stream)
        for row in lifetimes:
            writer.write(row)
    validation = validate_persisted_tracking(output, lifetimes, metrics)
    review = quantitative_review(output, metrics, lifetimes, accepted_metrics, event_counts, candidate_reasons,
                                  tracker.initial_ids, tracker.active_ids)
    enrich_frame_metrics(output)
    viz_info.update(verify_visualization(viz_path, len(metrics), expected_shape)); viz_info["path"] = str(viz_path)
    episodes = motion_triplets(output, video, metrics, args.video_backend)
    save_tracking_plots(output, metrics, [{"match_status": "inherited", "iou": value} for value in accepted_metrics["iou"]], lifetimes, review)
    video_after = sha256_file(video)
    after = preserved_manifest()
    if video_after != video_hash or before != after:
        raise RuntimeError("Original video or Stage 1/2 artifacts changed during tracking")
    output_files = [path for path in sorted(output.rglob("*")) if path.is_file() and "debug" not in path.relative_to(output).parts]
    summary = {
        "stage": 3, "status": "complete_video" if full else "complete_requested_prefix", "video": str(video),
        "initial_labels": str(args.init_labels.resolve()), "processed_frames": len(metrics), "expected_full_frames": expected["frame_count_decoded"],
        "first_decoder_timestamp_seconds": metrics[0]["decoder_timestamp_seconds"],
        "last_decoder_timestamp_seconds": metrics[-1]["decoder_timestamp_seconds"], "last_nominal_timestamp_seconds": metrics[-1]["nominal_timestamp_seconds"],
        "backend": info["decoder_backend"], "shape": list(expected_shape), "fps_metadata": info["fps_metadata"],
        "raw_decoder_timestamps_match_stage1": True, "no_failed_read_skipped": True,
        "flow_config": asdict(args.flow), "match_config": asdict(args.match), "segmentation_config": SEGMENTATION,
        "initialization_validation": initialization, "persisted_validation": validation, "label_storage": label_manifest,
        "quantitative_review": review, "visualization": viz_info, "motion_episodes": episodes,
        "runtime_phase_seconds": phase_totals, "processing_wall_seconds": processing_seconds,
        "processing_fps": len(metrics) / processing_seconds, "postprocessing_seconds": perf_counter() - post_start,
        "total_wall_seconds": perf_counter() - started, "disk_free_bytes_before": free,
        "output_bytes_before_final_report": sum(path.stat().st_size for path in output_files),
        "software": {"python": sys.version.split()[0], "opencv": cv2.__version__, "numpy": np.__version__,
                     "opencv_threads": cv2.getNumThreads()},
        "integrity": {"video_sha256_before": video_hash, "video_sha256_after": video_after,
                      "matches_stage1_video_baseline": video_hash == baseline, "previous_outputs_unchanged": before == after,
                      "previous_output_sha256_before": before, "previous_output_sha256_after": after,
                      "ground_truth_file_opened": False},
        "command": "..\\.venv\\Scripts\\python.exe stage3.py " + " ".join(shlex.quote(value) for value in sys.argv[1:]),
        "outputs": [str(path) for path in output_files] + [str(output / "stage3_summary.json"), str(output / "stage3_verification_report.md")],
    }
    write_json(output / "stage3_summary.json", summary)
    write_report(summary, output / "stage3_verification_report.md")
    print(json.dumps({"status": summary["status"], "frames": len(metrics), "distinct_ids": review["distinct_ids"],
                      "mean_retention": review["retention_per_transition"]["mean"], "long_tracks": review["tracks_at_least_seconds"],
                      "persisted_validation": validation, "processing_fps": summary["processing_fps"],
                      "summary": str(output / "stage3_summary.json")}, indent=2), flush=True)
    return summary


def main():
    parser = argparse.ArgumentParser(description="Stage 3: video-only temporal superpixel baseline")
    parser.add_argument("--video", type=Path, default=PROJECT_DIR.parent / "vid.avi")
    parser.add_argument("--video-backend", choices=("auto", "msmf"), default="msmf", help="reuse the verified MSMF input path")
    parser.add_argument("--init-labels", type=Path, default=PROJECT_DIR / "outputs/stage2/first_frame_labels.npy")
    parser.add_argument("--stage1-summary", type=Path, default=PROJECT_DIR / "outputs/stage1/metadata_summary.json")
    parser.add_argument("--stage2-summary", type=Path, default=PROJECT_DIR / "outputs/stage2/stage2_summary.json")
    parser.add_argument("--output-dir", type=Path, default=PROJECT_DIR / "outputs/stage3")
    parser.add_argument("--max-frames", type=int)
    parser.add_argument("--chunk-size", type=int, default=50)
    for name, default, kind in (("pyr-scale", .5, float), ("levels", 3, int), ("winsize", 21, int),
                                ("flow-iterations", 3, int), ("poly-n", 5, int), ("poly-sigma", 1.2, float),
                                ("fb-threshold", 1.5, float), ("min-iou", .35, float), ("min-current-support", .5, float),
                                ("min-previous-support", .5, float), ("min-valid-coverage", .6, float), ("ambiguity-margin", .05, float)):
        parser.add_argument("--" + name, type=kind, default=default)
    args = parser.parse_args()
    args.flow = FlowConfig(args.pyr_scale, args.levels, args.winsize, args.flow_iterations, args.poly_n, args.poly_sigma, 0, args.fb_threshold)
    args.match = MatchConfig(args.min_iou, args.min_current_support, args.min_previous_support, args.min_valid_coverage, args.ambiguity_margin)
    try:
        run(args)
    except (OSError, ValueError, RuntimeError, KeyError, cv2.error) as exc:
        print(f"Stage 3 failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
