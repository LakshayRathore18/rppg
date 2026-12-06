"""Nonphysiological tracking statistics and persisted-sequence consistency checks."""

from collections import Counter
import csv

import cv2
import numpy as np

from .label_storage import iter_label_maps
from .superpixel_segmentation import _bounds


def distribution(values):
    data = np.asarray(values, dtype=float)
    data = data[np.isfinite(data)]
    if not data.size:
        return {"count": 0, "mean": None, "minimum": None, "p05": None, "p25": None,
                "median": None, "p75": None, "p95": None, "p99": None, "maximum": None}
    quantiles = np.percentile(data, [0, 5, 25, 50, 75, 95, 99, 100])
    return {"count": int(data.size), "mean": float(data.mean()),
            **{key: float(value) for key, value in zip(
                ("minimum", "p05", "p25", "median", "p75", "p95", "p99", "maximum"), quantiles)}}


def enrich_frame_metrics(output):
    """Add per-transition accepted-pair support/confidence means from observations.

    This is only a table aggregation; no pixels, references or signal traces are
    read. Frame zero/no-match means stay blank rather than becoming zeros.
    """
    groups = {}
    fields = ("iou", "current_support", "previous_support", "valid_flow_coverage", "tracking_confidence")
    with (output / "region_tracking_metadata.csv").open(newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            if row["match_status"] == "inherited":
                group = groups.setdefault(int(row["frame_index"]), {key: [] for key in fields})
                for key in fields:
                    group[key].append(float(row[key]))
    path = output / "frame_tracking_metrics.csv"
    with path.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    for row in rows:
        group = groups.get(int(row["frame_index"]), {})
        for key in fields:
            values = group.get(key, [])
            row[f"accepted_{key}_mean"] = float(np.mean(values)) if values else None
        row["accepted_iou_median"] = float(np.median(group["iou"])) if group else None
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader(); writer.writerows(rows)
    return len(rows)


def validate_persisted_tracking(output, lifetimes, frame_metrics):
    """Recheck every saved map, all observation geometry, connectivity and lifecycle.

    Reads one chunk and one frame's CSV observations at a time. No video/reference
    measurements are needed. Each ID's observation count must equal its gap-free
    lifecycle length. Hash checks ensure all pixel maps reload exactly.
    """
    observed = Counter()
    first_seen, last_seen = {}, {}
    disconnected_total = 0
    row_count = 0
    with (output / "region_tracking_metadata.csv").open(newline="", encoding="utf-8") as stream:
        reader = iter(csv.DictReader(stream))
        pending = next(reader, None)
        for index, labels, decoder, nominal in iter_label_maps(output / "label_maps"):
            rows = []
            while pending is not None and int(pending["frame_index"]) == index:
                rows.append(pending)
                pending = next(reader, None)
            ids, compact, counts = np.unique(labels, return_inverse=True, return_counts=True)
            compact = compact.ravel()
            canonical = compact.reshape(labels.shape).astype(np.int32)
            if len(rows) != len(ids) or {int(row["persistent_id"]) for row in rows} != set(map(int, ids)):
                raise RuntimeError(f"Persisted map/metadata ID mismatch at frame {index}")
            if labels.size != sum(int(row["area_pixels"]) for row in rows):
                raise RuntimeError("Persisted observation areas do not cover the frame")
            xmin, ymin, xmax, ymax = _bounds(canonical, len(ids))
            ys, xs = np.indices(labels.shape)
            cx = np.bincount(compact, weights=xs.ravel()) / counts
            cy = np.bincount(compact, weights=ys.ravel()) / counts
            lookup = {int(pid): i for i, pid in enumerate(ids)}
            for row in rows:
                pid = int(row["persistent_id"])
                i = lookup[pid]
                mask = np.ascontiguousarray(canonical[ymin[i]:ymax[i], xmin[i]:xmax[i]] == i, dtype=np.uint8)
                disconnected_total += int(cv2.connectedComponents(mask, connectivity=4)[0] != 2)
                if (int(row["area_pixels"]) != counts[i]
                        or not np.isclose(float(row["centroid_x_pixels"]), cx[i])
                        or not np.isclose(float(row["centroid_y_pixels"]), cy[i])
                        or tuple(int(row[key]) for key in ("bbox_x_min_pixels", "bbox_y_min_pixels", "bbox_x_max_exclusive_pixels", "bbox_y_max_exclusive_pixels"))
                           != (xmin[i], ymin[i], xmax[i], ymax[i])):
                    raise RuntimeError(f"Persisted geometry mismatch at {index}, ID {pid}")
                if not np.isclose(float(row["decoder_timestamp_seconds"]), decoder, atol=1e-9, rtol=0) or not np.isclose(float(row["nominal_timestamp_seconds"]), nominal, atol=1e-9, rtol=0):
                    raise RuntimeError("Persisted timestamp mismatch")
                if pid in last_seen and last_seen[pid] != index - 1:
                    raise RuntimeError("Retired ID reappeared across a gap")
                first_seen.setdefault(pid, index)
                observed[pid] += 1
                last_seen[pid] = index
                if int(row["consecutive_age_frames"]) != observed[pid]:
                    raise RuntimeError("Persisted age inconsistent with observations")
                inherited = row["match_status"] == "inherited"
                if inherited != (observed[pid] > 1) or (inherited and int(row["predecessor_id"]) != pid):
                    raise RuntimeError("Invalid inherited identity or fabricated continuity")
                if not inherited and (row["iou"] or row["tracking_confidence"] or row["predecessor_id"]):
                    raise RuntimeError("Birth has a fabricated inherited match metric")
                row_count += 1
            if len(ids) != frame_metrics[index]["active_count"]:
                raise RuntimeError("Frame metrics/map active count mismatch")
        if pending is not None:
            raise RuntimeError("Observation rows extend beyond persisted maps")
    for life in lifetimes:
        pid = life["persistent_id"]
        if (observed[pid] != life["observed_consecutive_length"]
                or first_seen[pid] != life["birth_frame"] or last_seen[pid] != life["last_observed_frame"]
                or life["last_observed_frame"] - life["birth_frame"] + 1 != observed[pid]
                or life["matched_observations"] != observed[pid] - 1):
            raise RuntimeError("Track lifecycle does not agree with observation table")
    if len(observed) != len(lifetimes) or disconnected_total:
        raise RuntimeError("Disconnected persisted labels or unmatched lifecycle records")
    return {"passed": True, "frames_checked": len(frame_metrics), "observations_checked": row_count,
            "tracks_checked": len(observed), "disconnected_label_observations": disconnected_total,
            "all_map_hashes_and_chunk_indices_verified": True, "all_geometries_ages_and_lifecycles_consistent": True}


def quantitative_review(output, frames, lifetimes, accepted_metrics, event_counts, candidate_reasons, initial_ids, final_ids):
    transition = frames[1:]
    total = len(lifetimes)
    review = {
        "active_regions": distribution([row["active_count"] for row in frames]),
        "distinct_ids": total, "initial_ids": len(initial_ids),
        "births_including_initial": sum(row["births"] for row in frames),
        "births_after_initialization": sum(row["births"] for row in transition),
        "retired_ids": sum(row["status"] == "retired" for row in lifetimes),
        "end_censored_ids": sum(row["status"] == "censored" for row in lifetimes),
        "initial_ids_active_at_final_frame": len(initial_ids & final_ids),
        "transition_count": len(transition),
        "retention_per_transition": distribution([row["retention"] for row in transition]),
        "inherited_fraction_of_current_regions": distribution([row["inherited_fraction_current"] for row in transition]),
        "pooled_retention_inherited_over_previous": sum(row["inherited_count"] for row in transition) / sum(row["previous_active_count"] for row in transition) if transition else None,
        "accepted_inherited_observations": sum(row["inherited_count"] for row in transition),
        "unmatched_current_observations": sum(row["births"] for row in transition),
        "unmatched_previous_observations": sum(row["retirements"] for row in transition),
        "current_observation_opportunities_excluding_frame_zero": sum(row["active_count"] for row in transition),
        "frames_with_no_inherited_ids_excluding_zero": sum(row["inherited_count"] == 0 for row in transition),
        "accepted_match_distributions": {name: distribution(values) for name, values in accepted_metrics.items()},
        "all_pixel_valid_flow_fraction_per_transition": distribution([row["valid_flow_fraction"] for row in transition]),
        "lifetime_consecutive_observations": distribution([row["observed_consecutive_length"] for row in lifetimes]),
        "lifetime_nominal_span_seconds": distribution([row["observed_nominal_span_seconds"] for row in lifetimes]),
        "lifetime_decoder_span_seconds": distribution([row["observed_decoder_span_seconds"] for row in lifetimes]),
        "event_counts": dict(event_counts), "candidate_decision_counts": dict(candidate_reasons),
        "denominators": "Retention excludes frame zero; unweighted frame-transition distributions plus pooled ratio. Accepted metrics are per accepted region-pair observation, not all regions/pixels. Lifetime distributions include every ID and right-censored tracks. Motion distribution is median pixel motion for each accepted pair, not velocity.",
    }
    review["tracks_at_least_seconds"] = {}
    for seconds in (5, 10, 20):
        nominal = sum(row["observed_nominal_span_seconds"] + 1e-9 >= seconds for row in lifetimes)
        decoder = sum(row["observed_decoder_span_seconds"] + 1e-9 >= seconds for row in lifetimes)
        review["tracks_at_least_seconds"][str(seconds)] = {
            "nominal_count": nominal, "nominal_percentage_all_ids": 100 * nominal / total,
            "decoder_count": decoder, "decoder_percentage_all_ids": 100 * decoder / total}
    windows = []
    duration = frames[-1]["nominal_timestamp_seconds"]
    start = 0.0
    while start + 20 <= duration + 1e-9:
        qualifying = [row["persistent_id"] for row in lifetimes
                      if row["birth_nominal"] <= start + 1e-9 and row["last_nominal"] >= start + 20 - 1e-9]
        windows.append({"nominal_start_seconds": start, "nominal_end_seconds": start + 20,
                        "track_count": len(qualifying), "persistent_ids": qualifying})
        start += 10
    review["twenty_second_windows_50_percent_overlap"] = windows
    review["window_definition"] = "Full 20-second windows starting at 0,10,20,... seconds on nominal timeline; continuous observed tracks must cover both endpoints; incomplete tail excluded. No physiological signal evaluation."
    long_ids = {row["persistent_id"] for row in lifetimes if row["observed_nominal_span_seconds"] + 1e-9 >= 20}
    long_areas = np.zeros(len(frames), dtype=np.int64)
    with (output / "region_tracking_metadata.csv").open(newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            if int(row["persistent_id"]) in long_ids:
                long_areas[int(row["frame_index"])] += int(row["area_pixels"])
    fractions = [int(area) / row["area_sum_pixels"] for area, row in zip(long_areas, frames)]
    review["pixel_fraction_in_tracks_observed_at_least_20_nominal_seconds"] = {
        "definition": "Retrospective fraction of each frame's pixels belonging to IDs whose complete observed nominal span is >=20s; not proof of true tissue correspondence.",
        "distribution_over_frames": distribution(fractions), "per_frame": fractions}
    review["research_ready_for_stage4"] = "not_established_by_geometric_metrics"
    review["readiness_rule"] = "Assess all-ID lifetimes, full-window coverage, churn and visual correspondence together. No arbitrary ID-count or retention cutoff certifies physiological readiness. Stable background IDs and accepted-only IoU cannot establish useful tissue correspondence; high churn or drift warrants refinement before Stage 4."
    return review
