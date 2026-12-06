"""Synthetic spectral and end-to-end saved-table checks for Stage 6."""

import argparse
import csv
from dataclasses import replace
import gzip
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

import stage6
from src.label_storage import sha256_file
from src.pulsatility import Config, Window, eligibility, features, geometry_concentration, peer_agreement, plan_windows
from src.rgb_extraction import OBSERVATION_FIELDS
from test_rgb_extraction import align, fixture


class PulsatilityTests(unittest.TestCase):
    def setUp(self):
        self.config = Config(30.)
        self.time = np.arange(600) / self.config.fps

    def score(self, values, config=None):
        return features(values, len(values) // 2, config or self.config)[0]

    def sine(self, frequency):
        return np.sin(2 * np.pi * frequency * self.time)

    def test_tone_vs_seeded_noise_and_resolution(self):
        tone = self.score(self.sine(1.25) + .02 * self.time)
        noise = self.score(np.random.default_rng(183).normal(size=len(self.time)))
        self.assertLessEqual(abs(tone["candidate_frequency_hz"] - 1.25), tone["frequency_spacing_hz"])
        self.assertGreater(tone["peak_concentration"], noise["peak_concentration"])
        self.assertGreater(tone["periodicity_correlation"], .98)
        self.assertEqual(tone["first_half_resolution_hz"], .10)
        self.assertLessEqual(tone["half_frequency_difference_hz"], .10 + 1e-12)
        for result in (tone, noise):
            for key in ("peak_concentration", "normalized_spectral_entropy"):
                self.assertTrue(0 <= result[key] <= 1)
            self.assertTrue(np.isfinite(result["local_ratio_db"]))

    def test_nonphysiological_frequency_and_edge(self):
        out_of_band = self.score(np.cos(2 * np.pi * 8 * (self.time + 1 / 60)))
        self.assertIsNone(out_of_band["candidate_frequency_hz"])
        boundary = self.score(self.sine(3.5))
        self.assertEqual(boundary["spectral_status"], "unresolved_band_edge")
        self.assertIsNone(boundary["peak_concentration"])

    def test_motion_artifact_can_score_high(self):
        motion = self.sine(1.50)
        score = self.score(motion)
        concentration, status = geometry_concentration(40 * motion + 600, score["candidate_frequency_hz"], self.config)
        self.assertEqual(status, "valid")
        self.assertGreater(concentration, .95)
        self.assertGreater(score["peak_concentration"], .95)
        self.assertFalse(any("physiological" in key or "quality_class" in key for key in score))
        self.assertEqual(geometry_concentration(np.ones(600), 1.5, self.config),
                         (None, "constant_or_degenerate"))

    def test_harmonic_ambiguity_and_ratio_floor(self):
        score = self.score(self.sine(2.5) + .7 * self.sine(1.25))
        self.assertTrue(score["harmonic_ambiguous"])
        self.assertAlmostEqual(score["candidate_frequency_hz"], 2.5)
        self.assertAlmostEqual(score["harmonic_competitor_hz"], 1.25)
        saturated = self.score(self.sine(1.25), replace(self.config, peak_radius_hz=5.))
        self.assertEqual(saturated["peak_concentration"], 1.)
        self.assertEqual(saturated["ratio_status"], "residual_floor")
        self.assertAlmostEqual(saturated["local_ratio_db"], 120.)

    def test_constant_nonfinite_and_degenerate(self):
        for signal, reason in ((np.ones(600), "constant_or_degenerate"),
                               (self.time, "constant_or_degenerate"),
                               (np.full(600, np.nan), "nonfinite_samples"),
                               (np.full(600, np.inf), "nonfinite_samples")):
            score = self.score(signal)
            self.assertEqual(score["spectral_status"], reason)
            self.assertIsNone(score["local_ratio_db"])
            self.assertEqual(score["ratio_status"], "unavailable")

    def test_expected_indices_missing_frames_and_method_specific_eligibility(self):
        window = Window(0, 0, 20, 0, 600)
        frames = np.arange(600)
        valid = np.ones(600, dtype=bool)
        chrom = valid.copy()
        chrom[77] = False
        _, decisions = eligibility(frames, {"pos": valid, "chrom": chrom}, window)
        self.assertTrue(decisions["pos"]["eligible"])
        self.assertFalse(decisions["chrom"]["eligible"])
        self.assertEqual(decisions["chrom"]["exclusion_reasons"], "invalid_candidate_samples")
        _, decisions = eligibility(np.delete(frames, 77), {"pos": valid[:-1]}, window)
        self.assertEqual(decisions["pos"]["exclusion_reasons"], "missing_internal_frames")
        for bad in ([0, 1, 1], [0, 2, 1]):
            with self.assertRaisesRegex(ValueError, "unique and increasing"):
                eligibility(np.array(bad), {"pos": valid[:3]}, window)

    def test_half_open_clock_and_incomplete_trailing(self):
        frames = np.arange(1201)
        time = frames / 30
        windows, dropped, timing = plan_windows(frames, time, time, self.config)
        self.assertEqual([(w.first_frame, w.stop_frame) for w in windows], [(0, 600), (300, 900), (600, 1200)])
        self.assertEqual(dropped[0]["reason"], "incomplete_timeline")
        self.assertAlmostEqual(timing["nominal"]["measured_fps"], 30)
        with self.assertRaisesRegex(ValueError, "contiguous"):
            plan_windows(frames[1:], time[1:], time[1:], self.config)
        time[15] += .01
        with self.assertRaisesRegex(ValueError, "Irregular decoder"):
            plan_windows(frames, time, frames / 30, self.config)

    def test_peer_exclusion_and_unavailable(self):
        agreement = peer_agreement({1: 1.25, 2: 1.35, 3: 2.1, 4: None}, .1)
        self.assertEqual(agreement[1], (1, 2, .5))
        self.assertEqual(agreement[3], (0, 2, 0.))
        self.assertEqual(agreement[4], (None, 3, None))
        self.assertEqual(peer_agreement({1: 1.25}, .1)[1], (None, 0, None))

    def test_saved_table_synthetic_smoke(self):
        source = ("stage4", "synthetic_cpu", "full_region")
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            rgb = root / "synthetic_rgb.csv.gz"
            candidate = root / "discovered_candidate_name.csv.gz"
            stage4 = root / "stage4.json"
            stage5 = root / "stage5.json"
            output = root / "run"
            with (gzip.open(rgb, "wt", encoding="utf-8", newline="") as rgb_file,
                  gzip.open(candidate, "wt", encoding="utf-8", newline="") as candidate_file):
                rgb_writer = csv.DictWriter(rgb_file, OBSERVATION_FIELDS)
                candidate_writer = csv.DictWriter(candidate_file, sorted(stage6.REQUIRED))
                rgb_writer.writeheader()
                candidate_writer.writeheader()
                for frame in range(201):
                    for item in align(fixture(frame, .75)):
                        rgb_writer.writerow(item)
                        row = {key: item[key] for key in (*stage6.COPIED, "frame_index", "persistent_id")}
                        row.update(dict(zip(stage6.SOURCE, source, strict=True)), input_status="valid")
                        for method in stage6.METHODS:
                            valid = method == "pos" or bool(frame)
                            row[f"{method}_valid"] = valid
                            row[f"{method}_status"] = "valid" if valid else "zero_hann_weight"
                            row[f"{method}_value"] = np.sin(2 * np.pi * 1.25 * frame / 10) if valid else None
                        candidate_writer.writerow(row)
            stage4.write_text(json.dumps({"status": "complete_video", "schema": {"format": "temporal-superpixel-rgb-v1"},
                                          "frames": 201, "fps_metadata": 10., "first_decoder_seconds": 0.,
                                          "last_decoder_seconds": 20.}), encoding="utf-8")
            stage5.write_text(json.dumps({"configuration": {"fps": 10.}, "output_inventory": [candidate.name],
                                          "streams": {"/".join(source): {"frames": 201, "counts": {
                                              "observations": 402, "ids": 2, "pos_usable_samples": 402,
                                              "chrom_usable_samples": 400, "joint_usable_samples": 400}}},
                                          "input_sha256": {path.as_posix(): sha256_file(path) for path in (stage4, rgb)}}),
                              encoding="utf-8")
            args = argparse.Namespace(stage4_summary=stage4, stage5_summary=stage5, rgb_input=None, output=output,
                                      window_seconds=20., stride_seconds=10., low_hz=.7, high_hz=3.5,
                                      peak_radius_hz=.10, peer_radius_hz=.10, test_results=None)
            with patch.dict(stage6.PROBES, {7: "Made-up display label"}, clear=True):
                manifest = stage6.run(args)
            self.assertEqual(manifest["feature_rows"], 2)
            self.assertTrue(all(sha256_file(path) == digest for path, digest in manifest["input_sha256"].items()))
            self.assertTrue(all(sha256_file(output / path) == digest
                                for path, digest in manifest["output_sha256"].items()))
            with gzip.open(output / "pulsatility_features.csv.gz", "rt", encoding="utf-8", newline="") as stream:
                scored = list(csv.DictReader(stream))
            self.assertEqual({row["method"] for row in scored}, {"pos"})
            self.assertTrue(all(abs(float(row["candidate_frequency_hz"]) - 1.25) <= .05
                                and row["paired_eligible"] == "False" and "label" not in row for row in scored))
            self.assertEqual(scored[0]["native_matching_peers"], "1")
            self.assertEqual(scored[0]["paired_resolved_peers"], "")
            with self.assertRaises(FileExistsError):
                stage6.run(args)


if __name__ == "__main__":
    unittest.main()
