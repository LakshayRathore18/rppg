"""Replay frozen Stage 14.1B and 13.6 rates against contact waveform targets."""
from collections import Counter, defaultdict
from io import BytesIO
import json
from math import fsum, isfinite, sqrt
from pathlib import Path
import subprocess
import sys
from time import perf_counter

import numpy as np

from stage13_2 import peak_memory, rows, write_csv
from stage14_1a_intake import OUTPUTS, WORKSPACE, digest, read_json, write_json
from stage14_1c_evaluate import CONFIG, PILOT, SCENARIO, WINDOW, key, require, unique
from stage14_1d_audit import (
    BAND, GAP, clock_flags, collapse, compare, equal, fixtures, integrate, parse, plt,
    support, verify, waveform,
)

ROOT = Path(__file__).resolve().parent
B = OUTPUTS / "stage14_1b"
C = OUTPUTS / "stage14_1c"
D = OUTPUTS / "stage14_1d_reference_audit_04"
H = OUTPUTS / "stage13_6_verified"
RECORDINGS = (PILOT, "original_recording", "recording_02")
REFS = dict(zip(RECORDINGS, (
    WORKSPACE / "datasets/UBFC_new" / PILOT / "ground_truth.txt",
    WORKSPACE / "ground_truth.txt",
    WORKSPACE / "datasets/recording_02/ground_truth.txt",
)))
FACE = {
    "original_recording": OUTPUTS / "stage11_amended/comparison_windows.csv",
    "recording_02": OUTPUTS / "stage12/12b_20261203/recording_02/evaluation_01/robustness_windows.csv",
}
FACE12 = FACE["recording_02"].parent.parent / "prediction_01"
FACE11 = FACE["original_recording"].parent
WIN = ("recording", *WINDOW)
GROUP = ("recording", *CONFIG)
JOIN = (*WIN, "method", "branch", "duration", "weighting")
TARGETS = ("spectral", "positive_beat", "negative_beat", "spectral_agreement", "archived_reported_hr")
THRESHOLDS = (3, 5, 10)
LOW = 90
T_BRANCHES = ("T20", "T-long", "T-all", "T-new")
STRICT = "unavailable_physical_synchronization"
SPEC = WORKSPACE / "stages/stage_14_1e_waveform_reference_evaluation_prompt.md"


def relative(path):
    return path.relative_to(WORKSPACE).as_posix()


def freeze(out):
    policy = dict(
        version="stage14.1e.contact.v1", scenario=SCENARIO, strict_status=STRICT,
        row_order=["contact waveform", "candidate reported HR", "timestamp seconds"],
        alignment="Subtract each clock's first timestamp independently. Preserve archived decoder membership. Assume nominal zero.",
        timestamp_policy="Reject backward or nonfinite clocks. Average equal-time waveform and reported HR separately with fsum. Any nonfinite group is unsupported.",
        maximum_bracket_gap_seconds=GAP, resampling="Linear, half-open, global median positive contact interval, no extrapolation",
        spectral=dict(band_hz=BAND, detrend="linear", taper="Hann", fft="unpadded", sub_bin_fit=False,
                      peak_separation_native_bins=2, minimum_band_power_fraction=.1, competing_power_ratio_at_least=.75,
                      accepted_status="diagnostic_peak"),
        beats=dict(filter="third-order Butterworth band-pass SOS forward/backward on detrended samples",
                   band_hz=BAND, both_polarities=True, prominence_filtered_sd=.5,
                   spacing_samples="ceil(fs/3.5)", excluded_edge_seconds=1,
                   plausible_interval_seconds="at most 1/0.7; lower bound enforced by peak spacing",
                   minimum_plausible_intervals_each=3, maximum_polarity_difference_bpm=6,
                   maximum_interval_cv=.2, minimum_plausible_fraction=.8, cv_ddof=0),
        agreement_maximum_spectral_to_either_beat_bpm=6, primary_target="spectral",
        exported_targets=TARGETS, low_peak_descriptive_threshold_bpm_exclusive=LOW,
        representative_windows="First two windows in each grid by archived window index, including unsupported positions.",
        matching="Exact recording, grid, index, decoder bounds and frame endpoints. T-new contrasts also require same method, duration and weighting. Face ROI comparisons match method and evaluation window.",
        within_thresholds_bpm=THRESHOLDS,
    )
    write_json(out / "frozen_reference_policy.json", policy)
    expected = {}

    def register(path, sha=None):
        require(path.resolve() == path and path.is_relative_to(WORKSPACE), f"Unexpected input path {path}")
        sha = sha or digest(path)
        require(expected.setdefault(path, sha) == sha, f"Conflicting receipts for {path}")

    c_receipt = read_json(C / "input_hash_receipt.json")["sha256"]
    d_receipt = read_json(D / "input_hash_receipt.json")["sha256"]
    for name in ("prediction_freeze.json", "extraction_checkpoint.json", "comparators.json", "recording_manifest.json"):
        path = B / name
        register(path, c_receipt.get(str(path)) or d_receipt.get(str(path)))
    for name, sha in read_json(B / "prediction_freeze.json")["files"].items():
        register(B / name, sha)
    ext = read_json(B / "extraction_checkpoint.json")
    clock = ext["directory"] + "/frame_provenance.csv"
    register(B / clock, ext["files"][clock])
    for folder in (C, D):
        for name, sha in read_json(folder / "output_hash_receipt.json")["files"].items():
            register(folder / name, sha)
    register(REFS[PILOT], d_receipt[str(REFS[PILOT])])
    require(expected[REFS[PILOT]] == read_json(B / "recording_manifest.json")["paired_reference_fingerprint"],
            "Pilot reference receipt mismatch")
    old_receipt = read_json(H / "reference_informed/access_receipt.json")["reference_inputs"]
    historical_seal = H / "prediction_freeze.json"
    archive = read_json(OUTPUTS / "stage13_7/historical_hash_verification.json")["sealed_digests"]
    for folder, seal_name in ((FACE11, "baseline_prediction_freeze.json"), (FACE12, "prediction_freeze.json")):
        seal = folder / seal_name
        register(seal, archive.get(relative(seal)))
        for name, sha in read_json(seal)["output_sha256" if folder == FACE11 else "files"].items():
            register(folder / name, sha)
    register(historical_seal, archive.get(relative(historical_seal)))
    for name, sha in read_json(historical_seal)["files"].items():
        register(WORKSPACE / name, sha)
    for recording in RECORDINGS[1:]:
        register(REFS[recording], old_receipt[relative(REFS[recording])])
        register(FACE[recording], old_receipt[relative(FACE[recording])])
    for path in (H / "frozen_config.json", H / "reference_informed/conditional_rates.csv",
                 H / "reference_informed/rate_metrics.csv", H / "reference_informed/matched_rates.csv",
                 H / "reference_informed/access_receipt.json", C / "input_hash_receipt.json",
                 C / "output_hash_receipt.json", D / "input_hash_receipt.json", D / "output_hash_receipt.json",
                 OUTPUTS / "stage13_7/historical_hash_verification.json",
                 B / "stage14_1b_verification_report.md", H / "stage13_6_verification_report.md",
                 ROOT / "stage13_6.py", ROOT / "src/stage13_6_evaluation.py",
                 ROOT / "src/evaluation.py", ROOT / "stage13_2.py", ROOT / "stage14_1a_intake.py",
                 ROOT / "stage14_1c_evaluate.py", ROOT / "stage14_1d_audit.py", Path(__file__).resolve(), SPEC):
        if path not in expected:
            register(path, archive.get(relative(path)))
    write_json(out / "input_manifest.json", dict(allowlist=[relative(p) for p in sorted(expected)],
                                               sha256={relative(p): v for p, v in expected.items()}))
    registration = {name: digest(out / name) for name in ("frozen_reference_policy.json", "input_manifest.json")}
    write_json(out / "preregistration.json", dict(frozen_before_reference_parse=True, sha256=registration,
               notes="No offset search, clock stretching, prediction generation, reference-assisted selection or parameter fitting. "
                     "Pilot is verified before historical reference parsing. Scope is the three named development recordings."))
    return expected, registration, ext


def install_guard(out, expected):
    opens = Counter()
    phase = {"reference_paths": set()}
    # The three reference hashes are deliberately deferred until exact joins pass.
    def guard(event, args):
        if event != "open" or isinstance(args[0], int):
            return
        path = Path(args[0]).resolve()
        if not path.is_relative_to(WORKSPACE):
            return
        mode = args[2] or 0
        if path.is_relative_to(out):
            return
        require(path in expected and not (mode & 3), f"Scope violation {path}")
        require(path not in REFS.values() or path in phase["reference_paths"], f"Premature reference access {path}")
        opens[relative(path)] += 1

    sys.addaudithook(guard)
    return opens, phase


def validate_membership(plans, clock):
    require(len(clock) > 0 and np.isfinite(clock).all() and np.all(np.diff(clock) > 0), "Invalid decoder clock")
    origin = float(clock[0])
    for w in plans:
        a, b = (w[f"{side}_seconds"] - origin for side in ("start", "end"))
        first, stop = map(int, np.searchsorted(clock-origin, (a, b)))
        require((first, stop-1) == (w["first_frame"], w["last_frame"]), f"Decoder membership mismatch {key(w, WIN)}")
        w.update(decoder_origin_seconds=origin, rebased_start_seconds=a, rebased_end_seconds=b,
                 first_frame_decoder_seconds=float(clock[first]), last_frame_decoder_seconds=float(clock[stop-1]))


def validate_rates(plans, rates):
    windows = unique(plans, WIN)
    unique(rates, JOIN)
    require({key(r, WIN) for r in rates} == windows.keys(), "Missing or mismatched prediction window")
    for r in rates:
        require(r["method"] in ("pos", "chrom") and (
            r["predicted_bpm"] is None or isfinite(r["predicted_bpm"])), f"Invalid rate {key(r, JOIN)}")
        require(r["fps"] == windows[key(r, WIN)]["fps"], f"Changed FPS {key(r, JOIN)}")


def pilot_plan(ext):
    fps = read_json(B / "recording_manifest.json")["recording"]["fps"]
    clock = np.array([r["decoder_timestamp_seconds"] for r in rows(B / ext["directory"] / "frame_provenance.csv")])
    plans = [dict(zip(WIN, (PILOT, grid, w["index"], w["start"], w["end"], w["first_frame"], w["stop_frame"]-1)), fps=fps)
             for grid in ("primary", "secondary") for w in ext["plans"][grid]["windows"]]
    validate_membership(plans, clock)
    rates = [r | dict(prediction_source="Stage 14.1B seal") for r in rows(B / "prediction/unvalidated_rates.csv")]
    validate_rates(plans, rates)
    branches = read_json(B / "comparators.json")["branches"] + [dict(name="Face ROI", weighting="historical")]
    required = {(*key(w, WIN), m, b["name"], b.get("duration", 20), b["weighting"])
                for w in plans for m in ("pos", "chrom") for b in branches}
    require(set(unique(rates, JOIN)) == required and len(rates) == 180, "Pilot branch plan mismatch")
    require(sum(r["predicted_bpm"] is not None for r in rates) == 156 and all(
        (r["predicted_bpm"] is not None) == (r["estimate_status"] == "valid_estimate") for r in rates),
        "Pilot resolved count or status differs from seal")
    archived = list(rows(C / "evaluation_windows.csv"))
    compare(rates, archived, JOIN, ("predicted_bpm", "estimate_status", "reason"))
    reported = archived_targets(archived)
    return plans, rates, reported


def archived_targets(archived):
    reported = {}
    for r in archived:
        k = key(r, WIN)
        require(reported.setdefault(k, r["reference_bpm"]) == r["reference_bpm"], f"Conflicting archived targets {k}")
    return reported


def historical_plan(recording):
    plans = [r for r in read_json(H / "frozen_config.json")["windows"] if r["recording"] == recording]
    folder = H / "prediction" / recording
    with np.load(folder / "clock.npz", allow_pickle=False) as raw:
        validate_membership(plans, raw["times"][:, 0])
    rates = [r | dict(prediction_source="Stage 13.6 seal") for r in (
        *[r for r in rows(H / "prediction/historical_rates.csv") if r["recording"] == recording],
        *rows(folder / "rates.csv.gz"))]
    archived = [r for r in rows(H / "reference_informed/conditional_rates.csv") if r["recording"] == recording]
    compare(rates, archived, JOIN, ("predicted_bpm", "reason"))
    reported = archived_targets(archived)
    require(reported.keys() == unique(plans, WIN).keys(), "Missing archived target join")
    for r in archived:
        ref = r["reference_bpm"]
        predicted = r["predicted_bpm"]
        require(equal(r["signed_error"], None if None in (ref, predicted) else predicted-ref),
                "Stage 13.6 archived signed error mismatch")
    rates = [r | dict(branch="V1" if r["branch"] == "T0" else r["branch"],
                      archived_branch=r["branch"]) for r in rates]
    plan_index = unique(plans, WIN)
    if recording == "recording_02":
        archived_face = unique((r for r in read_json(FACE12 / "predictions.json")
                                if r["pipeline"].startswith("face_roi_")), (*WINDOW[:4], "pipeline"))
        sealed_grids = read_json(FACE12 / "prediction_diagnostics.json")["grids"]
        sealed_slots = {(grid, w["index"], w["start"], w["end"]): (w["first_frame"], w["stop_frame"]-1)
                        for grid, g in sealed_grids.items() for w in g["windows"]}
    else:
        archived_face = unique((dict(grid="primary", pipeline=f"face_roi_{r['method']}") | r
                                for r in rows(FACE11 / "baseline_heart_rate_windows.csv")),
                               (*WINDOW[:4], "pipeline"))
        sealed_slots = {key(r, WINDOW[:4]): key(r, WINDOW[4:]) for r in archived_face.values()}
    face = []
    for r in rows(FACE[recording]):
        if not r["pipeline"].startswith("face_roi_"):
            continue
        if recording == "recording_02" and r["evaluation_policy"] != "conditional_nominal_zero_unverified":
            continue
        row = {"recording": recording, "grid": "primary"} | r
        sealed = archived_face[key(row, (*WINDOW[:4], "pipeline"))]
        endpoints = sealed_slots[key(row, WINDOW[:4])]
        require(key(row, WINDOW[4:]) in ((None, None), endpoints), "Face ROI endpoint mismatch")
        row.update(dict(zip(WINDOW[4:], endpoints)))
        w = plan_index[key(row, WIN)]
        require(r["expected_samples"] == endpoints[1]-endpoints[0]+1 and
                r["predicted_bpm"] == sealed["candidate_bpm"] and
                r["estimate_status"] == sealed["estimate_status"] and
                (r["estimate_reason"] or "") == (sealed["estimate_reason"] or ""), "Face ROI sealed rate mismatch")
        old_target = r["reference_bpm"] if recording == "recording_02" else r["reference_primary_bpm"]
        require(equal(reported[key(row, WIN)], old_target), "Face ROI historical target mismatch")
        method = r["pipeline"].removeprefix("face_roi_")
        require(r.get("method") in (None, method), "Face ROI method mismatch")
        face.append({f: row[f] for f in WIN} | dict(fps=w["fps"], method=method, branch="Face ROI",
                    duration=20, weighting="historical", predicted_bpm=r["predicted_bpm"],
                    estimate_status=r["estimate_status"], reason=r["estimate_reason"],
                    prediction_source=relative(FACE[recording])))
    require({(*key(r, WIN), r["method"]) for r in face} ==
            {(*key(w, WIN), m) for w in plans for m in ("pos", "chrom")}, "Incomplete Face ROI archive")
    rates.extend(face)
    validate_rates(plans, rates)
    return plans, rates, reported


def target_values(d):
    spectral = d.get("peak_bpm") if d["spectral_status"] == "diagnostic_peak" else None
    beat_ok = d["beat_status"] == "diagnostic_polarities_consistent"
    positive = d.get("positive_median_bpm") if beat_ok else None
    negative = d.get("negative_median_bpm") if beat_ok else None
    if None in (spectral, positive, negative):
        agreement = "not_jointly_resolved"
    else:
        agreement = "disagree" if max(abs(spectral-positive), abs(spectral-negative)) > 6 else "agree"
    return dict(spectral=spectral, positive_beat=positive, negative_beat=negative,
                spectral_agreement=spectral if agreement == "agree" else None, agreement=agreement)


def brackets(t, a, b, prefix):
    fields = {f"{prefix}_{edge}_{direction}_seconds": (float(t[i]) if 0 <= i < len(t) else None)
              for edge, boundary in (("start", a), ("end", b))
              for direction, i in (("at_or_before", np.searchsorted(t, boundary, "right")-1),
                                   ("at_or_after", np.searchsorted(t, boundary, "left")))}
    return fields


def reference_windows(plans, raw, reported):
    ppg, hr, clock = parse(raw)
    require(not clock_flags(clock), f"Contact clock failed validation: {clock_flags(clock)}")
    t = clock-clock[0]
    pt, px = collapse(t, ppg)
    ht, hx = collapse(t, hr)
    fs = float(1 / np.median(np.diff(pt)))
    counts = np.unique(t, return_counts=True)[1]
    diagnostics, targets, visuals = [], [], {}
    metadata = dict(contact_origin_seconds=float(clock[0]), contact_last_raw_seconds=float(clock[-1]),
                    decoder_origin_seconds=plans[0]["decoder_origin_seconds"], reference_samples=len(t),
                    duplicate_timestamp_groups=int(sum(counts > 1)), duplicate_excess_samples=len(t)-len(pt),
                    nonfinite_waveform_samples=int(sum(~np.isfinite(ppg))),
                    nonfinite_reported_hr_samples=int(sum(~np.isfinite(hr))),
                    global_median_contact_interval_seconds=1/fs)
    for w in plans:
        a, b = w["rebased_start_seconds"], w["rebased_end_seconds"]
        ident = key(w, WIN)
        raw_mask = (t >= a) & (t < b)
        unique_count = int(sum((pt >= a) & (pt < b)))
        local_ppg = ppg[raw_mask]
        finite_ppg = local_ppg[np.isfinite(local_ppg)]
        ppg_min = float(finite_ppg.min()) if finite_ppg.size else None
        ppg_max = float(finite_ppg.max()) if finite_ppg.size else None
        archived = reported[ident]
        rebased_mean, hr_reason, hr_gap = integrate(ht, hx, a, b)
        _, _, gap = support(pt, px, a, b)
        d, visuals[ident] = waveform(pt, px, a, b, fs)
        if d["spectral_status"] == "nonfinite_hr_in_window_support":
            d.update(spectral_status="nonfinite_waveform_in_support", beat_status="nonfinite_waveform_in_support")
        values = target_values(d)
        accepted = values["spectral"]
        first = np.searchsorted(pt, a, "right")-1
        stop = np.searchsorted(pt, b, "left")+1
        duplicate_support = int(sum(counts[max(0, first):stop]-1))
        diagnostics.append(w | metadata | brackets(pt, a, b, "contact_rebased") | d | values | dict(
            raw_half_open_samples=int(sum(raw_mask)), unique_half_open_samples=unique_count,
            ppg_min=ppg_min, ppg_max=ppg_max,
            ppg_fraction_at_extrema=float(np.mean((local_ppg == ppg_min) | (local_ppg == ppg_max)))
            if finite_ppg.size else None,
            ppg_identical_neighbor_fraction=float(np.mean(np.diff(local_ppg) == 0)) if local_ppg.size >= 2 else None,
            duplicate_excess_in_support=duplicate_support,
            supported_without_duplicates=d["spectral_status"] == "diagnostic_peak" and duplicate_support == 0,
            max_waveform_support_gap_seconds=gap, max_reported_hr_support_gap_seconds=hr_gap,
            archived_reported_hr_bpm=archived, rebased_reported_hr_bpm=rebased_mean,
            rebased_reported_hr_reason=hr_reason, reported_hr_clock_delta_bpm=(
                rebased_mean-archived if None not in (rebased_mean, archived) else None),
            reported_hr_below_42_samples=int(sum(hr[raw_mask] < 42)),
            peak_minus_reported_bpm=d["peak_bpm"]-archived if None not in (d.get("peak_bpm"), archived) else None,
            spectral_minus_archived_reported_bpm=accepted-archived if None not in (accepted, archived) else None,
            beat_polarity_difference_bpm=abs(d["positive_median_bpm"]-d["negative_median_bpm"])
            if None not in (d.get("positive_median_bpm"), d.get("negative_median_bpm")) else None,
        ))
        for target in TARGETS:
            value = archived if target == "archived_reported_hr" else values[target]
            reasons = dict(spectral=d["spectral_status"], positive_beat=d["beat_status"],
                           negative_beat=d["beat_status"], spectral_agreement=values["agreement"],
                           archived_reported_hr="archived_reference_unavailable")
            targets.append({f: w[f] for f in WIN} | dict(target=target, reference_bpm=value,
                           reference_status="available" if value is not None else "unavailable",
                           reference_reason=None if value is not None else reasons[target]))
    return diagnostics, targets, visuals, metadata


def evaluates(rates, targets):
    lookup = unique(targets, (*WIN, "target"))
    require(set(lookup) == {(*key(r, WIN), t) for r in rates for t in TARGETS}, "Target join mismatch")
    for r in rates:
        for t in TARGETS:
            ref = lookup[(*key(r, WIN), t)]
            bpm, target = r["predicted_bpm"], ref["reference_bpm"]
            err = bpm-target if None not in (bpm, target) else None
            yield r | ref | dict(signed_error_bpm=err, absolute_error_bpm=abs(err) if err is not None else None,
                                 squared_error_bpm2=err**2 if err is not None else None)


def groups(table, fields):
    result = defaultdict(list)
    for r in table:
        result[key(r, fields)].append(r)
    return sorted(result.items())


def accuracy(errors, planned):
    n = len(errors)
    result = dict(planned=planned, jointly_evaluable=n,
                  mae_bpm=fsum(map(abs, errors))/n if n else None,
                  rmse_bpm=sqrt(fsum(e**2 for e in errors)/n) if n else None,
                  bias_bpm=fsum(errors)/n if n else None)
    for limit in THRESHOLDS:
        count = sum(abs(e) <= limit for e in errors)
        result.update({f"within_{limit}_count": count, f"within_{limit}_over_planned": count/planned,
                       f"within_{limit}_over_evaluable": count/n if n else None})
    return result


def metric_rows(errors):
    fields = (*GROUP, "target")
    for ident, local in groups(errors, fields):
        predicted = sum(r["predicted_bpm"] is not None for r in local)
        ref = sum(r["reference_bpm"] is not None for r in local)
        signed = [r["signed_error_bpm"] for r in local if r["signed_error_bpm"] is not None]
        n = len(local)
        yield dict(zip(fields, ident)) | accuracy(signed, n) | dict(
            predictions_resolved=predicted, reference_supported=ref, abstentions=n-predicted,
            reference_exclusions=n-ref, prediction_coverage=predicted/n, reference_coverage=ref/n,
            joint_coverage=len(signed)/n)


def matched(errors):
    fields = (*WIN, "target", "method", "branch", "weighting", "duration")
    lookup = unique(errors, fields)
    branch_groups = groups(errors, (*GROUP, "target"))
    for ident, local in branch_groups:
        branch, weight, duration = ident[3:6]
        controls = [("Face ROI", "historical", 20)] if branch != "Face ROI" else []
        if branch == "T-new":
            controls.extend((control, weight, duration) for control in ("T-long", "T-all"))
        for control, control_weight, control_duration in controls:
            pairs = [(r, lookup.get((*key(r, WIN), r["target"], r["method"], control, control_weight, control_duration)))
                     for r in local]
            require(all(other is not None for _, other in pairs), f"Missing matched control {ident} {control}")
            for r, other in pairs:
                ea, eb = r["signed_error_bpm"], other["signed_error_bpm"]
                require(r["reference_bpm"] == other["reference_bpm"], "Matched target differs")
                yield dict(zip((*GROUP, "target"), ident)) | {f: r[f] for f in WIN} | dict(
                    control=control, control_weighting=control_weight, control_duration=control_duration,
                    reference_bpm=r["reference_bpm"], reference_reason=r["reference_reason"],
                    predicted_bpm=r["predicted_bpm"], control_predicted_bpm=other["predicted_bpm"],
                    prediction_reason=r.get("reason"), control_prediction_reason=other.get("reason"),
                    signed_error_bpm=ea, control_signed_error_bpm=eb,
                    absolute_error_delta_bpm=abs(ea)-abs(eb) if None not in (ea, eb) else None)


def matched_metrics(pairs):
    fields = (*GROUP, "target", "control", "control_weighting", "control_duration")
    for ident, local in groups(pairs, fields):
        joint = [r for r in local if r["absolute_error_delta_bpm"] is not None]
        delta = [r["absolute_error_delta_bpm"] for r in joint]
        n = len(joint)
        wins = sum(d < -1e-12 for d in delta)
        losses = sum(d > 1e-12 for d in delta)
        left = accuracy([r["signed_error_bpm"] for r in joint], len(local))
        right = accuracy([r["control_signed_error_bpm"] for r in joint], len(local))
        yield dict(zip(fields, ident)) | dict(
            planned=len(local), jointly_evaluable=n, joint_coverage=n/len(local),
            predictions_resolved=sum(r["predicted_bpm"] is not None for r in local),
            controls_resolved=sum(r["control_predicted_bpm"] is not None for r in local),
            reference_supported=sum(r["reference_bpm"] is not None for r in local),
            mean_absolute_error_delta_bpm=fsum(delta)/n if n else None, wins=wins, losses=losses, ties=n-wins-losses,
        ) | {f"branch_{k}": v for k, v in left.items()} | {f"control_{k}": v for k, v in right.items()}


def validate_pilot(diagnostics):
    archived = list(rows(D / "reference_ppg_diagnostics.csv"))
    for r in archived:
        for field in ("positive_intervals_seconds", "negative_intervals_seconds"):
            r[field] = json.loads(r[field])
    columns = [c for c in archived[0] if c in diagnostics[0] and c not in WINDOW]
    actual = [d | dict(reported_hr_bpm=d["rebased_reported_hr_bpm"]) for d in diagnostics]
    compare(actual, archived, WINDOW, (*columns, "reported_hr_bpm"))
    window_audit = list(rows(D / "reference_window_audit.csv"))
    mapped = [d | dict(scenario_start_seconds=d["rebased_start_seconds"], scenario_end_seconds=d["rebased_end_seconds"],
                       max_support_gap_seconds=d["max_reported_hr_support_gap_seconds"]) for d in actual]
    compare(mapped, window_audit, WINDOW, ("scenario_start_seconds", "scenario_end_seconds",
                                          "raw_half_open_samples", "unique_half_open_samples",
                                          "max_support_gap_seconds"))
    for d in actual:
        require(equal(d["rebased_reported_hr_bpm"], d["archived_reported_hr_bpm"]), "Pilot HR mean replay mismatch")
    return len(actual), len(columns)+1


def synthetic():
    fixtures()
    t = np.arange(621) / 30
    t += .002 * np.sin(t)
    x = np.sin(2*np.pi*(130/60)*t)
    hr = np.full(len(t), 5.)
    w = dict(zip(WIN, ("synthetic", "primary", 0, 0., 20., 0, 599)))
    w.update(fps=30, decoder_origin_seconds=0, rebased_start_seconds=0., rebased_end_seconds=20.)
    rates = [w | dict(method="pos", branch=b, duration=20, weighting="historical", predicted_bpm=p)
             for b, p in (("Face ROI", 130.), ("V1", 5.), ("H3", None))]
    pos = 44
    td, xd, hd = (np.insert(array, pos, array[pos]+offset)
                  for array, offset in ((t, 0), (x, .02), (hr, 2)))
    _, combined = collapse(td, xd)
    assert equal(combined[pos], x[pos]+.01)
    raw = "\n".join(" ".join(map(str, a)) for a in (xd, hd, td))
    d, targets, _, meta = reference_windows([w], raw, {key(w, WIN): 5.})
    assert abs(d[0]["spectral"]-130) < 2 and d[0]["agreement"] == "agree"
    assert meta["duplicate_excess_samples"] == 1 and 5 < d[0]["rebased_reported_hr_bpm"] < 5.01
    for series, expected in ((np.ones(len(t)), "flat_or_no_power"),
                             (np.sin(2*np.pi*t) + np.sin(4*np.pi*t), "competing_peaks")):
        assert waveform(t, series, 0, 20, 30)[0]["spectral_status"] == expected
    assert waveform(t, x, -.001, 20, 30)[0]["spectral_status"] == "outside_reference_support"
    assert waveform(t, x, 0, t[-1]+.001, 30)[0]["spectral_status"] == "outside_reference_support"
    keep = (t < 9) | (t > 9.5)
    assert waveform(t[keep], x[keep], 0, 20, 30)[0]["spectral_status"] == "reference_gap_exceeds_limit"
    assert waveform(t, -x, 0, 20, 30)[0]["positive_median_bpm"] == waveform(t, x, 0, 20, 30)[0]["negative_median_bpm"]
    assert clock_flags(t[::-1])
    validate_rates([w], rates)
    for invalid in (rates + rates[:1], [rates[0] | dict(last_frame=598), *rates[1:]], []):
        try:
            validate_rates([w], invalid)
        except ValueError:
            continue
        raise AssertionError("Invalid prediction join accepted")
    errors = list(evaluates(rates, targets))
    assert len({r["reference_bpm"] for r in errors if r["target"] == "spectral"}) == 1
    assert list(evaluates([r | dict(predicted_bpm=67.) for r in rates], targets))[0]["reference_bpm"] == errors[0]["reference_bpm"]
    missing = [r | dict(reference_bpm=None) for r in targets]
    assert all(r["signed_error_bpm"] is None for r in evaluates(rates, missing))
    try:
        list(evaluates(rates, targets[:-1]))
    except ValueError:
        pass
    else:
        raise AssertionError("Missing target row accepted")
    a = accuracy([-3, 4], 3)
    assert a["mae_bpm"] == 3.5 and a["rmse_bpm"] == sqrt(12.5) and a["bias_bpm"] == .5
    assert a["within_3_over_planned"] == 1/3 and a["within_3_over_evaluable"] == .5
    for r in matched_metrics(list(matched(errors))):
        if r["branch"] == "H3":
            assert r["jointly_evaluable"] == 0 and r["planned"] == 1
        else:
            assert r["jointly_evaluable"] == 1 and r["planned"] == 1
    return ("PASS Stage 14.1D schema, interpolation, gap, scale and join fixtures\n"
            "PASS irregular ~130 BPM with corrupted HR, duplicate averaging, inverted polarity, constant and harmonic ambiguity\n"
            "PASS left/right support, gap and backward clock rejection\n"
            "PASS exact window joins, duplicate keys, absent targets and abstentions\n"
            "PASS branch-invariant target under altered predictions, matched denominators and known metrics\n")


def plots(out, diagnostics, errors, pairs, visuals):
    folder = out / "plots"
    folder.mkdir()
    for (recording, grid), ds in groups(diagnostics, ("recording", "grid")):
        local = [r for r in errors if (r["recording"], r["grid"], r["target"]) == (recording, grid, "spectral")]
        prefix = folder / f"{recording}_{grid}"
        fig, axes = plt.subplots(2, 2, figsize=(14, 8), layout="constrained", sharex=True)
        for method, ax in zip(("pos", "chrom"), axes[0]):
            for field, label in (("archived_reported_hr_bpm", "Archived reported HR"), ("spectral", "Contact FFT"),
                                 ("positive_beat", "Contact positive beats"), ("negative_beat", "Contact negative beats")):
                ax.plot([d["start_seconds"] for d in ds], [d[field] for d in ds], "o-", label=label)
            for (branch, weight, duration), rs in groups([r for r in local if r["method"] == method],
                                                        ("branch", "weighting", "duration")):
                rs = sorted(rs, key=lambda r: r["window_index"])
                ax.plot([r["start_seconds"] for r in rs], [r["predicted_bpm"] for r in rs], ".:",
                        alpha=.8, label=f"{branch} {weight} {duration}s")
            ax.set(title=method.upper(), ylabel="BPM")
        axes[0, 1].legend(fontsize=6, ncol=2)
        for index, field in enumerate(("spectral_status", "beat_status", "agreement")):
            for d in ds:
                color = "tab:green" if d[field] in ("diagnostic_peak", "diagnostic_polarities_consistent", "agree") else "tab:red"
                axes[1, 0].scatter(d["start_seconds"], index, color=color)
        axes[1, 0].set(yticks=[0, 1, 2], yticklabels=["FFT resolved", "Beats accepted", "Estimators agree"],
                       xlabel="Archived window start (s)")
        for field, label in (("spectral_minus_archived_reported_bpm", "FFT minus reported HR"),
                             ("beat_polarity_difference_bpm", "Beat polarity difference")):
            axes[1, 1].plot([d["start_seconds"] for d in ds], [d[field] for d in ds], "o-", label=label)
        axes[1, 1].set(ylabel="BPM", xlabel="Archived window start (s)")
        axes[1, 1].legend(fontsize=8)
        fig.suptitle(f"Exploratory contact reference and frozen rates | {recording} | {grid}")
        fig.savefig(str(prefix)+"_rates_and_support.png", dpi=130)
        plt.close(fig)

        chosen = sorted(ds, key=lambda d: d["window_index"])[:2]
        fig, aa = plt.subplots(len(chosen), 2, figsize=(12, 6), layout="constrained", squeeze=False)
        for d, (time_ax, freq_ax) in zip(chosen, aa):
            data = visuals[key(d, WIN)]
            label = f"[{d['start_seconds']:g}, {d['end_seconds']:g}) s"
            if data is None:
                time_ax.text(.05, .5, d["spectral_status"], transform=time_ax.transAxes)
            else:
                u, x, _, freq, power, _ = data
                time_ax.plot(u, x, lw=.8)
                freq_ax.plot(freq*60, power)
                freq_ax.axvspan(BAND[0]*60, BAND[1]*60, alpha=.12)
                freq_ax.set_xlim(0, 300)
                for field in ("peak_bpm", "second_peak_bpm"):
                    if d.get(field) is not None:
                        freq_ax.axvline(d[field], ls=":", color="tab:orange")
            time_ax.set(title=label, xlabel="Rebased contact time (s)", ylabel="Contact amplitude")
            freq_ax.set(title=d["spectral_status"], xlabel="Frequency (BPM)", ylabel="FFT power")
        fig.suptitle(f"Exploratory contact waveform and spectrum | {recording} | {grid}")
        fig.savefig(str(prefix)+"_waveforms_and_spectra.png", dpi=130)
        plt.close(fig)

        ms = [r for r in pairs if (r["recording"], r["grid"], r["target"]) == (recording, grid, "spectral")]
        labels = [f"{r['method']} {r['branch']} {r['weighting']} {r['duration']}s / {r['control']}" for r in ms]
        fig, (delta, coverage) = plt.subplots(1, 2, figsize=(12, max(5, .23*len(ms)+1.5)),
                                               layout="constrained", sharey=True)
        for i, m in enumerate(ms):
            v = m["mean_absolute_error_delta_bpm"]
            if v is not None:
                delta.barh(i, v, color="tab:blue" if v < 0 else "tab:orange")
            coverage.barh(i, m["planned"], color=".86")
            coverage.barh(i, m["jointly_evaluable"], color="tab:blue")
            coverage.text(m["jointly_evaluable"]+.05, i, f"{m['jointly_evaluable']}/{m['planned']}", va="center", fontsize=7)
        delta.set(yticks=range(len(ms)), yticklabels=labels, xlabel="Matched MAE difference (BPM)")
        delta.axvline(0, color=".3", lw=.8)
        coverage.set(xlabel="Joint / planned windows", xlim=(0, max(m["planned"] for m in ms)+.8))
        fig.suptitle(f"Exploratory matched spectral error and coverage | {recording} | {grid}")
        fig.savefig(str(prefix)+"_matched_error_and_coverage.png", dpi=130)
        plt.close(fig)


def fmt(value):
    return "unavailable" if value is None else f"{value:.2f}"


def source_notes(out):
    (out / "source_notes.md").write_text("""# Source notes

The official UBFC page describes Dataset 2 research-use distribution and a CMS50E contact signal with PPG waveform and reported pulse rate. The official Drive folder was reachable but did not expose the reader to this session. The OneDrive endpoint was inaccessible. The provider reader and HR-code semantics remain unavailable. [Official UBFC-rPPG page](https://sites.google.com/view/ybenezeth/ubfcrppg)

The rPPG-Toolbox files at revision b7500b8 (2025-09-15, consulted 2026-12-05) read the first reference row as BVP and derive both label and prediction HR using FFT or peaks. The FFT uses a next-power-of-two periodogram with configured sampling frequency. Peak HR uses mean spacing of positive peaks. Stage 14.1E uses archived native contact timestamps, half-open interpolation, an unpadded Hann FFT and polarity-specific median intervals with fixed quality gates. The toolbox was neither installed nor executed. [UBFC loader](https://github.com/ubicomplab/rPPG-Toolbox/blob/b7500b8/dataset/data_loader/UBFCrPPGLoader.py) · [Evaluation code](https://github.com/ubicomplab/rPPG-Toolbox/blob/b7500b8/evaluation/post_process.py)

The pilot is supplementary academic development data with a user-confirmed official download. Provider subject/session identity, pairing, physical timing, and any invalid or seven-bit HR codes remain unverified. Earlier references were authorized development inputs and were verified against Stage 13.6 reference receipts. The Stage 13.6 T0 rates are its exact V1 replay. H3 is the historical diagnostic branch. Stage 13.6 tracklet durations and weights are preserved, including its archived 4-second variants. Conventional Face ROI uses Stage 11 amended native rates and Stage 12b nominal-zero reported-HR rows. Stage 13.6 crop spectra use shared filtered support and are a separate control, so they are excluded from this conventional Face ROI replay. Pilot branches use Stage 14.1B eligibility, local tracklets and detector support. Extraction and filtering differences limit cross-recording interpretation.
""", encoding="utf-8")


def report(out, summary, diagnostics, metrics, contrasts, low):
    lines = ["# Stage 14.1E waveform-derived reference verification", "",
             "The replay uses the frozen exploratory first-timestamp-rebased nominal-zero policy on each development recording. "
             "Strict physical synchronization remains unavailable. All accuracy results concern frozen rates. "
             "Overlapping windows and grids share observations. The three recordings provide no independent-subject validation.", "",
             "## Contact targets and clock checks", "",
             "| Recording | Grid | FFT resolved | Both beats accepted | FFT and beats agree | Max rebased vs archived HR delta (BPM) |",
             "|---|---|---:|---:|---:|---:|"]
    for (recording, grid), ds in groups(diagnostics, ("recording", "grid")):
        n = len(ds)
        count = lambda field: sum(d[field] is not None for d in ds)
        delta = max((abs(d["reported_hr_clock_delta_bpm"]) for d in ds if d["reported_hr_clock_delta_bpm"] is not None), default=None)
        lines.append(f"| {recording} | {grid} | {count('spectral')}/{n} | {count('positive_beat')}/{n} | {count('spectral_agreement')}/{n} | {fmt(delta)} |")
    for recording, m in summary["reference_metadata"].items():
        lines += ["", f"{recording} decoder/contact first timestamps were {m['decoder_origin_seconds']:.9g} / "
                  f"{m['contact_origin_seconds']:.9g} s. The contact row had {m['duplicate_timestamp_groups']} duplicate groups "
                  f"and {m['duplicate_excess_samples']} excess samples. Global median contact interval was "
                  f"{m['global_median_contact_interval_seconds']:.9g} s."]
    focus = next(d for d in diagnostics if d["recording"] == PILOT and d["grid"] == "primary" and d["window_index"] == 2)
    lines += ["", f"Pilot primary [20,40) reproduced {focus['archived_reported_hr_bpm']:.2f} BPM reported HR, "
              f"{focus['spectral']:.2f} BPM contact FFT, and {focus['positive_beat']:.2f} / {focus['negative_beat']:.2f} BPM "
              "positive/negative beat rates. Both methods share one sensor and can share harmonics or artifacts.", "",
              "## Does pilot Face ROI agree with the contact waveform?", "",
              "The table gives within-5 counts over jointly evaluable windows and includes the planned count. "
              "The original reported-HR comparison remains a separate target.", "",
              "| Grid | Method | Target | Joint / planned | Within 5 / joint | MAE (BPM) |", "|---|---|---|---:|---:|---:|"]
    for m in metrics:
        if m["recording"] == PILOT and m["branch"] == "Face ROI":
            lines.append(f"| {m['grid']} | {m['method']} | {m['target']} | {m['jointly_evaluable']}/{m['planned']} | "
                         f"{m['within_5_count']}/{m['jointly_evaluable']} | {fmt(m['mae_bpm'])} |")
    face = [m for m in metrics if m["recording"] == PILOT and m["branch"] == "Face ROI" and m["target"] == "spectral"]
    within = sum(m["within_5_count"] for m in face)
    joint = sum(m["jointly_evaluable"] for m in face)
    planned = sum(m["planned"] for m in face)
    lines += ["", f"Across the two methods and overlapping grids, {within}/{joint} jointly evaluable Face ROI rows "
              f"were within 5 BPM of the FFT, out of {planned} planned rows. This is a descriptive row count.", "",
              "## Does T-new beat matched T-long or T-all?", "",
              "Each cell reports mean paired absolute-error difference in BPM and the joint denominator. "
              "Negative means T-new had lower error. Each row uses the same method, weighting and tracklet duration for both branches. "
              "Differences between target policies are descriptive.", "",
              "| Recording | Grid | Method | Duration | Weight | Control | FFT | Positive beat | Negative beat | Archived HR |",
              "|---|---|---|---:|---|---|---:|---:|---:|---:|"]
    for ident, local in groups([r for r in contrasts if r["branch"] == "T-new" and r["control"] in ("T-long", "T-all")],
                               (*GROUP, "control")):
        lookup = {r["target"]: r for r in local}
        values = [lookup[t] for t in ("spectral", "positive_beat", "negative_beat", "archived_reported_hr")]
        cells = [f"{fmt(r['mean_absolute_error_delta_bpm'])} ({r['jointly_evaluable']}/{r['planned']})" for r in values]
        rec, grid, method, _, weight, duration, control = ident
        lines.append("| " + " | ".join(map(str, (rec, grid, method, duration, weight, control, *cells))) + " |")
    tnew = [r for r in contrasts if r["branch"] == "T-new" and r["control"] in ("T-long", "T-all")]
    lines += [""]
    for (recording, grid), local in groups([r for r in tnew if r["target"] == "spectral"], ("recording", "grid")):
        deltas = [r["mean_absolute_error_delta_bpm"] for r in local if r["jointly_evaluable"]]
        wins = sum(v < -1e-12 for v in deltas)
        losses = sum(v > 1e-12 for v in deltas)
        lines.append(f"- {recording}, {grid}. T-new had lower spectral-target MAE in {wins}/{len(deltas)} "
                     f"evaluable configurations and higher MAE in {losses}/{len(deltas)}. "
                     f"Ties accounted for {len(deltas)-wins-losses}, with {len(local)-len(deltas)} unavailable comparisons.")
    lines += ["", "## Are the two waveform estimators consistent?", "",
              "Use the agreement counts above and the beat columns in the matched table. "
              "The spectral-agreement sensitivity keeps only windows where both beat polarities passed and are within 6 BPM of the FFT. "
              "The beat-only targets retain their own supported denominators. Candidate and runner-up powers and interval arrays are in the diagnostics.", "",
              "## Are low-frequency superpixel rates still common?", "",
              "The predeclared descriptive threshold is below 90 BPM. Counts include overlapping windows and repeated configurations.", "",
              "| Recording | Grid | V1 and tracklet rates below 90 BPM / resolved |", "|---|---|---:|"]
    for r in low:
        lines.append(f"| {r['recording']} | {r['grid']} | {r['below_90']}/{r['resolved']} |")
    lines += ["", "## Remaining uncertainty and intake checks", "",
              "The provider pairing, oximeter HR-code semantics, clock offset, latency and drift are unresolved. "
              "The waveform reference may contain motion or harmonics. Another expensive run should follow verified provider session pairing, "
              "terms and file hashes, independent clock mapping, and a fixed structural intake checklist for row schema, finite samples, "
              "clock direction, duplicates, support brackets and gaps. Freeze the waveform and reported-HR policies and run a reference-only "
              "screen before extraction. Keep a strict unavailable status when physical timing cannot be verified.", "",
              "## Integrity", "",
              f"Pilot reproduced {summary['pilot_exact_windows']} windows across {summary['pilot_diagnostic_fields']} archived diagnostic fields, "
              "and the sealed rate table retained all 180 planned rows and 156 resolved rates. Historical rates and archived error "
              "arithmetic were verified. Input hashes matched before and after replay. The open log excludes held-out and other UBFC recordings. "
              "No video decode or extraction occurred.", "",
              f"Replay wall time was {summary['replay_seconds']:.2f} s. Peak evaluator working set was "
              f"{summary['peak_working_set_bytes']/2**20:.1f} MiB. Regression runtime is recorded separately.", "",
              "[Policy](frozen_reference_policy.json) · [Sources](source_notes.md) · [Diagnostics](reference_window_diagnostics.csv) · "
              "[Metrics](metrics.csv) · [Matched windows](matched_windows.csv) · [Hash verification](hash_verification.json) · [Plots](plots)", ""]
    (out / "stage14_1e_verification_report.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    started = perf_counter()
    out = OUTPUTS / "stage14_1e"
    suffix = 1
    while out.exists():
        suffix += 1
        out = OUTPUTS / f"stage14_1e_{suffix:02}"
    out.mkdir()
    print(out, flush=True)
    expected, registration, ext = freeze(out)
    source_notes(out)
    (out / "synthetic_results.txt").write_text(synthetic(), encoding="utf-8")
    regression_start = perf_counter()
    with (out / "regression_results.txt").open("w", encoding="utf-8") as log:
        subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-v"],
                       cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=True)
    regression_seconds = perf_counter()-regression_start
    replay_start = perf_counter()
    # Initialize rendering and fonts before restricting workspace opens.
    fig = plt.figure()
    fig.text(.1, .1, "Rendering check")
    fig.savefig(BytesIO(), format="png")
    plt.close(fig)
    opens, phase = install_guard(out, expected)
    verify({p: sha for p, sha in expected.items() if p not in REFS.values()})
    plans = {PILOT: pilot_plan(ext)}
    for recording in RECORDINGS[1:]:
        plans[recording] = historical_plan(recording)
    ds, ts, rates, visuals, metadata = [], [], [], {}, {}
    for name, (windows, prediction, reported) in plans.items():
        ref = REFS[name]
        phase["reference_paths"].add(ref)
        verify({ref: expected[ref]})
        d, t, v, metadata[name] = reference_windows(windows, ref.read_text(encoding="utf-8-sig"), reported)
        if name == PILOT:
            n_windows, n_fields = validate_pilot(d)
        ds.extend(d)
        ts.extend(t)
        rates.extend(prediction)
        visuals.update(v)
        print(f"Verified {name}: {len(windows)} windows and {len(prediction)} archived rate rows", flush=True)
    errors = list(evaluates(rates, ts))
    metrics = list(metric_rows(errors))
    paired = list(matched(errors))
    contrasts = list(matched_metrics(paired))
    low = [dict(recording=ident[0], grid=ident[1], below_90=sum(r["predicted_bpm"] < LOW for r in local),
                resolved=len(local)) for ident, local in groups(
                [r for r in rates if r["branch"] in (*T_BRANCHES, "V1") and r["predicted_bpm"] is not None],
                ("recording", "grid"))]
    strict = [{f: m[f] for f in GROUP} | dict(planned=m["planned"], predictions_resolved=m["predictions_resolved"],
               strict_reference_supported=0, strictly_evaluable=0, strict_status=STRICT)
              for m in metrics if m["target"] == "spectral"]
    old = unique((r for r in errors if r["target"] == "archived_reported_hr"), JOIN)
    comparison = [({f: r[f] for f in JOIN} | dict(predicted_bpm=r["predicted_bpm"], waveform_target=r["target"],
                   waveform_reference_bpm=r["reference_bpm"], waveform_signed_error_bpm=r["signed_error_bpm"],
                   archived_reported_hr_bpm=old[key(r, JOIN)]["reference_bpm"],
                   archived_reported_hr_signed_error_bpm=old[key(r, JOIN)]["signed_error_bpm"],
                   jointly_evaluable_under_both=all(v is not None for v in (r["signed_error_bpm"], old[key(r, JOIN)]["signed_error_bpm"]))))
                  for r in errors if r["target"] != "archived_reported_hr"]
    for name, table in (("reference_window_diagnostics", ds), ("waveform_reference_targets", ts),
                        ("per_prediction_errors", errors), ("metrics", metrics), ("matched_windows", paired),
                        ("matched_metrics", contrasts), ("strict_status", strict),
                        ("historical_target_comparison", comparison)):
        write_csv(out / f"{name}.csv", table)
    plots(out, ds, errors, contrasts, visuals)
    verify(expected)
    verify({out / name: sha for name, sha in registration.items()})
    require({p for p in opens if p.startswith("datasets/") or p == "ground_truth.txt"} ==
            {relative(path) for path in REFS.values()}, "Unexpected reference access receipt")
    summary = dict(status="complete", scenario=SCENARIO, strict_available=False, independent_subject_validation=False,
                   pilot_exact_windows=n_windows, pilot_diagnostic_fields=n_fields,
                   planned_by_recording=dict(Counter(r["recording"] for r in rates)),
                   resolved_by_recording=dict(Counter(r["recording"] for r in rates if r["predicted_bpm"] is not None)),
                   reference_metadata=metadata, low_frequency_rates=low, replay_seconds=perf_counter()-replay_start,
                   total_seconds=perf_counter()-started, regression_seconds=regression_seconds,
                   peak_working_set_bytes=peak_memory(), video_decodes=0, prediction_reruns=0)
    write_json(out / "stage14_1e_summary.json", summary)
    report(out, summary, ds, metrics, contrasts, low)
    write_json(out / "hash_verification.json", dict(inputs_match_before_and_after=True,
               prediction_joins_verified_before_reference_open=True, held_out_payload_access=False,
               audited_workspace_reads=dict(opens), output_sha256={
                   str(p.relative_to(out)): digest(p) for p in sorted(out.rglob("*")) if p.is_file()}))
    print(f"Complete: {out}", flush=True)


if __name__ == "__main__":
    main()
