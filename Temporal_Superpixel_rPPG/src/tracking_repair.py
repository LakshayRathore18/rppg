"""Stage 3.2 partition repair and conservative per-pixel support."""

from dataclasses import dataclass

import cv2
import numpy as np

from .adaptive_refinement import AdaptiveRefiner, geometry
from .superpixel_segmentation import connected_label_components


FLOW, APPEARANCE, SOURCE, REPAIRED, UNRESOLVED, SUPPORT, ASSOCIATION = (1, 2, 4, 8, 16, 32, 64)


@dataclass(frozen=True)
class RepairConfig:
    hole_size_exclusive: int = 25
    max_boundary_lab_distance: float = 18.0
    min_boundary_contacts: int = 2
    min_boundary_share: float = 0.65
    min_supported_pixels: int = 100
    min_supported_fraction: float = 0.60

    def __post_init__(self):
        for name in ("hole_size_exclusive", "min_boundary_contacts", "min_supported_pixels"):
            if getattr(self, name) < 1:
                raise ValueError(f"{name} must be positive")
        for name in ("min_boundary_share", "min_supported_fraction"):
            if not 0 < getattr(self, name) <= 1:
                raise ValueError(f"{name} must be in (0, 1]")
        if not np.isfinite(self.max_boundary_lab_distance) or self.max_boundary_lab_distance < 0:
            raise ValueError("Boundary Lab distance must be finite and nonnegative")


@dataclass
class PartitionRepair:
    labels: np.ndarray
    core: np.ndarray
    repaired: np.ndarray
    unresolved: np.ndarray
    small_holes: int
    repaired_holes: int
    detached_components: int


def repair_partition(warped, valid, lab, config=RepairConfig()):
    """Keep the largest 4-connected core per ID and repair uniquely compatible holes.

    Detached components remain independent and invalid even if a repair would
    reconnect them. Boundary votes come only from original retained cores, so
    neither raster processing order nor a previous repair can affect a vote.
    """
    if np.any(warped[valid] < 0):
        raise ValueError("Valid warp pixels must carry nonnegative IDs")
    missing = ~valid
    # Label zero is also a real ID. Make invalid areas a distinct class before
    # splitting, including when historical IDs are at the int32 limit.
    classes = warped
    if missing.any():
        classes = np.zeros(warped.shape, np.int32)
        classes[valid] = np.unique(warped[valid], return_inverse=True)[1] + 1
    labels, components = connected_label_components(classes)
    sizes = np.bincount(labels.ravel())
    keep = np.zeros(len(sizes), bool)
    detached = 0
    for group in components["opencv_to_local_id_mapping"]:
        if missing.any() and group["opencv_label_id"] == 0:
            continue
        pieces = group["local_ids"]
        keep[max(pieces, key=lambda i: (sizes[i], -i))] = True
        detached += len(pieces) - 1
    core = keep[labels]
    repaired = np.zeros_like(valid)
    if not missing.any():
        return PartitionRepair(labels, core, repaired, ~core, 0, 0, detached)

    # Each missing component already has a unique, connected spatial label.
    hole_ids = components["opencv_to_local_id_mapping"][0]["local_ids"]
    small = np.zeros(len(sizes), bool)
    small[hole_ids] = sizes[hole_ids] < config.hole_size_exclusive
    ys, xs = np.nonzero(small[labels])
    order = np.argsort(labels[ys, xs], kind="stable")
    ys, xs = ys[order], xs[order]
    groups = np.split(np.arange(len(xs)), np.flatnonzero(np.diff(labels[ys, xs])) + 1)
    result = labels.copy()
    repaired_count = 0
    height, width = labels.shape
    for group in groups:
        if not len(group):
            continue
        y, x = ys[group], xs[group]
        ny = (y[:, None] + [-1, 1, 0, 0]).ravel()
        nx = (x[:, None] + [0, 0, -1, 1]).ravel()
        inside = (ny >= 0) & (ny < height) & (nx >= 0) & (nx < width)
        ny, nx = ny[inside], nx[inside]
        boundary_core = core[ny, nx]
        bids = labels[ny[boundary_core], nx[boundary_core]]
        candidates, counts = np.unique(bids, return_counts=True)
        compatible = []
        for pid, count in zip(candidates, counts, strict=True):
            if count < config.min_boundary_contacts:
                continue
            touches = bids == pid
            boundary_mean = lab[ny[boundary_core][touches], nx[boundary_core][touches]].mean(axis=0)
            distances = np.linalg.norm(lab[y, x] - boundary_mean, axis=1)
            if np.all(distances <= config.max_boundary_lab_distance):
                compatible.append((pid, count))
        if len(compatible) == 1 and compatible[0][1] >= config.min_boundary_share * len(bids):
            result[y, x] = compatible[0][0]
            repaired[y, x] = True
            repaired_count += 1
    _, compact = np.unique(result, return_inverse=True)
    return PartitionRepair(compact.reshape(labels.shape).astype(np.int32), core, repaired,
                           ~(core | repaired), int(small.sum()), repaired_count, detached)


class RepairRefiner(AdaptiveRefiner):
    def __init__(self, config, repair):
        super().__init__(config)
        self.repair = repair
        self.partition = None
        self.attempt = None

    def refine(self, previous, current, previous_ids, warped, backward, index, **kwargs):
        self.partition = self.attempt = None
        labels, regions, gated, reasons = super().refine(
            previous, current, previous_ids, warped, backward, index, **kwargs)
        if self.partition is not None:
            self.attempt = self.partition
            if self.partition.unresolved.mean() > self.config.max_rejected_fraction:
                labels, regions = self.refresh(current, index)
                reasons = ["unresolved_partition_support"]
                self.partition = None
            else:
                gated.valid = self.partition.core
                gated.labels[~gated.valid] = -1
                gated.diagnostics.update(valid_pixel_count=int(gated.valid.sum()),
                                         valid_flow_fraction=float(gated.valid.mean()))
        return labels, regions, gated, reasons

    def propagate(self, gated, lab_current):
        self.partition = repair_partition(gated.labels, gated.valid, lab_current, self.repair)
        return self.partition.labels, geometry(self.partition.labels)


def rgb_statistics(frame, local, support, counts, config=RepairConfig()):
    """Complete raw RGB means and thresholded support-only RGB means."""
    flat, mask = local.ravel(), support.ravel()
    supported = np.bincount(flat[mask], minlength=len(counts))
    fractions = supported / counts
    eligible = (supported >= config.min_supported_pixels) & (fractions >= config.min_supported_fraction)
    full = np.column_stack([np.bincount(flat, weights=frame[..., c].ravel()) / counts
                            for c in (2, 1, 0)])
    means = np.full(full.shape, np.nan)
    for channel, c in enumerate((2, 1, 0)):
        sums = np.bincount(flat[mask], weights=frame[..., c].ravel()[mask], minlength=len(counts))
        means[eligible, channel] = sums[eligible] / supported[eligible]
    return full, means, supported, fractions, eligible
