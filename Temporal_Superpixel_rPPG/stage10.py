"""Evaluate frozen Stage 9 predictions against the original supplied reference."""

import argparse
from collections import Counter
import json
from math import isclose, isfinite
from pathlib import Path
import re
import subprocess
import sys
from time import perf_counter

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from src.evaluation import ASSUMPTION, POLICIES, compare, evaluate_rows, reference_windows, summarize
from src.ground_truth_loader import load_ground_truth
from src.heart_rate import FUSION_ABSTENTIONS, paired_comparison
from src.label_storage import sha256_file
from stage7 import read_json, write_csv, write_json
from stage8 import METHODS, POPULATIONS, WINDOW_KEY, index_rows, key, read_csv
from stage9 import COLORS, load_stage8


MAX_REFERENCE_GAP_SECONDS = .25
ASSUMPTION_TEXT = ("Reference seconds and video seconds share a nominal zero origin. "
                   "Physical synchronization and same-subject provenance are unverified.")
STAGE9_FILENAMES = ("stage9_config.json", "heart_rate_windows.csv", "heart_rate_paired_comparison.csv")


def frozen_stage9_files(directory, manifest):
    files = {}
    for name in STAGE9_FILENAMES:
        matches = [item for item in manifest["output_sha256"] if Path(item).name == name]
        if len(matches) != 1:
            raise ValueError(f"Expected one Stage 9 manifest artifact named {name}")
        item = matches[0]
        path = (directory / item).resolve()
        digest = manifest["output_sha256"][item]
        if (not path.is_relative_to(directory.resolve()) or digest != manifest["primary_freeze_sha256"].get(item)
                or sha256_file(path) != digest):
            raise ValueError(f"Stage 9 input is outside the directory, changed, or unfrozen: {name}")
        files[name] = (path, digest)
    return files


def validate_handoff(predictions, decisions, windows, config, waveform_digest):
    pred = index_rows(predictions, WINDOW_KEY)
    if pred.keys() != decisions.keys():
        raise ValueError("Stage 9 predictions do not match the Stage 8 window/grid keys")
    by_index = {w.index: w for w in windows}
    for identity, row in pred.items():
        prior = decisions[identity]
        for field, expected in prior.items():
            actual = json.loads(row[field]) if isinstance(expected, list) else row[field]
            if actual != expected:
                raise ValueError(f"Stage 8/9 frozen field mismatch at {identity}: {field}")
        w = by_index[identity[0]]
        spacing = config.fps / w.count
        if (row["waveform_sha256"] != waveform_digest
                or row["center_seconds"] != (w.start + w.end) / 2
                or row["frequency_resolution_hz"] != spacing or row["bpm_resolution"] != 60 * spacing):
            raise ValueError(f"Stage 9 waveform provenance or grid mismatch at {identity}")
        status = row["estimate_status"]
        bpm, peak = row["candidate_bpm"], row["peak_hz"]
        if status == "valid_estimate":
            if (prior["fusion_status"] != "valid" or row["valid_samples"] != w.count or row["estimate_reason"]
                    or bpm is None or peak is None or not isfinite(bpm) or not isfinite(peak)
                    or not config.low_hz < peak < config.high_hz or bpm != 60 * peak
                    or not isclose(peak / spacing, round(peak / spacing), rel_tol=0, abs_tol=1e-12)):
                raise ValueError(f"Invalid stored Stage 9 estimate at {identity}")
        elif (bpm is not None or peak is not None or not row["estimate_reason"]
              or status != FUSION_ABSTENTIONS.get(prior["fusion_status"], "unresolved_spectrum")
              or (prior["fusion_status"] != "valid" and row["estimate_reason"] != prior["fusion_reason"])):
            raise ValueError(f"Stage 9 abstention or missing values disagree at {identity}")
    return pred


def load_handoff(args):
    paths, hashes, stage8, spectral, windows, dropped, _, clock, decisions, grouped, _, _ = load_stage8(args.stage8)
    stage9_path = (args.stage9 / "heart_rate_summary.json").resolve()
    stage9 = read_json(stage9_path)
    files = frozen_stage9_files(args.stage9, stage9)
    stage9_policy = read_json(files["stage9_config.json"][0])
    stage9_upstream = {Path(name).name: digest for name, digest in stage9["input_sha256"].items()}
    if (stage9["stage"] != 9 or stage9["source"] != stage8["source"] or stage9["fps"] != spectral.fps
            or stage9["source_counts"] != stage8["input_counts"] or stage9_policy != stage9["configuration"]
            or stage9_policy["windows"] != read_json(paths["stage8_config.json"])["windows"]
            or stage9_policy["spectral_config"] != read_json(paths["stage8_config.json"])["spectral_diagnostics"]
            or set(stage9_upstream) != {p.name for p in hashes}
            or any(stage9_upstream[p.name] != digest for p, digest in hashes.items())):
        raise ValueError("Stage 9 provenance does not match the supplied frozen Stage 8 artifacts")
    predictions = read_csv(files["heart_rate_windows.csv"][0])
    validate_handoff(predictions, decisions, windows, spectral, hashes[paths["fused_window_signals.csv.gz"]])
    common_ids = stage9_policy["common_window_indices"]
    common = [w for w in windows if w.index in common_ids]
    paired = paired_comparison(windows, predictions, common_ids)
    if (paired != read_csv(files["heart_rate_paired_comparison.csv"][0]) or paired != stage9["paired_comparison"]
            or stage9["window_statuses"]["resolved_rows"] != sum(r["candidate_bpm"] is not None for r in predictions)
            or stage9["window_statuses"]["window_rows"] != len(predictions)):
        raise ValueError("Stage 9 saved paired comparisons or decision counts disagree with the window table")
    hashes.update(dict(files.values()))
    hashes[stage9_path] = sha256_file(stage9_path)
    return hashes, stage8, stage9, windows, common, dropped, clock, predictions, grouped


def stage1_identity(args, stage8, clock):
    metadata_path = (args.stage1 / "metadata_summary.json").resolve()
    report_path = (args.stage1 / "stage1_verification_report.md").resolve()
    metadata = read_json(metadata_path)
    first = metadata["video"]
    timestamps = [clock[i][0] for i in sorted(clock)]
    if (metadata["stage"] != 1 or first["frame_count_decoded"] != len(clock)
            or first["fps_metadata"] != stage8["fps"] or first["decoder_timestamps_seconds"] != timestamps
            or first["timestamps_seconds"] != timestamps
            or first["first_to_last_timestamp_span_seconds"] != timestamps[-1] - timestamps[0]):
        raise ValueError("Stage 1 video counts or exact decoder clock disagree with the saved Stage 8 timeline")
    recorded_reference = Path(metadata["ground_truth"]["path"]).resolve()
    reference_path = args.ground_truth.resolve()
    integrity = metadata["input_integrity"]
    prior_before = {Path(name).resolve(): digest for name, digest in integrity["before"].items()}
    prior_after = {Path(name).resolve(): digest for name, digest in integrity["after"].items()}
    digest = sha256_file(reference_path)
    if (integrity["algorithm"] != "SHA256" or not integrity["unchanged"] or prior_before != prior_after
            or prior_before.get(recorded_reference) != digest):
        raise ValueError("Reference SHA-256 does not match the original Stage 1 reference")
    provenance = {"path": reference_path.as_posix(), "stage1_path": recorded_reference.as_posix(),
                  "same_path": reference_path == recorded_reference, "sha256_matches_stage1": True,
                  "same_subject_and_recording": "assumed_from_supplied_pair_unverified"}
    hashes = {reference_path: digest, metadata_path: sha256_file(metadata_path), report_path: sha256_file(report_path)}
    return metadata, provenance, hashes


def audit_reference(reference, loaded, metadata, provenance, clock, duplicates):
    recorded = metadata["ground_truth"]
    counts = loaded["sample_counts"]
    values = reference["timestamps"]
    decoder, nominal = np.array([clock[frame] for frame in sorted(clock)]).T
    if (loaded["format"] != recorded["format"] or "timestamps (s)" not in recorded["format"]
            or loaded["row_count"] != 3 or counts != recorded["sample_counts"]
            or values[0] != 0 or decoder[0] != 0 or nominal[0] != 0
            or (values[0], values[-1]) != (recorded["timestamp_start_seconds"], recorded["timestamp_end_seconds"])):
        raise ValueError("Reference structure, timestamp units or bounds disagree with Stage 1")
    diagnostics = {}
    if len(values) == len(clock):
        for name, video_clock in (("decoder", decoder), ("nominal", nominal)):
            offsets = values - video_clock
            largest = int(np.argmax(abs(offsets)))
            diagnostics[name] = dict(min_seconds=float(offsets.min()), max_seconds=float(offsets.max()),
                                     mean_seconds=float(offsets.mean()), max_absolute_seconds=float(abs(offsets[largest])),
                                     max_absolute_sample_index=largest)
    decoder_span, nominal_span = float(decoder[-1] - decoder[0]), float(nominal[-1] - nominal[0])
    reference_span = loaded["duration_first_to_last_seconds"]
    return loaded | {
        "file_identity": provenance, "timestamp_units": "seconds per supplied format and Stage 1 metadata",
        "alignment_assumption": ASSUMPTION, "same_index_clock_diagnostic_only": diagnostics,
        "decoder_span_seconds": decoder_span, "nominal_span_seconds": nominal_span,
        "decoder_span_minus_reference_seconds": decoder_span - reference_span,
        "nominal_span_minus_reference_seconds": nominal_span - reference_span,
        "duplicates_in_derived_hr": duplicates, "raw_measurements_preserved": True,
    }


def metric_rows(evaluated, common, matched):
    rows = []
    common_keys = {w.index for w in common}
    for method in METHODS:
        native = [r for r in evaluated if (r["method"], r["population"]) == (method, "native")]
        for scope, sample in (("all_planned", native), ("common_planned", [
                r for r in native if r["window_index"] in common_keys])):
            rows.append(dict(method=method, population="native", scope=scope) | summarize(sample))
        paired = [r for r in evaluated if (r["method"], r["population"]) == (method, "paired")]
        eligible = [r for r in paired if r["window_index"] in common_keys]
        count = summarize(eligible)
        matched_only = summarize(matched[method])
        # Keep method-specific coverage alongside the stricter matched error denominator.
        for field in ("evaluable_windows", "mae_bpm", "rmse_bpm", "signed_bias_bpm"):
            count[field] = matched_only[field]
        rows.append(dict(method=method, population="paired", scope="matched_common") | count)
    return rows


def plot_hr(folder, windows, refs, evaluated):
    fig, axes = plt.subplots(2, 1, figsize=(10, 6.8), sharex=True, sharey=True, layout="constrained")
    x = range(len(windows))
    labels = [f"[{w.start:g}, {w.end:g}) s" for w in windows]
    for ax, population in zip(axes, POPULATIONS, strict=True):
        ref = [refs[w.index, POLICIES[0]]["reference_bpm"] for w in windows]
        ax.scatter(x, ref, marker="D", color=".15", label="Time-weighted reported HR", zorder=3, s=47)
        for offset, method in zip((-.17, .17), METHODS, strict=True):
            for i, w in enumerate(windows):
                result = next(r for r in evaluated if key(r) == (w.index, method, population))
                bpm = result["predicted_bpm"]
                if bpm is not None:
                    ax.scatter(i + offset, bpm, color=COLORS[method], s=58, zorder=3)
                    ax.annotate(f"{bpm:.2f}", (i+offset, bpm), xytext=(0, 6), textcoords="offset points",
                                ha="center", color=COLORS[method], fontsize=8)
                else:
                    status = "Hann" if result["estimate_status"] == "algorithmically_unavailable" else "abstained"
                    ax.text(i + offset, .055, f"{method.upper()}\n{status}", transform=ax.get_xaxis_transform(),
                            color=COLORS[method], ha="center", fontsize=8)
            ax.scatter([], [], color=COLORS[method], label=method.upper(), s=47)
        ax.set(title=population.title(), ylabel="BPM", xlim=(-.46, len(windows)-.54))
        ax.grid(alpha=.2)
    axes[0].legend(ncol=3, fontsize=8, loc="upper right")
    axes[-1].set(xticks=x, xticklabels=labels, xlabel="Planned 20-second window")
    low, high = axes[0].get_ylim()
    axes[0].set_ylim(low - 9, high + 13)
    fig.savefig(folder / "hr_comparison.png", dpi=150)
    plt.close(fig)


def plot_errors(folder, windows, evaluated, matched):
    fig, axes = plt.subplots(1, 2, figsize=(11, 4), sharey=True, layout="constrained")
    eligible = {key(row) for rows in matched.values() for row in rows}
    for ax, population in zip(axes, POPULATIONS, strict=True):
        grid = [w.index for w in windows]
        for offset, method in zip((-.15, .15), METHODS, strict=True):
            values = [r for r in evaluated if (r["method"], r["population"]) == (method, population)
                      and r["evaluable"] and (population == "native" or key(r) in eligible)]
            ax.bar([r["window_index"] + offset for r in values], [r["absolute_error_bpm"] for r in values],
                   width=.27, color=COLORS[method], label=method.upper())
        ax.set(title="Native coverage" if population == "native" else "Matched paired windows",
               xlim=(-.46, len(grid)-.54), xticks=grid,
               xticklabels=[f"{w.start:g}–{w.end:g} s" for w in windows])
        ax.grid(axis="y", alpha=.2)
        ax.legend()
    axes[0].set_ylabel("Absolute error (BPM)")
    fig.savefig(folder / "absolute_error.png", dpi=150)
    plt.close(fig)


def plot_coverage(folder, metrics):
    fig, ax = plt.subplots(figsize=(11, 4), layout="constrained")
    x = np.arange(len(metrics))
    for name, offset, color, label in (
        ("planned_windows", -.27, "#d6dbe3", "Planned"),
        ("reference_available", -.09, "#6e818f", "Reference available"),
        ("prediction_available", .09, "#7853a3", "Prediction available"),
        ("evaluable_windows", .27, "#246660", "Evaluable"),
    ):
        ax.bar(x + offset, [r[name] for r in metrics], width=.16, color=color, label=label)
    ax.set(xticks=x, xticklabels=[f"{r['method'].upper()} {r['population']}\n{r['scope'].replace('_', ' ')}"
                                for r in metrics], yticks=range(4), ylabel="Windows")
    ax.grid(axis="y", alpha=.2)
    ax.legend(ncol=4, loc="upper center", bbox_to_anchor=(.5, 1.13), fontsize=8)
    fig.savefig(folder / "coverage.png", dpi=150)
    plt.close(fig)


def plot_waveforms(folder, evaluated, grouped, reference):
    available = [r for r in evaluated if r["population"] == "native" and r["valid_samples"] > 0]
    if not available:
        return
    fig, axes = plt.subplots(len(available), 1, figsize=(12, 2.6 * len(available)), squeeze=False,
                             layout="constrained")
    for row, ax in zip(available, axes[:, 0], strict=True):
        saved = grouped[key(row)]
        video_t = [r["decoder_timestamp_seconds"] for r in saved]
        video = np.array([r["primary_value"] for r in saved], dtype=float)
        raw_times = reference["timestamps"]
        inside = (raw_times >= row["start_seconds"]) & (raw_times < row["end_seconds"])
        ppg_t, ppg = raw_times[inside], reference["ppg"][inside]
        if video.std() > 0:
            ax.plot(video_t, (video - video.mean()) / video.std(), color=COLORS[row["method"]],
                    lw=.85, label="Stage 8 fused")
        finite = np.isfinite(ppg)
        good_values = ppg[finite]
        if len(good_values) and good_values.std() > 0:
            standardized = (ppg - good_values.mean()) / good_values.std()
            breaks = np.flatnonzero(np.diff(ppg_t) > MAX_REFERENCE_GAP_SECONDS) + 1
            for i, (times, values) in enumerate(zip(np.split(ppg_t, breaks), np.split(standardized, breaks), strict=True)):
                ax.plot(times, values, color=".2", alpha=.75, lw=.75, label="Raw reference PPG" if i == 0 else None)
        ax.set(title=f"{row['method'].upper()} · [{row['start_seconds']:g}, {row['end_seconds']:g}) s",
               ylabel="Within-trace z score", xlim=(row["start_seconds"], row["end_seconds"]))
        ax.grid(alpha=.2)
        ax.legend(loc="upper right", fontsize=8)
    axes[-1, 0].set_xlabel("Time under the shared-zero assumption (s)")
    fig.suptitle("Waveform inspection · timing and relative polarity are unverified")
    fig.savefig(folder / "waveform_diagnostic.png", dpi=145)
    plt.close(fig)


def validate_exports(folder, evaluated, metrics, paired, refs, sensitivity):
    schemas = (
        ("evaluation_windows.csv", evaluated, WINDOW_KEY),
        ("evaluation_metrics.csv", metrics, ("method", "population", "scope")),
        ("paired_comparison.csv", paired, ("window_index", "population")),
        ("reference_windows.csv", refs, ("window_index", "policy")),
        ("alignment_sensitivity.csv", sensitivity, (*WINDOW_KEY, "alternate_policy")),
    )
    for file, expected, fields in schemas:
        observed = index_rows(read_csv(folder / file), fields)
        desired = index_rows(expected, fields)
        if len(observed) != len(expected) or observed.keys() != desired.keys():
            raise RuntimeError(f"Saved evaluation keys disagree in {file}")
        for identity, row in observed.items():
            for field, value in desired[identity].items():
                if row[field] != value and not (value == "" and row[field] is None):
                    raise RuntimeError(f"Saved evaluation mismatch in {file}, {identity}, {field}")


def write_report(folder, manifest, timing, refs, evaluation, metrics, paired):
    def show(value, digits=3):
        return "—" if value is None else f"{value:.{digits}f}"

    lines = [
        "# Stage 10 reference evaluation", "",
        "This evaluation uses one recording and the frozen Stage 8 and Stage 9 outputs. "
        "The reference SHA-256 matches the file recorded in Stage 1.", "",
        f"**Assumption A.** {ASSUMPTION_TEXT} No offset or drift correction was fitted. All BPM errors are "
        "conditional on this assumption and use mean reported HR as the comparison target.", "",
        "## Timing and reference construction", "",
        f"The original three rows contain {timing['sample_counts']['timestamps']:,} samples each. "
        f"Reference time spans {timing['timestamp_start_seconds']:.3f}–{timing['timestamp_end_seconds']:.3f} s. "
        f"The video decoder span is {timing['decoder_span_seconds']:.7f} s and the nominal span is "
        f"{timing['nominal_span_seconds']:.7f} s. The reference span exceeds the nominal span by "
        f"{-1000 * timing['nominal_span_minus_reference_seconds']:.3f} ms.",
        "", f"The largest raw reference interval was {timing['sampling_interval_seconds']['maximum']:.3f} s. "
        f"The median interval was {timing['sampling_interval_seconds']['median']:.3f} s. "
        f"Duplicate-time interval count was {timing['zero_length_interval_count']}. "
        f"Same-index reference versus nominal-clock timestamp differences had a maximum absolute value of "
        f"{1000 * timing['same_index_clock_diagnostic_only']['nominal']['max_absolute_seconds']:.3f} ms. "
        "These offsets are timing diagnostics.", "",
        f"Whole-record reported HR ranged from {timing['heart_rate_bpm']['minimum']:.0f} to "
        f"{timing['heart_rate_bpm']['maximum']:.0f} BPM, with a sample mean of "
        f"{timing['heart_rate_bpm']['mean']:.4f} BPM. There were "
        f"{sum(v['nonfinite'] for v in timing['nonfinite_values'].values())} nonfinite values across the three rows.", "",
    ]
    for duplicate in timing["duplicates_in_derived_hr"]:
        lines.append(f"- At {duplicate['timestamp_seconds']:.3f} s, observations "
                     f"{', '.join(map(str, duplicate['raw_sample_indices']))} (zero-based) reported "
                     f"{', '.join(map(str, duplicate['raw_hr_bpm']))} BPM. The derived HR value is "
                     f"{show(duplicate['derived_mean_hr_bpm'])} BPM. Original observations were preserved.")
    lines.extend(["", "The primary policy averages exact duplicate HR observations in a derived series, "
                  "interpolates the exact window boundary values, and integrates the piecewise-linear HR curve. "
                  "An interpolated boundary is a limit of integration. The raw sample count uses half-open "
                  "membership. Unsupported boundaries or a supporting interval over 0.25 s prevent "
                  "primary evaluation. A1 averages original finite timestamp-selected samples and retains "
                  "duplicates. A2 averages the same-index samples under an unverified index-pairing hypothesis.", "",
                  "| Window (s) | Raw / unique reference samples | Largest supporting gap (s) | A weighted BPM | A1 BPM (Δ vs A) | A2 BPM (Δ vs A) |",
                  "|---|---:|---:|---:|---:|---:|"])
    for index in sorted({r["window_index"] for r in refs}):
        primary, a1, a2 = (next(row for row in refs if row["window_index"] == index and row["policy"] == policy)
                           for policy in POLICIES)
        target = primary["reference_bpm"]
        alternatives = []
        for alternate in (a1, a2):
            v = alternate["reference_bpm"]
            alternatives.append(f"{show(v)} ({v-target:+.3f})" if None not in (v, target) else show(v))
        lines.append(f"| {primary['start_seconds']:g}–{primary['end_seconds']:g} | "
                     f"{primary['raw_timestamp_sample_count']} / {primary['unique_timestamp_sample_count']} | "
                     f"{show(primary['max_support_gap_seconds'])} | {show(target)} | {' | '.join(alternatives)} |")
    lines.extend(["", "## Window errors under Assumption A", "",
                  "| Window (s) | Method | Population | Prediction BPM | Reference BPM | Signed error BPM | Absolute error BPM | Status or reason |",
                  "|---|---|---|---:|---:|---:|---:|---|"])
    for r in evaluation:
        reason = (r["estimate_reason"] or r["reference_reason"] or "evaluable").replace("|", " + ")
        lines.append(f"| {r['start_seconds']:g}–{r['end_seconds']:g} | {r['method'].upper()} | {r['population']} | "
                     f"{show(r['predicted_bpm'])} | {show(r['reference_primary_bpm'])} | {show(r['signed_error_bpm'])} | "
                     f"{show(r['absolute_error_bpm'])} | {reason} |")
    lines.extend(["", "| Method | Scope | Predictions / planned | Reference / planned | Error n | MAE | RMSE | Bias |",
                  "|---|---|---:|---:|---:|---:|---:|---:|"])
    for r in metrics:
        planned = r["planned_windows"]
        lines.append(f"| {r['method'].upper()} | {r['population']} {r['scope'].replace('_', ' ')} | "
                     f"{r['prediction_available']} / {planned} | {r['reference_available']} / {planned} | "
                     f"{r['evaluable_windows']} | {show(r['mae_bpm'])} | {show(r['rmse_bpm'])} | "
                     f"{show(r['signed_bias_bpm'])} |")
    lines.extend(["", "Bias is prediction minus reference. Error summaries with one evaluable window have "
                  "MAE and RMSE equal to the absolute error for that window. The two native POS windows and the "
                  "single native CHROM window represent different coverage. Each paired metric uses the same "
                  "matched rows. The dataset is insufficient for HR correlation, significance tests, "
                  "confidence intervals, or limits of agreement.", "",
                  "## Matched comparison", ""])
    for r in paired:
        label = f"[{r['start_seconds']:g},{r['end_seconds']:g}) s"
        if r["matched_evaluable"]:
            lines.append(f"- {label} used a {show(r['reference_primary_bpm'])} BPM reference. POS signed error "
                         f"was {show(r['pos_signed_error_bpm'])} BPM and CHROM signed error was "
                         f"{show(r['chrom_signed_error_bpm'])} BPM. The difference in absolute errors "
                         f"(POS minus CHROM) was {show(r['pos_minus_chrom_absolute_error_bpm'])} BPM.")
        else:
            lines.append(f"- {label} was unevaluable. POS status was `{r['pos_estimate_status']}`, "
                         f"CHROM status was `{r['chrom_estimate_status']}`, and reference status was "
                         f"`{r['reference_status']}`.")
    lines.extend(["", "The first window has native POS coverage. CHROM's Hann endpoint leaves its first "
                  "window and the corresponding paired experiment unavailable. The Stage 7 abstentions in "
                  f"the middle window are preserved. The final {manifest['trailing_video']['frames']} video frames "
                  "lie outside the planned 20-second grid. "
                  "Identical native and paired rows are duplicate views of the same observations.", "",
                  "## Waveforms and interpretation", "",
                  "The waveform figure overlays each valid native window with original PPG observations on their "
                  "respective timestamps under Assumption A. Each trace is standardized independently for "
                  "display. Relative polarity is unknown. Waveform correlation, waveform RMSE, reference-based SNR, "
                  "the optional reference PPG frequency estimate and uniform-weight error comparisons were omitted. "
                  "The reference PPG was used for the display only.", "",
                  "The Stage 8 label map made the retained CHROM regions look like background. Shared background "
                  "motion or lighting is a possible explanation for that window's discrepancy. Tissue identity, "
                  "tracking drift and acquisition synchronization remain unresolved. This run supplies one "
                  "common evaluable window for an exploratory comparison. Broader performance and physiological "
                  "validity remain unestablished.", "", "## Verification", ""])
    tests = manifest["tests"]
    if tests:
        lines.append(f"All **{tests['regression_count']} regression tests passed in {tests['regression_seconds']} s**. "
                     f"The separate synthetic smoke passed in **{tests['smoke_seconds']} s**. [Test log](test_results.txt)")
    lines.extend(["", f"Reloaded all five CSV outputs and verified {len(manifest['input_sha256'])} input "
                  "hashes before and after the run. The Stage 8/9 handoff was reconciled on all twelve keys, "
                  "including exact frame times and missing estimates.", ""])
    if manifest.get("independent_audit"):
        lines.extend(["A separate audit independently parsed the original reference, integrated the three "
                      "window means, recomputed the reported errors and coverage, and checked the frozen "
                      "Stage 8/9 and final output hashes.", ""])
    lines.extend(["| Phase | Seconds |", "|---|---:|"])
    lines.extend(f"| {phase.replace('_', ' ')} | {value:.3f} |" for phase, value in manifest["runtime_seconds"].items())
    lines.extend(["", "```powershell", manifest["command"], "```", "",
                  "Source changes are `stage10.py`, `src/evaluation.py`, `tests/test_evaluation.py` "
                  "and the README Stage 10 section.", "",
                  "[Manifest](stage10_summary.json) · [Configuration](stage10_config.json) · "
                  "[Reference windows](reference_windows.csv) · [Reference timing](reference_timing_diagnostics.json) · "
                  "[Evaluation rows](evaluation_windows.csv) · [Metrics](evaluation_metrics.csv) · "
                  "[Paired comparison](paired_comparison.csv) · [Sensitivity](alignment_sensitivity.csv) · "
                  "[HR plot](plots/hr_comparison.png) · [Absolute error plot](plots/absolute_error.png) · "
                  "[Coverage plot](plots/coverage.png)", ""])
    if (folder / "plots/waveform_diagnostic.png").is_file():
        lines.extend(["[Waveform diagnostic](plots/waveform_diagnostic.png)", ""])
    (folder / "stage10_verification_report.md").write_text("\n".join(lines), encoding="utf-8")


def run(args):
    started = perf_counter()
    if args.output.exists():
        raise FileExistsError(f"Choose a fresh output directory: {args.output}")
    hashes, stage8, stage9, windows, common, dropped, clock, predictions, grouped = load_handoff(args)
    metadata, provenance, ref_hashes = stage1_identity(args, stage8, clock)
    hashes.update(ref_hashes)
    runtime = {"handoff_and_input_identity": perf_counter() - started}
    phase = perf_counter()
    args.output.mkdir(parents=True, exist_ok=False)
    config = {
        "version": "stage10-conditional-reported-hr-v1", "assumption": ASSUMPTION,
        "assumption_detail": ASSUMPTION_TEXT, "reference_provenance": provenance, "reference_timestamp_units": "seconds",
        "max_interpolation_support_gap_seconds": MAX_REFERENCE_GAP_SECONDS,
        "primary": "Average duplicate HR at exactly equal timestamps; linear boundary limits and trapezoidal integral",
        "a1": "Arithmetic mean of finite original HR in timestamp half-open membership, retaining duplicate values",
        "a2": "Arithmetic mean of finite original HR at exact video frame indices when counts agree; correspondence unverified",
        "metrics": "Per-method native coverage and matched paired coverage; signed error = prediction minus reference",
        "missingness": "Preserve earlier abstentions and leave error fields blank when prediction or reference is unavailable",
        "waveforms": "Display original PPG and frozen fused samples on their own timestamp grids; independent z scores only",
        "disabled": ["lag/polarity fitting", "reference PPG spectral comparison", "uniform-weight errors", "inferential statistics"],
        "windows": [w.__dict__ for w in windows], "common_window_indices": [w.index for w in common],
        "input_sha256": {p.as_posix(): digest for p, digest in hashes.items()},
    }
    write_json(args.output / "stage10_config.json", config)
    policy_digest = sha256_file(args.output / "stage10_config.json")
    reference, loaded = load_ground_truth(args.ground_truth)
    refs, duplicates = reference_windows(windows, reference, MAX_REFERENCE_GAP_SECONDS, len(clock))
    diagnostics = audit_reference(reference, loaded, metadata, provenance, clock, duplicates)
    runtime["reference_parsing_and_window_integration"] = perf_counter() - phase
    phase = perf_counter()
    evaluated, sensitivity = evaluate_rows(predictions, refs)
    paired, matched = compare(evaluated, common)
    metrics = metric_rows(evaluated, common, matched)
    refs = list(refs.values())
    runtime["evaluation"] = perf_counter() - phase
    phase = perf_counter()
    write_json(args.output / "reference_timing_diagnostics.json", diagnostics)
    for name, rows in (("reference_windows.csv", refs), ("evaluation_windows.csv", evaluated),
                      ("evaluation_metrics.csv", metrics), ("paired_comparison.csv", paired),
                      ("alignment_sensitivity.csv", sensitivity)):
        write_csv(args.output / name, rows)
    runtime["export"] = perf_counter() - phase
    phase = perf_counter()
    plots = args.output / "plots"
    plots.mkdir()
    plot_hr(plots, windows, {(r["window_index"], r["policy"]): r for r in refs}, evaluated)
    plot_errors(plots, windows, evaluated, matched)
    plot_coverage(plots, metrics)
    plot_waveforms(plots, evaluated, grouped, reference)
    runtime["plotting"] = perf_counter() - phase
    phase = perf_counter()
    validate_exports(args.output, evaluated, metrics, paired, refs, sensitivity)
    if sha256_file(args.output / "stage10_config.json") != policy_digest:
        raise RuntimeError("Frozen evaluation policies changed during execution")
    if any(sha256_file(path) != digest for path, digest in hashes.items()):
        raise RuntimeError("A supplied reference or earlier artifact changed during evaluation")
    tests = None
    if args.test_results:
        contents = args.test_results.read_text(encoding="utf-8-sig")
        evidence = re.findall(r"Ran (\d+) tests? in ([\d.]+)s\s+OK", contents)
        if len(evidence) != 2 or evidence[1][0] != "1":
            raise ValueError("Expected passing regression and one-test synthetic smoke logs")
        tests = {"regression_count": int(evidence[0][0]), "regression_seconds": float(evidence[0][1]),
                 "smoke_seconds": float(evidence[1][1])}
        (args.output / "test_results.txt").write_text(contents, encoding="utf-8")
    runtime["validation"] = perf_counter() - phase
    runtime["overall_before_reports"] = perf_counter() - started
    manifest = {
        "stage": 10, "command": subprocess.list2cmdline([r"..\.venv-cuda\Scripts\python.exe", *sys.argv]),
        "source": stage9["source"], "source_counts": stage9["source_counts"], "fps": stage9["fps"],
        "policies": config, "config_sha256": policy_digest, "tests": tests, "runtime_seconds": runtime,
        "input_sha256": config["input_sha256"], "window_rows": len(evaluated),
        "estimation_statuses": dict(Counter(r["estimate_status"] for r in evaluated)),
        "native_and_paired_coverage": {f"{m}/{p}": {field: value for field, value in summarize(
            [r for r in evaluated if (r["method"], r["population"]) == (m, p)]).items()
            if field not in ("mae_bpm", "rmse_bpm", "signed_bias_bpm")}
            for m in METHODS for p in POPULATIONS},
        "common_planned_windows": len(common), "common_evaluable_windows": sum(r["matched_evaluable"] for r in paired),
        "metrics": metrics, "paired_comparison": paired, "dropped_windows": dropped,
        "trailing_video": stage9["trailing_video"],
        "limitations": ["One recording and one common evaluable window", "Physical synchronization unverified",
                        "Same-subject provenance assumed", "Possible CHROM background and tracking drift",
                        "Exploratory HR errors have no general accuracy or physiological validity claim"],
    }
    write_report(args.output, manifest, diagnostics, refs, evaluated, metrics, paired)
    manifest["output_sha256"] = {path.relative_to(args.output).as_posix(): sha256_file(path)
                                 for path in sorted(args.output.rglob("*")) if path.is_file()}
    write_json(args.output / "stage10_summary.json", manifest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ground-truth", type=Path, default=Path("../ground_truth.txt"), help="Original Stage 1 reference or byte-identical copy")
    parser.add_argument("--stage1", type=Path, default=Path("outputs/stage1"), help="Stage 1 metadata and verification report")
    parser.add_argument("--stage8", type=Path, default=Path("outputs/stage8"), help="Frozen Stage 8 directory")
    parser.add_argument("--stage9", type=Path, default=Path("outputs/stage9"), help="Frozen Stage 9 directory")
    parser.add_argument("--output", type=Path, default=Path("outputs/stage10"), help="Fresh Stage 10 output directory")
    parser.add_argument("--test-results", type=Path, help="Passing regression and synthetic smoke log")
    run(parser.parse_args())
    print("Stage 10 evaluation complete.")


if __name__ == "__main__":
    main()
