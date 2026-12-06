"""Timestamp windowing and reference-free, method-neutral diagnostic features."""

from dataclasses import dataclass

import numpy as np
from scipy.signal import detrend, find_peaks, peak_prominences, periodogram


@dataclass(frozen=True)
class Config:
    fps: float
    window_seconds: float = 20.0
    stride_seconds: float = 10.0
    low_hz: float = 0.7
    high_hz: float = 3.5
    peak_radius_hz: float = 0.10
    peer_radius_hz: float = 0.10
    harmonic_power_fraction: float = 0.20
    lag_fraction: float = 0.10
    std_floor: float = 1e-12
    band_power_floor: float = 1e-24
    band_fraction_floor: float = 1e-8
    ratio_fraction_floor: float = 1e-12


@dataclass(frozen=True)
class Window:
    index: int
    start: float
    end: float
    first_frame: int
    stop_frame: int

    @property
    def count(self):
        return self.stop_frame - self.first_frame


def plan_windows(frames, decoder, nominal, config, *, anchor_seconds=0.0):
    """Select half-open windows only when the source clock reaches the endpoint."""
    if not np.isfinite(anchor_seconds) or anchor_seconds < 0:
        raise ValueError("Anchor must be a finite nonnegative absolute timestamp")
    frames = np.asarray(frames)
    decoder = np.asarray(decoder)
    nominal = np.asarray(nominal)
    if (len(frames) < 2 or frames[0] != 0 or not np.array_equal(frames, np.arange(len(frames)))
            or len(frames) != len(decoder) or len(frames) != len(nominal)):
        raise ValueError("Primary video frames must be unique, contiguous and anchored at zero")
    timing = {}
    for label, clock in (("decoder", decoder), ("nominal", nominal)):
        step = np.diff(clock)
        drift = np.max(np.abs(clock - frames / config.fps))
        error = np.max(np.abs(step * config.fps - 1))
        if not np.isfinite(clock).all() or (step <= 0).any() or error > .02 or drift * config.fps > .25:
            raise ValueError(f"Irregular {label} timestamps")
        timing[label] = {
            "first_seconds": float(clock[0]), "last_seconds": float(clock[-1]),
            "measured_fps": float((len(clock) - 1) / (clock[-1] - clock[0])),
            "max_period_error_fraction": float(error), "max_absolute_drift_seconds": float(drift),
        }

    windows = []
    excluded = []
    for index in range(int(np.floor((decoder[-1] - anchor_seconds) / config.stride_seconds)) + 1):
        start = anchor_seconds + index * config.stride_seconds
        end = start + config.window_seconds
        if end > min(decoder[-1], nominal[-1]):
            excluded.append({"index": index, "start_seconds": start, "end_seconds": end,
                             "reason": "incomplete_timeline"})
            continue
        left, right = np.searchsorted(decoder, (start, end), side="left")
        if (left, right) != tuple(np.searchsorted(nominal, (start, end), side="left")):
            excluded.append({"index": index, "start_seconds": start, "end_seconds": end,
                             "reason": "clock_window_membership_disagreement"})
            continue
        if right - left < 8:
            excluded.append({"index": index, "start_seconds": start, "end_seconds": end,
                             "reason": "insufficient_expected_samples"})
            continue
        windows.append(Window(index, start, end, int(left), int(right)))
    return windows, excluded, timing


def eligibility(frames, flags, window):
    """Return the observed slice and an exhaustive row for each method."""
    if len(frames) > 1 and np.any(np.diff(frames) <= 0):
        raise ValueError("Track frame indices must be unique and increasing")
    start, stop = np.searchsorted(frames, (window.first_frame, window.stop_frame))
    selected = slice(start, stop)
    observed = frames[selected]
    n_observed = len(observed)
    absent = window.count - n_observed
    internal = int(observed[-1] - observed[0] + 1 - n_observed) if n_observed else 0
    results = {}
    for method, valid in flags.items():
        valid_count = int(np.count_nonzero(valid[selected]))
        invalid = n_observed - valid_count
        reasons = []
        if not n_observed:
            reasons.append("track_absent")
        elif absent:
            if absent > internal:
                reasons.append("incomplete_track_extent")
            if internal:
                reasons.append("missing_internal_frames")
        if invalid:
            reasons.append("invalid_candidate_samples")
        results[method] = {"observed_rows": n_observed, "missing_rows": absent,
                           "missing_internal_frames": internal, "candidate_valid_rows": valid_count,
                           "candidate_invalid_rows": invalid, "eligible": not reasons,
                           "exclusion_reasons": "|".join(reasons)}
    return selected, results


def _spectrum(values, config):
    if not np.isfinite(values).all():
        return "nonfinite_samples", None
    if len(values) < 4:
        return "insufficient_samples", None
    signal = detrend(values, type="linear")
    if not np.isfinite(signal).all():
        return "nonfinite_detrended_signal", None
    if np.std(signal) <= config.std_floor:
        return "constant_or_degenerate", None
    freq, psd = periodogram(signal, fs=config.fps, window="hann", detrend=False, scaling="density",
                           nfft=len(values), return_onesided=True)
    if not np.isfinite(psd).all():
        return "nonfinite_spectrum", None
    return "valid", (signal, freq, psd)


def _peak(values, config):
    status, spectrum = _spectrum(values, config)
    out = {
        "spectral_status": status, "frequency_spacing_hz": config.fps / len(values) if len(values) else None,
        "candidate_frequency_hz": None, "peak_psd": None, "peak_prominence_psd": None,
        "band_power": None, "peak_neighborhood_power": None, "peak_concentration": None,
        "local_ratio_db": None, "ratio_status": "unavailable", "normalized_spectral_entropy": None,
        "harmonic_ambiguous": None, "harmonic_competitor_hz": None,
    }
    if spectrum is None:
        return out, spectrum
    _, freq, psd = spectrum
    indices = np.flatnonzero((freq >= config.low_hz) & (freq <= config.high_hz))
    if len(indices) < 3:
        out["spectral_status"] = "insufficient_band_bins"
        return out, spectrum
    df = out["frequency_spacing_hz"]
    band_psd = psd[indices]
    band_power = float(band_psd.sum() * df)
    out["band_power"] = band_power
    if band_power <= max(config.band_power_floor, config.band_fraction_floor * float(psd.sum() * df)):
        out["spectral_status"] = "near_zero_band_power"
        return out, spectrum

    distribution = band_psd / band_psd.sum()
    positive = distribution[distribution > 0]
    out["normalized_spectral_entropy"] = float(np.clip(
        -np.sum(positive * np.log(positive)) / np.log(len(indices)), 0, 1
    ))
    offset = int(np.argmax(band_psd))
    index = indices[offset]
    if offset in (0, len(indices) - 1):
        out["spectral_status"] = "unresolved_band_edge"
        return out, spectrum
    local_peaks = find_peaks(band_psd)[0]
    if offset not in local_peaks:
        out["spectral_status"] = "unresolved_local_peak"
        return out, spectrum
    frequency = float(freq[index])
    mask = np.abs(freq[indices] - frequency) <= config.peak_radius_hz + 1e-12
    neighborhood = float(band_psd[mask].sum() * df)
    fraction = float(np.clip(neighborhood / band_power, 0, 1))
    remaining = 1 - fraction
    floor = config.ratio_fraction_floor
    competitors = [p for p in local_peaks if p != offset
                   and band_psd[p] >= config.harmonic_power_fraction * psd[index]
                   and min(abs(freq[indices[p]] - frequency / 2), abs(freq[indices[p]] - frequency * 2))
                   <= max(df, config.peak_radius_hz)]
    out.update({
        "candidate_frequency_hz": frequency, "peak_psd": float(psd[index]),
        "peak_prominence_psd": float(peak_prominences(band_psd, [offset])[0][0]),
        "peak_neighborhood_power": neighborhood, "peak_concentration": fraction,
        "local_ratio_db": float(10 * np.log10(max(fraction, floor) / max(remaining, floor))),
        "ratio_status": "residual_floor" if remaining < floor else "peak_floor" if fraction < floor else "valid",
        "harmonic_ambiguous": bool(competitors),
        "harmonic_competitor_hz": float(freq[indices[max(competitors, key=lambda p: band_psd[p])]])
        if competitors else None,
    })
    return out, spectrum


def periodicity(signal, frequency, config):
    expected = config.fps / frequency
    lower = max(int(np.ceil(config.fps / config.high_hz)), int(np.ceil(expected * (1 - config.lag_fraction))))
    upper = min(len(signal) - 3, int(np.floor(config.fps / config.low_hz)),
                int(np.floor(expected * (1 + config.lag_fraction))))
    matches = []
    for lag in range(lower, upper + 1):
        first, second = signal[:-lag], signal[lag:]
        first, second = first - first.mean(), second - second.mean()
        norms = np.linalg.norm(first), np.linalg.norm(second)
        if min(norms) > config.std_floor * np.sqrt(len(first)):
            matches.append((float(np.clip(np.dot(first, second) / (norms[0] * norms[1]), -1, 1)), lag))
    return max(matches, key=lambda item: (item[0], -abs(item[1] - expected))) if matches else (None, None)


def features(values, split, config):
    result, spectrum = _peak(values, config)
    halves = [_peak(part, config)[0] for part in (values[:split], values[split:])]
    for label, half in zip(("first", "second"), halves, strict=True):
        result[f"{label}_half_frequency_hz"] = half["candidate_frequency_hz"]
        result[f"{label}_half_resolution_hz"] = half["frequency_spacing_hz"]
        result[f"{label}_half_status"] = half["spectral_status"]
    frequencies = [half["candidate_frequency_hz"] for half in halves]
    result["half_frequency_difference_hz"] = (abs(frequencies[0] - frequencies[1])
                                              if None not in frequencies else None)
    frequency = result["candidate_frequency_hz"]
    corr, lag = periodicity(spectrum[0], frequency, config) if frequency is not None else (None, None)
    result.update(periodicity_correlation=corr, periodicity_lag_samples=lag,
                  periodicity_lag_seconds=None if lag is None else lag / config.fps)
    return result, None if spectrum is None else spectrum[1:]


def geometry_concentration(values, frequency, config):
    if frequency is None:
        return None, "no_candidate_peak"
    status, spectrum = _spectrum(values, config)
    if spectrum is None:
        return None, status
    _, freq, psd = spectrum
    band = (freq >= config.low_hz) & (freq <= config.high_hz)
    total = psd[band].sum()
    if total * (config.fps / len(values)) <= config.band_power_floor:
        return None, "near_zero_band_power"
    local = band & (np.abs(freq - frequency) <= config.peak_radius_hz + 1e-12)
    if not local.any():
        return None, "no_local_bins"
    return float(np.clip(psd[local].sum() / total, 0, 1)), "valid"


def peer_agreement(peaks, radius):
    """Use only measurable peaks in the stream/method/window peer pool."""
    resolved = {pid: frequency for pid, frequency in peaks.items() if frequency is not None}
    result = {}
    for pid, frequency in peaks.items():
        denominator = len(resolved) - (pid in resolved)
        if frequency is None or not denominator:
            result[pid] = (None, denominator, None)
            continue
        matches = sum(other != pid and abs(value - frequency) <= radius + 1e-12
                      for other, value in resolved.items())
        result[pid] = (matches, denominator, matches / denominator)
    return result
