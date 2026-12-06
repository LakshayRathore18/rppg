"""Reference-free correspondence and fixed-cohort RGB measurements."""

import cv2
import numpy as np


GRID_STEP = 6
MIN_POINTS = 16
MIN_FRACTION = .25
FB_THRESHOLD = 1.5


def interior(labels):
    """One 3x3 erosion of each ID, excluding the frame border."""
    pad = np.pad(labels, 1, constant_values=-1)
    h, w = labels.shape
    return np.logical_and.reduce([
        labels == pad[y:y+h, x:x+w] for y in range(3) for x in range(3)
        if (y, x) != (1, 1)
    ])


def seed(labels, inside):
    y, x = np.indices(labels.shape)
    use = inside & (y % GRID_STEP == 0) & (x % GRID_STEP == 0)
    return np.column_stack((x[use], y[use])).astype(np.float32), labels[use]


def bounds(xy, shape):
    h, w = shape[:2]
    return np.isfinite(xy).all(axis=1) & (xy >= 0).all(axis=1) & (xy <= [w-1, h-1]).all(axis=1)


def bilinear(image, xy):
    """Full-precision bilinear sampling. Callers provide in-bounds points."""
    low = np.floor(xy).astype(np.intp)
    high = np.minimum(low + 1, np.asarray(image.shape[:2][::-1]) - 1)
    x, y = low.T
    X, Y = high.T
    dx, dy = (xy - low).T[:, :, None]
    return ((1-dx)*(1-dy)*image[y, x] + dx*(1-dy)*image[y, X]
            + (1-dx)*dy*image[Y, x] + dx*dy*image[Y, X])


def advance(xy, forward, backward, threshold=FB_THRESHOLD):
    """Mark first failure as bounds (1) or forward-backward disagreement (2)."""
    result = np.full_like(xy, np.nan)
    residual = np.full(len(xy), np.nan, dtype=np.float32)
    failure = np.zeros(len(xy), dtype=np.uint8)
    live = np.flatnonzero(np.isfinite(xy).all(axis=1))
    trial = xy[live] + bilinear(forward, xy[live])
    inside = bounds(trial, backward.shape)
    failure[live[~inside]] = 1
    live, trial = live[inside], trial[inside]
    residual[live] = np.linalg.norm(trial - xy[live] + bilinear(backward, trial), axis=1)
    good = residual[live] <= threshold
    failure[live[~good]] = 2
    result[live[good]] = trial[good]
    return result, failure, residual


def dense_geometry(previous, current, forward, backward, grid, n_ids):
    """Forward source retention and backward pullback overlap on the target."""
    same = previous == current
    counts = lambda ids: np.bincount(ids, minlength=n_ids)
    rows = dict(intersection=counts(current[same]))
    for prefix, src, dst, flow, inverse in (
        ("forward", previous, current, forward, backward),
        ("backward", current, previous, backward, forward),
    ):
        xy = grid + flow
        h, w = src.shape
        inside = ((xy >= 0) & (xy <= [w-1, h-1])).all(axis=-1)
        sampled = cv2.remap(inverse, xy, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        residual = np.linalg.norm(flow + sampled, axis=-1)
        valid = inside & (residual <= FB_THRESHOLD)
        x, y = np.floor(xy[valid] + .5).astype(np.intp).T
        matched = src[valid] == dst[y, x]
        rows[prefix + "_matched"] = counts(src[valid][matched])
        rows[prefix + "_in_bounds"] = counts(src[inside])
        rows[prefix + "_valid"] = counts(src[valid])
        rows[prefix + "_residual_sum"] = np.bincount(src[inside], residual[inside], minlength=n_ids)
        if prefix == "backward":
            rows["warped_area"] = counts(dst[y, x])
    return rows


def rgb_metrics(rgb):
    if not np.isfinite(rgb).all() or len(rgb) < 2:
        return {}
    delta = np.linalg.norm(np.diff(rgb, axis=0), axis=1)
    mean = rgb.mean(axis=0)
    relative = rgb / np.maximum(mean, 1e-12) - 1
    common = relative.mean(axis=1)
    return dict(rgb_jump_median=float(np.median(delta)), rgb_jump_p95=float(np.quantile(delta, .95)),
                absolute_rgb_rms=float(np.sqrt(np.mean((rgb - mean)**2))),
                relative_rgb_rms=float(np.sqrt(np.mean(relative**2))),
                common_mode_rms=float(np.sqrt(np.mean(common**2))),
                chromatic_rms=float(np.sqrt(np.mean((relative - common[:, None])**2))))


def enough(survivors, initial):
    return initial > 0 and survivors >= MIN_POINTS and survivors / initial >= MIN_FRACTION
