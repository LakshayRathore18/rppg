"""Raw, full-region RGB observations; no temporal or physiological processing.

CSV floats use Python's round-trip float64 representation. Blank nullable fields
reload as None, never as zero. The iterator is the shared input contract for later
consumers; it does not decode video or merge IDs.
"""

import csv
import gzip
from itertools import groupby
from pathlib import Path

import numpy as np


INT_FIELDS = {
    "frame_index", "local_id", "persistent_id", "birth_frame", "consecutive_age_frames",
    "area_pixels", "bbox_x_min_pixels", "bbox_y_min_pixels", "bbox_x_max_exclusive_pixels",
    "bbox_y_max_exclusive_pixels", "predecessor_id",
}
BOOL_FIELDS = {"spatial_valid", "temporal_match_valid", "observation_valid",
               "correspondence_score_available"}
TEXT_FIELDS = {"match_status", "decoder_backend"}
SOURCE_FIELDS = (
    "frame_index", "decoder_timestamp_seconds", "nominal_timestamp_seconds", "local_id",
    "persistent_id", "birth_frame", "birth_timestamp_seconds", "consecutive_age_frames",
    "area_pixels", "centroid_x_pixels", "centroid_y_pixels", "bbox_x_min_pixels",
    "bbox_y_min_pixels", "bbox_x_max_exclusive_pixels", "bbox_y_max_exclusive_pixels",
    "predecessor_id", "match_status", "spatial_valid", "temporal_match_valid", "iou",
    "current_support", "previous_support", "motion_median_pixels", "fb_error_mean_pixels",
    "fb_error_median_pixels", "valid_flow_coverage", "tracking_confidence",
)
EXTRA_FIELDS = ("mean_r", "mean_g", "mean_b", "decoder_backend", "observation_valid",
                "correspondence_score_available")
OBSERVATION_FIELDS = SOURCE_FIELDS + EXTRA_FIELDS
NULLABLE_FIELDS = {"predecessor_id", "iou", "current_support", "previous_support",
                   "motion_median_pixels", "fb_error_mean_pixels", "fb_error_median_pixels",
                   "valid_flow_coverage", "tracking_confidence"}


def typed_row(row, fields):
    if set(row) != set(fields):
        raise ValueError("Unexpected observation schema/columns")
    result = {}
    for key, value in row.items():
        if value == "" and key in NULLABLE_FIELDS:
            result[key] = None
        elif key in BOOL_FIELDS:
            if value not in ("True", "False"):
                raise ValueError(f"Invalid boolean {key}: {value}")
            result[key] = value == "True"
        elif key in INT_FIELDS:
            result[key] = int(value)
        elif key in TEXT_FIELDS:
            result[key] = value
        else:
            result[key] = float(value)
            if not np.isfinite(result[key]):
                raise ValueError(f"Nonfinite {key}")
    return result


def iter_metadata_frames(path):
    """Stream exactly one frame's original, typed Stage 3 metadata at a time."""
    with Path(path).open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != list(SOURCE_FIELDS):
            raise ValueError("Stage 3 metadata columns differ from confirmed schema")
        for expected, (index, group) in enumerate(groupby(reader, lambda r: int(r["frame_index"]))):
            if index != expected:
                raise ValueError(f"Nonconsecutive metadata frame {index}, expected {expected}")
            yield index, [typed_row(row, SOURCE_FIELDS) for row in group]


def reduce_rgb(frame_bgr, labels):
    """Return observed IDs, pixel counts and float64 RGB means, without mutation.

    Only compact observed IDs index bincount: even sparse int64 IDs do not cause
    allocations proportional to the largest persistent ID. Absent IDs get no row.
    """
    if (frame_bgr.dtype != np.uint8 or frame_bgr.ndim != 3 or frame_bgr.shape[2] != 3
            or labels.ndim != 2 or labels.shape != frame_bgr.shape[:2] or not labels.size
            or not np.issubdtype(labels.dtype, np.integer) or np.any(labels < 0)):
        raise ValueError("Expected unmodified uint8 BGR pixels and fully assigned integer labels")
    ids, inverse, counts = np.unique(labels, return_inverse=True, return_counts=True)
    inverse = inverse.ravel()
    pixels = frame_bgr.reshape(-1, 3)
    means = np.column_stack([
        np.bincount(inverse, weights=pixels[:, channel].astype(np.float64), minlength=len(ids)) / counts
        for channel in (2, 1, 0)
    ])
    return ids, counts, means


def aligned_observations(frame, info, map_record, metadata_record, expected_shape, expected_fps):
    """Reject index/timeline/geometry/score mismatches before emitting any rows."""
    index, labels, decoder, nominal = map_record
    meta_index, source_rows = metadata_record
    if index != info["frame_index"] or meta_index != index:
        raise ValueError("Video/map/metadata frame index mismatch")
    if (labels.dtype != np.int32 or tuple(labels.shape) != tuple(expected_shape)
            or tuple(frame.shape[:2]) != tuple(expected_shape)):
        raise ValueError(f"Video/map dimension or map dtype mismatch at {index}")
    if (not np.isclose(info["fps_metadata"], expected_fps, atol=1e-9, rtol=0)
            or not np.isclose(info["decoder_timestamp_seconds"], decoder, atol=1e-6, rtol=0)
            or not np.isclose(info["nominal_timestamp_seconds"], nominal, atol=1e-9, rtol=0)
            or not np.isclose(nominal, index / expected_fps, atol=1e-9, rtol=0)):
        raise ValueError(f"Video/map timestamp or FPS mismatch at {index}")
    ids, counts, means = reduce_rgb(frame, labels)
    lookup = {row["persistent_id"]: row for row in source_rows}
    if len(lookup) != len(source_rows) or set(lookup) != set(map(int, ids)):
        raise ValueError(f"Map/metadata observed IDs mismatch at {index}")
    result = []
    for pid, area, rgb in zip(ids, counts, means):
        row = lookup[int(pid)].copy()
        if (row["frame_index"] != index or row["area_pixels"] != int(area)
                or not np.isclose(row["decoder_timestamp_seconds"], decoder, atol=1e-9, rtol=0)
                or not np.isclose(row["nominal_timestamp_seconds"], nominal, atol=1e-9, rtol=0)):
            raise ValueError(f"Region area/timestamp mismatch at {index}, ID {pid}")
        inherited = row["match_status"] == "inherited"
        if row["match_status"] not in ("initial", "birth", "inherited"):
            raise ValueError("Unknown match status")
        if row["temporal_match_valid"] != inherited:
            raise ValueError("Match status and temporal validity disagree")
        if inherited:
            if (row["predecessor_id"] != int(pid) or row["tracking_confidence"] is None
                    or any(row[key] is None for key in ("iou", "current_support", "previous_support"))):
                raise ValueError("Inherited observation lacks matching evidence")
        elif any(row[key] is not None for key in ("predecessor_id", "tracking_confidence", "iou",
                                                  "current_support", "previous_support",
                                                  "motion_median_pixels", "fb_error_mean_pixels",
                                                  "fb_error_median_pixels")):
            raise ValueError("Initial/birth observation has fabricated matching evidence")
        for key in ("iou", "current_support", "previous_support", "valid_flow_coverage", "tracking_confidence"):
            if row[key] is not None and not 0 <= row[key] <= 1:
                raise ValueError(f"Invalid {key}")
        row.update(mean_r=float(rgb[0]), mean_g=float(rgb[1]), mean_b=float(rgb[2]),
                   decoder_backend=info["decoder_backend"], observation_valid=bool(np.isfinite(rgb).all()),
                   correspondence_score_available=inherited and row["tracking_confidence"] is not None)
        result.append(row)
    return result


def iter_rgb_observations(path):
    """Yield typed observations in frame/ID order from the Stage 4 CSV.gz."""
    with gzip.open(path, "rt", newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != list(OBSERVATION_FIELDS):
            raise ValueError("Unknown Stage 4 RGB observation schema")
        for row in reader:
            yield typed_row(row, OBSERVATION_FIELDS)


def observation_schema():
    schema = {}
    for key in OBSERVATION_FIELDS:
        dtype = "int64" if key in INT_FIELDS else "bool" if key in BOOL_FIELDS else "string" if key in TEXT_FIELDS else "float64"
        unit = ("s" if "timestamp" in key else "pixels^2" if key == "area_pixels" else "pixels"
                if "pixels" in key else "decoded intensity [0,255]" if key.startswith("mean_")
                else "frames" if key == "consecutive_age_frames" else "dimensionless")
        schema[key] = {"type": dtype, "unit": unit, "nullable": key in NULLABLE_FIELDS}
    return schema
