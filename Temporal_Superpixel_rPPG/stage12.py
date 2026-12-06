"""Stage 12 protocol freeze and bounded engineering verification."""

import argparse
import csv
from datetime import datetime, timezone, timedelta
from pathlib import Path
import os
import platform
import re
import shutil
import subprocess
import sys
from time import perf_counter

import cv2
import matplotlib
import numpy as np
import scipy

from src import robustness as rb
from src.evaluation import ASSUMPTION
from src.face_roi_baseline import guard_reference
from src.label_storage import sha256_file
from stage7 import read_json, write_csv, write_json


PROJECT = Path(__file__).resolve().parent
WORKSPACE = PROJECT.parent
OUTPUTS = PROJECT / "outputs"
PYTHON = WORKSPACE / ".venv-cuda/Scripts/python.exe"
SPEC = WORKSPACE / "stages/stage_12_robustness_validation_prompt.md"
VIDEO = WORKSPACE / "vid.avi"
REFERENCE = WORKSPACE / "ground_truth.txt"
SMOKE_FRAMES = 30
PILOT_FRAMES = 650
VIDEO_SUFFIXES = {".avi", ".mp4", ".mov", ".mkv", ".webm", ".m4v", ".wmv", ".mpg", ".mpeg", ".mts", ".m2ts"}
PRIOR_DIRS = ("stage1", "stage2", "stage3", "stage4", "stage5", "stage6", "stage7", "stage8", "stage9",
              "stage10", "stage11", "stage11_amended", "stage11_amended_smoke")


def command(*args):
    return subprocess.list2cmdline([str(PYTHON), "-B", *map(str, args)])


def powershell_command(*args):
    quote = lambda value: "'" + str(value).replace("'", "''") + "'"
    return "& " + " ".join(map(quote, [PYTHON, "-B", *args]))


def hashes(paths, root=WORKSPACE):
    return {path.relative_to(root).as_posix(): sha256_file(path) for path in sorted(set(paths))}


def previous_hashes():
    sources = [PROJECT / f"stage{i}.py" for i in range(2, 12)]
    sources += [p for p in (PROJECT / "src").glob("*.py") if p.stem != "robustness"]
    sources += [p for p in (PROJECT / "tests").glob("test_*.py") if p.stem != "test_robustness"]
    artifacts = [p for name in PRIOR_DIRS for p in (OUTPUTS / name).rglob("*") if p.is_file()]
    return hashes(sources + artifacts)


def read_configuration():
    stage3 = read_json(OUTPUTS / "stage3/stage3_summary.json")
    amended = read_json(OUTPUTS / "stage11_amended/stage11_config.json")
    stage10 = read_json(OUTPUTS / "stage10/stage10_config.json")
    if stage10["assumption"] != ASSUMPTION:
        raise ValueError("Original reference policy differs from Stage 10 Assumption A")
    return dict(tracking_backend="cpu_stage3", opencv_threads=stage3["software"]["opencv_threads"],
                seed=0, segmentation=stage3["segmentation_config"], flow=stage3["flow_config"],
                matching=stage3["match_config"], detector=amended["detector"],
                candidates=amended["stage5"],
                selection=read_json(OUTPUTS / "stage7/stage7_config.json")["selector"],
                fusion=read_json(OUTPUTS / "stage8/stage8_config.json")["fusion"],
                spectral=amended["stage9"]["spectral_config"],
                max_reference_gap=stage10["max_interpolation_support_gap_seconds"], decoder="MSMF")


def development():
    meta = read_json(OUTPUTS / "stage1/metadata_summary.json")
    video = meta["video"]
    recording = dict(recording_id="development", subject_id=None, session=None, condition=None,
                     source_type="development", video=str(VIDEO), reference=str(REFERENCE),
                     video_sha256=sha256_file(VIDEO), reference_sha256=sha256_file(REFERENCE),
                     width=video["width"], height=video["height"], frame_count=video["frame_count_decoded"],
                     fps=video["fps_metadata"], timestamp_source="MSMF CAP_PROP_POS_MSEC and nominal frame/fps",
                     reference_format="ubfc_three_rows_ppg_hr_seconds", reference_units="HR BPM, timestamps seconds",
                     reference_clock=ASSUMPTION, synchronization_evidence="Nominal zero only, physical sync unverified",
                     subject_evidence="Unverified supplied video/reference pair", license_access=None,
                     validation_status="development_only")
    archived = meta["input_integrity"]["before"]
    if any(archived.get(recording[name]) != recording[f"{name}_sha256"] for name in ("video", "reference")):
        raise ValueError("Development input digest differs from the Stage 1 freeze")
    return recording, video["decoder_timestamps_seconds"]


def inventory(recording):
    external = {p for root in (WORKSPACE, PROJECT) for p in root.iterdir()
                if p.is_file() and p.suffix.lower() in VIDEO_SUFFIXES}
    external.update(p for p in (PROJECT / "dataset").rglob("*")
                    if p.is_file() and p.suffix.lower() in VIDEO_SUFFIXES)
    rows = [recording]
    for path in sorted(external - {VIDEO}):
        rows.append(dict.fromkeys(recording) | dict(recording_id=path.relative_to(WORKSPACE).as_posix(),
                                                   source_type="unclassified_local", video=str(path),
                                                   video_sha256=sha256_file(path),
                                                   validation_status="requires_documented_metadata"))
    return rows


def protocol():
    return dict(
        stage="12A", authorization="inventory, freeze, implementation, tests and bounded smoke",
        grid_anchors=rb.ANCHORS, window_seconds=20, stride_seconds=10, right_endpoint_required=True,
        window_membership="Exact decoder and nominal agreement, half-open",
        secondary_rationale="Fixed 1 second chosen before Stage 12 predictions to avoid the initial CHROM zero endpoint",
        conditions=rb.CONDITIONS, transform_clock="MSMF decoder elapsed seconds from first decoded frame",
        rounding="Illumination clip then numpy.rint ties to even. Rectangle uses ceil at both normalized bounds.",
        translation_border="OpenCV INTER_LINEAR with BORDER_REFLECT_101",
        smoke=dict(conditions=["clean", "translation"], input="development", frames_each=SMOKE_FRAMES,
                   permitted_hr_windows=0, backend="cpu_stage3"),
        first_stress=dict(conditions=["clean", "translation"], frames_each=PILOT_FRAMES,
                          context="Both conditions use identical decoded prefix and extraction context",
                          intended_secondary_window=[1, 21], tracking_fresh=True),
        comparison="Native coverage then exact valid-prediction and valid-reference intersections",
        aggregation="Per recording first. Unweighted recording and subject means within each condition/grid/pipeline.",
        sample_coverage="Valid samples / expected samples, separately from resolved windows / planned windows",
        reference="Stage 10 exact time-weighted reported HR. Hash access only before prediction freeze.",
        reference_alignment="Documented shared zero or development-only Assumption A. No shift fitting.",
        non_independence="Overlapping windows and synthetic variants stay in the original recording cluster",
        approvals={"12B": "One documented independent local pilot with explicit approval",
                   "12C": "One 650-frame clean/translation pair with explicit approval"},
    )


def reserve(run_id):
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", run_id) is None:
        raise ValueError("Use 1–64 ASCII letters/digits, underscores or hyphens for run ID")
    root = OUTPUTS / "stage12"
    root.mkdir(exist_ok=True)
    folder = root / run_id
    folder.mkdir(exist_ok=False)
    return folder


def environment():
    gpu = shutil.which("nvidia-smi")
    hardware = None
    if gpu:
        result = subprocess.run([gpu, "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader"],
                                capture_output=True, text=True, check=False, timeout=15)
        hardware = result.stdout.strip() if result.returncode == 0 else None
    return dict(interpreter=sys.executable, python=platform.python_version(), platform=platform.platform(),
                cpu=platform.processor(), logical_cpus=os.cpu_count(), nvidia_hardware=hardware, opencv=cv2.__version__,
                opencv_module=cv2.__file__, opencv_threads_initial=cv2.getNumThreads(),
                numpy=np.__version__, scipy=scipy.__version__, matplotlib=matplotlib.__version__)


def write_test_log(folder):
    args = [str(PYTHON), "-B", "-m", "unittest", "discover", "-s", "tests", "-v"]
    started = perf_counter()
    result = subprocess.run(args, cwd=PROJECT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding="utf-8", errors="replace", check=False)
    elapsed = perf_counter() - started
    (folder / "test_results.txt").write_text(
        f"Command: {subprocess.list2cmdline(args)}\nExit code: {result.returncode}\n"
        f"Elapsed seconds: {elapsed:.3f}\n\n{result.stdout}", encoding="utf-8")
    match = re.search(r"Ran (\d+) tests?", result.stdout)
    return dict(command=subprocess.list2cmdline(args), exit_code=result.returncode, elapsed_seconds=elapsed,
                tests_run=int(match.group(1)) if match else None)


def check_smoke(folder, recording, config, expected):
    stats, clocks, provenance = {}, {}, {}
    with guard_reference(REFERENCE, OUTPUTS / "stage10"):
        for condition in ("clean", "translation"):
            destination = folder / condition
            destination.mkdir()
            clock, results = rb.extract_video(destination, recording, config, condition, SMOKE_FRAMES,
                                              expected, previews=(0, 29))
            rows, _, diag = rb.predictions(destination, clock, recording["fps"], config)
            if (rows or len(clock) != SMOKE_FRAMES or SMOKE_FRAMES >= diag["stage5_window_samples"]
                    or any(key.endswith("/valid") for key in diag["sp_candidate_status"])
                    or any(counts.get("valid") for counts in diag["baseline_candidate_status"].values())):
                raise ValueError("Bounded smoke produced unsupported candidate samples or windows")
            stats[condition] = results | diag | dict(
                storage_bytes=sum(path.stat().st_size for path in destination.rglob("*") if path.is_file()))
            clocks[condition] = clock
            with (destination / "frame_provenance.csv").open(newline="", encoding="utf-8") as stream:
                provenance[condition] = list(csv.DictReader(stream))
    pairs = list(zip(provenance["clean"], provenance["translation"], strict=True))
    if (clocks["clean"] != clocks["translation"]
            or any(a["source_sha256"] != b["source_sha256"] or a["bgr_sha256"] != a["source_sha256"]
                   for a, b in pairs) or pairs[0][0]["bgr_sha256"] != pairs[0][1]["bgr_sha256"]
            or not any(a["bgr_sha256"] != b["bgr_sha256"] for a, b in pairs[1:])):
        raise ValueError("Smoke source clock, order or transform provenance mismatch")
    return dict(status="passed", evidence="engineering_only", conditions=stats)


def plan_rows():
    def row(stage, condition, frames, status):
        return dict(stage=stage, condition=condition, frame_limit=frames, status=status)
    return [
        row("12A", "development clean", 30, "authorized"),
        row("12A", "development translation", 30, "authorized"),
        row("12B", "one independent recording, documented condition", None, "requires data and approval"),
        *[row("12C", condition, PILOT_FRAMES, "requires approval") for condition in ("clean", "translation")],
        *[row("12C", condition, None, "deferred pending first pair and separate approval")
          for condition in ("illumination", "periodic_lighting", "occlusion")],
    ]


BUDGET_FIELDS = ("stage", "condition", "frames", "smoke_wall_seconds", "smoke_bytes",
                 "extrapolated_wall_seconds", "extrapolated_bytes", "limitations")


def budgets(smoke, recording):
    rows = []
    for stage, frames, conditions in (
            ("12C first pair", PILOT_FRAMES, ("clean", "translation")),
            ("12B development-sized pilot illustration", recording["frame_count"], ("clean",))):
        for condition in conditions:
            measurement = smoke["conditions"][condition]
            scale = frames / measurement["frames"]
            rows.append(dict(stage=stage, condition=condition, frames=frames,
                             smoke_wall_seconds=measurement["wall_seconds"], smoke_bytes=measurement["storage_bytes"],
                             extrapolated_wall_seconds=round(measurement["wall_seconds"] * scale, 2),
                             extrapolated_bytes=round(measurement["storage_bytes"] * scale),
                             limitations="Linear decode/tracking/ROI/cache extrapolation. Downstream analysis excluded."))
    return rows


def report_a(folder, summary, budget):
    conditions = summary["smoke"].get("conditions", {})
    smoke_lines = [f"- {name} processed {result['frames']} frames in {result['wall_seconds']:.2f} s. "
                   f"ROI status counts were {result['detection_status']}. Connected labels and byte transport passed."
                   for name, result in conditions.items()]
    pair = [row for row in budget if row["stage"] == "12C first pair"]
    estimate = (f"The 650-frame clean/translation pair extrapolates to "
                f"{sum(r['extrapolated_wall_seconds'] for r in pair) / 60:.1f} minutes and "
                f"{sum(r['extrapolated_bytes'] for r in pair) / 2**20:.1f} MiB before downstream analysis."
                if pair else "A runtime estimate requires completed smoke measurements.")
    a = folder.name
    pilot = powershell_command("stage12.py", "pilot", "--run-id", "12b_first_pilot", "--protocol-run", a,
                               "--recording-config", "<documented-recording.json>", "--approval", "12B")
    stress = powershell_command("stage12.py", "stress", "--run-id", "12c_translation_pair", "--protocol-run", a,
                                "--approval", "12C")
    lines = [
        "# Stage 12 verification report", "",
        f"Stage 12A status is **{summary['status']}**. "
        f"The regression runner executed {summary['tests']['tests_run']} tests with exit code {summary['tests']['exit_code']}.",
        *([f"Blockers were {summary['errors']}."] if summary["errors"] else []), "",
        "## Inventory and protocol", "",
        f"The local search found {summary['inventory_count']} video input(s). "
        "Physical synchronization and subject provenance for the development recording are unverified. "
        "Its Stage 10 Assumption A uses nominal zero origin and the exact time-weighted mean reported HR. "
        "The reference file was hashed without parsing physiological values.", "",
        "Both grids use complete 20 s half-open windows at a 10 s stride with exact decoder/nominal membership. "
        "The primary grid starts at zero and the preregistered secondary grid at 1 s. "
        "Stage 12 retains the CHROM zero Hann endpoint. The CPU Stage 3 algorithm uses the historical 12 threads. "
        "The Stage 11 CPU Haar worker supplies baseline RGB only.", "",
        "Descriptive development MAE was 8.997 BPM (3/3) for face ROI POS, 6.747 (2/3) for face ROI CHROM, "
        "7.496 (2/3) for superpixel POS, and 37.500 (1/3) for superpixel CHROM. "
        "Matched POS MAE was 9.005 vs 7.496 BPM across two windows. The all-four intersection was [20,40), "
        "with absolute errors of 1.512, 1.512, 1.489 and 37.500 BPM respectively.", "",
        "## Engineering smoke", "", *smoke_lines, "",
        "The 30-frame clips cannot support 48-sample POS/CHROM extraction or 20 s HR windows. "
        "Synthetic downstream tests exercise the numerical pipeline separately.", "",
        "## Stage 12B and 12C status", "",
        "Stage 12B is blocked pending documented independent data and approval for one pilot. "
        "Collect multiple pseudonymous subject/session IDs, matched video and contact pulse or reported HR, "
        "acquisition timing, access permissions, and prospectively documented still, motion, illumination or occlusion "
        "conditions. Raw PPG alone requires an approved reference construction before evaluation.", "",
        "Stage 12C awaits approval for one clean/translation pair. Both conditions use identical 650-frame context, "
        "including the preregistered [1,21) window where candidate support permits. "
        "Synthetic variants share one source and cannot establish independent generalization.", "", estimate, "",
        "## Commands", "", "Run from the project directory after the relevant approval. "
        "The pilot requires a local recording manifest as documented in the README.", "",
        *["    " + cmd for cmd in (powershell_command("stage12.py", "prepare", "--run-id", a), pilot, stress)], "",
        "[Inventory](recording_inventory.csv) · [Protocol](stage12_protocol.json) · "
        "[Configuration](stage12_config.json) · [Prior hashes](prior_artifacts_manifest.json) · "
        "[Summary](stage12_summary.json) · [Tests](test_results.txt) · [Smoke](smoke_results.json) · "
        "[Budget](runtime_budget.csv) · [Planned runs](planned_runs.csv)",
    ]
    (folder / "stage12_verification_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def prepare(folder):
    started = perf_counter()
    recording, clock = development()
    config = read_configuration()
    prior = previous_hashes()
    sources = [PROJECT / "stage12.py", PROJECT / "src/robustness.py",
               PROJECT / "tests/test_robustness.py", SPEC]
    write_json(folder / "prior_artifacts_manifest.json", prior)
    write_json(folder / "stage12_protocol.json", protocol())
    write_json(folder / "stage12_config.json", config | dict(source_hashes=hashes(sources),
                                                            environment=environment(), command=command(*sys.argv)))
    records = inventory(recording)
    write_csv(folder / "recording_inventory.csv", records)
    write_csv(folder / "planned_runs.csv", plan_rows())
    failures = []
    tests = write_test_log(folder)
    if tests["exit_code"] or not tests["tests_run"] or tests["tests_run"] < 126:
        failures.append("Regression suite failed or was incomplete")
    try:
        smoke = check_smoke(folder, recording, config, clock)
    except (ValueError, RuntimeError, OSError, cv2.error) as exc:
        smoke = dict(status="failed", error=f"{type(exc).__name__}: {exc}")
        failures.append(smoke["error"])
    write_json(folder / "smoke_results.json", smoke)
    budget = budgets(smoke, recording) if smoke["status"] == "passed" else []
    write_csv(folder / "runtime_budget.csv", budget, BUDGET_FIELDS)
    unchanged = previous_hashes() == prior
    if not unchanged:
        failures.append("Earlier frozen artifact or source changed")
    summary = dict(status="passed" if not failures else "blocked", errors=failures, tests=tests, smoke=smoke,
                   stage12b="blocked_pending_independent_data_and_approval", stage12c="awaiting_approval",
                   inventory_count=len(records), prior_hashes_verified=unchanged, elapsed_seconds=perf_counter()-started,
                   input_sha256={k: recording[k] for k in ("video_sha256", "reference_sha256")},
                   environment=environment(), reference_values_opened=False,
                   timestamp=datetime.now(timezone(timedelta(hours=5, minutes=30))).isoformat(),
                   limitations=["Engineering smoke only", "Development provenance and physical sync unverified"])
    report_a(folder, summary, budget)
    summary["output_sha256"] = hashes((p for p in folder.rglob("*") if p.is_file()), folder)
    write_json(folder / "stage12_summary.json", summary)
    return int(bool(failures))


def validated_protocol(run_id):
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", run_id) is None:
        raise ValueError("Invalid Stage 12A run ID")
    folder = OUTPUTS / "stage12" / run_id
    summary = read_json(folder / "stage12_summary.json")
    if summary["status"] != "passed":
        raise ValueError("A passing Stage 12A run is required")
    for name in ("stage12_config.json", "stage12_protocol.json", "prior_artifacts_manifest.json"):
        if sha256_file(folder / name) != summary["output_sha256"][name]:
            raise ValueError(f"Frozen Stage 12A metadata changed: {name}")
    config = read_json(folder / "stage12_config.json")
    if any(sha256_file(WORKSPACE / name) != digest for name, digest in config["source_hashes"].items()):
        raise ValueError("Stage 12 source or specification changed after protocol freeze")
    if previous_hashes() != read_json(folder / "prior_artifacts_manifest.json"):
        raise ValueError("Prior sources or artifacts changed after protocol freeze")
    return config, read_json(folder / "stage12_protocol.json")


def pilot_recording(path, original):
    path = Path(path).resolve(strict=True)
    record = read_json(path)
    required = ("recording_id", "subject_id", "session", "condition", "video", "width", "height",
                "frame_count", "fps", "timestamp_source", "license_access", "subject_evidence")
    if any(not record.get(field) for field in required):
        raise ValueError(f"Pilot metadata must document {', '.join(required)}")
    if record["recording_id"] == original["recording_id"]:
        raise ValueError("Pilot must have its own recording ID")
    record["reference_clock"] = record.get("reference_clock")
    if record["reference_clock"] == ASSUMPTION:
        raise ValueError("Development Assumption A is restricted to the development source")
    if record["reference_clock"] == "documented_shared_zero" and not record.get("synchronization_evidence"):
        raise ValueError("A shared zero declaration requires documented synchronization evidence")
    for key in ("width", "height", "frame_count"):
        if type(record[key]) is not int or record[key] < 2:
            raise ValueError(f"Invalid integer pilot {key}")
    if type(record["fps"]) not in (float, int) or not np.isfinite(record["fps"]) or record["fps"] <= 0:
        raise ValueError("Invalid pilot FPS")
    for field in ("video", "reference"):
        record[field] = str((path.parent / record[field]).resolve(strict=True)) if record.get(field) else None
        record[f"{field}_sha256"] = sha256_file(record[field]) if record[field] else None
    if (record["video_sha256"] == original["video_sha256"]
            or record["reference_sha256"] == original["reference_sha256"]):
        raise ValueError("Pilot video or reference duplicates the development inputs")
    return record | dict(source_type="independent_pilot", validation_status="single_pilot")


def later_run(folder, args, config, frozen_protocol, recording, clock):
    is_stress = args.mode == "stress"
    variants = ("clean", "translation") if is_stress else ("clean",)
    frozen_config = config | dict(recording=recording, conditions=variants, protocol_run=args.protocol_run,
                                 command=command(*sys.argv), environment=environment())
    write_json(folder / "stage12_protocol.json", frozen_protocol)
    write_json(folder / "stage12_config.json", frozen_config)
    write_csv(folder / "recording_inventory.csv", [recording])
    prediction_paths = [folder / "stage12_config.json", folder / "stage12_protocol.json"]
    raw, waves, diagnostics, tracking, condition_dirs = [], [], {}, [], {}
    started = perf_counter()
    with guard_reference(recording["reference"] or REFERENCE, OUTPUTS / "stage10"), \
            guard_reference(REFERENCE, OUTPUTS / "stage10"):
        for variant in variants:
            destination = folder / variant
            destination.mkdir()
            label = variant if is_stress else recording["condition"]
            condition_dirs[label] = variant
            limit = PILOT_FRAMES if is_stress else None
            last = (limit or recording["frame_count"]) - 1
            preview = tuple(sorted({0, last, last // 2,
                                    min(last, int(11 * recording["fps"]))}))
            timeline, stats = rb.extract_video(destination, recording, config, variant, limit, clock, previews=preview)
            downstream_start = perf_counter()
            rows, waveform_rows, details = rb.predictions(destination, timeline, recording["fps"], config)
            context = dict(recording_id=recording["recording_id"], condition=label)
            raw.extend(context | row for row in rows)
            waves.extend(context | row for row in waveform_rows)
            diagnostics[label] = stats | details | dict(downstream_seconds=perf_counter() - downstream_start)
            with (destination / "tracking_diagnostics.csv").open(newline="", encoding="utf-8") as stream:
                tracking.extend(context | row for row in csv.DictReader(stream))
            prediction_paths.extend(p for p in destination.rglob("*") if p.is_file())
        if is_stress:
            left, right = (diagnostics[v]["grids"] for v in variants)
            if left != right:
                raise ValueError("Clean and transformed grids differ")
            with (folder / "clean/frame_provenance.csv").open(newline="", encoding="utf-8") as a, \
                    (folder / "translation/frame_provenance.csv").open(newline="", encoding="utf-8") as b:
                fields = ("frame_index", "source_sha256", *rb.CLOCK_FIELDS)
                if any(any(x[f] != y[f] for f in fields)
                       for x, y in zip(csv.DictReader(a), csv.DictReader(b), strict=True)):
                    raise ValueError("Clean and transformed inputs disagree on source frames")
        if sha256_file(recording["video"]) != recording["video_sha256"]:
            raise ValueError("Recording bytes changed during prediction")
        rb.keyed_windows(raw)
        write_json(folder / "predictions.json", raw)
        write_json(folder / "prediction_diagnostics.json", diagnostics)
        write_csv(folder / "candidate_waveforms.csv", waves,
                  ("recording_id", "condition", "grid", "pipeline", "window_index", "frame_index", "decoder_seconds", "value"))
        prediction_paths.extend(folder / name for name in
                                ("predictions.json", "prediction_diagnostics.json", "candidate_waveforms.csv"))
        freeze_hash = rb.freeze(folder, prediction_paths)
    refs, timing = rb.evaluate_reference(folder, freeze_hash, recording, raw, config["max_reference_gap"])
    evaluated = rb.evaluate_predictions(raw, refs)
    pairs = rb.matched(evaluated, read_json(OUTPUTS / "stage11_amended/stage11_config.json")["planned_comparisons"])
    metrics = rb.native_metrics(evaluated)
    deltas = rb.perturbation_deltas(evaluated, "translation") if is_stress else []
    # Stage outputs use different diagnostics by pipeline. Preserve their union in the native table.
    fields = tuple(dict.fromkeys(key for row in evaluated for key in row))
    normalized = [{key: row.get(key) for key in fields} for row in evaluated]
    write_csv(folder / "robustness_windows.csv", normalized, rb.WINDOW_KEY + ("pipeline", "estimate_status", "reference_status"))
    write_csv(folder / "robustness_metrics.csv", metrics, ("recording_id", "condition", "grid", "pipeline"))
    write_csv(folder / "aggregate_metrics.csv", rb.aggregate_metrics(
        metrics, {recording["recording_id"]: recording["subject_id"]}), ("condition", "grid", "pipeline", "level"))
    write_csv(folder / "matched_comparisons.csv", pairs, rb.WINDOW_KEY + ("comparison", "matched"))
    write_json(folder / "matched_metrics.json", list(rb.comparison_summary(pairs)))
    write_csv(folder / "perturbation_deltas.csv", deltas, rb.WINDOW_KEY + ("pipeline", "bpm_shift"))
    write_csv(folder / "tracking_diagnostics.csv", tracking)
    write_json(folder / "reference_timing_diagnostics.json", timing | {"window_support": [
        dict(grid=grid, start_seconds=start, end_seconds=end) | details for (grid, start, end), details in refs.items()]})
    rb.plot_results(folder, metrics, evaluated, waves)
    rb.save_selection_examples(folder, evaluated, condition_dirs)
    seconds = perf_counter() - started
    stage = "12C" if is_stress else "12B"
    (folder / "stage12_verification_report.md").write_text(
        f"# Stage {stage} single-run verification\n\n"
        f"Processed {recording['recording_id']} in {seconds:.1f} seconds. "
        f"Reference clock policy was {recording['reference_clock']}. "
        "See the native and matched tables for per-grid denominators and abstentions. "
        "This single recording cannot establish generalization.\n\n"
        "[Native windows](robustness_windows.csv) · [Metrics](robustness_metrics.csv) · "
        "[Matched windows](matched_comparisons.csv) · [Freeze](prediction_freeze.json)\n", encoding="utf-8")
    write_json(folder / "stage12_summary.json", dict(stage=stage, status="completed_single_recording",
               elapsed_seconds=seconds, prediction_freeze_sha256=freeze_hash, diagnostics=diagnostics,
               output_sha256=hashes((p for p in folder.rglob("*") if p.is_file()), folder)))
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    for mode in ("prepare", "pilot", "stress"):
        sub = modes.add_parser(mode)
        sub.add_argument("--run-id", required=True)
        if mode != "prepare":
            sub.add_argument("--protocol-run", required=True)
            sub.add_argument("--approval", required=True, choices=["12B" if mode == "pilot" else "12C"])
        if mode == "pilot":
            sub.add_argument("--recording-config", type=Path, required=True)
    args = parser.parse_args()
    if Path(sys.executable).resolve() != PYTHON.resolve():
        parser.error("Run Stage 12 with the existing .venv-cuda interpreter")
    if args.mode == "prepare":
        return prepare(reserve(args.run_id))
    config, frozen_protocol = validated_protocol(args.protocol_run)
    recording, clock = development()
    if args.mode == "pilot":
        recording, clock = pilot_recording(args.recording_config, recording), None
    return later_run(reserve(args.run_id), args, config, frozen_protocol, recording, clock)


if __name__ == "__main__":
    sys.exit(main())
