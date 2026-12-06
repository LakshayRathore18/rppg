"""Execute the authorized single-pair V2.02 transfer and seal the video-only rates."""

import argparse
from collections import Counter
from contextlib import ExitStack, closing
from hashlib import sha256
from pathlib import Path
import shutil
import sys
from time import perf_counter

import cv2
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from src import colour_grouping as grouping
from src.candidate_signals import Settings
from src.face_roi_baseline import (CASCADE, HaarProcess, extract_candidates, roi_observation, score_window)
from src.pulsatility import Config, Window, plan_windows
from src.spatial_rgb import extract_frame
from src.superpixel_segmentation import boundary_overlay
from v2_01 import (CLOCK_FIELDS, OUTPUTS, PROJECT, WORKSPACE, digest, project_relative, read_boundary,
                   read_json, read_table, require, summary_rows, unique, verify, write_json, write_table)
from v2_02 import (AREA, BACKEND, CODE, GEOMETRY, OUT, archived_text, check_boundary, git,
                  sequential_video_frames)


RECORDING = "subject_01_placeholder"
INVENTORY = OUTPUTS / "stage14_1a/dataset_inventory.csv"
FACE = OUTPUTS / "stage11_amended/stage11_config.json"
REFERENCE_POLICY = OUTPUTS / "stage14_1e_04/frozen_reference_policy.json"
EVALUATOR = PROJECT / "v2_02_evaluate.py"
TRANSFER_CODE = CODE | {Path(__file__).resolve(), EVALUATOR, PROJECT / "stage14_1e_evaluate.py",
                        PROJECT / "stage14_1d_audit.py", PROJECT / "tests/test_spatial_rgb.py", PROJECT / "tests/test_v2_02_transfer.py"}
PHASE_DIR = OUT / "transfer"


def resolve_pair():
    archived_text(INVENTORY)
    historical = [row for row in read_table(INVENTORY) if row["recording_id"] == RECORDING]
    require(len(historical) == 1 and historical[0]["structural_pass"] == "True", "Selected archive row unavailable")
    row = historical[0]
    root = (WORKSPACE / "datasets/UBFC_new").resolve()
    preferred = root / RECORDING
    folders = [preferred] if preferred.is_dir() else sorted(p for p in root.iterdir() if p.is_dir())
    expected_bytes = int(row["video_bytes"])
    matches = []
    for folder in folders:
        video = (folder / "vid.avi").resolve()
        reference = (folder / "ground_truth.txt").resolve()
        if (video.is_relative_to(root) and reference.is_relative_to(root) and video.parent == reference.parent
                and video.is_file() and reference.is_file() and video.stat().st_size == expected_bytes
                and digest(video) == row["video_sha256"]):
            matches.append((video, reference))
    require(len(matches) == 1, "Archived video missing, changed, or ambiguously duplicated")
    video, reference = matches[0]
    require(reference.stat().st_size == int(row["reference_bytes"]) and digest(reference) == row["reference_sha256"],
            "Archived paired reference fingerprint differs")
    return video, reference, row


def planned_windows(clock, fps, config):
    result, tails = [], {}
    grouping.verify_clock(clock, fps, len(clock))
    for grid, anchor in (("primary", 0.), ("secondary", 1.)):
        windows, excluded, timing = plan_windows(np.arange(len(clock)), *clock.T,
                                                 Config(**(config["spectral"] | {"fps": fps})),
                                                 anchor_seconds=anchor)
        require(all(r["reason"] == "incomplete_timeline" for r in excluded),
                f"Complete windows have incompatible native membership: {grid}")
        result.extend(dict(recording=RECORDING, grid=grid, window_index=w.index, start_seconds=w.start,
                           end_seconds=w.end, first_frame=w.first_frame, last_frame=w.stop_frame - 1, fps=fps,
                           first_decoder_seconds=float(clock[w.first_frame, 0]),
                           last_decoder_seconds=float(clock[w.stop_frame-1, 0]),
                           decoder_origin_seconds=float(clock[0, 0])) for w in windows)
        tails[grid] = excluded
    return result, tails, timing


def open_worker(stack, config):
    detector = config["detector"]
    interpreter = WORKSPACE / ".venv/Scripts/python.exe"
    xml = WORKSPACE / ".venv/Lib/site-packages/cv2/data" / CASCADE
    try:
        with ExitStack() as pending:
            worker = pending.enter_context(HaarProcess(interpreter, xml, *GEOMETRY))
            require(all(worker.identity[k] == detector[k] for k in
                        ("xml_sha256", "opencv", "python", "numpy", "threads")), "Frozen Haar worker identity mismatch")
            stack.enter_context(pending.pop_all())
        return worker, None
    except (OSError, RuntimeError, ValueError) as exc:
        return None, f"{type(exc).__name__}: {exc}"


def face_predictions(windows, observations, config, unavailable):
    if unavailable is None:
        settings = Settings(**{k: config["stage5"][k] for k in Settings.__dataclass_fields__} |
                            {"fps": windows[0]["fps"]})
        spectral = Config(**(config["stage9"]["spectral_config"] | {"fps": windows[0]["fps"]}))
        _, candidates, timing = extract_candidates(observations, settings)
        require(timing["regular"], "Face ROI comparator clock disagrees with spatial video clock")
    result = []
    for row in windows:
        window = Window(row["window_index"], row["start_seconds"], row["end_seconds"],
                        row["first_frame"], row["last_frame"] + 1)
        for method in grouping.METHODS:
            rate, reason = None, unavailable
            if unavailable is None:
                scored, _, _ = score_window(window, observations, candidates[method], spectral,
                                             config["normalization_floor"])
                rate, reason = scored["candidate_bpm"], scored["estimate_reason"]
            result.append(row | dict(method=method, branch="Face ROI", weighting="single", duration=20,
                                     predicted_bpm=rate, reason=reason))
    return result


def extract(video, row, config):
    expected = int(row["frame_count"])
    frames, clock, face = [], [], []
    example = worker_error = identity = None
    seconds = Counter()
    start = perf_counter()
    with ExitStack() as stack:
        source = stack.enter_context(closing(
            sequential_video_frames(video, BACKEND, expected_count=expected)))
        worker, worker_error = open_worker(stack, config)
        if worker is not None:
            identity = worker.identity
        prefix_started = perf_counter()
        for index in range(expected):
            tick = perf_counter()
            image, info = next(source)
            seconds["decode_seconds"] += perf_counter() - tick
            require(info["frame_index"] == index and info["frame_count_metadata"] == expected
                    and info["fps_metadata"] == float(row["fps"]) and image.shape[:2] == GEOMETRY
                    and info["decoder_backend"] == row["backend"], f"Intake/video mismatch at {index}")
            clock.append([info[field] for field in CLOCK_FIELDS])
            tick = perf_counter()
            labels, areas, rgb, error = extract_frame(image)
            frames.append((rgb, areas))
            seconds["spatial_extraction_seconds"] += perf_counter() - tick
            seconds["max_rgb_conservation_error"] = max(seconds["max_rgb_conservation_error"], error)
            if index == 0:
                example = image.copy(), labels, rgb, sha256(image.tobytes()).hexdigest()
            if worker is not None:
                tick = perf_counter()
                boxes, _ = worker.detect(image, index)
                face.append(info | roi_observation(image, boxes))
                seconds["face_extraction_seconds"] += perf_counter() - tick
            if index == 29:
                grouping.verify_clock(np.asarray(clock), float(row["fps"]), 30)
                duration = perf_counter() - prefix_started
                total_seconds = duration * expected / 30
                storage = int(sum(a.nbytes + b.nbytes for a, b in frames) * expected / 30) + 8 * 1024**2
                free = shutil.disk_usage(PHASE_DIR).free
                write_json(PHASE_DIR / "prefix_timing.json", dict(
                    frames=30, elapsed_seconds=duration, estimated_total_seconds=total_seconds,
                    estimated_storage_bytes=storage, free_disk_bytes=free))
                print(f"Prefix passed. Estimated full decode and extraction {total_seconds:.1f} s.", flush=True)
                require(free > storage, "Insufficient disk after measured prefix")
            if (index + 1) % 300 == 0:
                print(f"Processed {index + 1}/{expected} sequential frames.", flush=True)
        require(next(source, None) is None, "Decoder exceeded archived frame count")
    return frames, np.asarray(clock), face, example, dict(seconds) | dict(
        sequential_decoded_frames=expected, skipped_frames=0, total_extraction_seconds=perf_counter()-start,
        detector_identity=identity, detector_unavailable=worker_error, face_roi_status=dict(
            Counter(item["roi_status"] for item in face)))


def check_rate_population(windows, rates):
    keys = (*grouping.WINDOW_KEY, "method", "branch", "weighting", "duration")
    variants = grouping.VARIANTS | {"Face ROI": ("single",)}
    expected = {tuple(w[k] for k in grouping.WINDOW_KEY) + (method, branch, weight, 20)
                for w in windows for method in grouping.METHODS
                for branch, weights in variants.items() for weight in weights}
    require(set(unique(rates, keys)) == expected, "Sealed rate plan membership differs")


def export_example(example, centres, spectra):
    image, labels, rgb, image_sha = example
    # Source-image derivatives remain local because redistribution terms were not confirmed.
    local = PHASE_DIR / "participant_images"
    local.mkdir()
    cv2.imwrite(str(local / "native_slic.png"), boundary_overlay(image, labels))
    groups = np.zeros(len(rgb), dtype=int)
    valid = rgb.sum(axis=1) > 0
    groups[valid] = grouping.memberships(rgb[valid], centres, "G2").argmax(axis=1) + 1
    fig, axis = plt.subplots()
    axis.imshow(groups[labels], cmap="tab10", vmin=0, vmax=9)
    axis.set(title="Frame 0 | largest soft membership")
    axis.axis("off")
    fig.savefig(local / "group_memberships.png", dpi=130)
    plt.close(fig)
    write_json(PHASE_DIR / "overlay_provenance.json", dict(frame=0, pixel_sha256=image_sha,
               local_label_sha256=sha256(labels.tobytes()).hexdigest(), overlays_local_only=True))
    fig, axis = plt.subplots(figsize=(8, 4), layout="constrained")
    for name, data in spectra.items():
        if not name.startswith("w0_G2_chrom_g") or name.endswith("_common"):
            continue
        axis.plot(data[0]*60, data[1], label=f"Group {name.rsplit('g', 1)[1]}")
    axis.set(xlabel="Native frequency (BPM)", ylabel="Normalized spectral mass",
             title="Primary [0, 20) s | G2 CHROM candidate spectra", xlim=(42, 210))
    if axis.lines:
        axis.legend(ncol=2)
    fig.savefig(PHASE_DIR / "candidate_spectra.png", dpi=130)
    plt.close(fig)


def run():
    require(git("branch", "--show-current").strip() == "experiment/colour-grouping", "Wrong branch")
    gate = read_json(OUT / "engineering_gate.json")
    require(gate["status"] == "passed", "Engineering gate has not passed")
    verify({OUT / "engineering_equivalence.csv": gate["equivalence_sha256"]})
    original = read_json(OUT / "engineering_provenance.json")
    verify({WORKSPACE / path: token for path, token in original["code"].items()})
    verify({OUT / "frozen_config.json": original["frozen_config_sha256"]})
    PHASE_DIR.mkdir(exist_ok=False)
    video, reference, intake = resolve_pair()
    config = read_json(OUT / "frozen_config.json")
    archived_text(FACE)
    archived_text(REFERENCE_POLICY)
    face_config = read_json(FACE)
    data_provenance = dict(source_commit=git("rev-parse", "HEAD").strip(),
                           authorization="User confirmed official UBFC distribution and authorized academic use",
                           subject_session_identity="unverified", pairing_and_physical_synchrony="unverified",
                           selected_by="Shortest structurally passing unprocessed archived pair",
                           inventory_sha256=digest(INVENTORY), video=project_relative(video),
                           reference=project_relative(reference), video_sha256=intake["video_sha256"],
                           reference_sha256=intake["reference_sha256"], reference_fingerprint_only_before_prediction=True,
                           reference_policy_sha256=digest(REFERENCE_POLICY), face_config_sha256=digest(FACE),
                           engineering_access_sha256=digest(OUT / "prediction_access_receipt.json"),
                           engineering_gate_sha256=digest(OUT / "engineering_gate.json"),
                           config_sha256=digest(OUT / "frozen_config.json"), command=sys.argv,
                           code={project_relative(p): digest(p) for p in sorted(TRANSFER_CODE)})
    write_json(PHASE_DIR / "input_provenance.json", data_provenance)
    allowed = TRANSFER_CODE | {video}
    with read_boundary(allowed, PHASE_DIR) as (reads, denied):
        try:
            check_boundary([reference, OUTPUTS / "stage14_1e_04/reference_window_diagnostics.csv",
                            OUTPUTS / "stage14_1e_04/waveform_reference_targets.csv"])
            frames, clock, face, example, extraction = extract(video, intake, face_config)
            verify({video: intake["video_sha256"]})
            tick = perf_counter()
            windows, tails, timing = planned_windows(clock, float(intake["fps"]), config)
            require(len(windows) == 10, "Archived 68-second recording should support five windows per grid")
            # Ragged per-frame records store implicit local IDs 0..len(areas)-1.
            np.savez_compressed(PHASE_DIR / "spatial_cache.npz", clock=clock, geometry=GEOMETRY,
                                offsets=np.r_[0, np.cumsum([len(a) for _, a in frames])],
                                area=np.concatenate([a for _, a in frames]),
                                rgb=np.concatenate([r for r, _ in frames]))
            np.savez_compressed(PHASE_DIR / "face_cache.npz",
                                frame_index=np.array([r["frame_index"] for r in face]),
                                status=np.array([r["roi_status"] for r in face], dtype=str),
                                rgb=np.asarray([[r[f"mean_{c}"] for c in "rgb"] for r in face], dtype=float))
            checkpoint_files = ("spatial_cache.npz", "face_cache.npz", "input_provenance.json")
            write_json(PHASE_DIR / "extraction_checkpoint.json", dict(
                state="complete", frame_count=len(clock), geometry=list(GEOMETRY),
                input_sha256=intake["video_sha256"], config_sha256=data_provenance["config_sha256"],
                files={name: digest(PHASE_DIR / name) for name in checkpoint_files},
                resume_policy="No partial checkpoint is eligible for reuse"))
            centres, calibration, traces = grouping.group_traces(frames, clock, AREA)
            rates, features, spectra, _ = grouping.predict_windows(windows, clock[:, 0], traces, config["candidate"],
                                                                     config["spectral"])
            rates.extend(face_predictions(windows, face, face_config, extraction["detector_unavailable"]))
            check_rate_population(windows, rates)
            write_json(PHASE_DIR / "planned_windows.json", dict(windows=windows, excluded_tails=tails, clock=timing))
            write_table(PHASE_DIR / "predictions.csv", rates)
            write_table(PHASE_DIR / "candidate_spectra_index.csv", features)
            write_table(PHASE_DIR / "group_support_summary.csv", summary_rows(RECORDING, traces, AREA))
            write_table(PHASE_DIR / "group_centres.csv", [
                dict(group=i, q_r=r, q_g=g, q_b=b, calibration_frames=calibration)
                for i, (r, g, b) in enumerate(centres)])
            np.savez_compressed(PHASE_DIR / "candidate_spectra.npz", **spectra)
            write_json(PHASE_DIR / "timings.json", extraction | dict(prediction_seconds=perf_counter()-tick))
            export_example(example, centres, spectra)
        finally:
            write_json(PHASE_DIR / "prediction_access_receipt.json", dict(
                phase="extraction_and_prediction", reads=dict(reads), denied=dict(denied),
                native_decoder_video_allowlist=[project_relative(video)], reference_values_accessed=False,
                native_haar_worker_input="one BGR payload per frame, verified by SHA-256"))
    files = {p.name: digest(p) for p in sorted(PHASE_DIR.iterdir()) if p.is_file()}
    write_json(PHASE_DIR / "prediction_freeze.json", dict(files=files, planned_rates=len(rates),
                                                         reference_values_accessed=False))
    print(f"Sealed {len(rates)} planned rate rows.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirmed-official-academic-use", action="store_true", required=True)
    parser.parse_args()
    run()

