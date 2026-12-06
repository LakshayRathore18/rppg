"""Independent native-frame SLIC and raw RGB reduction for V2.02."""

import numpy as np

from src.rgb_extraction import reduce_rgb
from src.superpixel_segmentation import segment_frame


SEGMENTATION = dict(target_count=150, compactness=10.0, iterations=10, min_element_size=25)
RGB_ATOL = 1e-10


def extract_frame(frame):
    result = segment_frame(frame, **SEGMENTATION)
    ids, areas, rgb = reduce_rgb(frame, result.labels)
    if not np.array_equal(ids, np.arange(len(ids))) or areas.sum() != frame.shape[0] * frame.shape[1]:
        raise ValueError("Incomplete native spatial partition")
    direct = frame.mean(axis=(0, 1), dtype=np.float64)[::-1]
    error = float(np.max(np.abs(np.average(rgb, axis=0, weights=areas) - direct)))
    if error > RGB_ATOL:
        raise ValueError(f"Native RGB conservation failed: {error}")
    return result.labels, areas, rgb, error


def partition_overlap(first, second):
    """Return exact partition equality modulo IDs and directional best-overlap fractions."""
    if first.shape != second.shape:
        raise ValueError("Partition geometry differs")
    left, a = np.unique(first, return_inverse=True)
    right, b = np.unique(second, return_inverse=True)
    overlap = np.bincount(a.ravel() * len(right) + b.ravel(),
                          minlength=len(left) * len(right)).reshape(len(left), len(right))
    exact = bool((np.count_nonzero(overlap, axis=0) == 1).all()
                 and (np.count_nonzero(overlap, axis=1) == 1).all())
    return exact, float(overlap.max(axis=0).sum() / first.size), float(overlap.max(axis=1).sum() / first.size)

