"""Evaluate only the sealed Stage 14.1B supplementary pilot."""

from collections import Counter, defaultdict
from math import isfinite, sqrt
from pathlib import Path
from statistics import mean, median
import subprocess
import sys
from time import perf_counter

import numpy as np
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg

from src.evaluation import collapse_duplicates, errors, time_weighted
from src.ground_truth_loader import load_ground_truth
from src.stage12b_analysis import stable_csv
from stage13_2 import rows
from stage14_1a_intake import OUTPUTS, PROJECT, WORKSPACE, digest, read_json, write_json


SCENARIO = "exploratory_first_timestamp_rebased_nominal_zero"
PILOT = "subject_04_placeholder"
CONFIG = ("grid", "method", "branch", "weighting", "duration")
WINDOW = ("grid", "window_index", "start_seconds", "end_seconds", "first_frame", "last_frame")
HISTORY = OUTPUTS / "stage13_6_verified/reference_informed"
INTAKE = OUTPUTS / "stage14_1a/independent_development_manifest.json"
FROZEN = OUTPUTS / "stage13_7/frozen_comparators.json"
REFERENCE_GAP = .25


def require(condition, message):
    if not condition:
        raise ValueError(message)


def key(row, fields):
    return tuple(row[field] for field in fields)


def unique(records, fields):
    result = {}
    for row in records:
        identity = key(row, fields)
        require(identity not in result, f"Duplicate key {identity}")
        result[identity] = row
    return result


def group(records, fields):
    result = defaultdict(list)
    for row in records:
        result[key(row, fields)].append(row)
    return result


def metrics(records):
    valid = [row for row in records if row["absolute_error_bpm"] is not None]
    result = dict(planned=len(records), resolved=sum(row["predicted_bpm"] is not None for row in records),
                  reference_supported=sum(row["reference_status"] == "available" for row in records),
                  jointly_evaluable=len(valid), mae_bpm=None, rmse_bpm=None, bias_bpm=None,
                  median_absolute_error_bpm=None, incorrect_available_over_5=sum(
                     row["absolute_error_bpm"] > 5 for row in valid))
    if valid:
        result.update(mae_bpm=mean(row["absolute_error_bpm"] for row in valid),
                      rmse_bpm=sqrt(mean(row["squared_error_bpm2"] for row in valid)),
                      bias_bpm=mean(row["signed_error_bpm"] for row in valid),
                      median_absolute_error_bpm=median(row["absolute_error_bpm"] for row in valid))
    for limit in (3, 5, 10):
        hits = sum(row["absolute_error_bpm"] <= limit for row in valid)
        result.update({f"within_{limit}_count": hits, f"within_{limit}_of_planned": hits / len(records),
                       f"within_{limit}_of_evaluable": hits / len(valid) if valid else None})
    return result


def matched(left, right):
    a, b = unique(left, WINDOW), unique(right, WINDOW)
    require(a.keys() == b.keys(), "Matched contrast has unequal exact window keys")
    results = []
    for identity, x in a.items():
        y = b[identity]
        require(x["reference_bpm"] == y["reference_bpm"], "Matched reference differs")
        p, q = x["absolute_error_bpm"], y["absolute_error_bpm"]
        both = p is not None and q is not None
        status = ("matched" if both else "left_only" if p is not None
                  else "right_only" if q is not None else "neither")
        hit_a, hit_b = p is not None and p <= 5, q is not None and q <= 5
        results.append(dict(zip(WINDOW, identity)) | dict(
            reference_bpm=x["reference_bpm"], support=status,
            left_predicted_bpm=x["predicted_bpm"], right_predicted_bpm=y["predicted_bpm"],
            left_absolute_error=p, right_absolute_error=q, left_minus_right_absolute_error=p-q if both else None,
            within_5_gain=both and hit_a and not hit_b, within_5_loss=both and hit_b and not hit_a,
            within_5_left_only=not both and hit_a, within_5_right_only=not both and hit_b))
    pairs = [row for row in results if row["support"] == "matched"]
    summary = dict(planned=len(results), paired=len(pairs), **{
        name: mean(row[column] for row in pairs) if pairs else None for name, column in (
            ("left_matched_mae", "left_absolute_error"), ("right_matched_mae", "right_absolute_error"),
            ("mean_left_minus_right_absolute_error", "left_minus_right_absolute_error"))})
    summary.update({name: sum(row[name] for row in results) for name in
                    ("within_5_gain", "within_5_loss", "within_5_left_only", "within_5_right_only")})
    summary.update({name: sum(row["support"] == name for row in results)
                    for name in ("left_only", "right_only", "neither")})
    return results, summary


def self_test():
    def fixture(grid, number, prediction):
        return dict(zip(WINDOW, (grid, number, number, number+20, number, number+600))) | dict(
            predicted_bpm=prediction, reference_status="available", reference_bpm=60) | errors(prediction, 60)
    left, right = [fixture("primary", 0, 64), fixture("primary", 1, None)], [
        fixture("primary", 0, 70), fixture("primary", 1, 60)]
    assert metrics(left)["within_5_of_planned"] == .5 and metrics(left)["within_5_of_evaluable"] == 1
    assert metrics([left[1]])["mae_bpm"] is None
    _, result = matched(left, list(reversed(right)))
    assert (result["paired"], result["within_5_gain"], result["right_only"], result["within_5_right_only"]) == (1, 1, 1, 1)
    for bad in ([*right, right[0]], [right[0], fixture("secondary", 1, 60)]):
        try:
            matched(left, bad)
        except ValueError:
            continue
        raise AssertionError("Invalid exact join accepted")


def select_source():
    eligible = []
    for folder in sorted(OUTPUTS.glob("stage14_1b*")):
        manifest = folder / "recording_manifest.json"
        if (folder / "prediction_freeze.json").is_file() and manifest.is_file():
            if read_json(manifest)["recording"]["recording_id"] == PILOT:
                eligible.append(folder)
    require(len(eligible) == 1, f"Expected one sealed Stage 14.1B pilot, found {eligible}")
    return eligible[0]


def contrast_definitions():
    long, all_, new = "T-long", "T-all", "T-new"
    for weight in ("equal", "bounded"):
        for branch in (long, all_):
            yield (new, weight, 8), (branch, weight, 8)
        yield (long, weight, 8), ("T20", "equal", 20)
    for branch in (long, all_, new):
        yield (branch, "bounded", 8), (branch, "equal", 8)
    for branch in [("T20", "equal", 20)] + [(b, w, 8) for b in (long, all_, new) for w in ("equal", "bounded")]:
        for control in ("V1", "Face ROI"):
            yield branch, (control, "historical", 20)
    yield ("V1", "historical", 20), ("Face ROI", "historical", 20)


def figure(path, panels=1, height=4):
    fig = Figure(figsize=(12, height), layout="constrained")
    FigureCanvasAgg(fig)
    axes = fig.subplots(panels, 1, squeeze=False).ravel()
    return fig, axes


def plots(out, evaluated, aggregates, pairs, t, hr):
    folder = out / "plots"
    folder.mkdir()
    by_config = group(evaluated, CONFIG)
    for grid in ("primary", "secondary"):
        fig, axes = figure(folder, 2, 8)
        err, error_axes = figure(folder, 2, 8)
        for i, method in enumerate(("pos", "chrom")):
            axes[i].plot(t, hr, color="black", alpha=.45, linewidth=1, label="Reported HR")
            for (g, m, branch, weight, _), entries in by_config.items():
                if (g, m) != (grid, method):
                    continue
                x = [r["start_seconds"] + 10 for r in entries]
                label = f"{branch} {weight}" if weight != "historical" else branch
                axes[i].plot(x, [r["predicted_bpm"] for r in entries], marker="o", label=label,
                             linestyle="--" if weight == "bounded" else "-")
                error_axes[i].plot(x, [r["absolute_error_bpm"] for r in entries], marker="o", label=label,
                                   linestyle="--" if weight == "bounded" else "-")
            axes[i].set(title=method.upper(), ylabel="Rate (BPM)", xlabel="Scenario time (s)")
            error_axes[i].set(title=method.upper(), ylabel="Absolute error (BPM)", xlabel="Window midpoint (s)")
            axes[i].legend(ncol=5, fontsize=7)
            error_axes[i].legend(ncol=5, fontsize=7)
        fig.savefig(folder / f"{grid}_rates.png", dpi=135)
        err.savefig(folder / f"{grid}_absolute_error.png", dpi=135)
    fig, (ax,) = figure(folder)
    for grid, marker in (("primary", "o"), ("secondary", "x")):
        values = [m for m in aggregates if m["grid"] == grid and m["mae_bpm"] is not None]
        ax.scatter([m["jointly_evaluable"] / m["planned"] for m in values],
                   [m["mae_bpm"] for m in values], marker=marker, label=grid)
    ax.set(xlabel="Jointly evaluable / planned", ylabel="Conditional MAE (BPM)", title="Coverage and error by configuration")
    ax.legend()
    fig.savefig(folder / "coverage_vs_error.png", dpi=135)
    fig, axes = figure(folder, 2, 7)
    for ax, grid in zip(axes, ("primary", "secondary")):
        for control in ("T-long", "T-all"):
            selected = [p for p in pairs if (p["grid"], p["method"], p["left_branch"], p["left_weight"],
                        p["right_branch"], p["right_weight"]) == (grid, "pos", "T-new", "bounded", control, "bounded")]
            ax.plot([p["window_index"] for p in selected], [p["left_minus_right_absolute_error"] for p in selected],
                    marker="o", label=f"T-new minus {control}")
        ax.axhline(0, color="black", linewidth=.8)
        ax.set(title=grid, xlabel="Window index", ylabel="Matched Δ absolute error (BPM)")
        ax.legend()
    fig.savefig(folder / "matched_bounded_pos.png", dpi=135)
    fig, axes = figure(folder, 2, 7)
    for ax, grid in zip(axes, ("primary", "secondary")):
        for method in ("pos", "chrom"):
            for weight in ("equal", "bounded"):
                entries = by_config[grid, method, "T-all", weight, 8]
                ax.plot([r["window_index"] for r in entries], [r["added_weight"] for r in entries],
                        marker="o", label=f"{method.upper()} {weight}")
        ax.set(title=grid, xlabel="Window index", ylabel="T-new contribution to T-all", ylim=(0, 1))
        ax.legend()
    fig.savefig(folder / "tracklet_contribution.png", dpi=135)


def main():
    start = perf_counter()
    source = select_source()
    seal_path = source / "prediction_freeze.json"
    seal = read_json(seal_path)
    manifest = read_json(source / "recording_manifest.json")
    ext_path = source / "extraction_checkpoint.json"
    ext = read_json(ext_path)
    archived = read_json(INTAKE)
    record = next(row for row in archived["recordings"] if row["recording_id"] == PILOT)
    video = Path(manifest["recording"]["video"]).resolve(strict=True)
    reference = video.with_name("ground_truth.txt").resolve(strict=True)
    root = (WORKSPACE / "datasets/UBFC_new").resolve()
    require(video.parent.parent == root and reference.parent == video.parent,
            "Pilot assets must be the paired files under UBFC_new")
    require(video.name == "vid.avi" and reference.name == "ground_truth.txt", "Pilot filename mismatch")
    require(video.stat().st_nlink == reference.stat().st_nlink == 1, "Linked pilot assets are outside scope")
    require(manifest["recording"]["video_sha256"] == record["video_sha256"] and
            manifest["paired_reference_fingerprint"] == record["reference_sha256"], "Intake/prediction identity differs")
    source_files = {source / name: value for name, value in (seal["files"] | ext["files"]).items()}
    require(digest(ext_path) == seal["extraction_checkpoint_sha256"], "Extraction checkpoint digest drift")
    source_files.update({Path(name): value for name, value in manifest["source_sha256"].items()})
    source_files[PROJECT / "stage14_1b_predict.py"] = seal["code_sha256"]
    receipt_path = OUTPUTS / "stage13_7/historical_hash_verification.json"
    receipts = read_json(receipt_path)["before_after_snapshot"]
    for name in ("rate_metrics.csv", "conditional_rates.csv"):
        path = HISTORY / name
        source_files[path] = receipts[str(path.relative_to(WORKSPACE).as_posix())]
    for path in (seal_path, receipt_path, Path(__file__).resolve(),
                 WORKSPACE / "stages/stage_14_1c_frozen_pilot_evaluation_prompt.md"):
        source_files[path] = digest(path)
    source_files[video] = record["video_sha256"]
    source_files[reference] = record["reference_sha256"]
    out = OUTPUTS / "stage14_1c"
    number = 2
    while out.exists():
        out = OUTPUTS / f"stage14_1c_{number:02d}"
        number += 1
    out.mkdir()
    config = dict(scenario=SCENARIO, strict_available=False, max_reference_gap_seconds=REFERENCE_GAP,
                  alignment="Subtract each clock's own first timestamp, assume these instants coincide, and use archived exact window membership.",
                  historical_policy_difference="Stage 13.6 used the saved timestamp axis with assumed common zero. This scenario rebases both axes explicitly.",
                  interpolation="Historical reported HR, duplicate-time arithmetic mean, piecewise linear integral, no extrapolation",
                  scenario_authorization="Explicitly specified in Stage 14.1C prompt", seal=str(seal_path),
                  seal_sha256=source_files[seal_path], recording=PILOT, independent_subject=False,
                  frozen_config_sha256={str(p): source_files[p] for p in (FROZEN, source / "tracklet_config.json",
                                      source / "extraction_config.json", source / "comparators.json")})
    config_file = out / "evaluation_config.json"
    write_json(config_file, config)
    policy_sha = digest(config_file)
    self_test()
    with (out / "regression_results.txt").open("w", encoding="utf8") as log:
        log.write("Passed: exact joins, duplicate detection, grid separation, abstentions and coverage denominators.\n")
        log.flush()
        subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-v"],
                       cwd=PROJECT, stdout=log, stderr=subprocess.STDOUT, check=True)
    accessed, denied = set(), []
    datasets = WORKSPACE / "datasets"

    def guard(event, args):
        if event != "open" or isinstance(args[0], int):
            return
        path = Path(args[0]).resolve()
        if not path.is_relative_to(datasets) and path not in (WORKSPACE / "vid.avi", WORKSPACE / "ground_truth.txt"):
            return
        if path not in (video, reference) or (args[2] or 0) & 3:
            denied.append(str(path))
            raise PermissionError(f"Dataset path outside evaluation scope: {path}")
        accessed.add(str(path))

    sys.addaudithook(guard)
    require(all(digest(path) == sha for path, sha in source_files.items()), "Pre-evaluation hash mismatch")
    require(digest(config_file) == policy_sha, "Evaluation policy changed")
    write_json(out / "input_hash_receipt.json", dict(verified_before_reference_values=True, policy_sha256=policy_sha,
               sha256={str(path): value for path, value in source_files.items()}))
    clock = np.asarray([r["decoder_timestamp_seconds"] for r in
                       rows(source / ext["directory"] / "frame_provenance.csv")])
    require(len(clock) == manifest["recording"]["frame_count"], "Archived decoder count changed")
    origin = float(clock[0])
    plans = []
    for grid, anchor in (("primary", 0), ("secondary", 1)):
        plan = ext["plans"][grid]["windows"]
        require(len(plan) == 5, "Archived grid has unexpected membership")
        for index, w in enumerate(plan):
            start_w, stop_w = w["start"], w["end"]
            require((w["index"], start_w, stop_w) == (index, anchor + 10*index, anchor + 10*index + 20),
                    "Exact grid mismatch")
            rebased = clock - origin
            require(tuple(np.searchsorted(rebased, (start_w-origin, stop_w-origin))) == (w["first_frame"], w["stop_frame"]),
                    "Archived decoder membership mismatch")
            plans.append(dict(zip(WINDOW, (grid, index, start_w, stop_w, w["first_frame"], w["stop_frame"]-1))))
    prediction = list(rows(source / "prediction/unvalidated_rates.csv"))
    branches = read_json(FROZEN)["branches"] + [dict(name="Face ROI", weighting="historical")]
    expected = {(w["grid"], method, b["name"], b["weighting"], b.get("duration", 20), *key(w, WINDOW[1:]))
                for w in plans for method in ("pos", "chrom")
                for b in branches}
    require(set(unique(prediction, (*CONFIG, *WINDOW[1:]))) == expected, "Frozen comparator table join differs")
    require(all(r["recording"] == PILOT and ((r["predicted_bpm"] is not None) ==
                (r["estimate_status"] == "valid_estimate")) and
                (r["predicted_bpm"] is None or isfinite(r["predicted_bpm"])) for r in prediction), "Invalid prediction row")
    data, metadata = load_ground_truth(reference)
    ref_origin = float(data["timestamps"][0])
    t, hr, duplicates = collapse_duplicates(data["timestamps"] - ref_origin, data["heart_rate"])
    support = []
    for w in plans:
        a, b = w["start_seconds"] - origin, w["end_seconds"] - origin
        raw = data["timestamps"] - ref_origin
        support.append(w | dict(scenario=SCENARIO, scenario_start_seconds=a, scenario_end_seconds=b,
            raw_half_open_samples=int(((raw >= a) & (raw < b)).sum()),
            unique_half_open_samples=int(((t >= a) & (t < b)).sum())) | time_weighted(t, hr, a, b, REFERENCE_GAP))
    indexed = unique(support, WINDOW)
    evaluated = [r | indexed[key(r, WINDOW)] | errors(r["predicted_bpm"], indexed[key(r, WINDOW)]["reference_bpm"])
                 for r in prediction]
    grouped = group(evaluated, CONFIG)
    aggregates = [dict(zip(CONFIG, k)) | metrics(v) for k, v in sorted(grouped.items())]
    strict = [{field: row[field] for field in (*CONFIG, "planned", "resolved")} |
              dict(strict_reference_supported=0, strictly_evaluable=0, mae_bpm=None, rmse_bpm=None, bias_bpm=None,
                   status="unavailable_physical_synchronization") for row in aggregates]
    pairs, pair_metrics = [], []
    for grid in ("primary", "secondary"):
        for method in ("pos", "chrom"):
            for a, b in contrast_definitions():
                tags = dict(grid=grid, method=method, left_branch=a[0], left_weight=a[1], left_duration=a[2],
                            right_branch=b[0], right_weight=b[1], right_duration=b[2])
                detail, aggregate = matched(grouped[grid, method, *a], grouped[grid, method, *b])
                pairs.extend(tags | r for r in detail)
                pair_metrics.append(tags | aggregate)
    historical = [row | dict(policy="conditional_nominal_zero_unverified") for row in rows(HISTORY / "rate_metrics.csv")
                  if row["recording"] in ("original_recording", "recording_02") and row["duration"] == 8]
    historical.extend(row | dict(recording=PILOT, policy=SCENARIO) for row in aggregates if row["duration"] == 8)
    prior_rates = group((r | errors(r["predicted_bpm"], r["reference_bpm"])
                         for r in rows(HISTORY / "conditional_rates.csv") if r["duration"] == 8),
                        ("recording", *CONFIG))
    historical_pairs = []
    for (rec, grid, method, branch, weight, duration), entries in sorted(prior_rates.items()):
        if branch != "T-new":
            continue
        for control in ("T-long", "T-all"):
            _, result = matched(entries, prior_rates[rec, grid, method, control, weight, duration])
            historical_pairs.append(dict(recording=rec, grid=grid, method=method, left_branch=branch,
                        right_branch=control, weighting=weight, duration=duration,
                        policy="conditional_nominal_zero_unverified") | result)
    diagnostics = diagnostics_for(source, evaluated)
    for name, records in (("reference_window_support", support), ("evaluation_windows", evaluated),
                          ("metrics", aggregates), ("matched_windows", pairs), ("matched_metrics", pair_metrics),
                          ("strict_status", strict), ("historical_comparison", historical),
                          ("historical_matched_comparison", historical_pairs),
                          ("archived_contribution_diagnostics", diagnostics)):
        stable_csv(out / f"{name}.csv", records, ())
    plots(out, evaluated, aggregates, pairs, t, hr)
    require(all(digest(path) == sha for path, sha in source_files.items()) and digest(config_file) == policy_sha,
            "Post-evaluation hash mismatch")
    require(not denied and accessed == {str(video), str(reference)}, "Unexpected dataset access")
    write_json(out / "access_receipt.json", dict(dataset_reads=sorted(accessed), denied=denied,
               video_access="SHA-256 only, no decode", other_recordings_opened=0))
    summary = dict(status="complete", scenario=SCENARIO, strict_available=False, reference_timing=metadata,
                   decoder_origin_seconds=origin, reference_origin_seconds=ref_origin, duplicates=duplicates,
                   resolved=sum(r["predicted_bpm"] is not None for r in evaluated),
                   jointly_evaluable=sum(r["absolute_error_bpm"] is not None for r in evaluated),
                   planned=len(evaluated), reference_supported_windows=sum(r["reference_status"] == "available" for r in support),
                   metrics=aggregates, matched_metrics=pair_metrics, runtime_seconds=perf_counter()-start,
                   sealed_inputs_verified_before_and_after=len(source_files))
    write_json(out / "stage14_1c_summary.json", summary)
    report(out, summary, diagnostics, historical, support)
    write_json(out / "output_hash_receipt.json",
               dict(files={p.relative_to(out).as_posix(): digest(p) for p in out.rglob("*") if p.is_file()}))
    print(out, flush=True)


def diagnostics_for(source, evaluated):
    weights = defaultdict(Counter)
    for row in rows(source / "prediction/tracklets/weights.csv.gz"):
        if row["duration"] == 8:
            weights[key(row, (*CONFIG, "window_index"))][row["persistent_id"]] += row["overall_weight"]
    output = []
    for k, entries in sorted(group((r for r in evaluated if r["duration"] == 8), CONFIG).items()):
        most = []
        peak = []
        for r in entries:
            ids = weights[(*k, r["window_index"])]
            if ids:
                ident, weight = ids.most_common(1)[0]
                most.append(dict(window=r["window_index"], id=ident, weight=weight))
            if r.get("peak_hz") is not None:
                peak.append(round(r["peak_hz"] * 60, 1))
        effective = [r["effective_ids"] for r in entries if r.get("effective_ids") is not None]
        output.append(dict(zip(CONFIG, k)) | dict(peak_bpm_in_window_order=peak, dominant_ids=most,
                      max_single_id_weight=max((item["weight"] for item in most), default=None),
                      minimum_effective_ids=min(effective, default=None)))
    return output


def report(out, summary, diagnostics, historical, support):
    def fmt(value):
        return f"{value:.2f}" if value is not None else "—"

    contrasts = [m for m in summary["matched_metrics"] if m["left_branch"] == "T-new"
                 and m["right_branch"] in ("T-long", "T-all") and m["left_weight"] == m["right_weight"]]
    def verdict(group):
        if not all(r["paired"] for r in group):
            return "Incomplete matched support"
        signs = [r["mean_left_minus_right_absolute_error"] < 0 for r in group]
        return ("Lower matched MAE against both comparators" if all(signs) else
                "Lower matched MAE against one comparator" if any(signs) else
                "No lower matched MAE against either comparator")

    lines = ["# Stage 14.1C · Frozen provisional pilot evaluation", "",
             "The results below use the exploratory first-timestamp-rebased nominal-zero scenario. "
             "Provider subject/session identity, clock mapping and physical synchronization remain unverified. "
             "Strict accuracy is unavailable. The video was opened for hashing only. "
             "The single pilot reference was opened for evaluation after seal verification.", "",
             "## Short-only comparison", "",
             "| Grid | Method | Weighting | T-new matched result |",
             "|---|---|---|---|"]
    for (grid, method, weight), entries in sorted(group(contrasts, ("grid", "method", "left_weight")).items()):
        lines.append(f"| {grid} | {method.upper()} | {weight} | {verdict(entries)} |")
    lines += ["", "Negative Δ favors T-new. Gains and losses count within-5 BPM flips among jointly evaluable pairs. "
              "Coverage-only differences are exported separately in the matched metrics.", "",
              "| Grid | Method | Weight | Comparator | Paired / planned | T-new MAE | Comparator MAE | Δ BPM | Within-5 gain / loss |",
              "|---|---|---|---|---:|---:|---:|---:|---:|"]
    for r in contrasts:
        lines.append(f"| {r['grid']} | {r['method'].upper()} | {r['left_weight']} | {r['right_branch']} | "
                     f"{r['paired']} / {r['planned']} | {fmt(r['left_matched_mae'])} | "
                     f"{fmt(r['right_matched_mae'])} | {fmt(r['mean_left_minus_right_absolute_error'])} | "
                     f"{r['within_5_gain']} / {r['within_5_loss']} |")
    primary = [r for r in contrasts if (r["grid"], r["method"], r["left_weight"]) == ("primary", "pos", "bounded")]
    lines += ["", f"**Primary bounded POS.** {verdict(primary)} on the frozen pilot. "
              "Stage 13.6 recorded a bounded short-only POS improvement on recording_02 under its historical "
              "conditional alignment policy. The development observations below retain their original policy labels.", "",
              "| Recording | Grid | Branch | Available for error / planned | MAE (BPM) | Within 5 |",
              "|---|---|---|---:|---:|---:|"]
    for r in historical:
        if r["method"] == "pos" and r["weighting"] == "bounded":
            lines.append(f"| {r['recording']} | {r['grid']} | {r['branch']} | "
                         f"{r.get('evaluable', r.get('jointly_evaluable'))} / {r['planned']} | "
                         f"{fmt(r.get('mae', r.get('mae_bpm')))} | {r.get('within_5', r.get('within_5_count'))} |")
    lines += ["", "## Coverage and timing", "",
              f"The frozen table has {summary['resolved']} resolved predictions across {summary['planned']} planned rows. "
              f"{summary['jointly_evaluable']} rows support exploratory errors. The reference supports "
              f"{summary['reference_supported_windows']} of 10 distinct grid/window bounds. "
              "Face ROI is a conventional comparator. Overlapping windows and grids share observations, "
              "and the pilot supplies only one recording.", "",
              "| Grid | Method | Branch | Weight | Resolved / supported / evaluable / planned | MAE (BPM) | Within 5 |",
              "|---|---|---|---|---:|---:|---:|"]
    for r in summary["metrics"]:
        lines.append(f"| {r['grid']} | {r['method'].upper()} | {r['branch']} | {r['weighting']} | "
                     f"{r['resolved']} / {r['reference_supported']} / {r['jointly_evaluable']} / {r['planned']} | "
                     f"{fmt(r['mae_bpm'])} | {r['within_5_count']} |")
    maximum = max((r["max_support_gap_seconds"] for r in support if r["max_support_gap_seconds"] is not None), default=None)
    lines += ["", f"Archived decoder and raw reference origins were {summary['decoder_origin_seconds']:.6f} s and "
              f"{summary['reference_origin_seconds']:.6f} s. The historical evaluator integrates the reported HR "
              "row over exact bounds with piecewise-linear interpolation and no extrapolation. Stage 13.6 used "
              "the saved clock axes under an assumed common zero. This scenario explicitly subtracts each "
              "origin, which produces the same numerical axes when both starts are zero.", "",
              f"Reference duplicate groups totaled {len(summary['duplicates'])}. The largest window support gap was "
              f"{maximum:.3f} s against the frozen 0.25 s limit." if maximum is not None else "Window support gaps were unavailable.",
              "", "## Archived spectra and contribution", ""]
    for r in diagnostics:
        if (r["branch"], r["weighting"]) == ("T-new", "bounded"):
            lines.append(f"- {r['grid']} {r['method'].upper()} T-new bounded peaks in BPM were "
                         f"{', '.join(map(str, r['peak_bpm_in_window_order']))}. Its largest single-ID weight "
                         f"was {fmt(r['max_single_id_weight'])}, with minimum effective ID count "
                         f"{fmt(r['minimum_effective_ids'])}.")
    peaks = Counter(peak for r in diagnostics if r["weighting"] == "bounded" for peak in r["peak_bpm_in_window_order"])
    lines += ["", f"The most frequent archived bounded-weight peak values and counts were {peaks.most_common(5)}. "
              "Repeated peaks are compatible with persistent periodic structure. Their physiological or nuisance "
              "origin remains unresolved. Archived ID weights describe concentration. A crop-based classification "
              "is unavailable for this pilot.", "",
              "## Verification", "",
              f"Verified {summary['sealed_inputs_verified_before_and_after']} source hashes before and after evaluation. "
              f"Runtime through summary generation was {summary['runtime_seconds']:.1f} seconds. "
              "The regression and exact-join fixtures passed. Other recordings were outside the dataset access boundary. "
              "The study did not run extraction, tune parameters or promote a branch.", "",
              "[Regression log](regression_results.txt) · [Matched metrics](matched_metrics.csv) · "
              "[Strict status](strict_status.csv) · [Historical matched contrasts](historical_matched_comparison.csv) · "
              "[Primary and secondary rate plots](plots/)"]
    (out / "stage14_1c_verification_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
