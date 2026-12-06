"""Retrospective Stage 13.2 comparisons, available only after the prediction freeze."""

from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations
import json
import re
from time import perf_counter

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from src.evaluation import errors, summarize
from src.label_storage import sha256_file
from stage13_2 import (OUT, PILOT, ROOT, BOUNDS, CONTEXT, METHODS, VARIANTS, hashes, index, key,
                       peak_memory, prior_metadata, read_json, relative, require, rows, verify,
                       write_csv, write_json)


CONDITIONAL = "conditional_nominal_zero_unverified"
POLICIES = ("strict", CONDITIONAL)
CANDIDATE = (*CONTEXT, "persistent_id")
ESTIMATE = (*CONTEXT, "variant")
STAGE13 = OUT / "stage13_1"
ORIGINAL = "original_recording"
PILOT_ID = "recording_02"
GRIDS = ((ORIGINAL, "primary"), (PILOT_ID, "primary"), (PILOT_ID, "secondary"))
COLORS = {"V1": "#667784", "V2-A": "#176d79", "V2-B": "#a04937"}


def checked_prediction(directory, freeze):
    for key in ("files", "code", "inputs"):
        verify(freeze[key])
    actual = {relative(p) for p in (directory / "prediction").iterdir() if p.is_file()}
    require(actual == {name for name in freeze["files"]
                       if (ROOT.parent / name).parent == directory / "prediction"}, "prediction file set changed")


def reference_rows():
    original = OUT / "stage10/evaluation_windows.csv"
    baseline = OUT / "stage11_amended/comparison_windows.csv"
    pilot = PILOT / "evaluation_01/robustness_windows.csv"
    result = []
    for r in rows(original, population="native"):
        result.append(r | dict(recording=ORIGINAL, grid="primary", variant="V1",
                               evaluation_policy=CONDITIONAL, reference_bpm=r["reference_primary_bpm"]))
    for r in rows(baseline, population="native"):
        if r["pipeline"] == f'face_roi_{r["method"]}':
            result.append(r | dict(recording=ORIGINAL, grid="primary", variant="face_roi",
                                   evaluation_policy=CONDITIONAL, reference_bpm=r["reference_primary_bpm"]))
    result.extend(r | dict(evaluation_policy="strict", reference_status="unavailable", reference_bpm=None,
                           reference_reason="unverified_clock") for r in list(result))
    for r in rows(pilot):
        require(r["recording_id"] == PILOT_ID, "mixed pilot recording")
        pipeline = r["pipeline"]
        superpixel = pipeline == f'superpixel_{r["method"]}' and r["population"] == "native"
        face = pipeline in ("face_roi_pos", "face_roi_chrom") and r["population"] is None
        if superpixel or face:
            result.append(r | dict(recording=PILOT_ID, method=pipeline.rsplit("_", 1)[-1],
                                   variant="V1" if superpixel else "face_roi"))
    return index(result, (*ESTIMATE, "evaluation_policy"))


def evaluate_windows(hr, stored):
    windows, baseline = [], []
    for identity, prediction in hr.items():
        for policy in POLICIES:
            archived = stored[(*identity[:4], "V1", policy)]
            require(key(prediction, BOUNDS) == key(archived, BOUNDS),
                    ("stored reference bounds", identity, policy))
            if prediction["variant"] == "V1":
                require((prediction["candidate_bpm"], prediction["estimate_status"], prediction["estimate_reason"])
                        == (archived["predicted_bpm"], archived["estimate_status"], archived["estimate_reason"]),
                        ("archived V1 estimate replay", identity, policy))
            ref = archived["reference_bpm"]
            require(policy != "strict" or (ref is None and archived["reference_status"] == "unavailable"),
                    "strict reference is unsupported")
            estimate = prediction["candidate_bpm"]
            error = errors(estimate, ref)
            windows.append(prediction | dict(evaluation_policy=policy, reference_bpm=ref, predicted_bpm=estimate,
                reference_status=archived["reference_status"], reference_reason=archived["reference_reason"],
                evaluable=error["signed_error_bpm"] is not None) | error)
            if prediction["variant"] == "V1":
                face = stored[(*identity[:4], "face_roi", policy)]
                require(key(archived, BOUNDS[:2]) == key(face, BOUNDS[:2])
                        and archived["expected_samples"] == face["expected_samples"]
                        and face["reference_bpm"] == ref, ("face comparison window join", identity, policy))
                # The pilot face table stores its absolute window and count,
                # with no separate first/last-frame fields for this baseline.
                if face["first_frame"] is not None or face["last_frame"] is not None:
                    require(key(face, BOUNDS) == key(archived, BOUNDS), ("face frame bounds", identity, policy))
                face_error = errors(face["predicted_bpm"], ref)
                baseline.append({f: face[f] for f in (*ESTIMATE, *BOUNDS, "expected_samples", "valid_samples",
                    "estimate_status", "estimate_reason", "predicted_bpm", "reference_bpm", "reference_status",
                    "evaluation_policy")} | dict(evaluable=face_error["signed_error_bpm"] is not None) | face_error)
    return windows, baseline


def metrics(evaluated):
    populations = defaultdict(list)
    for row in evaluated:
        populations[key(row, ("recording", "grid", "variant", "method", "evaluation_policy"))].append(row)
    result = []
    for identity, group in populations.items():
        count = summarize(group)
        result.append(dict(zip(("recording", "grid", "variant", "method", "evaluation_policy"), identity, strict=True))
                      | count | dict(coverage=count["prediction_available"] / count["planned_windows"],
                          sample_coverage=sum(r["valid_samples"] for r in group) / sum(r["expected_samples"] for r in group),
                          abstention_reasons=dict(Counter(r["estimate_reason"] for r in group if r["predicted_bpm"] is None))))
    return result


def matched_comparisons(evaluated):
    match_rows, summaries = [], []
    streams = [(variant, method) for variant in VARIANTS for method in METHODS]
    by_id = index(evaluated, ("recording", "grid", "evaluation_policy", "variant", "method", "window_index"))
    for recording, grid in GRIDS:
        for policy in POLICIES:
            context = dict(recording=recording, grid=grid, evaluation_policy=policy)
            indices = sorted({key[-1] for key in by_id if key[:3] == (recording, grid, policy)})
            for left, right in combinations(streams, 2):
                name = dict(left_variant=left[0], left_method=left[1],
                            right_variant=right[0], right_method=right[1])
                left_evaluable, right_evaluable = [], []
                overlap = 0
                for w in indices:
                    a, b = [by_id[(recording, grid, policy, *stream, w)] for stream in (left, right)]
                    require(key(a, (*BOUNDS, "reference_bpm")) == key(b, (*BOUNDS, "reference_bpm")),
                            ("matched absolute window", recording, grid, w))
                    both = a["evaluable"] and b["evaluable"]
                    overlap += a["predicted_bpm"] is not None and b["predicted_bpm"] is not None
                    if both:
                        left_evaluable.append(a)
                        right_evaluable.append(b)
                    match_rows.append(context | name | dict(window_index=w, start_seconds=a["start_seconds"],
                        end_seconds=a["end_seconds"], reference_bpm=a["reference_bpm"], matched_evaluable=both,
                        left_absolute_error_bpm=a["absolute_error_bpm"], right_absolute_error_bpm=b["absolute_error_bpm"],
                        left_predicted_bpm=a["predicted_bpm"], right_predicted_bpm=b["predicted_bpm"],
                        left_status=a["estimate_status"], right_status=b["estimate_status"],
                        delta_mae_contribution_bpm=b["absolute_error_bpm"]-a["absolute_error_bpm"] if both else None))
                a_stats, b_stats = map(summarize, (left_evaluable, right_evaluable))
                summaries.append(context | name | dict(planned=len(indices), both_resolved=overlap,
                    matched_evaluable=len(left_evaluable), left_mae_bpm=a_stats["mae_bpm"],
                    right_mae_bpm=b_stats["mae_bpm"], left_rmse_bpm=a_stats["rmse_bpm"],
                    right_rmse_bpm=b_stats["rmse_bpm"], left_bias_bpm=a_stats["signed_bias_bpm"],
                    right_bias_bpm=b_stats["signed_bias_bpm"],
                    delta_mae_bpm=b_stats["mae_bpm"] - a_stats["mae_bpm"] if left_evaluable else None))
    return match_rows, summaries


def oracle(evidence, selected, stored):
    evaluated, summaries, reproduction = [], [], []
    selected_keys = {key(r, (*CANDIDATE, "variant")) for r in selected}
    historical = index(rows(STAGE13 / "reference_informed/oracle_candidate_analysis.csv",
                            evaluation_policy=CONDITIONAL), (*CONTEXT, "selection_subset"))
    by_window = defaultdict(list)
    for row in evidence:
        identity = key(row)
        frozen = stored[(*identity, "V1", CONDITIONAL)]
        require(key(row, BOUNDS) == key(frozen, BOUNDS), ("oracle candidate window", key(row, CANDIDATE)))
        bpm = frozen["reference_bpm"]
        error = errors(row["candidate_bpm"], bpm)["absolute_error_bpm"]
        item = row | dict(absolute_error_bpm=error, reference_bpm=bpm, evaluation_policy=CONDITIONAL,
                          **{f"selected_{v}": (*key(row, CANDIDATE), v) in selected_keys for v in VARIANTS})
        evaluated.append(item)
        by_window[identity].append(item)
    for k, prior in historical.items():
        if k[-1] not in ("all", "candidate_gate_rejected", "selected"):
            continue
        group = by_window[k[:-1]]
        subset = group if k[-1] == "all" else [r for r in group if
                 (not r["v1_gate_pass"] if k[-1] == "candidate_gate_rejected" else r["selected_V1"])]
        counts = {f"within_{b}_bpm": sum(r["absolute_error_bpm"] is not None and r["absolute_error_bpm"] <= b
                                         for r in subset) for b in (3, 5, 10)}
        require((len(subset), sum(r["v1_resolved"] for r in subset)) == (prior["eligible"], prior["resolved"])
                and all(n == prior[field] for field, n in counts.items()), ("Stage 13.1 evidence differs", k))
        reproduction.append(dict(zip((*CONTEXT, "selection_subset"), k, strict=True)) |
                            dict(eligible=len(subset), resolved=sum(r["v1_resolved"] for r in subset), verified=True) | counts)
    for identity, group in by_window.items():
        context = dict(zip(CONTEXT, identity, strict=True))
        for label, members in (
                ("all", group), ("old_gate_failure", [r for r in group if not r["v1_gate_pass"]]),
                ("new_q_eligible", [r for r in group if r["q_eligible"]]),
                ("recovered_from_v1", [r for r in group if r["recovered_from_v1"]]),
                *((f"selected_{v}", [r for r in group if r[f"selected_{v}"]]) for v in VARIANTS)):
            error_values = [r["absolute_error_bpm"] for r in members if r["absolute_error_bpm"] is not None]
            summaries.append(context | dict(subset=label, evaluation_policy=CONDITIONAL, eligible=len(members),
                resolved=sum(r["candidate_bpm"] is not None for r in members), evaluated=len(error_values),
                within_3_bpm=sum(x <= 3 for x in error_values), within_5_bpm=sum(x <= 5 for x in error_values),
                within_10_bpm=sum(x <= 10 for x in error_values), minimum_error_bpm=min(error_values, default=None)))
    return evaluated, summaries, reproduction


def artifact_diagnostics(selected):
    fields = {
        "illumination_diagnostics.csv": ("leave_one_out_peak_hz", "leave_one_out_coherence", "leave_one_out_pearson_detrended"),
        "motion_diagnostics.csv": tuple(f"{axis}_{field}" for axis in ("x", "y", "relative_area")
                                        for field in ("peak_hz", "coherence", "valid_samples")),
        "rgb_consistency_diagnostics.csv": ("common_mode_rms", "chromatic_rms", "rg_correlation",
                                          "g_relative_target_power", "rg_phase_radians", "pos_chrom_difference_hz"),
    }
    lookup = {name: index(rows(STAGE13 / name, **({"control": "superpixel"} if name.startswith("rgb") else {})),
                           CANDIDATE) for name in fields}
    result = []
    for row in selected:
        k = key(row, CANDIDATE)
        combined = {}
        for name, columns in fields.items():
            past = lookup[name][k]
            require(key(row, BOUNDS) == key(past, BOUNDS), ("Stage 13.1 diagnostic join", k))
            combined.update({c: past[c] for c in columns})
        result.append({c: row[c] for c in (*CANDIDATE, "variant", "candidate_frequency_hz")} | combined)
    return result


def read_map(folder, frame):
    manifest = read_json(folder / "manifest.json")
    chunk = next(c for c in manifest["chunks"] if c["first_frame"] <= frame <= c["last_frame"])
    path = folder / chunk["filename"]
    require(sha256_file(path) == chunk["file_sha256"], ("archived label chunk", path.name))
    with np.load(path, allow_pickle=False) as cache:
        offset = chunk["frame_indices"].index(frame)
        require(cache["frame_indices"][offset] == frame, ("archived frame identifier", frame))
        labels = cache["maps"][offset]
    require(sha256(labels.tobytes()).hexdigest() == chunk["frame_map_sha256"][offset],
            ("archived pixel label IDs", frame))
    return labels


def adjacent_pairs(labels):
    borders = [(labels[:, 1:], labels[:, :-1]), (labels[1:, :], labels[:-1, :])]
    sides = []
    for a, b in borders:
        different = a != b
        sides.append(np.sort(np.column_stack([a[different], b[different]]), axis=1))
    return {tuple(pair) for pair in np.unique(np.concatenate(sides), axis=0)}


def done_figure(fig, path):
    fig.savefig(path, dpi=125, bbox_inches="tight")
    plt.close(fig)


def visual_review(output, hr, picks, redundancy):
    """Use cached, hash-checked exact pixels and the numeric map at the same frame."""
    from PIL import Image

    roi_original = index(rows(OUT / "stage11_amended/baseline_roi_rgb.csv.gz"), ("frame_index",))
    roi_pilot = index(read_json(PILOT / "extraction_01/roi_rgb.json"), ("frame_index",))
    frames_pilot = index(rows(PILOT / "extraction_01/frame_provenance.csv"), ("frame_index",))
    coordinates = index(rows(STAGE13 / "candidate_diagnostics.csv"), CANDIDATE)
    selected = defaultdict(list)
    pair_windows = defaultdict(list)
    for row in picks:
        selected[key(row, ESTIMATE)].append(row["persistent_id"])
    for row in redundancy:
        pair_windows[key(row)].append(row)
    frame_cache, spatial, spatial_pairs = {}, [], []
    for recording, grid in GRIDS:
        original = recording == ORIGINAL
        for method in METHODS:
            local = [r for r in hr.values() if key(r, ("recording", "grid", "method", "variant"))
                     == (recording, grid, method, "V1")]
            fig, axes = plt.subplots(len(local), 3, figsize=(10, len(local)*2.55), squeeze=False,
                                     layout="constrained")
            for row, panels in zip(local, axes, strict=True):
                identity = key(row)
                frame = (row["first_frame"] + row["last_frame"]) // 2
                if (recording, frame) not in frame_cache:
                    if original:
                        exact = OUT / "stage11_amended/plots" / f"frame_{frame:04d}_original.png"
                        maps = OUT / "stage3/label_maps"
                        roi = roi_original[(frame,)]
                        pixel_hash = roi["pixel_sha256"]
                        box = json.loads(roi["roi_xyxy"]) if roi["roi_xyxy"] else None
                    else:
                        exact = PILOT / "extraction_01" / f"pixels_{frame:04d}.png"
                        maps = PILOT / "extraction_01/label_maps"
                        pixel_hash = frames_pilot[(frame,)]["bgr_sha256"]
                        box = roi_pilot[(frame,)]["roi_xyxy"]
                    labels = read_map(maps, frame)
                    image = None
                    if exact.is_file():
                        with Image.open(exact) as cached:
                            image = np.asarray(cached.convert("RGB"))
                        require(image.shape[:2] == labels.shape and
                                sha256(image[..., ::-1].tobytes()).hexdigest() == pixel_hash,
                                ("archived exact frame pixel hash", exact))
                    frame_cache[(recording, frame)] = image, labels, box, adjacent_pairs(labels)
                image, labels, roi, boundaries = frame_cache[(recording, frame)]
                for pair in pair_windows[identity]:
                    a, b = pair["left_id"], pair["right_id"]
                    left, right = [coordinates[(*identity, pid)] for pid in (a, b)]
                    require(left["midpoint_frame"] == right["midpoint_frame"] == frame,
                            ("retrospective pair frame", identity, a, b))
                    spatial_pairs.append(pair | dict(midpoint_frame=frame,
                        centroid_distance_px=np.hypot(left["centroid_x"]-right["centroid_x"],
                                                      left["centroid_y"]-right["centroid_y"]),
                        four_connected_adjacent=(a, b) in boundaries))
                for variant, ax in zip(VARIANTS, panels, strict=True):
                    ids = selected[(*identity, variant)]
                    result = hr[(*identity, variant)]
                    retained = set(json.loads(result["retained_ids"]))
                    ax.set_axis_off()
                    if image is None:
                        ax.text(.5, .5, "Exact source pixels unavailable", ha="center", va="center")
                    else:
                        ax.imshow(image)
                        overlay = np.zeros((*labels.shape, 4), dtype=np.float32)
                        overlay[np.isin(labels, ids)] = (.94, .58, .08, .55)
                        overlay[np.isin(labels, list(retained))] = (.02, .70, .78, .57)
                        ax.imshow(overlay)
                    overlap, support = 0, 0
                    for pid in ids:
                        mask = labels == pid
                        area = int(mask.sum())
                        require(area > 0, ("selected persistent ID at exact frame", identity, pid))
                        hits = int(mask[roi[1]:roi[3], roi[0]:roi[2]].sum()) if roi else None
                        overlap += hits or 0
                        support += area
                        spatial.append({f: result[f] for f in ESTIMATE} | dict(
                            persistent_id=pid, frame_index=frame, exact_source_available=image is not None,
                            selected_pixels=area, retained=pid in retained, overlap_pixels=hits,
                            crop_overlap_fraction=hits/area if roi else None))
                    if image is not None and roi:
                        x0, y0, x1, y1 = roi
                        ax.add_patch(plt.Rectangle((x0, y0), x1-x0, y1-y0, fill=False, ec="white", lw=.85))
                    extra = f" · crop {overlap/support:.0%}" if roi and support else ""
                    ax.set_title(f'{variant} · {row["start_seconds"]:g}–{row["end_seconds"]:g} s\n'
                                 f'{len(ids)} selected, {len(retained)} retained{extra}', fontsize=9)
            fig.suptitle(f"{recording} · {grid} · {method.upper()}\n"
                         "Selected amber · retained cyan · conventional crop in white (diagnostic)", fontsize=12)
            done_figure(fig, output / f"spatial_{recording}_{grid}_{method}.png")
    return spatial, spatial_pairs


def plots(output, reference, tables, evaluated, summary_metrics, candidates):
    for recording, grid in GRIDS:
        run = f"{recording}_{grid}"
        fig, axes = plt.subplots(2, 3, figsize=(12, 6), layout="constrained")
        for i, method in enumerate(METHODS):
            decisions = [r for r in tables["decisions"] if key(r, ("recording", "grid", "method"))
                         == (recording, grid, method)]
            for variant in VARIANTS:
                group = [r for r in decisions if r["variant"] == variant]
                x = [r["start_seconds"] for r in group]
                color = COLORS[variant]
                axes[i, 0].plot(x, [r["q_eligible_count"] for r in group], "o-", color=color, label=variant)
                axes[i, 1].plot(x, [r["selected_count"] for r in group], "o-", color=color, label=variant)
                status = [tables["hr"][key(r, ESTIMATE)]["candidate_bpm"] is not None for r in group]
                axes[i, 2].plot(x, status, "o-", color=color, label=variant)
            axes[i, 0].set_ylabel(method.upper())
            axes[i, 2].set(yticks=[0, 1], yticklabels=["Abstained", "Resolved"], ylim=(-.1, 1.2))
        for ax, name in zip(axes[0], ("Candidates passing evidence", "Selected IDs", "Stage 9 coverage"), strict=True):
            ax.set_title(name)
        for ax in axes[1]:
            ax.set_xlabel("Window start (s)")
        axes[0, 0].legend()
        fig.suptitle(f"{recording} · {grid}")
        done_figure(fig, output / f"selection_coverage_{run}.png")

        local = [r for r in candidates if key(r, ("recording", "grid")) == (recording, grid)]
        fig, axes = plt.subplots(2, 6, figsize=(14, 5), layout="constrained")
        for i, method in enumerate(METHODS):
            for ax, feature in zip(axes[i], ("S", "P", "H", "G", "T", "quality_q"), strict=True):
                values = [r[feature] for r in local if r["method"] == method and r.get(feature) is not None]
                ax.hist(values, bins=np.linspace(0, 1, 21), color=COLORS["V2-A"])
                ax.set(xlim=(0, 1), title=feature.replace("quality_q", "Final Q"))
                if feature == "quality_q":
                    ax.axvline(.20, color="black", ls="--", linewidth=1)
            axes[i, 0].set_ylabel(method.upper())
        fig.suptitle(f"{recording} · {grid} · bounded candidate evidence")
        done_figure(fig, output / f"candidate_evidence_{run}.png")

        fig, axes = plt.subplots(2, 2, figsize=(10, 6), layout="constrained")
        for i, method in enumerate(METHODS):
            groups = [r for r in tables["groups"] if key(r, ("recording", "grid", "method"))
                      == (recording, grid, method) and r["variant"] == "V2-B" and r["supported"]]
            for ax, xfield, yfield, xlabel, ylabel in (
                    (axes[i, 0], "ordinary_sum_q", "sum_q", "A group score", "B group score"),
                    (axes[i, 1], "size", "cluster_count", "IDs", "B clusters")):
                ax.scatter([r[xfield] for r in groups], [r[yfield] for r in groups], s=12, alpha=.55)
                selected = [r for r in groups if r["decision"] == "selected"]
                ax.scatter([r[xfield] for r in selected], [r[yfield] for r in selected],
                           color=COLORS["V2-B"], s=25, label="Selected by B")
                ax.axline((0, 0), slope=1, color="gray", ls=":", lw=1)
                ax.set(xlabel=xlabel, ylabel=ylabel, title=method.upper())
            axes[i, 0].legend()
        fig.suptitle(f"{recording} · {grid} · comparable group memberships")
        done_figure(fig, output / f"group_redundancy_{run}.png")

        fig, axes = plt.subplots(2, 3, figsize=(12, 5), layout="constrained")
        for i, method in enumerate(METHODS):
            for j, variant in enumerate(VARIANTS):
                ax = axes[i, j]
                spectrum = [r for r in tables["spectra"] if key(r, ("recording", "grid", "method", "variant"))
                            == (recording, grid, method, variant)]
                compared = defaultdict(list)
                for row in spectrum:
                    compared[key(row, ("window_index", "series"))].append(row)
                for (w, series), group in compared.items():
                    maximum = max(r["psd"] for r in group)
                    if maximum > 0:
                        ax.plot([r["frequency_hz"] for r in group], [r["psd"]/maximum for r in group],
                                alpha=.55, ls="-" if series == "fused" else ":",
                                label=f'w{w} {"fused" if series == "fused" else "candidate"}')
                ax.set(title=f"{method.upper()} · {variant}", xlim=(.7, 3.5), xlabel="Hz", ylabel="Normalized PSD")
                if compared:
                    ax.legend(fontsize=6, ncols=2)
        fig.suptitle(f"{recording} · {grid} · first selected candidate and fused spectra")
        done_figure(fig, output / f"candidate_fused_spectra_{run}.png")

        fig, axes = plt.subplots(2, 2, figsize=(10, 6), layout="constrained")
        for i, method in enumerate(METHODS):
            local = [r for r in evaluated if key(r, ("recording", "grid", "method", "evaluation_policy"))
                     == (recording, grid, method, CONDITIONAL)]
            ref = [r for r in local if r["variant"] == "V1"]
            axes[i, 0].plot([r["start_seconds"] for r in ref], [r["reference_bpm"] for r in ref],
                            "k--", label="Conditional reported HR")
            for variant in VARIANTS:
                color = COLORS[variant]
                group = [r for r in local if r["variant"] == variant]
                axes[i, 0].plot([r["start_seconds"] for r in group], [r["predicted_bpm"] for r in group],
                                "o-", color=color, label=variant)
                measurement = next(r for r in summary_metrics if key(r, ("recording", "grid", "method",
                                    "variant", "evaluation_policy")) == (recording, grid, method, variant, CONDITIONAL))
                if measurement["mae_bpm"] is not None:
                    axes[i, 1].scatter(measurement["coverage"], measurement["mae_bpm"], color=color, label=variant)
                else:
                    axes[i, 1].text(.02, .96 - .10*VARIANTS.index(variant), f"{variant} · MAE unavailable",
                                    transform=axes[i, 1].transAxes, va="top", fontsize=8, color=color)
            axes[i, 0].set(xlabel="Window start (s)", ylabel="BPM", title=method.upper())
            axes[i, 1].set(xlabel="Window coverage", ylabel="Conditional MAE (BPM)", xlim=(-.05, 1.05))
            for ax in axes[i]:
                if ax.get_legend_handles_labels()[0]:
                    ax.legend(fontsize=8)
        fig.suptitle(f"{recording} · {grid} · nominal-zero alignment is unverified")
        done_figure(fig, reference / f"hr_error_coverage_{run}.png")


def fmt(value):
    return "—" if value is None else f"{value:.2f}"


def report(directory, summary, tables, metrics_rows, matched, oracle_rows, spatial):
    native = index((r for r in metrics_rows if r["evaluation_policy"] == CONDITIONAL),
                   ("recording", "grid", "method", "variant"))
    headline = []
    for grid in ("primary", "secondary"):
        coverage = [native[PILOT_ID, grid, "pos", v]["prediction_available"] for v in VARIANTS]
        chrom = [native[PILOT_ID, grid, "chrom", v]["prediction_available"] for v in VARIANTS]
        headline.append(f"- Recording_02 {grid} resolved {coverage[0]}/{coverage[1]}/{coverage[2]} POS and "
                        f"{chrom[0]}/{chrom[1]}/{chrom[2]} CHROM windows for V1/A/B respectively, "
                        "out of five planned per method.")
    lines = [
        "# Stage 13.2 · Experimental evidence and dependence-aware consensus", "",
        "The experiment used the original recording and recording_02, whose acquisition provenance and "
        "physical synchronization are unverified. Results describe these two development recordings. "
        "Windows overlap and strict synchronization yielded no evaluable HR errors.", "",
        *headline, "",
        "## Frozen protocol", "",
        "V1 replayed the frozen native selector and Stage 8/9 outputs. V2-A used the preregistered bounded "
        "candidate score and ordinary frequency grouping. V2-B assigned one maximum-Q vote per connected "
        "common-mode cluster, with a two-cluster minimum for selection. Pairwise correlation was computed "
        "from the linearly detrended equal-channel average of window-relative RGB over exact shared frames. "
        "V1 dominance and ambiguity tests also included supported singleton and one-cluster competitors. "
        "The ordinary sum-Q upper bound covered unsupported B competitors conservatively. All variants used "
        "the existing Stage 8 fusion and Stage 9 estimator. The proposed and final cluster masses show how "
        "fusion changed B's representation. Stage 8 still applies a two-ID test.", "",
        "H measures support of the full-window peak in both absolute temporal halves. Each half uses a "
        "linearly detrended Hann PSD. The numerator is frequency-band power within the larger of 0.10 Hz "
        "and one half bin. The denominator is the maximum neighborhood band power over centers on that "
        "half's in-band grid. An unavailable half contributes zero. The full-window Stage 6 resolution "
        "requirements and the frozen 0.7–3.5 Hz band were applied. Candidate confidence and harmonic "
        "availability flags remain in the evidence table. All windows retained their exact decoder and "
        "nominal membership. The frame-zero CHROM failures remain algorithmic unavailability.", "",
        "## Synthetic verification", "",
        "- Both variants recovered the independent 1.50 Hz group.",
        "- With duplicated 1.10 Hz nuisance patches, A selected 1.10 Hz and B selected the diverse 1.50 Hz group.",
        "- When genuine synthetic pulse IDs shared common-mode brightness, B reduced them to one vote and abstained.",
        "- A 90° phase-shifted nuisance evaded some redundancy edges. The split nuisance counted as two votes "
        "in the fixture, and B still selected the larger diverse group.",
        "", "[Synthetic test log](synthetic_results.txt) · [Full regression log](regression_results.txt)", "",
        "## Native estimates and conditional accuracy", "",
        "The MAE, RMSE and signed bias below use the saved time-weighted reported-HR targets and the same "
        "unverified nominal-zero alignment as Stages 10 and 12B. Coverage is resolved over planned "
        "complete windows. The conventional ROI rows are descriptive historical comparisons. "
        "The strict-policy table keeps all prediction counts and has empty errors.", "",
        "| Recording / grid | Method | Variant | Resolved / planned | Evaluable | MAE | RMSE | Bias |",
        "|---|---|---|---:|---:|---:|---:|---:|",
    ]
    for row in metrics_rows:
        if row["evaluation_policy"] == CONDITIONAL:
            lines.append(f'| {row["recording"]} / {row["grid"]} | {row["method"].upper()} | {row["variant"]} | '
                         f'{row["prediction_available"]}/{row["planned_windows"]} | {row["evaluable_windows"]} | '
                         f'{fmt(row["mae_bpm"])} | {fmt(row["rmse_bpm"])} | {fmt(row["signed_bias_bpm"])} |')
    lines.extend(["", "| Recording / grid | Method | Pair | Matched / planned | Matched MAE left → right |",
                  "|---|---|---|---:|---:|"])
    for row in matched:
        if row["evaluation_policy"] == CONDITIONAL and row["left_method"] == row["right_method"]:
            lines.append(f'| {row["recording"]} / {row["grid"]} | {row["left_method"].upper()} | '
                         f'{row["left_variant"]} → {row["right_variant"]} | {row["matched_evaluable"]}/{row["planned"]} | '
                         f'{fmt(row["left_mae_bpm"])} → {fmt(row["right_mae_bpm"])} |')
    lines.extend(["", "Recording_02 V1 POS abstained on both grids, so comparisons with V1 have no "
                  "matched POS error there. The matched export also includes A versus B and all cross-method "
                  "comparisons on the exact same windows. Abstention reasons and sample coverage are in the "
                  "metrics export.", "",
                  "[Window-level results](reference_informed/evaluation_windows.csv) · "
                  "[Coverage, errors and abstentions](reference_informed/metrics.csv) · "
                  "[Exact matched rows](reference_informed/matched_windows.csv) · "
                  "[Matched metrics](reference_informed/matched_metrics.csv)", "",
                  "## Candidate recovery and dependence effects", "",
                  "The stored Stage 13.1 counts were reproduced per window from exact candidate keys. "
                  "The reference-informed counts below are candidate-window opportunities. They provide "
                  "no evidence of physiological signal origin on their own.", "",
                  "| Recording / grid | Method | V1 gate pass → V2 Q pass | Newly passing candidates | "
                  "Newly passing within 5 BPM | Selected within 5 BPM V1 / A / B |",
                  "|---|---|---:|---:|---:|---:|"])
    for recording, grid in GRIDS:
        for method in METHODS:
            window_rows = [r for r in tables["decisions"] if key(r, ("recording", "grid", "method"))
                           == (recording, grid, method)]
            counts = [r for r in oracle_rows if key(r, ("recording", "grid", "method")) == (recording, grid, method)]
            summarize_oracle = lambda subset: sum(r["within_5_bpm"] for r in counts if r["subset"] == subset)
            passes = [sum(r["q_eligible_count"] for r in window_rows if r["variant"] == v) for v in VARIANTS[:2]]
            recovered = sum(r["recovered_candidate_count"] for r in window_rows if r["variant"] == "V2-A")
            picked = " / ".join(str(summarize_oracle(f"selected_{v}")) for v in VARIANTS)
            lines.append(f"| {recording} / {grid} | {method.upper()} | {passes[0]} → {passes[1]} | {recovered} | "
                         f' {summarize_oracle("recovered_from_v1")} | {picked} |')
    lines.extend(["", "| Recording / grid | Method | A / B selected windows | B changed A group IDs | "
                  "Supported B groups condensed | Unsupported B groups | B fused with fewer than two clusters |",
                  "|---|---|---:|---:|---:|---:|---:|"])
    by_window = index(tables["decisions"], ESTIMATE)
    for recording, grid in GRIDS:
        for method in METHODS:
            combo = (recording, grid, method)
            a = [r for r in tables["decisions"] if key(r, ("recording", "grid", "method", "variant"))
                 == (*combo, "V2-A")]
            b = [by_window[(*key(r), "V2-B")] for r in a]
            both = [(x, y) for x, y in zip(a, b, strict=True) if x["selected_count"] and y["selected_count"]]
            changed = sum(x["selected_ids"] != y["selected_ids"] for x, y in both)
            groups = [r for r in tables["groups"] if key(r, ("recording", "grid", "method", "variant"))
                      == (*combo, "V2-B")]
            condensed = sum(g["supported"] and g["cluster_count"] < g["size"] for g in groups)
            missing = sum(not g["supported"] for g in groups)
            one_cluster = sum(tables["hr"][key(r, ESTIMATE)]["fused_with_one_cluster"] for r in b)
            lines.append(f'| {recording} / {grid} | {method.upper()} | {sum(bool(r["selected_count"]) for r in a)} / '
                         f'{sum(bool(r["selected_count"]) for r in b)} | {changed} / {len(both)} | {condensed} | '
                         f'{missing} | {one_cluster} |')
    lines.extend(["", "Connected components can merge regions transitively. A physically coherent pulse "
                  "can share common-mode brightness, and two phase-shifted or spatially local artifacts can "
                  "evade a zero-lag correlation threshold. The dependence scores quantify the behavior of "
                  "this proxy. The saved brightness, motion and RGB associations remain inconclusive about "
                  "physical causes.", "", "## Fusion and plausible-frequency groups", "",
                  "| Recording / grid | Method | Variant | Valid fused / selected | "
                  "Resolved peak within 0.10 Hz of group / resolved | B retained cluster counts in valid windows |",
                  "|---|---|---|---:|---:|---|"])
    for recording, grid in GRIDS:
        for method in METHODS:
            for variant in VARIANTS:
                stream = [r for r in tables["hr"].values()
                          if key(r, ("recording", "grid", "method", "variant")) == (recording, grid, method, variant)]
                valid = [r for r in stream if r["fusion_status"] == "valid"]
                resolved = [r for r in valid if r["candidate_bpm"] is not None]
                retained_consensus = sum(abs(r["candidate_bpm"]/60 - r["selected_center_hz"]) <= .10 + 1e-12
                                         for r in resolved)
                clusters = ", ".join(f'{r["pre_fusion_clusters"]}→{r["retained_clusters"]}' for r in valid
                                     if variant == "V2-B") or "—"
                lines.append(f"| {recording} / {grid} | {method.upper()} | {variant} | "
                             f'{len(valid)}/{sum(bool(r["selected_count"]) for r in stream)} | '
                             f"{retained_consensus}/{len(resolved)} | {clusters} |")
    changes = tables["near_group_outcomes"]
    if changes:
        lines.extend(["", "| Recording / grid | Method | Start (s) | A selected center | B selected center | "
                      "B clusters in A's membership | B outcome |", "|---|---|---:|---:|---:|---:|---|"])
        for r in changes:
            lines.append(f'| {r["recording"]} / {r["grid"]} | {r["method"].upper()} | {r["start_seconds"]:g} | '
                         f'{fmt(r["a_selected_bpm"])} | {fmt(r["b_selected_bpm"])} | '
                         f'{r["b_clusters_for_a_group"]} | {r["b_outcome"].replace("|", " + ")} |')
        lines.append("\nThis table records A group centers within 5 BPM of the conditional target and "
                     "whether B retained those memberships. Frequency proximity is an oracle diagnostic.")
    else:
        lines.append("\nNo A group center was within 5 BPM of the conditional HR.")
    lines.extend(["", "## Retrospective spatial review", "",
                  "The exact-frame montages use hash-verified cached RGB pixels and same-frame numeric "
                  "persistent IDs. Blank panels explicitly identify missing source pixels. Conventional crop "
                  "overlap is computed only for this retrospective comparison. Outside-crop regions can be "
                  "backdrop, hair, clothing or other subject regions. The pair table measures midpoint "
                  "four-connected adjacency and centroid distance using saved coordinates.", "",
                  "| Recording / grid | Variant | CHROM selections intersecting crop / known overlap |",
                  "|---|---|---:|"])
    for recording, grid in GRIDS:
        for variant in VARIANTS:
            regions = [r for r in spatial if key(r, ("recording", "grid", "variant", "method")) ==
                       (recording, grid, variant, "chrom") and r["crop_overlap_fraction"] is not None]
            lines.append(f'| {recording} / {grid} | {variant} | '
                         f'{sum(r["crop_overlap_fraction"] > 0 for r in regions)}/{len(regions)} |')
    for recording, grid in GRIDS:
        run = f"{recording}_{grid}"
        lines.extend(["", f"**{recording} · {grid}**", "",
                      f"[Selection and coverage](plots/selection_coverage_{run}.png) · "
                      f"[Soft evidence](plots/candidate_evidence_{run}.png) · "
                      f"[Group scores and clusters](plots/group_redundancy_{run}.png) · "
                      f"[Spectra](plots/candidate_fused_spectra_{run}.png) · "
                      f"[POS overlays](plots/spatial_{run}_pos.png) · [CHROM overlays](plots/spatial_{run}_chrom.png) · "
                      f"[Conditional HR and error](reference_informed/plots/hr_error_coverage_{run}.png)"])
    lines.extend(["", "## Verification and limits", "",
                  f'All {summary["regression_tests"]} tests passed, including {summary["synthetic_tests"]} new tests. '
                  f'{summary["prior_hashes_verified"]} prior files matched their SHA-256 fingerprints. '
                  "The prediction allowlist covered only the original and recording_02 caches and archived "
                  "superpixel artifacts, plus configuration and source. The evaluation phase verified the "
                  "prediction freeze at entry and exit. Frozen V1 selection, waveform and Stage 9 outputs "
                  "replayed successfully. Reversing candidate input order reproduced A/B group results, "
                  "and repeating fusion and Stage 9 reproduced the corresponding outputs.", "",
                  "The pipeline used cached observations and exact saved frames. It performed zero video "
                  "decodes and zero tracking calls. The Stage 12 record documents recordings 03 and 04 as "
                  "inventory-only, and Stage 13.2 did not open their data. No evidence in the reviewed "
                  "receipts showed processing beyond the documented inventory. This experiment supports "
                  "further analysis on selection and dependence, with the physical source and robustness "
                  "of the candidate oscillations still unresolved.", "",
                  f'Preparation took {summary["preparation_seconds"]:.1f} s, prediction '
                  f'{summary["prediction_seconds"]:.1f} s and evaluation {summary["evaluation_seconds"]:.1f} s. '
                  f'Peak working sets were {summary["prediction_peak_bytes"]/2**20:.1f} MiB for prediction '
                  f'and {summary["evaluation_peak_bytes"]/2**20:.1f} MiB for evaluation.', "",
                  "[Frozen configuration](stage13_2_config.json) · [Code and input manifest](preregistration.json) · "
                  "[Prediction freeze](prediction_freeze.json) · [Prediction access receipt](prediction/prediction_run.json)", "",
                  "Reproduce in the project directory with a fresh destination.", "", "```powershell",
                  "$env:OPENBLAS_NUM_THREADS = '1'", "$env:OMP_NUM_THREADS = '1'",
                  "..\\.venv-cuda\\Scripts\\python.exe -B stage13_2.py prepare --output outputs/stage13_2_reproduction",
                  "..\\.venv-cuda\\Scripts\\python.exe -B stage13_2.py predict --output outputs/stage13_2_reproduction",
                  "..\\.venv-cuda\\Scripts\\python.exe -B stage13_2.py evaluate --output outputs/stage13_2_reproduction",
                  "```", ""])
    (directory / "stage13_2_verification_report.md").write_text("\n".join(lines), encoding="utf-8")


def compare_near_groups(decisions, groups, stored):
    by_window = index(decisions, ESTIMATE)
    b_groups = index((r for r in groups if r["variant"] == "V2-B"), (*CONTEXT, "a_group_id"))
    outcomes = []
    for a in decisions:
        if a["variant"] != "V2-A" or not a["selected_count"]:
            continue
        identity = key(a)
        ref = stored[(*identity, "V1", CONDITIONAL)]["reference_bpm"]
        a_bpm = 60 * a["selected_group_center_hz"]
        if ref is None or abs(a_bpm - ref) > 5:
            continue
        b = by_window[(*identity, "V2-B")]
        b_group = b_groups[(*identity, a["leader_group_id"])]
        same = json.loads(a["selected_ids"]) == json.loads(b["selected_ids"])
        outcomes.append({k: a[k] for k in (*CONTEXT, "start_seconds", "end_seconds")} |
                        dict(a_selected_bpm=a_bpm, b_selected_bpm=60*b["selected_group_center_hz"]
                             if b["selected_count"] else None, reference_bpm=ref,
                             b_clusters_for_a_group=b_group["cluster_count"],
                             b_outcome="same_membership" if same else
                             ("selected_different_membership" if b["selected_count"] else b["reason"])))
    return outcomes


def evaluate(directory):
    begin = perf_counter()
    freeze_path = directory / "prediction_freeze.json"
    digest = sha256_file(freeze_path)
    freeze = read_json(freeze_path)
    checked_prediction(directory, freeze)
    verify(read_json(directory / "prior_artifact_hashes.json"))
    require(prior_metadata() == read_json(directory / "prior_artifact_metadata.json"), "prior artifact metadata changed")
    paths = (OUT / "stage10/evaluation_windows.csv", OUT / "stage11_amended/comparison_windows.csv",
             PILOT / "evaluation_01/robustness_windows.csv",
             STAGE13 / "reference_informed/oracle_candidate_analysis.csv")
    refs_before = hashes(paths)
    prediction = directory / "prediction"
    tables = dict(hr=index(rows(prediction / "heart_rate_windows.csv"), ESTIMATE),
                  decisions=list(rows(prediction / "window_decisions.csv")),
                  groups=list(rows(prediction / "frequency_groups.csv.gz")),
                  spectra=list(rows(prediction / "spectra.csv.gz")))
    candidates = list(rows(prediction / "candidate_evidence.csv.gz"))
    picks = list(rows(prediction / "selected_regions.csv"))
    stored = reference_rows()
    evaluated, baseline = evaluate_windows(tables["hr"], stored)
    metric_rows = metrics(evaluated + baseline)
    matched, matched_metrics = matched_comparisons(evaluated)
    candidate_oracle, oracle_rows, reproduction = oracle(candidates, picks, stored)
    tables["near_group_outcomes"] = compare_near_groups(tables["decisions"], tables["groups"], stored)
    results = directory / "reference_informed"
    output_plots = directory / "plots"
    results.mkdir()
    output_plots.mkdir()
    (results / "plots").mkdir()
    for name, items in (
            ("evaluation_windows", evaluated), ("face_roi_descriptive_windows", baseline),
            ("metrics", metric_rows), ("matched_windows", matched), ("matched_metrics", matched_metrics),
            ("candidate_oracle_errors", candidate_oracle), ("oracle_candidate_analysis", oracle_rows),
            ("stage13_1_reproduction", reproduction), ("near_group_outcomes", tables["near_group_outcomes"]),
            ("selected_stage13_1_diagnostics", artifact_diagnostics(picks))):
        write_csv(results / (name + (".csv.gz" if name == "candidate_oracle_errors" else ".csv")), items)
    spatial, spatial_pairs = visual_review(output_plots, tables["hr"], picks,
                                          list(rows(prediction / "redundancy_pairs.csv.gz")))
    write_csv(results / "selected_spatial_diagnostics.csv", spatial)
    write_csv(results / "redundancy_pair_spatial.csv.gz", spatial_pairs)
    plots(output_plots, results / "plots", tables, evaluated, metric_rows, candidates)
    checked_prediction(directory, freeze)
    require(sha256_file(freeze_path) == digest, "prediction freeze changed during evaluation")
    verify(refs_before)
    prior = read_json(directory / "prior_artifact_hashes.json")
    verify(prior)
    require(prior_metadata() == read_json(directory / "prior_artifact_metadata.json"),
            "prior artifact metadata changed during evaluation")
    receipt = read_json(prediction / "prediction_run.json")
    prepared = read_json(directory / "preregistration.json")
    test_counts = [int(re.search(r"Ran (\d+) tests", (directory / f"{name}_results.txt").read_text(encoding="utf8"))[1])
                   for name in ("synthetic", "regression")]
    summary = dict(recordings=[ORIGINAL, PILOT_ID], grids=GRIDS, variants=VARIANTS,
        synthetic_tests=test_counts[0], regression_tests=test_counts[1], prior_hashes_verified=len(prior),
        prediction_freeze_sha256=digest, evaluation_reference_sha256=refs_before,
        stage13_1_reproduced_rows=len(reproduction), preparation_seconds=prepared["preparation_seconds"],
        prediction_seconds=receipt["elapsed_seconds"], prediction_peak_bytes=receipt["process_peak_working_set_bytes"],
        evaluation_seconds=perf_counter() - begin, evaluation_peak_bytes=peak_memory(), metrics=metric_rows)
    report(directory, summary, tables, metric_rows, matched_metrics, oracle_rows, spatial)
    write_json(directory / "stage13_2_summary.json", summary)
    print("Stage 13.2 evaluation completed and prior fingerprints verified", flush=True)
