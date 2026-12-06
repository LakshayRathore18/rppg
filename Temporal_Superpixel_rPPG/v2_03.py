"""V2.03 cache-only POS replay and projection-filter experiment."""

import argparse
from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
import numpy as np

from src import colour_grouping as grouping
from src.candidate_signals import Settings
from src.pulsatility import Config
from src.tracklet_spectra import GRID
from src.v2_03_pos import analyze
from src.v2_01_evaluation import as_rate, typed_window
from v2_01 import (
    GEOMETRY, N_WINDOWS, OUTPUTS, PROJECT, REGRESSION, REFERENCE, WINDOW_KEY, WORKSPACE,
    digest, key, project_relative, read_boundary, read_json, read_table, require, unique, verify_plan,
    write_json, write_table,
)
from v2_02 import check_boundary, git


PRIOR = OUTPUTS / "v2_01_colour_grouping"
TRANSFER = OUTPUTS / "v2_02_tracking_free_transfer"
TRANSFER_INPUT = TRANSFER / "transfer"
DEFAULT = OUTPUTS / "v2_03_pos_analysis"
BASE_COMMIT = "8068102"
PROMPT = WORKSPACE / "stagesV2/V2_03_POS_failure_analysis.md"
AREA = int(np.prod(GEOMETRY))
FRAME_COUNTS = {"original_recording": 1368, "recording_02": 2050,
                "subject_04_placeholder": None, "subject_01_placeholder": 2020}
EXPECTED_WINDOWS = N_WINDOWS | {("subject_01_placeholder", grid): 5 for grid in ("primary", "secondary")}
VARIANTS = tuple((b, w) for b, weights in grouping.VARIANTS.items() for w in weights)
RATE_KEY = (*WINDOW_KEY, "branch", "weighting")
GROUP_KEY = (*WINDOW_KEY, "branch", "group")
TRANSFER_CLOCK = ("first_decoder_seconds", "last_decoder_seconds", "decoder_origin_seconds")
ARTIFACT_TEXT = (".json", ".csv", ".md")
CODE = {PROMPT, PROJECT / "v2_03.py", PROJECT / "tests/test_v2_03_pos.py"}
CODE.update((PROJECT / "src").glob("*.py"))
CODE.update(PROJECT / name for name in ("v2_01.py", "v2_02.py"))


def normalize(data):
    return data.replace(b"\r\n", b"\n")


def archived(path, commit=BASE_COMMIT):
    return subprocess.check_output(
        ["git", "-c", f"safe.directory={WORKSPACE.as_posix()}", "show",
         f"{commit}:{project_relative(path)}"], cwd=WORKSPACE)


def verified_input(path, expected=None):
    require(path.is_file(), f"Missing sealed input: {project_relative(path)}")
    local = path.read_bytes()
    local_sha = sha256(local).hexdigest()
    if path.suffix in ARTIFACT_TEXT:
        git_bytes = archived(path)
        lf = normalize(local)
        require(lf == normalize(git_bytes), f"Git archive content mismatch: {project_relative(path)}")
        possible_seals = {sha256(form).hexdigest() for form in (local, lf, lf.replace(b"\n", b"\r\n"))}
        require(expected is None or expected in possible_seals,
                f"Text seal mismatch: {project_relative(path)}")
        return dict(local_sha256=local_sha, git_blob_content_sha256=sha256(git_bytes).hexdigest(),
                    archive_seal_sha256=expected)
    require(expected is not None and local_sha == expected, f"Cache seal mismatch: {project_relative(path)}")
    return dict(local_sha256=local_sha, archive_seal_sha256=expected)


def configs_and_inputs():
    inputs = {}

    def record(path, expected=None):
        inputs[project_relative(path)] = verified_input(path, expected)
        return path

    record(PRIOR / "prediction_freeze.json")
    record(TRANSFER_INPUT / "prediction_freeze.json")
    historical = read_json(PRIOR / "prediction_freeze.json")
    transfer = read_json(TRANSFER_INPUT / "prediction_freeze.json")
    require(historical["predictions"] == 230 and transfer["planned_rates"] == 120
            and historical["reference_values_accessed"] is False
            and transfer["reference_values_accessed"] is False, "Historical prediction seal population changed")
    for parent, seal, names in (
        (PRIOR, historical, ("predictions.csv", "planned_windows.json", "frozen_config.json",
                             "group_centres.csv", "candidate_spectra_index.csv", "input_digests.json", "prediction_runtime.json")),
        (TRANSFER_INPUT, transfer, ("predictions.csv", "planned_windows.json", "group_centres.csv",
                                   "candidate_spectra_index.csv", "extraction_checkpoint.json",
                                   "spatial_cache.npz", "candidate_spectra.npz", "input_provenance.json")),
    ):
        for name in names:
            record(parent / name, seal["files"][name])
    for recording in FRAME_COUNTS.keys() - {"subject_01_placeholder"}:
        for kind in ("traces", "spectra"):
            name = f"{recording}_{kind}.npz"
            record(PRIOR / name, historical["files"][name])
    checkpoint = read_json(TRANSFER_INPUT / "extraction_checkpoint.json")
    provenance = read_json(TRANSFER_INPUT / "input_provenance.json")
    require(checkpoint["state"] == "complete" and checkpoint["geometry"] == list(GEOMETRY)
            and checkpoint["frame_count"] == FRAME_COUNTS["subject_01_placeholder"]
            and checkpoint["input_sha256"] == provenance["video_sha256"]
            and checkpoint["config_sha256"] == provenance["config_sha256"]
            and all(checkpoint["files"][name] == transfer["files"][name]
                    for name in ("spatial_cache.npz", "input_provenance.json")), "Spatial checkpoint identity failed")
    transfer_config = read_json(record(TRANSFER / "frozen_config.json", checkpoint["config_sha256"]))
    settings = read_json(PRIOR / "frozen_config.json")
    require(all(transfer_config[k] == v for k, v in settings.items()), "Historical grouping configuration differs")
    windows = read_json(PRIOR / "planned_windows.json") + read_json(TRANSFER_INPUT / "planned_windows.json")["windows"]
    require(Counter((w["recording"], w["grid"]) for w in windows) == EXPECTED_WINDOWS
            and len(unique(windows, WINDOW_KEY)) == 33, "Frozen windows differ from V2-03 registration")
    return settings, windows, inputs


def load_traces(recording, windows, config):
    transfer = recording == "subject_01_placeholder"
    directory = TRANSFER_INPUT if transfer else PRIOR
    centres = [r for r in read_table(directory / "group_centres.csv")
               if r.get("recording", recording) == recording]
    require([int(r["group"]) for r in centres] == list(range(8)), "Unexpected fixed group ordering")
    prototypes = np.array([[float(row[f"q_{c}"]) for c in "rgb"] for row in centres])
    require(np.isfinite(prototypes).all() and np.allclose(prototypes.sum(axis=1), 1, rtol=0, atol=1e-12)
            and np.array_equal(prototypes, np.unique(prototypes, axis=0)), "Invalid archived prototypes")
    fps = windows[0]["fps"]
    if transfer:
        with np.load(directory / "spatial_cache.npz", allow_pickle=False) as saved:
            clock, offsets, areas, rgb = (saved[k] for k in ("clock", "offsets", "area", "rgb"))
            require(tuple(saved["geometry"]) == GEOMETRY, "Spatial cache geometry changed")
        require(offsets.shape == (len(clock) + 1,) and offsets.dtype.kind == "i"
                and offsets[0] == 0 and offsets[-1] == len(areas)
                and np.all(np.diff(offsets) > 0) and rgb.shape == (len(areas), 3)
                and np.isfinite(rgb).all() and ((rgb >= 0) & (rgb <= 255)).all()
                and np.isfinite(areas).all() and np.all(areas > 0)
                and np.all(np.add.reduceat(areas, offsets[:-1]) == AREA), "Invalid native spatial observations")
        frames = [(rgb[a:b], areas[a:b]) for a, b in zip(offsets[:-1], offsets[1:], strict=True)]
        fitted, calibration, traces = grouping.group_traces(frames, clock, AREA)
        np.testing.assert_array_equal(fitted, prototypes)
    else:
        with np.load(directory / f"{recording}_traces.npz", allow_pickle=False) as saved:
            clock = saved["clock"]
            traces = {branch: tuple(saved[f"{branch}_{name}"]
                                    for name in ("rgb", "area", "kish", "valid", "excluded"))
                      for branch in grouping.VARIANTS}
        calibration = int(np.searchsorted(clock[:, 0], clock[0, 0] + grouping.CALIBRATION_SECONDS))
    require({int(r["calibration_frames"]) for r in centres} == {calibration}, "Calibration clock mismatch")
    expected_frames = FRAME_COUNTS[recording]
    if recording == "subject_04_placeholder":
        expected_frames = read_json(directory / "prediction_runtime.json")["recordings"][recording]["frames"]
    grouping.verify_clock(clock, fps, expected_frames)
    verify_plan(windows, clock, config["spectral"])
    for row in windows:
        if transfer:
            np.testing.assert_array_equal([row[k] for k in TRANSFER_CLOCK],
                                          [clock[row["first_frame"], 0], clock[row["last_frame"], 0], clock[0, 0]])
    valid_area = traces["G0"][3]
    for branch, (rgb, area, kish, valid, excluded) in traces.items():
        n = 1 if branch == "G0" else len(prototypes)
        require(rgb.shape == (len(clock), n, 3) and area.shape == kish.shape == (len(clock), n)
                and valid.shape == excluded.shape == (len(clock),)
                and np.isfinite(area).all() and np.isfinite(kish).all() and np.all(area >= 0)
                and np.all(kish >= 0) and np.isfinite(valid).all() and np.isfinite(excluded).all()
                and np.array_equal(valid, valid_area) and ((valid >= 0) & (valid <= 1)).all()
                and (excluded >= 0).all(), f"Invalid group support: {recording} {branch}")
        np.testing.assert_allclose(area.sum(axis=1) + excluded, valid * AREA, rtol=0, atol=1e-8)
        support = (area >= grouping.MIN_GROUP_AREA * AREA) & (valid[:, None] >= grouping.MIN_FRAME_AREA)
        require(np.array_equal(np.isfinite(rgb), np.broadcast_to(support[:, :, None], rgb.shape))
                and ((rgb[support] >= 0) & (rgb[support] <= 255)).all()
                and np.isnan(rgb[~support]).all(), f"Invalid pooled RGB: {recording} {branch}")
    return clock, traces


def pos_rows(path):
    """Materialize only POS G0/G1/G2 data from a mixed historical CSV."""
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        names = next(reader)
        method = names.index("method")
        branch = names.index("branch")
        for values in reader:
            if values[method] == "pos" and values[branch] in grouping.VARIANTS:
                yield typed_window(dict(zip(names, values, strict=True)))


def replay(windows, clock, traces, settings):
    recording = windows[0]["recording"]
    transfer = recording == "subject_01_placeholder"
    directory = TRANSFER_INPUT if transfer else PRIOR
    rates, groups, arrays, _ = grouping.predict_windows(windows, clock[:, 0], traces,
                                                        settings["candidate"], settings["spectral"])
    expected = {(*key(w), b, v) for w in windows for b, v in VARIANTS}
    current = unique([r for r in rates if r["method"] == "pos"], RATE_KEY)
    archive = unique([r for r in pos_rows(directory / "predictions.csv") if r["recording"] == recording],
                     RATE_KEY)
    require(current.keys() == archive.keys() == expected, "Historical rate population differs")
    for identity, row in current.items():
        saved = archive[identity]
        for field in ("reason", "spectrum_key"):
            require((row.get(field) or "") == saved[field], f"P0 {field} mismatch at {identity}")
        for field in ("eligible_groups", "contributing_groups", "predicted_bpm", "coverage", "effective_groups"):
            actual, prior = row.get(field), as_rate(saved[field])
            require(actual is prior or (None not in (actual, prior) and abs(actual - prior) <= 1e-8),
                    f"P0 {field} mismatch at {identity}: {actual} versus {prior}")
        for field in ("source_spacing_bpm", "top_bpm", "group_weights"):
            actual = json.loads(json.dumps(row.get(field)))
            prior = json.loads(saved[field] or "null")
            if isinstance(actual, dict):
                require(actual.keys() == prior.keys(), f"P0 group IDs differ at {identity}")
                actual, prior = list(actual.values()), [prior[k] for k in actual]
            if actual is not None:
                np.testing.assert_allclose(actual, prior, rtol=0, atol=1e-8)
            else:
                require(prior is None, f"P0 {field} missing at {identity}")
        if transfer:
            require(all(row[f] == float(saved[f]) for f in TRANSFER_CLOCK), "P0 decoder timestamps differ")
    expected_groups = unique([r | {"group": int(r["group"])}
                              for r in pos_rows(directory / "candidate_spectra_index.csv")
                              if r["recording"] == recording], GROUP_KEY)
    local_groups = unique([r for r in groups if r["method"] == "pos"], GROUP_KEY)
    require(expected_groups.keys() == local_groups.keys(), "P0 candidate group population differs")
    for identity, row in local_groups.items():
        saved = expected_groups[identity]
        for f in ("observed_samples", "support_first", "support_stop", "stage5_samples", "f1_samples"):
            require(row[f] == int(saved[f]), f"P0 group support differs at {identity}: {f}")
        require(row["spectrum_status"] == saved["spectrum_status"], f"P0 spectral status differs at {identity}")
    name = "candidate_spectra.npz" if transfer else f"{recording}_spectra.npz"
    max_delta = 0.
    with np.load(directory / name, allow_pickle=False) as saved:
        names = {n for n in saved.files if "_pos_" in n} | {"grid_hz"}
        require(names == ({n for n in arrays if "_pos_" in n} | {"grid_hz"}), "P0 spectrum keys differ")
        for tag in names:
            prior = saved[tag]
            np.testing.assert_allclose(arrays[tag], prior, rtol=1e-10, atol=1e-12, err_msg=tag)
            max_delta = max(max_delta, float(np.max(np.abs(arrays[tag] - prior))))
    return current, dict(recording=recording, planned_rows=len(current), groups=len(local_groups),
                         arrays=len(names), largest_spectrum_abs_difference=max_delta)

def plot_diagnostics(directory, records, groups, nuisance):
    for recording, spectra in records.items():
        fig, axes = plt.subplots(3, 2, figsize=(11, 9), layout="constrained", sharex="row")
        for col, variant in enumerate(("P0", "P1")):
            for group in range(8):
                tag = f"w0_G2_{variant}_g{group}"
                if tag in spectra:
                    frequency, mass = spectra[tag]
                    axes[0, col].plot(60 * frequency, mass, alpha=.55, linewidth=.8, label=f"G{group}")
            tag = f"w0_G2_{variant}_bounded"
            if tag in spectra:
                axes[0, col].plot(60 * GRID, spectra[tag], color="black", label="Aggregate")
            local = [r for r in groups if r["recording"] == recording and r["grid"] == "primary"
                     and r["window_index"] == 0 and r["branch"] == "G2" and r["variant"] == variant]
            field = "raw_alpha_quantiles" if variant == "P0" else "filtered_alpha_quantiles"
            for row in local:
                q = row[field]
                if q is not None:
                    axes[1, col].errorbar(row["group"], q[2], yerr=[[q[2] - q[1]], [q[3] - q[2]]],
                                          marker="o", color="#176d77", capsize=3)
            marked = [r for r in nuisance if r["recording"] == recording and r["grid"] == "primary"
                      and r["window_index"] == 0 and r["branch"] == "G2" and r["variant"] == variant
                      and r["signed_peak_band_association"] is not None]
            for i, proxy in enumerate(dict.fromkeys(r["proxy"] for r in marked)):
                rows = [r for r in marked if r["proxy"] == proxy]
                axes[2, col].scatter([r["group"] + i * .08 for r in rows],
                                     [r["signed_peak_band_association"] for r in rows],
                                     label=proxy.replace("_", " "), alpha=.65, s=10)
            axes[0, col].set(title=variant, ylabel="Normalized spectral mass", xlabel="Frequency (BPM)")
            axes[1, col].set(ylabel="Alpha median and IQR", xlabel="Group index")
            axes[2, col].set(ylabel="Signed peak-band association", xlabel="Group index", ylim=(-1.02, 1.02))
            for ax in axes[:, col]:
                ax.grid(alpha=.2)
        if axes[0, 0].get_legend_handles_labels()[0]:
            axes[0, 0].legend(ncol=3, fontsize=7)
        if axes[2, 0].get_legend_handles_labels()[0]:
            axes[2, 0].legend(ncol=2, fontsize=7)
        fig.suptitle(f"{recording} · first primary window · G2")
        fig.savefig(directory / f"{recording}_diagnostics.png", dpi=120)
        plt.close(fig)


def prediction_seal(out):
    seal = read_json(out / "prediction_freeze.json")
    required = {"registration.json", "frozen_config.json", "planned_windows.json", "predictions.csv",
                "groups.csv", "prediction_access_receipt.json", "input_receipt.json", "replay_receipt.json",
                "synthetic_predictions.csv", "regression_results.txt"}
    require(seal["state"] == "complete" and seal["planned_variant_rows"] == 330
            and seal["reference_values_accessed"] is False and required <= seal["files"].keys(),
            "Prediction freeze is incomplete")
    for name, token in seal["files"].items():
        require(Path(name).name == name and digest(out / name) == token, f"Prediction seal mismatch: {name}")
    registered = read_json(out / "registration.json")
    require(registered["code"].keys() == {project_relative(p) for p in CODE}, "Registered code set changed")
    for path, token in registered["code"].items():
        require(digest(WORKSPACE / path) == token, f"Registered code changed: {path}")
    require(registered["frozen_config_sha256"] == seal["files"]["frozen_config.json"]
            and registered["windows_sha256"] == seal["files"]["planned_windows.json"],
            "Registered settings or window plan changed")
    receipt = read_json(out / "prediction_access_receipt.json")
    require(receipt["references_opened"] is False and receipt["video_decode_calls"] == 0
            and set(receipt["reads"]) <= set(receipt["allowed"])
            and receipt["denied"] == dict.fromkeys(receipt["boundary_probes"], 1),
            "Prediction access boundary violation")
    return seal


def predict(out):
    from src.v2_03_synthetic import SYNTHETIC_NOISE, SYNTHETIC_PHASE, SEED, synthetic

    out.mkdir(exist_ok=False)
    tick = perf_counter()
    command = [sys.executable, "-B", *REGRESSION]
    test = subprocess.run(command, cwd=PROJECT, capture_output=True, text=True)
    (out / "regression_results.txt").write_text(
        f"{subprocess.list2cmdline(command)}\nWall time {perf_counter() - tick:.3f} s\n"
        + test.stdout + test.stderr, encoding="utf-8")
    require(test.returncode == 0, "Full regression suite failed. See regression_results.txt")
    print("Full regression passed", flush=True)
    fig, ax = plt.subplots()
    ax.set_title("Renderer check")
    from io import BytesIO
    fig.savefig(BytesIO(), format="png")
    plt.close(fig)
    # Git metadata checks are limited to this explicit list in configs_and_inputs.
    settings, windows, receipts = configs_and_inputs()
    config = settings | dict(
        variants=settings["variants"], primary_comparison="P1 vs P0 G2 bounded",
        p1_filter="Existing third-order Butterworth SOS and odd zero-phase padding before POS alpha; F1 unchanged",
        p1_main_mask="P0 shared POS/CHROM interior intersected with finite P1 F1 interior",
        p1_native_mask="P1 F1 interior on full RGB anchor",
        p0_matched_mask="P1 main interior and groups with available spectra under both variants",
        spectrum_tolerance=dict(absolute=1e-12, relative=1e-10), replay_bpm_tolerance=1e-8,
        synthetic_seed=SEED, synthetic_phase_radians=SYNTHETIC_PHASE, synthetic_noise_std=SYNTHETIC_NOISE,
        plots="first primary window of each recording",
        screen=dict(min_recordings_with_lower_paired_mae=3, lower_pooled_matched_mae=True,
                    preserve_resolved_planned=True, preserve_pooled_within_5_count=True,
                    no_increase_in_pulse_free_false_resolved=True))
    write_json(out / "frozen_config.json", config)
    write_json(out / "planned_windows.json", windows)
    write_json(out / "input_receipt.json", receipts)
    write_json(out / "registration.json", dict(code={project_relative(p): digest(p) for p in sorted(CODE)},
                                                frozen_config_sha256=digest(out / "frozen_config.json"),
                                                windows_sha256=digest(out / "planned_windows.json"),
                                                source_commit=git("rev-parse", "HEAD").strip()))
    allowed = CODE | {WORKSPACE / name for name in receipts}
    probes = [REFERENCE / "waveform_reference_targets.csv",
              TRANSFER / "evaluation/evaluation_windows.csv", TRANSFER_INPUT / "face_cache.npz",
              WORKSPACE / "ground_truth.txt"]
    summary = {}
    with read_boundary(allowed, out) as (reads, denied):
        try:
            check_boundary(probes)
            replay_rows, source = [], {}
            for recording in FRAME_COUNTS:
                local = [w for w in windows if w["recording"] == recording]
                clock, traces = load_traces(recording, local, config)
                baseline, receipt = replay(local, clock, traces, settings)
                source[recording] = (local, clock, traces, baseline)
                replay_rows.append(receipt)
                print(f"P0 {recording}: {receipt['planned_rows']} historical rates matched", flush=True)
            require(sum(r["planned_rows"] for r in replay_rows) == 165, "P0 replay incomplete")
            write_json(out / "replay_receipt.json", dict(recordings=replay_rows, passed=True))
            summary["synthetic"] = synthetic(out, settings)
            records, outputs = {}, {}
            for recording, (local, clock, traces, baseline) in source.items():
                fps = local[0]["fps"]
                extractor = Settings(**(settings["candidate"] | {"fps": fps}))
                spectral = Config(**(settings["spectral"] | {"fps": fps}))
                analysis, arrays = analyze(local, clock[:, 0], traces, extractor, spectral)
                for row in analysis["predictions"]:
                    if row["variant"] == "P0":
                        saved = baseline[key(row, RATE_KEY)]
                        for field in ("predicted_bpm", "reason", "eligible_groups", "group_weights", "top_bpm"):
                            require(saved.get(field) == row.get(field), f"P0 diagnostic pipeline changed {field}")
                for name, rows in analysis.items():
                    outputs.setdefault(name, []).extend(rows)
                records[recording] = arrays
                np.savez_compressed(out / f"{recording}_spectra.npz", **arrays)
                print(f"V2-03 diagnostics complete for {recording}", flush=True)
            for name, rows in outputs.items():
                write_table(out / f"{name}.csv", rows)
            require(len(unique(outputs["predictions"], (*RATE_KEY, "variant"))) == 825,
                    "Prediction population differs from fixed plan")
            nuisance = outputs["nuisance"]
            compact = [row for row in outputs["groups"] if row["grid"] == "primary" and row["window_index"] == 0]
            write_table(out / "diagnostic_examples.csv", compact)
            plot_diagnostics(out, records, outputs["groups"], nuisance)
            for path, receipt in receipts.items():
                require(digest(WORKSPACE / path) == receipt["local_sha256"], f"Source changed during prediction: {path}")
        finally:
            write_json(out / "prediction_access_receipt.json", dict(
                reads=dict(sorted(reads.items())), denied=dict(sorted(denied.items())),
                allowed=sorted(project_relative(p) for p in allowed),
                boundary_probes=[project_relative(p) for p in probes],
                references_opened=False, face_control_values_opened=False, video_decode_calls=0))
    summary["seconds"] = perf_counter() - tick
    write_json(out / "prediction_runtime.json", summary)
    write_json(out / "prediction_freeze.json", dict(
        state="complete", planned_variant_rows=330, total_rows=825, reference_values_accessed=False,
        files={p.name: digest(p) for p in sorted(out.iterdir()) if p.is_file()}))
    prediction_seal(out)
    print("Sealed 330 planned POS rows and 495 support-sensitivity rows", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("predict", "evaluate"))
    parser.add_argument("--output", type=Path, default=DEFAULT)
    opts = parser.parse_args()
    out = opts.output.resolve()
    require(out.parent == OUTPUTS and out.name.startswith(DEFAULT.name),
            "Use a fresh V2-03 output directory under the project outputs")
    require(git("branch", "--show-current").strip() == "experiment/colour-grouping", "Wrong branch")
    if opts.phase == "predict":
        predict(out)
    else:
        from src.v2_03_evaluate import evaluate
        evaluate(out)


if __name__ == "__main__":
    main()
