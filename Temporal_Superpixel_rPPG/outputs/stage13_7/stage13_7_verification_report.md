# Stage 13.7 · Reference segmentation feasibility and independent development

The Stage 13.6 audit and the independent development protocol are complete. IBIS static review identified a pinned implementation and two execution prerequisites. The upstream use and instrumentation permission is unestablished, and a compatible isolated toolchain is unverified. No IBIS build, smoke test, or development clip ran. Independent validation is `awaiting_new_development_data`.

| Section | Disposition |
|---|---|
| A · Stage 13.6 audit and comparator freeze | Complete |
| B · IBIS static source and dependency review | Complete at pinned commit |
| B · Build and synthetic smoke | Blocked pending permission and a compatible toolchain |
| C · One bounded recording_02 clip | Gate unmet |
| D · Independent intake protocol and manifest | Complete |
| D · Independent development evaluation | `awaiting_new_development_data` |

## A · Frozen Stage 13.6 results

The audit joined both recordings on exact window and decoder-frame IDs. It rebuilt 19,740 contiguous observed region runs from historical RGB, verified 103,303 overlapping run-anchor membership rows for the 8 s and 20 s windows, and checked 11,050 local 8 s method-feature rows. The audit matched valid contributors by ID, recomputed equal weights and normalized `1 + concentration` weights, split shared time among overlapping usable anchors, reconstructed saved anchor and aggregate PSD masses and checked distinct and effective ID counts. T-new includes complete anchor-eligible RGB IDs outside the same target’s full-window RGB population. Its membership and weighting use observed RGB and time support plus spectral concentration for bounded weights.

The spatial audit checked the disjoint long-plus-added union in 12,417 archived frame-anchor combinations. It reconciled RGB membership pixel counts and reaggregated the saved per-frame crop-pixel denominators and overlap area-time. It did not recompute crop geometry or reopen video. On recording_02 primary, 8 s crop area-time was 6.2% for long-local and 24.1% for all-local. The earlier 4 s result was 34.5% for all-local. These describe the historical crop and reuse observations across anchors.

The conditional-rate and matched-window audit covers 156 rates, 48 aggregate cells including combined primary summaries, and 104 exact matched rows. All errors below use historical reported HR under the unverified nominal-zero policy. Strict errors remain unavailable.

### Recording_02 POS at 8 seconds

| Grid | Weight | T-long MAE / within 5 | T-all MAE / within 5 | T-new MAE / within 5 |
|---|---|---:|---:|---:|
| Primary | Equal | 44.19 / 0 of 5 | 43.59 / 0 of 5 | 40.11 / 0 of 5 |
| Primary | Bounded | 44.19 / 0 of 5 | 43.59 / 0 of 5 | 13.78 / 3 of 5 |
| Secondary | Equal | 44.25 / 0 of 5 | 45.45 / 0 of 5 | 21.67 / 2 of 5 |
| Secondary | Bounded | 44.25 / 0 of 5 | 45.57 / 0 of 5 | 6.14 / 4 of 5 |

The original-recording T-new POS branch was within 5 BPM on zero of three windows with either weight. Its MAE was 34.06 BPM with equal weighting and 23.06 BPM with bounded weighting. T-new CHROM reached one of three under either weighting. The two recording_02 grids share data, and the substantial bounded POS change remains a conditional development observation.

### Matched T-all versus T-long within-5 outcomes

| Scope | Weight | Duration | Gains | Losses |
|---|---|---:|---:|---:|
| Both primary recordings | Equal | 8 s | 0 | 0 |
| Both primary recordings | Bounded | 8 s | 0 | 1 |
| recording_02 secondary | Equal | 8 s | 0 | 0 |
| recording_02 secondary | Bounded | 8 s | 0 | 0 |
| Both primary recordings | Bounded | 4 s and 8 s | 1 | 1 |

The Stage 13.6 report’s displayed matched table is equal-weight. Its bounded prose pools both durations. The bounded gain was recording_02 primary window 3 at 4 s POS, and the bounded loss was original-recording primary window 0 at 8 s POS. These are T-all versus T-long changes. The T-new gains above are a separate short-only diagnostic.

The frozen comparator set retains historical V1, T20 equal, and 8 s T-long, T-all and T-new under both equal and bounded weights. POS and CHROM remain separate. Compatibility of V1 and the lifetime branches on new data depends on equivalent timing, RGB and persistent IDs. Raw Stage 5 sensitivity was omitted in Stage 13.6. Its historical verification report documents the reference-reader schema interruption and the plotting-backend access interruption. The final retrospective evaluation used the sealed predictions. [Audit CSV](stage13_6_audit.csv) · [Frozen comparators](frozen_comparators.json)

## B and C · Original IBIS feasibility

The public IBIS branch resolved to `bc661af4a0b5edd8a6d60599f3e7cdcbd05ad5d6`. The commit tree contains no license file and the license API returned HTTP 404. The static source exposes per-slot parent assignments, including possible shared parents, and RGB traces. The default CLI save path leaves numeric masks unavailable. CMake requires GSL as well as OpenCV, and the source includes POSIX dependencies and legacy OpenCV APIs. The workspace OpenCV SDK is 5.1.0, while upstream documents testing 3.4.1, and WSL toolchain access could not be verified. [Source manifest](source_manifest.json) · [Implementation notes](reference_implementation_notes.md) · [Build and smoke status](build_smoke_status.log)

To proceed, obtain upstream permission for the pinned revision and any necessary mask export, then establish the isolated C++ toolchain and pass the synthetic identity and RGB checks. The recording_02 `[10,30)` s clip remains reserved for that bounded feasibility screen. There are no new label maps, overlays, candidate spectra or rate comparisons from Stage 13.7.

## D · Independent development protocol

The next intake targets at least two new subjects, with steady and motion sessions where available. The protocol freezes selection on provider metadata, requires authorization and consent records, records both clocks and their provenance, and gates strict errors on independent physical synchronization evidence. The project team should request PURE through its official institutional process. UBFC is an alternative with demonstrably new subject/session identities and acquisition documentation. No data were acquired, no messages were sent, and no comparator was promoted. [Independent protocol](independent_development_protocol.md) · [Intake manifest template](new_recording_manifest_template.json)

## Integrity and runtime

Before and after the audit, 513 unique historical and audit-source files matched their SHA-256 values. The scope includes the Stage 13.6 seal and archive receipts, the complete verified Stage 13.6 folder and the historical held-out inventory receipts. Recordings 03/04 remained inventory-only. The audit took 60.8 seconds with peak working set 230.2 MiB. Build, smoke, clip and new-data runtime are unavailable because those steps did not execute. [Hash verification](historical_hash_verification.json) · [Runtime](audit_runtime.json) · [Machine-readable summary](stage13_7_summary.json)

Stopped for review at the permission and independent-data gates.
