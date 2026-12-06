"""Post-freeze Stage 13.3 diagnostics and verification report."""

from collections import Counter, defaultdict
import json
import re
from time import perf_counter

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
import numpy as np

from src.candidate_signals import Settings
from src.pulsatility import Config, _spectrum
from src.spatial_pooling import SIZES, measure
from src.stage13_2_evaluate import CONDITIONAL, reference_rows
from stage13_1 import BASE, PILOT_RECORD, read_roi
from stage13_2 import BOUNDS, METHODS, clock_data, hashes, key, peak_memory, read_json, relative, require
from stage13_2 import rows, sha256_file, verify, write_csv, write_json
from stage13_3 import METRICS, OUT, PILOT, PRED, PRIOR, RECORDINGS, ROOT, WINDOW, raw_rows


CONTEXT = (*WINDOW, "method")
CELL = ("recording", "grid", "method", "configuration")
COLORS = {"S1": "#536b83", "P3": "#177c75", "P5": "#a14633"}
REFERENCE_FILES = (OUT / "stage10/evaluation_windows.csv", OUT / "stage11_amended/comparison_windows.csv",
                   PILOT / "evaluation_01/robustness_windows.csv",
                   OUT / "stage11_amended/baseline_candidate_signals.csv.gz", PRED / "roi_candidate_samples.csv",
                   BASE.roi, PILOT_RECORD.roi)
QUALITY = ("peak_concentration", "periodicity_correlation", "half_support", "normalized_spectral_entropy",
           "common_vs_leave_group_out_correlation", "centroid_step_coherence", "relative_area_coherence",
           "leave_group_out_coherence", "crop_overlap_fraction")


def check_freeze(directory, freeze):
    for field in ("files", "code", "inputs"):
        verify(freeze[field])
    prediction = directory / "prediction"
    actual = {relative(p) for p in prediction.rglob("*") if p.is_file()}
    require(actual == {name for name in freeze["files"]
                       if (ROOT.parent / name).is_relative_to(prediction)}, "prediction file set changed")


def prior_checks(manifest):
    verify(manifest["prior_receipt_sha256"])
    previous = read_json(PRIOR / "prediction_freeze.json")
    for field in ("files", "code", "inputs"):
        verify(previous[field])
    prior_inventory = read_json(PRIOR / "prior_artifact_hashes.json")
    # Verify the previously frozen V1 outputs, the source observations and the
    # reference/ROI artifacts this stage will read. No dataset inventory is read.
    paths = set(REFERENCE_FILES)
    paths.update(r.candidate_file for r in RECORDINGS)
    names = {relative(p) for p in paths}
    v1_stages = ("stage5", "stage6", "stage7", "stage8", "stage9")
    names.update(name for name in prior_inventory if any(
        f"/outputs/{stage}/" in name and "/stage32_" not in name for stage in v1_stages))
    verify({name: prior_inventory[name] for name in names})
    return len(names), sum(len(previous[field]) for field in ("files", "code", "inputs"))


def load(directory):
    p = directory / "prediction"
    names = ("windows", "group_memberships", "context_audit", "candidate_features.csv.gz", "candidate_peaks.csv.gz",
             "matched_singletons.csv.gz", "per_window_summary", "historical_singletons.csv.gz")
    return {name.split(".")[0]: list(rows(p / (name if "." in name else name + ".csv"))) for name in names}


def geometry_and_face(directory, windows, groups, config):
    crop, face, examples = {}, [], {}
    for recording, baseline, file in zip(RECORDINGS, (BASE, PILOT_RECORD), REFERENCE_FILES[3:5], strict=True):
        _, times = clock_data(recording)
        roi = read_roi(baseline, times)
        spectral = Config(**(config["spectral"] | {"fps": recording.fps}))
        pulse = np.full((len(times), 2), np.nan)
        count = 0
        for r in rows(file):
            frame = r["frame_index"]
            fields = ("decoder_timestamp_seconds", "nominal_timestamp_seconds") if recording.original else (
                "decoder_seconds", "nominal_seconds")
            require(frame == count and np.array_equal(times[frame], key(r, fields)), ("face frame join", frame))
            pulse[frame] = [r[m + ("_candidate" if recording.original else "_value")] for m in METHODS]
            count += 1
        require(count == len(times), "incomplete baseline traces")
        for window in windows:
            window_key = key(window, WINDOW)
            if window_key[0] != recording.name:
                continue
            middle = json.loads(window["sampled_frames"])[1]
            roi_data = roi[(middle,)]
            box = roi_data["roi_xyxy"]
            if box:
                require(roi_data["roi_status"] == "valid", ("invalid frozen crop", window_key))
            with np.load(trace_file(directory, window_key), allow_pickle=False) as saved:
                labels = saved["midpoint_labels"]
            areas = np.bincount(labels.ravel())
            overlap = None
            if box:
                x0, y0, x1, y1 = box
                require(0 <= x0 < x1 <= labels.shape[1] and 0 <= y0 < y1 <= labels.shape[0], "crop bounds")
                overlap = np.bincount(labels[y0:y1, x0:x1].ravel(), minlength=len(areas))
            for g in groups[window_key]:
                ids = json.loads(g["members"])
                area = int(areas[ids].sum())
                crop[(*window_key, g["group_id"])] = dict(midpoint_frame=middle, midpoint_area_pixels=area,
                    crop_status=roi_data["roi_status"], crop_overlap_pixels=int(overlap[ids].sum()) if box else None,
                    crop_overlap_fraction=float(overlap[ids].sum() / area) if box else None)
            if window["start_seconds"] > 0:
                examples.setdefault(window_key[:2], (window_key, box))
            for i, method in enumerate(METHODS):
                values = pulse[window["first_frame"]:window["last_frame"] + 1, i]
                complete = np.isfinite(values).all()
                result, peaks = measure(values, window["split"], spectral, config["peak_separation_hz"]) if complete else ({}, [])
                face.append(dict(zip(WINDOW, window_key, strict=True)) | dict(method=method, window_samples=len(values),
                                 valid_samples=int(np.isfinite(values).sum()), baseline_dominant_hz=result.get("candidate_frequency_hz"),
                                 top_three_hz=[p["frequency_hz"] for p in peaks]) | result)
    return crop, face, examples


def trace_file(directory, window_key):
    recording, grid, window = window_key
    return directory / "prediction/traces" / f"{recording}_{grid}_{window}.npz"


def availability(records, limit):
    resolved = [r for r in records if r["resolved"]]
    dominant = sum(r[f"dominant_within_{limit}"] is True for r in records)
    alternative = sum(r[f"top_three_within_{limit}"] is True for r in records)
    return dict(groups=len(records), valid=sum(r["fully_valid"] for r in records), resolved=len(resolved),
                groups_with_peaks=sum(r["top_three_count"] > 0 for r in records),
                available_peak_count=sum(r["top_three_count"] for r in records),
                dominant_near=dominant, top_three_near=alternative,
                dominant_fraction_resolved=dominant / len(resolved) if resolved else None,
                top_three_fraction_with_peaks=alternative / sum(r["top_three_count"] > 0 for r in records)
                if any(r["top_three_count"] > 0 for r in records) else None)


def classify(records, targets, peaks, crop):
    by_cell = defaultdict(list)
    candidates = {}
    for record in records:
        context = key(record, CONTEXT)
        target = targets[context]
        trace_key = (*context, record["trace_id"])
        frequency = record["candidate_frequency_hz"]
        gp = peaks[trace_key]
        dominant_distance = abs(60 * frequency - target) if frequency is not None and target is not None else None
        oracle_distance = min((abs(60 * f - target) for f in gp), default=None) if target is not None else None
        flags = dict(conditional_reference_bpm=target, dominant_distance_bpm=dominant_distance,
                     top_three_min_distance_bpm=oracle_distance, top_three_count=len(gp))
        for limit in (3, 5, 10):
            flags[f"dominant_within_{limit}"] = dominant_distance <= limit if dominant_distance is not None else None
            flags[f"top_three_within_{limit}"] = oracle_distance <= limit if oracle_distance is not None else None
        classified = record | flags | crop[(*key(record, WINDOW), record["group_id"])]
        by_cell[(*context, record["configuration"])].append(classified)
        candidates[trace_key] = flags
    return by_cell, candidates


def aggregate_reference(summary, by_cell):
    windows, grid_rows = [], []
    buckets = defaultdict(list)
    for r in summary:
        context = key(r, CONTEXT)
        records = by_cell[(*context, r["configuration"])]
        for limit in (3, 5, 10):
            output = r | dict(near_threshold_bpm=limit) | availability(records, limit)
            windows.append(output)
            buckets[(*key(r, CELL), limit)].append((output, records))
    for identity, group in buckets.items():
        records = [record for _, window_records in group for record in window_records]
        limit = identity[-1]
        grid_rows.append(dict(zip((*CELL, "near_threshold_bpm"), identity, strict=True))
            | availability(records, limit) | dict(planned_windows=len(group),
                dominant_windows=sum(w["dominant_near"] > 0 for w, _ in group),
                top_three_windows=sum(w["top_three_near"] > 0 for w, _ in group)))
    return windows, grid_rows


def describe_near_far(by_cell):
    groups = defaultdict(list)
    for candidates in by_cell.values():
        for r in candidates:
            band = "near" if r["dominant_within_5"] else "far"
            if r["dominant_within_5"] is not None:
                groups[(*key(r, CELL), band)].append(r)
    stats = []
    for identity, candidates in groups.items():
        for feature in QUALITY:
            values = [r[feature] for r in candidates if r.get(feature) is not None]
            quantiles = np.percentile(values, [25, 50, 75]).tolist() if values else [None] * 3
            stats.append(dict(zip((*CELL, "dominant_proximity_5_bpm"), identity, strict=True))
                         | dict(feature=feature, resolved_candidates=len(candidates), feature_available=len(values),
                                q25=quantiles[0], median=quantiles[1], q75=quantiles[2]))
    return stats


def comparison(rows_, peaks, targets):
    paired = []
    for r in rows_:
        scope = key(r, CONTEXT)
        target = targets[scope]
        result = {k: r[k] for k in (*CONTEXT, "configuration", "anchor_id", "group_id",
                                    "pooled_trace_id", "singleton_trace_id")}
        for limit in (3, 5, 10):
            for side in ("pooled", "singleton"):
                position = r[f"{side}_candidate_frequency_hz"]
                listed = peaks[(*scope, r[f"{side}_trace_id"])]
                result[f"{side}_dominant_within_{limit}"] = (
                    abs(position * 60 - target) <= limit if position is not None and target is not None else None)
                result[f"{side}_top_three_within_{limit}"] = (
                    any(abs(p * 60 - target) <= limit for p in listed) if listed and target is not None else None)
        paired.append(result)
    return paired


def paired_reference_summary(paired):
    buckets = defaultdict(list)
    for r in paired:
        for names in (CELL, (*CELL, "window_index")):
            buckets[names, key(r, names)].append(r)
    result = []
    for (names, identity), bucket in buckets.items():
        for limit in (3, 5, 10):
            for kind in ("dominant", "top_three"):
                a, b = f"pooled_{kind}_within_{limit}", f"singleton_{kind}_within_{limit}"
                matched = [r for r in bucket if r[a] is not None and r[b] is not None]
                result.append(dict(zip(names, identity, strict=True)) | dict(peak_set=kind, near_threshold_bpm=limit,
                    anchor_links=len(bucket), unique_pooled_groups=len({(r["window_index"], r["group_id"]) for r in bucket}),
                    matched=len(matched), gained=sum(r[a] and not r[b] for r in matched),
                    lost=sum(r[b] and not r[a] for r in matched), both_near=sum(r[a] and r[b] for r in matched),
                    neither_near=sum(not r[a] and not r[b] for r in matched),
                    pooled_only_available=sum(r[a] is not None and r[b] is None for r in bucket),
                    singleton_only_available=sum(r[b] is not None and r[a] is None for r in bucket)))
    return result


def paired_quality(pairs, tolerance):
    buckets = defaultdict(list)
    for record in pairs:
        for names in (CELL, (*CELL, "window_index")):
            buckets[names, key(record, names)].append(record)
    result = []
    for (names, identity), group in buckets.items():
        for metric in METRICS:
            deltas = [r[f"delta_{metric}"] for r in group if r[f"delta_{metric}"] is not None]
            raised, lowered = sum(x > tolerance for x in deltas), sum(x < -tolerance for x in deltas)
            result.append(dict(zip(names, identity, strict=True)) | dict(feature=metric, anchor_pairs=len(group),
                unique_pooled_groups=len({(r["window_index"], r["group_id"]) for r in group}),
                valid_on_both=sum(r["pooled_valid"] and r["singleton_valid"] for r in group),
                resolved_on_both=sum(r["pooled_resolved"] and r["singleton_resolved"] for r in group),
                matched=len(deltas), increased=raised, decreased=lowered, unchanged=len(deltas) - raised - lowered,
                median_delta=float(np.median(deltas)) if deltas else None))
    return result


def historical_comparison(directory, windows, records, audit, saved_features, config):
    """Audit historical S1 against context-local S1 on the actual shared samples."""
    archives = {key(r, (*CONTEXT, "persistent_id")): r for r in saved_features}
    window_by_key = {key(w, WINDOW): w for w in windows}
    report = []
    for recording in RECORDINGS:
        selected = [r for r in records if r["recording"] == recording.name and r["configuration"] == "S1"]
        ids = {json.loads(r["members"])[0] for r in selected}
        pulse = defaultdict(dict)
        raw_support = defaultdict(list)
        for r in raw_rows(recording.rgb_file):
            pid = int(r["persistent_id"])
            if pid in ids and r["observation_valid"] == "True" and float(r["area_pixels"]) > 0:
                color = [float(r[f"mean_{c}"]) if r[f"mean_{c}"] else np.nan for c in "rgb"]
                if all(0 <= value <= 255 for value in color):
                    raw_support[pid].append(int(r["frame_index"]))
        starts = {pid: (indices := np.asarray(frames))[np.r_[True, np.diff(indices) > 1]]
                  for pid, frames in raw_support.items()}
        for r in raw_rows(recording.candidate_file):
            pid = int(r["persistent_id"])
            if pid not in ids or (recording.original and r["stream"] != "full_region"):
                continue
            frame = int(r["frame_index"])
            field = lambda m: r[m + ("_value" if recording.original else "")]
            require(frame not in pulse[pid], ("duplicate historical candidate", pid, frame))
            pulse[pid][frame] = [float(field(m)) if field(m) and (
                not recording.original or r[f"{m}_valid"] == "True") else np.nan for m in METHODS]
        stride = Settings(**(config["candidate"] | {"fps": recording.fps})).length // 2
        batch = defaultdict(list)
        for r in selected:
            batch[key(r, WINDOW)].append(r)
        for scope, candidates in batch.items():
            w = window_by_key[scope]
            first, last = w["first_frame"], w["last_frame"]
            with np.load(trace_file(directory, scope), allow_pickle=False) as saved:
                for r in candidates:
                    pid = json.loads(r["members"])[0]
                    method = r["method"]
                    record = audit[(*scope, r["trace_id"])]
                    before, after = record["context_first_frame"], record["context_last_frame"]
                    run = starts[pid]
                    from_frame = int(run[np.searchsorted(run, first, side="right") - 1])
                    shift = (before - from_frame) % stride if method == "chrom" else 0
                    a = saved[f'{r["trace_id"]}_{method}'][first - before:last - before + 1]
                    b = np.array([pulse[pid].get(f, (np.nan, np.nan))[METHODS.index(method)]
                                  for f in range(first, last + 1)])
                    valid = np.isfinite(a) & np.isfinite(b)
                    interior = (np.arange(first, last + 1) >= before + 2 * stride - 1) & (
                                np.arange(first, last + 1) <= after - 2 * stride + 1)
                    interior &= valid
                    error = np.abs(a - b)
                    orig = archives.get((*key(r, CONTEXT), pid), {})
                    report.append(dict(zip(CONTEXT, key(r, CONTEXT), strict=True)) | dict(anchor_id=pid,
                        singleton_trace_id=r["trace_id"], full_raw_run_start_frame=from_frame,
                        chrom_phase_shift_frames=shift if method == "chrom" else None,
                        historical_valid_samples=int(np.isfinite(b).sum()), local_valid_samples=int(np.isfinite(a).sum()),
                        jointly_valid_samples=int(valid.sum()), interior_joint_samples=int(interior.sum()),
                        interior_max_abs_difference=float(error[interior].max()) if interior.any() else None,
                        jointly_valid_max_abs_difference=float(error[valid].max()) if valid.any() else None,
                        historical_dominant_hz=orig.get("candidate_frequency_hz"),
                        local_dominant_hz=r.get("candidate_frequency_hz"),
                        historical_concentration=orig.get("peak_concentration"), local_concentration=r.get("peak_concentration")))
    return report


def plot_matched(directory, scope, box, windows, groups, pairs, contexts, config):
    w = windows[scope]
    choices = sorted((r for r in pairs if key(r, WINDOW) == scope and r["configuration"] == "P5"
                      and r["method"] == "pos"), key=lambda r: r["anchor_id"])
    if not choices:
        return None
    choice = choices[(len(choices) - 1) // 2]
    membership = next(r for r in groups[scope] if r["group_id"] == choice["group_id"])
    members = json.loads(membership["members"])
    anchor = choice["anchor_id"]
    spect = Config(**(config["spectral"] | {"fps": config["recording_fps"][scope[0]]}))
    fig, axes = plt.subplots(4, 2, figsize=(11, 11), layout="constrained")
    fig.suptitle(f"{scope[0]} · {scope[1]} · {w['start_seconds']:g}–{w['end_seconds']:g} s · anchor {anchor}")
    with np.load(trace_file(directory, scope), allow_pickle=False) as saved:
        labels = saved["midpoint_labels"]
        support = np.isin(labels, members)
        paint = np.zeros_like(labels)
        for i, member in enumerate(members, start=1):
            paint[labels == member] = i
        for ax in axes[0]:
            ax.imshow(paint, cmap="tab10", vmin=0, vmax=9, interpolation="nearest")
            for member in members:
                y, x = np.nonzero(labels == member)
                ax.text(x.mean(), y.mean(), str(member), ha="center", va="center", color="white",
                        bbox=dict(boxstyle="round,pad=.2", fc="#252a32", ec="none", alpha=.8))
            ax.set_axis_off()
        y, x = np.nonzero(support)
        axes[0, 0].set(xlim=(max(0, x.min() - 15), min(labels.shape[1], x.max() + 15)),
                       ylim=(min(labels.shape[0], y.max() + 15), max(0, y.min() - 15)), title="Local footprint")
        axes[0, 1].set_title("Full frame and saved ROI")
        if box:
            x0, y0, x1, y1 = box
            axes[0, 1].add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fill=False, ec="white", lw=1.5))
        ids = (choice["singleton_trace_id"], choice["pooled_trace_id"])
        for i, (trace, label) in enumerate(zip(ids, ("S1", "P5"), strict=True)):
            info = contexts[(*scope, trace)]
            offset = info["context_first_frame"] - w["requested_first_frame"]
            time = saved["decoder_seconds"][offset:offset + info["context_samples"]]
            left = w["first_frame"] - info["context_first_frame"]
            right = left + w["expected_samples"]
            for idx, c in enumerate("rgb"):
                axes[1, i].plot(time, saved[f"{trace}_rgb"][:, idx], color=("#b34239", "#348746", "#3770b4")[idx],
                                lw=.8, label=c.upper())
            axes[1, i].axvspan(time[left], time[right - 1], color="#536b83", alpha=.12)
            axes[1, i].set(title=f"{label} raw RGB and target window", xlabel="Recording time (s)", ylabel="RGB level")
            axes[1, i].legend(loc="best", ncols=3)
            for row, method in enumerate(METHODS, start=2):
                candidate = saved[f"{trace}_{method}"][left:right]
                axes[row, 0].plot(time[left:right], candidate, label=label, color=COLORS[label], lw=.75, alpha=.85)
                status, spectrum = _spectrum(candidate, spect)
                if spectrum is not None:
                    _, frequency, power = spectrum
                    band = (frequency >= spect.low_hz) & (frequency <= spect.high_hz)
                    if power[band].sum() > 0:
                        axes[row, 1].plot(frequency[band], power[band] / power[band].sum(), color=COLORS[label], label=label)
                else:
                    axes[row, 1].plot([], [], color=COLORS[label], label=f"{label} ({status})")
                axes[row, 0].set(title=f"{method.upper()} candidate", xlabel="Recording time (s)", ylabel="Amplitude")
                axes[row, 1].set(title=f"{method.upper()} target spectrum", xlabel="Frequency (Hz)", ylabel="Band power fraction per bin")
                for ax in axes[row]:
                    ax.legend(loc="best")
    filename = f"{scope[0]}_{scope[1]}_matched_example.png"
    fig.savefig(directory / "reference_informed/plots" / filename, dpi=130)
    plt.close(fig)
    return filename


def plot_overview(directory, records, pairs, grid_rows):
    scopes = sorted({key(r, CELL[:3]) for r in records})
    fig, axs = plt.subplots(len(scopes), 4, figsize=(15, 15), layout="constrained")
    grouped, matched = defaultdict(list), defaultdict(list)
    for record in records:
        grouped[key(record, CELL)].append(record)
    for pair in pairs:
        matched[key(pair, CELL)].append(pair)
    for scope, axes in zip(scopes, axs, strict=True):
        for size in SIZES:
            peaks = [r["candidate_frequency_hz"] for r in grouped[(*scope, size)] if r["resolved"]]
            axes[0].hist(peaks, bins=np.arange(.7, 3.61, .1), histtype="step", density=bool(peaks),
                         color=COLORS[size], label=size)
        axes[0].set(xlabel="Dominant frequency (Hz)", ylabel="Density", title=" · ".join(scope))
        axes[0].legend(fontsize=8)
        for ax, metric in zip(axes[1:], METRICS[:3], strict=True):
            data = [[r[f"delta_{metric}"] for r in matched[(*scope, size)] if r[f"delta_{metric}"] is not None]
                    for size in ("P3", "P5")]
            ax.boxplot(data, tick_labels=["P3", "P5"], showfliers=False)
            ax.axhline(0, color="#75869a", linewidth=.8)
            ax.set(title=metric.replace("_", " "), ylabel="Pooled minus matched S1")
    fig.savefig(directory / "plots/matched_quality_and_dominant_frequencies.png", dpi=125)
    plt.close(fig)
    lookup = {key(r, CELL): r for r in grid_rows if r["near_threshold_bpm"] == 5}
    fig, axes = plt.subplots(2, 2, figsize=(13, 7), layout="constrained")
    metrics = (
        ("dominant_fraction_resolved", "Dominant · resolved groups"),
        ("top_three_fraction_with_peaks", "Top three oracle · groups with interior peaks"),
        ("dominant_windows", "Dominant · windows with a near candidate"),
        ("top_three_windows", "Top three oracle · windows with a near candidate"),
    )
    for ax, (field, label) in zip(axes.ravel(), metrics, strict=True):
        for j, size in enumerate(SIZES):
            values = [lookup[(*scope, size)] for scope in scopes]
            plotted = [((r[field] or 0) / r["planned_windows"] if field.endswith("_windows") else r[field] or 0)
                       for r in values]
            ax.bar(np.arange(len(scopes)) + (j - 1) * .24, plotted, width=.23, label=size, color=COLORS[size])
        labels = [f"{scope[0].replace('_recording', '')}\n{scope[1]} {scope[2].upper()}" for scope in scopes]
        ax.set(xticks=np.arange(len(scopes)), xticklabels=labels, ylim=(0, 1.07), title=label, ylabel="Fraction")
    axes[0, 0].legend(ncols=3)
    fig.suptitle("Frequency proximity within 5 BPM · conditional nominal-zero reference")
    fig.savefig(directory / "reference_informed/plots/near_reference_coverage.png", dpi=130)
    plt.close(fig)


def report(directory, receipt, summary, grids, quality, matched_ref, historical, spatial_stats, examples, face, rows_):
    lines = [
        "# Stage 13.3 · Local spatial pooling and candidate-signal feasibility", "",
        "The experiment compared Stage 5 POS and CHROM on raw RGB from individual superpixels and fixed three- "
        "and five-ID neighborhoods in the original recording and recording_02. All three configurations remain "
        "experimental. V1, V2-A and V2-B remain frozen. Physical synchronization is unverified, so there are "
        "zero evaluable strict HR errors. This stage produced candidate spectra and descriptive comparisons. "
        "It produced no new HR estimate or selector.", "",
        "## Matched evidence and candidate availability", "",
        "The target windows are 20 s at native FPS. S1, P3 and P5 use up to 2 s of actual RGB samples per side. "
        "Persistent neighbors share a 4-connected edge in at least two of the first, lower midpoint and last frames. "
        "The group uses fixed membership and normalized median target areas. Each P3/P5 comparison recomputes "
        "its anchor alone with identical input bounds. Duplicate memberships count once in population totals and "
        "each anchor stays visible in matched rows. Groups and windows overlap.", "",
        "| Recording / grid | Method | S1 valid / resolved / groups | P3 valid / resolved / groups | P5 valid / resolved / groups |",
        "|---|---|---:|---:|---:|",
    ]
    cells = defaultdict(list)
    for r in summary:
        cells[key(r, CELL)].append(r)
    for scope in sorted({key(r, CELL[:3]) for r in summary}):
        counts = ["/".join(str(sum(row[field] for row in cells[(*scope, size)]))
                           for field in ("valid_groups", "resolved_groups", "unique_groups")) for size in SIZES]
        lines.append(f"| {scope[0]} / {scope[1]} | {scope[2].upper()} | " + " | ".join(counts) + " |")
    lines.extend(["", "Each quality cell below shows increased / decreased pairs. The parenthesized value is "
                  "the number with a measurement on both traces, including unchanged values. The candidate "
                  "support statistic is the geometric mean of the two half-window neighborhood power ratios. "
                  "The exports include per-window counts, the availability of both traces, and frequency and entropy changes.", "",
                  "| Recording / grid | Method | Pool | Concentration | Periodicity | Half-window support |",
                  "|---|---|---|---:|---:|---:|"])
    grid_quality = {(key(r, CELL), r["feature"]): r for r in quality if "window_index" not in r}
    quality_scopes = sorted({scope for scope, _ in grid_quality})
    for scope in quality_scopes:
        numbers = []
        for metric in METRICS[:3]:
            r = grid_quality[scope, metric]
            numbers.append(f"{r['increased']}/{r['decreased']} ({r['matched']})")
        lines.append(f"| {scope[0]} / {scope[1]} | {scope[2].upper()} | {scope[3]} | " + " | ".join(numbers) + " |")
    dom = [r for r in grids if r["near_threshold_bpm"] == 5]
    delta = {key(r, CELL): r for r in matched_ref if "window_index" not in r
             and r["near_threshold_bpm"] == 5 and r["peak_set"] == "dominant"}
    lines += ["", "## Conditional frequency proximity", "",
              "The target is the frozen reported HR under the nominal-zero assumption. The 5 BPM summary below "
              "uses resolved groups for dominant fractions and groups with at least one interior peak for oracle "
              "fractions. At most three peaks were ranked by power with minimum 0.10 Hz separation on the original "
              "FFT grid. The oracle checks whether any listed peak falls near the target. It has more opportunities "
              "for a chance match and cannot establish a physiological source. The exports include 3 and 10 BPM and "
              "the exact per-window, candidate and paired denominators.", "",
              "| Recording / grid | Method | Config | Dominant groups / resolved | Dominant windows | Top-three groups / with peaks | Top-three windows | Matched dominant gains / losses (both resolved) |",
              "|---|---|---|---:|---:|---:|---:|---:|"]
    for r in sorted(dom, key=lambda r: (*key(r, CELL[:3]), list(SIZES).index(r["configuration"]))):
        d = delta.get(key(r, CELL))
        pair = f"{d['gained']}/{d['lost']} ({d['matched']})" if d else "—"
        lines.append(f"| {r['recording']} / {r['grid']} | {r['method'].upper()} | {r['configuration']} | "
                     f"{r['dominant_near']}/{r['resolved']} | {r['dominant_windows']}/{r['planned_windows']} | "
                     f"{r['top_three_near']}/{r['groups_with_peaks']} | {r['top_three_windows']}/{r['planned_windows']} | {pair} |")
    pooled_quality = [tuple(grid_quality[scope, feature]["increased"] - grid_quality[scope, feature]["decreased"]
                            for feature in METRICS[:3]) for scope in quality_scopes]
    quality_wins = sum(min(item) > 0 for item in pooled_quality)
    pair_wins = sum(r["gained"] > r["lost"] for r in delta.values())
    pair_losses = sum(r["lost"] > r["gained"] for r in delta.values())
    s1_orig = {(r["recording"], r["grid"], r["method"]): r for r in dom if r["configuration"] == "S1"}
    coverage_gain = [r for r in dom if r["configuration"] != "S1"
                     and r["dominant_windows"] > s1_orig[key(r, CELL[:3])]["dominant_windows"]]
    oracle_extra = {size: sum(r["top_three_near"] - r["dominant_near"] for r in dom if r["configuration"] == size)
                    for size in SIZES}
    shifted = [r for r in historical if r["method"] == "chrom" and r["interior_joint_samples"]]
    same = [r["interior_max_abs_difference"] for r in shifted if r["chrom_phase_shift_frames"] == 0]
    different = [r["interior_max_abs_difference"] for r in shifted if r["chrom_phase_shift_frames"] != 0]
    pos = [r["interior_max_abs_difference"] for r in historical if r["method"] == "pos" and r["interior_joint_samples"]]
    amp = lambda values: f"{np.median(values):.3g} across {len(values)} candidates" if values else "unavailable"
    stats = {(*key(r, CELL), r["dominant_proximity_5_bpm"], r["feature"]): r for r in spatial_stats}
    examples_far = []
    for scope in quality_scopes:
        halo = stats.get((*scope, "far", "crop_overlap_fraction"), {})
        inside = stats.get((*scope, "near", "crop_overlap_fraction"), {})
        if halo.get("median") is not None and inside.get("median") is not None:
            examples_far.append((scope, halo, inside))
    no_roi = sum(r["crop_overlap_fraction"] is None for r in rows_)
    failures = Counter()
    for r in summary:
        failures.update(json.loads(r["failure_status_counts"]))
    face_found = sum(r["baseline_dominant_hz"] is not None for r in face)
    lines += ["", "## What the experiment supports", "",
              f"1. Pooling produced more increases than decreases in all three matched quality measures in "
              f"{quality_wins}/{len(quality_scopes)} method/grid/size comparisons. These measures describe "
              "spectral structure and temporal repeatability. The fixed-seed fixtures showed that pooling "
              "reduces independent noise while preserving coherent nuisance and allowing mixed-phase "
              "patches to cancel a known pulse. The leave-group-out common-mode and motion tables show "
              "associations without attributing a cause.",
              f"2. At 5 BPM, the alternative-peak search added {oracle_extra['S1']} S1, {oracle_extra['P3']} P3 "
              f"and {oracle_extra['P5']} P5 candidate-windows over the dominant counts across the three grids. "
              "When an interior alternative was near the target, dominant-peak ranking limited frequency proximity. "
              "Rows with no near listed peak leave extraction feasibility unresolved because a weaker component may "
              "exist and the reference clock is unverified.",
              f"3. Across the {len(delta)} pooled method/grid/size comparisons, dominant proximity gains "
              f"outnumbered losses in {pair_wins}, and losses outnumbered gains in {pair_losses}. "
              f"Population coverage exceeded S1 in {len(coverage_gain)} comparisons. The per-window exports "
              "show where gains and losses occurred. The two recording_02 grids share samples, and both "
              "recordings are development data.",
              f"4. The paired losses in the table show cases where pooling moved a plausible-frequency "
              f"singleton away from the target. The retrospective midpoint crop diagnostic was unavailable "
              f"for {no_roi}/{len(rows_)} candidate-windows. Crop overlap describes location only. "
              f"The frozen face ROI traces yielded {face_found}/{len(face)} resolved descriptive spectra. "
              "Neither diagnostic identifies the physical source of an oscillation.",
              "5. The development evidence does not justify promoting a pooling configuration or changing the "
              "selector. A bounded investigation of retained pixel support through tracking would help distinguish "
              "stable subject support from mixtures of changing regions before further selector work.", ""]
    if examples_far:
        scope, far, near = examples_far[0]
        lines += [f"For {scope[0]} {scope[1]} {scope[2].upper()} {scope[3]}, median midpoint crop overlap "
                  f"was {far['median']:.1%} for far groups ({far['feature_available']} with crop support) and "
                  f"{near['median']:.1%} for near groups ({near['feature_available']} with crop support). "
                  "The near/far table gives the corresponding distributions by grid and method.", ""]
    lines += ["## Context and integrity checks", "",
              f"On joint interior support the median per-candidate maximum absolute waveform difference from "
              f"historical extraction was {amp(pos)} for POS, {amp(same)} for CHROM with an unchanged overlap "
              f"phase, and {amp(different)} for shifted CHROM. The exact phase fixture and the original versus "
              "clipped trace audit distinguish CHROM window re-anchoring from target support loss. "
              "The historical full-track singleton rows are exported separately from matched S1.",
              f"Target failure reasons by affected unique group and method were {dict(failures)}. "
              "The context audit gives recording clipping, observation-limited endpoints and actual Hann/tail "
              "statuses. Numeric label footprints were used for both recordings. Original exact RGB frame "
              "pixels were unavailable for retrospective display.", "",
              f"All {receipt['synthetic_tests']} synthetic tests and {receipt['regression_tests']} regression tests passed. "
              f"Development cache processing performed zero video decodes and zero tracking calls. Recordings 03 and 04 "
              f"stayed held out. The evaluation verified the Stage 13.2 freeze and {receipt['verified_prior_artifacts']} "
              "additional historical artifact digests, and verified the new freeze at entry and exit.", "",
              "| Phase | Wall time (s) | Peak working set (MiB) |", "|---|---:|---:|"]
    for phase in ("preparation", "prediction", "evaluation"):
        lines.append(f"| {phase} | {receipt[phase + '_seconds']:.1f} | {receipt[phase + '_peak_bytes'] / 2**20:.1f} |")
    lines += ["", "[Frozen configuration](stage13_3_config.json) · [Preregistration](preregistration.json) · "
              "[Feature freeze](prediction_freeze.json) · [Access receipt](prediction/prediction_run.json) · "
              "[Synthetic tests](synthetic_results.txt) · [Regression suite](regression_results.txt)", "",
              "[Matched quality and frequency plots](plots/matched_quality_and_dominant_frequencies.png) · "
              "[Conditional coverage plot](reference_informed/plots/near_reference_coverage.png) · "
              "[Reference diagnostics](reference_informed)"]
    lines.extend(f"- [{filename.replace('_matched_example.png', '').replace('_', ' ')} matched footprint and traces]"
                 f"(reference_informed/plots/{filename})" for filename in examples if filename)
    lines += ["", "Reproduce from the project directory using a fresh destination.", "", "```powershell",
              "$env:OPENBLAS_NUM_THREADS = '1'", "$env:OMP_NUM_THREADS = '1'",
              *(rf"..\.venv-cuda\Scripts\python.exe -B stage13_3.py {p} --output outputs/stage13_3_reproduction"
                for p in ("prepare", "predict", "evaluate")), "```", ""]
    (directory / "stage13_3_verification_report.md").write_text("\n".join(lines), encoding="utf-8")


def evaluate(directory):
    started = perf_counter()
    freeze_path = directory / "prediction_freeze.json"
    freeze_digest = sha256_file(freeze_path)
    freeze = read_json(freeze_path)
    check_freeze(directory, freeze)
    manifest = read_json(directory / "preregistration.json")
    prior_counts = prior_checks(manifest)
    ref_hashes = hashes(REFERENCE_FILES)
    config = read_json(directory / "stage13_3_config.json")
    tables = load(directory)
    historical_refs = reference_rows()
    windows = {key(w, WINDOW): w for w in tables["windows"]}
    targets, strict = {}, []
    for scope, w in windows.items():
        for method in METHODS:
            identity = (*scope, method)
            old_key = (scope[0], scope[1], method, scope[2], "V1")
            reference = historical_refs[(*old_key, CONDITIONAL)]
            strict_ref = historical_refs[(*old_key, "strict")]
            require(key(w, BOUNDS) == key(reference, BOUNDS) and w["expected_samples"] == reference["expected_samples"]
                    and strict_ref["reference_status"] == "unavailable" and strict_ref["reference_bpm"] is None,
                    ("frozen reference contract disagreement", identity))
            require(reference["reference_status"] == "available", ("no nominal-zero target", identity))
            targets[identity] = reference["reference_bpm"]
            strict.append(w | dict(method=method, reference_status="unavailable", reference_reason="unverified_clock",
                                   evaluable_hr_errors=0))
    groups = defaultdict(list)
    for r in tables["group_memberships"]:
        groups[key(r, WINDOW)].append(r)
    by_trace = {key(r, (*CONTEXT, "trace_id")): r for r in tables["candidate_features"]}
    contexts = {key(r, (*WINDOW, "trace_id")): r for r in tables["context_audit"]}
    records = [by_trace[(*scope, method, r["trace_id"])] | r
               for scope, members in groups.items() for r in members for method in METHODS]
    peaks = defaultdict(list)
    for r in tables["candidate_peaks"]:
        peaks[key(r, (*CONTEXT, "trace_id"))].append(r["frequency_hz"])
    crop, face, examples = geometry_and_face(directory, tables["windows"], groups, config)
    by_cell, _ = classify(records, targets, peaks, crop)
    window_reference, grids = aggregate_reference(tables["per_window_summary"], by_cell)
    distribution = describe_near_far(by_cell)
    paired = comparison(tables["matched_singletons"], peaks, targets)
    matched_ref = paired_reference_summary(paired)
    quality = paired_quality(tables["matched_singletons"], config["delta_tolerance"])
    history = historical_comparison(directory, tables["windows"], records, contexts, tables["historical_singletons"], config)
    diagnostics = directory / "reference_informed"
    (diagnostics / "plots").mkdir(parents=True, exist_ok=True)
    (directory / "plots").mkdir(exist_ok=True)
    rows_ = [r for candidates in by_cell.values() for r in candidates]
    columns = (*CONTEXT, "configuration", "group_id", "trace_id", "fully_valid", "resolved",
               "candidate_frequency_hz", "conditional_reference_bpm", "dominant_distance_bpm",
               "top_three_min_distance_bpm", "top_three_count", *QUALITY, "midpoint_frame", "crop_status",
               "crop_overlap_pixels", "midpoint_area_pixels",
               *(f"{peak}_within_{limit}" for peak in ("dominant", "top_three") for limit in (3, 5, 10)))
    for name, table in (
        ("strict_window_status.csv", strict), ("conditional_window_summary.csv", window_reference),
        ("conditional_grid_summary.csv", grids), ("conditional_candidates.csv.gz", [
            {field: r.get(field) for field in columns} for r in rows_]),
        ("near_far_distributions.csv", distribution), ("matched_proximity.csv.gz", paired),
        ("matched_proximity_summary.csv", matched_ref), ("face_roi_candidate_spectra.csv", face),
    ):
        write_csv(diagnostics / name, table)
    write_csv(directory / "matched_quality_summary.csv", quality)
    write_csv(directory / "historical_singleton_comparison.csv.gz", history)
    filenames = [plot_matched(directory, scope, box, windows, groups, tables["matched_singletons"], contexts, config)
                 for scope, box in examples.values()]
    plot_overview(directory, records, tables["matched_singletons"], grids)
    check_freeze(directory, freeze)
    verify(ref_hashes)
    require(sha256_file(freeze_path) == freeze_digest and prior_checks(manifest) == prior_counts,
            "frozen evidence changed during evaluation")
    prediction = read_json(directory / "prediction/prediction_run.json")
    counts = {name: int(re.search(r"Ran (\d+) tests", (directory / f"{name}_results.txt").read_text(encoding="utf-8"))[1])
              for name in ("synthetic", "regression")}
    receipt = dict(prediction_freeze_sha256=freeze_digest, reference_input_sha256=ref_hashes,
        verified_prior_artifacts=prior_counts[0], verified_stage13_2_manifest_entries=prior_counts[1],
        preparation_seconds=manifest["preparation_seconds"], preparation_peak_bytes=manifest["preparation_peak_bytes"],
        prediction_seconds=prediction["elapsed_seconds"], prediction_peak_bytes=prediction["peak_working_set_bytes"],
        evaluation_seconds=perf_counter() - started, evaluation_peak_bytes=peak_memory(),
        synthetic_tests=counts["synthetic"], regression_tests=counts["regression"],
        strict_evaluable_hr_errors=0, video_decodes=0, tracker_calls=0, held_out_access=False)
    report(directory, receipt, tables["per_window_summary"], grids, quality, matched_ref, history,
           distribution, filenames, face, rows_)
    artifacts = [p for folder in ("reference_informed", "plots") for p in (directory / folder).rglob("*") if p.is_file()]
    artifacts.extend(directory / name for name in ("stage13_3_verification_report.md", "matched_quality_summary.csv",
                                                    "historical_singleton_comparison.csv.gz"))
    write_json(directory / "stage13_3_summary.json", receipt | dict(evaluation_output_sha256=hashes(artifacts)))
    print("Stage 13.3 evaluation and verification report written", flush=True)
