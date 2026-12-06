"""Deterministic, reference-free Stage 7 scoring and frequency consensus."""

from dataclasses import dataclass
from math import fsum, isfinite


EPSILON = 1e-12


@dataclass(frozen=True)
class SelectionConfig:
    min_concentration: float = .15
    min_periodicity: float = .10
    max_half_difference_hz: float = .25
    stability_scale_hz: float = .50
    spectral_weight: float = .30
    periodicity_weight: float = .30
    stability_weight: float = .25
    geometry_weight: float = .10
    tracking_weight: float = .05
    harmonic_multiplier: float = .80
    tolerance_hz: float = .10
    min_group_ids: int = 2
    min_disjoint_dominance: float = 1.20
    ambiguity_jaccard_below: float = .50
    ambiguity_ratio_min: float = .80

    def __post_init__(self):
        weights = self.weights
        fractions = (*weights, self.min_concentration, self.harmonic_multiplier,
                     self.ambiguity_jaccard_below, self.ambiguity_ratio_min)
        positive = (self.stability_scale_hz, self.tolerance_hz, self.max_half_difference_hz)
        if (not all(0 <= value <= 1 for value in fractions)
                or abs(fsum(weights) - 1) > EPSILON or self.harmonic_multiplier == 0
                or not all(isfinite(value) and value > 0 for value in positive)
                or not -1 <= self.min_periodicity <= 1
                or type(self.min_group_ids) is not int or self.min_group_ids < 2
                or not isfinite(self.min_disjoint_dominance) or self.min_disjoint_dominance < 1):
            raise ValueError("Invalid selection configuration")

    @property
    def weights(self):
        return (self.spectral_weight, self.periodicity_weight, self.stability_weight,
                self.geometry_weight, self.tracking_weight)


def finite(value):
    return value is not None and isfinite(value)


def clip(value):
    return min(1., max(0., value)) if finite(value) else None


def score(row, config, low_hz=.7, high_hz=3.5):
    concentration = row["peak_concentration"]
    periodicity = row["periodicity_correlation"]
    peak = row["candidate_frequency_hz"]
    first, second = (row[f"{half}_half_frequency_hz"] for half in ("first", "second"))
    halves = all(row[f"{half}_half_status"] == "valid" for half in ("first", "second"))
    difference = abs(first - second) if halves and finite(first) and finite(second) else None
    area = row["area_step_gt25_fraction"] if row["area_step_count"] else None
    confidence = row["confidence_mean"] if row["confidence_count"] else None
    harmonic = row["harmonic_ambiguous"]
    components = (clip(concentration), clip(periodicity),
                  clip(1 - difference / config.stability_scale_hz) if difference is not None else None,
                  clip(1 - area) if finite(area) else None, clip(confidence))
    resolved = row["spectral_status"] == "valid" and finite(peak) and low_hz < peak < high_hz
    availability = {
        "unresolved_interior_peak": resolved,
        "concentration_unavailable": finite(concentration),
        "periodicity_unavailable": finite(periodicity),
        "half_peaks_unavailable": finite(difference),
        "area_step_unavailable": finite(area),
        "tracking_confidence_unavailable": finite(confidence),
        "harmonic_status_unavailable": type(harmonic) is bool,
    }
    gates = {
        "concentration_below_minimum": finite(concentration) and concentration >= config.min_concentration,
        "periodicity_below_minimum": finite(periodicity) and periodicity >= config.min_periodicity,
        "half_difference_above_maximum": finite(difference)
        and difference <= config.max_half_difference_hz + EPSILON,
    }
    reasons = [name for name, available in availability.items() if not available]
    if finite(concentration) and not gates["concentration_below_minimum"]:
        reasons.append("concentration_below_minimum")
    if finite(periodicity) and not gates["periodicity_below_minimum"]:
        reasons.append("periodicity_below_minimum")
    if finite(difference) and not gates["half_difference_above_maximum"]:
        reasons.append("half_difference_above_maximum")
    base = fsum(a * b for a, b in zip(components, config.weights, strict=True)) if all(availability.values()) else None
    quality = clip(base * (config.harmonic_multiplier if harmonic else 1)) if base is not None else None
    return row | dict(zip(
        ("spectral_quality", "periodicity_quality", "stability_quality", "geometry_quality", "tracking_quality"),
        components, strict=True,
    )) | {
        "resolved_peak": resolved, "base_q": base, "quality_q": quality,
        "harmonic_penalty_applied": harmonic if quality is not None else None,
        "concentration_gate": gates["concentration_below_minimum"],
        "periodicity_gate": gates["periodicity_below_minimum"],
        "half_difference_gate": gates["half_difference_above_maximum"],
        "gate_pass": not reasons, "rejection_reasons": "|".join(reasons),
    }


def rank(rows, field):
    ordered = sorted((row for row in rows if finite(row[field])),
                     key=lambda row: (-row[field], row["persistent_id"]))
    return {row["persistent_id"]: index for index, row in enumerate(ordered, 1)}


def overlap(first, second):
    intersection, union = len(first & second), len(first | second)
    return intersection, union, intersection / union if union else None


def frequency_groups(rows, config):
    eligible = sorted((row for row in rows if row["gate_pass"]), key=lambda row: row["persistent_id"])
    centers = sorted({row["candidate_frequency_hz"] for row in eligible})
    by_membership = {}
    for center in centers:
        members = [row for row in eligible
                   if abs(row["candidate_frequency_hz"] - center) <= config.tolerance_hz + EPSILON]
        ids = tuple(row["persistent_id"] for row in members)
        if ids in by_membership:
            continue
        peaks = [row["candidate_frequency_hz"] for row in members]
        total = fsum(row["quality_q"] for row in members)
        by_membership[ids] = {
            "center_hz": center, "frequency_min_hz": min(peaks), "frequency_max_hz": max(peaks),
            "member_ids": ids, "size": len(ids), "sum_q": total, "mean_q": total / len(ids),
        }
    groups = sorted(by_membership.values(), key=lambda group: (
        -group["sum_q"], -group["size"], group["center_hz"], group["member_ids"]))
    for index, group in enumerate(groups, 1):
        group.update(group_id=index, decision="insufficient_ids" if group["size"] < config.min_group_ids
                     else "alternative", jaccard_with_leader=None, q_ratio_to_leader=None,
                     disjoint_from_leader=None, ambiguity_alternative=False)
    return groups


def select(rows, config):
    groups = frequency_groups(rows, config)
    decision = dict(status="no_reliable_selection", reason="no_candidates", leader_group_id=None,
                    selected_group_center_hz=None, disjoint_group_id=None, disjoint_dominance=None,
                    ambiguity_count=0, selected_ids=[], selection_confidence_mean_q=None)
    if not rows:
        return groups, decision
    decision["reason"] = "no_candidates_passed_evidence_gates"
    if not groups:
        return groups, decision
    leader = next((group for group in groups if group["size"] >= config.min_group_ids), None)
    decision["reason"] = "no_group_with_minimum_distinct_ids"
    if leader is None:
        return groups, decision
    ids = set(leader["member_ids"])
    decision["leader_group_id"] = leader["group_id"]
    for group in groups:
        if group is leader:
            continue
        intersection, _, similarity = overlap(ids, set(group["member_ids"]))
        ratio = group["sum_q"] / leader["sum_q"] if leader["sum_q"] else None
        ambiguous = (similarity < config.ambiguity_jaccard_below
                     and ratio is not None and ratio >= config.ambiguity_ratio_min)
        group.update(jaccard_with_leader=similarity, q_ratio_to_leader=ratio,
                     disjoint_from_leader=intersection == 0, ambiguity_alternative=ambiguous)
        decision["ambiguity_count"] += ambiguous
        if intersection == 0 and decision["disjoint_group_id"] is None:
            decision["disjoint_group_id"] = group["group_id"]
            if group["sum_q"] > 0:
                decision["disjoint_dominance"] = leader["sum_q"] / group["sum_q"]

    reasons = []
    if leader["sum_q"] <= 0:
        reasons.append("zero_group_quality")
    dominance = decision["disjoint_dominance"]
    if dominance is not None and dominance < config.min_disjoint_dominance:
        reasons.append("insufficient_disjoint_dominance")
    if decision["ambiguity_count"]:
        reasons.append("ambiguous_competing_groups")
    if reasons:
        decision["reason"] = "|".join(reasons)
        leader["decision"] = decision["reason"]
        return groups, decision

    leader["decision"] = "selected"
    ordered = sorted((row for row in rows if row["persistent_id"] in ids),
                     key=lambda row: (-row["quality_q"], row["persistent_id"]))
    decision.update(status="selected", reason="", selected_group_center_hz=leader["center_hz"],
                    selected_ids=[row["persistent_id"] for row in ordered],
                    selection_confidence_mean_q=leader["mean_q"])
    return groups, decision
