"""Experimental, reference-free evidence and dependence-aware group ranking."""

from dataclasses import dataclass
from itertools import combinations
from math import fsum, sqrt

import numpy as np

from src.pulsatility import _spectrum
from src.region_selection import EPSILON, clip, finite, overlap, select
from src.signal_fusion import normalize, pair_correlation


@dataclass(frozen=True)
class EvidenceConfig:
    weights: tuple = (.30, .30, .25, .10, .05)
    minimum_q: float = .20
    harmonic_multiplier: float = .80
    minimum_half_radius_hz: float = .10
    redundancy_correlation: float = .80
    minimum_clusters: int = 2


def half_support(values, target, spectral, evidence):
    spacing = spectral.fps / len(values) if len(values) else None
    radius = max(evidence.minimum_half_radius_hz, spacing) if spacing else None
    status, spectrum = _spectrum(np.asarray(values, dtype=float), spectral)
    result = dict(status=status, samples=len(values), spacing_hz=spacing, radius_hz=radius,
                  numerator=None, denominator=None, band_power=None, support=0.)
    if spectrum is None:
        return result
    _, frequency, power = spectrum
    band = (frequency >= spectral.low_hz) & (frequency <= spectral.high_hz)
    band_power = float(power[band].sum() * spacing)
    result["band_power"] = band_power
    if band_power <= max(spectral.band_power_floor, spectral.band_fraction_floor * float(power.sum() * spacing)):
        result["status"] = "near_zero_band_power"
        return result
    grid, mass = frequency[band], power[band] * spacing
    numerator = float(mass[abs(grid - target) <= radius + EPSILON].sum())
    denominator = float(np.max((abs(grid[:, None] - grid) <= radius + EPSILON) @ mass))
    return result | dict(numerator=numerator, denominator=denominator,
                         support=clip(numerator / denominator))


def candidate_evidence(row, values, split, spectral, config):
    position = row["candidate_frequency_hz"]
    required = (row["spectral_status"] == "valid" and finite(position)
                and spectral.low_hz < position < spectral.high_hz and finite(row["band_power"])
                and row["band_power"] > spectral.band_power_floor and finite(row["peak_concentration"]))
    result = dict(q_eligible=False, v2_reason="", quality_q=None, recovered_from_v1=False,
                  available_s=finite(row["peak_concentration"]),
                  available_p=finite(row["periodicity_correlation"]),
                  available_g=bool(row["area_step_count"] and finite(row["area_step_gt25_fraction"])),
                  available_t=bool(row["confidence_count"] and finite(row["confidence_mean"])),
                  harmonic_known=type(row["harmonic_ambiguous"]) is bool)
    if len(values) != row["expected_samples"] or not np.isfinite(values).all():
        return result | dict(v2_reason="invalid_or_incomplete_waveform")
    if not required:
        return result | dict(v2_reason="full_window_" + row["spectral_status"])
    halves = [half_support(part, position, spectral, config) for part in (values[:split], values[split:])]
    for name, half in zip(("first", "second"), halves, strict=True):
        result.update({f"{name}_{field}": value for field, value in half.items()})
        result[f"available_{name}_half"] = half["status"] == "valid"
    components = (
        clip(row["peak_concentration"]), clip(row["periodicity_correlation"]) if result["available_p"] else 0.,
        sqrt(halves[0]["support"] * halves[1]["support"]),
        clip(1 - row["area_step_gt25_fraction"]) if result["available_g"] else 0.,
        clip(row["confidence_mean"]) if result["available_t"] else 0.,
    )
    raw = fsum(w * component for w, component in zip(config.weights, components, strict=True))
    multiplier = 1. if row["harmonic_ambiguous"] is False else config.harmonic_multiplier
    quality = raw * multiplier
    accepted = finite(quality) and quality >= config.minimum_q
    return result | dict(zip("SPHGT", components, strict=True)) | dict(
        pre_penalty_q=raw, harmonic_multiplier=multiplier, quality_q=quality if finite(quality) else None,
        q_eligible=accepted, v2_reason="" if accepted else "q_below_minimum" if finite(quality) else "nonfinite_q",
        recovered_from_v1=accepted and not row["gate_pass"],
        geometry_missing_reason=None if result["available_g"] else "no_finite_area_jump_fraction",
        tracking_missing_reason=None if result["available_t"] else "no_finite_inherited_confidence")


def common_mode(rgb, scale_floor):
    """Normalized raw equal-channel brightness, on an already verified exact slice."""
    if rgb.ndim != 2 or rgb.shape[1] != 3 or len(rgb) < 2 or not np.isfinite(rgb).all():
        return None, "invalid_rgb_samples"
    means = rgb.mean(axis=0)
    if not np.isfinite(means).all() or np.any(means <= 0):
        return None, "nonpositive_or_nonfinite_channel_mean"
    result, _, reason = normalize((rgb / means - 1).mean(axis=1), scale_floor)
    return result, reason


def connected_components(ids, edges):
    parents = {pid: pid for pid in ids}

    def root(pid):
        while pid != parents[pid]:
            pid = parents[pid]
        return pid

    for a, b in edges:
        first, second = sorted((root(a), root(b)))
        parents[second] = first
    clusters = {}
    for pid in sorted(ids):
        clusters.setdefault(root(pid), []).append(pid)
    return list(clusters.values())


def dependent_groups(ordinary_groups, qualities, traces, config):
    """Reuse identical frequency memberships, with one maximum-Q vote per cluster."""
    pairs, groups, clusters = [], [], []
    correlations = {}
    for base in ordinary_groups:
        ids = base["member_ids"]
        edges, missing = [], [pid for pid in ids if traces[pid][0] is None]
        for a, b in combinations(ids, 2):
            if (a, b) not in correlations:
                left, right = traces[a][0], traces[b][0]
                r = pair_correlation(left, right) if left is not None and right is not None else None
                correlations[a, b] = r if finite(r) else None
            r = correlations[a, b]
            edge = r is not None and abs(r) >= config.redundancy_correlation
            pairs.append(dict(a_group_id=base["group_id"], left_id=a, right_id=b, pearson_r=r,
                              sign=None if r is None else int(np.sign(r)), edge=edge,
                              left_trace_reason=traces[a][1], right_trace_reason=traces[b][1]))
            if edge:
                edges.append((a, b))
            if r is None:
                missing.extend((a, b))
        components = [] if missing else connected_components(ids, edges)
        for component in components:
            clusters.append(dict(a_group_id=base["group_id"], cluster_id=component[0], member_ids=component,
                                 size=len(component), max_q=max(qualities[pid] for pid in component)))
        masses = [max(qualities[pid] for pid in component) for component in components]
        groups.append(base | dict(a_group_id=base["group_id"], ordinary_sum_q=base["sum_q"],
                                  sum_q=fsum(masses) if components else None,
                                  cluster_count=len(components) if components else None,
                                  unsupported_ids=sorted(set(missing)), supported=bool(components),
                                  selection_eligible=bool(components) and len(components) >= config.minimum_clusters,
                                  decision="unsupported_rgb_dependence" if missing else "alternative",
                                  jaccard_with_leader=None, q_ratio_to_leader=None, disjoint_from_leader=None,
                                  ambiguity_alternative=False))
    groups.sort(key=lambda g: (not g["supported"], -(g["sum_q"] or 0), -g["size"], g["center_hz"], g["member_ids"]))
    for rank, group in enumerate(groups, 1):
        group["group_id"] = rank
    return groups, pairs, clusters


def choose_dependent(groups, v1):
    supported = [g for g in groups if g["supported"]]
    unsupported = [g for g in groups if not g["supported"]]
    decision = dict(status="no_reliable_selection", reason="no_candidates_passed_evidence_gates",
                    leader_group_id=None, selected_group_center_hz=None, disjoint_group_id=None,
                    disjoint_dominance=None, ambiguity_count=0, selected_ids=[],
                    selection_confidence_mean_q=None, unsupported_competitors=len(unsupported),
                    unresolved_unsupported_group_ids=[])
    if not groups:
        return decision
    for group in supported:
        if group["size"] < v1.min_group_ids:
            group["decision"] = "insufficient_ids"
        elif not group["selection_eligible"]:
            group["decision"] = "insufficient_redundancy_clusters"
    leader = next((g for g in supported if g["size"] >= v1.min_group_ids and g["selection_eligible"]), None)
    if leader is None:
        decision["reason"] = ("unsupported_group_dependence" if unsupported else
                              "no_group_with_minimum_distinct_ids_and_clusters")
        return decision
    ids, score = set(leader["member_ids"]), leader["sum_q"]
    decision["leader_group_id"] = leader["group_id"]
    for alternative in supported:
        if alternative is leader:
            continue
        intersection, _, jaccard = overlap(ids, set(alternative["member_ids"]))
        ratio = alternative["sum_q"] / score if score else None
        ambiguous = jaccard < v1.ambiguity_jaccard_below and ratio is not None and ratio >= v1.ambiguity_ratio_min
        alternative.update(jaccard_with_leader=jaccard, q_ratio_to_leader=ratio,
                           disjoint_from_leader=intersection == 0, ambiguity_alternative=ambiguous)
        decision["ambiguity_count"] += ambiguous
        if not intersection and decision["disjoint_group_id"] is None:
            decision["disjoint_group_id"] = alternative["group_id"]
            if alternative["sum_q"] > 0:
                decision["disjoint_dominance"] = score / alternative["sum_q"]

    # Ordinary sum-Q bounds every possible B score from above. An unsupported
    # group blocks selection only if that bound can change the winner or a veto.
    for alternative in unsupported:
        intersection, _, jaccard = overlap(ids, set(alternative["member_ids"]))
        upper = alternative["ordinary_sum_q"]
        if ((alternative["size"] >= v1.min_group_ids and upper >= score)
                or (not intersection and upper > score / v1.min_disjoint_dominance)
                or (jaccard < v1.ambiguity_jaccard_below and upper >= score * v1.ambiguity_ratio_min)):
            decision["unresolved_unsupported_group_ids"].append(alternative["group_id"])
    reasons = []
    if score <= 0:
        reasons.append("zero_group_quality")
    if decision["disjoint_dominance"] is not None and decision["disjoint_dominance"] < v1.min_disjoint_dominance:
        reasons.append("insufficient_disjoint_dominance")
    if decision["ambiguity_count"]:
        reasons.append("ambiguous_competing_groups")
    if decision["unresolved_unsupported_group_ids"]:
        reasons.append("unresolved_unsupported_competitor")
    if reasons:
        decision["reason"] = leader["decision"] = "|".join(reasons)
    else:
        leader["decision"] = "selected"
        decision.update(status="selected", reason="", selected_group_center_hz=leader["center_hz"],
                        selected_ids=list(leader["member_ids"]), selection_confidence_mean_q=leader["mean_q"])
    return decision


def group_weights(components, quantities):
    total = fsum(c["max_q"] for c in components)
    return {pid: (c["cluster_id"], c["max_q"] * quantities[pid] /
                  fsum(quantities[member] for member in c["member_ids"]) / total)
            for c in components for pid in c["member_ids"]}


def variants(rows, traces, v1, config):
    entries = [row | {"gate_pass": row["q_eligible"]} for row in rows]
    ordinary, a = select(entries, v1)
    q = {r["persistent_id"]: r["quality_q"] for r in entries if r["gate_pass"]}
    dependent, pairs, clusters = dependent_groups(ordinary, q, traces, config)
    b = choose_dependent(dependent, v1)
    total_a = fsum(q[pid] for pid in a["selected_ids"])
    a_weights = {pid: (None, q[pid] / total_a) for pid in a["selected_ids"]}
    b_weights = {}
    if b["selected_ids"]:
        leader = next(g for g in dependent if g["group_id"] == b["leader_group_id"])
        b_weights = group_weights([c for c in clusters if c["a_group_id"] == leader["a_group_id"]], q)
        b["selected_ids"].sort(key=lambda pid: (-q[pid], pid))
    return {"V2-A": (ordinary, a, a_weights), "V2-B": (dependent, b, b_weights)}, pairs, clusters
