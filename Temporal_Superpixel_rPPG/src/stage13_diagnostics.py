"""Read-only Stage 13.1 measurements on frozen Version 1 candidate windows."""

from itertools import combinations

import numpy as np


# score() records all failures in this order. The sequential funnel attributes
# each exclusion to the first recorded reason for accounting only.
GATES = (
    "unresolved_interior_peak", "concentration_unavailable",
    "periodicity_unavailable", "half_peaks_unavailable", "area_step_unavailable",
    "tracking_confidence_unavailable", "harmonic_status_unavailable",
    "concentration_below_minimum", "periodicity_below_minimum",
    "half_difference_above_maximum",
)
PREREQUISITES = dict(zip(GATES[7:], GATES[1:4], strict=True))


def gate_counts(scored):
    failures = [row["rejection_reasons"].split("|") if row["rejection_reasons"] else []
                for row in scored]
    remaining = len(failures)
    for gate in GATES:
        hits = [reasons for reasons in failures if gate in reasons]
        evaluated = sum(PREREQUISITES.get(gate) not in reasons for reasons in failures)
        sequential = sum(reasons[0] == gate for reasons in hits)
        yield dict(gate=gate, decision_level="candidate_hard_gate",
                   evaluated=evaluated, passed=evaluated - len(hits),
                   failed_independent=len(hits), failed_sequential=sequential,
                   exclusive=sum(len(reasons) == 1 for reasons in hits),
                   multiple=sum(len(reasons) > 1 for reasons in hits),
                   entering_sequential=remaining, remaining_sequential=remaining - sequential,
                   unavailable=len(failures) - evaluated)
        remaining -= sequential


def number(value):
    return float(value) if value is not None and value != "" else np.nan


def linear_residual(values):
    n = values.shape[-1]
    time = np.arange(n) - (n - 1) / 2
    centered = values - values.mean(axis=-1, keepdims=True)
    slope = (centered * time).sum(axis=-1, keepdims=True) / (time ** 2).sum()
    return centered - slope * time


def hann(n):
    return .5 - .5 * np.cos(2 * np.pi * np.arange(n) / n)


def spectrum(values, fps):
    """Complete contiguous trace, linear detrend, unpadded Hann periodogram."""
    values = np.asarray(values, dtype=float)
    if len(values) < 8 or not np.isfinite(values).all():
        return np.array([]), np.array([])
    residual = linear_residual(values)
    if np.std(residual) < 1e-12:
        return np.array([]), np.array([])
    taper = hann(len(values))
    power = abs(np.fft.rfft(residual * taper)) ** 2 / (fps * (taper ** 2).sum())
    power[1:-1 if len(values) % 2 == 0 else None] *= 2
    return np.fft.rfftfreq(len(values), 1 / fps), power


def spectral_summary(freq, power, target=None):
    band = (freq >= .7) & (freq <= 3.5)
    if not np.any(band) or not (total := power[band].sum()) > 0:
        return dict(peak_hz=None, peak_at_band_edge=None, target_band_fraction=None, band_power=None)
    frequencies, psd = freq[band], power[band]
    index = np.argmax(psd)
    fraction = psd[np.abs(frequencies - target) <= .1 + 1e-12].sum() / total if target is not None else None
    return dict(peak_hz=frequencies[index], peak_at_band_edge=index in (0, len(psd) - 1),
                target_band_fraction=fraction, band_power=total * (freq[1] - freq[0]))


def correlation(first, second):
    if (len(first) < 8 or not np.isfinite(first).all() or not np.isfinite(second).all()):
        return None
    traces = linear_residual(np.stack([first, second]))
    energy = (traces ** 2).sum(axis=1)
    if min(energy) < len(first) * 1e-24:
        return None
    return float(np.clip((traces[0] * traces[1]).sum() / np.sqrt(energy.prod()), -1, 1))


def coupling(first, second, fps, target):
    """Welch magnitude-squared coherence, 4 s Hann windows and 50% overlap."""
    length = round(4 * fps)
    count = 1 + (len(first) - length) // (length - length // 2)
    corr = correlation(first, second)
    result = dict(pearson_detrended=corr, coherence=None, coherence_bin_hz=None,
                  coherence_resolution_hz=fps / length, welch_segments=0)
    if corr is None or count < 2 or target is None:
        return result
    samples = np.stack([first, second])
    step = length - length // 2
    segments = np.lib.stride_tricks.sliding_window_view(samples, length, axis=-1)[:, ::step]
    freq = np.fft.rfftfreq(length, 1 / fps)
    index = np.argmin(abs(freq - target))
    a, b = np.fft.rfft(linear_residual(segments) * hann(length), axis=-1)[:, :, index]
    denominator = np.mean(abs(a) ** 2) * np.mean(abs(b) ** 2)
    coherence = abs(np.mean(a.conj() * b)) ** 2 / denominator if denominator > 0 else None
    result.update(coherence=float(np.clip(coherence, 0, 1)) if coherence is not None else None,
                  coherence_bin_hz=freq[index], welch_segments=count)
    return result


def rgb_features(rgb, fps, target):
    """Window-relative RGB and common-mode/chromatic power using identical controls."""
    result = dict(valid_samples=int(np.isfinite(rgb).all(axis=1).sum()))
    if result["valid_samples"] != len(rgb) or len(rgb) < 8 or np.any(rgb.mean(axis=0) <= 0):
        return result
    normalized = rgb / rgb.mean(axis=0) - 1
    common = normalized.mean(axis=1)
    chromatic = normalized - common[:, None]
    fft = np.fft.rfft(linear_residual(normalized.T) * hann(len(rgb)), axis=-1).T
    frequency = np.fft.rfftfreq(len(rgb), 1 / fps)
    power = np.abs(fft) ** 2
    index = np.argmin(abs(frequency - target)) if target is not None else None
    near = abs(frequency - target) <= .1 + 1e-12 if target is not None else None
    total = power[near].sum() if near is not None else 0
    result.update(common_mode_rms=np.std(common), chromatic_rms=np.sqrt(np.mean(chromatic ** 2)),
                  target_bin_hz=frequency[index] if index is not None else None)
    for i, channel in enumerate("rgb"):
        result[f"{channel}_relative_rms"] = np.std(normalized[:, i])
        result[f"{channel}_relative_target_power"] = power[near, i].sum() / total if total > 0 else None
    for i, j in combinations(range(3), 2):
        pair = "rgb"[i] + "rgb"[j]
        result[f"{pair}_correlation"] = correlation(normalized[:, i], normalized[:, j])
        cross = fft[index, i] * fft[index, j].conjugate() if index is not None else 0
        result[f"{pair}_phase_radians"] = np.angle(cross) if abs(cross) > 1e-20 else None
    return result


def area_weighted_rgb(area, rgb, pixels):
    if (np.any(area <= 0) or area.sum() != pixels or not np.isfinite(rgb).all()):
        raise ValueError("Incomplete full-region RGB partition")
    return area @ rgb / pixels


def leave_one_out_rgb(global_rgb, region_rgb, area, pixels):
    if np.any(area >= pixels):
        raise ValueError("Leave-one-region-out requires remaining pixels")
    return (global_rgb * pixels - region_rgb * area[:, None]) / (pixels - area[:, None])


def oracle_counts(rows, reference_bpm):
    resolved = [row for row in rows if row["candidate_bpm"] is not None]
    errors = [abs(row["candidate_bpm"] - reference_bpm) for row in resolved] if reference_bpm is not None else []
    return dict(eligible=len(rows), resolved=len(resolved), evaluated=len(errors),
                within_3_bpm=sum(e <= 3 for e in errors) if errors else (0 if reference_bpm is not None else None),
                within_5_bpm=sum(e <= 5 for e in errors) if errors else (0 if reference_bpm is not None else None),
                within_10_bpm=sum(e <= 10 for e in errors) if errors else (0 if reference_bpm is not None else None),
                minimum_absolute_error_bpm=min(errors, default=None),
                median_absolute_error_bpm=np.median(errors) if errors else None)
