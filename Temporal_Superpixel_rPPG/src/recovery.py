"""Reference-free operations for the Stage 13.4 comparators."""

import numpy as np
from scipy.signal import butter, find_peaks, peak_prominences, sosfiltfilt

from src.candidate_signals import runs
from src.heart_rate import estimate


FILTER_ORDER = 2
FILTER_PAD = 15
FILTER_MIN = 45
ASF_LENGTH = 128
ASF_THRESHOLD = .002
ASF_DELTA = .0001
RADIUS = .10
FRACTION_FLOOR = 1e-12


def postfilter(values, config):
    sos = butter(FILTER_ORDER, (config.low_hz, config.high_hz), fs=config.fps,
                 btype="bandpass", output="sos")
    result = np.full_like(values, np.nan)
    edge = np.full(len(values), -1, dtype=int)
    for run in runs(np.arange(len(values)), np.isfinite(values)):
        count = run.stop - run.start
        if count >= FILTER_MIN:
            result[run] = sosfiltfilt(sos, values[run], padtype="odd", padlen=FILTER_PAD)
            distance = np.arange(count)
            edge[run] = np.minimum(distance, distance[::-1])
    return result, edge


def asf_block(block, threshold=ASF_THRESHOLD):
    dc = block.mean(axis=0)
    if not (dc > 1e-8).all():
        return None
    spectrum = np.fft.rfft(block / dc - 1, axis=0, norm="forward")
    amplitude = np.abs(spectrum[:, 0])
    weights = np.ones(len(spectrum))
    attenuate = (amplitude >= threshold) & (amplitude > 0)
    weights[attenuate] = ASF_DELTA / amplitude[attenuate]
    spectrum[0] = 0
    return (1 + np.fft.irfft(spectrum * weights[:, None], n=len(block), axis=0, norm="forward")) * dc


def asf(rgb):
    out = np.full_like(rgb, np.nan)
    totals = np.zeros_like(rgb)
    counts = np.zeros(len(rgb), dtype=int)
    for run in runs(np.arange(len(rgb)), np.isfinite(rgb).all(axis=1)):
        last = run.stop - ASF_LENGTH
        if last < run.start:
            continue
        starts = list(range(run.start, last + 1, ASF_LENGTH // 2))
        if starts[-1] != last:
            starts.append(last)
        for start in starts:
            block = slice(start, start + ASF_LENGTH)
            filtered = asf_block(rgb[block])
            if filtered is not None:
                totals[block] += filtered
                counts[block] += 1
    support = counts > 0
    out[support] = totals[support] / counts[support, None]
    return out, counts


def harmonic_score(frequency, psd, hypothesis, config):
    band = (frequency >= config.low_hz) & (frequency <= config.high_hz)
    fundamental = np.abs(frequency - hypothesis) <= RADIUS + 1e-12
    harmonic_available = config.low_hz <= 2 * hypothesis <= config.high_hz
    harmonic = (np.abs(frequency - 2 * hypothesis) <= RADIUS + 1e-12) & harmonic_available
    selected = fundamental | harmonic
    spacing = frequency[1] - frequency[0]
    pulse = float(psd[band & selected].sum() * spacing)
    residual = float(psd[band & ~selected].sum() * spacing)
    floor = max(config.band_power_floor, FRACTION_FLOOR * (pulse + residual))
    log_ratio = float(np.log(max(pulse, floor)) - np.log(max(residual, floor)))
    return dict(pulse_power=pulse, residual_power=residual, power_floor=floor,
                floor_saturated=pulse < floor or residual < floor, ratio=float(np.exp(log_ratio)),
                snr_db=10 * log_ratio / np.log(10), log_ratio=log_ratio,
                harmonic_available=harmonic_available, harmonic_bins=int((band & harmonic).sum()))


def weight_vector(scores, exponent):
    logs = exponent * np.asarray([s["log_ratio"] for s in scores])
    raw = np.exp(logs - logs.max())
    return raw / raw.sum()


def psd_rate(frequency, power, config, tie_rtol):
    """Apply the frozen Stage 9 peak rules to a unit-mass in-band PSD."""
    peaks = find_peaks(power)[0]
    tied = np.flatnonzero(np.isclose(power, power.max(), rtol=tie_rtol, atol=0))
    index = int(np.argmax(power))
    status = "valid"
    if len(tied) > 1:
        status = "unresolved_tied_dominant_bins"
    elif index in (0, len(power) - 1):
        status = "unresolved_band_edge"
    elif index not in peaks:
        status = "unresolved_local_peak"
    hz = float(frequency[index]) if status == "valid" else None
    competitors = [p for p in peaks if p != index and power[p] >= config.harmonic_power_fraction * power[index]
                   and min(abs(frequency[p] - frequency[index] / 2), abs(frequency[p] - frequency[index] * 2))
                   <= max(frequency[1] - frequency[0], config.peak_radius_hz)]
    records = [dict(frequency_hz=float(frequency[p]), peak_psd=float(power[p]), dominant=hz == frequency[p],
                    tied_for_maximum=len(tied) > 1 and p in tied, interior_local_peak=p in peaks,
                    harmonic_competitor=p in competitors)
               for p in sorted(set(peaks) | set(tied), key=lambda p: (-power[p], p))]
    return dict(estimate_status="valid_estimate" if hz is not None else "unresolved_spectrum",
                estimate_reason="" if hz is not None else status, peak_hz=hz, spectral_status=status,
                candidate_bpm=60 * hz if hz is not None else None,
                harmonic_ambiguous=bool(competitors) if hz is not None else None,
                peak_prominence_psd=float(peak_prominences(power, [index])[0][0]) if hz is not None else None), records


def candidate(values, config, tie, rms_floor):
    result, spectrum, peaks = estimate(values, config, tie)
    if result["peak_hz"] is None:
        return result, spectrum, peaks, None
    centered = values - values.mean()
    rms = np.sqrt(np.mean(centered ** 2))
    if rms <= rms_floor:
        return result, spectrum, peaks, None
    return result, spectrum, peaks, (centered / rms, harmonic_score(*spectrum, result["peak_hz"], config))


def combine(items, branch, config, tie):
    ordered = sorted(items)
    if len(ordered) < 2:
        return (dict(estimate_status="fusion_rejected", estimate_reason="fewer_than_two_contributors",
                     candidate_bpm=None), None, None, [], {})
    spectra, units, scores = zip(*(items[pid] for pid in ordered), strict=True)
    weights = weight_vector(scores, 10 if branch == "H2" else 1)
    waveform = None
    if branch == "H3":
        frequency = spectra[0][0]
        band = (frequency >= config.low_hz) & (frequency <= config.high_hz)
        powers = np.stack([power[band] for _, power in spectra])
        require_same_grid = all(np.array_equal(freq, frequency) for freq, _ in spectra)
        if not require_same_grid:
            raise ValueError("Aggregate PSD requires identical frequency bins")
        aggregate = weights @ (powers / powers.sum(axis=1, keepdims=True))
        spectrum = frequency[band], aggregate
        result, peaks = psd_rate(*spectrum, config, tie)
    else:
        waveform = weights @ np.stack(units)
        result, spectrum, peaks = estimate(waveform, config, tie)
    result.update(max_weight=float(weights.max()), effective_contributors=float(1 / (weights @ weights)),
                  largest_weight_id=ordered[int(np.argmax(weights))],
                  one_region_majority=bool(weights.max() >= .5),
                  floor_saturated_contributors=sum(s["floor_saturated"] for s in scores),
                  zero_weights=int((weights == 0).sum()),
                  waveform_rms=float(np.sqrt(np.mean(waveform ** 2))) if waveform is not None else None)
    return result, waveform, spectrum, peaks, dict(zip(ordered, weights.tolist(), strict=True))
