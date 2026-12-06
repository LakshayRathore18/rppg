"""Run the cache-only Stage 13.1 failure analysis for the two authorized recordings."""

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
import csv
import gzip
import json
from itertools import combinations
from pathlib import Path
import subprocess
import sys
from time import perf_counter

import numpy as np

from stage7 import parse_row
from src.label_storage import iter_label_maps, sha256_file
from src.region_selection import SelectionConfig, score, select
from src import stage13_diagnostics as diag


ROOT = Path(__file__).resolve().parent
OUTPUTS = ROOT / "outputs"
PILOT = OUTPUTS / "stage12/12b_20261203/recording_02"
METHODS = ("pos", "chrom")
KEY = ("window_index", "method", "persistent_id")
CONTEXT = ("source", "run", "stream", "start_seconds", "end_seconds")
CONDITIONAL = "conditional_nominal_zero_unverified"
RGB = tuple(f"mean_{channel}" for channel in "rgb")
REGION = (*RGB, "area_pixels", "centroid_x_pixels", "centroid_y_pixels",
          "tracking_confidence", "valid_flow_coverage")


@dataclass(frozen=True)
class Recording:
    name: str
    fps: float
    rgb: Path
    candidates: Path
    labels: Path
    roi: Path
    config: Path


BASE = Recording("original_recording", 29.609362, OUTPUTS / "stage4/rgb_observations.csv.gz",
                 OUTPUTS / "stage5/candidate_signals.csv.gz", OUTPUTS / "stage3/label_maps",
                 OUTPUTS / "stage11_amended/baseline_roi_rgb.csv.gz", OUTPUTS / "stage7/stage7_config.json")
PILOT_RECORD = Recording("recording_02", 29.91989, PILOT / "extraction_01/rgb.csv.gz",
                         PILOT / "prediction_01/superpixel_candidate_samples.csv.gz",
                         PILOT / "extraction_01/label_maps", PILOT / "extraction_01/roi_rgb.json",
                         PILOT / "prediction_01/stage12_config.json")


def require(condition, context):
    if not condition:
        raise ValueError(str(context))


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def raw_rows(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def rows(path):
    return (parse_row(row) for row in raw_rows(path))


def write_csv(path, records):
    fields = list(dict.fromkeys(field for row in records for field in row))
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fields)
        writer.writeheader()
        writer.writerows(records)


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def key(row, fields=KEY):
    return tuple(row[field] for field in fields)


def index(records, fields=KEY):
    result = {}
    for row in records:
        identity = key(row, fields)
        require(identity not in result, ("duplicate key", identity))
        result[identity] = row
    return result


def native(path):
    return (row for row in rows(path) if row["population"] == "native")


def read_grid(recording, grid):
    original = recording == BASE
    stage7 = OUTPUTS / "stage7" if original else PILOT / "prediction_01" / grid
    stage8 = OUTPUTS / "stage8" if original else stage7
    features = (native(stage7 / "region_quality_scores.csv") if original
                else rows(stage7 / "pulsatility_features.csv"))
    eligibility = (OUTPUTS / "stage6/window_eligibility.csv" if original
                   else stage7 / "region_eligibility.csv.gz")
    features = index(features)
    eligible = index(parse_row(row) for row in raw_rows(eligibility) if row["eligible"] == "True")
    require(features.keys() == eligible.keys(), (recording.name, grid, "eligible feature join"))
    for identity, feature in features.items():
        require(key(feature, CONTEXT) == key(eligible[identity], CONTEXT),
                ("eligible context", identity))
    decisions = stage7 / ("window_selection_summary.csv" if original else "selection_decisions.csv")
    return dict(features=features, decisions=index(native(decisions), KEY[:2]),
                selected=index(native(stage7 / "selected_regions.csv")),
                fusion=index(native(stage8 / "fusion_window_summary.csv"), KEY[:2]),
                weights=index(native(stage8 / "fusion_region_weights.csv")),
                waves=stage8 / "fused_window_signals.csv.gz",
                constituents=stage8 / "constituent_window_signals.csv.gz")


def read_cached_observations(recording, ids):
    manifest = read_json(recording.labels / "manifest.json")
    count = manifest["total_frames"]
    pixels = np.prod(manifest["map_shape"])
    geometry = np.full((len(ids), count, len(REGION)), np.nan)
    candidates = np.full((len(ids), count, len(METHODS)), np.nan)
    global_rgb = np.full((count, 3), np.nan)
    clock = np.full((count, 2), np.nan)
    partitions = defaultdict(dict)
    for row in raw_rows(recording.rgb):
        frame, pid = int(row["frame_index"]), int(row["persistent_id"])
        container = partitions[frame]
        require(pid not in container and row["observation_valid"] == "True", ("RGB observation", frame, pid))
        container[pid] = (int(row["area_pixels"]), *(float(row[field]) for field in RGB))
        clocks = tuple(float(row[f"{kind}_timestamp_seconds"]) for kind in ("decoder", "nominal"))
        require(len(container) == 1 or (clock[frame, 0] == clocks[0] and clock[frame, 1] == clocks[1]),
                ("RGB clock", frame))
        clock[frame] = clocks
        if pid in ids:
            geometry[ids[pid], frame] = [diag.number(row[field]) for field in REGION]

    midmaps = yield_partitions(recording.labels, partitions, clock, pixels, global_rgb)
    seen = np.zeros((len(ids), count), dtype=bool)
    for row in raw_rows(recording.candidates):
        pid, frame = int(row["persistent_id"]), int(row["frame_index"])
        if pid not in ids or (recording == BASE and row["stream"] != "full_region"):
            continue
        location = ids[pid], frame
        require(not seen[location] and np.isfinite(geometry[location][3])
                and clock[frame, 0] == float(row["decoder_timestamp_seconds"])
                and clock[frame, 1] == float(row["nominal_timestamp_seconds"])
                and (recording != BASE or (row["source"], row["run"]) == ("stage4", "original_cpu_stage3")),
                ("candidate frame join", recording.name, pid, frame))
        seen[location] = True
        candidates[location] = [diag.number(row[m + ("_value" if recording == BASE else "")])
                                for m in METHODS]
    return geometry, candidates, global_rgb, clock, pixels, midmaps


def yield_partitions(directory, partitions, clock, pixels, global_rgb):
    """Validate every RGB partition against the numeric label map before summation."""
    for frame, labels, decoder, nominal in iter_label_maps(directory):
        table = partitions.pop(frame)
        ids = np.fromiter(table, dtype=int)
        cached = np.asarray(list(table.values()))
        areas = np.bincount(labels.ravel())
        require(np.array_equal(clock[frame], [decoder, nominal])
                and len(ids) == np.count_nonzero(areas)
                and np.array_equal(areas[ids], cached[:, 0]), ("label/RGB partition", frame))
        global_rgb[frame] = diag.area_weighted_rgb(cached[:, 0], cached[:, 1:], pixels)
        yield frame, labels
    require(not partitions and np.isfinite(global_rgb).all(), "incomplete partitions")


def read_roi(recording, clock):
    data = list(rows(recording.roi)) if recording == BASE else read_json(recording.roi)
    lookup = index(data, ("frame_index",))
    require(set(lookup) == {(i,) for i in range(len(clock))}, ("ROI frame extent", recording.name))
    for (frame,), row in lookup.items():
        require(np.array_equal(clock[frame], key(row, ("decoder_timestamp_seconds",
                                                      "nominal_timestamp_seconds"))),
                ("ROI frame clock", recording.name, frame))
        if recording == BASE and row["roi_xyxy"] is not None:
            row["roi_xyxy"] = json.loads(row["roi_xyxy"])
    return lookup


def feature_set(values, fps, target):
    freq, power = diag.spectrum(values, fps)
    return diag.spectral_summary(freq, power, target) | {
        "valid_samples": np.count_nonzero(np.isfinite(values)),
        "frequency_resolution_hz": fps / len(values) if len(freq) else None,
    }


def tagged(prefix, fields):
    return {f"{prefix}_{key}": value for key, value in fields.items()}


def midpoint(frame):
    return (frame["first_frame"] + frame["last_frame"]) // 2


def neighbors(labels):
    left = np.concatenate([labels[:, :-1].ravel(), labels[:-1, :].ravel()])
    right = np.concatenate([labels[:, 1:].ravel(), labels[1:, :].ravel()])
    boundary = left != right
    return {tuple(pair) for pair in np.unique(np.sort(np.column_stack(
        [left[boundary], right[boundary]]), axis=1), axis=0)}


def audit_selection(window, features, selected, frozen, config, results):
    scored = [score(row, config) for row in features]
    groups, decision = select(scored, config)
    saved_ids = json.loads(frozen["selected_ids"])
    saved_rejections = json.loads(frozen.get("region_rejections") or frozen["rejection_counts"])
    observed_rejections = Counter(reason for row in scored if row["rejection_reasons"]
                                  for reason in row["rejection_reasons"].split("|"))
    require((len(scored), len(groups), decision["status"], decision["selected_ids"]) ==
            (frozen["eligible_count"], frozen["group_count"], frozen["status"], saved_ids)
            and observed_rejections == saved_rejections
            and (not scored or decision["reason"] == (frozen["reason"] or ""))
            and all(decision[field] == frozen[field] for field in
                    ("leader_group_id", "disjoint_group_id", "disjoint_dominance", "ambiguity_count",
                     "selected_group_center_hz", "selection_confidence_mean_q"))
            and set(saved_ids) == set(selected), ("selector audit", window, frozen))
    for row in scored:
        pid = row["persistent_id"]
        if "quality_rank" in row or "quality_q_rank" in row:
            require(row["selected"] == (pid in saved_ids), ("saved selection flag", window, pid))
        if pid in selected:
            require(row["quality_q"] == selected[pid]["quality_q"]
                    and row["candidate_frequency_hz"] == selected[pid]["candidate_frequency_hz"],
                    ("saved selection fields", window, pid))
    results["selection_gate_analysis"].extend(window | row for row in diag.gate_counts(scored))
    results["frequency_groups"].extend(window | group for group in groups)
    for label, eligible, affected in (
            ("geometry_area_score_penalty", sum(row["geometry_quality"] is not None for row in scored),
             sum(row["geometry_quality"] is not None and row["geometry_quality"] < 1 for row in scored)),
            ("tracking_confidence_score_penalty", sum(row["tracking_quality"] is not None for row in scored),
             sum(row["tracking_quality"] is not None and row["tracking_quality"] < 1 for row in scored)),
            ("harmonic_ambiguity_score_penalty", sum(row["quality_q"] is not None for row in scored),
             sum(row["harmonic_penalty_applied"] is True for row in scored))):
        results["selection_gate_analysis"].append(window | dict(
            gate=label, decision_level="score_component", evaluated=eligible, affected=affected))
    post_gate = [row for row in scored if row["gate_pass"]]
    grouped_ids = {pid for group in groups if group["size"] >= config.min_group_ids for pid in group["member_ids"]}
    for label, evaluated, failing in (
            ("frequency_consensus", len(post_gate), len(post_gate) - len(grouped_ids)),
            ("minimum_group_size", len(groups), sum(group["size"] < config.min_group_ids for group in groups)),
            ("zero_group_quality", int(decision["leader_group_id"] is not None),
             int("zero_group_quality" in decision["reason"])),
            ("disjoint_dominance", int(decision["disjoint_dominance"] is not None),
             int("insufficient_disjoint_dominance" in decision["reason"])),
            ("competing_groups", int(decision["leader_group_id"] is not None),
             int("ambiguous_competing_groups" in decision["reason"]))):
        results["selection_gate_analysis"].append(window | dict(
            gate=label, decision_level="post_gate_candidates" if label == "frequency_consensus" else "group_decision",
            evaluated=evaluated, passed=evaluated - failing, failed_independent=failing))
    leader = next((group for group in groups if group["group_id"] == decision["leader_group_id"]), {})
    results["selection_windows"].append(window | dict(
        eligible=len(scored), resolved=sum(row["resolved_peak"] for row in scored),
        passed_all_candidate_gates=len(post_gate), in_minimum_size_group=len(grouped_ids),
        group_count=len(groups), max_group_size=max((g["size"] for g in groups), default=0),
        selected=len(saved_ids), selection_status=frozen["status"], reason=frozen["reason"],
        leader_center_hz=leader.get("center_hz"), leader_sum_q=leader.get("sum_q"),
        leader_size=leader.get("size"), disjoint_dominance=frozen["disjoint_dominance"],
        competing_groups=frozen["ambiguity_count"]))
    return scored


def waveform_arrays(path, grid, clock, fields, constituent=False):
    data = defaultdict(list)
    identities = KEY if constituent else KEY[:2]
    for row in native(path):
        identity = key(row, identities)
        start, stop = grid["bounds"][identity[:2]]
        frame = row["frame_index"]
        require(frame == start + len(data[identity]) and frame < stop
                and np.array_equal(clock[frame], key(row, ("decoder_timestamp_seconds",
                                                          "nominal_timestamp_seconds")))
                and key(row, CONTEXT) == key(grid["fusion"][identity[:2]], CONTEXT),
                ("waveform sample join", path, identity, frame))
        data[identity].append([diag.number(row[field]) for field in fields])
    for identity, values in data.items():
        start, stop = grid["bounds"][identity[:2]]
        require(len(values) == stop - start, ("waveform count", path, identity))
    return {identity: np.array(values) for identity, values in data.items()}


def motion_features(values, pulse, fps, peak):
    area = values[:, 3]
    x, y = values[:, 4:6].T
    dx, dy = np.diff(x), np.diff(y)
    traces = dict(x=x, y=y, displacement=np.hypot(x - x[0], y - y[0]),
                  centroid_step=np.hypot(dx, dy), dx=dx, dy=dy,
                  relative_area=area / area.mean() - 1, relative_area_step=np.diff(area) / area[:-1],
                  rgb_step=np.abs(np.diff(values[:, :3], axis=0)).max(axis=1),
                  tracking_confidence=values[:, 6], valid_flow_coverage=values[:, 7])
    record = {}
    for label, trace in traces.items():
        # Initial observations lack inherited geometry measurements. A leading
        # unavailable value can be removed with its exact corresponding pulse sample.
        first = 1 if not np.isfinite(trace[0]) and np.isfinite(trace[1:]).all() else 0
        trace = trace[first:]
        aligned = pulse[-len(trace):]
        record.update(tagged(label, feature_set(trace, fps, peak) | diag.coupling(aligned, trace, fps, peak)))
    return record, traces


def frame_regions(labels, roi, ids, geometry, frame):
    areas = np.bincount(labels.ravel())
    box = roi.get("roi_xyxy")
    require(not box or roi["roi_status"] == "valid", ("ROI box status", frame))
    overlap = None
    if box:
        x0, y0, x1, y1 = box
        require(0 <= x0 < x1 <= labels.shape[1] and 0 <= y0 < y1 <= labels.shape[0],
                ("ROI bounds", frame))
        overlap = np.bincount(labels[y0:y1, x0:x1].ravel(), minlength=len(areas))
    positions = {}
    for pid, idx in ids.items():
        if pid >= len(areas) or not areas[pid]:
            continue
        area, x, y = geometry[idx, frame, 3:6]
        require(area == areas[pid], ("area join", pid, frame))
        positions[pid] = dict(midpoint_frame=frame, midpoint_area_pixels=int(area), centroid_x=x,
                              centroid_y=y, roi_overlap_pixels=None if overlap is None else overlap[pid],
                              roi_overlap_fraction=None if overlap is None else overlap[pid] / area,
                              roi_status=roi["roi_status"])
    return positions, neighbors(labels)


def pair_features(window, candidate_rows, positions, boundary, track_data, waveforms, results):
    for left, right in combinations([row["persistent_id"] for row in candidate_rows if row["selected"]], 2):
        a, b = positions[left], positions[right]
        joined = tuple(sorted((left, right)))
        x = a["centroid_x"] - b["centroid_x"]
        y = a["centroid_y"] - b["centroid_y"]
        brightness = diag.correlation(track_data[left][:, :3].mean(axis=1),
                                     track_data[right][:, :3].mean(axis=1))
        results["selected_region_pairs"].append(window | dict(
            left_id=joined[0], right_id=joined[1], centroid_distance_px=np.hypot(x, y),
            touching=joined in boundary, brightness_pearson_detrended=brightness,
            candidate_pearson_detrended=diag.correlation(waveforms[left], waveforms[right]),
            valid_samples=len(waveforms[left]), both_retained=all(
                row["retained"] for row in candidate_rows if row["persistent_id"] in joined)))


def audit_fusion(window, candidate_rows, fusion, waves, constituents, weights, results, fps):
    checked = [row for row in candidate_rows if row["selected"]]
    require({row["persistent_id"] for row in checked} == set(json.loads(fusion["selected_ids"]))
            and {row["persistent_id"] for row in checked} == set(weights),
            ("fusion selected join", window))
    retained_ids = json.loads(fusion["retained_ids"])
    require(set(retained_ids) == {row["persistent_id"] for row in checked if row["retained"]},
            ("fusion retention join", window))
    result = window | {field: value for field, value in fusion.items()
                       if field not in ("source", "run", "stream", "population", "fusion_compute_seconds")}
    valid = fusion["fusion_status"] == "valid"
    require(np.isfinite(waves[:, 0]).sum() == fusion["valid_samples"]
            and valid == np.isfinite(waves[:, 0]).all(), ("fused coverage", window))
    components = dict(zip(("weighted", "uniform", "unaligned"), waves.T, strict=True))
    if valid:
        members = np.stack([constituents[pid][:, 1] for pid in retained_ids])
        w = np.array([weights[pid]["final_weight"] for pid in retained_ids])
        require(np.allclose(w @ members, waves[:, 0], atol=1e-12, rtol=0)
                and np.allclose(members.mean(axis=0), waves[:, 1], atol=1e-12, rtol=0)
                and np.isclose(1 / np.dot(w, w), fusion["effective_region_count"]),
                ("fusion arithmetic", window))
    center = fusion["stage7_group_center_hz"]
    for label, trace in components.items():
        result.update(tagged(label, feature_set(trace, fps, center)))
    result["negative_polarity_retained"] = sum(weights[pid]["polarity_sign"] == -1 for pid in retained_ids)
    result["selected_candidate_concentration_median"] = (
        np.median([row["peak_concentration"] for row in checked]) if checked else None)
    results["fusion_diagnostics"].append(result)


def process_recording(recording, results, plot_data):
    grids = {name: read_grid(recording, name) for name in
             (("primary",) if recording == BASE else ("primary", "secondary"))}
    config_data = read_json(recording.config)
    config = SelectionConfig(**config_data["selector" if recording == BASE else "selection"])
    ids = {pid: i for i, pid in enumerate(sorted({key[2] for grid in grids.values() for key in grid["features"]}))}
    geometry, candidates, global_rgb, clock, pixels, maps = read_cached_observations(recording, ids)
    roi = read_roi(recording, clock)
    wanted = {midpoint(window) for grid in grids.values() for window in grid["fusion"].values()}
    spatial = {frame: frame_regions(labels, roi[(frame,)], ids, geometry, frame)
               for frame, labels in maps if frame in wanted}
    require(spatial.keys() == wanted, ("spatial midpoint completeness", recording.name))
    print(f"{recording.name}: verified {len(clock)} cached RGB partitions and clocks", flush=True)
    results["global_rgb_observations"].extend(
        dict(recording=recording.name, frame_index=i, decoder_seconds=t, nominal_seconds=n,
             mean_r=rgb[0], mean_g=rgb[1], mean_b=rgb[2], verified_partition_pixels=pixels)
        for i, ((t, n), rgb) in enumerate(zip(clock, global_rgb, strict=True)))
    for name, grid in grids.items():
        grid["bounds"] = {identity: (row["first_frame"], row["last_frame"] + 1)
                          for identity, row in grid["fusion"].items()}
        waves = waveform_arrays(grid["waves"], grid, clock, ("primary_value", "uniform_value", "unaligned_value"))
        constituents = waveform_arrays(grid["constituents"], grid, clock,
                                       ("normalized_value", "signed_value"), constituent=True)
        require(grid["decisions"].keys() == grid["fusion"].keys() == waves.keys(), ("window keys", name))
        for identity, decision in grid["decisions"].items():
            window_index, method = identity
            fusion = grid["fusion"][identity]
            start, stop = grid["bounds"][identity]
            absolute = fusion["start_seconds"], fusion["end_seconds"]
            require(all((start, stop) == tuple(np.searchsorted(clock[:, col], absolute)) for col in (0, 1))
                    and (recording == PILOT_RECORD or key(decision, CONTEXT) == key(fusion, CONTEXT)),
                    ("window time join", recording.name, name, identity))
            window = dict(recording=recording.name, grid=name, window_index=window_index, method=method,
                          start_seconds=absolute[0], end_seconds=absolute[1],
                          first_frame=start, last_frame=stop-1, expected_samples=stop-start)
            selected = {k[2]: row for k, row in grid["selected"].items() if k[:2] == identity}
            weights = {k[2]: row for k, row in grid["weights"].items() if k[:2] == identity}
            constituent = {k[2]: trace for k, trace in constituents.items() if k[:2] == identity}
            features = [row for k, row in grid["features"].items() if k[:2] == identity]
            scored = audit_selection(window, features, selected, decision, config, results)
            positions, boundary = spatial[midpoint(fusion)]
            global_window = global_rgb[start:stop]
            brightness = global_window.mean(axis=1)
            relative_global = global_window / global_window.mean(axis=0) - 1
            control = np.array([[diag.number(roi[(i,)][channel]) for channel in RGB]
                                for i in range(start, stop)])
            current = []
            track_data, waveforms, motion = {}, {}, {}
            fused = waves[identity]
            for row in scored:
                pid = row["persistent_id"]
                require((row["expected_first_frame"], row["expected_last_frame"], row["expected_samples"]) ==
                        (start, stop - 1, stop - start) and key(row, CONTEXT) == key(fusion, CONTEXT),
                        ("feature window join", recording.name, name, identity, pid))
                track = geometry[ids[pid], start:stop]
                pulse = candidates[ids[pid], start:stop, METHODS.index(method)]
                require(np.isfinite(track[:, :6]).all() and np.isfinite(pulse).all(), ("candidate extent", window, pid))
                peak = row["candidate_frequency_hz"] if row["resolved_peak"] else None
                require(row["frequency_spacing_hz"] == recording.fps / len(pulse), ("candidate frequency resolution", window, pid))
                weight = weights.get(pid, {})
                retained = weight.get("coherence_gate_pass") is True
                selection_status = ("selected" if pid in selected else "passed_unselected" if row["gate_pass"]
                                    else "candidate_gate_rejected")
                context = window | dict(persistent_id=pid, candidate_bpm=60 * peak if peak is not None else None,
                                        selection_status=selection_status, selected=pid in selected, retained=retained)
                positions_row = positions[pid]
                other = grid["features"].get((window_index, METHODS[1 - METHODS.index(method)], pid), {})
                other_peak = other.get("candidate_frequency_hz")
                candidate = row | context | positions_row | dict(
                    valid_waveform_samples=len(pulse), polarity_sign=weight.get("polarity_sign"),
                    anchor_correlation=weight.get("anchor_correlation"), final_weight=weight.get("final_weight"),
                    fused_correlation_detrended=diag.correlation(pulse, fused[:, 0]),
                    area_coefficient_of_variation=np.std(track[:, 3]) / np.mean(track[:, 3]),
                    pos_chrom_difference_hz=abs(peak - other_peak) if peak is not None and other_peak is not None else None)
                current.append(candidate)
                results["candidate_diagnostics"].append(candidate)
                if pid in selected:
                    results["spatial_diagnostics"].append(candidate)
                excluded_rgb = diag.leave_one_out_rgb(global_window, track[:, :3], track[:, 3], pixels)
                excluded_brightness = excluded_rgb.mean(axis=1)
                results["illumination_diagnostics"].append(context
                    | tagged("global_brightness", feature_set(brightness, recording.fps, peak)
                             | diag.coupling(pulse, brightness, recording.fps, peak))
                    | tagged("leave_one_out", feature_set(excluded_brightness, recording.fps, peak)
                             | diag.coupling(pulse, excluded_brightness, recording.fps, peak))
                    | tagged("global_rg", feature_set(relative_global[:, 0] - relative_global[:, 1], recording.fps, peak))
                    | tagged("global_bg", feature_set(relative_global[:, 2] - relative_global[:, 1], recording.fps, peak)))
                diagnostics, motion[pid] = motion_features(track, pulse, recording.fps, peak)
                results["motion_diagnostics"].append(context | diagnostics)
                results["rgb_consistency_diagnostics"].append(context | dict(
                    control="superpixel", frequency_resolution_hz=recording.fps / len(track),
                    pos_chrom_difference_hz=candidate["pos_chrom_difference_hz"])
                    | diag.rgb_features(track[:, :3], recording.fps, peak))
                if pid in selected:
                    # Match the comparison frequency when evaluating the conventional crop control.
                    results["rgb_consistency_diagnostics"].append(context | dict(
                        control="conventional_roi_at_same_candidate_frequency",
                        frequency_resolution_hz=recording.fps / len(control))
                        | diag.rgb_features(control, recording.fps, peak))
                track_data[pid], waveforms[pid] = track, pulse
            pair_features(window, current, positions, boundary, track_data, waveforms, results)
            audit_fusion(window, current, fusion, fused, constituent, weights, results, recording.fps)
            plots = plot_data[(recording.name, name)]
            plots.append((window, current, brightness, fused, waveforms, motion, constituent, recording.fps))
        print(f"{recording.name}: {name} grid diagnostics computed", flush=True)


def conditional_analysis(results):
    """Read only evaluated tables after reference-free measurements are finished."""
    original = index(native(OUTPUTS / "stage10/evaluation_windows.csv"), KEY[:2])
    pilot = index((row for row in rows(PILOT / "evaluation_01/robustness_windows.csv")
                   if row["pipeline"] in ("superpixel_pos", "superpixel_chrom")),
                  ("grid", *KEY[:2], "evaluation_policy"))
    candidates = defaultdict(list)
    for row in results["candidate_diagnostics"]:
        candidates[key(row, ("recording", "grid", *KEY[:2]))].append(row)
    reference = defaultdict(list)
    for fusion in results["fusion_diagnostics"]:
        identity = key(fusion, ("recording", "grid", *KEY[:2]))
        group = candidates[identity]
        for policy in ("strict", CONDITIONAL):
            if fusion["recording"] == BASE.name:
                ref = original[identity[2:]]
                bpm = ref["reference_primary_bpm"] if policy == CONDITIONAL else None
                status = ref["reference_status"] if policy == CONDITIONAL else "unavailable"
            else:
                ref = pilot[(*identity[1:], policy)]
                bpm, status = ref["reference_bpm"], ref["reference_status"]
            require(key(ref, ("start_seconds", "end_seconds", "first_frame", "last_frame"))
                    == key(fusion, ("start_seconds", "end_seconds", "first_frame", "last_frame")),
                    ("evaluation join", identity, policy))
            window = {field: fusion[field] for field in ("recording", "grid", *KEY[:2], "start_seconds", "end_seconds")}
            prediction = window | dict(evaluation_policy=policy, reference_bpm=bpm, reference_status=status,
                                       predicted_bpm=ref["predicted_bpm"],
                                       absolute_error_bpm=ref["absolute_error_bpm"] if bpm is not None else None)
            reference["frozen_window_comparison"].append(prediction)
            for label, subset in (
                ("all", group), ("selected", [r for r in group if r["selected"]]),
                ("unselected", [r for r in group if not r["selected"]]),
                ("candidate_gate_rejected", [r for r in group if not r["gate_pass"]]),
                ("passed_unselected", [r for r in group if r["gate_pass"] and not r["selected"]]),
                ("retained", [r for r in group if r["retained"]]),
            ):
                reference["oracle_candidate_analysis"].append(
                    window | dict(evaluation_policy=policy, reference_bpm=bpm, selection_subset=label)
                    | diag.oracle_counts(subset, bpm))
            if bpm is None:
                continue
            for row in group:
                candidate_bpm = row["candidate_bpm"]
                reference["candidate_oracle_errors"].append(window | dict(
                    persistent_id=row["persistent_id"], evaluation_policy=policy, reference_bpm=bpm,
                    candidate_bpm=candidate_bpm, quality_q=row["quality_q"], selected=row["selected"],
                    retained=row["retained"], gate_pass=row["gate_pass"], roi_overlap_fraction=row["roi_overlap_fraction"],
                    centroid_x=row["centroid_x"], centroid_y=row["centroid_y"],
                    absolute_error_bpm=abs(candidate_bpm - bpm) if candidate_bpm is not None else None))
            if fusion["fusion_status"] == "valid":
                record = prediction.copy()
                for label in ("weighted", "uniform", "unaligned"):
                    peak = fusion[f"{label}_peak_hz"]
                    valid = peak is not None and not fusion[f"{label}_peak_at_band_edge"]
                    record[f"{label}_diagnostic_absolute_error_bpm"] = abs(60 * peak - bpm) if valid else None
                reference["fusion_oracle_comparison"].append(record)
    return reference


def tracked_inputs():
    """Capture source and prior output fingerprints with explicit recording boundaries."""
    paths = [ROOT / "README.md", *ROOT.glob("*.py"), *ROOT.glob("src/**/*.py"),
             *ROOT.glob("tests/**/*.py"), ROOT.parent / "stages/stage_13_1_failure_analysis_prompt.md"]
    for folder in ("stage1", "stage3", "stage4", "stage5", "stage6", "stage7", "stage8", "stage9",
                   "stage10", "stage11_amended"):
        paths.extend(path for path in (OUTPUTS / folder).rglob("*") if path.is_file()
                     and path.suffix not in (".avi", ".mp4"))
    paths.extend(path for path in PILOT.rglob("*") if path.is_file() and path.suffix not in (".avi", ".mp4"))
    return sorted(set(paths))


def fingerprints(paths):
    return {str(path.relative_to(ROOT.parent)): sha256_file(path) for path in paths}


def verify_frozen_inputs(hashes):
    base = read_json(BASE.config)["input_sha256"]
    pilot = read_json(PILOT / "prediction_01/prediction_freeze.json")["files"]
    historical = {((ROOT / path) if not Path(path).is_absolute() else Path(path), expected)
                  for path, expected in base.items() if "stage7_tests.tmp.txt" not in path}
    historical.update((PILOT / "prediction_01" / path, expected) for path, expected in pilot.items())
    stage10 = read_json(OUTPUTS / "stage10/stage10_config.json")["input_sha256"]
    historical.update((Path(path), expected) for path, expected in stage10.items() if Path(path).is_relative_to(ROOT))
    for path, expected in historical:
        require(hashes[str(path.relative_to(ROOT.parent))] == expected, ("historical freeze hash", path))
    return len(historical)


def peak_working_set():
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("page_faults", wintypes.DWORD)] + [
                (field, ctypes.c_size_t) for field in ("peak_working_set", "working_set", "peak_paged",
                                                       "paged", "peak_nonpaged", "nonpaged",
                                                       "pagefile", "peak_pagefile")]

        counters = Counters()
        counters.size = ctypes.sizeof(counters)
        kernel = ctypes.windll.kernel32
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        query = ctypes.windll.psapi.GetProcessMemoryInfo
        query.argtypes = (wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD)
        require(query(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.size), "memory query")
        return counters.peak_working_set
    import resource
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == "darwin" else 1024)


def run(output):
    from src.stage13_reporting import create_plots, write_report

    require(output.is_relative_to(OUTPUTS), "Stage 13 output must be within the project outputs directory")
    output.mkdir(parents=True)
    start = perf_counter()
    paths = tracked_inputs()
    before = fingerprints(paths)
    historical = verify_frozen_inputs(before)
    results, plot_data = defaultdict(list), defaultdict(list)
    runtimes = {}
    for recording in (BASE, PILOT_RECORD):
        phase = perf_counter()
        process_recording(recording, results, plot_data)
        runtimes[recording.name] = perf_counter() - phase
        print(f"{recording.name} audited in {runtimes[recording.name]:.1f}s", flush=True)

    for name, table in results.items():
        write_csv(output / f"{name}.csv", table)
    for recording in (BASE, PILOT_RECORD):
        folder = output / recording.name
        folder.mkdir()
        for name in ("selection_windows", "spatial_diagnostics", "selected_region_pairs"):
            write_csv(folder / f"{name}.csv", [r for r in results[name] if r["recording"] == recording.name])
    reference = conditional_analysis(results)
    reference_folder = output / "reference_informed"
    reference_folder.mkdir()
    for name, table in reference.items():
        write_csv(reference_folder / f"{name}.csv", table)

    phase = perf_counter()
    create_plots(output, results, reference, plot_data)
    runtimes["plots"] = perf_counter() - phase
    phase = perf_counter()
    with (output / "test_results.txt").open("w", encoding="utf-8") as log:
        subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-v"],
                       cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=True)
    runtimes["regression_tests"] = perf_counter() - phase
    after = fingerprints(paths)
    require(tracked_inputs() == paths and before == after, "Version 1 input mutation")
    write_json(output / "input_hashes.json", dict(before=before, after=after, identical=True))
    summary = dict(recordings=[BASE.name, PILOT_RECORD.name], scope="frozen native window grids",
                   verified_input_count=len(before), verified_historical_hash_count=historical,
                   no_video_decode=True, no_video_byte_reads=True, no_tracking_rerun=True,
                   held_out_accessed=False, unchanged_input_fingerprints=True,
                   runtime_seconds=runtimes, elapsed_seconds=perf_counter() - start,
                   process_peak_working_set_bytes=peak_working_set(),
                   table_rows={name: len(table) for name, table in (results | reference).items()})
    write_report(output, summary, results, reference)
    write_json(output / "stage13_1_summary.json", summary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUTS / "stage13_1")
    run(parser.parse_args().output.resolve())


if __name__ == "__main__":
    main()
