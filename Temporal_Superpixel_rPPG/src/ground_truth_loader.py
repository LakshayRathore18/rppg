"""Load UBFC Dataset 2 reference measurements for evaluation inspection only."""

from pathlib import Path

import numpy as np


def _value_counts(values: np.ndarray) -> dict:
    return {"nonfinite": int(np.count_nonzero(~np.isfinite(values))),
            "nan": int(np.count_nonzero(np.isnan(values))),
            "positive_infinity": int(np.count_nonzero(np.isposinf(values))),
            "negative_infinity": int(np.count_nonzero(np.isneginf(values)))}


def load_ground_truth(path: Path) -> tuple[dict, dict]:
    path = Path(path).resolve()
    if not path.is_file():
        raise ValueError(f"Ground-truth file does not exist: {path}")
    rows = path.read_text(encoding="utf-8-sig").splitlines()
    if len(rows) != 3:
        raise ValueError(f"Expected exactly three ground-truth rows (PPG, HR, seconds); found {len(rows)}")
    names = ("ppg", "heart_rate", "timestamps")
    data = {}
    for name, row in zip(names, rows):
        tokens = row.split()
        if not tokens:
            raise ValueError(f"Ground-truth {name} row is empty")
        values = []
        for sample_index, token in enumerate(tokens):
            try:
                values.append(float(token))
            except ValueError as exc:
                raise ValueError(f"Nonnumeric {name} value at sample {sample_index}: {token!r}") from exc
        data[name] = np.asarray(values, dtype=np.float64)
    counts = {name: int(values.size) for name, values in data.items()}
    if len(set(counts.values())) != 1:
        raise ValueError(f"Ground-truth sample counts differ: {counts}; no alignment changes were made")
    times = data["timestamps"]
    if not np.all(np.isfinite(times)):
        raise ValueError(f"Timestamps contain nonfinite values: {_value_counts(times)}")
    if times.size < 2:
        raise ValueError("At least two ground-truth timestamps are required to inspect sampling")
    intervals = np.diff(times)
    if np.any(intervals < 0):
        index = int(np.flatnonzero(intervals < 0)[0])
        raise ValueError(f"Timestamps decrease at samples {index}, {index + 1}; no reordering was performed")
    if times[-1] <= times[0]:
        raise ValueError("Ground-truth timestamps have no positive recording span")
    duplicates = np.flatnonzero(intervals == 0)
    finite_hr = data["heart_rate"][np.isfinite(data["heart_rate"])]
    nonfinite = {name: _value_counts(values) for name, values in data.items()}
    warnings = []
    if duplicates.size:
        warnings.append(
            f"Found {duplicates.size} zero-length timestamp interval(s); timestamps are not strictly increasing. "
            "Duplicate-time samples are retained unchanged. The effective frequency is an average sample-count/span rate."
        )
    if any(count["nonfinite"] for count in nonfinite.values()):
        warnings.append("Nonfinite measurements are reported; statistics use finite HR values only. No samples were filled or filtered.")
    if not np.allclose(intervals, intervals.mean(), rtol=1e-3, atol=1e-6):
        warnings.append("Ground-truth sampling intervals are irregular; mean and median rates differ.")
    metadata = {
        "path": str(path), "format": "UBFC-rPPG Dataset 2: PPG, HR (BPM), timestamps (s)",
        "row_count": len(rows), "sample_counts": counts,
        "timestamp_start_seconds": float(times[0]), "timestamp_end_seconds": float(times[-1]),
        "duration_first_to_last_seconds": float(times[-1] - times[0]),
        "timestamps_strictly_increasing": bool(np.all(intervals > 0)),
        "timestamps_nondecreasing": True,
        "zero_length_interval_count": int(duplicates.size),
        "duplicate_timestamp_pairs": [
            {"sample_indices_zero_based": [int(index), int(index + 1)],
             "timestamp_seconds": float(times[index])} for index in duplicates
        ],
        "sampling_interval_seconds": {"minimum": float(intervals.min()),
                                      "maximum": float(intervals.max()),
                                      "mean": float(intervals.mean()),
                                      "median": float(np.median(intervals)),
                                      "std": float(intervals.std())},
        "effective_sampling_frequency_hz": float(1.0 / intervals.mean()),
        "median_interval_frequency_hz": float(1.0 / np.median(intervals)) if np.median(intervals) > 0 else None,
        "heart_rate_bpm": {"minimum": float(finite_hr.min()) if finite_hr.size else None,
                           "maximum": float(finite_hr.max()) if finite_hr.size else None,
                           "mean": float(finite_hr.mean()) if finite_hr.size else None,
                           "finite_sample_count": int(finite_hr.size)},
        "nonfinite_values": nonfinite,
        "missing_values": "Empty rows and unequal sample counts are rejected. Omitted samples cannot be inferred from whitespace-delimited text.",
        "warnings": warnings,
    }
    return data, metadata


def save_ground_truth_plots(data: dict, output_dir: Path) -> list[str]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    times = data["timestamps"]
    zoom_end = min(float(times[0] + 10.0), float(times[-1]))
    plots = (
        ("ppg", "Ground-truth PPG waveform", "PPG amplitude (dataset units)", "ground_truth_ppg.png", False),
        ("heart_rate", "Ground-truth reference heart rate", "Heart rate (BPM)", "ground_truth_hr.png", False),
        ("ppg", "Ground-truth PPG: first 10 seconds (or available span)", "PPG amplitude (dataset units)", "ground_truth_ppg_10sec.png", True),
    )
    saved = []
    for name, title, ylabel, filename, zoom in plots:
        fig, ax = plt.subplots(figsize=(11, 4), layout="constrained")
        try:
            # Original measurements are plotted directly, without resampling or filtering.
            ax.plot(times, data[name], linewidth=0.9)
            ax.set(title=title, xlabel="Timestamp (s)", ylabel=ylabel)
            ax.set_xlim(float(times[0]), zoom_end if zoom else float(times[-1]))
            ax.grid(alpha=0.25)
            target = output_dir / filename
            fig.savefig(target, dpi=150)
            saved.append(str(target.resolve()))
        finally:
            plt.close(fig)
    return saved
