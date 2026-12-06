"""Read-only Stage 14.1D audit of the sealed supplementary UBFC pilot."""
from collections import Counter, defaultdict
import hashlib
from math import ceil, fsum, isclose, sqrt
from pathlib import Path
import sys
from time import perf_counter

import cv2
import numpy as np
from matplotlib import use
use("Agg")
from matplotlib import pyplot as plt
from matplotlib.patches import Rectangle
from scipy import signal

from src.evaluation import collapse_duplicates, time_weighted
from src.face_roi_baseline import roi_observation
from stage13_2 import rows, write_csv
from stage14_1a_intake import OUTPUTS, WORKSPACE, digest, read_json, write_json
from stage14_1c_evaluate import CONFIG, WINDOW, PILOT, INTAKE, key, unique, require, select_source

GAP = .25
BAND = (.7, 3.5)
JOIN = CONFIG + WINDOW[1:]


def parse(raw):
    lines = raw.splitlines()
    require(len(lines) == 3, "Expected exactly three numeric rows")
    data = [np.array([float(token) for token in line.split()]) for line in lines]
    require(len({len(x) for x in data}) == 1 and len(data[0]) >= 2, "Unequal or empty rows")
    return data


def clock_flags(t):
    if not np.isfinite(t).all() or np.any(np.diff(t) < 0) or t[-1] <= t[0]:
        return "invalid_timestamp_order_or_span"
    cadence = np.median(np.diff(np.unique(t)))
    return "" if .01 <= cadence <= .1 else "unexpected_seconds_cadence"


def collapse(t, x):
    groups = defaultdict(list)
    for time, value in zip(t, x, strict=True):
        groups[time].append(value)
    return np.array(list(groups)), np.array([
        fsum(v) / len(v) if np.isfinite(v).all() else np.nan for v in groups.values()])


def support(t, x, a, b):
    if a < t[0] or b > t[-1]:
        return None, "outside_reference_support", None
    left = np.searchsorted(t, a, side="right") - 1
    right = np.searchsorted(t, b, side="left") + 1
    gap = float(np.diff(t[left:right]).max())
    if gap > GAP:
        return None, "reference_gap_exceeds_limit", gap
    if not np.isfinite(x[left:right]).all():
        return None, "nonfinite_hr_in_window_support", gap
    return slice(left, right), "", gap


def integrate(t, x, a, b):
    bracket, reason, gap = support(t, x, a, b)
    if bracket is None:
        return None, reason, gap
    nodes = np.r_[a, t[(a < t) & (t < b)], b]
    values = np.interp(nodes, t[bracket], x[bracket])
    return float(np.trapezoid(values, nodes) / (b - a)), reason, gap


def candidates(freq, power, separation):
    if len(freq) < 2 or not np.any(power > 0):
        return []
    bins = signal.find_peaks(np.r_[-np.inf, power, -np.inf])[0] - 1
    picked = []
    for i in sorted(bins, key=lambda j: power[j], reverse=True):
        if all(abs(freq[i] - freq[j]) >= separation - 1e-10 for j in picked):
            picked.append(int(i))
        if len(picked) == 3:
            break
    return picked


def waveform(t, ppg, a, b, fs):
    bracket, reason, _ = support(t, ppg, a, b)
    if bracket is None:
        return dict(spectral_status=reason, beat_status=reason), None
    u = a + np.arange(ceil((b-a)*fs)) / fs
    u = u[u < b]
    x = np.interp(u, t[bracket], ppg[bracket])
    y = signal.detrend(x)
    freq = np.fft.rfftfreq(len(u), 1/fs)
    power = np.abs(np.fft.rfft(y * np.hanning(len(y))))**2
    band = (freq >= BAND[0]) & (freq <= BAND[1])
    indices = np.flatnonzero(band)
    spacing = fs / len(u)
    peaks = indices[candidates(freq[band], power[band], 2*spacing)]
    band_power = float(power[band].sum())
    total = float(power.sum())
    rms = float(np.std(y))
    flat = float(np.ptp(x)) == 0
    beat = signal.sosfiltfilt(signal.butter(3, BAND, btype="bandpass", fs=fs, output="sos"), y)
    out = dict(resample_hz=fs, uniform_samples=len(u), native_resolution_bpm=spacing*60,
               detrended_rms=rms, band_power_fraction=band_power/total if total else None,
               peak_bpm=float(freq[peaks[0]]*60) if len(peaks) and not flat else None,
               second_peak_bpm=float(freq[peaks[1]]*60) if len(peaks)>1 and not flat else None,
               second_to_first_power=float(power[peaks[1]]/power[peaks[0]]) if len(peaks)>1 else None)
    peak = peaks[0] if len(peaks) else 0
    out["peak_neighborhood_band_fraction"] = (
        float(power[band & (abs(freq-freq[peak]) <= spacing*1.01)].sum()/band_power) if band_power else None)
    out["dominant_broad_bpm"] = float(freq[np.argmax(power)]*60) if not flat else None
    out["spectral_status"] = (
        "flat_or_no_power" if flat or not band_power else
        "low_band_fraction" if out["band_power_fraction"] < .1 else
        "competing_peaks" if (out["second_to_first_power"] or 0) >= .75 else "diagnostic_peak")
    marked = []
    for sign, name in ((1, "positive"), (-1, "negative")):
        idx, _ = signal.find_peaks(sign*beat, distance=ceil(fs/BAND[1]), prominence=.5*np.std(beat))
        idx = idx[(u[idx] >= a+1) & (u[idx] < b-1)] if not flat else np.array([], int)
        marked.append(idx)
        intervals = np.diff(u[idx])
        plausible = intervals <= 1/BAND[0]
        good = intervals[plausible]
        out.update({f"{name}_beats": len(idx), f"{name}_intervals_seconds": intervals.tolist(),
                    f"{name}_plausible_intervals": len(good),
                    f"{name}_median_bpm": float(60/np.median(good)) if len(good)>=3 else None,
                    f"{name}_interval_cv": float(np.std(good)/np.mean(good)) if len(good)>=3 else None})
    pos, neg = out["positive_median_bpm"], out["negative_median_bpm"]
    out["beat_status"] = (
        "insufficient_intervals" if None in (pos, neg) else
        "ambiguous" if (abs(pos-neg) > 6 or any(
            out[f"{name}_interval_cv"] > .2 or
            out[f"{name}_plausible_intervals"] < .8*(out[f"{name}_beats"]-1)
            for name in ("positive", "negative"))) else "diagnostic_polarities_consistent")
    return out, (u, x, beat, freq, power, marked)


def equal(a, b):
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return isclose(a, b, rel_tol=1e-13, abs_tol=1e-12)
    return a == b


def compare(actual, archived, fields, columns):
    old = unique(archived, fields)
    new = unique(actual, fields)
    require(old.keys() == new.keys(), f"Exact join mismatch {fields}")
    for k, row in new.items():
        for column in columns:
            require(equal(row[column], old[k][column]), f"Mismatch {k} {column}: {row[column]} / {old[k][column]}")


def fixtures():
    for raw in ("0 1\n1 2", "0 1\n2\n0 .04", "q 1\n1 2\n0 .04"):
        try:
            parse(raw)
        except ValueError:
            continue
        raise AssertionError("Malformed reference accepted")
    p, h, t = parse("12 7 6\n75 78 76\n0 .035 .066")
    assert not clock_flags(t) and clock_flags(h) and clock_flags(p)
    assert clock_flags(t*1000) == "unexpected_seconds_cadence"
    for t, x, a, b, expected in [
        (np.arange(8)/8, np.full(8, 75.), .03, .7, 75),
        (np.arange(8)/8, 60+20*np.arange(8)/8, .03, .7, 67.3),
        (np.array([0., .125, .5]), np.ones(3), 0., .5, None),
        (np.arange(8)/8, np.ones(8), -.01, .5, None),
        (np.arange(4)/8, np.array([60., np.nan, 80., 90.]), 0., .3, None)]:
        value, reason, gap = integrate(t, x, a, b)
        old = time_weighted(t, x, a, b, GAP)
        assert equal(value, expected) and equal(value, old["reference_bpm"])
        assert reason == old["reference_reason"] and equal(gap, old["max_support_gap_seconds"])
    t, x = np.array([0., .125, .125, .25]), np.array([60., 70., 90., 100.])
    for array, old in zip(collapse(t, x), collapse_duplicates(t, x)[:2]):
        assert np.array_equal(array, old)
    t = np.arange(601)/30
    x = np.sin(2*np.pi*1.5*t)
    value, _ = waveform(t, x, 0, 20, 30)
    assert equal(value["peak_bpm"], 90) and abs(value["positive_median_bpm"]-90) < 4
    keep = (t < 8) | (t > 9)
    assert waveform(t[keep], x[keep], 0, 20, 30)[0]["spectral_status"] == "reference_gap_exceeds_limit"
    first = [{"k": 1, "v": 3}, {"k": 2, "v": 4}]
    compare(first, first[::-1], ("k",), ("v",))
    for invalid in (first[:1], first+[first[0]], [{"k": 1, "v": 4}, {"k": 2, "v": 3}]):
        try:
            compare(first, invalid, ("k",), ("v",))
        except ValueError:
            continue
        raise AssertionError("Invalid join accepted")


def snapshot(out, source, archived):
    manifest = read_json(source / "recording_manifest.json")
    pilot = next(r for r in read_json(INTAKE)["recordings"] if r["recording_id"] == PILOT)
    video = Path(manifest["recording"]["video"]).resolve(strict=True)
    assert video == (WORKSPACE / "datasets/UBFC_new" / PILOT / "vid.avi").resolve()
    reference = video.with_name("ground_truth.txt").resolve(strict=True)
    assert reference.parent == video.parent and video.stat().st_nlink == reference.stat().st_nlink == 1
    expected = {Path(path): sha for path, sha in read_json(archived / "input_hash_receipt.json")["sha256"].items()}
    seal_path = source / "prediction_freeze.json"
    seal = read_json(seal_path)
    ext = read_json(source / "extraction_checkpoint.json")
    policy = read_json(archived / "evaluation_config.json")
    checks = [
        (video, pilot["video_sha256"]), (reference, pilot["reference_sha256"]),
        (video, manifest["recording"]["video_sha256"]), (reference, manifest["paired_reference_fingerprint"]),
        (seal_path, policy["seal_sha256"]),
        (source/"extraction_checkpoint.json", seal["extraction_checkpoint_sha256"]),
        (source.parent.parent/"stage14_1b_predict.py", seal["code_sha256"]),
    ]
    checks += [(source / p, sha) for table in (seal["files"], ext["files"]) for p, sha in table.items()]
    checks += [(Path(p), sha) for table in (manifest["source_sha256"], policy["frozen_config_sha256"])
               for p, sha in table.items()]
    checks += [(archived / p, sha) for p, sha in read_json(archived / "output_hash_receipt.json")["files"].items()]
    for path, sha in checks:
        require(expected.get(path, sha) == sha, f"Receipt disagreement {path}")
        expected[path] = sha
    for path in (INTAKE, archived/"input_hash_receipt.json", archived/"output_hash_receipt.json",
                 WORKSPACE/"datasets/UBFC_new/README.md", Path(__file__).resolve(),
                 WORKSPACE/"stages/stage_14_1d_reference_integrity_audit_prompt.md"):
        expected[path] = digest(path)
    assert policy["max_reference_gap_seconds"] == GAP and not policy["strict_available"]
    accessed = Counter()

    def guard(event, args):
        if event != "open" or isinstance(args[0], int):
            return
        path = Path(args[0]).resolve()
        if path.is_relative_to(WORKSPACE/"datasets") or path in (WORKSPACE/"vid.avi", WORKSPACE/"ground_truth.txt"):
            require(path in (video, reference, WORKSPACE/"datasets/UBFC_new/README.md") and not ((args[2] or 0) & 3), f"Dataset scope violation {path}")
            accessed[str(path)] += 1

    sys.addaudithook(guard)
    verify(expected)
    write_json(out/"input_hash_receipt.json", dict(verified_before_reference_parse=True,
               sha256={str(path): sha for path, sha in expected.items()}))
    return expected, reference, accessed, ext, manifest, policy


def verify(expected):
    for path, sha in expected.items():
        require(digest(path) == sha, f"Digest mismatch {path}")


def summary_stats(x):
    finite = x[np.isfinite(x)]
    return dict(length=len(x), first_12=x[:12].tolist(), last_12=x[-12:].tolist(),
                nonfinite=int(len(x)-len(finite)), zero=int((finite==0).sum()),
                negative=int((finite<0).sum()), unique=len(np.unique(finite)),
                minimum=float(finite.min()), maximum=float(finite.max()),
                median=float(np.median(finite)), percentiles_1_5_25_75_95_99=np.percentile(finite,[1,5,25,75,95,99]).tolist())


def run_reference(out, ref, clock, ext, archived, policy):
    ppg, hr, raw = parse(ref.read_text(encoding="utf-8-sig"))
    assert not clock_flags(raw)
    t0, v0 = float(raw[0]), float(clock[0])
    t = raw - t0
    ht, hx = collapse(t, hr)
    pt, px = collapse(t, ppg)
    old_t, old_hr, duplicates = collapse_duplicates(t, hr)
    assert np.array_equal(ht, old_t) and np.array_equal(hx, old_hr, equal_nan=True)
    dt = np.diff(t)
    dt_unique = np.diff(ht)
    fs = float(1/np.median(dt_unique))
    stats = [dict(row=i, meaning=label) | summary_stats(x)
             for i, (label, x) in enumerate(zip(("PPG", "reported HR", "timestamp", "timestamp interval"),
                                                (ppg, hr, raw, dt)))]
    stats[-1].update(duplicate_groups=len(duplicates), duplicate_intervals=int((dt==0).sum()),
                     gaps_over_025=int((dt_unique>GAP).sum()), negative_intervals=int((dt<0).sum()))
    write_csv(out/"raw_row_summary.csv", stats)
    windows, diagnostics, visuals = [], [], {}
    for grid, anchor in (("primary", 0), ("secondary", 1)):
        for i, w in enumerate(ext["plans"][grid]["windows"]):
            start, end = w["start"], w["end"]
            assert (w["index"], start, end) == (i, anchor+10*i, anchor+10*i+20)
            a, b = start-v0, end-v0
            first, stop = map(int, np.searchsorted(clock-v0, (a,b)))
            assert (first,stop) == (w["first_frame"], w["stop_frame"])
            tags = dict(zip(WINDOW, (grid,i,start,end,first,stop-1)))
            mask = (t>=a) & (t<b)
            local = hr[mask]
            target, reason, gap = integrate(ht,hx,a,b)
            frozen = time_weighted(ht,hx,a,b,GAP)
            assert equal(target,frozen["reference_bpm"]) and reason == frozen["reference_reason"]
            assert equal(gap,frozen["max_support_gap_seconds"])
            counts = Counter(local.tolist())
            flags = []
            if np.any(local<42):
                flags.append("below_frozen_search_band_values")
            if np.any(local<=10):
                flags.append("possible_invalid_low_codes")
            if np.any(np.abs(np.diff(local))>=15):
                flags.append("adjacent_jump_at_least_15_bpm")
            if any(n>1 for n in counts.values()):
                flags.append("repeated_values")
            runs = np.diff(np.r_[0, np.flatnonzero(np.diff(local)!=0)+1, len(local)])
            if runs.max()/fs >= 2:
                flags.append("constant_run_at_least_2s")
            windows.append(tags | dict(scenario=policy["scenario"], scenario_start_seconds=a,scenario_end_seconds=b,
                reference_bpm=target, reference_status="available" if target is not None else "unavailable",
                reference_reason=reason or None, max_support_gap_seconds=gap, raw_half_open_samples=len(local),
                unique_half_open_samples=int(((ht>=a)&(ht<b)).sum()), sample_mean_bpm=float(np.mean(local)),
                minimum_bpm=float(local.min()), maximum_bpm=float(local.max()), median_bpm=float(np.median(local)),
                below_42_samples=int((local<42).sum()), at_most_10_samples=int((local<=10).sum()),
                longest_constant_run_samples=int(runs.max()), max_adjacent_jump_bpm=float(abs(np.diff(local)).max()),
                reported_hr_value_counts=dict(sorted(counts.items())), flags=flags))
            d, visuals[grid,i] = waveform(pt,px,a,b,fs)
            pp = ppg[mask]
            diagnostics.append(tags | dict(reported_hr_bpm=target, ppg_min=float(pp.min()), ppg_max=float(pp.max()),
                ppg_fraction_at_extrema=float(np.mean((pp==pp.min()) | (pp==pp.max()))),
                ppg_identical_neighbor_fraction=float(np.mean(np.diff(pp)==0)),
                peak_minus_reported_bpm=d["peak_bpm"]-target if None not in (d.get("peak_bpm"),target) else None) | d)
    assert len(windows) == 10
    compare(windows,list(rows(archived/"reference_window_support.csv")),WINDOW,
            ("reference_bpm","max_support_gap_seconds","reference_reason","reference_status",
             "raw_half_open_samples","unique_half_open_samples","scenario_start_seconds","scenario_end_seconds"))
    write_csv(out/"reference_window_audit.csv",windows)
    write_csv(out/"reference_ppg_diagnostics.csv",diagnostics)
    return windows, diagnostics, visuals, (t, ppg, hr, t0, v0, fs)

def replay(out, source, archived, windows, fps):
    targets = unique(windows,WINDOW)
    frozen = list(rows(source/"prediction/unvalidated_rates.csv"))
    branches = read_json(source/"comparators.json")["branches"] + [dict(name="Face ROI", weighting="historical")]
    expected = {(w["grid"], m, b["name"], b["weighting"], b.get("duration",20), *key(w,WINDOW[1:]))
                for w in windows for m in ("pos","chrom") for b in branches}
    assert set(unique(frozen,JOIN)) == expected
    evaluated, groups = [], defaultdict(list)
    for r in frozen:
        w = targets[key(r,WINDOW)]
        bpm = r["predicted_bpm"]
        assert r["recording"] == PILOT and equal(r["fps"],fps)
        assert (bpm is not None) == (r["estimate_status"] == "valid_estimate")
        if bpm is not None:
            assert 42 <= bpm <= 210 and (r["peak_hz"] is None or equal(bpm,r["peak_hz"]*60))
        ref = w["reference_bpm"]
        err = bpm-ref if None not in (bpm,ref) else None
        e = r | {f:w[f] for f in ("reference_bpm","reference_status","reference_reason","scenario")}
        e.update(signed_error_bpm=err,absolute_error_bpm=abs(err) if err is not None else None,
                 squared_error_bpm2=err**2 if err is not None else None,
                 strict_status="unavailable_physical_synchronization")
        evaluated.append(e)
        groups[key(e,CONFIG)].append(e)
    fields = ("reference_bpm","reference_status","reference_reason","predicted_bpm","estimate_status",
              "signed_error_bpm","absolute_error_bpm","squared_error_bpm2")
    historical_rows = list(rows(archived/"evaluation_windows.csv"))
    compare(evaluated,historical_rows,JOIN,fields)
    old = unique(historical_rows,JOIN)
    max_delta = max(abs(e["signed_error_bpm"]-old[key(e,JOIN)]["signed_error_bpm"])
                    for e in evaluated if e["signed_error_bpm"] is not None)
    metrics = []
    for identity, local in sorted(groups.items()):
        errors = [e["signed_error_bpm"] for e in local if e["signed_error_bpm"] is not None]
        n = len(errors)
        metrics.append(dict(zip(CONFIG,identity)) | dict(planned=len(local),jointly_evaluable=n,
            resolved=sum(e["predicted_bpm"] is not None for e in local),
            mae_bpm=fsum(map(abs,errors))/n if n else None,
            rmse_bpm=sqrt(fsum(e**2 for e in errors)/n) if n else None,
            bias_bpm=fsum(errors)/n if n else None,within_5_count=sum(abs(e)<=5 for e in errors)))
    compare(metrics,list(rows(archived/"metrics.csv")),CONFIG,
            ("planned","jointly_evaluable","resolved","mae_bpm","rmse_bpm","bias_bpm","within_5_count"))
    pairs, details = [], []
    archived_pairs = list(rows(archived/"matched_metrics.csv"))
    tags = ("grid","method","left_branch","left_weight","left_duration","right_branch","right_weight","right_duration")
    for r in archived_pairs:
        g,m,lb,lw,ld,rb,rw,rd = key(r,tags)
        a = unique(groups[g,m,lb,lw,ld],WINDOW)
        b = unique(groups[g,m,rb,rw,rd],WINDOW)
        assert a.keys() == b.keys()
        matched = []
        for k,x in a.items():
            y = b[k]
            assert x["reference_bpm"] == y["reference_bpm"]
            l, z = x["absolute_error_bpm"],y["absolute_error_bpm"]
            status = ("matched" if None not in (l,z) else "left_only" if l is not None else
                      "right_only" if z is not None else "neither")
            hit_l, hit_r = l is not None and l<=5, z is not None and z<=5
            both = status == "matched"
            matched.append(dict(zip(tags,key(r,tags))) | dict(zip(WINDOW,k)) | dict(
                reference_bpm=x["reference_bpm"], support=status, left_predicted_bpm=x["predicted_bpm"],
                right_predicted_bpm=y["predicted_bpm"], left_absolute_error=l,right_absolute_error=z,
                left_minus_right_absolute_error=l-z if both else None,
                within_5_gain=both and hit_l and not hit_r,within_5_loss=both and hit_r and not hit_l,
                within_5_left_only=not both and hit_l,within_5_right_only=not both and hit_r))
        joint = [v for v in matched if v["support"]=="matched"]
        details.extend(matched)
        pair = dict(zip(tags,key(r,tags))) | dict(planned=len(matched),paired=len(joint))
        for name,col in (("left_matched_mae","left_absolute_error"),("right_matched_mae","right_absolute_error"),
                         ("mean_left_minus_right_absolute_error","left_minus_right_absolute_error")):
            pair[name] = fsum(v[col] for v in joint)/len(joint) if joint else None
        for name in ("within_5_gain","within_5_loss","within_5_left_only","within_5_right_only"):
            pair[name] = sum(v[name] for v in matched)
        for name in ("left_only","right_only","neither"):
            pair[name] = sum(v["support"]==name for v in matched)
        pairs.append(pair)
    compare(pairs,archived_pairs,tags,tuple(k for k in pairs[0] if k not in tags))
    compare(details,list(rows(archived/"matched_windows.csv")),tags+WINDOW[1:],
            tuple(k for k in details[0] if k not in tags+WINDOW))
    for name,data in (("independent_error_replay",evaluated),("independent_metrics",metrics),
                      ("independent_matched_metrics",pairs),("independent_matched_windows",details)):
        write_csv(out/f"{name}.csv",data)
    write_csv(out/"historical_summary_comparison.csv",[
        r for r in rows(archived/"historical_comparison.csv") if r["recording"] in ("original_recording","recording_02")])
    return evaluated,metrics,groups,max_delta


def save(fig, out, name):
    fig.savefig(out/"plots"/f"{name}.png", dpi=115)
    plt.close(fig)


def roi_audit(out, source, folder, windows, evaluated, provenance, diagnostics):
    base = source/"prediction/v1_and_face"
    rgb = read_json(folder/"roi_rgb.json")
    candidate = list(rows(base/"roi_candidate_samples.csv"))
    clock = np.array([r["decoder_timestamp_seconds"] for r in provenance])
    assert len(rgb)==len(candidate)==len(clock)
    for i,(r,c,p) in enumerate(zip(rgb,candidate,provenance,strict=True)):
        assert r["frame_index"]==c["frame_index"]==p["frame_index"]==i
        assert r["fps_metadata"]==p["fps_metadata"] and r["decoder_backend"]==p["decoder_backend"]
        assert r["roi_status"]==c["roi_status"] and len(r["detections"])==r["detection_count"]
        assert r["decoder_timestamp_seconds"]==c["decoder_seconds"]==clock[i]
        assert r["nominal_timestamp_seconds"]==c["nominal_seconds"]==p["nominal_timestamp_seconds"]
        assert p["source_sha256"]==p["bgr_sha256"]==p["worker_bgr_sha256"]
        if r["roi_status"]=="valid":
            x,y,x1,y1 = r["roi_xyxy"]
            assert 0<=x<x1<=640 and 0<=y<y1<=480 and r["roi_pixels"]==(x1-x)*(y1-y)
    checked = {}
    previews = sorted(folder.glob("pixels_*.png"))
    for path in previews:
        i = int(path.stem.split("_")[-1])
        frame = cv2.imread(str(path),cv2.IMREAD_COLOR)
        assert hashlib.sha256(frame.tobytes()).hexdigest()==provenance[i]["bgr_sha256"]
        observed = roi_observation(frame,rgb[i]["detections"])
        assert all(rgb[i][k]==v for k,v in observed.items())
        checked[i] = frame
    chosen = sorted(checked)
    fig,axes = plt.subplots(1,3,figsize=(13,4),layout="constrained")
    for ax,i in zip(axes,(chosen[0],chosen[len(chosen)//2],chosen[-1])):
        ax.imshow(cv2.cvtColor(checked[i],cv2.COLOR_BGR2RGB))
        r = rgb[i]
        if r["roi_xyxy"]:
            x,y,x1,y1 = r["roi_xyxy"]
            ax.add_patch(Rectangle((x,y),x1-x,y1-y,fill=False,color="lime",linewidth=2))
        ax.set(title=f"Frame {i} / {clock[i]:.2f} s / {r['roi_status']}")
        ax.axis("off")
    save(fig,out,"roi_crop_overlays")
    lookup = {(e["grid"],e["window_index"],e["method"]):e for e in evaluated if e["branch"]=="Face ROI"}
    diag = unique(diagnostics,WINDOW)
    archived = {(r["grid"],r["window_index"],r["pipeline"].removeprefix("face_roi_")):r for r in read_json(base/"predictions.json")
                if r["pipeline"].startswith("face_roi_")}
    waves,spectra = defaultdict(list),defaultdict(list)
    for path,table in (("estimator_waveforms.csv",waves),("frequency_spectra.csv",spectra)):
        for r in rows(base/path):
            if r["pipeline"].startswith("face_roi_"):
                table[r["grid"],r["window_index"],r["pipeline"].removeprefix("face_roi_")].append(r)
    audit, contrasts = [],[]
    with np.load(source/"prediction/tracklets/spectra.npz") as store:
        freq = store["grid_hz"]
        for w in windows:
            grid,i = w["grid"],w["window_index"]
            first,last = w["first_frame"],w["last_frame"]
            local = rgb[first:last+1]
            fig,axes = plt.subplots(3,2,figsize=(12,9),layout="constrained")
            for channel in "rgb":
                axes[0,0].plot(clock[first:last+1],[r[f"mean_{channel}"] for r in local],
                               color=channel,label=channel.upper())
            axes[0,0].set(xlabel="Archived decoder time (s)",ylabel="Mean channel (0–255)")
            axes[0,0].legend()
            boxes = np.array([r["roi_xyxy"] or [np.nan]*4 for r in local])
            for values,label in zip(boxes.T,("left","top","right","bottom")):
                axes[0,1].plot(clock[first:last+1],values,label=label)
            axes[0,1].set(xlabel="Archived decoder time (s)",ylabel="Crop coordinate (pixels)")
            axes[0,1].legend(ncol=2)
            for j,m in enumerate(("pos","chrom"),1):
                k = grid,i,m
                a,c = archived[k],lookup[k]
                assert a["recording_id"]==PILOT and a["expected_samples"]==len(local)
                assert key(a,WINDOW[:4])==key(w,WINDOW[:4])
                assert a["candidate_bpm"]==c["predicted_bpm"] and a["estimate_status"]==c["estimate_status"]
                statuses = Counter(r["roi_status"] for r in local)
                cand = Counter(r[f"{m}_status"] for r in candidate[first:last+1])
                wave = waves[k]
                assert [r["frame_index"] for r in wave]==list(range(first,last+1))
                assert [r["decoder_seconds"] for r in wave]==clock[first:last+1].tolist()
                assert a["detector_missing_samples"]==len(local)-statuses["valid"]
                s = spectra[k]
                f,p = [np.array([r[field] for r in s]) for field in ("frequency_hz","psd")]
                idx = candidates(f,p,.10) if len(f) else []
                axes[j,0].plot(clock[first:last+1],[r["value"] for r in wave],label="Estimator input")
                if all(r["value"] is None for r in wave):
                    axes[j,0].plot(clock[first:last+1],[r[f"{m}_value"] for r in candidate[first:last+1]],
                                   label="Candidate cache")
                    axes[j,0].legend()
                axes[j,0].set(title=f"{m.upper()} / {a['estimate_status']}", xlabel="Decoder time (s)",
                              ylabel="Signal (normalized units)")
                axes[j,1].plot(f*60,p)
                if idx:
                    axes[j,1].scatter(f[idx]*60,p[idx],color="tab:red")
                else:
                    axes[j,1].text(.5,.5,a["estimate_reason"],ha="center",transform=axes[j,1].transAxes)
                axes[j,1].set(xlim=(36,216),xlabel="Rate (BPM)",ylabel="Archived PSD")
                for limit in BAND:
                    axes[j,1].axvline(limit*60,color="gray",ls="--")
                audit.append(w | dict(method=m,roi_status_counts=dict(statuses),candidate_status_counts=dict(cand),
                    valid_roi_samples=statuses["valid"],valid_candidate_samples=cand["valid"],
                    detector_missing_samples=a["detector_missing_samples"],estimator_samples=sum(r["value"] is not None for r in wave),
                    predicted_bpm=c["predicted_bpm"],estimate_status=c["estimate_status"],estimate_reason=a["estimate_reason"],
                    top_separated_peaks_bpm=(f[idx]*60).tolist(),top_separated_peak_psd=p[idx].tolist(),
                    bbox_min=np.nanmin(boxes,axis=0).tolist(),bbox_max=np.nanmax(boxes,axis=0).tolist(),
                    pixel_checked_frames=[n for n in checked if first<=n<=last],
                    invalid_candidate_frame_indices=[r["frame_index"] for r in candidate[first:last+1] if r[f"{m}_status"]!="valid"]))
            fig.suptitle(f"Face ROI / {grid} window {i} / [{w['start_seconds']:g}, {w['end_seconds']:g}) s")
            save(fig,out,f"roi_{grid}_{i}")
            for e in evaluated:
                if key(e,WINDOW)!=key(w,WINDOW) or e["psd_key"] is None:
                    continue
                values = store[e["psd_key"]][int(grid=="secondary")]
                idx = candidates(freq,values,.10)
                d = diag[key(w,WINDOW)]
                contrasts.append(dict(zip(JOIN,key(e,JOIN))) | dict(
                    predicted_bpm=e["predicted_bpm"], frozen_spectral_peaks_bpm=(freq[idx]*60).tolist(),
                    contact_peak_bpm=d.get("peak_bpm"),contact_second_peak_bpm=d.get("second_peak_bpm"),
                    contact_status=d["spectral_status"], spectrum_key=e["psd_key"]))
    write_csv(out/"roi_signal_audit.csv",audit)
    write_csv(out/"frozen_spectral_comparison.csv",contrasts)
    return audit, sorted(checked), len(contrasts)

def reference_plots(out, windows, diagnostics, visuals, raw, groups):
    t,ppg,hr,*_ = raw
    fig,axes = plt.subplots(4,1,figsize=(12,9),layout="constrained")
    for ax,x,label in zip(axes,(ppg,hr,t),("Contact PPG (raw units)","Reported HR (BPM)","Timestamp (s)")):
        ax.plot(np.arange(len(x)),x)
        ax.set(xlabel="Sample index",ylabel=label)
    axes[3].plot(t[1:],np.diff(t))
    axes[3].axhline(GAP,ls="--",color="gray",label="Support limit")
    axes[3].set(xlabel="Rebased reference time (s)",ylabel="Interval (s)")
    axes[3].legend()
    save(fig,out,"reference_rows_and_intervals")
    for d in diagnostics:
        grid,i = d["grid"],d["window_index"]
        series = visuals[grid,i]
        if series is None:
            continue
        u,x,beat,f,power,marked = series
        fig,axes = plt.subplots(4,1,figsize=(12,10),layout="constrained")
        mask = (t>=u[0]) & (t<d["end_seconds"]-raw[4])
        axes[0].plot(t[mask],ppg[mask],label="Raw",alpha=.6)
        axes[0].plot(u,x,label="Resampled",lw=.8)
        axes[0].set(ylabel="PPG (raw units)")
        axes[0].legend()
        axes[1].plot(u,beat)
        for idx,label in zip(marked,("Positive","Negative")):
            axes[1].scatter(u[idx],beat[idx],s=12,label=label)
        axes[1].set(ylabel="Band-passed PPG (raw units)")
        axes[1].legend()
        axes[2].plot(t[mask],hr[mask])
        axes[2].set(xlabel="Rebased reference time (s)",ylabel="Reported HR (BPM)")
        axes[3].plot(f,power/max(float(power.max()),np.finfo(float).tiny))
        axes[3].axvspan(*BAND,color="tab:green",alpha=.15,label="Search band")
        for peak in (d["peak_bpm"],d["second_peak_bpm"]):
            if peak is not None:
                axes[3].axvline(peak/60,color="tab:orange",ls="--")
        axes[3].set(xlabel="Frequency (Hz)",ylabel="Relative spectral power",xlim=(0,f[-1]))
        fig.suptitle(f"Contact reference / {grid} window {i} / {d['spectral_status']} / {d['beat_status']}")
        save(fig,out,f"contact_{grid}_{i}")
    for grid in ("primary","secondary"):
        local = [d for d in diagnostics if d["grid"]==grid]
        mid = [(d["start_seconds"]+d["end_seconds"])/2 for d in local]
        for kind in ("reported","waveform"):
            fig,axes = plt.subplots(2,1,figsize=(12,8),sharex=True,layout="constrained")
            for m,ax in zip(("pos","chrom"),axes):
                for (g,method,branch,weight,_), predicted in groups.items():
                    if (g,method)!=(grid,m):
                        continue
                    predicted = sorted(predicted,key=lambda r:r["window_index"])
                    ax.plot(mid,[r["predicted_bpm"] for r in predicted],marker=".",alpha=.55,
                            label=f"{branch} {weight}" if weight!="historical" else branch)
                if kind=="reported":
                    ax.plot(mid,[d["reported_hr_bpm"] for d in local],"ko-",label="Reported HR window mean")
                else:
                    for field,marker,label in (("peak_bpm","x","Contact spectrum"),
                                               ("positive_median_bpm","^","Positive beats"),
                                               ("negative_median_bpm","v","Negative beats")):
                        ax.plot(mid,[d.get(field) for d in local],marker=marker,ls="none",color="black",label=label)
                ax.set(title=m.upper(),ylabel="Rate (BPM)")
                ax.legend(ncol=4,fontsize=7)
            axes[-1].set(xlabel="Window midpoint on nominal-zero scenario (s)",xticks=mid)
            fig.suptitle(f"{grid.capitalize()} frozen predictions versus {kind} reference diagnostics")
            save(fig,out,f"predictions_vs_{kind}_{grid}")
    fig,axes = plt.subplots(2,1,figsize=(11,7),layout="constrained")
    for grid,ax in zip(("primary","secondary"),axes):
        local = [d for d in diagnostics if d["grid"]==grid]
        for field,label in (("reported_hr_bpm","Reported mean"),("peak_bpm","Contact spectrum"),
                            ("positive_median_bpm","Positive beats"),("negative_median_bpm","Negative beats")):
            ax.plot([d["window_index"] for d in local],[d.get(field) for d in local],marker="o",label=label)
        ax.set(title=grid,xlabel="Zero-based window index",ylabel="Rate (BPM)",xticks=range(5))
        ax.legend(ncol=4,fontsize=8)
    save(fig,out,"contact_vs_reported_hr")


def main():
    started = perf_counter()
    source = select_source()
    historical = OUTPUTS/"stage14_1c"
    base = OUTPUTS/"stage14_1d_reference_audit"
    out = base
    suffix = 1
    while out.exists():
        suffix += 1
        out = base.with_name(f"{base.name}_{suffix:02d}")
    out.mkdir()
    (out/"plots").mkdir()
    expected,ref,accessed,ext,manifest,policy = snapshot(out,source,historical)
    fixtures()
    folder = source/ext["directory"]
    provenance = list(rows(folder/"frame_provenance.csv"))
    clock = np.array([r["decoder_timestamp_seconds"] for r in provenance])
    assert len(clock)==manifest["recording"]["frame_count"]
    windows,diagnostics,visuals,raw = run_reference(out,ref,clock,ext,historical,policy)
    replayed,metrics,groups,delta = replay(out,source,historical,windows,manifest["recording"]["fps"])
    rois,frames,spectral_count = roi_audit(out,source,folder,windows,replayed,provenance,diagnostics)
    reference_plots(out,windows,diagnostics,visuals,raw,groups)
    verify(expected)
    write_json(out/"access_receipt.json",dict(dataset_reads=dict(accessed),video_access="SHA-256 only",
               other_recordings_opened=0,cache_pixel_frames_verified=frames))
    (out/"test_log.txt").write_text(
        "PASS malformed schema, row permutation and millisecond cadence flags\n"
        "PASS constant, ramp, outside-support, missing-gap, nonfinite and duplicate fixtures\n"
        "PASS 90 BPM waveform tone and timestamp dropout\n"
        "PASS reordered exact join, missing and duplicate keys, conflicting values\n"
        "PASS ten exact target windows against archived evaluator and all frozen rows, aggregates and contrasts\n"
        "PASS genuine cache pixel hashes, crop coordinates and RGB means\n"
        "PASS input seals and digests before and after audit\n", encoding="utf-8")
    summary = dict(status="audit_complete",scenario=policy["scenario"],strict_available=False,
        independent_subject=False, verified_input_files=len(expected), decoder_origin_seconds=raw[4],
        reference_origin_seconds=raw[3],reference_resample_hz=raw[5], predictions=len(replayed),
        jointly_evaluable=sum(e["signed_error_bpm"] is not None for e in replayed),
        max_signed_error_replay_difference_bpm=delta, waveform_diagnostic_windows=len(diagnostics),
        compared_tracklet_spectra=spectral_count, pixel_verified_frames=frames,
        metrics=metrics, runtime_seconds=perf_counter()-started)
    write_json(out/"stage14_1d_summary.json",summary)
    print(out,flush=True)


if __name__=="__main__":
    main()




