"""Isolated POS projection ablation and reference-free diagnostics."""

from collections import Counter
from itertools import combinations

import numpy as np
from scipy.signal import detrend, sosfiltfilt

from src.candidate_signals import Candidate, Extractor, pos_projection, runs
from src.colour_grouping import VARIANTS
from src.tracklet_spectra import (
    EDGE_TRIM, GRID, MIN_IDS, MIN_OBSERVED, anchors, combine, describe_support,
    extract, intervals, pool_anchor, shared_interior, spectrum,
)


class ProjectionPOS(Extractor):
    """Preserve POS overlap-add and optionally filter its two projections."""

    def __init__(self, settings, filtered):
        super().__init__(settings)
        self.filtered = filtered
        self.blocks = []

    def _run(self, rgb, chrom, out, segment):
        length = self.settings.length
        if segment.stop - segment.start < length:
            out.status[segment] = "run_too_short"
            return

        blocks = np.lib.stride_tricks.sliding_window_view(rgb[segment], length, axis=0).swapaxes(1, 2)
        starts = np.arange(segment.start, segment.stop - length + 1)
        out.status[segment] = "no_valid_window"
        report = np.full((len(starts), 9), np.nan)
        report[:, 0] = starts
        self.blocks.append(report)
        if self.filtered and length <= self.padlen:
            out.status[segment] = "filter_padding"
            out.windows["filter_padding"] += len(starts)
            return

        means = blocks.mean(axis=1)
        usable = (means > self.settings.intensity_floor).all(axis=1)
        first, second = pos_projection(blocks[usable] / means[usable, None, :])
        if not len(first):
            out.windows["near_zero_channel_mean"] += len(starts)
            return
        raw = np.stack((first, second))
        filtered = sosfiltfilt(self.sos, raw, axis=-1, padlen=self.padlen) if length > self.padlen else raw * np.nan
        raw_std = raw.std(axis=-1)
        filtered_std = filtered.std(axis=-1)
        report[usable, 1:3] = raw_std.T
        report[usable, 3:5] = filtered_std.T
        floor = self.settings.projection_floor
        for spread, column in ((raw_std, 5), (filtered_std, 6)):
            valid = (np.isfinite(spread) & (spread > floor)).all(axis=0)
            report[np.flatnonzero(usable)[valid], column] = spread[0, valid] / spread[1, valid]

        alpha = report[usable, 6 if self.filtered else 5]
        valid = np.isfinite(alpha)
        projected = filtered if self.filtered else raw
        pulse = projected[0, valid] + alpha[valid, None] * projected[1, valid]
        pulse -= pulse.mean(axis=1, keepdims=True)
        nonflat = np.isfinite(pulse).all(axis=1) & (pulse.std(axis=1) > floor)
        valid_rows = np.flatnonzero(usable)[valid]
        report[valid_rows, 7] = pulse.std(axis=1)
        report[valid_rows, 8] = nonflat
        out.windows["near_zero_channel_mean"] += int((~usable).sum())
        out.windows["degenerate_projection"] += int((~valid).sum())
        out.windows["degenerate_candidate"] += int((~nonflat).sum())
        out.windows["usable"] += int(nonflat.sum())
        for offset, values in zip(starts[valid_rows[nonflat]], pulse[nonflat], strict=True):
            target = slice(offset, offset + length)
            out.values[target] += values
            out.weight[target] += 1
            out.count[target] += 1

    def extract(self, frames, rgb, status, regular=True):
        self.blocks = []
        status = np.asarray(status, dtype="<U40").copy()
        valid_rgb = np.isfinite(rgb).all(axis=1) & ((rgb >= 0) & (rgb <= 255)).all(axis=1)
        status[(status == "valid") & ~valid_rgb] = "rgb_out_of_range_or_nonfinite"
        segments = runs(frames, status == "valid")
        out = Candidate(np.zeros(len(frames)), np.zeros(len(frames), dtype=int),
                        np.zeros(len(frames)), status.copy(), Counter(), [])
        if regular:
            for segment in segments:
                self._run(rgb, False, out, segment)
        else:
            out.status[out.status == "valid"] = "irregular_timing"
        valid = out.weight > 0
        out.status[valid] = "valid"
        out.values[~valid] = np.nan
        return status, segments, {"pos": out}


def intersect_interior(edge, first, stop):
    segments = runs(np.arange(stop - first), edge[first:stop] >= EDGE_TRIM)
    longest = max(segments, key=lambda item: item.stop - item.start, default=slice(0, 0))
    return slice(first + longest.start, first + longest.stop)


def group_spectrum(trace, observed, interior, left, stop, config):
    if not observed.all():
        return "incomplete_anchor_rgb", None
    if interior.stop - interior.start < int(np.ceil(MIN_OBSERVED * (stop - left))):
        return "insufficient_shared_interior", None
    return spectrum(trace[1][interior], config)


def aggregate(items, count, branch, weighting, exposure, duration):
    pooled = pool_anchor(items, count, weighting, min_ids=1 if branch == "G0" else MIN_IDS)
    rate, power, _ = combine({0: pooled} if pooled is not None else {}, exposure, duration)
    if power is None and pooled is None:
        rate["reason"] = "no_eligible_spectrum" if branch == "G0" else "fewer_than_two_eligible_groups"
    if "distinct_ids" in rate:
        rate["contributing_groups"] = rate.pop("distinct_ids")
        rate["effective_groups"] = rate.pop("effective_ids")
    rate.update(eligible_groups=len(items), common_spacing_bpm=.6,
                group_weights=pooled["weights"] if pooled else {})
    return rate, power


def value_stats(values):
    data = values[np.isfinite(values)]
    return np.quantile(data, [.05, .25, .5, .75, .95]).tolist() if len(data) else None


def rms(values):
    finite = values[np.isfinite(values)]
    return float(np.sqrt(np.mean(finite ** 2))) if len(finite) else None


def correlation(first, second):
    if len(first) < 3:
        return None
    a, b = detrend(np.stack((first, second)), axis=-1)
    scale = np.linalg.norm(a) * np.linalg.norm(b)
    return float(np.clip(a @ b / scale, -1, 1)) if scale > 1e-18 else None


def changes(values):
    delta = np.diff(values, axis=0)
    if values.ndim == 2:
        delta = np.linalg.norm(delta, axis=1)
    return np.r_[np.nan, delta]


def nuisance_rows(identity, trace, proxies, result, interior, config):
    if result is None:
        return []
    rows = []
    for name, values in proxies.items():
        proxy, pulse = values[interior], trace[interior]
        finite = np.isfinite(proxy) & np.isfinite(pulse)
        support = intersect_interior(np.where(finite, EDGE_TRIM, 0), 0, len(proxy))
        proxy, pulse = proxy[support], pulse[support]
        if len(proxy) < 3:
            continue
        frequency = np.fft.rfftfreq(len(proxy), 1 / config.fps)
        a, b = np.fft.rfft(detrend(np.stack((proxy, pulse)), axis=-1) * np.hanning(len(proxy)), axis=-1)
        band = (frequency >= config.low_hz) & (frequency <= config.high_hz)
        denom = float(np.sum(np.abs(a[band]) ** 2))
        full_corr = correlation(proxy, pulse)
        for peak in result.peak["top_bpm"]:
            near = band & (np.abs(frequency - peak / 60) <= .1 + 1e-12)
            cross = np.vdot(a[near], b[near])
            scale = np.linalg.norm(a[near]) * np.linalg.norm(b[near])
            rows.append(identity | dict(proxy=name, peak_bpm=peak, samples=len(proxy),
                                        first_frame_used=interior.start + support.start,
                                        native_spacing_bpm=60 * config.fps / len(proxy),
                                        signed_correlation=full_corr,
                                        absolute_correlation=abs(full_corr) if full_corr is not None else None,
                                        proxy_peak_band_fraction=float(np.sum(np.abs(a[near]) ** 2) / denom)
                                        if denom > 1e-18 else None,
                                        signed_peak_band_association=float(np.clip(cross.real / scale, -1, 1))
                                        if scale > 1e-18 else None))
    return rows


def describe_group(identity, blocks, candidate, result, status, interior, left, stop, area, rgb, length):
    rows = blocks[(blocks[:, 0] >= left) & (blocks[:, 0] + length <= stop)]
    alpha = rows[:, 6 if identity["variant"] == "P1" else 5]
    jumps = np.abs(np.diff(alpha))
    jumps[np.diff(rows[:, 0]) != 1] = np.nan
    return identity | dict(
        spectrum_status=status, support_first=interior.start, support_stop=interior.stop,
        native_spacing_bpm=60 * result.spacing if result else None,
        concentration=result.concentration if result else None,
        band_power=result.band_power if result else None,
        blocks=len(rows), alpha_finite=int(np.isfinite(alpha).sum()),
        alpha_unavailable=int((~np.isfinite(alpha)).sum()),
        degenerate_candidate_blocks=int((rows[:, 8] == 0).sum()),
        raw_x_std_quantiles=value_stats(rows[:, 1]), raw_y_std_quantiles=value_stats(rows[:, 2]),
        filtered_x_std_quantiles=value_stats(rows[:, 3]), filtered_y_std_quantiles=value_stats(rows[:, 4]),
        raw_alpha_quantiles=value_stats(rows[:, 5]), filtered_alpha_quantiles=value_stats(rows[:, 6]),
        alpha_abs_jump_quantiles=value_stats(jumps),
        pre_f1_rms=rms(candidate[0].values[interior]), post_f1_rms=rms(candidate[1][interior]),
        area_pixels_quantiles=value_stats(area[left:stop]),
        group_rgb_sum_quantiles=value_stats(rgb[left:stop]),
        **describe_support(candidate, left, stop, interior),
        **(result.peak if result else {}))


def analyze(windows, clock, traces, settings, config, *, diagnostics=True):
    """Compute native, baseline-admissible, and support-matched POS spectra."""
    frames = np.arange(len(clock))
    outputs = {name: [] for name in ("predictions", "groups", "nuisance", "dependence", "contributions")}
    arrays = {}
    baseline = Extractor(settings)
    p0_projection = ProjectionPOS(settings, filtered=False)
    experimental = ProjectionPOS(settings, filtered=True)
    whole = traces["G0"][0][:, 0].sum(axis=1)
    for branch, (rgb, area, *_rest) in traces.items():
        candidates = []
        for values in np.moveaxis(rgb, 1, 0):
            p0 = extract(baseline, frames, values, config)
            p1 = extract(experimental, frames, values, config)
            if diagnostics:
                traced = extract(p0_projection, frames, values, config)["pos"]
                np.testing.assert_array_equal(traced[0].values, p0["pos"][0].values)
            blocks = [np.concatenate(e.blocks) if e.blocks else np.empty((0, 9))
                      for e in (p0_projection, experimental)]
            candidates.append((p0, p1, blocks))
        for wi, window in enumerate(windows):
            start, end = window["start_seconds"], window["end_seconds"]
            duration, _, left, stop = next(anchors(clock, start))
            exposure = intervals(clock, left, stop, start, end)
            identity = window | dict(branch=branch)
            modes = ("P0", "P1", "P1_native", "P0_matched", "P1_matched")
            items = {mode: {} for mode in modes}
            for group, (p0, p1, blocks) in enumerate(candidates):
                observed = np.isfinite(rgb[left:stop, group]).all(axis=1)
                shared, _ = shared_interior(p0, left, stop, int(np.ceil(MIN_OBSERVED * (stop - left))))
                native = intersect_interior(p1["pos"][2], left, stop)
                matched = intersect_interior(p1["pos"][2], shared.start, shared.stop)
                for mode, trace, span in zip(modes, (p0, p1, p1, p0, p1),
                                             (shared, matched, native, matched, matched), strict=True):
                    candidate = trace["pos"]
                    status, result = group_spectrum(candidate, observed, span, left, stop, config)
                    if result is not None:
                        items[mode][group] = (result, span.start - left, span.stop - left, False)
                    if not diagnostics or mode not in ("P0", "P1"):
                        continue
                    local = identity | dict(group=group, variant=mode)
                    intensity = rgb[:, group].sum(axis=1)
                    group_area = area[:, group]
                    row = describe_group(local, blocks[mode == "P1"], candidate, result, status, span,
                                         left, stop, group_area, intensity, settings.length)
                    row.update(p1_native_first=native.start, p1_native_stop=native.stop,
                               p0_shared_first=shared.start, p0_shared_stop=shared.stop)
                    outputs["groups"].append(row)
                    if result is None:
                        continue
                    tag = f"w{wi}_{branch}_{mode}_g{group}"
                    arrays[tag] = np.stack((result.frequency, result.mass))
                    outputs["nuisance"].extend(nuisance_rows(local, candidate[1], {
                        "group_area_pixels": group_area, "group_area_delta_pixels": changes(group_area),
                        "group_rgb_sum": intensity, "group_rgb_change_norm": changes(rgb[:, group]),
                        "whole_frame_rgb_sum": whole,
                    }, result, span, config))
            # Intersect the eligible group population as well as each group's samples.
            common_groups = items["P0_matched"].keys() & items["P1_matched"].keys()
            for mode in ("P0_matched", "P1_matched"):
                items[mode] = {g: items[mode][g] for g in sorted(common_groups)}
            for mode, local_items in items.items():
                for weighting in VARIANTS[branch]:
                    rate, power = aggregate(local_items, stop - left, branch, weighting, exposure, duration)
                    item_id = identity | dict(variant=mode, weighting=weighting)
                    outputs["predictions"].append(item_id | rate)
                    if not diagnostics or power is None or mode not in ("P0", "P1"):
                        continue
                    arrays[f"w{wi}_{branch}_{mode}_{weighting}"] = power[0]
                    for peak in rate["top_bpm"]:
                        mask = np.abs(GRID - peak / 60) <= .1 + 1e-12
                        masses = {g: float(item[0].common[mask].sum()) for g, item in local_items.items()}
                        for group, mass in masses.items():
                            weight = rate["group_weights"][group]
                            outputs["contributions"].append(item_id | dict(
                                group=group, aggregate_peak_bpm=peak, peak_band_mass=mass,
                                group_weight=weight, weighted_peak_band_mass=weight * mass))
                        if weighting != "bounded":
                            continue
                        for first, second in combinations(local_items, 2):
                            first_item, second_item = local_items[first], local_items[second]
                            a = left + max(first_item[1], second_item[1])
                            b = left + min(first_item[2], second_item[2])
                            index = 0 if mode == "P0" else 1
                            x, y = (candidates[g][index]["pos"][1][a:b] for g in (first, second))
                            outputs["dependence"].append(item_id | dict(
                                first_group=first, second_group=second, samples=max(0, b - a),
                                peak_bpm=peak, signed_correlation=correlation(x, y),
                                shared_peak_band_mass=min(masses[first], masses[second])))
    return outputs, arrays
