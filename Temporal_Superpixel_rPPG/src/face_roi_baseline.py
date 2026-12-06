"""Stage 11 Haar worker and reference-free single-ROI signal analysis."""

from collections import Counter
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import cv2
import numpy as np


CASCADE = "haarcascade_frontalface_default.xml"
DETECTOR = dict(scaleFactor=1.1, minNeighbors=5, minSize=(60, 60))
ROI = ((20, 80), (15, 85))
METHODS = ("pos", "chrom")
CLOCK_FIELDS = ("decoder_timestamp_seconds", "nominal_timestamp_seconds")


@contextmanager
def guard_reference(reference, evaluation_dir):
    """Block Python file opens, including gzip and Path.open, during prediction."""
    reference, evaluation_dir = Path(reference).resolve(), Path(evaluation_dir).resolve()
    active = True

    def audit(event, args):
        if active and event == "open" and not isinstance(args[0], int):
            path = Path(args[0].decode() if isinstance(args[0], bytes) else args[0]).resolve()
            if path == reference or path.is_relative_to(evaluation_dir):
                raise PermissionError(f"Stage 11 prediction cannot open reference data: {path}")

    sys.addaudithook(audit)
    try:
        yield
    finally:
        active = False


def roi_observation(frame, detections):
    """Measure the clipped half-open crop on the original uint8 BGR frame."""
    count = len(detections)
    row = dict(detection_count=count, detections=detections, roi_status="no_detection",
               roi_xyxy=None, roi_pixels=0, mean_r=None, mean_g=None, mean_b=None)
    if count != 1:
        if count:
            row["roi_status"] = "multiple_detections"
        return row
    x, y, width, height = detections[0]
    rows, cols = frame.shape[:2]
    # Integer percentages implement exact floor and ceiling at integer boundaries.
    (xf, xc), (yf, yc) = ROI
    left = min(cols, max(0, x + width * xf // 100))
    right = min(cols, max(0, x + (width * xc + 99) // 100))
    top = min(rows, max(0, y + height * yf // 100))
    bottom = min(rows, max(0, y + (height * yc + 99) // 100))
    if min(width, height) <= 0 or right <= left or bottom <= top:
        row["roi_status"] = "invalid_roi"
        return row
    crop = frame[top:bottom, left:right]
    b, g, r = crop.mean(axis=(0, 1), dtype=np.float64)
    row.update(roi_status="valid", roi_xyxy=[left, top, right, bottom],
               roi_pixels=crop.shape[0] * crop.shape[1], mean_r=r, mean_g=g, mean_b=b)
    return row


def worker(cascade_path, height, width):
    """Use one checked frame per request. The worker receives no video or reference path."""
    root = Path(cv2.data.haarcascades).resolve()
    cascade_path = Path(cascade_path).resolve(strict=True)
    if cascade_path != root / CASCADE:
        raise ValueError("Expected the detector environment's installed default cascade")
    classifier = cv2.CascadeClassifier(str(cascade_path))
    if classifier.empty():
        raise ValueError(f"Haar classifier could not load {cascade_path}")
    cv2.setNumThreads(1)
    print(json.dumps(dict(interpreter=sys.executable, python=sys.version.split()[0],
                          opencv=cv2.__version__, numpy=np.__version__, cv2_module=cv2.__file__,
                          xml=str(cascade_path), xml_sha256=hashlib.sha256(cascade_path.read_bytes()).hexdigest(),
                          classifier="cv2.CascadeClassifier", threads=cv2.getNumThreads())), flush=True)
    frame_bytes = height * width * 3
    stream = sys.stdin.buffer
    for index in range(2**63):
        payload = stream.read(frame_bytes)
        if not payload:
            break
        if len(payload) != frame_bytes:
            raise ValueError("Truncated BGR frame received")
        frame = np.frombuffer(payload, dtype=np.uint8).reshape(height, width, 3)
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        boxes = [[int(v) for v in rect] for rect in classifier.detectMultiScale(gray, **DETECTOR)]
        print(json.dumps(dict(index=index, pixel_sha256=hashlib.sha256(payload).hexdigest(), boxes=boxes)), flush=True)


class HaarProcess:
    def __init__(self, python, cascade, height, width):
        self.command = [str(python), "-B", str(Path(__file__).resolve()), str(cascade), str(height), str(width)]
        self.shape = (height, width, 3)

    def __enter__(self):
        self.process = subprocess.Popen(self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        try:
            self.identity = self.read()
        except BaseException:
            self.close()
            raise
        return self

    def read(self):
        line = self.process.stdout.readline()
        if not line:
            raise RuntimeError("Haar worker exited without a complete response")
        return json.loads(line)

    def detect(self, frame, index):
        if frame.dtype != np.uint8 or frame.shape != self.shape:
            raise ValueError("Worker expects native-resolution uint8 BGR")
        payload = frame.tobytes(order="C")
        self.process.stdin.write(payload)
        self.process.stdin.flush()
        row = self.read()
        fingerprint = hashlib.sha256(payload).hexdigest()
        if row["index"] != index or row["pixel_sha256"] != fingerprint:
            raise ValueError(f"Worker frame identity mismatch at index {index}")
        return row["boxes"], fingerprint

    def close(self):
        try:
            self.process.stdin.close()
            return self.process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
            raise
        finally:
            self.process.stdout.close()

    def __exit__(self, exc_type, *_):
        code = self.close()
        if not exc_type and code:
            raise RuntimeError(f"Haar worker exited with status {code}")


def extract_candidates(rows, settings):
    from src.candidate_signals import Extractor, RGB_FIELDS, check_timing

    frames = np.asarray([row["frame_index"] for row in rows])
    rgb = [[row[field] for field in RGB_FIELDS] for row in rows]
    status = [row["roi_status"] for row in rows]
    timing = check_timing({row["frame_index"]: row[CLOCK_FIELDS[0]] for row in rows}, settings.fps)
    _, segments, candidates = Extractor(settings).extract(frames, rgb, status, timing["regular"])
    return segments, candidates, timing


def score_window(window, rows, candidate, config, normalization_floor):
    from src.heart_rate import estimate
    from src.signal_fusion import normalize

    part = slice(window.first_frame, window.stop_frame)
    local = rows[part]
    if ([r["frame_index"] for r in local] != list(range(window.first_frame, window.stop_frame))
            or any(not window.start <= r[t] < window.end for r in local for t in CLOCK_FIELDS)):
        raise ValueError("Incorrect absolute baseline frame or timestamp membership")
    detector_missing = sum(r["roi_status"] != "valid" for r in local)
    invalid = candidate.status[part] != "valid"
    candidate_missing = sum(r["roi_status"] == "valid" and bad
                            for r, bad in zip(local, invalid, strict=True))
    row = dict(expected_samples=window.count, valid_samples=int((~invalid).sum()),
               detector_missing_samples=detector_missing, candidate_missing_samples=candidate_missing,
               candidate_failure_counts=dict(Counter(candidate.status[part][invalid].tolist())),
               estimate_status="algorithmically_unavailable", estimate_reason="",
               normalization_status="not_run", spectrum_attempted=False,
               spectral_status="not_run", confidence_flag="unavailable", peak_hz=None, candidate_bpm=None)
    if invalid.any():
        reasons = []
        if detector_missing:
            reasons.append("detector_roi_unavailable")
        if candidate_missing:
            reasons.append("invalid_candidate_samples")
        row["estimate_reason"] = "|".join(reasons)
        return row, None, None
    waveform, stats, reason = normalize(candidate.values[part], normalization_floor)
    row.update(normalization_status=reason or "valid", normalization_stats=stats)
    if waveform is None:
        row.update(estimate_status="normalization_rejected", estimate_reason=reason)
        return row, None, None
    result, spectrum, _ = estimate(waveform, config)
    row.update(result, spectrum_attempted=True)
    return row, waveform, spectrum


if __name__ == "__main__":
    xml, height, width = sys.argv[1:]
    worker(xml, int(height), int(width))
