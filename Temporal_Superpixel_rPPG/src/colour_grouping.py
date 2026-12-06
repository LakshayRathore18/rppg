"""Fixed global chromaticity groups and the historical T20 spectral adapter."""

from itertools import groupby

import numpy as np

from src.candidate_signals import Extractor, Settings, check_timing
from src.pulsatility import Config
from src.rgb_extraction import iter_rgb_observations
from src.tracklet_spectra import (
    GRID, MIN_IDS, MIN_OBSERVED, anchors, combine, describe_support, extract,
    intervals, pool_anchor, shared_interior, spectrum,
)


CALIBRATION_SECONDS = 2.0
CENTRE_COUNT = 8
FIT_ITERATIONS = 50
FIT_TOLERANCE = 1e-8
SIGMA = 0.025
MIN_FRAME_AREA = 0.99
MIN_GROUP_AREA = 0.005
VARIANTS = {"G0": ("single",), "G1": ("equal", "bounded"), "G2": ("equal", "bounded")}
METHODS = ("pos", "chrom")
WINDOW_KEY = ("recording", "grid", "window_index", "start_seconds", "end_seconds",
              "first_frame", "last_frame")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sorted_rows(rgb, area):
    order = np.lexsort((area, rgb[:, 2], rgb[:, 1], rgb[:, 0]))
    return rgb[order], area[order]


def distance(q, centres):
    return np.sum((q[:, None] - centres[None, :]) ** 2, axis=2)


def fit_centres(rgb, area):
    rgb, area = sorted_rows(rgb, area)
    if not len(rgb):
        return np.empty((0, 3))
    q = rgb / rgb.sum(axis=1, keepdims=True)
    q, area = sorted_rows(q, area)
    centres = np.average(q, axis=0, weights=area)[None, :]
    while len(centres) < CENTRE_COUNT:
        nearest = distance(q, centres).min(axis=1)
        farthest = np.argmax(nearest)
        if nearest[farthest] == 0:
            break
        centres = np.vstack((centres, q[farthest]))
    for _ in range(FIT_ITERATIONS):
        assigned = np.argmin(distance(q, centres), axis=1)
        mass = np.bincount(assigned, weights=area, minlength=len(centres))
        occupied = mass > 0
        means = np.column_stack([np.bincount(assigned, weights=area * c, minlength=len(centres))
                                for c in q.T])[occupied] / mass[occupied, None]
        displacement = np.linalg.norm(centres[occupied] - means, axis=1).max()
        centres = np.unique(means, axis=0)
        if occupied.all() and len(centres) == len(means) and displacement <= FIT_TOLERANCE:
            break
    # A centre can lose its final members on the last Lloyd update.
    while len(centres):
        occupied = np.unique(np.argmin(distance(q, centres), axis=1))
        if len(occupied) == len(centres):
            break
        centres = centres[occupied]
    return centres


def memberships(rgb, centres, branch):
    if branch == "G0":
        return np.ones((len(rgb), 1))
    distances = distance(rgb / rgb.sum(axis=1, keepdims=True), centres)
    if branch == "G1":
        return np.eye(len(centres))[distances.argmin(axis=1)]
    shifted = distances - distances.min(axis=1, keepdims=True)
    weights = np.exp(-shifted / (2 * SIGMA ** 2))
    return weights / weights.sum(axis=1, keepdims=True)


def pool(rgb, area, centres, branch, frame_area):
    rgb, area = sorted_rows(rgb, area)
    valid_area = area.sum()
    if branch != "G0":
        positive = rgb.sum(axis=1) > 0
        rgb, area = rgb[positive], area[positive]
    n_groups = 1 if branch == "G0" else len(centres)
    mass = np.zeros(n_groups)
    effective = np.zeros(n_groups)
    trace = np.full((n_groups, 3), np.nan)
    excluded = valid_area - area.sum()
    if len(rgb) and n_groups:
        weights = area[:, None] * memberships(rgb, centres, branch)
        mass = weights.sum(axis=0)
        squared = (weights ** 2).sum(axis=0)
        np.divide(mass ** 2, squared, out=effective, where=squared > 0)
        supported = mass >= MIN_GROUP_AREA * frame_area
        if valid_area >= MIN_FRAME_AREA * frame_area and (branch == "G0" or n_groups >= 2):
            trace[supported] = (weights[:, supported].T @ rgb) / mass[supported, None]
    return trace, mass, effective, valid_area / frame_area, excluded


def verify_clock(clock, fps, frames):
    require(clock.shape == (frames, 2) and np.isfinite(clock).all(), "Incomplete native clock")
    require(np.allclose(clock[:, 1], np.arange(frames) / fps, rtol=0, atol=1e-9),
            "Nominal clock disagrees with FPS/frame index")
    require(check_timing(dict(enumerate(clock[:, 0])), fps)["regular"], "Irregular decoder clock")


def read_frames(path, clock, frame_area, maps):
    frames = []
    observed = groupby(iter_rgb_observations(path), lambda row: row["frame_index"])
    for index, labels, decoder, nominal in maps:
        require(index == len(frames) and index < len(clock) and (decoder, nominal) == tuple(clock[index]),
                f"Label map index or clock mismatch at {index}")
        frame, rows = next(observed, (None, ()))
        require(frame == index, f"Missing or noncontiguous RGB frame {index}")
        local_ids, areas_by_id, rgb, area = set(), {}, [], []
        for row in rows:
            local, pid, pixels = (row[k] for k in ("local_id", "persistent_id", "area_pixels"))
            times = tuple(row[k] for k in ("decoder_timestamp_seconds", "nominal_timestamp_seconds"))
            require(local >= 0 and pid >= 0 and local not in local_ids and pid not in areas_by_id
                    and times == tuple(clock[index]) and pixels > 0, f"Invalid RGB row at frame {index}")
            local_ids.add(local)
            areas_by_id[pid] = pixels
            values = np.array([row[f"mean_{channel}"] for channel in "rgb"])
            if row["observation_valid"]:
                require(np.isfinite(values).all() and np.all((0 <= values) & (values <= 255)),
                        f"Invalid observed RGB at frame {index}")
                rgb.append(values)
                area.append(pixels)
        counts = np.bincount(labels.ravel())
        require(labels.size == frame_area and sum(areas_by_id.values()) == frame_area and
                areas_by_id == {int(pid): int(counts[pid]) for pid in np.flatnonzero(counts)},
                f"RGB cache does not match native label partition at frame {index}")
        frames.append((np.asarray(rgb, dtype=np.float64).reshape(-1, 3), np.asarray(area, dtype=np.float64)))
    require(len(frames) == len(clock) and next(observed, None) is None, "RGB/map/clock length mismatch")
    return frames


def group_traces(frames, clock, frame_area):
    count = int(np.searchsorted(clock[:, 0], clock[0, 0] + CALIBRATION_SECONDS))
    rgb = np.concatenate([item[0] for item in frames[:count]])
    area = np.concatenate([item[1] for item in frames[:count]])
    usable = rgb.sum(axis=1) > 0
    centres = fit_centres(rgb[usable], area[usable])
    traces = {}
    for branch in VARIANTS:
        pooled = [pool(rgb, area, centres, branch, frame_area) for rgb, area in frames]
        traces[branch] = tuple(np.asarray(column) for column in zip(*pooled, strict=True))
    return centres, count, traces


def predict_windows(windows, clock, traces, candidate_config, spectral_config):
    fps = windows[0]["fps"]
    extractor = Extractor(Settings(**(candidate_config | {"fps": fps})))
    config = Config(**(spectral_config | {"fps": fps}))
    require(extractor.settings.seconds == 1.6 and
            (extractor.settings.low_hz, extractor.settings.high_hz) ==
            (config.low_hz, config.high_hz) == (0.7, 3.5), "Historical T20 filter/config incompatibility")
    predictions, features, spectra, pulse = [], [], {"grid_hz": GRID}, {}
    for branch, (rgb, *_support) in traces.items():
        candidates = [extract(extractor, np.arange(len(clock)), values, config)
                      for values in np.moveaxis(rgb, 1, 0)]
        for group, trace in enumerate(candidates):
            for method in METHODS:
                pulse[f"{branch}_{group}_{method}"] = trace[method][1]
        for wi, window in enumerate(windows):
            start, end = (window[k] for k in ("start_seconds", "end_seconds"))
            duration, offset, left, stop = next(anchors(clock, start))
            require((duration, offset, end - start, left, stop - 1) ==
                    (20, 0, 20, window["first_frame"], window["last_frame"]),
                    f"T20 clock/membership incompatible with frozen window: {window}")
            count = stop - left
            exposure = intervals(clock, left, stop, start, end)
            items = {method: {} for method in METHODS}
            for group, trace in enumerate(candidates):
                # Historical T20 admits complete RGB on the full anchor, then requires an
                # 80% shared contiguous interior after postfilter and edge trimming.
                observed = np.isfinite(rgb[left:stop, group]).all(axis=1)
                interior, supported = shared_interior(trace, left, stop, int(np.ceil(MIN_OBSERVED * count)))
                for method in METHODS:
                    status, result = ("incomplete_anchor_rgb", None)
                    if observed.all():
                        status, result = ("insufficient_shared_interior", None)
                        if supported:
                            status, result = spectrum(trace[method][1][interior], config)
                    detail = dict(observed_samples=int(observed.sum()),
                                  support_first=interior.start, support_stop=interior.stop,
                                  spectrum_status=status, spectrum_key=None)
                    if result is not None:
                        tag = f"w{wi}_{branch}_{method}_g{group}"
                        spectra[tag] = np.stack((result.frequency, result.mass))
                        spectra[tag + "_common"] = result.common
                        detail.update(result.peak, spectrum_key=tag, native_spacing_bpm=result.spacing * 60,
                                      concentration=result.concentration, band_power=result.band_power)
                        items[method][group] = (result, interior.start - left, interior.stop - left, False)
                    features.append(window | dict(branch=branch, method=method, group=group)
                                    | describe_support(trace[method], left, stop, interior) | detail)
            for method, spectra_by_group in items.items():
                for weighting in VARIANTS[branch]:
                    minimum = 1 if branch == "G0" else MIN_IDS
                    pooled = pool_anchor(spectra_by_group, count, weighting, min_ids=minimum)
                    result, power, _ = combine({0: pooled} if pooled is not None else {}, exposure, end - start)
                    tag = None
                    if power is None and pooled is None:
                        result["reason"] = ("no_eligible_spectrum" if branch == "G0"
                                            else "fewer_than_two_eligible_groups")
                    if power is not None:
                        tag = f"w{wi}_{branch}_{method}_{weighting}_aggregate"
                        spectra[tag] = power[0]
                    if "distinct_ids" in result:
                        result["contributing_groups"] = result.pop("distinct_ids")
                        result["effective_groups"] = result.pop("effective_ids")
                    predictions.append(window | dict(branch=branch, method=method, weighting=weighting,
                                                     duration=duration, eligible_groups=len(spectra_by_group),
                                                     common_spacing_bpm=0.6, spectrum_key=tag,
                                                     group_weights=pooled["weights"] if pooled else {}) | result)
    return predictions, features, spectra, pulse

