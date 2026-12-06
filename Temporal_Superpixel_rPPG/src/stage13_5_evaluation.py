"""Evaluate sealed Stage 13.5 candidate evidence using historical references."""

from collections import Counter, defaultdict
from hashlib import sha256
import json
from time import perf_counter

import cv2
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
import numpy as np
from scipy.stats import spearmanr

from src.pulsatility import Config, _spectrum
from src.spatial_pooling import measure
from src.stage13_2_evaluate import CONDITIONAL, reference_rows
from stage13_2 import OUT, PILOT, PRED, ROOT, hashes, peak_memory, read_json, relative, require, rows, verify, write_csv, write_json


PAIRS = (("R0", "R1"), ("R0", "R2"), ("R1", "R2"))
WINDOW_TARGETS = (OUT / "stage10/evaluation_windows.csv", OUT / "stage11_amended/comparison_windows.csv",
                  PILOT / "evaluation_01/robustness_windows.csv")
ORIGINAL_ROI = OUT / "stage11_amended/baseline_roi_rgb.csv.gz"
PILOT_ROI = PILOT / "extraction_01/roi_rgb.json"
ORIGINAL_WAVE = OUT / "stage11_amended/baseline_candidate_signals.csv.gz"
PILOT_WAVE = PRED / "roi_candidate_samples.csv"
RETROSPECTIVE = (*WINDOW_TARGETS, ORIGINAL_ROI, PILOT_ROI, ORIGINAL_WAVE, PILOT_WAVE)
METHODS = ("pos", "chrom")
PIPELINES = ("stage5", "f1")


def median(values):
    observed = [v for v in values if v is not None and np.isfinite(v)]
    return float(np.median(observed)) if observed else None


def fmt(value):
    return "unavailable" if value is None else f"{value:.3f}"


def save(fig, path):
    fig.savefig(path, dpi=140, bbox_inches="tight")
    plt.close(fig)


def candidate_index(feature_rows):
    table = {}
    for row in feature_rows:
        identity = tuple(row[k] for k in ("setup", "branch", "method", "pipeline", "persistent_id"))
        require(identity not in table, "duplicate candidate")
        table[identity] = row
    return table


def distance(row, reference_bpm, top_three):
    frequency = row["candidate_frequency_hz"]
    peaks = json.loads(row["top_frequencies_hz"]) if top_three else ([] if frequency is None else [frequency])
    return min((abs(float(hz)*60-reference_bpm) for hz in peaks), default=None)


def proximity(cfg, candidates, targets):
    detail, counts, matched = [], [], []
    ids = sorted({item[-1] for item in candidates})
    for method in METHODS:
        scope = (cfg["recording"], cfg["grid"], method, cfg["window_index"], "V1")
        strict, archived = (targets[(*scope, policy)] for policy in ("strict", CONDITIONAL))
        require(strict["reference_bpm"] is None, "unexpected physically synchronized reference")
        for key in ("start_seconds", "end_seconds", "first_frame", "last_frame"):
            require(archived[key] == cfg[key], ("historical reference window membership", key))
        reference = archived["reference_bpm"]
        require(reference is not None, "historical nominal-zero reference unavailable")
        for pipeline in PIPELINES:
            setups = [("native_context", b) for b in ("R0", "R1", "R2")]
            setups += [(a + "_" + b, branch) for a, b in PAIRS for branch in (a, b)]
            for setup, branch in setups:
                for metric in ("dominant", "top_three"):
                    values = []
                    for pid in ids:
                        row = candidates[setup, branch, method, pipeline, pid]
                        value = distance(row, reference, metric == "top_three")
                        values.append(value)
                        detail.append(dict(clip=cfg["clip"], persistent_id=pid, setup=setup, branch=branch,
                                           method=method, pipeline=pipeline, metric=metric, nominal_reference_bpm=reference,
                                           absolute_proximity_bpm=value, evaluation_policy=CONDITIONAL))
                    counts.append(dict(clip=cfg["clip"], setup=setup, branch=branch, method=method, pipeline=pipeline,
                                       metric=metric, planned=len(ids), available=sum(v is not None for v in values))
                                  | {f"within_{n}_bpm": sum(v is not None and v <= n+1e-12 for v in values)
                                     for n in (3, 5, 10)})
            for a, b in PAIRS:
                for metric in ("dominant", "top_three"):
                    setup = a + "_" + b
                    left, right = [[distance(candidates[setup, branch, method, pipeline, pid], reference,
                                            metric == "top_three") for pid in ids] for branch in (a, b)]
                    pairs = [(l, r) for l, r in zip(left, right, strict=True) if l is not None and r is not None]
                    for threshold in (3, 5, 10):
                        matched.append(dict(clip=cfg["clip"], left=a, right=b, method=method, pipeline=pipeline,
                                            metric=metric, threshold_bpm=threshold, planned=len(ids), matched=len(pairs),
                                            left_only=sum(l is not None and r is None for l, r in zip(left, right)),
                                            right_only=sum(l is None and r is not None for l, r in zip(left, right)),
                                            gains=sum(r <= threshold+1e-12 < l for l, r in pairs),
                                            losses=sum(l <= threshold+1e-12 < r for l, r in pairs),
                                            both_near=sum(max(l, r) <= threshold+1e-12 for l, r in pairs),
                                            neither_near=sum(min(l, r) > threshold+1e-12 for l, r in pairs),
                                            median_proximity_delta=median(r-l for l, r in pairs)))
    return detail, counts, matched


def crop_control(cfg, prediction, folder, provenance, waves):
    images, available, overlap = [], [], []
    receipts = {r["frame_index"]: r for r in rows(prediction / "decoded_frame_checks.csv")}
    if cfg["source_index"] == 0:
        for frame, receipt in receipts.items():
            require(provenance[frame]["pixel_sha256"] == receipt["pixel_sha256"],
                    ("Stage 11 independently decoded pixel hash mismatch", frame))
    ids = [r["persistent_id"] for r in rows(prediction / "cohort_survival.csv")]
    with np.load(prediction / "exact_snapshot_data.npz", allow_pickle=False) as data:
        frames = sorted(int(k.split("_")[-1]) for k in data.files if k.startswith("bgr_"))
        fig, axs = plt.subplots(1, len(frames), figsize=(12, 3))
        for frame, ax in zip(frames, axs, strict=True):
            image, labels = data[f"bgr_{frame}"], data[f"labels_{frame}"]
            expected = provenance[frame].get("pixel_sha256", receipts[frame]["pixel_sha256"])
            require(expected == sha256(image.tobytes()).hexdigest() == receipts[frame]["pixel_sha256"],
                    ("retrospective exact-frame pixel mismatch", frame))
            row = provenance[frame]
            require(abs(row["decoder_timestamp_seconds"] - receipts[frame]["decoder_seconds"]) < 1e-6,
                    "ROI frame timestamp differs")
            box = row["roi_xyxy"]
            ax.imshow(image[..., ::-1])
            ax.set_title(f"Frame {frame}")
            ax.axis("off")
            available.append(dict(frame_index=frame, crop_status=row["roi_status"], box=box))
            if isinstance(box, str):
                box = json.loads(box)
            if box is not None:
                x1, y1, x2, y2 = box
                ax.add_patch(Rectangle((x1, y1), x2-x1, y2-y1, fill=False, edgecolor="#ffcf42", lw=2))
                crop = labels[y1:y2, x1:x2]
                area, inside = np.bincount(labels.ravel()), np.bincount(crop.ravel())
                for pid in ids:
                    n = int(inside[pid]) if pid < len(inside) else 0
                    overlap.append(dict(clip=cfg["clip"], frame_index=frame, persistent_id=pid,
                                        overlapping_pixels=n, region_pixels=int(area[pid]),
                                        fraction_of_region=n/int(area[pid]), fraction_of_crop=n/crop.size))
        save(fig, folder / f"{cfg['clip']}_historical_crops.png")
        images.extend(available)
    spectral = Config(**cfg["spectral"])
    first, stop = cfg["first_frame"], cfg["last_frame"] + 1
    target = [waves[i] for i in range(first, stop)]
    split = int(np.searchsorted([provenance[i]["decoder_timestamp_seconds"] for i in range(first, stop)],
                                (cfg["start_seconds"]+cfg["end_seconds"])/2))
    outputs = []
    fig, ax = plt.subplots(figsize=(7, 3))
    for method in METHODS:
        field = method + ("_candidate" if cfg["source_index"] == 0 else "_value")
        values = np.asarray([r[field] if r[field] is not None else np.nan for r in target])
        metric, peaks = measure(values, split, spectral, .10)
        outputs.append(dict(clip=cfg["clip"], method=method, valid_samples=int(np.isfinite(values).sum()),
                            top_frequencies_hz=[p["frequency_hz"] for p in peaks]) | metric)
        _, spectrum = _spectrum(values, spectral)
        if spectrum is not None:
            _, freq, power = spectrum
            ax.plot(freq, power/power.max(), label=method.upper())
            write_csv(folder / f"{cfg['clip']}_roi_{method}_spectrum.csv",
                      [dict(frequency_hz=float(f), psd=float(p)) for f, p in zip(freq, power)])
    ax.set(xlim=(0, 5), xlabel="Frequency (Hz)", ylabel="Peak-normalized power", title="Historical crop signal")
    if ax.lines:
        ax.legend()
    save(fig, folder / f"{cfg['clip']}_roi_spectra.png")
    return overlap, outputs, images


def free_plots(clip, prediction, folder, cohorts, geometry):
    ordered = sorted(cohorts, key=lambda r: (r["survived_fraction"] if r["survived_fraction"] is not None else -1,
                                             r["persistent_id"]))
    examples = [min(chunk, key=lambda r: r["persistent_id"])["persistent_id"]
                for chunk in np.array_split(np.asarray(ordered, dtype=object), 3) if len(chunk)]
    with np.load(prediction / "exact_snapshot_data.npz", allow_pickle=False) as data:
        frames = sorted(int(k.split("_")[-1]) for k in data.files if k.startswith("bgr_"))
        fig, axes = plt.subplots(len(examples), len(frames), figsize=(12, 3*len(examples)), squeeze=False)
        for row, pid in enumerate(examples):
            for col, frame in enumerate(frames):
                image = data[f"bgr_{frame}"].copy()
                mask = data[f"labels_{frame}"] == pid
                inside = data[f"eroded_{frame}"] & mask
                for selected, color in ((mask, (25, 230, 255)), (inside, (20, 255, 75))):
                    contours, _ = cv2.findContours(selected.astype(np.uint8), cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
                    cv2.drawContours(image, contours, -1, color[::-1], 1)
                points = data[f"cohort_{frame}"][data["seed_ids"] == pid]
                final = data["final_survivors"][data["seed_ids"] == pid]
                ax = axes[row, col]
                ax.imshow(image[..., ::-1])
                alive = np.isfinite(points).all(axis=1)
                for subset, color in ((alive & ~final, "#ffd64b"), (alive & final, "#ff527d")):
                    ax.scatter(*points[subset].T, c=color, s=10)
                ax.set_title(f"ID {pid} · frame {frame} · {int(alive.sum())} live")
                ax.axis("off")
        fig.suptitle("Cyan historical mask · green eroded mask · pink fixed cohort · yellow later losses")
        save(fig, folder / f"{clip}_support_overlays.png")
    with np.load(prediction / "waveforms_rgb.npz", allow_pickle=False) as wave, np.load(
            prediction / "candidate_spectra.npz", allow_pickle=False) as spec:
        fig, axes = plt.subplots(len(examples), 5, figsize=(17, 3*len(examples)), squeeze=False)
        for j, pid in enumerate(examples):
            for branch in ("R0", "R1", "R2"):
                rgb = wave[f"{pid}_{branch}_rgb"]
                for channel, ax in enumerate(axes[j, :3]):
                    ax.plot(wave["decoder_seconds"], rgb[:, channel], label=branch)
                for ax, method in zip(axes[j, 3:], METHODS, strict=True):
                    key = f"{pid}_native_context_{branch}_{method}_stage5"
                    if key in spec:
                        freq, power = spec[key]
                        ax.plot(freq, power/power.max(), label=branch)
            for ax, channel in zip(axes[j, :3], ("Red", "Green", "Blue"), strict=True):
                ax.set(ylabel=f"ID {pid} · {channel} level", xlabel="Decoder time (s)")
            axes[j, 0].legend()
            for ax, method in zip(axes[j, 3:], METHODS, strict=True):
                ax.set(xlabel=f"{method.upper()} frequency (Hz)", ylabel="Peak-normalized power", xlim=(0, 5))
                if ax.lines:
                    ax.legend()
        save(fig, folder / f"{clip}_rgb_and_spectra.png")
    group = defaultdict(list)
    for row in geometry:
        if row["temporal_iou"] is not None:
            group[row["persistent_id"]].append(row)
    fig, axes = plt.subplots(1, 2, figsize=(8, 3.5))
    axes[0].scatter([median(r["temporal_iou"] for r in group[c["persistent_id"]]) for c in cohorts],
                    [c["survived_fraction"] if c["survived_fraction"] is not None else np.nan for c in cohorts], s=8)
    axes[0].set(xlabel="Median one-step IoU", ylabel="Final chained survival fraction")
    axes[1].scatter([median(abs(r["area_step_fraction"]) for r in group[c["persistent_id"]]) for c in cohorts],
                    [c["survived_fraction"] if c["survived_fraction"] is not None else np.nan for c in cohorts], s=8)
    axes[1].set(xlabel="Median absolute relative area step", ylabel="Final chained survival fraction")
    save(fig, folder / f"{clip}_survival_and_geometry.png")


def quality_summaries(clip, pos, cohort, rgb):
    table = []
    for a, b in PAIRS:
        for method in METHODS:
            for pipeline in PIPELINES:
                subset = [r for r in pos if (r["left"], r["right"], r["method"], r["pipeline"])
                          == (a, b, method, pipeline)]
                for metric in ("rgb_jump_p95", "peak_concentration", "periodicity_correlation", "half_support",
                               "out_of_band_fraction"):
                    values = [r[metric + "_delta"] for r in subset if r[metric + "_delta"] is not None]
                    direction = -1 if metric in ("rgb_jump_p95", "out_of_band_fraction") else 1
                    table.append(dict(clip=clip, left=a, right=b, method=method, pipeline=pipeline, metric=metric,
                                      planned=len(subset), matched=len(values), median_delta=median(values),
                                      improved=sum(direction*v > 1e-12 for v in values),
                                      worsened=sum(direction*v < -1e-12 for v in values),
                                      tied=sum(abs(v) <= 1e-12 for v in values)))
    support = {r["persistent_id"]: r for r in cohort}
    jump = {r["persistent_id"]: r for r in rgb if r["branch"] == "R0"}
    associations = []
    for comparison in (("R0", "R1"), ("R0", "R2")):
        for method in METHODS:
            subset = [r for r in pos if (r["left"], r["right"]) == comparison and r["method"] == method
                      and r["pipeline"] == "stage5"]
            for predictor in ("r0_rgb_jump_p95", "rgb_jump_p95_delta", "chained_survival"):
                pairs = []
                for row in subset:
                    pid = row["persistent_id"]
                    x = {"r0_rgb_jump_p95": jump[pid]["rgb_jump_p95"],
                         "rgb_jump_p95_delta": row["rgb_jump_p95_delta"],
                         "chained_survival": support[pid]["survived_fraction"]}[predictor]
                    y = row["peak_concentration_delta"]
                    if x is not None and y is not None:
                        pairs.append((x, y))
                rho = None
                if len(pairs) >= 3:
                    x, y = map(np.asarray, zip(*pairs))
                    if np.ptp(x) and np.ptp(y):
                        rho = float(spearmanr(x, y).statistic)
                associations.append(dict(clip=clip, left=comparison[0], right=comparison[1], method=method,
                                         predictor=predictor, outcome="peak_concentration_delta", n=len(pairs), rho=rho))
    return table, associations


def count_plot(table, path, retrospective=False):
    subset = [r for r in table if r["pipeline"] == "stage5"
              and ((r["threshold_bpm"] == 5 and r["metric"] == "dominant") if retrospective
                   else r["metric"] == "peak_concentration")]
    fig, ax = plt.subplots(figsize=(10, max(5, .32*len(subset))))
    pos = np.arange(len(subset))
    gain, loss = ("gains", "losses") if retrospective else ("improved", "worsened")
    ax.barh(pos, [r[gain] for r in subset], color="#237d72", label="Gains")
    ax.barh(pos, [-r[loss] for r in subset], color="#ad533e", label="Losses")
    ax.set(yticks=pos, yticklabels=[f"{r['clip'].replace('original_recording', 'original')} · "
                                 f"{r['method'].upper()} · {r['left']}→{r['right']}" for r in subset],
           xlabel="Matched region count", title=("Dominant peaks crossing 5 BPM proximity"
                                                 if retrospective else "Changes in peak concentration"))
    ax.axvline(0, color="#444", linewidth=.8)
    ax.invert_yaxis()
    ax.legend()
    save(fig, path)


def tracklet_coverage(clip, prediction):
    records, counts = [], Counter()
    for path in sorted(prediction.glob("tracklet_*_features.csv")):
        for row in rows(path):
            scope = (row["duration_seconds"], row["method"], row["full_window_eligible"])
            counts[(*scope, "planned")] += 1
            counts[(*scope, "support")] += row["passed_support"]
            counts[(*scope, "spectrum")] += row["spectrum_status"] == "valid"
    for duration in (4, 8):
        for method in METHODS:
            for full in (False, True):
                records.append(dict(clip=clip, duration_seconds=duration, method=method, full_window_eligible=full)
                               | {k: counts[duration, method, full, k] for k in ("planned", "support", "spectrum")})
    return records


def spatial_bias(clip, cohort, overlap, geometry):
    croppings, transitions = defaultdict(list), defaultdict(list)
    for row in overlap:
        croppings[row["persistent_id"]].append(row["fraction_of_region"])
    for row in geometry:
        if row["temporal_iou"] is not None:
            transitions[row["persistent_id"]].append(row["temporal_iou"])
    any_overlap = {pid for pid, fractions in croppings.items() if max(fractions) > 0}
    result = []
    for label, group in (("any_crop_overlap_at_sampled_frames", any_overlap),
                         ("no_crop_overlap_at_sampled_frames", croppings.keys() - any_overlap),
                         ("crop_overlap_unavailable", {r["persistent_id"] for r in cohort} - croppings.keys())):
        subset = [r for r in cohort if r["persistent_id"] in group]
        result.append(dict(clip=clip, group=label, planned=len(subset), r2_supported=sum(r["supported"] for r in subset),
                           median_survived_fraction=median(r["survived_fraction"] for r in subset),
                           median_iou=median(median(transitions[r["persistent_id"]]) for r in subset),
                           median_seeded=median(r["initial_points"] for r in subset)))
    return result


def analyze_availability(clip, entries, rgb):
    result = []
    for branch in ("R0", "R1", "R2"):
        subset = [r for r in rgb if r["branch"] == branch]
        for method in METHODS:
            for pipeline in PIPELINES:
                native = [r for (s, b, m, p, _), r in entries.items()
                          if (s, b, m, p) == ("native_context", branch, method, pipeline)]
                target = [r for (s, b, m, p, _), r in entries.items()
                          if (s, b, m, p) == ("target_only", branch, method, pipeline)]
                result.append(dict(clip=clip, branch=branch, method=method, pipeline=pipeline, planned=len(native),
                                   rgb_full_windows=sum(r["valid_samples"] == r["samples"] for r in subset),
                                   rgb_support_abstentions=sum(r["support_abstention"] for r in subset),
                                   zero_hann_windows=sum(r["zero_hann_samples"] > 0 for r in native),
                                   target_only_zero_hann_windows=sum(r["zero_hann_samples"] > 0 for r in target),
                                   fully_valid_waveforms=sum(r["unavailable_samples"] == 0 for r in native),
                                   target_only_valid_waveforms=sum(r["unavailable_samples"] == 0 for r in target),
                                   dominant_available=sum(r["candidate_frequency_hz"] is not None for r in native),
                                   phase_rms_median=median(r["phase_waveform_rms"] for r in native)))
    return result


def chained_membership(clip, cohort, geometry):
    adjacent = defaultdict(list)
    for row in geometry:
        if row["temporal_iou"] is not None:
            adjacent[row["persistent_id"]].append(row["temporal_iou"])
    return [dict(clip=clip, persistent_id=r["persistent_id"], seeds=r["initial_points"],
                 survivors=r["final_points"], fraction_of_survivors_ever_outside_id=r["fraction_ever_left_id"],
                 median_adjacent_iou=median(adjacent[r["persistent_id"]]),
                 correspondence_failed=r["final_points"] < r["initial_points"]) for r in cohort]


def evaluate(directory):
    start = perf_counter()
    frozen = read_json(directory / "prediction_freeze.json")
    registration = read_json(directory / "preregistration.json")
    for field in ("files", "inputs", "config", "code"):
        verify(frozen[field])
    cfg = read_json(directory / "frozen_config.json")
    folder, free = directory / "reference_informed", directory / "reference_free"
    folder.mkdir()
    free.mkdir()
    evaluation_code = hashes([ROOT / "src/stage13_5_evaluation.py", ROOT / "src/stage13_2_evaluate.py"])
    write_json(directory / "evaluation_code_freeze.json", evaluation_code)
    all_quality, all_assoc, all_tracklets, all_avail, all_membership = [], [], [], [], []
    for clip in cfg["clips"]:
        name = clip["clip"]
        prediction = directory / "prediction" / name
        candidate = candidate_index(rows(prediction / "candidate_features.csv.gz"))
        cohort = list(rows(prediction / "cohort_survival.csv"))
        rgb = list(rows(prediction / "rgb_extraction.csv"))
        quality, assoc = quality_summaries(name, list(rows(prediction / "paired_quality.csv")), cohort, rgb)
        all_quality.extend(quality)
        all_assoc.extend(assoc)
        all_tracklets.extend(tracklet_coverage(name, prediction))
        all_avail.extend(analyze_availability(name, candidate, rgb))
        geometry = list(rows(prediction / "geometry.csv.gz"))
        all_membership.extend(chained_membership(name, cohort, geometry))
        free_plots(name, prediction, free, cohort, geometry)
    write_csv(free / "paired_quality_summary.csv", all_quality)
    write_csv(free / "quality_associations.csv", all_assoc)
    write_csv(free / "tracklet_coverage.csv", all_tracklets)
    write_csv(free / "waveform_availability.csv", all_avail)
    write_csv(free / "chained_membership.csv", all_membership)
    count_plot(all_quality, free / "paired_quality.png")
    reference_digests = hashes(RETROSPECTIVE)
    targets = reference_rows()
    crop_metadata = ({r["frame_index"]: r for r in rows(ORIGINAL_ROI)},
                     {r["frame_index"]: r for r in read_json(PILOT_ROI)})
    crop_waves = [{r["frame_index"]: r for r in rows(path)} for path in (ORIGINAL_WAVE, PILOT_WAVE)]
    all_detail, all_counts, all_pairs, all_overlap, all_roi, all_spatial, all_images = ([] for _ in range(7))
    for clip in cfg["clips"]:
        name, idx = clip["clip"], clip["source_index"]
        prediction = directory / "prediction" / name
        candidate = candidate_index(rows(prediction / "candidate_features.csv.gz"))
        cohort = list(rows(prediction / "cohort_survival.csv"))
        geometry = list(rows(prediction / "geometry.csv.gz"))
        detail, counts, pairs = proximity(clip, candidate, targets)
        overlap, roi, images = crop_control(clip, prediction, folder, crop_metadata[idx], crop_waves[idx])
        all_detail.extend(detail)
        all_counts.extend(counts)
        all_pairs.extend(pairs)
        all_overlap.extend(overlap)
        all_roi.extend(roi)
        all_images.extend(dict(clip=name) | r for r in images)
        all_spatial.extend(spatial_bias(name, cohort, overlap, geometry))
    for name, table in (("proximity_detail.csv.gz", all_detail), ("proximity_counts.csv", all_counts),
                        ("matched_proximity.csv", all_pairs), ("crop_overlap.csv", all_overlap),
                        ("historical_roi_features.csv", all_roi), ("crop_availability.csv", all_images),
                        ("survival_by_crop_overlap.csv", all_spatial)):
        write_csv(folder / name, table)
    count_plot(all_pairs, folder / "paired_proximity.png", retrospective=True)
    for values in (frozen["files"], frozen["code"], frozen["inputs"], registration["preserved"],
                   reference_digests, evaluation_code):
        verify(values)
    write_json(folder / "access_receipt.json", dict(reference_files=reference_digests, held_out_payload_access=False,
               prediction_freeze_sha256=sha256((directory / "prediction_freeze.json").read_bytes()).hexdigest(),
               archived_before_after=registration["preserved"]))
    checkpoint = read_json(directory / "prediction/checkpoint.json")
    summary = dict(status="complete", clips=checkpoint["clips"], tests=registration["tests"],
                   preserved_digests=len(registration["preserved"]), strict_evaluable_hr_errors=0,
                   estimates_replayed=False, held_out_payload_access=False, slic_or_tracking_reruns=0,
                   original_clip_pixels_independently_matched_after_freeze=next(
                       c["decoded_clip_frames"] for c in checkpoint["clips"] if c["clip"].startswith("original_")),
                   preparation_seconds=registration["preparation_seconds"],
                   preparation_peak_bytes=registration["preparation_peak_bytes"],
                   prediction_seconds=checkpoint["wall_seconds"], prediction_peak_bytes=checkpoint["peak_bytes"],
                   evaluation_seconds=perf_counter() - start, evaluation_peak_bytes=peak_memory(),
                   reference_free_output_sha256=hashes(p for p in free.iterdir() if p.is_file()),
                   retrospective_output_sha256=hashes(p for p in folder.iterdir() if p.is_file()))
    write_json(directory / "stage13_5_summary.json", summary)
    report(directory, summary, all_quality, all_pairs, all_spatial, all_tracklets, all_avail, all_roi, all_membership)


def report(directory, summary, quality, pairs, spatial, tracks, availability, roi, membership):
    clips = summary["clips"]
    lines = ["# Stage 13.5 · Temporal pixel support and RGB extraction", "",
             "The three predeclared 20 s primary windows used native decoder timestamps and historical persistent-ID maps. "
             "Both recordings are development material. Estimated correspondence is a proxy for material identity. "
             "Proximity uses historical nominal-zero, time-weighted reported HR. Physical synchronization remains unverified.", "",
             "**R0** is the exact cached full-mask RGB mean. **R1** recomputes RGB after one 3×3 erosion per frame. "
             "**R2** averages equal-weight samples from an interior grid advected by bidirectional Farneback flow. "
             "It requires at least 16 points and 25% of the anchor grid to survive all target frames. "
             "Context uses the same cohort only where every retained point has observed RGB.", "",
             "## 1. Persistent ID and estimated correspondence", "",
             "| Clip | Full-window IDs | Median adjacent IoU | Median flow-warped IoU | IDs losing points / seeded | "
             "IDs with zero survivors | Median final survival | R2 support pass |",
             "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for c in clips:
        lines.append(f"| {c['clip']} | {c['planned_ids']} | {fmt(c['median_temporal_iou'])} | "
                     f"{fmt(c['median_warped_iou'])} | {c['any_cohort_loss_ids']}/{c['positive_seed_ids']} | "
                     f"{c['zero_survivor_ids']} | {fmt(c['median_chained_survival'])} | "
                     f"{c['r2_eligible_ids']}/{c['planned_ids']} |")
    lost = sum(c["any_cohort_loss_ids"] for c in clips)
    seeded = sum(c["positive_seed_ids"] for c in clips)
    passed = sum(c["r2_eligible_ids"] for c in clips)
    planned = sum(c["planned_ids"] for c in clips)
    lines.extend(["", f"Across the three windows, {lost}/{seeded} seeded ID-windows lost at least one grid point, and "
                  f"{passed}/{planned} eligible ID-windows met the fixed-cohort floor. "
                  "Point survival measures agreement with the flow consistency test. The cohort tables also count departures "
                  "from the historical label, which the consistency test permits.", "",
                  "| Clip | IDs with surviving points that ever left their historical mask | Median fraction of survivors that left |",
                  "|---|---:|---:|"])
    for c in clips:
        fractions = [r["fraction_of_survivors_ever_outside_id"] for r in membership if r["clip"] == c["clip"]
                     and r["fraction_of_survivors_ever_outside_id"] is not None]
        lines.append(f"| {c['clip']} | {sum(v > 0 for v in fractions)}/{len(fractions)} | {fmt(median(fractions))} |")
    lines.extend(["", "Label boundaries and advected coordinates can diverge even when forward-backward checks pass. "
                  "This experiment cannot distinguish incorrect flow from changes in how the historical masks partition the "
                  "same material at those coordinates.", "",
                  "## 2. Boundary erosion and RGB support", "",
                  "| Clip | Full-window R1 RGB | Median R1/R0 pixel count | Lower/higher 95th-percentile RGB jump | Median paired change |",
                  "|---|---:|---:|---:|---:|"])
    for c in clips:
        r, = [x for x in quality if x["clip"] == c["clip"] and (x["left"], x["right"], x["method"], x["pipeline"], x["metric"])
              == ("R0", "R1", "pos", "stage5", "rgb_jump_p95")]
        lines.append(f"| {c['clip']} | {c['r1_full_ids']}/{c['planned_ids']} | {fmt(c['median_r1_pixel_fraction'])} | "
                     f"{r['improved']}/{r['worsened']} of {r['matched']} matched | {fmt(r['median_delta'])} |")
    lines.extend(["", "## 3. Matched pulse evidence from erosion and fixed cohorts", "",
                  "The waveforms use Stage 5 settings on observed context. The analysis also applies the frozen F1 postfilter. "
                  "Matched contrasts use common RGB timestamps and CHROM overlap phase. R2 uses future survival to fix membership. "
                  "Greater concentration can also reflect a narrower nuisance spectrum.", "",
                  "| Clip | Method | Pair | Concentration matched / planned | Concentration gains / losses | "
                  "Dominant peak within 5 BPM gains / losses (matched) | Top-three within 5 BPM gains / losses (matched) |",
                  "|---|---|---|---:|---:|---:|---:|"])
    for r in quality:
        if r["pipeline"] != "stage5" or r["metric"] != "peak_concentration":
            continue
        peak = {p["metric"]: p for p in pairs if (p["clip"], p["method"], p["left"], p["right"], p["pipeline"],
                                                  p["threshold_bpm"]) ==
                (r["clip"], r["method"], r["left"], r["right"], "stage5", 5)}
        cells = [f"{peak[m]['gains']}/{peak[m]['losses']} ({peak[m]['matched']})" for m in ("dominant", "top_three")]
        lines.append(f"| {r['clip']} | {r['method'].upper()} | {r['left']}→{r['right']} | {r['matched']}/{r['planned']} | "
                     f"{r['improved']}/{r['worsened']} | {cells[0]} | {cells[1]} |")
    lines.extend(["", "| Pair | Pipeline | Clip-method cells with more concentration gains / losses / ties | "
                  "Clip-method cells with more dominant 5 BPM gains / losses / ties |",
                  "|---|---|---:|---:|"])
    for a, b in PAIRS:
        for pipeline in PIPELINES:
            concentration = [r["improved"] - r["worsened"] for r in quality
                             if (r["left"], r["right"], r["pipeline"], r["metric"]) ==
                             (a, b, pipeline, "peak_concentration") and r["matched"]]
            proximity_result = [r["gains"] - r["losses"] for r in pairs
                                if (r["left"], r["right"], r["pipeline"], r["metric"], r["threshold_bpm"]) ==
                                (a, b, pipeline, "dominant", 5) and r["matched"]]
            cells = [" / ".join(str(sum(test(v) for v in values))
                                for test in (lambda x: x > 0, lambda x: x < 0, lambda x: x == 0))
                     for values in (concentration, proximity_result)]
            lines.append(f"| {a}→{b} | {pipeline} | {cells[0]} | {cells[1]} |")
    lines.extend(["", "| Clip | R2 contrast | Lower/higher 95th-percentile RGB jump | Median paired change |",
                  "|---|---|---:|---:|"])
    for r in quality:
        if r["metric"] == "rgb_jump_p95" and r["pipeline"] == "stage5" and r["method"] == "pos" and r["right"] == "R2":
            lines.append(f"| {r['clip']} | {r['left']}→R2 | {r['improved']}/{r['worsened']} of {r['matched']} matched | "
                         f"{fmt(r['median_delta'])} |")
    lines.extend(["", "### Native-context availability", "",
                  "| Clip | Branch | POS valid / planned | CHROM valid / planned | CHROM zero-Hann windows "
                  "(context / target only) |", "|---|---|---:|---:|---:|"])
    for c in clips:
        for branch in ("R0", "R1", "R2"):
            p, h = [next(r for r in availability if (r["clip"], r["branch"], r["method"], r["pipeline"]) ==
                         (c["clip"], branch, m, "stage5")) for m in METHODS]
            lines.append(f"| {c['clip']} | {branch} | {p['fully_valid_waveforms']}/{p['planned']} | "
                         f"{h['fully_valid_waveforms']}/{h['planned']} | "
                         f"{h['zero_hann_windows']}/{h['target_only_zero_hann_windows']} |")
    lines.extend(["", "## 4. Where evidence is available", "",
                  "R2 is conditioned on surviving grid points, sample count and observable context. Crop categories use exact early, "
                  "middle and late frames. Areas outside the conventional crop can contain the participant.", "",
                  "| Clip | Crop overlap group | R2 supported / IDs | Median final survival | Median seed count |",
                  "|---|---|---:|---:|---:|"])
    for r in spatial:
        if r["planned"]:
            lines.append(f"| {r['clip']} | {r['group'].replace('_', ' ')} | {r['r2_supported']}/{r['planned']} | "
                         f"{fmt(r['median_survived_fraction'])} | {fmt(r['median_seeded'])} |")
    lines.extend(["", "| Clip | Tracklet length | Outside full-window eligibility, POS spectra / planned "
                  "anchor IDs | Outside full-window eligibility, CHROM spectra / planned anchor IDs |",
                  "|---|---:|---:|---:|"])
    for c in clips:
        for duration in (4, 8):
            p, h = [next(r for r in tracks if (r["clip"], r["duration_seconds"], r["method"], r["full_window_eligible"])
                         == (c["clip"], duration, method, False)) for method in METHODS]
            lines.append(f"| {c['clip']} | {duration} s | {p['spectrum']}/{p['planned']} | {h['spectrum']}/{h['planned']} |")
    lines.extend(["", "Tracklet counts are region-start observations. Their spectra use a shared interior span after CHROM endpoints "
                  "and any incomplete tail. Frequency spacing is recorded per tracklet.", "",
                  "| Clip | Crop POS dominant BPM | Crop CHROM dominant BPM |", "|---|---:|---:|"])
    for c in clips:
        p, h = [next(r for r in roi if (r["clip"], r["method"]) == (c["clip"], m)) for m in METHODS]
        lines.append(f"| {c['clip']} | " + " | ".join(fmt(r["candidate_frequency_hz"]*60
                     if r["candidate_frequency_hz"] is not None else None) for r in (p, h)) + " |")
    extra_tracklets = [(r["clip"], r["duration_seconds"]) for r in tracks
                       if not r["full_window_eligible"] and r["method"] == "pos" and r["spectrum"]]
    lines.extend(["", "## 5. Development decision", "",
                  "The full-window comparisons leave the physiological source and generalization unresolved. "
                  "An IBIS or propagation redesign would need a comparison against known correspondence or tissue-stable annotations. "
                  f"Short tracklets produced spectra for regions excluded by full-window lifetimes in "
                  f"{len(extra_tracklets)}/{2*len(clips)} clip-duration combinations. "
                  "A recovery claim would require reproducible tracklet spectra under physical synchronization. "
                  "The retained-support branch needs consistent matched gains with adequate coverage in independent recordings. "
                  "The diagnostic ends at candidate-level evidence without a fused rate replay.", "",
                  "## 6. Integrity and measured runtime", "",
                  f"{summary['tests']['synthetic']} synthetic tests and {summary['tests']['regression']} pipeline regressions passed. "
                  f"Verified {summary['preserved_digests']} preserved digests before and after the stage, including "
                  "V1, Stage 13 branch predictions and held-out inventory manifests. Recordings 03 and 04 remained inventory-only. "
                  "Published total frame counts were checked against decoder headers and archived clocks and labels. "
                  "Decoding stopped at each requested endpoint. After the freeze, the original clip and context also matched all "
                  f"{summary['original_clip_pixels_independently_matched_after_freeze']} independent Stage 11 BGR digests.", "",
                  "| Clip | Verified context frames | Known pixel matches | Max RGB difference | Flow pairs computed / reused | Wall s |",
                  "|---|---:|---:|---:|---:|---:|"])
    for c in clips:
        lines.append(f"| {c['clip']} | {c['decoded_clip_frames']} | {c['exact_known_pixel_matches']} | "
                     f"{c['max_rgb_error']:.3g} | {c['dense_flow_pairs_computed']}/{c['dense_flow_pairs_reused']} | "
                     f"{c['wall_seconds']:.1f} |")
    lines.extend(["", "| Phase | Wall s | Peak working set MiB |", "|---|---:|---:|"])
    for phase in ("preparation", "prediction", "evaluation"):
        lines.append(f"| {phase} | {summary[phase+'_seconds']:.1f} | {summary[phase+'_peak_bytes']/2**20:.1f} |")
    lines.extend(["", "Prediction timing ends at checkpoint creation, before the final input recheck and prediction seal. "
                  "Evaluation timing ends after the input and archival digest rechecks, before the final report and summary are written. "
                  "The prior-reference table schema was checked using stored window bounds during implementation. "
                  "Proximity and crop diagnostics ran after the full prediction freeze.", "",
                  "[Frozen protocol](frozen_config.json) · [Preregistration](preregistration.json) · "
                  "[Prediction freeze](prediction_freeze.json) · [Access receipt](prediction/access_receipt.json) · "
                  "[Summary](stage13_5_summary.json)", "",
                  "[Quality counts](reference_free/paired_quality_summary.csv) · "
                  "[Quality associations](reference_free/quality_associations.csv) · "
                  "[Quality gains and losses](reference_free/paired_quality.png) · "
                  "[Conditional availability and proximity](reference_informed/proximity_counts.csv) · "
                  "[Conditional matched gains and losses](reference_informed/paired_proximity.png)", ""])
    for c in clips:
        key = c["clip"]
        lines.append(f"- {key} · [Overlays](reference_free/{key}_support_overlays.png) · "
                     f"[RGB and spectra](reference_free/{key}_rgb_and_spectra.png) · "
                     f"[Survival and geometry](reference_free/{key}_survival_and_geometry.png) · "
                     f"[Historical crop spectra](reference_informed/{key}_roi_spectra.png)")
    lines.extend(["", "Run from the project directory using a fresh output suffix.", "", "```powershell",
                  "$env:OPENBLAS_NUM_THREADS = '1'", "$env:OMP_NUM_THREADS = '1'",
                  *(f"..\\.venv-cuda\\Scripts\\python.exe -B stage13_5.py {phase} --output outputs/stage13_5_reproduction"
                    for phase in ("prepare", "predict", "evaluate")), "```", ""])
    (directory / "stage13_5_verification_report.md").write_text("\n".join(lines), encoding="utf-8")
