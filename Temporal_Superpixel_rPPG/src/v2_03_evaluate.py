"""Evaluate sealed V2.03 outputs against archived development targets."""

from collections import Counter
import json
from math import fsum
from time import perf_counter

import numpy as np

from src.v2_01_evaluation import (
    TARGETS, as_rate, grouped, historical_rates, metric, typed_rate, typed_window,
)
from v2_01 import (
    HISTORICAL, LOCAL, PILOT, PROJECT, REFERENCE, WINDOW_KEY, WORKSPACE, digest, key,
    project_relative, read_boundary, read_json, read_table, require, unique, write_json, write_table,
)
from v2_03 import (
    PRIOR, RATE_KEY, TRANSFER, TRANSFER_CLOCK, TRANSFER_INPUT, VARIANTS, check_boundary,
    prediction_seal, verified_input,
)


REPORT = "v2_03_verification_report.md"
MAIN = ("G2", "bounded")
METRIC_KEY = ("recording", "grid", "variant", "branch", "weighting", "target")
VARIANT_KEY = ("variant", "branch", "weighting")
REF_KEY = (*WINDOW_KEY, "target")
EXTRA = "subject_01_placeholder"
V02_EVAL = TRANSFER / "evaluation"


def reference_inputs():
    prior_receipt = PRIOR / "evaluation_receipt.json"
    transfer_receipt = V02_EVAL / "evaluation_receipt.json"
    receipts = {project_relative(p): verified_input(p) for p in (prior_receipt, transfer_receipt)}
    prior = read_json(prior_receipt)
    transfer = read_json(transfer_receipt)
    policy = REFERENCE / "frozen_reference_policy.json"
    targets = REFERENCE / "waveform_reference_targets.csv"
    transfer_targets = V02_EVAL / "evaluation_windows.csv"
    legacy = [
        HISTORICAL / "prediction/historical_rates.csv",
        HISTORICAL / "prediction/original_recording/rates.csv.gz",
        HISTORICAL / "prediction/recording_02/rates.csv.gz",
        PILOT / "prediction/unvalidated_rates.csv", PILOT / "prediction/tracklets/rates.csv.gz",
        PROJECT / "outputs/stage11_amended/baseline_heart_rate_windows.csv",
        LOCAL / "prediction_01/predictions.json", LOCAL / "prediction_01/prediction_diagnostics.json",
    ]
    expected = prior["inputs"]
    for path in [*legacy, policy, targets]:
        relative = project_relative(path)
        receipts[relative] = verified_input(path, expected[relative])
    require(transfer["reference_policy_sha256"] == expected[project_relative(policy)],
            "Historical waveform reference policies differ")
    receipts[project_relative(transfer_targets)] = verified_input(transfer_targets, transfer["files"][transfer_targets.name])
    return receipts, policy, targets, transfer_targets, legacy


def targets_from_archive(windows, prior, transfer):
    set_windows = unique(windows, WINDOW_KEY)
    result = {}
    for row in read_table(prior):
        row = typed_window(row)
        target = row["target"]
        identity = key(row, REF_KEY)
        require(identity not in result and row["recording"] != EXTRA, "Duplicate or unknown historical target")
        result[identity] = as_rate(row["reference_bpm"])
    transfer_seen = Counter()
    for row in read_table(transfer):
        row = typed_window(row)
        window = set_windows[key(row)]
        require(row["recording"] == EXTRA, "Unexpected V2.02 target recording")
        require(all(float(row[f]) == window[f] for f in TRANSFER_CLOCK), "V2.02 reference decoder key mismatch")
        identity = key(row, REF_KEY)
        bpm = as_rate(row["reference_bpm"])
        require(identity not in result or result[identity] == bpm, "Inconsistent V2.02 target rows")
        result[identity] = bpm
        transfer_seen[identity] += 1
    require(set(transfer_seen.values()) == {12}, "V2.02 archived target population differs")
    require(set(result) == {(*k, target) for k in set_windows for target in TARGETS},
            "Frozen target keys differ from the 33 planned windows")
    for grid, expected in (("primary", (18, 16)), ("secondary", (15, 13))):
        rows = [bpm for i, bpm in result.items() if i[1] == grid and i[-1] == "spectral"]
        require((len(rows), sum(bpm is not None for bpm in rows)) == expected,
                f"Frozen target support count differs on {grid} grid")
    return result


def controls(windows, legacy):
    archived = historical_rates(legacy, [w for w in windows if w["recording"] != EXTRA])
    frozen = [
        typed_rate(r) for origin in (PRIOR, TRANSFER_INPUT) for r in read_table(origin / "predictions.csv")
    ]
    return (
        [r | {"variant": "frozen_POS"} for r in archived
         if r["method"] == "pos" and r["branch"] in ("Face ROI", "T20", "V1")]
        + [r | {"variant": "frozen_POS"} for r in frozen if r["method"] == "pos" and r["branch"] == "Face ROI"]
        + [r | {"variant": "frozen_CHROM"} for r in frozen if r["method"] == "chrom"]
    )


def summarize_metrics(rows):
    for identity, local in grouped(rows, METRIC_KEY):
        errors = [r["signed_error_bpm"] for r in local if r["signed_error_bpm"] is not None]
        yield (dict(zip(METRIC_KEY, identity, strict=True))
               | metric(errors, len(local), sum(r["predicted_bpm"] is not None for r in local))
               | dict(reference_supported=sum(r["reference_bpm"] is not None for r in local)))


def pair_table(rows):
    field = ("recording", "grid", "target")
    for identity, local in grouped(rows, field):
        variants = {name: unique(data, WINDOW_KEY) for name, data in grouped(local, VARIANT_KEY)}
        comparisons = [(("P1", *MAIN), ("P0", *MAIN)), (("P1_matched", *MAIN), ("P0_matched", *MAIN)),
                       (("P1_native", *MAIN), ("P0", *MAIN))]
        comparisons.extend((("P1", *MAIN), k) for k in variants
                           if k[0].startswith("frozen_") or (k[0] == "P0" and k[1:] != MAIN))
        for one, two in comparisons:
            if one not in variants or two not in variants:
                continue
            a, b = variants[one], variants[two]
            universe = a.keys() | b.keys()
            supported_a = {k for k, row in a.items() if row["signed_error_bpm"] is not None}
            supported_b = {k for k, row in b.items() if row["signed_error_bpm"] is not None}
            joint = sorted(supported_a & supported_b)
            a_metric = metric([a[k]["signed_error_bpm"] for k in joint], len(universe),
                              sum(r["predicted_bpm"] is not None for r in a.values()))
            b_metric = metric([b[k]["signed_error_bpm"] for k in joint], len(universe),
                              sum(r["predicted_bpm"] is not None for r in b.values()))
            yield dict(zip(field, identity, strict=True)) | dict(
                variant=" ".join(one), control=" ".join(two), planned=len(universe),
                reference_supported=sum((a.get(k) or b[k])["reference_bpm"] is not None for k in universe),
                jointly_supported=len(joint),
                variant_only_joint=len(supported_a - supported_b), control_only_joint=len(supported_b - supported_a),
                **{f"variant_{f}": v for f, v in a_metric.items() if f not in ("planned", "jointly_supported")},
                **{f"control_{f}": v for f, v in b_metric.items() if f not in ("planned", "jointly_supported")})


def candidate_availability(rates, groups, waveform):
    lookup = {}
    for row in groups:
        lookup.setdefault((*key(row), row["branch"], row["variant"]), []).append(row)
    for row in rates:
        window = key(row)
        ref = waveform[(*window, "spectral")]
        if row["variant"] not in ("P0", "P1", "frozen_CHROM") or row["branch"] not in {"G0", "G1", "G2"}:
            continue
        group_rows = lookup.get((*window, row["branch"], row["variant"]), [])
        group_peaks = {int(g["group"]): peak_list(g) for g in group_rows}
        aggregate = peak_list(row)
        rate = as_rate(row["predicted_bpm"])
        if ref is None:
            category = "no_reference"
        elif not any(group_peaks.values()) and not aggregate:
            category = "no_usable_support"
        elif rate is not None and abs(rate - ref) <= 5:
            category = "dominant_near_target"
        elif any(abs(p - ref) <= 5 for p in aggregate):
            category = "aggregate_secondary_near_target"
        elif any(abs(p - ref) <= 5 for v in group_peaks.values() for p in v):
            category = "group_only_near_target"
        else:
            category = "no_top_three_near_target"
        yield dict(zip(WINDOW_KEY, window, strict=True)) | dict(
            branch=row["branch"], weighting=row["weighting"], variant=row["variant"], reference_bpm=ref,
            predicted_bpm=rate, category=category, aggregate_top_three_bpm=aggregate,
            group_top_three_bpm=group_peaks, aggregate_top_one_near=near(aggregate[:1], ref),
            aggregate_top_three_near=near(aggregate, ref),
            groups_top_one_near=[g for g, v in group_peaks.items() if near(v[:1], ref)],
            groups_top_three_near=[g for g, v in group_peaks.items() if near(v, ref)],
            source_spacing_bpm=row.get("source_spacing_bpm"))


def peak_list(row):
    v = row.get("top_bpm")
    return json.loads(v) if isinstance(v, str) and v else (v or [])


def near(peaks, reference):
    return bool(reference is not None and any(abs(p - reference) <= 5 for p in peaks))


def primary_summary(errors, pairs, synthetic, availability):
    summary = {}
    for grid in ("primary", "secondary"):
        for variant, control in (("P1", "P0"), ("P1_matched", "P0_matched"), ("P1_native", "P0")):
            select = [r for r in errors if r["grid"] == grid and key(r, ("branch", "weighting")) == MAIN
                      and r["target"] == "spectral" and r["variant"] in (variant, control)]
            pair = [r for r in pairs if (r["grid"], r["target"], r["variant"], r["control"])
                    == (grid, "spectral", f"{variant} G2 bounded", f"{control} G2 bounded")]
            by_variant = {v: unique([r for r in select if r["variant"] == v], WINDOW_KEY)
                          for v in (variant, control)}
            common = sorted(by_variant[variant].keys() & by_variant[control].keys())
            joint = [k for k in common if all(by_variant[v][k]["signed_error_bpm"] is not None for v in by_variant)]
            results = {}
            for v, side in ((variant, "variant"), (control, "control")):
                local = by_variant[v]
                native_error = [r["signed_error_bpm"] for r in local.values() if r["signed_error_bpm"] is not None]
                results[v] = metric([local[k]["signed_error_bpm"] for k in joint], len(common),
                                    sum(r["predicted_bpm"] is not None for r in local.values())) | dict(
                    native_within_5_count=sum(abs(e) <= 5 for e in native_error),
                    equal_recording_matched_mae_bpm=float(np.mean([r[f"{side}_mae_bpm"] for r in pair
                                                                  if r["jointly_supported"]])) )
            summary[f"{grid}_{variant}"] = results | {"recordings": pair}
    main = summary["primary_P1"]
    p1, p0 = main["P1"], main["P0"]
    false = {v: sum(r["false_resolved"] == "True" for r in synthetic
                    if (r["variant"], r["branch"], r["weighting"]) == (v, *MAIN)) for v in ("P0", "P1")}
    improved = [r["recording"] for r in main["recordings"] if r["jointly_supported"]
                and r["variant_mae_bpm"] < r["control_mae_bpm"]]
    checks = dict(
        improves_at_least_three_recordings=len(improved) >= 3,
        pooled_primary_matched_mae_lower=p1["mae_bpm"] < p0["mae_bpm"],
        resolved_planned_coverage_preserved=p1["resolved"] >= p0["resolved"],
        pooled_within_5_count_preserved=p1["native_within_5_count"] >= p0["native_within_5_count"],
        pulse_free_false_resolved_not_increased=false["P1"] <= false["P0"],
    )
    diag = [r for r in availability if r["variant"] in ("P0", "P1") and r["grid"] == "primary"
            and key(r, ("branch", "weighting")) == MAIN]
    return dict(comparisons=summary, screen_pass=all(checks.values()), checks=checks,
                recordings_with_lower_mae=improved, false_resolved_synthetic=false,
                primary_failure_categories={v: dict(Counter(r["category"] for r in diag if r["variant"] == v))
                                            for v in ("P0", "P1")})


def evaluate(out):
    tick = perf_counter()
    seal = prediction_seal(out)
    windows = read_json(out / "planned_windows.json")
    archived_paths = {
        PRIOR / "evaluation_receipt.json", V02_EVAL / "evaluation_receipt.json",
        REFERENCE / "frozen_reference_policy.json", REFERENCE / "waveform_reference_targets.csv",
        V02_EVAL / "evaluation_windows.csv", HISTORICAL / "prediction/historical_rates.csv",
        HISTORICAL / "prediction/original_recording/rates.csv.gz",
        HISTORICAL / "prediction/recording_02/rates.csv.gz",
        PILOT / "prediction/unvalidated_rates.csv", PILOT / "prediction/tracklets/rates.csv.gz",
        PROJECT / "outputs/stage11_amended/baseline_heart_rate_windows.csv",
        LOCAL / "prediction_01/predictions.json", LOCAL / "prediction_01/prediction_diagnostics.json",
    }
    previous = read_json(out / "input_receipt.json")
    allowed = archived_paths | {WORKSPACE / p for p in previous}
    evaluation = out / "evaluation"
    evaluation.mkdir(exist_ok=False)
    with read_boundary(allowed, out) as (reads, denied):
        check_boundary([WORKSPACE / "ground_truth.txt", TRANSFER_INPUT / "face_cache.npz"])
        for p, entry in previous.items():
            require(digest(WORKSPACE / p) == entry["local_sha256"], f"Prediction input changed: {p}")
        inputs, policy, prior, transfer, legacy = reference_inputs()
        config = read_json(policy)
        require(config["version"] == "stage14.1e.contact.v1" and config["primary_target"] == "spectral"
                and set(config["exported_targets"]) == set(TARGETS), "Archived target policy mismatch")
        waveform = targets_from_archive(windows, prior, transfer)
        rates = [typed_window(r) | {"predicted_bpm": as_rate(r["predicted_bpm"])}
                 for r in read_table(out / "predictions.csv")]
        rate_index = unique(rates, (*RATE_KEY, "variant"))
        variants = ("P0", "P1", "P1_native", "P0_matched", "P1_matched")
        require(rate_index.keys() == {(*key(w), b, m, v) for w in windows for b, m in VARIANTS for v in variants}
                and seal["total_rows"] == len(rate_index), "Sealed frozen prediction rows do not match the plan")
        rates += controls(windows, legacy)
        unique(rates, (*RATE_KEY, "variant"))
        groups = [typed_window(r) for r in read_table(out / "groups.csv")]
        groups += [typed_window(r) | {"variant": "frozen_CHROM"} for parent in (PRIOR, TRANSFER_INPUT)
                   for r in read_table(parent / "candidate_spectra_index.csv") if r["method"] == "chrom"]
        eval_fields = ("variant", "branch", "weighting", "predicted_bpm", "reason", "source_spacing_bpm")
        errors = []
        for row in rates:
            for target in TARGETS:
                ref = waveform[(*key(row), target)]
                pred = row["predicted_bpm"]
                errors.append({k: row.get(k) for k in (*WINDOW_KEY, *eval_fields)} | dict(
                    target=target, reference_bpm=ref, signed_error_bpm=pred - ref if None not in (pred, ref) else None))
        metrics = list(summarize_metrics(errors))
        paired = list(pair_table(errors))
        availability = list(candidate_availability(rates, groups, waveform))
        summary = primary_summary(errors, paired, read_table(out / "synthetic_predictions.csv"), availability)
        write_table(evaluation / "metrics.csv", metrics)
        write_table(evaluation / "matched_metrics.csv", paired)
        write_table(evaluation / "candidate_failure_categories.csv", availability)
        write_table(evaluation / "per_window_errors.csv", errors)
        write_json(evaluation / "summary.json", summary)
        for path, receipt in inputs.items():
            require(digest(WORKSPACE / path) == receipt["local_sha256"], f"Evaluation input changed: {path}")
    prediction_seal(out)
    write_json(evaluation / "evaluation_receipt.json", dict(
        prediction_freeze_sha256=digest(out / "prediction_freeze.json"), inputs=inputs,
        reads=dict(reads), denied=dict(denied), raw_references_opened=False, video_decode_calls=0,
        seconds=perf_counter() - tick,
        files={p.name: digest(p) for p in sorted(evaluation.iterdir()) if p.is_file()}))
    print(f"Evaluated 33 sealed windows. Projection-filter screen: {'passed' if summary['screen_pass'] else 'failed'}.",
          flush=True)
