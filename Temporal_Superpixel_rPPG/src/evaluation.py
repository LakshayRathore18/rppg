"""Window reference construction and coverage-aware exploratory HR errors."""

from math import fsum, isfinite, sqrt

import numpy as np


ASSUMPTION = "A_shared_zero_origin_unverified"
POLICIES = ("A_time_weighted", "A1_timestamp_sample_mean", "A2_same_index_sample_mean")


def collapse_duplicates(timestamps, values):
    """Return a derived HR series and duplicate audit while preserving the raw arrays."""
    times = np.asarray(timestamps, dtype=np.float64)
    hr = np.asarray(values, dtype=np.float64)
    if (times.ndim != 1 or times.shape != hr.shape or len(times) < 2
            or not np.isfinite(times).all() or np.any(np.diff(times) < 0) or times[-1] <= times[0]):
        raise ValueError("Reference timestamps must be finite, nondecreasing, and span a positive interval")
    unique, starts, counts = np.unique(times, return_index=True, return_counts=True)
    averaged = np.empty_like(unique)
    duplicates = []
    for i, (start, count) in enumerate(zip(starts, counts, strict=True)):
        observations = hr[start:start+count]
        usable = np.isfinite(observations)
        averaged[i] = fsum(observations) / count if usable.all() else np.nan
        if count > 1:
            duplicates.append(dict(timestamp_seconds=float(unique[i]), sample_count=int(count),
                                   raw_sample_indices=list(range(int(start), int(start + count))),
                                   raw_hr_bpm=[float(v) if isfinite(v) else None for v in observations],
                                   derived_mean_hr_bpm=float(averaged[i]) if usable.all() else None))
    return unique, averaged, duplicates


def time_weighted(times, hr, start, end, max_gap):
    """Integrate a strictly increasing piecewise-linear series over fixed bounds."""
    result = dict(reference_status="unavailable", reference_reason="outside_reference_support", reference_bpm=None,
                  bracket_start_before_seconds=None, bracket_start_after_seconds=None,
                  bracket_end_before_seconds=None, bracket_end_after_seconds=None, max_support_gap_seconds=None,
                  max_internal_gap_seconds=None, internal_gaps_over_limit=0, support_gaps_over_limit=0,
                  boundary_start_bpm=None, boundary_end_bpm=None, integrated_bpm_seconds=None)
    if not start < end:
        raise ValueError("Window end must follow its start")
    if start < times[0] or end > times[-1]:
        return result
    before = np.searchsorted(times, (start, end), side="right") - 1
    after = np.searchsorted(times, (start, end), side="left")
    lo, hi = before[0], after[1]
    gaps = np.diff(times[lo:hi+1])
    internal = np.diff(times[(times >= start) & (times < end)])
    result.update(bracket_start_before_seconds=float(start - times[before[0]]),
                  bracket_start_after_seconds=float(times[after[0]] - start),
                  bracket_end_before_seconds=float(end - times[before[1]]),
                  bracket_end_after_seconds=float(times[after[1]] - end),
                  max_support_gap_seconds=float(gaps.max()), support_gaps_over_limit=int(np.count_nonzero(gaps > max_gap)),
                  max_internal_gap_seconds=float(internal.max()) if len(internal) else None,
                  internal_gaps_over_limit=int(np.count_nonzero(internal > max_gap)))
    if result["support_gaps_over_limit"]:
        result["reference_reason"] = "reference_gap_exceeds_limit"
        return result
    if not np.isfinite(hr[lo:hi+1]).all():
        result["reference_reason"] = "nonfinite_hr_in_window_support"
        return result
    inside = (times > start) & (times < end)
    left, right = np.interp([start, end], times[lo:hi+1], hr[lo:hi+1])
    x = np.concatenate(([start], times[inside], [end]))
    y = np.concatenate(([left], hr[inside], [right]))
    area = fsum((y[1:] + y[:-1]) * np.diff(x) * .5)
    result.update(reference_status="available", reference_reason="", reference_bpm=area / (end - start),
                  boundary_start_bpm=float(left), boundary_end_bpm=float(right), integrated_bpm_seconds=area)
    return result


def reference_windows(windows, reference, max_gap, video_count):
    raw_times, raw_hr = reference["timestamps"], reference["heart_rate"]
    times, hr, duplicates = collapse_duplicates(raw_times, raw_hr)
    result = {}
    for w in windows:
        mask = (raw_times >= w.start) & (raw_times < w.end)
        raw_window = raw_hr[mask]
        unique_samples = int(np.count_nonzero((times >= w.start) & (times < w.end)))
        primary = time_weighted(times, hr, w.start, w.end, max_gap)
        shared = dict(window_index=w.index, start_seconds=w.start, end_seconds=w.end,
                      raw_timestamp_sample_count=len(raw_window), unique_timestamp_sample_count=unique_samples,
                      duplicate_measurements_in_window=len(raw_window) - unique_samples)
        result[w.index, POLICIES[0]] = shared | {"policy": POLICIES[0]} | primary | {
            "included_finite_hr_samples": int(np.isfinite(raw_window).sum())}
        index_usable = len(raw_hr) == video_count and 0 <= w.first_frame < w.stop_frame <= len(raw_hr)
        for policy, values, supported in ((POLICIES[1], raw_window, True),
                                           (POLICIES[2], raw_hr[w.first_frame:w.stop_frame], index_usable)):
            finite = values[np.isfinite(values)]
            reason = ("unavailable_index_pairing" if not supported
                      else "no_finite_reference_hr_samples" if not len(finite) else "")
            # The sample means take no interpolated values, including at boundaries.
            diagnostics = dict.fromkeys(primary)
            diagnostics.update(reference_status="unavailable" if reason else "available", reference_reason=reason,
                               reference_bpm=fsum(finite) / len(finite) if not reason else None)
            result[w.index, policy] = shared | {"policy": policy} | diagnostics | {
                "included_finite_hr_samples": len(finite) if supported else 0}
    return result, duplicates


def errors(predicted, reference):
    if predicted is None or reference is None:
        return dict(signed_error_bpm=None, absolute_error_bpm=None, squared_error_bpm2=None)
    difference = predicted - reference
    return dict(signed_error_bpm=difference, absolute_error_bpm=abs(difference), squared_error_bpm2=difference**2)


def evaluate_rows(predictions, references):
    rows, sensitivity = [], []
    for prediction in predictions:
        base = {field: prediction[field] for field in (
            "source", "run", "stream", "window_index", "start_seconds", "end_seconds", "method", "population",
            "expected_samples", "valid_samples", "estimate_status", "estimate_reason", "confidence_flag",
            "first_frame", "last_frame", "first_decoder_seconds", "last_decoder_seconds",
            "first_nominal_seconds", "last_nominal_seconds", "waveform_sha256",
        )}
        bpm = prediction["candidate_bpm"]
        index = prediction["window_index"]
        primary, a1, a2 = (references[index, policy] for policy in POLICIES)
        standard = primary["reference_bpm"]
        error = errors(bpm, standard)
        rows.append(base | dict(
            predicted_bpm=bpm, reference_status=primary["reference_status"], reference_reason=primary["reference_reason"],
            reference_primary_bpm=standard, reference_a1_bpm=a1["reference_bpm"], reference_a2_bpm=a2["reference_bpm"],
            alignment_assumption=ASSUMPTION, evaluable=error["signed_error_bpm"] is not None,
        ) | error)
        for alternate in (a1, a2):
            reference = alternate["reference_bpm"]
            alternate_error = errors(bpm, reference)
            sensitivity.append(base | dict(
                predicted_bpm=bpm, alternate_policy=alternate["policy"], primary_reference_bpm=standard,
                primary_reference_status=primary["reference_status"], primary_reference_reason=primary["reference_reason"],
                alternate_reference_bpm=reference, alternate_reference_status=alternate["reference_status"],
                alternate_reference_reason=alternate["reference_reason"],
                alternate_minus_primary_reference_bpm=reference - standard if None not in (reference, standard) else None,
                primary_signed_error_bpm=error["signed_error_bpm"], primary_absolute_error_bpm=error["absolute_error_bpm"],
            ) | alternate_error)
    return rows, sensitivity


def summarize(rows):
    valid = [row for row in rows if row["evaluable"]]
    n = len(valid)
    return dict(planned_windows=len(rows),
                prediction_available=sum(row["predicted_bpm"] is not None for row in rows),
                reference_available=sum(row["reference_status"] == "available" for row in rows),
                algorithmically_unavailable=sum(row["estimate_status"] == "algorithmically_unavailable" for row in rows),
                selection_rejected=sum(row["estimate_status"] == "selection_rejected" for row in rows),
                fusion_rejected=sum(row["estimate_status"] == "fusion_rejected" for row in rows),
                unresolved_spectrum=sum(row["estimate_status"] == "unresolved_spectrum" for row in rows),
                evaluable_windows=n, mae_bpm=fsum(row["absolute_error_bpm"] for row in valid) / n if n else None,
                rmse_bpm=sqrt(fsum(row["squared_error_bpm2"] for row in valid) / n) if n else None,
                signed_bias_bpm=fsum(row["signed_error_bpm"] for row in valid) / n if n else None,
                inference_status="insufficient_data_single_recording")


def compare(rows, common):
    """Fair method comparisons use only common, evaluable paired rows."""
    by_key = {(row["window_index"], row["method"], row["population"]): row for row in rows}
    pairs, matched = [], {"pos": [], "chrom": []}
    for w in common:
        pos, chrom = (by_key[w.index, method, "paired"] for method in matched)
        if (pos["reference_primary_bpm"], pos["reference_status"]) != (
                chrom["reference_primary_bpm"], chrom["reference_status"]):
            raise ValueError("Paired methods must use the same reference")
        both = pos["evaluable"] and chrom["evaluable"]
        record = dict(window_index=w.index, start_seconds=w.start, end_seconds=w.end, population="paired",
                      reference_primary_bpm=pos["reference_primary_bpm"], reference_status=pos["reference_status"],
                      reference_reason=pos["reference_reason"], matched_evaluable=both,
                      alignment_assumption=ASSUMPTION)
        for method, row in (("pos", pos), ("chrom", chrom)):
            record.update({f"{method}_{key}": row[key] for key in (
                "predicted_bpm", "estimate_status", "estimate_reason", "signed_error_bpm", "absolute_error_bpm",
            )})
            if both:
                matched[method].append(row)
        record["pos_minus_chrom_absolute_error_bpm"] = (
            pos["absolute_error_bpm"] - chrom["absolute_error_bpm"] if both else None)
        pairs.append(record)
    return pairs, matched
