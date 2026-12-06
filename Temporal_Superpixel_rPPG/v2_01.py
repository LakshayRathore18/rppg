"""Prepare, seal and evaluate the bounded V2.01 cache-only experiment."""

import argparse
from collections import Counter
from contextlib import contextmanager
import csv
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter

import numpy as np

from src import colour_grouping as grouping
from src.colour_grouping import WINDOW_KEY, require
from src.label_storage import iter_label_maps
from src.pulsatility import Config, plan_windows
from src.tracklet_spectra import EDGE_TRIM, GRID, MIN_COVERAGE, MIN_IDS, MIN_OBSERVED


PROJECT = Path(__file__).resolve().parent
WORKSPACE = PROJECT.parent
OUTPUTS = PROJECT / "outputs"
HISTORICAL = OUTPUTS / "stage13_6_verified"
PILOT = OUTPUTS / "stage14_1b"
LOCAL = OUTPUTS / "stage12/12b_20261203/recording_02"
REFERENCE = OUTPUTS / "stage14_1e_04"
PROMPT = WORKSPACE / "stagesV2/V2_01_colour_grouped_superpixels.md"
CODE = [PROJECT / name for name in (
    "v2_01.py", "src/colour_grouping.py", "src/v2_01_evaluation.py", "src/v2_01_synthetic.py",
    "tests/test_colour_grouping.py", "src/candidate_signals.py", "src/recovery.py",
    "src/tracklet_spectra.py", "src/pulsatility.py", "src/rgb_extraction.py",
    "src/label_storage.py", "src/stage13_6_prediction.py",
)]
CLOCK_FIELDS = ("decoder_timestamp_seconds", "nominal_timestamp_seconds")
N_WINDOWS = {("original_recording", "primary"): 3, ("recording_02", "primary"): 5,
             ("recording_02", "secondary"): 5, ("subject_04_placeholder", "primary"): 5,
             ("subject_04_placeholder", "secondary"): 5}
GEOMETRY = (480, 640)
RUNTIME_DIR = Path(sys.prefix).resolve()
REGRESSION = ("-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py")


def key(row, fields=WINDOW_KEY):
    return tuple(row[name] for name in fields)


def unique(rows, fields):
    index = {}
    for row in rows:
        identity = key(row, fields)
        require(identity not in index, f"Duplicate exact join key: {identity}")
        index[identity] = row
    return index


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def project_relative(path):
    return path.relative_to(WORKSPACE).as_posix()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def read_table(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", newline="", encoding="utf-8-sig") as stream:
        return list(csv.DictReader(stream))


def write_table(path, rows):
    fields = list(dict.fromkeys(field for row in rows for field in row))
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: json.dumps(value, allow_nan=False) if isinstance(value, (list, dict)) else value
                             for field, value in row.items()})


def verify(paths):
    for path, expected in paths.items():
        require(path.is_file(), f"Missing sealed input: {path}")
        require(digest(path) == expected, f"SHA-256 mismatch: {path}")


@contextmanager
def read_boundary(allowed, output):
    """Enforce an exact data allowlist for workspace opens in this phase."""
    active = True
    reads, denied = Counter(), Counter()

    def audit(event, args):
        if not active or event != "open" or isinstance(args[0], int):
            return
        path = Path(args[0]).resolve()
        writing = bool((args[2] or 0) & 3)
        if path.is_relative_to(output):
            return
        if path in allowed and not writing:
            reads[project_relative(path)] += 1
        elif path.is_relative_to(WORKSPACE) and not (
            RUNTIME_DIR != WORKSPACE and path.is_relative_to(RUNTIME_DIR) and not writing
        ):
            denied[project_relative(path)] += 1
            raise PermissionError(f"Workspace open outside V2.01 allowlist: {path}")

    sys.addaudithook(audit)
    try:
        yield reads, denied
    finally:
        active = False


def sealed_inputs(allowlist):
    historical_seal = HISTORICAL / "prediction_freeze.json"
    pilot_seal = PILOT / "prediction_freeze.json"
    manifest = HISTORICAL / "input_manifest.json"
    historical_config = HISTORICAL / "frozen_config.json"
    registration = HISTORICAL / "preregistration.json"
    checkpoint_file = PILOT / "extraction_checkpoint.json"
    pilot_manifest = PILOT / "recording_manifest.json"
    pilot_config = PILOT / "tracklet_config.json"
    metadata = {historical_seal, pilot_seal, manifest, historical_config, registration,
                checkpoint_file, pilot_manifest, pilot_config}
    allowlist.update(metadata)
    verify({historical_seal: "10972405c624cd2b661d893047d6c40bf5cca6768f0d0d95f999d61df46b6d7f",
            pilot_seal: "7afd71e885376e045f2a5ff94c9494e1ccb957d91c91c3fb8939c8737fc1302e"})
    baseline, supplement = read_json(historical_seal), read_json(pilot_seal)
    verify({registration: baseline["registration"][project_relative(registration)],
            checkpoint_file: supplement["extraction_checkpoint_sha256"],
            pilot_manifest: supplement["files"][pilot_manifest.name],
            pilot_config: supplement["files"][pilot_config.name]})
    prior = read_json(registration)["prerequisites"]
    verify({p: prior[project_relative(p)] for p in (manifest, historical_config)})
    historical, checkpoint = read_json(historical_config), read_json(checkpoint_file)
    pilot = read_json(pilot_manifest)["recording"]
    require((pilot["height"], pilot["width"]) == GEOMETRY and checkpoint["directory"] == "extraction"
            and checkpoint["manifest_sha256"] == supplement["files"][pilot_manifest.name]
            and checkpoint["results"]["frames"] == pilot["frame_count"], "Pilot geometry/checkpoint mismatch")
    pilot_windows = [
        dict(recording=pilot["recording_id"], grid=grid, window_index=w["index"],
             start_seconds=w["start"], end_seconds=w["end"], first_frame=w["first_frame"],
             last_frame=w["stop_frame"] - 1, fps=pilot["fps"])
        for grid, plan in checkpoint["plans"].items() for w in plan["windows"]
    ]
    windows = historical["windows"] + pilot_windows
    require(Counter((w["recording"], w["grid"]) for w in windows) == N_WINDOWS and
            len(unique(windows, WINDOW_KEY)) == 23, "Historical schedule does not contain the 23 planned windows")
    paths = {
        "original_recording": (OUTPUTS / "stage4/rgb_observations.csv.gz",
                               HISTORICAL / "prediction/original_recording/clock.npz",
                               OUTPUTS / "stage3/label_maps", 1368),
        "recording_02": (LOCAL / "extraction_01/rgb.csv.gz", LOCAL / "extraction_01/frame_provenance.csv",
                         LOCAL / "extraction_01/label_maps", 2050),
        "subject_04_placeholder": (PILOT / "extraction/rgb.csv.gz", PILOT / "extraction/frame_provenance.csv",
                                   PILOT / "extraction/label_maps", pilot["frame_count"]),
    }
    recorded = read_json(manifest) | baseline["files"] | {
        project_relative(PILOT / name): value for name, value in checkpoint["files"].items()
    }
    expected = {}
    for rgb, clock, maps, _ in paths.values():
        label_manifest = maps / "manifest.json"
        allowlist.update((rgb, clock, label_manifest))
        for path in (rgb, clock, label_manifest):
            require(project_relative(path) in recorded, f"Missing prior digest for {path}")
            expected[path] = recorded[project_relative(path)]
        verify({label_manifest: expected[label_manifest]})
        for entry in read_json(label_manifest)["chunks"]:
            path = maps / entry["filename"]
            require(path.parent == maps and path.suffix == ".npz" and
                    recorded.get(project_relative(path)) == entry["file_sha256"],
                    f"Unexpected label chunk or digest mismatch: {path}")
            expected[path] = entry["file_sha256"]
            allowlist.add(path)
    verify(expected)
    settings = read_json(pilot_config)
    require(all(historical[k] == settings[k] for k in ("candidate", "spectral", "f1")),
            "Pilot and historical T20 configurations differ")
    return paths, windows, historical, expected | {p: digest(p) for p in sorted(metadata)}


def read_clock(path, expected_frames, fps):
    if path.suffix == ".npz":
        with np.load(path, allow_pickle=False) as data:
            clock = data["times"]
    else:
        records = read_table(path)
        require(all(int(r["frame_index"]) == idx and float(r["fps_metadata"]) == fps
                    and int(r["frame_count_metadata"]) == expected_frames for idx, r in enumerate(records)),
                f"Native frame index/FPS mismatch: {path}")
        clock = np.array([[float(r[field]) for field in CLOCK_FIELDS] for r in records])
    grouping.verify_clock(clock, fps, expected_frames)
    return clock


def verify_plan(local, clock, settings):
    fps = local[0]["fps"]
    config = Config(**(settings | {"fps": fps}))
    for grid in sorted({w["grid"] for w in local}):
        windows, _, _ = plan_windows(np.arange(len(clock)), *clock.T, config,
                                     anchor_seconds={"primary": 0, "secondary": 1}[grid])
        expected = [(w.index, w.start, w.end, w.first_frame, w.stop_frame - 1) for w in windows]
        fields = WINDOW_KEY[2:]
        require(expected == [key(w, fields) for w in local if w["grid"] == grid],
                f"Frozen complete-window plan mismatch: {local[0]['recording']} {grid}")


def summary_rows(recording, traces, native_area):
    rows = []
    for branch, (rgb, area, effective, valid, excluded) in traces.items():
        for group in range(rgb.shape[1]):
            supported = np.isfinite(rgb[:, group]).all(axis=1)
            consecutive = supported[1:] & supported[:-1]
            delta_area = np.abs(np.diff(area[:, group])) / native_area
            delta_rgb = np.linalg.norm(np.diff(rgb[:, group], axis=0), axis=1)[consecutive]
            rows.append(dict(recording=recording, branch=branch, group=group, planned_frames=len(valid),
                             supported_frames=int(supported.sum()), missing_frames=int((~supported).sum()),
                             low_mass_frames=int((area[:, group] < grouping.MIN_GROUP_AREA * native_area).sum()),
                             low_valid_area_frames=int((valid < grouping.MIN_FRAME_AREA).sum()),
                             min_valid_area_fraction=float(valid.min()), excluded_pixel_frames=int(excluded.sum()),
                             mean_effective_area_pixels=float(area[:, group].mean()),
                             mean_kish_effective_regions=float(effective[:, group].mean()),
                             group_area_jump_p95_fraction=float(np.quantile(delta_area, .95)),
                             rgb_jump_p95=float(np.quantile(delta_rgb, .95)) if len(delta_rgb) else None))
    return rows


def run_tests(out):
    from src.v2_01_synthetic import run_synthetic

    start = perf_counter()
    result = subprocess.run([sys.executable, "-B", *REGRESSION], cwd=PROJECT,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    (out / "regression_results.txt").write_text(result.stdout, encoding="utf-8")
    require(result.returncode == 0, "Regression failed. See regression_results.txt")
    print(result.stdout.rstrip(), flush=True)
    cases = run_synthetic(out)
    return dict(seconds=perf_counter() - start, synthetic_cases=cases, regression_command=list(REGRESSION))


def predict(out):
    out.mkdir(parents=False, exist_ok=False)
    start = perf_counter()
    tests = run_tests(out)
    allowed = set(CODE) | {PROMPT}
    predictions, features, centres, support, recordings = [], [], [], [], {}
    with read_boundary(allowed, out) as (reads, denied):
        try:
            paths, windows, historical, inputs = sealed_inputs(allowed)
            config = {k: historical[k] for k in ("candidate", "spectral", "f1")}
            config.update(calibration_seconds=grouping.CALIBRATION_SECONDS, prototype_count=grouping.CENTRE_COUNT,
                          iterations=grouping.FIT_ITERATIONS, tolerance=grouping.FIT_TOLERANCE,
                          soft_sigma=grouping.SIGMA, variants=grouping.VARIANTS,
                          minimum_frame_area_fraction=grouping.MIN_FRAME_AREA,
                          minimum_group_area_fraction=grouping.MIN_GROUP_AREA,
                          minimum_observed_interior=MIN_OBSERVED, minimum_target_exposure=MIN_COVERAGE,
                          minimum_contributors=MIN_IDS, edge_trim_samples=EDGE_TRIM, common_grid_hz=GRID.tolist(),
                          calibrator="deterministic area-weighted Lloyd on RGB/sum(RGB)",
                          full_anchor_requires_all_rgb=True, calibration_reused_in_prediction=True)
            write_json(out / "frozen_config.json", config)
            write_json(out / "planned_windows.json", windows)
            write_json(out / "input_digests.json", {project_relative(p): v for p, v in sorted(inputs.items())})
            write_json(out / "registration.json", dict(
                code={project_relative(p): digest(p) for p in sorted(set(CODE) | {PROMPT})},
                tests=tests, prediction_allowlist=sorted(project_relative(p) for p in allowed),
                config_sha256=digest(out / "frozen_config.json"), windows_sha256=digest(out / "planned_windows.json")))
            for recording, (rgb_path, clock_path, maps_path, frames) in paths.items():
                print(f"Validating partition and predicting {recording}", flush=True)
                started = perf_counter()
                local = [w for w in windows if w["recording"] == recording]
                clock = read_clock(clock_path, frames, local[0]["fps"])
                verify_plan(local, clock, config["spectral"])
                require(tuple(read_json(maps_path / "manifest.json")["map_shape"]) == GEOMETRY,
                        f"Native map geometry mismatch: {recording}")
                area = int(np.prod(GEOMETRY))
                observations = grouping.read_frames(rgb_path, clock, area, iter_label_maps(maps_path))
                prototypes, calibration, traces = grouping.group_traces(observations, clock, area)
                centres.extend(dict(recording=recording, group=i, q_r=r, q_g=g, q_b=b,
                                    calibration_frames=calibration, actual_count=len(prototypes))
                               for i, (r, g, b) in enumerate(prototypes))
                support.extend(summary_rows(recording, traces, area))
                rates, detail, spectra, pulse = grouping.predict_windows(local, clock[:, 0], traces,
                                                                           config["candidate"], config["spectral"])
                predictions.extend(rates)
                features.extend(detail)
                frame_data = {f"{branch}_{name}": values for branch, arrays in traces.items()
                              for name, values in zip(("rgb", "area", "kish", "valid", "excluded"), arrays, strict=True)}
                np.savez_compressed(out / f"{recording}_traces.npz", clock=clock, **frame_data, **pulse)
                np.savez_compressed(out / f"{recording}_spectra.npz", **spectra)
                recordings[recording] = dict(frames=frames, fps=local[0]["fps"],
                                             calibration_frames=calibration, prototypes=len(prototypes),
                                             seconds=perf_counter() - started)
            require(len(predictions) == 230 and len(unique(predictions,
                    (*WINDOW_KEY, "branch", "weighting", "method"))) == 230, "Missing planned predictions")
            write_table(out / "group_centres.csv", centres)
            write_table(out / "group_support_summary.csv", support)
            write_table(out / "predictions.csv", predictions)
            write_table(out / "candidate_spectra_index.csv", features)
            verify(inputs)
        except Exception as exc:
            write_json(out / "prediction_failure.json", {"error": f"{type(exc).__name__}: {exc}"})
            raise
        finally:
            write_json(out / "prediction_access_receipt.json", dict(reads=dict(sorted(reads.items())),
                       denied=dict(sorted(denied.items())), allowed=sorted(project_relative(p) for p in allowed),
                       references_opened=False, decoder_calls=0))
    write_json(out / "prediction_runtime.json", dict(seconds=perf_counter() - start,
               recordings=recordings, python=sys.version, numpy=np.__version__))
    sealed = {p.name: digest(p) for p in sorted(out.iterdir()) if p.is_file()}
    write_json(out / "prediction_freeze.json", {"files": sealed, "predictions": len(predictions),
                                                "reference_values_accessed": False})
    print(f"Sealed {len(predictions)} planned prediction rows in {out.name}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("predict", "evaluate"))
    parser.add_argument("--output", type=Path, default=OUTPUTS / "v2_01_colour_grouping")
    args = parser.parse_args()
    output = args.output.resolve()
    require(output.parent == OUTPUTS and output.name.startswith("v2_01_colour_grouping"),
            "Use a fresh V2.01 directory directly under project outputs")
    if args.phase == "predict":
        predict(output)
    else:
        from src.v2_01_evaluation import evaluate

        evaluate(output)


if __name__ == "__main__":
    sys.modules["v2_01"] = sys.modules[__name__]
    main()

