# Stage 2 Verification Report

## Scope and execution

Only whole-frame spatial SLIC initialization and independent sampled-frame tests were performed. Stage 3 was not implemented. Ground truth was not an input, read, or used for tuning.

Video: `C:\CODING\rppg_btp\vid.avi`. Output directory: `C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage2`.

Resolution: 640 x 480; backend: MSMF; first index: 0; timestamp: 0.000000000 s.

Command (from the project directory):

```powershell
..\.venv\Scripts\python.exe stage2.py --video '..\vid.avi' --video-backend msmf --output-dir 'outputs\stage2'
```

Environment: `{"python": "3.13.13", "opencv_runtime": "5.1.0", "numpy": "2.5.5", "matplotlib": "3.11.2"}`.

## Algorithm and parameters

`{"algorithm": "cv2.ximgproc.SLIC", "algorithm_enum": 100, "input_colour_space": "OpenCV uint8 CIELAB (BGR2LAB once)", "target_count": 150, "region_size_pixels": 45, "compactness_ruler": 10.0, "iterations": 10, "min_element_size_percent": 25}`

The original uint8 BGR frame is converted once per segmentation to OpenCV uint8 CIELAB: L* scaled from 0..100 to 0..255; a*/b* stored with a 128 offset. No blur or enhancement is applied. The algorithm is explicitly cv2.ximgproc.SLIC, rather than default SLICO. iterate() precedes enforceLabelConnectivity(min_element_size=25 by default), which uses a percentage, not pixels. Any remaining disconnected labels are explicitly split into separate 4-connected components. IDs are made contiguous without merging unrelated components. Target counts are approximate.

The provisional default target is 150, an experimental starting point rather than a physiological optimum.

## First-frame four-count parameter study

All settings use the same original first frame and fixed compactness, iterations and connectivity percentage. A study entry is reused for default first-frame initialization when its target matches the CLI default.

| Target | Region size (px) | Actual | Area min / median / mean / max (px) | Coverage | Disconnected before / after split | SLIC / total (s) |
| --- | --- | --- | --- | --- | --- | --- |
| 100 | 55 | 103 | 723 / 3140.0 / 2982.524 / 5279 | 100.0% | 0 / 0 | 0.373477 / 0.681506 |
| 150 | 45 | 149 | 522 / 2151.0 / 2061.745 / 3343 | 100.0% | 0 / 0 | 0.214490 / 0.412465 |
| 250 | 35 | 241 | 305 / 1318.0 / 1274.689 / 2044 | 100.0% | 0 / 0 | 0.200901 / 0.432813 |
| 400 | 28 | 375 | 211 / 838.0 / 819.200 / 1815 | 100.0% | 0 / 0 | 0.214856 / 0.469837 |

Timing definition: perf_counter wall time; SLIC includes BGR2LAB, construction, iterate, enforce and getLabels/count; total adds explicit component handling, region metadata and validation; excludes video decoding, visualization and disk I/O. Single measured runs, without warm-up or repeats; first-call initialization and system load may affect timings.

## Initialization-label verification

Shape/dtype: `[480, 640]` / `int32`. Unique local IDs: 0..148. Valid pixels: 307200; area sum: 307200; coverage: 100.0%; disconnected labels: 0.

Full validation: `{"passed": true, "shape": [480, 640], "dtype": "int32", "valid_pixel_count": 307200, "assigned_pixel_percentage": 100.0, "unique_label_count": 149, "nonnegative": true, "contiguous_zero_based_ids": true, "every_label_present": true, "disconnected_label_count": 0, "area_sum_pixels": 307200, "region_metadata_consistent": true, "adjacency_symmetric_no_self_edges": true, "adjacency_matches_shared_4_boundaries": true, "undirected_adjacency_edge_count": 398, "region_area_pixels": {"minimum": 522, "median": 2151.0, "mean": 2061.7449664429532, "maximum": 3343}}`

Explicit connectivity handling split 0 disconnected input label(s), adding 0 local region(s). The OpenCV-to-local mapping is stored in the JSON.

Saved .npy reload is pixel-exact: **True**. Saved original-frame PNG reload is pixel-exact: **True**.

Region metadata contains area (pixels), centroid (x=column, y=row, zero-based pixel coordinates), bounding box [xmin,xmax) x [ymin,ymax), mean RGB in original 0..255 intensity units, and sorted 4-boundary neighbour IDs. RGB means come from the unchanged original BGR pixels. Adjacency is symmetric and excludes self-neighbours. No mean Lab measurements are exported. The colour-map PNG uses deterministic cosmetic colours and is not the label map.

## Independent representative-frame segmentations

Repeated label numbers are local to each image; they do not represent temporal correspondences. Only the first-frame .npy/CSV/adjacency are initialization artifacts for Stage 3.

| Frame index | Timestamp (s) | Actual regions | Area sum | Coverage | Disconnected | SLIC / total (s) |
| --- | --- | --- | --- | --- | --- | --- |
| 0 | 0.000000000 | 149 | 307200 | 100.0% | 0 | 0.214490 / 0.412465 |
| 341 | 11.516627700 | 150 | 307200 | 100.0% | 0 | 0.231220 / 0.444322 |
| 683 | 23.067028600 | 149 | 307200 | 100.0% | 0 | 0.384689 / 0.623965 |
| 1025 | 34.617429400 | 147 | 307200 | 100.0% | 0 | 0.554874 / 0.847715 |
| 1367 | 46.167830300 | 151 | 307200 | 100.0% | 0 | 0.307215 / 0.545272 |

Video timestamps are decoder-reported CAP_PROP_POS_MSEC when valid, with nominal index/FPS recorded separately. They do not prove actual acquisition timing or reference synchronization. No clock correction was attempted.

## Input integrity and Stage 1 preservation

Video SHA256 before/after: `cbe1743bed513aa31c5177f73101dbee223beafa08255e406a44634d95a08a14` / `cbe1743bed513aa31c5177f73101dbee223beafa08255e406a44634d95a08a14`. Matches available Stage 1 video baseline: `True`.

Stage 1 output manifest unchanged: `True`. Original video and reference files were not written. The original reference file is not opened by Stage 2.

## Output files

```text
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage2\first_frame.png
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage2\first_frame_boundaries.png
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage2\first_frame_regions.png
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage2\first_frame_ids.png
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage2\first_frame_labels.npy
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage2\first_frame_regions.csv
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage2\first_frame_adjacency.json
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage2\segmentation_comparison.png
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage2\parameter_study.csv
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage2\stage2_summary.json
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage2\stage2_verification_report.md
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage2\samples\frame_0000_boundaries.png
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage2\samples\frame_0341_boundaries.png
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage2\samples\frame_0683_boundaries.png
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage2\samples\frame_1025_boundaries.png
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage2\samples\frame_1367_boundaries.png
```

## Tests, visual review and limitations

This executable report records the runtime checks above. Separate unittest regression results, independent overlay checks, and visual observations are recorded in the post-execution review below when available. Whole-frame regions intentionally include background, clothing and other scene content. No face detection, landmarks, skin segmentation, cropping, resizing, normalization, filtering, temporal tracking, optical flow, RGB time series, pulse extraction, HR estimation, or ground-truth-driven tuning was performed. The earlier FFmpeg failure remains outside scope; the working MSMF backend is reused. Spatial validity does not establish temporal stability or physiological usefulness.

The first-frame label map and spatial region metadata pass the implemented initialization checks. Stage 3 must validate tracking separately. Stage 2 does not claim persistent IDs or physiological quality.

## Post-execution technical review — 30 November 2026

### Exact implementation files created or modified

Created:

```text
C:/CODING/rppg_btp/Temporal_Superpixel_rPPG/stage2.py
C:/CODING/rppg_btp/Temporal_Superpixel_rPPG/src/superpixel_segmentation.py
C:/CODING/rppg_btp/Temporal_Superpixel_rPPG/tests/test_superpixel_segmentation.py
```

Modified:

```text
C:/CODING/rppg_btp/Temporal_Superpixel_rPPG/src/video_loader.py
C:/CODING/rppg_btp/Temporal_Superpixel_rPPG/src/__init__.py
C:/CODING/rppg_btp/Temporal_Superpixel_rPPG/README.md
```

`video_loader.py` adds `sampled_video_frames()` using the existing `_open_video()` backend selection; existing Stage 1 functions were not changed. `src/__init__.py` updates its package description. The README now documents both stages, exact execution commands, parameters, units, measured results, output conventions and limitations. `main.py`, `ground_truth_loader.py`, Stage 1 tests, dependency pins and Stage 1 outputs were not changed. The sixteen Stage 2 artifacts are listed in the output section above. No original input file was modified.

The existing executable is `C:/CODING/rppg_btp/.venv/Scripts/python.exe`. Installed direct dependencies remain `opencv-contrib-python==5.1.0.95`, `numpy==2.5.5`, and `matplotlib==3.11.2`; OpenCV runtime reports `5.1.0`. No dependency installation or upgrade was performed.

### Regression and new tests

From the project directory, the following completed successfully:

```powershell
..\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

**19 tests passed: all 7 existing Stage 1 tests plus 12 new Stage 2 tests.** The final unittest run reported `Ran 19 tests in 3.543s`, `OK`, exit status 0. The new test methods cover:

- Synthetic colour blocks, uniform input, complete coverage, int32 shape/type and unchanged source pixels.
- Independent area totals, centroid coordinates, exact bounding boxes and original-pixel RGB means.
- Contiguous IDs and symmetric adjacency based on shared edges, excluding diagonal-only contacts.
- A deliberately disconnected diagonal-label fixture; 4-connectivity splits two labels into four connected regions without merging original classes.
- ID remapping that preserves connected pixel memberships.
- Explicit rejection of disconnected output labels and invalid adjacency.
- Boundary overlays preserving non-boundary pixels; source arrays remain unchanged after drawing IDs.
- Repeatability for the installed API under an explicitly single-threaded synthetic test. This does not certify determinism across platforms or builds.
- Invalid frame shapes/dtypes and invalid parameter types/ranges, including nonfinite and complex compactness.
- A deliberately injected contrib API exception, confirming the error propagates without algorithm fallback.

The Stage 1 unreadable-video test intentionally opens an empty temporary AVI and emits an MSMF warning; it passes by catching the expected failure. The injected SLIC exception is also an expected test condition. There were no unresolved test failures or runtime errors on the actual video. The actual Stage 2 command above exited with status 0.

Additional checks, from the workspace root:

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe Temporal_Superpixel_rPPG\main.py --help
```

`pip check` reported `No broken requirements found`. The original Stage 1 help/arguments remain available. Its original seven tests all pass. A full Stage 1 dataset run was not repeated during Stage 2, preserving its saved outputs and avoiding opening the original reference data.

### Independent persisted-output audit

An independent audit was executed from a PowerShell here-string piped into `..\.venv\Scripts\python.exe -` in the project directory. It did not call the segmentation module's validators and did not open the original ground-truth file. It completed with exit status 0 and verified:

1. The persisted `.npy` is `(480,640)`, `int32`, with exactly IDs 0..148. The application's own save/reload check also confirmed exact label equality.
2. A separate Python flood traversal over all 307,200 pixels found exactly one 4-connected component for every one of the 149 labels.
3. All 149 CSV rows were checked against the persisted labels and fresh original video pixels: area, centroid, bounding box, mean RGB, and neighbour list. Their areas total 307,200.
4. Horizontal/vertical label transitions independently reconstructed exactly **398 undirected adjacency edges**, matching the JSON. All neighbour relations are symmetric, with no self-edges.
5. The saved original PNG matches a fresh MSMF first-frame decode and the existing Stage 1 `frame_01.png` pixel for pixel.
6. Direct label-transition analysis independently reconstructed the green boundary overlay exactly. The sampled frame-0000 boundary file also matches exactly.
7. The ID overlay was independently reconstructed from persisted CSV IDs and centroids using the documented font, centering and edge clipping. The persisted image matches exactly. This verifies drawing consistency, not label readability for every irregular region.
8. All **10 PNGs** passed Pillow structural verification. Nine standalone images are 640 x 480. The labelled four-panel comparison is 1536 x 1152, with the same frame and display scale in each panel.
9. The parameter-study CSV agrees with the measured actual counts 103, 149, 241 and 375. All five sample summaries report 307,200 assigned pixels and zero disconnected output labels.
10. The current hashes of all **10 Stage 1 output files**, including its verification report, still match the before/after manifest. The video SHA256 matches the Stage 1 baseline. The five requested sample indices and returned timestamps match Stage 1 metadata.

These audit results are also recorded under `independent_verification` in `stage2_summary.json`. They are evidence from this completed review, not promises about a future rerun. Rerunning the CLI regenerates its automatic JSON/report and does not automatically repeat this external audit or visual review.

### Visual observations (qualitative, not measured boundary accuracy)

The comparison, default ID map, cosmetic region map, and all five representative boundary images were inspected visually. Their paths are listed above; the main comparison is `outputs/stage2/segmentation_comparison.png` and the clean default overlay is `outputs/stage2/first_frame_boundaries.png`.

- All four settings visibly segment the entire scene, including the wall/background, subject and clothing. There is no face crop or excluded background area.
- Boundaries often follow strong scene colour/contrast transitions such as the subject silhouette, hair boundary and printed clothing. No annotated contour reference was available, so boundary adherence is not quantified.
- Target 100 produces visibly coarser regions and fewer subdivisions of detailed structures. This can under-segment fine detail relative to higher counts; it is not an observed physiological failure.
- Targets 250 and 400 subdivide smooth background and fine scene texture more densely. Target 400 visibly over-segments some visually uniform areas for a coarse representation, but no optimum is established for later tracking or rPPG.
- The provisional target 150 gives a moderate spatial partition. Several textured hair/clothing regions are jagged, elongated or branched rather than uniformly compact. Connectivity validity does not imply ideal shape or temporal stability.
- The ID overlay is crowded in some small/narrow regions and near borders. The clean boundary-only image remains available. For nonconvex regions a mathematical centroid can fall outside its region; the metadata retains the true area centroid rather than shifting it for aesthetics.
- The sampled images show similar broad scene partitions but differing region layouts/counts. This is expected for independent spatial runs. No visual or numeric correspondence across frames is asserted.
- No obvious image-writing failure, omitted scene area or channel swap was observed. This visual review does not validate physiological usefulness, tracking performance or all-frame segmentation robustness.

### Final readiness and remaining limitations

The first-frame label map, CSV spatial measurements and symmetric adjacency are internally consistent and **ready as initialization inputs for Stage 3 development**. There is no unresolved blocker for using these spatial artifacts. Stage 3 must still design and validate temporal identity propagation, handle irregular region shapes and motion, and preserve separation from evaluation references.

Target 150 remains a provisional setting, not an optimum. Runtime observations are single runs and exclude I/O as documented; cold-start effects and machine load limit comparisons. Only the specified five frames were segmented, not all 1,368. The first-frame default result is reused from its matching parameter-study call, so its repeated timing entry is not a separate benchmark.

The prior FFmpeg problem remains unresolved and was not retried; MSMF is the verified backend. Video timing may be nominal container timing, and Stage 1 reference synchronization remains unverified. Neither issue was silently corrected. The reference file was not read during segmentation, and no HR/PPG data influenced settings or region measurements.

**No face detection, facial landmarks, skin segmentation, cropping, resizing, filtering, temporal tracking, optical flow, RGB time series, pulse extraction, physiological scoring, fusion, heart-rate estimation or ground-truth-driven tuning was performed. Stage 2 is complete; Stage 3 has not been implemented or executed.**
