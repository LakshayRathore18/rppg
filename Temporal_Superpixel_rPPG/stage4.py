"""Stage 4: reuse the complete Stage 3 maps to extract raw RGB, then stop."""

import argparse
from collections import defaultdict
from contextlib import ExitStack, closing
import csv
import gzip
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter
from zipfile import ZipFile

import cv2
import numpy as np

from src.label_storage import iter_label_maps, sha256_file
from src.rgb_extraction import (OBSERVATION_FIELDS, aligned_observations,
                                iter_metadata_frames, iter_rgb_observations, observation_schema)
from src.rgb_diagnostics import (availability, save_overlay, save_rgb_plots, select_tracks,
                                 summarize_tracks, write_csv)
from src.video_loader import sequential_video_frames


PROJECT = Path(__file__).resolve().parent
TRACE_FIELDS = ("frame_index", "decoder_timestamp_seconds", "nominal_timestamp_seconds",
                "birth_frame", "birth_timestamp_seconds", "match_status", "consecutive_age_frames",
                "area_pixels", "mean_r", "mean_g", "mean_b", "centroid_x_pixels", "centroid_y_pixels",
                "tracking_confidence")


def write_json(path, data):
    Path(path).write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def artifact_snapshot():
    """Stat-only preservation check for prior artifacts, without reading reference data."""
    return {str(p.relative_to(PROJECT)): [p.stat().st_size, p.stat().st_mtime_ns]
            for stage in ("stage1", "stage2", "stage3", "stage3_1")
            for p in sorted((PROJECT / "outputs" / stage).rglob("*")) if p.is_file()}


def validate_provenance(video, stage3):
    summary_path = stage3 / "stage3_summary.json"
    manifest_path = stage3 / "label_maps" / "manifest.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if (summary["status"] != "complete_video" or Path(summary["video"]).resolve() != video
            or summary["processed_frames"] != summary["expected_full_frames"]
            or manifest["total_frames"] != summary["processed_frames"]
            or manifest["map_shape"] != summary["shape"] or manifest["dtype"] != "int32"
            or manifest["format"] != "temporal-superpixel-labels-v1"
            or summary["label_storage"] != manifest
            or not summary["persisted_validation"]["passed"]):
        raise ValueError("Selected full-video map provenance disagrees with Stage 3 summary")
    # These are confirmed video-only fields; reference/synchronization fields are unused.
    stage1_path = PROJECT / "outputs" / "stage1" / "metadata_summary.json"
    stage1_video = json.loads(stage1_path.read_text(encoding="utf-8"))["video"]
    if (stage1_video["path"] != str(video) or stage1_video["frame_count_decoded"] != manifest["total_frames"]
            or [stage1_video["height"], stage1_video["width"]] != manifest["map_shape"]
            or stage1_video["fps_metadata"] != summary["fps_metadata"]
            or stage1_video["decoder_backend"] != summary["backend"]):
        raise ValueError("Video-only Stage 1 and Stage 3 provenance disagree")
    inputs = [video, summary_path, manifest_path, stage3 / "region_tracking_metadata.csv",
              stage3 / "track_lifetimes.csv", stage1_path]
    hashes = {str(p): sha256_file(p) for p in inputs}
    if hashes[str(video)] != summary["integrity"]["video_sha256_before"] or hashes[str(video)] != summary["integrity"]["video_sha256_after"]:
        raise ValueError("Input video hash mismatch with Stage 3")
    for path in inputs[2:5]:
        key = str(path.relative_to(stage3))
        if hashes[str(path)] != summary["output_sha256_excluding_summary_and_report"][key]:
            raise ValueError(f"Stage 3 artifact hash mismatch: {path}")
    # Inspect actual archive members, not a guess from region-level confidence.
    expected_arrays = {"maps.npy", "frame_indices.npy", "decoder_timestamps.npy", "nominal_timestamps.npy"}
    for entry in manifest["chunks"]:
        with ZipFile(stage3 / "label_maps" / entry["filename"]) as archive:
            if set(archive.namelist()) != expected_arrays:
                raise ValueError("Unexpected Stage 3 chunk arrays; review any actual pixel masks before extraction")
    return summary, manifest, stage1_video, hashes


def overlay_schedule(selection, lifetimes, limit):
    schedule = defaultdict(set)
    life_lookup = {int(r["persistent_id"]): r for r in lifetimes}
    for pid in selection:
        life = life_lookup[pid]
        first, last = int(life["birth_frame"]), min(int(life["last_observed_frame"]), limit-1)
        for index in {first, (first+last)//2, last}:
            schedule[index].add(pid)
    return schedule


def run(args):
    started = perf_counter()
    video, source, output = args.video.resolve(), args.stage3.resolve(), args.output.resolve()
    if args.max_frames is not None and args.max_frames < 1:
        raise ValueError("max_frames must be positive")
    if output == source or source in output.parents or video == output or output in source.parents:
        raise ValueError("Output must be separate from prior artifacts and original video")
    stage4_root = PROJECT / "outputs" / "stage4"
    if output != stage4_root and stage4_root not in output.parents:
        raise ValueError("Stage 4 outputs must stay under outputs/stage4/")
    if any((output/name).exists() for name in ("rgb_observations.csv.gz", "stage4_summary.json")):
        raise ValueError("Refusing to overwrite Stage 4 results; choose a fresh output directory")
    prior_before = artifact_snapshot()
    stage3, map_manifest, stage1_video, input_hashes = validate_provenance(video, source)
    full_count = stage3["processed_frames"]
    limit = args.max_frames or full_count
    if limit > full_count:
        raise ValueError("Requested prefix exceeds selected full-video map count")
    full_run = limit == full_count
    with (source / "track_lifetimes.csv").open(newline="", encoding="utf-8") as stream:
        lifetimes = list(csv.DictReader(stream))
    if len({int(r["persistent_id"]) for r in lifetimes}) != len(lifetimes):
        raise ValueError("Duplicate lifetime IDs")
    output.mkdir(parents=True, exist_ok=True)
    for directory in ("plots", "overlays"):
        (output/directory).mkdir(exist_ok=True)
    selection = select_tracks(lifetimes, limit)
    schedule = overlay_schedule(selection, lifetimes, limit)
    long_ids = {int(r["persistent_id"]) for r in lifetimes if float(r["observed_decoder_span_seconds"]) >= 20}
    overview_frames = {0, (limit-1)//2, limit-1}
    spot_frames = overview_frames
    phases = {"provenance_and_setup": perf_counter()-started, "decode": 0., "map_read_hash_verify": 0.,
              "metadata_read": 0., "alignment_and_rgb_reductions": 0., "table_write_and_aggregation": 0.,
              "overlays_and_pixel_spot_checks": 0.}
    traces = defaultdict(list)
    observation_count = 0
    observation_status = defaultdict(int)
    missing_confidence = 0
    spots, overlay_paths = [], []
    decode_backend = None
    processing_start = perf_counter()
    with ExitStack() as stack:
        frames = stack.enter_context(closing(sequential_video_frames(video, args.backend,
            max_frames=None if full_run else limit, expected_count=full_count,
            expected_timestamps=stage1_video["decoder_timestamps_seconds"])))
        maps = stack.enter_context(closing(iter_label_maps(source/"label_maps")))
        metadata = stack.enter_context(closing(iter_metadata_frames(source/"region_tracking_metadata.csv")))
        stream = stack.enter_context(gzip.open(output/"rgb_observations.csv.gz", "wt", newline="", encoding="utf-8", compresslevel=6))
        writer = csv.DictWriter(stream, fieldnames=OBSERVATION_FIELDS)
        writer.writeheader()
        for index in range(limit):
            tick = perf_counter(); frame_record = next(frames, None); phases["decode"] += perf_counter()-tick
            tick = perf_counter(); map_record = next(maps, None); phases["map_read_hash_verify"] += perf_counter()-tick
            tick = perf_counter(); metadata_record = next(metadata, None); phases["metadata_read"] += perf_counter()-tick
            if frame_record is None or map_record is None or metadata_record is None:
                raise ValueError(f"Early EOF/missing video, map or metadata at expected frame {index}")
            frame, info = frame_record
            if info["frame_index"] != index or info["decoder_backend"] != stage3["backend"]:
                raise ValueError("Decoded index/backend differs from selected artifact")
            decode_backend = info["decoder_backend"]
            tick = perf_counter()
            rows = aligned_observations(frame, info, map_record, metadata_record, stage3["shape"], stage3["fps_metadata"])
            phases["alignment_and_rgb_reductions"] += perf_counter()-tick
            tick = perf_counter()
            writer.writerows(rows)
            for row in rows:
                traces[row["persistent_id"]].append({k: row[k] for k in TRACE_FIELDS})
                observation_status[row["match_status"]] += 1
                missing_confidence += int(row["tracking_confidence"] is None)
            observation_count += len(rows)
            phases["table_write_and_aggregation"] += perf_counter()-tick
            tick = perf_counter()
            labels = map_record[1]
            if index == 0:
                # Fixed normalized image probes, decided without RGB/face/reference analysis.
                for fx,fy in ((.45,.25),(.55,.25),(.65,.25),(.45,.45),(.55,.45),(.65,.45)):
                    pid = int(labels[int(fy*labels.shape[0]), int(fx*labels.shape[1])])
                    selection.setdefault(pid, f"frame-0 fixed image probe ({fx:.2f}W,{fy:.2f}H); diagnostic only")
                schedule = overlay_schedule(selection, lifetimes, limit)
            if index in spot_frames:
                # Independent direct boolean-mask means on three IDs per frame.
                for row in [rows[0], rows[len(rows)//2], rows[-1]]:
                    pid = row["persistent_id"]
                    original = frame[labels == pid]
                    direct = original[:, ::-1].mean(axis=0, dtype=np.float64)
                    actual = np.array([row[k] for k in ("mean_r", "mean_g", "mean_b")])
                    if len(original) != row["area_pixels"] or not np.array_equal(direct, actual):
                        raise ValueError("Independent original-pixel RGB spot check failed")
                    spots.append({"frame_index": index, "persistent_id": pid, "area_pixels": len(original),
                                  "direct_rgb": direct.tolist(), "exact_match": True})
            for pid in schedule.get(index, ()):
                path = output/"overlays"/f"track_{pid:05d}_frame_{index:04d}.png"
                save_overlay(path, frame, labels, {pid}, f"ID {pid}, frame {index}, t={info['decoder_timestamp_seconds']:.3f}s")
                overlay_paths.append(str(path))
            if index in overview_frames:
                for name, ids in (("long20s", long_ids), ("sample", set(selection))):
                    path = output/"overlays"/f"{name}_frame_{index:04d}.png"
                    save_overlay(path, frame, labels, ids, f"{name}: frame {index}, yellow=selected, green=boundary")
                    overlay_paths.append(str(path))
                path = output/"overlays"/f"original_frame_{index:04d}.png"
                if not cv2.imwrite(str(path), frame):
                    raise OSError(f"Cannot write {path}")
                overlay_paths.append(str(path))
            phases["overlays_and_pixel_spot_checks"] += perf_counter()-tick
            if index % 200 == 0 or index == limit-1:
                print(f"frame {index+1}/{limit}; {observation_count} observations", flush=True)
        if full_run:
            tick = perf_counter()
            if next(frames, None) is not None or next(maps, None) is not None or next(metadata, None) is not None:
                raise ValueError("Extra video frames, maps or observation metadata beyond expected full count")
            phases["end_of_stream_checks"] = perf_counter()-tick
    processing_seconds = perf_counter()-processing_start
    tick = perf_counter()
    track_summary = summarize_tracks(traces, lifetimes, full_run)
    if full_run and (observation_count != stage3["persisted_validation"]["observations_checked"]
                     or len(traces) != stage3["persisted_validation"]["tracks_checked"]):
        raise ValueError("Observation/track counts disagree with full Stage 3 audit")
    diagnosis = availability(track_summary, traces, limit, int(np.prod(stage3["shape"])))
    write_csv(output/"track_rgb_summary.csv", track_summary)
    plot_paths = save_rgb_plots(output, traces, selection)
    phases["track_diagnostics_and_plots"] = perf_counter()-tick
    tick = perf_counter()
    # One streaming storage audit; no video or map decode. Compare all trace values.
    reloaded = 0
    for row in iter_rgb_observations(output/"rgb_observations.csv.gz"):
        original = traces[row["persistent_id"]][row["consecutive_age_frames"]-1]
        if any(row[k] != original[k] for k in TRACE_FIELDS):
            raise ValueError("RGB/timestamp/validity storage reload mismatch")
        if row["observation_valid"] is not True or row["correspondence_score_available"] != (row["tracking_confidence"] is not None):
            raise ValueError("Observation validity/score availability reload mismatch")
        reloaded += 1
    if reloaded != observation_count:
        raise ValueError("Storage observation count mismatch")
    phases["storage_reload_verification"] = perf_counter()-tick
    tick = perf_counter()
    after_hashes = {path: sha256_file(path) for path in input_hashes}
    if input_hashes != after_hashes or prior_before != artifact_snapshot():
        raise ValueError("Input/prior-output integrity changed during extraction")
    phases["final_integrity_checks"] = perf_counter()-tick
    result = {"stage": 4, "status": "complete_video" if full_run else "smoke_prefix",
        "interpreter": sys.executable, "software": {"python": sys.version, "opencv": cv2.__version__, "numpy": np.__version__},
        "command": subprocess.list2cmdline([sys.executable, str(Path(__file__).resolve()), *sys.argv[1:]]),
        "input_video": str(video), "source_stage3": str(source), "output_directory": str(output),
        "frames": limit, "observations": observation_count, "distinct_ids": len(traces),
        "observation_status_counts": dict(observation_status), "unavailable_confidence_observations": missing_confidence,
        "decoder_backend": decode_backend, "shape": stage3["shape"], "fps_metadata": stage3["fps_metadata"],
        "first_decoder_seconds": 0., "last_decoder_seconds": info["decoder_timestamp_seconds"],
        "parameters": {"spatial_mean": "all original decoded pixels per region; BGR channels [2,1,0] -> RGB; float64 sums",
                       "max_frames": args.max_frames, "tracking_rerun": False, "transformations": [],
                       "chunk_hash_verification": True, "map_pixel_hash_verification": True},
        "pixel_validity_masks": {"available": False, "reason": "Selected Stage 3 chunks contain maps, frame indices and timestamps only; no persisted per-pixel flow/visibility masks. Region-level valid_flow_coverage is preserved as metadata and is not a mask. Full-region means are retained."},
        "schema": {"format": "temporal-superpixel-rgb-v1", "storage": "UTF-8 CSV.gz; header order fixed; round-trip float64 decimals; blank nullable values -> None", "columns": observation_schema(),
                   "loader": "from src.rgb_extraction import iter_rgb_observations; for row in iter_rgb_observations('outputs/stage4/rgb_observations.csv.gz'): ...",
                   "semantics": "observation_valid means spatial arithmetic succeeded; temporal_match_valid means Stage 3 accepted a geometric match, not correct tissue; tracking_confidence is IoU*current_support*valid_flow_coverage, not calibrated reliability. IDs never joined; missing samples never inserted."},
        "availability": diagnosis,
        "sample_selection": {"rule": "Within full Stage 3 decoder-span strata [0,1.6),[1.6,5),[5,20),[20,inf), select low/median/high mean accepted confidence (round quantile index; ID tie-break); add smallest one-observation ID and six fixed frame-0 image probes. Diagnostic only; no region eligibility/ROI scoring.",
                             "tracks": {str(pid): reason for pid,reason in selection.items()}},
        "validation": {"all_frames_and_regions_accounted_for": True, "stage3_counts_reconciled": full_run,
                       "reloaded_observations": reloaded, "rgb_and_timestamp_reload_exact": True,
                       "independent_original_pixel_checks": spots},
        "integrity": {"input_sha256_before": input_hashes, "input_sha256_after": after_hashes,
                      "selected_inputs_unchanged": True, "all_prior_output_stats_unchanged": True,
                      "prior_artifacts_stat_checked": len(prior_before),
                      "map_chunk_sha256": {r["filename"]: r["file_sha256"] for r in map_manifest["chunks"]},
                      "ground_truth_file_opened": False},
        "timing": {"phase_seconds": phases, "extraction_wall_seconds": processing_seconds,
                   "extraction_fps": limit/processing_seconds, "wall_seconds_before_final_manifest_report": perf_counter()-started,
                   "note": "Wall includes provenance hashes, full single-pass decoding/extraction, diagnostic PNGs/plots, one table reload audit, and final input hashes. Map reads include chunk decompression and hash checks. No tracking or signal processing."},
        "plots": plot_paths, "overlays": overlay_paths,
        "suitability": {"structural_extraction_passed": True, "physiological_usefulness_established": False,
                        "visual_review": "Pending explicit inspection of saved plots and overlays; see verification report addendum.",
                        "stage5_started": False},
        "output_sha256": {str(p.relative_to(output)): sha256_file(p) for p in sorted(output.rglob("*"))
                          if p.is_file() and not (output/"smoke30") in p.parents}}
    write_json(output/"stage4_summary.json", result)
    write_report(output/"stage4_verification_report.md", result)
    return result


def write_report(path, s):
    a = s["availability"]
    lines = ["# Stage 4 verification and tracking suitability", "",
        f"Status: **{s['status']}**. Accounted for **{s['frames']} frames, {s['observations']:,} observations, {s['distinct_ids']:,} distinct IDs**.", "",
        f"Original input: `{s['input_video']}`. Persisted maps: `{s['source_stage3']}/label_maps`. Decoder: {s['decoder_backend']}, {s['shape']}, {s['fps_metadata']} FPS. Last decoder time {s['last_decoder_seconds']:.9f} s.", "",
        f"Interpreter: `{s['interpreter']}`. No installation or environment changes.", "",
        "```powershell", f"Set-Location '{PROJECT}'", s["command"], "```", "",
        "Full-resolution unmodified decoded uint8 pixels were reduced in explicit RGB order using compact observed IDs and float64 bincount sums. No blur, resize, normalization, temporal filtering, skin threshold or reference selection. Every short track is preserved; absent samples have no row and IDs are never joined.", "",
        "The extraction streams one frame and one persisted map at a time; the existing reader buffers at most one 50-map chunk. Compact scalar observation traces are retained for diagnostics, not the decoded video.", "",
        "## Alignment, validity and integrity", "",
        "Verified input SHA256 against the Stage 3 baseline, exact Stage 3 map-manifest/metadata/lifetime hashes, chunk hashes and per-frame map hashes. Video/map/metadata indices, both timestamps, FPS, backend, shape, observed ID sets, region areas, birth ages and gap-free lifecycles were checked. Full runs require EOF in every stream. Counts reconcile with the selected Stage 3 audit. Prefix smoke runs deliberately stop before EOF and do not claim full-count reconciliation.", "",
        f"All {s['validation']['reloaded_observations']:,} stored observations reloaded with exact RGB/timestamp/trace equality. {len(s['validation']['independent_original_pixel_checks'])} targeted direct mask means are stored in JSON; no independent full video replay was needed.", "",
        f"Observation types: `{json.dumps(s['observation_status_counts'])}`. Missing confidence: {s['unavailable_confidence_observations']:,}. Initial/birth scores are blank/None; zero inherited confidence remains zero. A valid spatial mean is independent of correspondence reliability. Geometric confidence is IoU × current support × valid flow coverage; it is not calibrated probability.", "",
        s["pixel_validity_masks"]["reason"], "",
        f"Selected input hashes were unchanged before/after. Stat inventories (size and nanosecond modification time) were unchanged for all {s['integrity']['prior_artifacts_stat_checked']} prior artifacts. This inventory is distinct from the content hashes recorded for selected inputs/maps. The original ground_truth.txt was never opened, even for hashing; only video provenance fields from existing summaries were used.", "",
        "## Track availability", "", a["duration_rule"], "",
        "| Minimum span | Decoder / nominal IDs | Fraction all IDs | Mean pixel coverage | Accepted confidence mean / p05 |",
        "| --- | --- | --- | --- | --- |"]
    for seconds, r in a["by_minimum_span_seconds"].items():
        c=r["accepted_observation_confidence"]
        lines.append(f"| {seconds} s | {r['decoder_count']} / {r['nominal_count']} | {r['fraction_all_ids']:.4%} | {r['pixel_coverage_over_all_frames']['mean']:.4%} | {c['mean']} / {c['p05']} |")
    lines += ["", "Coverage uses retrospectively eligible full regions over the entire run, including periods with no eligible pixels. It is not skin coverage. Per-track confidence means/p05 and pooled accepted-observation distributions are separate in JSON.", "", a["window_rule"], "",
        "| Window (s) | Tracks covering endpoints | Mean pixel coverage |", "| --- | --- | --- |"]
    for r in a["twenty_second_windows"]:
        lines.append(f"| {r['start_seconds']}–{r['end_seconds']} | {r['track_count']} | {r['pixel_coverage']['mean']:.4%} |")
    lines += ["", f"All-ID median lifetime: {a['lifetime_frames']['median']} observations; median decoder span {a['lifetime_decoder_span_seconds']['median']} s. End-censored durations are lower bounds. A 1.6 s window is a useful short POS processing-window diagnostic; it cannot establish robust heart-rate estimation.", "",
        "## Abrupt changes and visual diagnostics", "", a["abrupt_change_rule"], "",
        f"Across {a['abrupt_changes']['consecutive_transition_count']:,} within-ID transitions: {a['abrupt_changes']['area_step_flag_count']:,} area flags and {a['abrupt_changes']['rgb_step_flag_count']:,} RGB flags. Per-track maxima/counts, centroid path lengths, raw means and accepted-score summaries are in track_rgb_summary.csv. No temporal changes were removed or repaired.", "",
        s["sample_selection"]["rule"], "",
        "Each selected track has raw RGB, area, centroid displacement and geometric confidence plots. Missing confidence appears as a gap. Selected-track overlays show first/middle/last observations. Overview images mark all >=20 s IDs, and separate original PNGs provide visual context; yellow tint and green boundaries are drawing only. The smoke overview uses full-artifact lifetimes for illustration; its availability metrics use only the observed prefix.", "",
        "## Reuse and schema", "",
        "`rgb_observations.csv.gz` is the reusable long table: one row per observed (frame_index,persistent_id), all Stage 3 columns retained, plus mean_r/mean_g/mean_b, decoder_backend, observation_valid and correspondence_score_available. Coordinates/motion are pixels, area is pixel count, timestamps are seconds, raw means are decoded levels [0,255]. Half-open bounding boxes preserve Stage 3 definitions. IDs/counts are integer, arithmetic is float64, flags boolean; unavailable values are blank. Exact per-column types/units are in stage4_summary.json.", "",
        "```python", "from src.rgb_extraction import iter_rgb_observations", "for row in iter_rgb_observations('outputs/stage4/rgb_observations.csv.gz'):", "    rgb = (row['mean_r'], row['mean_g'], row['mean_b'])", "    # Later consumers share these same observations; do not impute missing IDs.", "```", "",
        "`track_rgb_summary.csv` contains one row per ID with observed endpoints/spans, censoring, score availability, area statistics, raw temporal channel means and abrupt-change diagnostics. It does not replace the raw table.", "",
        "## Runtime", "", f"Extraction wall: {s['timing']['extraction_wall_seconds']:.3f} s ({s['timing']['extraction_fps']:.3f} FPS); total measured through final integrity checks: {s['timing']['wall_seconds_before_final_manifest_report']:.3f} s. Final manifest/report serialization is excluded. No real-time claim.", "",
        "```json", json.dumps(s["timing"]["phase_seconds"],indent=2), "```", "",
        "## Suitability and stopping point", "",
        "Structural success does not establish useful subject tissue correspondence. Every-frame independent SLIC and geometric one-to-one overlap matching can change region extent, drift, fragment, or accept incorrect tissue. Region-level flow support cannot identify which original pixels are valid. Long background tracks and stable RGB means can be misleading. Reference synchronization and acquisition timing remain unverified; nominal/decoder timestamps may come from container FPS rather than a physiological reference clock.", "",
        "A separate visual-review and test addendum below records the actual assessment. If plausible stable subject regions are scarce or contaminated, a targeted Stage 3.2 hole-repair/stability experiment is needed before controlled POS/CHROM work. The CUDA every-frame SLIC implementation remains provisional for future tracking runs; this stage reuses the complete CPU baseline. No tracking rerun, face/landmark analysis, POS, CHROM, pulse scoring, fusion or HR estimation was performed. Stop at Stage 4.", "",
        f"Outputs: `{s['output_directory']}`. Raw table, track summary and generated plots/overlays are content-hashed in JSON; the JSON/report do not self-hash.", ""]
    Path(path).write_text("\n".join(lines), encoding="utf-8")


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", type=Path, default=PROJECT.parent/"vid.avi")
    parser.add_argument("--stage3", type=Path, default=PROJECT/"outputs"/"stage3")
    parser.add_argument("--output", type=Path, default=PROJECT/"outputs"/"stage4")
    parser.add_argument("--backend", choices=("auto", "msmf", "ffmpeg", "any"), default="msmf")
    parser.add_argument("--max-frames", type=int)
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    try:
        summary = run(args)
    except (ValueError, OSError, KeyError) as error:
        print(f"Stage 4 failed: {error}", file=sys.stderr)
        sys.exit(1)
    print(json.dumps({k: summary[k] for k in ("status", "frames", "observations", "distinct_ids", "output_directory", "timing")}, indent=2))
