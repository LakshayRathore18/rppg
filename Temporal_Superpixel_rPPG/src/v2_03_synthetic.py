"""Deterministic V2.03 synthetic signal cases."""

import numpy as np

from src.candidate_signals import Settings
from src.colour_grouping import group_traces, predict_windows
from src.pulsatility import Config
from src.v2_01_synthetic import AREA, fixture, run_synthetic
from src.v2_03_pos import analyze
from v2_01 import require, write_table


SEED = 703
PULSE_VECTOR = np.array([.17, .75, -.18])
CHROMATIC_VECTOR = np.array([3.5, -.6, 2.6])
SYNTHETIC_PHASE = .37
SYNTHETIC_NOISE = .015


def cases():
    frames, clock, window, rgb = fixture("flat")
    time = clock[:, 0]
    nuisance = np.sin(2 * np.pi * 1.12 * time)
    all_patches = rgb + nuisance[:, None, None] * CHROMATIC_VECTOR
    background = fixture("pulse_free_nuisance")[0]
    yield "v2_02_background_only", background, clock, window, None, 1.12, 1.
    yield "v2_02_coherent", [(v, AREA) for v in all_patches], clock, window, None, 1.12, 1.
    yield "constant", frames, clock, window, None, None, 0.
    yield "missing", [frame if i % 60 else (frame[0][:0], frame[1][:0])
                      for i, frame in enumerate(frames)], clock, window, None, None, 0.
    for name, pulse_hz, nuisance_hz, strength in [
        ("clean", 1.5, None, 0.), ("achromatic_brightness", None, 1.25, .12),
        ("near_harmonic", 1.25, 2.47, .5), ("changing_mixture", 2., 1.12, .5),
        *((f"factorial_{p:g}_{n:g}_{s:g}", p, n, s)
          for p in (1., 1.5, 2.) for n in (.85, 2.65) for s in (.06, .7)),
    ]:
        values = rgb.copy()
        areas = np.broadcast_to(AREA, (len(time), len(AREA))).copy()
        if pulse_hz is not None:
            values[:, :2] += np.sin(2 * np.pi * pulse_hz * time)[:, None, None] * PULSE_VECTOR
            values += np.random.default_rng(SEED).normal(0, SYNTHETIC_NOISE, values.shape)
        if nuisance_hz is not None:
            driver = np.sin(2 * np.pi * nuisance_hz * time + SYNTHETIC_PHASE)
            if name == "achromatic_brightness":
                values *= 1 + strength * driver[:, None, None]
            else:
                values += strength * driver[:, None, None] * CHROMATIC_VECTOR
            if name == "changing_mixture":
                areas[:, 0] += 8 * driver
                areas[:, 3] -= 8 * driver
        yield (name, list(zip(values, areas, strict=True)), clock, window, pulse_hz, nuisance_hz, strength)


def synthetic(output, settings):
    historical = run_synthetic(output)
    (output / "synthetic_results.md").rename(output / "historical_synthetic_results.md")
    results, legacy = [], []
    for name, frames, clock, window, pulse, nuisance, strength in cases():
        _, _, traces = group_traces(frames, clock, 100)
        candidate = Settings(**(settings["candidate"] | {"fps": window["fps"]}))
        config = Config(**(settings["spectral"] | {"fps": window["fps"]}))
        rows = analyze([window], clock[:, 0], traces, candidate, config, diagnostics=False)[0]["predictions"]
        if name.startswith("v2_02"):
            frozen, _, _, _ = predict_windows([window], clock[:, 0], traces,
                                               settings["candidate"], settings["spectral"])
            legacy.extend(dict(fixture=name, **{f: r[f] for f in ("method", "branch", "weighting", "predicted_bpm",
                                                                  "reason")}) for r in frozen)
        for row in rows:
            if row["variant"] not in ("P0", "P1", "P1_native"):
                continue
            rate = row["predicted_bpm"]
            error = abs(rate - 60 * pulse) if rate is not None and pulse is not None else None
            results.append(dict(
                fixture=name, pulse_bpm=60 * pulse if pulse is not None else None,
                nuisance_bpm=60 * nuisance if nuisance is not None else None, nuisance_strength=strength,
                branch=row["branch"], weighting=row["weighting"], variant=row["variant"],
                predicted_bpm=rate, reason=row["reason"], absolute_error_bpm=error,
                within_5_bpm=error <= 5 if error is not None else None,
                false_resolved=pulse is None and rate is not None))
    false = [r for r in legacy if r["predicted_bpm"] is not None]
    require(len(false) == 4 and all(r["fixture"] == "v2_02_coherent" and r["branch"] == "G2"
                                   and abs(r["predicted_bpm"] - 67.8) < 1e-8 for r in false),
            "Historical coherent nuisance outcomes failed replication")
    write_table(output / "synthetic_predictions.csv", results)
    write_table(output / "v2_02_synthetic_replay.csv", legacy)
    lines = ["# V2.03 synthetic results", "",
             "Deterministic 30 Hz RGB patches. Pulse and nuisance rates and amplitudes are specified in",
             "the fixture export. No physiological reference is used.", "",
             "| Fixture | Pulse BPM | Nuisance BPM | P0 G2 bounded | P1 G2 bounded |",
             "| --- | ---: | ---: | ---: | ---: |"]
    main = {(r["fixture"], r["variant"]): r for r in results
            if (r["branch"], r["weighting"]) == ("G2", "bounded")}
    def result_cell(row):
        bpm = row["predicted_bpm"]
        if bpm is None:
            return row["reason"]
        return f"{bpm:.1f}" + (" (false resolved)" if row["false_resolved"] else "")
    for name in dict.fromkeys(r["fixture"] for r in results):
        p0, p1 = main[name, "P0"], main[name, "P1"]
        lines.append(f"| {name} | {p0['pulse_bpm'] or '—'} | {p0['nuisance_bpm'] or '—'} "
                     f"| {result_cell(p0)} | {result_cell(p1)} |")
    lines.extend(["", "The unchanged V2.01 fixtures and V2.02 coherent nuisance replay are linked below.", "",
                  "- [Historical fixtures](historical_synthetic_results.md)",
                  "- [V2.02 fixture replay](v2_02_synthetic_replay.csv)",
                  "- [All V2.03 variant outcomes](synthetic_predictions.csv)"])
    (output / "synthetic_results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return historical | {"stress_cases": len(main) // 3, "reproduced_coherent_false_resolved": len(false)}
