"""Evaluate sealed V2.05 predictions with an isolated contact-reference worker."""

from collections import defaultdict
import json
import subprocess
import sys
from time import perf_counter

import matplotlib.pyplot as plt

from src.v2_01_evaluation import TARGETS, typed_rate
from src.v2_03_evaluate import peak_list
from v2_01 import (WORKSPACE, WINDOW_KEY, digest, key, project_relative, read_boundary,
                   read_json, read_table, require, unique, write_json, write_table)
from v2_02 import git
from v2_02_evaluate import accuracy, diagnostics
from v2_05 import OUT, REFERENCE, REFERENCE_POLICY, RATE_KEY, SCREEN, check_population, validate_seal


P1 = ("P1", "G2", "bounded")
P0 = ("P0", "G2", "bounded")
G0 = ("P1", "G0", "single")
FACE = ("frozen_Face_POS", "Face ROI", "single")
CHROM = ("frozen_CHROM", "G2", "bounded")
NATIVE = ("P1_native", "G2", "bounded")
MATCHED = ("P1_matched", "G2", "bounded"), ("P0_matched", "G2", "bounded")
COMPARISONS = [(P1, control) for control in (P0, G0, FACE, CHROM)] + [MATCHED, (NATIVE, P0)]
PLOT_VARIANTS = [(P0, "G2 P0"), (P1, "G2 P1"), (FACE, "Face POS"), (CHROM, "G2 CHROM"), (G0, "G0 P1")]
VARIANT_FIELDS = ("variant", "branch", "weighting")


def reference_worker():
    """Read only the registered raw reference after revalidating the prediction seal."""
    seal_path = OUT / "prediction_freeze.json"
    validate_seal()
    seal_sha = digest(seal_path)
    provenance = read_json(OUT / "input_provenance.json")
    require(provenance["reference"] == project_relative(REFERENCE) and REFERENCE.resolve() == REFERENCE,
            "Unexpected reference path")
    policy_key = project_relative(REFERENCE_POLICY)
    require(digest(REFERENCE_POLICY) == provenance["input_metadata_sha256"][policy_key],
            "Frozen Stage 14.1E policy differs")
    plan = OUT / "planned_windows.json"
    windows = read_json(plan)["windows"]
    out = OUT / "evaluation"
    out.mkdir()
    with read_boundary({REFERENCE, plan}, out) as (reads, denied):
        raw = REFERENCE.read_bytes()
        from hashlib import sha256
        require(len(raw) == provenance["reference_bytes"] and sha256(raw).hexdigest() == provenance["reference_sha256"],
                "Selected reference changed")
        detail, targets, metadata = diagnostics(windows, raw.decode("utf-8-sig"))
        write_table(out / "reference_window_diagnostics.csv", detail)
        write_json(out / "contact_targets.json", targets)
    validate_seal()
    require(digest(seal_path) == seal_sha, "Prediction seal changed during reference evaluation")
    write_json(out / "reference_access_receipt.json", dict(
        prediction_freeze_sha256=seal_sha, reads=dict(reads), denied=dict(denied),
        reference=provenance["reference"], reference_sha256=provenance["reference_sha256"],
        reference_policy_sha256=provenance["input_metadata_sha256"][policy_key],
        targets_sha256=digest(out / "contact_targets.json"),
        reference_diagnostics_sha256=digest(out / "reference_window_diagnostics.csv"), clock=metadata))


def joined(rates, targets, windows):
    check_population(windows, rates)
    index = unique(targets, (*WINDOW_KEY, "target"))
    require(set(index) == {key(w) + (t,) for w in windows for t in TARGETS},
            "Contact targets differ from the sealed window plan")
    for row in rates:
        for target in TARGETS:
            ref = index[(*key(row), target)]
            pred, bpm = row["predicted_bpm"], ref["reference_bpm"]
            signed = pred - bpm if None not in (pred, bpm) else None
            yield row | ref | dict(signed_error_bpm=signed, absolute_error_bpm=abs(signed) if signed is not None else None)


def rate_metrics(rows):
    evaluations = [r["signed_error_bpm"] for r in rows if r["signed_error_bpm"] is not None]
    mae = accuracy(evaluations)
    return dict(planned=len(rows), predicted=sum(r["predicted_bpm"] is not None for r in rows),
                reference_supported=sum(r["reference_bpm"] is not None for r in rows),
                jointly_supported=len(evaluations)) | mae | {
                    f"within_{n}_over_{label}": mae[f"within_{n}"] / denom if denom else None
                    for n in (3, 5, 10) for label, denom in
                    (("planned", len(rows)), ("joint", len(evaluations)))}


def pair_metrics(local):
    results, paired_windows = [], []
    for first, second in COMPARISONS:
        a, b = local[first], local[second]
        require(a.keys() == b.keys(), "Exact comparison plan differs")
        rows = [(a[k], b[k]) for k in sorted(a)]
        joint = [(x, y) for x, y in rows if None not in (x["signed_error_bpm"], y["signed_error_bpm"])]
        x_native, y_native = rate_metrics(list(a.values())), rate_metrics(list(b.values()))
        x_match = accuracy([x["signed_error_bpm"] for x, _ in joint])
        y_match = accuracy([y["signed_error_bpm"] for _, y in joint])
        identity = dict(grid=rows[0][0]["grid"], target=rows[0][0]["target"],
                        variant=" ".join(first), control=" ".join(second))
        results.append(identity | dict(
            planned=len(rows), reference_supported=x_native["reference_supported"],
            jointly_supported=len(joint), variant_predicted=x_native["predicted"], control_predicted=y_native["predicted"],
            variant_only_predicted=sum(x["predicted_bpm"] is not None and y["predicted_bpm"] is None for x, y in rows),
            control_only_predicted=sum(y["predicted_bpm"] is not None and x["predicted_bpm"] is None for x, y in rows),
            variant_only_joint=x_native["jointly_supported"] - len(joint),
            control_only_joint=y_native["jointly_supported"] - len(joint),
            variant_within_5_planned=x_native["within_5"], control_within_5_planned=y_native["within_5"],
            delta_matched_mae_bpm=x_match["mae_bpm"] - y_match["mae_bpm"] if joint else None
        ) | {f"variant_{k}": v for k, v in x_match.items()} | {f"control_{k}": v for k, v in y_match.items()})
        for x, y in rows:
            paired_windows.append(identity | dict(zip(WINDOW_KEY, key(x), strict=True)) | dict(
                reference_bpm=x["reference_bpm"], variant_bpm=x["predicted_bpm"], control_bpm=y["predicted_bpm"],
                variant_reason=x.get("reason"), control_reason=y.get("reason"),
                variant_error_bpm=x["signed_error_bpm"], control_error_bpm=y["signed_error_bpm"],
                paired=x["signed_error_bpm"] is not None and y["signed_error_bpm"] is not None))
    return results, paired_windows


def candidate_availability(errors, groups):
    group_index = defaultdict(list)
    for row in groups:
        group_index[(*key(row), row["branch"], row["variant"])].append(row)
    output = []
    for r in errors:
        v = key(r, VARIANT_FIELDS)
        if r["target"] != "spectral" or v not in (P0, P1, G0, FACE, CHROM):
            continue
        target, estimate = r["reference_bpm"], r["predicted_bpm"]
        aggregate_peaks = peak_list(r)[:3]
        local = group_index[(*key(r), r["branch"], r["variant"])]
        group_peaks = {g["group"]: peak_list(g)[:3] for g in local if peak_list(g)}
        all_peaks = aggregate_peaks + [peak for p in group_peaks.values() for peak in p]
        distance = min((abs(p - target) for p in all_peaks), default=None) if target is not None else None
        if target is None:
            category = "reference_unsupported"
        elif estimate is not None and abs(estimate - target) <= 5:
            category = "selected_within_5"
        elif distance is not None and distance <= 5:
            category = "near_target_candidate_unselected"
        else:
            category = "no_near_target_top_three"
        native = [float(g["native_spacing_bpm"]) for g in local if g["native_spacing_bpm"]]
        if r.get("native_spacing_bpm"):
            native.append(float(r["native_spacing_bpm"]))
        output.append(dict(zip((*WINDOW_KEY, *VARIANT_FIELDS), (*key(r), *v), strict=True)) | dict(
            reference_bpm=target, predicted_bpm=estimate, absolute_error_bpm=r["absolute_error_bpm"],
            aggregate_top_three_bpm=aggregate_peaks, group_top_three_bpm=group_peaks,
            native_spacing_min_bpm=min(native, default=None), native_spacing_max_bpm=max(native, default=None),
            oracle_nearest_distance_bpm=distance, failure_category=category))
    return output


def decision(pairs, synthetic):
    row = next(p for p in pairs if (p["grid"], p["target"], p["variant"], p["control"])
               == ("primary", "spectral", " ".join(P1), " ".join(P0)))
    enough = row["jointly_supported"] >= SCREEN["minimum_joint"]
    a, b = row["variant_mae_bpm"], row["control_mae_bpm"]
    criteria = dict(minimum_joint=enough, p1_mae_at_most_p0=a <= b if enough else None,
                    p1_mae_at_most_5=a <= SCREEN["maximum_matched_mae_bpm"] if enough else None,
                    preserve_prediction_count=row["variant_predicted"] >= row["control_predicted"],
                    preserve_within_5_planned=row["variant_within_5_planned"] >= row["control_within_5_planned"],
                    preserve_historical_synthetic_outcomes=synthetic["unchanged_outcomes"])
    return dict(status=("inconclusive" if not enough else "pass" if all(criteria.values()) else "fail"),
                criteria=criteria, primary_paired=row)


def plot_results(out, errors, metrics):
    primary = [r for r in errors if (r["grid"], r["target"]) == ("primary", "spectral")]
    fig, (rate_axis, coverage_axis) = plt.subplots(2, 1, figsize=(9, 7), layout="constrained")
    baseline = [r for r in primary if key(r, VARIANT_FIELDS) == P1]
    rate_axis.plot([r["start_seconds"] for r in baseline], [r["reference_bpm"] for r in baseline],
                   "k--o", label="Contact FFT")
    for variant, label in PLOT_VARIANTS:
        rows = [r for r in primary if key(r, VARIANT_FIELDS) == variant]
        rate_axis.plot([r["start_seconds"] for r in rows], [r["predicted_bpm"] for r in rows],
                       marker="o", label=label)
    rate_axis.set(xlabel="Primary 20-second window start (s)", ylabel="Rate (BPM)")
    rate_axis.legend(ncol=3)
    numbers = {(key(r, VARIANT_FIELDS)): r for r in metrics
               if (r["grid"], r["target"]) == ("primary", "spectral")}
    labels = [label for _, label in PLOT_VARIANTS]
    for field, color, label in (("planned", "#dfe5e8", "Planned"), ("predicted", "#75a2ba", "Predicted"),
                                ("jointly_supported", "#286174", "Jointly supported")):
        coverage_axis.barh(labels, [numbers[v][field] for v, _ in PLOT_VARIANTS], color=color, label=label)
    coverage_axis.set(xlabel="Windows")
    coverage_axis.invert_yaxis()
    coverage_axis.legend()
    fig.savefig(out / "primary_rates_and_coverage.png", dpi=145)
    plt.close(fig)


def evaluate():
    require(git("branch", "--show-current").strip() == "experiment/colour-grouping", "Wrong branch")
    tick = perf_counter()
    seal = validate_seal()
    freeze = OUT / "prediction_freeze.json"
    freeze_sha = digest(freeze)
    command = [sys.executable, "-B", str(WORKSPACE / "Temporal_Superpixel_rPPG/v2_05.py"), "reference-worker"]
    out = OUT / "evaluation"
    if not (out / "reference_access_receipt.json").exists():
        require(not out.exists(), "Reference worker output directory is incomplete")
        subprocess.run(command, check=True)
    receipt = read_json(out / "reference_access_receipt.json")
    require(digest(freeze) == freeze_sha == receipt["prediction_freeze_sha256"]
            and digest(out / "contact_targets.json") == receipt["targets_sha256"]
            and digest(out / "reference_window_diagnostics.csv") == receipt["reference_diagnostics_sha256"]
            and set(receipt["reads"]) == {project_relative(REFERENCE)} and not receipt["denied"],
            "Reference worker receipt failed")
    # Evaluation combines compact contact targets and sealed predictions. The raw reference remains inaccessible.
    allowed = {OUT / n for n in ("predictions.csv", "planned_windows.json", "groups.csv", "synthetic_receipt.json")}
    with read_boundary(allowed, out) as (reads, denied):
        from v2_02 import check_boundary
        check_boundary([REFERENCE])
        windows = read_json(OUT / "planned_windows.json")["windows"]
        rates = [typed_rate(r) for r in read_table(OUT / "predictions.csv")]
        require(len(rates) == seal["planned_rates"], "Sealed prediction count differs")
        errors = list(joined(rates, read_json(out / "contact_targets.json"), windows))
        local = defaultdict(lambda: defaultdict(dict))
        for row in errors:
            local[row["grid"], row["target"]][key(row, VARIANT_FIELDS)][key(row)] = row
        metrics, pairs, windows_paired = [], [], []
        for (grid, target), variants in local.items():
            for variant, rows in variants.items():
                metrics.append(dict(grid=grid, target=target) | dict(zip(VARIANT_FIELDS, variant, strict=True))
                               | rate_metrics(list(rows.values())))
            summary, windows_local = pair_metrics(variants)
            pairs.extend(summary)
            windows_paired.extend(windows_local)
        candidate = candidate_availability(errors, [typed_rate(r | {"duration": 20, "predicted_bpm": ""})
                                                    for r in read_table(OUT / "groups.csv")])
        write_table(out / "per_window_errors.csv", errors)
        write_table(out / "metrics.csv", metrics)
        write_table(out / "matched_metrics.csv", pairs)
        write_table(out / "matched_windows.csv", windows_paired)
        write_table(out / "candidate_proximity.csv", candidate)
        write_json(out / "summary.json", decision(pairs, read_json(OUT / "synthetic_receipt.json")))
        plot_results(out, errors, metrics)
    validate_seal()
    require(digest(freeze) == freeze_sha, "Prediction seal changed")
    write_json(out / "evaluation_receipt.json", dict(
        prediction_freeze_sha256=freeze_sha, reference_worker=command,
        reads=dict(reads), denied=dict(denied), physical_synchronization="unverified",
        runtime_seconds=perf_counter() - tick,
        files={p.name: digest(p) for p in sorted(out.iterdir())
               if p.is_file() and p.name != "evaluation_receipt.json"}))
    print(f"Evaluated {len(windows)} planned windows. Screen {read_json(out / 'summary.json')['status']}.", flush=True)
