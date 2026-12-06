# Stage 4 — Per-superpixel RGB extraction and tracking suitability diagnosis

## Context and scope

Implement ONLY Stage 4 in the existing project at `C:/CODING/rppg_btp/Temporal_Superpixel_rPPG`. The goal is to obtain raw RGB time series that can later be reused independently by POS and CHROM, and determine whether the existing temporal tracks are adequate for controlled downstream experiments.

Stage 3 processed all 1,368 frames of the 640×480 source at 29.609362 FPS. Stage 3.1 confirmed CUDA Farneback acceleration, but periodic propagation increased fragmentation on the 150-frame prefix. Keep the CUDA every-frame SLIC implementation as the provisional choice for future tracking runs. The existing complete Stage 3 CPU baseline is sufficient for this diagnostic; do NOT rerun optical flow, SLIC, or tracking in this stage. Do not combine the 150-frame benchmark maps with full-video maps. Do not modify any prior artifacts or the original dataset. Do not open or use ground_truth.txt.

## Inputs and environment

- Original video: `../vid.avi` from the project root (MSMF decoder; verify actual paths).
- Existing full-video `outputs/stage3/label_maps/manifest.json` and NPZ chunks, using `src.label_storage.iter_label_maps`.
- Existing `outputs/stage3/region_tracking_metadata.csv`, `track_lifetimes.csv`, and relevant video-only provenance fields.
- Use the working `.venv-cuda` or original `.venv` if compatible with the existing readers. RGB reductions are CPU NumPy work; no GPU setup, installations, or environment changes are needed. Report the actual interpreter.
- Confirm exact existing APIs, filenames and column definitions before coding. Do not invent fields.

## Implementation

1. Add a separate Stage 4 CLI and modular RGB extraction code. Stream the original full-resolution BGR frames and persisted persistent-ID maps in lockstep. Validate frame indices, timestamps, dimensions, input hash, map provenance, and region areas. Stop clearly on a mismatch, early EOF, or extra frames/maps. Do not load the complete video into RAM. Reuse existing validated readers.
2. Calculate the spatial mean R, G and B of each persistent region using original decoded pixels (0–255). Use vectorized reductions with compact observed IDs, e.g. `np.unique` and `np.bincount`, and float64 accumulation. Explicitly map OpenCV BGR channels to RGB. Never use the coloured segmentation overlay or visualization MP4 as input. Do not blur, resize, normalize, detrend, filter or apply skin colour thresholds.
3. Preserve every observed region's raw means, ID, frame index, decoder and nominal timestamps, area, and available tracking confidence/motion/overlap metadata. Distinguish initial/birth observations from inherited observations and unavailable confidence from zero confidence. A valid spatial mean is not proof of correct tissue correspondence. Keep observation validity separate from correspondence reliability. If the original Stage 3 maps lack per-pixel validity masks, explicitly document this; do not manufacture masks from region confidence. If actual matching pixel masks are present, optionally report masked means separately, keeping full-region raw means intact. Never fill missing samples with zeros or join retired IDs.
4. Export a compact reusable long-format RGB observation table (CSV.gz or NPZ with documented schema, types and units), a track summary table, and a small JSON manifest with provenance, hashes, parameters and timing. Provide an iterator or loader for Stage 5 so POS and CHROM can consume exactly the same data without decoding the video again. Preserve all raw observations even for short tracks.
5. Quantify track availability by consecutive duration and reliability: 1.6, 5, 10, and 20 second windows, using timestamps and inclusive span rules explicitly documented. Report per-window counts for 20-second windows starting 0, 10, 20 seconds; calculate coverage and confidence distributions for long tracks. Distinguish structural eligibility from physiological usefulness; 1.6 seconds is a useful short POS processing-window diagnostic, not sufficient for robust heart-rate estimation. Do not select regions using the ground truth. Include raw RGB plots of a fixed, transparently selected sample of tracks spanning short and long lifetimes, including different confidence levels. Plot area, centroid movement and confidence alongside RGB where practical. Provide corresponding region overlays at a few times (e.g. start, middle and end of selected long tracks), and note qualitatively whether stable tracks are predominantly background or on the subject. This visual review is diagnostic only, not an automated ROI selection input. Do not claim identity correctness from lifetime or stable means alone.
6. Provide a Stage 4 suitability report: coverage and lifetimes, abrupt area/RGB changes, known limitations of label association, and whether enough plausible stable subject regions exist for controlled POS/CHROM experiments. If subject regions are scarce or their traces are clearly contaminated by region changes, flag the need for a targeted Stage 3.2 hole-repair/stability experiment. Do not force a pass or start Stage 5.

## Testing and runtime

- Unit-test RGB channel order and means using known synthetic arrays; noncontiguous/large IDs; area counts; absent IDs; alignment failures; unchanged input pixels; validity/confidence handling; and storage reload equality.
- Run existing regression tests and new tests. Run a small 30-frame smoke test in a separate output directory, then one complete extraction if successful. The full extraction should reuse maps and avoid the previous tracking cost. Measure actual wall time and per-phase costs. Avoid dense per-pixel diagnostic logs, repeated full decoding or repeated full-run audits; perform targeted independent spot checks against original pixels and labels.
- Save new outputs under `outputs/stage4/`, including `rgb_observations.csv.gz` or `rgb_observations.npz`, `track_rgb_summary.csv`, `stage4_summary.json`, `stage4_verification_report.md`, raw RGB plots and representative track overlays. Keep previous outputs unchanged; record actual output paths and input integrity.

## Acceptance and stopping point

- Every full-video frame and every stored spatial region is accounted for; counts reconcile against Stage 3 (expected 1,368 frames, 204,781 observations, 12,270 distinct IDs, subject to verification of the actual selected artifact).
- Original RGB means and timestamps are recoverable without tracking reruns. No ground truth, face detection, landmarks, explicit skin thresholds, POS, CHROM, pulse scoring, filtering, signal fusion or HR estimation in this stage.
- Report errors, unsuitable tracks, unavailable metadata, and unresolved physiological/reference timing limitations. Structural success does not imply research validity.
- Stop after Stage 4 and provide the verification report, summary JSON, plots and exact commands for review. Do not implement Stage 5A or 5B until requested.
