"""Run the sealed V2.04 cache-only POS selector experiment."""

import argparse
import csv
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter

import numpy as np

from src.candidate_signals import Settings
from src.pulsatility import Config
from src.tracklet_spectra import TIE_RELATIVE_TOLERANCE
from src.v2_01_evaluation import as_rate, typed_window
from src.v2_04_selection import AREA_FLOOR, MIN_HALF_SECONDS, RADIUS_HZ, VARIANTS, analyze
from v2_01 import (
    OUTPUTS, PROJECT, REFERENCE, REGRESSION, WINDOW_KEY, WORKSPACE, digest, key,
    project_relative, read_boundary, read_json, require, unique, write_json, write_table,
)
from v2_02 import check_boundary, git
import v2_03 as prior


DEFAULT = OUTPUTS / "v2_04_pos_peak_selection"
PROMPT = WORKSPACE / "stagesV2/V2_04_POS_peak_selection.md"
PRIOR_COMMIT = "c8cb0cd"
CODE = prior.CODE | {PROMPT, Path(__file__).resolve(), PROJECT / "tests/test_v2_04_selection.py"}
CODE |= {PROJECT / "src" / f"v2_04_{name}.py" for name in ("selection", "synthetic", "evaluate")}
SPECTRUM_TOLERANCE = dict(atol=1e-12, rtol=1e-10)
RATE_TOLERANCE = 1e-8
PROBES = (
    REFERENCE / "waveform_reference_targets.csv",
    prior.TRANSFER / "evaluation/evaluation_windows.csv",
    prior.DEFAULT / "evaluation/per_window_errors.csv",
    prior.TRANSFER_INPUT / "face_cache.npz",
    WORKSPACE / "ground_truth.txt",
)


def read_p1(path, *, groups=False):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["variant"] == "P1" and row["branch"] == "G2" and (groups or row["weighting"] == "bounded"):
                yield typed_window(row)


def check_clock(row, saved):
    for field in prior.TRANSFER_CLOCK:
        if row["recording"] == "subject_01_placeholder":
            require(row[field] == float(saved[field]), f"Archived decoder key changed: {field}")
        else:
            require(not saved[field], f"Unexpected decoder clock field: {field}")


def replay(recording, windows, clock, traces, settings, archived_rates, archived_groups):
    fps = windows[0]["fps"]
    candidate = Settings(**(settings["candidate"] | {"fps": fps}))
    spectral = Config(**(settings["spectral"] | {"fps": fps}))
    predictions, scores, support = [], [], []
    with np.load(prior.DEFAULT / f"{recording}_spectra.npz", allow_pickle=False) as saved:
        checked = set()
        for wi, (window, result) in enumerate(zip(
            windows, analyze(windows, clock[:, 0], traces["G2"], candidate, spectral), strict=True
        )):
            variants, candidates, groups, power = result
            identity = key(window)
            historical, current = archived_rates[identity], variants["S0"]
            check_clock(window, historical)
            for field in ("reason",):
                require(current[field] == historical[field], f"S0 {field} mismatch: {identity}")
            for field in ("predicted_bpm", "eligible_groups", "contributing_groups",
                          "coverage", "effective_groups", "covered_seconds"):
                a, b = current.get(field), as_rate(historical[field])
                require(a is b or (None not in (a, b) and abs(a - b) <= RATE_TOLERANCE),
                        f"S0 {field} mismatch: {identity}")
            for field in ("source_spacing_bpm", "top_bpm"):
                expected = json.loads(historical[field] or "null")
                if expected is None:
                    require(current.get(field) is None, f"S0 absent {field} changed: {identity}")
                else:
                    np.testing.assert_allclose(current[field], expected, atol=RATE_TOLERANCE, rtol=0)
            weights = {str(g): w for g, w in current["group_weights"].items()}
            expected = json.loads(historical["group_weights"])
            require(weights.keys() == expected.keys(), f"S0 group weights population changed: {identity}")
            np.testing.assert_allclose(list(weights.values()), [expected[g] for g in weights], **SPECTRUM_TOLERANCE)
            if power is not None:
                tag = f"w{wi}_G2_P1_bounded"
                np.testing.assert_allclose(power[0], saved[tag], **SPECTRUM_TOLERANCE, err_msg=tag)
                checked.add(tag)
            for g, group in groups.items():
                feature = archived_groups[(*identity, g)]
                check_clock(window, feature)
                span = group.support
                require((span.start, span.stop, group.status) ==
                        (int(feature["support_first"]), int(feature["support_stop"]), feature["spectrum_status"]),
                        f"S0 group support mismatch: {identity} group {g}")
                psd = group.spectrum
                if psd is not None:
                    tag = f"w{wi}_G2_P1_g{g}"
                    np.testing.assert_allclose(np.stack((psd.frequency, psd.mass)), saved[tag],
                                               **SPECTRUM_TOLERANCE, err_msg=tag)
                    np.testing.assert_allclose([60 * psd.spacing, psd.concentration, psd.band_power],
                                               [float(feature[f]) for f in ("native_spacing_bpm", "concentration",
                                                                          "band_power")], **SPECTRUM_TOLERANCE)
                    checked.add(tag)
                support.append(window | dict(group=g, status=group.status, support_first=span.start,
                                             support_stop=span.stop, half_status=list(group.half_status)))
            predictions.extend(window | dict(variant=v) | row for v, row in variants.items())
            scores.extend(window | row for row in candidates)
        expected_tags = {name for name in saved.files if "_G2_P1_" in name
                         and (name.rsplit("_", 1)[-1].startswith("g") or name.endswith("_bounded"))}
        require(checked == expected_tags, f"S0 spectrum population mismatch: {recording}")
    return predictions, scores, support, dict(
        recording=recording, rates=len(windows), group_supports=len(support), spectrum_arrays=len(checked))


def verify_prior():
    seal_path = prior.DEFAULT / "prediction_freeze.json"
    require(prior.normalize(seal_path.read_bytes()) == prior.normalize(prior.archived(seal_path, PRIOR_COMMIT)),
            "V2.03 prediction seal Git content differs")
    seal = read_json(seal_path)
    require(seal["state"] == "complete" and seal["planned_variant_rows"] == 330
            and seal["reference_values_accessed"] is False, "V2.03 prediction seal incomplete")
    paths = [seal_path, *(prior.DEFAULT / name for name in seal["files"])]
    for path in paths[1:]:
        require(path.parent == prior.DEFAULT and digest(path) == seal["files"][path.name],
                f"V2.03 prediction file changed: {path.name}")
    registration = read_json(prior.DEFAULT / "registration.json")
    old_code = {project_relative(p) for p in prior.CODE if not p.name.startswith("v2_04_")}
    require(registration["code"].keys() == old_code, "V2.03 historical code set differs")
    for name, expected in registration["code"].items():
        require(digest(WORKSPACE / name) == expected, f"V2.03 registered code changed: {name}")
    require(registration["frozen_config_sha256"] == seal["files"]["frozen_config.json"]
            and registration["windows_sha256"] == seal["files"]["planned_windows.json"],
            "V2.03 registered plan or settings differ")
    return {project_relative(p): dict(local_sha256=digest(p), archive_seal_sha256=seal["files"].get(p.name))
            for p in paths}


def verify_inputs(receipts):
    for name, row in receipts.items():
        require(digest(WORKSPACE / name) == row["local_sha256"], f"Prediction input changed: {name}")


def verify_freeze(out):
    seal = read_json(out / "prediction_freeze.json")
    mandatory = {"input_receipt.json", "frozen_config.json", "planned_windows.json", "predictions.csv",
                 "candidate_scores.csv", "synthetic_predictions.csv", "prediction_access_receipt.json",
                 "s0_replay_receipt.json", "regression_results.txt"}
    require(seal["state"] == "complete" and seal["planned_variant_rows"] == 99
            and seal["reference_values_accessed"] is False and mandatory <= seal["files"].keys(),
            "Incomplete V2.04 prediction seal")
    for name, expected in seal["files"].items():
        require(Path(name).name == name and digest(out / name) == expected, f"Prediction file changed: {name}")
    registration = read_json(out / "registration.json")
    require(registration["code"].keys() == {project_relative(p) for p in CODE}, "Registered code set differs")
    for name, expected in registration["code"].items():
        require(digest(WORKSPACE / name) == expected, f"Registered code changed: {name}")
    receipt = read_json(out / "prediction_access_receipt.json")
    require(receipt["references_opened"] is False and receipt["video_decode_calls"] == 0
            and receipt["denied"] == dict.fromkeys(map(project_relative, PROBES), 1)
            and set(receipt["reads"]) <= set(receipt["allowed"]), "Prediction boundary receipt differs")
    return seal


def predict(out):
    from src.v2_04_synthetic import synthetic, specification

    tick = perf_counter()
    out.mkdir(exist_ok=False)
    settings, windows, upstream = prior.configs_and_inputs()
    previous = verify_prior()
    receipts = upstream | previous
    write_json(out / "input_receipt.json", receipts)
    previous_windows = read_json(prior.DEFAULT / "planned_windows.json")
    require(previous_windows == windows, "Exact V2.03 planned membership differs")
    config = read_json(prior.DEFAULT / "frozen_config.json") | dict(
        selection_variants=list(VARIANTS), selection_primary="S2 versus S0", candidate_radius_hz=RADIUS_HZ,
        minimum_half_seconds=MIN_HALF_SECONDS, area_energy_and_cross_product_floor=AREA_FLOOR,
        area_penalty_scale=.5, persistence_base=.5, tie_relative_tolerance=TIE_RELATIVE_TOLERANCE,
        replay_tolerances=dict(bpm=RATE_TOLERANCE, **SPECTRUM_TOLERANCE),
        grid_mapping="nearest common-grid center, lower index at ties within 1e-12 Hz",
        source_ties="exclude tied dominant bins from that spectrum; retain lower valid peaks",
        half_duration="sample count divided by recording-native FPS",
        runner_up="highest positive finite score separated by more than 0.10 Hz from the top",
        support="existing V2.03 P1 main eligible groups, bounded weights and exposure",
        screen_recordings_with_lower_mae=2, synthetic=specification())
    write_json(out / "planned_windows.json", windows)
    write_json(out / "frozen_config.json", config)
    write_json(out / "registration.json", dict(
        code={project_relative(p): digest(p) for p in sorted(CODE)},
        source_commit=git("rev-parse", "HEAD").strip(),
        reused=dict(cache="v2_03.configs_and_inputs and load_traces",
                    extraction="ProjectionPOS, Extractor, extract and P1 main support from V2.03",
                    spectra="group_spectrum, aggregate and native Hann periodogram",
                    evaluation="V2.03 sealed contact tables, frozen controls and exact joins")))
    command = [sys.executable, "-B", *REGRESSION]
    started = perf_counter()
    regression = subprocess.run(command, cwd=PROJECT, capture_output=True, text=True)
    (out / "regression_results.txt").write_text(
        f"{subprocess.list2cmdline(command)}\nWall time {perf_counter() - started:.3f} s\n"
        + regression.stdout + regression.stderr, encoding="utf-8")
    require(regression.returncode == 0, "Regression suite failed. See regression_results.txt")
    allowed = CODE | {WORKSPACE / p for p in receipts}
    predictions, scores, support, replay_receipts = [], [], [], []
    with read_boundary(allowed, out) as (reads, denied):
        try:
            check_boundary(PROBES)
            archived_rates = unique(list(read_p1(prior.DEFAULT / "predictions.csv")), WINDOW_KEY)
            group_rows = [r | {"group": int(r["group"])} for r in read_p1(prior.DEFAULT / "groups.csv", groups=True)]
            archived_groups = unique(group_rows, (*WINDOW_KEY, "group"))
            expected = {key(w) for w in windows}
            require(archived_rates.keys() == expected
                    and archived_groups.keys() == {(*w, g) for w in expected for g in range(8)},
                    "V2.03 rate or group population differs")
            for recording in prior.FRAME_COUNTS:
                local = [w for w in windows if w["recording"] == recording]
                clock, traces = prior.load_traces(recording, local, settings)
                rates, scored, groups, result = replay(
                    recording, local, clock, traces, settings, archived_rates, archived_groups)
                predictions.extend(rates)
                scores.extend(scored)
                support.extend(groups)
                replay_receipts.append(result)
                print(f"S0 matches V2.03 for {recording}", flush=True)
            require(unique(predictions, (*WINDOW_KEY, "variant")).keys() ==
                    {(*w, v) for w in expected for v in VARIANTS}, "Prediction population differs from plan")
            write_json(out / "s0_replay_receipt.json", dict(
                passed=True, recordings=replay_receipts, tolerances=config["replay_tolerances"]))
            write_table(out / "predictions.csv", predictions)
            write_table(out / "candidate_scores.csv", scores)
            write_table(out / "group_support.csv", support)
            synthetic(out, settings)
            verify_inputs(receipts)
        finally:
            write_json(out / "prediction_access_receipt.json", dict(
                reads=dict(reads), denied=dict(denied), allowed=sorted(map(project_relative, allowed)),
                references_opened=False, video_decode_calls=0,
                text_integrity="V2.03 archive checks normalize CRLF to LF; local hashes are exact bytes"))
    write_json(out / "prediction_runtime.json", dict(seconds=perf_counter() - tick))
    write_json(out / "prediction_freeze.json", dict(
        state="complete", planned_variant_rows=99, reference_values_accessed=False,
        files={p.name: digest(p) for p in sorted(out.iterdir()) if p.is_file()}))
    verify_freeze(out)
    print("Sealed 99 planned prediction rows", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("predict", "evaluate"))
    parser.add_argument("--output", type=Path, default=DEFAULT)
    args = parser.parse_args()
    out = args.output.resolve()
    require(out.parent == OUTPUTS and out.name.startswith(DEFAULT.name), "Invalid V2.04 output directory")
    require(git("branch", "--show-current").strip() == "experiment/colour-grouping", "Wrong branch")
    if args.phase == "predict":
        predict(out)
    else:
        from src.v2_04_evaluate import evaluate
        evaluate(out)


if __name__ == "__main__":
    main()
