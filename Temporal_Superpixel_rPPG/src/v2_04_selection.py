"""Peak-specific scoring on frozen P1 group support."""

from dataclasses import dataclass
from math import fsum, sqrt

import numpy as np
from scipy.signal import detrend

from src.candidate_signals import Extractor
from src.tracklet_spectra import (
    GRID, MIN_COVERAGE, MIN_OBSERVED, TIE_RELATIVE_TOLERANCE,
    anchors, extract, intervals, shared_interior, spectrum,
)
from src.v2_03_pos import ProjectionPOS, aggregate, group_spectrum, intersect_interior


RADIUS_HZ = .10
MIN_HALF_SECONDS = 8.
AREA_FLOOR = 1e-18
BOUNDARY_TOLERANCE = 1e-12
VARIANTS = ("S0", "S1", "S2")


@dataclass
class Group:
    spectrum: object
    support: slice
    status: str
    halves: tuple = ()
    half_status: tuple = ()
    area_fft: object = None
    pulse_fft: object = None


def local_band(frequency, center):
    return np.abs(frequency - center) <= RADIUS_HZ + BOUNDARY_TOLERANCE


def half_spectrum(values, config):
    if len(values) / config.fps < MIN_HALF_SECONDS:
        return "insufficient_half_duration", None
    return spectrum(values, config)


def group_evidence(result, support, status, pulse, area, config):
    group = Group(result, support, status)
    if result is None:
        return group
    pulse, area = pulse[support], area[support]
    mid = len(pulse) // 2
    first, second = (half_spectrum(part, config) for part in (pulse[:mid], pulse[mid:]))
    group.halves = (first[1], second[1])
    group.half_status = (first[0], second[0])
    if np.isfinite(area).all() and np.ptp(area) > 0:
        coeffs = np.fft.rfft(detrend(np.stack((area, pulse)), axis=-1) * np.hanning(len(pulse)), axis=-1)
        frequency = np.fft.rfftfreq(len(pulse), 1 / config.fps)
        band = (frequency >= config.low_hz) & (frequency <= config.high_hz)
        np.testing.assert_array_equal(frequency[band], result.frequency)
        group.area_fft, group.pulse_fft = coeffs[:, band]
    return group


def grid_index(frequency):
    distance = np.abs(GRID - frequency)
    return int(np.flatnonzero(distance <= distance.min() + BOUNDARY_TOLERANCE)[0])


def candidate_sources(rate, power, groups):
    sources = {}
    spectra = [("aggregate", rate, GRID, power, rate.get("source_spacing_bpm"))]
    spectra += [(str(g), row.spectrum.peak, row.spectrum.frequency, row.spectrum.mass,
                 60 * row.spectrum.spacing) for g, row in sorted(groups.items())]
    for label, peak, frequency, mass, spacing_bpm in spectra:
        for bpm in peak.get("top_bpm", []):
            hz = bpm / 60
            index = int(np.argmin(abs(frequency - hz)))
            if peak["reason"] == "tied_dominant_bins" and np.isclose(
                mass[index], mass.max(), rtol=TIE_RELATIVE_TOLERANCE, atol=0
            ):
                continue
            if GRID[0] < hz < GRID[-1]:
                sources.setdefault(grid_index(hz), []).append(dict(
                    source=label, native_hz=hz, native_spacing_bpm=spacing_bpm))
    return sources


def fraction(psd, center):
    return float(psd.mass[local_band(psd.frequency, center)].sum())


def components(group, weight, center):
    mass = fraction(group.spectrum, center)
    available = all(psd is not None for psd in group.halves)
    halves = [fraction(psd, center) if psd is not None else None for psd in group.halves]
    persistence = sqrt(halves[0] * halves[1]) if available else 0.
    near = local_band(group.spectrum.frequency, center)
    association = None
    if group.area_fft is not None:
        area, pulse = group.area_fft[near], group.pulse_fft[near]
        area_norm = np.linalg.norm(area)
        scale = area_norm * np.linalg.norm(pulse)
        if area_norm ** 2 > AREA_FLOOR and scale > AREA_FLOOR and np.isfinite(scale):
            association = float(np.clip(abs(np.vdot(area, pulse).real / scale), 0, 1))
    penalty = 1. if association is None else 1. - .5 * association
    s1 = weight * mass * (.5 + .5 * persistence)
    return dict(weight=weight, full_mass=mass, normalized_band_mass=float(group.spectrum.mass.sum()),
                half_mass=halves, half_status=group.half_status,
                half_spacing_bpm=[60 * psd.spacing if psd is not None else None for psd in group.halves],
                persistence=persistence, area_association=association, area_penalty=penalty,
                s1=s1, s2=s1 * penalty)


def select(rows, variant):
    score = variant.lower()
    ordered = sorted((r for r in rows if np.isfinite(r[score]) and r[score] > 0),
                     key=lambda r: (-r[score], r["frequency_hz"]))
    if not ordered:
        return dict(predicted_bpm=None, reason="no_positive_finite_score")
    best = ordered[0]
    tied = sum(np.isclose(r[score], best[score], rtol=TIE_RELATIVE_TOLERANCE, atol=0) for r in ordered)
    separated = next((r for r in ordered[1:]
                      if abs(r["frequency_hz"] - best["frequency_hz"]) > RADIUS_HZ + BOUNDARY_TOLERANCE), None)
    second = separated[score] if separated else None
    return dict(predicted_bpm=None if tied > 1 else 60 * best["frequency_hz"],
                reason="tied_candidate_scores" if tied > 1 else "", score=best[score],
                score_margin=best[score] - second if second is not None else None,
                runner_up_ratio=second / best[score] if second is not None else None,
                runner_up_bpm=60 * separated["frequency_hz"] if separated else None,
                tied_candidates=int(tied))


def score_window(rate, power, evidence):
    groups = {g: data for g, data in sorted(evidence.items()) if data.spectrum is not None}
    rows = []
    blocked = (rate["reason"] if power is None or rate["coverage"] + BOUNDARY_TOLERANCE < MIN_COVERAGE
               else "")
    if not blocked:
        sources = candidate_sources(rate, power[0], groups)
        if not sources:
            blocked = "no_valid_candidate"
        elif not any(all(psd is not None for psd in data.halves) for data in groups.values()):
            blocked = "all_persistence_unavailable"
        weights = rate["group_weights"]
        for index, origins in sorted(sources.items()):
            center = float(GRID[index])
            parts = {g: components(data, weights[g], center) for g, data in groups.items()}
            row = dict(grid_index=index, frequency_hz=center, sources=origins, components=parts,
                       weight_share_with_mass=fsum(p["weight"] for p in parts.values() if p["full_mass"] > 0),
                       effective_group_count=rate["effective_groups"], selection_blocked=blocked)
            for score in ("s1", "s2"):
                total = fsum(p[score] for p in parts.values())
                largest = max(p[score] for p in parts.values())
                row.update({score: total, f"{score}_max_single_group_contribution": largest,
                            f"{score}_max_single_group_share": largest / total if total > 0 else None})
            rows.append(row)
    predictions = {"S0": rate}
    context = {k: rate.get(k) for k in ("coverage", "eligible_groups", "contributing_groups",
                                        "effective_groups", "source_spacing_bpm", "group_weights")}
    for variant in VARIANTS[1:]:
        selected = dict(predicted_bpm=None, reason=blocked) if blocked else select(rows, variant)
        predictions[variant] = context | selected
    return predictions, rows


def analyze(windows, clock, g2, settings, config):
    rgb, area, *_ = g2
    frames = np.arange(len(clock))
    baseline = Extractor(settings)
    experimental = ProjectionPOS(settings, filtered=True)
    traces = [(extract(baseline, frames, values, config),
               extract(experimental, frames, values, config)["pos"])
              for values in np.moveaxis(rgb, 1, 0)]
    for window in windows:
        start, end = window["start_seconds"], window["end_seconds"]
        duration, _, left, stop = next(anchors(clock, start))
        exposure = intervals(clock, left, stop, start, end)
        evidence, items = {}, {}
        for g, (p0, p1) in enumerate(traces):
            observed = np.isfinite(rgb[left:stop, g]).all(axis=1)
            shared, _ = shared_interior(p0, left, stop, int(np.ceil(MIN_OBSERVED * (stop - left))))
            span = intersect_interior(p1[2], shared.start, shared.stop)
            status, result = group_spectrum(p1, observed, span, left, stop, config)
            if result is not None:
                items[g] = (result, span.start - left, span.stop - left, False)
            evidence[g] = group_evidence(result, span, status, p1[1], area[:, g], config)
        rate, power = aggregate(items, stop - left, "G2", "bounded", exposure, duration)
        predictions, scores = score_window(rate, power, evidence)
        yield predictions, scores, evidence, power
