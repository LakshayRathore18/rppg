"""Reference-free Stage 13.3 spatial construction and candidate measurements."""

from collections import Counter, defaultdict
from itertools import combinations
from math import sqrt

import numpy as np
from scipy.signal import find_peaks

from src import stage13_diagnostics as diag
from src.pulsatility import features
from src.selection_v2 import EvidenceConfig, common_mode, half_support


SIZES = {"S1": 1, "P3": 3, "P5": 5}


def adjacency(maps, eligible):
    """Rank persistent neighbors using exact undirected 4-connected contacts."""
    persistence, length = Counter(), Counter()
    for labels in maps:
        boundary = []
        for first, second in ((labels[:, :-1], labels[:, 1:]), (labels[:-1], labels[1:])):
            changed = first != second
            pairs = np.column_stack((first[changed], second[changed]))
            pairs.sort(axis=1)
            boundary.append(pairs)
        pairs, counts = np.unique(np.concatenate(boundary), axis=0, return_counts=True)
        for (a, b), count in zip(pairs.tolist(), counts.tolist(), strict=True):
            if a in eligible and b in eligible:
                persistence[a, b] += 1
                length[a, b] += count
    neighbors = defaultdict(list)
    for (a, b), count in persistence.items():
        if count >= 2:
            neighbors[a].append((b, count, length[a, b]))
            neighbors[b].append((a, count, length[a, b]))
    return {anchor: sorted(neighbors[anchor], key=lambda row: (-row[1], -row[2], row[0]))
            for anchor in sorted(eligible)}


def memberships(neighbors):
    """Keep each anchor link; deduplicate the sorted member sets."""
    links, groups = {}, defaultdict(list)
    for anchor, ranked in sorted(neighbors.items()):
        for size in SIZES.values():
            group = (tuple(sorted([anchor, *(row[0] for row in ranked[:size - 1])]))
                     if len(ranked) >= size - 1 else None)
            links[anchor, size] = group
            if group is not None:
                groups[group].append(anchor)
    return links, dict(sorted(groups.items(), key=lambda item: (len(item[0]), item[0])))


def overlaps(groups):
    inverted = defaultdict(list)
    for group_id, members in enumerate(groups):
        for member in members:
            inverted[member].append(group_id)
    counts = Counter(pair for ids in inverted.values() for pair in combinations(ids, 2))
    for (a, b), shared in sorted(counts.items()):
        yield a, b, shared, shared / (len(groups[a]) + len(groups[b]) - shared)


def contiguous_context(valid, first, stop):
    """Maximal complete run within the bounded context that contains the target."""
    if not valid[first:stop].all():
        return None
    missing = np.flatnonzero(~valid)
    before, after = missing[missing < first], missing[missing >= stop]
    return (int(before[-1] + 1) if len(before) else 0,
            int(after[0]) if len(after) else len(valid))


def fixed_rgb(rgb, area):
    weights = np.median(area, axis=1)
    weights /= weights.sum()
    return np.einsum("m,mtc->tc", weights, rgb), weights


def leave_group_out(total_rgb, total_area, rgb, area):
    residual = total_area - area.sum(axis=0)
    outside = np.full_like(total_rgb, np.nan)
    usable = residual > 0
    outside[usable] = (total_rgb[usable] - np.einsum("mt,mtc->tc", area[:, usable], rgb[:, usable])) / (
        residual[usable, None])
    return outside


def measure(values, split, config, separation):
    result, spectrum = features(values, split, config)
    target = result["candidate_frequency_hz"]
    peaks = []
    if spectrum is None or result["band_power"] is None or result["spectral_status"] == "near_zero_band_power":
        return result, peaks
    frequency, power = spectrum
    band = (frequency >= config.low_hz) & (frequency <= config.high_hz)
    grid, mass = frequency[band], power[band]
    half_config = EvidenceConfig()

    def support(position):
        halves = [half_support(part, position, config, half_config)
                  for part in (values[:split], values[split:])]
        return dict(first_half_support=halves[0]["support"], second_half_support=halves[1]["support"],
                    half_support=sqrt(halves[0]["support"] * halves[1]["support"]),
                    first_support_status=halves[0]["status"], second_support_status=halves[1]["status"])

    for index in sorted(find_peaks(mass)[0], key=lambda i: (-mass[i], grid[i])):
        position = float(grid[index])
        if any(abs(position - peak["frequency_hz"]) < separation - 1e-12 for peak in peaks):
            continue
        peaks.append(dict(rank=len(peaks) + 1, frequency_hz=position, power_psd=float(mass[index]),
                          relative_band_power=float(mass[index] / mass.sum()),
                          dominant=position == target) | support(position))
        if len(peaks) == 3:
            break
    if target is not None:
        dominant = next((p for p in peaks if p["dominant"]), None)
        result.update({field: (dominant or support(target))[field] for field in (
            "first_half_support", "second_half_support", "half_support")})
    return result, peaks


def nuisance(rgb, outside, geometry, values, config, peak):
    """Stage 13.1 correlations and Welch coupling at a reference-free peak."""
    fps = config.fps
    common, own_status = common_mode(rgb, config.std_floor)
    other, outside_status = common_mode(outside, config.std_floor)
    result = dict(common_mode_status=own_status, leave_group_out_status=outside_status)
    result.update(diag.rgb_features(rgb, fps, peak))
    if common is not None and other is not None:
        result["common_vs_leave_group_out_correlation"] = diag.correlation(common, other)
    area, x, y, confidence, flow, motion = geometry.T
    traces = dict(x=x, y=y, displacement=np.hypot(x - x[0], y - y[0]),
                  centroid_step=np.hypot(np.diff(x), np.diff(y)), dx=np.diff(x), dy=np.diff(y),
                  relative_area=area / area.mean() - 1, relative_area_step=np.diff(area) / area[:-1],
                  rgb_step=np.abs(np.diff(rgb, axis=0)).max(axis=1),
                  tracking_confidence=confidence, valid_flow_coverage=flow, motion_median_pixels=motion,
                  common_mode=common, leave_group_out=other)
    for name, trace in traces.items():
        if trace is None:
            continue
        if not np.isfinite(trace[0]) and np.isfinite(trace[1:]).all():
            trace = trace[1:]
        result.update({f"{name}_{field}": value
                       for field, value in diag.coupling(values[-len(trace):], trace, fps, peak).items()})
    return result
