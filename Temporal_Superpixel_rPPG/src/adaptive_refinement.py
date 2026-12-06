"""Conservative optical-flow propagation, appearance rejection and SLIC refresh.

This is not IBIS. Invalid areas get independent partition components, never
filled into an existing track. Partition completeness does not imply validity.
"""
from dataclasses import dataclass

import cv2
import numpy as np

from .superpixel_segmentation import connected_label_components, segment_frame, _bounds
from .temporal_propagation import WarpedLabels


def geometry(labels):
    count = int(labels.max()) + 1
    flat = labels.ravel()
    areas = np.bincount(flat, minlength=count)
    ys, xs = np.indices(labels.shape)
    cx = np.bincount(flat, weights=xs.ravel(), minlength=count) / areas
    cy = np.bincount(flat, weights=ys.ravel(), minlength=count) / areas
    xmin, ymin, xmax, ymax = _bounds(labels, count)
    return [{"local_id": i, "area_pixels": int(areas[i]),
             "centroid_x_pixels": float(cx[i]), "centroid_y_pixels": float(cy[i]),
             "bbox_x_min_pixels": int(xmin[i]), "bbox_y_min_pixels": int(ymin[i]),
             "bbox_x_max_exclusive_pixels": int(xmax[i]), "bbox_y_max_exclusive_pixels": int(ymax[i])}
            for i in range(count)]


@dataclass(frozen=True)
class RefinementConfig:
    interval: int = 5
    min_flow_fraction: float = 0.95
    max_pixel_lab_change: float = 30.0
    max_anchor_lab_change: float = 35.0
    min_area_ratio: float = 0.5
    max_area_ratio: float = 2.0
    max_rejected_fraction: float = 0.05
    max_bad_region_fraction: float = 0.10


def appearance_check(previous, current, backward, threshold):
    """Check original-frame Lab differences at the backward-flow coordinates."""
    lab_previous = cv2.cvtColor(previous, cv2.COLOR_BGR2LAB).astype(np.float32)
    lab_current = cv2.cvtColor(current, cv2.COLOR_BGR2LAB).astype(np.float32)
    ys, xs = np.indices(previous.shape[:2], dtype=np.float32)
    coordinates = np.nan_to_num(backward, nan=0.0, posinf=0.0, neginf=0.0)
    sampled = cv2.remap(lab_previous, xs + coordinates[..., 0], ys + coordinates[..., 1],
                        cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
    return lab_current, np.linalg.norm(lab_current - sampled, axis=2) <= threshold


class AdaptiveRefiner:
    def __init__(self, config=RefinementConfig()):
        if config.interval < 1:
            raise ValueError("Refresh interval must be positive")
        self.config, self.last_refresh = config, 0
        self.anchors = {}

    def observe(self, frame, persistent_ids):
        """Anchor new IDs once; never update old anchors to conceal slow drift."""
        lab = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB).astype(np.float32)
        ids, compact, counts = np.unique(persistent_ids, return_inverse=True, return_counts=True)
        means = np.stack([np.bincount(compact.ravel(), weights=lab[..., c].ravel()) / counts
                          for c in range(3)], axis=1)
        self.anchors = {int(pid): self.anchors.get(int(pid), means[i]) for i, pid in enumerate(ids)}

    def refine(self, previous, current, previous_ids, warped, backward, index, *, source_ok=None, appearance=None):
        c = self.config
        lab_current, appearance_ok = (appearance if appearance is not None else
                                      appearance_check(previous, current, backward, c.max_pixel_lab_change))
        valid = warped.valid & appearance_ok
        if source_ok is not None:
            valid &= source_ok
        previous_unique, previous_counts = np.unique(previous_ids, return_counts=True)
        ids, compact, counts = np.unique(warped.labels[valid], return_inverse=True, return_counts=True)
        means = np.stack([np.bincount(compact.ravel(), weights=lab_current[..., k][valid]) / counts
                          for k in range(3)], axis=1) if len(ids) else np.empty((0, 3))
        previous_areas = dict(zip(previous_unique.tolist(), previous_counts.tolist()))
        bad_ids = []
        for i, pid in enumerate(ids):
            ratio = counts[i] / previous_areas[int(pid)]
            anchor = self.anchors.get(int(pid))
            if (not c.min_area_ratio <= ratio <= c.max_area_ratio or anchor is None
                    or np.linalg.norm(means[i] - anchor) > c.max_anchor_lab_change):
                bad_ids.append(int(pid))
        if bad_ids:
            valid &= ~np.isin(warped.labels, bad_ids)
        filtered = warped.labels.copy()
        filtered[~valid] = -1
        diagnostics = {**warped.diagnostics, "valid_flow_fraction": float(valid.mean()),
                       "valid_pixel_count": int(valid.sum()),
                       "flow_and_appearance_valid_fraction": float(valid.mean()),
                       "appearance_rejected_pixels": int((warped.valid & ~appearance_ok).sum()),
                       "area_or_anchor_rejected_regions": len(bad_ids)}
        gated = WarpedLabels(filtered, valid, warped.fb_error, warped.motion, diagnostics)
        reasons = []
        if index - self.last_refresh >= c.interval:
            reasons.append("periodic")
        if warped.valid.mean() < c.min_flow_fraction:
            reasons.append("low_flow_support")
        if np.mean(warped.valid & ~appearance_ok) > c.max_rejected_fraction:
            reasons.append("appearance_change")
        if len(bad_ids) / len(previous_unique) > c.max_bad_region_fraction:
            reasons.append("area_or_anchor_degradation")
        if reasons:
            labels, regions = self.refresh(current, index)
        else:
            labels, regions = self.propagate(gated, lab_current)
        return labels, regions, gated, reasons

    def refresh(self, current, index):
        segmentation = segment_frame(current, target_count=150, compactness=10.0,
                                     iterations=10, min_element_size=25)
        self.last_refresh = index
        return segmentation.labels, segmentation.regions

    def propagate(self, gated, lab_current):
        # Compact IDs before assigning holes so allocations depend on active IDs.
        _, compact = np.unique(gated.labels, return_inverse=True)
        partition = compact.reshape(gated.labels.shape).astype(np.int32)
        _, components = cv2.connectedComponents((~gated.valid).astype(np.uint8), connectivity=4)
        if (~gated.valid).any():
            partition[~gated.valid] = int(partition.max()) + components[~gated.valid]
        labels, _ = connected_label_components(partition)
        return labels, geometry(labels)
