"""Read-only Stage 14.1A dataset intake. Writes only to a fresh output directory."""

import csv
import hashlib
from itertools import combinations, product
import json
import math
from pathlib import Path
import shutil
from statistics import mean, median, pstdev
from time import perf_counter

import cv2

from src.video_loader import _open_video


PROJECT = Path(__file__).resolve().parent
WORKSPACE = PROJECT.parent
ROOT = WORKSPACE / "datasets/UBFC_new"
OUTPUTS = PROJECT / "outputs"
FREEZE = OUTPUTS / "stage13_7"
BASELINE = OUTPUTS / "stage12/12b_20261203"
SOURCE = "https://sites.google.com/view/ybenezeth/ubfcrppg"
EXPECTED = {"video": "vid.avi", "reference": "ground_truth.txt"}
LIMITATION = "Distinct hashes do not establish distinct subjects or sessions. Re-encoding can change hashes."
RULE = ("Stage 13.7 provider subject key (trimmed, lexicographic), then provider session key "
        "within condition. Prefer the frozen steady and slow-translation roster. Use its first "
        "recording for a one-recording pilot, without waiving the two-subject comparison minimum.")
GATES = [
    "Provider subject/session mapping and separation from development and held-out subjects are unverified",
    "Download source receipt, consent or permission basis, and authorized uses for the local pairs are undocumented",
    "Native frame acquisition timestamps and Stage 5 clock compatibility are unverified",
    "Clock policy, compatible adapter freeze, reviewer-approved roster and prediction allowlist are pending",
]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def write_csv(path, rows, fields):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fields)
        writer.writeheader()
        writer.writerows(rows)


def validate_reference(text):
    tokens = [line.split() for line in text.splitlines()]
    lengths = [len(row) for row in tokens]
    nonnumeric, nonfinite, times = [], [], []
    for index, row in enumerate(tokens):
        invalid = missing = 0
        for token in row:
            try:
                value = float(token)
            except ValueError:
                invalid += 1
                continue
            missing += not math.isfinite(value)
            if index == 2 and math.isfinite(value):
                times.append(value)
        nonnumeric.append(invalid)
        nonfinite.append(missing)
    timing = len(tokens) == 3 and len(times) == lengths[2] and len(times) >= 2
    steps = [right - left for left, right in zip(times, times[1:])] if timing else []
    if any(not math.isfinite(step) for step in steps) or (
        timing and not math.isfinite(times[-1] - times[0])
    ):
        timing, steps = False, []
    increasing = all(step > 0 for step in steps) if timing else None
    return dict(
        valid=len(lengths) == 3 and min(lengths) >= 2 and len(set(lengths)) == 1
        and not any(nonnumeric + nonfinite) and increasing is True,
        expected_row_order=["PPG waveform", "reported HR", "timestamps"],
        row_count=len(lengths), row_lengths=lengths, timestamp_sample_count=lengths[2] if len(lengths) >= 3 else None,
        nonnumeric_counts=nonnumeric, nonfinite_counts=nonfinite,
        timestamp_units="seconds under the expected Dataset 2 format; local source unverified",
        timestamp_origin=None, clock_domain=None,
        first_seconds=times[0] if timing else None, last_seconds=times[-1] if timing else None,
        duration_seconds=times[-1] - times[0] if timing else None, strictly_increasing=increasing,
        nondecreasing=all(step >= 0 for step in steps) if timing else None,
        duplicate_count=len(times) - len(set(times)) if timing else None,
        backward_step_count=sum(step < 0 for step in steps) if timing else None,
        interval_seconds=dict(minimum=min(steps), maximum=max(steps), mean=mean(steps),
                              median=median(steps), population_std=pstdev(steps)) if timing else None,
    )


def probe_video(path):
    capture = _open_video(path, "msmf")
    try:
        width, height, count, fps = [capture.get(prop) for prop in (
            cv2.CAP_PROP_FRAME_WIDTH, cv2.CAP_PROP_FRAME_HEIGHT, cv2.CAP_PROP_FRAME_COUNT, cv2.CAP_PROP_FPS
        )]
        if not all(math.isfinite(value) and value > 0 for value in (width, height, count, fps)):
            raise ValueError("Invalid decoder-reported video metadata")
        width, height, count = int(width), int(height), int(count)
        observed = []
        for _ in range(min(8, count)):
            ok, frame = capture.read()
            if not ok or frame.shape != (height, width, 3) or frame.dtype != "uint8":
                break
            observed.append(capture.get(cv2.CAP_PROP_POS_MSEC) / 1000)
        return dict(
            backend=capture.getBackendName(), width=width, height=height, frame_count=count, fps=fps,
            nominal_duration_seconds=count / fps, nominal_last_frame_seconds=(count - 1) / fps,
            metadata_basis="MSMF container/header reported",
            readable=count >= 2 and len(observed) == min(8, count),
            decoded_prefix_frames=len(observed), requested_prefix_frames=min(8, count),
            prefix_decoder_position_seconds=[value if math.isfinite(value) else None for value in observed],
            full_decode_verified=False, acquisition_frame_timestamps=None,
        )
    finally:
        capture.release()


def fingerprint_row(left, right, scope):
    row = dict(left=left["recording_id"], right=right["recording_id"], scope=scope,
               right_fingerprint_source=right["fingerprint_source"], identity_limitation=LIMITATION)
    for kind in EXPECTED:
        a, b = left[f"{kind}_sha256"], right[f"{kind}_sha256"]
        row.update({f"left_{kind}_sha256": a, f"right_{kind}_sha256": b,
                    f"{kind}_match": a == b if a and b else None})
    return row


def pilot_order(rows):
    return sorted((row for row in rows if row["eligible"]), key=lambda row: (
        row["provider_subject_key"].strip(), row["provider_session_key"].strip()
    ))


def self_checks():
    assert validate_reference("1 2 3\n4 5 6\n0 .03 .06\n")["valid"]
    for fixture in ("1 NaN\n4 5\n0 .03", "1 X\n4 5\n0 .03", "1 2\n4 5\n0 inf",
                    "1\n4 5\n0 .03", "1 2\n\n0 .03", "1 2\n4 5\n0 .03\nextra"):
        assert not validate_reference(fixture)["valid"]
    bad_clock = validate_reference("1 2 3\n4 5 6\n0 .03 0")
    assert not bad_clock["valid"] and bad_clock["duplicate_count"] == bad_clock["backward_step_count"] == 1
    a = dict(recording_id="a", fingerprint_source="fixture", video_sha256="x", reference_sha256="y")
    b = a | dict(recording_id="b", reference_sha256=None)
    match = fingerprint_row(a, b, "fixture")
    assert match["video_match"] and match["reference_match"] is None
    assert not fingerprint_row(a, b | dict(video_sha256="z"), "fixture")["video_match"]
    roster = [dict(eligible=True, provider_subject_key=subject, provider_session_key=session)
              for subject, session in [(" X ", "2"), ("X", "1"), ("Y", "0")]]
    assert pilot_order(roster + [dict(eligible=False)]) == pilot_order(reversed(roster)) == [
        roster[1], roster[0], roster[2],
    ]
    return ["Synthetic reference shape, numeric validity, duplicate and backward timestamps",
            "Synthetic equal, distinct and missing fingerprints",
            "Synthetic provider-key/session ordering, whitespace trimming and exclusion"]


def archived_fingerprints():
    receipt = BASELINE / "dataset_inventory.csv"
    with receipt.open(newline="", encoding="utf-8-sig") as stream:
        archived = [{key: row[key] for key in ("recording_id", "video_sha256", "reference_sha256")}
                    | dict(fingerprint_source=str(receipt)) for row in csv.DictReader(stream)]
    stage1 = OUTPUTS / "stage1/metadata_summary.json"
    original = read_json(stage1)["input_integrity"]["before"]
    archived.append(dict(recording_id="original_recording", fingerprint_source=str(stage1),
                         **{f"{kind}_sha256": original[str(WORKSPACE / filename)]
                            for kind, filename in EXPECTED.items()}))
    return archived


def snapshots():
    # Held-out assets are excluded from all directory walks and content reads.
    paths = [path for folder in OUTPUTS.iterdir()
             if folder.is_dir() and not folder.name.startswith("stage14_1a")
             for path in folder.rglob("*") if path.is_file()]
    paths += sorted(PROJECT.glob("*.py")) + list((PROJECT / "src").rglob("*.py"))
    paths += [path for path in ROOT.rglob("*") if path.is_file() and not path.is_symlink()]
    paths += [WORKSPACE / name for name in EXPECTED.values()]
    paths += [WORKSPACE / "datasets/recording_02" / name for name in EXPECTED.values()]
    return {str(path): (stat.st_size, stat.st_mtime_ns) for path in paths if (stat := path.stat())}


def inspect_pair(folder):
    row = dict(recording_id=folder.name, subject_folder=folder.name,
               folder_is_placeholder="placeholder" in folder.name.casefold(),
               provider_subject_key=None, provider_session_key=None, provider_condition=None,
               identity_status="unresolved", provenance_status="local files; actual download source undocumented",
               fingerprint_source="Stage 14.1A read-only SHA-256",
               unexpected_entries=sorted(entry.name for entry in folder.iterdir() if entry.name not in EXPECTED.values()),
               blockers=GATES.copy(), video={}, reference={})
    if row["unexpected_entries"]:
        row["blockers"].append("Unexpected subject-folder entries require review")
    for kind, name in EXPECTED.items():
        path = folder / name
        row[f"{kind}_path"] = str(path)
        safe = path.is_file() and path.resolve() == path and path.stat().st_nlink == 1
        row[f"{kind}_bytes"] = path.stat().st_size if safe else None
        row[f"{kind}_sha256"] = None
        if not row[f"{kind}_bytes"]:
            row["blockers"].append(f"{name} missing, empty, or linked")
            continue
        try:
            row[f"{kind}_sha256"] = digest(path)
            # Defer probing until archived fingerprints have been checked.
        except OSError as error:
            row["blockers"].append(f"{name} cannot be hashed ({type(error).__name__})")
    return row


def probe_pair(row, baseline):
    for kind, probe in (("video", probe_video),
                        ("reference", lambda path: validate_reference(path.read_text(encoding="utf-8-sig")))):
        if not row[f"{kind}_sha256"] or row.get(f"skip_{kind}_probe"):
            continue
        try:
            row[kind] = probe(Path(row[f"{kind}_path"]))
        except (OSError, ValueError, cv2.error) as error:
            row["blockers"].append(f"{kind} probe failed ({type(error).__name__})")
    video, reference = row["video"], row["reference"]
    row["structural_pass"] = bool(video.get("readable") and reference.get("valid"))
    if not row["structural_pass"]:
        row["blockers"].append("Video prefix or reference structural validation did not pass")
    if reference.get("duplicate_count"):
        row["blockers"].append(
            f"{row['recording_id']} has {reference['duplicate_count']} duplicate reference timestamp(s)"
        )
    row["count_matches"] = row["duration_delta_seconds"] = None
    row["extraction_minutes_estimate"] = row["extraction_bytes_estimate"] = None
    if video:
        ratio = video["frame_count"] * video["width"] * video["height"] / baseline["pixel_frames"]
        row["extraction_minutes_estimate"] = ratio * baseline["seconds"] / 60
        row["extraction_bytes_estimate"] = round(ratio * baseline["bytes"])
        if reference.get("timestamp_sample_count") is not None:
            row["count_matches"] = video["frame_count"] == reference["timestamp_sample_count"]
        if reference.get("duration_seconds") is not None:
            row["duration_delta_seconds"] = reference["duration_seconds"] - video["nominal_last_frame_seconds"]
    row["alignment"] = dict(status="unassessed_clock_relationship", documented_mapping=None, trigger=None,
                            calibration=None, offset_seconds=None, drift=None, latency_seconds=None,
                            strict_reference_available=False, conditional_nominal_zero_supported=False)
    row["eligible"] = not row["blockers"]


def main():
    start = perf_counter()
    checks = self_checks()
    before = snapshots()
    verification = FREEZE / "historical_hash_verification.json"
    sealed = read_json(verification)["sealed_digests"]
    sealed = {path: expected for path, expected in sealed.items()
              if (WORKSPACE / path).is_relative_to(OUTPUTS)}
    frozen_before = {path: digest(WORKSPACE / path) for path in sealed}
    archived = archived_fingerprints()
    stage12 = read_json(BASELINE / "stage12b_pilot_summary.json")
    baseline = dict(source=str(BASELINE / "stage12b_pilot_summary.json"), pixel_frames=2050 * 640 * 480,
                    frames=2050, width=640, height=480, seconds=stage12["extraction_seconds"],
                    bytes=stage12["extraction_bytes"],
                    scaling="Extraction runtime and artifact bytes scale linearly with frame count × native pixel area; Stage 12B hardware and settings assumed.")
    folders = sorted(path for path in ROOT.iterdir() if path.is_dir() and path.resolve() == path)
    rows = [inspect_pair(folder) for folder in folders]
    comparisons = [fingerprint_row(a, b, scope) for scope, pairs in (
        ("new_vs_new", combinations(rows, 2)), ("new_vs_archived", product(rows, archived))
    ) for a, b in pairs]
    matches = [row for row in comparisons if row["video_match"] or row["reference_match"]]
    for row in rows:
        name = row["recording_id"]
        duplicates = [item for item in matches if name == item["left"]
                      or (item["scope"] == "new_vs_new" and name == item["right"])]
        row["duplicate_matches"] = [item["right"] if name == item["left"] else item["left"]
                                    for item in duplicates]
        if duplicates:
            row["blockers"].append("Exact file duplicate detected")
        for match in duplicates:
            if match["scope"] == "new_vs_archived" and match["right"] in {"recording_03", "recording_04"}:
                for kind in EXPECTED:
                    if match[f"{kind}_match"]:
                        row["blockers"].append(f"Held-out fingerprint match; {kind} probe skipped")
                        row[f"skip_{kind}_probe"] = True
        probe_pair(row, baseline)
    ordered = pilot_order(rows)
    eligible = [row["recording_id"] for row in ordered]
    selection = dict(rule=RULE, eligible_population=eligible, selected_pilot=eligible[0] if eligible else None,
                     provisional_pilot=None, minimum_distinct_subjects_for_comparison=2,
                     justification="No verified provider keys are available for the frozen order." if not eligible
                     else "First eligible recording in the frozen provider-key order.",
                     unresolved_gates={row["recording_id"]: row["blockers"] for row in rows if not row["eligible"]})
    for row in rows:
        assert all(f"{kind}_{key}" in row for kind in EXPECTED for key in ("path", "bytes", "sha256"))
        assert row["eligible"] == (not row["blockers"])
    assert len(comparisons) == len(rows) * len(archived) + math.comb(len(rows), 2)
    assert ordered == pilot_order(reversed(rows))
    checks.append("Live manifest fields, eligibility consistency, pair coverage and order invariance")
    frozen_after = {path: digest(WORKSPACE / path) for path in sealed}
    raw_checks = {row[f"{kind}_path"]: digest(Path(row[f"{kind}_path"])) == row[f"{kind}_sha256"]
                  for row in rows for kind in EXPECTED if row[f"{kind}_sha256"]}
    raw_checks.update({str(path): digest(path) == item[f"{kind}_sha256"]
                       for item, folder in [(archived[-1], WORKSPACE),
                                            (next(x for x in archived if x["recording_id"] == "recording_02"),
                                             WORKSPACE / "datasets/recording_02")]
                       for kind, filename in EXPECTED.items() if (path := folder / filename).is_file()})
    integrity = dict(prior_and_dataset_stat_snapshot_count=len(before), sizes_and_mtimes_unchanged=before == snapshots(),
                     sealed_output_hashes_checked=len(sealed), sealed_outputs_unchanged=frozen_before == frozen_after,
                     sealed_archive_mismatches=[path for path in sealed if frozen_after[path] != sealed[path]],
                     raw_digest_verification=raw_checks, held_out_access="Stage 12B archived fingerprints only")
    assert integrity["sizes_and_mtimes_unchanged"] and integrity["sealed_outputs_unchanged"]
    assert all(raw_checks.values())
    checks.append("Live unchanged size/mtime snapshot, frozen output SHA-256 and raw input SHA-256; held-outs receipt-only")
    free = shutil.disk_usage(OUTPUTS).free
    dataset = dict(provider="Université Bourgogne Franche-Comté", claimed_dataset="UBFC-rPPG Dataset 2",
                   locally_verified_dataset_identity=False, official_source_url=SOURCE,
                   provider_public_use="Provider shares Dataset 2 videos for research and requests citation.",
                   provider_contact="yannick.benezeth@u-bourgogne.fr", terms_or_permission_receipt=None,
                   consent_and_authorized_use=None, actual_download_provenance=None,
                   root=str(ROOT), local_documentation=str(ROOT / "README.md"),
                   provider_acquisition=dict(camera="Logitech C920 HD Pro", nominal_fps=30,
                                             dimensions=[640, 480], oximeter="CMS50E",
                                             condition="Time-sensitive mathematics game"),
                   missing_acquisition_documentation=["local subject/session mapping", "acquisition date",
                       "native frame clock provenance", "reference clock origin", "trigger/calibration",
                       "drift", "offset", "sensor/filter latency", "dropped-frame audit"])
    contracts = {name: digest(FREEZE / name) for name in (
        "independent_development_protocol.md", "new_recording_manifest_template.json",
        "frozen_comparators.json", "stage13_7_verification_report.md",
    )}
    manifest = dict(schema_version="stage14.1a-intake-v1", authorized_to_process=False,
                    dataset=dataset, stage13_7_contract_sha256=contracts,
                    processing_freeze=dict(adapter=None, approved_clock_policy=None, prediction_allowlist=None),
                    recordings=rows, archived_fingerprints=archived, workload_baseline=baseline)
    summary = dict(recordings=len(rows), structurally_valid=sum(row["structural_pass"] for row in rows),
                   eligible=len(eligible), selected_pilot=selection["selected_pilot"],
                   fingerprint_comparisons=len(comparisons), matching_pairs=len(matches),
                   disk_free_bytes=free, integrity=integrity, checks_passed=checks,
                   recommended_next_step="Supply provider identity and permission records and clock documentation for review before Stage 14.1B.")
    out = OUTPUTS / "stage14_1a"
    suffix = 2
    while out.exists():
        out = OUTPUTS / f"stage14_1a_{suffix:02d}"
        suffix += 1
    out.mkdir()
    table = []
    for row in rows:
        table.append({key: row[key] for key in (
            "recording_id", "provider_subject_key", "provider_session_key", "identity_status",
            "provenance_status", "video_path", "reference_path", "video_bytes", "reference_bytes",
            "video_sha256", "reference_sha256", "structural_pass", "eligible", "count_matches",
            "duration_delta_seconds", "extraction_minutes_estimate", "extraction_bytes_estimate"
        )} | {key: row["video"].get(key) for key in (
            "backend", "width", "height", "fps", "frame_count", "nominal_duration_seconds", "decoded_prefix_frames"
        )} | {key: row["reference"].get(key) for key in ("timestamp_sample_count", "row_lengths",
              "strictly_increasing", "duplicate_count", "nonfinite_counts")}
          | dict(reference_duration_seconds=row["reference"].get("duration_seconds"),
                 blockers=" | ".join(row["blockers"])))
    write_json(out / "independent_development_manifest.json", manifest)
    write_csv(out / "dataset_inventory.csv", table, list(table[0]) if table else ["recording_id"])
    write_csv(out / "duplicate_check.csv", comparisons, list(fingerprint_row(
        archived[0], archived[0], "schema"
    )))
    write_json(out / "pilot_selection.json", selection)
    summary["intake_elapsed_seconds"] = perf_counter() - start
    write_json(out / "stage14_1a_summary.json", summary)
    write_report(out, table, baseline, summary, selection)
    for path in sorted(out.iterdir()):
        print(path)
    print(f"Eligible {len(eligible)}/{len(rows)}. Pilot {selection['selected_pilot']}.")
    for blocker in dict.fromkeys(blocker for row in rows for blocker in row["blockers"]):
        print(blocker)


def write_report(out, table, baseline, summary, selection):
    def number(value, digits=3):
        return f"{value:.{digits}f}" if value is not None else "—"

    lines = [
        "# Stage 14.1A · Independent dataset intake", "",
        f"**Pilot selection stopped.** {summary['structurally_valid']} of {summary['recordings']} pairs passed "
        f"structural intake. {summary['eligible']} met all eligibility gates. "
        f"Selected pilot: {selection['selected_pilot'] or 'none'}.", "",
        "The local README describes a manual download and asks for placeholder folders to be renamed. "
        "No provider subject/session mapping or download receipt was supplied. The provider describes 42 "
        "Dataset 2 recordings shared for research, a Logitech C920 at nominal 30 FPS and 640 × 480, "
        "a CMS50E reference and a time-sensitive math task. The provider requests citation of Bobbia et al. "
        "The local consent and authorized-use basis, redistribution terms and acquisition metadata remain "
        f"undocumented. [UBFC-rPPG provider page]({SOURCE})", "",
        "| Folder | Header video | Prefix decoded | Reference row lengths | Video / reference span (s) | Δ span (s) | Extraction (min / MiB) |",
        "|---|---|---:|---|---:|---:|---:|",
    ]
    for row in table:
        video = (f"{row['width']} × {row['height']}, {number(row['fps'])} FPS, {row['frame_count']} frames"
                 if row["frame_count"] else "Unavailable")
        ref_span, delta = row["reference_duration_seconds"], row["duration_delta_seconds"]
        video_span = ref_span - delta if delta is not None else None
        storage = row["extraction_bytes_estimate"]
        lines.append(f"| {row['recording_id']} | {video} | {row['decoded_prefix_frames']} | "
                     f"{row['row_lengths']} | {number(video_span)} / {number(ref_span)} | {number(delta)} | "
                     f"{number(row['extraction_minutes_estimate'], 1)} / {number(storage / 2**20 if storage else None, 1)} |")
    lines += [
        "", "The video span is the nominal first-to-last frame interval, (frames − 1) / FPS. "
        "Nominal container duration, frames / FPS, is in the inventory. The MSMF check decoded up to eight "
        "sequential frames per video. Middle and tail frames were outside the check. Reference row counts, "
        "numeric validity and interval statistics are in the manifest. Seconds are interpreted under the "
        "expected Dataset 2 three-row format. Local clock origins and mapping are unknown.",
        "", f"SHA-256 checks found {summary['matching_pairs']} matching pairs across "
        f"{summary['fingerprint_comparisons']} comparisons. {LIMITATION} "
        "Recordings 03 and 04 were represented only by their archived fingerprints.",
        "", "Similar spans and matching counts supply no physical alignment evidence. Strict evaluation "
        "requires independently documented clock mapping, shared trigger or calibration, and evidence "
        "accounting for offset, drift and sensor/filter latency. The historical conditional nominal-zero "
        "policy also requires a justified common origin. No such origin was supplied for these pairs. "
        "A bounded decoder probe does not validate the Stage 5 native processing clock.",
        "", f"Stage 12B measured {baseline['seconds']:.1f} seconds and {baseline['bytes'] / 2**20:.1f} MiB "
        f"for extraction of 2,050 frames at 640 × 480. {baseline['scaling']} Estimates exclude existing "
        "source files and future comparator outputs. Available disk space was "
        f"{summary['disk_free_bytes'] / 2**30:.2f} GiB.",
        "", "## Pilot eligibility", "", RULE, "",
        "The frozen provider-key order takes precedence over shortest-workload ordering. Placeholder "
        "folder numbers cannot stand in for provider keys. No provisional recording was nominated.",
        "", *[f"- {item}." for item in dict.fromkeys(
            item for blockers in selection["unresolved_gates"].values() for item in blockers
        )], "", summary["recommended_next_step"],
        "", "## Verification", "",
        *[f"- Passed. {item}." for item in summary["checks_passed"]],
        "", f"Checked {summary['integrity']['sealed_output_hashes_checked']} prior sealed output hashes "
        f"with {len(summary['integrity']['sealed_archive_mismatches'])} archive mismatches. "
        f"Intake elapsed {summary['intake_elapsed_seconds']:.1f} seconds before summary and report writes. "
        "No signal extraction, rate prediction, or reference evaluation ran.", "",
    ]
    (out / "stage14_1a_verification_report.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
