"""Deterministic one-to-one geometric association and gap-free ID lifecycle."""

from dataclasses import asdict, dataclass

import numpy as np


@dataclass(frozen=True)
class MatchConfig:
    min_iou: float = 0.35
    min_current_support: float = 0.50
    min_previous_support: float = 0.50
    min_valid_coverage: float = 0.60
    ambiguity_margin: float = 0.05
    event_min_pixels: int = 10
    event_min_support: float = 0.10

    def validate(self):
        for name, value in asdict(self).items():
            if name == "event_min_pixels":
                if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                    raise ValueError("event_min_pixels must be a positive integer")
            elif not np.isfinite(value) or not 0 <= value <= 1:
                raise ValueError(f"{name} must be finite and in [0,1]")


def _group_medians(codes, values):
    """Medians per observed compact code, without scanning the whole image per pair."""
    if not codes.size:
        return {}
    order = np.argsort(codes, kind="stable")
    sorted_codes = codes[order]
    starts = np.r_[0, np.flatnonzero(np.diff(sorted_codes)) + 1]
    ends = np.r_[starts[1:], codes.size]
    return {int(sorted_codes[a]): float(np.median(values[order[a:b]])) for a, b in zip(starts, ends)}


def associate_regions(current_labels, warped, config=MatchConfig()):
    config.validate()
    if (current_labels.ndim != 2 or current_labels.shape != warped.labels.shape
            or not np.issubdtype(current_labels.dtype, np.integer) or np.any(current_labels < 0)):
        raise ValueError("Current local labels must be fully assigned and match the warp shape")
    local_ids = np.unique(current_labels)
    if not np.array_equal(local_ids, np.arange(local_ids.size)):
        raise ValueError("Current local IDs must be contiguous and zero-based")
    count = local_ids.size
    areas = np.bincount(current_labels.ravel(), minlength=count)
    valid = warped.valid & (warped.labels >= 0)
    local = current_labels[valid]
    previous, compact, previous_areas = np.unique(warped.labels[valid], return_inverse=True, return_counts=True)
    valid_counts = np.bincount(local, minlength=count)
    coverage = valid_counts / areas
    current_diagnostics = {int(i): {"valid_flow_coverage": float(coverage[i])} for i in local_ids}
    if not previous.size:
        return {}, [], current_diagnostics, []
    # Allocation depends on currently observed IDs, never the maximum persistent ID.
    codes = local.astype(np.int64) * previous.size + compact
    totals = np.bincount(codes, minlength=count * previous.size)
    present = np.flatnonzero(totals)
    errors = warped.fb_error[valid].astype(float)
    motions = warped.motion[valid].astype(float)
    means = np.bincount(codes, weights=errors, minlength=count * previous.size)
    median_errors = _group_medians(codes, errors)
    median_motions = _group_medians(codes, motions)
    candidates = []
    for code in present:
        current = int(code // previous.size)
        prev = int(code % previous.size)
        intersection = int(totals[code])
        ac, ap = int(areas[current]), int(previous_areas[prev])
        iou = intersection / (ac + ap - intersection)
        cs, ps = intersection / ac, intersection / ap
        failures = []
        for name, value, threshold in (
            ("iou", iou, config.min_iou), ("current_support", cs, config.min_current_support),
            ("previous_support", ps, config.min_previous_support),
            ("valid_coverage", coverage[current], config.min_valid_coverage),
        ):
            if value < threshold:
                failures.append(name)
        candidates.append({
            "local_id": current, "previous_id": int(previous[prev]), "intersection_pixels": intersection,
            "current_area_pixels": ac, "valid_previous_area_pixels": ap, "iou": float(iou),
            "current_support": float(cs), "previous_support": float(ps),
            "valid_flow_coverage": float(coverage[current]),
            "fb_error_mean_pixels": float(means[code] / intersection),
            "fb_error_median_pixels": median_errors[int(code)], "motion_median_pixels": median_motions[int(code)],
            "eligible": not failures, "accepted": False, "reason": ";".join(failures),
            "current_margin": None, "previous_margin": None,
        })
    by_current, by_previous = {}, {}
    for index, row in enumerate(candidates):
        if row["eligible"]:
            by_current.setdefault(row["local_id"], []).append(index)
            by_previous.setdefault(row["previous_id"], []).append(index)

    def rankings(groups, tie_key):
        ranked = {}
        for key, indices in groups.items():
            indices.sort(key=lambda i: (-candidates[i]["iou"], candidates[i][tie_key]))
            margin = candidates[indices[0]]["iou"] - candidates[indices[1]]["iou"] if len(indices) > 1 else None
            # Inclusive gates and margin >= configured minimum. Exact ties are
            # rejected even when the requested margin is zero; 1e-12 is numeric tolerance.
            ambiguous = margin is not None and (abs(margin) <= 1e-12 or margin + 1e-12 < config.ambiguity_margin)
            ranked[key] = (indices[0], margin, ambiguous)
        return ranked

    current_rank = rankings(by_current, "previous_id")
    previous_rank = rankings(by_previous, "local_id")
    accepted, events = {}, []
    for index, row in enumerate(candidates):
        if not row["eligible"]:
            continue
        ctop, cmargin, cambiguous = current_rank[row["local_id"]]
        ptop, pmargin, pambiguous = previous_rank[row["previous_id"]]
        row["current_margin"], row["previous_margin"] = cmargin, pmargin
        if cambiguous or pambiguous:
            row["reason"] = "ambiguous_current" if cambiguous else "ambiguous_previous"
        elif index != ctop or index != ptop:
            row["reason"] = "not_mutual_best"
        else:
            row["accepted"] = True
            row["reason"] = "accepted_mutual_best"
            accepted[row["local_id"]] = row
    for local_id, (_, _, ambiguous) in current_rank.items():
        if ambiguous:
            events.append({"event": "ambiguity", "local_id": local_id, "persistent_id": None,
                           "links": [candidates[i]["previous_id"] for i in by_current[local_id]], "reason": "eligible_current_iou_tie_or_small_margin"})
    for previous_id, (_, _, ambiguous) in previous_rank.items():
        if ambiguous:
            events.append({"event": "ambiguity", "local_id": None, "persistent_id": previous_id,
                           "links": [candidates[i]["local_id"] for i in by_previous[previous_id]], "reason": "eligible_previous_iou_tie_or_small_margin"})
    split_links, merge_links = {}, {}
    for row in candidates:
        if (row["intersection_pixels"] >= config.event_min_pixels
                and min(row["current_support"], row["previous_support"]) >= config.event_min_support):
            split_links.setdefault(row["previous_id"], []).append(row["local_id"])
            merge_links.setdefault(row["local_id"], []).append(row["previous_id"])
    for pid, links in split_links.items():
        if len(links) > 1:
            events.append({"event": "potential_split", "local_id": None, "persistent_id": pid,
                           "links": sorted(links), "reason": "overlap_structure_only_not_confirmed_lineage"})
    for local_id, links in merge_links.items():
        if len(links) > 1:
            events.append({"event": "potential_merge", "local_id": local_id, "persistent_id": None,
                           "links": sorted(links), "reason": "overlap_structure_only_not_confirmed_lineage"})
    return accepted, candidates, current_diagnostics, events


MATCH_FIELDS = ("iou", "current_support", "previous_support", "motion_median_pixels",
                "fb_error_mean_pixels", "fb_error_median_pixels")


class RegionTracker:
    def __init__(self, match_config=MatchConfig()):
        match_config.validate()
        self.config = match_config
        self.tracks = {}
        self.active_ids = set()
        self.next_id = 0
        self.last_frame = -1
        self.initial_ids = set()

    def _observe(self, regions, mapping, accepted, current_diagnostics, frame_index, timestamp, nominal):
        rows = []
        for region in regions:
            local_id = region["local_id"]
            pid = int(mapping[local_id])
            match = accepted.get(local_id)
            if match is None:
                track = {"persistent_id": pid, "birth_frame": frame_index, "birth_timestamp": timestamp,
                         "birth_nominal": nominal, "observed_consecutive_length": 0,
                         "matched_observations": 0, "iou_sum": 0.0, "confidence_sum": 0.0,
                         "status": "active", "retirement_reason": None, "retirement_frame": None}
                if pid in self.tracks:
                    raise RuntimeError("Attempt to reuse an existing persistent ID")
                self.tracks[pid] = track
            else:
                track = self.tracks[pid]
                if track["status"] != "active" or track["last_observed_frame"] != frame_index - 1:
                    raise RuntimeError("Retired ID reappeared or continuity crossed a gap")
            track["last_observed_frame"] = frame_index
            track["last_timestamp"] = timestamp
            track["last_nominal"] = nominal
            track["observed_consecutive_length"] += 1
            confidence = match["iou"] * match["current_support"] * match["valid_flow_coverage"] if match else None
            if match:
                track["matched_observations"] += 1
                track["iou_sum"] += match["iou"]
                track["confidence_sum"] += confidence
            row = {"frame_index": frame_index, "decoder_timestamp_seconds": timestamp,
                   "nominal_timestamp_seconds": nominal, "local_id": local_id, "persistent_id": pid,
                   "birth_frame": track["birth_frame"], "birth_timestamp_seconds": track["birth_timestamp"],
                   "consecutive_age_frames": track["observed_consecutive_length"],
                   **{key: value for key, value in region.items()
                      if key == "area_pixels" or key.startswith("centroid_") or key.startswith("bbox_")},
                   "predecessor_id": pid if match else None,
                   "match_status": "inherited" if match else ("initial" if frame_index == 0 else "birth"),
                   "spatial_valid": True, "temporal_match_valid": match is not None,
                   **{key: match[key] if match else None for key in MATCH_FIELDS},
                   "valid_flow_coverage": current_diagnostics.get(local_id, {}).get("valid_flow_coverage"),
                   "tracking_confidence": confidence}
            rows.append(row)
        return rows

    def initialize(self, labels, regions, timestamp=0.0, nominal=0.0, initial_ids=None):
        if self.last_frame != -1 or self.tracks:
            raise ValueError("Tracker is already initialized")
        n = len(regions)
        if not np.array_equal(np.unique(labels), np.arange(n)):
            raise ValueError("Initialization local labels must be contiguous")
        values = np.arange(n, dtype=np.int64) if initial_ids is None else np.asarray(initial_ids)
        if values.shape != (n,) or not np.issubdtype(values.dtype, np.integer) or len(np.unique(values)) != n or np.any(values < 0) or np.any(values > np.iinfo(np.int32).max):
            raise ValueError("Initial persistent IDs must be unique nonnegative int32 values")
        mapping = values.astype(np.int32)
        self.next_id = int(mapping.max()) + 1
        self.active_ids = set(map(int, mapping))
        self.initial_ids = self.active_ids.copy()
        self.last_frame = 0
        rows = self._observe(regions, mapping, {}, {}, 0, timestamp, nominal)
        events = [{"event": "birth", "local_id": int(i), "persistent_id": int(pid),
                   "links": [], "reason": "initial_spatial_observation_no_temporal_match"} for i, pid in enumerate(mapping)]
        return mapping[labels], rows, events

    def update(self, labels, regions, warped, frame_index, timestamp, nominal):
        if frame_index != self.last_frame + 1 or self.last_frame < 0:
            raise ValueError("Tracker requires consecutive frames after initialization")
        accepted, candidates, diagnostics, events = associate_regions(labels, warped, self.config)
        if any(row["previous_id"] not in self.active_ids for row in accepted.values()):
            raise RuntimeError("Association tried to inherit an inactive ID")
        inherited = {row["previous_id"] for row in accepted.values()}
        if len(inherited) != len(accepted):
            raise RuntimeError("One predecessor was assigned to multiple current regions")
        mapping = np.empty(len(regions), dtype=np.int32)
        for region in regions:
            local_id = region["local_id"]
            if local_id in accepted:
                mapping[local_id] = accepted[local_id]["previous_id"]
            else:
                if self.next_id > np.iinfo(np.int32).max:
                    raise RuntimeError("Persistent int32 ID space exhausted")
                mapping[local_id] = self.next_id
                self.next_id += 1
                links = [row["previous_id"] for row in candidates if row["local_id"] == local_id]
                events.append({"event": "birth", "local_id": local_id, "persistent_id": int(mapping[local_id]),
                               "links": links, "reason": "no_accepted_match_not_proven_new_visibility"})
        for pid in sorted(self.active_ids - inherited):
            track = self.tracks[pid]
            track.update(status="retired", retirement_frame=frame_index, retirement_reason="no_accepted_successor")
            events.append({"event": "retirement", "local_id": None, "persistent_id": pid,
                           "links": [row["local_id"] for row in candidates if row["previous_id"] == pid],
                           "reason": "no_accepted_successor_no_gap_reconnection"})
        rows = self._observe(regions, mapping, accepted, diagnostics, frame_index, timestamp, nominal)
        if np.unique(mapping).size != len(regions):
            raise RuntimeError("Duplicated persistent IDs within one frame")
        self.active_ids = set(map(int, mapping))
        self.last_frame = frame_index
        return mapping[labels], rows, events, candidates

    def lifetimes(self, end_reason="end_of_video"):
        rows = []
        for pid, track in sorted(self.tracks.items()):
            matched = track["matched_observations"]
            rows.append({key: value for key, value in {
                **track, "status": "censored" if track["status"] == "active" else "retired",
                "retirement_reason": f"{end_reason}_censoring" if track["status"] == "active" else track["retirement_reason"],
                "observed_nominal_span_seconds": track["last_nominal"] - track["birth_nominal"],
                "observed_decoder_span_seconds": track["last_timestamp"] - track["birth_timestamp"],
                "mean_accepted_iou": track["iou_sum"] / matched if matched else None,
                "mean_tracking_confidence": track["confidence_sum"] / matched if matched else None,
            }.items() if key not in ("iou_sum", "confidence_sum")})
        return rows
