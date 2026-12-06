"""Timestamp-based structural availability and explicitly diagnostic RGB plots."""

import csv
from pathlib import Path

import cv2
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from .tracking_analysis import distribution


EPS = 1e-6  # accommodates the decoder's 100 ns rounding, not a sample interval


def select_tracks(lifetimes, limit):
    """Fixed lifetime/confidence strata, deterministic ties by persistent ID."""
    selected = {}
    for low, high, name in ((0, 1.6, "short"), (1.6, 5, "1.6_to_5s"),
                            (5, 20, "5_to_20s"), (20, float("inf"), "long")):
        candidates = [r for r in lifetimes if int(r["birth_frame"]) < limit
                      and low <= float(r["observed_decoder_span_seconds"]) < high
                      and r["mean_tracking_confidence"] != ""]
        candidates.sort(key=lambda r: (float(r["mean_tracking_confidence"]), int(r["persistent_id"])))
        for q, label in ((0, "low"), (.5, "median"), (1, "high")):
            if candidates:
                row = candidates[round(q * (len(candidates)-1))]
                selected.setdefault(int(row["persistent_id"]), f"{name}, {label} mean accepted confidence")
    # Preserve an example with no correspondence score at all.
    singles = [r for r in lifetimes if int(r["birth_frame"]) < limit and int(r["observed_consecutive_length"]) == 1]
    if singles:
        selected.setdefault(min(int(r["persistent_id"]) for r in singles), "smallest one-observation ID; confidence unavailable")
    return selected


def summarize_tracks(traces, lifetimes, full_run):
    life_lookup = {int(r["persistent_id"]): r for r in lifetimes}
    summary = []
    for pid in sorted(traces):
        rows = traces[pid]
        life = life_lookup[pid]
        indices = [r["frame_index"] for r in rows]
        if indices != list(range(indices[0], indices[-1]+1)):
            raise ValueError(f"ID {pid} returned across a gap")
        if (indices[0] != int(life["birth_frame"]) or
                (full_run and (len(rows) != int(life["observed_consecutive_length"])
                 or indices[-1] != int(life["last_observed_frame"])
                 or not np.isclose(rows[-1]["decoder_timestamp_seconds"], float(life["last_timestamp"]), atol=1e-9, rtol=0)))):
            raise ValueError(f"Track lifetime mismatch: {pid}")
        for age, row in enumerate(rows, 1):
            if row["consecutive_age_frames"] != age or (row["match_status"] == "inherited") != (age > 1):
                raise ValueError(f"Observation lifecycle mismatch: {pid}")
            if (row["birth_frame"] != indices[0] or
                    not np.isclose(row["birth_timestamp_seconds"], rows[0]["decoder_timestamp_seconds"], atol=1e-9, rtol=0)):
                raise ValueError(f"Birth metadata mismatch: {pid}")
        conf = [r["tracking_confidence"] for r in rows if r["tracking_confidence"] is not None]
        area = np.array([r["area_pixels"] for r in rows], dtype=np.float64)
        rgb = np.array([[r[k] for k in ("mean_r", "mean_g", "mean_b")] for r in rows])
        xy = np.array([[r["centroid_x_pixels"], r["centroid_y_pixels"]] for r in rows])
        area_jump = np.abs(np.diff(area)) / area[:-1]
        rgb_jump = np.max(np.abs(np.diff(rgb, axis=0)), axis=1)
        centroid_step = np.linalg.norm(np.diff(xy, axis=0), axis=1)
        summary.append({"persistent_id": pid, "first_frame": indices[0], "last_frame": indices[-1],
            "observations": len(rows), "first_decoder_seconds": rows[0]["decoder_timestamp_seconds"],
            "last_decoder_seconds": rows[-1]["decoder_timestamp_seconds"],
            "decoder_span_seconds": rows[-1]["decoder_timestamp_seconds"]-rows[0]["decoder_timestamp_seconds"],
            "nominal_span_seconds": rows[-1]["nominal_timestamp_seconds"]-rows[0]["nominal_timestamp_seconds"],
            "status": life["status"] if full_run else "prefix_censored" if indices[-1] < int(life["last_observed_frame"]) else life["status"],
            "confidence_available_count": len(conf), "confidence_missing_count": len(rows)-len(conf),
            "confidence_mean": float(np.mean(conf)) if conf else None,
            "confidence_min": float(min(conf)) if conf else None,
            "confidence_p05": float(np.percentile(conf, 5)) if conf else None,
            "area_min_pixels": int(area.min()), "area_max_pixels": int(area.max()),
            "area_mean_pixels": float(area.mean()),
            "max_relative_area_step": float(area_jump.max()) if area_jump.size else None,
            "area_steps_gt_25_percent": int(np.sum(area_jump > .25)),
            "max_rgb_channel_step": float(rgb_jump.max()) if rgb_jump.size else None,
            "rgb_steps_gt_10_levels": int(np.sum(rgb_jump > 10)),
            "max_centroid_step_pixels": float(centroid_step.max()) if centroid_step.size else None,
            "centroid_path_pixels": float(centroid_step.sum()),
            **{f"{key}_time_mean": float(rgb[:, i].mean()) for i, key in enumerate(("r", "g", "b"))}})
    if full_run and set(traces) != set(life_lookup):
        raise ValueError("Distinct IDs disagree with track_lifetimes.csv")
    return summary


def availability(track_summary, traces, frame_count, frame_area):
    result = {"duration_rule": "Inclusive comparison: last_timestamp - first_timestamp >= D (tolerance 1e-6 s); consecutive indices, no gaps. One observation has span 0 s. No extra 1/FPS is added.",
              "window_rule": "A track covers both real-time endpoints: first <= start and last >= start+20, tolerance 1e-6 s; full windows only. Confidence distributions exclude unavailable birth/initial scores. Coverage is retrospective full-region pixel area, not valid tissue area.",
              "by_minimum_span_seconds": {}}
    for seconds in (1.6, 5, 10, 20):
        eligible = [r for r in track_summary if r["decoder_span_seconds"] + EPS >= seconds]
        ids = {r["persistent_id"] for r in eligible}
        areas = np.zeros(frame_count, dtype=np.int64)
        confidence = []
        for pid in ids:
            for row in traces[pid]:
                areas[row["frame_index"]] += row["area_pixels"]
                if row["tracking_confidence"] is not None:
                    confidence.append(row["tracking_confidence"])
        result["by_minimum_span_seconds"][str(seconds)] = {
            "decoder_count": len(ids), "nominal_count": sum(r["nominal_span_seconds"] + EPS >= seconds for r in track_summary),
            "fraction_all_ids": len(ids)/len(track_summary),
            "pixel_coverage_over_all_frames": distribution(areas/frame_area),
            "accepted_observation_confidence": distribution(confidence),
            "per_track_mean_confidence": distribution([r["confidence_mean"] for r in eligible if r["confidence_mean"] is not None]),
            "per_track_p05_confidence": distribution([r["confidence_p05"] for r in eligible if r["confidence_p05"] is not None]),
            "long_tracks_with_area_step_gt_25_percent": sum(r["area_steps_gt_25_percent"] > 0 for r in eligible),
            "long_tracks_with_rgb_step_gt_10_levels": sum(r["rgb_steps_gt_10_levels"] > 0 for r in eligible)}
    windows = []
    last_time = max(r["last_decoder_seconds"] for r in track_summary)
    for start in (0, 10, 20):
        end = start + 20
        if end > last_time + EPS:
            continue
        ids = [r["persistent_id"] for r in track_summary if r["first_decoder_seconds"] <= start + EPS
               and r["last_decoder_seconds"] >= end - EPS]
        frame_areas = {}
        conf = []
        for pid in ids:
            for row in traces[pid]:
                if start-EPS <= row["decoder_timestamp_seconds"] <= end+EPS:
                    i = row["frame_index"]
                    frame_areas[i] = frame_areas.get(i, 0) + row["area_pixels"]
                    if row["tracking_confidence"] is not None:
                        conf.append(row["tracking_confidence"])
        # Every frame in the interval must contribute, including zero coverage.
        timeline = {r["frame_index"]: r["decoder_timestamp_seconds"] for rows in traces.values() for r in rows}
        cover = [frame_areas.get(i, 0)/frame_area for i,t in timeline.items() if start-EPS <= t <= end+EPS]
        windows.append({"start_seconds": start, "end_seconds": end, "track_count": len(ids), "persistent_ids": ids,
                        "pixel_coverage": distribution(cover), "accepted_observation_confidence": distribution(conf)})
    result["twenty_second_windows"] = windows
    result["lifetime_frames"] = distribution([r["observations"] for r in track_summary])
    result["lifetime_decoder_span_seconds"] = distribution([r["decoder_span_seconds"] for r in track_summary])
    result["abrupt_change_rule"] = "Descriptive flags only: |area[t]-area[t-1]|/area[t-1] > 0.25; max absolute R/G/B step > 10 decoded levels. Not signal-quality gates or proof of identity switches."
    result["abrupt_changes"] = {"area_step_flag_count": sum(r["area_steps_gt_25_percent"] for r in track_summary),
                                "rgb_step_flag_count": sum(r["rgb_steps_gt_10_levels"] for r in track_summary),
                                "consecutive_transition_count": sum(r["observations"]-1 for r in track_summary)}
    return result


def write_csv(path, rows):
    with Path(path).open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def save_rgb_plots(output, traces, selection):
    paths = []
    for pid, reason in selection.items():
        if pid not in traces:
            continue
        rows = traces[pid]
        t = np.array([r["decoder_timestamp_seconds"] for r in rows])
        fig, axes = plt.subplots(4, 1, figsize=(10, 8), sharex=True, constrained_layout=True)
        for key, color in (("mean_r", "red"), ("mean_g", "green"), ("mean_b", "blue")):
            axes[0].plot(t, [r[key] for r in rows], color=color, label=key[-1].upper(), linewidth=.8,
                         marker="." if len(rows) < 3 else None)
        axes[0].set_ylabel("Raw mean [0–255]"); axes[0].legend(ncol=3)
        axes[1].plot(t, [r["area_pixels"] for r in rows], ".-", markersize=1)
        axes[1].set_ylabel("Area [pixels²]")
        for key in ("centroid_x_pixels", "centroid_y_pixels"):
            axes[2].plot(t, [r[key]-rows[0][key] for r in rows], label=key[9], linewidth=.8, marker="." if len(rows)<3 else None)
        axes[2].set_ylabel("Centroid Δ [px]"); axes[2].legend(ncol=2)
        axes[3].plot(t, [np.nan if r["tracking_confidence"] is None else r["tracking_confidence"] for r in rows], ".-", markersize=1)
        axes[3].set_ylim(-.05, 1.05); axes[3].set_ylabel("Geometric confidence"); axes[3].set_xlabel("Decoder timestamp [s]")
        for ax in axes:
            ax.grid(alpha=.25)
        fig.suptitle(f"ID {pid}: {reason}\n{len(rows)} observations; missing confidence stays unavailable")
        path = output / "plots" / f"track_{pid:05d}_raw_rgb.png"
        fig.savefig(path, dpi=140); plt.close(fig); paths.append(str(path))
    return paths


def save_overlay(path, frame, labels, ids, title, annotate=True):
    """Diagnostic drawing on a copy; extraction always uses untouched pixels."""
    image = frame.copy()
    mask = np.isin(labels, list(ids))
    image[mask] = np.rint(.65*image[mask] + .35*np.array([0, 255, 255])).astype(np.uint8)
    edge = np.zeros(labels.shape, bool)
    edge[:, 1:] |= labels[:, 1:] != labels[:, :-1]
    edge[1:] |= labels[1:] != labels[:-1]
    image[edge & mask] = (0, 255, 0)
    if annotate:
        for pid in sorted(ids):
            yy, xx = np.nonzero(labels == pid)
            if len(xx):
                x,y = int(xx.mean()),int(yy.mean())
                cv2.putText(image, str(pid), (x,y), cv2.FONT_HERSHEY_SIMPLEX, .32, (0,0,0), 2, cv2.LINE_AA)
                cv2.putText(image, str(pid), (x,y), cv2.FONT_HERSHEY_SIMPLEX, .32, (255,255,255), 1, cv2.LINE_AA)
    cv2.rectangle(image,(0,0),(image.shape[1],27),(0,0,0),-1)
    cv2.putText(image,title,(5,18),cv2.FONT_HERSHEY_SIMPLEX,.42,(255,255,255),1,cv2.LINE_AA)
    if not cv2.imwrite(str(path),image):
        raise OSError(f"Cannot write overlay {path}")
