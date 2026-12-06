"""Independent window-level candidate heart rates from frozen fused traces."""

from math import isfinite

import numpy as np
from scipy.signal import find_peaks

from src.pulsatility import _peak, periodicity


TIE_RELATIVE_TOLERANCE = 1e-12
FUSION_ABSTENTIONS = {
    "algorithmically_unavailable": "algorithmically_unavailable",
    "selection_rejected": "selection_rejected",
    "rejected": "fusion_rejected",
}
TIMES = ("decoder_timestamp_seconds", "nominal_timestamp_seconds")


def validate_window(window, rows, clock, fusion_status, reason):
    """Require the frozen order, exact frame/time membership and whole-window validity."""
    expected = list(range(window.first_frame, window.stop_frame))
    if [row["frame_index"] for row in rows] != expected:
        raise ValueError("Missing, duplicated or out-of-order absolute window frames")
    if fusion_status not in ("valid", *FUSION_ABSTENTIONS):
        raise ValueError(f"Unknown frozen fusion status: {fusion_status}")
    valid = fusion_status == "valid"
    if bool(reason) == valid:
        raise ValueError("Frozen availability and reason disagree")
    for frame, row in zip(expected, rows, strict=True):
        timestamps = tuple(row[field] for field in TIMES)
        if (timestamps != clock[frame]
                or any(not window.start <= timestamp < window.end for timestamp in timestamps)):
            raise ValueError(f"Inconsistent absolute window timestamps at frame {frame}")
        if row["valid"] is not valid or row["status"] != fusion_status or row["reason"] != reason:
            raise ValueError(f"Inconsistent frozen availability at frame {frame}")
        value = row["primary_value"]
        if valid and (value is None or not isfinite(value)):
            raise ValueError(f"Valid window has a missing or nonfinite sample at frame {frame}")
        if not valid and value is not None:
            raise ValueError(f"Unavailable window carries a primary sample at frame {frame}")
    return np.array([row["primary_value"] for row in rows], dtype=np.float64) if valid else None


def estimate(values, config, tie_rtol=TIE_RELATIVE_TOLERANCE):
    """Use the Stage 6 PSD and evidence, with explicit unresolved dominant-bin ties."""
    evidence, spectrum = _peak(np.asarray(values, dtype=np.float64), config)
    status = evidence["spectral_status"]
    peaks, tied = [], []
    if spectrum is not None:
        _, frequency, psd = spectrum
        band = np.flatnonzero((frequency >= config.low_hz) & (frequency <= config.high_hz))
        if status not in ("near_zero_band_power", "insufficient_band_bins"):
            power = psd[band]
            tied = band[np.isclose(power, power.max(), rtol=tie_rtol, atol=0)].tolist()
            if len(tied) > 1:
                status = "unresolved_tied_dominant_bins"
            local = find_peaks(power)[0]
            peaks = sorted((int(band[index]) for index in local), key=lambda i: (-psd[i], i))
    resolved = status == "valid"
    dominant = evidence["candidate_frequency_hz"] if resolved else None
    strongest = []
    if spectrum is not None:
        _, frequency, psd = spectrum
        harmonic = evidence["harmonic_competitor_hz"] if resolved else None
        for index in sorted(set(peaks) | (set(tied) if len(tied) > 1 else set()), key=lambda i: (-psd[i], i)):
            hz = float(frequency[index])
            strongest.append({"frequency_hz": hz, "peak_psd": float(psd[index]), "interior_local_peak": index in peaks,
                              "dominant": hz == dominant, "tied_for_maximum": len(tied) > 1 and index in tied,
                              "harmonic_competitor": hz == harmonic})
    competitors = [peak for peak in strongest if not peak["dominant"]]
    result = {field: evidence[field] if resolved else None for field in (
        "peak_psd", "peak_prominence_psd", "peak_concentration", "local_ratio_db", "ratio_status",
        "harmonic_ambiguous", "harmonic_competitor_hz",
    )}
    correlation, lag = periodicity(spectrum[0], dominant, config) if resolved else (None, None)
    result.update(
        estimate_status="valid_estimate" if resolved else "unresolved_spectrum",
        estimate_reason="" if resolved else status, spectral_status=status,
        peak_hz=dominant, candidate_bpm=60 * dominant if resolved else None,
        confidence_flag=("low_confidence_harmonic_ambiguity" if result["harmonic_ambiguous"]
                         else "exploratory_unvalidated") if resolved else
                        ("ambiguous_dominant_bin_tie" if len(tied) > 1 else "unavailable"),
        periodicity_correlation=correlation, periodicity_lag_samples=lag, band_power=evidence["band_power"],
        normalized_spectral_entropy=evidence["normalized_spectral_entropy"],
        competing_peak_count=len(competitors),
        strongest_competing_peak_hz=competitors[0]["frequency_hz"] if competitors else None,
        strongest_competing_peak_psd=competitors[0]["peak_psd"] if competitors else None,
        tied_dominant_bin_count=len(tied) if len(tied) > 1 else 0,
    )
    return result, None if spectrum is None else spectrum[1:], strongest


def paired_comparison(windows, rows, common_indices):
    indexed = {(row["window_index"], row["method"]): row for row in rows if row["population"] == "paired"}
    results = []
    for w in windows:
        if w.index not in common_indices:
            continue
        pos, chrom = (indexed[w.index, method] for method in ("pos", "chrom"))
        both_valid = pos["fusion_status"] == chrom["fusion_status"] == "valid"
        values = pos["candidate_bpm"], chrom["candidate_bpm"]
        results.append({
            "window_index": w.index, "start_seconds": w.start, "end_seconds": w.end, "population": "paired",
            "expected_samples": w.count, "common_valid_waveform_samples": w.count if both_valid else 0,
            "pos_status": pos["estimate_status"], "chrom_status": chrom["estimate_status"],
            "pos_valid_samples": pos["valid_samples"], "chrom_valid_samples": chrom["valid_samples"],
            "pos_candidate_bpm": values[0], "chrom_candidate_bpm": values[1],
            "absolute_bpm_difference": abs(values[0] - values[1]) if None not in values else None,
        })
    return results
