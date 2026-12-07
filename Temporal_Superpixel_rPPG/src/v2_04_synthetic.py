"""Predeclared signal-level controls for the three V2.04 selectors."""

from collections import Counter

import numpy as np

from src.candidate_signals import Settings
from src.colour_grouping import group_traces
from src.pulsatility import Config
from src.v2_01_synthetic import AREA, NUISANCE_HZ, PULSE_HZ, fixture
from src.v2_03_synthetic import CHROMATIC_VECTOR, PULSE_VECTOR, SEED, SYNTHETIC_NOISE, SYNTHETIC_PHASE, cases
from src.v2_04_selection import VARIANTS, analyze
from v2_01 import read_table, require, write_json, write_table


HISTORICAL = {
    "distinct_background": (PULSE_HZ, NUISANCE_HZ), "same_colour_dilution": (PULSE_HZ, None),
    "illumination_shift": (PULSE_HZ, NUISANCE_HZ), "pulse_free_nuisance": (None, NUISANCE_HZ),
    "flat_rgb": (None, None), "absent_groups": (None, None),
}
EXTRA = (
    ("low_pulse", .83, None, 0., 0.),
    ("pulse_and_area_at_pulse", 1.5, 1.5, 0., 8.),
    ("low_pulse_weak_area_nuisance", 1., 1.7, .12, 8.),
    ("low_pulse_strong_area_nuisance", 1., 1.7, .55, 8.),
)


def specification():
    fixtures = [dict(suite="v2_01", fixture=f, pulse_hz=p, nuisance_hz=n) for f, (p, n) in HISTORICAL.items()]
    fixtures.extend(dict(suite="v2_03", fixture=f, pulse_hz=p, nuisance_hz=n, nuisance_strength=s)
                    for f, _, _, _, p, n, s in cases())
    fixtures.extend(dict(suite="v2_04", fixture=f, pulse_hz=p, nuisance_hz=n,
                         nuisance_strength=s, area_transfer=a) for f, p, n, s, a in EXTRA)
    return dict(seed=SEED, noise_std=SYNTHETIC_NOISE, nuisance_phase_radians=SYNTHETIC_PHASE,
                pulse_rgb=PULSE_VECTOR.tolist(), nuisance_rgb=CHROMATIC_VECTOR.tolist(), fixtures=fixtures)


def fixtures():
    for name, (pulse, nuisance) in HISTORICAL.items():
        frames, clock, window, _ = fixture(name)
        yield "v2_01", name, frames, clock, window, pulse, nuisance
    for name, frames, clock, window, pulse, nuisance, _ in cases():
        yield "v2_03", name, frames, clock, window, pulse, nuisance
    for name, pulse, nuisance, strength, amplitude in EXTRA:
        _, clock, window, rgb = fixture("flat")
        time = clock[:, 0]
        areas = np.broadcast_to(AREA, (len(time), len(AREA))).copy()
        rgb[:, :2] += np.sin(2 * np.pi * pulse * time)[:, None, None] * PULSE_VECTOR
        rgb += np.random.default_rng(SEED).normal(0, SYNTHETIC_NOISE, rgb.shape)
        if nuisance is not None:
            driver = np.sin(2 * np.pi * nuisance * time + SYNTHETIC_PHASE)
            rgb += strength * driver[:, None, None] * CHROMATIC_VECTOR
            areas[:, 0] += amplitude * driver
            areas[:, 3] -= amplitude * driver
        yield "v2_04", name, list(zip(rgb, areas, strict=True)), clock, window, pulse, nuisance


def synthetic(out, settings):
    from v2_03 import DEFAULT

    archived = {r["fixture"]: r for r in read_table(DEFAULT / "synthetic_predictions.csv")
                if (r["variant"], r["branch"], r["weighting"]) == ("P1", "G2", "bounded")}
    rows, scores = [], []
    for suite, name, frames, clock, window, pulse, nuisance in fixtures():
        _, _, traces = group_traces(frames, clock, 100)
        fps = window["fps"]
        candidate = Settings(**(settings["candidate"] | {"fps": fps}))
        spectral = Config(**(settings["spectral"] | {"fps": fps}))
        variants, candidates, _, _ = next(analyze([window], clock[:, 0], traces["G2"], candidate, spectral))
        if suite == "v2_03":
            original = archived[name]
            control = variants["S0"]
            expected = float(original["predicted_bpm"]) if original["predicted_bpm"] else None
            actual = control["predicted_bpm"]
            require((actual is expected or (None not in (actual, expected) and abs(actual - expected) <= 1e-8))
                    and original["reason"] == control["reason"], f"Historical synthetic S0 mismatch: {name}")
        scores.extend(dict(suite=suite, fixture=name) | row for row in candidates)
        for variant, prediction in variants.items():
            rate = prediction["predicted_bpm"]
            error = abs(rate - 60 * pulse) if pulse is not None and rate is not None else None
            outcome = ("abstained" if rate is None else "false_resolved" if pulse is None else
                       "correct" if error <= 5 else "wrong_resolved")
            rows.append(dict(suite=suite, fixture=name, variant=variant, pulse_bpm=60 * pulse if pulse else None,
                             nuisance_bpm=60 * nuisance if nuisance else None, predicted_bpm=rate,
                             reason=prediction["reason"], outcome=outcome, absolute_error_bpm=error,
                             score_margin=prediction.get("score_margin")))
    write_table(out / "synthetic_predictions.csv", rows)
    write_table(out / "synthetic_candidate_scores.csv", scores)
    totals = {suite: {variant: dict(Counter(r["outcome"] for r in rows
                                           if r["variant"] == variant and
                                           (r["suite"] == suite or suite == "historical" and r["suite"] != "v2_04")))
                      for variant in VARIANTS} for suite in ("historical", "v2_01", "v2_03", "v2_04")}
    write_json(out / "synthetic_summary.json", totals)
    lines = ["# V2.04 synthetic controls", "",
             "Correct means a resolved rate within 5 BPM of the injected pulse. "
             "The historical screen pools the V2.01 and V2.03 fixture suites.", "",
             "| Suite | Variant | Correct | Wrong resolved | Abstained | False resolved |",
             "| --- | --- | ---: | ---: | ---: | ---: |"]
    for suite, variants in totals.items():
        for variant, counts in variants.items():
            counts = [counts.get(outcome, 0) for outcome in ("correct", "wrong_resolved", "abstained", "false_resolved")]
            lines.append(f"| {suite} | {variant} | " + " | ".join(map(str, counts)) + " |")
    lines.extend(["", "- [Per-fixture results](synthetic_predictions.csv)"])
    (out / "synthetic_results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
