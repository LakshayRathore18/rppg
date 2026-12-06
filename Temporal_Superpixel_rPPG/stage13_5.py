"""Run the bounded Stage 13.5 experiment in separate prepare/predict/evaluate phases."""

import argparse
from collections import Counter
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
import re
import subprocess
import sys
from time import perf_counter

import cv2
import numpy as np

from src.flow_backend import FlowBackend, FlowConfig
from src.pulsatility import Config, plan_windows
from src.stable_pixel_support import FB_THRESHOLD, GRID_STEP, MIN_FRACTION, MIN_POINTS
from src.stage13_5_prediction import analyze_clip
from stage13_2 import (OUT, PILOT, RECORDINGS, ROOT, clock_data, hashes, peak_memory, raw_rows,
                       prediction_boundary, read_json, relative, require, sha256_file, verify, write_json)
from stage13_3 import CONFIG_PATHS, LABELS, config as historical_config
from stage13_4 import CORE_REGRESSION, PRIOR2, PRIOR3


CLIPS = ((1, 10, 30), (1, 30, 50), (0, 20, 40))
VIDEOS = (ROOT.parent / "vid.avi", ROOT.parent / "datasets/recording_02/vid.avi")
PRIOR4 = OUT / "stage13_4_verified"
INVENTORIES = (OUT / "stage12/12a_20261203/recording_inventory.csv",
               PILOT.parent / "dataset_inventory.csv")
STAGE1 = OUT / "stage1/metadata_summary.json"
STAGE3 = OUT / "stage3/stage3_summary.json"
SPEC = ROOT.parent / "stages/stage_13_5_stable_pixel_support_prompt.md"


def archive_seals():
    sealed = {}
    for directory in (PRIOR2, PRIOR3, PRIOR4, PILOT / "prediction_01"):
        path = directory / "prediction_freeze.json"
        sealed[relative(path)] = sha256_file(path)
        snapshot = read_json(path)
        for name, digest in snapshot.get("files", {}).items():
            if not isinstance(digest, str):
                continue
            target = ROOT.parent / name
            if not target.is_file():
                target = directory / name
            require(target.resolve().is_relative_to(ROOT.parent), "unsafe archive path")
            require(target.is_file(), ("archived prediction missing", name))
            sealed[relative(target)] = digest
    v1 = read_json(PRIOR2 / "prior_artifact_hashes.json")
    sealed.update((name, digest) for name, digest in v1.items()
                  if any(f"/outputs/stage{stage}/" in name for stage in (7, 8, 9)))
    sealed.update(hashes(INVENTORIES))
    return sealed


def planned():
    original = historical_config()
    prior_filter = read_json(PRIOR4 / "frozen_config.json")["filter"]
    plan, sources = [], {*CONFIG_PATHS, STAGE1, STAGE3, *VIDEOS, PRIOR4 / "frozen_config.json"}
    representative = {r["frame_index"]: OUT / "stage1" / Path(r["path"]).name
                      for r in read_json(STAGE1)["video"]["representative_frames"]}
    for recording_index, start, end in CLIPS:
        rec, labels = RECORDINGS[recording_index], LABELS[recording_index]
        _, times = clock_data(rec)
        spectral = original["spectral"] | {"fps": rec.fps}
        windows, _, _ = plan_windows(np.arange(len(times)), *times.T, Config(**spectral))
        window, = [w for w in windows if (w.start, w.end) == (start, end)]
        left, right = np.searchsorted(times[:, 0], (start - 2, end + 2))
        label_manifest = labels / "manifest.json"
        manifest = read_json(label_manifest)
        require(manifest["total_frames"] == len(times), "archived label/clock count mismatch")
        sources.update((rec.rgb_file, rec.clock_file, label_manifest))
        sources.update(labels / ch["filename"] for ch in manifest["chunks"]
                       if ch["first_frame"] < right and ch["last_frame"] >= left)
        known = {str(i): relative(p) for i, p in representative.items()
                 if recording_index == 0 and left <= i < right}
        sources.update(ROOT.parent / path for path in known.values())
        plan.append(dict(clip=f"{rec.name}_{start}_{end}", recording=rec.name, source_index=recording_index,
                         grid="primary", window_index=window.index, start_seconds=start, end_seconds=end,
                         first_frame=window.first_frame, last_frame=window.stop_frame - 1,
                         context_first=int(left), context_stop=int(right),
                         historical_total_frames=len(times), shape=manifest["map_shape"],
                         candidate=original["candidate"] | {"fps": rec.fps}, spectral=spectral,
                         representative_pixels=known))
    return dict(stage="13.5", clips=plan, flow=asdict(FlowConfig()), backend="cuda", f1_filter=prior_filter,
                decoder_backend="MSMF", decoder_seconds_atol=1e-6, decoded_rgb_max_abs_tolerance=1e-8,
                seed_grid_step=GRID_STEP, minimum_points=MIN_POINTS, minimum_fraction=MIN_FRACTION,
                fb_pixels=FB_THRESHOLD, near_bpm=[3, 5, 10], peak_separation_hz=.10, pairing_tolerance=1e-12,
                erode="3x3 square, one iteration, outside frame is absent",
                cohort="Frame-global grid at first target frame. Equal weights over all target survivors. "
                       "Context RGB present only when all target survivors are observed. Leaving ID is recorded.",
                correspondence="Bilinear for cohort flow and RGB. Dense remap linear (OpenCV 1/32 fractions) "
                               "for reverse vector, nearest for ID; bounds checked before sampling.",
                phase="Context-start modulo CHROM half-window stride; clip usable runs trimmed to that phase. "
                      "POS uses native unit stride. Additional identical-context comparison for each R0/R2 pair.",
                tracklets="4/8 s, nonoverlapping starts within each window, all anchor IDs, same floors. "
                          "Report POS and CHROM spectra on the shared interior sample span; no rate comparison.",
                sensitivity="Descriptive 8/16/32 counts crossed with 10/25/50 percent; primary remains 16 and 25%.",
                support_rationale="Grid spans the interior. Sixteen equally weighted points bound independent "
                                  "pixel noise SD to 1/4 of single-point SD in the synthetic control. "
                                  "The 25% floor limits loss to three quarters; correlated real noise can be higher.",
                overlays="Lowest eligible ID per tertile of final survival (ties by ID), exact early/middle/late frames.",
                synchronization="Nominal zero retrospective only; strict unavailable"), sources


def code_paths():
    paths = set(ROOT.glob("*.py")) | set((ROOT / "src").rglob("*.py"))
    paths.update((ROOT / "tests").glob("test_*.py"))
    return (paths - {ROOT / "src/stage13_5_evaluation.py"}) | {SPEC}


def prepare(directory):
    start = perf_counter()
    directory.mkdir(parents=True)
    cfg, paths = planned()
    before = hashes(paths)
    require(before[relative(VIDEOS[0])] == read_json(STAGE3)["integrity"]["video_sha256_before"],
            "original video digest differs from Stage 3")
    pilot_video = next(row for row in raw_rows(INVENTORIES[1]) if row["recording_id"] == "recording_02")
    require(pilot_video["video_sha256"] == before[relative(VIDEOS[1])],
            "recording_02 video digest differs from historical inventory")
    archives = archive_seals()
    verify(archives)
    counts = {}
    for name, tests in (("synthetic", ("test_stable_pixel_support",)),
                        ("regression", tuple(f"test_{test}" for test in CORE_REGRESSION))):
        log = directory / f"{name}_results.txt"
        runner = "import sys, unittest; sys.path.insert(0, 'tests'); unittest.main(module=None)"
        with log.open("w", encoding="utf-8") as stream:
            subprocess.run([sys.executable, "-B", "-c", runner, "-v", *tests], cwd=ROOT,
                           stdout=stream, stderr=subprocess.STDOUT, check=True)
        counts[name] = int(re.search(r"Ran (\d+) tests?", log.read_text(encoding="utf-8"))[1])
    write_json(directory / "frozen_config.json", cfg)
    write_json(directory / "preregistration.json",
               dict(inputs=before, code=hashes(code_paths()), preserved=archives, tests=counts,
                    preparation_seconds=perf_counter() - start, preparation_peak_bytes=peak_memory(),
                    prerequisites=hashes(directory / f for f in
                                         ("frozen_config.json", "synthetic_results.txt", "regression_results.txt"))))
    print(f"Preregistered three clips; tests {counts}; {len(archives)} archived digests", flush=True)


def predict(directory):
    started = perf_counter()
    registration = read_json(directory / "preregistration.json")
    cfg = read_json(directory / "frozen_config.json")
    verify(registration["prerequisites"])
    folder = directory / "prediction"
    folder.mkdir()
    # Device identity invokes nvidia-smi once before enabling the process guard.
    flow = FlowBackend(cfg["backend"], FlowConfig(**cfg["flow"]))
    allowed = {ROOT.parent / name for name in (*registration["code"], *registration["inputs"])}
    reads, blocked = prediction_boundary(directory, allowed)
    verify(registration["code"])
    verify(registration["inputs"])
    summaries = []
    failure = None
    shared = {}
    shared_keys = range(cfg["clips"][1]["context_first"] + 1, cfg["clips"][0]["context_stop"])
    try:
        for clip in cfg["clips"]:
            idx = clip["source_index"]
            sub = folder / clip["clip"]
            sub.mkdir()
            video = VIDEOS[idx].resolve()
            require(video in allowed, "native decoder path outside prediction allowlist")
            summaries.append(analyze_clip(sub, clip, RECORDINGS[idx], video, LABELS[idx], flow, cfg,
                                          shared, shared_keys if idx == 1 else ()))
            print(f"{clip['clip']}: {summaries[-1]['planned_ids']} eligible IDs, "
                  f"{summaries[-1]['r2_eligible_ids']} covered by R2, "
                  f"{summaries[-1]['wall_seconds']:.1f} s", flush=True)
            if len(summaries) == 1:
                print("First-clip decoder, flow and extraction checkpoint passed.", flush=True)
    except Exception as exc:
        failure = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        write_json(folder / "access_receipt.json", dict(allowed_python_inputs=sorted(map(relative, allowed)),
                   audited_python_inputs=sorted(reads), denied_opens=blocked,
                   native_decoder_sources=[relative(VIDEOS[c["source_index"]]) for c in cfg["clips"][:len(summaries) + bool(failure)]],
                   backend=flow.backend, device=flow.device, opencv=cv2.__version__,
                   native_boundary="Only explicit allowlisted video paths passed to the existing MSMF decoder. "
                                   "Python audit hook guards workspace opens and process/network calls after GPU setup."))
        write_json(folder / "checkpoint.json", dict(clips=summaries, failure=failure,
                   wall_seconds=perf_counter() - started, peak_bytes=peak_memory()))
        if failure:
            write_json(directory / "stage13_5_summary.json", dict(status="partial", blocker=failure,
                       clips=summaries, tests=registration["tests"], prediction_seconds=perf_counter() - started))
            (directory / "stage13_5_verification_report.md").write_text(
                f"# Stage 13.5 partial checkpoint\n\nCompleted {len(summaries)} clips. "
                f"The run stopped at `{failure}`. Reference evaluation requires a completed prediction freeze.\n",
                encoding="utf-8")
    verify(registration["inputs"])
    write_json(directory / "prediction_freeze.json",
               dict(files=hashes(p for p in folder.rglob("*") if p.is_file()),
                    config=registration["prerequisites"], code=registration["code"], inputs=registration["inputs"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("prepare", "predict", "evaluate"))
    parser.add_argument("--output", type=Path, default=OUT / "stage13_5")
    args = parser.parse_args()
    directory = args.output.resolve()
    require(directory.parent == OUT and directory.name.startswith("stage13_5"), "use a fresh Stage 13.5 output suffix")
    cv2.setNumThreads(2)
    if args.phase == "prepare":
        prepare(directory)
    elif args.phase == "predict":
        predict(directory)
    else:
        from src.stage13_5_evaluation import evaluate
        evaluate(directory)


if __name__ == "__main__":
    main()
