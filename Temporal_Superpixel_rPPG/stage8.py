"""Stage 8 quality-weighted fusion on frozen Stage 7 selections."""

import argparse
from collections import defaultdict
import csv
from dataclasses import asdict
import gzip
import hashlib
import json
from math import fsum, isclose, isfinite
from pathlib import Path
import re
import sys
from time import perf_counter

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import to_rgb
import numpy as np

from src.label_storage import sha256_file
from src.pulsatility import Config, Window, features, plan_windows
from src.signal_fusion import FusionConfig, check_weights, extract_candidate, fuse, reconstruct
from stage6 import METHODS, SOURCE, discover_table, primary_source, read_candidates
from stage7 import POPULATIONS, keyed_table, parse_row, prevent_reference_access, read_json, write_csv, write_json


WINDOW_KEY = ("window_index", "method", "population")
STREAM_KEY = ("method", "population")
TIME_FIELDS = ("frame_index", "decoder_timestamp_seconds", "nominal_timestamp_seconds")
FIXED_EXPECTATIONS = {
    (0, "pos", "native"): [68, 80],
    (2, "pos", "native"): [80, 5425], (2, "pos", "paired"): [80, 5425],
    (2, "chrom", "native"): [145, 137, 9, 115], (2, "chrom", "paired"): [145, 137, 9, 115],
}


def read_csv(path):
    reader = gzip.open if path.suffix == ".gz" else open
    with reader(path, "rt", encoding="utf-8", newline="") as file:
        return [parse_row(row) for row in csv.DictReader(file)]


def key(row, fields=WINDOW_KEY):
    return tuple(row[field] for field in fields)


def index_rows(rows, fields):
    indexed = {}
    for row in rows:
        identity = key(row, fields)
        if identity in indexed:
            raise ValueError(f"Duplicate key {identity}")
        indexed[identity] = row
    return indexed


def verify_handoff(decisions, selections, stage6_windows, inventory, windows, source, config):
    """Validate keys, selections, weights and eligibility before inspecting waveforms."""
    indexed = index_rows(decisions, WINDOW_KEY)
    expected_keys = {(w.index, m, p) for w in windows for m in METHODS for p in POPULATIONS}
    saved6 = index_rows(stage6_windows, WINDOW_KEY)
    if indexed.keys() != expected_keys or saved6.keys() != expected_keys:
        raise ValueError("Stage 6 or 7 is missing a primary window/method/population combination")
    selected = defaultdict(list)
    for row in index_rows(selections, (*WINDOW_KEY, "persistent_id")).values():
        if key(row) not in expected_keys:
            raise ValueError("Selected region has a wrong method, population or window key")
        selected[key(row)].append(row)
    for w in windows:
        for method in METHODS:
            for pop in POPULATIONS:
                identity = (w.index, method, pop)
                decision, prior = indexed[identity], saved6[identity]
                rows = sorted(selected[identity], key=lambda r: r["selection_order"])
                selected[identity] = rows
                if any(any(r[field] != source[field] for field in SOURCE)
                       or (r["start_seconds"], r["end_seconds"]) != (w.start, w.end)
                       for r in [decision, prior, *rows]):
                    raise ValueError(f"Source or window join disagreement at {identity}")
                if (decision["eligible_count"] != prior["population_ids"]
                        or decision["expected_samples"] != w.count
                        or prior["expected_video_samples"] != w.count
                        or decision["selected_count"] != len(rows)
                        or (decision["status"] == "selected") != bool(rows)
                        or (decision["status"] not in ("selected", "no_reliable_selection"))
                        or (not rows and not decision["reason"])
                        or json.loads(decision["selected_ids"]) != [r["persistent_id"] for r in rows]):
                    raise ValueError(f"Stage 7 decision mismatch at {identity}")
                if not rows:
                    continue
                weights = [r["suggested_weight"] for r in rows]
                check_weights(weights, config.weight_tolerance)
                if any(not isfinite(r["quality_q"]) or not 0 <= r["quality_q"] <= 1 for r in rows):
                    raise ValueError(f"Invalid frozen Q at {identity}")
                total = fsum(r["quality_q"] for r in rows)
                if (not total or any(abs(weight - r["quality_q"] / total) > config.weight_tolerance
                                     for weight, r in zip(weights, rows, strict=True))):
                    raise ValueError(f"Stage 7 weight and Q disagree at {identity}")
                for order, row in enumerate(rows, 1):
                    pid = row["persistent_id"]
                    item = inventory.get((w.index, method, pid))
                    if (not item or not item["eligible"] or (pop == "paired" and not item["paired_eligible"])
                            or row["selection_order"] != order or row["selected_group_id"] != decision["leader_group_id"]
                            or any(item[field] != source[field] for field in SOURCE)
                            or (item["expected_first_frame"], item["expected_last_frame"],
                                item["expected_samples"], item["candidate_valid_rows"])
                            != (w.first_frame, w.stop_frame - 1, w.count, w.count)):
                        raise ValueError(f"Selected row is outside exact Stage 6 eligibility at {identity}, {pid}")
    return indexed, selected


def load_inputs(args, config):
    stage7_path = args.stage7 / "stage7_summary.json"
    stage7 = read_json(stage7_path)
    needed7 = ("stage7_config.json", "selected_regions.csv", "window_selection_summary.csv", "frequency_groups.csv")
    expected = {args.stage7 / name: stage7["output_sha256"][name] for name in needed7}
    for name in needed7:
        if stage7["primary_freeze_sha256"][name] != expected[args.stage7 / name]:
            raise ValueError(f"Stage 7 frozen hash mismatch for {name}")
    frozen = read_json(args.stage7 / "stage7_config.json")
    if frozen["input_sha256"] != stage7["input_sha256"]:
        raise ValueError("Stage 7 configuration and manifest input provenance disagree")
    upstream = {Path(name): digest for name, digest in frozen["input_sha256"].items()}
    names = {path.name: path for path in upstream}
    for name in ("stage4_summary.json", "stage5_summary.json", "candidate_signals.csv.gz",
                 "stage6_summary.json", "window_eligibility.csv", "manifest.json"):
        expected[names[name]] = upstream[names[name]]
    hashes = {path: sha256_file(path) for path in (*expected, stage7_path)}
    if any(hashes[path] != digest for path, digest in expected.items()):
        raise ValueError("Saved Stage 3–7 input digest mismatch")
    s4, s5, s6 = (read_json(names[f"stage{i}_summary.json"]) for i in (4, 5, 6))
    s6_config = Config(**s6["configuration"])
    source = frozen["source"]
    if (source != s6["source"] or source != stage7["source"]
            or tuple(source[field] for field in SOURCE) != primary_source(s5)
            or source != dict(zip(SOURCE, ("stage4", "original_cpu_stage3", "full_region"), strict=True))
            or s6["configuration"] != frozen["stage6_configuration"]
            or s6_config.fps != s4["fps_metadata"] or s5["configuration"]["fps"] != s6_config.fps):
        raise ValueError("Stage 4–7 source and clock provenance disagree")
    candidate = discover_table(names["stage5_summary.json"], s5["output_inventory"])
    eligibility_path = Path(stage7["eligibility_inventory"])
    if (candidate != names["candidate_signals.csv.gz"]
            or s6["input_sha256"][candidate.as_posix()] != hashes[candidate]
            or eligibility_path != names["window_eligibility.csv"]
            or s6["output_sha256"][eligibility_path.name] != hashes[eligibility_path]):
        raise ValueError("Saved-table path or digest disagrees with Stage 6")
    tracks, clock, observations, coverage = read_candidates(candidate, tuple(source[field] for field in SOURCE))
    counts = dict(observations=len(observations), ids=len(tracks), frames=len(clock), candidate_coverage=dict(coverage))
    del observations
    frames = sorted(clock)
    decoder, nominal = np.array([clock[frame] for frame in frames]).T
    windows, dropped, _ = plan_windows(frames, decoder, nominal, s6_config)
    if (counts != s6["input_counts"] or counts != stage7["input_counts"] or dropped != s6["dropped_windows"]
            or windows != [Window(**w) for w in frozen["primary_windows"]]
            or [(w.start, w.end, w.count) for w in windows] != [(0, 20, 593), (10, 30, 592), (20, 40, 592)]
            or (len(frames), len(tracks), counts["observations"], s6_config.fps) != (1368, 12270, 204781, 29.609362)):
        raise ValueError("Unexpected primary source counts or half-open window membership")
    inventory = keyed_table(eligibility_path)
    decisions, selected = verify_handoff(
        read_csv(args.stage7 / "window_selection_summary.csv"), read_csv(args.stage7 / "selected_regions.csv"),
        s6["windows"], inventory, windows, source, config,
    )
    manifest_decisions = index_rows(stage7["windows"], WINDOW_KEY)
    for identity, decision in decisions.items():
        expected_ids = FIXED_EXPECTATIONS.get(identity, [])
        recorded = manifest_decisions[identity]
        if (json.loads(decision["selected_ids"]) != expected_ids
                or recorded["selected_ids"] != expected_ids or recorded["status"] != decision["status"]
                or (recorded["reason"] or None) != decision["reason"]):
            raise ValueError(f"Frozen Stage 7 outcome differs from the primary verification expectation at {identity}")
        w = windows[identity[0]]
        for row in selected[identity]:
            item = inventory[w.index, identity[1], row["persistent_id"]]
            for label, frame in (("first", w.first_frame), ("last", w.stop_frame - 1)):
                if tuple(item[f"expected_{label}_{kind}_seconds"] for kind in ("decoder", "nominal")) != clock[frame]:
                    raise ValueError(f"Selected eligibility endpoint clock mismatch at {identity}")
    primary_groups = read_csv(args.stage7 / "frequency_groups.csv")
    map_path = names["manifest.json"]
    if map_path != Path(s4["source_stage3"]) / "label_maps" / "manifest.json":
        raise ValueError("Label map path does not match original Stage 4 tracking provenance")
    label_manifest = read_json(map_path)
    spatial = {}
    for group in primary_groups:
        identity = key(group)
        if group["decision"] != "selected":
            continue
        w = windows[identity[0]]
        frame = group["spatial_frame"]
        if (frame != (w.first_frame + w.stop_frame - 1) // 2 or
                set(json.loads(group["member_ids"])) != {r["persistent_id"] for r in selected[identity]}):
            raise ValueError("Stage 7 spatial frame or group membership disagrees with selection")
        entry = next(item for item in label_manifest["chunks"] if item["first_frame"] <= frame <= item["last_frame"])
        chunk = map_path.parent / entry["filename"]
        digest = hashes.get(chunk) or sha256_file(chunk)
        if upstream.get(chunk) != digest or entry["file_sha256"] != digest:
            raise ValueError("Label chunk hash disagrees with both matching manifests")
        hashes[chunk] = digest
        spatial[identity] = (frame, chunk, entry)
    if spatial.keys() != FIXED_EXPECTATIONS.keys() or {item[0] for item in spatial.values()} != {296, 888}:
        raise ValueError("Representative frame provenance disagrees with the primary experiment")
    return source, counts, s6_config, windows, decisions, selected, tracks, clock, spatial, hashes


def spectral_record(values, split, config):
    evidence, spectrum = features(values, split, config)
    return {field: evidence[field] for field in (
        "spectral_status", "candidate_frequency_hz", "frequency_spacing_hz",
        "peak_concentration", "periodicity_correlation",
    )}, spectrum


def process_windows(source, windows, decisions, selected, tracks, clock, config, spectral_config):
    tables = {name: [] for name in ("summary", "regions", "pairs", "signals", "traces", "spectra", "spectral_metrics")}
    accepted = defaultdict(list)
    for w in windows:
        frames = range(w.first_frame, w.stop_frame)
        split = sum(clock[frame][0] < (w.start + w.end) / 2 for frame in frames)
        for channel, method in enumerate(METHODS):
            for population in POPULATIONS:
                identity = w.index, method, population
                source_key = source | dict(window_index=w.index, start_seconds=w.start, end_seconds=w.end,
                                           method=method, population=population)
                decision, picks = decisions[identity], selected[identity]
                candidates = []
                for row in picks:
                    values, reason = extract_candidate(tracks.get(row["persistent_id"], ()), frames, clock, channel)
                    candidates.append(row | {"values": values, "input_reason": reason})
                phase = perf_counter()
                stats, regions, normalized, signed, variants, matrix = fuse(candidates, w.count, config)
                if not candidates:
                    stats.update(fusion_status="algorithmically_unavailable" if decision["availability"] != "available"
                                 else "selection_rejected", fusion_reason=decision["reason"])
                tables["summary"].append(source_key | dict(
                    stage7_status=decision["status"], stage7_reason=decision["reason"],
                    stage7_availability=decision["availability"], eligible_count=decision["eligible_count"],
                    selected_ids=[row["persistent_id"] for row in picks], selected_count=len(picks),
                    stage7_confidence_mean_q=decision["selection_confidence_mean_q"],
                    stage7_group_center_hz=decision["selected_group_center_hz"],
                    expected_samples=w.count, valid_samples=w.count if "primary" in variants else 0,
                    first_frame=w.first_frame, last_frame=w.stop_frame - 1,
                    first_decoder_seconds=clock[w.first_frame][0], last_decoder_seconds=clock[w.stop_frame - 1][0],
                    first_nominal_seconds=clock[w.first_frame][1], last_nominal_seconds=clock[w.stop_frame - 1][1],
                    fusion_compute_seconds=perf_counter() - phase,
                ) | stats)
                tables["regions"].extend(source_key | row for row in regions.values())
                tables["pairs"].extend(source_key | dict(left_id=a, right_id=b, pearson_r=r) for a, b, r in matrix)
                if "primary" in variants:
                    accepted[method, population].append((w, variants["primary"]))
                for offset, frame in enumerate(frames):
                    absolute = source_key | dict(zip(TIME_FIELDS, (frame, *clock[frame]), strict=True))
                    values = {f"{name}_value": float(variants[name][offset]) if name in variants else None
                              for name in ("primary", "uniform", "unaligned")}
                    tables["signals"].append(absolute | dict(valid="primary" in variants, status=stats["fusion_status"],
                                                            reason=stats["fusion_reason"], retained_count=len(signed)) | values)
                    for candidate in candidates:
                        pid = candidate["persistent_id"]
                        tables["traces"].append(absolute | dict(
                            persistent_id=pid, normalized_value=float(normalized[pid][offset]) if pid in normalized else None,
                            signed_value=float(signed[pid][offset]) if pid in signed else None))
                for series, values in [(("constituent", pid), arr) for pid, arr in normalized.items()] + [
                        ((name, None), arr) for name, arr in variants.items()]:
                    kind, pid = series
                    evidence, spectrum = spectral_record(values, split, spectral_config)
                    series_key = source_key | {"series": kind, "persistent_id": pid}
                    tables["spectral_metrics"].append(series_key | evidence)
                    if spectrum is not None:
                        freq, psd = spectrum
                        in_band = (freq >= spectral_config.low_hz) & (freq <= spectral_config.high_hz)
                        tables["spectra"].extend(series_key | {"frequency_hz": f, "psd": p}
                                                 for f, p in zip(freq[in_band], psd[in_band], strict=True))
    tables["timeline"] = [source | {"method": m, "population": p} | row
                          for m in METHODS for p in POPULATIONS for row in reconstruct(clock, accepted[m, p])]
    return tables


FILES = {
    "summary": "fusion_window_summary.csv", "regions": "fusion_region_weights.csv",
    "pairs": "pairwise_correlations.csv", "signals": "fused_window_signals.csv.gz",
    "traces": "constituent_window_signals.csv.gz", "spectra": "window_psd.csv",
    "spectral_metrics": "window_spectral_metrics.csv", "timeline": "fused_timeline.csv",
}


def export_tables(folder, tables):
    base = (*SOURCE, "window_index", "start_seconds", "end_seconds", *STREAM_KEY)
    empty_fields = {
        "spectra": (*base, "series", "persistent_id", "frequency_hz", "psd"),
        "spectral_metrics": (*base, "series", "persistent_id", "spectral_status", "candidate_frequency_hz",
                             "frequency_spacing_hz", "peak_concentration", "periodicity_correlation"),
    }
    for name, rows in tables.items():
        path = folder / FILES[name]
        if path.suffix == ".gz":
            with gzip.open(path, "wt", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, rows[0])
                writer.writeheader()
                writer.writerows(rows)
        else:
            write_csv(path, rows, empty_fields.get(name, ()))


def validate_saved_outputs(folder, windows, clock, decisions, selected, config):
    """Reload CSVs and reconcile selections, samples, diagnostic traces and segments."""
    loaded = {name: read_csv(folder / path) for name, path in FILES.items()}
    summaries = index_rows(loaded["summary"], WINDOW_KEY)
    regions = index_rows(loaded["regions"], (*WINDOW_KEY, "persistent_id"))
    pairs = index_rows(loaded["pairs"], (*WINDOW_KEY, "left_id", "right_id"))
    signals = index_rows(loaded["signals"], (*WINDOW_KEY, "frame_index"))
    traces = index_rows(loaded["traces"], (*WINDOW_KEY, "frame_index", "persistent_id"))
    timeline = index_rows(loaded["timeline"], (*STREAM_KEY, "frame_index"))
    spectra = index_rows(loaded["spectra"], (*WINDOW_KEY, "series", "persistent_id", "frequency_hz"))
    metrics = index_rows(loaded["spectral_metrics"], (*WINDOW_KEY, "series", "persistent_id"))
    if summaries.keys() != decisions.keys():
        raise RuntimeError("Window summary keys do not match the Stage 7 grid")
    expected_regions = {(*identity, r["persistent_id"]) for identity, rows in selected.items() for r in rows}
    expected_pairs = {(*identity, a["persistent_id"], b["persistent_id"])
                      for identity, rows in selected.items() for a in rows for b in rows}
    if (regions.keys() != expected_regions or pairs.keys() != expected_pairs
            or any(r["pearson_r"] is not None and not -1 <= r["pearson_r"] <= 1 for r in pairs.values())
            or any(not .7 <= r["frequency_hz"] <= 3.5 or not isfinite(r["psd"]) or r["psd"] < 0
                   or k[:-1] not in metrics for k, r in spectra.items())):
        raise RuntimeError("Selected-region or spectral diagnostic keys/ranges do not reconcile")
    by_index = {w.index: w for w in windows}
    contributions = defaultdict(dict)
    expected_count, expected_traces = 0, 0
    for identity, row in summaries.items():
        w = by_index[identity[0]]
        picks = selected[identity]
        ids = [pick["persistent_id"] for pick in picks]
        assert row["stage7_status"] == decisions[identity]["status"]
        assert row["stage7_reason"] == decisions[identity]["reason"]
        assert json.loads(row["selected_ids"]) == ids
        retained = json.loads(row["retained_ids"])
        valid = row["fusion_status"] == "valid"
        assert row["valid_samples"] == (w.count if valid else 0)
        assert row["expected_samples"] == w.count
        assert row["retained_count"] == len(retained)
        if valid:
            assert len(retained) >= config.minimum_regions and row["anchor_id"] in retained
            assert 0 < row["cancellation_ratio"] <= 1 + config.weight_tolerance
        final = {}
        for pick in picks:
            pid = pick["persistent_id"]
            region = regions[*identity, pid]
            assert region["stage7_weight"] == pick["suggested_weight"] and region["quality_q"] == pick["quality_q"]
            assert region["coherence_gate_pass"] == (pid in retained)
            if valid and pid in retained:
                weight = region["final_weight"]
                assert 0 <= weight <= 1
                assert isclose(weight, region["stage7_weight"] / row["retained_stage7_weight_mass"],
                               rel_tol=0, abs_tol=config.weight_tolerance)
                final[pid] = weight
            else:
                assert region["final_weight"] is None
        if valid:
            check_weights(list(final.values()), config.weight_tolerance)
        expected_count += w.count
        expected_traces += w.count * len(ids)
        for frame in range(w.first_frame, w.stop_frame):
            signal = signals[*identity, frame]
            assert key(signal, TIME_FIELDS[1:]) == clock[frame]
            assert signal["valid"] == valid and signal["status"] == row["fusion_status"]
            values = {pid: traces[*identity, frame, pid] for pid in ids}
            for trace in values.values():
                assert key(trace, TIME_FIELDS[1:]) == clock[frame]
                assert all(trace[field] is None or isfinite(trace[field])
                           for field in ("normalized_value", "signed_value"))
            value = signal["primary_value"]
            if valid:
                expected = fsum(weight * values[pid]["signed_value"] for pid, weight in final.items())
                assert isfinite(value) and isclose(value, expected, rel_tol=0, abs_tol=1e-12)
                contributions[identity[1], identity[2], frame][w.index] = value
            else:
                assert value is None
    assert len(signals) == expected_count and len(traces) == expected_traces
    assert len(timeline) == len(METHODS) * len(POPULATIONS) * len(clock)
    for m in METHODS:
        for p in POPULATIONS:
            previous, previous_segment = None, None
            segments = set()
            for frame, timestamps in sorted(clock.items()):
                item = timeline[m, p, frame]
                assert key(item, TIME_FIELDS[1:]) == timestamps
                supplied = contributions[m, p, frame]
                assert json.loads(item["contributing_windows"]) == list(supplied)
                assert item["contributing_window_count"] == len(supplied)
                assert item["valid"] == (len(supplied) == 1)
                if item["valid"]:
                    contributor, value = next(iter(supplied.items()))
                    assert item["fused_value"] == value and item["segment_id"] is not None
                    if contributor != previous:
                        assert item["segment_id"] not in segments
                        segments.add(item["segment_id"])
                    else:
                        assert item["segment_id"] == previous_segment
                    previous, previous_segment = contributor, item["segment_id"]
                else:
                    assert item["segment_id"] is None and item["fused_value"] is None
                    previous, previous_segment = None, None
    return {name + "_rows": len(rows) for name, rows in loaded.items()}


def plot_overview(folder, tables, windows):
    colors = {"pos": "#604097", "chrom": "#c65d16"}
    fig, axes = plt.subplots(3, 2, figsize=(13, 8), layout="constrained",
                             gridspec_kw={"height_ratios": [1, 1, .63]})
    spectra = defaultdict(list)
    for row in tables["spectra"]:
        if row["series"] == "primary":
            spectra[key(row)].append((row["frequency_hz"], row["psd"]))
    labels = {"valid": "Fused", "selection_rejected": "Selection abstained",
              "algorithmically_unavailable": "Hann endpoint", "rejected": "Fusion rejected"}
    for col, pop in enumerate(POPULATIONS):
        time_ax, psd_ax, availability = axes[:, col]
        time_ax.set_title(pop.title())
        for method in METHODS:
            for row in tables["summary"]:
                if key(row, STREAM_KEY) != (method, pop):
                    continue
                index = row["window_index"]
                color = colors[method]
                current = [r for r in tables["signals"] if key(r) == key(row) and r["valid"]]
                label = f"{method.upper()}  {row['start_seconds']:g}–{row['end_seconds']:g} s"
                if current:
                    time_ax.plot([r["decoder_timestamp_seconds"] for r in current],
                                 [r["primary_value"] for r in current], label=label, color=color, lw=.8)
                points = spectra[key(row)]
                if points:
                    x, y = zip(*points)
                    psd_ax.plot(x, y, label=label, color=color, lw=1.25,
                                linestyle="--" if index == 0 else "-")
                ypos = METHODS.index(method)
                status = row["fusion_status"]
                availability.text(index, ypos, labels[status], ha="center", va="center", fontsize=8,
                                  color=color if status == "valid" else ".25",
                                  bbox={"facecolor": color if status == "valid" else ".87", "alpha": .15 if status == "valid" else .5,
                                        "edgecolor": "none", "boxstyle": "round,pad=.35"})
        last = max(row["decoder_timestamp_seconds"] for row in tables["timeline"])
        time_ax.set(xlim=(0, last), ylabel="Fused value", xlabel="Source time (s)")
        time_ax.axvline(20, color=".55", ls=":", lw=1)
        psd_ax.set(xlim=(.7, 3.5), xlabel="Frequency (Hz)", ylabel="PSD (1/Hz)")
        availability.set(xlim=(-.5, len(windows)-.5), ylim=(1.5, -.5), yticks=range(len(METHODS)),
                         yticklabels=[m.upper() for m in METHODS], xticks=range(len(windows)),
                         xticklabels=[f"{w.start:g}–{w.end:g} s" for w in windows])
        for ax in (time_ax, psd_ax):
            ax.grid(alpha=.2)
            if ax.get_legend_handles_labels()[0]:
                ax.legend(fontsize=8, loc="upper right")
    fig.savefig(folder / "fusion_overview.png", dpi=140)
    plt.close(fig)


def plot_constituents(folder, tables):
    for row in tables["summary"]:
        if row["population"] != "native" or not row["selected_ids"]:
            continue
        identity = key(row)
        fig, axes = plt.subplots(2, 2, figsize=(12, 6), layout="constrained")
        for pid in row["selected_ids"]:
            traces = [r for r in tables["traces"] if key(r) == identity and r["persistent_id"] == pid]
            t = [r["decoder_timestamp_seconds"] for r in traces]
            for ax, field in zip(axes[0], ("normalized_value", "signed_value"), strict=True):
                ax.plot(t, [r[field] for r in traces], label=str(pid), lw=.85)
        for ax, title in zip(axes[0], ("All normalized candidates", "Retained traces after polarity correction"), strict=True):
            ax.set(title=title, xlabel="Source time (s)", ylabel="Normalized value")
            ax.grid(alpha=.2)
            ax.legend(fontsize=8)
        evidence = [r for r in tables["regions"] if key(r) == identity]
        x = np.arange(len(evidence))
        axes[1, 0].bar(x-.17, [r["stage7_weight"] for r in evidence], width=.34, label="Frozen Stage 7")
        axes[1, 0].bar(x+.17, [r["final_weight"] or 0 for r in evidence], width=.34, label="Primary final")
        axes[1, 0].plot(x, [r["anchor_correlation"] for r in evidence], ".", color="black", label="Anchor r")
        axes[1, 0].set(xticks=x, xticklabels=[r["persistent_id"] for r in evidence], xlabel="Persistent ID")
        axes[1, 0].legend(fontsize=8)
        for kind in ("primary", "uniform", "unaligned"):
            signal = [r for r in tables["signals"] if key(r) == identity and r[f"{kind}_value"] is not None]
            if signal:
                axes[1, 1].plot([r["decoder_timestamp_seconds"] for r in signal],
                                [r[f"{kind}_value"] for r in signal], lw=.85, label=kind.title())
        axes[1, 1].set(title="Fusion and fixed diagnostic variants", xlabel="Source time (s)")
        if axes[1, 1].get_legend_handles_labels()[0]:
            axes[1, 1].legend(fontsize=8)
        fig.suptitle(f"{row['method'].upper()} native · {row['start_seconds']:g}–{row['end_seconds']:g} s")
        fig.savefig(folder / f"constituents_{row['method']}_window_{row['window_index']}.png", dpi=135)
        plt.close(fig)


def plot_spatial(folder, tables, spatial, clock):
    records = []
    for row in tables["summary"]:
        identity = key(row)
        if row["population"] != "native" or identity not in spatial:
            continue
        frame, chunk, entry = spatial[identity]
        offset = entry["frame_indices"].index(frame)
        with np.load(chunk, allow_pickle=False) as saved:
            labels = saved["maps"][offset]
            clocks = (saved["decoder_timestamps"][offset], saved["nominal_timestamps"][offset])
            if (saved["frame_indices"][offset] != frame or clocks != clock[frame]
                    or labels.dtype != np.int32 or list(labels.shape) != entry["shape"][1:]
                    or hashlib.sha256(labels.tobytes()).hexdigest() != entry["frame_map_sha256"][offset]):
                raise ValueError("Persisted representative label map failed verification")
        boundary = np.zeros(labels.shape, dtype=bool)
        boundary[:, 1:] |= labels[:, :-1] != labels[:, 1:]
        boundary[1:] |= labels[:-1] != labels[1:]
        fig, ax = plt.subplots(figsize=(7, 5), layout="constrained")
        rgb = np.broadcast_to(np.where(boundary, .67, .92)[..., None], (*labels.shape, 3)).copy()
        for i, pid in enumerate(row["selected_ids"]):
            mask = labels == pid
            if not mask.any():
                raise ValueError("Frozen region absent from its verified representative frame")
            color = to_rgb(plt.get_cmap("tab10")(i))
            rgb[mask] = color
            rgb[mask & boundary] = np.array(color) * .62
            status = ("retained" if pid in row["retained_ids"] else "excluded")
            ax.plot([], [], "s", color=color, label=f"{pid} · {status}")
        ax.imshow(rgb)
        ax.set_title(f"{row['method'].upper()} · frame {frame} · Stage 3 persistent labels")
        ax.set_axis_off()
        ax.legend(loc="lower center", bbox_to_anchor=(.5, -.11), ncol=min(4, len(row["selected_ids"])), fontsize=8)
        relative = f"plots/spatial_{row['method']}_frame_{frame:04d}.png"
        fig.savefig(folder.parent / relative, dpi=140)
        plt.close(fig)
        records.append(dict(frame_index=frame, method=row["method"], selected_ids=row["selected_ids"],
                            retained_ids=row["retained_ids"], path=relative))
    return records


def availability_summary(tables):
    result = {}
    for method in METHODS:
        for population in POPULATIONS:
            rows = [r for r in tables["summary"] if key(r, STREAM_KEY) == (method, population)]
            successes = [r for r in rows if r["fusion_status"] == "valid"]
            result[f"{method}/{population}"] = dict(
                planned_windows=len(rows), successful_windows=len(successes),
                planned_common_windows=sum(r["window_index"] in (1, 2) for r in rows),
                successful_common_windows=sum(r["window_index"] in (1, 2) for r in successes),
                algorithmically_unavailable=sum(r["fusion_status"] == "algorithmically_unavailable" for r in rows),
                selection_rejected=sum(r["fusion_status"] == "selection_rejected" for r in rows),
                fusion_rejected=sum(r["fusion_status"] == "rejected" for r in rows),
                valid_timeline_frames=sum(r["valid"] and key(r, STREAM_KEY) == (method, population)
                                          for r in tables["timeline"]),
            )
    return result


def write_report(folder, manifest, tables):
    def fmt(value):
        return "—" if value is None else f"{value:.3f}"

    lines = [
        "# Stage 8 quality-weighted signal fusion", "",
        f"Reconciled {manifest['validation']['summary_rows']} frozen Stage 7 decisions and "
        f"{manifest['validation']['regions_rows']} selected-region rows. The full original CPU Stage 3 "
        "source contains 1,368 frames, 204,781 observations and 12,270 persistent IDs at 29.609362 FPS.", "",
        "## Primary window outcomes", "",
        "| Window (s) | Method | Population | Selected IDs | Retained IDs | Anchor | Valid / expected | Status or reason |",
        "|---|---|---|---|---|---:|---:|---|",
    ]
    for row in tables["summary"]:
        selected = ", ".join(map(str, row["selected_ids"])) or "—"
        retained = ", ".join(map(str, row["retained_ids"])) or "—"
        reason = (row["fusion_reason"] or "valid").replace("|", " + ")
        lines.append(f"| {row['start_seconds']:g}–{row['end_seconds']:g} | {row['method'].upper()} | "
                     f"{row['population']} | {selected} | {retained} | {row['anchor_id'] or '—'} | "
                     f"{row['valid_samples']} / {row['expected_samples']} | {reason} |")
    lines.extend(["", "Primary values are dimensionless. A linear least-squares trend was removed and each "
                  "nondegenerate residual was divided by its population standard deviation. The highest-weight "
                  "valid region anchored zero-lag Pearson correlation. Absolute correlation of at least 0.20 "
                  "passed the gate, with a rounding tolerance of 1e-12. At least two distinct coherent regions "
                  "were required. Retained Stage 7 weights were divided by their retained mass.", "",
                  "| Window (s) | Method | Population | Weight mass | Effective count | RMS | Cancellation ratio | Weighted r before / after |",
                  "|---|---|---|---:|---:|---:|---:|---:|"])
    for row in tables["summary"]:
        if row["selected_count"]:
            lines.append(f"| {row['start_seconds']:g}–{row['end_seconds']:g} | {row['method'].upper()} | "
                         f"{row['population']} | {fmt(row['retained_stage7_weight_mass'])} | "
                         f"{fmt(row['effective_region_count'])} | {fmt(row['fused_rms'])} | "
                         f"{fmt(row['cancellation_ratio'])} | {fmt(row['weighted_prealignment_pairwise_correlation'])} "
                         f"/ {fmt(row['weighted_postalignment_pairwise_correlation'])} |")
    lines.extend(["", "Pairwise correlations after polarity correction were averaged with weight products "
                  "over distinct retained pairs. Cancellation ratio divides fused RMS by the final-weighted "
                  "sum of constituent RMS values. High coherence can arise from shared background motion or "
                  "illumination. The synthetic shared-motion test passed the gate.", "",
                  "## Diagnostics", "",
                  "| Native window | Method | Correlations to anchor by ID | Quality RMS | Uniform RMS | Unaligned RMS | Concentration of primary vs constituent range |",
                  "|---|---|---|---:|---:|---:|---|"])
    for row in tables["summary"]:
        if row["population"] != "native" or not row["selected_count"]:
            continue
        evidence = [r for r in tables["regions"] if key(r) == key(row)]
        correlations = ", ".join(f"{r['persistent_id']} ({fmt(r['anchor_correlation'])})" for r in evidence)
        metrics = [r for r in tables["spectral_metrics"] if key(r) == key(row)]
        own = next((r["peak_concentration"] for r in metrics if r["series"] == "primary"), None)
        individual = [r["peak_concentration"] for r in metrics
                      if r["series"] == "constituent" and r["peak_concentration"] is not None]
        band = f"{min(individual):.3f}–{max(individual):.3f}" if individual else "—"
        place = ""
        if own is not None and individual:
            place = " (above range)" if own > max(individual) else (" (below range)" if own < min(individual)
                                                                   else " (within range)")
        lines.append(f"| {row['start_seconds']:g}–{row['end_seconds']:g} s | {row['method'].upper()} | "
                     f"{correlations} | {fmt(row['fused_rms'])} | {fmt(row['uniform_rms'])} | "
                     f"{fmt(row['unaligned_rms'])} | {fmt(own)} vs {band}{place} |")
    lines.extend(["", "Uniform weighting uses the same signed retained traces. The unaligned diagnostic "
                  "uses all frozen selections with their original weights wherever every region can be "
                  "normalized. No lag or additional primary filter was applied. PSD uses the Stage 6 "
                  "linear-detrend Hann periodogram over the 0.7–3.5 Hz diagnostic band.", "",
                  "## Availability and timeline", "",
                  "| Experiment | Valid / planned | Valid / common planned | Algorithmically unavailable | Selection rejected | Fusion rejected | Valid timeline frames |",
                  "|---|---:|---:|---:|---:|---:|---:|"])
    for exp, counts in manifest["availability"].items():
        lines.append(f"| {exp} | {counts['successful_windows']} / {counts['planned_windows']} | "
                     f"{counts['successful_common_windows']} / {counts['planned_common_windows']} | "
                     f"{counts['algorithmically_unavailable']} | {counts['selection_rejected']} | "
                     f"{counts['fusion_rejected']} | {counts['valid_timeline_frames']} |")
    common = manifest["common_valid_paired_windows"]
    description = ", ".join(f"[{r['start']:g},{r['end']:g}) s ({r['samples']} samples)" for r in common)
    common_sentence = (f"The only common valid paired window was {description}." if len(common) == 1 else
                       (f"The common valid paired windows were {description}." if common else
                        "No common paired window produced valid fusion."))
    lines.extend(["", common_sentence + " "
                  "Both methods abstained in [10,30). In [20,40), the selected-ID intersection was zero "
                  f"and the Stage 7 group centers differed by {manifest['group_center_difference_hz']:.3f} Hz. "
                  "The difference remains an unresolved disagreement.", "",
                  "Timeline values come from accepted authoritative windows. A rejected overlapping window "
                  "contributes zero observations while any accepted window retains its own samples. "
                  "Single-contributor segments restart at a handoff, including consecutive frames from "
                  "touching windows. Frames with multiple accepted contributors are marked ambiguous and "
                  "kept as separate observations in the per-window table. Frames 1185–1367 are unavailable. "
                  "Stage 9 can use each valid window independently.", "",
                  "## Retrospective spatial review", "",
                  "The frozen waveform tables were hashed before the representative label maps were rendered. "
                  "Exact matching source images for frames 296 and 888 were unavailable in the saved frame set. "
                  "The plots show label geometry and retention.", ""])
    if manifest.get("spatial_review"):
        lines.extend(f"- {observation}" for observation in manifest["spatial_review"])
        lines.extend(["", "These are visual impressions from the saved label boundaries. "
                      "Actual tissue identity and pulse origin remain indeterminate.", ""])
    else:
        lines.extend(["Subject, skin, or background identity is indeterminate without visual review.", ""])
    for item in manifest["spatial_diagnostics"]:
        lines.append(f"- [{item['method'].upper()} labels at source frame {item['frame_index']}]({item['path']})")
    lines.extend(["", "## Verification and reproducibility", "",
                  f"Independently reloaded the saved tables and reconciled {manifest['validation']['signals_rows']:,} "
                  f"window sample rows, {manifest['validation']['timeline_rows']:,} full-timeline rows, "
                  "original and final weights, exact timestamps, weighted sums, missing values and segment boundaries. "
                  f"Verified {len(manifest['input_sha256'])} input hashes before and after execution. "
                  "The reference-file access guard was active.", ""])
    if manifest["tests"]:
        tests = manifest["tests"]
        lines.append(f"All **{tests['count']} regression tests** passed in **{tests['seconds']} s**. "
                     f"The separate synthetic smoke passed in **{tests['smoke_seconds']} s**. "
                     "[Test log](test_results.txt)")
    lines.extend(["", "| Phase | Seconds |", "|---|---:|"])
    lines.extend(f"| {phase.replace('_', ' ')} | {duration:.3f} |"
                 for phase, duration in manifest["runtime_seconds"].items())
    lines.extend(["", "```powershell", manifest["command"], "```", "",
                  "Source changes are `stage8.py`, `src/signal_fusion.py`, "
                  "`tests/test_signal_fusion.py` and the README Stage 8 section.", "",
                  "Structural pass covers one video with limited common coverage. Polarity, spectral "
                  "concentration and cancellation are descriptive diagnostics. The optional anchor-only trace "
                  "and additional diagnostic filter were omitted. Spatial plots use verified label maps alone.", "",
                  "[Output and hash manifest](stage8_summary.json) · [Frozen settings](stage8_config.json) · "
                  "[Window samples](fused_window_signals.csv.gz) · [Timeline](fused_timeline.csv) · "
                  "[Overview](plots/fusion_overview.png)", ""])
    (folder / "stage8_verification_report.md").write_text("\n".join(lines), encoding="utf-8")


def run(args):
    started = perf_counter()
    if args.output.exists():
        raise FileExistsError(f"Choose a fresh output directory: {args.output}")
    config = FusionConfig()
    source, counts, spectral, windows, decisions, selected, tracks, clock, spatial, hashes = load_inputs(args, config)
    timing = {"loading_and_exact_handoff_checks": perf_counter() - started}
    args.output.mkdir(parents=True, exist_ok=False)
    policies = {
        "version": "stage8-zero-lag-fusion-v1", "fusion": asdict(config), "source": source,
        "windows": [asdict(window) for window in windows], "spectral_diagnostics": asdict(spectral),
        "normalization": "Float64 least-squares linear detrend, then divide by residual population standard deviation",
        "anchor": "Largest frozen weight among nondegenerate traces, lowest ID breaks ties",
        "correlation": "Zero-lag Pearson; inclusive absolute gate with numerical slack; sign only",
        "weights": "Reject bad frozen weight sums. Divide retained frozen weights by retained mass.",
        "primary": "Weighted signed normalized traces without filtering, shifts, or gap filling",
        "timeline": "Keep exactly one accepted observation per frame when available; leave overlaps unmerged; "
                    "restart segment at every handoff or gap; window tables are authoritative",
        "comparison": "Keep methods and native/paired experiments separate; use windows 1 and 2 for primary comparison",
        "missingness": "Emit all source times and blank unavailable waveform values with status reasons",
    }
    write_json(args.output / "stage8_config.json", policies)
    phase = perf_counter()
    tables = process_windows(source, windows, decisions, selected, tracks, clock, config, spectral)
    timing["fusion_and_spectral_diagnostics"] = perf_counter() - phase
    phase = perf_counter()
    export_tables(args.output, tables)
    freeze = {path.name: sha256_file(path) for path in sorted(args.output.iterdir())}
    timing["table_exports_and_freeze"] = perf_counter() - phase
    phase = perf_counter()
    plots = args.output / "plots"
    plots.mkdir()
    plot_overview(plots, tables, windows)
    plot_constituents(plots, tables)
    spatial_records = plot_spatial(plots, tables, spatial, clock)
    timing["plotting"] = perf_counter() - phase
    phase = perf_counter()
    validation = validate_saved_outputs(args.output, windows, clock, decisions, selected, config)
    if any(sha256_file(path) != digest for path, digest in hashes.items()):
        raise RuntimeError("An input artifact changed during Stage 8")
    if any(sha256_file(args.output / name) != digest for name, digest in freeze.items()):
        raise RuntimeError("A primary output changed after freeze")
    tests = None
    if args.test_results:
        log = args.test_results.read_text(encoding="utf-8-sig")
        verified_tests = re.findall(r"Ran (\d+) tests? in ([\d.]+)s\s+OK", log)
        if len(verified_tests) != 2 or verified_tests[1][0] != "1":
            raise ValueError("Provide the successful regression and one-test synthetic smoke logs")
        tests = {"count": int(verified_tests[0][0]), "seconds": float(verified_tests[0][1]),
                 "smoke_seconds": float(verified_tests[1][1])}
        (args.output / "test_results.txt").write_text(log, encoding="utf-8")
    timing["validation"] = perf_counter() - phase
    timing["overall_before_reports"] = perf_counter() - started
    valid = {key(row) for row in tables["summary"] if row["fusion_status"] == "valid"}
    common = [dict(index=w.index, start=w.start, end=w.end, samples=w.count)
              for w in windows if w.index in (1, 2) and all((w.index, m, "paired") in valid for m in METHODS)]
    manifest = {
        "stage": 8, "command": "..\\.venv-cuda\\Scripts\\python.exe " + " ".join(sys.argv),
        "source": source, "input_counts": counts, "fps": spectral.fps,
        "input_sha256": {p.as_posix(): h for p, h in hashes.items()}, "primary_freeze_sha256": freeze,
        "validation": validation, "windows": tables["summary"], "availability": availability_summary(tables),
        "common_valid_paired_windows": common, "group_center_difference_hz": decisions[2, "pos", "paired"][
            "cross_method_center_difference_hz"],
        "spatial_diagnostics": spatial_records, "tests": tests, "runtime_seconds": timing,
        "reference_access": "Guarded; zero successful reference file reads",
    }
    write_report(args.output, manifest, tables)
    manifest["output_sha256"] = {path.relative_to(args.output).as_posix(): sha256_file(path)
                                 for path in sorted(args.output.rglob("*")) if path.is_file()}
    write_json(args.output / "stage8_summary.json", manifest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage7", type=Path, default=Path("outputs/stage7"), help="Frozen primary Stage 7 directory")
    parser.add_argument("--output", type=Path, default=Path("outputs/stage8"), help="Fresh Stage 8 output directory")
    parser.add_argument("--test-results", type=Path, help="Passing regression and synthetic smoke log")
    args = parser.parse_args()
    sys.addaudithook(prevent_reference_access)
    run(args)
    print(f"Stage 8 complete: {args.output.resolve()}")


if __name__ == "__main__":
    main()
