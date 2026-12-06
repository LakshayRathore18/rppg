"""Preregister, extract and evaluate local RGB pooling in separate processes."""

import argparse
from collections import Counter, defaultdict
from dataclasses import asdict, fields
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from time import perf_counter

import numpy as np

from src.candidate_signals import Extractor, Settings
from src.pulsatility import Config, plan_windows
from src.spatial_pooling import (SIZES, adjacency, contiguous_context, fixed_rgb, leave_group_out,
                                 measure, memberships, nuisance, overlaps)
from stage13_2 import (OUT, PILOT, PRED, ROOT, RECORDINGS, METHODS, SOURCE, TIMES, clock_data, hashes,
                       key, peak_memory, prediction_boundary, raw_rows, read_json, relative, require,
                       rows, sha256_file, verify, window_contract, write_csv, write_json)


PRIOR = OUT / "stage13_2/stage13_2_complete"
WINDOW = ("recording", "grid", "window_index")
LABELS = (OUT / "stage3/label_maps", PILOT / "extraction_01/label_maps")
STAGE5 = OUT / "stage5/stage5_summary.json"
STAGE6 = OUT / "stage6/stage6_summary.json"
CONFIG_PATHS = (STAGE5, STAGE6, PRED / "stage12_config.json", PRED / "stage12_protocol.json",
                PRIOR / "stage13_2_config.json")
RGB_GEOMETRY = (*(f"mean_{c}" for c in "rgb"), "area_pixels", "centroid_x_pixels", "centroid_y_pixels",
                "tracking_confidence", "valid_flow_coverage", "motion_median_pixels",
                "bbox_x_min_pixels", "bbox_y_min_pixels", "bbox_x_max_exclusive_pixels",
                "bbox_y_max_exclusive_pixels")
METRICS = ("peak_concentration", "periodicity_correlation", "half_support", "candidate_frequency_hz",
           "normalized_spectral_entropy", "common_vs_leave_group_out_correlation",
           "centroid_step_coherence", "relative_area_coherence", "leave_group_out_coherence")


def config():
    original = read_json(STAGE5)["configuration"]
    spectral = read_json(STAGE6)["configuration"]
    pilot = read_json(PRED / "stage12_config.json")
    previous = read_json(PRIOR / "stage13_2_config.json")
    require(original == pilot["candidates"] and spectral == pilot["spectral"] == previous["spectral"],
            "historical extraction or spectral configuration differs")
    require(read_json(PRED / "stage12_protocol.json")["grid_anchors"] == RECORDINGS[1].grid_anchors,
            "recording_02 grid anchors differ")
    candidate = {field.name: original[field.name] for field in fields(Settings)}
    return dict(stage="13.3", spectral=spectral, candidate=candidate, sizes=SIZES, context_seconds=2.,
                min_neighbor_frames=2, peak_separation_hz=.10, near_bpm=[3, 5, 10], delta_tolerance=1e-12,
                groups="target first/lower midpoint/last, 4-connected, persistence/boundary/ID rank",
                weights="median target area, fixed over actual context",
                example="lowest positive-start window per grid with P5 support, median available P5 anchor",
                grid_anchors={r.name: r.grid_anchors for r in RECORDINGS},
                recording_fps={r.name: r.fps for r in RECORDINGS},
                strict_reference="unavailable", conditional_reference="historical nominal-zero targets")


def input_paths():
    paths = set(CONFIG_PATHS)
    for recording, label_dir in zip(RECORDINGS, LABELS, strict=True):
        paths.update((recording.rgb_file, recording.clock_file, label_dir / "manifest.json"))
        paths.update(label_dir / entry["filename"]
                     for entry in read_json(label_dir / "manifest.json")["chunks"])
        for grid in recording.grid_anchors:
            grid_files = recording.grid_files(grid)
            paths.update((grid_files["features"], grid_files["decisions"]))
    return paths


def code_paths():
    return [ROOT / name for name in (
        "stage13_3.py", "src/spatial_pooling.py", "src/stage13_3_evaluate.py", "tests/test_spatial_pooling.py",
        "stage13_2.py", "src/stage13_2_evaluate.py", "stage13_1.py", "src/candidate_signals.py",
        "src/pulsatility.py", "src/stage13_diagnostics.py", "src/selection_v2.py", "src/label_storage.py",
        "stage4.py", "stage5.py", "stage6.py", "stage7.py", "stage8.py", "stage9.py", "stage12.py",
        "stage12b.py")] + [ROOT.parent / "stages/stage_13_3_spatial_pooling_prompt.md"]


def prepare(directory):
    started = perf_counter()
    directory.mkdir(parents=True)
    for name, pattern in (("synthetic_results.txt", ["-p", "test_spatial_pooling.py"]),
                          ("regression_results.txt", [])):
        with (directory / name).open("w", encoding="utf-8") as log:
            subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-v", *pattern],
                           cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=True)
    write_json(directory / "stage13_3_config.json", config())
    inputs = hashes(input_paths())
    archived = read_json(PRIOR / "preregistration.json")["input_sha256"]
    archived.update(read_json(PRIOR / "prior_artifact_hashes.json"))
    for name, digest in inputs.items():
        if name in archived:
            require(digest == archived[name], ("prior input changed", name))
    # Hash only metadata and reference-free output receipts here. The evaluation
    # phase verifies the archived artifact inventory after the new freeze.
    historical = hashes(PRIOR / file for file in ("preregistration.json", "prediction_freeze.json",
                                                 "prior_artifact_hashes.json"))
    prerequisite = hashes(directory / file for file in ("stage13_3_config.json", "synthetic_results.txt",
                                                         "regression_results.txt"))
    write_json(directory / "preregistration.json", dict(input_sha256=inputs, code_sha256=hashes(code_paths()),
               prior_receipt_sha256=historical, prerequisite_sha256=prerequisite,
               preparation_seconds=perf_counter() - started, preparation_peak_bytes=peak_memory()))
    print(f"Preregistered {len(inputs)} prediction inputs after both test suites", flush=True)


def read_observations(recording, clock, pixels):
    tracks = defaultdict(list)
    partitions = [dict() for _ in clock]
    for row in raw_rows(recording.rgb_file):
        frame, pid = int(row["frame_index"]), int(row["persistent_id"])
        require(frame in clock and pid not in partitions[frame]
                and tuple(float(row[t]) for t in TIMES) == clock[frame], ("RGB cache join", frame, pid))
        sample = [float(row[name]) if row[name] else np.nan for name in RGB_GEOMETRY]
        area = sample[3]
        partitions[frame][pid] = area
        if (row["observation_valid"] == "True" and np.isfinite(sample[:4]).all()
                and area > 0 and all(0 <= value <= 255 for value in sample[:3])):
            tracks[pid].append((frame, sample))
    total_rgb = np.zeros((len(clock), 3))
    total_area = np.zeros(len(clock))
    cached = {}
    for pid, track in tracks.items():
        frames = np.asarray([frame for frame, _ in track])
        values = np.asarray([sample for _, sample in track])
        require(np.all(np.diff(frames) > 0), ("nonmonotonic cached track", pid))
        area = values[:, 3]
        total_rgb[frames] += area[:, None] * values[:, :3]
        total_area[frames] += area
        cached[pid] = frames, values
    require(all(sum(part.values()) == pixels for part in partitions), "incomplete RGB area partition")
    # Global reconstruction is unavailable on any frame with invalid RGB.
    total_rgb[total_area != pixels] = np.nan
    return cached, partitions, total_rgb


def load_maps(directory, sampled, clock, partitions):
    manifest = read_json(directory / "manifest.json")
    results = {}
    for chunk in manifest["chunks"]:
        indices = chunk["frame_indices"]
        wanted = sampled.intersection(indices)
        if not wanted:
            continue
        path = directory / chunk["filename"]
        require(sha256_file(path) == chunk["file_sha256"], ("label chunk digest", path))
        with np.load(path, allow_pickle=False) as source:
            maps = source["maps"]
            require(list(maps.shape) == chunk["shape"] and maps.dtype == np.int32
                    and source["frame_indices"].tolist() == indices
                    and source["decoder_timestamps"].tolist() == chunk["decoder_timestamps"]
                    and source["nominal_timestamps"].tolist() == chunk["nominal_timestamps"],
                    ("label chunk metadata", path))
            for frame in sorted(wanted):
                offset = indices.index(frame)
                labels = maps[offset]
                require(sha256(labels.tobytes()).hexdigest() == chunk["frame_map_sha256"][offset]
                        and clock[frame] == (chunk["decoder_timestamps"][offset],
                                             chunk["nominal_timestamps"][offset]), ("label frame", frame))
                ids, counts = np.unique(labels, return_counts=True)
                require(partitions[frame] == dict(zip(ids.tolist(), counts.tolist(), strict=True)),
                        ("label/RGB partition", frame))
                results[frame] = labels.copy()
    require(results.keys() == sampled, "sampling frames missing from label archive")
    return results


def sampled_frames(window):
    first, stop = window.first_frame, window.stop_frame
    return first, (first + stop - 1) // 2, stop - 1


def local_tracks(tracks, begin, end, first, stop):
    result = {}
    for pid, (frames, values) in tracks.items():
        left, right = np.searchsorted(frames, [first, stop])
        if right - left != stop - first:
            continue
        lo, hi = np.searchsorted(frames, [begin, end])
        local = np.full((end - begin, values.shape[1]), np.nan)
        local[frames[lo:hi] - begin] = values[lo:hi]
        result[pid] = local
    return result


def weighted_available(values, area):
    finite = np.isfinite(values)
    mass = (area * finite).sum(axis=0)
    return np.divide((area * np.where(finite, values, 0.)).sum(axis=0), mass,
                     out=np.full_like(mass, np.nan), where=mass > 0)


def extract_group(extractor, config, spectral, window, members, stack, target, bounds,
                  total_rgb, pixels, split):
    lo, hi = bounds
    first, stop = target
    rgb, weights = fixed_rgb(stack[:, lo:hi, :3], stack[:, first:stop, 3])
    frames = np.arange(window["requested_first_frame"] + lo, window["requested_first_frame"] + hi)
    _, _, pulses = extractor.extract(frames, rgb, np.full(len(rgb), "valid"))
    center = slice(first - lo, stop - lo)
    target_data = stack[:, first:stop]
    area = target_data[:, :, 3]
    target_rgb = rgb[center]
    outside = leave_group_out(total_rgb, pixels, target_data[:, :, :3], area)
    geometry = np.column_stack((area.sum(axis=0),
                  *(weighted_available(target_data[:, :, col], area) for col in range(4, 9))))
    bbox = np.column_stack((target_data[:, :, 9:11].min(axis=0), target_data[:, :, 11:13].max(axis=0)))
    audit = dict(members=members, weights=weights.tolist(), context_first_frame=int(frames[0]),
                 context_last_frame=int(frames[-1]), context_samples=len(frames),
                 reduced_before_samples=lo, reduced_after_samples=stack.shape[1] - hi,
                 area_median_pixels=float(np.median(geometry[:, 0])),
                 area_cv=float(geometry[:, 0].std() / geometry[:, 0].mean()),
                 member_area_cv=(area.std(axis=1) / area.mean(axis=1)).tolist(),
                 footprint_median_width=float(np.median(bbox[:, 2] - bbox[:, 0])),
                 footprint_median_height=float(np.median(bbox[:, 3] - bbox[:, 1])),
                 confidence_median=float(np.nanmedian(geometry[:, 3])) if np.isfinite(geometry[:, 3]).any() else None,
                 confidence_member_samples=int(np.count_nonzero(np.isfinite(target_data[:, :, 6]))),
                 flow_coverage_member_samples=int(np.count_nonzero(np.isfinite(target_data[:, :, 7]))),
                 global_missing_rgb_samples=int(np.count_nonzero(~np.isfinite(total_rgb).all(axis=1))),
                 leave_group_out_remaining_area_min=float((pixels - area.sum(axis=0)).min()))
    trace = dict(rgb=rgb)
    measurements = {}
    for method, pulse in pulses.items():
        values = pulse.values[center]
        valid = np.isfinite(values)
        diagnostics, peaks = ({}, [])
        if valid.all():
            diagnostics, peaks = measure(values, split, spectral, config["peak_separation_hz"])
        peak = diagnostics.get("candidate_frequency_hz")
        measurements[method] = (dict(valid_samples=int(valid.sum()), fully_valid=bool(valid.all()),
            invalid_reasons=dict(Counter(pulse.status[center][~valid].tolist())),
            target_first_status=str(pulse.status[center][0]), target_last_status=str(pulse.status[center][-1]),
            extraction_block_counts=dict(pulse.windows), resolved=peak is not None)
            | diagnostics | nuisance(target_rgb, outside, geometry, values, spectral, peak), peaks)
        trace[method] = pulse.values
        trace[f"{method}_status"] = pulse.status
        trace[f"{method}_weight"] = pulse.weight
        trace[f"{method}_rejected"] = np.array(pulse.rejected_windows, dtype=str).reshape(-1, 2)
    return audit, measurements, trace


def analyze_window(output, recording, grid, w, times, data, maps, extractor, spectral, config, tables):
    tracks, _, total_rgb, pixels = data
    first, stop = w.first_frame, w.stop_frame
    decoder = times[:, 0]
    begin, end = map(int, np.searchsorted(decoder, (w.start - config["context_seconds"],
                                                  w.end + config["context_seconds"])))
    target = first - begin, stop - begin
    split = int(np.searchsorted(decoder[first:stop], (w.start + w.end) / 2))
    frames = sampled_frames(w)
    base = dict(recording=recording.name, grid=grid, window_index=w.index)
    window = base | dict(start_seconds=w.start, end_seconds=w.end, first_frame=first, last_frame=stop - 1,
                         expected_samples=w.count, split=split, sampled_frames=frames,
                         requested_first_frame=begin, requested_last_frame=end - 1,
                         recording_clipped_before=w.start - config["context_seconds"] < decoder[0],
                         recording_clipped_after=w.end + config["context_seconds"] > decoder[-1])
    tables["windows"].append(window)
    local = local_tracks(tracks, begin, end, first, stop)
    ranked = adjacency((maps[frame] for frame in frames), set(local))
    links, groups = memberships(ranked)
    by_group = {group: group_id for group_id, group in enumerate(groups)}
    cache, traces = {}, {}

    def calculate(members, stack, bounds):
        identity = members, bounds
        if identity not in cache:
            trace_id = len(cache)
            audit, metrics, arrays = extract_group(extractor, config, spectral, window, members, stack,
                                                  target, bounds, total_rgb[first:stop], pixels, split)
            cache[identity] = (trace_id, audit, metrics)
            tables["context_audit"].append(base | dict(trace_id=trace_id) | audit)
            for method, (record, peaks) in metrics.items():
                tables["candidate_features"].append(base | dict(trace_id=trace_id, method=method) | record)
                tables["candidate_peaks"].extend(base | dict(trace_id=trace_id, method=method) | peak for peak in peaks)
            traces.update({f"{trace_id}_{name}": array for name, array in arrays.items()})
        return cache[identity]

    for group, anchors in groups.items():
        stack = np.stack([local[pid] for pid in group])
        bounds = contiguous_context(np.isfinite(stack[:, :, :4]).all(axis=(0, 2)), *target)
        require(bounds is not None, ("eligible membership lost target support", base, group))
        trace_id, _, pooled = calculate(group, stack, bounds)
        group_id = by_group[group]
        size = next(name for name, count in SIZES.items() if count == len(group))
        tables["group_memberships"].append(base | dict(group_id=group_id, configuration=size,
                     members=group, anchor_ids=anchors, anchor_links=len(anchors), trace_id=trace_id))
        if size == "S1":
            continue
        for anchor in anchors:
            control_id, _, control = calculate((anchor,), local[anchor][None, :, :], bounds)
            for method in METHODS:
                a, b = pooled[method][0], control[method][0]
                row = base | dict(configuration=size, group_id=group_id, anchor_id=anchor, method=method,
                    pooled_trace_id=trace_id, singleton_trace_id=control_id,
                    first_context_frame=begin + bounds[0], last_context_frame=begin + bounds[1] - 1,
                    pooled_valid=a["fully_valid"], singleton_valid=b["fully_valid"],
                    pooled_resolved=a["resolved"], singleton_resolved=b["resolved"])
                for name in METRICS:
                    p, s = a.get(name), b.get(name)
                    row.update({f"pooled_{name}": p, f"singleton_{name}": s,
                                f"delta_{name}": p - s if p is not None and s is not None else None})
                tables["matched_singletons"].append(row)
    for (anchor, size), group in links.items():
        tables["anchor_links"].append(base | dict(anchor_id=anchor, group_size=size,
             group_id=by_group.get(group), availability="available" if group else "insufficient_persistent_neighbors",
             neighbors=ranked[anchor]))
    for a, b, intersection, jaccard in overlaps(list(groups)):
        tables["overlapping_memberships"].append(base | dict(group_1=a, group_2=b,
                                                           shared_members=intersection, jaccard=jaccard))
    traces["midpoint_labels"] = maps[frames[1]]
    traces["decoder_seconds"] = decoder[begin:end]
    np.savez_compressed(output / f'{recording.name}_{grid}_{w.index}.npz', **traces)
    print(f"{recording.name} {grid} window {w.index}: {len(local)} anchors, {len(groups)} unique groups", flush=True)


def prediction_tables(tables):
    features = {key(r, (*WINDOW, "trace_id", "method")): r for r in tables["candidate_features"]}
    overlap_count = Counter(key(row, WINDOW) for row in tables["overlapping_memberships"])
    grouped = defaultdict(list)
    links = Counter()
    for row in tables["group_memberships"]:
        grouped[(*key(row, WINDOW), row["configuration"])].append(row)
    for row in tables["anchor_links"]:
        if row["group_id"] is None:
            links[(*key(row, WINDOW), row["group_size"])] += 1
    for window in tables["windows"]:
        scope = key(window, WINDOW)
        for method in METHODS:
            for size, count in SIZES.items():
                groups = grouped[(*scope, size)]
                candidates = [features[(*scope, group["trace_id"], method)] for group in groups]
                anchors = sum(group["anchor_links"] for group in groups)
                tables["per_window_summary"].append(window | dict(method=method, configuration=size,
                    eligible_anchors=len(grouped[(*scope, "S1")]), constructed_anchor_links=anchors,
                    unavailable_anchors=links[(*scope, count)], unique_groups=len(groups),
                    duplicate_membership_links=anchors - len(groups), overlapping_group_pairs_all_sizes=overlap_count[scope],
                    valid_groups=sum(r["fully_valid"] for r in candidates), resolved_groups=sum(r["resolved"] for r in candidates),
                    failed_groups=sum(not r["fully_valid"] for r in candidates),
                    unresolved_valid_groups=sum(r["fully_valid"] and not r["resolved"] for r in candidates),
                    failure_status_counts=dict(Counter(reason for r in candidates for reason in r["invalid_reasons"]))))


def predict(directory):
    started = perf_counter()
    manifest = read_json(directory / "preregistration.json")
    inputs = manifest["input_sha256"]
    require(not (directory / "prediction_freeze.json").exists(), "feature freeze already exists")
    allowed = [ROOT.parent / name for category in ("input_sha256", "code_sha256") for name in manifest[category]]
    accessed, blocked = prediction_boundary(directory, allowed)
    require({relative(p) for p in input_paths()} == inputs.keys(), "prediction allowlist changed")
    for category in ("input_sha256", "code_sha256", "prerequisite_sha256"):
        verify(manifest[category])
    cfg = read_json(directory / "stage13_3_config.json")
    require(cfg == config(), "config differs from preregistration")
    prediction = directory / "prediction"
    traces = prediction / "traces"
    traces.mkdir(parents=True)
    tables = defaultdict(list)
    runtime = {}
    for recording, label_dir in zip(RECORDINGS, LABELS, strict=True):
        stamp = perf_counter()
        clock, times = clock_data(recording)
        spectral = Config(**(cfg["spectral"] | {"fps": recording.fps}))
        extractor = Extractor(Settings(**(cfg["candidate"] | {"fps": recording.fps})))
        plans = {}
        for grid, anchor in recording.grid_anchors.items():
            planned, omitted, timing = plan_windows(np.arange(len(clock)), *times.T, spectral, anchor_seconds=anchor)
            plans[grid] = {w.index: w for w in planned}
            tables["excluded_windows"].extend(dict(recording=recording.name, grid=grid) | row for row in omitted)
            tables["clock_audit"].append(dict(recording=recording.name, grid=grid, timing=timing))
            files = recording.grid_files(grid)
            frozen_decisions = {(r["window_index"], r["method"]) for r in rows(files["decisions"], population="native")}
            require(frozen_decisions == {(w.index, m) for w in planned for m in METHODS}, ("frozen windows", grid))
            filters = {"population": "native"} if recording.original else {}
            for row in rows(files["features"], **filters):
                require(key(row, SOURCE) == recording.source
                        and window_contract(row, plans[grid][row["window_index"]], clock), "historical singleton join")
                tables["historical_singletons"].append(
                    dict(recording=recording.name, grid=grid, historical_context="full_track") | row)
        pixels = int(np.prod(read_json(label_dir / "manifest.json")["map_shape"]))
        tracks, partitions, total_rgb = read_observations(recording, clock, pixels)
        sampled = {frame for grid in plans.values() for w in grid.values() for frame in sampled_frames(w)}
        maps = load_maps(label_dir, sampled, clock, partitions)
        for grid, planned in plans.items():
            for w in planned.values():
                analyze_window(traces, recording, grid, w, times, (tracks, partitions, total_rgb, pixels),
                               maps, extractor, spectral, cfg, tables)
        runtime[recording.name] = perf_counter() - stamp
    prediction_tables(tables)
    for name, table in tables.items():
        suffix = ".csv.gz" if name in {"candidate_features", "candidate_peaks", "historical_singletons",
                                       "overlapping_memberships", "matched_singletons"} else ".csv"
        write_csv(prediction / (name + suffix), table)
    for category in ("input_sha256", "code_sha256", "prerequisite_sha256"):
        verify(manifest[category])
    require(not blocked, ("blocked prediction reads", blocked))
    write_json(prediction / "prediction_run.json", dict(input_reads=sorted(accessed & inputs.keys()),
               blocked_reads=blocked, video_decodes=0, tracker_calls=0, held_out_access=False,
               row_counts={name: len(table) for name, table in tables.items()},
               elapsed_seconds=perf_counter() - started, per_recording_seconds=runtime,
               peak_working_set_bytes=peak_memory()))
    frozen = hashes([*(p for p in prediction.rglob("*") if p.is_file()), directory / "preregistration.json",
                    *(ROOT.parent / path for path in manifest["prerequisite_sha256"])])
    write_json(directory / "prediction_freeze.json", dict(files=frozen, code=manifest["code_sha256"], inputs=inputs))
    print("Reference-free group, trace and feature freeze written", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("prepare", "predict", "evaluate"))
    parser.add_argument("--output", type=Path, default=OUT / "stage13_3")
    args = parser.parse_args()
    directory = args.output.resolve()
    require(directory.is_relative_to(OUT) and directory != OUT, "keep Stage 13.3 output under outputs")
    if args.phase == "evaluate":
        from src.stage13_3_evaluate import evaluate

        evaluate(directory)
    else:
        {"prepare": prepare, "predict": predict}[args.phase](directory)


if __name__ == "__main__":
    main()
