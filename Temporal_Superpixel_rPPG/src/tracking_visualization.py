"""Persistent cosmetic ID colours on original frames; never numeric data maps."""

import cv2
import numpy as np

from .superpixel_segmentation import boundary_mask


def persistent_colours(ids):
    """A fixed uint64 hash, avoiding any allocation based on the maximum ID."""
    values = np.asarray(ids, dtype=np.uint64)
    values = (values * np.uint64(2654435761)) & np.uint64(0xffffffff)
    return np.stack([55 + ((values >> shift) & 255) * 180 // 255 for shift in (0, 8, 16)], axis=-1).astype(np.uint8)


def tracking_overlay(frame_bgr, persistent_map, rows, frame_index, timestamp, counts=None, draw_ids=True, header=True):
    ids, inverse = np.unique(persistent_map, return_inverse=True)
    coloured = persistent_colours(ids)[inverse.reshape(persistent_map.shape)]
    overlay = cv2.addWeighted(frame_bgr, 0.68, coloured, 0.32, 0)
    overlay[boundary_mask(persistent_map)] = (0, 255, 0)
    if draw_ids:
        for row in rows:
            origin = (max(0, min(frame_bgr.shape[1] - 24, int(round(row["centroid_x_pixels"])))),
                      max(9, min(frame_bgr.shape[0] - 2, int(round(row["centroid_y_pixels"])))))
            text = str(row["persistent_id"])
            cv2.putText(overlay, text, origin, cv2.FONT_HERSHEY_SIMPLEX, 0.30, (0, 0, 0), 2, cv2.LINE_AA)
            cv2.putText(overlay, text, origin, cv2.FONT_HERSHEY_SIMPLEX, 0.30, (255, 255, 255), 1, cv2.LINE_AA)
    if header:
        caption = f"Frame {frame_index}  t={timestamp:.3f}s"
        if counts:
            caption += f"  active={counts['active']} inherited={counts['inherited']} births={counts['births']}"
        cv2.rectangle(overlay, (0, 0), (frame_bgr.shape[1] - 1, 21), (0, 0, 0), -1)
        cv2.putText(overlay, caption, (4, 15), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (255, 255, 255), 1, cv2.LINE_AA)
    return overlay


def save_tracking_plots(output, frames, observations, lifetimes, summary):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    time = np.array([row["nominal_timestamp_seconds"] for row in frames])
    fig, axes = plt.subplots(3, 2, figsize=(13, 10), layout="constrained")
    axes[0, 0].plot(time, [r["active_count"] for r in frames])
    axes[0, 0].set(title="All active spatial regions", ylabel="Count")
    axes[0, 1].plot(time[1:], [r["births"] for r in frames[1:]], label="Births")
    axes[0, 1].plot(time[1:], [r["retirements"] for r in frames[1:]], label="Retirements")
    axes[0, 1].set(title="ID churn after initialization (initial births excluded)", ylabel="Count")
    axes[0, 1].legend()
    axes[1, 0].plot(time[1:], [r["retention"] for r in frames[1:]], label="Inherited / previous")
    axes[1, 0].plot(time[1:], [r["inherited_fraction_current"] for r in frames[1:]], alpha=.6, label="Inherited / current")
    axes[1, 0].set(title="Transition retention (frame zero excluded)", ylabel="Fraction", ylim=(0, 1.03))
    axes[1, 0].legend()
    values = [r["iou"] for r in observations if r["match_status"] == "inherited"]
    axes[1, 1].hist(values, bins=40)
    axes[1, 1].set(title="Accepted matches only: IoU", xlabel="Motion-compensated IoU", ylabel="Observations")
    axes[2, 0].plot(time[1:], [r["valid_flow_fraction"] for r in frames[1:]], label="Valid flow")
    long_pixels = summary["pixel_fraction_in_tracks_observed_at_least_20_nominal_seconds"]["per_frame"]
    axes[2, 0].plot(time, long_pixels, label="Pixels in >=20s observed tracks")
    axes[2, 0].set(title="Flow coverage and retrospective long-track pixels", ylabel="Fraction", ylim=(0, 1.03))
    axes[2, 0].legend()
    axes[2, 1].hist([r["observed_consecutive_length"] for r in lifetimes], bins=50)
    axes[2, 1].set(title="All tracks: observed consecutive lengths", xlabel="Frames", ylabel="Tracks")
    for axis in (axes[0, 0], axes[0, 1], axes[1, 0], axes[2, 0]):
        axis.set_xlabel("Nominal video time (s)")
    fig.savefig(output / "tracking_statistics.png", dpi=140)
    plt.close(fig)
    selected = sorted(lifetimes, key=lambda r: (-r["observed_consecutive_length"], r["persistent_id"]))[:25]
    fig, axis = plt.subplots(figsize=(13, 8), layout="constrained")
    for index, track in enumerate(selected):
        colour = persistent_colours([track["persistent_id"]])[0][::-1] / 255.0
        axis.plot([track["birth_nominal"], track["last_nominal"]], [index, index], color=colour, linewidth=4)
        if track["status"] == "censored":
            axis.plot(track["last_nominal"], index, ">", color="black", markersize=4)
    axis.set_yticks(range(len(selected)), [str(row["persistent_id"]) for row in selected])
    axis.set(title="Illustrative 25 longest observed tracks (selected, not aggregate accuracy)",
             xlabel="Nominal video time (s); > marks right-censoring", ylabel="Persistent ID")
    fig.savefig(output / "track_persistence.png", dpi=140)
    plt.close(fig)
