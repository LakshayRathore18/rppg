"""Prepare, predict and retrospectively evaluate the Stage 13.6 cache-only audit."""

import argparse
from pathlib import Path
import re
import subprocess
import sys
from time import perf_counter

import numpy as np

from src.pulsatility import Config, plan_windows
from src.stage13_6_prediction import windows_for
from src.tracklet_spectra import EDGE_DIAGNOSTIC, EDGE_TRIM, GRID, MIN_COVERAGE, MIN_IDS, MIN_OBSERVED, OFFSETS
from stage13_2 import (BOUNDS, CONTEXT, METHODS, OUT, RECORDINGS, ROOT, clock_data, hashes, index, key,
                       peak_memory, prediction_boundary, read_json, relative, require, rows, verify, write_csv,
                       write_json)
from stage13_3 import CONFIG_PATHS, LABELS, config as historical_config
from stage13_4 import PRIOR2
from stage13_5 import PRIOR4, archive_seals


PRIOR5 = OUT / "stage13_5"
SPEC = ROOT.parent / "stages/stage_13_6_short_tracklet_aggregation_prompt.md"
V1 = PRIOR2 / "prediction/heart_rate_windows.csv"


def historical_rates(recording, grid):
    return PRIOR4 / "prediction" / f"{recording}_{grid}_heart_rate_windows.csv.gz"


def snapshot():
    preserved = archive_seals()
    freeze5 = PRIOR5 / "prediction_freeze.json"
    preserved.update(hashes([freeze5]))
    preserved.update(read_json(freeze5)["files"])
    # Carry forward only previous prediction, config, report and inventory identities.
    # Sensitive retrospective bytes are first checked in the sealed evaluation process.
    sensitive = re.compile(r"roi|face|reference|ground_truth|comparison|evaluation", re.I)
    deferred = {name: digest for name, digest in preserved.items() if sensitive.search(name)}
    return {name: digest for name, digest in preserved.items() if name not in deferred}, deferred


def protocol():
    raw = historical_config()
    schedule = []
    inputs = {*CONFIG_PATHS, V1, PRIOR4 / "frozen_config.json"}
    for recording, labels in zip(RECORDINGS, LABELS, strict=True):
        inputs.update((recording.rgb_file, recording.clock_file, labels / "manifest.json"))
        manifest = read_json(labels / "manifest.json")
        inputs.update(labels / c["filename"] for c in manifest["chunks"])
        _, times = clock_data(recording)
        require(len(times) == manifest["total_frames"], "clock/map total differs")
        spectral = Config(**(raw["spectral"] | {"fps": recording.fps}))
        for grid, anchor in recording.grid_anchors.items():
            inputs.add(historical_rates(recording.name, grid))
            windows, _, _ = plan_windows(np.arange(len(times)), *times.T, spectral, anchor_seconds=anchor)
            require(len(windows) == (3 if recording.original else 5), "unexpected complete historical grid")
            for w in windows:
                schedule.append(dict(recording=recording.name, grid=grid, window_index=w.index,
                                     start_seconds=w.start, end_seconds=w.end, first_frame=w.first_frame,
                                     last_frame=w.stop_frame-1, fps=recording.fps))
    filter_config = read_json(PRIOR4 / "frozen_config.json")["filter"]
    cfg = dict(stage="13.6", windows=schedule, spectral=raw["spectral"], candidate=raw["candidate"],
               f1=filter_config, anchor_offsets=OFFSETS, minimum_observed_fraction=MIN_OBSERVED,
               minimum_distinct_ids=MIN_IDS, minimum_coverage=MIN_COVERAGE, edge_trim_samples=EDGE_TRIM,
               edge_diagnostic_samples=EDGE_DIAGNOSTIC, common_grid_hz=[float(GRID[0]), .01, float(GRID[-1])],
               membership="All contiguous region-ID runs overlapping the anchor are audited. Eligibility requires "
                          "every half-open decoder-clock frame with valid whole-mask RGB. Full-window eligibility "
                          "uses the same rule over the exact historical window.",
               extraction="Stage 5 POS unit stride and CHROM half-window stride phased at native run start, "
                          "with F1 on finite runs only. Exclude 15 samples per edge, record the 30-sample edge "
                          "diagnostic and use the longest jointly valid span with earliest tie. Both methods "
                          "require at least ceil(0.8 * nominal decoder-frame count). No cross-gap filtering.",
               spectrum="Historical linear detrend, periodic Hann, unpadded periodogram, historical absolute "
                        "and relative power floors, normalize native in-band density to mass. Common grid uses "
                        "nonnegative linear interpolation between native in-band centers only, renormalized to unit mass.",
               branches="T0 archived exact V1, H3 archived exact Stage 13.4 replay, T20 full-window RGB "
                        "with shared waveform support, T-long/T-all/T-new at 4 and 8 s.",
               weighting="Equal or 1 + concentration. Concentration is native in-band mass within 0.10 Hz of "
                         "the resolved interior peak, else 0. Deduplicate by ID. At least two PSD-supported "
                         "IDs per contributing time interval. Split overlap per covered decoder interval "
                         "among valid anchors, then normalize temporal and ID weights.",
               peaks="Stage 9 dominant interior peak, tie rtol 1e-12, no harmonic correction. On the common grid "
                     "exclude peaks within half the median source bin spacing of the band edge. Record up to three "
                     "interior peaks separated by 0.10 Hz, runner-up and harmonic ambiguity.",
               retrospective="All exact target maps with available saved crop geometry. Existing nominal-zero "
                             "integration with historical duplicate handling and 0.25 s gap threshold. Final "
                             "targets use archived 20 s bounds and values. Local proximity uses actual support bounds. "
                             "Recordings 03/04 are inventory-only. Secondary grid is sensitivity only.",
               omitted="Raw Stage 5 sensitivity omitted to keep the rate comparison on the frozen F1 pipeline.",
               synthetic=["fragmented known pulse with background", "phase and polarity changes",
                          "correlated periodic nuisance with and without pulse", "constant, noise and illumination",
                          "band edge", "changing rate", "gap and CHROM endpoint",
                          "duplicates, overlap arithmetic, ordering and coverage"])
    return cfg, inputs


def prepare(directory):
    started = perf_counter()
    directory.mkdir(parents=True)
    cfg, paths = protocol()
    preserved, deferred = snapshot()
    verify(preserved)
    before = hashes(paths)
    code = hashes([*ROOT.glob("*.py"), *(ROOT / "src").rglob("*.py"),
                   *(ROOT / "tests").rglob("*.py"), SPEC])
    write_json(directory / "frozen_config.json", cfg)
    counts = {}
    for name, arguments in (
        ("synthetic", ["discover", "-s", "tests", "-p", "test_tracklet_spectra.py", "-v"]),
        ("regression", ["discover", "-s", "tests", "-v"]),
    ):
        log = directory / f"{name}_results.txt"
        with log.open("w", encoding="utf-8") as stream:
            result = subprocess.run([sys.executable, "-B", "-m", "unittest", *arguments], cwd=ROOT,
                                    stdout=stream, stderr=subprocess.STDOUT)
        require(result.returncode == 0, f"See {log}")
        counts[name] = int(re.search(r"Ran (\d+) tests?", log.read_text(encoding="utf-8"))[1])
    counts["existing_regression"] = counts["regression"] - counts["synthetic"]
    sys.path.insert(0, str(ROOT / "tests"))
    from test_tracklet_spectra import controls
    control_rows, control_spectra = controls()
    write_csv(directory / "synthetic_controls.csv", control_rows)
    np.savez_compressed(directory / "synthetic_spectra.npz", grid_hz=GRID, **control_spectra)
    products = ("frozen_config.json", "synthetic_results.txt", "regression_results.txt",
                "synthetic_controls.csv", "synthetic_spectra.npz")
    verify(code)
    write_json(directory / "input_manifest.json", before)
    write_json(directory / "preregistration.json",
               dict(code=code, preserved=preserved, deferred_archive_checks=deferred, tests=counts,
                    definitions=cfg, preparation_seconds=perf_counter()-started, preparation_peak_bytes=peak_memory(),
                    prerequisites=hashes(directory / name for name in (*products, "input_manifest.json"))))
    print(f"Preregistered {len(cfg['windows'])} windows and ran {counts['regression']} tests.", flush=True)


def archived_controls(cfg, folder):
    v1 = index((r for r in rows(V1) if r["variant"] == "V1"), CONTEXT)
    historic = {}
    for recording in RECORDINGS:
        for grid in recording.grid_anchors:
            table = rows(historical_rates(recording.name, grid))
            historic.update(index((r for r in table if r["variant"] in ("F0", "H3")), (*CONTEXT, "variant")))
    values = []
    for window in cfg["windows"]:
        for method in METHODS:
            context = window | dict(method=method)
            ident = key(context, CONTEXT)
            old, replay, h3 = v1[ident], historic[(*ident, "F0")], historic[(*ident, "H3")]
            require(all(key(r, BOUNDS) == key(window, BOUNDS) for r in (old, replay, h3))
                    and (old["candidate_bpm"], old["estimate_status"]) ==
                        (replay["candidate_bpm"], replay["estimate_status"]), ("archived replay", ident))
            for branch, r in (("T0", old), ("H3", h3)):
                values.append(context | dict(duration=20, branch=branch, weighting="historical",
                                             predicted_bpm=r["candidate_bpm"], reason=r["estimate_reason"],
                                             confidence=r["confidence_flag"], harmonic_ambiguous=r["harmonic_ambiguous"]))
    write_csv(folder / "historical_rates.csv", values)


def predict(directory):
    started = perf_counter()
    registration = read_json(directory / "preregistration.json")
    manifest = read_json(directory / "input_manifest.json")
    cfg = read_json(directory / "frozen_config.json")
    folder = directory / "prediction"
    folder.mkdir()
    allowed = {ROOT.parent / name for name in (*registration["code"], *manifest)}
    reads, denied = prediction_boundary(directory, allowed)
    verify(registration["prerequisites"])
    verify(registration["code"])
    verify(manifest)
    summaries = []
    failure = None
    try:
        archived_controls(cfg, folder)
        for recording, labels in zip(RECORDINGS, LABELS, strict=True):
            target = folder / recording.name
            target.mkdir()
            summaries.append(windows_for(recording, labels, cfg, target))
            print(summaries[-1], flush=True)
        verify(manifest)
    except Exception as exc:
        failure = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        write_json(folder / "access_receipt.json",
                   dict(allowlist=sorted(map(relative, allowed)), audited_workspace_opens=sorted(reads),
                        denied_opens=denied, video_decodes=0, optical_flow_calls=0, tracking_calls=0))
        write_json(folder / "run.json", dict(recordings=summaries, failure=failure,
                                             seconds=perf_counter()-started, peak_bytes=peak_memory()))
    write_json(directory / "prediction_freeze.json",
               dict(files=hashes(p for p in folder.rglob("*") if p.is_file()), inputs=manifest,
                    code=registration["code"], config=registration["prerequisites"],
                    registration=hashes([directory / "preregistration.json"])))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("prepare", "predict", "evaluate"))
    parser.add_argument("--output", type=Path, default=OUT / "stage13_6")
    args = parser.parse_args()
    target = args.output.resolve()
    require(target.parent == OUT and target.name.startswith("stage13_6"), "use a fresh Stage 13.6 output suffix")
    if args.phase == "prepare":
        prepare(target)
    elif args.phase == "predict":
        predict(target)
    else:
        from src.stage13_6_evaluation import evaluate
        evaluate(target)


if __name__ == "__main__":
    main()
