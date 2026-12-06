"""Stage 12B local inventory and resumable, frozen CPU pilot extraction."""

import argparse
import csv
from datetime import datetime
import math
from pathlib import Path
import re
import sys
from time import perf_counter

import cv2
import numpy as np

import stage12 as protocol
from src import robustness as rb
from src.face_roi_baseline import guard_reference
from src.label_storage import sha256_file
from src.video_loader import _open_video
from stage7 import read_json, write_csv, write_json


ROOT = protocol.OUTPUTS / "stage12"
PROTOCOL_RUN = "12a_20261203"
DATASETS = protocol.WORKSPACE / "datasets"
RECORDINGS = ("recording_02", "recording_03", "recording_04")


def inspect_reference_metadata(path):
    """Inspect timestamp values and opaque HR/PPG token counts only."""
    with path.open(encoding="utf-8-sig") as source:
        count_ppg = len(source.readline().split())
        count_hr = len(source.readline().split())
        seconds = np.array([float(token) for token in source.readline().split()])
        if source.readline() or min(count_hr, count_ppg, len(seconds)) < 2:
            raise ValueError(f"Expected three nonempty rows in {path}")
    finite = bool(np.isfinite(seconds).all())
    steps = np.diff(seconds) if finite else np.array([])
    return dict(ppg_sample_count=count_ppg, hr_sample_count=count_hr, timestamp_count=len(seconds),
                equal_reference_lengths=count_ppg == count_hr == len(seconds),
                reference_first_seconds=float(seconds[0]) if finite else None,
                reference_last_seconds=float(seconds[-1]) if finite else None,
                duplicate_reference_timestamps=int(np.count_nonzero(steps == 0)),
                backwards_reference_steps=int(np.count_nonzero(steps < 0)),
                nonfinite_reference_timestamps=int(np.count_nonzero(~np.isfinite(seconds))),
                max_reference_gap_seconds=float(steps.max()) if len(steps) else None,
                reference_signal_qc="HR/PPG values deferred to post-freeze evaluation")


def inspect_video_metadata(path):
    capture = _open_video(path, "msmf")
    try:
        width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
        count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        fps = float(capture.get(cv2.CAP_PROP_FPS))
        ok, frame = capture.read()
        if not ok or frame.shape != (height, width, 3) or frame.dtype != np.uint8 or count < 2 or fps <= 0:
            raise ValueError(f"Unsupported video layout or header: {path}")
        first = capture.get(cv2.CAP_PROP_POS_MSEC) / 1000
        last = None
        if capture.set(cv2.CAP_PROP_POS_FRAMES, count - 1):
            ok, frame = capture.read()
            if ok and frame.shape == (height, width, 3) and int(capture.get(cv2.CAP_PROP_POS_FRAMES)) == count:
                last = capture.get(cv2.CAP_PROP_POS_MSEC) / 1000
        return dict(width=width, height=height, frame_count=count, fps=fps,
                    nominal_duration_seconds=count / fps, nominal_last_sample_seconds=(count - 1) / fps,
                    first_decoded_seconds=first, last_seek_decoded_seconds=last,
                    timestamp_source="MSMF header plus first/last sample probe. Sequential clock verified on full run.")
    finally:
        capture.release()


def inspect_dataset(folder):
    manifests = folder / "recording_manifests"
    manifests.mkdir()
    development, _ = protocol.development()
    rows = []
    for name in RECORDINGS:
        directory = DATASETS / name
        video, reference = directory / "vid.avi", directory / "ground_truth.txt"
        video_meta, ref_meta = inspect_video_metadata(video), inspect_reference_metadata(reference)
        files = dict(video=str(video), reference=str(reference), video_sha256=sha256_file(video),
                     reference_sha256=sha256_file(reference))
        row = dict(recording_id=name, subject_id=None, session=None, condition=None, subject_evidence="Unknown",
                   license_access="User-supplied local files; dataset and license unknown",
                   reference_format="ubfc_three_rows_ppg_hr_seconds", reference_units="Expected HR BPM and timestamps s per three-row format; origin undocumented",
                   reference_clock=None, synchronization_evidence="No acquisition clock documentation supplied",
                   validation_status="authorized_pilot" if name == "recording_02" else "inventory_only")
        row |= files | video_meta | ref_meta
        row["reference_count_matches_header"] = row["timestamp_count"] == row["frame_count"]
        row["reference_minus_nominal_end_seconds"] = (
            row["reference_last_seconds"] - row["nominal_last_sample_seconds"]
            if row["reference_last_seconds"] is not None else None)
        row["development_video_digest_match"] = row["video_sha256"] == development["video_sha256"]
        row["development_reference_digest_match"] = row["reference_sha256"] == development["reference_sha256"]
        rows.append(row)
    for row in rows:
        for source in ("video", "reference"):
            row[f"other_{source}_digest_matches"] = [
                other["recording_id"] for other in rows if other is not row
                and other[f"{source}_sha256"] == row[f"{source}_sha256"]]
        write_json(manifests / f"{row['recording_id']}.json", row)
    write_csv(folder / "dataset_inventory.csv", rows)


def checkpoint(folder, name, paths, payload):
    target = folder / f"{name}_checkpoint.json"
    if target.exists():
        raise FileExistsError(target)
    write_json(target, payload | {"files": protocol.hashes(paths, folder)})
    return read_json(target)


def verified_checkpoint(folder, name):
    target = folder / f"{name}_checkpoint.json"
    if not target.is_file():
        return None
    saved = read_json(target)
    for relative, digest in saved["files"].items():
        if sha256_file(folder / relative) != digest:
            raise ValueError(f"The {name} cache changed: {relative}")
    return saved


def extract(folder, recording, config):
    if (recording["development_video_digest_match"] or recording["development_reference_digest_match"]
            or recording["other_video_digest_matches"] or recording["other_reference_digest_matches"]):
        raise ValueError("Duplicate input detected in the Stage 12B inventory")
    for source in ("video", "reference"):
        if sha256_file(recording[source]) != recording[f"{source}_sha256"]:
            raise ValueError(f"{source} file changed since inventory")
    attempt = 1
    while (folder / f"extraction_{attempt:02d}").exists():
        attempt += 1
    destination = folder / f"extraction_{attempt:02d}"
    destination.mkdir()
    print(f"Extracting {recording['recording_id']}: {recording['frame_count']} frames via CPU Stage 3", flush=True)
    # Sample fixed midpoint frames on both window grids before looking at results.
    fps, last = recording["fps"], recording["frame_count"] - 1
    previews = {0, last}
    for anchor in rb.ANCHORS.values():
        seconds = anchor + 10
        while seconds + 10 <= last / fps:
            previews.add(min(last, int(seconds * fps)))
            seconds += 10
    with guard_reference(recording["reference"], protocol.OUTPUTS / "stage10"), \
            guard_reference(protocol.REFERENCE, protocol.OUTPUTS / "stage10"):
        clock, results = rb.extract_video(destination, recording, config, "clean", previews=sorted(previews))
        if len(clock) != recording["frame_count"] or sha256_file(recording["video"]) != recording["video_sha256"]:
            raise ValueError("Complete extraction did not match the frozen input")
    return checkpoint(folder, "extraction", [p for p in destination.rglob("*") if p.is_file()],
                      dict(directory=destination.name, results=results, recording_id=recording["recording_id"],
                           manifest_sha256=sha256_file(folder / "recording_manifest.json"),
                           config_sha256=sha256_file(folder / "stage12_config.json")))


def prepare(folder, recording_name, config, frozen_protocol):
    inventory = folder.parent / "dataset_inventory.csv"
    if not inventory.exists():
        inspect_dataset(folder.parent)
    manifest = folder.parent / "recording_manifests" / f"{recording_name}.json"
    recording = read_json(manifest)
    write_json(folder / "recording_manifest.json", recording)
    write_json(folder / "stage12_config.json", config | dict(
        recording_id=recording_name, recording_manifest_sha256=sha256_file(manifest),
        extraction_source_sha256=sha256_file(Path(__file__)), protocol_run=PROTOCOL_RUN,
        runtime_environment=protocol.environment(), pilot_command=protocol.command(*sys.argv),
        started=datetime.now().astimezone().isoformat()))
    write_json(folder / "stage12_protocol.json", frozen_protocol | dict(
        stage="12B", recording=recording_name, assumptions={
            "primary_reference": "Unavailable without verified acquisition synchronization",
            "conditional_sensitivity": "If both clocks start at zero and files are compatible, reuse the original Stage 10 exact time-weighted rule under an unverified nominal zero origin. No shift fitting."}))
    return recording


def run(args):
    config, frozen_protocol = protocol.validated_protocol(PROTOCOL_RUN)
    batch = ROOT / args.batch
    batch.mkdir(exist_ok=True)
    folder = batch / args.recording
    saved = None
    if args.resume:
        recording = read_json(folder / "recording_manifest.json")
        stored = read_json(folder / "stage12_config.json")
        saved = verified_checkpoint(folder, "extraction")
        if stored["recording_id"] != args.recording:
            raise ValueError("Resume requires the same recording")
        if saved is None and stored["extraction_source_sha256"] != sha256_file(Path(__file__)):
            raise ValueError("Unfinished extraction requires its original entrypoint implementation")
        # The first wrapper used the inherited command field for its own invocation.
        # The command is provenance, while every frozen algorithm setting must agree.
        if any(stored.get(key) != value for key, value in config.items() if key != "command"):
            raise ValueError("Resume configuration differs from the frozen baseline")
    else:
        folder.mkdir(exist_ok=False)
        recording = prepare(folder, args.recording, config, frozen_protocol)
    if saved is None:
        saved = extract(folder, recording, config)
    elif (saved["recording_id"] != args.recording
          or saved["manifest_sha256"] != sha256_file(folder / "recording_manifest.json")
          or saved["config_sha256"] != sha256_file(folder / "stage12_config.json")):
        raise ValueError("The extraction checkpoint belongs to a different recording or configuration")
    print(f"Extraction cache verified: {saved['directory']}", flush=True)
    if args.phase == "complete":
        from src.stage12b_analysis import complete
        complete(folder, recording, config, saved)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recording", required=True, choices=RECORDINGS)
    parser.add_argument("--approval", required=True, choices=["12B"])
    parser.add_argument("--batch", default="12b_20261203")
    parser.add_argument("--phase", choices=["extract", "complete"], default="complete")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", args.batch) is None:
        parser.error("Use a simple batch name")
    if Path(sys.executable).resolve() != protocol.PYTHON.resolve():
        parser.error("Run with the existing .venv-cuda interpreter")
    run(args)


if __name__ == "__main__":
    main()
