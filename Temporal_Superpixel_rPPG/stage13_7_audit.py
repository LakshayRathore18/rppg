"""Audit frozen Stage 13.6 comparators without rerunning prediction."""

import argparse
import json
from collections import Counter, defaultdict
from itertools import pairwise
from math import fsum, isclose
from pathlib import Path
from time import perf_counter

import numpy as np

from src.tracklet_spectra import intervals
from stage13_2 import (BOUNDS, METHODS, OUT, RECORDINGS, ROOT, TIMES, hashes, index, key,
                       peak_memory, raw_rows, read_json, require, rows, verify, write_csv,
                       write_json)


PRIOR = OUT / "stage13_6_verified"
SPEC = ROOT.parent / "stages/stage_13_7_ibis_reference_and_independent_validation_prompt.md"
WINDOW = ("recording", "grid", "window_index")
SLOT = (*WINDOW, "duration", "offset")
RATE = (*WINDOW, "method", "duration", "branch", "weighting")
ANCHOR = (*RATE, "offset")
STATS = ("recording", "grid", "method", "duration", "branch", "weighting")
BRANCHES = ("T-long", "T-all", "T-new")
POLICY = "conditional_nominal_zero_unverified"


def close(actual, expected, context):
    require(isclose(actual, expected, abs_tol=1e-9, rel_tol=1e-10), (context, actual, expected))


def group(records, fields):
    result = defaultdict(list)
    for row in records:
        result[key(row, fields)].append(row)
    return result


def cache_runs(recording, times):
    """Build contiguous runs and a valid-RGB prefix count directly from the archived cache."""
    observed = defaultdict(dict)
    for r in raw_rows(recording.rgb_file):
        pid, frame = int(r["persistent_id"]), int(r["frame_index"])
        require(0 <= frame < len(times) and pid >= 0 and frame not in observed[pid]
                and tuple(float(r[k]) for k in TIMES) == tuple(times[frame]), ("cache clock or duplicate", pid, frame))
        rgb = [float(r[f"mean_{c}"] or "nan") for c in "rgb"]
        observed[pid][frame] = (r["observation_valid"] == "True"
                                and all(np.isfinite(c) and 0 <= c <= 255 for c in rgb))
    runs = []
    for pid, by_frame in observed.items():
        frames = np.array(sorted(by_frame))
        for run in np.split(frames, np.flatnonzero(np.diff(frames) != 1)+1):
            prefix = np.r_[0, np.cumsum([by_frame[f] for f in run])]
            runs.append((pid, int(run[0]), int(run[-1])+1, prefix))
    return runs


def exact_membership(recording, directory, windows, times):
    runs = cache_runs(recording, times)
    old_runs = index(rows(directory / "lifetimes.csv.gz"), ("persistent_id", "run_first"))
    require(len(old_runs) == len(runs), recording.name)
    for pid, first, stop, prefix in runs:
        old = old_runs[pid, first]
        require((old["run_stop"], old["rgb_valid_frames"]) == (stop, prefix[-1]), (pid, first))
    membership = index((r for r in rows(directory / "membership.csv.gz") if r["duration"] in (8, 20)),
                       (*SLOT, "persistent_id", "run_first"))
    clock = times[:, 0]
    slots, valid = {}, defaultdict(dict)
    audited_rows = 0
    for w in windows:
        full = set()
        for duration, offsets in ((20, (0,)), (8, (0, 4, 8, 12))):
            for offset in offsets:
                start = w["start_seconds"] + offset
                first, stop = map(int, np.searchsorted(clock, [start, start+duration]))
                slot = (*key(w, WINDOW), duration, offset)
                slots[slot] = (first, stop)
                if duration == 20:
                    require((first, stop-1) == (w["first_frame"], w["last_frame"]), slot)
                for pid, birth, death, prefix in runs:
                    a, b = max(birth, first), min(death, stop)
                    if a >= b:
                        continue
                    entry = membership.pop((*slot, pid, birth))
                    count = int(prefix[b-birth]-prefix[a-birth])
                    local = (a, b) == (first, stop) and count == stop-first
                    if duration == 20 and local:
                        full.add(pid)
                    require((entry["anchor_first"], entry["anchor_stop"], entry["run_stop"],
                             entry["observed_samples"], entry["rgb_samples"], entry["local_rgb"],
                             entry["added"]) == (first, stop, death, b-a, count, local, local and pid not in full),
                            ("anchor membership", slot, pid))
                    if duration == 8:
                        require(entry["full_rgb"] == (pid in full), ("full membership", slot, pid))
                    if local:
                        require(pid not in valid[slot], ("duplicate eligible ID", slot, pid))
                        valid[slot][pid] = entry
                    audited_rows += 1
    require(not membership, "unexpected membership keys")
    return slots, valid, len(runs), audited_rows


def time_shares(exposure):
    """Integrate each interval by splitting exposed time among covering anchors."""
    shares = np.zeros(len(exposure))
    for frame in np.asarray(exposure).T:
        for left, right in pairwise([0., *np.unique(frame[frame > 0])]):
            included = frame >= right
            shares[included] += (right-left)/included.sum()
    return shares


def spectral_audit(directory, clock, valid):
    feature_keys = (*SLOT, "method", "persistent_id")
    features = index((r for r in rows(directory / "tracklet_features.csv.gz") if r["duration"] == 8),
                     feature_keys)
    for slot, entries in valid.items():
        if slot[-2] == 8:
            for pid in entries:
                for method in METHODS:
                    r = features[*slot, method, pid]
                    require(r["added"] == entries[pid]["added"] and r["local_rgb"], (slot, pid, method))
    require(len(features) == 2*sum(len(v) for k, v in valid.items() if k[-2] == 8), "feature membership")
    spectra = defaultdict(dict)
    for ident, r in features.items():
        if r["spectrum_status"] == "valid_psd":
            spectra[ident[:-1]][ident[-1]] = r
    anchor_rows = group((r for r in rows(directory / "anchors.csv.gz") if r["duration"] == 8), RATE)
    weight_rows = group((r for r in rows(directory / "weights.csv.gz") if r["duration"] == 8), ANCHOR)
    details = []
    with np.load(directory / "anchor_support.npz", allow_pickle=False) as masks, \
            np.load(directory / "spectra.npz", allow_pickle=False) as stored:
        native, grid = stored["native"], stored["grid_hz"]
        common = {}
        for ident, group_ in anchor_rows.items():
            records = sorted(group_, key=lambda r: r["offset"])
            require([r["offset"] for r in records] == [0, 4, 8, 12], ident)
            final_rows, exposure, final_power = [], [], []
            size = records[0]["last_frame"] + 1 - records[0]["first_frame"]
            for r in records:
                slot, anchor = key(r, SLOT), key(r, ANCHOR)
                branch, weighting = r["branch"], r["weighting"]
                items = {pid: v for pid, v in spectra[*slot, r["method"]].items()
                         if branch == "T-all" or v["added"] == (branch == "T-new")}
                require(len(items) == r["valid_ids"], (anchor, "PSD contributors"))
                saved = index(weight_rows.pop(anchor, []), ("persistent_id",))
                saved = {k[0]: v for k, v in saved.items()}
                if len(items) < 2:
                    require(not saved and r["psd_key"] is None and r["temporal_weight"] == 0, anchor)
                    continue
                require(items.keys() == saved.keys(), (anchor, "weight IDs"))
                factors = {pid: 1 + v["concentration"] if weighting == "bounded" else 1.
                           for pid, v in items.items()}
                total = fsum(factors.values())
                power, added = np.zeros_like(grid), np.zeros_like(grid)
                mask_counts = np.zeros(size, dtype=int)
                added_share = 0.
                for pid, v in sorted(items.items()):
                    weight = factors[pid]/total
                    close(saved[pid]["local_weight"], weight, (anchor, pid, "local weight"))
                    close(saved[pid]["overall_weight"], weight*r["temporal_weight"], (anchor, pid, "total weight"))
                    j = v["native_psd_row"]
                    if j not in common:
                        f, mass = native[j]
                        finite = np.isfinite(f)
                        close(float(np.nansum(mass)), 1., j)
                        interp = np.interp(grid, f[finite], mass[finite], left=0., right=0.)
                        common[j] = interp / interp.sum()
                    weighted = weight * common[j]
                    power += weighted
                    if v["added"]:
                        added += weighted
                        added_share += weight
                    a, b = v["support_first"]-r["first_frame"], v["support_stop"]-r["first_frame"]
                    require(0 <= a < b <= size, (anchor, pid, "support"))
                    mask_counts[a:b] += 1
                accepted = mask_counts >= 2
                np.testing.assert_array_equal(masks[r["psd_key"]], accepted)
                np.testing.assert_allclose(stored[r["psd_key"]], np.stack((power, added)), atol=1e-12)
                close(r["added_weight"], added_share, anchor)
                require(r["support_samples"] == int(accepted.sum()), (anchor, "covered frames"))
                exposure_row = np.zeros(size)
                left, stop = r["anchor_first"], r["anchor_stop"]
                start = r["start_seconds"]+r["offset"]
                exposure_row[left-r["first_frame"]:stop-r["first_frame"]] = intervals(
                    clock, left, stop, start, start+8.)
                exposure.append(exposure_row*accepted)
                final_power.append(np.stack((power, added)))
                final_rows.append((r, saved))
            details.append((ident, records, final_rows, exposure, final_power))
        require(not weight_rows, "unexpected weight group")
        rates = index((r for r in rows(directory / "rates.csv.gz") if r["duration"] == 8), RATE)
        result = []
        for ident, records, accepted, exposure, powers in details:
            r = rates.pop(ident)
            shares = time_shares(exposure) if exposure else np.array([])
            total = float(shares.sum())
            cover = total / 20
            close(r["coverage"], cover, ident)
            combined = np.zeros((2, len(grid)))
            id_mass = Counter()
            for w, (anchor, items), power in zip(shares/total if total else shares, accepted, powers, strict=True):
                close(anchor["temporal_weight"], w, (ident, anchor["offset"], "time weight"))
                combined += w*power
                if w > 0:
                    for pid, v in items.items():
                        id_mass[pid] += v["overall_weight"]
            if total:
                np.testing.assert_allclose(stored[r["psd_key"]], combined, atol=1e-12)
                close(float(combined[0].sum()), 1., ident)
                close(fsum(id_mass.values()), 1., ident)
                require(r["distinct_ids"] == len(id_mass), (ident, "unique contributors"))
                close(r["effective_ids"], 1/fsum(v*v for v in id_mass.values()), ident)
                close(r["added_weight"], fsum(a["added_weight"]*a["temporal_weight"] for a, _ in accepted), ident)
                for bpm, archived in json.loads(r["added_peak_fractions"]).items():
                    i = int(np.argmin(np.abs(grid*60-float(bpm))))
                    close(float(combined[1, i]/combined[0, i]), archived, (ident, bpm))
            result.append(dict(zip(RATE, ident, strict=True), row_type="window", coverage=cover,
                               anchor_count=len(records), unique_weighted_ids=len(id_mass),
                               normalized_weight_mass=fsum(id_mass.values()), predicted_bpm=r["predicted_bpm"],
                               reason=r["reason"], added_weight=r["added_weight"]))
        require(not rates, "unexpected rate group")
    return result, len(features)


def spatial_audit(slots, membership, clocks):
    archived = index((r for r in rows(PRIOR / "reference_informed/crop_by_anchor.csv") if r["duration"] == 8),
                     (*SLOT, "population"))
    buckets = group((r for r in rows(PRIOR / "reference_informed/crop_by_frame.csv.gz") if r["duration"] == 8),
                    (*SLOT, "frame_index"))
    area_time, known_counts = defaultdict(Counter), Counter()
    for ident, entries in buckets.items():
        slot, frame = ident[:-1], ident[-1]
        first, stop = slots[slot]
        require(first <= frame < stop, ("spatial frame", ident))
        by_pop = {r["population"]: r for r in entries}
        require(len(entries) == len(by_pop) == 4, ident)
        long, local, added = (by_pop[p] for p in ("long_local", "all_local", "added_only"))
        require(local["eligible_pixels"] == long["eligible_pixels"] + added["eligible_pixels"]
                and local["eligible_ids"] == long["eligible_ids"] + added["eligible_ids"], ident)
        counts = [r["crop_pixels"] for r in entries]
        require(all(v == counts[0] for v in counts), ident)
        if counts[0] is not None:
            require(local["overlap_pixels"] == long["overlap_pixels"] + added["overlap_pixels"]
                    and local["overlapping_ids"] == long["overlapping_ids"] + added["overlapping_ids"]
                    and 0 <= local["overlap_pixels"] <= counts[0], ident)
        for pop, r in by_pop.items():
            require(r["decoder_seconds"] == clocks[slot[0]][frame], (slot, frame))
            strip = area_time[(*slot, pop)]
            strip["pixel_frames"] += r["eligible_pixels"]
            strip["frames"] += 1
            if r["crop_pixels"] is not None:
                dt = r["interval_seconds"]
                strip["crop_pixel_seconds"] += dt*r["crop_pixels"]
                strip["overlap_pixel_seconds"] += dt*r["overlap_pixels"]
                strip["eligible_pixel_seconds"] += dt*r["eligible_pixels"]
                known_counts[(*slot, pop)] += 1
    result = []
    for ident, mass in area_time.items():
        r = archived.pop(ident)
        slot, pop = ident[:-1], ident[-1]
        if pop == "full_window":
            selected = [v for v in membership[slot].values() if v["full_rgb"]]
        else:
            selected = [v for v in membership[slot].values() if pop == "all_local"
                        or v["added"] == (pop == "added_only")]
        require(len(selected) == r["eligible_ids"] and sum(v["pixel_frames"] for v in selected)
                == mass["pixel_frames"] and r["frames"] == mass["frames"] == slots[slot][1]-slots[slot][0]
                and r["frames_with_crop"] == known_counts[ident], (slot, pop))
        for field in ("crop_pixel_seconds", "overlap_pixel_seconds", "eligible_pixel_seconds"):
            close(r[field], mass[field], (slot, pop, field))
        if mass["crop_pixel_seconds"]:
            close(r["crop_pixel_area_time_fraction"], mass["overlap_pixel_seconds"]/mass["crop_pixel_seconds"], ident)
        result.append(dict(row_type="spatial_anchor", **r))
    require(not archived, "missing spatial anchor rows")
    return result, len(buckets)


def conditional_audit(windows):
    predictions = index(windows, RATE)
    conditional = index((r for r in rows(PRIOR / "reference_informed/conditional_rates.csv")
                         if r["duration"] == 8), RATE)
    lookup = index((r for r in rows(PRIOR / "reference_informed/rate_metrics.csv")
                    if r["duration"] == 8), STATS)
    for ident, r in conditional.items():
        p = predictions[ident]
        require(r["evaluation_policy"] == POLICY and r["strict_signed_error"] is None
                and r["predicted_bpm"] == p["predicted_bpm"], ident)
        if r["predicted_bpm"] is not None:
            close(r["signed_error"], r["predicted_bpm"]-r["reference_bpm"], ident)
        require(r["within_5"] == (r["signed_error"] is not None and abs(r["signed_error"]) <= 5+1e-12), ident)
        p.update(reference_bpm=r["reference_bpm"], signed_error=r["signed_error"], within_5=r["within_5"])
    require(conditional.keys() == predictions.keys(), "conditional keys")
    summary = []
    def metrics(ident, records):
        old = lookup.pop(ident)
        errors = [r["signed_error"] for r in records if r["signed_error"] is not None]
        require((old["planned"], old["available"], old["within_5"], old["evaluable"]) ==
                (len(records), sum(r["predicted_bpm"] is not None for r in records),
                 sum(r["within_5"] for r in records), len(errors)), ident)
        if errors:
            for col, value in (("mae", np.mean(np.abs(errors))), ("rmse", np.sqrt(np.mean(np.square(errors)))),
                               ("bias", np.mean(errors))):
                close(old[col], value, (ident, col))
        return dict(row_type="aggregate", **old)
    primary = []
    for ident, records in group(conditional.values(), STATS).items():
        summary.append(metrics(ident, records))
        if ident[1] == "primary":
            primary.extend(r | dict(recording="both_development") for r in records)
    for ident, records in group(primary, STATS).items():
        summary.append(metrics(ident, records))
    require(not lookup, "unmatched summary cells")
    pair_rows = []
    for r in rows(PRIOR / "reference_informed/matched_rates.csv"):
        if r["duration"] != 8 or r["comparison"] != "T-all":
            continue
        lhs = conditional[key(r | dict(branch=r["control"]), RATE)]
        rhs = conditional[key(r | dict(branch="T-all"), RATE)]
        require(key(r, BOUNDS) == key(lhs, BOUNDS) == key(rhs, BOUNDS)
                and (r["control_bpm"], r["comparison_bpm"], r["control_error"], r["comparison_error"])
                == (lhs["predicted_bpm"], rhs["predicted_bpm"], lhs["signed_error"], rhs["signed_error"]), r)
        require((r["within_5_gain"], r["within_5_loss"]) ==
                (rhs["within_5"] and not lhs["within_5"], lhs["within_5"] and not rhs["within_5"]), r)
        if r["both_resolved"]:
            close(r["absolute_error_delta"], abs(rhs["signed_error"])-abs(lhs["signed_error"]), r)
        pair_rows.append(dict(row_type="archived_pair", **r))
    require(len(pair_rows) == 104, "8 s pair count")
    return summary, pair_rows


def comparator_config(cfg):
    return dict(
        gate="No new processing until authorized recordings, an approved clock policy, frozen adapter and protocol.",
        source="Stage 13.6 verified freeze",
        branches=[dict(name="V1", weighting="historical", transfer="pending exact adapter and historical eligibility replay"),
                  dict(name="T20", weighting="equal", duration=20)]
        + [dict(name=branch, weighting=weight, duration=8) for branch in BRANCHES for weight in ("equal", "bounded")],
        methods=list(METHODS), spectral=cfg["spectral"], candidate=cfg["candidate"], f1=cfg["f1"],
        settings={name: cfg[name] for name in ("anchor_offsets", "minimum_observed_fraction", "minimum_distinct_ids",
                                              "minimum_coverage", "edge_trim_samples", "edge_diagnostic_samples",
                                              "common_grid_hz", "membership", "extraction", "spectrum", "weighting",
                                              "peaks")},
        reference="Separate post-freeze join. Strict error requires independent physical synchronization.",
        new_input_transfer="Requires equivalent whole-mask RGB, persistent numeric ID semantics, and validated "
                           "native or preregistered resampled timing. Mark unavailable when compatibility fails.",
        bounded_clip=dict(recording="recording_02", start_seconds=10, end_seconds=30,
                          context_seconds=2, maximum_nominal_regions=150,
                          prerequisite="Upstream permission, compatible isolated build and synthetic identity/RGB pass"))


def audit(directory):
    started = perf_counter()
    directory.mkdir()
    frozen = read_json(PRIOR / "prediction_freeze.json")
    reg = read_json(PRIOR / "preregistration.json")
    expected = reg["preserved"] | reg["deferred_archive_checks"]
    for subset in frozen.values():
        expected.update(subset)
    verify(expected)
    snapshot = hashes([p for p in PRIOR.rglob("*") if p.is_file()] + [Path(__file__).resolve(), SPEC])
    cfg = read_json(PRIOR / "frozen_config.json")
    write_json(directory / "frozen_comparators.json", comparator_config(cfg))
    all_slots, all_members, clocks, counts, windows = {}, {}, {}, {}, []
    for r in RECORDINGS:
        folder = PRIOR / "prediction" / r.name
        with np.load(folder / "clock.npz", allow_pickle=False) as clock_file:
            times = clock_file["times"]
        clocks[r.name] = times[:, 0]
        plan = [w for w in cfg["windows"] if w["recording"] == r.name]
        slots, members, runs, memberships = exact_membership(r, folder, plan, times)
        outputs, features = spectral_audit(folder, clocks[r.name], members)
        windows.extend(outputs)
        all_slots.update(slots)
        all_members.update(members)
        counts[r.name] = dict(runs=runs, windows=len(plan), candidate_membership_rows=memberships,
                             eight_second_feature_rows=features)
        print(r.name, counts[r.name], flush=True)
    spatial, frames = spatial_audit(all_slots, all_members, clocks)
    aggregate, pairs = conditional_audit(windows)
    write_csv(directory / "stage13_6_audit.csv", aggregate + windows + pairs + spatial)
    verify(expected)
    verify(snapshot)
    write_json(directory / "historical_hash_verification.json",
               dict(sealed_digests=expected, before_after_snapshot=snapshot,
                    unique_verified_files=len(expected.keys() | snapshot.keys()),
                    before_after_identical=True, held_out_inventory_only=True))
    write_json(directory / "audit_runtime.json", dict(recordings=counts, exact_spatial_frame_anchor_rows=frames,
                                                        aggregate_rows=len(aggregate), window_rows=len(windows),
                                                        paired_rows=len(pairs), spatial_rows=len(spatial),
                                                        wall_seconds=perf_counter()-started, peak_bytes=peak_memory()))
    print(f"Verified {len(aggregate)} aggregate cells, {len(windows)} rates, {len(pairs)} pairs "
          f"and {len(spatial)} spatial anchors", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUT / "stage13_7")
    args = parser.parse_args()
    target = args.output.resolve()
    require(target.parent == OUT and target.name.startswith("stage13_7"), "use a fresh Stage 13.7 suffix")
    audit(target)
