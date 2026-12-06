"""Bidirectional video motion and integer-label pullback; no reference inputs."""

from dataclasses import asdict, dataclass

import cv2
import numpy as np

from .superpixel_segmentation import validate_frame


@dataclass(frozen=True)
class FlowConfig:
    pyr_scale: float = 0.5
    levels: int = 3
    winsize: int = 21
    iterations: int = 3
    poly_n: int = 5
    poly_sigma: float = 1.2
    flags: int = 0
    fb_threshold_pixels: float = 1.5

    def validate(self):
        if not np.isfinite(self.pyr_scale) or not 0 < self.pyr_scale < 1:
            raise ValueError("pyr_scale must be finite and between zero and one")
        for name in ("levels", "winsize", "iterations"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} must be a positive integer")
        if self.poly_n not in (5, 7) or self.flags != 0:
            raise ValueError("This baseline supports poly_n 5/7 and flags=0")
        if (not np.isfinite(self.poly_sigma) or self.poly_sigma <= 0
                or not np.isfinite(self.fb_threshold_pixels) or self.fb_threshold_pixels < 0):
            raise ValueError("poly_sigma must be positive and FB threshold nonnegative, both finite")


@dataclass
class WarpedLabels:
    labels: np.ndarray
    valid: np.ndarray
    fb_error: np.ndarray
    motion: np.ndarray
    diagnostics: dict
    source_indices: tuple | None = None


def estimate_bidirectional(previous_bgr, current_bgr, config=FlowConfig()):
    config.validate()
    validate_frame(previous_bgr)
    validate_frame(current_bgr)
    if previous_bgr.shape != current_bgr.shape:
        raise ValueError("Consecutive frame dimensions must match")
    previous = cv2.cvtColor(previous_bgr, cv2.COLOR_BGR2GRAY)
    current = cv2.cvtColor(current_bgr, cv2.COLOR_BGR2GRAY)
    parameters = asdict(config)
    parameters.pop("fb_threshold_pixels")
    forward = cv2.calcOpticalFlowFarneback(previous, current, None, **parameters)
    backward = cv2.calcOpticalFlowFarneback(current, previous, None, **parameters)
    return forward, backward


def warp_persistent_labels(previous_ids, forward, backward, fb_threshold_pixels=1.5, *, keep_source_indices=False):
    """Pull previous int32 IDs to q using p=q+B(q), never interpolating IDs.

    Nearest-neighbour ties use floor(p+0.5). Continuous coordinates must first
    lie inside [0,W-1] x [0,H-1]. Forward vectors alone are bilinearly sampled.
    The four interpolation samples must be finite (a conservative check).
    """
    if (not isinstance(previous_ids, np.ndarray) or previous_ids.ndim != 2
            or previous_ids.dtype != np.int32 or not previous_ids.size or np.any(previous_ids < 0)):
        raise ValueError("Previous IDs must be a fully assigned, nonnegative int32 map")
    height, width = previous_ids.shape
    for field in (forward, backward):
        if not isinstance(field, np.ndarray) or field.shape != (height, width, 2) or not np.issubdtype(field.dtype, np.floating):
            raise ValueError("Each flow must be a floating H x W x 2 array")
    if not np.isfinite(fb_threshold_pixels) or fb_threshold_pixels < 0:
        raise ValueError("FB threshold must be finite and nonnegative")
    ys, xs = np.indices((height, width), dtype=np.float32)
    finite_b = np.all(np.isfinite(backward), axis=2)
    finite_f = np.all(np.isfinite(forward), axis=2)
    px = xs + np.where(finite_b, backward[:, :, 0], 0)
    py = ys + np.where(finite_b, backward[:, :, 1], 0)
    inside = finite_b & (px >= 0) & (px <= width - 1) & (py >= 0) & (py <= height - 1)
    # Clipping below is only for safe array access. The inside mask rejects
    # all out-of-bounds samples; border coordinates are never accepted by clipping.
    safe_x = np.clip(px, 0, width - 1)
    safe_y = np.clip(py, 0, height - 1)
    x0 = np.floor(safe_x).astype(np.intp)
    y0 = np.floor(safe_y).astype(np.intp)
    x1 = np.minimum(x0 + 1, width - 1)
    y1 = np.minimum(y0 + 1, height - 1)
    dx, dy = (safe_x - x0)[..., None], (safe_y - y0)[..., None]
    supported = inside & finite_f[y0, x0] & finite_f[y0, x1] & finite_f[y1, x0] & finite_f[y1, x1]
    clean_forward = np.where(np.isfinite(forward), forward, 0)
    sampled_f = ((1-dx)*(1-dy)*clean_forward[y0, x0] + dx*(1-dy)*clean_forward[y0, x1]
                 + (1-dx)*dy*clean_forward[y1, x0] + dx*dy*clean_forward[y1, x1])
    clean_b = np.where(np.isfinite(backward), backward, 0)
    error = np.linalg.norm(clean_b + sampled_f, axis=2)
    supported &= np.isfinite(error)
    valid = supported & (error <= fb_threshold_pixels)
    warped = np.full((height, width), -1, dtype=np.int32)
    nx = np.floor(safe_x + 0.5).astype(np.intp)
    ny = np.floor(safe_y + 0.5).astype(np.intp)
    warped[valid] = previous_ids[ny[valid], nx[valid]]
    fb_error = np.where(supported, error, np.nan).astype(np.float32)
    motion = np.where(finite_b, np.linalg.norm(clean_b, axis=2), np.nan).astype(np.float32)
    return WarpedLabels(warped, valid, fb_error, motion, {
        "valid_pixel_count": int(valid.sum()), "valid_flow_fraction": float(valid.mean()),
        "forward_finite_fraction": float(finite_f.mean()), "backward_finite_fraction": float(finite_b.mean()),
        "out_of_bounds_or_nonfinite_backward_pixels": int((~inside).sum()),
        "unsupported_forward_samples": int((inside & ~supported).sum()),
        "inconsistent_pixels": int((supported & ~valid).sum()),
        "fb_threshold_pixels": float(fb_threshold_pixels),
        "label_sampling": "nearest integer floor(p+0.5); int32 direct indexing; -1 only in temporary warp",
        "flow_units": "pixels per consecutive frame pair",
    }, (ny, nx) if keep_source_indices else None)
