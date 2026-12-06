"""Run the bounded V2.02 engineering gate and frozen transfer phases."""

import argparse
from contextlib import closing
from hashlib import sha256
from itertools import groupby
import os
from pathlib import Path
import platform
import subprocess
import sys
from time import perf_counter

import cv2
import numpy as np

from src import colour_grouping as grouping
from src.label_storage import iter_label_maps
from src.rgb_extraction import iter_rgb_observations, reduce_rgb
from src.spatial_rgb import RGB_ATOL, SEGMENTATION, extract_frame, partition_overlap
from src.superpixel_segmentation import connected_label_components
from src.video_loader import sequential_video_frames
from v2_01 import (OUTPUTS, PROJECT, REGRESSION, WORKSPACE, digest, project_relative, read_boundary,
                   read_clock, read_json, require, verify, write_json, write_table)


PRIOR = OUTPUTS / "v2_01_colour_grouping"
OUT = OUTPUTS / "v2_02_tracking_free_transfer"
PROMPT = WORKSPACE / "stagesV2/V2_02_tracking_free_transfer.md"
GEOMETRY = (480, 640)
AREA = GEOMETRY[0] * GEOMETRY[1]
BACKEND = "msmf"
CODE = {Path(__file__).resolve(), PROJECT / "v2_01.py", PROMPT}
CODE.update((PROJECT / "src").glob("*.py"))


def git(*args):
    return subprocess.check_output(["git", "-c", f"safe.directory={WORKSPACE.as_posix()}", *args],
                                   cwd=WORKSPACE).decode("utf-8")


def archived_text(path):
    local = path.read_bytes()
    archive = subprocess.check_output(
        ["git", "-c", f"safe.directory={WORKSPACE.as_posix()}", "show", f"HEAD:{project_relative(path)}"],
        cwd=WORKSPACE)
    require(local.replace(b"\r\n", b"\n") == archive.replace(b"\r\n", b"\n"),
            f"Archived metadata altered: {path.name}")
    return sha256(archive).hexdigest()


def check_boundary(paths):
    for path in paths:
        try:
            with path.open("rb"):
                raise AssertionError(f"Data boundary allowed {path.name}")
        except PermissionError:
            pass


def test_log():
    completed = subprocess.run([sys.executable, "-B", *REGRESSION], cwd=PROJECT,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    (OUT / "test_log.txt").write_text(
        f"{Path(sys.executable).name} -B {' '.join(REGRESSION)}\n{completed.stdout}", encoding="utf-8")
    require(completed.returncode == 0, "Regression failed. See test_log.txt")


def stress(config):
    from src.v2_01_synthetic import fixture, run_synthetic

    historical = run_synthetic(OUT)
    frames, clock, plan, _ = fixture("pulse_free_nuisance")
    _, _, traces = grouping.group_traces(frames, clock, 100)
    rates, _, _, _ = grouping.predict_windows([plan], clock[:, 0], traces,
                                                config["candidate"], config["spectral"])
    # Repeat with a coherent chromatic perturbation on every patch. The only
    # driver's frequency is 1.12 Hz and there is no generated physiological pulse.
    time = clock[:, 0]
    bases = np.array([[168., 113., 85.], [159., 107., 81.], [73., 107., 145.], [106., 149., 86.]])
    values = bases[None] + np.sin(2 * np.pi * 1.12 * time[:, None, None]) * np.array([3.5, -.6, 2.6])
    areas = np.array([15., 15., 30., 40.])
    _, _, traces = grouping.group_traces([(rgb, areas) for rgb in values], clock, 100)
    coherent, _, _, _ = grouping.predict_windows([plan], clock[:, 0], traces,
                                                   config["candidate"], config["spectral"])
    rows = [dict(fixture=name, nuisance_bpm=67.2, branch=r["branch"], method=r["method"],
                 weighting=r["weighting"], predicted_bpm=r["predicted_bpm"], reason=r["reason"])
            for name, results in (("background_only", rates), ("all_patches", coherent)) for r in results]
    write_table(OUT / "pulse_free_nuisance.csv", rows)
    return historical | {"additional_planned": len(rows),
                         "additional_false_resolved": sum(r["predicted_bpm"] is not None for r in rows)}


def pair_rows(frame, labels, cached, rows, centres):
    ids, cache_areas, cache_rgb = reduce_rgb(frame, cached)
    observations = sorted(rows, key=lambda row: row["persistent_id"])
    require(np.array_equal(ids, [r["persistent_id"] for r in observations])
            and np.array_equal(cache_areas, [r["area_pixels"] for r in observations]),
            "Stage 4 IDs or region areas differ from persisted map")
    observed = np.array([[r[f"mean_{channel}"] for channel in "rgb"] for r in observations])
    cache_error = float(np.max(np.abs(observed - cache_rgb)))
    require(cache_error <= RGB_ATOL and all(r["observation_valid"] for r in observations),
            "Stage 4 RGB values or validity differ from direct reduction")
    split, components = connected_label_components(cached)
    exact, spatial_overlap, cache_overlap = partition_overlap(labels, split)
    ids_new, areas_new, rgb_new = reduce_rgb(frame, labels)
    _, first = np.unique(labels, return_index=True)
    matched_cache_ids = cached.ravel()[first]
    order = np.searchsorted(ids, matched_cache_ids)
    area_error = int(np.max(np.abs(areas_new - cache_areas[order])))
    rgb_error = float(np.max(np.abs(rgb_new - observed[order])))
    renamed = (len(ids) - 1 - np.searchsorted(ids, cached)) * 17 + 1001
    _, perm_areas, perm_rgb = reduce_rgb(frame, renamed)
    perm_mass_error = perm_rgb_error = mass_error = group_rgb_error = membership_error = 0.
    for branch in grouping.VARIANTS:
        new = grouping.pool(rgb_new, areas_new, centres, branch, AREA)
        old = grouping.pool(observed, cache_areas, centres, branch, AREA)
        perm = grouping.pool(perm_rgb, perm_areas, centres, branch, AREA)
        np.testing.assert_array_equal(old[1], perm[1])
        np.testing.assert_array_equal(old[0], perm[0])
        perm_mass_error = max(perm_mass_error, float(np.max(np.abs(old[1] - perm[1]))))
        ok = np.isfinite(old[0]) & np.isfinite(perm[0])
        perm_rgb_error = max(perm_rgb_error, float(np.max(np.abs(old[0][ok] - perm[0][ok]), initial=0)))
        mass_error = max(mass_error, float(np.max(np.abs(new[1] - old[1]))))
        ok = np.isfinite(new[0]) & np.isfinite(old[0])
        group_rgb_error = max(group_rgb_error, float(np.max(np.abs(new[0][ok] - old[0][ok]), initial=0)))
        if exact and not components["regions_added_by_component_split"]:
            np.testing.assert_array_equal(new[0], old[0])
        if exact and not components["regions_added_by_component_split"] and branch != "G0":
            positive = rgb_new.sum(axis=1) > 0
            delta = grouping.memberships(rgb_new[positive], centres, branch) - grouping.memberships(
                observed[order][positive], centres, branch)
            membership_error = max(membership_error, float(np.max(np.abs(delta), initial=0)))
    return dict(exact_after_component_split=exact, spatial_regions=len(ids_new), cached_regions=len(ids),
                cached_4connected_regions=components["labels_after_component_split"],
                cached_components_added=components["regions_added_by_component_split"],
                spatial_best_pixel_overlap=spatial_overlap, cached_best_pixel_overlap=cache_overlap,
                cache_rgb_replay_max_error=cache_error, region_first_pixel_match_area_max_difference=area_error,
                region_first_pixel_match_rgb_max_difference=rgb_error, group_area_max_difference=mass_error,
                group_rgb_max_difference_on_common_support=group_rgb_error, membership_max_difference=membership_error,
                permuted_group_area_max_difference=perm_mass_error, permuted_group_rgb_max_difference=perm_rgb_error)


def engineering():
    require(git("branch", "--show-current").strip() == "experiment/colour-grouping", "Wrong branch")
    OUT.mkdir(exist_ok=False)
    start = perf_counter()
    test_log()
    stage3 = OUTPUTS / "stage3/stage3_summary.json"
    archived_text(stage3)
    archival = read_json(stage3)
    require(archival["segmentation_config"] == SEGMENTATION, "Archived SLIC settings differ")
    video = WORKSPACE / "vid.avi"
    maps = OUTPUTS / "stage3/label_maps"
    clock_path = OUTPUTS / "stage13_6_verified/prediction/original_recording/clock.npz"
    rgb_path = OUTPUTS / "stage4/rgb_observations.csv.gz"
    manifest = maps / "manifest.json"
    archive_seal, historical_inputs, frozen = (PRIOR / n for n in (
        "prediction_freeze.json", "input_digests.json", "frozen_config.json"))
    archived_text(archive_seal)
    archives = read_json(archive_seal)["files"]
    require(all(archives[p.name] in (archived_text(p), digest(p)) for p in (historical_inputs, frozen)),
            "Frozen V2.01 inputs/configuration failed seal")
    config = read_json(frozen)
    write_json(OUT / "frozen_config.json", config | dict(
        spatial_segmentation=SEGMENTATION, connectivity=4, geometry=list(GEOMETRY),
        backend=BACKEND, grid_anchors_seconds={"primary": 0, "secondary": 1}, rgb_atol=RGB_ATOL))
    synthetic = stress(config)
    fps, frames = archival["fps_metadata"], archival["processed_frames"]
    recorded = read_json(historical_inputs)
    inputs = {path: recorded[project_relative(path)] for path in (clock_path, rgb_path, manifest)}
    verify({manifest: inputs[manifest]})
    clock = read_clock(clock_path, frames, fps)
    later = int(np.searchsorted(clock[:, 0], 20.0))
    selected = set(range(60)) | set(range(later, later + 30))
    require(later >= 60 and max(selected) < len(clock), "Prescribed engineering frames unavailable")
    for entry in read_json(manifest)["chunks"]:
        if entry["first_frame"] <= max(selected):
            chunk = maps / entry["filename"]
            inputs[chunk] = recorded[project_relative(chunk)]
    inputs[video] = archival["integrity"]["video_sha256_before"]
    allowed = set(inputs) | CODE
    probes = [WORKSPACE / "ground_truth.txt", OUTPUTS / "stage14_1e_04/reference_window_diagnostics.csv",
              OUTPUTS / "stage14_1e_04/waveform_reference_targets.csv"]
    records = []
    decode_seconds = extraction_seconds = 0.
    try:
        with read_boundary(allowed, OUT) as (reads, denied):
            check_boundary(probes)
            verify(inputs)
            observations = groupby(iter_rgb_observations(rgb_path), lambda r: r["frame_index"])
            calibration_rgb, calibration_areas = [], []
            extraction_start = perf_counter()
            with closing(sequential_video_frames(video, BACKEND, max_frames=max(selected) + 1,
                                                 expected_timestamps=clock[:, 0])) as source, closing(
                    iter_label_maps(maps)) as archived:
                for index in range(max(selected) + 1):
                    t = perf_counter()
                    frame, info = next(source)
                    decode_seconds += perf_counter() - t
                    map_index, cached, decoder, nominal = next(archived)
                    rgb_index, obs = next(observations)
                    if index not in selected:
                        continue
                    obs = list(obs)
                    require(info["frame_index"] == map_index == rgb_index == index
                            and info["decoder_backend"] == archival["backend"]
                            and info["frame_count_metadata"] == frames and info["fps_metadata"] == fps
                            and frame.shape[:2] == cached.shape == GEOMETRY
                            and (decoder, nominal) == tuple(clock[index])
                            and all((r["decoder_timestamp_seconds"], r["nominal_timestamp_seconds"]) ==
                                    (decoder, nominal) and r["decoder_backend"] == archival["backend"] for r in obs),
                            f"Native provenance mismatch at frame {index}")
                    if index < 60 and decoder < clock[0, 0] + grouping.CALIBRATION_SECONDS:
                        calibration_rgb.extend([r[f"mean_{c}"] for c in "rgb"] for r in obs)
                        calibration_areas.extend(r["area_pixels"] for r in obs)
                    t = perf_counter()
                    labels, areas, rgb, conservation = extract_frame(frame)
                    repeated = index in (0, 59, later)
                    if repeated:
                        for _ in range(2):
                            again = extract_frame(frame)
                            for a, b in zip((labels, areas, rgb), again[:3], strict=True):
                                np.testing.assert_array_equal(a, b)
                    extraction_seconds += perf_counter() - t
                    records.append((index, decoder, nominal, info["decoder_timestamp_seconds"], conservation,
                                    repeated, frame, labels, cached, obs))
            # Retain only bounded evidence. Both extraction and calibration are reference-free.
            calibration_values, calibration_area = np.array(calibration_rgb), np.array(calibration_areas)
            good = calibration_values.sum(axis=1) > 0
            centres = grouping.fit_centres(calibration_values[good], calibration_area[good])
            np.testing.assert_array_equal(centres, grouping.fit_centres(
                calibration_values[good][::-1], calibration_area[good][::-1]))
            rows = [dict(frame_index=i, decoder_seconds=dec, nominal_seconds=nom,
                         decoder_replay_seconds=replay, partition_rgb_conservation_max_error=error,
                         deterministic_repeats=2 if repeated else 0) | pair_rows(frame, labels, cached, obs, centres)
                    for i, dec, nom, replay, error, repeated, frame, labels, cached, obs in records]
            write_table(OUT / "engineering_equivalence.csv", rows)
            verify(inputs)
    finally:
        write_json(OUT / "prediction_access_receipt.json", dict(
            phase="engineering", reads=dict(reads), denied=dict(denied), native_video_allowlist=[project_relative(video)],
            reference_values_accessed=False))
    timing = dict(engineering_elapsed_seconds=perf_counter() - start, decode_seconds=decode_seconds,
                  check_wall_seconds=perf_counter() - extraction_start, extraction_seconds=extraction_seconds,
                  decoded_frames=max(selected) + 1, decoded_without_segmentation=max(selected) + 1 - len(rows),
                  segmented_frames=len(rows), prediction_seconds=None, platform=platform.platform(),
                  processor=platform.processor(), python=sys.version, opencv=cv2.__version__,
                  opencv_threads=cv2.getNumThreads(), openblas_threads=os.environ.get("OPENBLAS_NUM_THREADS"),
                  omp_threads=os.environ.get("OMP_NUM_THREADS"), decoder=archival["backend"])
    write_json(OUT / "timings.json", timing)
    write_json(OUT / "engineering_provenance.json", dict(
        source_commit=git("rev-parse", "HEAD").strip(), command=sys.argv, synthetic=synthetic,
        code={project_relative(p): digest(p) for p in sorted(CODE) if p.is_file()},
        archived_inputs={project_relative(p): digest(p) for p in (stage3, archive_seal, historical_inputs, frozen)},
        inputs={project_relative(p): v for p, v in inputs.items()}, frozen_config_sha256=digest(OUT / "frozen_config.json")))
    require(len(rows) == 90 and all(r["exact_after_component_split"] and not r["cached_components_added"]
                                   and r["region_first_pixel_match_area_max_difference"] == 0
                                   and r["region_first_pixel_match_rgb_max_difference"] <= RGB_ATOL for r in rows),
            "Unexplained spatial partition discrepancy. Transfer must stop.")
    write_json(OUT / "engineering_gate.json", dict(status="passed", frames=len(rows), selected=sorted(selected),
                                                   equivalence_sha256=digest(OUT / "engineering_equivalence.csv")))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("engineering",))
    parser.parse_args()
    engineering()

