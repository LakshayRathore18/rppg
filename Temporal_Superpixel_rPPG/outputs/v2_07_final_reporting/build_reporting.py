"""Build reporting tables and schematics from the frozen development archive.

From the repository root, run this file with the existing .venv-cuda Python.
An explicit new output directory is required for a reporting replay.
"""
import argparse
import csv
import hashlib
import io
import json
import math
import platform
import statistics
import subprocess
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
PROJECT = "Temporal_Superpixel_rPPG"
BASE = f"{PROJECT}/outputs"
STAGES = {i: f"{BASE}/v2_0{i}_{name}" for i, name in enumerate((
    "colour_grouping", "tracking_free_transfer", "pos_analysis", "pos_peak_selection",
    "frozen_pos_transfer", "pos_temporal_consistency"), 1)}
RECORDINGS = ("original_recording", "recording_02", "subject_04_placeholder",
              "subject_01_placeholder", "subject_02_placeholder")
METHODS = ("P0", "T0", "T1", "Frozen G2 CHROM", "Face ROI POS")
KEY = ("recording", "grid", "window_index", "start_seconds", "end_seconds", "first_frame", "last_frame")
COUNT_FIELDS = ("planned", "target_supported", "resolved", "jointly_supported", "within_5_count")
ERROR_FIELDS = ("mae_bpm", "rmse_bpm", "bias_bpm")
GIT = ["git", "-c", f"safe.directory={ROOT.as_posix()}"]
ARCHIVE = "41d3a8a"
SOURCES = {}
CHECKS = []
LOCAL_ONLY = []


def git(*args):
    return subprocess.check_output([*GIT, *args], cwd=ROOT)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def lf(data):
    return data.replace(b"\r\n", b"\n")


def verify(path, expected=None, authority=None, *, binary=False):
    local = (ROOT / path).read_bytes()
    archived = subprocess.run([*GIT,"show",f"{ARCHIVE}:{path}"],cwd=ROOT,capture_output=True)
    if archived.returncode:
        assert expected and sha(local)==expected, (path,archived.stderr)
        SOURCES[path] = {"bytes":len(local),"local_sha256":sha(local),"git_blob_sha256":None,
                         "git_match":"local seal only","seals":[
                             {"authority":authority,"expected_sha256":expected,"matched":"local bytes"}]}
        return local
    blob = archived.stdout
    normalise = bytes if binary else lf
    assert normalise(local) == normalise(blob), path
    item = SOURCES.setdefault(path, {"bytes":len(local), "local_sha256":sha(local),
                                    "git_blob_sha256":sha(blob), "git_match":"exact" if local == blob else "CRLF/LF",
                                    "seals":[]})
    if expected is not None:
        hashes = [("local bytes", sha(local)), ("Git blob", sha(blob))]
        if not binary:
            hashes += [("LF text", sha(lf(local))), ("CRLF text", sha(lf(local).replace(b"\n", b"\r\n")))]
        match = next((form for form, digest in hashes if digest == expected), None)
        assert match, (path, authority, expected)
        item["seals"].append({"authority":authority,"expected_sha256":expected,"matched":match})
    return local


def document(path, expected=None, authority=None):
    return json.loads(verify(path, expected, authority))


def table(path, expected=None, authority=None):
    content = verify(path, expected, authority)
    result = []
    for row in csv.DictReader(io.StringIO(content.decode("utf-8-sig"), newline="")):
        row.update(source=path, source_row=len(result) + 2)
        result.append(row)
    return result


def export(out, name, rows):
    with (out / name).open("x", newline="", encoding="utf-8") as target:
        writer = csv.DictWriter(target, list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def key(row):
    record, grid, index, start, end, first, last = (row[field] for field in KEY)
    return record, grid, int(index), float(start), float(end), int(first), int(last)


def number(value):
    return float(value) if value not in ("", None) else None


def view(row):
    return row | {"predicted":number(row["predicted_bpm"]), "reference":number(row["reference_bpm"])}


def stats(rows):
    joint = [r for r in rows if r["predicted"] is not None and r["reference"] is not None]
    errors = [r["predicted"] - r["reference"] for r in joint]
    within = sum(abs(e) <= 5 for e in errors)
    return dict(planned=len(rows), target_supported=sum(r["reference"] is not None for r in rows),
                resolved=sum(r["predicted"] is not None for r in rows), jointly_supported=len(joint),
                within_5_count=within, mae_bpm=statistics.mean(map(abs,errors)) if errors else None,
                rmse_bpm=math.sqrt(statistics.mean(e*e for e in errors)) if errors else None,
                bias_bpm=statistics.mean(errors) if errors else None)


def compare_stats(calculated, archived, prefix="", fields=COUNT_FIELDS+ERROR_FIELDS):
    for field in fields:
        left, right = calculated[field], number(archived[prefix+field])
        assert left == right or (left is not None and right is not None
                                 and math.isclose(left,right,rel_tol=1e-11,abs_tol=1e-11)), (field,left,right)


def row_ids(rows):
    return ",".join(str(r["source_row"]) for r in rows)


def collect():
    receipts, seals = {}, {}
    for stage, directory in STAGES.items():
        evaluation = "evaluation_receipt.json" if stage == 1 else "evaluation/evaluation_receipt.json"
        receipt_path = f"{directory}/{evaluation}"
        receipts[stage] = document(receipt_path)
        report = f"{directory}/v2_0{stage}_verification_report.md"
        verify(report, receipts[stage].get("report_sha256"), receipt_path)
        freeze = "transfer/prediction_freeze.json" if stage == 2 else "prediction_freeze.json"
        freeze_path = f"{directory}/{freeze}"
        seals[stage] = document(freeze_path, receipts[stage].get("prediction_freeze_sha256")
                                or receipts[stage].get("prediction_seal_sha256"), receipt_path)
        if stage != 2:
            registration_path = f"{directory}/registration.json"
            registration = document(registration_path, seals[stage]["files"].get("registration.json"), freeze_path)
            for path, expected in registration["code"].items():
                if path.startswith((f"{PROJECT}/","stagesV2/")):
                    if stage == 1 and path.endswith("/v2_01_evaluation.py"):
                        assert expected == receipts[1]["registered_evaluator_sha256"]
                        verify(path,receipts[1]["executed_evaluator_sha256"],receipt_path)
                        CHECKS.append("V2.01 evaluator matches the executed digest after the documented newline fix.")
                    else:
                        verify(path,expected,registration_path)
        for stage_file in ("frozen_config.json", "predictions.csv", "planned_windows.json"):
            path = f"{directory}/{stage_file}" if stage != 2 or stage_file == "frozen_config.json" else f"{directory}/transfer/{stage_file}"
            expected = seals[stage]["files"].get(stage_file) or seals[stage]["files"].get(path)
            verify(path,expected,freeze_path)
        for item in seals[stage]["files"]:
            path = item if item.startswith(f"{PROJECT}/") else f"{Path(freeze_path).parent.as_posix()}/{item}"
            if not (ROOT / path).is_file():
                LOCAL_ONLY.append(path)
    for path, expected in receipts[6]["inputs"].items():
        if (ROOT / path).is_file():
            verify(path, expected, f"{STAGES[6]}/evaluation/evaluation_receipt.json")
        else:
            LOCAL_ONLY.append(path)

    def evaluation(stage, filename):
        filename_path = f"{STAGES[stage]}/evaluation/{filename}"
        return table(filename_path,receipts[stage]["files"][filename],
                     f"{STAGES[stage]}/evaluation/evaluation_receipt.json")

    rows6 = [view(row) for row in evaluation(6,"per_window_errors.csv")]
    native = evaluation(6,"metrics.csv")
    matched = evaluation(6,"matched_metrics.csv")
    transitions = evaluation(6,"candidate_transitions.csv")
    rows3 = [view(row) for row in evaluation(3,"per_window_errors.csv")
             if (row["target"],row["branch"],row["weighting"]) == ("spectral","G2","bounded")]
    evaluation(3,"matched_metrics.csv")
    evaluation(4,"matched_metrics.csv")
    rows5 = [view(row) for row in evaluation(5,"per_window_errors.csv") if row["target"]=="spectral"]
    evaluation(5,"matched_metrics.csv")
    support5 = evaluation(5,"reference_window_diagnostics.csv")
    evaluation(2,"reference_window_diagnostics.csv")
    legacy_metrics = table(f"{STAGES[1]}/metrics.csv")
    reference = f"{BASE}/stage14_1e_04"
    target_path = f"{reference}/waveform_reference_targets.csv"
    targets = table(target_path, receipts[1]["inputs"][target_path], f"{STAGES[1]}/evaluation_receipt.json")
    legacy = []
    inputs1 = receipts[1]["inputs"]
    for filename in ("historical_rates.csv", "unvalidated_rates.csv"):
        relative, digest = next((p,d) for p,d in inputs1.items() if p.endswith("/"+filename))
        path = relative if relative.startswith(PROJECT+"/") else f"{PROJECT}/{relative}"
        legacy.extend(r for r in table(path,digest,f"{STAGES[1]}/evaluation_receipt.json")
                      if r["method"]=="pos" and r["branch"] in ("T0","V1") and r["grid"]=="primary" and r["duration"]=="20")
    targets = {key(r):r for r in targets if (r["grid"],r["target"]) == ("primary","spectral")}
    rows1 = []
    for row in legacy:
        target = targets[key(row)]
        rows1.append(view(row | {"reference_bpm":target["reference_bpm"],"target_source":target["source"],
                                 "target_source_row":target["source_row"]}))
    for recording in RECORDINGS[:3]:
        archived = next(r for r in legacy_metrics if (r["recording"],r["grid"],r["method"],r["branch"],r["target"])
                        ==(recording,"primary","pos","V1","spectral"))
        compare_stats(stats([r for r in rows1 if r["recording"]==recording]),
                      archived | {"target_supported":archived["reference_supported"]})
    CHECKS.append("Recomputed V1 original selector POS from frozen historical rate rows and Stage 14.1E contact FFT rows. Matched three V2.01 native metric rows.")
    return rows6, native, matched, transitions, rows3, rows5, support5, rows1


def metrics(out, rows, native, matched, transitions, legacy):
    lookup = {(key(r),r["method"]):r for r in rows}
    assert len(lookup)==len(rows)==215
    coverage, wide = [], []
    for grid in ("primary","secondary"):
        for rec in (*RECORDINGS,"pooled_five"):
            selected = [r for r in rows if r["grid"]==grid and rec in (r["recording"],"pooled_five")]
            if not selected:
                continue
            header = {"recording":rec,"video":f"Video {RECORDINGS.index(rec)+1}" if rec in RECORDINGS else "Pooled windows",
                      "grid":grid}
            summary = dict(header)
            for method in (*METHODS, *(("V1 POS",) if grid=="primary" and rec in RECORDINGS else ())):
                relevant = ([r for r in legacy if r["recording"]==rec] if method=="V1 POS"
                            else [r for r in selected if r["method"]==method])
                result = stats(relevant) if relevant else {f:None for f in COUNT_FIELDS+ERROR_FIELDS}
                if method in METHODS:
                    archived = next(r for r in native if (r["scope"],r["grid"],r["method"])==(rec,grid,method))
                    compare_stats(result,archived)
                    summary.update(planned=result["planned"],contact_supported=result["target_supported"])
                coverage.append(header | {"method":method,"status":("not tested" if not relevant else
                    "no joint windows" if not result["jointly_supported"] else "evaluated")} | result | {
                    "abstentions":len(relevant)-result["resolved"] if relevant else None,
                    "target_unavailable":len(relevant)-result["target_supported"] if relevant else None,
                    "within_5_denominator_joint":result["jointly_supported"],
                    "within_5_denominator_planned":result["planned"],
                    "source_rows":"; ".join(f"{source}:{row_ids([r for r in relevant if r['source']==source])}"
                                            for source in sorted({r["source"] for r in relevant})),
                    "archived_metric_row":f"{archived['source']}:{archived['source_row']}" if method in METHODS else "",
                    "reference_source_rows":"; ".join(
                        f"{r['target_source']}:{r['target_source_row']}" for r in relevant if "target_source" in r)})
                prefix = {"V1 POS":"v1_pos","P0":"p0","T0":"p1_t0","T1":"t1",
                          "Frozen G2 CHROM":"g2_chrom","Face ROI POS":"face_pos"}[method]
                summary.update({prefix+"_"+f:result[f] for f in ("mae_bpm","resolved","jointly_supported")})
                if method=="V1 POS":
                    summary["v1_pos_status"] = coverage[-1]["status"]
            wide.append(summary)
    for grid in ("primary","secondary"):
        entries = [r for r in wide if r["grid"]==grid and r["recording"] in RECORDINGS]
        export(out,f"final_{grid}_comparison.csv",entries)
    export(out,"final_coverage.csv",coverage)
    paired = []
    for row in matched:
        if row["scope"]!="pooled_five":
            continue
        grid, a, b = (row[k] for k in ("grid","method_a","method_b"))
        base = [r for r in rows if r["grid"]==grid and r["method"]==a]
        comp = [lookup[key(r),b] for r in base]
        assert all(x["reference"]==y["reference"] for x,y in zip(base,comp))
        joins = [(x,y) for x,y in zip(base,comp) if x["reference"] is not None
                 and x["predicted"] is not None and y["predicted"] is not None]
        one,two = zip(*joins)
        counts = stats(base)
        assert (len(joins),len(base))==(int(row["matched"]),int(row["planned"]))
        s1,s2 = stats(one),stats(two)
        compare_stats(s1,row,"a_")
        compare_stats(s2,row,"b_")
        paired.append(dict(grid=grid,method_a=a,method_b=b,planned=len(base),contact_supported=counts["target_supported"],
                           matched=len(joins),a_mae_bpm=s1["mae_bpm"],b_mae_bpm=s2["mae_bpm"],
                           a_rmse_bpm=s1["rmse_bpm"],b_rmse_bpm=s2["rmse_bpm"],
                           a_bias_bpm=s1["bias_bpm"],b_bias_bpm=s2["bias_bpm"],
                           a_within_5=s1["within_5_count"],b_within_5=s2["within_5_count"],
                           matched_source=row["source"],matched_source_row=row["source_row"],
                           per_window_source=one[0]["source"],a_source_rows=row_ids(one),b_source_rows=row_ids(two),
                           window_keys=json.dumps([key(r) for r in one])))
    export(out,"final_matched_comparisons.csv",paired)
    for grid,count in (("primary",12),("secondary",10)):
        changed = [r for r in rows if r["grid"]==grid and r["method"]=="T0"
                   and r["predicted"]!=lookup[key(r),"T1"]["predicted"]]
        archived = [r for r in transitions if r["grid"]==grid]
        assert len(changed)==len(archived)==count
        assert {key(r) for r in changed}=={key(r) for r in archived}
        for r in archived:
            assert number(r["t0_bpm"])==lookup[key(r),"T0"]["predicted"]
            assert number(r["t1_bpm"])==lookup[key(r),"T1"]["predicted"]
    CHECKS.append("All native counts, MAE, RMSE and signed bias agree with V2.06 metrics. Both grids' pooled exact matches and all 22 changed-window keys and rates agree with V2.06 evaluation.")
    return wide,paired,coverage


def historical_checks(rows, rows3, rows5, support5):
    primary = lambda r: r["grid"] == "primary" and r["reference"] is not None
    groups = []
    for label, source, selector, expected in (
            ("V2.03 development four",rows3,"P1",(16,16.43,5.17)),
            ("V2.05 prospective recording",rows5,"P1",(5,8.49,6.15)),
            ("V2.06 five recordings",rows,"T0",(21,14.54,5.40))):
        field = "method" if source is rows else "variant"
        selected = [r for r in source if primary(r) and (source is not rows5 or
                    (r["branch"],r["weighting"])==("G2","bounded"))]
        p0 = {key(r):r for r in selected if r[field]=="P0" and r["predicted"] is not None}
        p1 = {key(r):r for r in selected if r[field]==selector and r["predicted"] is not None}
        common = sorted(p0.keys() & p1.keys())
        assert all(p0[k]["reference"]==p1[k]["reference"] for k in common)
        first, second = (stats([g[k] for k in common])["mae_bpm"] for g in (p0,p1))
        assert (len(common),round(first,2),round(second,2))==expected
        groups.append(dict(scope=label,matched=len(common),p0_mae_bpm=first,p1_mae_bpm=second,
                           reduction_pct=100*(first-second)/first,source=p0[common[0]]["source"],
                           p0_rows=row_ids([p0[k] for k in common]),p1_rows=row_ids([p1[k] for k in common])))
    frozen = {key(r):r for r in rows if r["method"]=="T0"}
    prior = [r for r in rows3 if r["variant"]=="P1"]
    prior += [r for r in rows5 if (r["branch"],r["weighting"],r["variant"])==("G2","bounded","P1")]
    assert len(prior)==len(frozen)==43 and len({key(r) for r in prior})==43
    for row in prior:
        same = frozen[key(row)]
        assert row["predicted"]==same["predicted"] and row["reference"]==same["reference"]
    CHECKS.append("All 43 T0 rates and reference values, including unsupported targets, agree with archived V2.03 and V2.05 P1 rows.")

    face = [r for r in rows5 if primary(r) and r["method"]=="pos" and "face" in r["branch"].lower()]
    assert len(face)==5 and round(stats(face)["mae_bpm"],2)==0.14
    assert len(support5)==10 and all(r["spectral"] and float(r["max_waveform_support_gap_seconds"])<=0.25 for r in support5)
    CHECKS.append(f"V2.05 has five primary and five secondary supported FFT targets. Primary Face POS is 0.14 BPM (per-window rows {row_ids(face)}).")
    absent = [key(r) for r in rows if r["method"]=="T0" and r["reference"] is None]
    assert {(k[0],k[1],k[3]) for k in absent}=={(RECORDINGS[3],g,t) for g,ts in
        (("primary",(20,30)),("secondary",(21,31))) for t in ts}
    CHECKS.append("Four unsupported windows belong to Video 4. Primary starts 20 and 30 s and secondary starts 21 and 31 s.")
    return groups


PALETTE = {"P0":"#bf641d","T0":"#007b83","T1":"#7959a1","Frozen G2 CHROM":"#64748b",
           "Face ROI POS":"#1b344d","Contact FFT":"#222222"}


def figures(out, rows, wide, paired, coverage):
    plt.rcParams.update({"svg.hashsalt":"v2-07","font.family":"DejaVu Sans","font.size":12,"axes.spines.top":False,
                         "axes.spines.right":False,"axes.titleweight":"bold"})
    def save(fig,name):
        fig.savefig(out/f"{name}.png", dpi=170, facecolor="white")
        plt.close(fig)

    fig, ax = plt.subplots(figsize=(14.2,6.8))
    ax.set(xlim=(0,14.2),ylim=(0,7))
    ax.axis("off")
    ax.text(0.25,6.65,"Frozen P1 / T0 heart-rate estimation",fontsize=24,weight="bold",color="#1b344d")
    ax.text(0.25,6.23,"Full-frame spatial extraction and offline POS",fontsize=13,color="#52667c")
    def box(x,y,label,color="#e5f4f2",w=2.62):
        ax.add_patch(FancyBboxPatch((x,y),w,0.90,boxstyle="round,pad=0.08",
                     facecolor=color,edgecolor="#6d8596",linewidth=1.15))
        ax.text(x+w/2,y+0.45,label,ha="center",va="center",fontsize=10.5,color="#142c42")
    def arrow(x,y,xx,yy):
        ax.annotate("",(xx,yy),(x,y),arrowprops={"arrowstyle":"-|>","color":"#516b7d","lw":1.45})
    xs=(0.35,3.95,7.55,11.15)
    for x, label in zip(xs,("Full-frame video","Independent SLIC\non each frame","Per-region RGB means\nand pixel area",
                           "First 2 s calibration\n8 chromaticity prototypes")):
        box(x,4.8,label)
    for x, label in zip(xs,("Weighted spectral\naggregation to HR","Overlap-add and F1\nshared support mask",
                           "Bandpass projections\nbefore POS alpha","Soft colour membership\narea-weighted RGB")):
        box(x,3.18,label)
    for x, nxt in zip(xs,xs[1:]):
        arrow(x+2.72,5.25,nxt-0.10,5.25)
        arrow(nxt-0.10,3.63,x+2.72,3.63)
    arrow(12.46,4.7,12.46,4.18)
    ax.text(3.95,2.70,"POS uses channel-normalized RGB projections. Both filters are offline and zero phase.",
            fontsize=11,color="#335067")
    box(0.35,1.13,"Video", "#eef2f6",1.35)
    box(2.30,1.13,"Conventional face ROI POS\nseparate baseline","#eef2f6",2.70)
    box(6.0,1.13,"Frozen rate evaluation\nP1 and face comparator","#f4eef8",2.70)
    box(10.2,1.13,"Archived contact FFT\nevaluation target","#f4eef8",3.20)
    arrow(1.80,1.58,2.19,1.58)
    arrow(5.11,1.58,5.9,1.58)
    arrow(10.07,1.58,8.82,1.58)
    ax.text(0.35,0.46,"Schematic based on the frozen method. No participant imagery.",fontsize=10,color="#52667c")
    ax.plot((1.66,1.66,7.35),(3.08,2.37,2.37),ls="--",lw=1.15,color="#516b7d")
    arrow(7.35,2.37,7.35,2.16)
    svg = out/"methodology_diagram.svg"
    fig.savefig(svg,facecolor="white",metadata={"Date":None})
    lines = svg.read_text(encoding="utf-8").splitlines()
    svg.write_text("\n".join(line.rstrip() for line in lines)+"\n",encoding="utf-8",newline="\n")
    save(fig,"methodology_diagram")

    fig, axs = plt.subplots(1,2,figsize=(13,5.1),width_ratios=(1.2,1),layout="constrained")
    fig.suptitle("Primary-grid mean absolute error",fontsize=20,weight="bold")
    pooled = [r for r in wide if r["recording"]=="pooled_five" and r["grid"]=="primary"][0]
    names = ("P0","T0","T1","Frozen G2 CHROM")
    values = [pooled[p+"_mae_bpm"] for p in ("p0","p1_t0","t1","g2_chrom")]
    ax=axs[0]
    b=ax.bar(("P0","P1 / T0","T1","G2 CHROM"),values,color=[PALETTE[n] for n in names],width=0.63)
    ax.bar_label(b,fmt="%.2f",padding=4)
    ax.set(title="21 common windows / 23 planned",ylabel="MAE (BPM)",ylim=(0,17))
    ax.yaxis.grid(alpha=.2)
    ax.set_axisbelow(True)
    ax=axs[1]
    face=[r for r in paired if r["grid"]=="primary" and r["method_b"]=="Face ROI POS"]
    for idx,r in enumerate(face):
        ba=ax.bar([idx-.17,idx+.17],[r["a_mae_bpm"],r["b_mae_bpm"]],width=.30,
                  color=[PALETTE[r["method_a"]],PALETTE["Face ROI POS"]])
        ax.bar_label(ba,fmt="%.2f",padding=4)
    ax.set_xticks([0,1],["P1 / T0   Face","T1   Face"])
    ax.set(title="Face comparisons · 19 exact matches each",ylabel="MAE (BPM)",ylim=(0,17))
    ax.yaxis.grid(alpha=.2)
    ax.set_axisbelow(True)
    save(fig,"primary_mae_comparison")

    fig, axes = plt.subplots(2,3,figsize=(15,8),sharex=True,sharey=True)
    fig.subplots_adjust(left=.075,right=.98,top=.81,bottom=.11,wspace=.16,hspace=.37)
    fig.suptitle("Archived primary HR estimates by recording",fontsize=22,weight="bold",y=.98)
    subtitles=("Video 1","Video 2 · close agreement","Video 3","Video 4 · remaining failure","Video 5")
    for ax, rec, title in zip(axes.flat,RECORDINGS,subtitles):
        ax.set_title(title,loc="left")
        for index, method in enumerate(("P0","T0","T1","Face ROI POS","Contact FFT")):
            sub=sorted([r for r in rows if r["recording"]==rec and r["grid"]=="primary"
                        and r["method"]==("T0" if method=="Contact FFT" else method)],key=key)
            x=[(key(r)[3]+key(r)[4])/2 for r in sub]
            values=[r["reference" if method=="Contact FFT" else "predicted"] for r in sub]
            y=[np.nan if value is None else value for value in values]
            ax.plot(x,y,label={"T0":"P1 / T0"}.get(method,method),color=PALETTE[method],
                    marker=("o","s","^","x","D")[index],markersize=5,
                    ls=("--","-","-.","--",":")[index],lw=1.6)
        ax.set_xticks([10,20,30,40,50])
        ax.tick_params(labelbottom=True)
        ax.grid(alpha=.22)
        if rec==RECORDINGS[3]:
            for gap in (30,40):
                ax.axvspan(gap-2,gap+2,color="#dce2e8",zorder=-1)
    axes.flat[-1].axis("off")
    axes.flat[-1].text(.04,.78,"Gray bands mark unsupported\ncontact targets on Video 4.\n\nEach marker is one 20 s window.\nLines guide the eye through\nsuccessive available estimates.",
                        transform=axes.flat[-1].transAxes,va="top",color="#3b5166",fontsize=12)
    handles, labels = axes.flat[0].get_legend_handles_labels()
    fig.legend(handles,labels,ncol=5,loc="upper center",bbox_to_anchor=(.5,.925),frameon=False)
    fig.supylabel("Heart rate (BPM)",x=.022)
    fig.supxlabel("Center of 20 s window (s)",y=.03)
    fig.savefig(out/"primary_hr_traces.png",dpi=170,facecolor="white")
    plt.close(fig)

    fig, ax=plt.subplots(figsize=(9.4,5.4),layout="constrained")
    fig.suptitle("Primary accuracy and coverage",fontsize=20,weight="bold")
    headers=("Prediction\navailable","Contact target\navailable","Within 5 BPM\nof contact FFT")
    for idx,method in enumerate(("T0","T1")):
        r=next(r for r in coverage if (r["recording"],r["grid"],r["method"])==("pooled_five","primary",method))
        values=[r["resolved"],r["target_supported"],r["within_5_count"]]
        b=ax.bar(np.arange(3)+(idx-.5)*.31,values,width=.31,color=PALETTE[method],label=("P1 / T0","T1")[idx])
        ax.bar_label(b,labels=[f"{v}/23" for v in values],padding=4)
    ax.set(xticks=range(3),xticklabels=headers,ylabel="Primary windows",ylim=(0,28),
           yticks=[0,5,10,15,20,23])
    ax.axhline(23,color="#64748b",lw=.8,ls=":")
    ax.yaxis.grid(alpha=.18)
    ax.set_axisbelow(True)
    ax.legend(loc="upper right",frameon=False,ncols=2)
    save(fig,"accuracy_coverage")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",required=True,type=Path)
    out=parser.parse_args().output.resolve()
    if out.exists():
        parser.error("choose a fresh reporting directory")
    rows,native,matched,transitions,rows3,rows5,support5,legacy=collect()
    historical=historical_checks(rows,rows3,rows5,support5)
    out.mkdir()
    wide,paired,coverage=metrics(out,rows,native,matched,transitions,legacy)
    export(out,"historical_p0_p1_checks.csv",historical)
    figures(out,rows,wide,paired,coverage)
    import scipy
    receipt=dict(source_snapshot=git("rev-parse",ARCHIVE).decode().strip(),git_policy="Exact locally and upstream seals where available. Normalize CRLF/LF for Git text; verify both LF and CRLF forms against archived seals. Binary bytes stay exact.",
                 tools=dict(python=platform.python_version(),numpy=np.__version__,scipy=scipy.__version__,matplotlib=matplotlib.__version__),
                 inputs=SOURCES,checks=CHECKS,missing_local_seal_members=sorted(set(LOCAL_ONLY)),
                 limits=dict(video_decodes=0,raw_physiological_access=False,new_experiment=False,participant_image_reads=0),
                 decision="Retain V2.03 G2 bounded P1 (V2.06 T0). CHROM remains a frozen comparator.")
    (out/"source_receipt.json").write_text(json.dumps(receipt,indent=2)+"\n",encoding="utf-8",newline="\n")
    print(json.dumps(historical,indent=2))
    print(f"{len(SOURCES)} source files checked, {len(set(LOCAL_ONLY))} local seal members absent")


if __name__=="__main__":
    main()
