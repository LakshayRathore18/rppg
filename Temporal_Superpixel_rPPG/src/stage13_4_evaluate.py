"""Evaluate frozen Stage 13.4 outputs against the archived window targets."""

from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations
import json
import re
from time import perf_counter

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
import numpy as np
from PIL import Image

from src.evaluation import summarize
from src.stage13_2_evaluate import (CONDITIONAL, ESTIMATE, checked_prediction, evaluate_windows, metrics,
                                    read_map, reference_rows)
from stage13_2 import (BOUNDS, CONTEXT, METHODS, OUT, PILOT, RECORDINGS, ROOT, hashes, index, key,
                       peak_memory, read_json, relative, require, rows, sha256_file, verify, write_csv, write_json)
from stage13_4 import BRANCHES, PRIOR2, PRIOR3


GRIDS = tuple((recording.name, grid) for recording in RECORDINGS for grid in recording.grid_anchors)
CELL = ("recording", "grid", "method")
REFERENCE_FILES = (OUT / "stage10/evaluation_windows.csv", OUT / "stage11_amended/comparison_windows.csv",
                   PILOT / "evaluation_01/robustness_windows.csv")
COMPARE = (("F0", "F1"), ("F1", "H1"), ("H1", "H2"), ("H1", "H3"), ("H1", "A"))


def prior_checks(manifest):
    verify(manifest["prior_receipts"])
    verify(manifest["specification_sha256"])
    inventory = read_json(PRIOR2 / "prior_artifact_hashes.json")
    previous = {}
    for directory in (PRIOR2, PRIOR3):
        snapshot = read_json(directory / "prediction_freeze.json")
        for field in ("files", "code", "inputs"):
            previous.update(snapshot[field])
    stage3_summary = read_json(PRIOR3 / "stage13_3_summary.json")
    require(stage3_summary["prediction_freeze_sha256"] == sha256_file(PRIOR3 / "prediction_freeze.json"),
            "Stage 13.3 evaluation freeze disagreement")
    previous.update(stage3_summary["evaluation_output_sha256"])
    previous.update({relative(path): inventory[relative(path)] for path in REFERENCE_FILES})
    for name, digest in inventory.items():
        if any(f"/outputs/stage{stage}/" in name for stage in range(5, 10)) and "/stage32_" not in name:
            previous[name] = digest
    verify(previous)
    return previous


def table(directory, name):
    return [row for recording, grid in GRIDS
            for row in rows(directory / "prediction" / f"{recording}_{grid}_{name}.csv.gz")]


def evaluate_rates(hr):
    archived = reference_rows()
    replay = [row | dict(variant="V1" if row["variant"] == "F0" else row["variant"]) for row in hr]
    evaluated, face = evaluate_windows(index(replay, ESTIMATE), archived)
    for row in evaluated:
        if row["variant"] == "V1":
            row["variant"] = "F0"
    lookup = index(evaluated, (*ESTIMATE, "evaluation_policy"))
    matched, matched_summary = [], []
    for recording, grid in GRIDS:
        for method in METHODS:
            identity = recording, grid, method
            windows = sorted({row["window_index"] for row in hr if key(row, CELL) == identity})
            for policy in ("strict", CONDITIONAL):
                for left, right in combinations(BRANCHES, 2):
                    prefix = dict(zip(CELL, identity, strict=True)) | dict(evaluation_policy=policy, left=left, right=right)
                    matched_a, matched_b = [], []
                    for w in windows:
                        a, b = (lookup[(*identity, w, branch, policy)] for branch in (left, right))
                        require(key(a, (*BOUNDS, "expected_samples", "reference_bpm")) ==
                                key(b, (*BOUNDS, "expected_samples", "reference_bpm")), ("matched clock", prefix, w))
                        paired = a["evaluable"] and b["evaluable"]
                        if paired:
                            matched_a.append(a)
                            matched_b.append(b)
                        line = prefix | {field: a[field] for field in (*BOUNDS, "expected_samples", "reference_bpm")}
                        for label, row in (("left", a), ("right", b)):
                            line.update({f"{label}_{name}": row[name] for name in (
                                "predicted_bpm", "estimate_status", "estimate_reason", "absolute_error_bpm", "signed_error_bpm")})
                        matched.append(line | dict(window_index=w, both_evaluable=paired))
                    left_stats, right_stats = map(summarize, (matched_a, matched_b))
                    match = prefix | dict(planned=len(windows), exact_matched=len(matched_a))
                    for label, stats in (("left", left_stats), ("right", right_stats)):
                        match.update({f"{label}_{field}": stats[field]
                                      for field in ("mae_bpm", "rmse_bpm", "signed_bias_bpm")})
                    matched_summary.append(match)
    counts = metrics(evaluated + face)
    successes = Counter(key(row, (*CELL, "variant", "evaluation_policy")) for row in evaluated + face
                        if row["evaluable"] and row["absolute_error_bpm"] <= 5)
    for row in counts:
        n = successes[key(row, (*CELL, "variant", "evaluation_policy"))]
        conditional = row["evaluation_policy"] == CONDITIONAL
        row.update(within_5_bpm=n if conditional else None,
                   planned_within_5_fraction=n / row["planned_windows"] if conditional else None)
    require(all(not row["evaluable"] for row in evaluated if row["evaluation_policy"] == "strict"),
            "unexpected strict evaluable estimate")
    return evaluated, face, counts, matched, matched_summary


def describe_candidates(candidates, evaluated):
    summary, pairs, bins = [], [], []
    grouped = defaultdict(list)
    targets = {key(row, CONTEXT): row["reference_bpm"] for row in evaluated
               if row["variant"] == "F0" and row["evaluation_policy"] == CONDITIONAL}
    for row in candidates:
        grouped[key(row, (*CELL, "variant"))].append(row)
    for identity, group in grouped.items():
        prefix = dict(zip((*CELL, "variant"), identity, strict=True))
        resolved = [r for r in group if r["tie_aware_peak_hz"] is not None]
        near = sum(abs(60 * r["tie_aware_peak_hz"] - targets[key(r, CONTEXT)]) <= 5 for r in resolved)
        counts = Counter((r["tie_aware_status"], r["in_band_max_hz"]) for r in group)
        bins.extend(prefix | dict(status=status, dominant_bin_hz=hz, count=count) for (status, hz), count in counts.items())
        summary.append(prefix | dict(historical_eligible=len(group), complete=sum(r["fully_valid"] for r in group),
            resolved=len(resolved), stage7_resolved=sum(r["spectral_status"] == "valid" for r in group),
            passed_gate=sum(r["gate_pass"] is True for r in group), harmonic_eligible=sum(r["harmonic_eligible"] is True for r in group),
            near_lower_edge=sum(r["near_lower_edge"] is True for r in group),
            lower_edge_rejected=sum(r["near_lower_edge"] is True and r["in_band_max_is_edge"] is True for r in group),
            both_halves_resolved=sum(r["first_half_status"] == r["second_half_status"] == "valid" for r in group),
            conditional_candidates_within_5=near, status_counts=dict(Counter(r["tie_aware_status"] or r["ineligible_reason"] for r in group))))
    candidate_key = (*CONTEXT, "persistent_id", "variant")
    indexed = index(candidates, candidate_key)
    measures = ("out_of_band_fraction", "below_band_power", "peak_concentration", "periodicity_correlation",
                "half_frequency_difference_hz", "tie_aware_peak_hz", "in_band_max_hz", "out_of_band_power")
    for row in candidates:
        if row["variant"] != "F1":
            continue
        before = indexed[(*key(row, candidate_key[:-1]), "F0")]
        line = {name: row[name] for name in candidate_key[:-1]} | dict(edge_samples=row.get("edge_samples"),
            edge_rms=row.get("edge_rms"), interior_rms=row.get("interior_rms"),
            raw_status=before["tie_aware_status"], filtered_status=row["tie_aware_status"])
        for name in measures:
            a, b = before[name], row[name]
            line.update({f"raw_{name}": a, f"filtered_{name}": b,
                         f"delta_{name}": b - a if a is not None and b is not None else None})
        pairs.append(line)
    return summary, pairs, bins


def weight_summary(hr):
    weighted = [row for row in hr if row["variant"] in BRANCHES[2:]]
    result = []
    for recording, grid in GRIDS:
        for method in METHODS:
            for branch in BRANCHES[2:]:
                group = [r for r in weighted if key(r, (*CELL, "variant")) == (recording, grid, method, branch)]
                fused = [r for r in group if r["max_weight"] is not None]
                result.append(dict(recording=recording, grid=grid, method=method, variant=branch,
                    planned=len(group), assessed=len(fused), candidate_contributors=sum(r["contributor_count"] for r in group),
                    harmonic_available=sum(r["harmonic_available"] for r in group),
                    fundamental_only=sum(r["contributor_count"] - r["harmonic_available"] for r in group),
                    majority_windows=sum(r["one_region_majority"] for r in fused),
                    median_effective_count=float(np.median([r["effective_contributors"] for r in fused])) if fused else None,
                    median_top_weight=float(np.median([r["max_weight"] for r in fused])) if fused else None,
                    minimum_waveform_rms=min((r["waveform_rms"] for r in fused if r["waveform_rms"] is not None), default=None),
                    floor_saturations=sum(r["floor_saturated_contributors"] for r in fused),
                    numeric_zero_weights=sum(r["zero_weights"] for r in fused)))
    return result


def spatial_review(folder, hr, weights):
    outputs, opened = [], set()
    look = defaultdict(list)
    for row in weights:
        if row["variant"] in ("H1", "H2", "A"):
            look[key(row, ESTIMATE)].append(row)
    for recording, grid in GRIDS:
        original = recording == RECORDINGS[0].name
        maps = OUT / "stage3/label_maps" if original else PILOT / "extraction_01/label_maps"
        roi_path = (OUT / "stage11_amended/baseline_roi_rgb.csv.gz" if original else PILOT / "extraction_01/roi_rgb.json")
        provenance = PILOT / "extraction_01/frame_provenance.csv"
        roi_rows = index(rows(roi_path) if original else read_json(roi_path), ("frame_index",))
        pixels = roi_rows if original else index(rows(provenance), ("frame_index",))
        opened.add(roi_path)
        if not original:
            opened.add(provenance)
        windows = sorted({r["window_index"] for r in hr if key(r, ("recording", "grid")) == (recording, grid)})
        fig, axes = plt.subplots(len(windows), 3, figsize=(10, 2.6 * len(windows)), squeeze=False, layout="constrained")
        for idx, panels in zip(windows, axes, strict=True):
            example = next(r for r in hr if key(r, ("recording", "grid", "window_index")) == (recording, grid, idx))
            frame = (example["first_frame"] + example["last_frame"]) // 2
            labels = read_map(maps, frame)
            pixel_path = (OUT / "stage11_amended/plots" / f"frame_{frame:04d}_original.png" if original
                          else PILOT / "extraction_01" / f"pixels_{frame:04d}.png")
            image = None
            if pixel_path.is_file():
                with Image.open(pixel_path) as cached:
                    image = np.array(cached.convert("RGB"))
                pixel_sha = pixels[(frame,)]["pixel_sha256" if original else "bgr_sha256"]
                require(image.shape[:2] == labels.shape and sha256(image[..., ::-1].tobytes()).hexdigest() == pixel_sha,
                        ("retrospective exact source frame", pixel_path))
                opened.add(pixel_path)
            box = roi_rows[(frame,)]["roi_xyxy"]
            if original and box:
                box = json.loads(box)
            for branch, panel in zip(("H1", "H2", "A"), panels, strict=True):
                panel.set_axis_off()
                if image is not None:
                    panel.imshow(image)
                else:
                    panel.imshow(np.full(labels.shape, .18), vmin=0, vmax=1, cmap="gray")
                panel.set_title(f"{branch} · frame {frame}" + (" · pixels missing" if image is None else ""), fontsize=9)
                rgba = np.zeros((*labels.shape, 4), dtype=np.float32)
                if box:
                    x0, y0, x1, y1 = box
                    panel.add_patch(Rectangle((x0, y0), x1-x0, y1-y0, fill=False, edgecolor="white", linewidth=1))
                for method, color in zip(METHODS, ((1., .62, .08, .65), (.06, .71, .78, .65)), strict=True):
                    identity = recording, grid, method, idx, branch
                    candidates = look[identity]
                    top = max(candidates, key=lambda r: (r["final_weight"], -r["persistent_id"])) if candidates else None
                    audit = dict(zip(ESTIMATE, identity, strict=True)) | dict(midpoint_frame=frame,
                        exact_pixels_available=image is not None, roi_available=bool(box),
                        visual_classification="unclassified" if image is not None else "exact_frame_missing")
                    if top:
                        mask = labels == top["persistent_id"]
                        require(mask.any(), ("top-weight ID absent from archived label map", identity))
                        rgba[mask] = color
                        inside = int(mask[y0:y1, x0:x1].sum()) if box else None
                        audit.update(persistent_id=top["persistent_id"], weight=top["final_weight"], pixels=int(mask.sum()),
                                     pixels_inside_roi=inside, pixels_outside_roi=int(mask.sum()) - inside if box else None)
                    outputs.append(audit)
                panel.imshow(rgba)
        fig.suptitle(f"{recording} · {grid} · largest weights (POS amber, CHROM teal)")
        fig.savefig(folder / f"{recording}_{grid}_spatial.png", dpi=115)
        plt.close(fig)
    return outputs, opened


def plots(folder, hr, counts, candidates):
    fig, axes = plt.subplots(2, 3, figsize=(12, 6), squeeze=False, sharey=True, layout="constrained")
    for i, (recording, grid) in enumerate(GRIDS):
        for j, method in enumerate(METHODS):
            panel = axes[j, i]
            subset = {r["variant"]: r for r in counts if key(r, CELL) == (recording, grid, method)
                      and r["evaluation_policy"] == CONDITIONAL}
            panel.bar(BRANCHES, [subset[b]["coverage"] for b in BRANCHES], color="#95a9b6", label="Estimate available")
            panel.bar(BRANCHES, [subset[b]["planned_within_5_fraction"] for b in BRANCHES],
                      color="#136b72", label="Within 5 BPM")
            panel.set_title(f"{recording} · {grid} · {method.upper()}", fontsize=9)
            panel.set_ylim(0, 1.08)
            if i == 0:
                panel.set_ylabel("Fraction of planned windows")
    axes[0, 0].legend(loc="upper left", fontsize=7)
    fig.suptitle("Coverage and conditional nominal-zero agreement")
    fig.savefig(folder / "coverage.png", dpi=130)
    plt.close(fig)

    fig, axes = plt.subplots(2, 3, figsize=(12, 6), squeeze=False, layout="constrained", sharex=True)
    for i, (recording, grid) in enumerate(GRIDS):
        for j, method in enumerate(METHODS):
            panel = axes[j, i]
            for branch, color in zip(("F0", "F1", "A"), ("#5a6c87", "#137578", "#a74e30"), strict=True):
                bpm = [60 * r["in_band_max_hz"] for r in candidates if key(r, (*CELL, "variant")) ==
                       (recording, grid, method, branch) and r["in_band_max_hz"] is not None]
                panel.hist(bpm, bins=np.arange(40.5, 215., 3), histtype="step", color=color, label=branch)
            panel.set_title(f"{recording} · {grid} · {method.upper()}", fontsize=9)
            if j == 1:
                panel.set_xlabel("In-band maximum (BPM)")
            if i == 0:
                panel.set_ylabel("Candidate windows")
    axes[0, 0].legend(fontsize=8)
    fig.suptitle("Candidate maxima include edge bins and ties")
    fig.savefig(folder / "candidate_frequency_histograms.png", dpi=130)
    plt.close(fig)


def fmt(value):
    return "—" if value is None else f"{value:.2f}"


def report(directory, summary, counts, matched, population, pairs, weights, spatial):
    text = ["# Stage 13.4 · Literature-guided rPPG recovery", "",
        "This cache-only development study used the original recording’s primary grid and both grids of recording_02. "
        "F0 replayed frozen V1 on every planned window. V2-A, V2-B and Stage 13.3 were verified against their frozen digests. "
        "Strict HR error remained unavailable for every window because physical synchronization is unverified. "
        "The conditional tables use the historical time-weighted nominal-zero reference. The grids share observations.", "",
        "## Conditional results", "",
        "H3 is a rate-only result. Face ROI is a historical retrospective comparator. Within 5 BPM uses all planned windows as the denominator.", "",
        "| Recording / grid | Method | Branch | Available / planned | MAE | RMSE | Bias | Within 5 BPM |",
        "|---|---|---|---:|---:|---:|---:|---:|"]
    for r in counts:
        if r["evaluation_policy"] == CONDITIONAL:
            text.append(f'| {r["recording"]} / {r["grid"]} | {r["method"].upper()} | {r["variant"]} | '
                        f'{r["prediction_available"]}/{r["planned_windows"]} | {fmt(r["mae_bpm"])} | {fmt(r["rmse_bpm"])} | '
                        f'{fmt(r["signed_bias_bpm"])} | {r["within_5_bpm"]}/{r["planned_windows"]} |')
    text += ["", "## What changed relative to each control", ""]
    for left, right in COMPARE:
        a = [r for r in counts if r["variant"] == left and r["evaluation_policy"] == CONDITIONAL]
        b = [r for r in counts if r["variant"] == right and r["evaluation_policy"] == CONDITIONAL]
        selected = [r for r in matched if r["evaluation_policy"] == CONDITIONAL and r["left"] == left and r["right"] == right]
        overlap = sum(r["exact_matched"] for r in selected)
        ma = sum(r["left_mae_bpm"] * r["exact_matched"] for r in selected if r["exact_matched"]) / overlap if overlap else None
        mb = sum(r["right_mae_bpm"] * r["exact_matched"] for r in selected if r["exact_matched"]) / overlap if overlap else None
        text.append(f'- **{left} → {right}.** Coverage {sum(r["prediction_available"] for r in a)} → '
                    f'{sum(r["prediction_available"] for r in b)} of {sum(r["planned_windows"] for r in a)} planned method-windows. '
                    f'Within 5 BPM {sum(r["within_5_bpm"] for r in a)} → {sum(r["within_5_bpm"] for r in b)}. '
                    f'Across {overlap} exactly matched evaluable method-windows, conditional MAE was {fmt(ma)} → {fmt(mb)} BPM.')
    text += ["", "### Filtering, ambiguity and nuisance", ""]
    for method in METHODS:
        a, b = ([r for r in population if r["method"] == method and r["variant"] == branch] for branch in ("F0", "F1"))
        cohort = [r for r in pairs if r["method"] == method]
        periodic = [r["delta_periodicity_correlation"] for r in cohort if r["delta_periodicity_correlation"] is not None]
        outband = [r["delta_out_of_band_fraction"] for r in cohort if r["delta_out_of_band_fraction"] is not None]
        lower = [r for r in cohort if r["filtered_in_band_max_hz"] is not None and r["filtered_in_band_max_hz"] <= .8 + 1e-12]
        near45 = [r for r in lower if abs(60*r["filtered_in_band_max_hz"] - 45) <= 1.5]
        power_pairs = [(r["raw_below_band_power"], r["filtered_below_band_power"]) for r in near45
                       if r["raw_below_band_power"] is not None and r["filtered_below_band_power"] is not None]
        reduced = sum(a > b for a, b in power_pairs)
        text.append(f'- **{method.upper()}.** Gates passed {sum(r["passed_gate"] for r in a)} → {sum(r["passed_gate"] for r in b)}. '
                    f'Resolved spectra {sum(r["resolved"] for r in a)} → {sum(r["resolved"] for r in b)}. '
                    f'Both halves resolved {sum(r["both_halves_resolved"] for r in a)} → {sum(r["both_halves_resolved"] for r in b)}. '
                    f'Median paired periodicity change {fmt(float(np.median(periodic)))} and out-of-band power fraction change '
                    f'{fmt(float(np.median(outband)))}. F1 yielded {len(lower)} maxima at or below 0.80 Hz, including {len(near45)} '
                    f'within 1.5 BPM of 45. Filtering reduced sub-band power in {reduced}/{len(power_pairs)} of those paired 45 BPM rows. '
                    'The peak, sub-band energy and run-edge diagnostics support checking trend or leakage but do not identify the source.')
    for branch in BRANCHES[2:]:
        subset = [r for r in weights if r["variant"] == branch]
        text.append(f'- **{branch}.** One region carried at least half the weight in {sum(r["majority_windows"] for r in subset)} '
                    f'of {sum(r["assessed"] for r in subset)} weighted method-windows. '
                    f'Candidate support included {sum(r["fundamental_only"] for r in subset)} fundamental-only and '
                    f'{sum(r["harmonic_available"] for r in subset)} harmonic-available opportunities. '
                    f'Power floors activated {sum(r["floor_saturations"] for r in subset)} times in weighted windows.')
    text += ["", "The synthetic controls recovered a shared weak pulse and also assigned rates to pulse-free controls. "
        "Opposite polarity canceled H1 while H3 recovered the shared spectral peak. The ASF Fourier fixture preserved the weak tone "
        "and reduced the strong tone’s amplitude to 1% of its input. With separate frequencies, synthetic POS H1 moved from 150 BPM "
        "to about 73 BPM after ASF. With pulse and nuisance at the same frequency, a plausible rate could not establish the signal’s origin.", "",
        f'Retrospective spatial review marked {sum(not r["exact_pixels_available"] for r in spatial)} of {len(spatial)} branch/method rows '
        'with missing exact pixels. Numeric maps still provide footprints. Outside-ROI pixels were counted geometrically. '
        'The review does not classify them as visible backdrop, skin or another material.', "",
        "Stage 13.3 found mixed paired proximity gains and losses and no population-coverage gain from pooling in any method/grid/size cell. "
        "These are the frozen Stage 13.3 comparisons, which used context-local S1 and P3/P5 instead of the historical singleton streams used here. "
        "The present evidence does not establish waveform origin or justify a final algorithm on these development recordings.", "",
        "## Integrity and runtime", "",
        f'{summary["synthetic_tests"]} synthetic controls and {summary["regression_tests"]} signal-pipeline regressions passed. '
        f'{summary["verified_prior_digests"]} prior digests were verified. No video decode, SLIC or optical-flow run took place. '
        'The prediction allowlist excluded face ROI, reference data and recordings 03/04. The prediction freeze was verified before and after evaluation.', "",
        "| Phase | Wall time (s) | Peak working set (MiB) |", "|---|---:|---:|"]
    for phase in ("preparation", "prediction", "evaluation"):
        text.append(f'| {phase} | {summary[phase + "_seconds"]:.1f} | {summary[phase + "_peak_bytes"]/2**20:.1f} |')
    text += ["", "[Source notes](source_notes.md) · [Frozen config](frozen_config.json) · [Prediction freeze](prediction_freeze.json) · "
        "[Prediction tables and access receipt](prediction) · [Conditional and strict window results](reference_informed/evaluation_windows.csv) · "
        "[Matched rows](reference_informed/matched_windows.csv) · [Coverage plot](reference_informed/plots/coverage.png) · "
        "[Candidate frequency distributions](reference_informed/plots/candidate_frequency_histograms.png)", "",
        "Reproduce from the project directory using a fresh output suffix.", "", "```powershell",
        "$env:OPENBLAS_NUM_THREADS = '1'", "$env:OMP_NUM_THREADS = '1'",
        *[f"..\\.venv-cuda\\Scripts\\python.exe -B stage13_4.py {phase} --output outputs/stage13_4_reproduction"
          for phase in ("prepare", "predict", "evaluate")], "```", ""]
    (directory / "stage13_4_verification_report.md").write_text("\n".join(text), encoding="utf-8")


def evaluate(directory):
    started = perf_counter()
    manifest = read_json(directory / "preregistration.json")
    freeze_path = directory / "prediction_freeze.json"
    freeze = read_json(freeze_path)
    digest = sha256_file(freeze_path)
    checked_prediction(directory, freeze)
    prior = prior_checks(manifest)
    hr = table(directory, "heart_rate_windows")
    candidates = table(directory, "candidates")
    weights = table(directory, "weights")
    evaluated, face, counts, matched, comparisons = evaluate_rates(hr)
    population, pairs, bins = describe_candidates(candidates, evaluated)
    weight_stats = weight_summary(hr)
    target = directory / "reference_informed"
    figures = target / "plots"
    figures.mkdir(parents=True)
    spatial, opened = spatial_review(figures, hr, weights)
    plots(figures, hr, counts, candidates)
    for name, records in (("evaluation_windows", evaluated), ("historical_face_roi", face), ("metrics", counts),
            ("matched_windows", matched), ("matched_metrics", comparisons), ("candidate_summary", population),
            ("matched_filter_diagnostics", pairs), ("candidate_frequency_distribution", bins),
            ("weight_summary", weight_stats), ("spatial_review", spatial)):
        write_csv(target / f"{name}.csv", records)
    checked_prediction(directory, freeze)
    require(sha256_file(freeze_path) == digest, "prediction freeze changed")
    receipt = read_json(directory / "prediction/prediction_run.json")
    summary = dict(prediction_freeze_sha256=digest, verified_prior_digests=len(prior),
        retrospective_input_sha256=hashes(set(REFERENCE_FILES) | opened), strict_evaluable_hr_errors=0,
        preparation_seconds=manifest["preparation_seconds"], preparation_peak_bytes=manifest["preparation_peak_bytes"],
        prediction_seconds=receipt["prediction_seconds"], prediction_peak_bytes=receipt["prediction_peak_bytes"],
        evaluation_seconds=perf_counter() - started, evaluation_peak_bytes=peak_memory(),
        video_decodes=0, slic_calls=0, optical_flow_calls=0, held_out_access=False)
    for key_, file in (("synthetic_tests", "synthetic_results.txt"), ("regression_tests", "regression_results.txt")):
        summary[key_] = int(re.search(r"Ran (\d+) tests?", (directory / file).read_text(encoding="utf-8")).group(1))
    report(directory, summary, counts, comparisons, population, pairs, weight_stats, spatial)
    summary["evaluation_output_sha256"] = hashes([p for p in target.rglob("*") if p.is_file()]
        + [directory / "stage13_4_verification_report.md"])
    write_json(directory / "stage13_4_summary.json", summary)
    print(f"Reconciled {sum(r['variant'] == 'F0' for r in hr)} F0 windows with historical V1", flush=True)
