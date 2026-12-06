"""Bounded Stage 3.1 experiments, separate from the preserved Stage 3 CLI."""
from collections import Counter
from contextlib import ExitStack, closing
import gzip
import json
from pathlib import Path
from time import perf_counter, process_time

import cv2
import numpy as np

from stage3 import CSVStream, SEGMENTATION, save_sample, write_json
from .adaptive_refinement import AdaptiveRefiner, RefinementConfig, geometry
from .flow_backend import FlowBackend
from .label_storage import LabelChunkWriter, iter_label_maps, sha256_file
from .region_tracker import RegionTracker, MATCH_FIELDS
from .superpixel_segmentation import segment_frame
from .temporal_propagation import warp_persistent_labels
from .tracking_analysis import distribution, quantitative_review, validate_persisted_tracking
from .video_loader import sequential_video_frames


def run(args, experiment=None):
    project = Path(__file__).resolve().parents[1]
    output = args.output_dir.resolve()
    if output.exists() and any(output.iterdir()):
        raise ValueError("Choose a fresh output directory; refusing to overwrite a run")
    if not 2 <= args.max_frames <= 150 or args.start_frame < 0 or args.start_frame + args.max_frames > 1368:
        raise ValueError("Stage 3.1 development runs require 2..150 consecutive frames within the video")
    flow = FlowBackend(args.flow_backend)
    print(f"Flow={flow.backend}; SLIC=cpu; association=cpu; fallback={flow.fallback_reason}", flush=True)
    if flow.backend == "cuda":
        proof = json.loads((project / "outputs/stage3_1/cuda_kernel_smoke.json").read_text())
        if not proof.get("passed") or proof.get("device", {}).get("name") != flow.device["name"]:
            raise RuntimeError("CUDA kernel smoke evidence is missing or incompatible; run cuda_smoke.py first")
    stage1 = json.loads((project / "outputs/stage1/metadata_summary.json").read_text())
    expected = stage1["video"]
    video = args.video.resolve()
    video_before = sha256_file(video)
    if video_before != "cbe1743bed513aa31c5177f73101dbee223beafa08255e406a44634d95a08a14":
        raise ValueError("Video differs from Stage 1 provenance")
    output.mkdir(parents=True)
    (output / "samples").mkdir()
    tracker, refiner = RegionTracker(), AdaptiveRefiner(RefinementConfig(interval=args.refresh_interval))
    if experiment is not None:
        experiment.start(output, refiner.config, args.variant)
        refiner = experiment.refiner or refiner
    frames, accepted_metrics, event_counts, candidate_reasons = [], {k: [] for k in MATCH_FIELDS + ("tracking_confidence", "valid_flow_coverage")}, Counter(), Counter()
    chunks = LabelChunkWriter(output / "label_maps", (480, 640), chunk_size=25)
    validity = LabelChunkWriter(output / "validity_maps", (480, 640), chunk_size=25)
    totals = Counter()
    previous = ids = None
    warmup = 0.0
    wall_start, cpu_start = perf_counter(), process_time()
    with ExitStack() as stack:
        writers = {name: CSVStream(stack.enter_context((output / name).open("w", newline="", encoding="utf-8")))
                   for name in ("frame_tracking_metrics.csv", "region_tracking_metadata.csv", "tracking_events.csv")}
        candidates_writer = CSVStream(stack.enter_context(gzip.open(output / "candidate_matches.csv.gz", "wt", newline="", encoding="utf-8"))) if args.diagnostics == "full" else None
        stream = stack.enter_context(closing(sequential_video_frames(video, "msmf", args.start_frame + args.max_frames,
            expected["frame_count_decoded"], expected["decoder_timestamps_seconds"])))
        for source_index in range(args.start_frame + args.max_frames):
            t = perf_counter()
            frame, info = next(stream)
            elapsed_decode = perf_counter() - t
            if source_index < args.start_frame:
                totals["prefix_decode_excluded_seconds"] += elapsed_decode
                continue
            index = source_index - args.start_frame
            phase = {"decoding_seconds": elapsed_decode}
            timestamp, nominal = info["decoder_timestamp_seconds"], info["nominal_timestamp_seconds"]
            old_count = len(tracker.active_ids)
            if index == 0:
                t = perf_counter()
                if source_index == 0:
                    local = np.load(project / "outputs/stage2/first_frame_labels.npy", allow_pickle=False)
                    initial_frame = cv2.imread(str(project / "outputs/stage2/first_frame.png"))
                    if not np.array_equal(frame, initial_frame):
                        raise ValueError("First frame differs from exact Stage 2 initialization")
                    regions = geometry(local)
                else:
                    init = segment_frame(frame, **SEGMENTATION)
                    local, regions = init.labels, init.regions
                ids, rows, events = tracker.initialize(local, regions, timestamp, nominal)
                np.save(output / "initial_labels.npy", local, allow_pickle=False)
                phase["initialization_seconds"] = perf_counter() - t
                t = perf_counter()
                flow.start(frame)
                for _ in range(2):
                    flow.step(frame)
                flow.start(frame)
                warmup = perf_counter() - t
                refiner.observe(frame, ids)
                reasons, candidates, warped = ["initialization"], [], None
                valid = np.zeros(ids.shape, bool)
            else:
                t = perf_counter()
                forward, backward = flow.step(frame)
                phase.update(flow.timings)
                raw_warp = warp_persistent_labels(ids, forward, backward, keep_source_indices=experiment is not None)
                phase["flow_and_warp_seconds"] = perf_counter() - t
                t = perf_counter()
                if experiment is not None:
                    local, regions, warped, reasons = experiment.partition(previous, frame, ids, raw_warp, backward, index)
                elif args.variant == "baseline":
                    seg = segment_frame(frame, **SEGMENTATION)
                    local, regions, warped, reasons = seg.labels, seg.regions, raw_warp, ["baseline_every_frame"]
                else:
                    local, regions, warped, reasons = refiner.refine(previous, frame, ids, raw_warp, backward, index)
                phase["segmentation_refinement_seconds"] = perf_counter() - t
                t = perf_counter()
                ids, rows, events, candidates = tracker.update(local, regions, warped, index, timestamp, nominal)
                inherited_ids = np.array([r["persistent_id"] for r in rows if r["temporal_match_valid"]], np.int32)
                valid = warped.valid & (warped.labels == ids) & np.isin(ids, inherited_ids)
                if experiment is None or experiment.refiner is not None:
                    refiner.observe(frame, ids)
                phase["association_and_anchor_seconds"] = perf_counter() - t
            inherited = [r for r in rows if r["temporal_match_valid"]]
            for row in inherited:
                for key in accepted_metrics:
                    accepted_metrics[key].append(row[key])
            for event in events:
                event_counts[event["event"]] += 1
            for candidate in candidates:
                candidate_reasons[candidate["reason"]] += 1
            t = perf_counter()
            extra_metrics = {}
            if experiment is not None:
                valid, extra_metrics = experiment.observe(frame, local, ids, valid, rows, candidates,
                                                          index, source_index, timestamp, nominal, warped)
            for row in rows:
                row.update(source_frame_index=source_index, refresh_reason=reasons)
                if experiment is None:
                    mask = ids == row["persistent_id"]
                    row.update(tracking_valid_pixel_count=int(valid[mask].sum()),
                               tracking_valid_pixel_fraction=float(valid[mask].mean()))
                row.update(flow_backend=flow.backend, partition_method=args.variant)
                writers["region_tracking_metadata.csv"].write(row)
            for event in events:
                writers["tracking_events.csv"].write({"frame_index": index, **event})
            if candidates_writer:
                for candidate in candidates:
                    candidates_writer.write({"frame_index": index, **candidate})
            chunks.append(ids, index, timestamp, nominal)
            validity.append(valid.astype(np.int32), index, timestamp, nominal)
            sample_indices = {0, args.max_frames-1} if args.diagnostics == "minimal" else {0, 1, 2, 30, args.max_frames-1}
            if index in sample_indices:
                save_sample(output, frame, ids, rows, {**info, "frame_index": index},
                            {"active": len(rows), "inherited": len(inherited), "births": len(rows)-len(inherited)})
                cv2.imwrite(str(output / "samples" / f"frame_{index:04d}_validity.png"), valid.astype(np.uint8)*255)
            phase["io_diagnostics_seconds"] = perf_counter() - t
            metric = {"frame_index": index, "source_frame_index": source_index,
                      "decoder_timestamp_seconds": timestamp, "nominal_timestamp_seconds": nominal,
                      "active_count": len(rows), "previous_active_count": old_count,
                      "inherited_count": len(inherited), "births": len(rows)-len(inherited),
                      "retirements": sum(e["event"] == "retirement" for e in events),
                      "retention": len(inherited)/old_count if index else None,
                      "inherited_fraction_current": len(inherited)/len(rows) if index else None,
                      "valid_flow_fraction": warped.diagnostics["valid_flow_fraction"] if warped else None,
                      "tracking_valid_pixel_fraction": float(valid.mean()),
                      "refresh": bool(reasons), "refresh_reason": reasons, "area_sum_pixels": ids.size,
                      "spatial_valid": True, **extra_metrics}
            writers["frame_tracking_metrics.csv"].write(metric)
            frames.append(metric)
            totals.update(phase)
            previous = frame
            if index % 10 == 0:
                print(f"frame {source_index}: active={len(rows)}, inherited={len(inherited)}, refresh={reasons}", flush=True)
        t = perf_counter()
        chunks.close()
        validity.close()
        if experiment is not None:
            experiment.close()
        totals["io_diagnostics_seconds"] += perf_counter() - t
    process_wall = perf_counter() - wall_start - warmup - totals["prefix_decode_excluded_seconds"]
    process_cpu = process_time() - cpu_start
    lifetimes = tracker.lifetimes("bounded_segment")
    with (output / "track_lifetimes.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = CSVStream(stream)
        for row in lifetimes:
            writer.write(row)
    t = perf_counter()
    validation = validate_persisted_tracking(output, lifetimes, frames)
    valid_pixels = 0
    for (_, labels, decoder, nominal), (i, mask, vd, vn) in zip(iter_label_maps(output / "label_maps"), iter_label_maps(output / "validity_maps"), strict=True):
        if not np.isin(mask, [0, 1]).all() or decoder != vd or nominal != vn:
            raise RuntimeError("Invalid persisted validity mask or timeline")
        valid_pixels += int(mask.sum())
    if experiment is not None:
        validation["experimental_support"] = experiment.validate()
    validation_seconds = perf_counter() - t
    review = quantitative_review(output, frames, lifetimes, accepted_metrics, event_counts, candidate_reasons, tracker.initial_ids, tracker.active_ids)
    # All development segments are shorter than 20s; absolute source timestamps
    # must never manufacture complete windows before a segment starts.
    review["twenty_second_windows_50_percent_overlap"] = []
    review["duration_observable_seconds"] = frames[-1]["nominal_timestamp_seconds"] - frames[0]["nominal_timestamp_seconds"]
    review["unobservable_persistence_thresholds_seconds"] = [s for s in (5, 10, 20) if s > review["duration_observable_seconds"]]
    if sha256_file(video) != video_before:
        raise RuntimeError("Original video changed")
    summary = {"status": "complete_bounded_segment", "variant": args.variant, "backend": flow.backend,
               "fallback_reason": flow.fallback_reason, "device": getattr(flow, "device", None),
               "diagnostics": args.diagnostics, "refresh_interval": args.refresh_interval,
               "frames": len(frames), "source_start_frame": args.start_frame,
               "phase_seconds": dict(totals), "warmup_seconds_excluded": warmup,
               "processing_wall_seconds": process_wall, "processing_cpu_seconds_including_warmup": process_cpu,
               "processing_fps": len(frames)/process_wall, "validation_seconds": validation_seconds,
               "end_to_end_seconds_excluding_warmup_and_prefix_decode": perf_counter()-wall_start-warmup-totals["prefix_decode_excluded_seconds"],
               "validation": validation, "quantitative_review": review,
               "refresh_count_excluding_initial": sum(r["refresh"] for r in frames[1:]),
               "refresh_reasons": dict(Counter(reason for r in frames[1:] for reason in r["refresh_reason"])),
               "tracking_valid_pixel_fraction_excluding_initial": distribution([r["tracking_valid_pixel_fraction"] for r in frames[1:]]),
               "validity_definition": "0/1 native int32 maps; 1 only for accepted predecessor-equal, valid-flow pixels; propagation additionally rejects appearance/area/anchor changes; initial observations have no temporal validity",
               "software": {"opencv": cv2.__version__, "numpy": np.__version__, "threads": cv2.getNumThreads()},
               "ground_truth_opened": False, "video_sha256": video_before}
    if experiment is not None:
        summary.update(experiment.summary(lifetimes, frames))
    write_json(output / "run_summary.json", summary)
    return summary
