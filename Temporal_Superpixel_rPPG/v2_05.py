"""Run the single-pair V2.05 frozen POS transfer."""

import argparse
from collections import Counter
from contextlib import ExitStack, closing
from hashlib import sha256
import os
import platform
import shutil
import subprocess
import sys
from time import perf_counter

import cv2
import numpy as np
import scipy

from src import colour_grouping as grouping
from src.candidate_signals import Settings
from src.face_roi_baseline import roi_observation
from src.pulsatility import Config
import src.signal_fusion  # Load the Face POS dependency before the data-open audit.
from src.spatial_rgb import SEGMENTATION, extract_frame
from src.tracklet_spectra import GRID, extract as extract_trace
from src.v2_03_pos import ProjectionPOS, analyze
from src.v2_03_synthetic import synthetic
from v2_01 import (CLOCK_FIELDS, OUTPUTS, PROJECT, REGRESSION, WINDOW_KEY, WORKSPACE,
                   digest, key, project_relative, read_boundary, read_json, read_table,
                   require, unique, verify, write_json, write_table)
from v2_02 import AREA, BACKEND, GEOMETRY, check_boundary, git, sequential_video_frames
from v2_02_transfer import FACE, INVENTORY, REFERENCE_POLICY, open_worker
from v2_03 import archived, normalize


RECORDING = "subject_02_placeholder"
PAIR = WORKSPACE / "datasets" / "UBFC_new" / RECORDING
VIDEO = PAIR / "vid.avi"
REFERENCE = PAIR / "ground_truth.txt"
OUT = OUTPUTS / "v2_05_frozen_pos_transfer"
INITIAL = OUT.with_name(OUT.name + "_initial")
V203 = OUTPUTS / "v2_03_pos_analysis"
V204 = OUTPUTS / "v2_04_pos_peak_selection"
V202_CONFIG = OUTPUTS / "v2_02_tracking_free_transfer/frozen_config.json"
PROMPT = WORKSPACE / "stagesV2/V2_05_frozen_POS_transfer.md"
HISTORICAL_POS = V203 / "synthetic_predictions.csv"
CONFIG_INPUTS = (INVENTORY, V202_CONFIG, V203 / "frozen_config.json", FACE, REFERENCE_POLICY,
                 V204 / "s0_replay_receipt.json", HISTORICAL_POS)
FROZEN_CODE = {p for p in (PROJECT / "src").glob("*.py") if not p.name.startswith("v2_04_")}
FROZEN_CODE.update(PROJECT / name for name in (
    "v2_01.py", "v2_02.py", "v2_02_transfer.py", "v2_02_evaluate.py", "v2_03.py",
    "stage14_1e_evaluate.py", "stage14_1d_audit.py"))
CODE = FROZEN_CODE | {PROMPT, PROJECT / "v2_05.py",
                      PROJECT / "v2_05_evaluate.py", PROJECT / "tests/test_v2_05.py"}
VARIANTS = {(v, b, w) for v in ("P0", "P1", "P1_native", "P0_matched", "P1_matched")
            for b, weights in grouping.VARIANTS.items() for w in weights}
VARIANTS |= {("frozen_CHROM", "G2", "bounded"), ("frozen_Face_POS", "Face ROI", "single")}
RATE_KEY = (*WINDOW_KEY, "variant", "branch", "weighting")
CACHE_FILES = ("spatial_cache.npz", "face_cache.npz", "input_provenance.json")
LIMITS = dict(frame_decodes=1, prefix_frames=30, extraction_seconds=3600, disk_reserve_bytes=128 * 1024**2)
SCREEN = dict(minimum_joint=3, maximum_matched_mae_bpm=5.0, require_mae_at_most_p0=True,
              preserve_prediction_count=True, preserve_within_5_planned_count=True,
              preserve_historical_synthetic_outcomes=True)


def archive_match(path, commit):
    require(normalize(path.read_bytes()) == normalize(archived(path, commit)),
            f"Frozen Git content differs: {project_relative(path)}")


def verify_archive():
    for path in sorted(FROZEN_CODE):
        archive_match(path, "c8cb0cd")
    for path in CONFIG_INPUTS:
        revision = "f73be88" if path.parent == V204 else "c8cb0cd"
        archive_match(path, revision)
    replay = read_json(V204 / "s0_replay_receipt.json")
    require(replay["passed"] and sum(r["rates"] for r in replay["recordings"]) == 33,
            "Historical P1 replay receipt failed")
    return replay


def pair_preflight():
    """Fingerprint the selected files as opaque byte streams."""
    rows = [row for row in read_table(INVENTORY) if row["recording_id"] == RECORDING]
    require(len(rows) == 1 and rows[0]["structural_pass"] == "True", "Archived intake row unavailable")
    intake = rows[0]
    for path, kind in ((VIDEO, "video"), (REFERENCE, "reference")):
        require(path.resolve() == path and path.is_file() and
                path.stat().st_size == int(intake[f"{kind}_bytes"]),
                f"Selected {kind} path or size differs from intake")
        verify({path: intake[f"{kind}_sha256"]})
    return intake


def plan_windows(clock, fps, config):
    from src.pulsatility import plan_windows as window_plan

    grouping.verify_clock(clock, fps, len(clock))
    windows, tails = [], {}
    for grid, anchor in (("primary", 0.), ("secondary", 1.)):
        chosen, excluded, timing = window_plan(np.arange(len(clock)), *clock.T,
                                                Config(**config["spectral"]), anchor_seconds=anchor)
        require(all(row["reason"] == "incomplete_timeline" for row in excluded),
                f"Complete {grid} window has incompatible membership")
        for w in chosen:
            require(w.first_frame == np.searchsorted(clock[:, 0], w.start) and
                    w.stop_frame == np.searchsorted(clock[:, 0], w.end), "Half-open decoder membership differs")
            windows.append(dict(recording=RECORDING, grid=grid, window_index=w.index,
                                start_seconds=w.start, end_seconds=w.end, first_frame=w.first_frame,
                                last_frame=w.stop_frame - 1, fps=fps,
                                first_decoder_seconds=float(clock[w.first_frame, 0]),
                                last_decoder_seconds=float(clock[w.stop_frame - 1, 0]),
                                decoder_origin_seconds=float(clock[0, 0])))
        tails[grid] = excluded
    require(windows, "No complete windows on the native timeline")
    return dict(windows=windows, excluded_tails=tails, clock=timing)


def extract(video, intake, face_config, out):
    expected, fps = int(intake["frame_count"]), float(intake["fps"])
    frames, clock, face = [], [], []
    timing = Counter()
    start = perf_counter()
    with ExitStack() as stack:
        worker, failure = open_worker(stack, face_config)
        require(worker is not None, f"Frozen Haar worker unavailable: {failure}")
        source = stack.enter_context(closing(sequential_video_frames(video, BACKEND, expected_count=expected)))
        for index in range(expected):
            require(perf_counter() - start < LIMITS["extraction_seconds"], "Extraction time limit exceeded")
            tick = perf_counter()
            image, info = next(source)
            timing["decode_seconds"] += perf_counter() - tick
            require((info["frame_index"], info["frame_count_metadata"], info["fps_metadata"],
                     info["decoder_backend"], image.shape[:2]) ==
                    (index, expected, fps, intake["backend"], GEOMETRY), f"Intake/video mismatch at frame {index}")
            clock.append([info[field] for field in CLOCK_FIELDS])
            tick = perf_counter()
            _, area, rgb, error = extract_frame(image)
            frames.append((rgb, area))
            timing["spatial_seconds"] += perf_counter() - tick
            timing["max_rgb_conservation_error"] = max(timing["max_rgb_conservation_error"], error)
            tick = perf_counter()
            boxes, _ = worker.detect(image, index)
            face.append(info | roi_observation(image, boxes))
            timing["haar_seconds"] += perf_counter() - tick
            if index + 1 == LIMITS["prefix_frames"]:
                grouping.verify_clock(np.asarray(clock), fps, index + 1)
                elapsed = perf_counter() - start
                estimate = elapsed * expected / (index + 1)
                storage = int(sum(rgb.nbytes + area.nbytes for rgb, area in frames) * expected / (index + 1))
                free = shutil.disk_usage(out).free
                write_json(out / "prefix_timing.json", dict(frames=index + 1, elapsed_seconds=elapsed,
                           estimated_total_seconds=estimate, estimated_spatial_bytes=storage,
                           free_disk_bytes=free, duplicate_prefix_frames=0,
                           max_rgb_conservation_error=timing["max_rgb_conservation_error"],
                           detector_identity=worker.identity, face_roi_status=dict(Counter(
                               row["roi_status"] for row in face))))
                print(f"Prefix checked at {elapsed:.2f} s. Full extraction estimate {estimate:.0f} s.", flush=True)
                require(estimate < LIMITS["extraction_seconds"] and
                        free > storage + LIMITS["disk_reserve_bytes"], "Prefix estimate exceeds resource limits")
            if (index + 1) % 150 == 0:
                print(f"Extracted {index + 1}/{expected} frames.", flush=True)
        require(next(source, None) is None, "Extra decoded frames beyond intake")
    return frames, np.asarray(clock), face, dict(timing) | dict(
        extraction_seconds=perf_counter() - start, decoder=BACKEND, decoded_frames=expected,
        header_frames=expected, skipped_frames=0, detector_identity=worker.identity,
        face_roi_status=dict(Counter(r["roi_status"] for r in face)))


def save_cache(out, frames, clock, face, provenance, config_sha):
    np.savez_compressed(out / CACHE_FILES[0], clock=clock, geometry=GEOMETRY,
                        offsets=np.r_[0, np.cumsum([len(a) for _, a in frames])],
                        area=np.concatenate([a for _, a in frames]),
                        rgb=np.concatenate([r for r, _ in frames]))
    np.savez_compressed(out / CACHE_FILES[1], frame_index=np.arange(len(clock)),
                        status=np.array([r["roi_status"] for r in face], dtype=str),
                        rgb=np.asarray([[r[f"mean_{c}"] for c in "rgb"] for r in face], dtype=float))
    write_json(out / "extraction_checkpoint.json", dict(
        state="complete", frame_count=len(clock), geometry=list(GEOMETRY),
        input_sha256=provenance["video_sha256"], config_sha256=config_sha,
        clock_sha256=sha256(clock.tobytes()).hexdigest(),
        files={name: digest(out / name) for name in CACHE_FILES},
        resume_policy="Only exact complete checkpoints are eligible; partial extraction is never resumed"))


def load_cache(out, provenance, config_sha):
    checkpoint = read_json(out / "extraction_checkpoint.json")
    count, fps = provenance["intake_count"], provenance["intake_fps"]
    require(checkpoint["state"] == "complete" and checkpoint["geometry"] == list(GEOMETRY)
            and checkpoint["frame_count"] == count and checkpoint["config_sha256"] == config_sha
            and checkpoint["input_sha256"] == provenance["video_sha256"]
            and checkpoint["files"].keys() == set(CACHE_FILES), "Extraction checkpoint identity differs")
    verify({out / name: token for name, token in checkpoint["files"].items()})
    with np.load(out / CACHE_FILES[0], allow_pickle=False) as cache:
        clock, offsets, rgb, area = (cache[field] for field in ("clock", "offsets", "rgb", "area"))
        require(tuple(cache["geometry"]) == GEOMETRY and offsets.shape == (count + 1,) and
                offsets[0] == 0 and offsets[-1] == len(area) and (np.diff(offsets) > 0).all() and
                rgb.shape == (len(area), 3) and rgb.dtype == np.float64 and
                np.isfinite(rgb).all() and ((rgb >= 0) & (rgb <= 255)).all() and
                (area > 0).all() and (np.add.reduceat(area, offsets[:-1]) == AREA).all(),
                "Spatial cache geometry, shape, or area conservation failed")
    grouping.verify_clock(clock, fps, count)
    require(sha256(clock.tobytes()).hexdigest() == checkpoint["clock_sha256"], "Clock digest differs")
    with np.load(out / CACHE_FILES[1], allow_pickle=False) as cache:
        require(np.array_equal(cache["frame_index"], np.arange(count)) and
                cache["status"].shape == (count,) and cache["rgb"].shape == (count, 3),
                "Face cache membership differs")
        face = [dict(frame_index=i, roi_status=status) | dict(zip(CLOCK_FIELDS, clock[i], strict=True)) |
                {f"mean_{c}": v for c, v in zip("rgb", colour, strict=True)}
                for i, (status, colour) in enumerate(zip(cache["status"], cache["rgb"], strict=True))]
    frames = [(rgb[a:b], area[a:b]) for a, b in zip(offsets[:-1], offsets[1:], strict=True)]
    return frames, clock, face


def check_population(windows, rates):
    expected = {key(w) + variant for w in windows for variant in VARIANTS}
    require(set(unique(rates, RATE_KEY)) == expected, "Exact prediction key population differs")
    require(all(r["predicted_bpm"] is not None or r.get("reason") for r in rates),
            "Missing prediction has no reason")


def compute(windows, clock, traces, config, face, face_config):
    from src.face_roi_baseline import extract_candidates, score_window
    from src.heart_rate import estimate
    from src.pulsatility import Window

    settings, spectral = Settings(**config["candidate"]), Config(**config["spectral"])
    analysis, arrays = analyze(windows, clock, traces, settings, spectral)
    frozen, features, spectra, pulse = grouping.predict_windows(
        windows, clock, traces, config["candidate"], config["spectral"])
    baseline = unique([r | {"variant": "P0"} for r in frozen if r["method"] == "pos"], RATE_KEY)
    ordinals = {key(w): i for i, w in enumerate(windows)}
    groups = analysis["groups"]
    for row in groups:
        b, v, g = (row[f] for f in ("branch", "variant", "group"))
        tag = f"w{ordinals[key(row)]}_{b}_{v}_g{g}"
        row["spectrum_key"] = tag if tag in arrays else None
        row["trace_key"] = f"{b}_{g}_pos" if v == "P0" else f"{b}_{g}_P1_pos"
    for row in analysis["predictions"]:
        if row["variant"] == "P0":
            reference = baseline[key(row, RATE_KEY)]
            for field in ("predicted_bpm", "reason", "top_bpm", "group_weights"):
                require(row.get(field) == reference.get(field), f"Frozen P0 differs in {field}")
        row.update(method="pos", duration=20)
        b, v, w = (row[f] for f in ("branch", "variant", "weighting"))
        tag = f"w{ordinals[key(row)]}_{b}_{v}_{w}"
        row["spectrum_key"] = tag if tag in arrays else None
    chrom = [r | {"variant": "frozen_CHROM"} for r in frozen
             if (r["method"], r["branch"], r["weighting"]) == ("chrom", "G2", "bounded")]
    chrom_groups = [r | {"variant": "frozen_CHROM", "trace_key": f"G2_{r['group']}_chrom"}
                    for r in features if (r["method"], r["branch"]) == ("chrom", "G2")]
    groups.extend(chrom_groups)
    arrays.update({name: data for name, data in spectra.items()
                   if "_G2_chrom_" in name and "_equal_" not in name})
    arrays["grid_hz"] = GRID
    face_settings = Settings(**{k: face_config["stage5"][k] for k in Settings.__dataclass_fields__}
                             | {"fps": spectral.fps})
    face_spectral = Config(**(face_config["stage9"]["spectral_config"] | {"fps": spectral.fps}))
    _, candidates, timing = extract_candidates(face, face_settings)
    require(timing["regular"], "Face ROI clock differs from the video clock")
    face_rows = []
    for i, row in enumerate(windows):
        w = Window(row["window_index"], row["start_seconds"], row["end_seconds"],
                   row["first_frame"], row["last_frame"] + 1)
        scored, waveform, spectrum = score_window(w, face, candidates["pos"], face_spectral,
                                                   face_config["normalization_floor"])
        tag = f"w{i}_face_pos" if spectrum is not None else None
        peak_bpm, spacing = [], None
        if tag:
            arrays[tag] = np.asarray(spectrum)
            arrays[tag + "_waveform"] = waveform
            spacing = float(np.diff(spectrum[0]).min() * 60)
            _, _, peaks = estimate(waveform, face_spectral)
            peak_bpm = [p["frequency_hz"] * 60 for p in peaks[:3]]
        face_rows.append(row | dict(variant="frozen_Face_POS", method="pos", branch="Face ROI",
                                    weighting="single", duration=20, spectrum_key=tag,
                                    trace_key="face_pos", top_bpm=peak_bpm, native_spacing_bpm=spacing,
                                    predicted_bpm=scored["candidate_bpm"], reason=scored["estimate_reason"])
                         | {k: v for k, v in scored.items() if k not in ("candidate_bpm", "estimate_reason")})
    rates = analysis.pop("predictions") + chrom + face_rows
    check_population(windows, rates)
    trace_arrays = {f"{b}_{g}_rgb": rgb[:, g] for b, (rgb, *_) in traces.items()
                    for g in range(rgb.shape[1])}
    for branch, (rgb, *_) in traces.items():
        for group, values in enumerate(np.moveaxis(rgb, 1, 0)):
            trace = extract_trace(ProjectionPOS(settings, filtered=True), np.arange(len(clock)), values, spectral)
            trace_arrays[f"{branch}_{group}_P1_pos"] = trace["pos"][1]
    trace_arrays.update({"face_pos": candidates["pos"].values, **pulse})
    return rates, analysis, arrays, trace_arrays


def validate_seal(out=OUT):
    from v2_02_evaluate import validate_seal as validate_transfer_seal

    seal = validate_transfer_seal(out)
    mandatory = {"registration.json", "frozen_config.json", "extraction_checkpoint.json",
                 "candidate_spectra.npz", "traces.npz", "groups.csv", "synthetic_predictions.csv",
                 "synthetic_receipt.json", "regression_results.txt"}
    require(seal["state"] == "complete" and mandatory <= seal["files"].keys(), "Incomplete V2.05 seal")
    registration = read_json(out / "registration.json")
    require(registration["code"].keys() == {project_relative(p) for p in CODE}, "Code manifest differs")
    verify({WORKSPACE / path: token for path, token in registration["code"].items()})
    receipt = read_json(out / "prediction_access_receipt.json")
    require(set(receipt["reads"]) <= set(receipt["allowed"]) and
            receipt["denied"] == dict.fromkeys(receipt["probes"], 1)
            and receipt["reference_values_accessed"] is False, "Prediction access receipt failed")
    return seal


def recover_extraction(out, provenance, config_sha):
    from v2_02_evaluate import validate_seal as validate_transfer_seal

    validate_transfer_seal(INITIAL)
    prior = read_json(INITIAL / "registration.json")
    current = read_json(out / "registration.json")
    driver = project_relative(PROJECT / "v2_05.py")
    require(prior["code"].keys() == current["code"].keys() and
            {k: v for k, v in prior["code"].items() if k != driver} ==
            {k: v for k, v in current["code"].items() if k != driver},
            "Frozen algorithms or evaluation code differ from the initial run")
    verify({INITIAL / "recorded_v2_05_source.py": prior["code"][driver]})
    require(read_json(INITIAL / "input_provenance.json") == provenance and
            digest(INITIAL / "frozen_config.json") == config_sha, "Recovered input or configuration differs")
    receipt = read_json(INITIAL / "prediction_access_receipt.json")
    incidental = "Temporal_Superpixel_rPPG/src/__pycache__/signal_fusion.cpython-313.pyc"
    require(receipt["denied"] == (dict.fromkeys(receipt["probes"], 1) | {incidental: 1}) and
            set(receipt["reads"]) <= set(receipt["allowed"]) and not receipt["reference_values_accessed"] and
            receipt["decode_calls"] == 1, "Unexpected read or denial in initial run")
    load_cache(INITIAL, provenance, config_sha)
    for name in (*CACHE_FILES[:2], "extraction_checkpoint.json", "prefix_timing.json", "timings.json"):
        shutil.copyfile(INITIAL / name, out / name)


def confirm_recovery(out):
    names = ("predictions.csv", "planned_windows.json", "groups.csv", "nuisance.csv", "dependence.csv",
             "contributions.csv", "group_centres.csv", "candidate_spectra.npz", "traces.npz")
    exact = {name: digest(INITIAL / name) for name in names}
    verify({out / name: token for name, token in exact.items()})
    write_json(out / "recovery_receipt.json", dict(
        initial_directory=project_relative(INITIAL),
        initial_prediction_seal_sha256=digest(INITIAL / "prediction_freeze.json"),
        initial_access_receipt_sha256=digest(INITIAL / "prediction_access_receipt.json"),
        initial_driver_sha256=digest(INITIAL / "recorded_v2_05_source.py"),
        reason="A denied lazy bytecode open prevented strict access receipt validation. "
               "Preloading the exact frozen module keeps import lookup outside the data guard.",
        initial_receipt=read_json(INITIAL / "prediction_access_receipt.json")["denied"],
        source_checkpoint_sha256=digest(INITIAL / "extraction_checkpoint.json"),
        exact_replayed_outputs=exact, additional_video_decodes=0))


def predict(recover=False):
    require(git("branch", "--show-current").strip() == "experiment/colour-grouping", "Wrong branch")
    require(all(os.environ.get(k) == "1" for k in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS")),
            "Use the historical one-thread BLAS and OpenMP settings")
    cv2.setNumThreads(12)
    replay = verify_archive()
    intake = pair_preflight()
    fps = float(intake["fps"])
    settings = read_json(V203 / "frozen_config.json")
    spatial = read_json(V202_CONFIG)
    require(all(settings[k] == v for k, v in spatial.items() if k in settings)
            and spatial["spatial_segmentation"] == SEGMENTATION, "Frozen V2.02/V2.03 configuration differs")
    config = settings | dict(candidate=settings["candidate"] | {"fps": fps},
                             spectral=settings["spectral"] | {"fps": fps}, screen=SCREEN,
                             spatial_segmentation=SEGMENTATION, backend=BACKEND, connectivity=4,
                             grid_anchors_seconds={"primary": 0, "secondary": 1})
    face_config = read_json(FACE)
    allowed = CODE | {VIDEO, HISTORICAL_POS}
    source_receipt = {project_relative(p): digest(p) for p in CONFIG_INPUTS}
    provenance = dict(source_commit=git("rev-parse", "HEAD").strip(),
                      video=project_relative(VIDEO), video_sha256=intake["video_sha256"],
                      video_bytes=int(intake["video_bytes"]), reference=project_relative(REFERENCE),
                      reference_sha256=intake["reference_sha256"], reference_bytes=int(intake["reference_bytes"]),
                      intake_count=int(intake["frame_count"]), intake_fps=fps,
                      authorization="User confirmed this exact pair was officially sourced and authorized for academic use",
                      provider="https://sites.google.com/view/ybenezeth/ubfcrppg",
                      subject_session_identity="unverified", physical_synchronization="unverified",
                      reference_fingerprint_only_before_prediction=True, input_metadata_sha256=source_receipt)
    registration = dict(code={project_relative(p): digest(p) for p in sorted(CODE)},
                        source_commit=provenance["source_commit"], variants=[list(v) for v in sorted(VARIANTS)],
                        limits=LIMITS, screen=SCREEN, allowlist=sorted(project_relative(p) for p in allowed),
                        recover_completed_extraction=recover,
                        command=sys.argv, window_policy="Complete native half-open 20 s windows, 10 s stride",
                        reference_policy="Archived Stage 14.1E; spectral primary; both beat polarities and reported HR sensitivities",
                        candidate_oracle_tolerance_bpm=5)
    if OUT.exists():
        require(not (OUT / "prediction_freeze.json").exists(), "Prediction seal already exists")
        require(read_json(OUT / "input_provenance.json") == provenance and
                read_json(OUT / "registration.json") == registration and
                read_json(OUT / "frozen_config.json") == config, "Existing directory provenance differs")
        require((OUT / "extraction_checkpoint.json").is_file(), "Incomplete extraction checkpoint cannot be resumed")
        resume = True
    else:
        OUT.mkdir()
        resume = False
        write_json(OUT / "input_provenance.json", provenance)
        write_json(OUT / "registration.json", registration)
        write_json(OUT / "frozen_config.json", config)
        write_json(OUT / "historical_p1_replay_receipt.json", replay)
        test_command = [sys.executable, "-B", *REGRESSION]
        tick = perf_counter()
        result = subprocess.run(test_command, cwd=PROJECT, capture_output=True, text=True)
        (OUT / "regression_results.txt").write_text(
            f"{subprocess.list2cmdline(test_command)}\nWall time {perf_counter() - tick:.3f} s\n" +
            result.stdout + result.stderr, encoding="utf-8")
        require(result.returncode == 0, "Regression suite failed")
    config_sha = digest(OUT / "frozen_config.json")
    if recover and not resume:
        recover_extraction(OUT, provenance, config_sha)
    cached = resume or recover
    probes = (REFERENCE, OUTPUTS / "stage14_1e_04/waveform_reference_targets.csv",
              V203 / "evaluation/per_window_errors.csv")
    with read_boundary(allowed, OUT) as (reads, denied):
        try:
            check_boundary(probes)
            if not resume:
                raw_synthetic = synthetic(OUT, settings)
                actual = read_table(OUT / "synthetic_predictions.csv")
                historical = read_table(HISTORICAL_POS)
                require(actual == historical, "Historical V2.03 synthetic row outcomes differ")
                write_json(OUT / "synthetic_receipt.json", raw_synthetic | dict(
                    exact_archived_rows=len(actual), unchanged_outcomes=True,
                    files={name: digest(OUT / name) for name in (
                        "synthetic_predictions.csv", "v2_02_synthetic_replay.csv",
                        "synthetic_results.md", "historical_synthetic_results.md")}))
            else:
                saved_synthetic = read_json(OUT / "synthetic_receipt.json")
                verify({OUT / name: token for name, token in saved_synthetic["files"].items()})
                require(read_table(OUT / "synthetic_predictions.csv") == read_table(HISTORICAL_POS),
                        "Historical synthetic outcomes changed during resume")
            print("Regression and exact historical synthetic replay passed.", flush=True)
            if not cached:
                frames, clock, face, timing = extract(VIDEO, intake, face_config, OUT)
                verify({VIDEO: intake["video_sha256"]})
                save_cache(OUT, frames, clock, face, provenance, config_sha)
                write_json(OUT / "timings.json", timing | dict(
                    python=platform.python_version(), numpy=np.__version__, scipy=scipy.__version__,
                    opencv=cv2.__version__, opencv_threads=cv2.getNumThreads(),
                    openblas_threads=os.environ["OPENBLAS_NUM_THREADS"], omp_threads=os.environ["OMP_NUM_THREADS"]))
            frames, clock, face = load_cache(OUT, provenance, config_sha)
            tick = perf_counter()
            plan = plan_windows(clock, fps, config)
            write_json(OUT / "planned_windows.json", plan)
            windows = plan["windows"]
            centres, calibration, traces = grouping.group_traces(frames, clock, AREA)
            rates, analysis, spectra, trace_arrays = compute(windows, clock[:, 0], traces, config, face, face_config)
            for name, rows in analysis.items():
                write_table(OUT / f"{name}.csv", rows)
            write_table(OUT / "predictions.csv", rates)
            write_table(OUT / "group_centres.csv", [dict(group=i, q_r=r, q_g=g, q_b=b,
                        calibration_frames=calibration) for i, (r, g, b) in enumerate(centres)])
            np.savez_compressed(OUT / "candidate_spectra.npz", **spectra)
            np.savez_compressed(OUT / "traces.npz", clock=clock, **trace_arrays)
            write_json(OUT / "prediction_runtime.json", dict(seconds=perf_counter() - tick, cache_reused=cached,
                       window_counts=dict(Counter(w["grid"] for w in windows))))
            verify({WORKSPACE / path: token for path, token in registration["code"].items()})
        finally:
            write_json(OUT / "prediction_access_receipt.json", dict(
                reads=dict(reads), denied=dict(denied), allowed=registration["allowlist"],
                probes=[project_relative(p) for p in probes], reference_values_accessed=False,
                native_decoder_allowlist=[project_relative(VIDEO)], decode_calls=0 if cached else 1))
    if recover:
        confirm_recovery(OUT)
    write_json(OUT / "prediction_freeze.json", dict(
        state="complete", planned_rates=len(rates), reference_values_accessed=False,
        files={p.name: digest(p) for p in sorted(OUT.iterdir()) if p.is_file()}))
    validate_seal()
    print(f"Sealed {len(rates)} fixed prediction rows.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="phase", required=True)
    prediction = commands.add_parser("predict")
    prediction.add_argument("--confirmed-official-academic-use", action="store_true", required=True)
    prediction.add_argument("--recover-completed-extraction", action="store_true")
    commands.add_parser("evaluate")
    commands.add_parser("reference-worker", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.phase == "predict":
        predict(args.recover_completed_extraction)
    else:
        from v2_05_evaluate import evaluate, reference_worker
        (evaluate if args.phase == "evaluate" else reference_worker)()


if __name__ == "__main__":
    main()
