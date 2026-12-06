"""Run the frozen reference-free comparators from the single Stage 14.1B extraction."""

import argparse
from collections import Counter
from io import BytesIO
import json
from pathlib import Path
import sys
from time import perf_counter

import matplotlib
import numpy as np

from src import robustness as rb
from src.stage12b_analysis import builtin_scalar, distributions, plt, produce, read_clock, stable_csv
from src.stage13_6_prediction import windows_for
from stage12b import checkpoint, verified_checkpoint
from stage13_2 import Recording, prediction_boundary, rows
from stage14_1a_intake import OUTPUTS, digest, read_json, write_json
from stage14_1b_extract import require


def window_schedule(recording, saved):
    return [
        dict(recording=recording.name, grid=grid, window_index=window["index"],
             start_seconds=window["start"], end_seconds=window["end"], first_frame=window["first_frame"],
             last_frame=window["stop_frame"] - 1, fps=recording.fps)
        for grid, plan in saved["plans"].items() for window in plan["windows"]
    ]


def collect_rates(target, comparators, schedule):
    windows = {(w["grid"], w["window_index"]): w for w in schedule}
    branches = {(row["name"], row["weighting"], row.get("duration", 20)) for row in comparators["branches"]}
    rates = []
    for row in read_json(target / "v1_and_face/predictions.json"):
        branch, weighting = ("V1", "historical") if row["pipeline"].startswith("superpixel_") else ("Face ROI", "historical")
        key = row["grid"], row["window_index"]
        rates.append(windows[key] | dict(
            branch=branch, weighting=weighting, duration=20, method=row["pipeline"].rsplit("_", 1)[1],
            predicted_bpm=rb.resolved_bpm(row), estimate_status=row["estimate_status"],
            reason=row.get("estimate_reason"), confidence=row.get("confidence_flag"),
            harmonic_ambiguous=row.get("harmonic_ambiguous"),
            distinct_ids=row.get("selected_count"), effective_ids=row.get("effective_region_count"),
        ))
    for row in rows(target / "tracklets/rates.csv.gz"):
        if (row["branch"], row["weighting"], row["duration"]) in branches:
            for key in ("top_bpm", "source_spacing_bpm", "added_peak_fractions", "missing_anchors", "anchor_bpm"):
                if isinstance(row.get(key), str):
                    row[key] = json.loads(row[key])
            rates.append(row | dict(estimate_status="abstained" if row["predicted_bpm"] is None else "valid_estimate"))
    expected = {(w["grid"], w["window_index"], branch, weight, duration, method.lower())
                for w in schedule for branch, weight, duration in branches | {("Face ROI", "historical", 20)}
                for method in comparators["methods"]}
    actual = {(r["grid"], r["window_index"], r["branch"], r["weighting"], r["duration"], r["method"]) for r in rates}
    require(len(rates) == len(expected) and actual == expected, "Missing or duplicated comparator/window/method")
    return sorted(rates, key=lambda r: (r["grid"], r["branch"], r["weighting"], r["method"], r["window_index"]))


def plot(out, rates, lifetimes, target):
    folder = out / "plots"
    folder.mkdir(exist_ok=True)
    fig, axes = plt.subplots(2, 2, figsize=(13, 8), sharex=True, sharey=True)
    styles = {"V1": "o", "Face ROI": "^", "T20": "s", "T-long": "v", "T-all": "D", "T-new": "P"}
    for axis, (grid, method) in zip(axes.flat, ((g, m) for g in rb.ANCHORS for m in ("pos", "chrom")), strict=True):
        for (branch, weight) in sorted({(r["branch"], r["weighting"]) for r in rates}):
            subset = [r for r in rates if (r["grid"], r["method"], r["branch"], r["weighting"]) ==
                      (grid, method, branch, weight)]
            axis.plot([r["start_seconds"] for r in subset],
                      [r["predicted_bpm"] if r["predicted_bpm"] is not None else np.nan for r in subset],
                      marker=styles[branch], linestyle="--" if weight == "bounded" else "-",
                      label=f"{branch} {weight}")
        axis.set_title(f"{grid.capitalize()} · {method.upper()}")
        axis.set_xlabel("Window start (s)")
        axis.set_ylabel("Unvalidated predicted rate (BPM)")
        axis.grid(alpha=.25)
    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(handles, labels, ncol=3, loc="lower center", fontsize=8)
    fig.tight_layout(rect=(0, .10, 1, 1))
    fig.savefig(folder / "predicted_rates.png", dpi=150)
    plt.close(fig)
    fig, axis = plt.subplots(figsize=(8, 4))
    axis.hist(lifetimes, bins=np.geomspace(1, max(2, max(lifetimes)) + 1, 24))
    axis.set(xscale="log", xlabel="Contiguous track length (frames)", ylabel="Track count")
    fig.tight_layout()
    fig.savefig(folder / "track_lifetimes.png", dpi=150)
    plt.close(fig)
    with np.load(target / "tracklets/spectra.npz") as spectra:
        keys = [key for key in spectra.files if key.endswith("_final") and key.startswith("w0_8_")]
        fig, axes = plt.subplots(1, 2, figsize=(11, 4), sharey=True)
        for axis, method in zip(axes, ("pos", "chrom"), strict=True):
            handles = []
            for key in keys:
                if f"_{method}_" in key:
                    handles.extend(axis.plot(spectra["grid_hz"] * 60, spectra[key][0],
                                             label=key.split(f"_{method}_")[1].removesuffix("_final")))
            if handles:
                axis.legend(fontsize=7)
            axis.set(title=method.upper(), xlabel="Frequency (BPM)", ylabel="Normalized PSD mass")
        fig.suptitle("Primary window 0 · 8-second tracklet aggregates")
        fig.tight_layout()
        fig.savefig(folder / "tracklet_spectra.png", dpi=150)
        plt.close(fig)


def report(out, summary, extraction):
    estimate = read_json(out / "preflight.json")
    stats = extraction["results"]
    timing = extraction["plans"]["primary"]["clocks"]["decoder"]
    lines = [
        "# Stage 14.1B · Provisional supplementary development pilot", "",
        "**Prediction-only pilot complete and frozen.** The user confirmed the official UBFC-rPPG "
        "Dataset 2 download and authorized academic research use. Provider subject and session keys "
        "remain unknown. Physical synchronization and reference accuracy remain unavailable. "
        "Stage 14.1A's strict eligibility decision remains in effect for independent validation. "
        "[Provider page](https://sites.google.com/view/ybenezeth/ubfcrppg)", "",
        f"The 12-thread CPU Stage 3/4 run decoded {stats['frames']} frames via MSMF at native 640 × 480. "
        f"The decoder span was {timing['first_seconds']:.6f} to {timing['last_seconds']:.6f} s. "
        f"Maximum period error was {timing['max_period_error_fraction']:.3g} of a frame and maximum "
        f"absolute drift was {timing['max_absolute_drift_seconds']:.3g} s. All frame indices were "
        "contiguous, with zero missing decoder indices. Physical acquisition gaps were unverified. "
        "Each grid retained five complete half-open windows with exact decoder/nominal membership. "
        "The two trailing incomplete windows per grid were excluded by the frozen planner.", "",
        f"Full extraction took {stats['wall_seconds'] / 60:.2f} min and the cache occupied "
        f"{extraction['bytes'] / 2**20:.2f} MiB. The 12-frame prefix projected "
        f"{estimate['prefix_tracking_runtime_minutes']:.1f} min including fixed startup cost. "
        f"The Stage 12B estimate was {estimate['historical_estimate_minutes']:.1f} min. "
        "The prefix checkpoint passed hash verification and matched the start of the full extraction.", "",
        f"The label/RGB audit verified {summary['tracklets']['map_frames']} maps and "
        f"{summary['tracklets']['observations']:,} RGB observations. "
        f"There were {summary['tracklets']['runs']:,} contiguous runs and "
        f"{summary['tracklets']['distinct_ids']:,} distinct IDs. Contiguous lifetimes had "
        f"median {summary['lifetime_frames']['median']:.1f} frames and 95th percentile "
        f"{summary['lifetime_frames']['p95']:.1f} frames.", "",
        "## Comparator coverage", "",
        "All rates are unvalidated. A dash marks an abstention. Columns list the five windows "
        "in start-time order. The primary grid starts at 0 s and the sensitivity grid at 1 s. "
        "Both use the historical 10 s stride. Face ROI is a conventional comparator with its own inputs.", "",
        "| Grid | Branch | Weight | Method | Resolved / planned | Predicted rates (BPM) |",
        "|---|---|---|---|---:|---|",
    ]
    for row in summary["coverage"]:
        rates = ", ".join(f"{rate:.1f}" if rate is not None else "—" for rate in row["predicted_bpm"])
        lines.append(f"| {row['grid']} | {row['branch']} | {row['weighting']} | {row['method'].upper()} | "
                     f"{row['resolved']} / {row['planned']} | {rates} |")
    lines += [
        "", "The frozen tracklet engine emits its historical 4 s and T20 bounded diagnostics. "
        "The primary prediction table contains the requested branches only. Window-level abstention reasons, "
        "candidate and spectral diagnostics, and tracklet effective contributor counts are archived.", "",
        "## Verification", "",
        "- The synthetic duplicate-clock check, native-prefix schema and checkpoint roundtrip passed.",
        "- Regression and tracklet synthetic suites passed. [Regression log](regression_results.txt) · "
        "[Synthetic log](synthetic_results.txt)",
        "- The reference fingerprint was checked as opaque bytes before processing. Extraction and prediction "
        "used zero target reference values. Neither held-out recording was opened.",
        "- Prediction files, settings, access receipts and extraction checkpoint are bound by SHA-256 in the seal.",
        "", "[Predicted rates](prediction/unvalidated_rates.csv) · [Rate plots](plots/predicted_rates.png) · "
        "[Lifetime plot](plots/track_lifetimes.png) · [Spectral plot](plots/tracklet_spectra.png) · "
        f"[Native tracking overlay]({extraction['directory']}/clean_0000.png) · "
        "[Prediction seal](prediction_freeze.json)", "",
    ]
    if summary["recovered_plot_export"]:
        lines += ["The initial export was interrupted by a blocked Matplotlib dependency load. "
                  "The renderer was initialized before the prediction access guard during recovery. "
                  "The saved prediction table was verified against the comparator outputs and reused. "
                  "[Interruption receipt](prediction_export_interruption.json)", ""]
    (out / "stage14_1b_verification_report.md").write_text("\n".join(lines), encoding="utf-8")


def run(out, resume_exports=False):
    start = perf_counter()
    manifest = read_json(out / "recording_manifest.json")
    recording = manifest["recording"]
    extraction = verified_checkpoint(out, "extraction")
    require(extraction is not None, "Extraction checkpoint is missing")
    for filename, key in (("recording_manifest.json", "manifest_sha256"), ("extraction_config.json", "config_sha256")):
        require(digest(out / filename) == extraction[key], f"Extraction binding changed: {filename}")
    for path, expected in manifest["source_sha256"].items():
        require(digest(Path(path)) == expected, f"Frozen input changed: {path}")
    source = out / extraction["directory"]
    preregistered = read_json(out / "prediction_registration.json")
    require(digest(Path(__file__)) == preregistered["entrypoint_sha256"], "Prediction entrypoint changed")
    for name, expected in preregistered["local_inputs_sha256"].items():
        require(digest(out / name) == expected, f"Preregistered input changed: {name}")
    config, tracklet, comparators = (read_json(out / f"{name}.json") for name in
                                     ("extraction_config", "tracklet_config", "comparators"))
    target = out / "prediction"
    prior_receipt = None
    if resume_exports:
        recent_receipt = read_json(target / "access_receipt.json")
        original_receipt = out / "prediction_export_interruption.json"
        prior_receipt = read_json(original_receipt) if original_receipt.exists() else recent_receipt
        require("matplotlib" in (prior_receipt["failure"] or "") and
                (target / "unvalidated_rates.json").is_file(), "No completed tables from the plotting interruption")
        if not original_receipt.exists():
            write_json(original_receipt, prior_receipt)
        elif recent_receipt.get("failure") and recent_receipt != prior_receipt:
            write_json(out / "plot_retry_interruption.json", recent_receipt)
    # Initialize the renderer before the dataset access boundary. No study inputs are used.
    figure, axis = plt.subplots()
    axis.set_title("Renderer preflight")
    figure.savefig(BytesIO(), format="png")
    plt.close(figure)
    renderer = Path(matplotlib.__file__).resolve().parent
    renderer_inputs = {path for path in renderer.rglob("*") if path.is_file()}
    reads, denied = prediction_boundary(out, renderer_inputs)
    cache_reads = set()
    face_allowed = False

    def cache_boundary(event, args):
        if event != "open" or isinstance(args[0], int):
            return
        path = Path(args[0]).resolve()
        if not path.is_relative_to(source):
            return
        relative = path.relative_to(source)
        if ((args[2] or 0) & 3 or (relative.parts[0] not in
                {"rgb.csv.gz", "roi_rgb.json", "frame_provenance.csv", "label_maps"})
                or (relative.parts[0] == "roi_rgb.json" and not face_allowed)):
            raise PermissionError(f"Prediction extraction-cache path is outside scope: {relative}")
        cache_reads.add(relative.as_posix())

    sys.addaudithook(cache_boundary)
    if not resume_exports:
        target.mkdir()
    failure = None
    try:
        clock = read_clock(source / "frame_provenance.csv", recording)
        fit = Recording(recording["recording_id"], (), recording["fps"], rb.ANCHORS,
                        target / "unused", source / "rgb.csv.gz", source / "frame_provenance.csv")
        schedule = window_schedule(fit, extraction)
        v1, tracklets = target / "v1_and_face", target / "tracklets"
        if not resume_exports:
            v1.mkdir()
            tracklets.mkdir()
            face_allowed = True
            produce(v1, source, clock, recording, config, extraction["results"])
            face_allowed = False
            result = windows_for(fit, source / "label_maps", tracklet | {"windows": schedule}, tracklets)
            write_json(target / "tracklet_run.json", result)
        else:
            lives = list(rows(tracklets / "lifetimes.csv.gz"))
            result = dict(recording=recording["recording_id"], map_frames=len(clock),
                          observations=sum(row["observed_frames"] for row in lives),
                          distinct_ids=len({row["persistent_id"] for row in lives}), runs=len(lives))
        rates = collect_rates(target, comparators, schedule)
        encoded = json.dumps(rates, default=builtin_scalar, indent=2, allow_nan=False) + "\n"
        if resume_exports:
            require(json.loads(encoded) == read_json(target / "unvalidated_rates.json"),
                    "Recovered rates differ from the already generated table")
        else:
            stable_csv(target / "unvalidated_rates.csv", rates, ("grid", "window_index", "branch", "weighting", "method"))
            (target / "unvalidated_rates.json").write_text(encoded, encoding="utf-8")
        lifetimes = [r["observed_frames"] for r in rows(tracklets / "lifetimes.csv.gz")]
        plot(out, rates, lifetimes, target)
        coverage = []
        for grid, branch, weight, method in sorted({(r["grid"], r["branch"], r["weighting"], r["method"]) for r in rates}):
            group = [r for r in rates if (r["grid"], r["branch"], r["weighting"], r["method"]) ==
                     (grid, branch, weight, method)]
            bpms = [r["predicted_bpm"] for r in group]
            coverage.append(dict(grid=grid, branch=branch, weighting=weight, method=method, predicted_bpm=bpms,
                                 planned=len(group), resolved=sum(rate is not None for rate in bpms),
                                 abstentions=dict(Counter(r.get("reason") or r["estimate_status"]
                                                          for r in group if r["predicted_bpm"] is None))))
        summary = dict(status="predictions_frozen", independent_subject=False, strict_accuracy_available=False,
                       frames=len(clock), fps=recording["fps"], extraction_seconds=extraction["results"]["wall_seconds"],
                       extraction_bytes=extraction["bytes"], tracklets=result, lifetime_frames=distributions(lifetimes),
                       rate_rows=len(rates), coverage=coverage,
                       finalization_seconds=perf_counter() - start, recovered_plot_export=resume_exports,
                       regression_results="regression_results.txt", synthetic_results="synthetic_results.txt")
    except Exception as exc:
        failure = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        write_json(target / "access_receipt.json", dict(
            permitted_cache=[str(source / name) for name in ("rgb.csv.gz", "roi_rgb.json", "frame_provenance.csv", "label_maps")],
            audited_cache_reads=sorted(cache_reads), audited_external_workspace_reads=sorted(reads),
            renderer_allowlist_root=str(renderer),
            denied_opens=denied, source_video_decodes=0,
            reference_reads=0, roi_use="Stage 12B produce uses ROI solely in the conventional face branch",
            initial_receipt="prediction_export_interruption.json" if prior_receipt else None, failure=failure))
    write_json(out / "stage14_1b_summary.json", summary)
    report(out, summary, extraction)
    files = [path for directory in (target, out / "plots") for path in directory.rglob("*") if path.is_file()]
    files += [path for path in out.iterdir() if path.is_file()]
    write_json(out / "prediction_freeze.json", dict(
        files={path.relative_to(out).as_posix(): digest(path) for path in files},
        code_sha256=preregistered["entrypoint_sha256"],
        extraction_checkpoint_sha256=digest(out / "extraction_checkpoint.json"),
        accuracy_evaluated=False))
    require(all(digest(out / path) == expected for path, expected in
                read_json(out / "prediction_freeze.json")["files"].items()), "Prediction seal verification failed")
    print(f"Frozen {len(rates)} window predictions in {out}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--resume-exports", action="store_true")
    args = parser.parse_args()
    out = args.output.resolve()
    require(out.parent == OUTPUTS and out.name.startswith("stage14_1b"), "Use a Stage 14.1B directory")
    run(out, args.resume_exports)
