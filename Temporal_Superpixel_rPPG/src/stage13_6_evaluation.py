"""Post-freeze paired comparisons, crop geometry and conditional reference audit."""

from collections import Counter, defaultdict
from functools import lru_cache
import json
from pathlib import Path
import sys
from time import perf_counter

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap
import numpy as np

from src.candidate_signals import Extractor, Settings, runs
from src.evaluation import collapse_duplicates, time_weighted
from src.ground_truth_loader import load_ground_truth
from src.label_storage import iter_label_maps
from src.pulsatility import Config
from src.stage13_2_evaluate import CONDITIONAL, reference_rows
from src.stage13_5_evaluation import ORIGINAL_ROI, PILOT_ROI, WINDOW_TARGETS, save
from src.tracklet_spectra import MIN_OBSERVED, anchors, extract, intervals, shared_interior, spectrum
from stage13_2 import (BOUNDS, METHODS, OUT, PILOT, RECORDINGS, ROOT, hashes, key, peak_memory,
                       read_json, relative, require, rows, sha256_file, verify, write_csv, write_json)
from stage13_3 import LABELS


WIN = ("recording", "grid", "window_index")
RATE = (*WIN, "method", "duration", "weighting", "branch")
LOCAL = (*WIN, "duration", "offset")
REFERENCE = (ROOT.parent / "ground_truth.txt", ROOT.parent / "datasets/recording_02/ground_truth.txt")
PRIOR5 = OUT / "stage13_5/prediction"
STAGE10_CONFIG = OUT / "stage10/stage10_config.json"
PILOT_CONFIG = PILOT / "stage12_config.json"


def ratio(num, den):
    return float(num / den) if den else None


def grouped(records, fields):
    groups = defaultdict(list)
    for row in records:
        groups[key(row, fields)].append(row)
    return groups


def distance(peaks, target):
    return min((abs(p-target) for p in peaks), default=None) if target is not None else None


def reference_integrator(path, maximum_gap):
    data, _ = load_ground_truth(path)
    tt, hr, _ = collapse_duplicates(data["timestamps"], data["heart_rate"])

    @lru_cache(maxsize=None)
    def integrate(start, end):
        return time_weighted(tt, hr, start, end, maximum_gap)

    return integrate


def bounds(row, clock, left, stop):
    start = row["start_seconds"] + row["offset"]
    end = start + row["duration"]
    return max(start, float(clock[left])), min(end, float(clock[stop]))


def anchor_reference(row, clock, accepted, integrate):
    first = row["first_frame"]
    segments = [bounds(row, clock, first + part.start, first + part.stop)
                for part in runs(np.arange(len(accepted)), accepted)]
    segments = [(left, right) for left, right in segments if left < right]
    results = [integrate(left, right) for left, right in segments]
    seconds = sum(right-left for left, right in segments)
    if not seconds or any(result["reference_bpm"] is None for result in results):
        return segments, seconds, None
    return segments, seconds, sum(result["integrated_bpm_seconds"] for result in results)/seconds


def proximity_rows(table, clock, integrate, kind, support=None):
    for r in table:
        if kind == "candidate":
            left, stop = r["support_first"], r["support_stop"]
            a, b = bounds(r, clock, left, stop) if r["supported"] and stop > left else (None, None)
            segments = [] if a is None else [(a, b)]
            seconds = 0. if a is None else b-a
            nominal = None if a is None else integrate(a, b)["reference_bpm"]
        else:
            accepted = support[r["psd_key"]] if r["psd_key"] else np.zeros(0, dtype=bool)
            segments, seconds, nominal = anchor_reference(r, clock, accepted, integrate)
            a, b = (segments[0][0], segments[-1][1]) if segments else (None, None)
        dominant = r.get("predicted_bpm")
        top = json.loads(r.get("top_bpm") or "[]")
        yield r | dict(kind=kind, reference_start=a, reference_end=b, reference_bpm=nominal,
                       reference_segments=segments, reference_support_seconds=seconds,
                       dominant_error=distance([] if dominant is None else [dominant], nominal),
                       top_three_error=distance(top, nominal), top_three_opportunities=len(top))


def summarize_proximity(entries):
    output = []
    fields = ("recording", "grid", "kind", "method", "duration", "population", "weighting")
    for ident, group in grouped(entries, fields).items():
        for metric in ("dominant", "top_three"):
            errors = [r[f"{metric}_error"] for r in group if r[f"{metric}_error"] is not None]
            stats = {}
            for threshold in (3, 5, 10):
                close = sum(e <= threshold + 1e-12 for e in errors)
                stats.update({f"within_{threshold}": close, f"fraction_all_{threshold}": ratio(close, len(group)),
                              f"fraction_available_{threshold}": ratio(close, len(errors))})
            output.append(dict(zip(fields, ident, strict=True), metric=metric, planned=len(group),
                               evaluable=len(errors), reference_available=sum(r["reference_bpm"] is not None for r in group),
                               peak_opportunities=sum(r["top_three_opportunities"] for r in group)
                               if metric == "top_three" else sum(r["predicted_bpm"] is not None for r in group)) | stats)
    return output


def roi_inputs(index):
    raw = rows(ORIGINAL_ROI) if index == 0 else read_json(PILOT_ROI)
    return {r["frame_index"]: r for r in raw}


def crop_spatial(folder, plot_dir, label_dir, clock, membership, windows, provenance):
    valid = grouped((r for r in membership if r["local_rgb"]), LOCAL)
    full = {key(w, WIN): {r["persistent_id"] for r in valid[(*key(w, WIN), 20, 0)]} for w in windows}
    by_frame = defaultdict(list)
    exemplar = defaultdict(list)
    selected = {(w["recording"], w["grid"]): w for w in reversed(windows)}
    for w in windows:
        for d, o, first, stop in anchors(clock, w["start_seconds"]):
            slot = (*key(w, WIN), d, o)
            group = valid[slot]
            added = {r["persistent_id"] for r in group if not r["full_rgb"]}
            long = {r["persistent_id"] for r in group if r["full_rgb"]}
            sets = {"full_window": full[key(w, WIN)], "long_local": long, "all_local": long | added,
                    "added_only": added}
            seconds = intervals(clock, first, stop, w["start_seconds"]+o, w["start_seconds"]+o+d)
            for frame, duration in zip(range(first, stop), seconds, strict=True):
                by_frame[frame].append((slot, sets, duration))
            if d in (4, 8) and o == 4 and w == selected[(w["recording"], w["grid"])]:
                exemplar[(first + stop - 1)//2].append((slot, long, added))
    pixel_rows, seen = [], defaultdict(set)
    for frame, labels, decoder, _ in iter_label_maps(label_dir):
        if frame not in by_frame:
            continue
        known = provenance.get(frame)
        box = known.get("roi_xyxy") if known else None
        if isinstance(box, str):
            box = json.loads(box)
        size, inside = 0, np.zeros(int(labels.max())+1, dtype=int)
        total = np.bincount(labels.ravel(), minlength=len(inside))
        if box is not None:
            require(abs(known["decoder_timestamp_seconds"]-decoder) < 1e-6, ("crop clock", frame))
            x1, y1, x2, y2 = box
            require(0 <= x1 < x2 <= labels.shape[1] and 0 <= y1 < y2 <= labels.shape[0], ("crop bounds", frame))
            roi = labels[y1:y2, x1:x2]
            size = roi.size
            inside = np.bincount(roi.ravel(), minlength=len(inside))
        for slot, groups, dt in by_frame[frame]:
            for pop, ids in groups.items():
                pids = np.array(sorted(ids), dtype=int)
                area = int(total[pids].sum())
                observed = pids[inside[pids] > 0]
                overlap = int(inside[pids].sum())
                seen[(*slot, pop)].update(map(int, observed))
                pixel_rows.append(dict(zip(LOCAL, slot, strict=True), population=pop, frame_index=frame,
                                       decoder_seconds=decoder, interval_seconds=float(dt),
                                       eligible_ids=len(ids), overlapping_ids=len(observed) if size else None,
                                       eligible_pixels=area, crop_pixels=size if size else None,
                                       overlap_pixels=overlap if size else None,
                                       crop_fraction=ratio(overlap, size),
                                       overlapping_ids_fraction=ratio(len(observed), len(ids)) if size else None,
                                       eligible_pixels_in_crop_fraction=ratio(overlap, area) if size else None))
        for slot, long, added in exemplar.get(frame, ()):
            mask_l = np.isin(labels, sorted(long))
            mask_a = np.isin(labels, sorted(added))
            name = f"{slot[0]}_{slot[1]}_{slot[2]}_{slot[3]}s"
            np.savez_compressed(plot_dir / f"{name}_map.npz", labels=labels, long=mask_l, added=mask_a,
                                frame_index=frame)
            fig, ax = plt.subplots(1, 2, figsize=(11, 4))
            cmap = ListedColormap(["#282c34", "#4f9bd1", "#f0ae53"])
            for image, title, panel in zip((mask_l.astype(int), mask_l.astype(int) + 2*mask_a),
                                           ("Long-only", "All-local, added IDs in amber"), ax, strict=True):
                panel.imshow(image, cmap=cmap, vmin=0, vmax=2, interpolation="nearest")
                panel.set_title(title)
                panel.axis("off")
            fig.suptitle(f"{slot[0]} · {slot[1]} · {slot[3]} s anchor · saved frame {frame}")
            save(fig, plot_dir / f"{name}_map.png")
    out = []
    for ident, rr in grouped(pixel_rows, (*LOCAL, "population")).items():
        known = [r for r in rr if r["crop_pixels"] is not None]
        overlap = sum(r["interval_seconds"]*r["overlap_pixels"] for r in known)
        crop = sum(r["interval_seconds"]*r["crop_pixels"] for r in known)
        area = sum(r["interval_seconds"]*r["eligible_pixels"] for r in known)
        summed_duration = sum(r["interval_seconds"] for r in known)
        ids = rr[0]["eligible_ids"]
        geometries = {r["persistent_id"]: r["mean_anchor_area"] for r in valid[ident[:-1]]}
        population = ident[-1]
        select = (full[ident[:3]] if population == "full_window" else
                  {r["persistent_id"] for r in valid[ident[:-1]]
                   if population == "all_local" or r["full_rgb"] == (population == "long_local")})
        sizes = [geometries[pid] for pid in select if pid in geometries]
        out.append(dict(zip((*LOCAL, "population"), ident, strict=True), eligible_ids=ids,
                        frames=len(rr), frames_with_crop=len(known), supported_crop_seconds=summed_duration,
                        overlapping_ids=len(seen[ident]) if known else None,
                        overlapping_ids_fraction=ratio(len(seen[ident]), ids) if known else None,
                        overlap_pixel_seconds=overlap, crop_pixel_seconds=crop, eligible_pixel_seconds=area,
                        crop_pixel_area_time_fraction=ratio(overlap, crop),
                        eligible_pixel_area_time_in_crop=ratio(overlap, area),
                        mean_frame_crop_fraction=ratio(sum(r["crop_fraction"] for r in known), len(known)),
                        mean_eligible_area=float(np.mean(sizes)) if sizes else None))
    return pixel_rows, out


def roi_spectra(cfg, windows, clock, provenance, integrate, targets):
    fps = windows[0]["fps"]
    settings = Settings(**(cfg["candidate"] | {"fps": fps}))
    spectral = Config(**(cfg["spectral"] | {"fps": fps}))
    rgb = np.full((len(clock), 3), np.nan)
    for frame, r in provenance.items():
        require(abs(r["decoder_timestamp_seconds"]-clock[frame]) < 1e-6, ("ROI RGB clock mismatch", frame))
        if r.get("roi_xyxy"):
            values = [r.get(f"mean_{c}") for c in "rgb"]
            if None not in values:
                rgb[frame] = values
    trace = extract(Extractor(settings), np.arange(len(clock)), rgb, spectral)
    detail, power = [], {}
    for w in windows:
        for d, o, left, stop in anchors(clock, w["start_seconds"]):
            segment, supported = shared_interior(trace, left, stop, int(np.ceil(MIN_OBSERVED*(stop-left))))
            n = segment.stop-segment.start
            r = w | dict(duration=d, offset=o, anchor_first=left, anchor_stop=stop)
            a, b = bounds(r, clock, segment.start, segment.stop) if n else (None, None)
            nominal = targets[key(w, WIN)] if d == 20 else integrate(a, b)["reference_bpm"] if n else None
            for method in METHODS:
                state, psd = (spectrum(trace[method][1][segment], spectral) if supported else
                              ("insufficient_shared_interior", None))
                detail.append(r | dict(method=method, support_samples=n, support_first=segment.start,
                                       support_stop=segment.stop, reference_bpm=nominal, spectrum_status=state,
                                       predicted_bpm=psd.peak["predicted_bpm"] if psd else None,
                                       top_bpm=psd.peak["top_bpm"] if psd else [],
                                       bin_spacing_bpm=60*psd.spacing if psd else None))
                if psd is not None:
                    power[f"{w['grid']}_{w['window_index']}_{d}_{o}_{method}"] = np.stack((psd.frequency, psd.mass))
    return detail, power


def rates_and_pairs(rates, targets):
    detail, paired, metrics = [], [], []
    for row in rates:
        target = targets[key(row, WIN)]
        prediction = row["predicted_bpm"]
        error = prediction-target if prediction is not None and target is not None else None
        detail.append(row | dict(reference_bpm=target, strict_reference_bpm=None, strict_signed_error=None,
                                 signed_error=error, within_5=error is not None and abs(error) <= 5+1e-12,
                                 evaluation_policy=CONDITIONAL))
    fields = ("recording", "grid", "method", "duration", "weighting", "branch")
    primary = [r | dict(recording="both_development", grid="primary") for r in detail if r["grid"] == "primary"]
    for ident, group in grouped(detail + primary, fields).items():
        errors = [r["signed_error"] for r in group if r["signed_error"] is not None]
        available = sum(r["predicted_bpm"] is not None for r in group)
        near = sum(r["within_5"] for r in group)
        metrics.append(dict(zip(fields, ident, strict=True), planned=len(group), available=available,
                            abstentions=len(group)-available, evaluable=len(errors), within_5=near,
                            within_5_fraction=ratio(near, len(group)), incorrect_resolved=len(errors)-near,
                            mae=float(np.mean(np.abs(errors))) if errors else None,
                            rmse=float(np.sqrt(np.mean(np.square(errors)))) if errors else None,
                            bias=float(np.mean(errors)) if errors else None))
    by_key = {key(r, RATE): r for r in detail}
    for r in detail:
        if r["branch"] not in ("T-all", "T-long"):
            continue
        compare = (("T-long", r["duration"]), ("T-new", r["duration"])) if r["branch"] == "T-all" else (("T20", 20),)
        for branch, duration in compare:
            match = r | dict(branch=branch, duration=duration)
            baseline = by_key[key(match, RATE)]
            left, right = baseline["signed_error"], r["signed_error"]
            both = None not in (left, right)
            paired.append({k: r[k] for k in (*WIN, "method", "duration", "weighting", *BOUNDS)}
                          | dict(comparison=r["branch"], control=branch, control_duration=duration,
                                 control_bpm=baseline["predicted_bpm"], comparison_bpm=r["predicted_bpm"],
                                 control_reason=baseline["reason"], comparison_reason=r["reason"],
                                 control_error=left, comparison_error=right, both_resolved=both,
                                 absolute_error_delta=abs(right)-abs(left) if both else None,
                                 within_5_gain=r["within_5"] and not baseline["within_5"],
                                 within_5_loss=baseline["within_5"] and not r["within_5"],
                                 wrong_new=left is None and right is not None and not r["within_5"]))
    return detail, metrics, paired


def shared_candidate_pairs(detail):
    """Compare local and 20 s evidence for the same ID against the same local target."""
    full = {key(r, (*WIN, "method", "persistent_id")): r for r in detail if r["duration"] == 20}
    for r in detail:
        if r["duration"] == 20 or not r["full_rgb"]:
            continue
        previous = full[key(r, (*WIN, "method", "persistent_id"))]
        target = r["reference_bpm"]
        dom = previous.get("predicted_bpm")
        old_errors = (distance([] if dom is None else [dom], target),
                      distance(json.loads(previous.get("top_bpm") or "[]"), target))
        for metric, lhs in zip(("dominant", "top_three"), old_errors, strict=True):
            rhs = r[f"{metric}_error"]
            result = {name: r[name] for name in (*LOCAL, "method", "persistent_id", "reference_bpm")}
            result.update(metric=metric, full_error=lhs, local_error=rhs, matched=None not in (lhs, rhs))
            for threshold in (3, 5, 10):
                result[f"gain_{threshold}"] = rhs is not None and rhs <= threshold and (lhs is None or lhs > threshold)
                result[f"loss_{threshold}"] = lhs is not None and lhs <= threshold and (rhs is None or rhs > threshold)
            yield result


def stage135_comparison(directory):
    saved = read_json(OUT / "stage13_5/frozen_config.json")["clips"]
    output = []
    for clip in saved:
        old = PRIOR5 / clip["clip"]
        rec = clip["recording"]
        pred = directory / "prediction" / rec
        membership = [r for r in rows(pred / "membership.csv.gz")
                      if r["grid"] == "primary" and r["window_index"] == clip["window_index"] and r["local_rgb"]]
        historical_full = {r["persistent_id"] for r in rows(old / "cohort_survival.csv")}
        now_full = {r["persistent_id"] for r in membership if r["duration"] == 20}
        require(historical_full == now_full, ("Stage 13.5 full RGB mismatch", clip["clip"]))
        features = [r for r in rows(pred / "tracklet_features.csv.gz")
                    if r["grid"] == "primary" and r["window_index"] == clip["window_index"]]
        for path in sorted(old.glob("tracklet_*_features.csv")):
            earlier = list(rows(path))
            if not earlier:
                continue
            first, duration = earlier[0]["first_frame"], earlier[0]["duration_seconds"]
            for method in METHODS:
                before = [r for r in earlier if r["method"] == method and not r["full_window_eligible"]]
                after = [r for r in features if r["method"] == method and r["duration"] == duration
                         and r["anchor_first"] == first and r["added"]]
                output.append(dict(clip=clip["clip"], anchor_first=first, duration=duration, method=method,
                                   exact_full_ids=len(now_full), stage13_5_seeded=len(before),
                                   stage13_5_spectra=sum(r["spectrum_status"] == "valid" for r in before),
                                   stage13_6_complete_rgb=len(after),
                                   stage13_6_spectra=sum(r["spectrum_status"] == "valid_psd" for r in after)))
    return output


def figures(directory, plot_dir, crops, rates, pairs, roi_power):
    for rec in RECORDINGS:
        folder = directory / "prediction" / rec.name
        lifespan = list(rows(folder / "lifetimes.csv.gz"))
        fig, ax = plt.subplots(figsize=(7, 3))
        maximum = max(r["run_seconds"] for r in lifespan)
        ax.hist([r["run_seconds"] for r in lifespan], bins=np.geomspace(.025, maximum*1.01, 35),
                color="#386f95")
        for seconds in (4, 8, 20):
            ax.axvline(seconds, color="#a85c28", linewidth=1)
        ax.set(xscale="log", yscale="log", xlabel="Contiguous observed lifetime (s)", ylabel="Region-ID runs",
               title=rec.name)
        save(fig, plot_dir / f"{rec.name}_lifetimes.png")
        archived = list(rows(folder / "anchors.csv.gz"))
        final = list(rows(folder / "rates.csv.gz"))
        with np.load(folder / "spectra.npz", allow_pickle=False) as psds:
            grid = psds["grid_hz"] * 60
            for grid_name in rec.grid_anchors:
                for method in METHODS:
                    planned = [r for r in final if r["grid"] == grid_name and r["method"] == method
                               and r["weighting"] == "equal"]
                    windows = sorted({r["window_index"] for r in planned})
                    fig, aa = plt.subplots(len(windows), 2, figsize=(11, 2.2*len(windows)), squeeze=False)
                    for idx, axes in zip(windows, aa, strict=True):
                        for d, ax in zip((4, 8), axes, strict=True):
                            select = [r for r in planned if r["window_index"] == idx and r["duration"] == d]
                            local = [r for r in archived if r["grid"] == grid_name and r["method"] == method
                                     and r["window_index"] == idx and r["duration"] == d and r["branch"] == "T-all"
                                     and r["weighting"] == "equal" and r["psd_key"]]
                            for r in local:
                                ax.plot(grid, psds[r["psd_key"]][0], color="gray", alpha=.30)
                            for r in select:
                                if r["psd_key"]:
                                    status = " · abstained" if r["predicted_bpm"] is None else ""
                                    ax.plot(grid, psds[r["psd_key"]][0], label=r["branch"]+status)
                            ax.set(title=f"Window {idx} · {d} s · {len(local)} all-local anchor PSDs",
                                   xlabel="BPM", ylabel="Grid mass")
                            if select and ax.lines:
                                ax.legend(fontsize=7)
                    fig.tight_layout()
                    save(fig, plot_dir / f"{rec.name}_{grid_name}_{method}_spectra.png")
    for (rec, grid_name, duration), entries in grouped(
            (r for r in crops if r["duration"] in (4, 8)), ("recording", "grid", "duration")).items():
        fig, ax = plt.subplots(figsize=(9, 3))
        for (population,), sample in grouped(entries, ("population",)).items():
            sample.sort(key=lambda r: (r["window_index"], r["offset"]))
            ax.plot([r["crop_pixel_area_time_fraction"] if r["crop_pixel_area_time_fraction"] is not None
                     else np.nan for r in sample], ".-", label=population)
        ax.set(title=f"{rec} · {grid_name} · {duration} s", ylabel="Crop pixel-area-time fraction",
               xlabel="Anchor in window order")
        ax.legend(fontsize=8)
        save(fig, plot_dir / f"{rec}_{grid_name}_{duration}s_crop.png")
    for (rec, grid_name), group in grouped(rates, ("recording", "grid")).items():
        selected = [r for r in group if r["weighting"] in ("equal", "historical")]
        fig, axes = plt.subplots(2, 2, figsize=(12, 7), sharex=True)
        for i, method in enumerate(METHODS):
            sample = [r for r in selected if r["method"] == method]
            for (branch, duration), series in grouped(sample, ("branch", "duration")).items():
                x = [r["start_seconds"] for r in series]
                axes[i, 0].plot(x, [r["predicted_bpm"] for r in series], ".-", label=f"{branch} {duration}s")
                if "coverage" in series[0]:
                    axes[i, 1].plot(x, [r.get("coverage") for r in series], ".-", label=f"{branch} {duration}s")
            targets = {r["start_seconds"]: r["reference_bpm"] for r in sample}
            axes[i, 0].plot(targets.keys(), targets.values(), "kx--", label="Nominal-zero HR")
            axes[i, 0].set(ylabel=f"{method.upper()} rate (BPM)")
            axes[i, 1].set(ylabel=f"{method.upper()} time coverage", ylim=(0, 1.05))
        axes[0, 0].legend(fontsize=7, ncol=2)
        fig.supxlabel("Historical window start (s)")
        save(fig, plot_dir / f"{rec}_{grid_name}_rates.png")
    matched = [r for r in pairs if r["comparison"] == "T-all" and r["control"] == "T-long"
               and r["weighting"] == "equal" and r["both_resolved"]]
    fig, ax = plt.subplots(figsize=(9, 4))
    for i, (ident, group) in enumerate(grouped(matched, ("recording", "grid", "duration", "method")).items()):
        ax.scatter([r["absolute_error_delta"] for r in group], [i]*len(group), s=22)
        ax.text(.99, i, " · ".join(map(str, ident)), transform=ax.get_yaxis_transform(),
                ha="right", va="bottom", fontsize=7)
    ax.axvline(0, color="black", lw=1)
    ax.set(xlabel="T-all minus T-long absolute error (BPM)", ylabel="Matched group", yticks=[])
    save(fig, plot_dir / "matched_rate_differences.png")
    with np.load(directory / "synthetic_spectra.npz", allow_pickle=False) as data:
        names = [k for k in data.files if k.endswith("_T-all")]
        fig, axes = plt.subplots(len(names), 1, figsize=(8, 1.7*len(names)), sharex=True)
        for ax, name in zip(np.atleast_1d(axes), names, strict=True):
            ax.plot(data["grid_hz"]*60, data[name][0])
            ax.set_title(name.removesuffix("_T-all").replace("_", " "), fontsize=9)
        fig.supxlabel("BPM")
        fig.tight_layout()
        save(fig, plot_dir / "synthetic_control_spectra.png")
    for rec, power in roi_power.items():
        fig, axes = plt.subplots(1, 3, figsize=(12, 3))
        for duration, ax in zip((4, 8, 20), axes, strict=True):
            for name, spec in power.items():
                if int(name.split("_")[2]) == duration:
                    ax.plot(spec[0]*60, spec[1], alpha=.22)
            ax.set(title=f"{duration} s", xlabel="BPM")
        axes[0].set_ylabel("Native bin mass")
        fig.suptitle(f"{rec} historical crop control")
        save(fig, plot_dir / f"{rec}_roi_control.png")


def check_seal(directory, frozen):
    for values in frozen.values():
        verify(values)
    actual = {relative(p) for p in (directory / "prediction").rglob("*") if p.is_file()}
    require(actual == set(frozen["files"]), "prediction file set differs from the seal")


def evaluate(directory):
    started = perf_counter()
    frozen_path = directory / "prediction_freeze.json"
    frozen = read_json(frozen_path)
    check_seal(directory, frozen)
    reg = read_json(directory / "preregistration.json")
    cfg = read_json(directory / "frozen_config.json")
    verify(reg["preserved"])
    additional = {*REFERENCE, *WINDOW_TARGETS, ORIGINAL_ROI, PILOT_ROI, STAGE10_CONFIG, PILOT_CONFIG,
                  OUT / "stage13_5/frozen_config.json"}
    allowed = {ROOT.parent / name for block in (*frozen.values(), reg["preserved"], reg["deferred_archive_checks"])
               for name in block} | additional
    opened = set()

    def receipt(event, args):
        if event != "open" or isinstance(args[0], int):
            return
        p = Path(args[0]).resolve()
        if p.is_relative_to(ROOT.parent) and not p.is_relative_to(directory):
            require(p in allowed, ("unexpected post-freeze workspace open", p))
            opened.add(relative(p))

    sys.addaudithook(receipt)
    verify(reg["deferred_archive_checks"])
    reference_digests = hashes(additional)
    caps = [read_json(STAGE10_CONFIG)["max_interpolation_support_gap_seconds"],
            read_json(PILOT_CONFIG)["max_reference_gap"]]
    folder, plots = directory / "reference_informed", directory / "plots"
    folder.mkdir()
    plots.mkdir()
    target_archive = {}
    for r in reference_rows().values():
        if r["variant"] == "V1" and r["evaluation_policy"] == CONDITIONAL:
            target_archive.setdefault(key(r, WIN), []).append(r)
    targets = {}
    for w in cfg["windows"]:
        ident = key(w, WIN)
        entries = target_archive[ident]
        require(len(entries) == 2 and all(key(e, BOUNDS) == key(w, BOUNDS) for e in entries)
                and entries[0]["reference_bpm"] == entries[1]["reference_bpm"],
                ("frozen reference bounds or method mismatch", ident))
        targets[ident] = entries[0]["reference_bpm"]
    rates = list(rows(directory / "prediction/historical_rates.csv"))
    crops, spatial, proximity, shared, roi = [], [], [], [], []
    roi_power = {}
    for i, (recording, labels, ref, cap) in enumerate(zip(RECORDINGS, LABELS, REFERENCE, caps, strict=True)):
        w = [item for item in cfg["windows"] if item["recording"] == recording.name]
        pred = directory / "prediction" / recording.name
        with np.load(pred / "clock.npz", allow_pickle=False) as source:
            clock = source["times"][:, 0]
        integration = reference_integrator(ref, cap)
        for window in w:
            documented = targets[key(window, WIN)]
            integrated = integration(window["start_seconds"], window["end_seconds"])["reference_bpm"]
            require((integrated is None and documented is None) or
                    (None not in (integrated, documented) and abs(integrated - documented) < 1e-9),
                    ("reintegrated 20 s target differs from frozen reference", key(window, WIN)))
        records = list(rows(pred / "membership.csv.gz"))
        features = list(rows(pred / "tracklet_features.csv.gz"))
        rates.extend(rows(pred / "rates.csv.gz"))
        local = list(proximity_rows(features, clock, integration, "candidate"))
        for r in local:
            r.update(population="added_only" if r["added"] else "shared_long", weighting="native")
        proximity.extend(local)
        shared.extend(shared_candidate_pairs(local))
        with np.load(pred / "anchor_support.npz", allow_pickle=False) as support:
            for r in proximity_rows(rows(pred / "anchors.csv.gz"), clock, integration, "anchor", support):
                proximity.append(r | dict(population=r["branch"]))
        provenance = roi_inputs(i)
        spatial_detail, crop_stats = crop_spatial(folder, plots, labels, clock, records, w, provenance)
        spatial.extend(spatial_detail)
        crops.extend(crop_stats)
        controls, control_spectra = roi_spectra(cfg, w, clock, provenance, integration, targets)
        roi.extend(controls)
        roi_power[recording.name] = control_spectra
        np.savez_compressed(folder / f"{recording.name}_roi_spectra.npz", **control_spectra)
        print(f"{recording.name}: verified {len(w)} targets and measured {len(crop_stats)} anchor-population crop rows.",
              flush=True)
    detail, metrics, paired = rates_and_pairs(rates, targets)
    prox_counts = summarize_proximity(proximity)
    cross_stage = stage135_comparison(directory)
    for filename, table in (("crop_by_frame.csv.gz", spatial), ("crop_by_anchor.csv", crops),
                            ("conditional_rates.csv", detail), ("rate_metrics.csv", metrics),
                            ("matched_rates.csv", paired), ("proximity.csv.gz", proximity),
                            ("proximity_counts.csv", prox_counts), ("matched_shared_ids.csv.gz", shared),
                            ("historical_roi_control.csv", roi), ("stage13_5_feasibility.csv", cross_stage)):
        write_csv(folder / filename, table)
    figures(directory, plots, crops, detail, paired, roi_power)
    check_seal(directory, frozen)
    verify(reg["preserved"])
    verify(reg["deferred_archive_checks"])
    verify(reference_digests)
    write_json(folder / "access_receipt.json",
               dict(prediction_freeze_sha256=sha256_file(frozen_path), audited_workspace_opens=sorted(opened),
                    reference_inputs=reference_digests, held_out_payload_access=False))
    run = read_json(directory / "prediction/run.json")
    synth = list(rows(directory / "synthetic_controls.csv"))
    summary = dict(status="complete", windows=len(cfg["windows"]), recordings=run["recordings"], tests=reg["tests"],
                   preserved=len(reg["preserved"]), deferred_archive_checks=len(reg["deferred_archive_checks"]),
                   prediction_artifacts=len(frozen["files"]), input_digests=len(frozen["inputs"]),
                   strict_evaluable_hr_errors=0, held_out_payload_access=False, synthetic_false_positives=[
                       r["fixture"] + "/" + r["branch"] for r in synth if r["false_positive"]],
                   metrics=metrics, preparation_seconds=reg["preparation_seconds"],
                   preparation_peak_bytes=reg["preparation_peak_bytes"], prediction_seconds=run["seconds"],
                   prediction_peak_bytes=run["peak_bytes"], evaluation_seconds=perf_counter()-started,
                   evaluation_peak_bytes=peak_memory())
    write_json(directory / "stage13_6_summary.json", summary)
    report(directory, summary, crops, proximity, paired, roi, cross_stage)
    print(f"Completed and verified {len(cfg['windows'])} historical windows.", flush=True)


def report(directory, summary, crops, proximity, paired, roi, cross_stage):
    def fmt(value, digits=1):
        return "—" if value is None else f"{value:.{digits}f}"

    def percent(value):
        return "—" if value is None else f"{100*value:.1f}%"

    def near(r):
        return r["predicted_bpm"] is not None and r["reference_bpm"] is not None and (
            abs(r["predicted_bpm"]-r["reference_bpm"]) <= 5+1e-12)

    lines = ["# Stage 13.6 · Lifetime bias and short-tracklet spectral aggregation", "",
             "The primary results cover eight historical 20 s windows across two development recordings. "
             "Five overlapping, 1 s-offset recording_02 windows provide sensitivity. Reported HR uses the "
             "historical nominal-zero assumption. Physical synchronization remains unverified. Strict HR "
             "errors are unavailable. All rates use aggregate spectra without waveform reconstruction.", "",
             "## 1. Eligibility and conventional crop coverage", "",
             "| Recording | Grid | Duration | Added ID-anchor memberships | Distinct added IDs | "
             "Long-only crop area-time | All-local crop area-time | Added-only crop area-time |",
             "|---|---|---:|---:|---:|---:|---:|---:|"]
    populations = grouped((r for r in crops if r["duration"] in (4, 8)), ("recording", "grid", "duration"))
    unique = defaultdict(set)
    for r in proximity:
        if r["kind"] == "candidate" and r["added"]:
            unique[r["recording"], r["grid"], r["duration"]].add(r["persistent_id"])
    for ident, group in sorted(populations.items()):
        result = {}
        for pop in ("long_local", "all_local", "added_only"):
            selected = [r for r in group if r["population"] == pop]
            result[pop] = ratio(sum(r["overlap_pixel_seconds"] for r in selected),
                                sum(r["crop_pixel_seconds"] for r in selected))
        count = sum(r["eligible_ids"] for r in group if r["population"] == "added_only")
        lines.append(f"| {ident[0]} | {ident[1]} | {ident[2]} s | {count} | {len(unique[ident])} | "
                     f"{percent(result['long_local'])} | {percent(result['all_local'])} | "
                     f"{percent(result['added_only'])} |")
    lines.extend(["", "Crop figures are union-mask pixel-area-time ratios over saved frames with available crop "
                  "geometry. Repeated IDs and overlapping anchors reuse observations. Crop intersection does "
                  "not establish tissue identity.", "",
                  "Stage 13.5 full-window RGB IDs were reproduced exactly in its three windows. Its short-tracklet "
                  "comparison used a fixed motion-compensated cohort, anchor-only extraction and nonoverlapping "
                  "8 s starts. Stage 13.6 uses whole-mask RGB, native contiguous context and 4 s-spaced 8 s starts. "
                  "The table below compares only common anchors and shows why short-tracklet denominators differ.", "",
                  "| Historical clip | Duration | Method | 13.5 spectra / seeded added IDs | "
                  "13.6 PSDs / complete added RGB IDs |", "|---|---:|---|---:|---:|"])
    for (clip, duration, method), g in sorted(grouped(cross_stage, ("clip", "duration", "method")).items()):
        sums = [sum(r[f] for r in g) for f in ("stage13_5_spectra", "stage13_5_seeded",
                                               "stage13_6_spectra", "stage13_6_complete_rgb")]
        lines.append(f"| {clip} | {duration} s | {method} | {sums[0]}/{sums[1]} | {sums[2]}/{sums[3]} |")
    lines.extend(["", "## 2. Short-only spectral evidence", "",
                  "| Recording | Grid | Duration | Method | Population | PSD / RGB memberships | "
                  "Dominant within 5 / evaluable | Top-three within 5 / evaluable | Median bin spacing (BPM) |",
                  "|---|---|---:|---|---|---:|---:|---:|---:|"])
    candidates = (r for r in proximity if r["kind"] == "candidate" and r["duration"] in (4, 8))
    for ident, group in sorted(grouped(candidates, ("recording", "grid", "duration", "method", "population")).items()):
        psds = [r for r in group if r["spectrum_status"] == "valid_psd"]
        fields = []
        for f in ("dominant_error", "top_three_error"):
            e = [r[f] for r in group if r[f] is not None]
            fields.append(f"{sum(x<=5+1e-12 for x in e)}/{len(e)}")
        spacing = fmt(float(np.median([r["bin_spacing_bpm"] for r in psds]))) if psds else "—"
        lines.append(f"| {' | '.join(map(str, ident))} | {len(psds)}/{len(group)} | {' | '.join(fields)} | {spacing} |")
    lines.extend(["", "Five BPM is narrower than a typical local bin. The 0.6 BPM display-grid increment does "
                  "not change the native resolution. Top-three proximity has multiple chance opportunities. "
                  "A candidate can have a valid PSD while its dominant peak is unresolved. Exports provide "
                  "3, 5 and 10 BPM denominators, same-ID contrasts, and added-population weight and peak shares.", "",
                  "## 3. Rate accuracy and coverage", ""])
    for grid in ("primary", "secondary"):
        lines.extend([f"### {grid.capitalize()} grid", "",
                      "| Recording | Method | Duration | Branch | Weight | Rates / planned | Within 5 / planned | "
                      "Incorrect rates | MAE | RMSE | Bias |",
                      "|---|---|---:|---|---|---:|---:|---:|---:|---:|---:|"])
        for r in sorted((m for m in summary["metrics"] if m["grid"] == grid),
                        key=lambda m: key(m, ("recording", "method", "duration", "weighting", "branch"))):
            if r["recording"] == "both_development":
                continue
            lines.append(f"| {r['recording']} | {r['method']} | {r['duration']} s | {r['branch']} | "
                         f"{r['weighting']} | {r['available']}/{r['planned']} | {r['within_5']}/{r['planned']} | "
                         f"{r['incorrect_resolved']} | {fmt(r['mae'])} | {fmt(r['rmse'])} | {fmt(r['bias'])} |")
        lines.append("")
    lines.extend(["## 4. Paired effects of added IDs and duration", "",
                  "| Recording | Grid | Duration | Method | Contrast | Matched rates / windows | "
                  "Within-5 gains / losses | Newly wrong rates | Matched mean absolute-error change (BPM) |",
                  "|---|---|---:|---|---|---:|---:|---:|---:|"])
    contrast = (r for r in paired if r["weighting"] == "equal" and r["control"] != "T-new")
    cells = {}
    for ident, group in sorted(grouped(contrast, ("recording", "grid", "duration", "method", "comparison",
                                                  "control")).items()):
        deltas = [r["absolute_error_delta"] for r in group if r["both_resolved"]]
        gain, loss, wrong = (sum(r[k] for r in group) for k in ("within_5_gain", "within_5_loss", "wrong_new"))
        mean = float(np.mean(deltas)) if deltas else None
        cells[ident] = (gain, loss, wrong, mean)
        lines.append(f"| {' | '.join(map(str, ident[:4]))} | {ident[4]} vs {ident[5]} | "
                     f"{len(deltas)}/{len(group)} | {gain}/{loss} | {wrong} | {fmt(mean, 2)} |")
    lines.extend(["", "Negative matched changes favor the first branch. Gains and losses also count changes "
                  "in availability. The matched export retains each exact window, both reasons and both weights.", "",
                  "### Historical crop control", "",
                  "| Recording | Grid | Duration | Method | Resolved / planned | Within 5 / planned |",
                  "|---|---|---:|---|---:|---:|"])
    for ident, group in sorted(grouped(roi, ("recording", "grid", "duration", "method")).items()):
        lines.append(f"| {' | '.join(map(str, ident))} | "
                     f"{sum(r['predicted_bpm'] is not None for r in group)}/{len(group)} | "
                     f"{sum(map(near, group))}/{len(group)} |")
    primary_added = [v for k, v in cells.items() if k[1] == "primary" and k[4] == "T-all"]
    primary_duration = [v for k, v in cells.items() if k[1] == "primary" and k[4] == "T-long"]
    lines.extend(["", "The crop control applies the same filter and shared support to cached crop RGB. Detection "
                  "gaps restart CHROM phase and shorten usable context.", "",
                  "## 5. Decision", "",
                  f"Adding IDs yielded {sum(v[0] for v in primary_added)} within-5 gains and "
                  f"{sum(v[1] for v in primary_added)} losses across the equal-weight primary duration-method "
                  f"contrasts, with {sum(v[2] for v in primary_added)} newly wrong rates. Holding IDs fixed and "
                  f"shortening duration yielded {sum(v[0] for v in primary_duration)} gains and "
                  f"{sum(v[1] for v in primary_duration)} losses relative to T20. These are repeated contrasts "
                  "of the same eight windows.", "",
                  f"The rate rule emitted {len(summary['synthetic_false_positives'])} false positives in "
                  "pulse-free fixture-branch combinations. The fragmented pulse and phase/polarity "
                  "controls show that rate recovery is possible when added tracklets contain shared pulse evidence. "
                  "The periodic nuisance controls show that the same rule can favor a nuisance peak. "
                  "An independent development recording with documented physical synchronization is the "
                  "most defensible next experiment. It can determine whether the added spectra carry usable "
                  "pulse evidence and support a later bounded comparison of tracklet discrimination or temporally "
                  "propagated segmentation. No branch is promoted.", "",
                  "## 6. Integrity and runtime", "",
                  f"{summary['tests']['synthetic']} new synthetic tests and "
                  f"{summary['tests']['existing_regression']} existing regressions passed. "
                  f"Verified {summary['preserved']} archived digests at preparation and evaluation entry and exit. "
                  f"Verified {summary['deferred_archive_checks']} sensitive archived digests against their historical "
                  f"seals after the prediction freeze. Rechecked all {summary['prediction_artifacts']} sealed "
                  f"prediction artifacts and {summary['input_digests']} cache and configuration inputs. "
                  "T0 rates and status agreed exactly with archived F0 replay. H3 uses the unchanged archived "
                  "Stage 13.4 results. Recordings 03 and 04 remained inventory-only, and the run used zero video "
                  "decodes, flow, segmentation or tracking calls.", "",
                  "| Phase | Wall seconds | Peak process working set (MiB) |", "|---|---:|---:|"])
    for phase in ("preparation", "prediction", "evaluation"):
        lines.append(f"| {phase.capitalize()} | {summary[f'{phase}_seconds']:.1f} | "
                     f"{summary[f'{phase}_peak_bytes']/2**20:.1f} |")
    lines.extend(["", "Preparation time includes test subprocess completion. Peak working set is measured in each "
                  "phase's Python process. Raw Stage 5 sensitivity was omitted. Reference-free numeric maps use "
                  "saved IDs at identical frames, and no image was synthesized.", "",
                  "[Summary](stage13_6_summary.json) · [Preregistration](preregistration.json) · "
                  "[Frozen config](frozen_config.json) · [Input manifest](input_manifest.json) · "
                  "[Prediction freeze](prediction_freeze.json) · [Prediction reads](prediction/access_receipt.json) · "
                  "[Post-freeze reads](reference_informed/access_receipt.json)", "",
                  "[Conditional rates](reference_informed/conditional_rates.csv) · "
                  "[Exact paired windows](reference_informed/matched_rates.csv) · "
                  "[Crop coverage](reference_informed/crop_by_anchor.csv) · "
                  "[Signal opportunity counts](reference_informed/proximity_counts.csv) · "
                  "[Historical feasibility](reference_informed/stage13_5_feasibility.csv) · "
                  "[Plots](plots) · [Synthetic results](synthetic_controls.csv)", "",
                  "Run from the project directory with an unused output suffix.", "", "```powershell",
                  "$env:OPENBLAS_NUM_THREADS = '1'", "$env:OMP_NUM_THREADS = '1'",
                  "..\\.venv-cuda\\Scripts\\python.exe -B stage13_6.py prepare --output outputs/stage13_6_repro",
                  "..\\.venv-cuda\\Scripts\\python.exe -B stage13_6.py predict --output outputs/stage13_6_repro",
                  "..\\.venv-cuda\\Scripts\\python.exe -B stage13_6.py evaluate --output outputs/stage13_6_repro",
                  "```", ""])
    (directory / "stage13_6_verification_report.md").write_text("\n".join(lines), encoding="utf-8")
