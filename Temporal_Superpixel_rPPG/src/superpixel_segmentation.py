"""Full-frame spatial SLIC initialization. No temporal or reference inputs."""

from dataclasses import dataclass
import math
from numbers import Real
from time import perf_counter

import cv2
import numpy as np


@dataclass
class SegmentationResult:
    labels: np.ndarray
    regions: list[dict]
    adjacency: dict[int, list[int]]
    parameters: dict
    validation: dict
    connectivity: dict
    timing: dict


def validate_frame(frame: np.ndarray) -> None:
    if not isinstance(frame, np.ndarray):
        raise ValueError("Frame must be a NumPy array")
    if frame.ndim != 3 or frame.shape[2] != 3 or min(frame.shape[:2]) < 2:
        raise ValueError("Frame must be H x W x 3 BGR with both dimensions at least 2")
    if frame.dtype != np.uint8:
        raise ValueError("Frame must have uint8 dtype; no automatic normalization is applied")


def _integer(value, name: str, minimum: int, maximum: int | None = None) -> int:
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, (int, np.integer)):
        raise ValueError(f"{name} must be an integer")
    if value < minimum or (maximum is not None and value > maximum):
        raise ValueError(f"{name} must be between {minimum} and {maximum or 'the supported maximum'}")
    return int(value)


def _validate_labels(labels: np.ndarray) -> None:
    if (not isinstance(labels, np.ndarray) or labels.ndim != 2 or labels.size == 0
            or not np.issubdtype(labels.dtype, np.integer)):
        raise ValueError("Labels must be a nonempty two-dimensional integer array")
    if np.any(labels < 0):
        raise ValueError("Every pixel must have a nonnegative label")


def _bounds(labels: np.ndarray, count: int) -> tuple:
    ys, xs = np.indices(labels.shape)
    flat = labels.ravel()
    xmin = np.full(count, labels.shape[1], dtype=int)
    ymin = np.full(count, labels.shape[0], dtype=int)
    xmax = np.full(count, -1, dtype=int)
    ymax = np.full(count, -1, dtype=int)
    np.minimum.at(xmin, flat, xs.ravel())
    np.minimum.at(ymin, flat, ys.ravel())
    np.maximum.at(xmax, flat, xs.ravel())
    np.maximum.at(ymax, flat, ys.ravel())
    return xmin, ymin, xmax + 1, ymax + 1


def connected_label_components(labels: np.ndarray) -> tuple[np.ndarray, dict]:
    """Remap IDs and explicitly split disconnected islands with 4-connectivity.

    This never merges different input labels. Existing pixel assignments change
    only in the sense that disconnected components get separate local IDs.
    """
    _validate_labels(labels)
    original_ids, inverse = np.unique(labels, return_inverse=True)
    canonical = inverse.reshape(labels.shape).astype(np.int32)
    count = len(original_ids)
    xmin, ymin, xmax, ymax = _bounds(canonical, count)
    result = np.full(labels.shape, -1, dtype=np.int32)
    mapping = []
    disconnected = 0
    next_id = 0
    for local_id, original_id in enumerate(original_ids):
        window = np.s_[ymin[local_id]:ymax[local_id], xmin[local_id]:xmax[local_id]]
        mask = np.ascontiguousarray(canonical[window] == local_id, dtype=np.uint8)
        component_count, components = cv2.connectedComponents(mask, connectivity=4)
        number = component_count - 1
        disconnected += int(number > 1)
        view = result[window]
        ids = []
        for component in range(1, component_count):
            view[components == component] = next_id
            ids.append(next_id)
            next_id += 1
        mapping.append({"opencv_label_id": int(original_id), "local_ids": ids,
                        "component_count": number})
    if np.any(result < 0):
        raise RuntimeError("Component labeling left unassigned pixels")
    return result, {
        "connectivity": 4, "labels_before_explicit_component_split": count,
        "disconnected_labels_before_split": disconnected,
        "regions_added_by_component_split": next_id - count,
        "labels_after_component_split": next_id,
        "procedure": "OpenCV enforcement, then split each remaining 4-connected component; no additional merging",
        "opencv_to_local_id_mapping": mapping,
    }


def region_adjacency(labels: np.ndarray) -> dict[int, list[int]]:
    _validate_labels(labels)
    graph = {int(region_id): set() for region_id in np.unique(labels)}
    for left, right in ((labels[:, :-1], labels[:, 1:]), (labels[:-1, :], labels[1:, :])):
        changed = left != right
        pairs = np.stack((left[changed], right[changed]), axis=1)
        if pairs.size:
            for a, b in np.unique(np.sort(pairs, axis=1), axis=0):
                graph[int(a)].add(int(b))
                graph[int(b)].add(int(a))
    return {region_id: sorted(neighbours) for region_id, neighbours in graph.items()}


def region_metadata(frame_bgr: np.ndarray, labels: np.ndarray) -> tuple[list[dict], dict]:
    validate_frame(frame_bgr)
    _validate_labels(labels)
    if labels.shape != frame_bgr.shape[:2]:
        raise ValueError("Label shape must match the original frame")
    ids = np.unique(labels)
    if not np.array_equal(ids, np.arange(ids.size)):
        raise ValueError("Metadata requires contiguous zero-based labels")
    count = ids.size
    flat = labels.ravel()
    areas = np.bincount(flat, minlength=count)
    ys, xs = np.indices(labels.shape)
    cx = np.bincount(flat, weights=xs.ravel(), minlength=count) / areas
    cy = np.bincount(flat, weights=ys.ravel(), minlength=count) / areas
    xmin, ymin, xmax, ymax = _bounds(labels, count)
    # No colour preprocessing is used for measurements; BGR channels are reversed
    # only in the ordering of the reported means.
    means_rgb = [np.bincount(flat, weights=frame_bgr[:, :, channel].ravel(), minlength=count) / areas
                 for channel in (2, 1, 0)]
    adjacency = region_adjacency(labels)
    regions = []
    for region_id in range(count):
        regions.append({
            "local_id": region_id, "area_pixels": int(areas[region_id]),
            "centroid_x_pixels": float(cx[region_id]), "centroid_y_pixels": float(cy[region_id]),
            "bbox_x_min_pixels": int(xmin[region_id]), "bbox_y_min_pixels": int(ymin[region_id]),
            "bbox_x_max_exclusive_pixels": int(xmax[region_id]),
            "bbox_y_max_exclusive_pixels": int(ymax[region_id]),
            "mean_r_0_255": float(means_rgb[0][region_id]),
            "mean_g_0_255": float(means_rgb[1][region_id]),
            "mean_b_0_255": float(means_rgb[2][region_id]),
            "neighbour_ids": adjacency[region_id],
        })
    return regions, adjacency


def validate_segmentation(labels: np.ndarray, regions: list[dict], adjacency: dict) -> dict:
    _validate_labels(labels)
    ids = np.unique(labels)
    contiguous = bool(np.array_equal(ids, np.arange(ids.size)))
    if not contiguous:
        raise ValueError("Output labels must be contiguous and zero-based")
    areas = np.bincount(labels.ravel())
    xmin, ymin, xmax, ymax = _bounds(labels, ids.size)
    disconnected = 0
    for region_id in ids:
        mask = np.ascontiguousarray(labels[ymin[region_id]:ymax[region_id],
                                          xmin[region_id]:xmax[region_id]] == region_id, dtype=np.uint8)
        disconnected += int(cv2.connectedComponents(mask, connectivity=4)[0] != 2)
    expected_graph = region_adjacency(labels)
    graph_valid = adjacency == expected_graph
    symmetric = all(a != b and b in adjacency and a in adjacency[b]
                    for a, neighbours in adjacency.items() for b in neighbours)
    metadata_valid = len(regions) == ids.size
    for region_id, region in enumerate(regions):
        if region_id >= ids.size:
            metadata_valid = False
            break
        metadata_valid &= (
            region["local_id"] == region_id and region["area_pixels"] == int(areas[region_id])
            and region["bbox_x_min_pixels"] == int(xmin[region_id])
            and region["bbox_y_min_pixels"] == int(ymin[region_id])
            and region["bbox_x_max_exclusive_pixels"] == int(xmax[region_id])
            and region["bbox_y_max_exclusive_pixels"] == int(ymax[region_id])
            and xmin[region_id] <= region["centroid_x_pixels"] < xmax[region_id]
            and ymin[region_id] <= region["centroid_y_pixels"] < ymax[region_id]
            and region["neighbour_ids"] == expected_graph[int(region_id)]
        )
    valid = bool(disconnected == 0 and graph_valid and symmetric and metadata_valid)
    validation = {
        "passed": valid, "shape": list(labels.shape), "dtype": str(labels.dtype),
        "valid_pixel_count": int(areas.sum()), "assigned_pixel_percentage": 100.0,
        "unique_label_count": int(ids.size), "nonnegative": True,
        "contiguous_zero_based_ids": contiguous, "every_label_present": bool(np.all(areas > 0)),
        "disconnected_label_count": disconnected, "area_sum_pixels": int(areas.sum()),
        "region_metadata_consistent": bool(metadata_valid),
        "adjacency_symmetric_no_self_edges": symmetric,
        "adjacency_matches_shared_4_boundaries": graph_valid,
        "undirected_adjacency_edge_count": sum(map(len, adjacency.values())) // 2,
        "region_area_pixels": {"minimum": int(areas.min()), "median": float(np.median(areas)),
                               "mean": float(areas.mean()), "maximum": int(areas.max())},
    }
    if not valid:
        raise RuntimeError(f"Segmentation validation failed: {validation}")
    return validation


def segment_frame(frame_bgr: np.ndarray, target_count: int = 150, compactness: float = 10.0,
                  iterations: int = 10, min_element_size: int = 25) -> SegmentationResult:
    """Run explicit SLIC on OpenCV uint8 Lab, preserving the original BGR array."""
    validate_frame(frame_bgr)
    height, width = frame_bgr.shape[:2]
    target_count = _integer(target_count, "target_count", 1, height * width)
    iterations = _integer(iterations, "iterations", 1)
    min_element_size = _integer(min_element_size, "min_element_size", 0, 100)
    if (isinstance(compactness, (bool, np.bool_)) or not isinstance(compactness, Real)
            or not np.isfinite(compactness) or compactness <= 0):
        raise ValueError("compactness must be a finite positive real number")
    region_size = max(2, round(math.sqrt(height * width / target_count)))
    if region_size > min(height, width):
        raise ValueError("Requested target count gives a region size larger than a frame dimension")
    if not hasattr(cv2, "ximgproc") or not hasattr(cv2.ximgproc, "createSuperpixelSLIC"):
        raise RuntimeError("Installed OpenCV lacks contrib SLIC; no alternative algorithm was selected")
    start = perf_counter()
    # OpenCV's uint8 CIELAB encoding: L* mapped to 0..255, a*/b* offset by 128.
    # No Gaussian blur, resizing, or intensity normalization is applied.
    lab = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2LAB)
    slic = cv2.ximgproc.createSuperpixelSLIC(lab, algorithm=cv2.ximgproc.SLIC,
                                          region_size=region_size, ruler=float(compactness))
    slic.iterate(iterations)
    slic.enforceLabelConnectivity(min_element_size=min_element_size)
    labels = slic.getLabels()
    reported_count = int(slic.getNumberOfSuperpixels())
    slic_done = perf_counter()
    labels, connectivity = connected_label_components(labels)
    regions, adjacency = region_metadata(frame_bgr, labels)
    validation = validate_segmentation(labels, regions, adjacency)
    done = perf_counter()
    connectivity["opencv_reported_count_after_enforcement"] = reported_count
    return SegmentationResult(
        labels, regions, adjacency,
        {"algorithm": "cv2.ximgproc.SLIC", "algorithm_enum": int(cv2.ximgproc.SLIC),
         "input_colour_space": "OpenCV uint8 CIELAB (BGR2LAB once)",
         "target_count": target_count, "region_size_pixels": region_size,
         "compactness_ruler": float(compactness), "iterations": iterations,
         "min_element_size_percent": min_element_size},
        validation, connectivity,
        {"slic_seconds": slic_done - start, "total_segmentation_seconds": done - start,
         "definition": "perf_counter wall time; SLIC includes BGR2LAB, construction, iterate, enforce and getLabels/count; total adds explicit component handling, region metadata and validation; excludes video decoding, visualization and disk I/O"},
    )


def boundary_mask(labels: np.ndarray) -> np.ndarray:
    """Mark both pixels touching each unlike horizontal/vertical label pair."""
    _validate_labels(labels)
    mask = np.zeros(labels.shape, dtype=bool)
    horizontal = labels[:, 1:] != labels[:, :-1]
    vertical = labels[1:, :] != labels[:-1, :]
    mask[:, 1:] |= horizontal
    mask[:, :-1] |= horizontal
    mask[1:, :] |= vertical
    mask[:-1, :] |= vertical
    return mask


def boundary_overlay(frame_bgr: np.ndarray, labels: np.ndarray) -> np.ndarray:
    validate_frame(frame_bgr)
    if frame_bgr.shape[:2] != labels.shape:
        raise ValueError("Frame and label dimensions differ")
    overlay = frame_bgr.copy()
    overlay[boundary_mask(labels)] = (0, 255, 0)
    return overlay


def region_colour_image(labels: np.ndarray) -> np.ndarray:
    """Return deterministic cosmetic BGR colours; these are not measurements."""
    _validate_labels(labels)
    palette = np.random.default_rng(0).integers(40, 240, size=(int(labels.max()) + 1, 3), dtype=np.uint8)
    return palette[labels]


def id_overlay(frame_bgr: np.ndarray, result: SegmentationResult) -> np.ndarray:
    overlay = boundary_overlay(frame_bgr, result.labels)
    for region in result.regions:
        text = str(region["local_id"])
        size, _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.32, 1)
        x = int(round(region["centroid_x_pixels"])) - size[0] // 2
        y = int(round(region["centroid_y_pixels"])) + size[1] // 2
        origin = (max(0, min(x, overlay.shape[1] - size[0])), max(size[1], min(y, overlay.shape[0] - 1)))
        cv2.putText(overlay, text, origin, cv2.FONT_HERSHEY_SIMPLEX, 0.32, (0, 0, 0), 3, cv2.LINE_AA)
        cv2.putText(overlay, text, origin, cv2.FONT_HERSHEY_SIMPLEX, 0.32, (255, 255, 255), 1, cv2.LINE_AA)
    return overlay
