"""Stage 12B downstream orchestration over one verified Stage 12 cache."""

from collections import Counter, defaultdict
from contextlib import contextmanager
import csv
import gzip
import json
import math
from pathlib import Path
import sys
from time import perf_counter

import cv2
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

import stage6
import stage7
import stage8
import stage12 as protocol
from src import robustness as rb
from src.evaluation import ASSUMPTION
from src.face_roi_baseline import CLOCK_FIELDS, METHODS, extract_candidates, guard_reference, score_window
from src.heart_rate import FUSION_ABSTENTIONS, estimate, validate_window
from src.label_storage import sha256_file
from src.pulsatility import Config, plan_windows
from src.region_selection import SelectionConfig, select
from src.rgb_extraction import iter_rgb_observations
from src.signal_fusion import FusionConfig


ACCURACY_POLICY = "conditional_nominal_zero_unverified"
COLORS = dict(zip(rb.PIPELINES, ("#2d5ba0", "#bd641f", "#168077", "#9a4769"), strict=True))


@contextmanager
def measure(timing, key):
    started = perf_counter()
    try:
        yield
    finally:
        timing[key] = timing.get(key, 0.0) + perf_counter() - started


def stable_csv(path, rows, minimum_fields):
    schema = tuple(dict.fromkeys((*minimum_fields, *(key for row in rows for key in row))))
    stage7.write_csv(path, [{key: row.get(key) for key in schema} for row in rows], schema)


def read_rows(path):
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def builtin_scalar(value):
    if isinstance(value, np.generic):
        return value.item()
    raise TypeError(f"Unsupported prediction output type: {type(value).__name__}")


def read_clock(path, recording):
    rows = read_rows(path)
    clock = {}
    for index, row in enumerate(rows):
        if (int(row["frame_index"]) != index or row["decoder_backend"] != "MSMF"
                or float(row["fps_metadata"]) != recording["fps"]
                or row["source_sha256"] != row["worker_bgr_sha256"] or row["source_sha256"] != row["bgr_sha256"]):
            raise ValueError(f"Video/cache/worker provenance mismatch at frame {index}")
        clock[index] = tuple(float(row[field]) for field in CLOCK_FIELDS)
    if len(clock) != recording["frame_count"]:
        raise ValueError("Clock coverage differs from the recording inventory")
    return clock


def distributions(values):
    if not len(values):
        return dict(count=0, minimum=None, p05=None, median=None, p95=None, maximum=None, mean=None)
    return dict(count=len(values), **dict(zip(
        ("minimum", "p05", "median", "p95", "maximum"), np.percentile(values, [0, 5, 50, 95, 100]).tolist(),
        strict=True)), mean=float(np.mean(values)))


class TrackingAudit:
    """Inspect the single RGB cache pass with persistent IDs local to one recording."""

    def __init__(self, recording_id):
        self.recording_id = recording_id
        self.tracks = {}
        self.confidence = []
        self.region_area = []
        self.support = []

    def observations(self, source, clock):
        for row in iter_rgb_observations(source):
            frame, pid = row["frame_index"], row["persistent_id"]
            if tuple(row[field] for field in CLOCK_FIELDS) != clock[frame]:
                raise ValueError(f"Tracking/clock mismatch at frame {frame}, ID {pid}")
            track = self.tracks.setdefault(pid, dict(
                recording_id=self.recording_id, persistent_id=pid, first_frame=frame,
                last_frame=frame - 1, frames_seen=0, internal_missing=0, inherited=0))
            if frame <= track["last_frame"]:
                raise ValueError("Repeated or out-of-order frame within one persistent ID")
            track["internal_missing"] += frame - track["last_frame"] - 1
            track["last_frame"] = frame
            track["frames_seen"] += 1
            self.region_area.append(row["area_pixels"])
            if row["correspondence_score_available"]:
                track["inherited"] += 1
                self.confidence.append(row["tracking_confidence"])
                self.support.append(row["current_support"])
            yield row

    def summary(self, fps, extraction, directory):
        lives = list(self.tracks.values())
        for life in lives:
            life["lifetime_seconds"] = life["frames_seen"] / fps
        stage7.write_csv(directory / "track_lifetimes.csv", lives)
        inherited, births = extraction["inherited"], extraction["births"]
        return dict(region_observations=len(self.region_area), persistent_ids=len(lives), births=births,
                    retirements=extraction["retirements"], inherited=inherited, detector_status=extraction["detection_status"],
                    interframe_retention=inherited / (inherited + births) if inherited + births else None,
                    ids_with_internal_gaps=sum(life["internal_missing"] > 0 for life in lives),
                    single_frame_ids=sum(life["frames_seen"] == 1 for life in lives),
                    track_lifetime_frames=distributions([life["frames_seen"] for life in lives]),
                    track_lifetime_seconds=distributions([life["lifetime_seconds"] for life in lives]),
                    inherited_confidence=distributions(self.confidence),
                    region_area_pixels=distributions(self.region_area),
                    current_support=distributions(self.support))


def indexed_selection(windows, partitions, config):
    decisions, selected = {}, {}
    for window in windows:
        for method in METHODS:
            for population in stage8.POPULATIONS:
                key = (window.index, method, population)
                group_rows = partitions[key]
                groups, decision = select(group_rows, config)
                available = "available" if group_rows else "no_eligible_candidates"
                if not group_rows and window.start == 0 and (method == "chrom" or population == "paired"):
                    available = ("chrom_hann_zero_endpoint" if method == "chrom"
                                 else "paired_unavailable_chrom_hann_zero_endpoint")
                    decision["reason"] = available
                ids = decision["selected_ids"]
                lookup = {row["persistent_id"]: row for row in group_rows}
                quality = math.fsum(lookup[pid]["quality_q"] for pid in ids)
                selected[key] = [{field: lookup[pid][field] for field in
                                  ("persistent_id", "quality_q", "candidate_frequency_hz", "agreement_fraction")}
                                 | dict(suggested_weight=lookup[pid]["quality_q"] / quality) for pid in ids]
                frequencies = [row["candidate_frequency_hz"] for row in selected[key]]
                decisions[key] = decision | dict(
                    availability=available, eligible_count=len(group_rows), group_count=len(groups),
                    resolved_regions=sum(row["resolved_peak"] for row in group_rows),
                    region_rejections=dict(Counter(reason for row in group_rows
                                                   for reason in row["rejection_reasons"].split("|") if reason)),
                    selected_frequency_min_hz=min(frequencies, default=None),
                    selected_frequency_max_hz=max(frequencies, default=None),
                    selected_frequency_span_hz=max(frequencies)-min(frequencies) if frequencies else None)
    return decisions, selected


def save_candidate_cache(folder, tracks, roi, baseline):
    with gzip.open(folder / "superpixel_candidate_samples.csv.gz", "wt", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("persistent_id", "frame_index", *CLOCK_FIELDS, "pos", "chrom"))
        for pid, series in sorted(tracks.items()):
            writer.writerows((pid, frame, *timestamp, *(value if usable else None
                              for value, usable in zip(values, flags, strict=True)))
                             for frame, timestamp, values, flags, _, _ in series)
    records = []
    for i, row in enumerate(roi):
        records.append(dict(frame_index=row["frame_index"], decoder_seconds=row[CLOCK_FIELDS[0]],
                            nominal_seconds=row[CLOCK_FIELDS[1]], roi_status=row["roi_status"]) |
                       {f"{m}_{field}": (float(baseline[m].values[i]) if field == "value" and
                                        baseline[m].status[i] == "valid" else
                                        str(baseline[m].status[i]) if field == "status" else None)
                        for m in METHODS for field in ("value", "status")})
    stage7.write_csv(folder / "roi_candidate_samples.csv", records)


def stage9_rows(windows, waveform_table, decisions, clock, config):
    windows = {window.index: window for window in windows}
    plots, spectra, predictions = [], [], []
    for row in decisions:
        if row["population"] != "native":
            continue
        index, method = row["window_index"], row["method"]
        pipeline = f"superpixel_{method}"
        samples = waveform_table[index, method, "native"]
        trace = validate_window(windows[index], samples, clock, row["fusion_status"], row["fusion_reason"])
        if trace is None:
            result = dict(estimate_status=FUSION_ABSTENTIONS[row["fusion_status"]],
                          estimate_reason=row["fusion_reason"], candidate_bpm=None)
            spectrum = None
        else:
            result, spectrum, _ = estimate(trace, config)
        predictions.append(row | result | {"pipeline": pipeline})
        plots.extend(dict(pipeline=pipeline, window_index=index, frame_index=s["frame_index"],
                          decoder_seconds=s[CLOCK_FIELDS[0]], value=s["primary_value"]) for s in samples)
        spectra.extend(spectrum_rows(spectrum, config, pipeline, index))
    return predictions, plots, spectra


def spectrum_rows(spectrum, config, pipeline, index):
    if spectrum is None:
        return []
    frequencies, psd = spectrum
    return [dict(pipeline=pipeline, window_index=index, frequency_hz=float(hz), psd=float(power))
            for hz, power in zip(frequencies, psd, strict=True) if config.low_hz <= hz <= config.high_hz]


def export_fusion(folder, tables):
    base = ("source", "run", "stream", "window_index", "method", "population")
    for name, rows in tables.items():
        path = folder / stage8.FILES[name]
        if path.suffix == ".gz":
            fields = tuple(rows[0]) if rows else (*base, "frame_index", "persistent_id")
            with gzip.open(path, "wt", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=fields)
                writer.writeheader()
                writer.writerows(rows)
        else:
            stable_csv(path, rows, base)


def produce(folder, source_path, clock, recording, config, extraction_stats):
    started = perf_counter()
    timings = {}
    fps = recording["fps"]
    settings = rb.dataclass_settings(rb.Settings, config["candidates"], fps)
    spectral = rb.dataclass_settings(Config, config["spectral"], fps)
    selector = SelectionConfig(**config["selection"])
    fusion = FusionConfig(**config["fusion"])
    root_scope = dict(recording_id=recording["recording_id"], condition=recording["condition"])
    source = dict(zip(stage6.SOURCE, ("stage12b", recording["recording_id"], "full_region"), strict=True))
    audit = TrackingAudit(recording["recording_id"])
    decoder, nominal = np.asarray(list(clock.values())).T
    outputs, waves, spectra, grids = [], [], [], {}
    with measure(timings, "stage5_superpixel_and_rgb_cache_audit_seconds"):
        tracks, candidate_status = rb.candidate_tracks(audit.observations(source_path / "rgb.csv.gz", clock), settings, clock)
    with measure(timings, "tracking_diagnostics_export_seconds"):
        lifecycle = audit.summary(fps, extraction_stats, folder)
    # Face observations enter here only for baseline processing. No SP stage receives them.
    with measure(timings, "stage5_face_roi_seconds"):
        roi = stage7.read_json(source_path / "roi_rgb.json")
        if len(roi) != len(clock) or any(row["frame_index"] != i
                or tuple(row[field] for field in CLOCK_FIELDS) != clock[i] for i, row in enumerate(roi)):
            raise ValueError("Face RGB cache does not share the verified recording clock")
        _, baseline, _ = extract_candidates(roi, settings)
    with measure(timings, "candidate_cache_export_seconds"):
        save_candidate_cache(folder, tracks, roi, baseline)
    for grid, anchor in rb.ANCHORS.items():
        output = folder / grid
        output.mkdir()
        with measure(timings, "stage6_timing_and_features_seconds"):
            windows, excluded, checks = plan_windows(np.arange(len(clock)), decoder, nominal, spectral, anchor_seconds=anchor)
            grids[grid] = dict(windows=[vars(w) for w in windows], exclusions=excluded, clocks=checks)
            with (output / "region_eligibility.csv.gz").open("wb") as raw, \
                    gzip.open(raw, "wt", newline="", encoding="utf-8") as eligibility:
                features, _, _, failures = stage6.analyze(
                    tracks, clock, windows, tuple(source.values()), spectral, csv.DictWriter(eligibility, fieldnames=None))
            grouped = stage6.add_agreement(features)
            stage6.set_agreement(grouped, spectral.peer_radius_hz)
        with measure(timings, "stage7_region_selection_seconds"):
            index = {(r["window_index"], r["method"], r["persistent_id"]): r for r in features}
            inventory, confidence = stage7.calculate_inventory(tracks, clock, windows, source)
            stage7.attach_confidence(index, inventory, confidence)
            partitions = stage7.score_populations(index, windows, selector, spectral)
            decisions, selected = indexed_selection(windows, partitions, selector)
        with measure(timings, "stage8_signal_fusion_seconds"):
            fused = stage8.process_windows(source, windows, decisions, selected, tracks, clock, fusion, spectral)
        with measure(timings, "stage9_superpixel_estimation_seconds"):
            table = defaultdict(list)
            for row in fused["signals"]:
                table[row["window_index"], row["method"], row["population"]].append(row)
            sp, sp_wave, sp_spectra = stage9_rows(windows, table, fused["summary"], clock, spectral)
        with measure(timings, "stage6_to_9_export_seconds"):
            stable_csv(output / "pulsatility_features.csv", features, ("window_index", "method", "persistent_id"))
            stage7.write_json(output / "eligibility_failure_counts.json",
                              {f"{k[0]}/{k[1]}": dict(v) for k, v in failures.items()})
            keys = ("window_index", "method", "population")
            stable_csv(output / "selection_decisions.csv", [dict(zip(keys, key, strict=True)) | row
                                                           for key, row in decisions.items()], keys)
            stable_csv(output / "selected_regions.csv", [dict(zip(keys, key, strict=True)) | row
                                                         for key, rows in selected.items() for row in rows],
                       keys + ("persistent_id",))
            export_fusion(output, fused)
        outputs.extend(root_scope | row | {"grid": grid} for row in sp)
        waves.extend(row | {"grid": grid} for row in sp_wave)
        spectra.extend(row | {"grid": grid} for row in sp_spectra)
        with measure(timings, "stage8_9_face_roi_normalization_estimation_seconds"):
            for window in windows:
                for method in METHODS:
                    row, signal, spectrum = score_window(window, roi, baseline[method], spectral, fusion.scale_floor)
                    pipeline = f"face_roi_{method}"
                    if row["detector_missing_samples"]:
                        row["estimate_status"] = "detection_or_input_failure"
                    outputs.append(root_scope | row | dict(grid=grid, pipeline=pipeline, window_index=window.index,
                                                          start_seconds=window.start, end_seconds=window.end))
                    waves.extend(dict(grid=grid, pipeline=pipeline, window_index=window.index, frame_index=i,
                                      decoder_seconds=clock[i][0],
                                      value=None if signal is None else float(signal[i - window.first_frame]))
                                 for i in range(window.first_frame, window.stop_frame))
                    spectra.extend(row | {"grid": grid} for row in spectrum_rows(spectrum, spectral, pipeline, window.index))
    rb.keyed_windows(outputs)
    (folder / "predictions.json").write_text(
        json.dumps(outputs, default=builtin_scalar, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    stable_csv(folder / "estimator_waveforms.csv", waves, ("grid", "pipeline", "window_index"))
    stable_csv(folder / "frequency_spectra.csv", spectra, ("grid", "pipeline", "window_index"))
    diagnostics = dict(grids=grids, lifecycle=lifecycle, timings=timings,
                       total_prediction_seconds=perf_counter() - started,
                       candidate_support=dict(samples=settings.length, pos_stride=1, chrom_stride=settings.length // 2),
                       superpixel_candidate_status={f"{k[0]}/{k[1]}": v for k, v in candidate_status.items()},
                       face_candidate_status={m: dict(Counter(b.status.tolist())) for m, b in baseline.items()})
    stage7.write_json(folder / "prediction_diagnostics.json", diagnostics)


def reference_results(frozen, digest, recording, rows, clock, config):
    primary, timing = rb.evaluate_reference(frozen, digest, recording, rows, config["max_reference_gap"])
    if recording["reference_clock"] is not None:
        return [("documented", primary)], timing
    # This descriptive sensitivity uses the supplied pairing and observed nominal zero only.
    # The primary validation policy remains unavailable absent documented synchronization.
    conditions = (recording["equal_reference_lengths"], recording["reference_first_seconds"] == 0,
                  clock[0] == (0.0, 0.0), rows, not recording["nonfinite_reference_timestamps"],
                  not recording["backwards_reference_steps"])
    if not all(conditions):
        return [("strict", primary)], timing
    conditional, conditional_timing = rb.evaluate_reference(
        frozen, digest, recording | {"reference_clock": ASSUMPTION}, rows, config["max_reference_gap"])
    results = [("strict", primary), (ACCURACY_POLICY, conditional)]
    metadata = conditional_timing["timing"]
    timing.update(conditional=conditional_timing, decoded_last_seconds=clock[len(clock)-1][0],
                  reference_last_minus_decoded_last_seconds=(
                      metadata["timestamp_end_seconds"] - clock[len(clock)-1][0]),
                  policy_note="The supplied pairing and zero origins are unverified. Accuracy is conditional only.")
    return results, timing


def verify_evaluation(rows, metrics):
    for item in metrics:
        matching = [r for r in rows if all(r[k] == item[k] for k in ("recording_id", "condition", "grid", "pipeline"))]
        signed = []
        for row in matching:
            if row["predicted_bpm"] is None or row["reference_bpm"] is None:
                if row["signed_error_bpm"] is not None or row["absolute_error_bpm"] is not None:
                    raise ValueError("Abstained or unreferenced prediction contributed an error")
                continue
            error = row["predicted_bpm"] - row["reference_bpm"]
            if row["signed_error_bpm"] != error or row["absolute_error_bpm"] != abs(error):
                raise ValueError("Stored window error mismatch")
            signed.append(error)
        if (item["planned_windows"] != len(matching) or item["evaluable_windows"] != len(signed)
                or item["predicted_windows"] != sum(r["predicted_bpm"] is not None for r in matching)):
            raise ValueError("Native window denominator mismatch")
        if signed:
            mae = math.fsum(map(abs, signed)) / len(signed)
            rmse = math.sqrt(math.fsum(error * error for error in signed) / len(signed))
            bias = math.fsum(signed) / len(signed)
            if (mae, rmse, bias) != (item["mae_bpm"], item["rmse_bpm"], item["bias_bpm"]):
                raise ValueError("Native metrics could not be reproduced exactly")


def evaluate(frozen, digest, output, recording, clock, config):
    rows = stage7.read_json(frozen / "predictions.json")
    if any(row["recording_id"] != recording["recording_id"] for row in rows):
        raise ValueError("Prediction cache contains another recording")
    policies, timing = reference_results(frozen, digest, recording, rows, clock, config)
    comparisons = stage7.read_json(protocol.OUTPUTS / "stage11_amended/stage11_config.json")["planned_comparisons"]
    all_windows, all_metrics, all_matches, all_matched_metrics, supports = [], [], [], [], []
    for policy, refs in policies:
        windows = rb.evaluate_predictions(rows, refs)
        metrics = rb.native_metrics(windows)
        matches = rb.matched(windows, comparisons)
        verify_evaluation(windows, metrics)
        for target, records in [(all_windows, windows), (all_metrics, metrics), (all_matches, matches),
                                (all_matched_metrics, list(rb.comparison_summary(matches)))]:
            target.extend({"evaluation_policy": policy} | row for row in records)
        supports.extend(dict(evaluation_policy=policy, grid=grid, start_seconds=start, end_seconds=end) | row
                        for (grid, start, end), row in refs.items())
    stable_csv(output / "robustness_windows.csv", all_windows, (*rb.WINDOW_KEY, "pipeline", "evaluation_policy"))
    stable_csv(output / "robustness_metrics.csv", all_metrics, ("recording_id", "grid", "pipeline", "evaluation_policy"))
    stable_csv(output / "matched_comparisons.csv", all_matches, (*rb.WINDOW_KEY, "comparison", "evaluation_policy"))
    stage7.write_json(output / "matched_metrics.json", all_matched_metrics)
    stage7.write_json(output / "reference_timing_diagnostics.json", timing | {"windows": supports})
    meaningful = policies[-1][0]
    return ([r for r in all_windows if r["evaluation_policy"] == meaningful],
            [r for r in all_metrics if r["evaluation_policy"] == meaningful],
            [r for r in all_matched_metrics if r["evaluation_policy"] == meaningful],
            timing, meaningful)


def display_name(pipeline):
    return {
        "face_roi_pos": "Face POS", "face_roi_chrom": "Face CHROM",
        "superpixel_pos": "SP POS", "superpixel_chrom": "SP CHROM",
    }[pipeline]


def finish_figure(figure, path):
    figure.savefig(path, dpi=140)
    plt.close(figure)


def accuracy_plots(plots, rows, metrics, label):
    fig, axes = plt.subplots(2, 3, figsize=(14, 8), layout="constrained")
    for i, grid in enumerate(rb.ANCHORS):
        window_axis, accuracy_axis, coverage_axis = axes[i]
        subset = [r for r in rows if r["grid"] == grid]
        refs = {r["start_seconds"]: r["reference_bpm"] for r in subset}
        if any(value is not None for value in refs.values()):
            window_axis.plot(sorted(refs), [refs[k] for k in sorted(refs)], "k--D", label="Reference")
        for pipeline in rb.PIPELINES:
            group = sorted((r for r in subset if r["pipeline"] == pipeline), key=lambda r: r["start_seconds"])
            window_axis.plot([r["start_seconds"] for r in group], [r["predicted_bpm"] for r in group],
                             marker="o", color=COLORS[pipeline], label=display_name(pipeline))
        window_axis.set(xlabel="Window start (s)", ylabel="BPM", title=f"{grid.capitalize()} grid")
        window_axis.legend(fontsize=8)
        values = {r["pipeline"]: r for r in metrics if r["grid"] == grid}
        x = np.arange(len(rb.PIPELINES))
        for shift, field, name in ((-.18, "mae_bpm", "MAE"), (.18, "rmse_bpm", "RMSE")):
            heights = [values.get(p, {}).get(field) for p in rb.PIPELINES]
            accuracy_axis.bar(x + shift, [np.nan if v is None else v for v in heights], .34, label=name)
        accuracy_axis.set(ylabel="Error (BPM)", title="Evaluable windows")
        accuracy_axis.legend(fontsize=8)
        for shift, field, name in ((-.18, "window_coverage", "Windows"), (.18, "sample_coverage", "Samples")):
            heights = [values.get(p, {}).get(field, np.nan) for p in rb.PIPELINES]
            coverage_axis.bar(x + shift, heights, .34, label=name)
        coverage_axis.set(ylim=(0, 1.1), ylabel="Fraction", title="Prediction availability")
        coverage_axis.legend(fontsize=8)
        for axis in (accuracy_axis, coverage_axis):
            axis.set_xticks(x, list(map(display_name, rb.PIPELINES)), rotation=15)
    recording = rows[0]["recording_id"] if rows else "Pilot"
    fig.suptitle(f"{recording} · {label.replace('_', ' ')}")
    finish_figure(fig, plots / "hr_error_coverage.png")


def signal_plots(plots, frozen):
    wave = read_rows(frozen / "estimator_waveforms.csv")
    spectra = read_rows(frozen / "frequency_spectra.csv")
    baseline_candidates = read_rows(frozen / "roi_candidate_samples.csv")
    for grid in rb.ANCHORS:
        fig, axes = plt.subplots(4, 2, figsize=(13, 10), layout="constrained")
        source = frozen / grid / stage8.FILES["traces"]
        with gzip.open(source, "rt", newline="", encoding="utf-8") as stream:
            constituents = [row for row in csv.DictReader(stream) if row.get("population") == "native"]
        for pipeline, (time_axis, frequency_axis) in zip(rb.PIPELINES, axes, strict=True):
            method = pipeline.split("_")[-1]
            scoped = [r for r in wave if r["grid"] == grid and r["pipeline"] == pipeline]
            valid = [r for r in scoped if r["value"] != ""]
            chosen = min((int(r["window_index"]) for r in valid), default=0)
            partial = [r for r in scoped if int(r["window_index"]) == chosen]
            if pipeline.startswith("superpixel"):
                shown = defaultdict(list)
                for row in constituents:
                    if row["method"] == method and int(row["window_index"]) == chosen and row["normalized_value"]:
                        shown[row["persistent_id"]].append(row)
                for track in shown.values():
                    time_axis.plot([float(r[CLOCK_FIELDS[0]]) for r in track], [float(r["normalized_value"]) for r in track],
                                   color="#aaaeb4", alpha=.35, linewidth=.7)
            elif partial:
                region = [baseline_candidates[int(r["frame_index"])] for r in partial]
                raw = np.array([float(r[f"{method}_value"]) if r[f"{method}_value"] else np.nan for r in region])
                finite = np.isfinite(raw)
                if finite.any() and np.std(raw[finite]) > 0:
                    raw[finite] = (raw[finite] - raw[finite].mean()) / raw[finite].std()
                    time_axis.plot([float(r["decoder_seconds"]) for r in region], raw, color="#aaaeb4", linewidth=.8)
            if partial and valid:
                time_axis.plot([float(r["decoder_seconds"]) for r in partial],
                               [float(r["value"]) if r["value"] else np.nan for r in partial], color=COLORS[pipeline])
            else:
                time_axis.text(.5, .5, "Waveform unavailable", ha="center", transform=time_axis.transAxes)
            density = [r for r in spectra if r["grid"] == grid and r["pipeline"] == pipeline
                       and int(r["window_index"]) == chosen]
            if density:
                frequency_axis.plot([float(r["frequency_hz"]) for r in density], [float(r["psd"]) for r in density],
                                    color=COLORS[pipeline])
            else:
                frequency_axis.text(.5, .5, "Spectrum unavailable", ha="center", transform=frequency_axis.transAxes)
            time_axis.set(title=f"{display_name(pipeline)} · window {chosen}", xlabel="Decoder seconds",
                          ylabel="Normalized amplitude")
            frequency_axis.set(xlabel="Frequency (Hz)", ylabel="PSD", xlim=(.7, 3.5))
        fig.suptitle(f"{grid.capitalize()} grid · gray candidates, colored estimator input")
        finish_figure(fig, plots / f"waveforms_spectra_{grid}.png")


def runtime_plot(plots, runtime):
    figure, axis = plt.subplots(figsize=(10, 5.5), layout="constrained")
    rows = [(k.replace("_seconds", "").replace("_", " "), v) for k, v in runtime.items()]
    axis.barh([key for key, _ in rows], [v for _, v in rows], color="#2d5ba0")
    axis.invert_yaxis()
    axis.set(xlabel="Wall seconds", title="Measured runtime by pipeline phase")
    finish_figure(figure, plots / "runtime.png")


def development_comparison(plots, metrics, evaluation):
    development = {r["pipeline"]: r for r in read_rows(protocol.OUTPUTS / "stage11_amended/comparison_metrics.csv")
                   if r["scope"] == "all_planned"}
    pilot = {r["pipeline"]: r for r in metrics if r["grid"] == "primary"}
    comparison = [{
        "pipeline": p, "development_mae_bpm": float(development[p]["mae_bpm"]),
        "development_rmse_bpm": float(development[p]["rmse_bpm"]),
        "development_planned": int(development[p]["planned_windows"]),
        "development_evaluable": int(development[p]["evaluable_windows"]),
        "pilot_mae_bpm": pilot.get(p, {}).get("mae_bpm"), "pilot_rmse_bpm": pilot.get(p, {}).get("rmse_bpm"),
        "pilot_planned": pilot.get(p, {}).get("planned_windows"), "pilot_evaluable": pilot.get(p, {}).get("evaluable_windows"),
    } for p in rb.PIPELINES]
    stage7.write_csv(evaluation / "development_comparison_descriptive.csv", comparison)
    fig, axes = plt.subplots(1, 2, figsize=(11, 4), layout="constrained")
    x = np.arange(len(comparison))
    for axis, metric in zip(axes, ("mae", "rmse"), strict=True):
        for shift, prefix, name in ((-.18, "development", "Development"), (.18, "pilot", "Pilot, conditional")):
            values = [row[f"{prefix}_{metric}_bpm"] for row in comparison]
            axis.bar(x + shift, [np.nan if value is None else value for value in values], .34, label=name)
        axis.set(ylabel=f"{metric.upper()} (BPM)")
        axis.set_xticks(x, list(map(display_name, rb.PIPELINES)), rotation=15)
        axis.legend()
    fig.suptitle("Descriptive primary-grid comparison · separate recordings and window sets")
    finish_figure(fig, plots / "development_descriptive.png")


def review_overlays(plots, extraction, rows):
    overlays = plots / "selected_region_overlays"
    overlays.mkdir()
    previews = {int(p.stem.split("_")[-1]): p for p in extraction.glob("pixels_*.png")}
    roi_rows = stage7.read_json(extraction / "roi_rgb.json")
    manifest = stage7.read_json(extraction / "label_maps/manifest.json")
    provenance = read_rows(extraction / "frame_provenance.csv")
    notes = []
    selected_rows = [r for r in rows if r["pipeline"].startswith("superpixel")]
    for chunk in manifest["chunks"]:
        wanted = [(i, index) for i, index in enumerate(chunk["frame_indices"]) if index in previews]
        if not wanted:
            continue
        with np.load(extraction / "label_maps" / chunk["filename"], allow_pickle=False) as data:
            maps = data["maps"]
            for i, index in wanted:
                label_map = maps[i]
                pixels = cv2.imread(str(previews[index]))
                if (rb.pixel_hash(label_map) != provenance[index]["label_sha256"]
                        or pixels is None or rb.pixel_hash(pixels) != provenance[index]["source_sha256"]):
                    raise ValueError(f"ROI or selection preview source is inconsistent at {index}")
                roi = roi_rows[index]
                decoder = float(provenance[index][CLOCK_FIELDS[0]])
                nominal = float(provenance[index][CLOCK_FIELDS[1]])
                for row in selected_rows:
                    start, end = row["start_seconds"], row["end_seconds"]
                    if not (start <= decoder < end and start <= nominal < end):
                        continue
                    # Use the predeclared midpoint nearest to this exact sample.
                    center = (start + end) / 2
                    if abs(decoder - center) >= 1 / float(provenance[index]["fps_metadata"]):
                        continue
                    picks, retained = np.isin(label_map, row["selected_ids"]), np.isin(label_map, row["retained_ids"])
                    image = rb.boundary_overlay(pixels, label_map)
                    image[picks] = (.55 * image[picks] + .45 * np.array([0, 207, 255])).astype(np.uint8)
                    image[retained] = (.55 * image[retained] + .45 * np.array([230, 210, 30])).astype(np.uint8)
                    box = roi["roi_xyxy"]
                    overlap = None
                    if box is not None:
                        left, top, right, bottom = box
                        if picks.any():
                            overlap = float(picks[top:bottom, left:right].sum() / picks.sum())
                        cv2.rectangle(image, (left, top), (right-1, bottom-1), (195, 160, 255), 1)
                    caption = f"{row['grid']} {row['pipeline']} {start:g}-{end:g}s | {row['estimate_status']}"
                    cv2.rectangle(image, (0, 0), (image.shape[1]-1, 25), (20, 20, 20), -1)
                    cv2.putText(image, caption, (7, 17), cv2.FONT_HERSHEY_SIMPLEX, .44, (255, 255, 255), 1,
                                cv2.LINE_AA)
                    name = f"{row['grid']}_{row['window_index']}_{row['pipeline']}_{index:04d}.png"
                    if not cv2.imwrite(str(overlays / name), image):
                        raise OSError("Failed to save a selection preview")
                    notes.append(dict(grid=row["grid"], window_index=row["window_index"], pipeline=row["pipeline"],
                                      frame_index=index, exact_source_png=previews[index].name, selected_ids=row["selected_ids"],
                                      retained_ids=row["retained_ids"], roi_status=roi["roi_status"],
                                      selected_pixel_fraction_in_conventional_roi=overlap, image=name))
    stable_csv(overlays / "review.csv", notes, ("grid", "window_index", "pipeline", "frame_index"))
    return notes


def detector_examples(plots, extraction, recording):
    """Use exact cached pixels or a hash-checked seek for a representative missing detection."""
    directory = plots / "roi_review"
    directory.mkdir()
    roi = stage7.read_json(extraction / "roi_rgb.json")
    provenance = read_rows(extraction / "frame_provenance.csv")
    by_status = defaultdict(list)
    for row in roi:
        by_status[row["roi_status"]].append(row["frame_index"])
    receipts = []
    capture = None
    try:
        for status, ids in sorted(by_status.items()):
            previews = [index for index in ids if (extraction / f"pixels_{index:04d}.png").exists()]
            index = (previews if previews else ids)[len(previews if previews else ids) // 2]
            descriptor = dict(status=status, frame_index=index, occurrences=len(ids), image=None)
            saved = extraction / f"pixels_{index:04d}.png"
            if saved.is_file():
                frame = cv2.imread(str(saved))
            else:
                if capture is None:
                    capture = cv2.VideoCapture(recording["video"], cv2.CAP_MSMF)
                ok, frame = (capture.read() if capture.set(cv2.CAP_PROP_POS_FRAMES, index) else (False, None))
                if not ok or int(capture.get(cv2.CAP_PROP_POS_FRAMES)) != index + 1:
                    frame = None
            if frame is not None and rb.pixel_hash(frame) == provenance[index]["source_sha256"]:
                observation = roi[index]
                for x, y, width, height in observation["detections"]:
                    cv2.rectangle(frame, (x, y), (x + width - 1, y + height - 1), (0, 210, 255), 2)
                if observation["roi_xyxy"] is not None:
                    left, top, right, bottom = observation["roi_xyxy"]
                    cv2.rectangle(frame, (left, top), (right - 1, bottom - 1), (44, 225, 75), 2)
                cv2.rectangle(frame, (0, 0), (frame.shape[1]-1, 26), (25, 25, 25), -1)
                cv2.putText(frame, f"Frame {index}  |  {status}", (8, 18), cv2.FONT_HERSHEY_SIMPLEX,
                            .52, (255, 255, 255), 1, cv2.LINE_AA)
                name = f"{status}_{index:04d}.png"
                if not cv2.imwrite(str(directory / name), frame):
                    raise OSError("Failed to save verified detector review image")
                descriptor["image"] = name
            receipts.append(descriptor)
    finally:
        if capture is not None:
            capture.release()
    stable_csv(directory / "detector_review.csv", receipts, ("status", "frame_index", "occurrences", "image"))
    return receipts


def receipt_paths(directory):
    return [path for path in directory.rglob("*") if path.is_file()]


def attempt(folder, kind):
    index = 1
    while (candidate := folder / f"{kind}_{index:02d}").exists():
        index += 1
    candidate.mkdir()
    return candidate


def native_failure_table(metrics):
    for row in metrics:
        status = ", ".join(f"{key} ({value})" for key, value in row["status_counts"].items())
        yield f"- {row['grid']} / {display_name(row['pipeline'])} · {status}"


def fmt(number, decimals=3):
    return "—" if number is None else f"{number:.{decimals}f}"


def write_report(folder, recording, extraction, prediction, evaluation, data):
    lifecycle = data["prediction_diagnostics"]["lifecycle"]
    metrics = data["metrics"]
    refs = data["reference_timing"].get("conditional", {}).get("timing")
    tests = data["tests"]
    evaluation_label = data["policy"].replace("_", " ")
    record = recording["recording_id"]
    selection_spans = {
        (grid, int(row["window_index"]), row["method"]): row["selected_frequency_span_hz"]
        for grid in rb.ANCHORS for row in read_rows(prediction / grid / "selection_decisions.csv")
        if row["population"] == "native"
    }
    lines = [
        f"# Stage 12B pilot verification · {record}", "",
        f"Processed all **{recording['frame_count']:,}** frames at {recording['fps']:.6f} FPS and "
        f"{recording['width']}×{recording['height']} through the frozen CPU SLIC/Farneback tracker. "
        "The face Haar worker shared the decoded bytes and produced a separate baseline RGB cache. "
        "Each cache was used by both POS and CHROM.", "",
        "## Inventory and synchronization", "",
        "The three supplied pairs have distinct file hashes relative to one another and the development inputs. "
        "Exact file hashes cannot establish subject independence or exclude overlap after re-encoding. "
        "Original dataset, subject IDs, session labels and acquisition synchronization remain unknown.", "",
        "The supplied three-row layout is compatible with the project reference loader. Dataset documentation "
        "describes PPG waveform and HR collection, while the origin of these specific files remains undocumented. "
        "[UBFC-RPPG dataset documentation](https://sites.google.com/view/ybenezeth/ubfcrppg)", "",
        f"The supplied reference spans {recording['reference_first_seconds']:.3f}–"
        f"{recording['reference_last_seconds']:.3f} s. The sequential decoder clock ends at "
        f"{data['last_decoded_seconds']:.7f} s. The primary validation policy treats synchronization as unavailable. "
        "The separate conditional comparison assumes the supplied pair shares nominal zero and integrates reported "
        "HR with the unchanged Stage 10 rule. Both clocks were checked before applying that assumption. "
        "Predictions and configuration were frozen and hashed before evaluating reference values.", "",
        *([f"Reference inspection after freeze found nonfinite values by channel of "
           f"{ {key: item['nonfinite'] for key, item in refs['nonfinite_values'].items()} }. "
           f"There were {refs['zero_length_interval_count']} duplicate reference timestamps."] if refs else []), "",
        "## Native predictions and conditional error", "",
        f"Evaluation policy shown is **{evaluation_label}**. Window coverage uses resolved predictions out of complete "
        "planned windows. Sample coverage measures usable waveform samples. The strict synchronization results are "
        "available in the same tables under a separate policy.", "",
        "| Grid | Pipeline | Planned | Resolved | Rejected or unavailable | Evaluable | Window coverage | Sample coverage | MAE | RMSE | Bias |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in metrics:
        n, valid = r["planned_windows"], r["predicted_windows"]
        lines.append(f"| {r['grid']} | {display_name(r['pipeline'])} | {n} | {valid} | {n-valid} | "
                     f"{r['evaluable_windows']} | {r['window_coverage']:.0%} | {r['sample_coverage']:.1%} | "
                     f"{fmt(r['mae_bpm'])} | {fmt(r['rmse_bpm'])} | {fmt(r['bias_bpm'])} |")
    lines += ["", "Errors are in BPM. Bias is prediction minus reference.", "", "### Exact matched comparisons", "",
              "| Grid | Comparison | Matched / planned | Matched MAE (BPM) |", "|---|---|---:|---|"]
    for matched in data["matched"]:
        errors = ", ".join(f"{display_name(k)} {v:.3f}" for k, v in matched["matched_mae"].items()) or "—"
        lines.append(f"| {matched['grid']} | {matched['comparison'].replace('_', ' ')} | "
                     f"{matched['matched_windows']} / {matched['planned_windows']} | {errors} |")
    lines += ["", "### Abstentions and excluded windows", "", *native_failure_table(metrics), ""]
    for grid, details in data["prediction_diagnostics"]["grids"].items():
        excluded = ", ".join(f"[{r['start_seconds']:g},{r['end_seconds']:g}) {r['reason']}" for r in details["exclusions"])
        lines.append(f"- {grid.capitalize()} planned {len(details['windows'])} complete windows. Exclusions were {excluded or 'none'}.")
    lines += [
        "", "## Tracking, selection and ROI", "",
        f"Observed {lifecycle['region_observations']:,} superpixels across frames and "
        f"{lifecycle['persistent_ids']:,} distinct persistent IDs. Tracking recorded {lifecycle['births']:,} births, "
        f"{lifecycle['retirements']:,} retirements, {lifecycle['single_frame_ids']:,} single-frame IDs, "
        f"and {lifecycle['ids_with_internal_gaps']} IDs with internal gaps. "
        f"Interframe retention was {lifecycle['interframe_retention']:.1%}.",
        f"Median lifetime was {lifecycle['track_lifetime_frames']['median']:.1f} frames "
        f"(p05–p95 {lifecycle['track_lifetime_frames']['p05']:.1f}–{lifecycle['track_lifetime_frames']['p95']:.1f}). "
        f"Median inherited confidence was {lifecycle['inherited_confidence']['median']:.3f} "
        f"(p05–p95 {lifecycle['inherited_confidence']['p05']:.3f}–{lifecycle['inherited_confidence']['p95']:.3f}). "
        f"Haar ROI coverage was {lifecycle['detector_status'].get('valid', 0)}/{recording['frame_count']} frames. "
        f"ROI status counts were {lifecycle['detector_status']}.", "",
        "| Grid | Window (s) | Pipeline | Eligible | Selected | Frequency span (Hz) | Retained | Fusion |",
        "|---|---|---|---:|---:|---:|---:|---|",
    ]
    for row in data["superpixel_windows"]:
        key = row["grid"], row["window_index"], row["method"]
        span = selection_spans[key]
        lines.append(f"| {row['grid']} | [{row['start_seconds']:g},{row['end_seconds']:g}) | "
                     f"{display_name(row['pipeline'])} | {row['eligible_count']} | {row['selected_count']} | "
                     f"{fmt(float(span) if span else None)} | {row['retained_count']} | "
                     f"{row['fusion_status']} |")
    review = [r for r in data["overlays"] if r["selected_pixel_fraction_in_conventional_roi"] is not None]
    overlap = distributions([r["selected_pixel_fraction_in_conventional_roi"] for r in review])
    lines += ["",
              f"The midpoint overlays use exact decoded pixels and matching map IDs. {len(review)} overlays had "
              "both selected pixels and a valid conventional ROI.",
              *([f"Selected pixel overlap with the conventional crop ranged from {overlap['minimum']:.1%} to "
                 f"{overlap['maximum']:.1%} across those overlays (median {overlap['median']:.1%})."] if review else []),
              "Selection outside that crop may include the subject or background. "
              "The images show the spatial evidence alongside abstentions.", "",
              "## Runtime, storage and regression", "",
              f"Extraction took {data['extraction_seconds'] / 60:.1f} min. Downstream prediction took "
              f"{data['prediction_diagnostics']['total_prediction_seconds']:.1f} s, and evaluation and diagnostic "
              f"plots took {data['evaluation_seconds']:.1f} s before final export. "
              f"The run stored {data['storage_bytes'] / 2**20:.1f} MiB before the final report and summary. "
              "The existing extraction timer measures CPU tracking and Stage 4 RGB together.",
              f"The regression suite ran {tests['tests_run']} tests with exit code {tests['exit_code']}.", "",
              "| Prepared recording | Frames | Estimated extraction min | Estimated extraction MiB |",
              "|---|---:|---:|---:|"]
    for budget in data["future_budget"]:
        lines.append(f"| {budget['recording_id']} | {budget['frames']} | {budget['extraction_minutes']:.1f} | "
                     f"{budget['extraction_mib']:.1f} |")
    lines += ["", "Estimates scale measured extraction linearly by frame count and exclude downstream analysis.", "",
              "## Interpretation and next runs", "",
              "The pilot describes one additional supplied recording. Subject independence and physiological "
              "generalization remain unverified. Recordings 03 and 04 are inventory-only. Their raw HR and PPG values "
              "remain sealed pending their own prediction freezes. Their timestamp gaps can affect reference support.", "",
              "Confirm original acquisition IDs, pair provenance, access permissions, and synchronization before "
              "treating these recordings as independent physiological validation. The development comparison is "
              "descriptive and keeps its original window denominators.", "",
              "Run each command from the project directory following approval for that recording.", ""]
    for later in ("recording_03", "recording_04"):
        lines.append("    " + protocol.powershell_command("stage12b.py", "--batch", folder.parent.name,
                                                         "--recording", later, "--approval", "12B"))
    lines += ["", "Resume from a verified completed stage by adding --resume to the relevant command.", "",
              f"[Inventory](../dataset_inventory.csv) · [Predictions and freeze]({prediction.name}/prediction_freeze.json) · "
              f"[Native metrics]({evaluation.name}/robustness_metrics.csv) · [Matched windows]({evaluation.name}/matched_comparisons.csv) · "
              f"[Reference timing]({evaluation.name}/reference_timing_diagnostics.json) · "
              f"[Runtime]({evaluation.name}/runtime.csv) · [Tests]({evaluation.name}/test_results.txt)", "",
              f"[HR, MAE, RMSE and coverage]({evaluation.name}/plots/hr_error_coverage.png) · "
              f"[Primary waveforms and spectra]({evaluation.name}/plots/waveforms_spectra_primary.png) · "
              f"[Secondary waveforms and spectra]({evaluation.name}/plots/waveforms_spectra_secondary.png) · "
              f"[Development recording comparison]({evaluation.name}/plots/development_descriptive.png) · "
              f"[Tracking map]({extraction.name}/clean_0000.png) · "
              f"[Exact overlay index]({evaluation.name}/plots/selected_region_overlays/review.csv) · "
              f"[Detector review]({evaluation.name}/plots/roi_review/detector_review.csv)"]
    with (folder / "verification_report.md").open("x", encoding="utf-8") as stream:
        stream.write("\n".join(lines) + "\n")


def publish_evaluation(folder, recording, source, prediction, evaluation, terminal, checkpoint):
    report = folder / "verification_report.md"
    if not report.exists():
        write_report(folder, recording, source, prediction, evaluation, terminal)
    name = ("stage12b_pilot_summary.json" if recording["recording_id"] == "recording_02"
            else f"{recording['recording_id']}_summary.json")
    summary = folder.parent / name
    if not summary.exists():
        stage7.write_json(summary, terminal)
    checkpoint(folder, "evaluation", [*receipt_paths(evaluation), report],
               dict(directory=evaluation.name, prediction_sha256=terminal["prediction_freeze_sha256"]))
    print(f"Stage 12B report: {report}", flush=True)


def complete(folder, recording, config, extraction_cache):
    # Import entry-point helpers after it has finished loading the frozen configuration.
    from stage12b import checkpoint, verified_checkpoint

    source = folder / extraction_cache["directory"]
    clock = read_clock(source / "frame_provenance.csv", recording)
    completed = verified_checkpoint(folder, "evaluation")
    if completed is not None:
        print(f"Stage 12B evaluation already verified: {folder / completed['directory']}", flush=True)
        return
    cached = verified_checkpoint(folder, "prediction")
    if cached is None:
        prediction = attempt(folder, "prediction")
        with guard_reference(recording["reference"], protocol.OUTPUTS / "stage10"), \
                guard_reference(protocol.REFERENCE, protocol.OUTPUTS / "stage10"):
            stage7.write_json(prediction / "stage12_config.json", stage7.read_json(folder / "stage12_config.json"))
            stage7.write_json(prediction / "stage12_protocol.json", stage7.read_json(folder / "stage12_protocol.json"))
            stage7.write_json(prediction / "recording_manifest.json", recording)
            stage7.write_json(prediction / "extraction_manifest.json", extraction_cache)
            stage7.write_json(prediction / "analysis_provenance.json", dict(
                command=protocol.command(*sys.argv),
                analysis_source_sha256=sha256_file(Path(__file__)),
                recording_id=recording["recording_id"]))
            print(f"Computing both grids from the shared RGB caches: {prediction.name}", flush=True)
            produce(prediction, source, clock, recording, config, extraction_cache["results"])
            digest = rb.freeze(prediction, receipt_paths(prediction))
        cached = checkpoint(folder, "prediction", receipt_paths(prediction),
                            dict(directory=prediction.name, freeze_sha256=digest,
                                 extraction_sha256=sha256_file(folder / "extraction_checkpoint.json")))
    elif cached["extraction_sha256"] != sha256_file(folder / "extraction_checkpoint.json"):
        raise ValueError("Prediction cache belongs to a different extraction")
    prediction = folder / cached["directory"]
    for previous in sorted(folder.glob("evaluation_*/summary.json"), reverse=True):
        terminal = stage7.read_json(previous)
        if (terminal["recording_id"] == recording["recording_id"]
                and terminal["prediction_freeze_sha256"] == cached["freeze_sha256"]
                and terminal["status"] == "completed_single_recording" and terminal["tests"]["exit_code"] == 0):
            print(f"Reusing completed evaluation: {previous.parent.name}", flush=True)
            publish_evaluation(folder, recording, source, prediction, previous.parent, terminal, checkpoint)
            return
    evaluation = attempt(folder, "evaluation")
    tests = protocol.write_test_log(evaluation)
    if tests["exit_code"] or tests["tests_run"] is None or tests["tests_run"] < 134:
        raise RuntimeError(f"Regression checks did not pass. See {evaluation / 'test_results.txt'}")
    print("Prediction freeze verified. Evaluating the reference and building diagnostics.", flush=True)
    started = perf_counter()
    plots = evaluation / "plots"
    plots.mkdir()
    timings = {}
    with measure(timings, "reference_evaluation_and_exports_seconds"):
        rows, metrics, matched, reference_timing, policy = evaluate(
            prediction, cached["freeze_sha256"], evaluation, recording, clock, config)
    with measure(timings, "diagnostic_plots_and_overlays_seconds"):
        accuracy_plots(plots, rows, metrics, policy)
        signal_plots(plots, prediction)
        development_comparison(plots, metrics, evaluation)
        overlays = review_overlays(plots, source, rows)
        detection_review = detector_examples(plots, source, recording)
    diag = stage7.read_json(prediction / "prediction_diagnostics.json")
    extraction = extraction_cache["results"]
    total_extract = extraction["wall_seconds"]
    phases = extraction["phases"]
    extraction_phases = phases | {"cache_write_and_other_extraction_seconds": max(0, total_extract - sum(phases.values()))}
    runtime = extraction_phases | diag["timings"] | timings
    stage7.write_csv(evaluation / "runtime.csv", [
        dict(phase=phase, wall_seconds=seconds) for phase, seconds in runtime.items()])
    runtime_plot(plots, runtime)
    extraction_bytes = sum((folder / path).stat().st_size for path in extraction_cache["files"])
    inventory = read_rows(folder.parent / "dataset_inventory.csv")
    forecast = [dict(recording_id=r["recording_id"], frames=int(r["frame_count"]),
                     extraction_minutes=total_extract / recording["frame_count"] * int(r["frame_count"]) / 60,
                     extraction_mib=extraction_bytes / recording["frame_count"] * int(r["frame_count"]) / 2**20)
                for r in inventory if r["recording_id"] != recording["recording_id"]]
    stage7.write_csv(evaluation / "future_runtime_budget.csv", forecast)
    terminal = dict(
        stage="12B", status="completed_single_recording", recording_id=recording["recording_id"],
        subject_provenance="Unknown", policy=policy, metrics=metrics, matched=matched,
        superpixel_windows=[r for r in rows if r["pipeline"].startswith("superpixel")],
        prediction_diagnostics=diag, reference_timing=reference_timing, overlays=overlays,
        detector_review=detection_review,
        tests=tests, regression_test_log=str(evaluation / "test_results.txt"),
        extraction_seconds=total_extract, extraction_bytes=extraction_bytes,
        evaluation_seconds=perf_counter()-started, future_budget=forecast,
        last_decoded_seconds=clock[len(clock)-1][0], storage_bytes=sum(p.stat().st_size for p in receipt_paths(folder)),
        prediction_freeze_sha256=cached["freeze_sha256"], runtime_seconds=runtime,
        limitations=["Single additional recording with unverified subject provenance and synchronization",
                     "Errors are conditional on the nominal shared zero origin",
                     "Tracking and full-region RGB share one extraction timer"])
    stage7.write_json(evaluation / "summary.json", terminal)
    publish_evaluation(folder, recording, source, prediction, evaluation, terminal, checkpoint)
