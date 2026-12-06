"""Cache-only lifetime and spectral audit for one development recording."""

from collections import Counter, defaultdict
from dataclasses import dataclass

import numpy as np

from src.candidate_signals import Extractor, Settings, check_timing, runs
from src.label_storage import iter_label_maps
from src.pulsatility import Config
from src.tracklet_spectra import (GRID, MIN_IDS, MIN_OBSERVED, anchors, combine, describe_support,
                                  extract, intervals, peaks, pool_anchor, shared_interior, spectrum)
from stage13_2 import METHODS, TIMES, clock_data, raw_rows, require, write_csv


@dataclass
class Track:
    pid: int
    first: int
    values: np.ndarray

    @property
    def stop(self):
        return self.first + len(self.values)


def read_tracks(recording, label_dir, times):
    observations = defaultdict(dict)
    areas = [{} for _ in times]
    for row in raw_rows(recording.rgb_file):
        frame, pid = int(row["frame_index"]), int(row["persistent_id"])
        area = int(row["area_pixels"])
        require(0 <= frame < len(times) and pid >= 0 and area > 0 and pid not in areas[frame]
                and tuple(float(row[k]) for k in TIMES) == tuple(times[frame]),
                ("RGB frame, ID, timestamp or area mismatch", frame, pid))
        areas[frame][pid] = area
        rgb = [float(row[f"mean_{c}"] or "nan") for c in "rgb"]
        if row["observation_valid"] != "True" or not np.isfinite(rgb).all() or min(rgb) < 0 or max(rgb) > 255:
            rgb = [np.nan] * 3
        x, y = (float(row[f"centroid_{a}_pixels"]) for a in "xy")
        observations[pid][frame] = [*rgb, area, x, y, float(row["tracking_confidence"] or "nan")]
    verified = 0
    for frame, labels, decoder, nominal in iter_label_maps(label_dir):
        required = areas[frame]
        counts = np.bincount(labels.ravel())
        measured = {int(pid): int(counts[pid]) for pid in np.flatnonzero(counts)}
        require((decoder, nominal) == tuple(times[frame]) and measured == required,
                ("numeric label/clock/area partition", recording.name, frame))
        verified += 1
    require(verified == len(times), ("map frame count", recording.name))
    tracks = []
    for pid, samples in sorted(observations.items()):
        frames = np.array(sorted(samples))
        data = np.array([samples[frame] for frame in frames])
        tracks.extend(Track(pid, int(frames[run.start]), data[run])
                      for run in runs(frames, np.ones(len(frames), dtype=bool)))
    return tracks, verified, sum(map(len, areas))


def footprint(track, first, stop):
    observed = track.values[max(first - track.first, 0):stop - track.first]
    rgb_good = np.isfinite(observed[:, :3]).all(axis=1)
    complete = track.first <= first and stop <= track.stop
    return observed, rgb_good, complete


def windows_for(recording, label_dir, cfg, folder):
    _, times = clock_data(recording)
    clock = times[:, 0]
    require(check_timing(dict(enumerate(clock)), recording.fps)["regular"], "irregular decoder clock")
    tracks, verified, observations = read_tracks(recording, label_dir, times)
    config = Config(**(cfg["spectral"] | {"fps": recording.fps}))
    extractor = Extractor(Settings(**(cfg["candidate"] | {"fps": recording.fps})))
    frame_ends = np.r_[clock, clock[-1] + 1 / config.fps]
    lifetimes = [dict(persistent_id=t.pid, run_first=t.first, run_stop=t.stop,
                      observed_frames=len(t.values), rgb_valid_frames=int(np.isfinite(t.values[:, 0]).sum()),
                      run_seconds=float(frame_ends[t.stop] - clock[t.first]),
                      mean_area=float(t.values[:, 3].mean())) for t in tracks]
    windows = [w for w in cfg["windows"] if w["recording"] == recording.name]
    all_slots = [(wi, d, o, left, stop) for wi, w in enumerate(windows)
                 for d, o, left, stop in anchors(clock, w["start_seconds"])]
    # Index each contiguous run once; no ID is reassigned after a gap.
    full = {wi: {t.pid for t in tracks if t.first <= w["first_frame"] and t.stop > w["last_frame"]
                 and np.isfinite(t.values[w["first_frame"]-t.first:w["last_frame"]+1-t.first, :3]).all()}
            for wi, w in enumerate(windows)}
    membership, features = [], []
    anchors_out, finals, contributions = [], [], []
    native, native_axes, spectra, snapshots = [], [], {}, {}
    by_slot = defaultdict(dict)
    for track, lifetime in zip(tracks, lifetimes, strict=True):
        trace = None
        for wi, duration, offset, left, stop in all_slots:
            if track.stop <= left or track.first >= stop:
                continue
            window = windows[wi]
            observed, good, complete = footprint(track, left, stop)
            added = track.pid not in full[wi]
            valid_rgb = complete and good.all()
            count = stop - left
            identity = window | dict(duration=duration, offset=offset, anchor_first=left, anchor_stop=stop)
            confidence = observed[:, 6]
            known = np.isfinite(confidence)
            item = identity | lifetime | dict(full_rgb=not added, local_rgb=bool(valid_rgb),
                                              added=bool(added and valid_rgb), observed_samples=len(observed),
                                              rgb_samples=int(good.sum()), rgb_fraction=float(good.sum()/count),
                                              observed_seconds=float(frame_ends[min(stop, track.stop)]
                                                                     - clock[max(left, track.first)]),
                                              mean_anchor_area=float(observed[:, 3].mean()),
                                              pixel_frames=int(observed[:, 3].sum()),
                                              centroid_displacement=float(np.linalg.norm(
                                                  observed[-1, 4:6] - observed[0, 4:6])),
                                              mean_tracking_confidence=(float(confidence[known].mean())
                                                                        if known.any() else None),
                                              membership_reason=("incomplete_contiguous_region" if not complete
                                                                 else "invalid_rgb" if not valid_rgb else ""))
            membership.append(item)
            if not valid_rgb:
                continue
            if trace is None:
                trace = extract(extractor, np.arange(track.first, track.stop), track.values[:, :3], config)
            lo, hi = left - track.first, stop - track.first
            interior, supported = shared_interior(trace, lo, hi, int(np.ceil(MIN_OBSERVED * count)))
            start, end = track.first + interior.start, track.first + interior.stop
            for method in METHODS:
                support = describe_support(trace[method], lo, hi, interior)
                status, result = (spectrum(trace[method][1][interior], config) if supported else
                                  ("insufficient_shared_interior", None))
                feature = item | support | dict(method=method, spectrum_status=status, supported=supported,
                                                 support_first=start, support_stop=end,
                                                 support_seconds=float(min(frame_ends[end], window["start_seconds"]
                                                                           + offset + duration) - clock[start])
                                                 if end > start else 0.,
                                                 support_samples=end-start, support_fraction=(end-start)/count,
                                                 chrom_phase_frame=track.first,
                                                 chrom_stride_samples=extractor.settings.length//2,
                                                 native_psd_row=None)
                if result is not None:
                    feature.update(result.peak, native_psd_row=len(native), bin_spacing_bpm=60*result.spacing,
                                   concentration=result.concentration, original_band_power=result.band_power)
                    native.append(result.mass)
                    native_axes.append(result.frequency)
                    by_slot[wi, duration, offset, method][track.pid] = (
                        result, start - window["first_frame"], end - window["first_frame"], added)
                features.append(feature)
    for wi, window in enumerate(windows):
        start, end = window["start_seconds"], window["end_seconds"]
        first, stop = window["first_frame"], window["last_frame"] + 1
        exposure = intervals(clock, first, stop, start, end)
        for duration, populations in ((20, ("T20",)), (4, ("T-long", "T-all", "T-new")),
                                      (8, ("T-long", "T-all", "T-new"))):
            for method in METHODS:
                for pop in populations:
                    for weighting in ("equal", "bounded"):
                        group = window | dict(duration=duration, method=method, branch=pop, weighting=weighting)
                        accepted, planned, anchor_records = {}, {}, {}
                        for j, d, offset, left, right in all_slots:
                            if j != wi or d != duration:
                                continue
                            items = {pid: item for pid, item in by_slot[wi, d, offset, method].items()
                                     if pop == "T-all" or (item[-1] if pop == "T-new" else not item[-1])}
                            planned[offset] = len(items)
                            pooled = pool_anchor(items, stop-first, weighting)
                            tag = f"w{wi}_{duration}_{method}_{pop}_{weighting}_{offset}"
                            anchor = group | dict(offset=offset, anchor_first=left, anchor_stop=right,
                                                  valid_ids=len(items), support_samples=0, psd_key=None,
                                                  reason="fewer_than_two_distinct_psd_ids", predicted_bpm=None)
                            if pooled is not None:
                                accepted[offset] = pooled
                                # Allocate only the portion of each exposed decoder interval
                                # inside this anchor before overlapping anchors split time.
                                exposure_anchor = np.zeros(stop-first)
                                exposure_anchor[left-first:right-first] = intervals(
                                    clock, left, right, start+offset, start+offset+duration)
                                pooled["frame_seconds"] = exposure_anchor
                                anchor.update(peaks(GRID, pooled["total"], np.median(pooled["spacing"])/2),
                                              support_samples=int(pooled["support"].sum()), psd_key=tag,
                                              added_weight=pooled["added_weight"])
                                spectra[tag] = np.stack((pooled["total"], pooled["added"]))
                                snapshots[tag] = pooled["support"]
                            anchor_records[offset] = anchor
                        result, power, weights = combine(accepted, exposure, end-start)
                        for offset, anchor in anchor_records.items():
                            temporal = weights.get(offset, 0.)
                            anchors_out.append(anchor | dict(temporal_weight=temporal))
                            if offset in accepted:
                                for pid, local in accepted[offset]["weights"].items():
                                    contributions.append(group | dict(offset=offset, persistent_id=pid,
                                                                       local_weight=local,
                                                                       overall_weight=local*temporal))
                        tag = f"w{wi}_{duration}_{method}_{pop}_{weighting}_final"
                        if power is not None:
                            spectra[tag] = power
                        finals.append(group | result | dict(psd_key=tag if power is not None else None,
                                                            missing_anchors=[k for k in planned if not weights.get(k)],
                                                            anchor_bpm=[a["predicted_bpm"]
                                                                        for a in anchor_records.values()]))
    for name, table in (("lifetimes", lifetimes), ("membership", membership), ("tracklet_features", features),
                        ("anchors", anchors_out), ("rates", finals), ("weights", contributions)):
        write_csv(folder / f"{name}.csv.gz", table)
    longest = max(map(len, native))
    data = np.full((len(native), 2, longest), np.nan)
    for i, (f, mass) in enumerate(zip(native_axes, native, strict=True)):
        data[i, :, :len(mass)] = (f, mass)
    np.savez_compressed(folder / "spectra.npz", native=data, grid_hz=GRID, **spectra)
    np.savez_compressed(folder / "anchor_support.npz", **snapshots)
    np.savez_compressed(folder / "clock.npz", times=times)
    return dict(recording=recording.name, map_frames=verified, observations=observations, runs=len(tracks),
                distinct_ids=len({t.pid for t in tracks}), full_counts=[len(full[i]) for i in range(len(windows))],
                complete_rgb=sum(row["local_rgb"] for row in membership), psds=len(native))
