"""Evaluate frozen V2.04 predictions using the V2.03 contact policy."""

from collections import Counter
import json
from math import fsum
from time import perf_counter

from matplotlib import pyplot as plt

from src.v2_01_evaluation import TARGETS, as_rate, grouped, metric, typed_window
from src.v2_03_evaluate import (
    HISTORICAL, LOCAL, PILOT, PRIOR, REFERENCE, TRANSFER_INPUT, V02_EVAL,
    controls, reference_inputs, targets_from_archive,
)
from src.v2_04_selection import VARIANTS
from v2_01 import (
    PROJECT, WINDOW_KEY, WORKSPACE, digest, key, project_relative, read_boundary, read_json,
    read_table, require, unique, write_json, write_table,
)
from v2_02 import check_boundary
from v2_04 import check_clock, verify_freeze, verify_inputs


CORE = (*VARIANTS, "P0", "Face ROI POS", "G2 CHROM")
GROUP = ("recording", "grid", "target", "method")
CONTROL = {
    ("frozen_POS", "Face ROI"): "Face ROI POS",
    ("frozen_POS", "T20"): "T20 POS",
    ("frozen_POS", "V1"): "V1 POS",
    ("frozen_CHROM", "Face ROI"): "Face ROI CHROM",
}


def metric_row(rows):
    return metric([r["signed_error_bpm"] for r in rows if r["signed_error_bpm"] is not None],
                  len(rows), sum(r["predicted_bpm"] is not None for r in rows)) | dict(
                      reference_supported=sum(r["reference_bpm"] is not None for r in rows))


def means(rows):
    values = [r["mae_bpm"] for r in rows if r["mae_bpm"] is not None]
    return fsum(values) / len(values) if values else None


def metrics(errors, scope):
    fields = GROUP[1:]
    for identity, rows in grouped(errors, fields):
        by_record = [metric_row(local) for _, local in grouped(rows, ("source_recording",))]
        yield dict(recording=scope) | dict(zip(fields, identity, strict=True)) | metric_row(rows) | dict(
            equal_recording_mae_bpm=means(by_record))


def paired(errors, scope):
    fields = GROUP[1:-1]
    for identity, rows in grouped(errors, fields):
        methods = {name[0]: unique(local, WINDOW_KEY) for name, local in grouped(rows, ("method",))}
        for selector in VARIANTS:
            a = methods[selector]
            for control, b in methods.items():
                if control in VARIANTS and (selector == "S0" or control != "S0"):
                    continue
                require(a.keys() == b.keys(), f"Paired window population differs for {selector} and {control}")
                a_joint = {k for k, r in a.items() if r["signed_error_bpm"] is not None}
                b_joint = {k for k, r in b.items() if r["signed_error_bpm"] is not None}
                joint = sorted(a_joint & b_joint)
                deltas = [abs(a[k]["signed_error_bpm"]) - abs(b[k]["signed_error_bpm"]) for k in joint]
                wins = Counter("tie" if abs(d) <= 1e-8 else "gain" if d < 0 else "loss" for d in deltas)
                result = dict(recording=scope) | dict(zip(fields, identity, strict=True)) | dict(
                    selector=selector, control=control, planned=len(a), joint=len(joint),
                    reference_supported=sum(r["reference_bpm"] is not None for r in a.values()),
                    selector_resolved=sum(r["predicted_bpm"] is not None for r in a.values()),
                    control_resolved=sum(r["predicted_bpm"] is not None for r in b.values()),
                    selector_only_joint=len(a_joint - b_joint), control_only_joint=len(b_joint - a_joint),
                    selector_only_resolved=sum(a[k]["predicted_bpm"] is not None and b[k]["predicted_bpm"] is None for k in a),
                    control_only_resolved=sum(a[k]["predicted_bpm"] is None and b[k]["predicted_bpm"] is not None for k in a),
                    gains=wins["gain"], losses=wins["loss"], ties=wins["tie"])
                for name, source in (("selector", a), ("control", b)):
                    rows_on_joint = [source[k] for k in joint]
                    result[f"{name}_matched_mae_bpm"] = metric_row(rows_on_joint)["mae_bpm"] if joint else None
                    result[f"{name}_equal_recording_matched_mae_bpm"] = means(
                        [metric_row(local) for _, local in grouped(rows_on_joint, ("source_recording",))])
                yield result


def transitions(errors, candidates):
    scored = {identity: rows for identity, rows in grouped(candidates, WINDOW_KEY)}
    base = [r for r in errors if r["target"] == "spectral" and r["method"] in VARIANTS]
    for identity, rows in grouped(base, WINDOW_KEY):
        index = {r["method"]: r for r in rows}
        ref = rows[0]["reference_bpm"]
        nearby = [60 * float(r["frequency_hz"]) for r in scored.get(identity, [])
                  if ref is not None and abs(60 * float(r["frequency_hz"]) - ref) <= 5]
        for variant in VARIANTS[1:]:
            before, after = (index[m]["signed_error_bpm"] for m in ("S0", variant))
            correct_before, correct_after = [e is not None and abs(e) <= 5 for e in (before, after)]
            transition = ("no_reference" if ref is None else "correct_to_incorrect" if correct_before and not correct_after
                          else "incorrect_to_correct" if correct_after and not correct_before
                          else "still_correct" if correct_after else "still_incorrect")
            yield dict(zip(WINDOW_KEY, identity, strict=True)) | dict(
                selector=variant, reference_bpm=ref, control_bpm=index["S0"]["predicted_bpm"],
                selector_bpm=index[variant]["predicted_bpm"], transition=transition,
                reference_near_candidates_bpm=nearby, no_reference_near_candidate=ref is not None and not nearby,
                selector_abstained=index[variant]["predicted_bpm"] is None,
                score_margin=index[variant]["score_margin"])


def summarize(native, pairs, changes, synthetic):
    result = {}
    for variant in VARIANTS[1:]:
        per_record = [r for r in pairs if r["recording"] != "pooled" and
                      (r["grid"], r["target"], r["selector"], r["control"]) == ("primary", "spectral", variant, "S0")]
        pooled = next(r for r in pairs if (r["recording"], r["grid"], r["target"], r["selector"], r["control"])
                      == ("pooled", "primary", "spectral", variant, "S0"))
        improved = [r["recording"] for r in per_record if r["joint"]
                    and r["selector_matched_mae_bpm"] < r["control_matched_mae_bpm"]]
        overview = {r["method"]: r for r in native if (r["recording"], r["grid"], r["target"])
                    == ("pooled", "primary", "spectral")}
        a, b = (synthetic["historical"][v] for v in (variant, "S0"))
        checks = dict(
            lower_pooled_matched_mae=bool(pooled["joint"] and pooled["selector_matched_mae_bpm"] < pooled["control_matched_mae_bpm"]),
            lower_mae_on_at_least_two_recordings=len(improved) >= 2,
            primary_coverage_preserved=pooled["selector_resolved"] >= pooled["control_resolved"]
            and all(r["selector_resolved"] >= r["control_resolved"] for r in per_record),
            within_5_planned_preserved=overview[variant]["within_5_count"] >= overview["S0"]["within_5_count"],
            synthetic_false_resolved_not_increased=a.get("false_resolved", 0) <= b.get("false_resolved", 0),
            synthetic_correct_not_decreased=a.get("correct", 0) >= b.get("correct", 0))
        relevant = [r for r in changes if r["selector"] == variant and r["grid"] == "primary"]
        result[variant] = dict(screen_pass=all(checks.values()), checks=checks, improved_recordings=improved,
                               transitions=dict(Counter(r["transition"] for r in relevant)),
                               no_reference_near_candidate=sum(r["no_reference_near_candidate"] for r in relevant))
    return result


def plots(directory, errors, candidates):
    primary = [r for r in errors if r["grid"] == "primary" and r["target"] == "spectral" and r["method"] in VARIANTS]
    first = [r for r in primary if r["window_index"] == 0]
    fig, axes = plt.subplots(2, 2, figsize=(11, 7), layout="constrained")
    for axis, (identity, rows) in zip(axes.flat, grouped(first, ("source_recording",)), strict=True):
        scored = [r for r in candidates if key(r) == key(rows[0])]
        for variant in VARIANTS[1:]:
            axis.scatter([60 * float(r["frequency_hz"]) for r in scored],
                         [float(r[variant.lower()]) for r in scored], s=16, label=f"{variant} score")
        for i, row in enumerate(sorted(rows, key=lambda r: r["method"])):
            rate = row["predicted_bpm"]
            if rate is not None:
                axis.axvline(rate, label=f"{row['method']} selected", color=f"C{i + 2}", linestyle="--")
        ref = rows[0]["reference_bpm"]
        if ref is not None:
            axis.axvline(ref, color="black", linestyle=":", label="Contact FFT")
        status = [f"{r['method']} abstained" for r in rows if r["predicted_bpm"] is None]
        if ref is None:
            status.append("Contact FFT unavailable")
        if not scored:
            status.append("No candidates")
        if status:
            axis.text(.02, .98, "\n".join(status), transform=axis.transAxes, va="top", fontsize=8)
        axis.set(title=identity[0], xlabel="Candidate rate (BPM)", ylabel="Score", xlim=(42, 210))
        if axis.get_legend_handles_labels()[0]:
            axis.legend(fontsize=7, loc="upper right")
    fig.savefig(directory / "first_primary_candidates.png", dpi=135)
    plt.close(fig)
    fig, (ax, cov) = plt.subplots(2, 1, figsize=(12, 7), layout="constrained",
                                 gridspec_kw=dict(height_ratios=[2, 1]))
    windows = grouped(primary, WINDOW_KEY)
    for i, (identity, rows) in enumerate(windows):
        if rows[0]["reference_bpm"] is None:
            ax.axvspan(i - .4, i + .4, color=".87")
        for j, row in enumerate(sorted(rows, key=lambda r: r["method"])):
            err = row["signed_error_bpm"]
            if err is not None:
                ax.scatter(i + (j - 1) * .16, abs(err), label=row["method"] if i == 0 else None, color=f"C{j}")
            if row["predicted_bpm"] is None:
                ax.scatter(i + (j - 1) * .16, -.9, marker="x", color=f"C{j}")
    ax.set_xticks(range(len(windows)), [f"{k[0].replace('_placeholder', '')}\n{k[3]:g} s" for k, _ in windows],
                  rotation=45, ha="right", fontsize=8)
    ax.set(ylabel="Absolute error (BPM)", title="Primary windows · gray marks unavailable contact FFT · × marks abstention")
    ax.legend()
    for i, (name, rows) in enumerate(grouped(primary, ("method",))):
        counts = metric_row(rows)
        values = [counts[k] for k in ("planned", "resolved", "reference_supported", "jointly_supported")]
        cov.plot(["Planned", "Resolved", "Contact FFT", "Joint"], values, marker="o", label=name[0],
                 color=f"C{i}", linestyle=("solid", "dashed", "dotted")[i])
    cov.set(ylabel="Windows", ylim=(0, 19))
    cov.legend()
    fig.savefig(directory / "primary_error_and_coverage.png", dpi=135)
    plt.close(fig)


def evaluate(out):
    start = perf_counter()
    verify_freeze(out)
    previous = read_json(out / "input_receipt.json")
    archived = {
        PRIOR / "evaluation_receipt.json", V02_EVAL / "evaluation_receipt.json",
        REFERENCE / "frozen_reference_policy.json", REFERENCE / "waveform_reference_targets.csv",
        V02_EVAL / "evaluation_windows.csv", HISTORICAL / "prediction/historical_rates.csv",
        HISTORICAL / "prediction/original_recording/rates.csv.gz",
        HISTORICAL / "prediction/recording_02/rates.csv.gz", PILOT / "prediction/unvalidated_rates.csv",
        PILOT / "prediction/tracklets/rates.csv.gz", PROJECT / "outputs/stage11_amended/baseline_heart_rate_windows.csv",
        LOCAL / "prediction_01/predictions.json", LOCAL / "prediction_01/prediction_diagnostics.json",
    }
    allowed = archived | {WORKSPACE / p for p in previous}
    windows = read_json(out / "planned_windows.json")
    planned = unique(windows, WINDOW_KEY)
    evaluation = out / "evaluation"
    evaluation.mkdir(exist_ok=False)
    with read_boundary(allowed, out) as (reads, denied):
        check_boundary([WORKSPACE / "ground_truth.txt", TRANSFER_INPUT / "face_cache.npz"])
        verify_inputs(previous)
        inputs, policy, prior, transfer, legacy = reference_inputs()
        config = read_json(policy)
        require(config["version"] == "stage14.1e.contact.v1" and config["primary_target"] == "spectral"
                and set(config["exported_targets"]) == set(TARGETS), "Frozen policy mismatch")
        reference = targets_from_archive(windows, prior, transfer)
        rates = []
        for raw in read_table(out / "predictions.csv"):
            row = typed_window(raw)
            check_clock(planned[key(row)], row)
            rates.append(row | dict(method=row["variant"], predicted_bpm=as_rate(row["predicted_bpm"])))
        require(unique(rates, (*WINDOW_KEY, "method")).keys() == {(*w, v) for w in planned for v in VARIANTS},
                "Sealed prediction rows differ from the plan")
        previous_rates = [typed_window(r) for r in read_table(WORKSPACE / next(
            p for p in previous if p.endswith("/v2_03_pos_analysis/predictions.csv")))
                          if r["variant"] == "P0" and (r["branch"], r["weighting"]) in
                          (("G2", "bounded"), ("G0", "single"))]
        for row in previous_rates:
            check_clock(planned[key(row)], row)
            rates.append(row | dict(method="P0" if row["branch"] == "G2" else "G0 POS",
                                    predicted_bpm=as_rate(row["predicted_bpm"])))
        for row in controls(windows, legacy):
            if row["variant"] == "frozen_CHROM" and (row["branch"], row["weighting"]) == ("G2", "bounded"):
                name = "G2 CHROM"
            else:
                name = CONTROL.get((row["variant"], row["branch"]))
            if name and (row["branch"] != "T20" or row["weighting"] == "equal"):
                rates.append(row | dict(method=name))
        by_method = {name[0]: unique(rows, WINDOW_KEY) for name, rows in grouped(rates, ("method",))}
        errors = []
        for name, index in by_method.items():
            for identity, window in planned.items():
                row = index.get(identity, {})
                pred = row.get("predicted_bpm")
                for target in TARGETS:
                    ref = reference[(*identity, target)]
                    errors.append(window | dict(method=name, target=target, reference_bpm=ref, predicted_bpm=pred,
                                                 signed_error_bpm=pred-ref if None not in (pred, ref) else None,
                                                 source_recording=window["recording"], score_margin=row.get("score_margin"),
                                                 reason=row.get("reason", "no_frozen_prediction_row")))
        pooled = errors + [row | dict(recording="pooled") for row in errors]
        # Retain recording in pairing keys when a grouped scope represents all recordings.
        pooled = [r | {"recording": r["source_recording"], "scope": r["recording"]} for r in pooled]
        native = list(scope_metrics(pooled))
        pairs = list(scope_metrics(pooled, pair=True))
        candidates = [typed_window(r) for r in read_table(out / "candidate_scores.csv")]
        changes = list(transitions(errors, candidates))
        summary = summarize(native, pairs, changes, read_json(out / "synthetic_summary.json"))
        write_table(evaluation / "per_window_errors.csv", errors)
        write_table(evaluation / "metrics.csv", native)
        write_table(evaluation / "matched_metrics.csv", pairs)
        write_table(evaluation / "candidate_transitions.csv", changes)
        compact = [r for r in native if r["method"] in CORE and r["target"] == "spectral"]
        write_table(evaluation / "recording_summary.csv", compact)
        write_json(evaluation / "summary.json", summary)
        plots(evaluation, errors, candidates)
        for name, receipt in inputs.items():
            require(digest(WORKSPACE / name) == receipt["local_sha256"], f"Evaluation input changed: {name}")
        verify_inputs(previous)
    verify_freeze(out)
    write_json(evaluation / "evaluation_receipt.json", dict(
        prediction_freeze_sha256=digest(out / "prediction_freeze.json"), inputs=inputs,
        reads=dict(reads), denied=dict(denied), raw_references_opened=False, video_decode_calls=0,
        seconds=perf_counter() - start, files={p.name: digest(p) for p in evaluation.iterdir() if p.is_file()}))
    print(f"S2 development screen passed: {summary['S2']['screen_pass']}", flush=True)


def scope_metrics(rows, *, pair=False):
    for (scope,), data in grouped(rows, ("scope",)):
        function = paired if pair else metrics
        for result in function(data, scope):
            yield result
