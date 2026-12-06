"""Preregister, predict and evaluate the cache-only Stage 13.4 study."""

import argparse
from collections import Counter, defaultdict
import csv
from dataclasses import asdict, fields
import gzip
from math import fsum
from pathlib import Path
import subprocess
import sys
from time import perf_counter

import numpy as np

from src.candidate_signals import Extractor, Settings, check_timing
from src.heart_rate import estimate
from src.pulsatility import Config, features
from src.recovery import (ASF_DELTA, ASF_LENGTH, ASF_THRESHOLD, FILTER_MIN, FILTER_ORDER,
                          FILTER_PAD, FRACTION_FLOOR, RADIUS, asf, candidate, combine, postfilter)
from src.region_selection import SelectionConfig, score, select
from src.signal_fusion import FusionConfig
from stage13_2 import (BOUNDS, CONTEXT, METHODS, OLD_KEY, OUT, PRED, RECORDINGS, ROOT, SOURCE, TIMES,
                       clock_data, compress_fusion, context, frozen_config, hashes, key, load_grid,
                       paths_for_prediction, peak_memory, prediction_boundary, raw_rows, read_cache,
                       read_json, relative, require, sha256_file, source_files, v1_replay, verify,
                       write_csv, write_json)


STAGE5 = OUT / "stage5/stage5_summary.json"
STAGE6 = OUT / "stage6/stage6_summary.json"
PRIOR3 = OUT / "stage13_3/stage13_3_complete"
PRIOR2 = OUT / "stage13_2/stage13_2_complete"
NOTES = ROOT / "src/stage13_4_sources.md"
BRANCHES = ("F0", "F1", "H1", "H2", "H3", "A")
CORE_REGRESSION = ("candidate_signals", "pulsatility", "region_selection", "signal_fusion", "heart_rate",
                   "evaluation", "robustness", "selection_v2", "stage13_diagnostics", "spatial_pooling")


def inputs():
    return (paths_for_prediction() - {OUT / "stage9/heart_rate_windows.csv"}) | {STAGE5, STAGE6}


def code():
    return set(source_files()) | {ROOT / name for name in (
        "stage13_4.py", "src/recovery.py", "src/stage13_4_evaluate.py", "tests/test_recovery.py",
        "stage5.py", "stage6.py", "stage7.py", "stage8.py", "stage9.py", "stage12b.py",
        "src/stage12b_analysis/__init__.py", "src/candidate_signals.py")}


def configuration():
    baseline = frozen_config()
    baseline.pop("amendments")
    baseline.pop("evidence")
    baseline.pop("variants")
    baseline.pop("common_mode_std_floor")
    extraction = read_json(STAGE5)["configuration"]
    require(extraction == read_json(PRED / "stage12_config.json")["candidates"], "Stage 5 settings differ")
    require(read_json(STAGE6)["configuration"] == baseline["spectral"], "Stage 6 settings differ")
    return baseline | dict(stage="13.4", branches=BRANCHES, candidate={f.name: extraction[f.name] for f in fields(Settings)},
        sequences="Historical native eligible S1 track windows. Full recording contiguous runs for filter context.",
        eligibility="A intersects historical F1 support with ASF/extractor validity. No gap filling.",
        filter=dict(order=FILTER_ORDER, padlen=FILTER_PAD, padtype="odd", minimum_run_samples=FILTER_MIN,
                    cutoffs_hz=[.7, 3.5], edge_diagnostic_samples=2 * FILTER_PAD),
        harmonic=dict(radius_hz=RADIUS, relative_floor=FRACTION_FLOOR, minimum_contributors=2,
                      normalization="mean removed and unit RMS, natural polarity", exponents={"H1": 1, "H2": 10},
                      H3="H1-weighted unit-mass in-band PSD", hypothesis="Stage 9 observed peak, retain harmonic ambiguity"),
        asf=dict(length=ASF_LENGTH, threshold=ASF_THRESHOLD, delta=ASF_DELTA, hop=ASF_LENGTH // 2,
                 synthesis="uniform overlap average, terminal complete block aligned to run end"),
        policies=["strict", "conditional_nominal_zero_unverified"])


def prepare(directory):
    started = perf_counter()
    directory.mkdir(parents=True)
    suites = (("synthetic_results.txt", ["test_recovery"]),
              ("regression_results.txt", [f"test_{name}" for name in CORE_REGRESSION]))
    for name, patterns in suites:
        # Test files are explicit to keep decoder, segmentation and flow suites out of scope.
        with (directory / name).open("w", encoding="utf-8") as log:
            runner = "import sys, unittest; sys.path.insert(0, 'tests'); unittest.main(module=None)"
            subprocess.run([sys.executable, "-B", "-c", runner, "-v", *patterns],
                           cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=True)
    write_json(directory / "frozen_config.json", configuration())
    (directory / "source_notes.md").write_bytes(NOTES.read_bytes())
    write_json(directory / "preregistration.json", dict(
        input_sha256=hashes(inputs()), code_sha256=hashes(code()),
        specification_sha256=hashes([ROOT.parent / "stages/stage_13_4_literature_guided_recovery_prompt.md"]),
        prior_receipts=hashes([PRIOR3 / name for name in ("prediction_freeze.json", "stage13_3_summary.json")]
                             + [PRIOR2 / name for name in ("prediction_freeze.json", "prior_artifact_hashes.json")]),
        prerequisites=hashes(directory / name for name in ("frozen_config.json", "source_notes.md",
                                                          "synthetic_results.txt", "regression_results.txt")),
        preparation_seconds=perf_counter() - started, preparation_peak_bytes=peak_memory()))


def build_streams(recording, rgb, cached, positions, times, extractor, spectral):
    frames = np.arange(len(times))
    require(all(check_timing(dict(enumerate(track)), recording.fps)["regular"] for track in times.T),
            ("irregular historical clock", recording.name))
    filtered = np.full_like(cached, np.nan)
    amplitude = np.full_like(cached, np.nan)
    edges = np.full_like(cached, -1, dtype=int)
    overlap = np.zeros_like(cached, dtype=int)
    receipt = []
    for pid, i in positions.items():
        valid = np.isfinite(rgb[i]).all(axis=1)
        _, _, replay = extractor.extract(frames, rgb[i], np.where(valid, "valid", "missing"))
        prefiltered, blocks = asf(rgb[i])
        _, _, processed = extractor.extract(frames, prefiltered,
                                            np.where(blocks > 0, "valid", "no_asf_support"))
        for j, method in enumerate(METHODS):
            original = replay[method]
            old = cached[i, :, j]
            supports = np.isfinite(old)
            require(np.array_equal(supports, original.count > 0) and
                    np.allclose(old[supports], original.values[supports], rtol=1e-12, atol=1e-15),
                    ("Stage 5 extraction replay", recording.name, pid, method))
            overlap[i, :, j] = original.count
            filtered[i, :, j], edges[i, :, j] = postfilter(old, spectral)
            values = np.where(np.isfinite(filtered[i, :, j]), processed[method].values, np.nan)
            amplitude[i, :, j], _ = postfilter(values, spectral)
            receipt.append(dict(recording=recording.name, persistent_id=pid, method=method,
                historical_samples=int(supports.sum()), postfilter_samples=int(np.isfinite(filtered[i, :, j]).sum()),
                asf_rgb_samples=int((blocks > 0).sum()), asf_candidate_samples=int(np.isfinite(amplitude[i, :, j]).sum()),
                overlap_counts=dict(Counter(original.count[supports].tolist())),
                raw_max_abs_delta=float(np.max(np.abs(old[supports] - original.values[supports]), initial=0)),
                original_extractor_blocks=dict(original.windows), asf_extractor_blocks=dict(processed[method].windows)))
    checked = 0
    if recording.original:
        for row in raw_rows(recording.candidate_file):
            if key(row, SOURCE) != recording.source or int(row["persistent_id"]) not in positions:
                continue
            point = positions[int(row["persistent_id"])], int(row["frame_index"])
            for j, method in enumerate(METHODS):
                count = int(row[f"{method}_count"])
                require(count == overlap[*point, j] and (count > 0) == (row[f"{method}_valid"] == "True")
                        and (count > 0) == (float(row[f"{method}_weight"]) > 0), ("overlap-add archive", point, method))
                checked += 1
    return dict(F0=cached, F1=filtered, A=amplitude), edges, receipt, checked


def capture_spectrum(tables, prefix, spectrum, peaks, spectral):
    tables["spectral_peaks"].extend(prefix | peak for peak in peaks)
    if spectrum is None:
        return
    frequency, psd = spectrum
    band = (frequency >= spectral.low_hz) & (frequency <= spectral.high_hz)
    tables["psd"].extend(prefix | dict(frequency_hz=float(f), psd=float(p))
                         for f, p in zip(frequency[band], psd[band], strict=True))


def spectral_diagnostics(spectrum, spectral):
    if spectrum is None:
        return {}
    frequency, power = spectrum
    width = frequency[1] - frequency[0]
    band = np.flatnonzero((frequency >= spectral.low_hz) & (frequency <= spectral.high_hz))
    outside = (frequency < spectral.low_hz) | (frequency > spectral.high_hz)
    top = int(band[np.argmax(power[band])])
    return dict(in_band_max_hz=float(frequency[top]), in_band_max_is_edge=top in (band[0], band[-1]),
                out_of_band_power=float(power[outside].sum() * width),
                below_band_power=float(power[frequency < spectral.low_hz].sum() * width),
                out_of_band_fraction=float(power[outside].sum() / power.sum()),
                near_lower_edge=bool(frequency[top] <= spectral.low_hz + .1 + 1e-12))


def analyze(tables, recording, grid, w, method, history, frozen, archived_fusion, picks, saved_waves,
            streams, positions, edges, clock, times, spectral, selector, fusion, config):
    base = context(recording, grid, w, method)
    require(key(archived_fusion, (*BOUNDS, "expected_samples")) == key(base, (*BOUNDS, "expected_samples"))
            and key(archived_fusion, SOURCE) == recording.source, ("frozen fusion identity", base))
    extent = slice(w.first_frame, w.stop_frame)
    split = int(np.searchsorted(times[extent, 0], (w.start + w.end) / 2))
    j = METHODS.index(method)
    tie = config["estimator_tie_rtol"]
    natural = defaultdict(dict)
    for branch, data in streams.items():
        prefix = base | dict(variant=branch)
        scored, traces = [], {}
        for row in history:
            pid = row["persistent_id"]
            i = positions[pid]
            values = data[i, extent, j]
            finite = np.isfinite(values)
            candidate_key = prefix | dict(persistent_id=pid)
            audit = dict(valid_samples=int(finite.sum()), fully_valid=bool(finite.all()))
            if branch == "F1":
                distance = edges[i, extent, j]
                guard = (distance >= 0) & (distance < 2 * FILTER_PAD)
                audit.update(edge_samples=int(guard.sum()), minimum_run_edge_distance=int(distance.min()),
                             edge_rms=float(np.sqrt(np.mean(values[guard] ** 2))) if guard.any() else None,
                             interior_rms=float(np.sqrt(np.mean(values[finite & ~guard] ** 2)))
                             if (finite & ~guard).any() else None)
            if not finite.all():
                require(branch != "F0", ("historical eligibility lost a sample", base, pid))
                tables["candidates"].append(candidate_key | audit | dict(
                    ineligible_reason="asf_or_extractor_support" if branch == "A" else "short_filter_run"))
                continue
            measured, _ = features(values, split, spectral)
            if branch == "F0":
                for name, value in measured.items():
                    old = row[name]
                    require(old == value or type(value) is float and old is not None and
                            np.isclose(old, value, rtol=1e-12, atol=1e-15), ("Stage 6 replay", base, pid, name, old, value))
            quality = score(row | measured if branch != "F0" else row, selector, spectral.low_hz, spectral.high_hz)
            scored.append(quality)
            traces[pid] = values
            result, spectrum, peaks, item = candidate(values, spectral, tie, fusion.scale_floor)
            capture_spectrum(tables, candidate_key, spectrum, peaks, spectral)
            tables["candidates"].append(candidate_key | audit | measured | spectral_diagnostics(spectrum, spectral)
                | dict(gate_pass=quality["gate_pass"], gate_reasons=quality["rejection_reasons"],
                       quality_q=quality["quality_q"], tie_aware_peak_hz=result["peak_hz"],
                       tie_aware_status=result["spectral_status"], harmonic_eligible=item is not None))
            if item is not None and branch != "F0":
                unit, weight = item
                natural[branch][pid] = spectrum, unit, weight
                tables["harmonic_scores"].append(candidate_key | dict(hypothesis_hz=result["peak_hz"],
                            harmonic_ambiguous=result["harmonic_ambiguous"]) | weight)
        if branch == "A":
            continue
        if branch == "F0":
            groups, decision, weights = v1_replay(scored, frozen, picks, selector)
            saved = archived_fusion, saved_waves
        else:
            groups, decision = select(scored, selector)
            decision["availability"] = "available" if scored else frozen["availability"]
            if not scored and not history:
                decision["reason"] = frozen["reason"]
            total = fsum(r["quality_q"] for r in scored if r["persistent_id"] in decision["selected_ids"])
            weights = {r["persistent_id"]: (None, r["quality_q"] / total)
                       for r in scored if r["persistent_id"] in decision["selected_ids"]}
            saved = None
        qualities = {r["persistent_id"]: r["quality_q"] for r in scored}
        selected = {pid: (qualities[pid], weight, cluster) for pid, (cluster, weight) in weights.items()}
        hr, signals, regions, _, spectrum = compress_fusion(prefix, w, selected, traces, decision, clock,
                                                            spectral, fusion, config, saved)
        tables["heart_rate_windows"].append(hr | dict(historical_eligible=len(history), eligible=len(scored),
            passed_gates=sum(row["gate_pass"] for row in scored), resolved_tracks=sum(row["resolved_peak"] for row in scored)))
        tables["waveforms"].extend(signals)
        tables["weights"].extend(regions)
        tables["groups"].extend(prefix | group for group in groups)
        tables["selection"].append(prefix | decision | dict(group_count=len(groups)))
        primary = [r["primary_value"] for r in signals]
        peaks = estimate(primary, spectral, tie)[2] if primary[0] is not None else []
        capture_spectrum(tables, prefix, spectrum, peaks, spectral)
    for branch in BRANCHES[2:]:
        prefix = base | dict(variant=branch)
        items = natural["A" if branch == "A" else "F1"]
        result, wave, spectrum, peaks, weights = combine(items, branch, spectral, tie)
        tables["heart_rate_windows"].append(prefix | result | dict(historical_eligible=len(history),
            contributor_count=len(items), harmonic_available=sum(item[2]["harmonic_available"] for item in items.values()),
            valid_samples=w.count if wave is not None else 0, rate_only=branch == "H3"))
        tables["weights"].extend(prefix | dict(persistent_id=pid, final_weight=weight) for pid, weight in weights.items())
        if branch != "H3":
            tables["waveforms"].extend(prefix | dict(frame_index=frame, **dict(zip(TIMES, clock[frame], strict=True)),
                valid=wave is not None, primary_value=float(wave[i]) if wave is not None else None)
                for i, frame in enumerate(range(w.first_frame, w.stop_frame)))
        capture_spectrum(tables, prefix, spectrum, peaks, spectral)


def predict(directory):
    started = perf_counter()
    manifest = read_json(directory / "preregistration.json")
    allowed = inputs() | code()
    accessed, blocked = prediction_boundary(directory, allowed)
    for name in ("input_sha256", "code_sha256", "prerequisites"):
        verify(manifest[name])
    require({relative(path) for path in inputs()} == set(manifest["input_sha256"]), "preregistered allowlist differs")
    config = read_json(directory / "frozen_config.json")
    selector = SelectionConfig(**config["ordinary_selector"])
    fusion = FusionConfig(**config["fusion"])
    output = directory / "prediction"
    output.mkdir()
    checks = {}
    runtimes = {}
    exclusions_fields = (*CONTEXT, *BOUNDS, "expected_samples", "persistent_id", "reasons",
                         "valid_samples", "invalid_samples", "missing_samples")
    with gzip.open(output / "historical_exclusions.csv.gz", "wt", newline="", encoding="utf-8") as log:
        exclusions = csv.DictWriter(log, exclusions_fields)
        exclusions.writeheader()
        for recording in RECORDINGS:
            phase = perf_counter()
            clock, times = clock_data(recording)
            spectral = Config(**(config["spectral"] | {"fps": recording.fps}))
            extractor = Extractor(Settings(**(config["candidate"] | {"fps": recording.fps})))
            grids = {grid: load_grid(recording, grid, clock, times, spectral, exclusions) for grid in recording.grid_anchors}
            ids = set.union(*(data[-1] for data in grids.values()))
            positions, rgb, cached = read_cache(recording, ids, clock)
            streams, edges, audit, checked = build_streams(recording, rgb, cached, positions, times, extractor, spectral)
            np.savez_compressed(output / f"{recording.name}_streams.npz", persistent_ids=np.array(list(positions)),
                                clock=times, methods=np.asarray(METHODS), **streams)
            checks[recording.name] = dict(checked_archived_overlap_rows=checked, tracks=len(ids))
            for grid, (windows, omitted, historical, decisions, old_fusion, picks, waves, _) in grids.items():
                tables = defaultdict(list)
                tables["clock_window_exclusions"] = omitted
                tables["extraction_audit"] = audit
                for window in windows:
                    for method in METHODS:
                        identity = window.index, method
                        archived_picks = {k[2]: row for k, row in picks.items() if k[:2] == identity}
                        analyze(tables, recording, grid, window, method, historical[identity], decisions[identity],
                                old_fusion[identity], archived_picks, waves[identity], streams, positions, edges,
                                clock, times, spectral, selector, fusion, config)
                for name, records in tables.items():
                    write_csv(output / f"{recording.name}_{grid}_{name}.csv.gz", records)
                print(f"{recording.name} {grid}: {len(windows)} complete windows", flush=True)
            runtimes[recording.name] = perf_counter() - phase
    require(not blocked, ("forbidden prediction reads", blocked))
    write_json(output / "prediction_run.json", dict(accessed_workspace_files=sorted(accessed), blocked=blocked,
               recording_seconds=runtimes, overlap_checks=checks, prediction_seconds=perf_counter() - started,
               prediction_peak_bytes=peak_memory()))
    verify(manifest["code_sha256"])
    write_json(directory / "prediction_freeze.json", dict(files=hashes([*output.iterdir(), directory / "frozen_config.json",
               directory / "source_notes.md", directory / "preregistration.json"]), code=manifest["code_sha256"],
               inputs=manifest["input_sha256"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("prepare", "predict", "evaluate"))
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    require(output.is_relative_to(OUT) and output.name.startswith("stage13_4"), "choose a fresh Stage 13.4 output")
    if args.phase == "evaluate":
        from src.stage13_4_evaluate import evaluate

        evaluate(output)
    else:
        {"prepare": prepare, "predict": predict}[args.phase](output)


if __name__ == "__main__":
    main()
