"""Stage 6 diagnostics on saved POS/CHROM candidates and tracking metadata."""

import argparse
from collections import Counter, defaultdict
import csv
from dataclasses import asdict
import gzip
import json
from pathlib import Path
import sys
from time import perf_counter

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import scipy

from src.label_storage import sha256_file
from src.pulsatility import Config, eligibility, features, geometry_concentration, peer_agreement, plan_windows
from src.rgb_extraction import iter_rgb_observations


METHODS = ("pos", "chrom")
PROBES = {68: "Forehead", 80: "Cheek", 52: "Hair / forehead boundary", 15: "Background", 76: "Wall"}
CLOCKS = ("decoder_timestamp_seconds", "nominal_timestamp_seconds")
GEOMETRY = ("area_pixels", "centroid_x_pixels", "centroid_y_pixels", "mean_r", "mean_g", "mean_b")
COPIED = (*CLOCKS, *GEOMETRY, "tracking_confidence", "match_status", "local_id", "birth_frame",
          "observation_valid", "spatial_valid", "temporal_match_valid", "correspondence_score_available")
SOURCE = ("source", "run", "stream")
BOOL = {"True": True, "False": False}
REQUIRED = {*SOURCE, "frame_index", "persistent_id", "input_status", *COPIED,
            *(f"{method}_{key}" for method in METHODS for key in ("value", "valid", "status"))}


def discover_table(manifest, inventory):
    candidates = []
    for item in inventory:
        path = manifest.parent / item
        if Path(item).parent == Path(".") and item.endswith(".csv.gz"):
            with gzip.open(path, "rt", newline="", encoding="utf-8") as stream:
                if REQUIRED.issubset(next(csv.reader(stream), [])):
                    candidates.append(path)
    if len(candidates) != 1:
        raise ValueError(f"Expected one primary candidate table with required columns, found {candidates}")
    return candidates[0]


def primary_source(manifest):
    keys = [tuple(key.split("/")) for key in manifest["streams"] if key.startswith("stage4/")]
    if len(keys) != 1 or len(keys[0]) != len(SOURCE):
        raise ValueError("Stage 5 manifest must identify exactly one primary Stage 4 stream")
    return keys[0]


def read_candidates(path, source):
    tracks = defaultdict(list)
    clock = {}
    lookup = {}
    coverage = Counter()
    with gzip.open(path, "rt", newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        if not REQUIRED.issubset(reader.fieldnames or []):
            raise ValueError("Missing candidate columns")
        for row in reader:
            if tuple(row[key] for key in SOURCE) != source:
                raise ValueError("Candidate row belongs to a different source/run/stream")
            pid, frame = int(row["persistent_id"]), int(row["frame_index"])
            key = (frame, pid)
            if key in lookup:
                raise ValueError(f"Duplicate candidate key {key}")
            timestamps = tuple(float(row[name]) for name in CLOCKS)
            if clock.setdefault(frame, timestamps) != timestamps:
                raise ValueError(f"Conflicting timestamps for frame {frame}")
            # Keep the overlap fields for the exact Stage 4 join. Append motion at join time.
            original = tuple(row[name] for name in COPIED)
            values = []
            valid = []
            for method in METHODS:
                use = BOOL[row[f"{method}_valid"]]
                raw = row[f"{method}_value"]
                value = float(raw) if raw else np.nan
                if (use != bool(raw) or use != (row[f"{method}_status"] == "valid")
                        or (use and (not np.isfinite(value) or row["input_status"] != "valid"))):
                    raise ValueError(f"Inconsistent {method} candidate at {key}")
                values.append(value)
                valid.append(use)
                coverage[method] += use
            coverage["joint"] += all(valid)
            entry = [frame, timestamps, values, valid, original, None]
            tracks[pid].append(entry)
            lookup[key] = entry
    return tracks, clock, lookup, coverage


def join_stage4(path, lookup):
    """Require a one-to-one join and agreement on each preserved RGB/geometry field."""
    for row in iter_rgb_observations(path):
        key = int(row["frame_index"]), int(row["persistent_id"])
        if key not in lookup:
            raise ValueError(f"Unmatched or duplicate Stage 4 row {key}")
        entry = lookup.pop(key)
        for name, raw in zip(COPIED, entry[4], strict=True):
            expected = row[name]
            if isinstance(expected, bool):
                actual = BOOL[raw]
            elif isinstance(expected, (int, float)):
                actual = float(raw)
            elif expected is None:
                actual = None if raw == "" else raw
            else:
                actual = raw
            if actual != expected:
                raise ValueError(f"Stage 4/5 metadata mismatch at {key}: {name}")
        inherited = (row["match_status"] == "inherited" and row["temporal_match_valid"]
                     and row["correspondence_score_available"])
        entry[4] = [row[name] for name in GEOMETRY]
        entry[5] = (inherited,
                    row["tracking_confidence"] if inherited else None,
                    row["motion_median_pixels"] if inherited else None,
                    row["valid_flow_coverage"] if inherited else None)
    if lookup:
        raise ValueError(f"{len(lookup)} candidate keys lack Stage 4 observations")


def quantiles(values, percentiles):
    finite = [value for value in values if value is not None and np.isfinite(value)]
    return tuple(float(x) for x in np.percentile(finite, percentiles)) if finite else (None,) * len(percentiles)


def tracking_features(observations, inherited):
    area, x, y, *channels = observations.T
    confidence50, confidence05 = quantiles((row[1] for row in inherited), (50, 5))
    motion50, motion95 = quantiles((row[2] for row in inherited), (50, 95))
    support50, support05 = quantiles((row[3] for row in inherited), (50, 5))
    area_step = np.divide(np.abs(np.diff(area)), area[:-1], where=area[:-1] > 0,
                          out=np.full(len(area) - 1, np.nan))
    centroid_step = np.hypot(np.diff(x), np.diff(y))
    rgb_step = np.max(np.abs(np.diff(np.column_stack(channels), axis=0)), axis=1)
    valid_area = np.isfinite(area_step)
    area50, area95 = quantiles(area_step, (50, 95))
    centroid50, centroid95 = quantiles(centroid_step, (50, 95))
    return {
        "inherited_score_count": sum(bool(row[0]) for row in inherited),
        "inherited_score_fraction": sum(bool(row[0]) for row in inherited) / len(inherited),
        "confidence_count": sum(row[1] is not None for row in inherited),
        "confidence_median": confidence50, "confidence_p05": confidence05,
        "motion_count": sum(row[2] is not None for row in inherited),
        "motion_median_pixels": motion50, "motion_p95_pixels": motion95,
        "region_flow_coverage_count": sum(row[3] is not None for row in inherited),
        "region_flow_coverage_median": support50, "region_flow_coverage_p05": support05,
        "area_step_count": int(valid_area.sum()), "area_step_median": area50, "area_step_p95": area95,
        "area_step_gt25_fraction": float(np.mean(area_step[valid_area] > .25)) if valid_area.any() else None,
        "centroid_step_median_pixels": centroid50, "centroid_step_p95_pixels": centroid95,
        "rgb_step_count": len(rgb_step), "max_rgb_channel_step": float(np.max(rgb_step)),
        "rgb_step_gt10_fraction": float(np.mean(rgb_step > 10)),
    }, {"area": area, "centroid_step": centroid_step}


def analyze(tracks, clock, windows, source, config, eligibility_writer):
    rows = []
    samples = {}
    counts = defaultdict(Counter)
    excluded = defaultdict(Counter)
    # Probe IDs affect only which already-computed spectra are retained for display.
    for pid, track in sorted(tracks.items()):
        track.sort(key=lambda entry: entry[0])
        frames = np.array([entry[0] for entry in track])
        valid = np.array([entry[3] for entry in track], dtype=bool)
        for window in windows:
            selected, decisions = eligibility(frames, dict(zip(METHODS, valid.T, strict=True)), window)
            paired = all(decision["eligible"] for decision in decisions.values())
            first, last = window.first_frame, window.stop_frame - 1
            key = dict(zip(SOURCE, source, strict=True)) | {
                "window_index": window.index, "start_seconds": window.start, "end_seconds": window.end,
                "persistent_id": pid, "expected_first_frame": first, "expected_last_frame": last,
                "expected_samples": window.count, "expected_first_decoder_seconds": clock[first][0],
                "expected_last_decoder_seconds": clock[last][0], "expected_first_nominal_seconds": clock[first][1],
                "expected_last_nominal_seconds": clock[last][1], "paired_eligible": paired,
            }
            for method, decision in decisions.items():
                record = key | {"method": method} | decision
                with_header(eligibility_writer, record)
                counts[(window.index, method)]["observed_rows"] += decision["observed_rows"]
                counts[(window.index, method)]["candidate_valid_rows"] += decision["candidate_valid_rows"]
                if not decision["eligible"]:
                    excluded[(window.index, method)][decision["exclusion_reasons"]] += 1
            if not any(decision["eligible"] for decision in decisions.values()):
                continue
            part = track[selected]
            geo, geometry_series = tracking_features(np.array([e[4] for e in part]), [e[5] for e in part])
            midpoint = (window.start + window.end) / 2
            split = int(np.searchsorted([e[1][0] for e in part], midpoint, side="left"))
            for channel, method in enumerate(METHODS):
                if decisions[method]["eligible"]:
                    evidence, spectrum = features(np.array([entry[2][channel] for entry in part]), split, config)
                    for label, data in geometry_series.items():
                        value, status = geometry_concentration(data, evidence["candidate_frequency_hz"], config)
                        evidence[f"{label}_concentration_at_candidate"] = value
                        evidence[f"{label}_concentration_status"] = status
                    record = key | {"method": method} | evidence | geo
                    rows.append(record)
                    if pid in PROBES:
                        samples[(window.index, pid, method)] = (record, spectrum)
    return rows, samples, counts, excluded


def with_header(writer, row):
    if writer.fieldnames is None:
        writer.fieldnames = list(row)
        writer.writeheader()
    writer.writerow(row)


def add_agreement(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["window_index"], row["method"]].append(row)
    return groups


def set_agreement(groups, radius):
    for group in groups.values():
        for population in ("native", "paired"):
            included = [row for row in group if population == "native" or row["paired_eligible"]]
            peaks = {row["persistent_id"]: row["candidate_frequency_hz"] for row in included}
            agreement = peer_agreement(peaks, radius)
            for row in group:
                value = agreement.get(row["persistent_id"], (None, None, None))
                for suffix, item in zip(("matching_peers", "resolved_peers", "agreement_fraction"), value, strict=True):
                    row[f"{population}_{suffix}"] = item


SUMMARY_METRICS = (
    "candidate_frequency_hz", "peak_concentration", "local_ratio_db", "normalized_spectral_entropy",
    "periodicity_correlation", "half_frequency_difference_hz", "confidence_median", "motion_p95_pixels",
    "area_step_gt25_fraction", "rgb_step_gt10_fraction", "area_concentration_at_candidate",
    "centroid_step_concentration_at_candidate", "native_agreement_fraction", "paired_agreement_fraction",
)


def write_window_summary(path, windows, source, groups, counts, excluded, config, ids):
    result = []
    bins = np.linspace(config.low_hz, config.high_hz, 15)
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, None)
        for window in windows:
            for method in METHODS:
                for population in ("native", "paired"):
                    key = window.index, method
                    native = groups.get(key, [])
                    group = [row for row in native if population == "native" or row["paired_eligible"]]
                    resolved = [row["candidate_frequency_hz"] for row in group if row["candidate_frequency_hz"] is not None]
                    histogram, _ = np.histogram(resolved, bins=bins)
                    paired = sum(row["paired_eligible"] for row in native)
                    info = dict(zip(SOURCE, source, strict=True)) | {
                        "window_index": window.index, "start_seconds": window.start, "end_seconds": window.end,
                        "expected_video_samples": window.count, "frequency_spacing_hz": config.fps / window.count,
                        "method": method, "population": population, "total_input_ids": ids,
                        "native_eligible_ids": len(native), "paired_eligible_ids": paired,
                        "population_ids": len(group), "resolved_peaks": len(resolved),
                        "native_observed_rows": counts[key]["observed_rows"],
                        "native_candidate_valid_rows": counts[key]["candidate_valid_rows"],
                        "eligible_candidate_rows": len(group) * window.count,
                        "histogram_edges_hz": bins.tolist(), "histogram_counts": histogram.tolist(),
                        "native_exclusion_reason_combinations": dict(excluded[key]),
                        "spectral_status_counts": dict(Counter(row["spectral_status"] for row in group)),
                        "harmonic_ambiguity_count": sum(row["harmonic_ambiguous"] is True for row in group),
                        "ratio_status_counts": dict(Counter(row["ratio_status"] for row in group)),
                    }
                    for metric in SUMMARY_METRICS:
                        values = [row[metric] for row in group if row[metric] is not None]
                        info[f"{metric}_n"] = len(values)
                        for name, value in zip(("p05", "median", "p95"), quantiles(values, (5, 50, 95)), strict=True):
                            info[f"{metric}_{name}"] = value
                    with_header(writer, {key: json.dumps(value) if isinstance(value, (list, dict)) else value
                                         for key, value in info.items()})
                    result.append(info)
    return result


def plots(folder, windows, rows, samples, config):
    folder.mkdir()
    colors = {"pos": "tab:purple", "chrom": "tab:orange"}
    for pid, name in PROBES.items():
        fig, axes = plt.subplots(2, len(windows), figsize=(4.5 * len(windows), 6),
                                 squeeze=False, layout="constrained")
        for column, window in enumerate(windows):
            spectrum_ax, score_ax = axes[:, column]
            missing = []
            for position, method in enumerate(METHODS):
                item = samples.get((window.index, pid, method))
                if item is None:
                    missing.append(f"{method.upper()} ineligible")
                    continue
                row, spectrum = item
                mode = "paired" if row["paired_eligible"] else "native only"
                if spectrum is not None:
                    freq, psd = spectrum
                    band = (freq >= config.low_hz) & (freq <= config.high_hz)
                    spectrum_ax.plot(freq[band], psd[band], color=colors[method],
                                     label=f"{method.upper()} ({mode})")
                if row["candidate_frequency_hz"] is None:
                    missing.append(f"{method.upper()} {row['spectral_status'].replace('_', ' ')}")
                    continue
                spectrum_ax.scatter(row["candidate_frequency_hz"], row["peak_psd"], color=colors[method], s=20)
                metrics = (row["peak_concentration"], row["periodicity_correlation"])
                x = np.arange(len(metrics)) + (-0.16 if position == 0 else .16)
                score_ax.bar(x, [np.nan if metric is None else metric for metric in metrics],
                             width=.30, color=colors[method])
            if spectrum_ax.lines:
                spectrum_ax.legend(fontsize=8)
            if missing:
                score_ax.text(.5, .05, "\n".join(missing), transform=score_ax.transAxes, ha="center",
                              fontsize=8, bbox={"facecolor": "white", "alpha": .85, "edgecolor": "none"})
            spectrum_ax.set(title=f"{window.start:g}–{window.end:g} s", xlabel="Frequency (Hz)",
                            ylabel="Candidate PSD (native units²/Hz)", xlim=(config.low_hz, config.high_hz))
            score_ax.set(xticks=[0, 1], xticklabels=["Peak concentration", "Periodicity"],
                         ylabel="Score", ylim=(-1.05, 1.05))
        for ax in axes.flat:
            ax.grid(alpha=.2)
        fig.suptitle(f"Fixed probe {pid} | {name}")
        fig.savefig(folder / f"probe_{pid:05d}.png", dpi=135)
        plt.close(fig)

    fig, axes = plt.subplots(len(windows), 3, figsize=(13, 3.4 * len(windows)),
                             squeeze=False, layout="constrained")
    for axes_row, window in zip(axes, windows, strict=True):
        selected = [row for row in rows if row["window_index"] == window.index]
        for method in METHODS:
            native = [row for row in selected if row["method"] == method and row["candidate_frequency_hz"] is not None]
            axes_row[0].scatter([row["candidate_frequency_hz"] for row in native],
                                [row["peak_concentration"] for row in native],
                                s=13, alpha=.58, color=colors[method], label=method.upper())
            geometry = [row for row in native if row["area_step_gt25_fraction"] is not None
                        and row["periodicity_correlation"] is not None]
            axes_row[1].scatter([row["area_step_gt25_fraction"] for row in geometry],
                                [row["periodicity_correlation"] for row in geometry],
                                s=13, alpha=.58, color=colors[method])
        paired = defaultdict(dict)
        for row in selected:
            if row["paired_eligible"] and row["peak_concentration"] is not None:
                paired[row["persistent_id"]][row["method"]] = row["peak_concentration"]
        pairs = [(pid, item) for pid, item in paired.items() if len(item) == 2]
        axes_row[2].plot([0, 1], [0, 1], linestyle=":", color="0.6")
        axes_row[2].scatter([item["pos"] for _, item in pairs], [item["chrom"] for _, item in pairs],
                            s=16, alpha=.65, color="tab:blue")
        for pid, item in pairs:
            if pid in PROBES:
                axes_row[2].annotate(str(pid), (item["pos"], item["chrom"]), fontsize=7, xytext=(3, 3),
                                     textcoords="offset points")
        axes_row[0].set(title=f"{window.start:g}–{window.end:g} s | Native",
                        xlabel="Candidate frequency (Hz)", ylabel="Peak concentration", ylim=(0, 1.02))
        axes_row[1].set(title="Periodicity and geometry", xlabel="Fraction of area steps >25%",
                        ylabel="Periodicity", ylim=(-1.02, 1.02))
        axes_row[2].set(title=f"Paired resolved peaks (n={len(pairs)})", xlabel="POS peak concentration",
                        ylabel="CHROM peak concentration", xlim=(0, 1.02), ylim=(0, 1.02))
        axes_row[0].legend(fontsize=8)
        for ax in axes_row:
            ax.grid(alpha=.2)
    fig.savefig(folder / "window_distributions.png", dpi=140)
    plt.close(fig)


def write_report(path, manifest):
    cfg = manifest["configuration"]
    lines = [
        "# Stage 6 pulsatility and signal-quality diagnostics", "",
        f"Processed **{manifest['input_counts']['observations']:,}** saved observations from "
        f"**{manifest['input_counts']['ids']:,}** tracks at **{cfg['fps']:.6f} FPS**. "
        "The primary signals come from the full Stage 4 run and original CPU Stage 3 maps.", "",
        "## Window coverage and score distributions", "",
        f"Windows are {cfg['window_seconds']:g} s long with a {cfg['stride_seconds']:g} s stride and start at zero. "
        "Both clocks must reach the right endpoint. Frame timestamps are selected with [start, end) "
        "membership and must agree across decoder and nominal clocks. A track needs every expected frame "
        "with a valid candidate for the method. First-to-last sampled span is (N−1)/FPS. "
        "Distribution cells show p05 / median / p95 among resolved peaks.", "",
        "| Window (s) | Samples | Bin width (Hz) | Method | Population | Eligible | Resolved | Peak concentration | Periodicity |",
        "|---|---:|---:|---|---|---:|---:|---|---|",
    ]
    for row in manifest["windows"]:
        def fmt(metric):
            if not row[f"{metric}_n"]:
                return "—"
            return " / ".join(f"{row[f'{metric}_{q}']:.3f}" for q in ("p05", "median", "p95"))
        lines.append(f"| {row['start_seconds']:g}–{row['end_seconds']:g} | {row['expected_video_samples']} | "
                     f"{row['frequency_spacing_hz']:.5f} | {row['method'].upper()} | {row['population']} | "
                     f"{row['population_ids']} | {row['resolved_peaks']} | {fmt('peak_concentration')} | "
                     f"{fmt('periodicity_correlation')} |")
    lines += ["", "The eligibility file accounts for every ID, including tracks absent from a window. The window "
              "summary includes native exclusion reasons, eligible row counts, frequency histograms, per-feature "
              "availability and separate paired distributions. [Eligibility](window_eligibility.csv) · "
              "[Window summary](window_summary.csv) · [Distributions](plots/window_distributions.png)", ""]
    for row in manifest["windows"]:
        if row["population"] == "native" and not row["population_ids"]:
            reasons = row["native_exclusion_reason_combinations"]
            lines.append(f"- {row['method'].upper()} has zero eligible IDs at "
                         f"{row['start_seconds']:g}–{row['end_seconds']:g} s. "
                         f"{reasons.get('invalid_candidate_samples', 0)} IDs cover the expected indices "
                         "and have invalid candidate samples.")
    if manifest["dropped_windows"]:
        lines.append("- Excluded starts: " + ", ".join(
            f"{item['start_seconds']:g}–{item['end_seconds']:g} s ({item['reason'].replace('_', ' ')})"
            for item in manifest["dropped_windows"]
        ) + ".")
    lines += ["", "## Fixed retrospective probes", "",
              "Entries show candidate peak in Hz / concentration / periodicity. Probe labels are attached after scoring.", "",
              "| Window (s) | Probe | POS | CHROM |", "|---|---|---|---|"]
    for row in manifest["probes"]:
        cells = []
        for method in METHODS:
            evidence = row[method]
            if evidence is None:
                cell = "Ineligible"
            elif evidence["candidate_frequency_hz"] is None:
                cell = evidence["spectral_status"].replace("_", " ").title()
            else:
                corr = evidence["periodicity_correlation"]
                cell = (f"{evidence['candidate_frequency_hz']:.3f} / {evidence['peak_concentration']:.3f} / "
                        + (f"{corr:.3f}" if corr is not None else "—"))
            cells.append(cell)
        lines.append(f"| {row['start_seconds']:g}–{row['end_seconds']:g} | "
                     f"[{row['id']} {row['label']}](plots/probe_{row['id']:05d}.png) | "
                     + " | ".join(cells) + " |")
    lines += ["", "## Methods and limitations", "",
              f"- Linear detrending, periodic Hann, one-sided PSD density, NFFT=N. The search is "
              f"{cfg['low_hz']:g}–{cfg['high_hz']:g} Hz for both methods. Peak prominence is measured on the "
              "in-band PSD. Spectral entropy is Shannon entropy on the normalized in-band bins divided by "
              "log of the bin count. The strongest in-band bin must be an interior local peak. "
              "[SciPy signal processing](https://docs.scipy.org/doc/scipy/tutorial/signal.html)",
              f"- Concentration integrates PSD × df within ±{cfg['peak_radius_hz']:g} Hz of the peak over "
              "total in-band power. The dB ratio compares that share to the residual share with "
              f"a {cfg['ratio_fraction_floor']:g} share floor and explicit saturation flags. "
              f"The minimum usable band power is max({cfg['band_power_floor']:g}, "
              f"{cfg['band_fraction_floor']:g} × total PSD power) to guard numerical leakage. "
              "Amplitude and out-of-band power are excluded from quality comparisons. "
              f"A competing local peak near half or twice the frequency within max(df, {cfg['peak_radius_hz']:g} Hz) "
              f"and at least {cfg['harmonic_power_fraction']:.0%} of the dominant bin power flags ambiguity.",
              f"- Periodicity uses overlap-normalized Pearson correlation of the detrended candidate at "
              f"integer lags within ±{cfg['lag_fraction']:.0%} of FPS divided by the peak frequency, "
              "restricted to plausible band lags. Consistency uses separately detrended halves split at the "
              "absolute window midpoint. Both half-bin widths and resolution statuses are exported.",
              "- The geometry diagnostic integrates detrended area and frame-to-frame centroid displacement "
              "PSD near the candidate frequency within the same band. Area changes divide the absolute step by "
              "the preceding area. The RGB-step fraction counts steps whose largest absolute channel change "
              "exceeds 10 decoder levels. Confidence, motion and flow support use the available inherited "
              "rows from an exact Stage 4 join. Flow coverage is region-level metadata.",
              f"- Peak agreement excludes the evaluated ID and uses a ±{cfg['peer_radius_hz']:g} Hz tolerance among "
              "resolved peers in each population and method. Unresolved peers are excluded from the denominator "
              "and an empty denominator yields unavailable agreement. Shared motion or illumination can produce "
              "agreement and periodicity. [Bobbia et al.](https://openaccess.thecvf.com/content_cvpr_2018_workshops/papers/w27/Bobbia_Real-Time_Temporal_Superpixels_CVPR_2018_paper.pdf)",
              "- Stage 3 tissue correspondence and Stage 1 reference synchronization remain unverified. "
              "Stage 3.2 short clips and optional spatial heatmaps were omitted. Features remain separate "
              "and physiological validity is unresolved.", "",
              "## Runtime, tests and integrity", ""]
    lines.extend(f"- {key.replace('_', ' ')}: {seconds:.3f} s" for key, seconds in manifest["runtime_seconds"].items())
    lines += ["", f"Verified SHA-256 digests for {len(manifest['input_sha256'])} inputs and "
              f"recorded digests for {len(manifest['output_sha256'])} output files. The report and manifest "
              "describe the output digest set. [Manifest](stage6_summary.json)",
              "", "```powershell", *manifest["test_commands"], manifest["command"], "```", "",
              "The measured test output is in [test_results.txt](test_results.txt).", ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def run(args):
    started = perf_counter()
    if args.output.exists():
        raise FileExistsError(f"Choose a new output directory: {args.output}")
    stage5 = json.loads(args.stage5_summary.read_text(encoding="utf-8"))
    stage4 = json.loads(args.stage4_summary.read_text(encoding="utf-8"))
    if stage4["status"] != "complete_video" or stage4["schema"]["format"] != "temporal-superpixel-rgb-v1":
        raise ValueError("Expected the complete Stage 4 RGB provenance")
    sources = stage5["input_sha256"]
    rgb_path = args.rgb_input or next(
        (Path(item) for item in sources if Path(item).parent == args.stage4_summary.parent
         and item.endswith(".csv.gz")), None
    )
    if rgb_path is None:
        raise ValueError("Could not resolve Stage 4 RGB input from Stage 5 provenance")
    candidate = discover_table(args.stage5_summary, stage5["output_inventory"])
    source = primary_source(stage5)
    inputs = (args.stage4_summary, rgb_path, args.stage5_summary, candidate)
    hashes = {path.as_posix(): sha256_file(path) for path in inputs}
    for path in (args.stage4_summary, rgb_path):
        known = sources.get(path.as_posix())
        if known and hashes[path.as_posix()] != known:
            raise ValueError(f"Stage 4 input digest differs from Stage 5 provenance: {path}")
    fps = float(stage4["fps_metadata"])
    if fps != stage5["configuration"]["fps"]:
        raise ValueError("Stage 4 and 5 FPS differ")
    config = Config(fps, args.window_seconds, args.stride_seconds, args.low_hz, args.high_hz,
                    args.peak_radius_hz, args.peer_radius_hz)
    parameters = (fps, args.window_seconds, args.stride_seconds, args.low_hz, args.high_hz,
                  args.peak_radius_hz, args.peer_radius_hz)
    if (not np.isfinite(parameters).all() or not 0 < args.low_hz < args.high_hz < fps / 2
            or min(config.window_seconds, config.stride_seconds, config.peak_radius_hz, config.peer_radius_hz) <= 0):
        raise ValueError("Use positive window, stride and radii with 0 < low Hz < high Hz < Nyquist")
    phase = perf_counter()
    tracks, clock, lookup, coverage = read_candidates(candidate, source)
    candidate_seconds = perf_counter() - phase
    observations = len(lookup)
    frames = sorted(clock)
    decoder, nominal = np.array([clock[frame] for frame in frames]).T
    windows, dropped, timing = plan_windows(frames, decoder, nominal, config)
    if not windows:
        raise ValueError("No complete analysis windows on the verified video timeline")
    expected = stage5["streams"]["/".join(source)]
    if (len(frames) != expected["frames"] or len(frames) != stage4["frames"]
            or observations != expected["counts"]["observations"] or len(tracks) != expected["counts"]["ids"]
            or any(coverage[key] != expected["counts"][f"{key}_usable_samples"] for key in (*METHODS, "joint"))
            or decoder[0] != stage4["first_decoder_seconds"] or decoder[-1] != stage4["last_decoder_seconds"]):
        raise ValueError("Primary table counts or timestamps disagree with provenance")
    phase = perf_counter()
    join_stage4(rgb_path, lookup)
    join_seconds = perf_counter() - phase
    args.output.mkdir(parents=True, exist_ok=False)
    phase = perf_counter()
    with (args.output / "window_eligibility.csv").open("w", encoding="utf-8", newline="") as output:
        rows, samples, counts, excluded = analyze(tracks, clock, windows, source, config, csv.DictWriter(output, None))
    groups = add_agreement(rows)
    set_agreement(groups, config.peer_radius_hz)
    analysis_seconds = perf_counter() - phase
    with gzip.open(args.output / "pulsatility_features.csv.gz", "wt", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, None)
        for row in rows:
            with_header(writer, row)
        if not rows:
            output.write("source,run,stream,window_index,persistent_id,method,spectral_status\r\n")
    summaries = write_window_summary(args.output / "window_summary.csv", windows, source, groups, counts, excluded,
                                     config, len(tracks))
    phase = perf_counter()
    plots(args.output / "plots", windows, rows, samples, config)
    plot_seconds = perf_counter() - phase
    output_test_log = args.output / "test_results.txt"
    test_text = args.test_results.read_text(encoding="utf-8-sig") if args.test_results else "No test log supplied.\n"
    output_test_log.write_text(test_text, encoding="utf-8")
    if any(sha256_file(path) != hashes[path.as_posix()] for path in inputs):
        raise RuntimeError("Source artifacts changed while processing")
    outputs = {path.relative_to(args.output).as_posix(): sha256_file(path)
               for path in sorted(args.output.rglob("*")) if path.is_file()}
    diagnostics = [{"id": pid, "label": label, "start_seconds": window.start, "end_seconds": window.end,
                    **{method: samples[(window.index, pid, method)][0]
                       if (window.index, pid, method) in samples else None for method in METHODS}}
                   for window in windows for pid, label in PROBES.items()]
    manifest = {
        "stage": 6, "configuration": asdict(config), "source": dict(zip(SOURCE, source, strict=True)),
        "input_counts": {"observations": observations, "ids": len(tracks), "frames": len(frames),
                         "candidate_coverage": dict(coverage)},
        "input_sha256": hashes, "output_sha256": outputs, "timing": timing, "dropped_windows": dropped,
        "windows": summaries, "probes": diagnostics, "feature_rows": len(rows),
        "eligibility_rows_expected": len(windows) * len(tracks) * len(METHODS),
        "software": {"python": sys.version.split()[0], "numpy": np.__version__, "scipy": scipy.__version__,
                     "matplotlib": matplotlib.__version__, "device": "CPU"},
        "limitations": ["Reference-free features do not establish physiological origin",
                        "Original CPU Stage 3 regions with unverified tissue correspondence",
                        "Stage 1 reference synchronization remains unverified"],
        "runtime_seconds": {"candidate_load": candidate_seconds, "stage4_join": join_seconds,
                            "eligibility_features_and_peers": analysis_seconds, "plots": plot_seconds,
                            "overall_before_final_reports": perf_counter() - started},
        "test_commands": [line.removeprefix("COMMAND: ") for line in test_text.splitlines()
                          if line.startswith("COMMAND: ")],
        "command": "..\\.venv-cuda\\Scripts\\python.exe " + " ".join(sys.argv),
        "stage32_short_clips": "omitted", "heatmaps": "omitted",
    }
    (args.output / "stage6_summary.json").write_text(json.dumps(manifest, indent=2, allow_nan=False), encoding="utf-8")
    write_report(args.output / "stage6_verification_report.md", manifest)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage5-summary", type=Path, default=Path("outputs/stage5/stage5_summary.json"))
    parser.add_argument("--stage4-summary", type=Path, default=Path("outputs/stage4/stage4_summary.json"))
    parser.add_argument("--rgb-input", type=Path, help="Override the Stage 4 CSV.gz path in Stage 5 provenance")
    parser.add_argument("--output", type=Path, default=Path("outputs/stage6"))
    parser.add_argument("--window-seconds", type=float, default=20.0)
    parser.add_argument("--stride-seconds", type=float, default=10.0)
    parser.add_argument("--low-hz", type=float, default=.7)
    parser.add_argument("--high-hz", type=float, default=3.5)
    parser.add_argument("--peak-radius-hz", type=float, default=.10)
    parser.add_argument("--peer-radius-hz", type=float, default=.10)
    parser.add_argument("--test-results", type=Path, help="Copy verified unittest and smoke logs into the report")
    args = parser.parse_args()
    run(args)
    print(f"Stage 6 complete: {args.output.resolve()}")


if __name__ == "__main__":
    main()
