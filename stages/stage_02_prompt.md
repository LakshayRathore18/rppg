# Stage 2 — Whole-frame SLIC superpixel segmentation

## Context and scope

We are building an unsupervised temporal-superpixel rPPG system incrementally. Stage 1 is complete according to the verification report; seven tests passed. Implement **only Stage 2**. Do not implement temporal propagation, optical flow, RGB time series, CHROM, pulsatility scoring, signal fusion, heart-rate estimation or ground-truth evaluation yet.

Inspect the current workspace before editing. Preserve the Stage 1 implementation, outputs, CLI behavior and original input files. Reuse the existing video loader and working MSMF backend on Windows. Do not reinstall or upgrade working dependencies unnecessarily.

Known workspace context (verify paths locally, do not hardcode them):

- Project: `C:/CODING/rppg_btp/Temporal_Superpixel_rPPG`
- Video: `C:/CODING/rppg_btp/vid.avi`
- Ground truth: `C:/CODING/rppg_btp/ground_truth.txt` (NOT an input to this stage)
- Existing Python environment: `C:/CODING/rppg_btp/.venv`
- Stage 1: 640 × 480, 29.609362 FPS, 1368 decoded frames, 3-channel uint8 BGR.
- Stage 1 verified MSMF decoding; FFmpeg failed previously. OpenCV contrib SLIC entry point was reported present but not yet tested.
- Ground-truth synchronization remains unverified. Do not attempt to fix it in Stage 2 and do not read ground truth during segmentation.

## Objective

Segment the entire first decoded video frame into compact, colour-homogeneous superpixels. Produce a valid integer label map and initial per-region metadata suitable for temporal tracking in Stage 3. Every pixel, including background, must belong to exactly one region. No face detector, facial landmarks, skin mask, face crop, predefined ROI or deep learning.

## 1. Implement the SLIC module

Create `src/superpixel_segmentation.py` with a reusable function accepting a decoded BGR frame and configurable target superpixel count, compactness and iterations. Use `cv2.ximgproc.createSuperpixelSLIC` with the explicit `cv2.ximgproc.SLIC` algorithm (not the default SLICO). Verify the API works in the installed OpenCV environment. Convert BGR to CIELAB once for segmentation, following the installed API's input requirements; preserve the original BGR pixels for visualization and future colour measurements.

Starting defaults (experimental, not tuned to ground truth):

- Target count: 150
- Region size: `max(2, round(sqrt(H * W / target_count)))`; at 640 × 480 this is approximately 45 pixels.
- Compactness (`ruler`): 10.0
- Iterations: 10
- Connectivity enforcement: 25% minimum element size (OpenCV parameter `min_element_size`, not a pixel count).
- Full original resolution; no crop or resizing.

Call `iterate()` and `enforceLabelConnectivity()` before retrieving labels. Target counts are approximate, so measure and report the actual counts. Do not force exactly 150 by arbitrary relabeling or merging. Validate parameters and frame inputs. If the contrib API fails, report the error rather than silently changing algorithms or dependencies.

## 2. Validate and store labels

Return a two-dimensional integer label array with shape `(480, 640)` for this video. Remap existing IDs to contiguous zero-based integers if necessary; never change pixel assignments merely to make IDs contiguous. Validate that all pixels are assigned, labels are nonnegative, every unique label is present, and each label occupies a single 4-connected component. If disconnected labels remain, report the problem and correct component labeling explicitly, with tests. Record the actual number of regions after connectivity handling.

For each initial region, compute:

- Unique local ID (initial ID for future Stage 3 tracking).
- Pixel area and centroid (x, y).
- Bounding box with documented coordinate convention.
- Mean colour in RGB order from unmodified original pixels; optionally mean LAB with documented scaling.
- Neighbouring region IDs using shared horizontal/vertical pixel boundaries, excluding self-neighbours. Ensure adjacency is symmetric.

This metadata is spatial only. Do not claim that IDs match across frames. Do not generate time series or assign pulsatility, physiological quality, or tracking confidence.

## 3. Run a small parameter study on the first frame

Run SLIC on the first original frame using target counts of 100, 150, 250 and 400, keeping other parameters fixed. Their approximate initial region sizes at 640 × 480 are 55, 45, 35 and 28 pixels. Record actual region count, minimum/median/mean/maximum region area, percentage of assigned pixels, disconnected-label count, and segmentation runtime (exclude disk I/O, record timing definition).

Use 150 as the provisional default, not an asserted optimum. Provide a visual comparison and comment on boundary adherence, region size and over/under-segmentation. Do not choose settings using heart rate or PPG. The most suitable setting for temporal tracking and rPPG will be validated in later stages.

## 4. Smoke-test representative frames

Use the existing Stage 1 frame indices 0, 341, 683, 1025 and 1367 (verify on actual data). Independently run the default SLIC configuration on each sampled frame to verify robustness. Preserve original frame indices and timestamps. Label these outputs clearly as independent spatial segmentations; repeated label numbers are NOT persistent region IDs. Use the first frame's map and metadata only as the initialization artifact for Stage 3. No need to process all 1368 frames yet. Avoid keeping all decoded frames in memory.

## 5. Output files

Save outputs under `outputs/stage2/`, leaving `outputs/stage1/` untouched:

```text
outputs/stage2/
    first_frame.png
    first_frame_boundaries.png
    first_frame_regions.png
    first_frame_ids.png
    first_frame_labels.npy
    first_frame_regions.csv
    first_frame_adjacency.json
    segmentation_comparison.png
    parameter_study.csv
    samples/
        frame_0000_boundaries.png
        frame_0341_boundaries.png
        frame_0683_boundaries.png
        frame_1025_boundaries.png
        frame_1367_boundaries.png
    stage2_summary.json
    stage2_verification_report.md
```

- Save original-size images and lossless integer labels (`.npy`). Do not use a coloured visualization as the label map. Visualizations should include an original-colour frame with boundaries, a region-colour map, and an ID overlay at centroids (IDs may be crowded; preserve a clean boundary-only image). Use correct BGR/RGB conversions for OpenCV and Matplotlib.
- Produce a labelled comparison figure for the four target counts, including the actual count. Use the same original frame and display scale for all four.
- The JSON should include input path, resolution, frame index/timestamp, backend, algorithm, parameters, actual label count, shape/dtype, validation results, sample statistics, runtimes and output paths. The CSV should describe all per-region metrics and document units.

## 6. Integration and tests

Create a separate Stage 2 CLI entry point, or extend the existing `main.py` with an explicit stage switch without breaking Stage 1. Keep Stage 2 independent of ground truth: it must run with the video alone. Document the exact working PowerShell command using the existing virtual environment and relative paths where possible.

Add `tests/test_superpixel_segmentation.py` using the existing unittest framework. Test synthetic colour blocks and a uniform image, label shape/type, complete coverage, connectivity, deterministic behavior where supported, contiguous IDs, area totals, centroid/bounding box bounds, correct RGB channel order, and symmetric adjacency. Test invalid inputs and parameters. Run the existing seven Stage 1 tests as regression checks, plus the new Stage 2 tests. Report failures and fix them before marking the stage complete.

Run the actual Stage 2 command on `vid.avi` using the verified working backend. Check that the first-frame `.npy` reloads exactly and that the sum of all region areas equals 307200 pixels for this video. Independently check generated boundary and ID overlays against the original frame. Verify the original video is unchanged (compare hash with Stage 1 baseline if available). Do not read or alter the reference data for segmentation.

## 7. Verification report to share with another AI

Write `outputs/stage2/stage2_verification_report.md` and print a concise summary in the coding agent chat. Include actual measured results, not hypothetical values:

1. Exact files created or modified, commands run, environment and backend.
2. Algorithm and input colour space, parameters and connectivity procedure.
3. Actual counts and area/runtimes for each of the four target settings.
4. First-frame label shape/dtype, valid pixel count, unique labels, coverage, disconnected labels, area sum, adjacency checks and saved label reload result.
5. Representative frame segmentation results, with frame indices and timing.
6. Visual observations (distinguish from measured metrics), any visible failures and screenshots/paths.
7. New and regression test results, warnings, runtime errors, limitations and input integrity checks.
8. Explicit confirmation that no face detection, skin segmentation, cropping, temporal tracking, pulse extraction or ground-truth-driven tuning was performed.
9. Whether the first-frame label map and region metadata are ready for Stage 3, and any blockers.

## Acceptance criteria

- Actual first-frame SLIC runs successfully at full resolution and covers every pixel.
- Initial IDs and metadata are internally consistent; all labels are connected and adjacency is valid.
- Four-count comparison and five representative-frame boundary images are saved.
- First-frame label map and region metadata are usable as inputs to temporal tracking.
- Stage 1 still works and tests pass; actual new tests pass.
- No fabricated results. Report any unresolved errors explicitly.

Stop after Stage 2. Do not proceed to Stage 3 until I explicitly request it.
