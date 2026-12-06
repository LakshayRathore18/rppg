"""Stage 12 adapters for the frozen tracking, prediction and evaluation stages."""

from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import fields
import csv
import gzip
import hashlib
import io
import json
import math
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np

import stage6
import stage7
import stage8
from src.candidate_signals import Extractor, Settings, check_timing
from src.evaluation import collapse_duplicates, errors, time_weighted
from src.face_roi_baseline import (CLOCK_FIELDS, METHODS, HaarProcess, extract_candidates,
                                   roi_observation, score_window)
from src.ground_truth_loader import load_ground_truth
from src.heart_rate import FUSION_ABSTENTIONS, estimate, validate_window
from src.label_storage import LabelChunkWriter, sha256_file
from src.pulsatility import Config, plan_windows
from src.region_selection import SelectionConfig, select
from src.region_tracker import MatchConfig, RegionTracker
from src.rgb_extraction import OBSERVATION_FIELDS, aligned_observations, iter_rgb_observations
from src.signal_fusion import FusionConfig
from src.superpixel_segmentation import boundary_overlay, segment_frame, validate_frame
from src.temporal_propagation import FlowConfig, estimate_bidirectional, warp_persistent_labels
from src.video_loader import sequential_video_frames


ANCHORS = {"primary": 0.0, "secondary": 1.0}
PIPELINES = tuple(f"{branch}_{method}" for branch in ("face_roi", "superpixel") for method in METHODS)
CONDITIONS = {
    "clean": {},
    "translation": {"dx_pixels": 12, "dx_hz": .35, "dy_pixels": 8, "dy_hz": .23},
    "illumination": {"amplitude": .15, "hz": .30},
    "periodic_lighting": {"amplitude": .05, "hz": 1.2},
    "occlusion": {"x": [.38, .62], "y": [.32, .57], "seconds": [7, 12], "gray": 128},
}
WINDOW_KEY = ("recording_id", "condition", "grid", "start_seconds", "end_seconds")
RESOLVED = "valid_estimate"


def pixel_hash(array):
    return hashlib.sha256(array.tobytes(order="C")).hexdigest()


def transform(frame, condition, elapsed):
    validate_frame(frame)
    if not math.isfinite(elapsed) or elapsed < 0:
        raise ValueError("Transforms require finite nonnegative elapsed seconds")
    params = CONDITIONS[condition]
    diagnostics = dict(dx=0.0, dy=0.0, gain=1.0, clipped_channel_fraction=0.0, occluded_pixels=0)
    if condition == "translation":
        dx = params["dx_pixels"] * math.sin(math.tau * params["dx_hz"] * elapsed)
        dy = params["dy_pixels"] * math.sin(math.tau * params["dy_hz"] * elapsed)
        height, width = frame.shape[:2]
        diagnostics.update(dx=dx, dy=dy)
        if dx or dy:
            matrix = np.array([[1., 0., dx], [0., 1., dy]])
            frame = cv2.warpAffine(frame, matrix, (width, height), flags=cv2.INTER_LINEAR,
                                   borderMode=cv2.BORDER_REFLECT_101)
    elif condition in ("illumination", "periodic_lighting"):
        gain = 1.0 + params["amplitude"] * math.sin(math.tau * params["hz"] * elapsed)
        diagnostics["gain"] = gain
        if gain != 1.0:
            scaled = frame.astype(np.float64) * gain
            diagnostics["clipped_channel_fraction"] = float(np.mean((scaled < 0) | (scaled > 255)))
            frame = np.rint(np.clip(scaled, 0, 255)).astype(np.uint8)
    elif condition == "occlusion" and params["seconds"][0] <= elapsed < params["seconds"][1]:
        height, width = frame.shape[:2]
        # Include integer pixels whose normalized coordinates lie in the half-open bounds.
        left, right = (math.ceil(x * width) for x in params["x"])
        top, bottom = (math.ceil(y * height) for y in params["y"])
        frame = frame.copy()
        frame[top:bottom, left:right] = params["gray"]
        diagnostics["occluded_pixels"] = (right - left) * (bottom - top)
    return frame, diagnostics


def condition_frames(frames, condition):
    origin = None
    for expected, (source, info) in enumerate(frames):
        if info["frame_index"] != expected:
            raise ValueError("Nonconsecutive source frame IDs")
        decoder = info[CLOCK_FIELDS[0]]
        if origin is None:
            origin = decoder
        frame, intensity = transform(source, condition, decoder - origin)
        yield frame, info, intensity | {"source_sha256": pixel_hash(source), "bgr_sha256": pixel_hash(frame)}


class CpuTracker:
    def __init__(self, config, shape):
        if config["tracking_backend"] != "cpu_stage3":
            raise ValueError("Only the frozen CPU Stage 3 backend is implemented")
        if not hasattr(getattr(cv2, "ximgproc", None), "createSuperpixelSLIC"):
            raise RuntimeError("CPU contrib SLIC is unavailable")
        self.segmentation = config["segmentation"]
        self.flow = FlowConfig(**config["flow"])
        self.tracker = RegionTracker(MatchConfig(**config["matching"]))
        self.shape = tuple(shape)
        self.previous = self.labels = None

    def step(self, frame, info):
        index = info["frame_index"]
        decoder, nominal = (info[field] for field in CLOCK_FIELDS)
        if frame.shape != (*self.shape, 3):
            raise ValueError("Unexpected decoded geometry")
        segmentation = segment_frame(frame, **self.segmentation)
        if index == 0:
            labels, rows, events = self.tracker.initialize(segmentation.labels, segmentation.regions, decoder, nominal)
        else:
            flow = estimate_bidirectional(self.previous, frame, self.flow)
            warped = warp_persistent_labels(self.labels, *flow, self.flow.fb_threshold_pixels)
            labels, rows, events, _ = self.tracker.update(
                segmentation.labels, segmentation.regions, warped, index, decoder, nominal)
        # Tracking must relabel a connected SLIC region as a whole, one ID per region.
        pairs = np.unique(np.stack((segmentation.labels, labels), axis=-1).reshape(-1, 2), axis=0)
        if not (segmentation.validation["passed"] and len(pairs) == len(segmentation.regions) == len(rows)
                and np.unique(pairs[:, 1]).size == len(pairs)):
            raise ValueError(f"Map does not preserve the connected segmentation at frame {index}")
        observations = aligned_observations(frame, info, (index, labels, decoder, nominal),
                                            (index, rows), self.shape, info["fps_metadata"])
        self.previous, self.labels = frame, labels
        return labels, observations, events


def extract_video(folder, recording, config, condition, limit=None, expected_clock=None, previews=()):
    """Share each in-memory source image, with separate tracking and detector state."""
    started = perf_counter()
    shape = (recording["height"], recording["width"])
    tracker = CpuTracker(config, shape)
    clock = {}
    provenance, tracking, roi_rows = [], [], []
    detector = config["detector"]
    if sha256_file(detector["xml"]) != detector["xml_sha256"]:
        raise ValueError("Haar XML differs from the Stage 11 amendment")
    writer = LabelChunkWriter(folder / "label_maps", shape)
    cv2.setNumThreads(config["opencv_threads"])
    cv2.setRNGSeed(config["seed"])
    phases = Counter()
    frames = sequential_video_frames(recording["video"], backend="msmf", max_frames=limit,
                                     expected_count=recording["frame_count"], expected_timestamps=expected_clock)
    with closing(frames), HaarProcess(detector["interpreter"], detector["xml"], *shape) as haar, \
            gzip.open(folder / "rgb.csv.gz", "wt", newline="", encoding="utf-8") as rgb_stream:
        if any(haar.identity[key] != detector[key] for key in ("xml_sha256", "threads", "opencv", "numpy", "python")):
            raise ValueError("Detector worker identity differs from the Stage 11 amendment")
        rgb = csv.DictWriter(rgb_stream, fieldnames=OBSERVATION_FIELDS)
        rgb.writeheader()
        phase = perf_counter()
        for frame, info, fingerprint in condition_frames(frames, condition):
            phases["decode_transform_hash_seconds"] += perf_counter() - phase
            index = info["frame_index"]
            decoder, nominal = (info[field] for field in CLOCK_FIELDS)
            if (info["decoder_backend"] != "MSMF" or info["fps_metadata"] != recording["fps"]
                    or info["frame_count_metadata"] != recording["frame_count"]
                    or (expected_clock is not None and decoder != expected_clock[index])):
                raise ValueError(f"Decoded metadata/clock differs from declared source at {index}")
            clock[index] = decoder, nominal
            phase = perf_counter()
            labels, observations, events = tracker.step(frame, info)
            phases["tracking_rgb_seconds"] += perf_counter() - phase
            phase = perf_counter()
            detections, worker_hash = haar.detect(frame, index)
            if worker_hash != fingerprint["bgr_sha256"]:
                raise ValueError(f"Tracking and detector inputs disagree at frame {index}")
            roi = roi_observation(frame, detections)
            roi_rows.append(info | roi)
            phases["detector_seconds"] += perf_counter() - phase
            writer.append(labels, index, decoder, nominal)
            rgb.writerows(observations)
            provenance.append(info | fingerprint | dict(label_sha256=pixel_hash(labels), worker_bgr_sha256=worker_hash))
            inherited = [row for row in observations if row["match_status"] == "inherited"]
            tracking.append(dict(frame_index=index, regions=len(observations), inherited=len(inherited),
                                 births=sum(row["match_status"] == "birth" for row in observations),
                                 retirements=sum(event["event"] == "retirement" for event in events),
                                 mean_region_area_pixels=float(np.mean([r["area_pixels"] for r in observations])),
                                 median_current_support=float(np.median([r["current_support"] for r in inherited]))
                                 if inherited else None))
            if index in previews:
                image = boundary_overlay(frame, labels)
                cv2.putText(image, f"{condition} / frame {index} / CPU SLIC", (10, 25),
                            cv2.FONT_HERSHEY_SIMPLEX, .58, (255, 255, 255), 2, cv2.LINE_AA)
                if not cv2.imwrite(str(folder / f"{condition}_{index:04d}.png"), image):
                    raise OSError("Unable to save tracking preview")
                if not cv2.imwrite(str(folder / f"pixels_{index:04d}.png"), frame):
                    raise OSError("Unable to save transformed preview source")
            phase = perf_counter()
        identity = haar.identity
    manifest = writer.close()
    archived = [digest for chunk in manifest["chunks"] for digest in chunk["frame_map_sha256"]]
    if archived != [row["label_sha256"] for row in provenance]:
        raise ValueError("Persisted labels disagree with frame provenance")
    stage7.write_csv(folder / "frame_provenance.csv", provenance)
    stage7.write_csv(folder / "tracking_diagnostics.csv", tracking)
    stage7.write_json(folder / "roi_rgb.json", roi_rows)
    return clock, dict(frames=len(clock), wall_seconds=perf_counter() - started,
                       phases=dict(phases), detector=identity, label_connectivity_verified=True,
                       detection_status=dict(Counter(row["roi_status"] for row in roi_rows)),
                       tracking_regions=sum(row["regions"] for row in tracking),
                       inherited=sum(row["inherited"] for row in tracking),
                       births=sum(row["births"] for row in tracking),
                       retirements=sum(row["retirements"] for row in tracking))


def dataclass_settings(cls, values, fps):
    return cls(**{field.name: fps if field.name == "fps" else values[field.name]
                  for field in fields(cls)})


def candidate_tracks(observations, settings, clock):
    """Use one frozen full-region RGB stream for both independent projections."""
    by_id = defaultdict(list)
    for row in observations:
        by_id[row["persistent_id"]].append(row)
    extractor = Extractor(settings)
    regular = all(check_timing({frame: times[i] for frame, times in clock.items()}, settings.fps)["regular"]
                  for i in range(len(CLOCK_FIELDS)))
    tracks, status_counts = {}, Counter()
    for pid, rows in by_id.items():
        frames = np.array([row["frame_index"] for row in rows])
        rgb = [[row[f"mean_{ch}"] for ch in "rgb"] for row in rows]
        status = ["valid" if row["observation_valid"] and row["spatial_valid"] else "invalid_observation"
                  for row in rows]
        _, _, candidates = extractor.extract(frames, rgb, status, regular)
        track = []
        for n, row in enumerate(rows):
            inherited = row["correspondence_score_available"]
            statuses = [str(candidates[method].status[n]) for method in METHODS]
            status_counts.update(zip(METHODS, statuses, strict=True))
            track.append([int(frames[n]), tuple(row[f] for f in CLOCK_FIELDS),
                          [candidates[m].values[n] for m in METHODS], [s == "valid" for s in statuses],
                          [row[f] for f in stage6.GEOMETRY],
                          (inherited, row["tracking_confidence"] if inherited else None,
                           row["motion_median_pixels"] if inherited else None,
                           row["valid_flow_coverage"] if inherited else None)])
        tracks[pid] = track
    return tracks, status_counts


def predict_superpixels(tracks, clock, windows, config, spectral):
    """Run the original native selection and fusion with no ROI input."""
    source = dict(zip(stage6.SOURCE, ("stage12", "cpu_stage3", "full_region"), strict=True))
    selector = SelectionConfig(**config["selection"])
    fusion = FusionConfig(**config["fusion"])
    writer = csv.DictWriter(io.StringIO(), fieldnames=None)
    feature_rows, _, _, _ = stage6.analyze(tracks, clock, windows, tuple(source.values()), spectral, writer)
    feature_index = {(r["window_index"], r["method"], r["persistent_id"]): r for r in feature_rows}
    inventory, confidence = stage7.calculate_inventory(tracks, clock, windows, source)
    stage7.attach_confidence(feature_index, inventory, confidence)
    partitions = stage7.score_populations(feature_index, windows, selector, spectral)
    decisions, selected = {}, {}
    for window in windows:
        for method in METHODS:
            for population in stage8.POPULATIONS:
                key = window.index, method, population
                rows = partitions[key]
                _, decision = select(rows, selector)
                availability = "available" if rows else "no_eligible_candidates"
                if not rows and window.start == 0 and (method == "chrom" or population == "paired"):
                    availability = ("chrom_hann_zero_endpoint" if method == "chrom"
                                    else "paired_unavailable_chrom_hann_zero_endpoint")
                    decision["reason"] = availability
                ids = decision["selected_ids"]
                quality = {row["persistent_id"]: row["quality_q"] for row in rows}
                strength = math.fsum(quality[pid] for pid in ids)
                selected[key] = [dict(persistent_id=pid, quality_q=quality[pid],
                                      suggested_weight=quality[pid] / strength) for pid in ids]
                decisions[key] = decision | dict(availability=availability, eligible_count=len(rows))
    fused = stage8.process_windows(source, windows, decisions, selected, tracks, clock, fusion, spectral)
    series = defaultdict(list)
    for row in fused["signals"]:
        series[row["window_index"], row["method"], row["population"]].append(row)
    by_index = {w.index: w for w in windows}
    output, waveforms = [], []
    for row in fused["summary"]:
        if row["population"] != "native":
            continue
        index, method = row["window_index"], row["method"]
        samples = series[index, method, "native"]
        trace = validate_window(by_index[index], samples, clock, row["fusion_status"], row["fusion_reason"])
        result = (estimate(trace, spectral)[0] if trace is not None else
                  dict(estimate_status=FUSION_ABSTENTIONS[row["fusion_status"]],
                       estimate_reason=row["fusion_reason"], candidate_bpm=None))
        pipeline = f"superpixel_{method}"
        output.append(row | result | {"pipeline": pipeline})
        waveforms.extend(dict(pipeline=pipeline, window_index=index, frame_index=s["frame_index"],
                              decoder_seconds=s[CLOCK_FIELDS[0]], value=s["primary_value"]) for s in samples)
    return output, waveforms


def predictions(folder, clock, fps, config):
    settings = dataclass_settings(Settings, config["candidates"], fps)
    spectral = dataclass_settings(Config, config["spectral"], fps)
    frames = np.arange(len(clock))
    decoder, nominal = np.array([clock[i] for i in frames]).T
    grids = {grid: plan_windows(frames, decoder, nominal, spectral, anchor_seconds=anchor)
             for grid, anchor in ANCHORS.items()}
    observations = iter_rgb_observations(folder / "rgb.csv.gz")
    tracks, statuses = candidate_tracks(observations, settings, clock)
    roi = stage7.read_json(folder / "roi_rgb.json")
    _, baseline, _ = extract_candidates(roi, settings)
    result, waveforms = [], []
    for grid, (windows, _, _) in grids.items():
        sp, sp_waves = predict_superpixels(tracks, clock, windows, config, spectral) if windows else ([], [])
        result.extend(row | {"grid": grid} for row in sp)
        waveforms.extend(row | {"grid": grid} for row in sp_waves)
        for window in windows:
            context = dict(window_index=window.index, start_seconds=window.start, end_seconds=window.end, grid=grid)
            for method in METHODS:
                row, wave, _ = score_window(window, roi, baseline[method], spectral, config["fusion"]["scale_floor"])
                pipeline = f"face_roi_{method}"
                if row["detector_missing_samples"]:
                    row["estimate_status"] = "detection_or_input_failure"
                result.append(context | row | {"pipeline": pipeline})
                waveforms.extend(dict(grid=grid, pipeline=pipeline, window_index=window.index,
                                      frame_index=i, decoder_seconds=clock[i][0],
                                      value=float(wave[i - window.first_frame]) if wave is not None else None)
                                 for i in range(window.first_frame, window.stop_frame))
    diagnostics = dict(grids={grid: dict(windows=[vars(w) for w in wds], exclusions=excluded, clock=timing)
                              for grid, (wds, excluded, timing) in grids.items()},
                       rgb_observations=sum(map(len, tracks.values())),
                       sp_candidate_status={f"{method}/{status}": count for (method, status), count in statuses.items()},
                       baseline_candidate_status={m: dict(Counter(c.status.tolist())) for m, c in baseline.items()},
                       stage5_window_samples=settings.length)
    return result, waveforms, diagnostics


def freeze(folder, paths):
    freeze_path = folder / "prediction_freeze.json"
    fingerprints = {str(path.relative_to(folder)): sha256_file(path) for path in paths}
    with freeze_path.open("x", encoding="utf-8") as file:
        json.dump({"files": fingerprints}, file, indent=2)
    return sha256_file(freeze_path)


def evaluate_reference(folder, freeze_hash, recording, windows, max_gap):
    freeze_path = folder / "prediction_freeze.json"
    if not freeze_hash or not freeze_path.is_file() or sha256_file(freeze_path) != freeze_hash:
        raise PermissionError("Reference values require a verified prediction freeze")
    fingerprints = stage7.read_json(freeze_path)["files"]
    if not {"stage12_config.json", "predictions.json"} <= fingerprints.keys():
        raise ValueError("The freeze must bind both configuration and predictions")
    for path, digest in fingerprints.items():
        if sha256_file(folder / path) != digest:
            raise ValueError(f"Frozen prediction artifact changed: {path}")
    reference = recording.get("reference")
    policy = recording.get("reference_clock")
    if (not reference or recording.get("reference_format") != "ubfc_three_rows_ppg_hr_seconds"
            or policy not in {"A_shared_zero_origin_unverified", "documented_shared_zero"}):
        reason = ("no_reference" if not reference else "unsupported_format_or_unverified_clock")
        return {(w["grid"], w["start_seconds"], w["end_seconds"]):
                dict(reference_status="unavailable", reference_reason=reason, reference_bpm=None)
                for w in windows}, {"reference_clock": policy, "reason": reason}
    if sha256_file(reference) != recording["reference_sha256"]:
        raise ValueError("Reference digest differs from inventory")
    data, metadata = load_ground_truth(Path(reference))
    if policy == "A_shared_zero_origin_unverified" and data["timestamps"][0] != 0:
        raise ValueError("Assumption A requires a shared nominal zero origin")
    times, hr, duplicates = collapse_duplicates(data["timestamps"], data["heart_rate"])
    refs = {(w["grid"], w["start_seconds"], w["end_seconds"]):
            time_weighted(times, hr, w["start_seconds"], w["end_seconds"], max_gap) for w in windows}
    return refs, dict(reference_clock=policy, timing=metadata, duplicates=duplicates)


def resolved_bpm(row):
    bpm = row.get("candidate_bpm")
    return bpm if row["estimate_status"] == RESOLVED and bpm is not None and math.isfinite(bpm) else None


def evaluate_predictions(rows, refs):
    result = []
    for row in rows:
        key = row["grid"], row["start_seconds"], row["end_seconds"]
        reference = refs[key]
        bpm = resolved_bpm(row)
        target = reference["reference_bpm"]
        result.append(row | reference | {"predicted_bpm": bpm} | errors(bpm, target))
    return result


def keyed_windows(rows):
    windows = defaultdict(dict)
    for row in rows:
        key = tuple(row[field] for field in WINDOW_KEY)
        pipeline = row["pipeline"]
        if pipeline in windows[key] or pipeline not in PIPELINES:
            raise ValueError(f"Duplicate or unknown native pipeline at {key}: {pipeline}")
        windows[key][pipeline] = row
    if any(set(group) != set(PIPELINES) for group in windows.values()):
        raise ValueError("Each planned window must have one native row per pipeline")
    return windows


def matched(rows, comparisons):
    result = []
    for key, group in keyed_windows(rows).items():
        for name, methods in comparisons.items():
            entries = [group[method] for method in methods]
            refs = {(row["reference_status"], row["reference_reason"], row["reference_bpm"]) for row in entries}
            if len(refs) != 1:
                raise ValueError("Paired windows have conflicting references")
            status, reason, reference = refs.pop()
            exclusions = {row["pipeline"]: row["estimate_status"] + "/" + row["estimate_reason"]
                          for row in entries if row["predicted_bpm"] is None}
            if status != "available":
                exclusions["reference"] = reason
            result.append(dict(zip(WINDOW_KEY, key, strict=True)) |
                          dict(comparison=name, planned_denominator=1, matched=not exclusions,
                               exclusion_reasons=exclusions, reference_bpm=reference,
                               absolute_errors={} if exclusions else
                               {row["pipeline"]: row["absolute_error_bpm"] for row in entries}))
    return result


def native_metrics(rows):
    groups = defaultdict(list)
    for key, window in keyed_windows(rows).items():
        for pipeline, row in window.items():
            groups[(*key[:3], pipeline)].append(row)
    result = []
    for (recording, condition, grid, pipeline), group in groups.items():
        points = [row["signed_error_bpm"] for row in group if row["signed_error_bpm"] is not None]
        n, planned = len(points), len(group)
        available = sum(row["predicted_bpm"] is not None for row in group)
        expected = sum(row["expected_samples"] for row in group)
        samples = sum(row["valid_samples"] for row in group)
        result.append(dict(recording_id=recording, condition=condition, grid=grid, pipeline=pipeline,
                           planned_windows=planned, predicted_windows=available, evaluable_windows=n,
                           window_coverage=available / planned, expected_samples=expected, valid_samples=samples,
                           sample_coverage=samples / expected, status_counts=dict(Counter(r["estimate_status"] for r in group)),
                           reference_unavailable=sum(r["reference_status"] != "available" for r in group),
                           mae_bpm=math.fsum(map(abs, points)) / n if n else None,
                           rmse_bpm=math.sqrt(math.fsum(p*p for p in points) / n) if n else None,
                           bias_bpm=math.fsum(points) / n if n else None))
    return result


def perturbation_deltas(rows, condition):
    windows = keyed_windows(rows)
    result = []
    for key, group in windows.items():
        recording, variant, *bounds = key
        if variant != condition:
            continue
        control = windows.get((recording, "clean", *bounds))
        if control is None:
            raise ValueError(f"Missing exact clean control for {key}")
        for pipeline, row in group.items():
            clean = control[pipeline]
            left, right = clean["predicted_bpm"], row["predicted_bpm"]
            clean_error, error = clean["absolute_error_bpm"], row["absolute_error_bpm"]
            shift = right - left if left is not None and right is not None else None
            result.append(dict(zip(WINDOW_KEY, key, strict=True)) | dict(
                pipeline=pipeline, clean_available=left is not None, perturbed_available=right is not None,
                lost=left is not None and right is None, gained=right is not None and left is None,
                bpm_shift=shift, absolute_bpm_shift=None if shift is None else abs(shift),
                absolute_error_delta=None if clean_error is None or error is None else error - clean_error,
                clean_selected=clean.get("selected_count"), perturbed_selected=row.get("selected_count"),
                clean_retained=clean.get("retained_count"), perturbed_retained=row.get("retained_count")))
    return result


def plot_results(folder, metrics, rows, waveforms):
    import matplotlib.pyplot as plt

    plots = folder / "plots"
    plots.mkdir()
    for label in dict.fromkeys((r["condition"], r["grid"]) for r in metrics):
        condition, grid = label
        scope = [r for r in rows if (r["condition"], r["grid"]) == label]
        native = [r for r in metrics if (r["condition"], r["grid"]) == label]
        wave = [r for r in waveforms if (r["condition"], r["grid"]) == label]
        figure, axes = plt.subplots(3, 1, figsize=(10, 9), constrained_layout=True)
        for pipeline in PIPELINES:
            subset = [r for r in scope if r["pipeline"] == pipeline]
            axes[0].plot([r["start_seconds"] for r in subset], [r["absolute_error_bpm"] for r in subset],
                         marker="o", label=pipeline)
            for window in sorted({r["window_index"] for r in subset}):
                part = [r for r in wave if r["pipeline"] == pipeline and r["window_index"] == window]
                axes[2].plot([r["decoder_seconds"] for r in part], [r["value"] for r in part],
                             label=pipeline if window == subset[0]["window_index"] else None, alpha=.8)
        axes[0].set(xlabel="Window start (s)", ylabel="Absolute error (BPM)")
        positions = np.arange(len(native))
        axes[1].bar(positions - .18, [r["window_coverage"] for r in native], .36, label="Windows")
        axes[1].bar(positions + .18, [r["sample_coverage"] for r in native], .36, label="Samples")
        axes[1].set(ylim=(0, 1.05), ylabel="Coverage")
        axes[1].set_xticks(positions, [r["pipeline"] for r in native], rotation=12)
        axes[2].set(xlabel="Decoder time (s)", ylabel="Normalized candidate")
        for axis in axes:
            axis.legend(loc="best", fontsize=8)
        figure.suptitle(f"{condition} · {grid} grid")
        figure.savefig(plots / f"condition_{len(list(plots.iterdir())):02d}.png", dpi=130)
        plt.close(figure)


def aggregate_metrics(metrics, subject_ids):
    """Equal recording weight within subject, then equal weight across known subjects."""
    dimensions = ("condition", "grid", "pipeline")
    values = ("window_coverage", "sample_coverage", "mae_bpm", "rmse_bpm", "bias_bpm")

    def average(group):
        valid = {field: [row[field] for row in group if row[field] is not None] for field in values}
        return ({field: math.fsum(items) / len(items) if items else None for field, items in valid.items()},
                {field: len(items) for field, items in valid.items()})

    scopes = defaultdict(list)
    for row in metrics:
        scopes[tuple(row[key] for key in dimensions)].append(row)
    output = []
    for scope, recordings in scopes.items():
        context = dict(zip(dimensions, scope, strict=True))
        means, counts = average(recordings)
        output.append(context | dict(level="recording_macro", subject_id=None, units=len(recordings),
                                     contributing_units=counts) | means)
        subjects = defaultdict(list)
        for row in recordings:
            subject = subject_ids.get(row["recording_id"])
            if subject:
                subjects[subject].append(row)
        subject_means = []
        for subject, group in subjects.items():
            means, counts = average(group)
            subject_means.append(means)
            output.append(context | dict(level="subject", subject_id=subject, units=len(group),
                                         contributing_units=counts) | means)
        if subject_means:
            means, counts = average(subject_means)
            output.append(context | dict(level="subject_macro", subject_id=None, units=len(subject_means),
                                         contributing_units=counts) | means)
    return output


def comparison_summary(matches):
    groups = defaultdict(list)
    fields = ("recording_id", "condition", "grid", "comparison")
    for row in matches:
        groups[tuple(row[field] for field in fields)].append(row)
    for key, group in groups.items():
        included = [r for r in group if r["matched"]]
        counts = Counter(reason for row in group for reason in row["exclusion_reasons"].values())
        pipelines = included[0]["absolute_errors"] if included else ()
        yield dict(zip(fields, key, strict=True)) | dict(
            planned_windows=len(group), matched_windows=len(included), exclusion_counts=dict(counts),
            matched_mae={pipeline: math.fsum(row["absolute_errors"][pipeline] for row in included) / len(included)
                         for pipeline in pipelines})


def save_selection_examples(folder, rows, conditions):
    from src.label_storage import iter_label_maps

    for condition, directory in conditions.items():
        source = folder / directory
        roi = stage7.read_json(source / "roi_rgb.json")
        windows = [row for row in rows if row["condition"] == condition and row["pipeline"].startswith("superpixel")]
        previews = {int(path.stem.split("_")[-1]): path for path in source.glob("pixels_*.png")}
        if not previews:
            continue
        misses = [row["frame_index"] for row in roi if row["roi_status"] != "valid"]
        stage7.write_json(source / "roi_review_metadata.json", dict(
            nonvalid_frame_indices=misses, reviewed_preview_indices=sorted(previews),
            examples_without_saved_pixels=[index for index in misses if index not in previews]))
        for index, labels, decoder, nominal in iter_label_maps(source / "label_maps"):
            if index not in previews:
                continue
            frame = cv2.imread(str(previews[index]))
            roi_row = roi[index]
            overlay = frame.copy()
            for x, y, w, h in roi_row["detections"]:
                cv2.rectangle(overlay, (x, y), (x+w-1, y+h-1), (0, 210, 255), 2)
            if roi_row["roi_xyxy"]:
                left, top, right, bottom = roi_row["roi_xyxy"]
                cv2.rectangle(overlay, (left, top), (right-1, bottom-1), (44, 235, 80), 2)
            cv2.putText(overlay, roi_row["roi_status"], (10, 25),
                        cv2.FONT_HERSHEY_SIMPLEX, .65, (255, 255, 255), 2)
            if not cv2.imwrite(str(source / f"review_roi_{index:04d}.png"), overlay):
                raise OSError("Unable to save ROI review image")
            for row in windows:
                if not all(row["start_seconds"] <= t < row["end_seconds"] for t in (decoder, nominal)):
                    continue
                overlay = boundary_overlay(frame, labels)
                selected = np.isin(labels, row["selected_ids"])
                retained = np.isin(labels, row["retained_ids"])
                overlay[selected] = (.6 * overlay[selected] + .4 * np.array([0, 215, 250])).astype(np.uint8)
                overlay[retained] = (.6 * overlay[retained] + .4 * np.array([40, 240, 40])).astype(np.uint8)
                cv2.putText(overlay, f"{row['pipeline']} / {row['estimate_status']}", (10, 25),
                            cv2.FONT_HERSHEY_SIMPLEX, .58, (255, 255, 255), 2)
                name = f"review_{row['grid']}_{row['window_index']}_{row['pipeline']}_{index:04d}.png"
                if not cv2.imwrite(str(source / name), overlay):
                    raise OSError("Unable to save selection overlay")
