"""Stage 5: extract separate native candidates from saved RGB observations."""

import argparse
from collections import Counter, defaultdict
import csv
from dataclasses import asdict
import gzip
import json
from pathlib import Path
import sys
from time import perf_counter

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import scipy

from src.candidate_signals import Extractor, RGB_FIELDS, Settings, check_timing, runs
from src.label_storage import sha256_file
from src.rgb_extraction import iter_rgb_observations


TIMES = ("decoder_timestamp_seconds", "nominal_timestamp_seconds")
METADATA = (
    "local_id", "birth_frame", "match_status", "observation_valid", "spatial_valid",
    "temporal_match_valid", "correspondence_score_available", "tracking_confidence",
    "area_pixels", "centroid_x_pixels", "centroid_y_pixels", "supported_rgb_eligible",
    "tracking_valid_pixel_fraction", "spatial_only",
)
METHODS = ("pos", "chrom")
PROBES = {68: "Forehead", 80: "Cheek / under-eye", 52: "Hair / forehead boundary",
          76: "Wall", 15: "Background", 2368: "Short track", 12: "Single observation"}
DURATIONS = (1.6, 5, 10, 20)
ROW_FIELDS = ("frame_index", *TIMES, *RGB_FIELDS, *METADATA, "input_status")


class SavedStream:
    def __init__(self, source, run, stream):
        self.key = (source, run, stream)
        self.tracks = defaultdict(list)
        self.frame_times = {}
        self.previous_key = None

    def append(self, pid, row):
        frame = row["frame_index"]
        key = (frame, pid)
        timestamps = tuple(row[name] for name in TIMES)
        # Prior stages guarantee frame order but local IDs need not follow persistent ID order.
        if self.previous_key is None or self.previous_key[0] != frame:
            if self.previous_key is not None and frame < self.previous_key[0]:
                raise ValueError(f"Out-of-order frame in {self.key}: {frame}")
        track = self.tracks[pid]
        if track and track[-1][0] == frame:
            raise ValueError(f"Duplicate observation in {self.key}: {key}")
        if self.frame_times.setdefault(frame, timestamps) != timestamps:
            raise ValueError(f"Conflicting timestamps in {self.key}: {frame}")
        self.previous_key = key
        track.append(tuple(row.get(name) for name in ROW_FIELDS))

    def timing(self, fps):
        return {name: check_timing({frame: times[i] for frame, times in self.frame_times.items()}, fps)
                for i, name in enumerate(TIMES)}


def stage4_stream(path):
    stream = SavedStream("stage4", "original_cpu_stage3", "full_region")
    for row in iter_rgb_observations(path):
        row["input_status"] = (
            "valid" if row["observation_valid"] and row["spatial_valid"] else "invalid_observation"
        )
        stream.append(row["persistent_id"], row)
    return stream


def stage32_streams(root, hashes):
    def register(path):
        hashes[path] = sha256_file(path)
        return path

    manifest = register(root / "stage3_2_summary.json")
    reviewed = json.loads(manifest.read_text(encoding="utf-8"))["matched_segments"]
    streams = []
    pairings = {}
    for phase in ("prefix", "motion"):
        probes = reviewed[phase]["location_probes"]
        phase_streams = []
        pairings[phase] = {}
        for directory_variant, review_variant in (("baseline", "baseline"), ("repair", "propagation_repair")):
            run = f"{phase}_{directory_variant}"
            path = register(root / run / "region_tracking_metadata.csv")
            full = SavedStream("stage3_2", run, "full_region")
            supported = SavedStream("stage3_2", run, "eligible_supported")
            pairings[phase][run] = {name: item["variants"][review_variant] for name, item in probes.items()}
            with path.open(newline="", encoding="utf-8") as file:
                for row in csv.DictReader(file):
                    row["frame_index"] = int(row["source_frame_index"])
                    for name in TIMES:
                        row[name] = float(row[name])
                    for name in ("spatial_valid", "temporal_match_valid", "supported_rgb_eligible", "spatial_only"):
                        row[name] = {"True": True, "False": False}[row[name]]
                    row["correspondence_score_available"] = bool(row["tracking_confidence"])
                    row["input_status"] = "valid" if row["spatial_valid"] else "invalid_observation"
                    for stream, prefix in ((full, "full"), (supported, "supported")):
                        input_row = {**row, **{field: float(row[f"{prefix}_{field}"])
                                              if row[f"{prefix}_{field}"] else np.nan for field in RGB_FIELDS}}
                        if stream is supported and row["spatial_valid"] and not row["supported_rgb_eligible"]:
                            input_row["input_status"] = "unsupported_observation"
                        stream.append(int(row["persistent_id"]), input_row)
            phase_streams.extend((full, supported))
        if any(stream.frame_times != phase_streams[0].frame_times for stream in phase_streams[1:]):
            raise ValueError(f"Stage 3.2 {phase} tables have differing frame clocks")
        streams.extend(phase_streams)
    return streams, pairings


def availability(segments, seconds, time, fps):
    count = max((part.stop - part.start for part in segments), default=0)
    span = max((float(time[part.stop - 1] - time[part.start]) for part in segments), default=0.0)
    return count >= int(np.ceil(seconds * fps)), span + 1e-6 >= seconds


def summarize(track, pid, frames, time, status, segments, candidates, fps):
    valid = {method: result.count > 0 for method, result in candidates.items()}
    joint = valid["pos"] & valid["chrom"]
    groups = {"input": segments, "joint": runs(frames, joint)}
    groups.update({method: runs(frames, mask) for method, mask in valid.items()})
    summary = {
        "persistent_id": pid, "observations": len(track), "first_frame": int(frames[0]),
        "last_frame": int(frames[-1]), "track_elapsed_seconds": float(time[-1] - time[0]),
        "input_valid_samples": int(np.count_nonzero(status == "valid")),
        "input_valid_runs": len(segments), "joint_usable_samples": int(np.count_nonzero(joint)),
        "unavailable_correspondence_samples": sum(not row[ROW_FIELDS.index("correspondence_score_available")]
                                                  for row in track),
        "input_status_counts": dict(Counter(status)),
    }
    for method, result in candidates.items():
        summary.update({
            f"{method}_usable_samples": int(np.count_nonzero(valid[method])),
            f"{method}_usable_windows": result.windows["usable"],
            f"{method}_window_counts": dict(result.windows),
            f"{method}_sample_status_counts": dict(Counter(result.status)),
        })
    for name, slices in groups.items():
        summary[f"{name}_max_run_samples"] = max((part.stop - part.start for part in slices), default=0)
        summary[f"{name}_max_run_elapsed_seconds"] = max(
            (float(time[part.stop - 1] - time[part.start]) for part in slices), default=0.0
        )
        for seconds in DURATIONS:
            count_ok, span_ok = availability(slices, seconds, time, fps)
            summary[f"{name}_samples_{seconds:g}s"] = count_ok
            summary[f"{name}_span_{seconds:g}s"] = span_ok
    return summary


def finite(value):
    return value if np.isfinite(value) else None


def save_stream(stream, extractor, sample_writer, track_file, rejected_writer, probe_ids):
    timing = stream.timing(extractor.settings.fps)
    regular = all(clock["regular"] for clock in timing.values())
    aggregate = Counter()
    statuses = defaultdict(Counter)
    windows = defaultdict(Counter)
    runtime = Counter()
    probe_data = {}
    track_writer = None
    for pid, track in sorted(stream.tracks.items()):
        frames = np.array([row[0] for row in track])
        time = np.array([row[1] for row in track])
        rgb = np.array([row[3:6] for row in track], dtype=np.float64)
        status, segments, candidates = extractor.extract(frames, rgb, [row[-1] for row in track], regular)
        summary = summarize(track, pid, frames, time, status, segments, candidates, extractor.settings.fps)
        if track_writer is None:
            track_writer = csv.DictWriter(track_file, ["source", "run", "stream", *summary])
            if track_file.tell() == 0:
                track_writer.writeheader()
        track_writer.writerow(dict(zip(("source", "run", "stream"), stream.key)) | {
            key: json.dumps(value, sort_keys=True) if isinstance(value, dict) else value
            for key, value in summary.items()
        })

        for key, value in summary.items():
            if key.endswith("usable_samples") or isinstance(value, bool):
                aggregate[key] += value
        aggregate["observations"] += len(track)
        aggregate["ids"] += 1
        aggregate["ids_with_complete_input_window"] += summary["input_max_run_samples"] >= extractor.settings.length
        aggregate["input_valid_samples"] += summary["input_valid_samples"]
        aggregate["unavailable_correspondence_samples"] += summary["unavailable_correspondence_samples"]
        statuses["input"].update(status)
        for method, result in candidates.items():
            runtime[method] += result.seconds
            statuses[method].update(result.status)
            windows[method].update(result.windows)
            rejected_writer.writerows((*stream.key, pid, method, frames[index], reason)
                                     for index, reason in sorted(result.rejected_windows))

        for index, row in enumerate(track):
            values = [finite(value) for value in row[3:6]]
            record = [*stream.key, pid, *row[:3], *values, *row[6:-1], status[index]]
            for result in candidates.values():
                record.extend((finite(result.values[index]), result.count[index] > 0, result.count[index],
                               result.weight[index], result.status[index]))
            sample_writer.writerow(record)
        if pid in probe_ids:
            probe_data[pid] = (frames, time, rgb, status, candidates, summary)
    coverage = {key: aggregate[key] / aggregate["observations"] for key in
                ("input_valid_samples", "pos_usable_samples", "chrom_usable_samples", "joint_usable_samples")}
    return {"frames": len(stream.frame_times), "timing": timing, "counts": dict(aggregate),
            "coverage_fractions": coverage, "sample_status_counts": statuses,
            "window_counts": windows, "method_seconds": dict(runtime)}, probe_data


def draw(axis, frames, time, samples, mask, **style):
    values = np.where(mask, samples, np.nan)
    # Insert missing frames so traces also break where the input has no row at all.
    gaps = np.flatnonzero(np.diff(frames) != 1) + 1
    axis.plot(np.insert(time, gaps, np.nan), np.insert(values, gaps, np.nan), **style)


def plot_primary(folder, probes):
    for pid, (frames, time, rgb, status, candidates, _) in probes.items():
        joint = (candidates["pos"].count > 0) & (candidates["chrom"].count > 0)
        joint_runs = runs(frames, joint)
        columns = 2 if joint_runs else 1
        fig, axes = plt.subplots(4, columns, figsize=(12 if joint_runs else 8, 7),
                                 squeeze=False, sharex="col", layout="constrained")
        for column in range(columns):
            selection = np.ones(len(frames), dtype=bool)
            if column:
                longest = max(joint_runs, key=lambda part: part.stop - part.start)
                zoom_start = time[longest.start]
                zoom_end = min(zoom_start + 5, time[longest.stop - 1])
                selection = joint & (time >= zoom_start) & (time <= zoom_end)
                if zoom_end > zoom_start:
                    axes[0, column].set_xlim(zoom_start, zoom_end)
            axes[0, column].set_title("Full observed span" if column == 0 else "First 5 s of longest joint run")
            for channel, color in enumerate(("tab:red", "tab:green", "tab:blue")):
                draw(axes[0, column], frames, time, rgb[:, channel], selection & (status == "valid"),
                     color=color, label="RGB"[channel], marker="." if len(time) < 10 else None)
            axes[0, column].legend(loc="upper right", ncol=3)
            axes[0, column].set_ylabel("RGB level")
            for row, (method, result) in enumerate(candidates.items(), 1):
                draw(axes[row, column], frames, time, result.values, selection & (result.count > 0),
                     color=("tab:purple" if method == "pos" else "tab:orange"))
                axes[row, column].set_ylabel(f"{method.upper()} sum")
            for level, (label, valid) in enumerate((("Input", status == "valid"),
                    ("POS", candidates["pos"].count > 0), ("CHROM", candidates["chrom"].count > 0),
                    ("Joint", joint))):
                axes[3, column].scatter(time[selection & valid], np.full(np.count_nonzero(selection & valid), level),
                                        s=3)
            axes[3, column].set(yticks=range(4), yticklabels=("Input", "POS", "CHROM", "Joint"),
                                ylim=(-0.5, 3.5), xlabel="Video decoder time (s)")
        for ax in axes.flat:
            ax.grid(alpha=0.22)
        fig.suptitle(f"Stage 4 ID {pid} | {PROBES[pid]}")
        fig.savefig(folder / f"track_{pid:05d}.png", dpi=140)
        plt.close(fig)


def plot_paired(folder, pairings, by_stream):
    counts = {}
    for phase, by_run in pairings.items():
        probe_names = list(next(iter(by_run.values())))
        plot_counts = {}
        fig, axes = plt.subplots(len(probe_names), 4, figsize=(15, 2.1 * len(probe_names)),
                                 squeeze=False, sharex=True, layout="constrained")
        for j, (run, locations) in enumerate(by_run.items()):
            plot_counts[run] = {}
            for row, name in enumerate(probe_names):
                match = locations[name]
                pid = match["persistent_id"]
                full = by_stream[("stage3_2", run, "full_region")][pid]
                supported = by_stream[("stage3_2", run, "eligible_supported")][pid]
                if not np.array_equal(full[0], supported[0]) or not np.array_equal(full[1], supported[1]):
                    raise ValueError(f"Misaligned full and supported RGB for {run} ID {pid}")
                plot_counts[run][name] = {"id": pid, "initial_overlap_iou": match["initial_overlap_iou"]}
                for k, method in enumerate(METHODS):
                    ax = axes[row, 2 * j + k]
                    first, second = full[4][method], supported[4][method]
                    mutual = (first.count > 0) & (second.count > 0)
                    plot_counts[run][name][method] = {
                        "full_usable": int(np.count_nonzero(first.count)),
                        "supported_usable": int(np.count_nonzero(second.count)),
                        "mutual_usable": int(np.count_nonzero(mutual)),
                    }
                    draw(ax, *full[:2], first.values, mutual, label="Full", color="tab:blue")
                    draw(ax, *supported[:2], second.values, mutual, label="Supported", color="tab:orange")
                    ax.set_title(f"{run.split('_')[1].title()} {method.upper()} · ID {pid} · {mutual.sum()} paired",
                                 fontsize=9)
                    ax.grid(alpha=0.22)
                    if j == k == 0:
                        ax.set_ylabel(f"{name.capitalize()}\nNative sum")
                    if row == 0 and j == k == 0:
                        ax.legend(fontsize=8)
        fig.supxlabel("Absolute video decoder time (s)")
        fig.suptitle(f"{phase.title()} segment | Full vs supported RGB candidates on mutually valid samples")
        fig.savefig(folder / f"{phase}_paired.png", dpi=140, bbox_inches="tight", pad_inches=0.12)
        plt.close(fig)
        counts[phase] = plot_counts
    return counts


def make_report(summary):
    streams = summary["streams"]
    primary = streams["stage4/original_cpu_stage3/full_region"]
    counts = primary["counts"]
    timing = primary["timing"][TIMES[0]]
    settings = summary["configuration"]
    text = [
        "# Stage 5 POS and CHROM verification", "",
        f"Stage 4 supplied **{counts['observations']:,} observations** across **{counts['ids']:,} IDs** "
        f"and **{primary['frames']:,} frames**. Decoder timestamps span {timing['first_to_last_seconds']:.9f} s. "
        f"The measured clock is {timing['measured_fps']:.9f} FPS, with "
        f"{timing['max_period_error_fraction']:.2e} maximum fractional interval error and "
        f"{timing['max_drift_seconds']:.2e} s maximum drift. "
        f"Processing uses the verified {settings['fps']:.6f} FPS video clock and absolute frame indices.", "",
        f"The shared window is **{settings['window_samples']} samples**, calculated by rounding "
        "up to the next whole sample and then to an even length (for exact 50% CHROM overlap). "
        f"Its first-to-last span is **{settings['window_elapsed_seconds']:.6f} s**. "
        f"**{counts['ids_with_complete_input_window']:,}** IDs contain a complete input window. "
        "The timing check requires strictly increasing times, interval errors within 2%, "
        "and cumulative drift within 0.25 frame periods for both decoder and nominal clocks.", "",
        "## Native coverage", "",
        "| Source / run / stream | Rows | Input valid | POS | CHROM | Both methods |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for key, stream in streams.items():
        rows = stream["counts"]["observations"]
        coverage = " | ".join(f"{stream['counts'][name]:,} ({fraction:.2%})"
                              for name, fraction in stream["coverage_fractions"].items())
        text.append(f"| {key} | {rows:,} | {coverage} |")
    clip_detail = ""
    if summary["stage32_paired_probes"]:
        clip_detail = (" Control and repaired tracks retain separate identities. In their paired plots, full and "
                       "supported curves share mutually valid timestamps within each method and run. "
                       "Initial-overlap mappings, IDs, and paired counts are in the summary.")
    text += [
        "", f"Stage 3.2 status: {summary['stage32_status']}. Its matched short clips are approximately "
        f"five seconds and cannot support the planned 20-second comparison.{clip_detail}", "",
        "## Continuous availability in Stage 4", "",
        "Cells show IDs meeting the sample threshold / IDs meeting the elapsed threshold. "
        "Sample thresholds use ceil(seconds × FPS). Elapsed thresholds use last minus first decoder time "
        "within one contiguous run (1 µs comparison tolerance). The 1.6 s sample threshold and the "
        "configured algorithm window can diverge when rounding to an even length is required.", "",
        "| Seconds | Required samples | RGB input | POS | CHROM | Joint |",
        "|---:|---:|---:|---:|---:|---:|",
    ]
    for seconds in DURATIONS:
        cells = [f"{counts[f'{name}_samples_{seconds:g}s']} / {counts[f'{name}_span_{seconds:g}s']}"
                 for name in ("input", "pos", "chrom", "joint")]
        text.append(f"| {seconds:g} | {int(np.ceil(seconds * settings['fps']))} | " + " | ".join(cells) + " |")
    text += [
        "", "## Fixed diagnostic probes", "",
        "| ID | Stage 4 region | RGB rows | POS valid | CHROM valid | Joint valid | Longest joint span (s) |",
        "|---:|---|---:|---:|---:|---:|---:|",
    ]
    for pid, probe in summary["primary_probes"].items():
        text.append(f"| {pid} | {PROBES[pid]} | {probe['observations']} | {probe['pos_usable_samples']} | "
                    f"{probe['chrom_usable_samples']} | {probe['joint_usable_samples']} | "
                    f"{probe['joint_max_run_elapsed_seconds']:.3f} |")
    text += [
        "", "## Processing and storage", "",
        "- POS uses one-frame stride, the Wang et al. projection, population standard deviations "
        "(ddof=0), local waveform centering and canonical unnormalized overlap-add. "
        "[Wang et al.](https://doi.org/10.1109/TBME.2016.2609282)",
        f"- CHROM filters both projections before computing alpha. It uses a Butterworth prototype "
        f"of order {settings['order']} (bandpass degree {2 * settings['order']} per pass), "
        f"{settings['low_hz']:g}–{settings['high_hz']:g} Hz single-pass cutoffs, double-pass zero-phase filtering "
        f"in second-order sections and {settings['chrom_padlen']}-sample odd extension derived within each window. "
        "Symmetric Hann-weighted sums use exact 50% overlap. The unprocessed trailing partial window and "
        "zero-Hann-weight endpoints are unavailable. This implementation adapts the toolbox's filter band "
        "and numerical representation. [de Haan and Jeanne](https://doi.org/10.1109/TBME.2013.2266196) "
        "[rPPG-Toolbox implementation](https://github.com/ubicomplab/rPPG-Toolbox/blob/main/unsupervised_methods/methods/CHROME_DEHAAN.py)",
        f"- Both methods use float64 RGB, a mean intensity floor of {settings['intensity_floor']:g} "
        f"and a population standard-deviation floor of {settings['projection_floor']:g} for each projection "
        "and the combined candidate. Invalid or missing observations split runs. There is no interpolation "
        "or shared postfilter. Method sample and rejected-window reasons are recorded.",
        "- Sample CSV rows use source/run/stream/frame/ID keys. Optional clip frame indices and "
        "timestamps are absolute, while optional birth_frame retains the source table's segment-relative value. "
        "A missing optional observation_valid field remains blank. Birth and initial observations can supply "
        "valid RGB with unavailable correspondence. Candidate values are blank where invalid. "
        "CHROM counts include strictly positive Hann contributions and its weights sum those contributions.",
        "- The primary table is streamed once into per-ID tuples. Computation uses vectorized windows "
        "within one run at a time on the CPU. Only fixed probes retain traces for plotting.",
        "- Full Stage 4 RGB comes from the original CPU Stage 3 maps and has changing pixel support "
        "without per-pixel validity masks. Stage 3.2 repair improved some abrupt changes and increased "
        "spatial-only births, with gradual drift still observed. Every-frame SLIC remains provisional.",
        "", "## Runtime and integrity", "",
    ]
    text.extend(f"- {name}: {value:.3f} s" for name, value in summary["runtime_seconds"].items())
    text += [
        "", f"Verified unchanged SHA-256 digests for {len(summary['input_sha256'])} selected inputs. "
        "Digests and output inventory are in [stage5_summary.json](stage5_summary.json).",
        f"Python {summary['software']['python']}, NumPy {np.__version__}, SciPy {scipy.__version__}, "
        f"Matplotlib {matplotlib.__version__}.", "",
        "## Commands and tests", "",
        "```powershell",
        f"..\\.venv-cuda\\Scripts\\python.exe -m pip install --no-deps scipy=={scipy.__version__}",
        "..\\.venv-cuda\\Scripts\\python.exe -m unittest discover -s tests -v",
        summary["command"], "```", "",
        summary["tests"]["result"], "",
        "Source changes: `stage5.py`, `src/candidate_signals.py`, "
        "`tests/test_candidate_signals.py`, `requirements.cuda.txt` and the README Stage 5 section.", "",
    ]
    return "\n".join(text)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("outputs/stage4/rgb_observations.csv.gz"))
    parser.add_argument("--input-summary", type=Path, help="Stage 4 provenance JSON (default: beside input)")
    parser.add_argument("--output", type=Path, default=Path("outputs/stage5"), help="New directory")
    parser.add_argument("--stage32", type=Path, help="Optional saved Stage 3.2 validation directory")
    parser.add_argument("--stage32-only", action="store_true", help="Process only the optional saved short clips")
    parser.add_argument("--window-seconds", type=float, default=1.6)
    parser.add_argument("--low-hz", type=float, default=0.7)
    parser.add_argument("--high-hz", type=float, default=3.5)
    parser.add_argument("--filter-order", type=int, default=3)
    parser.add_argument("--test-log", type=Path, help="Recorded unittest output for reporting")
    args = parser.parse_args()
    if args.output.exists():
        parser.error(f"Output already exists: {args.output}. Choose a new directory.")
    if args.stage32_only and args.stage32 is None:
        parser.error("--stage32-only requires --stage32")
    started = perf_counter()
    input_summary = args.input_summary or args.input.with_name("stage4_summary.json")
    hashes = {input_summary: sha256_file(input_summary)}
    if not args.stage32_only:
        hashes[args.input] = sha256_file(args.input)
    provenance = json.loads(input_summary.read_text(encoding="utf-8"))
    if provenance["schema"]["format"] != "temporal-superpixel-rgb-v1":
        raise ValueError("Unsupported Stage 4 provenance schema")
    settings = Settings(float(provenance["fps_metadata"]), args.window_seconds, args.low_hz,
                        args.high_hz, args.filter_order)
    if (not np.isfinite([settings.fps, settings.seconds, settings.low_hz, settings.high_hz]).all()
            or settings.seconds <= 0 or not 0 < settings.low_hz < settings.high_hz < settings.fps / 2
            or settings.order < 1):
        parser.error("Require a positive window/order and 0 < low_hz < high_hz < video Nyquist")
    extractor = Extractor(settings)
    read_started = perf_counter()
    primary = None if args.stage32_only else stage4_stream(args.input)
    streams = [primary] if primary else []
    pairings = {}
    clip_status = "Optional short clips were not requested"
    if args.stage32:
        try:
            secondary, pairings = stage32_streams(args.stage32, hashes)
        except (OSError, ValueError, KeyError, TypeError) as error:
            if args.stage32_only:
                raise ValueError(f"Optional tables could not be loaded: {error}") from error
            clip_status = f"Optional tables could not be loaded ({error})"
        else:
            streams.extend(secondary)
            clip_status = "Processed saved prefix and motion tables"
    load_seconds = perf_counter() - read_started
    args.output.mkdir(parents=True, exist_ok=False)
    plots = args.output / "plots"
    plots.mkdir()
    table_header = ["source", "run", "stream", "persistent_id", *ROW_FIELDS]
    table_header.extend(f"{method}_{field}" for method in METHODS
                        for field in ("value", "valid", "count", "weight", "status"))
    diagnostics = {}
    by_stream = {}
    with (gzip.open(args.output / "candidate_signals.csv.gz", "wt", newline="", encoding="utf-8",
                    compresslevel=3) as samples,
          (args.output / "track_candidate_summary.csv").open("w", newline="", encoding="utf-8") as tracks,
          gzip.open(args.output / "rejected_windows.csv.gz", "wt", newline="", encoding="utf-8") as rejected):
        sample_writer = csv.writer(samples)
        sample_writer.writerow(table_header)
        rejected_writer = csv.writer(rejected)
        rejected_writer.writerow(("source", "run", "stream", "persistent_id", "method", "start_frame", "reason"))
        for stream in streams:
            if stream is primary:
                probe_ids = PROBES
            else:
                phase = stream.key[1].split("_")[0]
                probe_ids = {v["persistent_id"] for v in pairings[phase][stream.key[1]].values()}
            diagnostics["/".join(stream.key)], by_stream[stream.key] = save_stream(
                stream, extractor, sample_writer, tracks, rejected_writer, probe_ids
            )
    if primary:
        plot_primary(plots, by_stream[primary.key])
    comparison = {}
    if pairings:
        (plots / "stage3_2").mkdir()
        comparison = plot_paired(plots / "stage3_2", pairings, by_stream)
    if any(sha256_file(path) != digest for path, digest in hashes.items()):
        raise RuntimeError("Selected input artifacts changed during processing")
    tests = {"result": "No unittest log was provided."}
    if args.test_log:
        log = args.test_log.read_text(encoding="utf-8-sig")
        tests["result"] = " ".join(log.strip().splitlines()[-3:]).strip()
        (args.output / "unittest.log").write_text(log, encoding="utf-8")
    summary = {
        "stage": 5,
        "command": "..\\.venv-cuda\\Scripts\\python.exe " + " ".join(sys.argv),
        "software": {"python": sys.version.split()[0], "numpy": np.__version__, "scipy": scipy.__version__,
                     "matplotlib": matplotlib.__version__, "execution": "CPU"},
        "configuration": {**asdict(settings), "window_samples": settings.length,
                          "window_elapsed_seconds": (settings.length - 1) / settings.fps,
                          "pos_stride": 1, "chrom_stride": settings.length // 2,
                          "chrom_padlen": extractor.padlen, "std_ddof": 0},
        "stage4_provenance": {key: provenance.get(key) for key in
                              ("source_stage3", "parameters", "pixel_validity_masks")},
        "input_sha256": {path.as_posix(): digest for path, digest in hashes.items()},
        "stage32_status": clip_status, "stage32_paired_probes": comparison,
        "streams": diagnostics,
        "primary_probes": {pid: probe[-1] for pid, probe in by_stream[primary.key].items()} if primary else {},
        "runtime_seconds": {"shared_table_loading": load_seconds,
                            **{method: sum(stats["method_seconds"].get(method, 0) for stats in diagnostics.values())
                               for method in METHODS},
                            "overall_before_final_reports": perf_counter() - started},
        "tests": tests,
        "limitations": [
            "Stage 4 means include all region pixels and changing support.",
            "Saved Stage 3.2 clips cover approximately five seconds.",
            "Candidates are diagnostic. Physiological accuracy and stable tissue correspondence are unresolved.",
        ],
        "output_inventory": sorted({path.relative_to(args.output).as_posix()
                                    for path in args.output.rglob("*") if path.is_file()}
                                   | {"stage5_summary.json", "stage5_verification_report.md"}),
    }
    (args.output / "stage5_summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False), encoding="utf-8")
    report = make_report(summary) if primary else (
        "# Stage 5 matched short-clip diagnostics\n\n"
        "Saved prefix and motion series, grouped by segment, run, and RGB stream. "
        "The plots compare full and eligible supported RGB candidates at mutually valid times. "
        "See [the summary](stage5_summary.json) for native and joint coverage, initial-overlap probe IDs, "
        "and paired counts. Both 150-frame segments are too short for the planned 20-second comparison.\n\n"
        f"```powershell\n{summary['command']}\n```\n"
    )
    (args.output / "stage5_verification_report.md").write_text(report, encoding="utf-8")
    print(f"Stage 5 complete: {args.output.resolve()}")


if __name__ == "__main__":
    main()
