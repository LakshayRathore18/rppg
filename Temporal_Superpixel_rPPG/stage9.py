"""Stage 9 candidate heart rates from immutable Stage 8 window waveforms."""

import argparse
from collections import defaultdict
from dataclasses import asdict
from math import isfinite
from pathlib import Path
import json
import re
import subprocess
import sys
from time import perf_counter

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.signal import detrend, find_peaks, periodogram

from src.heart_rate import FUSION_ABSTENTIONS, TIE_RELATIVE_TOLERANCE, TIMES, estimate, paired_comparison, validate_window
from src.label_storage import sha256_file
from src.pulsatility import Config, Window, plan_windows
from stage7 import prevent_reference_access, read_json, write_csv, write_json
from stage8 import METHODS, POPULATIONS, SOURCE, STREAM_KEY, WINDOW_KEY, index_rows, key, read_csv


COMMON_INDICES = (1, 2)
COLORS = {"pos": "#644391", "chrom": "#b85718"}
INPUT_FILENAMES = ("stage8_config.json", "fusion_window_summary.csv", "fused_window_signals.csv.gz",
                   "fused_timeline.csv", "window_spectral_metrics.csv")
ESTIMATE_FIELDS = (
    "spectral_status", "peak_hz", "candidate_bpm", "peak_psd", "peak_prominence_psd", "peak_concentration",
    "local_ratio_db", "ratio_status", "harmonic_ambiguous", "harmonic_competitor_hz", "periodicity_correlation",
    "periodicity_lag_samples", "band_power", "normalized_spectral_entropy", "competing_peak_count",
    "strongest_competing_peak_hz", "strongest_competing_peak_psd", "tied_dominant_bin_count",
)


def resolve_inputs(directory, manifest):
    outputs, frozen = manifest["output_sha256"], manifest["primary_freeze_sha256"]
    resolved = {}
    for filename in INPUT_FILENAMES:
        matches = [item for item in outputs if Path(item).name == filename]
        if len(matches) != 1:
            raise ValueError(f"Expected exactly one manifest artifact named {filename}")
        item = matches[0]
        path = (directory / item).resolve()
        if not path.is_relative_to(directory.resolve()) or outputs[item] != frozen.get(item):
            raise ValueError(f"Invalid or unfrozen input path for {filename}")
        if sha256_file(path) != outputs[item]:
            raise ValueError(f"Stage 8 input hash mismatch for {filename}")
        resolved[filename] = path
    return resolved


def extract_clock(timeline, source, expected_frames):
    indexed = index_rows(timeline, (*STREAM_KEY, "frame_index"))
    if len(indexed) != len(METHODS) * len(POPULATIONS) * expected_frames:
        raise ValueError("Timeline does not contain all planned experiment frames")
    clock = {}
    for method in METHODS:
        for population in POPULATIONS:
            for frame in range(expected_frames):
                row = indexed[method, population, frame]
                pair = key(row, TIMES)
                if (any(row[name] != source[name] for name in SOURCE)
                        or not all(isfinite(value) for value in pair)
                        or clock.setdefault(frame, pair) != pair):
                    raise ValueError(f"Timeline source/clock mismatch at frame {frame}")
    return clock, indexed


def validate_timeline(indexed, grouped):
    contributions = defaultdict(dict)
    for (index, method, population), rows in grouped.items():
        for row in rows:
            if row["valid"]:
                contributions[method, population, row["frame_index"]][index] = row["primary_value"]
    for method in METHODS:
        for pop in POPULATIONS:
            previous, segment, seen = None, None, set()
            for identity, row in indexed.items():
                if identity[:2] != (method, pop):
                    continue
                supplied = contributions.get(identity, {})
                available = len(supplied) == 1
                status = "available" if available else ("overlapping_windows_unmerged" if supplied else "no_valid_window")
                if (json.loads(row["contributing_windows"]) != sorted(supplied)
                        or row["valid"] is not available or row["status"] != status
                        or row["contributing_window_count"] != len(supplied)):
                    raise ValueError(f"Timeline membership or status disagreement at {identity}")
                if not available:
                    if row["fused_value"] is not None or row["segment_id"] is not None:
                        raise ValueError(f"Unavailable timeline row carries a value at {identity}")
                    previous, segment = None, None
                    continue
                window, value = next(iter(supplied.items()))
                current = row["segment_id"]
                if (row["fused_value"] != value or current is None
                        or (window == previous and current != segment)
                        or (window != previous and current in seen)):
                    raise ValueError(f"Timeline value or segment disagreement at {identity}")
                seen.add(current)
                previous, segment = window, current


def load_stage8(directory):
    summary_path = directory / "stage8_summary.json"
    manifest = read_json(summary_path)
    paths = resolve_inputs(directory, manifest)
    hashes = {path: manifest["output_sha256"][path.relative_to(directory.resolve()).as_posix()]
              for path in paths.values()}
    hashes[summary_path] = sha256_file(summary_path)
    frozen = read_json(paths["stage8_config.json"])
    source = frozen["source"]
    config = Config(**frozen["spectral_diagnostics"])
    if (manifest["stage"] != 8 or source != manifest["source"] or config.fps != manifest["fps"]
            or (config.low_hz, config.high_hz) != (.7, 3.5)):
        raise ValueError("Frozen Stage 8 source or spectral configuration disagrees with the manifest")
    timeline_rows = read_csv(paths["fused_timeline.csv"])
    clock, timeline = extract_clock(timeline_rows, source, manifest["input_counts"]["frames"])
    frames = sorted(clock)
    decoder, nominal = np.array([clock[frame] for frame in frames]).T
    windows, dropped, timing = plan_windows(frames, decoder, nominal, config)
    if windows != [Window(**row) for row in frozen["windows"]]:
        raise ValueError("Validated clocks disagree with the frozen Stage 8 window grid")
    decisions = index_rows(read_csv(paths["fusion_window_summary.csv"]), WINDOW_KEY)
    saved_decisions = index_rows(manifest["windows"], WINDOW_KEY)
    identities = {(w.index, m, p) for w in windows for m in METHODS for p in POPULATIONS}
    if decisions.keys() != identities or saved_decisions.keys() != identities:
        raise ValueError("Frozen Stage 8 decisions do not fill the original window grid")
    grouped = defaultdict(list)
    samples = read_csv(paths["fused_window_signals.csv.gz"])
    for row in samples:
        grouped[key(row)].append(row)
    if grouped.keys() != identities:
        raise ValueError("Frozen waveform table has unexpected or absent experiment keys")

    waveforms = {}
    for w in windows:
        for method in METHODS:
            for pop in POPULATIONS:
                identity = (w.index, method, pop)
                decision, recorded = decisions[identity], saved_decisions[identity]
                for column in ("selected_ids", "retained_ids"):
                    decision[column] = json.loads(decision[column])
                # Blank CSV text corresponds to null or the empty string in the manifest.
                if any(value != recorded[field] and not (value is None and recorded[field] == "")
                       for field, value in decision.items()):
                    raise ValueError(f"Frozen decisions disagree at {identity}")
                for row in [decision, *grouped[identity]]:
                    if (any(row[field] != source[field] for field in SOURCE)
                            or (row["start_seconds"], row["end_seconds"]) != (w.start, w.end)):
                        raise ValueError(f"Frozen waveform source/window join mismatch at {identity}")
                if ((decision["first_frame"], decision["last_frame"], decision["expected_samples"])
                     != (w.first_frame, w.stop_frame - 1, w.count)
                     or key(decision, ("first_decoder_seconds", "first_nominal_seconds")) != clock[w.first_frame]
                     or key(decision, ("last_decoder_seconds", "last_nominal_seconds")) != clock[w.stop_frame - 1]):
                    raise ValueError(f"Unexpected frozen frame bounds at {identity}")
                trace = validate_window(w, grouped[identity], clock, decision["fusion_status"], decision["fusion_reason"])
                if decision["valid_samples"] != (len(trace) if trace is not None else 0):
                    raise ValueError(f"Frozen valid sample count mismatch at {identity}")
                waveforms[identity] = trace
    counts = {"summary_rows": len(decisions), "signals_rows": len(samples), "timeline_rows": len(timeline_rows)}
    if any(manifest["validation"][field] != value for field, value in counts.items()):
        raise ValueError("Observed Stage 8 table counts disagree with the manifest")
    validate_timeline(timeline, grouped)
    metrics = index_rows(read_csv(paths["window_spectral_metrics.csv"]), (*WINDOW_KEY, "series", "persistent_id"))
    return paths, hashes, manifest, config, windows, dropped, timing, clock, decisions, grouped, waveforms, metrics


def estimate_windows(windows, decisions, waveforms, config, input_digest):
    estimates, spectra, peaks = [], {}, []
    for w in windows:
        for method in METHODS:
            for pop in POPULATIONS:
                identity = w.index, method, pop
                inherited = decisions[identity]
                trace = waveforms[identity]
                status = inherited["fusion_status"]
                if trace is None:
                    result = dict.fromkeys(ESTIMATE_FIELDS) | dict(
                        estimate_status=FUSION_ABSTENTIONS[status], estimate_reason=inherited["fusion_reason"],
                        confidence_flag="unavailable")
                else:
                    result, spectrum, candidates = estimate(trace, config)
                    spectra[identity] = spectrum
                    peaks.extend(dict(zip(WINDOW_KEY, identity, strict=True)) | peak for peak in candidates)
                hz_spacing = config.fps / w.count
                estimates.append(inherited | dict(center_seconds=(w.start + w.end) / 2,
                                 frequency_resolution_hz=hz_spacing, bpm_resolution=60 * hz_spacing,
                                 waveform_sha256=input_digest) | result)
    return estimates, spectra, peaks


def diagnose_saved_uniform(grouped, estimates, config):
    records = []
    for row in estimates:
        if row["fusion_status"] != "valid":
            continue
        items = grouped[key(row)]
        values = [item["uniform_value"] for item in items]
        if not all(value is not None and isfinite(value) for value in values):
            continue
        result, _, _ = estimate(values, config)
        records.append(dict(zip(WINDOW_KEY, key(row), strict=True)) | dict(
                       center_seconds=row["center_seconds"], uniform_status=result["estimate_status"],
                       uniform_candidate_bpm=result["candidate_bpm"], quality_candidate_bpm=row["candidate_bpm"],
                       uniform_peak_concentration=result["peak_concentration"],
                       quality_peak_concentration=row["peak_concentration"], uniform_confidence_flag=result["confidence_flag"]))
    return records


def verify_estimator(rows, spectra, waveforms, metrics, config):
    results = []
    for row in rows:
        if row["fusion_status"] != "valid":
            continue
        identity = key(row)
        values = waveforms[identity]
        direct_frequency, direct_psd = periodogram(detrend(values, type="linear"), fs=config.fps, window="hann",
                                                    detrend=False, nfft=len(values), return_onesided=True,
                                                    scaling="density")
        spectrum = spectra[identity]
        if spectrum is None:
            if row["candidate_bpm"] is not None:
                raise RuntimeError(f"A missing spectrum produced a BPM at {identity}")
            continue
        frequency, psd = spectrum
        np.testing.assert_array_equal(frequency, direct_frequency)
        np.testing.assert_allclose(psd, direct_psd, rtol=1e-14, atol=0)
        previous = metrics[*identity, "primary", None]
        if row["estimate_status"] == "valid_estimate":
            band = np.flatnonzero((frequency >= config.low_hz) & (frequency <= config.high_hz))
            local = band[find_peaks(direct_psd[band])[0]]
            top = local[np.argmax(direct_psd[local])]
            if (frequency[top] != row["peak_hz"] or row["peak_hz"] != previous["candidate_frequency_hz"]
                    or row["peak_concentration"] != previous["peak_concentration"]
                    or row["periodicity_correlation"] != previous["periodicity_correlation"]):
                raise RuntimeError(f"Independent or Stage 8 spectral recomputation disagreed at {identity}")
        results.append(dict(zip(WINDOW_KEY, identity, strict=True)) | {"verified_psd_bins": len(psd)})
    return results


def plot_waveforms(folder, estimates, grouped, clock):
    fig, axes = plt.subplots(2, 2, figsize=(12, 6), sharex=True, layout="constrained")
    for mi, method in enumerate(METHODS):
        for pi, pop in enumerate(POPULATIONS):
            ax = axes[mi, pi]
            for row in estimates:
                if key(row, STREAM_KEY) != (method, pop):
                    continue
                if row["fusion_status"] == "valid":
                    samples = grouped[key(row)]
                    ax.plot([sample[TIMES[0]] for sample in samples], [sample["primary_value"] for sample in samples],
                            color=COLORS[method], lw=.8)
                else:
                    ax.axvspan(row["start_seconds"], row["end_seconds"], color=".6", alpha=.10)
            ax.axvspan(max(row["end_seconds"] for row in estimates), clock[max(clock)][0], color=".6", alpha=.2)
            ax.set(title=f"{method.upper()} · {pop}", xlim=(0, clock[max(clock)][0]),
                   ylabel="Normalized waveform")
            ax.grid(alpha=.2)
    for ax in axes[-1]:
        ax.set_xlabel("Decoder time (s)")
    fig.suptitle("Frozen window waveforms · shading marks unavailable windows and the trailing interval")
    fig.savefig(folder / "waveforms.png", dpi=150)
    plt.close(fig)


def plot_spectra(folder, estimates, spectra, peaks, config):
    available = [row for row in estimates if row["fusion_status"] == "valid"]
    if not available:
        return
    fig, axes = plt.subplots(len(available), 1, figsize=(10, 2.05 * len(available)), squeeze=False,
                             sharex=True, layout="constrained")
    for ax, row in zip(axes[:, 0], available, strict=True):
        identity = key(row)
        spectrum = spectra[identity]
        if spectrum is not None:
            frequency, psd = spectrum
            visible = (frequency >= config.low_hz - .1) & (frequency <= config.high_hz + .1)
            ax.axvspan(config.low_hz, config.high_hz, color=".75", alpha=.17)
            ax.plot(frequency[visible], psd[visible], color=COLORS[row["method"]], lw=1.1)
            competing = [peak for peak in peaks if key(peak) == identity]
            for field, flavor, marker in (("dominant", "Dominant bin", "*"),
                                          ("harmonic_competitor", "Harmonic competitor", "D"),
                                          ("tied_for_maximum", "Tied maximum", "x")):
                points = [p for p in competing if p[field]]
                if points:
                    ax.scatter([p["frequency_hz"] for p in points], [p["peak_psd"] for p in points],
                               s=30 if marker != "*" else 105, marker=marker, color="black", zorder=4, label=flavor)
            other = [p for p in competing if not any(p[f] for f in
                     ("dominant", "harmonic_competitor", "tied_for_maximum"))]
            if other:
                ax.scatter([p["frequency_hz"] for p in other], [p["peak_psd"] for p in other],
                           s=11, color=".35", label="Other interior peaks")
        status = (f"{row['candidate_bpm']:.2f} BPM" if row["candidate_bpm"] is not None
                  else row["estimate_reason"].replace("_", " "))
        ax.set(title=f"{row['method'].upper()} · {row['population']} · "
                     f"{row['start_seconds']:g}–{row['end_seconds']:g} s · {status}",
               ylabel="PSD (1/Hz)", xlim=(config.low_hz - .1, config.high_hz + .1))
        if ax.get_legend_handles_labels()[0]:
            ax.legend(loc="upper right", fontsize=8)
        ax.grid(alpha=.18)
    axes[-1, 0].set_xlabel("Frequency (Hz)")
    fig.savefig(folder / "window_psd.png", dpi=145)
    plt.close(fig)


def plot_bpm(folder, estimates, uniform, config):
    fig, axes = plt.subplots(1, 2, figsize=(11, 4), sharey=True, layout="constrained")
    for ax, pop in zip(axes, POPULATIONS, strict=True):
        for method in METHODS:
            rows = [row for row in estimates if key(row, STREAM_KEY) == (method, pop)]
            valid = [row for row in rows if row["candidate_bpm"] is not None]
            ax.scatter([row["center_seconds"] for row in valid], [row["candidate_bpm"] for row in valid],
                       color=COLORS[method], label=method.upper(), s=53, zorder=3)
            ambiguous = [row for row in valid if row["harmonic_ambiguous"]]
            if ambiguous:
                ax.scatter([row["center_seconds"] for row in ambiguous], [row["candidate_bpm"] for row in ambiguous],
                           edgecolor=COLORS[method], facecolor="none", s=120, linewidth=1.25,
                           label=f"{method.upper()} harmonic ambiguity")
        ax.set(title=pop.title(), xlabel="Window center (s)",
               xticks=sorted({row["center_seconds"] for row in estimates}),
               ylim=(60 * config.low_hz, 60 * config.high_hz))
        ax.grid(alpha=.2)
        ax.legend(fontsize=8)
    axes[0].set_ylabel("Candidate BPM")
    fig.savefig(folder / "candidate_bpm.png", dpi=150)
    plt.close(fig)
    if not uniform:
        return
    fig, ax = plt.subplots(figsize=(9, 4), layout="constrained")
    x = np.arange(len(uniform))
    labels = [f"{r['method'].upper()} {r['population']}\n{r['center_seconds']:g} s center" for r in uniform]
    ax.scatter(x - .08, [r["quality_candidate_bpm"] for r in uniform], s=49, label="Primary quality-weighted")
    ax.scatter(x + .08, [r["uniform_candidate_bpm"] for r in uniform], s=49, marker="x", label="Saved uniform diagnostic")
    ax.set(xticks=x, xticklabels=labels, ylabel="Candidate BPM", title="Saved Stage 8 weighting comparison")
    ax.grid(alpha=.2)
    ax.legend()
    fig.savefig(folder / "saved_uniform_diagnostic.png", dpi=150)
    plt.close(fig)


def coverage(rows):
    result = {}
    for method in METHODS:
        for pop in POPULATIONS:
            selected = [row for row in rows if key(row, STREAM_KEY) == (method, pop)]
            common = [row for row in selected if row["window_index"] in COMMON_INDICES]
            result[f"{method}/{pop}"] = {
                "planned": len(selected),
                "algorithmically_available": sum(r["fusion_status"] != "algorithmically_unavailable" for r in selected),
                "eligible_fused": sum(r["fusion_status"] == "valid" for r in selected),
                "resolved": sum(r["estimate_status"] == "valid_estimate" for r in selected),
                "common_planned": len(common),
                "common_eligible_fused": sum(r["fusion_status"] == "valid" for r in common),
                "common_resolved": sum(r["estimate_status"] == "valid_estimate" for r in common),
            }
    return result


def validate_exports(folder, expected, paired, config):
    rows = index_rows(read_csv(folder / "heart_rate_windows.csv"), WINDOW_KEY)
    original = index_rows(expected, WINDOW_KEY)
    if rows.keys() != original.keys():
        raise RuntimeError("Persisted heart-rate keys differ from the source decisions")
    for identity, row in rows.items():
        for field, value in original[identity].items():
            observed = row[field]
            if isinstance(value, list):
                observed = json.loads(observed)
            if observed != value and not (observed is None and value == ""):
                raise RuntimeError(f"Persisted value mismatch at {identity}, {field}")
        if row["bpm_resolution"] != 60 * config.fps / row["expected_samples"]:
            if abs(row["bpm_resolution"] - 60 * config.fps / row["expected_samples"]) > 1e-12:
                raise RuntimeError(f"Persisted bin resolution is inconsistent at {identity}")
        if row["estimate_status"] == "valid_estimate":
            if (row["candidate_bpm"] != 60 * row["peak_hz"] or row["valid_samples"] != row["expected_samples"]
                    or not config.low_hz < row["peak_hz"] < config.high_hz):
                raise RuntimeError(f"Invalid persisted primary estimate at {identity}")
        elif any(row[field] is not None for field in ("candidate_bpm", "peak_hz", "peak_psd")):
            raise RuntimeError(f"An unresolved or unavailable row carries a numeric estimate at {identity}")
    comparison = index_rows(read_csv(folder / "heart_rate_paired_comparison.csv"), ("window_index", "population"))
    if comparison != index_rows(paired, ("window_index", "population")):
        raise RuntimeError("Persisted comparison rows differ from the comparison grid")
    return {"window_rows": len(rows), "paired_rows": len(comparison),
            "resolved_rows": sum(row["candidate_bpm"] is not None for row in rows.values())}


def write_report(folder, summary, estimates, paired, uniform):
    def fmt(value, digits=2):
        return "—" if value is None else f"{value:.{digits}f}"

    lines = [
        "# Stage 9 candidate heart-rate estimation", "",
        f"Stage 9 read {summary['source_counts']['frames']:,} source frames and "
        f"{summary['stage8_rows']['signals_rows']:,} frozen window sample rows at "
        f"{summary['fps']:.6f} FPS. The estimator used authoritative Stage 8 per-window primary waveforms.", "",
        "## Candidate estimates", "",
        "| Window (s) | Method | Population | Valid / expected samples | Status or reason | Peak (Hz) | Candidate BPM | Bin spacing (BPM) | Confidence flag |",
        "|---|---|---|---:|---|---:|---:|---:|---|",
    ]
    for row in estimates:
        reason = (row["estimate_reason"] or row["estimate_status"]).replace("|", " + ")
        lines.append(f"| {row['start_seconds']:g}–{row['end_seconds']:g} | {row['method'].upper()} | "
                     f"{row['population']} | {row['valid_samples']} / {row['expected_samples']} | {reason} | "
                     f"{fmt(row['peak_hz'], 6)} | {fmt(row['candidate_bpm'])} | "
                     f"{fmt(row['bpm_resolution'], 3)} | {row['confidence_flag']} |")
    lines.extend(["", "Bin spacing is FPS divided by sample count, or roughly 0.05 Hz and 3 BPM. "
                  "It quantifies grid resolution. The estimator used linear detrending, a periodic Hann window, "
                  "and a one-sided PSD with NFFT equal to the sample count. It searched 0.7–3.5 Hz and required "
                  "a unique strongest in-band maximum at an interior local peak. Tied dominant bins, edge "
                  "maxima, degenerate signals and low in-band power produce explicit unresolved statuses.", "",
                  "Spectral concentration is the fraction of in-band power near the peak. The dB ratio is the "
                  "reference-free proxy of peak-neighborhood power versus remaining in-band power. "
                  "Harmonic ambiguity uses the Stage 6 criterion and flags possible half- or double-frequency "
                  "competition. A resolved ambiguous bin stays in the results with a low-confidence flag.", "",
                  "## Paired comparison and coverage", "",
                  "| Common window (s) | POS BPM | CHROM BPM | Absolute difference (BPM) | Common waveform samples |",
                  "|---|---:|---:|---:|---:|"])
    for row in paired:
        lines.append(f"| {row['start_seconds']:g}–{row['end_seconds']:g} | {fmt(row['pos_candidate_bpm'])} | "
                     f"{fmt(row['chrom_candidate_bpm'])} | {fmt(row['absolute_bpm_difference'])} | "
                     f"{row['common_valid_waveform_samples']} |")
    lines.extend(["", "Paired differences use the unrounded candidate values.", "",
                  "| Experiment | Algorithmically available / planned | Eligible fused / planned | "
                  "Resolved / planned | Resolved / common planned |",
                  "|---|---:|---:|---:|---:|"])
    for exp, row in summary["coverage"].items():
        lines.append(f"| {exp} | {row['algorithmically_available']} / {row['planned']} | "
                     f"{row['eligible_fused']} / {row['planned']} | {row['resolved']} / {row['planned']} | "
                     f"{row['common_resolved']} / {row['common_planned']} |")
    lines.extend(["", f"Both methods had resolved estimates in {summary['common_resolved_count']} of "
                  f"{len(paired)} common planned windows. Native and paired waveforms were exactly identical in "
                  f"{len(summary['identical_native_paired'])} valid method/window combinations, so those duplicates "
                  "represent the same observations. Algorithmic unavailability in the first CHROM and paired "
                  "windows reflects the initial Hann endpoint. Stage 7 abstention explains the [10,30) window "
                  "decisions.", ""])
    tail = summary["trailing_video"]
    lines.extend([f"The trailing interval contains {tail['frames']} source frames "
                  f"({tail['first_frame']}–{tail['last_frame']}) beyond the last complete planned window. "
                  "It contributes no estimates. Touching or overlapping windows remain separate records of one video.", "",
                  "## Saved weighting diagnostic", ""])
    if uniform:
        differences = sum(r["quality_candidate_bpm"] != r["uniform_candidate_bpm"] for r in uniform)
        lines.append(f"The saved uniform-weight waveforms changed the candidate BPM or its availability in "
                     f"{differences} of {len(uniform)} comparisons. The primary table was frozen before this "
                     "diagnostic. See the [weighting table](saved_uniform_diagnostic.csv) and "
                     "[weighting plot](plots/saved_uniform_diagnostic.png).")
    else:
        lines.append("No complete saved uniform-weight waveform was available for diagnostic comparison.")
    lines.extend(["", "## Verification and reproducibility", "",
                  f"Direct SciPy recomputation matched the shared spectral estimator on "
                  f"{len(summary['independent_spectral_checks'])} valid frozen waveforms. Resolved peaks and "
                  "spectral diagnostics also matched the Stage 8 metrics. Reload checks reconciled the decision "
                  "grid, blank unavailable estimates, timestamp alignment and BPM formulas. "
                  f"Verified {len(summary['input_sha256'])} input hashes before and after the run. "
                  "Reference access was guarded, and estimation used saved window waveforms alone.", ""])
    if summary.get("independent_persisted_fft_audit"):
        lines.extend(["A separate reload recomputed all five resolved bins using NumPy FFT, checked exact "
                      "window keys, timestamps, formulas and missing fields, and verified the recorded "
                      "Stage 8 and Stage 9 hashes.", ""])
    if summary["tests"]:
        tests = summary["tests"]
        lines.append(f"All **{tests['regression_count']} regression tests passed in {tests['regression_seconds']} s**. "
                     f"The separate synthetic smoke passed in **{tests['smoke_seconds']} s**. [Test log](test_results.txt)")
    lines.extend(["", "| Phase | Seconds |", "|---|---:|"])
    lines.extend(f"| {name.replace('_', ' ')} | {value:.3f} |" for name, value in summary["runtime_seconds"].items())
    lines.extend(["", "```powershell", summary["command"], "```", "",
                  "Source changes are `stage9.py`, `src/heart_rate.py`, `tests/test_heart_rate.py` "
                  "and the README Stage 9 section.", "",
                  "Stage 9 uses one video and a single common valid comparison. The candidate estimates remain "
                  "exploratory. Stage 8 label maps suggested a background association for retained CHROM regions "
                  "and a possible facial association for one POS region. Tissue identity, tracking quality and "
                  "reference synchronization remain unresolved. Primary estimates use the observed frequency bins "
                  "without sub-bin interpolation.", "",
                  "[Window table](heart_rate_windows.csv) · [Paired comparison](heart_rate_paired_comparison.csv) · "
                  "[Competing peaks](spectral_peaks.csv) · [Configuration](stage9_config.json) · "
                  "[Manifest](heart_rate_summary.json) · [Waveforms](plots/waveforms.png) · "
                  "[PSD](plots/window_psd.png) · [Candidate BPM](plots/candidate_bpm.png)", ""])
    (folder / "stage9_verification_report.md").write_text("\n".join(lines), encoding="utf-8")


def run(args):
    started = perf_counter()
    if args.output.exists():
        raise FileExistsError(f"Choose a fresh output directory: {args.output}")
    (paths, hashes, stage8, config, windows, dropped, clock_timing, clock, decisions,
     grouped, waveforms, metrics) = load_stage8(args.stage8)
    runtime = {"loading_and_exact_handoff_validation": perf_counter() - started}
    args.output.mkdir(parents=True, exist_ok=False)
    policies = {
        "version": "stage9-dominant-native-bin-v1", "spectral_config": asdict(config),
        "estimator": "linear detrend; periodic Hann; one-sided periodogram PSD density; NFFT=N",
        "peak_policy": "unique in-band maximum, interior local peak; reject edge, ties and low power",
        "dominant_power_tie_rtol": TIE_RELATIVE_TOLERANCE, "dominant_power_tie_atol": 0,
        "harmonic_policy": "Stage 6 ambiguity rule; report the observed peak and flag confidence",
        "snr_proxy": "Stage 6 local_ratio_db from neighborhood versus remaining band power",
        "bpm": "60 times the original peak bin in Hz; no interpolation",
        "inputs": "Only frozen Stage 8 primary window values; timeline checked for integrity",
        "comparison": "POS and CHROM independently; paired populations for planned common windows",
        "windows": [asdict(w) for w in windows], "common_window_indices": list(COMMON_INDICES),
    }
    write_json(args.output / "stage9_config.json", policies)
    phase = perf_counter()
    primary_hash = hashes[paths["fused_window_signals.csv.gz"]]
    estimates, spectra, peaks = estimate_windows(windows, decisions, waveforms, config, primary_hash)
    paired = paired_comparison(windows, estimates, COMMON_INDICES)
    runtime["estimation"] = perf_counter() - phase
    phase = perf_counter()
    write_csv(args.output / "heart_rate_windows.csv", estimates)
    write_csv(args.output / "heart_rate_paired_comparison.csv", paired)
    write_csv(args.output / "spectral_peaks.csv", peaks, (*WINDOW_KEY, "frequency_hz", "peak_psd",
              "interior_local_peak", "dominant", "tied_for_maximum", "harmonic_competitor"))
    freeze = {p.name: sha256_file(p) for p in sorted(args.output.iterdir())}
    uniform = diagnose_saved_uniform(grouped, estimates, config)
    if uniform:
        write_csv(args.output / "saved_uniform_diagnostic.csv", uniform)
    runtime["export_and_saved_weight_diagnostic"] = perf_counter() - phase
    phase = perf_counter()
    plots = args.output / "plots"
    plots.mkdir()
    plot_waveforms(plots, estimates, grouped, clock)
    plot_spectra(plots, estimates, spectra, peaks, config)
    plot_bpm(plots, estimates, uniform, config)
    runtime["plotting"] = perf_counter() - phase
    phase = perf_counter()
    validation = validate_exports(args.output, estimates, paired, config)
    independent = verify_estimator(estimates, spectra, waveforms, metrics, config)
    if any(sha256_file(path) != digest for path, digest in hashes.items()):
        raise RuntimeError("Frozen Stage 8 files changed while Stage 9 ran")
    if any(sha256_file(args.output / name) != digest for name, digest in freeze.items()):
        raise RuntimeError("An optional diagnostic changed the frozen primary outputs")
    tests = None
    if args.test_results:
        log = args.test_results.read_text(encoding="utf-8-sig")
        evidence = re.findall(r"Ran (\d+) tests? in ([\d.]+)s\s+OK", log)
        if len(evidence) != 2 or evidence[1][0] != "1":
            raise ValueError("Expected passing full-regression and one-test smoke logs")
        tests = {"regression_count": int(evidence[0][0]), "regression_seconds": float(evidence[0][1]),
                 "smoke_seconds": float(evidence[1][1])}
        (args.output / "test_results.txt").write_text(log, encoding="utf-8")
    identical = [{"index": w.index, "method": method} for w in windows for method in METHODS
                 if waveforms[w.index, method, "native"] is not None
                 and np.array_equal(waveforms[w.index, method, "native"], waveforms[w.index, method, "paired"])]
    runtime["validation_and_reloads"] = perf_counter() - phase
    runtime["overall_before_reports"] = perf_counter() - started
    last_stop, last_frame = max(w.stop_frame for w in windows), max(clock)
    summary = {
        "stage": 9, "command": subprocess.list2cmdline([r"..\.venv-cuda\Scripts\python.exe", *sys.argv]),
        "fps": config.fps, "source": stage8["source"], "source_counts": stage8["input_counts"], "configuration": policies,
        "stage8_rows": {field: stage8["validation"][field] for field in ("summary_rows", "signals_rows", "timeline_rows")},
        "stage8_input_names": {name: path.relative_to(args.stage8.resolve()).as_posix() for name, path in paths.items()},
        "input_sha256": {path.as_posix(): digest for path, digest in hashes.items()}, "primary_freeze_sha256": freeze,
        "window_statuses": validation, "coverage": coverage(estimates), "paired_comparison": paired,
        "common_valid_waveform_count": sum(row["common_valid_waveform_samples"] > 0 for row in paired),
        "common_resolved_count": sum(row["absolute_bpm_difference"] is not None for row in paired),
        "identical_native_paired": identical, "independent_spectral_checks": independent,
        "trailing_video": {"first_frame": last_stop, "last_frame": last_frame, "frames": last_frame - last_stop + 1},
        "dropped_windows": dropped, "clock_checks": clock_timing, "tests": tests, "runtime_seconds": runtime,
        "reference_access": "Guarded; no reference input used",
        "limitations": ["One video and limited paired coverage", "Candidate peaks are unvalidated",
                        "Post-hoc background association for CHROM and uncertain tracking",
                        "Reference synchronization remains unresolved"],
    }
    write_report(args.output, summary, estimates, paired, uniform)
    summary["output_sha256"] = {p.relative_to(args.output).as_posix(): sha256_file(p)
                                for p in sorted(args.output.rglob("*")) if p.is_file()}
    write_json(args.output / "heart_rate_summary.json", summary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage8", type=Path, default=Path("outputs/stage8"), help="Frozen Stage 8 input directory")
    parser.add_argument("--output", type=Path, default=Path("outputs/stage9"), help="Fresh Stage 9 output directory")
    parser.add_argument("--test-results", type=Path, help="Combined passing regression and smoke logs")
    args = parser.parse_args()
    sys.addaudithook(prevent_reference_access)
    run(args)
    print(f"Stage 9 complete: {args.output.resolve()}")


if __name__ == "__main__":
    main()
