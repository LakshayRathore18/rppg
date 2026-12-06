"""Preregister, predict and evaluate Stage 13.2 in separate processes."""

import argparse
from collections import Counter, defaultdict
import csv
from dataclasses import asdict, dataclass
import gzip
import json
from math import fsum
from pathlib import Path
import subprocess
import sys
from time import perf_counter

import numpy as np

from src.heart_rate import FUSION_ABSTENTIONS, TIMES, estimate, validate_window
from src.label_storage import sha256_file
from src.pulsatility import Config, plan_windows
from src.region_selection import SelectionConfig, score, select
from src.selection_v2 import EvidenceConfig, candidate_evidence, common_mode, variants
from src.signal_fusion import FusionConfig, fuse


ROOT = Path(__file__).resolve().parent
OUT = ROOT / "outputs"
PILOT = OUT / "stage12/12b_20261203/recording_02"
PRED = PILOT / "prediction_01"
METHODS = ("pos", "chrom")
VARIANTS = ("V1", "V2-A", "V2-B")
CONTEXT = ("recording", "grid", "method", "window_index")
OLD_KEY = ("window_index", "method")
SOURCE = ("source", "run", "stream")
BOUNDS = ("start_seconds", "end_seconds", "first_frame", "last_frame")


@dataclass(frozen=True)
class Recording:
    name: str
    source: tuple
    fps: float
    grid_anchors: dict
    candidate_file: Path
    rgb_file: Path
    clock_file: Path

    @property
    def original(self):
        return self.name == "original_recording"

    def grid_files(self, grid):
        selection = OUT / "stage7" if self.original else PRED / grid
        fusion = OUT / "stage8" if self.original else selection
        return dict(
            features=selection / ("region_quality_scores.csv" if self.original else "pulsatility_features.csv"),
            eligibility=OUT / "stage6/window_eligibility.csv" if self.original else selection / "region_eligibility.csv.gz",
            decisions=selection / ("window_selection_summary.csv" if self.original else "selection_decisions.csv"),
            selected=selection / "selected_regions.csv",
            fusion=fusion / "fusion_window_summary.csv",
            waves=fusion / "fused_window_signals.csv.gz",
        )


RECORDINGS = (
    Recording("original_recording", ("stage4", "original_cpu_stage3", "full_region"), 29.609362,
              {"primary": 0.}, OUT / "stage5/candidate_signals.csv.gz",
              OUT / "stage4/rgb_observations.csv.gz", OUT / "stage8/fused_timeline.csv"),
    Recording("recording_02", ("stage12b", "recording_02", "full_region"), 29.91989,
              {"primary": 0., "secondary": 1.}, PRED / "superpixel_candidate_samples.csv.gz",
              PILOT / "extraction_01/rgb.csv.gz", PILOT / "extraction_01/frame_provenance.csv"),
)


def require(condition, context):
    if not condition:
        raise ValueError(str(context))


def key(row, fields=CONTEXT):
    return tuple(row[field] for field in fields)


def index(records, fields=CONTEXT):
    lookup = {}
    for row in records:
        identity = key(row, fields)
        require(identity not in lookup, ("duplicate key", identity))
        lookup[identity] = row
    return lookup


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def raw_rows(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def scalar(value):
    if value == "":
        return None
    if value in ("True", "False"):
        return value == "True"
    try:
        return int(value)
    except ValueError:
        try:
            return float(value)
        except ValueError:
            return value


def typed(row):
    return {k: scalar(v) for k, v in row.items()}


def rows(path, **filters):
    return (typed(row) for row in raw_rows(path) if all(row[field] == value for field, value in filters.items()))


def packed(value):
    return json.dumps(value, separators=(",", ":")) if isinstance(value, (list, tuple, dict)) else value


def write_csv(path, records, fields=()):
    if not fields:
        fields = list(dict.fromkeys(k for row in records for k in row))
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "wt", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fields, extrasaction="raise")
        writer.writeheader()
        writer.writerows({k: packed(v) for k, v in row.items()} for row in records)


def paths_for_prediction():
    paths = {OUT / f"stage{stage}/{file}" for stage, file in (
        (7, "stage7_config.json"), (8, "stage8_config.json"), (9, "stage9_config.json"),
        (9, "heart_rate_windows.csv"))}
    paths.update(PRED / name for name in ("stage12_config.json", "prediction_freeze.json", "stage12_protocol.json"))
    for recording in RECORDINGS:
        paths.update([recording.candidate_file, recording.rgb_file, recording.clock_file])
        for grid in recording.grid_anchors:
            paths.update(recording.grid_files(grid).values())
    return paths


def source_files():
    return [ROOT / "stage13_2.py", ROOT / "src/stage13_2_evaluate.py", ROOT / "src/selection_v2.py",
            ROOT / "tests/test_selection_v2.py", ROOT / "src/heart_rate.py", ROOT / "src/pulsatility.py",
            ROOT / "src/region_selection.py", ROOT / "src/signal_fusion.py", ROOT / "src/label_storage.py",
            ROOT / "src/evaluation.py", ROOT.parent / "stages/stage_13_2_v2_selection_prompt.md"]


def relative(path):
    return path.relative_to(ROOT.parent).as_posix()


def hashes(paths):
    return {relative(p): sha256_file(p) for p in sorted(paths)}


def verify(hashes_by_path):
    for name, digest in hashes_by_path.items():
        require(sha256_file(ROOT.parent / name) == digest, ("hash mismatch", name))


def prior_paths():
    for stage in (1, 2, 3, "3_1", "3_2", 4, 5, 6, 7, 8, 9, 10, 11, "11_amended", "11_amended_smoke", "13_1"):
        yield from (path for path in (OUT / f"stage{stage}").rglob("*") if path.is_file())
    for folder in (PILOT, OUT / "stage12/12a_20261203"):
        yield from (path for path in folder.rglob("*") if path.is_file())
    yield from (p for p in ROOT.glob("*.py") if p.name != "stage13_2.py")
    yield from (p for p in (ROOT / "src").rglob("*.py")
                if p.name not in {"selection_v2.py", "stage13_2_evaluate.py"})


def prior_metadata():
    result = {}
    for path in prior_paths():
        stat = path.stat()
        result[relative(path)] = [stat.st_size, stat.st_mtime_ns]
    return result


def prediction_boundary(directory, allowed_paths):
    """Restrict opens under the workspace and prevent child-process bypasses."""
    workspace = ROOT.parent
    allowed = {path.resolve() for path in allowed_paths}
    accessed = set()
    blocked = []

    def guard(event, args):
        if event in ("subprocess.Popen", "os.system", "socket.connect"):
            raise PermissionError(f"Prediction cannot use {event}")
        if event != "open" or isinstance(args[0], int):
            return
        path = Path(args[0]).resolve()
        if not path.is_relative_to(workspace):
            return
        if path.is_relative_to(directory):
            require("reference_informed" not in path.relative_to(directory).parts, "reference output is sealed")
            return
        mode = args[1] or ""
        flags = args[2] or 0
        if path not in allowed or any(flag in mode for flag in "wax+") or flags & 3:
            blocked.append(relative(path))
            raise PermissionError(f"Prediction input is not allowlisted: {path}")
        accessed.add(relative(path))

    sys.addaudithook(guard)
    return accessed, blocked


def frozen_config():
    original_sel = read_json(OUT / "stage7/stage7_config.json")
    original_fusion = read_json(OUT / "stage8/stage8_config.json")
    original_hr = read_json(OUT / "stage9/stage9_config.json")
    pilot = read_json(PRED / "stage12_config.json")
    protocol = read_json(PRED / "stage12_protocol.json")
    require(original_sel["selector"] == pilot["selection"]
            and original_fusion["fusion"] == pilot["fusion"]
            and original_sel["stage6_configuration"] == original_hr["spectral_config"]
            and protocol["grid_anchors"] == RECORDINGS[1].grid_anchors, "frozen stage settings changed")
    require(pilot["spectral"] == original_hr["spectral_config"], "unexpected spectral configuration difference")
    return dict(stage="13.2", variants=list(VARIANTS), evidence=asdict(EvidenceConfig()),
                ordinary_selector=original_sel["selector"], fusion=original_fusion["fusion"],
                spectral=original_hr["spectral_config"],
                grid_anchors={r.name: r.grid_anchors for r in RECORDINGS},
                recording_fps={r.name: r.fps for r in RECORDINGS},
                estimator_tie_rtol=original_hr["dominant_power_tie_rtol"],
                common_mode_std_floor=original_hr["spectral_config"]["std_floor"],
                amendments=[
                    "Use the inherited Stage 6 detrended scale floor for degenerate common mode.",
                    "For unsupported B groups, ordinary sum-Q is a conservative upper bound. Abstain if "
                    "the bound could change the leader or trigger either unchanged competitor veto.",
                    "During prediction replay pilot V1 HR from the saved superpixel-only waveforms. Verify "
                    "against stored pilot superpixel estimates after freeze to avoid the mixed face/superpixel table.",
                    "Spatial coordinates and exact pixels are opened only in retrospective evaluation.",
                    "The first execution stopped before any prediction freeze or evaluation when the adapter "
                    "queried the abstention map for a valid fusion status. Route validated waveforms directly "
                    "to Stage 9 and limit the abstention map to missing primary traces. No scoring rule changed.",
                    "The descriptive pilot face rows omit first and last frame indices. Verify their "
                    "frozen grid, absolute time bounds, expected length, and shared reference target. "
                    "Read their method from the frozen face pipeline label and use frame bounds as an "
                    "extra check where the baseline archive supplies them.",
                    "The cache-only dry run finished all grids while that evaluator schema amendment "
                    "was pending. The code hash check stopped the freeze, and the final run preregistered "
                    "the amended evaluator before starting prediction again.",
                    "A subsequent prediction freeze succeeded. Its retrospective adapter stopped while "
                    "joining the pilot face rows because they omit the method column as well. The final "
                    "run preregistered pipeline-label parsing and used a separate output directory. "
                    "The selector and downstream settings stayed fixed.",
                ])


def prepare(directory):
    directory.mkdir(parents=True)
    phase = perf_counter()
    suites = [
        ("synthetic_results.txt", ["-p", "test_selection_v2.py"]),
        ("regression_results.txt", []),
    ]
    for name, pattern in suites:
        with (directory / name).open("w", encoding="utf-8") as log:
            subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-v", *pattern],
                           cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=True)
    config = frozen_config()
    write_json(directory / "stage13_2_config.json", config)
    write_json(directory / "prior_artifact_metadata.json", prior_metadata())
    # This isolated preparation process hashes prior derived artifacts as
    # opaque bytes. Their contents are outside the prediction allowlist.
    write_json(directory / "prior_artifact_hashes.json", hashes(set(prior_paths())))
    inputs = hashes(paths_for_prediction())
    historical = read_json(PRED / "prediction_freeze.json")["files"]
    for path, digest in historical.items():
        name = relative(PRED / path)
        if name in inputs:
            require(inputs[name] == digest, ("historical pilot hash mismatch", path))
    manifest = dict(input_sha256=inputs, code_sha256=hashes(source_files()),
                    prerequisite_sha256=hashes(directory / name for name in
                        ("stage13_2_config.json", "synthetic_results.txt", "regression_results.txt",
                         "prior_artifact_metadata.json", "prior_artifact_hashes.json")),
                    preparation_seconds=perf_counter() - phase,
                    prediction_input_policy="Exact workspace allowlist and read-only prior artifacts")
    write_json(directory / "preregistration.json", manifest)
    print(f"Preregistered {len(inputs)} exact prediction inputs after synthetic and regression tests", flush=True)


def clock_data(recording):
    filters = {"method": "pos", "population": "native"} if recording.original else {}
    clock = {}
    for row in rows(recording.clock_file, **filters):
        frame = row["frame_index"]
        require(frame == len(clock), ("nonsequential frame clock", recording.name, frame))
        clock[frame] = key(row, TIMES)
        if not recording.original:
            require(row["fps_metadata"] == recording.fps, ("FPS provenance", frame))
    return clock, np.asarray(list(clock.values()))


def read_cache(recording, eligible_ids, clock):
    positions = {pid: i for i, pid in enumerate(sorted(eligible_ids))}
    count = len(clock)
    shape = len(positions), count
    rgb = np.full((*shape, 3), np.nan)
    signals = np.full((*shape, 2), np.nan)
    seen_rgb = np.zeros(shape, dtype=bool)
    seen_signals = np.zeros(shape, dtype=bool)
    for path, array, seen in ((recording.rgb_file, rgb, seen_rgb),
                              (recording.candidate_file, signals, seen_signals)):
        is_rgb = path == recording.rgb_file
        for row in raw_rows(path):
            pid = int(row["persistent_id"])
            if pid not in positions or (recording.original and not is_rgb and row["stream"] != "full_region"):
                continue
            frame = int(row["frame_index"])
            point = positions[pid], frame
            require(frame in clock and not seen[point] and tuple(float(row[field]) for field in TIMES) == clock[frame],
                    ("cached ID/frame/clock join", relative(path), pid, frame))
            seen[point] = True
            if is_rgb:
                if row["observation_valid"] == "True":
                    array[point] = [float(row[f"mean_{ch}"]) if row[f"mean_{ch}"] else np.nan for ch in "rgb"]
                continue
            if recording.original:
                require(key(row, SOURCE) == recording.source, ("candidate stream", pid, frame))
            for i, method in enumerate(METHODS):
                field = method + ("_value" if recording.original else "")
                if row[field] and (not recording.original or row[f"{method}_valid"] == "True"):
                    array[*point, i] = float(row[field])
    return positions, rgb, signals


def context(recording, grid, w, method):
    return dict(recording=recording.name, grid=grid, method=method, window_index=w.index,
                start_seconds=w.start, end_seconds=w.end, first_frame=w.first_frame, last_frame=w.stop_frame - 1,
                expected_samples=w.count)


def window_contract(row, w, clock):
    expected = (w.start, w.end, w.first_frame, w.stop_frame - 1, w.count,
                *clock[w.first_frame], *clock[w.stop_frame - 1])
    observed = tuple(row[k] for k in ("start_seconds", "end_seconds", "expected_first_frame",
                                     "expected_last_frame", "expected_samples",
                                     "expected_first_decoder_seconds", "expected_first_nominal_seconds",
                                     "expected_last_decoder_seconds", "expected_last_nominal_seconds"))
    return expected == observed


def load_grid(recording, grid, clock, times, spectral, exclusions):
    files = recording.grid_files(grid)
    windows, omitted, _ = plan_windows(np.arange(len(clock)), *times.T, spectral,
                                        anchor_seconds=recording.grid_anchors[grid])
    by_index = {w.index: w for w in windows}
    features = index(rows(files["features"], **({"population": "native"} if recording.original else {})),
                     (*OLD_KEY, "persistent_id"))
    eligibility, eligible_keys = set(), set()
    expected = {i: dict(window_index=i, start_seconds=w.start, end_seconds=w.end,
                        expected_first_frame=w.first_frame, expected_last_frame=w.stop_frame-1,
                        expected_samples=w.count,
                        expected_first_decoder_seconds=clock[w.first_frame][0],
                        expected_last_decoder_seconds=clock[w.stop_frame-1][0],
                        expected_first_nominal_seconds=clock[w.first_frame][1],
                        expected_last_nominal_seconds=clock[w.stop_frame-1][1])
                for i, w in by_index.items()}
    for row in raw_rows(files["eligibility"]):
        identity = int(row["window_index"]), row["method"], int(row["persistent_id"])
        w, method, pid = identity
        require(identity not in eligibility and method in METHODS and key(row, SOURCE) == recording.source
                and all(float(row[k]) == value for k, value in expected[w].items()),
                ("frozen eligibility join", recording.name, grid, identity))
        eligibility.add(identity)
        if row["eligible"] == "True":
            eligible_keys.add(identity)
            require(int(row["candidate_valid_rows"]) == by_index[w].count, ("valid samples in eligibility", identity))
        else:
            exclusions.writerow(context(recording, grid, by_index[w], method) | dict(
                persistent_id=pid, reasons=row["exclusion_reasons"], valid_samples=row["candidate_valid_rows"],
                invalid_samples=row["candidate_invalid_rows"], missing_samples=row["missing_rows"]))
    require(features.keys() == eligible_keys, ("mismatched feature and eligibility keys", recording.name, grid))
    for meta in features.values():
        require(key(meta, SOURCE) == recording.source and window_contract(meta, by_index[meta["window_index"]], clock),
                ("frozen candidate feature key", meta))
    per_window = defaultdict(list)
    for identity, row in sorted(features.items()):
        per_window[identity[:2]].append(row)
    decisions = index(rows(files["decisions"], population="native"), OLD_KEY)
    fusion = index(rows(files["fusion"], population="native"), OLD_KEY)
    expected_window_keys = {(w.index, method) for w in windows for method in METHODS}
    require(decisions.keys() == fusion.keys() == expected_window_keys, ("frozen native plan", recording.name, grid))
    picks = index(rows(files["selected"], population="native"), (*OLD_KEY, "persistent_id"))
    waves = defaultdict(list)
    for row in rows(files["waves"], population="native"):
        identity = key(row, OLD_KEY)
        require(key(row, SOURCE) == recording.source and
                key(row, BOUNDS[:2]) == key(fusion[identity], BOUNDS[:2]), ("frozen wave source", identity))
        row["reason"] = row["reason"] or ""
        waves[identity].append(row)
    require(waves.keys() == expected_window_keys, ("frozen wave grid", recording.name, grid))
    return windows, omitted, per_window, decisions, fusion, picks, waves, {k[2] for k in eligible_keys}


def compress_fusion(context_row, window, selected, inputs, decision, clock, spectral, fusion_config,
                    config, frozen=None):
    phase_rows = [dict(persistent_id=pid, quality_q=quality, suggested_weight=weight,
                       values=inputs[pid], input_reason="")
                  for pid, (quality, weight, _) in selected.items()]
    stats, per_region, _, _, waves, _ = fuse(phase_rows, window.count, fusion_config)
    if not selected:
        stats.update(fusion_status="selection_rejected" if decision["availability"] == "available"
                     else "algorithmically_unavailable", fusion_reason=decision["reason"])
    signals = []
    for i, frame in enumerate(range(window.first_frame, window.stop_frame)):
        signals.append(context_row | dict(frame_index=frame, **dict(zip(TIMES, clock[frame], strict=True)),
                            valid=stats["fusion_status"] == "valid", status=stats["fusion_status"],
                            reason=stats["fusion_reason"], retained_count=stats["retained_count"])
                       | {f"{name}_value": float(waves[name][i]) if name in waves else None
                          for name in ("primary", "uniform", "unaligned")})
    trace = validate_window(window, signals, clock, stats["fusion_status"], stats["fusion_reason"])
    if frozen:
        saved_fusion, saved_waves = frozen
        fields = ("fusion_status", "fusion_reason", "anchor_id", "retained_count")
        expected = saved_fusion | {"fusion_reason": saved_fusion["fusion_reason"] or ""}
        require(key(stats, fields) == key(expected, fields)
                and stats["retained_ids"] == json.loads(saved_fusion["retained_ids"]),
                ("V1 Stage 8 replay decisions", context_row))
        authoritative = validate_window(window, saved_waves, clock, stats["fusion_status"], stats["fusion_reason"])
        for name in ("primary", "uniform", "unaligned"):
            a = [scalar(x[f"{name}_value"]) if isinstance(x[f"{name}_value"], str) else
                 x[f"{name}_value"] for x in saved_waves]
            b = [x[f"{name}_value"] for x in signals]
            require(all(x is None and y is None or x is not None and y is not None and
                        abs(x-y) <= 1e-12 for x, y in zip(a, b, strict=True)),
                    ("V1 Stage 8 replay samples", context_row, name))
        trace = authoritative
    if trace is None:
        result = dict(estimate_status=FUSION_ABSTENTIONS[stats["fusion_status"]],
                      estimate_reason=stats["fusion_reason"], candidate_bpm=None)
        spectrum = None
    else:
        result, spectrum, _ = estimate(trace, spectral, config["estimator_tie_rtol"])
    cluster_masses = defaultdict(lambda: [0., 0., 0.])
    clusters_retained = set()
    for pid, (_, weight, cluster) in selected.items():
        if cluster is None:
            continue
        cluster_masses[cluster][0] += weight
        if per_region[pid]["coherence_gate_pass"]:
            clusters_retained.add(cluster)
            cluster_masses[cluster][1] += weight
        cluster_masses[cluster][2] += per_region[pid]["final_weight"] or 0.
    masses = [context_row | dict(cluster_id=cluster, proposed_mass=values[0],
                retained_proposed_mass=values[1], final_mass=values[2])
              for cluster, values in sorted(cluster_masses.items())]
    hr = context_row | stats | result | dict(
        selected_center_hz=decision["selected_group_center_hz"],
        selected_count=len(selected), valid_samples=window.count if trace is not None else 0,
        pre_fusion_clusters=len(cluster_masses) if cluster_masses else None,
        retained_clusters=len(clusters_retained) if cluster_masses else None,
        fused_with_one_cluster=bool(cluster_masses and trace is not None and len(clusters_retained) < 2))
    regions = [context_row | row | dict(cluster_id=selected[pid][2]) for pid, row in per_region.items()]
    return hr, signals, regions, masses, spectrum


def v1_replay(scored, frozen, archived, selector):
    groups, replay = select(scored, selector)
    fields = ("status", "leader_group_id", "selected_group_center_hz", "disjoint_group_id", "disjoint_dominance",
              "ambiguity_count", "selection_confidence_mean_q")
    require(key(replay, fields) == key(frozen, fields) and len(groups) == frozen["group_count"]
            and replay["selected_ids"] == json.loads(frozen["selected_ids"])
            and (not scored or replay["reason"] == (frozen["reason"] or ""))
            and len(scored) == frozen["eligible_count"], ("frozen V1 selection replay", frozen))
    if scored:
        require(Counter(reason for row in scored for reason in row["rejection_reasons"].split("|") if reason)
                == json.loads(frozen.get("region_rejections") or frozen["rejection_counts"]),
                "V1 gate counts differ")
    total = fsum(r["quality_q"] for r in scored if r["persistent_id"] in replay["selected_ids"])
    look = {r["persistent_id"]: r for r in scored}
    require(set(archived) == set(replay["selected_ids"]), "V1 selected archive IDs differ")
    for pid, row in archived.items():
        require(look[pid]["quality_q"] == row["quality_q"] and
                look[pid]["candidate_frequency_hz"] == row["candidate_frequency_hz"] and
                row["suggested_weight"] == row["quality_q"] / total, ("V1 archived picked fields", pid))
    replay.update(reason=frozen["reason"] or "", availability=frozen["availability"])
    return groups, replay, {pid: (None, archived[pid]["suggested_weight"]) for pid in replay["selected_ids"]}


def add_spectrum(target, context_row, spectrum, spectral, series, pid=None):
    if spectrum is None:
        return
    target.extend(context_row | dict(series=series, persistent_id=pid, frequency_hz=float(f), psd=float(p))
                  for f, p in zip(*spectrum, strict=True) if spectral.low_hz <= f <= spectral.high_hz)


def analyze_window(recording, grid, w, method, meta, frozen, archived, archived_fusion, saved_waves,
                   cache, clock, times, spectral, evidence, selector, fusion, config, tables):
    from src.pulsatility import _spectrum

    row_key = context(recording, grid, w, method)
    checked = ("start_seconds", "end_seconds", "first_frame", "last_frame", "expected_samples")
    require(key(archived_fusion, checked) == key(row_key, checked) and
            key(archived_fusion, SOURCE) == recording.source and
            (not recording.original or key(frozen, SOURCE) == recording.source),
            ("archived window source and bounds", row_key))
    positions, cached_rgb, cached_pulse = cache
    split = np.searchsorted(times[w.first_frame:w.stop_frame, 0], (w.start+w.end)/2, side="left")
    scored = [score(row, selector, spectral.low_hz, spectral.high_hz) for row in meta]
    inputs, traces, candidates = {}, {}, []
    for row in scored:
        pid = row["persistent_id"]
        extent = slice(w.first_frame, w.stop_frame)
        pulse = cached_pulse[positions[pid], extent, METHODS.index(method)]
        require(np.isfinite(pulse).all(), ("eligible candidate disagrees with cache", row_key, pid))
        inputs[pid] = pulse
        new = candidate_evidence(row, pulse, split, spectral, evidence)
        member = row_key | dict(persistent_id=pid, candidate_frequency_hz=row["candidate_frequency_hz"],
            candidate_bpm=None if row["candidate_frequency_hz"] is None else 60 * row["candidate_frequency_hz"],
            full_spectral_status=row["spectral_status"], band_power=row["band_power"],
            raw_concentration=row["peak_concentration"], raw_periodicity=row["periodicity_correlation"],
            raw_area_jump_fraction=row["area_step_gt25_fraction"], raw_confidence_mean=row["confidence_mean"],
            harmonic_ambiguous=row["harmonic_ambiguous"], v1_q=row["quality_q"],
            v1_gate_pass=row["gate_pass"], v1_gate_reasons=row["rejection_reasons"],
            v1_resolved=row["resolved_peak"], v1_selected=pid in archived,
            old_first_half_status=row["first_half_status"], old_second_half_status=row["second_half_status"],
            old_half_difference_hz=row["half_frequency_difference_hz"]) | new
        if member["q_eligible"]:
            traces[pid] = common_mode(cached_rgb[positions[pid], extent], config["common_mode_std_floor"])
            member["common_mode_available"] = traces[pid][0] is not None
            member["common_mode_reason"] = traces[pid][1]
        candidates.append(member)
    tables["candidate_evidence"].extend(candidates)
    experimental, pairs, clusters = variants(candidates, traces, selector, evidence)
    replay = variants(candidates[::-1], traces, selector, evidence)
    require((experimental, pairs, clusters) == replay, ("nondeterministic selected groups", row_key))
    tables["redundancy_pairs"].extend(row_key | row for row in pairs)
    tables["redundancy_clusters"].extend(row_key | row for row in clusters)
    results = {"V1": v1_replay(scored, frozen, archived, selector)} | experimental
    by_pid = {r["persistent_id"]: r for r in candidates}
    for variant, (groups, decision, weights) in results.items():
        prefix = row_key | dict(variant=variant, population="native")
        if variant != "V1":
            decision["availability"] = frozen["availability"]
            if not scored:
                decision["reason"] = frozen["reason"]
        selected = {}
        for pid in decision["selected_ids"]:
            cluster, weight = weights[pid]
            q = by_pid[pid]["v1_q" if variant == "V1" else "quality_q"]
            selected[pid] = (q, weight, cluster)
            tables["selected_regions"].append(prefix | dict(
                persistent_id=pid, quality_q=q, suggested_weight=weight, cluster_id=cluster,
                group_id=decision["leader_group_id"],
                candidate_frequency_hz=by_pid[pid]["candidate_frequency_hz"]))
        tables["frequency_groups"].extend(prefix | row for row in groups)
        tables["window_decisions"].append(prefix | decision | dict(eligible_count=len(scored),
            q_eligible_count=sum(r["v1_gate_pass" if variant == "V1" else "q_eligible"] for r in candidates),
            recovered_candidate_count=sum(r["recovered_from_v1"] for r in candidates) if variant != "V1" else 0,
            group_count=len(groups), selected_count=len(selected)))
        saved = (archived_fusion, saved_waves) if variant == "V1" else None
        output = compress_fusion(prefix, w, selected, inputs, decision, clock, spectral, fusion, config, saved)
        hr, signals, regions, masses, spectrum = output
        if variant != "V1":
            again = compress_fusion(prefix, w, selected, inputs, decision, clock, spectral, fusion, config)
            require(output[:-1] == again[:-1] and (spectrum is None and again[-1] is None or
                    all(np.array_equal(a, b) for a, b in zip(spectrum, again[-1], strict=True))),
                    ("nondeterministic fusion and HR", prefix))
        tables["heart_rate_windows"].append(hr)
        tables["fused_window_signals"].extend(signals)
        tables["fusion_region_weights"].extend(regions)
        tables["fusion_cluster_masses"].extend(masses)
        add_spectrum(tables["spectra"], prefix, spectrum, spectral, "fused")
        if selected:
            pid = next(iter(selected))
            _, representative = _spectrum(inputs[pid], spectral)
            if representative is not None:
                add_spectrum(tables["spectra"], prefix, representative[1:], spectral, "first_selected_candidate", pid)


def predict(directory):
    require(not (directory / "prediction").exists(), "use a fresh preregistered output directory")
    phase = perf_counter()
    manifest = read_json(directory / "preregistration.json")
    allowed = paths_for_prediction() | set(source_files())
    accessed, blocked = prediction_boundary(directory, allowed)
    require({relative(p) for p in paths_for_prediction()} == set(manifest["input_sha256"]),
            "allowlist disagrees with preregistration")
    for kind in ("input_sha256", "code_sha256", "prerequisite_sha256"):
        verify(manifest[kind])
    config = read_json(directory / "stage13_2_config.json")
    require(json.loads(json.dumps(frozen_config())) == config, "configuration differs from preregistration")
    selector, fusion = SelectionConfig(**config["ordinary_selector"]), FusionConfig(**config["fusion"])
    evidence = EvidenceConfig(**config["evidence"])
    old_hr = index(rows(OUT / "stage9/heart_rate_windows.csv", population="native"), OLD_KEY)
    output = directory / "prediction"
    output.mkdir()
    tables = defaultdict(list)
    runtimes = {}
    exclusion_fields = (*CONTEXT, *BOUNDS, "expected_samples", "persistent_id", "reasons",
                        "valid_samples", "invalid_samples", "missing_samples")
    with gzip.open(output / "ineligible_candidates.csv.gz", "wt", encoding="utf-8", newline="") as stream:
        exclusions = csv.DictWriter(stream, exclusion_fields)
        exclusions.writeheader()
        for recording in RECORDINGS:
            begin = perf_counter()
            spectral = Config(**(config["spectral"] | {"fps": recording.fps}))
            clock, times = clock_data(recording)
            grids = {grid: load_grid(recording, grid, clock, times, spectral, exclusions)
                     for grid in recording.grid_anchors}
            ids = set.union(*(group[-1] for group in grids.values()))
            data = read_cache(recording, ids, clock)
            for grid, (windows, omitted, candidate_rows, archived, old_fusion, picks, waves, _) in grids.items():
                tables["excluded_windows"].extend(dict(recording=recording.name, grid=grid) | row
                                                  for row in omitted)
                for w in windows:
                    for method in METHODS:
                        identity = w.index, method
                        selected = {key[2]: value for key, value in picks.items() if key[:2] == identity}
                        analyze_window(recording, grid, w, method, candidate_rows[identity], archived[identity],
                                       selected, old_fusion[identity], waves[identity], data, clock, times,
                                       spectral, evidence, selector, fusion, config, tables)
                        if recording.original:
                            replay = tables["heart_rate_windows"][-3]
                            stored = old_hr[identity]
                            fields = (*BOUNDS, "estimate_status", "candidate_bpm")
                            require(key(replay, fields) == key(stored, fields)
                                    and (replay["estimate_reason"] or None) == stored["estimate_reason"],
                                    ("archived original Stage 9 differs", identity))
                print(f"{recording.name} {grid} completed using frozen clocks and candidate cache", flush=True)
            runtimes[recording.name] = perf_counter() - begin
    for name, records in tables.items():
        suffix = ".csv.gz" if name in ("candidate_evidence", "frequency_groups", "redundancy_pairs",
                                      "spectra", "fused_window_signals") else ".csv"
        write_csv(output / (name + suffix), records,
                  (*CONTEXT, "variant", "cluster_id", "proposed_mass", "retained_proposed_mass", "final_mass")
                  if not records and name == "fusion_cluster_masses" else ())
    for kind in ("input_sha256", "code_sha256", "prerequisite_sha256"):
        verify(manifest[kind])
    require(not blocked, ("unexpected forbidden access", blocked))
    receipt = dict(recordings=[r.name for r in RECORDINGS], input_reads=sorted(accessed & set(manifest["input_sha256"])),
                   forbidden_reads=blocked, deliberate_held_out_access=False, video_decodes=0, tracker_calls=0,
                   v1_selection_fusion_replayed=True, v1_original_stage9_verified=True,
                   v2_order_replay_verified=True, v2_fusion_estimator_replay_verified=True,
                   per_recording_seconds=runtimes, elapsed_seconds=perf_counter() - phase,
                   process_peak_working_set_bytes=peak_memory(),
                   row_counts={name: len(records) for name, records in tables.items()})
    write_json(output / "prediction_run.json", receipt)
    frozen = hashes([*output.glob("*"), directory / "preregistration.json",
                    *(ROOT.parent / path for path in manifest["prerequisite_sha256"])])
    write_json(directory / "prediction_freeze.json",
               dict(files=frozen, code=manifest["code_sha256"], inputs=manifest["input_sha256"]))
    print("Prediction freeze written for V1 replay, V2-A and V2-B", flush=True)


def peak_memory():
    if sys.platform != "win32":
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == "darwin" else 1024)
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
            (f, ctypes.c_size_t) for f in ("peak", "working", "peak_paged", "paged", "peak_nonpaged",
                                           "nonpaged", "pagefile", "peak_pagefile")]

    result = Counters()
    result.size = ctypes.sizeof(result)
    process = ctypes.windll.kernel32.GetCurrentProcess
    process.restype = wintypes.HANDLE
    query = ctypes.windll.psapi.GetProcessMemoryInfo
    query.argtypes = (wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD)
    require(query(process(), ctypes.byref(result), result.size), "peak working set unavailable")
    return result.peak


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("prepare", "predict", "evaluate"))
    parser.add_argument("--output", type=Path, default=OUT / "stage13_2")
    args = parser.parse_args()
    output = args.output.resolve()
    require(output.is_relative_to(OUT) and output != OUT and output.name.startswith("stage13_2"),
            "choose a fresh Stage 13.2 output path under the project outputs")
    if args.phase == "evaluate":
        from src.stage13_2_evaluate import evaluate
        evaluate(output)
    else:
        {"prepare": prepare, "predict": predict}[args.phase](output)


if __name__ == "__main__":
    main()
