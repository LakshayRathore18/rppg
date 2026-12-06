"""Decode the whole, unmodified video and save representative full frames."""

from pathlib import Path
import sys

import cv2
import numpy as np


def _open_video(path: Path, backend: str = "auto"):
    if not path.is_file():
        raise ValueError(f"Video file does not exist: {path}")
    # The installed FFmpeg backend fails on this uncompressed AVI on Windows.
    # Media Foundation decodes it without changing the source or its resolution.
    backends = {"auto": cv2.CAP_MSMF if sys.platform == "win32" else cv2.CAP_ANY,
                "any": cv2.CAP_ANY, "msmf": cv2.CAP_MSMF, "ffmpeg": cv2.CAP_FFMPEG}
    if backend not in backends:
        raise ValueError(f"Unsupported video backend: {backend}")
    capture = cv2.VideoCapture(str(path), backends[backend])
    if not capture.isOpened():
        capture.release()
        raise ValueError(f"OpenCV could not open video with backend {backend}: {path}")
    return capture


def inspect_video(path: Path, output_dir: Path, backend: str = "auto") -> dict:
    """Count decoded frames, inspect timing, then save up to five exact indices.

    Two sequential passes avoid relying on AVI frame-count metadata or imprecise
    random seeking. Only a single full-resolution frame is held at a time.
    """
    path = Path(path).resolve()
    capture = _open_video(path, backend)
    warnings = []
    reported_times = []
    frame_spec = None
    try:
        fps = float(capture.get(cv2.CAP_PROP_FPS))
        if not np.isfinite(fps) or fps <= 0:
            raise ValueError(f"Video FPS must be finite and positive; received {fps}")
        raw_count = float(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        reported_count = int(raw_count) if np.isfinite(raw_count) and raw_count > 0 else None
        metadata_width = float(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
        metadata_height = float(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
        backend_name = capture.getBackendName()
        while True:
            ok, frame = capture.read()
            if not ok:
                break
            if frame is None or frame.size == 0:
                raise ValueError(f"Empty decoded frame at index {len(reported_times)}")
            spec = (frame.shape, str(frame.dtype))
            if frame_spec is None:
                frame_spec = spec
            elif spec != frame_spec:
                raise ValueError(f"Frame shape or dtype changed at index {len(reported_times)}")
            reported_times.append(float(capture.get(cv2.CAP_PROP_POS_MSEC)) / 1000.0)
    finally:
        capture.release()
    count = len(reported_times)
    if count == 0:
        raise ValueError(f"Video contains no readable frames: {path}")
    shape, dtype = frame_spec
    height, width = shape[:2]
    channels = shape[2] if len(shape) == 3 else 1
    if channels != 3:
        raise ValueError(f"Expected a decoded three-channel BGR video; found {channels} channels")
    if reported_count != count:
        warnings.append(f"Metadata frame count {reported_count} differs from decoded count {count}.")
    if metadata_width != width or metadata_height != height:
        warnings.append("Metadata dimensions differ from decoded frame dimensions.")
    warnings.append(
        "OpenCV read termination does not distinguish normal EOF from a decoder failure; "
        "decoded count is the number of successful reads."
    )
    nominal_times = np.arange(count, dtype=float) / fps
    raw_times = np.asarray(reported_times)
    usable_times = bool(np.all(np.isfinite(raw_times)) and np.all(raw_times >= 0)
                        and (count == 1 or np.all(np.diff(raw_times) > 0)))
    if usable_times:
        timestamps = raw_times
        timestamp_source = "OpenCV CAP_PROP_POS_MSEC after each successful read"
        warnings.append(
            "Decoder-reported timestamps may be derived from container FPS. "
            "They do not establish acquisition timing or a shared ground-truth clock."
        )
    else:
        timestamps = nominal_times
        timestamp_source = "nominal frame_index / metadata FPS"
        warnings.append(
            "Decoder timestamps are missing, nonfinite, negative, or not strictly increasing; "
            "nominal timestamps cannot reveal actual acquisition jitter or dropped frames."
        )
    intervals = np.diff(timestamps)
    indices = np.linspace(0, count - 1, min(5, count), dtype=int).tolist()
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    saved = []
    capture = _open_video(path, backend)
    try:
        selected = set(indices)
        for index in range(indices[-1] + 1):
            ok, frame = capture.read()
            if not ok or frame is None:
                raise ValueError(f"Video stopped at frame {index} during representative-frame pass")
            if index in selected:
                target = output_dir / f"frame_{len(saved) + 1:02d}.png"
                # imwrite expects BGR, exactly the channel order returned by read().
                if not cv2.imwrite(str(target), frame):
                    raise OSError(f"Could not save frame: {target}")
                saved.append({"path": str(target.resolve()), "frame_index": index,
                              "timestamp_seconds": float(timestamps[index])})
    finally:
        capture.release()
    return {
        "path": str(path), "decoder_backend": backend_name,
        "width": width, "height": height, "fps_metadata": fps,
        "width_metadata": metadata_width if np.isfinite(metadata_width) else None,
        "height_metadata": metadata_height if np.isfinite(metadata_height) else None,
        "frame_count_metadata": reported_count, "frame_count_decoded": count,
        "estimated_duration_seconds": count / fps,
        "nominal_first_to_last_span_seconds": (count - 1) / fps,
        "frame_dtype": dtype, "colour_channels": channels,
        "decoded_channel_order": "BGR", "timestamp_source": timestamp_source,
        "decoder_timestamps_usable": usable_times,
        "decoder_timestamps_seconds": [float(t) if np.isfinite(t) else None for t in raw_times],
        "timestamps_seconds": timestamps.tolist(),
        "first_to_last_timestamp_span_seconds": float(timestamps[-1] - timestamps[0]),
        "timestamp_interval_seconds": {
            "minimum": float(intervals.min()) if intervals.size else None,
            "maximum": float(intervals.max()) if intervals.size else None,
            "mean": float(intervals.mean()) if intervals.size else None,
        },
        "representative_frames": saved, "warnings": warnings,
    }


def frame_for_matplotlib(frame_bgr: np.ndarray) -> np.ndarray:
    """Use this conversion if displaying a decoded frame with plt.imshow()."""
    return cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)


def sampled_video_frames(path: Path, indices: list[int], backend: str = "auto"):
    """Yield selected original frames in one sequential pass for spatial tests.

    The caller must exhaust or close this generator to release the capture.
    Timestamps are preserved separately from their nominal index/FPS values.
    """
    if (not indices or any(isinstance(index, bool) or not isinstance(index, int) or index < 0
                           for index in indices) or indices != sorted(set(indices))):
        raise ValueError("Sample indices must be unique, sorted, nonnegative integers")
    capture = _open_video(Path(path).resolve(), backend)
    try:
        fps = float(capture.get(cv2.CAP_PROP_FPS))
        if not np.isfinite(fps) or fps <= 0:
            raise ValueError("Video FPS must be finite and positive")
        backend_name = capture.getBackendName()
        selected = set(indices)
        for index in range(indices[-1] + 1):
            ok, frame = capture.read()
            if not ok or frame is None or frame.size == 0:
                raise ValueError(f"Video unreadable at requested sampling pass index {index}")
            if index in selected:
                timestamp = float(capture.get(cv2.CAP_PROP_POS_MSEC)) / 1000.0
                usable = bool(np.isfinite(timestamp) and timestamp >= 0)
                yield frame, {
                    "frame_index": index, "fps_metadata": fps, "decoder_backend": backend_name,
                    "timestamp_seconds": timestamp if usable else index / fps,
                    "decoder_timestamp_seconds": timestamp if np.isfinite(timestamp) else None,
                    "nominal_timestamp_seconds": index / fps,
                    "timestamp_source": "OpenCV CAP_PROP_POS_MSEC" if usable else "nominal index/FPS fallback",
                }
    finally:
        capture.release()


def sequential_video_frames(path: Path, backend: str = "auto", max_frames=None,
                            expected_count=None, expected_timestamps=None):
    """Stream consecutive frames with strict read/count/decoder-timeline checks.

    A caller stopping early must close the generator. No source frame is resized
    or modified. Unlike the inspection fallback, this tracking iterator requires
    finite, strictly increasing raw decoder timestamps to preserve the timeline.
    """
    if max_frames is not None and (isinstance(max_frames, bool) or not isinstance(max_frames, int) or max_frames < 1):
        raise ValueError("max_frames must be a positive integer or None")
    capture = _open_video(Path(path).resolve(), backend)
    try:
        fps = float(capture.get(cv2.CAP_PROP_FPS))
        reported = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        if not np.isfinite(fps) or fps <= 0:
            raise ValueError("Video FPS must be finite and positive")
        shape = None
        previous_time = None
        index = 0
        while max_frames is None or index < max_frames:
            ok, frame = capture.read()
            if not ok:
                if expected_count is not None and index != expected_count:
                    raise ValueError(f"Read failed after {index} frames; expected {expected_count}; no frame was skipped")
                break
            if frame is None or frame.size == 0 or frame.dtype != np.uint8 or frame.ndim != 3 or frame.shape[2] != 3:
                raise ValueError(f"Invalid decoded frame {index}")
            if shape is None:
                shape = frame.shape
            elif shape != frame.shape:
                raise ValueError(f"Frame shape changed at {index}")
            timestamp = float(capture.get(cv2.CAP_PROP_POS_MSEC)) / 1000.0
            if not np.isfinite(timestamp) or timestamp < 0 or (previous_time is not None and timestamp <= previous_time):
                raise ValueError(f"Invalid or unordered raw decoder timestamp at frame {index}: {timestamp}")
            if expected_timestamps is not None and (index >= len(expected_timestamps)
                    or not np.isclose(timestamp, expected_timestamps[index], atol=1e-6, rtol=0)):
                raise ValueError(f"Raw decoder timestamp differs from Stage 1 at frame {index}")
            if expected_count is not None and index >= expected_count:
                raise ValueError("Decoded more frames than the verified Stage 1 count")
            yield frame, {"frame_index": index, "decoder_timestamp_seconds": timestamp,
                          "nominal_timestamp_seconds": index / fps, "fps_metadata": fps,
                          "frame_count_metadata": reported, "decoder_backend": capture.getBackendName()}
            previous_time = timestamp
            index += 1
        if index == 0:
            raise ValueError("Video contains no readable frames")
        if max_frames is not None and index < max_frames and (expected_count is None or index < expected_count):
            raise ValueError(f"Video ended before requested {max_frames}-frame prefix")
    finally:
        capture.release()
