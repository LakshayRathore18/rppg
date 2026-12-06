"""Render Stage 13.1 figures and summarize cache-only measurements."""

from collections import Counter
import csv
from pathlib import Path
import re
import shutil

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from src import stage13_diagnostics as diag


POLICY = "conditional_nominal_zero_unverified"


def label(window):
    return f'{window["method"].upper()} {window["start_seconds"]:g}–{window["end_seconds"]:g} s'


def save(figure, path):
    figure.savefig(path, dpi=135, bbox_inches="tight")
    plt.close(figure)


def subset(rows, recording, grid):
    return [r for r in rows if (r["recording"], r["grid"]) == (recording, grid)]


def conditional_plots(path, windows, references):
    count = len(windows) // 2
    for scatter in (False, True):
        figure, axes = plt.subplots(2, count, figsize=(3.2 * count, 6.2), layout="constrained")
        for (window, candidates, *_), ax in zip(windows, axes.T.ravel(), strict=True):
            ref = references[(window["window_index"], window["method"])]
            for selected, color, name in ((False, "#677e96", "Unselected"), (True, "#bd4d37", "Selected")):
                samples = [r for r in candidates if r["selected"] == selected and r["candidate_bpm"] is not None]
                if scatter:
                    samples = [r for r in samples if r["quality_q"] is not None and ref is not None]
                    ax.scatter([r["quality_q"] for r in samples],
                               [abs(r["candidate_bpm"] - ref) for r in samples],
                               color=color, s=12, alpha=.55, label=name)
                elif samples:
                    ax.hist([r["candidate_bpm"] for r in samples], bins=np.arange(42, 216, 6),
                            color=color, alpha=.65, label=name)
            if not scatter and ref is not None:
                ax.axvline(ref, color="#25311a", linestyle="--", label="Conditional HR")
                ax.set_xlim(42, 210)
            ax.set(title=label(window), xlabel="Frozen quality Q" if scatter else "Candidate BPM",
                   ylabel="Absolute error (BPM)" if scatter else "Candidates")
            if ax.get_legend_handles_labels()[0]:
                ax.legend(fontsize=7)
        figure.suptitle("Conditional nominal-zero comparison · synchronization unverified")
        save(figure, path / ("quality_vs_error.png" if scatter else "candidate_bpm_distributions.png"))


def selection_plots(path, windows, gates, candidates):
    fig, ax = plt.subplots(figsize=(10, 5), layout="constrained")
    columns = ("eligible", "resolved", "passed_all_candidate_gates", "in_minimum_size_group", "selected")
    for row in windows:
        ax.plot(range(len(columns)), [row[k] for k in columns], "o-",
                alpha=.78, label=label(row))
    ax.set(xticks=range(len(columns)), xticklabels=["Eligible", "Resolved", "Pass all gates", "In valid-size group",
                                                  "Selected"], ylabel="Candidate rows",
           title="Frozen selection funnel")
    ax.legend(fontsize=8, ncols=2)
    save(fig, path / "selection_funnel.png")

    fig, axes = plt.subplots(1, 2, figsize=(13, 5), sharey=True, layout="constrained")
    for method, ax in zip(("pos", "chrom"), axes, strict=True):
        totals = {gate: [sum(r[k] for r in gates if r["method"] == method and r["gate"] == gate)
                         for k in ("failed_independent", "failed_sequential", "exclusive")]
                  for gate in diag.GATES}
        y = np.arange(len(totals))
        for i, (field, color) in enumerate((("Independent", "#758ba1"), ("First failure", "#bd4d37"),
                                            ("Exclusive", "#556b4c"))):
            ax.barh(y + (i - 1) * .22, [v[i] for v in totals.values()], height=.22, label=field, color=color)
        ax.set(yticks=y, yticklabels=[g.replace("_", " ") for g in totals],
               xlabel="Candidate rows", title=method.upper())
        ax.legend(fontsize=8)
    axes[0].invert_yaxis()
    save(fig, path / "gate_rejections.png")

    fig, axes = plt.subplots(1, 2, figsize=(10, 4), layout="constrained")
    for method, ax in zip(("pos", "chrom"), axes, strict=True):
        counts = Counter()
        for state, color in (("candidate_gate_rejected", "#7489a1"), ("passed_unselected", "#798954"),
                             ("selected", "#bd4d37")):
            scores = [r["quality_q"] for r in candidates if r["method"] == method
                      and r["selection_status"] == state and r["quality_q"] is not None]
            counts[state] = len(scores)
            if scores:
                ax.hist(scores, bins=np.linspace(0, 1, 26), density=True, alpha=.55, color=color,
                        label=f'{state.replace("_", " ")} (n={len(scores)})')
        ax.set(xlabel="Frozen quality Q", ylabel="Density", title=method.upper(), xlim=(0, 1))
        ax.legend(fontsize=8)
    save(fig, path / "candidate_quality.png")


def normalized_spectrum(ax, trace, fps, name, color=None):
    freq, psd = diag.spectrum(trace, fps)
    band = (freq >= .7) & (freq <= 3.5)
    if np.any(band):
        ax.plot(freq[band], psd[band] / max(psd[band]), label=name, color=color, alpha=.78)


def trace_plots(path, windows):
    examples = [entry for entry in windows if any(row["selected"] for row in entry[1])]
    for name in ("illumination_spectra", "motion_spectra", "fused_waveforms"):
        plotted = [entry for entry in examples if name != "fused_waveforms" or np.isfinite(entry[3][:, 0]).all()]
        fig, axes = plt.subplots(len(plotted), 1, figsize=(10, 2.45 * len(plotted)),
                                squeeze=False, layout="constrained")
        for entry, ax in zip(plotted, axes[:, 0], strict=True):
            window, candidates, brightness, fused, waves, motion, constituents, fps = entry
            picked = max((r for r in candidates if r["selected"]), key=lambda r: r["quality_q"])
            pid = picked["persistent_id"]
            if name == "fused_waveforms":
                t = np.arange(len(fused)) / fps
                for row in candidates:
                    candidate = row["persistent_id"]
                    if row["retained"]:
                        ax.plot(t, constituents[candidate][:, 1], linewidth=.7, alpha=.4,
                                label=f"Retained {candidate}")
                    elif row["selected"]:
                        trace = waves[candidate]
                        trace = (trace - trace.mean()) / trace.std()
                        ax.plot(t, trace, color="gray", linewidth=.55, alpha=.32, linestyle=":",
                                label=f"Selected {candidate}")
                ax.plot(t, fused[:, 0], color="black", linewidth=1.35, label="Weighted")
                ax.plot(t, fused[:, 1], color="#bd4d37", linewidth=.85, label="Uniform")
                ax.set(xlabel="Seconds from first window sample", ylabel="Normalized value")
            else:
                normalized_spectrum(ax, waves[pid], fps, f"Top selected Q · ID {pid}", "#bd4d37")
                if name == "illumination_spectra":
                    normalized_spectrum(ax, brightness, fps, "Full-frame brightness", "#425974")
                else:
                    for field in ("x", "y", "relative_area", "rgb_step"):
                        normalized_spectrum(ax, motion[pid][field], fps, field.replace("_", " "))
                ax.set(xlabel="Hz", ylabel="Relative in-band PSD", xlim=(.7, 3.5))
            ax.set_title(label(window))
            ax.legend(fontsize=6.5, ncols=4, loc="upper right")
        save(fig, path / f"{name}.png")


def rgb_plot(path, rows):
    fig, axes = plt.subplots(1, 2, figsize=(10, 4), layout="constrained")
    for ax, method in zip(axes, ("pos", "chrom"), strict=True):
        for color, name, test in (
            ("#718aa3", "Unselected", lambda r: not r["selected"] and r["control"] == "superpixel"),
            ("#bd4d37", "Selected", lambda r: r["selected"] and r["control"] == "superpixel"),
            ("#4a6b32", "Conventional crop at matched frequencies", lambda r: r["control"] != "superpixel"),
        ):
            group = [r for r in rows if r["method"] == method and test(r) and r.get("g_relative_target_power") is not None]
            ax.scatter([r["rg_correlation"] for r in group], [r["g_relative_target_power"] for r in group],
                       s=13, color=color, alpha=.5, label=name)
        ax.set(title=method.upper(), xlabel="Detrended R–G correlation", ylabel="Green fraction of local RGB power")
        ax.legend(fontsize=7)
    save(fig, path / "rgb_relationships.png")


def copy_overlays(output):
    source = Path(__file__).resolve().parents[1] / "outputs"
    pilot = source / "stage12/12b_20261203/recording_02/evaluation_01/plots/selected_region_overlays"
    with (pilot / "review.csv").open(encoding="utf-8", newline="") as stream:
        entries = [row for row in csv.DictReader(stream) if row["selected_ids"] != "[]"]
    for grid in ("primary", "secondary"):
        files = [pilot / row["image"] for row in entries if row["grid"] == grid]
        overlay_grid(files, output / "plots" / f"recording_02_{grid}")
    overlay_grid(sorted((source / "stage8/plots").glob("spatial_*.png")),
                 output / "plots/original_recording_primary")


def overlay_grid(files, path):
    fig, axes = plt.subplots(len(files), 1, figsize=(8, 3.3 * len(files)), squeeze=False)
    for ax, file in zip(axes[:, 0], files, strict=True):
        shutil.copyfile(file, path / file.name)
        ax.imshow(plt.imread(file))
        ax.set_axis_off()
    save(fig, path / "existing_spatial_overlays.png")


def create_plots(output, results, reference, plot_data):
    for (recording, grid), windows in plot_data.items():
        path = output / "plots" / f"{recording}_{grid}"
        path.mkdir(parents=True)
        conditional = output / "reference_informed/plots" / f"{recording}_{grid}"
        conditional.mkdir(parents=True)
        references = {(r["window_index"], r["method"]): r["reference_bpm"] for r in
                      subset(reference["frozen_window_comparison"], recording, grid) if r["evaluation_policy"] == POLICY}
        conditional_plots(conditional, windows, references)
        selection_plots(path, subset(results["selection_windows"], recording, grid),
                        subset(results["selection_gate_analysis"], recording, grid),
                        subset(results["candidate_diagnostics"], recording, grid))
        trace_plots(path, windows)
        rgb_plot(path, subset(results["rgb_consistency_diagnostics"], recording, grid))
    copy_overlays(output)


def fmt(value, digits=2):
    return "—" if value is None else f"{value:.{digits}f}"


def median(values):
    numbers = [x for x in values if x is not None]
    return float(np.median(numbers)) if numbers else None


def record_key(row):
    return tuple(row[k] for k in ("recording", "grid", "window_index", "method", "persistent_id"))


def evidence_tables(results, reference):
    oracle = {record_key(row): row for row in reference["candidate_oracle_errors"]}
    all_oracle = reference["oracle_candidate_analysis"]
    rgb = {record_key(row): row for row in results["rgb_consistency_diagnostics"]
           if row["control"] == "superpixel"}
    plots = []
    for recording, grid in dict.fromkeys((r["recording"], r["grid"]) for r in results["selection_windows"]):
        skey = f"{recording}_{grid}"
        selection = subset(results["selection_windows"], recording, grid)
        diagnostics = subset(results["selection_gate_analysis"], recording, grid)
        errors = subset(reference["candidate_oracle_errors"], recording, grid)
        illumination = subset(results["illumination_diagnostics"], recording, grid)
        motion = subset(results["motion_diagnostics"], recording, grid)
        fused = subset(results["fusion_diagnostics"], recording, grid)
        pairs = subset(results["selected_region_pairs"], recording, grid)
        selected_regions = subset(results["spatial_diagnostics"], recording, grid)
        rgb_controls = [r for r in subset(results["rgb_consistency_diagnostics"], recording, grid)
                        if r["control"] != "superpixel"]
        rgb_rows = [rgb[record_key(row)] for row in errors if row["absolute_error_bpm"] is not None]
        tab = []
        for method in ("pos", "chrom"):
            total = [r for r in selection if r["method"] == method]
            abstentions = Counter(r["reason"] for r in total if r["selection_status"] != "selected")
            gates = [(g, sum(r["failed_sequential"] for r in diagnostics if r["gate"] == g and r["method"] == method))
                     for g in diag.GATES]
            top = sorted(gates, key=lambda pair: -pair[1])[:3]
            oracle_rows = [r for r in subset(all_oracle, recording, grid)
                           if r["evaluation_policy"] == POLICY and r["method"] == method]
            by_status = {state: [r for r in oracle_rows if r["selection_subset"] == state]
                         for state in ("all", "selected", "unselected", "candidate_gate_rejected",
                                       "passed_unselected", "retained")}
            near = [r for r in errors if r["method"] == method and r["absolute_error_bpm"] is not None
                    and r["absolute_error_bpm"] <= 5]
            tab.append(dict(method=method, planned=len(total), abstentions=dict(abstentions), top_gates=top,
                            subsets={state: {key: sum(r[key] or 0 for r in rows)
                                             for key in ("eligible", "resolved", "evaluated", "within_3_bpm",
                                                         "within_5_bpm", "within_10_bpm")}
                                     for state, rows in by_status.items()},
                            windows_with_near=sum(r["within_5_bpm"] > 0 for r in by_status["all"]),
                            windows_with_candidates=sum(r["evaluated"] > 0 for r in by_status["all"]),
                            min_near_error=min((r["absolute_error_bpm"] for r in near), default=None),
                            near_overlapping_crop=sum((r["roi_overlap_fraction"] or 0) > 0 for r in near),
                            near_spatial_count=sum(r["roi_overlap_fraction"] is not None for r in near)))
        artifact = []
        for status in (True, False):
            for method in ("pos", "chrom"):
                in_scope = [r for r in illumination if r["selected"] == status and r["method"] == method]
                comparable = [r for r in in_scope if r["leave_one_out_coherence"] is not None]
                coincident = [r for r in comparable if r["leave_one_out_peak_hz"] is not None
                              and abs(r["candidate_bpm"] / 60 - r["leave_one_out_peak_hz"]) <= .1 + 1e-12]
                moving = [r for r in motion if r["selected"] == status and r["method"] == method]
                fields = ("x", "y", "relative_area")
                comparable_motion = [r for r in moving if any(r[f"{f}_coherence"] is not None for f in fields)]
                coupled_motion = [r for r in comparable_motion if any(
                    r[f"{f}_coherence"] is not None and r[f"{f}_coherence"] >= .5 and r[f"{f}_peak_hz"] is not None
                    and abs(r["candidate_bpm"] / 60 - r[f"{f}_peak_hz"]) <= .1 + 1e-12 for f in fields)]
                artifact.append(dict(selected=status, method=method, illumination_n=len(comparable),
                    illumination_coherence_median=median([r["leave_one_out_coherence"] for r in comparable]),
                    illumination_matching_peak=len(coincident),
                    illumination_match_and_coherence=sum(r["leave_one_out_coherence"] >= .5 for r in coincident),
                    motion_n=len(comparable_motion), motion_match_and_coherence=len(coupled_motion)))
        rgb_compare = []
        for group_name, members in (
                ("≤5 BPM", [r for r in rgb_rows if oracle[record_key(r)]["absolute_error_bpm"] <= 5]),
                (">10 BPM", [r for r in rgb_rows if oracle[record_key(r)]["absolute_error_bpm"] > 10]),
                ("ROI at selected frequencies", rgb_controls)):
            for method in ("pos", "chrom"):
                group = [r for r in members if r["method"] == method and r.get("g_relative_target_power") is not None]
                rgb_compare.append(dict(group=group_name, method=method, count=len(group),
                    green_power=median([r["g_relative_target_power"] for r in group]),
                    rg_r=median([r["rg_correlation"] for r in group]),
                    chromatic_common_rms=median([r["chromatic_rms"] / r["common_mode_rms"] for r in group
                                                if r["common_mode_rms"] > 0])))
        valid = [r for r in fused if r["fusion_status"] == "valid"]
        comparisons = subset(reference["fusion_oracle_comparison"], recording, grid)
        by_window = {(r["window_index"], r["method"]): r for r in comparisons}
        improvements = []
        for row in valid:
            e = by_window[(row["window_index"], row["method"])]
            error = e["absolute_error_bpm"]
            selected = [r for r in errors if r["window_index"] == row["window_index"] and r["method"] == row["method"]
                        and r["selected"] and r["absolute_error_bpm"] is not None]
            retained = [r for r in selected if r["retained"]]
            improvements.append(dict(window=row, comparison=e,
                selected_error_median=median([r["absolute_error_bpm"] for r in selected]),
                best_retained_error=min([r["absolute_error_bpm"] for r in retained], default=None),
                group_shift_hz=abs(row["weighted_peak_hz"] - row["stage7_group_center_hz"])
                if row["weighted_peak_hz"] is not None else None))
        plots.append(dict(recording=recording, grid=grid, path=skey, selection=selection, methods=tab,
                          artifact=artifact, rgb=rgb_compare, fusion=improvements,
                          selected_count=len(selected_regions),
                          roi_observed=sum(r["roi_overlap_fraction"] is not None for r in selected_regions),
                          roi_overlapping=sum((r["roi_overlap_fraction"] or 0) > 0 for r in selected_regions),
                          selected_confidence_median=median([r["confidence_mean"] for r in selected_regions]),
                          distant_pairs=sum(r["centroid_distance_px"] >= 100 for r in pairs),
                          distant_correlated_pairs=sum(r["centroid_distance_px"] >= 100 and
                            r["brightness_pearson_detrended"] is not None and r["brightness_pearson_detrended"] >= .5
                            for r in pairs)))
    return plots


def write_report(output, summary, results, reference):
    from stage13_1 import write_csv

    evidence = evidence_tables(results, reference)
    mechanisms = []
    report = [
        "# Stage 13.1 · Temporal superpixel rPPG failure analysis", "",
        "Stage 7 drove every recording_02 POS abstention. CHROM frequently accepted low-frequency groups that "
        "were already far from the conditionally aligned reported HR before fusion. The cached data support "
        "selection and consensus as the first redesign targets. The origin of the shared oscillations remains uncertain.",
        "", "## Scope and measurement", "",
        "The audit covers all eligible candidates in the frozen native populations. The original recording has "
        "one frozen 20 s grid. Recording_02 has separate primary and 1 s-offset secondary grids. The native "
        "population includes every eligible candidate represented in the paired population. Paired selector "
        "outcomes are outside the native accuracy comparison. Reference-free exports use the frozen Stage 6 "
        "features and Stage 7 settings. Spectral error and the 3, 5 and 10 BPM oracle counts use only previously "
        "evaluated, time-weighted reported HR under the unverified nominal-zero assumption. Strict synchronization "
        "has no evaluable HR comparison for either recording. Counts describe overlapping candidate-windows. "
        "Frequency proximity alone gives no evidence of a physiological source.",
        "", "## Candidate availability and selector audit", "",
        "Candidate tests are ordered as in the frozen reason list. The implementation collects all failed reasons. "
        "First-failure attribution builds the sequential funnel. Missing evidence is counted by its availability "
        "test, so numerical threshold denominators exclude unavailable inputs. Geometry and tracking confidence "
        "contribute to the score. Harmonic ambiguity multiplies the score by 0.8. Their inputs have availability "
        "checks, and their values have no additional hard threshold. Passing candidates form overlapping frequency "
        "groups within ±0.10 Hz of an observed center. Selection requires at least two IDs, ranks by sum Q, and "
        "checks disjoint dominance and competing group ambiguity. Even a singleton can compete with the leader.",
    ]
    for item in evidence:
        name, grid, plot = item["recording"], item["grid"], item["path"]
        report.extend(["", f"### {name} · {grid}", "",
                       "| Method | All eligible / resolved | Within 3 / 5 / 10 BPM | Selected eligible / resolved | Selected within 5 | Unselected within 5 | Within 5 rejected by candidate gates | Windows with a ≤5 BPM candidate / evaluable with candidates |",
                       "|---|---:|---:|---:|---:|---:|---:|---:|"])
        for method in item["methods"]:
            totals = method["subsets"]
            all_rows, selected = totals["all"], totals["selected"]
            report.append(f'| {method["method"].upper()} | {all_rows["eligible"]} / {all_rows["resolved"]} | '
                          f'{all_rows["within_3_bpm"]} / {all_rows["within_5_bpm"]} / {all_rows["within_10_bpm"]} | '
                          f'{selected["eligible"]} / {selected["resolved"]} | {selected["within_5_bpm"]} | '
                          f'{totals["unselected"]["within_5_bpm"]} | {totals["candidate_gate_rejected"]["within_5_bpm"]} | '
                          f'{method["windows_with_near"]} / {method["windows_with_candidates"]} |')
        report.extend(["", "| Method | Two largest first-failure counts | ≤5 BPM candidates overlapping crop / with known overlap |",
                       "|---|---|---:|"])
        for method in item["methods"]:
            leading = ", ".join(f'{gate.replace("_", " ")} ({n})' for gate, n in method["top_gates"][:2])
            report.append(f'| {method["method"].upper()} | {leading} | '
                          f'{method["near_overlapping_crop"]} / {method["near_spatial_count"]} |')
        report.extend(["", "| Window | Eligible | Resolved | Pass all candidate gates | Largest group | Selected | Outcome |",
                       "|---|---:|---:|---:|---:|---:|---|"])
        for row in item["selection"]:
            report.append(f'| {label(row)} | {row["eligible"]} | {row["resolved"]} | {row["passed_all_candidate_gates"]}'
                          f' | {row["max_group_size"]} | {row["selected"]} | '
                          f'{(row["reason"] or row["selection_status"]).replace("|", " + ").replace("_", " ")} |')
        report.extend(["", f'[Selection funnel](plots/{plot}/selection_funnel.png) · '
                            f'[Gate statistics](plots/{plot}/gate_rejections.png) · '
                            f'[Candidate quality](plots/{plot}/candidate_quality.png) · '
                            f'[Conditional BPM distributions](reference_informed/plots/{plot}/candidate_bpm_distributions.png) · '
                            f'[Conditional quality and error](reference_informed/plots/{plot}/quality_vs_error.png)'])
    report.extend(["", "The oracle table gives counts and denominators for all, selected, unselected, "
                   "candidate-gate rejected, gate-passing unselected, and retained subsets. The candidate error "
                   "table includes centroids and exact conventional-crop overlap for spatial review. The Stage 7 "
                   "group table records each candidate membership, sum Q, rank, overlap and competitor decision.",
                   "", "## Spatial support, illumination, motion and RGB", "",
                   "Full-frame mean RGB was reconstructed for every cached frame. Persistent-ID pixel counts "
                   "from the numeric maps matched the RGB table exactly, and the cached full-region means covered "
                   "every pixel once. Brightness is the equal-channel mean in decoded RGB units. It includes camera "
                   "response, scene content and potential physiological variation. Leave-one-region-out brightness "
                   "removes the tested region's per-frame area-weighted RGB contribution. Global R–G and B–G use "
                   "window-mean-relative channels. New PSDs use a linearly detrended unpadded Hann periodogram "
                   "with spacing FPS divided by sample count. Forward differences use one fewer sample and align "
                   "to the later frame. Timing and sample counts are exported. Fields remain blank when a trace "
                   "has missing or degenerate support. An isolated missing leading inherited geometry sample "
                   "is trimmed with the corresponding waveform sample.",
                   "", "Zero-lag correlations use linear detrending. Welch magnitude-squared coherence uses "
                   "4 s Hann segments, 50% overlap and linear segment detrending. The reported value is the "
                   "nearest frequency bin to the frozen candidate peak, at about 0.25 Hz resolution, typically "
                   "nine segments per complete window. A descriptive association below requires coherence ≥0.5 "
                   "and a dominant in-band peak within ±0.10 Hz. Counts using this screen have no inferential "
                   "interpretation. A motion hit can come from x, y or relative area. Additional motion channels, "
                   "confidence, flow coverage and RGB steps appear in the candidate-level table.",
                   "", "| Recording / grid | Selected regions overlapping crop / checked | Selected pairs ≥100 px apart | Distant pairs with brightness r ≥0.5 |",
                   "|---|---:|---:|---:|"])
    for item in evidence:
        p = item["path"]
        report.append(f'| {item["recording"]} / {item["grid"]} | {item["roi_overlapping"]} / {item["roi_observed"]} | '
                      f'{item["distant_pairs"]} | {item["distant_correlated_pairs"]} |')
    report.extend(["", "The recording_02 primary [10,30) and secondary [1,21) overlays visibly include backdrop tiles. "
                   "The secondary [41,61) overlay also includes visible backdrop tiles and that window failed fusion. "
                   "Individual outside-crop regions can include the subject, clothing, hair or other scene content. "
                   "The spatial table records midpoint area, centroid, crop overlap, fused correlation and stability. "
                   "The pair table reports four-connected adjacency and exact-frame centroid distance. Single-frame "
                   "overlap and region-level flow summaries provide limited evidence about changing pixel support.",
                   "", "| Recording / grid | Method / selection | LOO coherence median | Brightness peak match | Brightness match + coherence / evaluated | Motion match + coherence / evaluated |",
                   "|---|---|---:|---:|---:|---:|"])
    for item in evidence:
        for row in item["artifact"]:
            name = "selected" if row["selected"] else "unselected"
            report.append(f'| {item["recording"]} / {item["grid"]} | {row["method"].upper()} / {name} | '
                          f'{fmt(row["illumination_coherence_median"])} | {row["illumination_matching_peak"]} | '
                          f'{row["illumination_match_and_coherence"]} / {row["illumination_n"]} | '
                          f'{row["motion_match_and_coherence"]} / {row["motion_n"]} |')
    report.extend(["", "Brightness associations with distant regions are consistent with shared variation. "
                   "A full-frame average can dilute local or opposing variations, and shared intensity can also "
                   "contain physiology. Region-level motion can coincide with false spectral peaks, although "
                   "the caches provide no per-pixel correspondence test. These measurements cannot establish a "
                   "dominant causal role for either illumination or motion.",
                   "", "RGB features use window-relative channel fluctuations, the channel mean as common mode, "
                   "and residual chromatic variation. The table compares the relative green share of RGB power "
                   "within ±0.10 Hz of each candidate peak, detrended R–G correlation, and chromatic to common RMS. "
                   "The crop control uses identical features at each selected candidate frequency. Phase is measured "
                   "from the Hann Fourier cross product at the nearest full-window bin. The same-region POS–CHROM "
                   "peak difference is available when both methods resolve. The near and far groups are oracle "
                   "bins, with differing peak frequencies and spatial mixes. Overlap in the distributions and "
                   "these confounds leave channel relationships exploratory.",
                   "", "| Recording / grid | Method / comparison | Rows | Green power share | R–G correlation | Chromatic / common RMS |",
                   "|---|---|---:|---:|---:|---:|"])
    for item in evidence:
        for row in item["rgb"]:
            report.append(f'| {item["recording"]} / {item["grid"]} | {row["method"].upper()} / {row["group"]} | '
                          f'{row["count"]} | {fmt(row["green_power"])} | {fmt(row["rg_r"])} | {fmt(row["chromatic_common_rms"])} |')
        path = item["path"]
        report.extend(["", f'[Exact-frame overlays](plots/{path}/existing_spatial_overlays.png) · '
                            f'[Brightness spectra](plots/{path}/illumination_spectra.png) · '
                            f'[Motion spectra](plots/{path}/motion_spectra.png) · [RGB relationships](plots/{path}/rgb_relationships.png)', ""])
        if item is not evidence[-1]:
            report.extend(["| Recording / grid | Method / comparison | Rows | Green power share | R–G correlation | Chromatic / common RMS |",
                           "|---|---|---:|---:|---:|---:|"])
    report.extend(["", "## Fusion outcomes", "",
                   "The check reconstructs saved weighted and uniform waveforms from retained signed constituents. "
                   "The unaligned waveform is the saved all-selected diagnostic when available. Each candidate "
                   "row reports fused correlation, retention, polarity and final weight. The fusion table preserves "
                   "effective contributor count, cancellation, coherence, and spectral concentration. Weighted "
                   "and uniform diagnostic peaks use the same periodogram, and the report uses the historical "
                   "Stage 9 prediction for weighted error.",
                   "", "| Recording / grid | Window | Retained / selected | Effective count | Negative signs | Cancellation | Group BPM → fused diagnostic BPM | Frozen fused error | Selected median error | Best retained error | Uniform diagnostic error |",
                   "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"])
    for item in evidence:
        for entry in item["fusion"]:
            r, comparison = entry["window"], entry["comparison"]
            report.append(f'| {item["recording"]} / {item["grid"]} | {label(r)} | {r["retained_count"]} / '
                          f'{r["selected_count"]} | {fmt(r["effective_region_count"])} | {r["negative_polarity_retained"]} | '
                          f'{fmt(r["cancellation_ratio"])} | {fmt(60*r["stage7_group_center_hz"])} → '
                          f'{fmt(60*r["weighted_peak_hz"] if r["weighted_peak_hz"] else None)} | '
                          f'{fmt(comparison["absolute_error_bpm"])} | {fmt(entry["selected_error_median"])} | '
                          f'{fmt(entry["best_retained_error"])} | {fmt(comparison["uniform_diagnostic_absolute_error_bpm"])} |')
    report.extend(["", "Fusion can reinforce the Stage 7 group frequency. A sharper spectrum or improved "
                   "zero-lag alignment is compatible with a large conditional error. Within-window differences "
                   "in the table show when weighting changed the error versus typical selected candidates and the "
                   "best available retained candidate. The recording_02 secondary [41,61) CHROM window retained "
                   "one region, below the frozen minimum of two.",
                   "", " · ".join(f'[{item["recording"]} {item["grid"]}](plots/{item["path"]}/fused_waveforms.png)'
                                   for item in evidence), "", "## Ranked failure mechanisms and Version 2 priorities", ""])
    for item in evidence:
        pos, chrom = item["methods"]
        oracle_count = pos["subsets"]["all"]["within_5_bpm"]
        rejected = pos["subsets"]["candidate_gate_rejected"]["within_5_bpm"]
        chrom_fusion = [entry for entry in item["fusion"] if entry["window"]["method"] == "chrom"]
        group_matches = sum(entry["group_shift_hz"] is not None and entry["group_shift_hz"] <= .10 + 1e-12
                            for entry in chrom_fusion)
        pos_top = pos["top_gates"][0]
        ranked = [
            ("POS evidence gates and frequency consensus", "direct",
             f'{rejected}/{oracle_count} POS candidates within 5 BPM failed an evidence gate. '
             f'{pos_top[0].replace("_", " ")} was the leading first failure ({pos_top[1]} rows). '
             f'Window decisions were {pos["abstentions"]}.'),
            ("CHROM group choice and fusion", "direct with conditional HR",
             f'{group_matches}/{len(chrom_fusion)} valid CHROM fused windows stayed within 0.10 Hz of the '
             f'Stage 7 group center. {chrom["subsets"]["unselected"]["within_5_bpm"]} unselected CHROM '
             f'candidate-windows were within 5 BPM. {item["roi_overlapping"]}/{item["roi_observed"]} '
             'selected candidate regions with a known midpoint crop had any overlap.'),
            ("Shared brightness and region motion", "observational",
             'The coherence and peak-match table quantifies illumination and motion associations. '
             'The cached observations cannot establish their causal contribution.'),
            ("RGB discrimination and tracking prerequisite", "exploratory",
             'RGB relationships are descriptive. Full-window eligible tracks already contain frequency-near POS candidates. '
             'The available evidence gives no basis to require a tracking redesign before selection research.'),
        ]
        for rank, (mechanism, strength, finding) in enumerate(ranked, 1):
            mechanisms.append(dict(recording=item["recording"], grid=item["grid"], rank=rank,
                                   mechanism=mechanism, evidence_strength=strength, finding=finding))
        report.extend([f'### {item["recording"]} · {item["grid"]}', ""] +
                      [f'{rank}. **{mechanism}.** {finding}'
                       for rank, (mechanism, strength, finding) in enumerate(ranked, 1)] + [""])
    report.extend([
        "Prioritize reference-free discrimination of repeatable candidate peaks and stronger tests of whether "
        "frequency consensus comes from independent spatial support. Examine periodicity and half-window "
        "stability jointly with group size before considering threshold changes. Next, test whether common-mode "
        "brightness, motion coherence and RGB phase provide complementary evidence on separately authorized data "
        "with documented synchronization. Compare fusion only after tracing which frequency group it receives. "
        "Track coverage and support stability as parallel diagnostics.",
        "", "## Verification and reproducibility", "",
        f'{summary["verified_input_count"]} input and prior-artifact SHA-256 fingerprints matched before and after '
        f'processing. {summary["verified_historical_hash_count"]} also matched historical freeze entries. '
        'The audit checked unique recording, grid, method, region and window joins, both saved clocks, '
        'eligibility and score keys, Stage 7 selections, fusion arithmetic and full-frame RGB partition coverage. '
        'All historical prediction files covered by the manifest remained byte-identical. Only the original '
        'recording and recording_02 caches were accessed. The analysis used saved images and label maps with '
        'zero video decoding, SLIC, optical flow or tracking calls.',
        "", f'Elapsed before report export was {summary["elapsed_seconds"]:.1f} s. Analysis process peak resident '
        f'memory was {summary["process_peak_working_set_bytes"] / 2**20:.1f} MiB. The memory figure covers '
        'the analysis process. The regression suite ran in a separate process.',
        "", "[Regression results](test_results.txt) · [Input fingerprints](input_hashes.json) · "
        "[Selection gates](selection_gate_analysis.csv) · [Candidate diagnostics](candidate_diagnostics.csv) · "
        "[Oracle counts](reference_informed/oracle_candidate_analysis.csv) · [Failure mechanisms](failure_mechanisms.csv)",
        "", "Reproduce from the project directory with a fresh output folder.", "",
        "```powershell", "..\\.venv-cuda\\Scripts\\python.exe -B stage13_1.py --output outputs/stage13_1_reproduction",
        "```",
    ])
    match = re.search(r"Ran (\d+) tests", (output / "test_results.txt").read_text(encoding="utf-8"))
    summary["tests_passed"] = int(match[1]) if match else None
    summary["table_rows"]["failure_mechanisms"] = len(mechanisms)
    write_csv(output / "failure_mechanisms.csv", mechanisms)
    for item in evidence:
        fig, ax = plt.subplots(figsize=(9, 3.3), layout="constrained")
        labels = [m["method"].upper() for m in item["methods"]]
        x = np.arange(len(labels))
        for offset, field, text, color in ((-.2, "all", "All eligible", "#718aa3"),
                                           (0, "unselected", "Unselected", "#935a4c"),
                                           (.2, "selected", "Selected", "#58704c")):
            ax.bar(x + offset, [m["subsets"][field]["within_5_bpm"] for m in item["methods"]],
                   .19, label=text, color=color)
        ax.set(xticks=x, xticklabels=labels, ylabel="Candidate-windows within 5 BPM",
               title=f'{item["recording"]} · {item["grid"]} · Conditional nominal zero')
        ax.legend()
        save(fig, output / "reference_informed/plots" / item["path"] / "failure_summary.png")
    (output / "stage13_1_verification_report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
