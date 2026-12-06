"""Post-freeze comparison and independent persisted-table checks for Stage 11."""
from collections import Counter
import hashlib
from itertools import combinations
import json
from math import isclose, sqrt
from pathlib import Path
import statistics
from time import perf_counter

import cv2
import matplotlib.pyplot as plt
import numpy as np

from src.evaluation import ASSUMPTION, POLICIES, evaluate_rows, summarize
from src.face_roi_baseline import CLOCK_FIELDS, METHODS
from src.label_storage import sha256_file
from stage7 import read_json, write_csv, write_json
from stage8 import index_rows, read_csv

LABELS = dict(face_roi_pos="Face ROI POS", face_roi_chrom="Face ROI CHROM",
              superpixel_pos="Superpixel POS", superpixel_chrom="Superpixel CHROM")
COLORS = dict(zip(LABELS, ("#286393", "#944671", "#118162", "#ad6125"), strict=True))


def match_windows(rows, members, windows, name):
    indexed = index_rows(rows, ("pipeline", "window_index"))
    evidence, selected = [], {pipeline: [] for pipeline in members}
    for window in windows:
        group = [indexed[pipeline, window] for pipeline in members]
        anchor = group[0]
        keys = ("reference_primary_bpm", "reference_status", "reference_reason")
        reference = tuple(anchor[k] for k in keys)
        if any(tuple(r[k] for k in keys) != reference for r in group):
            raise ValueError(f"Reference disagreement in {name} window {window}")
        failures = [f"{r['pipeline']}={r['estimate_status']}/{r['estimate_reason'] or ''}"
                    for r in group if r["predicted_bpm"] is None]
        if reference[1] != "available":
            failures.append(f"reference={reference[1]}/{reference[2] or ''}")
        include = all(r["evaluable"] for r in group)
        if include == bool(failures):
            raise ValueError("Comparison exclusion reasons disagree with evaluability")
        differences = ({f"{a['pipeline']}_minus_{b['pipeline']}":
                        a["absolute_error_bpm"] - b["absolute_error_bpm"]
                        for a, b in combinations(group, 2)} if include else None)
        for r in group:
            if include:
                selected[r["pipeline"]].append(r)
            evidence.append(dict(comparison=name, window_index=window, start_seconds=r["start_seconds"],
                                 end_seconds=r["end_seconds"], pipeline=r["pipeline"], included=include,
                                 excluded_reason="; ".join(failures), reference_status=reference[1],
                                 reference_reason=reference[2], reference_bpm=reference[0],
                                 predicted_bpm=r["predicted_bpm"], estimate_status=r["estimate_status"],
                                 estimate_reason=r["estimate_reason"], signed_error_bpm=r["signed_error_bpm"],
                                 absolute_error_bpm=r["absolute_error_bpm"], absolute_error_differences_bpm=differences))
    return evidence, selected


def audit_baseline(folder, config, diagnostics):
    from stage11 import require

    rows = read_csv(folder / "baseline_roi_rgb.csv.gz")
    candidates = read_csv(folder / "baseline_candidate_signals.csv.gz")
    hr = read_csv(folder / "baseline_heart_rate_windows.csv")
    require(len(rows) == len(candidates) == config["decoder"]["count"] and len(hr) == 6,
            "Unexpected frozen baseline table sizes")
    require(dict(Counter(r["roi_status"] for r in rows)) == diagnostics["statuses"], "ROI coverage mismatch")
    for i, (r, candidate) in enumerate(zip(rows, candidates, strict=True)):
        require(r["frame_index"] == candidate["frame_index"] == i
                and tuple(r[k] for k in CLOCK_FIELDS) == tuple(candidate[k] for k in CLOCK_FIELDS)
                and r["roi_status"] == candidate["roi_status"], "Frozen candidate clock mismatch")
        for method in METHODS:
            valid = candidate[f"{method}_valid"]
            require(valid == (candidate[f"{method}_candidate"] is not None)
                    == (candidate[f"{method}_status"] == "valid")
                    == (candidate[f"{method}_contributions"] > 0)
                    == (candidate[f"{method}_overlap_weight"] > 0)
                    and (not valid or r["roi_status"] == "valid"), "Frozen candidate missingness mismatch")

    examples = []
    for path in sorted((folder / "plots").glob("frame_*_original.png")):
        index = int(path.stem.split("_")[1])
        row = rows[index]
        frame = cv2.imread(str(path), cv2.IMREAD_COLOR)
        require(hashlib.sha256(frame.tobytes()).hexdigest() == row["pixel_sha256"], "Saved frame payload mismatch")
        if row["roi_status"] == "valid":
            x, y, right, bottom = json.loads(row["roi_xyxy"])
            pixels = frame[y:bottom, x:right].reshape(-1, 3)
            rgb = pixels[:, ::-1].sum(axis=0, dtype=np.float64) / len(pixels)
            require(len(pixels) == row["roi_pixels"] and np.array_equal(rgb, [row[f"mean_{c}"] for c in "rgb"]),
                    "Saved ROI direct mean mismatch")
        else:
            require(row["roi_pixels"] == 0 and all(row[f"mean_{c}"] is None for c in "rgb"),
                    "Missing ROI carried RGB")
        examples.append(index)

    resolved = []
    for r in hr:
        w = config["windows"][r["window_index"]]
        method = r["method"]
        local = candidates[w["first_frame"]:w["stop_frame"]]
        require([c["frame_index"] for c in local] == list(range(r["first_frame"], r["last_frame"] + 1))
                and all(w["start"] <= c[k] < w["end"] for c in local for k in CLOCK_FIELDS),
                "Frozen HR window membership mismatch")
        for side, observation in (("first", local[0]), ("last", local[-1])):
            require(all(r[f"{side}_{clock.split('_')[0]}_seconds"] == observation[clock] for clock in CLOCK_FIELDS),
                    "Frozen HR clock boundary mismatch")
        valid = [c for c in local if c[f"{method}_valid"]]
        detector_missing = sum(c["roi_status"] != "valid" for c in local)
        require(len(valid) == r["valid_samples"] and len(local) == r["expected_samples"]
                and detector_missing == r["detector_missing_samples"]
                and len(local) - len(valid) - detector_missing == r["candidate_missing_samples"],
                "Window availability count mismatch")
        if len(valid) < len(local):
            require(not r["spectrum_attempted"] and r["estimate_status"] == "algorithmically_unavailable"
                    and r["candidate_bpm"] is None, "A missing-candidate window carried an estimate")
        if r["candidate_bpm"] is not None:
            audit_peak(r, [c[f"{method}_candidate"] for c in local], config)
            resolved.append([method, r["window_index"]])
    for method in METHODS:
        count = sum(row[f"{method}_valid"] for row in candidates)
        require(count == diagnostics["candidate_coverage"][method]["valid_samples"], "Candidate coverage mismatch")
    return dict(rgb_rows=len(rows), candidate_rows=len(candidates), hr_rows=len(hr), checked_roi_frame_indices=examples,
                independent_fft_verified=resolved, time_membership_checked=True)


def audit_peak(row, samples, config):
    from stage11 import require

    y = np.asarray(samples)
    n = len(y)
    t = np.arange(n)
    design = np.column_stack((np.ones(n), t))
    normalized = y - design @ np.linalg.lstsq(design, y, rcond=None)[0]
    normalized /= normalized.std()
    detrended = normalized - design @ np.linalg.lstsq(design, normalized, rcond=None)[0]
    fps = config["decoder"]["fps"]
    hz = np.fft.rfftfreq(n, 1 / fps)
    taper = .5 - .5 * np.cos(2 * np.pi * t / n)
    psd = abs(np.fft.rfft(detrended * taper)) ** 2 / (fps * np.dot(taper, taper))
    psd[1:-1 if n % 2 == 0 else None] *= 2
    settings = config["stage9"]["spectral_config"]
    inside = np.flatnonzero((hz >= settings["low_hz"]) & (hz <= settings["high_hz"]))
    peak = inside[psd[inside].argmax()]
    require(inside[0] < peak < inside[-1] and psd[peak] > max(psd[peak - 1], psd[peak + 1])
            and isclose(row["peak_hz"], hz[peak], abs_tol=1e-14)
            and isclose(row["candidate_bpm"], 60 * hz[peak], abs_tol=1e-12)
            and isclose(row["peak_psd"], psd[peak], rel_tol=1e-10), "Independent FFT peak audit mismatch")


def stage10_inputs(config):
    from stage11 import OUTPUTS, REFERENCE, require, verify_hashes

    directory = OUTPUTS / "stage10"
    summary_path = directory / "stage10_summary.json"
    manifest = read_json(summary_path)
    names = ("stage10_config.json", "reference_windows.csv", "reference_timing_diagnostics.json",
             "evaluation_windows.csv", "evaluation_metrics.csv", "paired_comparison.csv")
    paths = {name: directory / name for name in names}
    records = {str(path): manifest["output_sha256"][name] for name, path in paths.items()}
    verify_hashes(records)
    verify_hashes(manifest["input_sha256"])
    policy = read_json(paths["stage10_config.json"])
    timing = read_json(paths["reference_timing_diagnostics.json"])
    stage1 = read_json(OUTPUTS / "stage1/metadata_summary.json")
    recorded_refs = {Path(p).resolve(): v for p, v in manifest["input_sha256"].items()}
    mark = policy["reference_provenance"]
    require(manifest["config_sha256"] == records[str(paths["stage10_config.json"])]
            and manifest["stage"] == 10 and manifest["policies"] == policy
            and manifest["input_sha256"] == policy["input_sha256"]
            and policy["assumption"] == ASSUMPTION and policy["reference_timestamp_units"] == "seconds"
            and policy["max_interpolation_support_gap_seconds"] == .25
            and policy["primary"] == "Average duplicate HR at exactly equal timestamps; linear boundary limits and trapezoidal integral"
            and config["windows"] == policy["windows"]
            and config["common_window_indices"] == policy["common_window_indices"]
            and Path(timing["path"]).resolve() == Path(mark["path"]).resolve() == REFERENCE
            and mark["sha256_matches_stage1"]
            and recorded_refs[REFERENCE] == stage1["input_integrity"]["before"][str(REFERENCE)]
            == stage1["input_integrity"]["after"][str(REFERENCE)],
            "Stage 10 stored reference or primary policy mismatch")
    refs = index_rows(read_csv(paths["reference_windows.csv"]), ("window_index", "policy"))
    require(set(refs) == {(w["index"], p) for w in config["windows"] for p in POLICIES},
            "Stage 10 stored reference rows differ from the planned grid")
    for w in config["windows"]:
        row = refs[w["index"], POLICIES[0]]
        require((row["start_seconds"], row["end_seconds"]) == (w["start"], w["end"])
                and (row["reference_status"] == "available") == (row["reference_bpm"] is not None),
                "Stage 10 reference status or exact bounds disagree")
    return paths, refs, records | {str(summary_path): sha256_file(summary_path)} | manifest["input_sha256"]


def verify_original(rows, paths, metrics, matched):
    from stage11 import require

    saved = index_rows(read_csv(paths["evaluation_windows.csv"]), ("window_index", "method", "population"))
    original = [r for r in rows if r["pipeline"].startswith("superpixel_")]
    require(sum(key[2] == "native" for key in saved) == len(original) == 6 and
            all(all(r[k] == v for k, v in saved[r["window_index"], r["method"], "native"].items()) for r in original),
            "Original superpixel predictions or errors changed")
    prior_metrics = index_rows(read_csv(paths["evaluation_metrics.csv"]), ("method", "population", "scope"))
    for r in metrics:
        if not r["pipeline"].startswith("superpixel_"):
            continue
        method = r["pipeline"].split("_")[-1]
        if r["scope"] in ("all_planned", "common_planned"):
            expected = prior_metrics[method, "native", r["scope"]]
            require(all(r[key] == value for key, value in expected.items() if key not in ("method", "population")),
                    "Original superpixel native metrics changed")
        if r["scope"] == "superpixel_pos_vs_chrom":
            expected = prior_metrics[method, "paired", "matched_common"]
            keys = ("evaluable_windows", "mae_bpm", "rmse_bpm", "signed_bias_bpm")
            require(all(r[key] == expected[key] for key in keys), "Original Stage 10 matched metrics changed")
    old_matches = read_csv(paths["paired_comparison.csv"])
    current = [r for r in matched if r["comparison"] == "superpixel_pos_vs_chrom"]
    require({r["window_index"] for r in current if r["included"]} ==
            {r["window_index"] for r in old_matches if r["matched_evaluable"]}, "Original Stage 10 matched set changed")
    for row in old_matches:
        for r in (r for r in current if r["window_index"] == row["window_index"]):
            method = r["pipeline"].split("_")[-1]
            require(r["reference_bpm"] == row["reference_primary_bpm"] and
                    all(r[key] == row[f"{method}_{key}"] for key in ("predicted_bpm", "estimate_status",
                                                                  "signed_error_bpm", "absolute_error_bpm")),
                    "Original Stage 10 matched values changed")
            if r["included"]:
                require(row["pos_minus_chrom_absolute_error_bpm"] ==
                        r["absolute_error_differences_bpm"]["superpixel_pos_minus_superpixel_chrom"],
                        "Original Stage 10 absolute-error difference changed")


def metric(pipeline, scope, rows, planned):
    return dict(pipeline=pipeline, scope=scope, comparison_grid_windows=planned,
                window_indices=[r["window_index"] for r in rows],
                unavailable_predictions=sum(r["predicted_bpm"] is None for r in rows), **summarize(rows))


def audit_exports(folder):
    from stage11 import require

    rows = read_csv(folder / "comparison_windows.csv")
    metrics = read_csv(folder / "comparison_metrics.csv")
    matched = read_csv(folder / "matched_comparisons.csv")
    require(len(index_rows(rows, ("pipeline", "window_index"))) == 12, "Comparison native row count mismatch")
    for r in rows:
        predicted, reference = r["predicted_bpm"], r["reference_primary_bpm"]
        if predicted is None or reference is None:
            require(not r["evaluable"] and r["absolute_error_bpm"] is None and r["signed_error_bpm"] is None,
                    "An unavailable prediction/reference contributed numerical error")
        else:
            require(r["evaluable"] and r["signed_error_bpm"] == predicted - reference
                    and r["absolute_error_bpm"] == abs(predicted - reference), "Independent error mismatch")
    for m in metrics:
        ids = set(json.loads(m["window_indices"]))
        subset = [r for r in rows if r["window_index"] in ids and r["pipeline"] == m["pipeline"]]
        signed = [r["signed_error_bpm"] for r in subset if r["evaluable"]]
        require(m["planned_windows"] == len(subset) and m["evaluable_windows"] == len(signed)
                and m["prediction_available"] == sum(r["predicted_bpm"] is not None for r in subset)
                and m["reference_available"] == sum(r["reference_status"] == "available" for r in subset),
                "Independent coverage mismatch")
        if m["scope"] not in ("all_planned", "common_planned"):
            require(ids == {r["window_index"] for r in matched if r["comparison"] == m["scope"] and r["included"]},
                    "Matched metrics use excluded windows")
        actual = (m["mae_bpm"], m["rmse_bpm"], m["signed_bias_bpm"])
        expected = (statistics.mean(map(abs, signed)), sqrt(statistics.mean(e * e for e in signed)),
                    statistics.mean(signed)) if signed else (None,) * 3
        require(all(a == e or a is not None and e is not None and isclose(a, e, abs_tol=1e-12)
                    for a, e in zip(actual, expected, strict=True)), "Independent aggregate error mismatch")
    return dict(native_rows=len(rows), metric_rows=len(metrics), matched_rows=len(matched))


def plot_results(folder, rows, metrics, matched, windows, comparisons):
    labels = [f"[{w['start']:g}, {w['end']:g}) s" for w in windows]
    ids = np.arange(len(windows))

    def series(axis, source, field, members):
        for offset, pipeline in enumerate(members):
            data = {r["window_index"]: r[field] for r in source if r["pipeline"] == pipeline}
            axis.plot(ids + (offset - (len(members) - 1) / 2) * .14,
                      [data.get(i) if data.get(i) is not None else np.nan for i in ids],
                      "o", color=COLORS[pipeline], label=LABELS[pipeline])
        axis.set(xticks=ids, xticklabels=labels)

    fig, axis = plt.subplots(figsize=(9, 4), layout="constrained")
    series(axis, rows, "predicted_bpm", LABELS)
    axis.plot(ids, [r["reference_primary_bpm"] for r in rows if r["pipeline"] == "face_roi_pos"], "D",
              color="black", label="Mean reported HR")
    axis.set(ylabel="Heart rate (BPM)", title="Native predictions by planned window (gaps indicate unavailable estimates)")
    axis.legend(fontsize=8)
    fig.savefig(folder / "hr_four_methods.png", dpi=150)
    plt.close(fig)

    errors = [r["absolute_error_bpm"] for r in rows if r["absolute_error_bpm"] is not None]
    fig, axes = plt.subplots(2, 3, figsize=(13, 7), layout="constrained")
    for axis, (scope, members) in zip(axes.flat, [("native", LABELS), *comparisons.items()], strict=True):
        source = rows if scope == "native" else [r for r in matched if r["comparison"] == scope and r["included"]]
        note = "Native coverage" if scope == "native" else (
            f"{scope.replace('_', ' ')} (n={len({r['window_index'] for r in source})})")
        series(axis, source, "absolute_error_bpm", members)
        if not any(r["absolute_error_bpm"] is not None for r in source):
            axis.text(.5, .53, "Unavailable", transform=axis.transAxes, ha="center")
        axis.set(title=note, ylabel="Absolute error (BPM)", ylim=(0, max(errors, default=1) * 1.15))
    axes[0, 0].legend(fontsize=7)
    fig.savefig(folder / "absolute_error_comparison.png", dpi=150)
    plt.close(fig)

    fig, axes = plt.subplots(1, 2, figsize=(10, 4), layout="constrained", sharey=True)
    for axis, scope in zip(axes, ("all_planned", "common_planned"), strict=True):
        group = {m["pipeline"]: m for m in metrics if m["scope"] == scope}
        for y, pipeline in enumerate(LABELS):
            row = group[pipeline]
            total = row["planned_windows"]
            for offset, field, style in ((-.12, "prediction_available", "o"), (.12, "evaluable_windows", "+")):
                available = row[field]
                axis.plot(available / total, y + offset, marker=style, color=COLORS[pipeline])
                axis.annotate(f"{available}/{total}", (available / total, y + offset), xytext=(7, 0),
                              textcoords="offset points", va="center", fontsize=8)
        axis.set(xlim=(-.05, 1.16), xlabel="Fraction of planned windows (circle predicted, plus evaluable)",
                 yticks=list(range(len(LABELS))), yticklabels=list(LABELS.values()),
                 title="All planned windows" if scope == "all_planned" else "Originally common windows")
    axes[0].invert_yaxis()
    fig.savefig(folder / "coverage_comparison.png", dpi=150)
    plt.close(fig)


def fmt(value, precision=3):
    return "unavailable" if value is None else f"{value:.{precision}f}"


def report(folder, summary, config, diagnostics, rows, metrics, matched, comparisons, review):
    freeze = summary["prediction_freeze"]
    status_counts = ", ".join(f"{name} {count}" for name, count in sorted(diagnostics["statuses"].items()))
    regression = next(line for line in (folder / "test_results.txt").read_text(encoding="utf-8").splitlines()
                      if line.startswith("Ran "))
    env, detector, area = config["environment"], config["detector"], diagnostics["roi_area_pixels"]
    text = f"""# Stage 11 verification report

This retrospective comparison uses the original recording and Stage 10 Assumption A. The video and reference share a nominal zero origin. Physical synchronization and same-subject provenance are unverified. The reference target is the exact stored time-weighted mean reported HR.

## Detector amendment and video verification

CUDA OpenCV {env['opencv']} lists xobjdetect, objdetect and cudaobjdetect as disabled. Attempted classifier construction through cv2.xobjdetect.CascadeClassifier failed because the module was absent. The existing CPU environment loaded the specified Haar XML and ran detectMultiScale on {freeze['smoke']['actual_decoded_frames']} actual frames. The smoke produced {freeze['smoke']['valid_roi_frames']}/{freeze['smoke']['actual_decoded_frames']} usable ROIs. Detector Python {detector['python']}, OpenCV {detector['opencv']}, NumPy {detector['numpy']}. XML SHA-256 is {detector['xml_sha256']}. Both environments were preserved.

Unchanged .venv-cuda decoded the AVI sequentially using MSMF at 640 x 480, 29.609362 FPS and 1,368 frames. The decoded index and both timestamps matched the frozen time basis at every frame. Read termination occurred after the expected count. OpenCV does not distinguish EOF from an error at that point. Every raw worker payload matched its decoded BGR SHA-256. The audit found {len(diagnostics['stage1_lossless_frame_checks'])} pixel-exact Stage 1 lossless images and {len(diagnostics['stage4_original_region_mean_checks'])} exact original Stage 4 region means at stored spot checks. Earlier artifacts did not contain an all-frame decoded pixel digest. Stage 3 label-map hashes verify labels.

The single-face policy accepted **{diagnostics['valid_roi_frames']}/{diagnostics['detector_frame_denominator']}** frames ({status_counts}). Accepted areas ranged from {area['min'] if area else 'unavailable'} to {area['max'] if area else 'unavailable'} pixels. The crop can include eyes, mouth, hair or background. {review}

"""
    for method, data in diagnostics["candidate_coverage"].items():
        text += (f"- {method.upper()} candidate coverage was {data['valid_samples']}/{data['denominator']} frame samples. "
                 f"Candidate status counts were {data['statuses']}.\n")
    text += f"\nThe final {config['expected_trailing_frames']} frames lie outside the planned grid.\n"
    text += "\n## Native results\n\n"
    text += "| Pipeline | Window (s) | Reference BPM | Predicted BPM | Signed error BPM | Absolute error BPM | Decision |\n"
    text += "|---|---|---:|---:|---:|---:|---|\n"
    for r in rows:
        decision = (r["estimate_reason"] or r["confidence_flag"]).replace("|", ", ")
        window = f"[{r['start_seconds']:g}, {r['end_seconds']:g})"
        text += (f"| {LABELS[r['pipeline']]} | {window} | {fmt(r['reference_primary_bpm'], 8)} | {fmt(r['predicted_bpm'])} | "
                 f"{fmt(r['signed_error_bpm'])} | {fmt(r['absolute_error_bpm'])} | {decision} |\n")
    text += "\n| Pipeline / scope | Predicted | Reference available | Evaluable | MAE BPM | RMSE BPM | Bias BPM |\n"
    text += "|---|---:|---:|---:|---:|---:|---:|\n"
    for m in metrics:
        if m["scope"] not in ("all_planned", "common_planned"):
            continue
        total = m["planned_windows"]
        scope = "all planned" if m["scope"] == "all_planned" else "originally common"
        text += (f"| {LABELS[m['pipeline']]} / {scope} | {m['prediction_available']}/{total} | "
                 f"{m['reference_available']}/{total} | {m['evaluable_windows']}/{total} | "
                 f"{fmt(m['mae_bpm'])} | {fmt(m['rmse_bpm'])} | {fmt(m['signed_bias_bpm'])} |\n")
    text += ("\n## Matched comparisons\n\nA single matched window gives one absolute error for both MAE and RMSE. "
             "The matched CSV includes exact references, predictions, errors and pairwise absolute-error differences.\n")
    for name, members in comparisons.items():
        details = [r for r in matched if r["comparison"] == name and r["pipeline"] == members[0]]
        text += f"\n### {name.replace('_', ' ')}\n\nMatched **{sum(r['included'] for r in details)}/{len(details)}** windows.\n"
        for r in details:
            window = f"[{r['start_seconds']:g}, {r['end_seconds']:g}) s"
            result = "included" if r["included"] else "excluded because " + r["excluded_reason"].replace("|", ", ")
            text += f"\n- {window} {result}."
        text += "\n\n| Pipeline | MAE BPM | RMSE BPM | Bias BPM |\n|---|---:|---:|---:|\n"
        for m in (m for m in metrics if m["scope"] == name):
            text += f"| {LABELS[m['pipeline']]} | {fmt(m['mae_bpm'])} | {fmt(m['rmse_bpm'])} | {fmt(m['signed_bias_bpm'])} |\n"

    chrom = [r for r in matched if r["comparison"] == "roi_vs_superpixel_chrom"
             and r["included"] and r["pipeline"] == "face_roi_chrom"]
    if chrom:
        differences = [r["absolute_error_differences_bpm"]["face_roi_chrom_minus_superpixel_chrom"] for r in chrom]
        interpretation = ("The face ROI minus superpixel CHROM absolute-error differences were "
                          + ", ".join(f"{value:+.3f}" for value in differences) + " BPM. "
                          + ("Lower ROI error is consistent with an effect of the spatial pipeline. "
                             if any(value < 0 for value in differences) else "")
                          + "Pooling, tracking, selection and fusion vary together, so their effects cannot be isolated.")
    else:
        interpretation = ("The two CHROM pipelines have no common evaluable window. "
                          "These results cannot assess whether the spatial pipeline reduces CHROM error.")
    text += f"""
## Interpretation and verification

{interpretation} This is development evidence from one recording. Choosing a method would require new recordings and a frozen protocol. Optional selected and retained superpixel overlays were omitted. Stage 12 was outside this run.

{regression}. The decoder, signal processing and evaluation process used Python {env['python']}, NumPy {env['numpy']}, SciPy {env['scipy']} and Matplotlib {env['matplotlib']} on {env['platform']} with {env['cpu']}. The prediction phase took {freeze['runtime_seconds']['full_prediction']:.3f} s, including {freeze['runtime_seconds']['extraction_and_images']:.3f} s for decoding, detection, RGB measurement and example images. Evaluation and audits took {summary['evaluation_seconds']:.3f} s through plotting. The audit reloaded the frozen tables, checked crop means and resolved FFT peaks, reconciled all 12 native rows, recomputed coverage and errors, and reproduced the original Stage 10 superpixel metrics and matched result.

## Commands

    {freeze['smoke']['command']}
    {freeze['command']}
    {summary['evaluation_command']}

[Run summary](stage11_summary.json) | [Frozen config](stage11_config.json) | [Prediction freeze](baseline_prediction_freeze.json) | [Regression log](test_results.txt) | [Detection diagnostics](detection_diagnostics.json)

[Native windows](comparison_windows.csv) | [Metrics](comparison_metrics.csv) | [Matched windows](matched_comparisons.csv)

[ROI examples](plots/roi_examples.png) | [Candidate waveforms](plots/baseline_waveforms.png) | [Baseline spectra](plots/baseline_psd.png) | [HR comparison](plots/hr_four_methods.png) | [Errors](plots/absolute_error_comparison.png) | [Coverage](plots/coverage_comparison.png)
"""
    (folder / "stage11_verification_report.md").write_text(text, encoding="utf-8")


def evaluate(folder, review):
    from stage11 import COMPARISONS, OUTPUTS, PIPELINES, command, prior_stats, require, validate_freeze, verify_hashes

    start = perf_counter()
    names = ("comparison_windows.csv", "comparison_metrics.csv", "matched_comparisons.csv",
             "stage11_summary.json", "stage11_verification_report.md", "plots/hr_four_methods.png",
             "plots/absolute_error_comparison.png", "plots/coverage_comparison.png")
    require(not any((folder / name).exists() for name in names), "Refusing to overwrite evaluation outputs")
    freeze = validate_freeze(folder)
    prior = prior_stats()
    config = read_json(folder / "stage11_config.json")
    diagnostics = read_json(folder / "detection_diagnostics.json")
    independent = audit_baseline(folder, config, diagnostics)
    paths, refs, stage10_hashes = stage10_inputs(config)
    native = read_csv(folder / "baseline_heart_rate_windows.csv")
    superpixel = read_csv(OUTPUTS / "stage9/heart_rate_windows.csv")
    evaluation, _ = evaluate_rows(native + [r for r in superpixel if r["population"] == "native"], refs)
    rows = sorted((dict(pipeline=("face_roi_" if r["source"] == "stage11" else "superpixel_") + r["method"]) | r
                   for r in evaluation), key=lambda r: (PIPELINES.index(r["pipeline"]), r["window_index"]))
    windows = config["windows"]
    all_ids = [w["index"] for w in windows]
    common_ids = config["common_window_indices"]
    metrics = []
    for pipeline in PIPELINES:
        group = [r for r in rows if r["pipeline"] == pipeline]
        metrics.extend((metric(pipeline, "all_planned", group, len(all_ids)),
                        metric(pipeline, "common_planned",
                               [r for r in group if r["window_index"] in common_ids], len(common_ids))))
    matched = []
    for name, members in COMPARISONS.items():
        evidence, selection = match_windows(rows, members, all_ids, name)
        matched.extend(evidence)
        metrics.extend(metric(pipeline, name, group, len(all_ids)) for pipeline, group in selection.items())

    verify_original(rows, paths, metrics, matched)
    write_csv(folder / "comparison_windows.csv", rows)
    write_csv(folder / "comparison_metrics.csv", metrics)
    write_csv(folder / "matched_comparisons.csv", matched)
    export_audit = audit_exports(folder)
    plot_results(folder / "plots", rows, metrics, matched, windows, COMPARISONS)
    verify_hashes(stage10_hashes)
    require(validate_freeze(folder) == freeze and prior == prior_stats(), "Prior result or freeze changed during evaluation")
    summary = dict(stage=11, status="complete", environment=config["environment"], detector=diagnostics["detector"],
                   evaluation_command=command(), prediction_freeze=freeze,
                   prediction_freeze_sha256=sha256_file(folder / "baseline_prediction_freeze.json"),
                   evaluation_seconds=perf_counter() - start, stage10_input_sha256_before=stage10_hashes,
                   stage10_input_sha256_after=stage10_hashes, previous_output_files_stat_checked=len(prior),
                   independent_baseline_audit=independent, independent_export_audit=export_audit,
                   original_stage10_results_unchanged=True, metrics=metrics, omitted_optional_overlays=True,
                   stage12_started=False)
    report(folder, summary, config, diagnostics, rows, metrics, matched, COMPARISONS, review)
    summary["output_sha256"] = {p.relative_to(folder).as_posix(): sha256_file(p)
                                for p in sorted(folder.rglob("*")) if p.is_file()}
    write_json(folder / "stage11_summary.json", summary)
    verify_hashes(summary["output_sha256"], folder)
    print(f"Completed Stage 11 evaluation in {folder}.")
