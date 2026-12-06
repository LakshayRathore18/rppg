"""Exact post-seal joins, matched accuracy, and reviewed V2.01 evidence."""

from collections import defaultdict
from io import BytesIO
import hashlib
import json
from math import fsum, isfinite, sqrt
import subprocess
from time import perf_counter

import numpy as np

from src import colour_grouping as grouping
from src.label_storage import iter_label_maps
from src.rgb_extraction import reduce_rgb
from v2_01 import (
    HISTORICAL, LOCAL, PILOT, PROJECT, REFERENCE, WORKSPACE, WINDOW_KEY, digest, key, project_relative,
    read_boundary, read_json, read_table, require, unique, verify, write_json, write_table,
)


METHODS = grouping.METHODS
TARGETS = ("spectral", "spectral_agreement", "positive_beat", "negative_beat", "archived_reported_hr")
GROUP = ("recording", "grid", "method", "branch", "weighting", "duration", "target")
VARIANT = ("branch", "weighting", "duration")
RATE_KEY = (*WINDOW_KEY, "method", *VARIANT)
ARCHIVE = "b62ea0068b8908594f28535d5781eaceabeb7505"
LEGACY = {"Face ROI", "V1", "T0", "T20", "T-all", "T-long", "T-new"}
FACE11 = PROJECT / "outputs/stage11_amended"


def as_rate(value):
    if value is None or value == "":
        return None
    number = float(value)
    require(isfinite(number), f"Invalid rate: {value}")
    return number


def typed_window(row):
    return row | {k: int(row[k]) for k in ("window_index", "first_frame", "last_frame")} | {
        k: float(row[k]) for k in ("start_seconds", "end_seconds")}


def typed_rate(row):
    return typed_window(row) | dict(duration=int(row["duration"]), predicted_bpm=as_rate(row["predicted_bpm"]))


def archive_digest(path):
    data = subprocess.check_output(["git", "-c", f"safe.directory={WORKSPACE.as_posix()}", "show",
                                    f"{ARCHIVE}:{project_relative(path)}"], cwd=WORKSPACE)
    checkout = path.read_bytes()
    require(checkout == data or checkout.replace(b"\r\n", b"\n") == data,
            f"Checkout differs from archived text: {path}")
    return hashlib.sha256(checkout).hexdigest()


def frozen_path_inputs(out, allowed):
    allowed.add(REFERENCE / "input_manifest.json")
    for parent in (HISTORICAL, PILOT):
        allowed.add(parent / "prediction_freeze.json")
    expected = {out / name: token for name, token in read_json(out / "prediction_freeze.json")["files"].items()}
    for name in ("predictions.csv", "prediction_access_receipt.json", "planned_windows.json",
                 "input_digests.json", "frozen_config.json", "registration.json"):
        require(out / name in expected, f"V2.01 seal lacks {name}")
    verify(expected)
    receipt = read_json(out / "prediction_access_receipt.json")
    require(receipt["references_opened"] is False and not receipt["denied"] and
            set(receipt["reads"]) <= set(receipt["allowed"]), "Prediction access receipt failed")
    cached = {WORKSPACE / path: token for path, token in read_json(out / "input_digests.json").items()}
    allowed.update(cached)
    verify(cached)
    targets = REFERENCE / "waveform_reference_targets.csv"
    policy = REFERENCE / "frozen_reference_policy.json"
    manifest = REFERENCE / "input_manifest.json"
    legacy = [HISTORICAL / "prediction/historical_rates.csv",
              HISTORICAL / "prediction/original_recording/rates.csv.gz",
              HISTORICAL / "prediction/recording_02/rates.csv.gz",
              PILOT / "prediction/unvalidated_rates.csv", PILOT / "prediction/tracklets/rates.csv.gz",
              FACE11 / "baseline_heart_rate_windows.csv",
              LOCAL / "prediction_01/predictions.json", LOCAL / "prediction_01/prediction_diagnostics.json"]
    expected_control = read_json(HISTORICAL / "prediction_freeze.json")["files"] | {
        project_relative(PILOT / name): token
        for name, token in read_json(PILOT / "prediction_freeze.json")["files"].items()
    }
    verify({manifest: archive_digest(manifest)})
    expected_control.update(read_json(manifest)["sha256"])
    allowed.update([targets, policy, *legacy])
    evaluation_inputs = {path: expected_control[project_relative(path)] for path in legacy}
    evaluation_inputs.update({path: archive_digest(path) for path in (targets, policy, manifest)})
    verify(evaluation_inputs)
    return expected, cached, evaluation_inputs, legacy


def historical_rates(paths, windows):
    hist, original_t, local_t, pilot, pilot_t, original_face, local_rate, local_schedule = paths
    old = [typed_rate(row) for path in (hist, original_t, local_t, pilot) for row in read_table(path)]
    old.extend(typed_rate(row) for row in read_table(pilot_t)
               if (row["branch"], row["weighting"]) == ("T20", "bounded"))
    rates = [r | {"branch": "V1" if r["branch"] == "T0" else r["branch"]} for r in old
             if r["branch"] in LEGACY and (r["duration"] == 8 if r["branch"] in {"T-long", "T-all", "T-new"}
                                         else r["duration"] == 20)]
    for row in read_table(original_face):
        rates.append(typed_rate(row | dict(recording="original_recording", grid="primary", branch="Face ROI",
                                           weighting="historical", duration=20,
                                           predicted_bpm=row["candidate_bpm"], reason=row["estimate_reason"])))
    schedule = read_json(local_schedule)["grids"]
    frame_bounds = {(grid, w["index"], w["start"], w["end"]): (w["first_frame"], w["stop_frame"] - 1)
                    for grid, info in schedule.items() for w in info["windows"]}
    for row in read_json(local_rate):
        if row["pipeline"].startswith("face_roi_"):
            first, last = frame_bounds[key(row, WINDOW_KEY[1:5])]
            rates.append(typed_rate(row | dict(recording="recording_02", first_frame=first, last_frame=last,
                                               branch="Face ROI", method=row["pipeline"].removeprefix("face_roi_"),
                                               weighting="historical", duration=20,
                                               predicted_bpm=row["candidate_bpm"], reason=row["estimate_reason"])))
    expected_variants = [("V1", "historical", 20), ("Face ROI", "historical", 20),
                         ("T20", "equal", 20), ("T20", "bounded", 20)] + [
        (branch, weight, 8) for branch in ("T-long", "T-all", "T-new") for weight in ("equal", "bounded")]
    require(set(unique(rates, RATE_KEY)) ==
            {(*key(w), method, *variant) for w in windows for method in METHODS for variant in expected_variants},
            "Archived rates do not match exact frozen recording/grid/window and method")
    return rates


def grouped(rows, fields):
    groups = defaultdict(list)
    for row in rows:
        groups[key(row, fields)].append(row)
    return sorted(groups.items())


def joined_errors(rates, targets, windows):
    target_key = (*WINDOW_KEY, "target")
    lookup = unique(targets, target_key)
    required = {(*key(w), target) for w in windows for target in TARGETS}
    require(set(lookup) == required, "Target clock/window/frame join mismatch")
    unique(rates, RATE_KEY)
    for rate in rates:
        for target in TARGETS:
            reference = lookup[(*key(rate), target)]
            bpm, ref = rate["predicted_bpm"], reference["reference_bpm"]
            yield rate | reference | dict(signed_error_bpm=bpm - ref if None not in (bpm, ref) else None)


def metric(errors, planned, resolved):
    n = len(errors)
    within = sum(abs(error) <= 5 for error in errors)
    return dict(planned=planned, resolved=resolved, jointly_supported=n,
                mae_bpm=fsum(map(abs, errors)) / n if n else None,
                rmse_bpm=sqrt(fsum(error ** 2 for error in errors) / n) if n else None,
                bias_bpm=fsum(errors) / n if n else None, within_5_count=within,
                within_5_over_planned=within / planned,
                within_5_over_resolved=within / resolved if resolved else None,
                within_5_over_joint=within / n if n else None)


def metrics(errors):
    for identity, rows in grouped(errors, GROUP):
        resolved = [r for r in rows if r["predicted_bpm"] is not None]
        signed = [r["signed_error_bpm"] for r in rows if r["signed_error_bpm"] is not None]
        yield dict(zip(GROUP, identity, strict=True)) | metric(signed, len(rows), len(resolved)) | dict(
            reference_supported=sum(r["reference_bpm"] is not None for r in rows),
            resolved_below_90=sum(r["predicted_bpm"] < 90 for r in resolved))


def paired_windows(errors):
    lookup = unique(errors, (*RATE_KEY, "target"))
    controls = sorted({key(r, VARIANT) for r in errors if r["branch"] in LEGACY})
    for row in errors:
        if row["branch"] not in grouping.VARIANTS:
            continue
        local_controls = controls + ([("G0", "single", 20)] if row["branch"] != "G0" else [])
        for variant in local_controls:
            other = lookup[(*key(row), row["method"], *variant, row["target"])]
            a, b = row["signed_error_bpm"], other["signed_error_bpm"]
            yield {name: row[name] for name in (*WINDOW_KEY, *GROUP)} | dict(
                control=variant[0], control_weighting=variant[1], control_duration=variant[2],
                reference_bpm=row["reference_bpm"], predicted_bpm=row["predicted_bpm"],
                control_bpm=other["predicted_bpm"], error_bpm=a, control_error_bpm=b,
                absolute_error_delta_bpm=abs(a) - abs(b) if None not in (a, b) else None)


def matched_metrics(pairs):
    fields = (*GROUP, "control", "control_weighting", "control_duration")
    for identity, rows in grouped(pairs, fields):
        joint = [r for r in rows if r["absolute_error_delta_bpm"] is not None]
        a = metric([r["error_bpm"] for r in joint], len(rows), len(joint))
        b = metric([r["control_error_bpm"] for r in joint], len(rows), len(joint))
        both_resolved = sum(None not in (r["predicted_bpm"], r["control_bpm"]) for r in rows)
        a_only = sum(r["predicted_bpm"] is not None and r["control_bpm"] is None for r in rows)
        b_only = sum(r["control_bpm"] is not None and r["predicted_bpm"] is None for r in rows)
        yield dict(zip(fields, identity, strict=True)) | dict(
            planned=len(rows), jointly_supported=len(joint), both_predictions_resolved=both_resolved,
            variant_resolved=both_resolved + a_only, control_resolved=both_resolved + b_only,
            variant_only_resolved=a_only, control_only_resolved=b_only, coverage_count_delta=a_only - b_only,
            mean_absolute_error_delta_bpm=a["mae_bpm"] - b["mae_bpm"] if joint else None,
            matched_within_5_delta=a["within_5_count"] - b["within_5_count"],
            variant_matched_mae_bpm=a["mae_bpm"], control_matched_mae_bpm=b["mae_bpm"],
            variant_matched_within_5=a["within_5_count"], control_matched_within_5=b["within_5_count"])


def candidate_diagnostics(features, errors):
    features = dict(grouped(features, (*WINDOW_KEY, "branch", "method")))
    for row in errors:
        if row["target"] != "spectral" or row["branch"] not in grouping.VARIANTS:
            continue
        items = features.get((*key(row), row["branch"], row["method"]), [])
        tops = [json.loads(r["top_bpm"]) for r in items if r.get("top_bpm")]
        bpms = [bpm for top in tops for bpm in top]
        ref = row["reference_bpm"]
        leaf = {name: row[name] for name in (*WINDOW_KEY, "branch", "method", "weighting")}
        if ref is None:
            yield leaf | dict(target_supported=False)
            continue
        yield leaf | dict(target_supported=True, eligible_groups=int(row["eligible_groups"]),
                           near_top1_groups=sum(bool(top) and abs(top[0] - ref) <= 5 for top in tops),
                           near_top3_groups=sum(any(abs(bpm - ref) <= 5 for bpm in top) for top in tops),
                           oracle_error_bpm=min((abs(bpm - ref) for bpm in bpms), default=None),
                           final_within_5=row["signed_error_bpm"] is not None and abs(row["signed_error_bpm"]) <= 5,
                           mean_concentration=(float(np.mean([float(r["concentration"]) for r in items
                                                             if r.get("concentration")]))
                                               if any(r.get("concentration") for r in items) else None))


def stability(features):
    fields = ("recording", "grid", "branch", "method", "group")
    for identity, rows in grouped(features, fields):
        ordered = sorted(rows, key=lambda r: r["window_index"])
        resolved = [r for r in ordered if r.get("predicted_bpm")]
        steps = [abs(float(a["predicted_bpm"]) - float(b["predicted_bpm"]))
                 for a, b in zip(ordered, ordered[1:]) if a.get("predicted_bpm") and b.get("predicted_bpm")]
        yield dict(zip(fields, identity, strict=True)) | dict(
            planned_windows=len(rows), native_candidate_resolved=len(resolved), adjacent_resolved_pairs=len(steps),
            median_adjacent_peak_jump_bpm=float(np.median(steps)) if steps else None)


def save_plot(plt, figure, path):
    figure.savefig(path, dpi=140, bbox_inches="tight")
    plt.close(figure)


def make_plots(plt, out, centres, metrics_rows):
    plot_dir = out / "plots"
    plot_dir.mkdir(exist_ok=True)
    recs = sorted({row["recording"] for row in centres})
    fig, axes = plt.subplots(len(recs), 1, figsize=(9, 3.2), squeeze=False, sharex=True,
                             layout="constrained")
    for rec, axis in zip(recs, axes[:, 0], strict=True):
        q = np.array([[float(row[f"q_{c}"]) for c in "rgb"] for row in centres if row["recording"] == rec])
        axis.imshow((q / q.max())[None], aspect="auto")
        axis.set(yticks=[], xticks=np.arange(len(q)), ylabel=rec)
        axis.yaxis.label.set_rotation(0)
        axis.yaxis.label.set_horizontalalignment("right")
    fig.supxlabel("Prototype group index")
    save_plot(plt, fig, plot_dir / "group_colours.png")

    for rec in recs:
        fig, axes = plt.subplots(3, 2, figsize=(11, 9))
        with np.load(out / f"{rec}_traces.npz", allow_pickle=False) as data, (
            np.load(out / f"{rec}_spectra.npz", allow_pickle=False)
        ) as spectra:
            time = data["clock"][:, 0]
            branch = "G2"
            rgb = data[f"{branch}_rgb"]
            group = int(np.argmax(np.mean(data[f"{branch}_area"], axis=0)))
            for axis, method in zip(axes.T, METHODS, strict=True):
                for ci, colour in enumerate(("tab:red", "tab:green", "tab:blue")):
                    axis[0].plot(time, rgb[:, group, ci], color=colour, label="RGB"[ci])
                axis[0].set(title=f"G2 group {group} · {method.upper()}", ylabel="RGB mean", xlabel="Decoder time (s)")
                axis[1].plot(time, data[f"{branch}_{group}_{method}"], color="tab:purple")
                axis[1].set(ylabel="Filtered group pulse", xlabel="Decoder time (s)")
                prefix = f"w0_G2_{method}_g"
                for tag in spectra.files:
                    if tag.startswith(prefix) and tag.endswith("_common"):
                        axis[2].plot(spectra["grid_hz"] * 60, spectra[tag],
                                     label=tag.removeprefix(prefix).removesuffix("_common"), alpha=.65)
                aggregate = f"w0_G2_{method}_bounded_aggregate"
                if aggregate in spectra:
                    axis[2].plot(spectra["grid_hz"] * 60, spectra[aggregate],
                                 color="black", linewidth=2, label="Bounded")
                if axis[2].lines:
                    axis[2].legend(title="Group", ncol=3, fontsize=7)
                axis[2].set(ylabel="Normalized spectral mass", xlabel="Frequency (BPM)")
        fig.suptitle(rec + " · spectra from first primary window")
        fig.tight_layout()
        save_plot(plt, fig, plot_dir / f"{rec}_signals.png")

    labels = [("G0", "single"), ("G1", "equal"), ("G1", "bounded"), ("G2", "equal"),
              ("G2", "bounded"), ("T20", "equal"), ("T20", "bounded"), ("V1", "historical"),
              ("Face ROI", "historical")]
    fig, axes = plt.subplots(len(recs), 2, figsize=(12, 9), squeeze=False)
    for rec, row_axes in zip(recs, axes, strict=True):
        for method, axis in zip(METHODS, row_axes, strict=True):
            values = {(m["branch"], m["weighting"]): m for m in metrics_rows
                      if (m["recording"], m["grid"], m["method"], m["target"]) == (rec, "primary", method, "spectral")}
            bars = [values[label]["mae_bpm"] for label in labels]
            for i, label in enumerate(labels):
                row = values[label]
                if bars[i] is not None:
                    axis.barh(i, bars[i], color="tab:blue" if label[0] == "G2" else "0.55")
                axis.text((bars[i] or 0) + .8, i, f"{row['jointly_supported']}/{row['planned']}", va="center", fontsize=8)
            axis.set(yticks=np.arange(len(labels)), yticklabels=[" ".join(label) for label in labels],
                     title=f"{rec} · {method.upper()}", xlabel="Native joint MAE (BPM)", xlim=(0, max(65., max(v or 0 for v in bars) + 10)))
            axis.invert_yaxis()
    fig.tight_layout()
    save_plot(plt, fig, plot_dir / "primary_comparison.png")


def overlay(plt, out, record, source, centres):
    import cv2

    path = source / "pixels_0000.png"
    if not path.is_file():
        return dict(recording=record, status="no exact cached pixels")
    clock = read_table(source / "frame_provenance.csv")[0]
    index, labels, decoder, nominal = next(iter_label_maps(source / "label_maps"))
    bgr = cv2.imdecode(np.frombuffer(path.read_bytes(), dtype=np.uint8), cv2.IMREAD_COLOR)
    require(index == int(clock["frame_index"]) == 0 and bgr is not None and bgr.shape[:2] == labels.shape
            and (decoder, nominal) == tuple(float(clock[k]) for k in
                                            ("decoder_timestamp_seconds", "nominal_timestamp_seconds"))
            and hashlib.sha256(bgr.tobytes()).hexdigest() == clock["bgr_sha256"]
            and hashlib.sha256(labels.tobytes()).hexdigest() == clock["label_sha256"],
            f"Exact cached frame identity failed: {record}")
    ids, counts, rgb = reduce_rgb(bgr, labels)
    valid = rgb.sum(axis=1) > 0
    q = np.array([[float(row[f"q_{c}"]) for c in "rgb"] for row in centres if row["recording"] == record])
    colour = q / q.max()
    hard, soft = [np.zeros_like(rgb) for _ in range(2)]
    for branch, pixels in (("G1", hard), ("G2", soft)):
        weights = grouping.memberships(rgb[valid], q, branch)
        pixels[valid] = weights @ colour
        with np.load(out / f"{record}_traces.npz", allow_pickle=False) as saved:
            expected = saved[f"{branch}_area"][0]
        require(np.allclose((weights * counts[valid, None]).sum(axis=0), expected, atol=1e-9, rtol=1e-12),
                f"Overlay weight audit failed: {record} {branch}")
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    for axis, signal, branch in zip(axes, (hard, soft), ("G1 hard", "G2 soft"), strict=True):
        pixel_colour = signal[np.searchsorted(ids, labels)]
        axis.imshow(.42 * bgr[:, :, ::-1] / 255 + .58 * pixel_colour)
        axis.set_title(branch)
        axis.axis("off")
    fig.suptitle(record + " · native frame 0")
    filename = f"{record}_local_overlay.png"
    save_plot(plt, fig, out / "plots" / filename)
    return dict(recording=record, status="created locally", index=index, bgr_sha256=clock["bgr_sha256"],
                label_sha256=clock["label_sha256"], overlay="plots/" + filename)


def report(out, summary, matches, diagnostics, metric_rows, support):
    primary = summary["primary_g2_vs_t20"]
    support_data = read_json(out / "prediction_runtime.json")
    synthetic = read_json(out / "registration.json")["tests"]["synthetic_cases"]
    equal = [r for r in primary if r["weighting"] == "equal" and r["mean_absolute_error_delta_bpm"] is not None]
    lower_equal = sum(r["mean_absolute_error_delta_bpm"] < 0 for r in equal)
    secondary = [r for r in matches if (r["grid"], r["target"], r["branch"], r["weighting"], r["control"],
                                       r["control_weighting"]) ==
                 ("secondary", "spectral", "G2", "bounded", "T20", "equal")]
    lower_secondary = sum(r["mean_absolute_error_delta_bpm"] is not None
                          and r["mean_absolute_error_delta_bpm"] < 0 for r in secondary)
    native_spacing = [float(r["native_spacing_bpm"]) for r in read_table(out / "candidate_spectra_index.csv")
                      if r.get("native_spacing_bpm")]
    spacing_text = (f"{min(native_spacing):.3f}–{max(native_spacing):.3f} BPM"
                    if native_spacing else "unavailable")
    fmt = lambda x: f"{x:.2f}" if x is not None else "—"
    lines = [
        "# V2.01 cache-only colour-grouped superpixel feasibility", "",
        f"**G2 bounded met the prospective screen for CHROM on "
        f"{len(summary['screen_pass_recordings']['chrom'])}/3 recording sets and for POS on "
        f"{len(summary['screen_pass_recordings']['pos'])}/3.** The 23 historical windows yielded 230 planned "
        "grouping predictions across the five weighting variants and two extractors. "
        "The three recordings are provisional development evidence under the Stage 14.1E exploratory nominal-zero "
        "clock. Physical synchronization and independent-subject validation remain unavailable.", "",
        "## Primary comparison with T20 equal", "",
        "| Recording | Method | G2 weight | Joint / planned | G2 / T20 resolved | Matched G2 / T20 MAE (BPM) | Matched within 5 G2 / T20 |",
        "|---|---|---|---:|---:|---:|---:|",
    ]
    for r in primary:
        lines.append(f"| {r['recording']} | {r['method']} | {r['weighting']} | {r['jointly_supported']}/{r['planned']} | "
                     f"{r['variant_resolved']}/{r['control_resolved']} | {fmt(r['variant_matched_mae_bpm'])} / "
                     f"{fmt(r['control_matched_mae_bpm'])} | {r['variant_matched_within_5']} / "
                     f"{r['control_matched_within_5']} |")
    primary_metrics = [r for r in metric_rows if r["grid"] == "primary" and r["target"] == "spectral"
                       and r["branch"] in grouping.VARIANTS]
    lines.extend(["", "The screen requires lower matched MAE, more matched within-5 windows, and at least the "
                  "same coverage on two of the three primary recording sets. The check is shown separately for POS "
                  "and CHROM. G2 bounded improved CHROM and had higher POS MAE on the original recording. Both "
                  "variants resolved 13/13 primary windows per method. "
                  f"G2 equal lowered primary matched MAE in {lower_equal}/{len(equal)} comparisons. "
                  f"G2 bounded lowered matched error in {lower_secondary}/{len(secondary)} secondary comparisons. "
                  "Secondary grids share frames with primary grids. "
                  "G2 equal and T20 equal share the pooling rule. The bounded-vs-equal comparison includes a "
                  "weighting difference. T20 bounded is also tabulated from the sealed historical tracklet outputs.", "",
                  "## Primary native coverage and within-5 counts", "",
                  "| Recording | Method | Variant | Resolved / planned | Within 5 / resolved | Within 5 / planned | MAE (BPM) |",
                  "|---|---|---|---:|---:|---:|---:|"])
    for r in primary_metrics:
        lines.append(f"| {r['recording']} | {r['method']} | {r['branch']} {r['weighting']} | "
                     f"{r['resolved']}/{r['planned']} | {r['within_5_count']}/{r['resolved']} | "
                     f"{r['within_5_count']}/{r['planned']} | {fmt(r['mae_bpm'])} |")
    lines.extend(["", "## Matched G2 bounded comparisons with V1 and G0", "",
                  "| Recording | Method | Control | Joint / planned | G2-only / control-only resolved | Δ matched MAE (BPM) |",
                  "|---|---|---|---:|---:|---:|"])
    for r in matches:
        if (r["grid"], r["target"], r["branch"], r["weighting"]) == ("primary", "spectral", "G2", "bounded") and (
            r["control"] in ("V1", "G0")
        ):
            lines.append(f"| {r['recording']} | {r['method']} | {r['control']} | "
                         f"{r['jointly_supported']}/{r['planned']} | {r['variant_only_resolved']} / "
                         f"{r['control_only_resolved']} | {fmt(r['mean_absolute_error_delta_bpm'])} |")
    lines.extend(["", "Negative paired MAE differences favor G2. Coverage-only counts distinguish changes in "
                  "resolution from changes in error over common windows. The metric tables retain both grids, both "
                  "methods, every variant and the five frozen reference targets. The spectral-agreement and beat "
                  "sensitivities use the same contact wave. Reported HR retains its archived encoding.", "",
                  "## Candidate availability and support", "",
                  "| Recording | Method | G2 bounded candidate top 1 / top 3 windows | Candidate top 3, final outside 5 or abstained | Final within 5 |",
                  "|---|---|---:|---:|---:|"])
    for (record, method), rows in grouped((r for r in diagnostics if r["grid"] == "primary" and
                                          r["branch"] == "G2" and r["weighting"] == "bounded"),
                                         ("recording", "method")):
        a = sum(r.get("near_top1_groups", 0) > 0 for r in rows)
        b = sum(r.get("near_top3_groups", 0) > 0 for r in rows)
        failed = sum(r.get("near_top3_groups", 0) > 0 and not r.get("final_within_5", False) for r in rows)
        within = sum(r.get("final_within_5", False) for r in rows)
        lines.append(f"| {record} | {method} | {a}/{b} of {len(rows)} | {failed} | {within}/{len(rows)} |")
    lines.extend(["", "Candidate proximity and oracle error require the evaluation target and are nondeployable. "
                  "Windows with available near-target group peaks and poor pooled results motivate testing discrimination "
                  "or aggregation in a separately approved study. The [candidate diagnostics](candidate_diagnostics.csv) "
                  "record concentration. [Candidate stability](candidate_stability.csv) gives adjacent-window peak "
                  "jumps. [Support](group_support_summary.csv) includes effective area, Kish counts, gaps and jump sizes.",
                  "", "| Recording | Frames | Groups | Calibration frames | G1 supported group-frames | G2 supported group-frames |",
                  "|---|---:|---:|---:|---:|---:|"])
    for record, row in support_data["recordings"].items():
        counts = []
        for branch in ("G1", "G2"):
            local = [r for r in support if r["recording"] == record and r["branch"] == branch]
            counts.append(f"{sum(int(r['supported_frames']) for r in local)}/{sum(int(r['planned_frames']) for r in local)}")
        lines.append(f"| {record} | {row['frames']} | {row['prototypes']} | {row['calibration_frames']} | "
                     f"{counts[0]} | {counts[1]} |")
    lines.extend(["", "## Method and integrity", "",
                  "The fixed prototypes use the first two native seconds and those calibration frames also "
                  "contribute to prediction. Grouping uses the full cached V1 SLIC partitions and downstream rules "
                  "independent of tracking IDs. Timings measure cache processing. The design takes inspiration "
                  "from Wang et al.’s intensity-normalized patch colours. It uses fixed Lloyd prototypes and "
                  "area-weighted raw RGB, whereas FVP uses per-frame SVD masks and spatial statistics. "
                  "[Full video pulse extraction](https://doi.org/10.1364/BOE.9.003898)", "",
                  "T20 requires complete RGB within each anchor, followed by an 80% shared contiguous POS/CHROM "
                  f"interior and historical edge trimming. Native FFT spacing was {spacing_text} "
                  "over supported candidates. "
                  "The common interpolation grid is 0.6 BPM and adds no true "
                  "resolution. Group traces are plotted individually. Aggregate spectra produce only rates.", "",
                  f"Synthetic pulse-free cases returned {synthetic['pulse_free_false_resolved']}/{synthetic['pulse_free_planned']} "
                  "false resolved rates. [Synthetic stress results](synthetic_results.md) · "
                  "[Regression log](regression_results.txt)", "",
                  f"Prediction plus setup and tests took {support_data['seconds']:.1f} s. Evaluation and plot export "
                  f"took {summary['evaluation_seconds']:.1f} s. Prediction read only the explicit historical cache and "
                  "metadata allowlist. Digests for the selected prior RGB, clock and label caches and the selected "
                  "legacy rate artifacts matched before and after their respective phase. Raw recordings and reference "
                  "streams were outside the run. Before the guarded run, schema inspection displayed the archived "
                  "target CSV header and field names of the Stage 12B face prediction JSON. The run consumed those "
                  "values only after the V2.01 prediction seal.", "",
                  "The first evaluation stopped at a Git text digest mismatch. The manifest, policy and target table "
                  "matched the archive after CRLF normalization. The evaluator now checks exact archive content after "
                  "that normalization and receipts the local bytes separately. Evaluation reused the original seal. "
                  "The evaluation receipt records both evaluator code digests.", "",
                  "Run from the project directory with an unused output name. Both commands used the existing "
                  "CUDA Python environment for its SciPy and Matplotlib packages. Computation was CPU-only.", "",
                  "```powershell", "$env:OPENBLAS_NUM_THREADS = '1'", "$env:OMP_NUM_THREADS = '1'",
                  f"..\\.venv-cuda\\Scripts\\python.exe -B v2_01.py predict --output outputs/{out.name}",
                  f"..\\.venv-cuda\\Scripts\\python.exe -B v2_01.py evaluate --output outputs/{out.name}", "```", "",
                  "[Prediction freeze](prediction_freeze.json) · [Prediction access receipt](prediction_access_receipt.json) · "
                  "[Evaluation receipt](evaluation_receipt.json) · [Method settings](frozen_config.json) · "
                  "[Native metrics](metrics.csv) · [Matched metrics](matched_metrics.csv) · "
                  "[Primary comparison plot](plots/primary_comparison.png) · [Prototype swatches](plots/group_colours.png)", "",
                  "Participant overlays use cached frame PNGs matched to native pixel, label and weight receipts. "
                  "They are retained locally. No branch is promoted.", ""])
    audit_path = out / "historical_integrity.json"
    if audit_path.is_file():
        audit = read_json(audit_path)
        checks = sum(stage["expected"] for stage in audit.values())
        matched = sum(stage["statuses"].get("matched", 0) for stage in audit.values())
        lines.extend([f"The separate archive audit matched {matched}/{checks} artifact entries across the "
                      "Stage 13.6 and 14.1B prediction seals and the Stage 12B and 14.1B extraction checkpoints. "
                      "[Historical integrity receipt](historical_integrity.json)", ""])
    (out / "v2_01_verification_report.md").write_text("\n".join(lines), encoding="utf-8")


def evaluate(out):
    import matplotlib

    matplotlib.use("Agg")
    from matplotlib import pyplot as plt

    start = perf_counter()
    fig, axes = plt.subplots()
    axes.set_title("Renderer check")
    fig.savefig(BytesIO(), format="png")
    plt.close(fig)
    allowed = set()
    with read_boundary(allowed, out) as (reads, denied):
        frozen, cache, inputs, legacy = frozen_path_inputs(out, allowed)
        windows = read_json(out / "planned_windows.json")
        predictions = [typed_rate(row) for row in read_table(out / "predictions.csv")]
        expected = {(*key(w), m, branch, weighting, 20) for w in windows for m in METHODS
                    for branch, weights in grouping.VARIANTS.items() for weighting in weights}
        require(set(unique(predictions, RATE_KEY)) == expected, "Sealed V2 predictions changed coverage or windows")
        historical = historical_rates(legacy, windows)
        policy = read_json(REFERENCE / "frozen_reference_policy.json")
        require(policy["version"] == "stage14.1e.contact.v1" and policy["primary_target"] == "spectral"
                and set(policy["exported_targets"]) == set(TARGETS), "Stage 14.1E target policy mismatch")
        targets = [typed_window(row) | dict(reference_bpm=as_rate(row["reference_bpm"]))
                   for row in read_table(REFERENCE / "waveform_reference_targets.csv")]
        errors = list(joined_errors(predictions + historical, targets, windows))
        metric_rows = list(metrics(errors))
        pairs = sorted(paired_windows(errors), key=lambda r: (*key(r, GROUP), r["control"],
                       r["control_weighting"], r["control_duration"], r["window_index"]))
        matches = list(matched_metrics(pairs))
        features = [typed_window(row) for row in read_table(out / "candidate_spectra_index.csv")]
        diagnostics = list(candidate_diagnostics(features, errors))
        verify(frozen | cache | inputs)
        require(not denied, "Unexpected evaluation access")
    centres = read_table(out / "group_centres.csv")
    support = read_table(out / "group_support_summary.csv")
    make_plots(plt, out, centres, metric_rows)
    overlays = [overlay(plt, out, "recording_02", LOCAL / "extraction_01", centres),
                overlay(plt, out, "subject_04_placeholder", PILOT / "extraction", centres)]
    for filename, table in (("metrics", metric_rows), ("matched_metrics", matches), ("matched_windows", pairs),
                            ("candidate_diagnostics", diagnostics), ("candidate_stability", list(stability(features)))):
        write_table(out / f"{filename}.csv", table)
    evaluator = PROJECT / "src/v2_01_evaluation.py"
    write_json(out / "evaluation_receipt.json", dict(prediction_freeze_sha256=digest(out / "prediction_freeze.json"),
               registered_evaluator_sha256=read_json(out / "registration.json")["code"][project_relative(evaluator)],
               executed_evaluator_sha256=digest(evaluator),
               verified_frozen_files=len(frozen), verified_cache_and_metadata_files=len(cache),
               inputs={project_relative(p): token for p, token in sorted(inputs.items())},
               workspace_reads=dict(sorted(reads.items())), denied=dict(denied), local_overlays=overlays,
               held_out_opened=False, raw_reference_opened=False, video_decode_calls=0))
    primary = [r for r in matches if (r["grid"], r["target"], r["branch"], r["control"], r["control_weighting"])
               == ("primary", "spectral", "G2", "T20", "equal")]
    passes = {method: [r["recording"] for r in primary if (r["method"], r["weighting"]) == (method, "bounded")
                       and r["mean_absolute_error_delta_bpm"] is not None
                       and r["mean_absolute_error_delta_bpm"] < 0 and r["matched_within_5_delta"] > 0
                       and r["coverage_count_delta"] >= 0] for method in METHODS}
    summary = dict(status="evaluated_conditional_development", strict_synchronization=False,
                   independent_subject_validation=False, planned_windows=len(windows), prediction_rows=len(predictions),
                   primary_g2_vs_t20=primary, screen_pass_recordings=passes,
                   screen="met for at least one method" if max(map(len, passes.values())) >= 2 else "not met",
                   evaluation_seconds=perf_counter() - start)
    write_json(out / "v2_01_summary.json", summary)
    report(out, summary, matches, diagnostics, metric_rows, support)
    print(f"Evaluated {len(windows)} planned windows. Prospective screen {summary['screen']}.", flush=True)

