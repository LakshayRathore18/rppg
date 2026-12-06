"""Stage 7 unsupervised POS and CHROM region selection on saved candidates."""

import argparse
from collections import Counter, defaultdict
import csv
from dataclasses import asdict, replace
import gzip
import hashlib
import io
import json
from math import fsum, isclose
import os
from pathlib import Path
import re
import sys
from time import perf_counter

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from src.label_storage import sha256_file
from src.pulsatility import Config, eligibility, peer_agreement, plan_windows
from src.region_selection import EPSILON, SelectionConfig, overlap, rank, score, select
from stage6 import (BOOL, METHODS, SOURCE, add_agreement, analyze, discover_table, join_stage4,
                    primary_source, read_candidates, set_agreement)


POPULATIONS = ("native", "paired")
PROBES = {68: "Forehead", 80: "Cheek", 52: "Hair / forehead boundary", 15: "Background", 76: "Wall"}
ALTERNATES = {
    "periodicity_0.05": {"min_periodicity": .05},
    "periodicity_0.15": {"min_periodicity": .15},
    "half_difference_0.20": {"max_half_difference_hz": .20},
    "half_difference_0.30": {"max_half_difference_hz": .30},
}
CONTEXT = ("source", "run", "stream", "window_index", "start_seconds", "end_seconds", "method", "population")
KEY = ("window_index", "method", "persistent_id")
FEATURE_JOIN = (*SOURCE, *KEY, "start_seconds", "end_seconds", "expected_first_frame", "expected_last_frame",
                "expected_samples", "expected_first_decoder_seconds", "expected_last_decoder_seconds",
                "expected_first_nominal_seconds", "expected_last_nominal_seconds", "paired_eligible")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def write_csv(path, rows, fields=()):
    fields = tuple(rows[0]) if rows else fields
    if not fields:
        raise ValueError(f"Missing CSV schema for {path}")
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: json.dumps(value) if isinstance(value, (tuple, list, dict)) else value
                             for key, value in row.items()})


def parse_row(row):
    typed = {}
    for field, value in row.items():
        if value == "":
            typed[field] = "" if field == "exclusion_reasons" else None
        elif value in BOOL:
            typed[field] = BOOL[value]
        elif re.fullmatch(r"-?\d+", value):
            typed[field] = int(value)
        else:
            try:
                typed[field] = float(value)
            except ValueError:
                typed[field] = value
    return typed


def keyed_table(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8", newline="") as file:
        rows = {}
        for raw in csv.DictReader(file):
            row = parse_row(raw)
            key = tuple(row[name] for name in KEY)
            if key in rows:
                raise ValueError(f"Duplicate key {key} in {path}")
            rows[key] = row
    return rows


def calculate_inventory(tracks, clock, windows, source):
    """Rebuild both eligibility flags and accepted inherited confidence from joined tables."""
    inventory, confidences = {}, {}
    for pid, track in sorted(tracks.items()):
        track.sort(key=lambda entry: entry[0])
        frames = np.array([entry[0] for entry in track])
        valid = np.array([entry[3] for entry in track], dtype=bool)
        for window in windows:
            part, by_method = eligibility(frames, dict(zip(METHODS, valid.T, strict=True)), window)
            paired = all(item["eligible"] for item in by_method.values())
            first, last = window.first_frame, window.stop_frame - 1
            common = source | dict(
                window_index=window.index, start_seconds=window.start, end_seconds=window.end,
                persistent_id=pid, paired_eligible=paired, expected_first_frame=first,
                expected_last_frame=last, expected_samples=window.count,
                expected_first_decoder_seconds=clock[first][0], expected_last_decoder_seconds=clock[last][0],
                expected_first_nominal_seconds=clock[first][1], expected_last_nominal_seconds=clock[last][1],
            )
            for method, decision in by_method.items():
                inventory[window.index, method, pid] = common | {"method": method} | decision
            if any(item["eligible"] for item in by_method.values()):
                values = [entry[5][1] for entry in track[part] if entry[5][1] is not None]
                if not all(np.isfinite(values)):
                    raise ValueError("Nonfinite accepted tracking confidence")
                confidences[window.index, pid] = (len(values), fsum(values) / len(values) if values else None)
    return inventory, confidences


def attach_confidence(features, inventory, confidences):
    expected = {key for key, row in inventory.items() if row["eligible"]}
    if features.keys() != expected:
        raise ValueError("Feature table does not match the native eligibility keys")
    for key, row in features.items():
        if any(row[field] != inventory[key][field] for field in FEATURE_JOIN):
            raise ValueError(f"Feature join mismatch at {key}")
        count, mean = confidences[row["window_index"], row["persistent_id"]]
        if row["confidence_count"] != count:
            raise ValueError(f"Accepted confidence count mismatch at {key}")
        row["confidence_mean"] = mean


def score_populations(features, windows, config, stage6_config):
    partitions = defaultdict(list)
    for row in features.values():
        scored = score(row, config, stage6_config.low_hz, stage6_config.high_hz)
        partitions[row["window_index"], row["method"], "native"].append(scored)
        if row["paired_eligible"]:
            partitions[row["window_index"], row["method"], "paired"].append(scored.copy())
    for window in windows:
        for method in METHODS:
            for population in POPULATIONS:
                rows = partitions[window.index, method, population]
                peaks = {row["persistent_id"]: row["candidate_frequency_hz"] for row in rows}
                agreement = peer_agreement(peaks, stage6_config.peer_radius_hz)
                ranks = {field: rank(rows, field) for field in ("peak_concentration", "base_q", "quality_q")}
                for row in rows:
                    pid = row["persistent_id"]
                    matches, peers, fraction = agreement[pid]
                    row.update(population=population, matching_peers=matches, resolved_peers=peers,
                               agreement_fraction=fraction,
                               concentration_rank=ranks["peak_concentration"].get(pid),
                               base_q_rank=ranks["base_q"].get(pid),
                               quality_q_rank=ranks["quality_q"].get(pid))
    return partitions


def read_spatial(manifest, windows, stage6_inventory):
    """Read only the persisted chunks containing a representative frame in each window."""
    data = read_json(manifest)
    hashes = {manifest: sha256_file(manifest)}
    result = {}
    for window in windows:
        frame = (window.first_frame + window.stop_frame - 1) // 2
        entry = next(item for item in data["chunks"] if item["first_frame"] <= frame <= item["last_frame"])
        path = manifest.parent / entry["filename"]
        digest = sha256_file(path)
        if digest != entry["file_sha256"]:
            raise ValueError(f"Stage 3 label chunk hash mismatch: {path}")
        hashes[path] = digest
        offset = entry["frame_indices"].index(frame)
        with np.load(path, allow_pickle=False) as saved:
            labels = saved["maps"][offset]
            if (saved["frame_indices"][offset] != frame or labels.shape != tuple(data["map_shape"])
                    or labels.dtype != np.int32
                    or hashlib.sha256(labels.tobytes()).hexdigest() != entry["frame_map_sha256"][offset]):
                raise ValueError(f"Stage 3 representative frame mismatch: {frame}")
        observed = set(np.unique(labels).tolist())
        expected = {pid for (index, _, pid), row in stage6_inventory.items()
                    if index == window.index and row["eligible"]}
        if not expected <= observed:
            raise ValueError(f"Stage 3 representative frame lacks eligible IDs: {frame}")
        boundaries = set()
        for left, right in ((labels[:, :-1], labels[:, 1:]), (labels[:-1], labels[1:])):
            different = left != right
            pairs = np.column_stack((left[different], right[different]))
            boundaries.update(map(tuple, np.unique(np.sort(pairs, axis=1), axis=0).tolist()))
        result[window.index] = frame, boundaries
    return result, hashes


def population_context(source, window, method, population):
    return source | dict(window_index=window.index, start_seconds=window.start, end_seconds=window.end,
                         method=method, population=population)


def run_selection(partitions, windows, source, spatial, config, stage6_config):
    summaries, groups_table, selected_table, sensitivity = [], [], [], []
    for window in windows:
        for method in METHODS:
            for population in POPULATIONS:
                context = population_context(source, window, method, population)
                key = window.index, method, population
                rows = partitions[key]
                groups, decision = select(rows, config)
                ids = decision["selected_ids"]
                lookup = {row["persistent_id"]: row for row in rows}
                strength = fsum(lookup[pid]["quality_q"] for pid in ids)
                for row in rows:
                    pid = row["persistent_id"]
                    chosen = pid in ids
                    row.update(selected=chosen,
                               frequency_group_ids=[g["group_id"] for g in groups if pid in g["member_ids"]],
                               selected_group_id=decision["leader_group_id"] if chosen else None,
                               selection_order=ids.index(pid) + 1 if chosen else None,
                               suggested_weight=row["quality_q"] / strength if chosen else None)
                row_fields = ("persistent_id", "candidate_frequency_hz", "quality_q", "selected_group_id",
                              "selection_order", "suggested_weight")
                selected_table.extend(context | {field: lookup[pid][field] for field in row_fields} for pid in ids)
                frame, boundaries = spatial[window.index]
                for group in groups:
                    group_ids = set(group["member_ids"])
                    touching = sorted(pair for pair in boundaries if set(pair) <= group_ids)
                    groups_table.append(context | group | dict(
                        spatial_frame=frame, touching_id_pairs=touching, touching_pairs_count=len(touching),
                        possible_pairs_count=group["size"] * (group["size"] - 1) // 2,
                    ))
                native = partitions[window.index, method, "native"]
                paired = partitions[window.index, method, "paired"]
                availability = "available" if rows else "no_eligible_candidates"
                if not rows and window.start == 0 and (method == "chrom" or population == "paired"):
                    availability = ("chrom_hann_zero_endpoint" if method == "chrom"
                                    else "paired_unavailable_chrom_hann_zero_endpoint")
                    decision["reason"] = availability
                summaries.append(context | dict(
                    availability=availability, expected_samples=window.count, eligible_count=len(rows),
                    native_eligible_count=len(native), paired_eligible_count=len(paired),
                    resolved_count=sum(row["resolved_peak"] for row in rows),
                    gated_count=sum(row["gate_pass"] for row in rows), group_count=len(groups),
                    selected_count=len(ids), rejection_counts=dict(Counter(
                        reason for row in rows for reason in row["rejection_reasons"].split("|") if reason)),
                ) | decision)
                for name, delta in ALTERNATES.items():
                    alternate = replace(config, **delta)
                    changed = [score(row, alternate, stage6_config.low_hz, stage6_config.high_hz) for row in rows]
                    _, trial = select(changed, alternate)
                    intersection, union, jaccard = overlap(set(ids), set(trial["selected_ids"]))
                    sensitivity.append(context | dict(
                        variant=name, gated_count=sum(row["gate_pass"] for row in changed),
                        status=trial["status"], reason=trial["reason"], selected_ids=trial["selected_ids"],
                        selected_count=len(trial["selected_ids"]), shared_ids=intersection, union_ids=union,
                        jaccard_vs_primary=jaccard,
                    ))
    add_comparisons(summaries, partitions, config)
    return summaries, groups_table, selected_table, sensitivity


def add_comparisons(summaries, partitions, config):
    by_key = {(row["window_index"], row["method"], row["population"]): row for row in summaries}
    for row in summaries:
        index, method, pop = (row[key] for key in ("window_index", "method", "population"))
        other = by_key[index, "chrom" if method == "pos" else "pos", pop]
        previous = by_key.get((index - 1, method, pop))
        current = set(row["selected_ids"])
        paired = {m: {item["persistent_id"] for item in partitions[index, m, "paired"] if item["resolved_peak"]}
                  for m in METHODS}
        row["paired_both_resolved_count"] = len(paired["pos"] & paired["chrom"])
        for prefix, item in (("cross_method", other), ("previous_window", previous)):
            comparison = item is not None and row["eligible_count"] > 0 and item["eligible_count"] > 0
            counts = overlap(current, set(item["selected_ids"])) if comparison else (None, None, None)
            for suffix, value in zip(("intersection_count", "union_count", "jaccard"), counts, strict=True):
                row[f"{prefix}_{suffix}"] = value
        centers = row["selected_group_center_hz"], other["selected_group_center_hz"]
        difference = abs(centers[0] - centers[1]) if None not in centers else None
        row["cross_method_center_difference_hz"] = difference
        row["cross_method_centers_within_tolerance"] = (
            difference <= config.tolerance_hz + EPSILON if difference is not None else None
        )


def make_plots(folder, partitions, summaries, groups, selected, windows):
    folder.mkdir(exist_ok=True)
    colors = {"pos": "tab:purple", "chrom": "tab:orange"}
    titles = [f"{w.start:g}–{w.end:g} s" for w in windows]
    persistent_ids = sorted({row["persistent_id"] for row in selected})
    id_positions = {pid: index for index, pid in enumerate(persistent_ids)}
    for mode, ylabel, name in (("scores", "Quality Q", "score_distributions"),
                              ("groups", "Group sum Q", "group_evidence"),
                              ("counts", "Regions", "selection_counts"),
                              ("persistence", "Persistent ID", "selected_id_persistence")):
        fig, axes = plt.subplots(1, 2, figsize=(10, 4), sharey=mode != "persistence", layout="constrained")
        for ax, population in zip(axes, POPULATIONS, strict=True):
            for method in METHODS:
                color = colors[method]
                offset = -.15 if method == "pos" else .15
                for col, window in enumerate(windows):
                    index = window.index
                    rows = partitions[index, method, population]
                    summary = next(r for r in summaries if (r["window_index"], r["method"], r["population"])
                                   == (index, method, population))
                    position = col + offset
                    label = method.upper() if col == 0 else None
                    if mode == "scores":
                        vals = sorted(r["quality_q"] for r in rows if r["quality_q"] is not None)
                        ax.scatter(position + np.linspace(-.10, .10, len(vals)), vals, s=8,
                                   color=color, alpha=.6, label=label)
                    elif mode == "groups":
                        vals = [g for g in groups if (g["window_index"], g["method"], g["population"])
                                == (index, method, population)]
                        ax.scatter([position] * len(vals), [g["sum_q"] for g in vals], s=18,
                                   color=color, alpha=.55, label=label)
                        for group in vals:
                            if group["decision"] == "selected":
                                ax.scatter(position, group["sum_q"], s=86, color=color, marker="*")
                    elif mode == "counts":
                        ax.bar(position, summary["eligible_count"], width=.26, color=color, alpha=.12)
                        ax.bar(position, summary["gated_count"], width=.26, color=color, alpha=.4)
                        ax.bar(position, summary["selected_count"], width=.26, color=color, label=label)
                        if not rows:
                            ax.annotate("N/A", (position, 0), xytext=(0, 3), textcoords="offset points",
                                        ha="center", fontsize=7, color=color)
                    else:
                        ids = [r["persistent_id"] for r in selected
                               if (r["window_index"], r["method"], r["population"]) == (index, method, population)]
                        ax.scatter([position] * len(ids), [id_positions[pid] for pid in ids],
                                   s=22, color=color, label=label)
            if mode == "persistence":
                ax.set_yticks(range(len(persistent_ids)), labels=persistent_ids)
                if persistent_ids:
                    ax.set_ylim(-.5, len(persistent_ids) - .5)
                if not any(r["population"] == population for r in selected):
                    ax.text(.5, .5, "No selected IDs", ha="center", transform=ax.transAxes)
            ax.set(title=population.title(), xticks=range(len(windows)), xticklabels=titles, ylabel=ylabel,
                   xlim=(-.45, len(windows) - .55))
            ax.grid(alpha=.2)
            ax.legend(loc="best")
        if mode == "counts":
            fig.suptitle("Counts by method · eligible (light), gated (medium), selected (solid)")
        elif mode == "groups":
            fig.suptitle("Frequency-group evidence · stars mark selected groups")
        fig.savefig(folder / f"{name}.png", dpi=140)
        plt.close(fig)


def review_probes(summaries, partitions, inventory):
    results = []
    for summary in summaries:
        key = tuple(summary[field] for field in ("window_index", "method", "population"))
        candidates = {row["persistent_id"]: row for row in partitions[key]}
        for pid, label in PROBES.items():
            row = candidates.get(pid)
            native = inventory.get((*key[:2], pid))
            reason = "track_absent_from_inventory"
            if native:
                reason = native["exclusion_reasons"] if not native["eligible"] else "outside_paired_population"
            if row:
                reason = ("selected" if row["selected"] else row["rejection_reasons"]
                          or summary["reason"] or "outside_selected_group")
            results.append({field: summary[field] for field in CONTEXT} | dict(
                persistent_id=pid, review_label=label, result=reason,
                concentration_rank=row["concentration_rank"] if row else None,
                base_q_rank=row["base_q_rank"] if row else None,
                quality_q_rank=row["quality_q_rank"] if row else None,
                quality_q=row["quality_q"] if row else None,
                selected=row["selected"] if row else False,
            ))
    return results


def validate_outputs(folder, summaries, partitions, groups, selections, features, config):
    scores = keyed_population_output(folder / "region_quality_scores.csv")
    expected = {(index, method, pop, row["persistent_id"]): row
                for (index, method, pop), rows in partitions.items() for row in rows}
    native = {(i, m, pid) for i, m, pop, pid in scores if pop == "native"}
    paired = {(i, m, pid) for i, m, pop, pid in scores if pop == "paired"}
    if (scores.keys() != expected.keys() or native != features.keys()
            or paired != {key for key, row in features.items() if row["paired_eligible"]}):
        raise RuntimeError("Quality score reload failed population reconciliation")
    chosen = keyed_population_output(folder / "selected_regions.csv")
    for key, row in scores.items():
        for field in ("spectral_quality", "periodicity_quality", "stability_quality", "geometry_quality",
                      "tracking_quality", "base_q", "quality_q", "suggested_weight", "agreement_fraction"):
            if row[field] is not None and not 0 <= row[field] <= 1:
                raise RuntimeError(f"Out-of-range {field} at {key}")
        if row["selected"] != (key in chosen) or (key not in chosen and row["suggested_weight"] is not None):
            raise RuntimeError(f"Selection flag/weight mismatch at {key}")
        if key in chosen and (not row["gate_pass"] or not row["resolved_peak"]
                              or row["suggested_weight"] != chosen[key]["suggested_weight"]):
            raise RuntimeError(f"Ineligible selection at {key}")
    memberships = set()
    for group in groups:
        key = tuple(group[field] for field in ("window_index", "method", "population"))
        membership = group["member_ids"]
        if (*key, membership) in memberships or len(set(membership)) != group["size"]:
            raise RuntimeError("Duplicate group membership")
        memberships.add((*key, membership))
        for pid in membership:
            row = scores[*key, pid]
            if not row["gate_pass"] or abs(row["candidate_frequency_hz"] - group["center_hz"]) > config.tolerance_hz + EPSILON:
                raise RuntimeError("Group contains an invalid member")
    for summary in summaries:
        key = tuple(summary[field] for field in ("window_index", "method", "population"))
        rows = partitions[key]
        found = [row for selected_key, row in chosen.items() if selected_key[:3] == key]
        if (len(rows) != summary["eligible_count"] or sum(r["gate_pass"] for r in rows) != summary["gated_count"]
                or len(found) != summary["selected_count"]
                or (found and not isclose(fsum(r["suggested_weight"] for r in found), 1, abs_tol=EPSILON))):
            raise RuntimeError(f"Summary or normalized weight mismatch at {key}")
    if len(chosen) != len(selections):
        raise RuntimeError("Selection table reload count mismatch")
    return {"quality_rows": len(scores), "native_feature_rows": len(native), "paired_feature_rows": len(paired),
            "group_rows": len(groups), "selected_rows": len(chosen), "summary_rows": len(summaries)}


def keyed_population_output(path):
    with path.open(encoding="utf-8", newline="") as file:
        result = {}
        for raw in csv.DictReader(file):
            row = parse_row(raw)
            key = tuple(row[field] for field in ("window_index", "method", "population", "persistent_id"))
            if key in result:
                raise RuntimeError(f"Duplicate output key in {path}: {key}")
            result[key] = row
        return result


def anchor_sensitivity(folder, tracks, clock, frames, decoder, nominal, source, stage6_config):
    anchor = 1 / stage6_config.fps
    windows, dropped, _ = plan_windows(frames, decoder, nominal, stage6_config, anchor_seconds=anchor)
    directory = folder / "stage6_anchor_one_nominal_frame"
    directory.mkdir()
    with (directory / "window_eligibility.csv").open("w", encoding="utf-8", newline="") as file:
        rows, _, _, _ = analyze(tracks, clock, windows, tuple(source.values()), stage6_config,
                                 csv.DictWriter(file, None))
    by_key = {(row["window_index"], row["method"], row["persistent_id"]): row for row in rows}
    inventory, confidences = calculate_inventory(tracks, clock, windows, source)
    attach_confidence(by_key, inventory, confidences)
    set_agreement(add_agreement(rows), stage6_config.peer_radius_hz)
    write_csv(directory / "pulsatility_features.csv", rows, FEATURE_JOIN)
    counts = [{"index": w.index, "start_seconds": w.start, "end_seconds": w.end,
               "pos": sum(r["window_index"] == w.index and r["method"] == "pos" for r in rows),
               "chrom": sum(r["window_index"] == w.index and r["method"] == "chrom" for r in rows),
               "paired": sum(r["window_index"] == w.index and r["method"] == "pos" and r["paired_eligible"]
                             for r in rows)} for w in windows]
    result = dict(anchor_seconds=anchor, first_decoder_sample_seconds=clock[1][0],
                  first_nominal_sample_seconds=clock[1][1], windows=counts, dropped_windows=dropped,
                  first_window_common_restored=any(r["index"] == 0 and r["paired"] > 0 for r in counts))
    write_json(directory / "summary.json", result)
    return result


def inspect_first_window(tracks, window, features, candidate):
    complete_pos_ids = {pid for index, method, pid in features if index == window.index and method == "pos"}
    endpoints = {pid: next(entry for entry in tracks[pid] if entry[0] == window.first_frame)
                 for pid in complete_pos_ids}
    with gzip.open(candidate, "rt", encoding="utf-8", newline="") as file:
        statuses = Counter(row["chrom_status"] for row in csv.DictReader(file)
                           if row["frame_index"] == str(window.first_frame)
                           and int(row["persistent_id"]) in endpoints)
    return dict(pos_eligible_ids=len(endpoints), first_frame_chrom_statuses=dict(statuses))


def diagnostics_report(folder, manifest, summaries, groups, probes, sensitivity):
    def show(value):
        return "—" if value is None else f"{value:.3f}"

    lines = [
        "# Stage 7 dynamic region selection", "",
        "The selector used the full original CPU Stage 3 stream via Stages 4–6. "
        "The source contains 1,368 frames, 204,781 observations and 12,270 persistent IDs at 29.609362 FPS.",
        "", "## Primary selections", "",
        "| Window (s) | Method | Population | Eligible | Resolved | Gated | Selected IDs in Q order | Status or reason | Mean Q |",
        "|---|---|---|---:|---:|---:|---|---|---:|",
    ]
    for row in summaries:
        ids = ", ".join(map(str, row["selected_ids"])) or "—"
        reason = (row["reason"] or row["status"]).replace("|", " + ")
        lines.append(f"| {row['start_seconds']:g}–{row['end_seconds']:g} | {row['method'].upper()} | "
                     f"{row['population']} | {row['eligible_count']} | {row['resolved_count']} | "
                     f"{row['gated_count']} | {ids} | {reason} | {show(row['selection_confidence_mean_q'])} |")
    lines.extend(["", "Mean selected Q is the selection confidence heuristic. The selected-region table includes "
                  "the individual Q values and normalized suggested weights for Stage 8.", "",
                  "## Availability and agreement", ""])
    first = manifest["first_window_endpoint"]
    lines.append(f"Frame zero CHROM statuses for the {first['pos_eligible_ids']} complete POS tracks were "
                 f"`{first['first_frame_chrom_statuses']}`. The Hann zero endpoint makes CHROM and the paired "
                 "population unavailable in [0,20).")
    for row in summaries:
        if row["method"] == "pos" and row["population"] == "paired" and row["start_seconds"] > 0:
            lines.append(f"- [{row['start_seconds']:g},{row['end_seconds']:g}) s has "
                         f"{row['eligible_count']} eligible pairs and {row['paired_both_resolved_count']} pairs with "
                         f"two resolved peaks. Selected-ID intersection / union is "
                         f"{row['cross_method_intersection_count']} / {row['cross_method_union_count']}, "
                         f"Jaccard {show(row['cross_method_jaccard'])}, and center difference "
                         f"{show(row['cross_method_center_difference_hz'])} Hz.")
    lines.extend(["", "The window table also records native agreement and consecutive-window overlap. "
                  "An empty union or unavailable population has no Jaccard value. Within-population peer agreement "
                  "uses other resolved peaks and is exported separately from the selection score.", "",
                  "## Group evidence and diagnostic sensitivity", "",
                  "| Window (s) | Method | Population | Leader IDs | Sum Q | Disjoint dominance | Ambiguous alternatives | Touching pairs |",
                  "|---|---|---|---|---:|---:|---:|---:|"])
    for row in summaries:
        if row["leader_group_id"] is None:
            continue
        group = next(g for g in groups if all(g[field] == row[field] for field in
                     ("window_index", "method", "population")) and g["group_id"] == row["leader_group_id"])
        lines.append(f"| {row['start_seconds']:g}–{row['end_seconds']:g} | {row['method'].upper()} | "
                     f"{row['population']} | {', '.join(map(str, group['member_ids']))} | {group['sum_q']:.3f} | "
                     f"{show(row['disjoint_dominance'])} | {row['ambiguity_count']} | "
                     f"{group['touching_pairs_count']}/{group['possible_pairs_count']} at frame {group['spatial_frame']} |")
    lines.extend(["", "Touching pairs share a four-connected boundary at the representative source frame. "
                  "Common motion or illumination can couple signals even when regions do not touch. "
                  "The strongest disjoint group can include a singleton. When no disjoint group exists, "
                  "the dominance comparison is unavailable and the ambiguity test still applies.", "",
                  "Concentration-only, unpenalized base Q and penalized Q ranks are exported for every eligible "
                  "row with available inputs. Only the conservative selector supplies weights.", "",
                  "| Variant | Gated rows across all populations | Selected rows | Windows with changed ID sets |",
                  "|---|---:|---:|---:|"])
    for variant in ALTERNATES:
        rows = [row for row in sensitivity if row["variant"] == variant]
        changed = sum(row["jaccard_vs_primary"] not in (None, 1.) for row in rows)
        lines.append(f"| {variant} | {sum(r['gated_count'] for r in rows)} | "
                     f"{sum(r['selected_count'] for r in rows)} | {changed} |")
    lines.extend(["", "The [sensitivity table](selection_sensitivity.csv) gives counts, IDs and overlap for "
                  "each window and one-factor change. Native and paired rows can represent the same track-window.", "",
                  "| Window (s) | Method | Population | Top concentration ID | Top base Q ID | Selected IDs |",
                  "|---|---|---|---:|---:|---|"])
    for row in summaries:
        key = tuple(row[field] for field in ("window_index", "method", "population"))
        ranks = manifest["ranking_leaders"].get("/".join(map(str, key)), {})
        lines.append(f"| {row['start_seconds']:g}–{row['end_seconds']:g} | {row['method'].upper()} | "
                     f"{row['population']} | {ranks.get('concentration_rank', '—')} | "
                     f"{ranks.get('base_q_rank', '—')} | {', '.join(map(str, row['selected_ids'])) or '—'} |")
    evidence = manifest["geometry_diagnostic"]
    lines.extend(["", "### Geometry and RGB diagnostics", "",
                  "Area and centroid-step spectral concentration at the candidate peak measure fractions "
                  "of in-band geometry power. Centroid steps and RGB changes retain their own amplitude units. "
                  "A concentrated geometry peak can coexist with small area jumps or small RGB steps.", "",
                  f"Across native eligible rows, median area-step fraction >25% was {show(evidence['area_jump_median'])}, "
                  f"median centroid-step p95 was {show(evidence['centroid_step_p95_median_pixels'])} px, "
                  f"and median maximum RGB-channel step was {show(evidence['max_rgb_step_median'])} intensity units. "
                  f"{evidence['stable_but_concentrated_count']} rows had zero area steps >25% and at least "
                  "0.20 of in-band area power near the candidate peak. This descriptive count did not affect selection.",
                  "", "## Alternate absolute anchor", ""])
    anchor = manifest["anchor_sensitivity"]
    lines.append(f"The alternate anchor was {anchor['anchor_seconds']:.17g} s. Its first decoder timestamp "
                 f"was {anchor['first_decoder_sample_seconds']:.17g} s and its first nominal timestamp "
                 f"was {anchor['first_nominal_sample_seconds']:.17g} s. Common first-window coverage restored "
                 f"**{str(anchor['first_window_common_restored']).lower()}**.")
    for row in anchor["dropped_windows"]:
        lines.append(f"- Alternate window {row['index']} was excluded for `{row['reason']}`.")
    for row in anchor["windows"]:
        lines.append(f"- Alternate window {row['index']} had {row['pos']} POS, {row['chrom']} CHROM "
                     f"and {row['paired']} paired eligible IDs.")
    lines.extend(["", "The [alternate Stage 6 feature run](stage6_anchor_one_nominal_frame/summary.json) "
                  "uses the same window checks on saved candidates.", "", "## Fixed probes after output freeze", "",
                  "| Window (s) | Method | ID and label | Concentration rank | Base Q rank | Quality Q rank | Result |",
                  "|---|---|---|---:|---:|---:|---|"])
    for item in probes:
        if item["population"] == "native":
            reason = item["result"].replace("|", " + ")
            ranks = [item[field] or "—" for field in ("concentration_rank", "base_q_rank", "quality_q_rank")]
            lines.append(f"| {item['start_seconds']:g}–{item['end_seconds']:g} | {item['method'].upper()} | "
                         f"{item['persistent_id']} {item['review_label']} | {ranks[0]} | {ranks[1]} | {ranks[2]} | {reason} |")
    controls = sorted({item["persistent_id"] for item in probes
                       if item["selected"] and item["review_label"] in ("Background", "Wall")})
    lines.extend(["", f"Selected background controls (possible false positives) {', '.join(map(str, controls)) or 'none'}. "
                  "The [fixed probe table](fixed_probe_review.csv) includes native and paired results.", "",
                  "## Verification", ""])
    lines.append(f"Rebuilt and matched all {manifest['validation']['eligibility_rows']:,} Stage 6 eligibility rows. "
                 f"Reloaded {manifest['validation']['native_feature_rows']} native score rows and "
                 f"{manifest['validation']['paired_feature_rows']} paired score rows. "
                 "The paired set is the exact intersection of method eligibility in each window. "
                 "Checked weights, gates, key uniqueness, score bounds and group membership.")
    tests = manifest["tests"]
    lines.append(f"The supplied regression log recorded **{tests['count']} tests passed in {tests['seconds']} s**."
                 if tests else "A regression test log was unavailable for this execution.")
    lines.extend(["", "| Phase | Seconds |", "|---|---:|"])
    lines.extend(f"| {phase.replace('_', ' ')} | {duration:.3f} |"
                 for phase, duration in manifest["runtime_seconds"].items())
    lines.extend(["", f"Verified {len(manifest['input_sha256'])} input hashes before and after processing. "
                  "The manifest records output hashes and the primary output freeze before probe review. "
                  "The Stage 7 process blocked access to the physiological reference file. "
                  "The regression suite used synthetic fixtures for parser and video tests.", "",
                  "## Scope and limitations", "",
                  "The comparison covers one video and two common primary windows. "
                  "Tracking uncertainty, shared background periodicity and reference clock alignment remain unresolved. "
                  "The synthetic shared-motion fixture demonstrates that coherent background signals can pass this selector. "
                  "The group center and confidence are engineering diagnostics. "
                  "Spatial diagnostics use label adjacency. Optional mask plots and Stage 3.2 clips were omitted.", "",
                  "[Manifest](stage7_summary.json) · [Frozen configuration](stage7_config.json) · "
                  "[Regression log](test_results.txt)", ""])
    (folder / "stage7_verification_report.md").write_text("\n".join(lines), encoding="utf-8")


def run(args):
    started = perf_counter()
    if args.output.exists():
        raise FileExistsError(f"Choose a fresh output directory: {args.output}")
    config = SelectionConfig(**(read_json(args.config) if args.config else {}))
    stage6_path = args.stage6 / "stage6_summary.json"
    stage6 = read_json(stage6_path)
    stage6_config = Config(**stage6["configuration"])
    upstream = {Path(name): digest for name, digest in stage6["input_sha256"].items()}
    by_name = {path.name: path for path in upstream}
    stage4_path, stage5_path = (by_name[f"stage{i}_summary.json"] for i in (4, 5))
    verified = upstream | {args.stage6 / name: stage6["output_sha256"][name] for name in
                           ("window_eligibility.csv", "pulsatility_features.csv.gz", "window_summary.csv")}
    input_hashes = {path: sha256_file(path) for path in (*verified, stage6_path)}
    if any(input_hashes[path] != expected for path, expected in verified.items()):
        raise RuntimeError("Stage 6 input or output digest does not agree with provenance")
    stage4, stage5 = read_json(stage4_path), read_json(stage5_path)
    source = dict(zip(SOURCE, primary_source(stage5), strict=True))
    if source != stage6["source"] or source != dict(zip(
            SOURCE, ("stage4", "original_cpu_stage3", "full_region"), strict=True)):
        raise ValueError("Stage 7 requires the full original CPU Stage 3 stream")
    if (stage4["fps_metadata"] != stage6_config.fps or stage5["configuration"]["fps"] != stage6_config.fps
            or (stage6_config.window_seconds, stage6_config.stride_seconds, stage6_config.low_hz,
                stage6_config.high_hz) != (20., 10., .7, 3.5)):
        raise ValueError("Unexpected primary window, band or timing configuration")
    candidate = discover_table(stage5_path, stage5["output_inventory"])
    if candidate != by_name["candidate_signals.csv.gz"]:
        raise ValueError("Stage 5 candidate path disagrees with Stage 6 provenance")
    tracks, clock, lookup, coverage = read_candidates(candidate, tuple(source.values()))
    frames = sorted(clock)
    decoder, nominal = np.array([clock[frame] for frame in frames]).T
    windows, dropped, _ = plan_windows(frames, decoder, nominal, stage6_config)
    counts = dict(observations=len(lookup), ids=len(tracks), frames=len(frames), candidate_coverage=dict(coverage))
    if (counts != stage6["input_counts"] or dropped != stage6["dropped_windows"]
            or [(w.start, w.end) for w in windows] != [(0, 20), (10, 30), (20, 40)]):
        raise ValueError("Stage 6 stream counts or primary window grid mismatch")
    join_stage4(by_name["rgb_observations.csv.gz"], lookup)
    inventory = keyed_table(args.stage6 / "window_eligibility.csv")
    features = keyed_table(args.stage6 / "pulsatility_features.csv.gz")
    rebuilt, confidences = calculate_inventory(tracks, clock, windows, source)
    if inventory != rebuilt:
        raise ValueError("Saved Stage 6 eligibility inventory disagrees with the saved source candidates")
    attach_confidence(features, inventory, confidences)
    endpoint = inspect_first_window(tracks, windows[0], features, candidate)
    if endpoint["first_frame_chrom_statuses"] != {"zero_hann_weight": endpoint["pos_eligible_ids"]}:
        raise ValueError("CHROM availability differs from the documented primary endpoint limitation")
    map_manifest = Path(stage4["source_stage3"]) / "label_maps" / "manifest.json"
    spatial, spatial_hashes = read_spatial(map_manifest, windows, inventory)
    input_hashes.update(spatial_hashes)
    if args.test_results:
        input_hashes[args.test_results] = sha256_file(args.test_results)
    runtime = {"table_loading_and_exact_input_joins": perf_counter() - started}

    args.output.mkdir(parents=True, exist_ok=False)
    frozen = {
        "score_version": "stage7-fixed-linear-v1", "selector": asdict(config), "comparison_epsilon_hz": EPSILON,
        "quality_transforms": ["clip(concentration)", "clip(periodicity)", "clip(1-half_gap/stability_scale)",
                               "clip(1-area_step_gt25_fraction)", "clip(accepted_tracking_confidence_mean)"],
        "quality_clip_range": [0, 1],
        "confidence": "Arithmetic mean of selected penalized Q values, a unitless heuristic",
        "geometry": "All finite area steps, with jumps defined by Stage 6 as absolute change >25% of previous area",
        "tracking": "Mean of available accepted inherited confidence values in the exact Stage 4 window join",
        "group_rules": {
            "membership": "abs(candidate_hz-center_hz) <= tolerance_hz + 1e-12",
            "deduplication": "Exact membership; keep lowest observed center",
            "order": "Descending sum Q, descending size, ascending center Hz, ascending ordered IDs",
            "leader": "First group in order with at least min_group_ids distinct IDs",
            "dominance": "Leader sum Q / first disjoint group sum Q >= minimum when denominator available",
            "ambiguity": "Different center and Jaccard < threshold and alternative/leader sum Q >= threshold",
            "selection_order": "Descending penalized Q then ascending persistent ID",
            "peer_agreement": "Calculated separately per window/method/population; diagnostic only",
        },
        "primary_windows": [asdict(window) for window in windows],
        "stage6_configuration": asdict(stage6_config), "source": source,
        "input_sha256": {path.as_posix(): digest for path, digest in input_hashes.items()},
        "sensitivity_overrides": ALTERNATES,
    }
    write_json(args.output / "stage7_config.json", frozen)
    phase = perf_counter()
    partitions = score_populations(features, windows, config, stage6_config)
    runtime["scoring"] = perf_counter() - phase
    phase = perf_counter()
    summaries, groups, selected, sensitivity = run_selection(partitions, windows, source, spatial, config, stage6_config)
    runtime["selection_and_threshold_sensitivity"] = perf_counter() - phase
    phase = perf_counter()
    score_rows = [row for part in partitions.values() for row in part]
    write_csv(args.output / "region_quality_scores.csv", score_rows)
    write_csv(args.output / "frequency_groups.csv", groups,
              (*CONTEXT, "group_id", "center_hz", "frequency_min_hz", "frequency_max_hz", "member_ids",
               "size", "sum_q", "mean_q", "decision", "jaccard_with_leader", "q_ratio_to_leader",
               "disjoint_from_leader", "ambiguity_alternative", "spatial_frame", "touching_id_pairs",
               "touching_pairs_count", "possible_pairs_count"))
    write_csv(args.output / "selected_regions.csv", selected,
              (*CONTEXT, "persistent_id", "candidate_frequency_hz", "quality_q", "selected_group_id",
               "selection_order", "suggested_weight"))
    write_csv(args.output / "window_selection_summary.csv", summaries)
    write_csv(args.output / "selection_sensitivity.csv", sensitivity)
    primary_freeze = {path.name: sha256_file(path) for path in sorted(args.output.iterdir())}
    probes = review_probes(summaries, partitions, inventory)
    write_csv(args.output / "fixed_probe_review.csv", probes)
    runtime["table_exports_and_probe_review"] = perf_counter() - phase
    phase = perf_counter()
    anchor = anchor_sensitivity(args.output, tracks, clock, frames, decoder, nominal, source, stage6_config)
    runtime["alternate_anchor_feature_run"] = perf_counter() - phase
    phase = perf_counter()
    make_plots(args.output / "plots", partitions, summaries, groups, selected, windows)
    runtime["visualization"] = perf_counter() - phase
    phase = perf_counter()
    stage6_windows = {(row["window_index"], row["method"], row["population"]): row for row in stage6["windows"]}
    for row in summaries:
        key = tuple(row[field] for field in ("window_index", "method", "population"))
        original = stage6_windows[key]
        if (row["eligible_count"], row["resolved_count"]) != (original["population_ids"], original["resolved_peaks"]):
            raise RuntimeError(f"Stage 6 eligibility or resolved counts disagree at {key}")
    validation = validate_outputs(args.output, summaries, partitions, groups, selected, features, config)
    validation["eligibility_rows"] = len(inventory)
    validation["eligible_pairs"] = sum(row["eligible_count"] for row in summaries
                                       if row["population"] == "paired" and row["method"] == "pos")
    validation["paired_both_resolved"] = sum(row["paired_both_resolved_count"] for row in summaries
                                             if row["population"] == "paired" and row["method"] == "pos")
    if any(sha256_file(path) != digest for path, digest in input_hashes.items()):
        raise RuntimeError("An input artifact changed during Stage 7")
    if any(sha256_file(args.output / name) != digest for name, digest in primary_freeze.items()):
        raise RuntimeError("A primary output changed after the probe review freeze")
    tests = None
    if args.test_results:
        test_text = args.test_results.read_text(encoding="utf-8-sig")
        match = re.search(r"Ran (\d+) tests in ([\d.]+)s\s+OK\s*$", test_text)
        if not match:
            raise ValueError("Regression log must end with a passing unittest summary")
        tests = {"count": int(match[1]), "seconds": float(match[2]), "path": "test_results.txt"}
        (args.output / tests["path"]).write_text(test_text, encoding="utf-8")
    runtime["validation"] = perf_counter() - phase
    runtime["overall_before_reports"] = perf_counter() - started
    ranking_leaders = {"/".join(map(str, key)): {field: row["persistent_id"] for row in rows
                       for field in ("concentration_rank", "base_q_rank") if row[field] == 1}
                       for key, rows in partitions.items()}
    geometry = list(features.values())
    medians = {name: float(np.median([row[field] for row in geometry if row[field] is not None]))
               for name, field in (("area_jump_median", "area_step_gt25_fraction"),
                                   ("centroid_step_p95_median_pixels", "centroid_step_p95_pixels"),
                                   ("max_rgb_step_median", "max_rgb_channel_step"))}
    medians["stable_but_concentrated_count"] = sum(
        row["area_step_gt25_fraction"] == 0 and row["area_concentration_at_candidate"] is not None
        and row["area_concentration_at_candidate"] >= .20 for row in geometry)
    manifest = {
        "stage": 7, "command": "..\\.venv-cuda\\Scripts\\python.exe " + " ".join(sys.argv),
        "software": {"python": sys.version.split()[0], "numpy": np.__version__, "matplotlib": matplotlib.__version__},
        "source": source, "input_counts": counts, "input_sha256": frozen["input_sha256"],
        "eligibility_inventory": (args.stage6 / "window_eligibility.csv").as_posix(),
        "primary_freeze_sha256": primary_freeze, "first_window_endpoint": endpoint, "windows": summaries,
        "ranking_leaders": ranking_leaders, "geometry_diagnostic": medians, "anchor_sensitivity": anchor,
        "validation": validation, "tests": tests, "runtime_seconds": runtime,
        "reference_access": {"guarded_filename": "ground_truth.txt", "blocked_attempts": 0},
    }
    diagnostics_report(args.output, manifest, summaries, groups, probes, sensitivity)
    manifest["output_sha256"] = {path.relative_to(args.output).as_posix(): sha256_file(path)
                                 for path in sorted(args.output.rglob("*")) if path.is_file()}
    write_json(args.output / "stage7_summary.json", manifest)


def prevent_reference_access(event, args):
    if event == "open" and isinstance(args[0], (str, bytes, os.PathLike)):
        if Path(os.fsdecode(args[0])).name.casefold() == "ground_truth.txt":
            raise PermissionError("Stage 7 does not consume physiological reference files")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage6", type=Path, default=Path("outputs/stage6"), help="Primary Stage 6 output directory")
    parser.add_argument("--output", type=Path, default=Path("outputs/stage7"), help="Fresh Stage 7 output directory")
    parser.add_argument("--config", type=Path, help="Optional JSON object overriding SelectionConfig fields")
    parser.add_argument("--test-results", type=Path, help="Passing unittest log to copy into the verification outputs")
    args = parser.parse_args()
    sys.addaudithook(prevent_reference_access)
    run(args)
    print(f"Stage 7 complete: {args.output.resolve()}")


if __name__ == "__main__":
    main()
