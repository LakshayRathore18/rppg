# Stage 3.2 — Targeted temporal-superpixel stability repair

## Scope
Implement and benchmark ONLY a targeted tracking-stability experiment. Do not start Stage 5, do not run the full video, and do not overwrite any Stage 1–4 outputs. The objective is to reduce changes in physical pixel support and fragmentation, not merely increase persistent-ID retention or IoU. Reuse the verified NVIDIA RTX 3050 6 GB CUDA environment and existing code. This is an experimental extension of the optical-flow-assisted SLIC baseline, not an exact IBIS reproduction.

## Existing project
- Workspace: `C:/CODING/rppg_btp/Temporal_Superpixel_rPPG`
- Interpreter from project directory: `..\\.venv-cuda\\Scripts\\python.exe`
- Original video: `../vid.avi`, 640 x 480, 29.609362 FPS, 1368 frames; use MSMF decoder.
- Stage 2 first-frame initialization: `outputs/stage2/first_frame_labels.npy`.
- Stage 3 full CPU label maps: `outputs/stage3/label_maps/`, preserve unchanged.
- Stage 3.1 benchmark outputs: `benchmarks150_20261201/`; inspect actual location/CLI and reuse implementation.
- Stage 4 raw observations: `outputs/stage4/rgb_observations.csv.gz`; review report, summary, plots, and track summary.
- 63 regression tests pass; no need to reinstall or upgrade dependencies.
- Never open or use the original ground_truth.txt for this experiment. No face detection, landmarks, skin thresholds, manual ROI extraction, or pretrained models.

## Why this experiment is needed
Stage 3.1 CUDA baseline optical flow computation took 12.46 s versus 43.90 s on CPU for 150 frames; total pipeline FPS was only 0.86. Periodic propagation variants produced 6,824–7,756 new IDs on CUDA versus 1,311 for every-frame SLIC. Many were tiny invalid-hole components (under 25 pixels).
Stage 4 extraction passed: 204,781 RGB observations, 12,270 IDs, 1368 frames, 9.397 extraction FPS. However, long-lived subject regions show substantial changing support. The reviewed forehead ID 68 had 174 relative area jumps >25%; ID 80 had 107 and six RGB steps >10 intensity levels. Background tracks can be stable and dominate lifetime metrics. These IDs are retrospective diagnostics only; do not hardcode them or optimize specifically for them. Stage 3 maps lack pixel-level validity masks. Existing full-region RGB means cannot isolate reliable support retrospectively.

## Implementation plan (small, testable changes)
1. Inspect the existing Stage 3.1 propagation code and locate where invalid holes become new persistent IDs, how connected components are handled, and how refresh/association decisions are made. Briefly record the root cause, with actual code references.
2. Preserve the CUDA every-frame SLIC baseline as a control. Add a separately selectable experimental variant (e.g. propagation_repair). Keep old CLIs and outputs functional. Do not change existing gates silently.
3. Reuse bidirectional CUDA Farneback, explicitly disable CPU fallback, and keep frames at native resolution. Compute current-to-previous motion-compensated support using integer label indexing and forward/backward consistency. Do not interpolate integer IDs. Track only consecutive observations; never reuse retired IDs.
4. Separate the spatial partition from signal-valid support. Maintain a full partition for visualization and region membership, and a separate boolean per-pixel correspondence/support mask. If using additional conservative appearance or boundary checks, keep their masks and thresholds explicit. A valid mask is a heuristic, not a proof of same tissue. At births, initial frames, and uncertain/occluded areas record correspondence as unavailable/invalid as appropriate. Do not silently treat repaired pixels as valid evidence.
5. On non-refresh frames, propagate connected existing labels; identify holes, including tiny disconnected components. For small holes only (provisional <25 pixels, configurable), test local partition repair by assigning pixels to adjacent regions only with conservative boundary/appearance compatibility and connectivity. Use original-frame color information, not pulse/HR. Deterministic tie handling; ambiguous or incompatible holes remain explicitly unknown for correspondence and must be handled separately in the full spatial partition. Never attach a hole to an unrelated identity for the sake of retention. If no compatible assignment exists, use a clearly marked unresolved/new spatial component; do not claim inherited tissue. Prevent hole filling from generating a flood of persistent valid tracks; distinguish spatial-only IDs from temporal signal eligibility. Keep all maps and semantics well documented; do not change the baseline schema silently.
6. Handle disconnected propagated pieces conservatively (at most one connected component inherits a predecessor ID; other components require distinct spatial identity or invalid status). Revalidate connectivity, coverage, no ID duplication/reuse, and lifecycle consistency. For substantial area/shape change, poor flow support, appearance mismatch, or occlusion, mark unreliable observations and trigger adaptive spatial refresh if needed. Do not hold a region fixed artificially just to extend its lifetime. Reuse existing periodic/adaptive refinement, initially testing interval 5 only, and keep the anchor/drift safeguards. If repair cannot be implemented soundly with existing architecture, report that blocker and preserve the baseline.
7. For benchmark diagnostics only, compute per-region full RGB means and conservative supported-pixel RGB means from original BGR pixels in explicit RGB order. Save supported count/fraction; below a provisional minimum (e.g. 60% support and 100 pixels, both configurable), mark the supported mean ineligible rather than fill it. Preserve raw full-region values. Do not smooth RGB, run POS/CHROM, select pulse regions, or treat low RGB variation as physiological success. Track changes in mask membership/coverage as well: a varying support mask can itself introduce RGB artifacts. These benchmark traces are separate from the validated Stage 4 artifacts.

## Synthetic tests FIRST
Add tests for known translation, stationary image, small invalid boundary holes, larger disoccluded areas, ambiguous adjacent labels, split/disappearance, connectivity and large integer IDs. Ensure repaired pixels do not become signal-valid simply by assigning spatial labels. Include a small synthetic moving textured region with a known subtle RGB modulation and demonstrate whether raw versus supported means preserve the modulation (without pulse extraction). Check that support masks, observations and metadata save/reload exactly. Run all existing regressions; no real-data reruns required for those tests.

## Controlled short benchmarks ONLY
- First smoke test on 30 frames. Then benchmark exactly two configurations on frames 0–149: CUDA every-frame SLIC baseline and CUDA propagation with interval 5 plus repair. Reuse the prior matching baseline result/artifacts if sufficient for every comparison metric; otherwise rerun only the necessary matched control. Do not repeat the entire eight-configuration sweep. Use four CPU threads, minimal diagnostics, same source frames/initialization and same relevant gates. Record any difference in implementation or measurement protocol.
- Only if the repaired variant shows worthwhile stability improvement on the prefix, compare the two on a second matched 150-frame segment around frames 700–849 (motion episodes seen in Stage 3). Independently initialize both at the same first frame with the same SLIC partition and explicitly record that lifetimes are segment-local. Decode sequentially if necessary; do not silently assume random seeking is exact. Do not reuse frame-0 labels at frame 700. No full-video run, no broad hyperparameter sweep. If the prefix is poor, stop and report why.
- Report synchronized CUDA flow time, pipeline/validation time, FPS, peak sampled VRAM and no-fallback evidence. Use the RTX 3050 with existing environment; do not add heavy GPU dependencies or allocate large whole-video arrays. Distinguish sampled whole-device telemetry from process-exclusive memory.

## Metrics and decision
For matched segments, compare:
- All-ID birth/retirement counts and tiny-hole births, active region count and size distribution, mean/median lifetime and right censoring.
- Relative area jumps >25%, centroid displacement, motion-compensated centroid residual if available, RGB steps >10 levels (raw full means and supported means separately), region boundary/shape changes.
- All-pixel spatial coverage versus valid correspondence/support coverage, eligible supported observation count, accepted-only IoU plus failure counts, confidence availability.
- Number/coverage of tracks spanning 1.6 seconds and other durations actually observable in the clip. Do not claim 20-second stability from five-second clips.
- Inspect comparable image locations on subject and background at multiple times. Manual observations are diagnostics only, not algorithm inputs or parameter tuning. Do not assume equal numeric IDs across variants are the same region; use matched initial overlap or explicit documented spatial correspondence. Report cases where high IoU or persistent IDs mask drift or changing support.
- Measure changes in support coverage and membership so that falsely improved stability from rejecting most pixels is visible. No accuracy/physiological claims from tracking metrics alone.

Engineering objectives (not automatic pass criteria): substantially fewer tiny-hole births than unmodified periodic propagation, reduced support-change artifacts, no major loss of usable support/coverage, and reasonable runtime compared with the CUDA every-frame baseline. A faster variant with worse subject correspondence or hidden invalidity is not an improvement. Report tradeoffs rather than forcing a successful result. If evidence is insufficient, recommend retaining the baseline and state which issue remains. If successful, propose a later, separately approved longer validation (at least 20 seconds) before full-video adoption. Do not run it now.

## Outputs
Write all new artifacts in `outputs/stage3_2/` (or a fresh dated subdirectory), including:
- `stage3_2_verification_report.md`: exact code changes, commands, tests, measured comparisons, visual observations, limitations, recommendation.
- `stage3_2_benchmark.csv` and `stage3_2_summary.json`.
- Sample overlays distinguishing original region boundaries, valid support, invalid holes, and repaired spatial-only areas.
- Fragmentation, area/centroid/support stability and diagnostic RGB comparison plots.
- Numeric label/validity maps and metadata required to reproduce results, with documented schema and hashes.
- Prior artifact preservation evidence and actual test log.

Do not overwrite Stage 3/3.1 or Stage 4 results. No ground-truth access, POS, CHROM, pulsatility, fusion or HR. Stop after the short benchmark and report. Do not launch a longer or full-video run without my approval. Future Stage 5 will compare POS and CHROM independently using the same eligible RGB traces.
