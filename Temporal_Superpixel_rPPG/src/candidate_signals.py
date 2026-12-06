"""Gap-aware float64 POS and CHROM extraction from ordered RGB samples."""

from collections import Counter
from dataclasses import dataclass
from time import perf_counter

import numpy as np
from scipy.signal import butter, sosfiltfilt, windows


RGB_FIELDS = ("mean_r", "mean_g", "mean_b")


@dataclass(frozen=True)
class Settings:
    fps: float
    seconds: float = 1.6
    low_hz: float = 0.7
    high_hz: float = 3.5
    order: int = 3
    intensity_floor: float = 1e-8
    projection_floor: float = 1e-10

    @property
    def length(self):
        rounded = int(np.ceil(self.seconds * self.fps))
        return rounded + rounded % 2


def check_timing(frame_times, fps):
    """Check both local intervals and cumulative drift against the video clock."""
    frames = np.array(sorted(frame_times))
    times = np.array([frame_times[frame] for frame in frames], dtype=np.float64)
    if len(times) < 2 or not np.isfinite(times).all():
        raise ValueError("At least two finite video timestamps are required")
    periods = np.diff(times) / np.diff(frames)
    drift = times - times[0] - (frames - frames[0]) / fps
    regular = (
        np.all(periods > 0)
        and np.max(np.abs(periods * fps - 1)) <= 0.02
        and np.max(np.abs(drift)) * fps <= 0.25
    )
    measured_fps = (frames[-1] - frames[0]) / (times[-1] - times[0]) if times[-1] > times[0] else None
    return {
        "regular": bool(regular), "measured_fps": measured_fps,
        "first_to_last_seconds": float(times[-1] - times[0]),
        "max_period_error_fraction": float(np.max(np.abs(periods * fps - 1))),
        "max_drift_seconds": float(np.max(np.abs(drift))),
    }


def runs(frames, usable):
    indices = np.flatnonzero(usable)
    if not len(indices):
        return []
    breaks = np.flatnonzero(np.diff(frames[indices]) != 1) + 1
    return [slice(int(part[0]), int(part[-1]) + 1) for part in np.split(indices, breaks)]


def pos_projection(normalized):
    r, g, b = np.moveaxis(normalized, -1, 0)
    return g - b, -2 * r + g + b


def chrom_projection(normalized):
    r, g, b = np.moveaxis(normalized, -1, 0)
    return 3 * r - 2 * g, 1.5 * r + g - 1.5 * b


@dataclass
class Candidate:
    values: np.ndarray
    count: np.ndarray
    weight: np.ndarray
    status: np.ndarray
    windows: Counter
    rejected_windows: list
    seconds: float = 0.0


class Extractor:
    def __init__(self, settings):
        self.settings = settings
        if settings.length < 3:
            raise ValueError("The processing window requires at least three samples")
        self.sos = butter(settings.order, [settings.low_hz, settings.high_hz],
                          btype="bandpass", fs=settings.fps, output="sos")
        zeros_at_origin = min(np.count_nonzero(self.sos[:, 2] == 0),
                              np.count_nonzero(self.sos[:, 5] == 0))
        self.padlen = int(3 * (2 * len(self.sos) + 1 - zeros_at_origin))
        self.hann = windows.hann(settings.length, sym=True)

    def _run(self, rgb, chrom, out, segment):
        settings = self.settings
        length = settings.length
        start, stop = segment.start, segment.stop
        if stop - start < length:
            out.status[segment] = "run_too_short"
            return

        stride = length // 2 if chrom else 1
        blocks = np.lib.stride_tricks.sliding_window_view(rgb[segment], length, axis=0)
        blocks = blocks[::stride].swapaxes(1, 2)
        starts = np.arange(len(blocks)) * stride + start
        out.status[segment] = "no_valid_window"
        if chrom:
            out.status[starts[-1] + length:stop] = "tail_without_complete_window"
            if length <= self.padlen:
                out.status[start:starts[-1] + length] = "filter_padding"
                out.windows["filter_padding"] += len(starts)
                out.rejected_windows.extend((offset, "filter_padding") for offset in starts)
                return

        means = blocks.mean(axis=1)
        normalizable = (means > settings.intensity_floor).all(axis=1)
        out.windows["near_zero_channel_mean"] += int(np.count_nonzero(~normalizable))
        out.rejected_windows.extend((offset, "near_zero_channel_mean") for offset in starts[~normalizable])
        normalized = blocks[normalizable] / means[normalizable, None, :]
        starts = starts[normalizable]
        if not len(starts):
            return

        if chrom:
            projected = np.stack(chrom_projection(normalized))
            try:
                first, second = sosfiltfilt(self.sos, projected, axis=-1, padlen=self.padlen)
            except ValueError:
                out.windows["filter_failure"] += len(starts)
                out.rejected_windows.extend((offset, "filter_failure") for offset in starts)
                return
        else:
            first, second = pos_projection(normalized)
        spread_first = first.std(axis=1, ddof=0)
        spread_second = second.std(axis=1, ddof=0)
        usable = ((spread_first > settings.projection_floor) &
                  (spread_second > settings.projection_floor) &
                  np.isfinite(spread_first) & np.isfinite(spread_second))
        out.windows["degenerate_projection"] += int(np.count_nonzero(~usable))
        out.rejected_windows.extend((offset, "degenerate_projection") for offset in starts[~usable])
        alpha = spread_first[usable] / spread_second[usable]
        if chrom:
            pulse = first[usable] - alpha[:, None] * second[usable]
            weight = self.hann
        else:
            pulse = first[usable] + alpha[:, None] * second[usable]
            pulse -= pulse.mean(axis=1, keepdims=True)
            weight = np.ones(length)

        nonflat = np.isfinite(pulse).all(axis=1) & (pulse.std(axis=1) > settings.projection_floor)
        out.windows["degenerate_candidate"] += int(np.count_nonzero(~nonflat))
        out.rejected_windows.extend((offset, "degenerate_candidate") for offset in starts[usable][~nonflat])
        out.windows["usable"] += int(np.count_nonzero(nonflat))
        positive = weight > 0
        for offset, values in zip(starts[usable][nonflat], pulse[nonflat], strict=True):
            target = slice(offset, offset + length)
            status = out.status[target]
            status[~positive & (out.weight[target] == 0)] = "zero_hann_weight"
            out.values[target] += values * weight
            out.weight[target] += weight
            out.count[target] += positive

    def extract(self, frames, rgb, status, regular=True):
        rgb = np.asarray(rgb, dtype=np.float64)
        status = np.asarray(status, dtype="<U40")
        valid_input = status == "valid"
        valid_rgb = np.isfinite(rgb).all(axis=1) & ((rgb >= 0) & (rgb <= 255)).all(axis=1)
        status[valid_input & ~valid_rgb] = "rgb_out_of_range_or_nonfinite"
        segments = runs(frames, status == "valid")
        results = {}
        for method in ("pos", "chrom"):
            out = Candidate(np.zeros(len(frames)), np.zeros(len(frames), dtype=int),
                            np.zeros(len(frames)), status.copy(), Counter(), [])
            started = perf_counter()
            if regular:
                for segment in segments:
                    self._run(rgb, method == "chrom", out, segment)
            else:
                out.status[out.status == "valid"] = "irregular_timing"
            valid = out.weight > 0
            out.status[valid] = "valid"
            out.values[~valid] = np.nan
            out.seconds = perf_counter() - started
            results[method] = out
        return status, segments, results
