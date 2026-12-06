"""Reference-free normalization, polarity alignment and window fusion."""

from dataclasses import dataclass
from itertools import combinations
from math import fsum, isfinite

import numpy as np


@dataclass(frozen=True)
class FusionConfig:
    correlation_min: float = .20
    scale_floor: float = 1e-10
    weight_tolerance: float = 1e-12
    correlation_slack: float = 1e-12
    minimum_regions: int = 2


def check_weights(weights, tolerance):
    if not all(isfinite(w) and w >= 0 for w in weights) or abs(fsum(weights) - 1) > tolerance:
        raise ValueError("Frozen weights must be finite, nonnegative and sum to one")


def extract_candidate(track, frames, clock, channel):
    expected = set(frames)
    found = {}
    for frame, timestamps, values, valid, *_ in track:
        if frame not in expected:
            continue
        if frame in found:
            raise ValueError("Duplicate observation for a selected region/frame")
        if tuple(timestamps) != tuple(clock[frame]):
            raise ValueError("Selected region timestamps disagree with the saved frame clock")
        found[frame] = values[channel], valid[channel]
    if set(found) != expected:
        return None, "missing_candidate_frames"
    if not all(valid for _, valid in found.values()):
        return None, "invalid_candidate_samples"
    return [found[frame][0] for frame in frames], ""


def normalize(values, floor):
    if not np.isfinite(values).all():
        return None, {}, "nonfinite_candidate_samples"
    x = np.arange(len(values), dtype=np.float64)
    x -= x.mean()
    mean = float(np.mean(values))
    slope = float(np.dot(x, values - mean) / np.dot(x, x))
    residual = values - (mean + slope * x)
    scale = float(np.std(residual))
    stats = {"candidate_mean": mean, "trend_intercept_at_first_sample": mean + slope * x[0],
             "trend_slope_per_sample": slope, "detrended_population_std": scale}
    if not all(isfinite(v) for v in stats.values()):
        return None, {}, "nonfinite_normalization"
    if scale <= floor:
        return None, stats, "degenerate_detrended_scale"
    return residual / scale, stats, ""


def rms(values):
    return float(np.sqrt(np.mean(np.square(values))))


def pair_correlation(left, right):
    a, b = left - np.mean(left), right - np.mean(right)
    value = np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b))
    return float(np.clip(value, -1, 1))


def fuse(candidates, sample_count, config):
    """Return primary/diagnostic arrays, per-region evidence and a full pair matrix."""
    ids = [row["persistent_id"] for row in candidates]
    if len(set(ids)) != len(ids) or sample_count < 2:
        raise ValueError("Require distinct candidate IDs and at least two samples")
    weights = {row["persistent_id"]: row["suggested_weight"] for row in candidates}
    if candidates:
        check_weights(list(weights.values()), config.weight_tolerance)
    normalized, per_region = {}, {}
    for row in candidates:
        pid = row["persistent_id"]
        values = row["values"]
        reason = row["input_reason"]
        stats = dict.fromkeys(("candidate_mean", "trend_intercept_at_first_sample",
                               "trend_slope_per_sample", "detrended_population_std"))
        if not reason:
            values = np.asarray(values, dtype=np.float64)
            if values.shape != (sample_count,):
                raise ValueError("Candidate sample count disagrees with the window")
            trace, computed, reason = normalize(values, config.scale_floor)
            stats.update(computed)
            if trace is not None:
                normalized[pid] = trace
        per_region[pid] = {"persistent_id": pid, "quality_q": row["quality_q"],
                           "stage7_weight": weights[pid], **stats, "anchor": False,
                           "anchor_correlation": None, "polarity_sign": None, "coherence_gate_pass": False,
                           "fusion_stage_reason": reason, "final_weight": None}
    anchor = min(normalized, key=lambda pid: (-weights[pid], pid), default=None)
    correlations = {}
    for a, b in combinations(normalized, 2):
        correlations[a, b] = correlations[b, a] = pair_correlation(normalized[a], normalized[b])
    for pid in normalized:
        correlations[pid, pid] = 1.

    signed = {}
    for pid, trace in normalized.items():
        r = correlations[pid, anchor]
        accepted = abs(r) + config.correlation_slack >= config.correlation_min
        sign = -1 if r < 0 else 1
        per_region[pid].update(anchor=pid == anchor, anchor_correlation=r,
                               polarity_sign=sign if accepted else None, coherence_gate_pass=accepted,
                               fusion_stage_reason="" if accepted else "below_anchor_correlation_gate")
        if accepted:
            signed[pid] = sign * trace
    retained = list(signed)
    mass = fsum(weights[pid] for pid in retained)
    all_pairs = [abs(correlations[a, b]) for a, b in combinations(normalized, 2)]
    retained_pairs = [(a, b) for a, b in combinations(retained, 2)]
    out = dict(anchor_id=anchor, retained_ids=retained, retained_count=len(retained),
               retained_stage7_weight_mass=mass, effective_region_count=None, fused_rms=None,
               cancellation_ratio=None, uniform_rms=None, unaligned_rms=None,
               mean_all_pairwise_absolute_correlation=fsum(all_pairs) / len(all_pairs) if all_pairs else None,
               mean_retained_pairwise_absolute_correlation=(
                   fsum(abs(correlations[a, b]) for a, b in retained_pairs) / len(retained_pairs)
                   if retained_pairs else None),
               weighted_prealignment_pairwise_correlation=None, weighted_postalignment_pairwise_correlation=None,
               fusion_status="rejected", fusion_reason="insufficient_coherent_candidates")
    variants = {}
    if candidates and len(normalized) == len(candidates):
        unaligned = np.sum([weights[pid] * normalized[pid] for pid in ids], axis=0)
        variants["unaligned"] = unaligned
        out["unaligned_rms"] = rms(unaligned)
    if len(retained) >= config.minimum_regions:
        uniform = np.mean(list(signed.values()), axis=0)
        variants["uniform"] = uniform
        out["uniform_rms"] = rms(uniform)
        if mass <= 0:
            out["fusion_reason"] = "zero_retained_weight_mass"
        else:
            final = {pid: weights[pid] / mass for pid in retained}
            primary = np.sum([final[pid] * signed[pid] for pid in retained], axis=0)
            amplitude = rms(primary)
            denominator = fsum(final[pid] * rms(normalized[pid]) for pid in retained)
            pair_weight = fsum(final[a] * final[b] for a, b in retained_pairs)
            if pair_weight:
                out["weighted_prealignment_pairwise_correlation"] = fsum(
                    final[a] * final[b] * correlations[a, b] for a, b in retained_pairs) / pair_weight
                out["weighted_postalignment_pairwise_correlation"] = fsum(
                    final[a] * final[b] * per_region[a]["polarity_sign"] * per_region[b]["polarity_sign"]
                    * correlations[a, b] for a, b in retained_pairs) / pair_weight
            if not np.isfinite(primary).all() or not isfinite(amplitude) or amplitude <= config.scale_floor:
                out["fusion_reason"] = "nonfinite_or_degenerate_fused_output"
            else:
                out.update(fusion_status="valid", fusion_reason="", fused_rms=amplitude,
                           effective_region_count=1 / fsum(w * w for w in final.values()),
                           cancellation_ratio=amplitude / denominator if denominator else None)
                variants["primary"] = primary
                for pid, weight in final.items():
                    per_region[pid]["final_weight"] = weight
    matrix = [(a, b, correlations.get((a, b))) for a in ids for b in ids]
    return out, per_region, normalized, signed, variants, matrix


def reconstruct(clock, windows):
    """Keep an authoritative window value only where exactly one window supplies it."""
    contributions = {frame: [] for frame in clock}
    for window, values in windows:
        if len(values) != window.count:
            raise ValueError("Timeline contribution length disagrees with its window")
        for frame, value in zip(range(window.first_frame, window.stop_frame), values, strict=True):
            contributions[frame].append((window.index, float(value)))
    segment, previous_window = 0, None
    result = []
    for frame, choices in sorted(contributions.items()):
        window, value = choices[0] if len(choices) == 1 else (None, None)
        if window is not None and window != previous_window:
            segment += 1
        result.append(dict(frame_index=frame, decoder_timestamp_seconds=clock[frame][0],
                           nominal_timestamp_seconds=clock[frame][1], valid=window is not None,
                           status="available" if window is not None else
                           ("overlapping_windows_unmerged" if choices else "no_valid_window"),
                           segment_id=segment if window is not None else None,
                           contributing_window_count=len(choices), contributing_windows=[i for i, _ in choices],
                           fused_value=value))
        previous_window = window
    return result
