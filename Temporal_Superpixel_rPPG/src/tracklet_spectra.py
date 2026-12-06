"""Stage 13.6 support, spectral normalization and time-weighted pooling."""

from collections import Counter
from dataclasses import dataclass

import numpy as np
from scipy.signal import find_peaks

from src.candidate_signals import runs
from src.heart_rate import TIE_RELATIVE_TOLERANCE
from src.pulsatility import _spectrum
from src.recovery import postfilter


OFFSETS = {20: (0,), 4: (0, 4, 8, 12, 16), 8: (0, 4, 8, 12)}
MIN_OBSERVED = .80
MIN_COVERAGE = .60
MIN_IDS = 2
EDGE_TRIM = 15
EDGE_DIAGNOSTIC = 30
PEAK_SEPARATION = .10
GRID = np.linspace(.7, 3.5, 281)


def anchors(clock, start):
    for duration, offsets in OFFSETS.items():
        for offset in offsets:
            begin = start + offset
            left, stop = np.searchsorted(clock, (begin, begin + duration))
            yield duration, offset, int(left), int(stop)


def intervals(clock, first, stop, start, end):
    """Frame exposure to its next decoder tick, clipped to the declared bounds."""
    right = np.r_[clock, end][first + 1:stop + 1]
    return np.maximum(0, np.minimum(right, end) - np.maximum(clock[first:stop], start))


def extract(extractor, frames, rgb, config):
    status = np.where(np.isfinite(rgb).all(axis=1), "valid", "invalid_rgb_support")
    candidates = extractor.extract(frames, rgb, status)[2]
    return {method: (pulse, *postfilter(pulse.values, config)) for method, pulse in candidates.items()}


def shared_interior(traces, left, stop, minimum):
    methods = list(traces.values())
    usable = np.logical_and.reduce([edge[left:stop] >= EDGE_TRIM for _, _, edge in methods])
    segments = runs(np.arange(stop - left), usable)
    best = max(segments, key=lambda s: s.stop - s.start, default=slice(0, 0))
    n = best.stop - best.start
    return slice(best.start + left, best.stop + left), n >= minimum


def describe_support(trace, left, stop, interior):
    pulse, filtered, edge = trace
    target = slice(left, stop)
    f1 = np.isfinite(filtered[target])
    status = pulse.status[target].copy()
    status[(status == "valid") & ~f1] = "f1_run_too_short"
    status[f1 & (edge[target] < EDGE_TRIM)] = "f1_edge_trim"
    status[f1 & (edge[target] >= EDGE_TRIM)] = "f1_interior"
    return dict(stage5_samples=int((pulse.status[target] == "valid").sum()), f1_samples=int(f1.sum()),
                status_counts=dict(Counter(status)),
                retained_near_f1_edge=int((edge[interior] < EDGE_DIAGNOSTIC).sum()))


def peaks(frequency, power, edge_guard=0):
    """Use Stage 9's dominant-bin exclusions on the represented band."""
    best = int(np.argmax(power))
    tied = int(np.isclose(power, power[best], rtol=TIE_RELATIVE_TOLERANCE, atol=0).sum())
    local = find_peaks(power)[0]
    local = [i for i in local if frequency[0] + edge_guard < frequency[i] < frequency[-1] - edge_guard]
    top = []
    for i in sorted(local, key=lambda i: (-power[i], i)):
        if all(abs(frequency[i] - frequency[j]) >= PEAK_SEPARATION - 1e-12 for j in top):
            top.append(i)
        if len(top) == 3:
            break
    edge = (frequency[best] <= frequency[0] + edge_guard
            or frequency[best] >= frequency[-1] - edge_guard)
    reason = ("tied_dominant_bins" if tied > 1 else "band_edge" if edge else
              "no_interior_dominant_peak" if best not in local else "")
    runner = next((i for i in top if i != best), None)
    return dict(predicted_bpm=None if reason else float(60 * frequency[best]),
                top_bpm=[float(60 * frequency[i]) for i in top], reason=reason,
                peak_hz=float(frequency[best]), peak_mass=float(power[best]), tied_bins=tied,
                runner_up_bpm=float(60 * frequency[runner]) if runner is not None else None,
                runner_up_ratio=float(power[runner] / power[best]) if runner is not None else None,
                harmonic_ambiguous=bool(not reason and any(
                    i != best and power[i] >= .2 * power[best]
                    and min(abs(frequency[i] - frequency[best] / 2),
                            abs(frequency[i] - 2 * frequency[best]))
                    <= max(PEAK_SEPARATION, edge_guard * 2, frequency[1] - frequency[0]) for i in local)),
                confidence="unavailable" if reason else "exploratory_unvalidated")


@dataclass
class Spectrum:
    frequency: np.ndarray
    mass: np.ndarray
    common: np.ndarray
    spacing: float
    concentration: float
    peak: dict
    band_power: float


def spectrum(values, config):
    status, result = _spectrum(values, config)
    if result is None:
        return status, None
    _, f, power = result
    df = config.fps / len(values)
    band = (f >= config.low_hz) & (f <= config.high_hz)
    fp, bp = f[band], power[band]
    total = float(bp.sum() * df)
    if len(fp) < 3:
        return "insufficient_band_bins", None
    if total <= max(config.band_power_floor, config.band_fraction_floor * float(power.sum() * df)):
        return "near_zero_band_power", None
    mass = bp / bp.sum()
    diagnostic = peaks(fp, mass)
    concentration = (float(np.clip(mass[np.abs(fp - diagnostic["peak_hz"])
                                        <= config.peak_radius_hz + 1e-12].sum(), 0, 1))
                     if not diagnostic["reason"] else 0.)
    # Sample a nonnegative piecewise-linear shape between measured in-band centers.
    # No extension beyond those centers. Renormalize its discrete grid integral.
    common = np.interp(GRID, fp, mass, left=0, right=0)
    common /= common.sum()
    return "valid_psd", Spectrum(fp, mass, common, df, concentration, diagnostic, total)


def pool_anchor(items, count, weighting, min_ids=MIN_IDS):
    """Items map distinct IDs to (spectrum, first sample, stop sample, is added)."""
    if len(items) < min_ids:
        return None
    ids = sorted(items)
    raw = np.array([1 + items[pid][0].concentration if weighting == "bounded" else 1. for pid in ids])
    weights = raw / raw.sum()
    total, added = np.zeros_like(GRID), np.zeros_like(GRID)
    frame_counts = np.zeros(count, dtype=int)
    added_weight = 0.
    for pid, weight in zip(ids, weights, strict=True):
        psd, left, stop, is_added = items[pid]
        total += weight * psd.common
        if is_added:
            added += weight * psd.common
            added_weight += weight
        frame_counts[left:stop] += 1
    return dict(total=total, added=added, support=frame_counts >= min_ids,
                added_weight=float(added_weight), weights=dict(zip(ids, map(float, weights), strict=True)),
                spacing=[items[pid][0].spacing for pid in ids])


def combine(accepted, frame_seconds, target_seconds):
    if not accepted:
        return dict(reason="no_anchors_with_two_ids", coverage=0., predicted_bpm=None), None, {}
    keys = sorted(accepted)
    masks = np.stack([accepted[k]["support"] for k in keys])
    exposure = np.stack([accepted[k].get("frame_seconds", frame_seconds) for k in keys]) * masks
    # An anchor can end inside the last contributing decoder interval.
    # Split every subinterval among the anchors that still cover it.
    shares = np.zeros(len(keys))
    for segment in exposure.T:
        left = 0.
        for right in np.unique(segment[segment > 0]):
            covering = segment >= right
            shares[covering] += (right - left) / covering.sum()
            left = right
    covered = float(shares.sum())
    coverage = covered / target_seconds
    if not covered:
        return dict(reason="no_shared_anchor_support", coverage=0., predicted_bpm=None), None, {}
    weights = shares / covered
    aggregate = sum(w * accepted[k]["total"] for k, w in zip(keys, weights, strict=True))
    added = sum(w * accepted[k]["added"] for k, w in zip(keys, weights, strict=True))
    positive = [(k, w) for k, w in zip(keys, weights, strict=True) if w > 0]
    resolution = [s for k, _ in positive for s in accepted[k]["spacing"]]
    diagnostic = peaks(GRID, aggregate, np.median(resolution) / 2)
    top = sorted(set([diagnostic["peak_hz"], *(v / 60 for v in diagnostic["top_bpm"])]))
    indices = [int(np.argmin(np.abs(GRID - f))) for f in top]
    ids = Counter()
    for k, w in positive:
        for pid, local in accepted[k]["weights"].items():
            ids[pid] += w * local
    diagnostic.update(coverage=coverage, covered_seconds=covered, accepted_anchors=len(positive),
                      distinct_ids=len(ids), effective_ids=float(1 / sum(w*w for w in ids.values())),
                      effective_anchors=float(1 / (weights @ weights)),
                      source_spacing_bpm=[float(60 * s) for s in
                                          (min(resolution), np.median(resolution), max(resolution))],
                      added_weight=float(sum(w * accepted[k]["added_weight"] for k, w in positive)),
                      added_peak_fractions={str(round(float(GRID[i] * 60), 6)): float(added[i] / aggregate[i])
                                            for i in indices if aggregate[i] > 0})
    if coverage + 1e-12 < MIN_COVERAGE:
        diagnostic.update(reason="below_60_percent_target_support", predicted_bpm=None, confidence="unavailable")
    return diagnostic, np.stack((aggregate, added)), dict(zip(keys, map(float, weights), strict=True))
