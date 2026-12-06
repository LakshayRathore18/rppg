"""Evaluate the V2.02 transfer only after validating the video-only seal."""

from math import fsum, sqrt
import sys
from time import perf_counter

import numpy as np

from src.colour_grouping import WINDOW_KEY
from src.v2_01_evaluation import TARGETS, grouped, joined_errors, typed_rate
from stage14_1d_audit import clock_flags, collapse, integrate, parse
from stage14_1e_evaluate import reference_windows, synthetic
from v2_01 import (WORKSPACE, digest, key, read_boundary, read_json, read_table, require, unique, verify,
                   write_json, write_table)
from v2_02 import OUT, PRIOR, archived_text, git
from v2_02_transfer import PHASE_DIR, REFERENCE_POLICY, check_rate_population, plt


CONTROLS = (("G0", "single"), ("G1", "equal"), ("G1", "bounded"), ("G2", "equal"), ("Face ROI", "single"))
METHOD_FIELDS = ("grid", "method", "branch", "weighting", "target")


def validate_seal(directory):
    seal = read_json(directory / "prediction_freeze.json")
    require(seal["reference_values_accessed"] is False, "Prediction boundary failed")
    expected = seal["files"]
    mandatory = {"predictions.csv", "planned_windows.json", "input_provenance.json",
                 "prediction_access_receipt.json", "spatial_cache.npz", "face_cache.npz"}
    require(mandatory <= expected.keys() and all((directory / n).parent == directory for n in expected),
            "Prediction seal incomplete or contains external paths")
    verify({directory / name: token for name, token in expected.items()})
    return seal


def accuracy(errors):
    count = len(errors)
    result = dict(mae_bpm=fsum(abs(e) for e in errors) / count if count else None,
                  rmse_bpm=sqrt(fsum(e**2 for e in errors) / count) if count else None,
                  bias_bpm=fsum(errors) / count if count else None)
    result.update({f"within_{n}": sum(abs(e) <= n for e in errors) for n in (3, 5, 10)})
    return result


def metrics(errors):
    for identity, rows in grouped(errors, METHOD_FIELDS):
        signed = [r["signed_error_bpm"] for r in rows if r["signed_error_bpm"] is not None]
        yield dict(zip(METHOD_FIELDS, identity, strict=True)) | dict(
            recording=rows[0]["recording"], planned=len(rows),
            resolved=sum(r["predicted_bpm"] is not None for r in rows),
            reference_supported=sum(r["reference_bpm"] is not None for r in rows),
            jointly_supported=len(signed)) | accuracy(signed)


def matched_metrics(errors):
    fields = (*WINDOW_KEY, "method", "branch", "weighting", "target")
    lookup = unique(errors, fields)
    for identity, rows in grouped([r for r in errors if (r["branch"], r["weighting"]) == ("G2", "bounded")],
                                  METHOD_FIELDS):
        for branch, weight in CONTROLS:
            pairs = [(r, lookup[(*key(r), r["method"], branch, weight, r["target"])]) for r in rows]
            joint = [(a["signed_error_bpm"], b["signed_error_bpm"]) for a, b in pairs
                     if None not in (a["signed_error_bpm"], b["signed_error_bpm"])]
            variant = accuracy([a for a, _ in joint])
            control = accuracy([b for _, b in joint])
            resolved = sum(a["predicted_bpm"] is not None for a in rows)
            control_resolved = sum(b["predicted_bpm"] is not None for _, b in pairs)
            both_resolved = sum(None not in (a["predicted_bpm"], b["predicted_bpm"]) for a, b in pairs)
            yield dict(zip(METHOD_FIELDS, identity, strict=True)) | dict(
                recording=rows[0]["recording"], control=branch, control_weighting=weight, planned=len(rows),
                reference_supported=sum(a["reference_bpm"] is not None for a in rows),
                variant_resolved=resolved, control_resolved=control_resolved, both_resolved=both_resolved,
                variant_only_resolved=resolved-both_resolved, control_only_resolved=control_resolved-both_resolved,
                jointly_supported=len(joint), delta_mae_bpm=variant["mae_bpm"]-control["mae_bpm"] if joint else None
            ) | {f"variant_{k}": v for k, v in variant.items()} | {f"control_{k}": v for k, v in control.items()}


def diagnostics(windows, raw):
    _, hr, raw_clock = parse(raw)
    require(not clock_flags(raw_clock), "Reference clock has invalid order, span or cadence")
    t, values = collapse(raw_clock, hr)
    plans = [w | dict(rebased_start_seconds=w["start_seconds"]-w["decoder_origin_seconds"],
                      rebased_end_seconds=w["end_seconds"]-w["decoder_origin_seconds"]) for w in windows]
    nominal = {key(w): integrate(t, values, w["start_seconds"], w["end_seconds"])[0] for w in windows}
    detail, targets, _, metadata = reference_windows(plans, raw, nominal)
    for row in detail:
        row["raw_nominal_zero_reported_hr_bpm"] = row.pop("archived_reported_hr_bpm")
        row["spectral_minus_raw_nominal_zero_reported_bpm"] = row.pop("spectral_minus_archived_reported_bpm")
        row["reported_hr_unreliable"] = (row["reported_hr_below_42_samples"] > 0
                                          or row["rebased_reported_hr_bpm"] is None)
        # Preserve aggregate beat validation and native spectral bins without exporting interval streams.
        row.pop("positive_intervals_seconds", None)
        row.pop("negative_intervals_seconds", None)
    for row in targets:
        if row["target"] == "archived_reported_hr":
            row["reference_reason"] = None if row["reference_bpm"] is not None else "raw_nominal_zero_unsupported"
    return detail, targets, metadata


def write_plots(out, errors, metrics_rows):
    colours = {"G2 bounded": "#176d77", "G2 equal": "#935e98", "G0 single": "#c47536",
               "Face ROI single": "#4871a7"}
    fig, panels = plt.subplots(2, 1, sharex=True, figsize=(8, 6), layout="constrained")
    for method, ax in zip(("chrom", "pos"), panels, strict=True):
        primary = [r for r in errors if (r["target"], r["grid"], r["method"]) == ("spectral", "primary", method)]
        baseline = [r for r in primary if (r["branch"], r["weighting"]) == ("G0", "single")]
        ax.plot([r["start_seconds"] for r in baseline], [r["reference_bpm"] for r in baseline],
                "k--o", label="Contact FFT")
        for label, colour in colours.items():
            rows = [r for r in primary if f"{r['branch']} {r['weighting']}" == label]
            ax.plot([r["start_seconds"] for r in rows], [r["predicted_bpm"] for r in rows],
                    marker="o", color=colour, label=label)
        ax.set(ylabel=f"{method.upper()} rate (BPM)")
        ax.grid(alpha=.2)
    panels[0].legend(ncol=3, fontsize=8)
    panels[-1].set(xlabel="Primary 20-second window start (s)")
    fig.savefig(out / "primary_rates.png", dpi=140)
    plt.close(fig)

    fig, panels = plt.subplots(2, 2, figsize=(9, 6), sharey=True, layout="constrained")
    for method, (mae_ax, count_ax) in zip(("chrom", "pos"), panels, strict=True):
        rows = [r for r in metrics_rows if (r["target"], r["grid"], r["method"]) == ("spectral", "primary", method)]
        labels = [f"{r['branch']} {r['weighting']}" for r in rows]
        ids = np.arange(len(rows))
        mae_ax.barh(ids, [r["mae_bpm"] or 0 for r in rows], color="#176d77")
        for i, row in enumerate(rows):
            if row["mae_bpm"] is None:
                mae_ax.text(.1, i, "Unavailable", va="center", fontsize=8)
        count_ax.barh(ids, [r["planned"] for r in rows], color="#e1e5e8", label="Planned")
        count_ax.barh(ids, [r["resolved"] for r in rows], color="#6e9ac3", label="Resolved")
        count_ax.barh(ids, [r["jointly_supported"] for r in rows], color="#365779", label="Joint")
        for axis in (mae_ax, count_ax):
            axis.set_yticks(ids, labels)
            axis.grid(axis="x", alpha=.2)
            axis.set_axisbelow(True)
        mae_ax.set(xlabel=f"{method.upper()} native MAE (BPM)")
        count_ax.set(xlabel=f"{method.upper()} window count")
    panels[0, 1].legend(fontsize=8, loc="lower right")
    fig.savefig(out / "primary_error_and_coverage.png", dpi=140)
    plt.close(fig)


def evaluate():
    require(git("branch", "--show-current").strip() == "experiment/colour-grouping", "Wrong branch")
    tick = perf_counter()
    seal = validate_seal(PHASE_DIR)
    provenance = read_json(PHASE_DIR / "input_provenance.json")
    expected = {WORKSPACE / path: token for path, token in provenance["code"].items()}
    verify(expected | {REFERENCE_POLICY: provenance["reference_policy_sha256"],
                       OUT / "frozen_config.json": provenance["config_sha256"],
                       OUT / "engineering_gate.json": provenance["engineering_gate_sha256"]})
    rates = [typed_rate(r) for r in read_table(PHASE_DIR / "predictions.csv")]
    windows = read_json(PHASE_DIR / "planned_windows.json")["windows"]
    require(len(rates) == seal["planned_rates"], "Prediction count changed")
    check_rate_population(windows, rates)
    archived_text(REFERENCE_POLICY)
    synthetic()
    reference = (WORKSPACE / provenance["reference"]).resolve()
    video = (WORKSPACE / provenance["video"]).resolve()
    require(reference.parent == video.parent and reference.name == "ground_truth.txt"
            and reference.is_relative_to(WORKSPACE / "datasets/UBFC_new"), "Unexpected selected reference path")
    history = PRIOR / "metrics.csv"
    archived_text(history)
    out = OUT / "evaluation"
    out.mkdir(exist_ok=False)
    with read_boundary({reference, history} | set(expected), out) as (reads, denied):
        verify({reference: provenance["reference_sha256"]})
        detail, targets, clock = diagnostics(windows, reference.read_text(encoding="utf-8-sig"))
        errors = list(joined_errors(rates, targets, windows))
        summaries, pairs = list(metrics(errors)), list(matched_metrics(errors))
        write_table(out / "reference_window_diagnostics.csv", detail)
        write_table(out / "metrics.csv", summaries)
        write_table(out / "matched_metrics.csv", pairs)
        write_table(out / "evaluation_windows.csv", errors)
        historical = [r for r in read_table(history) if r["grid"] == "primary" and r["target"] == "spectral"
                      and (r["branch"], r["weighting"]) in (("G0", "single"), ("G2", "equal"), ("G2", "bounded"),
                                                          ("T20", "equal"))]
        write_table(out / "historical_v2_01_descriptive.csv", historical)
        write_plots(out, errors, summaries)
        verify({reference: provenance["reference_sha256"]})
    validate_seal(PHASE_DIR)
    write_json(out / "evaluation_receipt.json", dict(
        prediction_seal_sha256=digest(PHASE_DIR / "prediction_freeze.json"), reads=dict(reads), denied=dict(denied),
        reference_policy_sha256=provenance["reference_policy_sha256"], reference_sha256=provenance["reference_sha256"],
        frozen_targets=list(TARGETS), reported_hr_target="raw nominal-zero sensitivity under legacy target key",
        physical_synchronization="unverified", status="provisional supplementary development", clock=clock,
        elapsed_seconds=perf_counter()-tick, command=sys.argv,
        files={p.name: digest(p) for p in sorted(out.iterdir()) if p.is_file()}))
    print(f"Evaluated {len(windows)} planned windows and {len(rates)} video-only rates.", flush=True)


if __name__ == "__main__":
    evaluate()

