# Stage 3 — Temporal Superpixel Propagation and Persistent Region Tracking

## Objective and scope

Act as a computer vision engineer working on the existing unsupervised temporal-superpixel rPPG project. Implement **only Stage 3**. Build and test a practical motion-aware temporal-superpixel baseline using dense Farneback optical flow, propagated labels and overlap-based association with current-frame SLIC regions. This is not an exact implementation of IBIS. Persistent IDs are hypotheses of region correspondence, not proof of tracking the same tissue.

Do not implement RGB time series, CHROM, pulsatility, skin selection, signal fusion, heart rate or reference evaluation yet. Do not open the ground-truth file, use a face detector, landmarks, skin thresholds, deep learning, or crop/resize the video. Preserve original data and all Stage 1/2 output files.

## Existing verified project context

- Workspace root: `C:/CODING/rppg_btp/`
- Project: `C:/CODING/rppg_btp/Temporal_Superpixel_rPPG/`
- Video: `C:/CODING/rppg_btp/vid.avi`
- Python: `C:/CODING/rppg_btp/.venv/Scripts/python.exe`; reuse the existing environment and dependency pins. Do not unnecessarily install or upgrade anything.
- OpenCV runtime reported as 5.1.0 with ximgproc available. Reuse the working MSMF decoding path; do not switch to the previously failing FFmpeg path.
- Verified video: 640 x 480, 1,368 decoded frames, metadata FPS 29.609362, approximately 46.20 seconds. Decoder timeline is nominal-like; it does not establish acquisition timing. Ground-truth synchronization remains unverified and out of scope.
- Stage 2 uses explicit SLIC (not SLICO), OpenCV uint8 Lab conversion once, region size 45 px, ruler 10, 10 iterations, minimum connectivity element size 25 percent, and explicit 4-connectivity enforcement.
- The 150 target setting produced 149 initial regions, IDs 0–148, int32 label map (480,640), full coverage (307,200 pixels), no disconnected labels, and 398 adjacency edges. These are initialization checks, not tracking accuracy evidence.
- Initialization artifacts: `outputs/stage2/first_frame_labels.npy`, `first_frame.png`, `first_frame_regions.csv`, `first_frame_adjacency.json`, `stage2_summary.json`.
- Existing code: `src/video_loader.py`, `src/superpixel_segmentation.py`, `stage2.py`, existing tests. All 19 Stage 1/2 tests passed according to the report. Inspect the actual APIs before coding; do not assume function signatures.

## 1. Implementation strategy

Use current-frame SLIC partitions as spatial boundary refinement and use motion-compensated previous labels to associate regions. Recompute SLIC at each frame for this initial reproducible baseline. This is deliberately simpler than temporally seeded SLIC or IBIS and may cause boundary jitter and track fragmentation. Report those limitations. Do not equate independent SLIC label numbers with persistent IDs. Do not optimize prematurely or claim real-time performance.

Suggested files (adapt to existing project if appropriate):

```text
stage3.py
src/temporal_propagation.py
src/region_tracker.py
src/tracking_visualization.py
tests/test_temporal_tracking.py
outputs/stage3/
```

Reuse existing segmentation and video-loading utilities. Add a sequential frame iterator if necessary without breaking earlier APIs. Stream frames; do not retain the whole decoded video or all flow fields in RAM.

### 1A. Initialize frame zero

Decode frame zero with the existing backend. Verify its shape and pixel equality to the Stage 2 first-frame PNG. Load the exact Stage 2 default label map, verify its shape, dtype, coverage, connectivity and unique IDs. If the video or initialization differs, fail with a descriptive error instead of silently reusing unrelated labels. Set persistent IDs equal to initial local IDs 0–148 for this run. Set next ID to 149. Track creation frame, timestamp, age and status. Frame zero has no temporal match; mark its match metrics unavailable, not as measured perfect confidence.

### 1B. Estimate bidirectional motion

For each pair of consecutive frames, convert BGR to grayscale only for flow. Preserve original BGR frames for segmentation and future measurements.

Use `cv2.calcOpticalFlowFarneback` with configurable starting parameters: pyr_scale=0.5, levels=3, winsize=21, iterations=3, poly_n=5, poly_sigma=1.2, flags=0. Compute forward flow previous→current and backward flow current→previous. Record actual parameters and finite-value checks. Flow is measured in pixels per frame, not pixels per second.

For every current pixel q, use backward flow B(q) to find its previous coordinate p=q+B(q). Sample the previous persistent-label map by nearest-neighbour integer indexing (never bilinearly interpolate label IDs, and do not pass unsupported int32 maps into remap). Bounds-check coordinates before indexing. Invalid or out-of-bounds pixels receive -1 in the **temporary warped map only**.

Compute forward-backward consistency error `||B(q)+F(p)||` with interpolated forward flow at p. Exclude invalid/out-of-bounds/nonfinite samples and errors exceeding a configurable starting threshold of 1.5 pixels. Optionally record photometric residuals for diagnostics. Consistent flow is not proof of visibility: occlusion and low texture may still cause incorrect correspondences. Report flow reliability and limitations.

### 1C. Segment current frame and associate regions

Apply the exact Stage 2 SLIC settings to the current original frame. Keep its local labels separate from persistent IDs. Reuse its connectivity enforcement. Compute a contingency table of intersections between warped previous persistent IDs and current local regions using valid warped pixels only, preferably vectorized with compact index mappings. Avoid allocation based on the maximum persistent ID.

For each candidate pair with positive overlap, compute:

- intersection pixel count I;
- current region full area A_c;
- valid warped previous region area A_p;
- motion-compensated IoU = I/(A_c+A_p-I);
- current support fraction = I/A_c;
- previous support fraction = I/A_p;
- current region valid-flow coverage = count of all valid warped pixels in current region / A_c;
- mean/median forward-backward error and median motion magnitude where defined;
- optional coarse Lab appearance distance as a diagnostic or configurable rejection gate, not a skin threshold. Document units. Do not normalize original RGB pixels or use tiny colour changes to select pulse regions.

Use deterministic mutual-best matching by IoU with explicit tie handling and one-to-one assignment. Initial configurable gates: IoU >= 0.35, current support >= 0.50, previous support >= 0.50, valid-flow coverage >= 0.60; reject ambiguous matches if the top eligible IoU exceeds the second-best eligible candidate by less than 0.05 in either direction. If no second eligible candidate exists, the margin gate is not applicable. Define ties and threshold inclusivity in code and tests. These are provisional geometry-based heuristics, not optimized thresholds or calibrated probabilities. Store accepted/rejected match evidence. Do not force all regions to match.

For a matched region, assign the inherited persistent ID to the current connected SLIC partition. For an unmatched current region, allocate a fresh monotonically increasing ID. Retire unmatched previous IDs immediately in this baseline; do not reuse retired IDs or reconnect across gaps. Record candidate split/merge events where overlap structure supports them, but never give two current regions the same ID. In a split, at most one child inherits an ID if it passes the gates; other children receive fresh IDs. In a merge, at most one predecessor survives if it passes; retire other unmatched IDs. If ambiguous, start a new ID. Record parent/candidate links separately as diagnostics, not as continuous time series. Do not call an unmatched birth proven newly visible skin.

### 1D. Track validity and confidence

Save each frame's persistent ID map as int32, shape (480,640), all pixels assigned nonnegative IDs. IDs need not be contiguous after frame zero. Every active ID must correspond to exactly one connected current region; area sum must equal 307,200. Use local labels and an ID lookup for efficient remapping.

Store one metadata row per frame and active region: frame index, decoder timestamp, nominal timestamp, local ID, persistent ID, birth frame, consecutive age in frames, area, centroid x/y, bounding box, predecessor ID (if matched), match status, IoU, current/previous support fractions, valid-flow coverage, motion magnitude, forward-backward error, and heuristic tracking confidence. Define confidence explicitly (e.g. IoU times current support times valid-flow coverage for accepted matches); keep unavailable values NaN/blank with documented conventions. Birth frames have no inherited match; they are valid spatial observations but do not establish temporal continuity. Store separate spatial validity and temporal-match validity fields. Confidence is not a physiological quality score.

Store a track-lifecycle table: persistent ID, birth frame, last observed frame, observed consecutive length, retirement status/reason (including end-of-video censoring), and aggregate matching metrics. No filling gaps or joining unrelated identities. No RGB trace extraction in Stage 3. Stage 4 will use original pixels, maps and metadata.

## 2. Run incrementally within Stage 3

1. Implement and test flow direction, warping, overlap and lifecycle logic on synthetic data before real video tracking.
2. Run on the first 150 consecutive frames (about five seconds) with debug output. Inspect fixed-ID overlays and track statistics. If structural invariants fail, fix code before a full run. If churn is high, diagnose it and record any geometry-only configuration experiments. Do not tune against reference HR or PPG.
3. Run the complete 1,368-frame video with the documented chosen configuration. If computational constraints prevent completion, report the exact processed frame range, error and limitations. Do not claim a complete run from a short clip. Keep debug results in a separate folder.
4. Do not silently skip failed video reads. Check decoded count, shape, timestamps and ordering against Stage 1. Preserve raw decoder timestamps and nominal timestamps; no reference timing correction.

Example CLI from the project directory (adapt arguments if needed, document actual command):

```powershell
..\.venv\Scripts\python.exe stage3.py --video '..\vid.avi' --video-backend msmf --init-labels outputs/stage2/first_frame_labels.npy --output-dir outputs/stage3/debug --max-frames 150
..\.venv\Scripts\python.exe stage3.py --video '..\vid.avi' --video-backend msmf --init-labels outputs/stage2/first_frame_labels.npy --output-dir outputs/stage3
..\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## 3. Required outputs

Save in `outputs/stage3/`:

- `label_maps/`: lossless chunked compressed NPZ (e.g. 50 frames per chunk), with int32 persistent maps and exact frame indices. Include an index manifest mapping frame ranges to filenames, shapes, dtypes and timestamps. Supply a simple iterator to reload maps for Stage 4. Do not encode labels in lossy video or uint8 images. Uncompressed maps for this dataset would occupy about 1.68 GB, so check disk space, write incrementally and record actual storage size.
- `frame_tracking_metrics.csv`: per-frame active count, inherited count, births, retirements, valid-flow fraction, accepted overlap metrics, motion and runtime.
- `region_tracking_metadata.csv`: per-region observations as specified above.
- `track_lifetimes.csv`: lifecycle summaries and track age/length in frames and elapsed nominal/decoder seconds.
- `tracking_events.csv`: births, retirements, and potential split/merge or ambiguity events with reasons.
- `temporal_superpixels.mp4` (or documented supported AVI fallback): fixed persistent-ID colours, boundaries and optional IDs, frame index, timestamp and tracking counts. Same persistent ID always receives the same cosmetic colour; use the original frame as background, not a colour image as the data map. Check VideoWriter opened successfully and verify decoded output length; no hidden frame dropping.
- `samples/`: clean boundary and fixed-ID overlays for indices 0, 1, 2, 30, 149, 341, 683, 1025, 1367 if available. Include adjacent frame triplets for at least two motion episodes.
- `tracking_statistics.png`: active regions, births/retirements and retention vs time, accepted IoU distribution, valid-flow coverage, track length distribution.
- `track_persistence.png`: timeline for a representative subset of IDs; distinguish selection of illustrative long-lived tracks from aggregate performance. Report all-region statistics.
- `stage3_summary.json`, `stage3_verification_report.md`: configurations, actual measured results, source/output integrity, tests, and limitations.

## 4. Validation and acceptance tests

Use deterministic tests with known synthetic masks/flow where possible, plus an end-to-end translated textured video. Include:

- Identity warp and known integer translation (correct direction, nearest-neighbour labels, border holes and out-of-bounds handling).
- Large persistent IDs (above 65,535) retained exactly through propagation and persistence; no float interpolation of IDs.
- Forward-backward consistency rejection and invalid-flow handling.
- Identical stationary labels preserve identities with correct overlap; permuted current local labels still recover correct persistent IDs.
- Known translation of masks: accepted matches recover expected identities; distinguish exact injected flow tests from actual estimated Farneback tests.
- Appearance/disappearance, split, merge, ambiguous tie and insufficient-overlap fixtures: no duplicated persistent IDs, no reuse, no fabricated continuity.
- Full map coverage, 4-connectivity, int32 dtype, metadata consistency, age increments, retired ID never reappears, frame zero exact initialization, track lengths consistent with observation table.
- Saved/reloaded label chunks pixel-exact, frame index coverage complete, metadata rows consistent with maps; video visualization is not the numeric ground truth.
- Source frames not modified; existing 19 tests still pass.

## 5. Quantitative real-video tracking review

Report:

- Number of processed frames and timestamps; full-run status.
- Active regions per frame (min/mean/max), total distinct IDs, number born/retired, and number of initial IDs still active at final frame.
- Retention per transition = accepted inherited IDs / previous active IDs; also inherited fraction of current regions. Exclude frame zero from transition denominators.
- Mean/median/percentiles of accepted IoU, current and previous support, flow-valid coverage, and motion. State denominators and include failed-match counts so good accepted-only IoU cannot hide high churn.
- Lifetime distribution over all IDs; median and maximum consecutive observations; number and percentage of tracks lasting at least 5, 10, and 20 seconds (using timestamp span, distinguish nominal timeline). Also report count of tracks covering each candidate 20-second window with 50% overlap and fraction of pixels in long-lived tracks over time. End-of-video tracks are censored; do not treat observed duration as known eventual lifespan.
- Number of frames with no inherited IDs; ambiguous/split/merge events and examples. Compare fixed-ID overlay in adjacent frames and across longer intervals; note drift, jitter, occlusion errors and ID switches if visually apparent. Do not infer true ID-switch rate or tracking accuracy on real video without annotations.
- Runtime separately for decoding, flow, segmentation, association, storage/visualization, and total; processing FPS and actual output storage size. No real-time claim unless measured.
- Optional diagnostic ablation on the same short clip: overlap matching with zero flow vs estimated flow, using otherwise identical gates and initial maps. Compare retention and IoU, but acknowledge these are proxy metrics, not true tissue identity accuracy.

Stage 3 structural success requires full coverage and connectivity, correct lifecycle and lossless persisted maps, successful tests, and explicit video-only input. Research readiness for Stage 4 also depends on sufficiently long and reliable tracks. If there are very few tracks covering 20-second windows, high churn or obvious drift, report that Stage 3 needs refinement before Stage 4 rather than relaxing gates simply to manufacture long tracks. Do not claim that stable IDs alone imply valid rPPG. No physiological validation is possible in this stage.

## 6. Final verification report

Save and display `outputs/stage3/stage3_verification_report.md` with all actual metrics above, exact commands, files changed, dependencies, all test results, sample paths, visual findings, known failures, unresolved assumptions, and readiness assessment. Document any deviations from this specification and any geometry-only threshold changes. Verify Stage 1/2 outputs and the input video hash remain unchanged (Stage 1/2 baseline video SHA256: `cbe1743bed513aa31c5177f73101dbee223beafa08255e406a44634d95a08a14`). Do not open the ground-truth file even for hashing. Preserve previous artifacts. Update README for Stage 3 without changing earlier behavior.

**Stop after Stage 3. Do not implement Stage 4 until explicitly requested.**
