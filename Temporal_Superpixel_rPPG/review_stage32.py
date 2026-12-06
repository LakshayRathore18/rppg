"""Generate Stage 3.2 matched comparison tables, aggregated plots and image probes."""

import argparse
import csv
import json
from pathlib import Path

import cv2
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from benchmark_stage32 import prior_periodic
from src.label_storage import iter_label_maps
from src.superpixel_segmentation import boundary_mask
from src.tracking_analysis import distribution
from stage3 import write_json
from stage3_2 import STAGE_ROOT


LABELS = ("Every-frame SLIC", "Propagation repair")
PROBES = {"forehead": (350, 217), "cheek": (380, 280), "wall": (155, 210)}


def read_csv(path):
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def numeric(rows, key):
    return np.array([float(row[key]) if row[key] else np.nan for row in rows])


def comparison_row(result):
    diagnostic = result["stage32"]
    q = result["quantitative_review"]
    stats = diagnostic["transition_metrics"]
    persist = diagnostic["persistence_decoder"]["1.6"]
    names = ("mean", "median", "p95")
    return {
        "variant": result["variant"], "source_start": result["source_start_frame"], "frames": result["frames"],
        "device": result["device"]["name"], "flow_backend": result["backend"], "fallback": result["fallback_reason"],
        "threads": result["software"]["threads"], "synchronized_cuda_flow_s": result["phase_seconds"]["synchronized_compute_seconds"],
        "pipeline_s": result["processing_wall_seconds"], "validation_s": result["validation_seconds"],
        "external_s": result["external_process_wall_seconds"], "pipeline_fps": result["processing_fps"],
        "peak_sampled_device_mib": result["gpu_telemetry"]["peak_device_memory_mib"],
        "vram_samples": result["gpu_telemetry"]["samples"],
        "births_including_initial": q["births_including_initial"], "births_after_initial": q["births_after_initialization"],
        "retirements": q["retired_ids"], "right_censored": q["end_censored_ids"],
        **{k: diagnostic["totals"][k] for k in ("tiny_births", "tiny_spatial_hole_births", "spatial_only_births",
                                               "hole_repairs_kept", "repaired_pixels", "unresolved_pixels")},
        **{f"{value}_{key}": group[key] for value, group in (("active_regions", q["active_regions"]),
             ("area_px", diagnostic["region_size_pixels"]), ("lifetime_frames", q["lifetime_consecutive_observations"]))
           for key in names},
        "accepted_observations": q["accepted_inherited_observations"],
        "failed_current_observations": q["unmatched_current_observations"],
        "candidate_failures": diagnostic["totals"]["candidate_failures"],
        "confidence_available_count": q["accepted_match_distributions"]["tracking_confidence"]["count"],
        "accepted_iou_mean": q["accepted_match_distributions"]["iou"]["mean"],
        "spatial_coverage": diagnostic["spatial_coverage"],
        "raw_fb_coverage": diagnostic["raw_fb_coverage"]["mean"],
        "accepted_match_coverage": diagnostic["accepted_match_coverage"]["mean"],
        "support_coverage": result["tracking_valid_pixel_fraction_excluding_initial"]["mean"],
        "eligible_supported_observations": diagnostic["totals"]["eligible_supported_observations"],
        **{f"{key}_{suffix}": group[suffix] for key, group in stats.items() for suffix in names},
        **{f"{key}_{suffix}": val for key, group in diagnostic["abrupt_steps"].items() for suffix, val in group.items()},
        **{f"span_1_6s_{k}": v for k, v in persist.items()},
    }


def plot_comparison(root, phase, runs, frame_tables, region_tables, prior):
    fig, axes = plt.subplots(2, 2, figsize=(11, 7), layout="constrained")
    for label, frames in zip(LABELS, frame_tables, strict=True):
        time = numeric(frames, "source_frame_index")[1:]
        axes[0, 0].plot(time, numeric(frames, "active_count")[1:], label=label)
        axes[0, 1].plot(time, numeric(frames, "births")[1:].cumsum(), label=label)
        axes[1, 0].plot(time, numeric(frames, "tiny_births")[1:].cumsum(), label=label)
    if phase == "prefix":
        axes[1, 0].scatter([149], [prior["tiny_births"]], color="black", marker="x", label="Prior interval-5 total")
    lengths = [read_csv(root / run["name"] / "track_lifetimes.csv") for run in runs]
    for label, rows in zip(LABELS, lengths, strict=True):
        points = np.arange(1, len(frame_tables[0]) + 1)
        count = numeric(rows, "observed_consecutive_length")
        axes[1, 1].step(points, [np.mean(count >= point) for point in points], where="post", label=label)
    for ax, name in zip(axes.flat, ("Active regions", "Cumulative births after initialization",
                                    "Cumulative births under 25 pixels", "Observed lifetime, including right censoring")):
        ax.set_title(name)
        ax.grid(alpha=.18)
        ax.legend(fontsize=8)
        ax.set_xlabel("Observed frame count" if ax is axes[1, 1] else "Source frame")
    axes[1, 1].set(yscale="log", ylabel="Fraction of all IDs")
    fig.savefig(root / f"{phase}_fragmentation.png", dpi=145)
    plt.close(fig)

    fig, axes = plt.subplots(2, 3, figsize=(13, 7), layout="constrained")
    for label, color, frames, regions in zip(LABELS, ("tab:blue", "tab:orange"), frame_tables, region_tables, strict=True):
        time = numeric(frames, "source_frame_index")[1:]
        axes[0, 0].plot(time, numeric(frames, "tracking_valid_pixel_fraction")[1:], label=label, color=color)
        axes[0, 0].plot(time, numeric(frames, "raw_fb_fraction")[1:], ":", color=color, alpha=.65)
        axes[0, 1].plot(time, numeric(frames, "eligible_supported_observations")[1:], label=label, color=color)
        for ax, key in zip(axes.flat[2:], ("relative_area_change", "centroid_residual_pixels",
                                           "warped_partition_jaccard_change", "warped_support_jaccard_change"), strict=True):
            data = numeric(regions, key)
            data = np.sort(data[np.isfinite(data)])
            ax.plot(data, np.arange(1, len(data)+1) / len(data), label=label, color=color)
    titles = ("Support coverage (solid) and raw FB (dotted)", "Eligible RGB observations",
              "Relative area step", "Motion-compensated centroid residual (px)",
              "Warped partition Jaccard change", "Warped support Jaccard change")
    for ax, title in zip(axes.flat, titles, strict=True):
        ax.set_title(title, fontsize=10)
        ax.grid(alpha=.18)
        ax.legend(fontsize=7)
    for ax in axes.flat[2:]:
        ax.set_ylabel("Cumulative fraction")
    axes[0, 2].set_xlim(0, .75)
    axes[1, 0].set_xlim(0, 30)
    fig.savefig(root / f"{phase}_stability.png", dpi=145)
    plt.close(fig)


def location_review(root, phase, runs, region_tables):
    samples = (0, len(runs[0]["stage32"]["decoded_bgr_frame_sha256"]) // 2, runs[0]["frames"] - 1)
    start = runs[0]["source_start_frame"]
    folders = [root / result["name"] for result in runs]
    maps = [{i: ids for i, ids, _, _ in iter_label_maps(folder / "label_maps") if i in samples} for folder in folders]
    origin = maps[0][0]
    fig, axes = plt.subplots(len(PROBES), 2, figsize=(12, 8), sharex=True, sharey="row", layout="constrained")
    results = {}
    for row_index, (location, (x, y)) in enumerate(PROBES.items()):
        initial = origin == origin[y, x]
        result = {"initial_xy": [x, y], "variants": {}}
        for j, (run, rows, sampled_maps) in enumerate(zip(runs, region_tables, maps, strict=True)):
            overlap_ids, counts = np.unique(sampled_maps[0][initial], return_counts=True)
            pid = int(overlap_ids[np.argmax(counts)])
            initial_iou = int(counts.max()) / int(initial.sum() + (sampled_maps[0] == pid).sum() - counts.max())
            track = [row for row in rows if int(row["persistent_id"]) == pid]
            axis = axes[row_index, j]
            for channel, color in zip(("r", "g", "b"), ("#c42a28", "#25823d", "#2554a5"), strict=True):
                xaxis = numeric(track, "source_frame_index")
                axis.plot(xaxis, numeric(track, f"full_mean_{channel}"), "--", color=color, alpha=.6, lw=1)
                axis.plot(xaxis, numeric(track, f"supported_mean_{channel}"), color=color, lw=1)
            axis.set_title(f"{location.capitalize()} · {LABELS[j]}", fontsize=10)
            axis.set(xlim=(start, start+runs[0]["frames"]-1), ylabel="Decoded levels")
            axis.grid(alpha=.2)
            lookup = {int(row["frame_index"]): row for row in track}
            timepoints = []
            for index in samples:
                entry = lookup.get(index)
                timepoints.append({"source_frame": start+index, "observed": bool(entry),
                    **({key: float(entry[key]) for key in ("area_pixels", "centroid_x_pixels", "centroid_y_pixels", "tracking_valid_pixel_fraction")} if entry else {})})
            area_jumps = numeric(track, "relative_area_change")
            support_changes = numeric(track, "warped_support_jaccard_change")
            candidates = [r for r in track if r["iou"] and r["relative_area_change"]
                          and float(r["iou"]) >= .8 and float(r["relative_area_change"]) > .25]
            result["variants"][run["variant"]] = {
                "initial_overlap_iou": initial_iou, "persistent_id": pid, "observations": len(track),
                "last_source_frame": int(track[-1]["source_frame_index"]),
                "median_support_fraction_excluding_initial": distribution(numeric(track[1:], "tracking_valid_pixel_fraction"))["median"],
                "mean_accepted_iou": distribution(numeric(track, "iou"))["mean"],
                "area_jumps_over_25pct": int(np.sum(area_jumps > .25)),
                "raw_rgb_steps_over_10": int(np.sum(numeric(track, "raw_rgb_step") > 10)),
                "supported_rgb_steps_over_10": int(np.sum(numeric(track, "supported_rgb_step") > 10)),
                "median_warped_support_change": distribution(support_changes)["median"],
                "high_iou_and_area_jumps": [{key: r[key] for key in ("source_frame_index", "iou", "relative_area_change")}
                                           for r in candidates[:5]],
                "samples": timepoints}
        results[location] = result
    fig.supxlabel("Source frame")
    fig.suptitle("Diagnostic RGB · full-region dashed · eligible support solid")
    fig.savefig(root / f"{phase}_diagnostic_rgb.png", dpi=145)
    plt.close(fig)

    for offset in samples:
        source = offset + start
        fig, axes = plt.subplots(1, 2, figsize=(11, 4.4), layout="constrained")
        for j, (run, folder) in enumerate(zip(runs, folders, strict=True)):
            image = cv2.imread(str(folder / "samples" / f"source_{source:04d}_support.png"))
            for location, content in results.items():
                pid = content["variants"][run["variant"]]["persistent_id"]
                region = maps[j][offset] == pid
                if not region.any():
                    continue
                border = boundary_mask(region.astype(np.int32)) & region
                image[cv2.dilate(border.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0] = (250, 95, 20)
                yy, xx = np.nonzero(region)
                cv2.putText(image, location, (int(xx.mean()), int(yy.mean())), cv2.FONT_HERSHEY_SIMPLEX,
                            .45, (45, 15, 10), 2, cv2.LINE_AA)
                cv2.putText(image, location, (int(xx.mean()), int(yy.mean())), cv2.FONT_HERSHEY_SIMPLEX,
                            .45, (255, 255, 255), 1, cv2.LINE_AA)
            axes[j].imshow(cv2.cvtColor(image, cv2.COLOR_BGR2RGB))
            axes[j].set_title(LABELS[j])
            axes[j].axis("off")
        fig.suptitle(f"Source frame {source} · blue outlines show matched initial regions still present")
        fig.savefig(root / f"{phase}_location_overlay_{source:04d}.png", dpi=140)
        plt.close(fig)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("prefix", "motion"))
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    root = args.output_dir.resolve()
    if not root.is_relative_to(STAGE_ROOT.resolve()):
        parser.error("Choose a Stage 3.2 run directory")
    matched = load(root / f"{args.phase}_matched_runs.json")
    runs = matched["runs"]
    rows = [comparison_row(run) for run in runs]
    frame_tables = [read_csv(root / run["name"] / "frame_tracking_metrics.csv") for run in runs]
    region_tables = [read_csv(root / run["name"] / "region_tracking_metadata.csv") for run in runs]
    prior = prior_periodic()
    plot_comparison(root, args.phase, runs, frame_tables, region_tables, prior)
    probes = location_review(root, args.phase, runs, region_tables)
    phase_path = root / f"{args.phase}_comparison.json"
    write_json(phase_path, {**matched, "comparison_rows": rows, "location_probes": probes,
                           "prior_periodic_reference": prior if args.phase == "prefix" else None})
    phases = {phase: load(root / f"{phase}_comparison.json") for phase in ("prefix", "motion")
              if (root / f"{phase}_comparison.json").exists()}
    decisions = {phase: load(root / f"{phase}_decision.json") for phase in phases
                 if (root / f"{phase}_decision.json").exists()}
    rows = [row for phase in phases.values() for row in phase["comparison_rows"]]
    with (root / "stage3_2_benchmark.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    write_json(root / "stage3_2_summary.json", {"schema_version": 1,
        "smoke": load(root / "smoke_repair_result.json"), "matched_segments": phases, "decisions": decisions,
        "preservation_evidence": {phase: {k: evidence[k] for k in ("unchanged", "artifact_count")}
                                  for phase in ("smoke", *phases)
                                  if (evidence := load(root / f"prior_artifacts_after_{phase}.json"))}})


if __name__ == "__main__":
    main()
