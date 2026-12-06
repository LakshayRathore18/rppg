"""Reference-free arithmetic stress fixtures with known generated frequencies."""

import numpy as np

from src.colour_grouping import group_traces, memberships, pool, predict_windows


PULSE_HZ = 1.83
NUISANCE_HZ = 1.12
AREA = np.array([15., 15., 30., 40.])


def fixture(case):
    fps = 30.
    time = np.arange(900) / fps
    base = np.array([[168., 113., 85.], [159., 107., 81.], [73., 107., 145.], [106., 149., 86.]])
    values = np.broadcast_to(base, (len(time), *base.shape)).copy()
    pulse = np.sin(2 * np.pi * PULSE_HZ * time)
    nuisance = np.sin(2 * np.pi * NUISANCE_HZ * time)
    pulse_rgb = np.array([.17, .75, -.18])
    if case == "same_colour_dilution":
        values[:, 1] = base[0]
        # Keep one pulse-bearing patch against a same-colour static patch.
        values[:, 0] += pulse[:, None] * pulse_rgb
    elif case in ("distinct_background", "illumination_shift"):
        values[:, :2] += pulse[:, None, None] * pulse_rgb
    if case in ("distinct_background", "pulse_free_nuisance", "illumination_shift"):
        values[:, 2:] += nuisance[:, None, None] * np.array([3.5, -.6, 2.6])
    if case == "illumination_shift":
        values *= 1 + .13 * np.sin(2 * np.pi * .25 * time[:, None, None])
        values[:, :2, 1] += 5 * (time >= 12)[:, None]
    areas = np.broadcast_to(AREA, (len(time), len(AREA))).copy()
    if case == "absent_groups":
        values[90:] = base[0]
        areas[90:, 1:] = 0
        areas[90:, 0] = 100
    clock = np.column_stack((time, time))
    window = dict(recording="synthetic", grid="primary", window_index=0, start_seconds=0.,
                  end_seconds=20., first_frame=0, last_frame=599, fps=fps)
    frames = [(rgb[area > 0], area[area > 0]) for rgb, area in zip(values, areas, strict=True)]
    return frames, clock, window, values


def amplitude(values, time):
    good = np.isfinite(values) & (time < 10)
    if good.sum() < 3:
        return None
    phase = 2 * np.pi * PULSE_HZ * time[good]
    design = np.column_stack((np.ones(good.sum()), np.sin(phase), np.cos(phase)))
    return float(np.linalg.norm(np.linalg.lstsq(design, values[good], rcond=None)[0][1:]))


def modulation_diagnostics(values, clock, centres):
    """Compare moving memberships with weights fixed to fixture baseline colour."""
    baseline = values[0]
    group = int(np.argmax(memberships(baseline[:1], centres, "G2")[0]))
    time = clock[:, 0]
    rows = []
    for branch in ("G1", "G2"):
        fixed = AREA[:, None] * memberships(baseline, centres, branch)
        weights = np.array([memberships(rgb, centres, branch) for rgb in values])
        dynamic = np.array([pool(rgb, AREA, centres, branch, 100)[0][group, 1] for rgb in values])
        fixed_green = values[:, :, 1] @ fixed[:, group] / fixed[:, group].sum() if fixed[:, group].sum() else None
        changes = np.abs(np.diff(weights, axis=0))
        rows.append((branch, float(changes.max()), int(np.count_nonzero(changes.max(axis=(1, 2)) > 1e-8)),
                     amplitude(weights[:, 0, group], time), amplitude(dynamic, time),
                     amplitude(fixed_green, time) if fixed_green is not None else None))
    return rows


def fmt(value):
    return f"{value:.4f}" if value is not None else "—"


def run_synthetic(output):
    cases = ("distinct_background", "same_colour_dilution", "illumination_shift",
             "pulse_free_nuisance", "flat_rgb", "absent_groups")
    lines = ["# V2.01 synthetic stress results", "",
             "The pulse fixture uses 109.8 BPM. The distinct-colour background nuisance uses 67.2 BPM. "
             "Candidate proximity uses ±5 BPM and the three native interior spectral peaks. "
             "Flat and absent-group cases test abstention. The regression log separately records arithmetic invariants.", "",
             "| Fixture | Variant | Weight | Method | Rate (BPM) | Eligible groups | Candidate within 5, top 1 / top 3 | Outcome |",
             "|---|---|---|---|---:|---:|---:|---|"]
    diagnostic = []
    false_rates = []
    for case in cases:
        frames, clock, window, values = fixture(case)
        centres, _, traces = group_traces(frames, clock, 100)
        predictions, features, _, _ = predict_windows([window], clock[:, 0], traces, {}, {})
        known = case in cases[:3]
        for prediction in predictions:
            branch, method, weight, rate = (prediction[k] for k in ("branch", "method", "weighting", "predicted_bpm"))
            candidates = [r.get("top_bpm", []) for r in features if (r["branch"], r["method"]) == (branch, method)]
            near = [sum(any(abs(bpm - 60 * PULSE_HZ) <= 5 for bpm in peaks[:count]) for peaks in candidates)
                    for count in (1, 3)]
            proximity = f"{near[0]} / {near[1]}" if known else "—"
            if rate is None:
                outcome = prediction["reason"]
            elif not known:
                outcome = "false resolved"
                false_rates.append((case, branch, weight, method, rate))
            else:
                outcome = "pulse within 5" if abs(rate - 60 * PULSE_HZ) <= 5 else "off target"
            lines.append(f"| {case} | {branch} | {weight} | {method} | {fmt(rate)} | "
                         f"{prediction['eligible_groups']} | {proximity} | {outcome} |")
        if case in ("same_colour_dilution", "illumination_shift"):
            for branch, jump, changes, wobble, dynamic, fixed in modulation_diagnostics(values, clock, centres):
                diagnostic.append((case, branch, jump, changes, wobble, dynamic, fixed))
    lines.extend(["", "## Membership transitions and green-channel pulse amplitude", "",
                  "The fixture uses the input patch's matched prototype. The diagnostic compares changing membership "
                  "with membership fixed to the first synthetic frame, using the same RGB. "
                  "Amplitude is fitted at the known pulse frequency over the first 10 s. "
                  "The illumination shift occurs at 12 s, and frame-to-frame changes use the complete sequence.", "",
                  "| Fixture | Variant | Max weight jump | Frames with a weight change | Pulse-frequency membership amplitude | Pooled green amplitude | Fixed-weight green amplitude | Input patch green amplitude |",
                  "|---|---|---:|---:|---:|---:|---:|---:|"])
    lines.extend(f"| {case} | {branch} | {fmt(jump)} | {count} | {fmt(wobble)} | {fmt(dynamic)} | {fmt(fixed)} | 0.7500 |"
                 for case, branch, jump, count, wobble, dynamic, fixed in diagnostic)
    lines.extend(["", f"Pulse-free fixtures resolved {len(false_rates)} / 30 planned rows. "
                  "A resolved nuisance frequency is a scientific failure case.", ""])
    (output / "synthetic_results.md").write_text("\n".join(lines), encoding="utf-8")
    return {"fixtures": len(cases), "pulse_free_planned": 30, "pulse_free_false_resolved": len(false_rates)}

