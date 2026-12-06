"""Decode bounded clips, audit fixed support, and freeze candidate evidence."""

from collections import Counter
from hashlib import sha256
from time import perf_counter

import cv2
import numpy as np

from src.candidate_signals import Extractor, Settings, check_timing, runs
from src.pulsatility import Config, _spectrum
from src.recovery import postfilter
from src.spatial_pooling import measure
from src.stable_pixel_support import advance, bilinear, dense_geometry, enough, interior, rgb_metrics, seed
from src.video_loader import sequential_video_frames
from stage13_2 import (ROOT, TIMES, clock_data, raw_rows, read_json, require, sha256_file,
                       write_csv, write_json)


def read_rgb(recording, times, left, stop):
    table = [{} for _ in range(stop - left)]
    for row in raw_rows(recording.rgb_file):
        frame, pid = int(row["frame_index"]), int(row["persistent_id"])
        if not left <= frame < stop:
            continue
        entries = table[frame - left]
        require(pid not in entries and tuple(float(row[k]) for k in TIMES) == tuple(times[frame]),
                ("RGB cache timestamp or duplicate", frame, pid))
        valid = row["observation_valid"] == "True"
        rgb = [float(row[f"mean_{c}"]) if valid else np.nan for c in "rgb"]
        entries[pid] = int(row["area_pixels"]), rgb
    return table


def stream_maps(directory, left, stop, times):
    manifest = read_json(directory / "manifest.json")
    for chunk in manifest["chunks"]:
        first = chunk["first_frame"]
        if first >= stop or chunk["last_frame"] < left:
            continue
        path = directory / chunk["filename"]
        require(sha256_file(path) == chunk["file_sha256"], ("historical chunk digest", path))
        with np.load(path, allow_pickle=False) as source:
            maps = source["maps"]
            require(list(maps.shape) == chunk["shape"] and maps.dtype == np.int32
                    and source["frame_indices"].tolist() == chunk["frame_indices"]
                    and np.array_equal(source["decoder_timestamps"], times[first:first+len(maps), 0])
                    and np.array_equal(source["nominal_timestamps"], times[first:first+len(maps), 1]),
                    ("label metadata", path))
            for index in range(max(first, left), min(first + len(maps), stop)):
                local = index - first
                labels = maps[local]
                digest = sha256(labels.tobytes()).hexdigest()
                require(digest == chunk["frame_map_sha256"][local], ("numeric label digest", index))
                yield index, labels, digest


class Cohort:
    def __init__(self, start, stop, labels, mask):
        self.start, self.stop = start, stop
        self.anchor, self.ids = seed(labels, mask)
        self.xy = self.anchor.copy()
        self.coords = {}
        self.colors = {}
        self.failures = {}
        self.residuals = {}
        self.inside_id = {}
        self.anchor_ids = np.unique(labels)

    def record(self, index, frame, labels, failure=None, residual=None):
        self.coords[index] = self.xy.copy()
        live = np.isfinite(self.xy).all(axis=1)
        colors = np.full((len(live), 3), np.nan, dtype=np.float32)
        colors[live] = bilinear(frame, self.xy[live])[:, ::-1]
        self.colors[index] = colors
        x, y = np.floor(self.xy[live] + .5).astype(np.intp).T
        same = np.zeros(len(live), dtype=bool)
        same[live] = labels[y, x] == self.ids[live]
        self.inside_id[index] = same
        self.failures[index] = np.zeros(len(live), np.uint8) if failure is None else failure
        self.residuals[index] = np.full(len(live), np.nan, np.float32) if residual is None else residual

    def step(self, index, frame, labels, forward, backward):
        self.xy, failures, residuals = advance(self.xy, forward, backward)
        self.record(index, frame, labels, failures, residuals)

    def samples(self, pid):
        seeded = np.flatnonzero(self.ids == pid)
        survivors = seeded[np.isfinite(self.coords[self.stop - 1][seeded]).all(axis=1)]
        counts, values, details = [], [], []
        for t in sorted(self.coords):
            xy = self.coords[t][seeded]
            live = np.isfinite(xy).all(axis=1)
            inside = self.inside_id[t][seeded]
            failure = self.failures[t][seeded]
            residual = self.residuals[t][seeded]
            rgb = self.colors[t][survivors]
            count = int(np.isfinite(rgb).all(axis=1).sum())
            counts.append(count)
            values.append(rgb.mean(axis=0, dtype=float) if count and count == len(survivors) else np.full(3, np.nan))
            details.append(dict(frame_index=t, seeded=len(seeded), live=int(live.sum()),
                                live_inside_id=int(inside.sum()), live_outside_id=int((live & ~inside).sum()),
                                new_bounds_failure=int((failure == 1).sum()),
                                new_consistency_failure_possible_occlusion=int((failure == 2).sum()),
                                residual_mean_px=float(np.nanmean(residual)) if np.isfinite(residual).any() else None,
                                x_mean=float(xy[live, 0].mean()) if live.any() else None,
                                y_mean=float(xy[live, 1].mean()) if live.any() else None,
                                full_target_cohort_observed=count))
        return seeded, survivors, np.asarray(values), np.array(counts), details


def rgb_partition(frame, labels, mask, cached, n_ids, tolerance):
    ids = labels.ravel()
    selected = ids[mask.ravel()]
    area = np.bincount(ids, minlength=n_ids)
    inner = np.bincount(selected, minlength=n_ids)
    require({int(i): int(area[i]) for i in np.flatnonzero(area)} == {i: item[0] for i, item in cached.items()},
            "exact label/RGB area partition mismatch")
    expected = np.full((n_ids, 3), np.nan)
    for pid, (_, rgb) in cached.items():
        expected[pid] = rgb
    pixels = frame[:, :, ::-1].reshape(-1, 3)
    whole = np.column_stack([np.bincount(ids, channel, minlength=n_ids) for channel in pixels.T])
    eroded = np.column_stack([np.bincount(selected, channel[mask.ravel()], minlength=n_ids) for channel in pixels.T])
    whole = np.divide(whole, area[:, None], where=area[:, None] > 0, out=np.full_like(whole, np.nan))
    eroded = np.divide(eroded, inner[:, None], where=inner[:, None] > 0, out=np.full_like(eroded, np.nan))
    checked = np.isfinite(expected)
    require(checked.any(), "no valid cached RGB to validate this frame")
    error = float(np.max(np.abs(whole[checked] - expected[checked])))
    require(error <= tolerance, ("decoded/cache RGB mismatch", error, tolerance))
    return expected, eroded, area, inner, int(checked.sum() // 3), error


def waveform_metrics(rgb, frames, target, split, cfg, spectral, regular=True):
    extractor = Extractor(Settings(**cfg["candidate"]))
    status = np.where(np.isfinite(rgb).all(axis=1), "valid", "invalid_rgb_support")
    unaligned = extractor.extract(frames, rgb, status.copy(), regular)[2]
    stride = extractor.settings.length // 2
    for segment in runs(frames, status == "valid"):
        shift = (-segment.start) % stride
        status[segment.start:min(segment.stop, segment.start + shift)] = "phase_alignment_trim"
    aligned = (extractor.extract(frames, rgb, status, regular)[2]
               if (status == "phase_alignment_trim").any() else unaligned)
    output, spectra, traces = [], {}, {}
    for method, pulse in (("pos", unaligned["pos"]), ("chrom", aligned["chrom"])):
        values, reasons = pulse.values, pulse.status
        filtered, edge = postfilter(values, spectral)
        old = unaligned[method].values[target]
        new = values[target]
        both = np.isfinite(old) & np.isfinite(new)
        phase_rms = float(np.sqrt(np.mean((old[both] - new[both])**2))) if both.any() else None
        traces[method + "_status"] = reasons
        traces[method + "_weight"] = pulse.weight
        traces[method + "_f1_edge_distance"] = edge
        for pipeline, waveform in (("stage5", values), ("f1", filtered)):
            t = waveform[target]
            valid = np.isfinite(t)
            metric, peaks = measure(t, split, spectral, .10)
            _, spectrum = _spectrum(t, spectral)
            if spectrum is not None:
                _, freq, power = spectrum
                band = (freq >= spectral.low_hz) & (freq <= spectral.high_hz)
                metric.update(out_of_band_fraction=float(power[~band].sum()/power.sum()),
                              second_harmonic_in_band=(2*metric["candidate_frequency_hz"] <= spectral.high_hz
                                                       if metric["candidate_frequency_hz"] is not None else None))
                spectra[f"{method}_{pipeline}"] = np.stack((freq, power))
            failure = Counter(reasons[target][~valid])
            if "valid" in failure:
                failure["f1_run_too_short"] = failure.pop("valid")
            output.append(dict(method=method, pipeline=pipeline, valid_samples=int(valid.sum()),
                               unavailable_samples=int((~valid).sum()), invalid_statuses=dict(failure),
                               zero_hann_samples=int(np.count_nonzero(reasons[target] == "zero_hann_weight")),
                               unaligned_stage5_valid=int(np.isfinite(old).sum()), phase_matched_samples=int(both.sum()),
                               phase_waveform_rms=phase_rms,
                               first_filter_edge_samples=int(np.count_nonzero((edge[target] >= 0) & (edge[target] < 30))),
                               top_frequencies_hz=[p["frequency_hz"] for p in peaks]) | metric)
            traces[f"{method}_{pipeline}"] = waveform
    return output, spectra, traces


def finish_tracklet(cohort, duration, cfg, full_ids):
    n = cohort.stop - cohort.start
    frames = np.arange(cohort.start, cohort.stop)
    extractor = Extractor(Settings(**cfg["candidate"]))
    spectral = Config(**cfg["spectral"])
    stride = extractor.settings.length//2
    stop = (n-extractor.settings.length)//stride*stride + extractor.settings.length - 1
    center = slice(1, stop)
    eligible, coverage = set(full_ids), []
    spectra = {"comparison_frame_indices": frames[center]}
    for pid in map(int, cohort.anchor_ids):
        ix = cohort.ids == pid
        survives = ix & np.isfinite(cohort.xy).all(axis=1)
        initial, final = int(ix.sum()), int(survives.sum())
        accepted = enough(final, initial)
        rgb = (np.stack([cohort.colors[t][survives].mean(axis=0, dtype=float) for t in frames])
               if accepted else np.full((n, 3), np.nan))
        methods = extractor.extract(frames, rgb, np.full(n, "valid" if accepted else "minimum_support"))[2]
        for method, pulse in methods.items():
            valid = np.isfinite(pulse.values[center])
            state, spectrum = _spectrum(pulse.values[center], spectral)
            if spectrum is not None:
                spectra[f"{pid}_{method}"] = np.stack(spectrum[1:])
            coverage.append(dict(first_frame=cohort.start, last_frame=cohort.stop-1, duration_seconds=duration,
                                 persistent_id=pid, full_window_eligible=pid in eligible, seeded=initial,
                                 survivors=final, passed_support=accepted, method=method,
                                 shared_interior_samples=len(valid), valid_samples=int(valid.sum()),
                                 frequency_spacing_hz=float(spectral.fps/len(valid)),
                                 full_tracklet_zero_hann=int((pulse.status == "zero_hann_weight").sum()),
                                 spectrum_status=state))
    return cohort.start, duration, coverage, spectra


def finish_clip(folder, cfg, cohort, samples, ids, observed, times, snapshots, geometry):
    left, end = cfg["context_first"], cfg["context_stop"]
    first, stop = cfg["first_frame"], cfg["last_frame"] + 1
    frames = np.arange(left, end)
    center = slice(first-left, stop-left)
    split = int(np.searchsorted(times[first:stop], (cfg["start_seconds"] + cfg["end_seconds"])/2))
    spectral = Config(**cfg["spectral"])
    samples = {k: np.asarray(v) for k, v in samples.items()}
    trace = dict(frames=frames, decoder_seconds=times[frames], ids=np.asarray(ids))
    spectra, candidate_rows, rgb_rows, survival, cohort_rows, eligibility = {}, [], [], [], [], []
    combos = (("R0", "R1"), ("R0", "R2"), ("R1", "R2"))
    for pid, count in sorted(observed.items()):
        eligibility.append(dict(persistent_id=pid, target_samples=stop-first, observed_valid_rgb=count,
                                eligible=count == stop-first,
                                reason="" if count == stop-first else "missing_or_invalid_target_rgb"))
    for j, pid in enumerate(ids):
        seeded, retained, r2, r2_counts, details = cohort.samples(pid)
        pass_support = enough(len(retained), len(seeded))
        for row in details:
            survival.append(dict(persistent_id=pid) | row)
        target_details = details[center]
        cohort_rows.append(dict(persistent_id=pid, initial_points=len(seeded), final_points=len(retained),
                                survived_fraction=len(retained)/len(seeded) if len(seeded) else None,
                                supported=pass_support, bounds_failures=sum(r["new_bounds_failure"] for r in target_details),
                                consistency_failures_possible_occlusion=sum(
                                    r["new_consistency_failure_possible_occlusion"] for r in target_details),
                                fraction_ever_left_id=(float((~np.stack(
                                    [cohort.inside_id[i][retained] for i in range(first, stop)])).any(axis=0).mean())
                                    if len(retained) else None),
                                left_context_with_all_survivors=int((r2_counts[:center.start] == len(retained)).sum())
                                    if len(retained) else 0,
                                right_context_with_all_survivors=int((r2_counts[center.stop:] == len(retained)).sum())
                                    if len(retained) else 0))
        branches = {"R0": samples["R0"][:, j], "R1": samples["R1"][:, j],
                    "R2": r2 if pass_support else np.full_like(r2, np.nan)}
        counts = {"R0": samples["n0"][:, j], "R1": samples["n1"][:, j], "R2": r2_counts}
        for branch, rgb in branches.items():
            trace[f"{pid}_{branch}_rgb"] = rgb
            trace[f"{pid}_{branch}_rgb_available_count"] = counts[branch]
            trace[f"{pid}_{branch}_rgb_used_count"] = np.where(np.isfinite(rgb).all(axis=1), counts[branch], 0)
            used = trace[f"{pid}_{branch}_rgb_used_count"][center]
            rgb_rows.append(dict(persistent_id=pid, branch=branch, samples=stop-first,
                                 valid_samples=int(np.isfinite(rgb[center]).all(axis=1).sum()),
                                 median_pixels_used=float(np.median(used)), minimum_pixels_used=int(used.min()),
                                 empty_r1_masks=int((counts[branch][center] == 0).sum()) if branch == "R1" else None,
                                 support_abstention=branch == "R2" and not pass_support) | rgb_metrics(rgb[center]))
        series = {("native_context", branch): rgb for branch, rgb in branches.items()}
        # R2 may have observed target RGB but lack endpoints needed for CHROM. Retain those
        # failures in native coverage and compare quality separately on identical observed context.
        for a, b in combos:
            common = np.isfinite(branches[a]).all(axis=1) & np.isfinite(branches[b]).all(axis=1)
            for branch in (a, b):
                series[(a + "_" + b, branch)] = np.where(common[:, None], branches[branch], np.nan)
        # A target-only diagnostic exposes synthesis endpoint losses at the same anchor.
        for branch, rgb in branches.items():
            target_only = np.full_like(rgb, np.nan)
            target_only[center] = rgb[center]
            series[("target_only", branch)] = target_only
        unique = {}
        for (setup, branch), rgb in series.items():
            digest = sha256(rgb.tobytes()).digest()
            if digest not in unique:
                unique[digest] = waveform_metrics(rgb, frames, center, split, cfg, spectral)
            data, power, wave = unique[digest]
            prefix = f"{pid}_{setup}_{branch}"
            candidate_rows.extend(dict(persistent_id=pid, setup=setup, branch=branch,
                                       context_rgb_valid=int(np.isfinite(rgb).all(axis=1).sum()),
                                       minimum_cohort_failure=branch == "R2" and not pass_support) | r for r in data)
            for dst, src in ((spectra, power), (trace, wave)):
                dst.update({prefix + "_" + name: values for name, values in src.items()})
    write_csv(folder / "eligibility.csv", eligibility)
    write_csv(folder / "rgb_extraction.csv", rgb_rows)
    write_csv(folder / "cohort_survival.csv", cohort_rows)
    write_csv(folder / "cohort_geometry.csv.gz", survival)
    write_csv(folder / "candidate_features.csv.gz", candidate_rows)
    by_key = {(r["persistent_id"], r["setup"], r["branch"], r["method"], r["pipeline"]): r for r in candidate_rows}
    rgb_index = {(r["persistent_id"], r["branch"]): r for r in rgb_rows}
    comparisons = []
    for a, b in combos:
        for pid in ids:
            for method in ("pos", "chrom"):
                for pipeline in ("stage5", "f1"):
                    setup = a + "_" + b
                    l, r = [by_key[pid, setup, branch, method, pipeline] for branch in (a, b)]
                    comparisons.append(dict(persistent_id=pid, left=a, right=b, method=method, pipeline=pipeline,
                                            left_valid_samples=l["valid_samples"], right_valid_samples=r["valid_samples"],
                                            left_peak=l["candidate_frequency_hz"], right_peak=r["candidate_frequency_hz"])
                                       | {m + "_delta": delta(l.get(m), r.get(m)) for m in
                                          ("peak_concentration", "periodicity_correlation", "half_support",
                                           "half_frequency_difference_hz", "out_of_band_fraction")}
                                       | {"rgb_jump_p95_delta": delta(*(rgb_index[pid, branch].get("rgb_jump_p95")
                                                                         for branch in (a, b)))})
    write_csv(folder / "paired_quality.csv", comparisons)
    np.savez_compressed(folder / "waveforms_rgb.npz", **trace)
    np.savez_compressed(folder / "candidate_spectra.npz", **spectra)
    snapshot_arrays = {}
    for frame, (image, labels, mask) in snapshots.items():
        snapshot_arrays.update({f"labels_{frame}": labels, f"eroded_{frame}": mask,
                                f"bgr_{frame}": image, f"cohort_{frame}": cohort.coords[frame]})
    np.savez_compressed(folder / "exact_snapshot_data.npz", seed_ids=cohort.ids,
                        final_survivors=np.isfinite(cohort.coords[stop-1]).all(axis=1),
                        seed_xy=cohort.anchor, **snapshot_arrays)
    summary = dict(planned_ids=len(ids), ids_with_any_valid_rgb=len(observed),
                   target_frames=stop-first, r2_eligible_ids=sum(r["supported"] for r in cohort_rows),
                   r1_full_ids=sum(r["valid_samples"] == stop-first for r in rgb_rows if r["branch"] == "R1"),
                   median_r1_pixel_fraction=float(np.median(samples["n1"][center]/samples["n0"][center])),
                   positive_seed_ids=sum(r["initial_points"] > 0 for r in cohort_rows),
                   zero_survivor_ids=sum(r["initial_points"] > 0 and r["final_points"] == 0 for r in cohort_rows),
                   any_cohort_loss_ids=sum(r["initial_points"] > r["final_points"] for r in cohort_rows),
                   median_chained_survival=float(np.median([r["survived_fraction"] for r in cohort_rows
                                                           if r["survived_fraction"] is not None])),
                   median_temporal_iou=float(np.median([r["temporal_iou"] for r in geometry if "temporal_iou" in r])),
                   median_warped_iou=float(np.median([r["warped_iou"] for r in geometry if "warped_iou" in r])),
                   sensitivity={f"{n}pts_{pct}pct": sum(r["initial_points"] > 0 and r["final_points"] >= n
                                                       and r["final_points"] / r["initial_points"] >= pct/100
                                                       for r in cohort_rows)
                                for n in (8, 16, 32) for pct in (10, 25, 50)})
    return summary


def delta(left, right):
    return right - left if left is not None and right is not None else None


def geometry_records(index, ids, area, previous_area, inner, labels, grid, transitions):
    sums = [np.bincount(labels.ravel(), grid[:, :, c].ravel(), minlength=len(area)) for c in (0, 1)]
    for pid in ids:
        a, b = int(area[pid]), int(inner[pid])
        row = dict(frame_index=index, persistent_id=pid, area_pixels=a, eroded_pixels=b,
                   boundary_fraction=1-b/a, centroid_x=float(sums[0][pid]/a), centroid_y=float(sums[1][pid]/a))
        if transitions:
            p = int(previous_area[pid])
            t = {k: float(v[pid]) for k, v in transitions.items()}
            intersection = int(t["intersection"])
            matched, pull = int(t["forward_matched"]), int(t["backward_matched"])
            warped_area = int(t["warped_area"])
            row.update(area_step_pixels=a-p, area_step_fraction=(a-p)/p,
                       temporal_iou=intersection/(a+p-intersection), unwarped_retained=intersection,
                       unwarped_lost=p-intersection, unwarped_new=a-intersection,
                       warped_iou=pull/(a+warped_area-pull), forward_retained=matched,
                       forward_lost_total=p-matched, forward_left_id=int(t["forward_valid"])-matched,
                       backward_inherited=pull, backward_new_total=a-pull,
                       backward_valid_previous_other_id=int(t["backward_valid"])-pull)
            for prefix, count in (("forward", p), ("backward", a)):
                bounded = int(t[prefix + "_in_bounds"])
                valid = int(t[prefix + "_valid"])
                row.update({prefix + "_out_of_bounds": count - bounded,
                            prefix + "_failed_consistency_possible_occlusion": bounded-valid,
                            prefix + "_residual_mean_px": t[prefix + "_residual_sum"]/bounded if bounded else None})
        yield row


def tracklet_schedule(cfg, times):
    result = {}
    for duration in (4, 8):
        for begin in range(cfg["start_seconds"], cfg["end_seconds"] - duration + 1, duration):
            start, stop = np.searchsorted(times, (begin, begin+duration))
            result.setdefault(int(start), []).append((int(stop), duration))
    return result


def analyze_clip(folder, cfg, recording, video, labels_dir, flow, protocol, shared, shared_keys):
    started = perf_counter()
    left, end = cfg["context_first"], cfg["context_stop"]
    first, stop = cfg["first_frame"], cfg["last_frame"] + 1
    _, times = clock_data(recording)
    timing = check_timing(dict(enumerate(times[left:end, 0], left)), recording.fps)
    require(timing["regular"], "irregular decoder timing")
    cache = read_rgb(recording, times, left, end)
    hist_count = Counter(pid for entries in cache[first-left:stop-left] for pid, (_, rgb) in entries.items()
                         if np.isfinite(rgb).all())
    planned_ids = sorted(pid for pid, count in hist_count.items() if count == stop - first)
    require(planned_ids, "no complete cached-RGB IDs in planned window")
    n_ids = max(max(entries) for entries in cache) + 1
    known = cfg["representative_pixels"]
    provenance = {} if recording.original else {
        int(row["frame_index"]): row for row in raw_rows(recording.clock_file)}
    frames = sequential_video_frames(video, backend="msmf", max_frames=end,
                                     expected_count=len(times), expected_timestamps=times[:, 0])
    maps = stream_maps(labels_dir, left, end, times)
    grid = np.indices(cfg["shape"], dtype=np.float32)[::-1].transpose(1, 2, 0).copy()
    snapshots, geometry, receipts = {}, [], []
    samples = {branch: [] for branch in ("R0", "R1", "n0", "n1")}
    cohort = None
    recent = []
    schedule = tracklet_schedule(cfg, times[:, 0])
    tracklets, completed = [], []
    request = {first, (first + stop - 1)//2, stop - 1}
    flow_calls = reused = 0
    flow_seconds = 0.

    def pair(index, image):
        nonlocal flow_calls, reused, flow_seconds
        if index in shared:
            reused += 1
            flow.start(image)
            return shared.pop(index)
        fields = flow.step(image)
        flow_calls += 1
        flow_seconds += flow.timings["total_seconds"]
        if index in shared_keys and cfg["start_seconds"] == 10:
            shared[index] = fields
        return fields

    try:
        previous = previous_area = None
        for frame, metadata in frames:
            index = metadata["frame_index"]
            require(tuple(frame.shape[:2]) == tuple(cfg["shape"]) and metadata["fps_metadata"] == recording.fps
                    and metadata["frame_count_metadata"] == len(times) and metadata["decoder_backend"] == "MSMF",
                    ("decoder metadata differs", index))
            if index < left:
                continue
            map_index, labels, map_hash = next(maps)
            require(map_index == index, "nonmatching decoded and label indices")
            digest = sha256(frame.tobytes()).hexdigest()
            exact = None
            if provenance:
                p = provenance[index]
                exact = digest == p["source_sha256"] == p["bgr_sha256"] == p["worker_bgr_sha256"]
                require(exact and p["label_sha256"] == map_hash, ("historical frame digest mismatch", index))
            elif str(index) in known:
                cached_image = cv2.imread(str(ROOT.parent / known[str(index)]))
                exact = cached_image is not None and np.array_equal(cached_image, frame)
                require(exact, ("Stage 1 representative pixels differ", index))
            mask = interior(labels)
            r0, r1, area, inner, checked, error = rgb_partition(
                frame, labels, mask, cache[index-left], n_ids, protocol["decoded_rgb_max_abs_tolerance"])
            receipts.append(dict(frame_index=index, decoder_seconds=metadata["decoder_timestamp_seconds"],
                                 pixel_sha256=digest, label_sha256=map_hash, exact_known_pixel_match=exact,
                                 checked_region_means=checked, maximum_abs_rgb_difference=error))
            for k, data in zip(samples, (r0, r1, area, inner), strict=True):
                samples[k].append(data[planned_ids])
            if index in request:
                snapshots[index] = frame.copy(), labels.copy(), mask
            if index == left:
                fields = None
                flow.start(frame)
            else:
                fields = pair(index, frame)
            if index < first:
                recent.append((index, frame, labels, fields))
            if index == first:
                cohort = Cohort(first, stop, labels, mask)
                cohort.record(index, frame, labels)
                backward_fields = fields
                for prev_index, prev_frame, prev_labels, prev_fields in reversed(recent):
                    cohort.step(prev_index, prev_frame, prev_labels, *backward_fields[::-1])
                    backward_fields = prev_fields
                cohort.xy = cohort.anchor.copy()
                recent.clear()
            elif index > first:
                cohort.step(index, frame, labels, *fields)
            if first <= index < stop:
                transition = (dense_geometry(previous, labels, *fields, grid, n_ids) if index > first else None)
                geometry.extend(geometry_records(index, planned_ids, area, previous_area, inner, labels, grid, transition))
            for active, duration in tracklets:
                active.step(index, frame, labels, *fields)
                if index == active.stop - 1:
                    completed.append(finish_tracklet(active, duration, cfg, planned_ids))
            tracklets = [(active, duration) for active, duration in tracklets if active.stop - 1 > index]
            for final, duration in schedule.get(index, []):
                active = Cohort(index, final, labels, mask)
                active.record(index, frame, labels)
                tracklets.append((active, duration))
            previous, previous_area = labels, area
    except Exception as exc:
        write_csv(folder / "decoded_frame_checks_partial.csv", receipts)
        raise RuntimeError(f"{cfg['clip']} after {len(receipts)} verified clip frames: {exc}") from exc
    finally:
        frames.close()
        maps.close()
    require(len(receipts) == end-left and not tracklets, "clip frame/tracklet count mismatch")
    write_csv(folder / "decoded_frame_checks.csv", receipts)
    write_csv(folder / "geometry.csv.gz", geometry)
    for item in sorted(completed, key=lambda item: (item[0], item[1])):
        frame, duration, records, trace = item
        write_csv(folder / f"tracklet_{duration}s_{frame:04}_features.csv", records)
        np.savez_compressed(folder / f"tracklet_{duration}s_{frame:04}_spectra.npz", **trace)
    summary = finish_clip(folder, cfg, cohort, samples, planned_ids, hist_count, times[:, 0], snapshots, geometry)
    summary.update(clip=cfg["clip"], decoded_clip_frames=len(receipts), sequential_decoder_reads=end,
                   exact_known_pixel_matches=sum(r["exact_known_pixel_match"] is True for r in receipts),
                   max_rgb_error=max(r["maximum_abs_rgb_difference"] for r in receipts),
                   dense_flow_pairs_computed=flow_calls, dense_flow_pairs_reused=reused,
                   bidirectional_flow_wall_seconds=flow_seconds, wall_seconds=perf_counter() - started)
    write_json(folder / "clip_summary.json", summary)
    return summary
