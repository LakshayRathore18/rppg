"""Matched Stage 3.2 diagnostics using only decoded BGR frames and tracking data."""

from collections import defaultdict
from dataclasses import asdict
import csv
from hashlib import sha256
import json

import cv2
import numpy as np

from stage3 import SEGMENTATION
from .adaptive_refinement import appearance_check
from .label_storage import LabelChunkWriter, iter_label_maps, sha256_file
from .superpixel_segmentation import boundary_mask, segment_frame
from .tracking_analysis import distribution
from .tracking_repair import (APPEARANCE, ASSOCIATION, FLOW, REPAIRED, SOURCE, SUPPORT, UNRESOLVED,
                              RepairRefiner, rgb_statistics)


FLAG_BITS = {"raw_forward_backward_valid": FLOW, "appearance_compatible": APPEARANCE,
             "previous_spatial_source_allowed": SOURCE, "repaired_spatial_only": REPAIRED,
             "unresolved_spatial_component": UNRESOLVED, "supported_pixel": SUPPORT,
             "accepted_match_pixel": ASSOCIATION}
CHANNELS = ("r", "g", "b")
STABILITY_FIELDS = ("relative_area_change", "centroid_step_pixels", "centroid_residual_pixels",
                    "relative_perimeter_change", "warped_partition_jaccard_change",
                    "support_fraction_step", "warped_support_jaccard_change",
                    "raw_rgb_step", "supported_rgb_step")


def perimeter_edges(local, n):
    """Number of four-neighbour grid edges on each region's perimeter."""
    counts = np.bincount(np.r_[local[0], local[-1], local[:, 0], local[:, -1]], minlength=n)
    for a, b in ((local[:-1], local[1:]), (local[:, :-1], local[:, 1:])):
        different = a != b
        counts += np.bincount(a[different], minlength=n) + np.bincount(b[different], minlength=n)
    return counts


def update_digest(digest, fields):
    encoded = ["" if field is None else str(field) for field in fields]
    digest.update(json.dumps(encoded, separators=(",", ":")).encode("utf-8") + b"\n")


class StabilityDiagnostics:
    def __init__(self, config, sample_indices):
        self.config = config
        self.sample_indices = sample_indices
        self.previous_rows = {}
        self.by_track = defaultdict(list)
        self.previous_source = self.previous_support = None
        self.raw = self.appearance_ok = self.source_ok = None
        self.digest = sha256()
        self.columns = None
        self.frame_hashes = []

    def start(self, output, refinement, variant):
        self.output, self.refinement = output, refinement
        self.refiner = RepairRefiner(refinement, self.config) if variant == "propagation_repair" else None
        self.flags = LabelChunkWriter(output / "support_flags", (480, 640), chunk_size=25)

    def partition(self, previous, frame, ids, raw, backward, index):
        appearance = appearance_check(previous, frame, backward, self.refinement.max_pixel_lab_change)
        self.raw, self.appearance_ok = raw, appearance[1]
        self.source_ok = self.previous_source[raw.source_indices]
        if self.refiner is not None:
            return self.refiner.refine(previous, frame, ids, raw, backward, index,
                                       source_ok=self.source_ok, appearance=appearance)
        seg = segment_frame(frame, **SEGMENTATION)
        return seg.labels, seg.regions, raw, ["baseline_every_frame"]

    def observe(self, frame, local, ids, matched, rows, candidates, index, source_index, timestamp, nominal, gated):
        n = len(rows)
        counts = np.bincount(local.ravel(), minlength=n)
        partition = self.refiner.partition if self.refiner else None
        attempt = self.refiner.attempt if self.refiner else None
        repaired = partition.repaired if partition else np.zeros(local.shape, bool)
        unresolved = partition.unresolved if partition else np.zeros(local.shape, bool)
        support = matched.copy()
        flags = np.zeros(local.shape, np.int32)
        predicted_count = intersections = previous_support_count = shared = np.zeros(n, np.int64)
        motion_x = motion_y = np.zeros(n)
        with_appearance = np.zeros(local.shape, bool)
        if self.raw is not None:
            flow = self.raw.valid
            with_appearance = flow & self.appearance_ok
            support &= with_appearance & self.source_ok
            py, px = self.raw.source_indices
            agree = flow & (self.raw.labels == ids)
            intersections = np.bincount(local[agree], minlength=n)
            prior_ids, prior_counts = np.unique(self.raw.labels[flow], return_counts=True)
            moved_counts = dict(zip(prior_ids.tolist(), prior_counts.tolist()))
            predicted_count = np.array([moved_counts.get(r["persistent_id"], 0) for r in rows])
            advected_support = flow & self.previous_support[py, px]
            prior_ids, prior_counts = np.unique(self.raw.labels[advected_support], return_counts=True)
            moved_support = dict(zip(prior_ids.tolist(), prior_counts.tolist()))
            previous_support_count = np.array([moved_support.get(r["persistent_id"], 0) for r in rows])
            shared = np.bincount(local[advected_support & support], minlength=n)
            y, x = np.nonzero(support)
            motion_x = np.bincount(local[support], weights=x - px[support], minlength=n)
            motion_y = np.bincount(local[support], weights=y - py[support], minlength=n)
            flags |= FLOW * flow | APPEARANCE * with_appearance | SOURCE * (flow & self.source_ok)
        flags |= (REPAIRED * repaired | UNRESOLVED * unresolved | SUPPORT * support
                  | ASSOCIATION * matched)
        if np.any(support & (repaired | unresolved)):
            raise RuntimeError("Spatial-only assignments contaminated temporal support")
        full, means, supported, fractions, eligible = rgb_statistics(frame, local, support, counts, self.config)
        perimeter = perimeter_edges(local, n)
        repair_counts = np.bincount(local[repaired], minlength=n)
        unresolved_counts = np.bincount(local[unresolved], minlength=n)
        missing_counts = np.bincount(local[~gated.valid], minlength=n) if gated is not None else counts
        spatial_only = unresolved_counts == counts
        tiny_births = tiny_holes = 0
        for i, row in enumerate(rows):
            if i != row["local_id"]:
                raise RuntimeError("Region metadata must be in local-label order")
            prior = self.previous_rows.get(row["persistent_id"])
            if (prior is not None) != row["temporal_match_valid"]:
                raise RuntimeError("Unexpected predecessor or fabricated support")
            extra = {key: None for key in STABILITY_FIELDS}
            extra.update(tracking_valid_pixel_count=int(supported[i]),
                         tracking_valid_pixel_fraction=float(fractions[i]),
                         supported_rgb_eligible=bool(eligible[i]),
                         spatial_only=bool(spatial_only[i]), repaired_pixels=int(repair_counts[i]),
                         unresolved_pixels=int(unresolved_counts[i]), perimeter_edges=int(perimeter[i]))
            for c, channel in enumerate(CHANNELS):
                extra[f"full_mean_{channel}"] = float(full[i, c])
                extra[f"supported_mean_{channel}"] = float(means[i, c]) if eligible[i] else None
            if prior is not None:
                dx = row["centroid_x_pixels"] - prior["centroid_x_pixels"]
                dy = row["centroid_y_pixels"] - prior["centroid_y_pixels"]
                union = counts[i] + predicted_count[i] - intersections[i]
                support_union = supported[i] + previous_support_count[i] - shared[i]
                extra.update(
                    relative_area_change=abs(row["area_pixels"] / prior["area_pixels"] - 1),
                    centroid_step_pixels=float(np.hypot(dx, dy)),
                    centroid_residual_pixels=float(np.hypot(dx-motion_x[i]/supported[i],
                                                            dy-motion_y[i]/supported[i])) if supported[i] else None,
                    relative_perimeter_change=abs(float(perimeter[i]) / prior["perimeter_edges"] - 1),
                    warped_partition_jaccard_change=float(1-intersections[i]/union),
                    raw_rgb_step=max(abs(extra[f"full_mean_{c}"] - prior[f"full_mean_{c}"]) for c in CHANNELS))
                if prior["frame_index"] > 0:
                    extra["support_fraction_step"] = abs(fractions[i] - prior["tracking_valid_pixel_fraction"])
                    if support_union:
                        extra["warped_support_jaccard_change"] = float(1-shared[i]/support_union)
                if eligible[i] and prior["supported_rgb_eligible"]:
                    extra["supported_rgb_step"] = max(abs(extra[f"supported_mean_{c}"] - prior[f"supported_mean_{c}"])
                                                      for c in CHANNELS)
            elif index and counts[i] < self.config.hole_size_exclusive:
                tiny_births += 1
                tiny_holes += int(spatial_only[i] or missing_counts[i] == counts[i])
            row.update(extra)
            self.by_track[row["persistent_id"]].append(row)
            self.columns = tuple(extra)
            update_digest(self.digest, (row["frame_index"], row["persistent_id"], *extra.values()))
        self.previous_rows = {row["persistent_id"]: row for row in rows}
        self.previous_source = ~(repaired | unresolved)
        self.previous_support = support
        self.flags.append(flags, index, timestamp, nominal)
        self.frame_hashes.append(sha256(frame.tobytes()).hexdigest())
        if index in self.sample_indices:
            self.save_overlay(frame, ids, flags, source_index, index > 0)
        return support, {
            "raw_fb_fraction": float(np.mean(flags & FLOW != 0)) if index else None,
            "flow_appearance_fraction": float(with_appearance.mean()) if index else None,
            "accepted_match_fraction": float(matched.mean()) if index else None,
            "eligible_supported_observations": int(eligible.sum()),
            "tiny_births": tiny_births, "tiny_spatial_hole_births": tiny_holes,
            "spatial_only_births": int(spatial_only.sum()),
            "repaired_pixels": int(repaired.sum()), "unresolved_pixels": int(unresolved.sum()),
            "small_holes_attempted": attempt.small_holes if attempt else 0,
            "hole_repairs_attempted_successfully": attempt.repaired_holes if attempt else 0,
            "hole_repairs_kept": partition.repaired_holes if partition else 0,
            "detached_components": attempt.detached_components if attempt else 0,
            "candidate_failures": sum(not c["accepted"] for c in candidates)}

    def save_overlay(self, frame, ids, flags, source_index, has_predecessor):
        image = frame.copy()
        for mask, color in (((flags & SUPPORT) != 0, (55, 220, 55)),
                            (has_predecessor & ((flags & FLOW) == 0), (40, 75, 225)),
                            ((flags & UNRESOLVED) != 0, (180, 25, 235)),
                            ((flags & REPAIRED) != 0, (10, 200, 255))):
            image[mask] = np.rint(0.55 * image[mask] + 0.45 * np.asarray(color)).astype(np.uint8)
        image[boundary_mask(ids)] = (245, 245, 245)
        for kind, data in (("original", frame), ("support", image)):
            if not cv2.imwrite(str(self.output / "samples" / f"source_{source_index:04d}_{kind}.png"), data):
                raise OSError("Could not write Stage 3.2 sample")

    def close(self):
        self.flags.close()

    def validate(self):
        digest = sha256()
        with (self.output / "region_tracking_metadata.csv").open(newline="", encoding="utf-8") as stream:
            for row in csv.DictReader(stream):
                update_digest(digest, (row["frame_index"], row["persistent_id"], *(row[key] for key in self.columns)))
        if digest.hexdigest() != self.digest.hexdigest():
            raise RuntimeError("Observation metadata did not reload exactly")
        directories = ("label_maps", "validity_maps", "support_flags")
        for label, valid, flag in zip(*(iter_label_maps(self.output / name) for name in directories), strict=True):
            flags = flag[1]
            support = (flags & SUPPORT) != 0
            required = FLOW | APPEARANCE | SOURCE | ASSOCIATION
            if (label[0] != valid[0] or label[0] != flag[0] or label[2:] != valid[2:] or label[2:] != flag[2:]
                    or np.any(flags > sum(FLAG_BITS.values())) or not np.array_equal(valid[1], support)
                    or np.any(support & ((flags & required) != required))
                    or np.any(support & ((flags & (REPAIRED | UNRESOLVED)) != 0))
                    or (label[0] == 0 and np.any(flags))):
                raise RuntimeError("Invalid persisted support flags, map or timestamps")
        return {"passed": True, "metadata_roundtrip_sha256": digest.hexdigest(),
                "flags_and_validity_exact": True}

    def summary(self, lifetimes, frames):
        rows = [row for track in self.by_track.values() for row in track]
        transitions = [row for row in rows if row["temporal_match_valid"]]
        values = {key: [row[key] for row in transitions if row[key] is not None] for key in STABILITY_FIELDS}
        paired_raw = [row["raw_rgb_step"] for row in transitions if row["supported_rgb_step"] is not None]
        flags = {"area_over_25pct": (values["relative_area_change"], .25),
                 "raw_rgb_over_10": (values["raw_rgb_step"], 10),
                 "supported_rgb_over_10": (values["supported_rgb_step"], 10),
                 "paired_raw_rgb_over_10": (paired_raw, 10)}
        duration = frames[-1]["decoder_timestamp_seconds"] - frames[0]["decoder_timestamp_seconds"]
        persistence = {}
        total_area = sum(row["area_sum_pixels"] for row in frames)
        for period in (0.5, 1.0, 1.6, 3.0, 5.0):
            if period > duration + 1e-6:
                continue
            qualifying = {life["persistent_id"] for life in lifetimes
                          if life["observed_decoder_span_seconds"] + 1e-6 >= period}
            eligible_runs, eligible_ids = [], set()
            for pid in qualifying:
                run = []
                for row in [*self.by_track[pid], None]:
                    if row and row["supported_rgb_eligible"]:
                        run.append(row)
                    else:
                        if run and run[-1]["decoder_timestamp_seconds"] - run[0]["decoder_timestamp_seconds"] + 1e-6 >= period:
                            eligible_ids.add(pid)
                            eligible_runs.extend(run)
                        run.clear()
            persistence[str(period)] = {
                "track_count": len(qualifying),
                "full_pixel_coverage": sum(row["area_pixels"] for row in rows if row["persistent_id"] in qualifying) / total_area,
                "supported_pixel_coverage": sum(row["tracking_valid_pixel_count"] for row in rows if row["persistent_id"] in qualifying) / total_area,
                "tracks_with_eligible_rgb_run": len(eligible_ids),
                "eligible_run_support_pixel_coverage": sum(row["tracking_valid_pixel_count"] for row in eligible_runs) / total_area}
        frame_sums = ("eligible_supported_observations", "tiny_births", "tiny_spatial_hole_births",
                      "spatial_only_births", "repaired_pixels", "unresolved_pixels", "small_holes_attempted",
                      "hole_repairs_attempted_successfully", "hole_repairs_kept", "detached_components", "candidate_failures")
        return {
            "validity_definition": "int32 0/1, accepted predecessor-equal pixels passing Stage 3.2 appearance and source eligibility; repair also applies its anchor/area and connected-core gates",
            "stage32": {"repair_config": asdict(self.config), "refinement_config": asdict(self.refinement),
                        "flags_bits": FLAG_BITS, "metadata_columns": self.columns,
                        "decoded_bgr_frame_sha256": self.frame_hashes, "observable_decoder_span_seconds": duration,
                        "region_size_pixels": distribution([row["area_pixels"] for row in rows]),
                        "spatial_coverage": sum(row["area_pixels"] for row in rows) / total_area,
                        "raw_fb_coverage": distribution([row["raw_fb_fraction"] for row in frames[1:]]),
                        "accepted_match_coverage": distribution([row["accepted_match_fraction"] for row in frames[1:]]),
                        "flow_appearance_coverage": distribution([row["flow_appearance_fraction"] for row in frames[1:]]),
                        "transition_metrics": {key: distribution(v) for key, v in values.items()},
                        "abrupt_steps": {key: {"count": int(sum(x > limit for x in v)), "denominator": len(v)}
                                         for key, (v, limit) in flags.items()},
                        "totals": {key: sum(row[key] for row in frames) for key in frame_sums},
                        "persistence_decoder": persistence,
                        "artifact_sha256": {str(path.relative_to(self.output)).replace("\\", "/"): sha256_file(path)
                                            for path in self.output.rglob("*") if path.is_file()}}}
