"""Stage 14.1B authorization, preflight and frozen Stage 12B extraction."""

import argparse
from pathlib import Path
import shutil
import subprocess
import sys
from time import perf_counter
from unittest.mock import patch

import numpy as np

from src import robustness as rb
from src.pulsatility import Config, plan_windows
from src.stage12b_analysis import read_rows
from src.stage13_6_prediction import read_tracks
from stage12b import checkpoint, verified_checkpoint
from stage14_1a_intake import OUTPUTS, PROJECT, SOURCE, WORKSPACE, digest, read_json, write_json

NAME = "subject_04_placeholder"
PROMPT = WORKSPACE / "stages/stage_14_1b_provisional_pilot_prompt.md"
INTAKE = OUTPUTS / "stage14_1a/independent_development_manifest.json"
CPU_CONFIG = OUTPUTS / "stage12/12b_20261203/recording_02/stage12_config.json"
TRACKLET_CONFIG = OUTPUTS / "stage13_6_verified/frozen_config.json"
COMPARATORS = OUTPUTS / "stage13_7/frozen_comparators.json"
PREFIX = 12


def require(ok, message):
    if not ok:
        raise ValueError(message)


def checked_windows(clock, fps, prefix=False):
    times = np.asarray(list(clock.values()))
    plans = {}
    for grid, anchor in rb.ANCHORS.items():
        windows, excluded, checks = plan_windows(np.arange(len(clock)), *times.T, Config(fps=fps),
                                                  anchor_seconds=anchor)
        require(not any(row["reason"] != "incomplete_timeline" for row in excluded),
                f"{grid} window membership incompatible: {excluded}")
        require(prefix or len(windows) == 5, f"{grid}: expected five complete 20 s windows")
        plans[grid] = dict(windows=[vars(window) for window in windows], excluded=excluded, clocks=checks)
    return plans


def checked_frames(*args, **kwargs):
    """Enforce the unchanged Stage 5 per-period and cumulative drift tolerances during decode."""
    previous = None
    with rb.closing(NATIVE_FRAMES(*args, **kwargs)) as source:
        for frame, info in source:
            current, nominal = (info[key] for key in rb.CLOCK_FIELDS)
            fps = info["fps_metadata"]
            period_error = abs((current - previous) * fps - 1) if previous is not None else 0
            require(period_error <= .02 and abs(current - nominal) * fps <= .25,
                    f"Frozen Stage 5 clock limits exceeded at frame {info['frame_index']}: "
                    f"period error {period_error}, drift seconds {current - nominal}")
            previous = current
            yield frame, info


NATIVE_FRAMES = rb.sequential_video_frames


def prepare(out):
    intake = read_json(INTAKE)
    pilot = next(row for row in intake["recordings"] if row["recording_id"] == NAME)
    video, reference = (Path(pilot[f"{kind}_path"]) for kind in ("video", "reference"))
    if not video.is_file():
        candidates = [p for p in video.parent.parent.glob("*/vid.avi") if p.is_file() and p.resolve() == p
                      and p.stat().st_size == pilot["video_bytes"] and digest(p) == pilot["video_sha256"]]
        require(len(candidates) == 1, "Renamed pilot cannot be uniquely resolved by the archived video fingerprint")
        video = candidates[0]
        reference = video.with_name("ground_truth.txt")
    require(video.resolve() == video and reference.resolve() == reference, "Unexpected linked source path")
    for kind, path in (("video", video), ("reference", reference)):
        require(path.is_file() and path.stat().st_size == pilot[f"{kind}_bytes"]
                and digest(path) == pilot[f"{kind}_sha256"], f"Pilot {kind} differs from Stage 14.1A fingerprint")
    config, comparators, tracklets = map(read_json, (CPU_CONFIG, COMPARATORS, TRACKLET_CONFIG))
    for name in ("spectral", "candidate", "f1"):
        require(comparators[name] == tracklets[name], f"Stage 13.7/13.6 {name} freeze mismatch")
    require(config["opencv_threads"] == 12 and config["tracking_backend"] == "cpu_stage3",
            "CPU extraction settings differ from the prompt")
    paths = [*PROJECT.glob("*.py"), *(PROJECT / "src").rglob("*.py"), *(PROJECT / "tests").rglob("*.py"),
             PROMPT, INTAKE, CPU_CONFIG, TRACKLET_CONFIG, COMPARATORS, Path(config["detector"]["xml"])]
    sources = {str(path): digest(path) for path in paths}
    for key, expected in config["source_hashes"].items():
        path = WORKSPACE / key
        require(digest(path) == expected, f"Stage 12B frozen source mismatch: {key}")
    registration = read_json(TRACKLET_CONFIG.with_name("preregistration.json"))
    for key, expected in registration["code"].items():
        require(digest(WORKSPACE / key) == expected, f"Stage 13.6 frozen source mismatch: {key}")
    recording = dict(recording_id=NAME, video=str(video), video_sha256=pilot["video_sha256"], condition="clean",
                     **{key: pilot["video"][key] for key in ("height", "width", "fps", "frame_count")})
    write_json(out / "recording_manifest.json", dict(
        recording=recording, pilot_selection="Minimum frame count among the three Stage 14.1A structural passes",
        status="provisional_supplementary_development", independent_subject=False, provider_subject_key=None,
        provider_session_key=None, strict_physical_sync=False, provider_url=SOURCE, authorized_on="2026-12-05",
        confirmation=("User confirmed official UBFC-rPPG Dataset 2 download of the video/reference pair, "
                      "authorized academic research use under applicable terms and institutional requirements, "
                      "and approved Stage 14.1B processing."),
        paired_reference_fingerprint=pilot["reference_sha256"],
        preparation_reference_access="Opaque SHA-256 validation only, before the extraction/prediction process",
        held_out_access="None", allowed_video=str(video), prediction_reference_access="Denied",
        source_sha256=sources,
    ))
    write_json(out / "extraction_config.json", config)
    write_json(out / "tracklet_config.json", {key: val for key, val in tracklets.items() if key != "windows"})
    write_json(out / "comparators.json", comparators)
    for name, args in (("synthetic", ["-p", "test_tracklet_spectra.py"]), ("regression", [])):
        with (out / f"{name}_results.txt").open("w", encoding="utf-8") as log:
            result = subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", *args, "-v"],
                                    stdout=log, stderr=subprocess.STDOUT, cwd=PROJECT)
        if result.returncode:
            # Some existing tests exercise GUI and sandbox capabilities. The report retains the test failure.
            print(f"{name} tests failed; see {name}_results.txt", flush=True)
        require(result.returncode == 0, f"{name} regression gate failed")


def boundary(out, video, config, sources):
    dataset = WORKSPACE / "datasets"
    reads, denied, children = set(), [], []
    worker = [config["detector"]["interpreter"], "-B", str(PROJECT / "src/face_roi_baseline.py"),
              config["detector"]["xml"]]
    allowed = {Path(path) for path in sources} | {video}

    def guard(event, args):
        if event == "subprocess.Popen":
            from subprocess import list2cmdline
            if not str(args[1]).startswith(list2cmdline(worker) + " "):
                raise PermissionError("Only the frozen Haar worker may launch")
            children.append(str(args[1]))
        if event != "open" or isinstance(args[0], int):
            return
        path = Path(args[0]).resolve()
        if path.is_relative_to(out):
            return
        if path.is_relative_to(WORKSPACE) and ".venv-cuda" not in path.parts and ".venv" not in path.parts:
            if path not in allowed or (args[2] or 0) & 3:
                denied.append(str(path))
                raise PermissionError(f"Unallowlisted extraction access: {path}")
            reads.add(str(path))

    sys.addaudithook(guard)
    return reads, denied, children


def extract(out, preflight_only=False):
    manifest = read_json(out / "recording_manifest.json")
    recording = manifest["recording"]
    config = read_json(out / "extraction_config.json")
    video = Path(recording["video"])
    reads, denied, children = boundary(out, video, config, manifest["source_sha256"])
    try:
        require(digest(video) == recording["video_sha256"], "Pilot video fingerprint changed")
        fps = recording["fps"]
        synthetic = {i: (i / fps, i / fps) for i in range(2016)}
        require(len(checked_windows(synthetic, fps)["primary"]["windows"]) == 5, "Synthetic window check failed")
        synthetic[2] = synthetic[1]
        try:
            checked_windows(synthetic, fps)
        except ValueError as exc:
            require("Irregular decoder" in str(exc), str(exc))
        else:
            raise ValueError("Synthetic duplicate clock passed")
        prefix = verified_checkpoint(out, "prefix")
        if prefix is None:
            folder = out / "prefix"
            folder.mkdir()
            with patch.object(rb, "sequential_video_frames", checked_frames):
                clock, stats = rb.extract_video(folder, recording, config, "clean", limit=PREFIX, previews=[0])
            from types import SimpleNamespace
            source = SimpleNamespace(name=NAME, rgb_file=folder / "rgb.csv.gz")
            _, frames, observations = read_tracks(source, folder / "label_maps", np.asarray(list(clock.values())))
            require(frames == PREFIX and observations > 0, "Prefix cache schema failed")
            prefix = checkpoint(out, "prefix", [p for p in folder.rglob("*") if p.is_file()],
                                dict(results=stats, plans=checked_windows(clock, fps, prefix=True),
                                     observations=observations))
        require(verified_checkpoint(out, "prefix") == prefix, "Prefix checkpoint could not be resumed")
        free = shutil.disk_usage(out).free
        require(free >= 2 * 1024**3, f"Insufficient disk space: {free} bytes free")
        write_json(out / "preflight.json", dict(prefix=prefix["results"], free_bytes=free,
                   prefix_tracking_runtime_minutes=prefix["results"]["wall_seconds"] / PREFIX * 2016 / 60,
                   historical_estimate_minutes=54.8, synthetic_clock_passed=True, checkpoint_roundtrip_passed=True))
        print(f"Preflight passed ({PREFIX} frames); free bytes {free}.", flush=True)
        if preflight_only:
            return
        if verified_checkpoint(out, "extraction"):
            print("Verified existing completed extraction checkpoint.", flush=True)
            return
        previews = {0, recording["frame_count"] - 1}
        for anchor in rb.ANCHORS.values():
            previews.update(int((anchor + 10 + index * 10) * fps) for index in range(5))
        folder = out / "extraction"
        attempt = 2
        while folder.exists():
            folder = out / f"extraction_{attempt:02d}"
            attempt += 1
        folder.mkdir()
        print("Full frozen Stage 3/4 extraction started.", flush=True)
        started = perf_counter()
        with patch.object(rb, "sequential_video_frames", checked_frames):
            clock, stats = rb.extract_video(folder, recording, config, "clean", previews=previews)
        require(len(clock) == recording["frame_count"], "Incomplete extraction")
        plans = checked_windows(clock, fps)
        require(read_rows(out / "prefix/frame_provenance.csv") ==
                read_rows(folder / "frame_provenance.csv")[:PREFIX], "Full extraction differs from verified prefix")
        require(digest(video) == recording["video_sha256"], "Video fingerprint changed during extraction")
        files = [path for path in folder.rglob("*") if path.is_file()]
        checkpoint(out, "extraction", files, dict(directory=folder.name, results=stats, plans=plans,
                   bytes=sum(path.stat().st_size for path in files), seconds=perf_counter() - started,
                   manifest_sha256=digest(out / "recording_manifest.json"),
                   config_sha256=digest(out / "extraction_config.json")))
        print(f"Extraction complete: {len(clock)} frames in {stats['wall_seconds']:.1f} s.", flush=True)
    finally:
        write_json(out / "extraction_access_receipt.json", dict(authorized_native_video=str(video),
                   python_reads=sorted(reads), denied=denied, haar_worker_launches=children,
                   note="CPython audit hooks cover Python file opens; MSMF receives only the verified pilot video."))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("prepare", "preflight", "extract"))
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    require(out.parent == OUTPUTS and out.name.startswith("stage14_1b"), "Use a fresh Stage 14.1B directory")
    if args.phase == "prepare":
        out.mkdir()
        prepare(out)
    else:
        extract(out, args.phase == "preflight")


if __name__ == "__main__":
    main()
