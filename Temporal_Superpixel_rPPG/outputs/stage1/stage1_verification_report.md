# Stage 1 Verification Report

**Verification date:** 30 November 2026 (Asia/Calcutta).  
**Project:** `C:/CODING/rppg_btp/Temporal_Superpixel_rPPG`  
**Scope:** video loading, reference-data inspection, timing diagnostics, and output verification. Stage 2 was not implemented or executed.

This report is based on inspection of the current Python source, a fresh execution on the supplied original files, an independent full-video decode, independent reference statistics, the generated JSON, and all eight output PNGs. Application source code was not changed for this review. The fresh run regenerated the nine inspection outputs; this report is an additional output. Numerical values below are measured or computed from those files; displayed decimals may be rounded.

## 1. Video Information

| Property | Verified result |
| --- | --- |
| Original video path | `C:/CODING/rppg_btp/vid.avi` |
| File size | 1,260,858,440 bytes |
| Resolution | 640 pixels wide x 480 pixels high |
| Metadata FPS | 29.609362 frames/s |
| Metadata-reported frame count | 1,368 |
| Successfully decoded frame count | 1,368 in the application; independently confirmed by another complete sequential decode |
| Estimated duration, N/FPS | 46.20160339827653 s |
| Nominal first-to-last span, (N-1)/FPS | 46.167830296377204 s |
| Decoder-reported first-to-last timestamp span | 46.167830300 s |
| Colour channels | 3; OpenCV arrays use BGR order |
| Frame data type | `uint8` |
| Array shape | `(480, 640, 3)` for every independently decoded frame |
| Backend used successfully | OpenCV Media Foundation, `MSMF` |

No empty frames or shape/dtype changes were encountered in the independent decode. Both full-decode counts match the reported count. The five representative images were visually inspected and show no obvious image corruption.

**Corruption limitation:** no unreadable frame was encountered before the 1,368 successful reads. The following failed read is consistent with the advertised end of the video, but OpenCV's `read()` failure does not conclusively distinguish EOF from every decoder error. This is successful decoding evidence, not a comprehensive bitstream-integrity or all-frame visual-quality certification. The implementation stops at the first failed read; it does not skip failed frames and continue scanning.

## 2. Ground-Truth Information

**Original file:** `C:/CODING/rppg_btp/ground_truth.txt`  
**File size:** 65,670 bytes.  
**Observed structure:** exactly three nonempty whitespace-delimited numeric rows, each containing 1,368 samples.

| Row | Interpretation used | Samples |
| --- | --- | --- |
| 1 | Reference PPG waveform; amplitude in unspecified dataset units | 1,368 |
| 2 | Reference heart rate, BPM | 1,368 |
| 3 | Reference timestamps, seconds | 1,368 |

The row meanings and units follow the project's expected UBFC-rPPG Dataset 2 convention. The text file itself has no header identifying its dataset, subject, units, or sensor provenance; those semantics are not independently authenticated by its numeric structure.

### First five values of each row

The following tokens are copied directly from the source file, preserving their scientific notation:

```text
Row 1, PPG:
3.5346929e-01  2.8450317e-02  -2.5173846e-01  -4.1985172e-01  -4.9270080e-01

Row 2, reference heart rate (BPM):
1.1200000e+02  1.1200000e+02  1.1200000e+02  1.1200000e+02  1.1200000e+02

Row 3, timestamps (s):
0.0000000e+00  3.2000000e-02  6.7000000e-02  1.0200000e-01  1.3100000e-01
```

### Measured reference statistics

| Statistic | Verified value |
| --- | --- |
| First timestamp | 0.000 s |
| Last timestamp | 46.234 s |
| Recording duration, last minus first timestamp | 46.234 s |
| Effective average sampling frequency | 29.566985335467404 Hz |
| Minimum reference heart rate | 106 BPM |
| Maximum reference heart rate | 116 BPM |
| Mean reference heart rate | 112.27390350877194 BPM |
| Minimum PPG amplitude | -2.1458146 dataset units |
| Maximum PPG amplitude | 2.7406777 dataset units |
| NaN counts, rows 1 / 2 / 3 | 0 / 0 / 0 |
| Positive-infinity counts, rows 1 / 2 / 3 | 0 / 0 / 0 |
| Negative-infinity counts, rows 1 / 2 / 3 | 0 / 0 / 0 |
| Empty rows or unequal row lengths | None |

Effective frequency is computed as `1 / mean(diff(t)) = (1368 - 1) / 46.234`. It includes the observed zero-length interval and represents a sample-count/span average, not a uniform physical sampling rate. The reciprocal median interval is 28.571428571428456 Hz.

No explicit missing or nonnumeric values were found. Samples omitted entirely from whitespace-delimited text cannot be inferred solely from matching row lengths. Gaps in acquisition cannot be ruled out by this inspection. No reference measurements were filled, removed, normalized, or filtered.

PPG extrema and the additional diagnostics in this report were independently computed from the original file; PPG extrema are not fields currently stored in `metadata_summary.json`.

## 3. Synchronization Verification

All duration differences below use **video minus ground truth**. Video indices are zero-based.

| Comparison | Verified result |
| --- | --- |
| Video frames minus PPG samples | 1,368 - 1,368 = 0 |
| Video frames minus HR samples | 0 |
| Video frames minus timestamp samples | 0 |
| Video N/FPS minus ground-truth span | -0.03239660172346959 s, approximately -32.397 ms |
| Video nominal first-to-last span minus ground-truth span | -0.06616970362279773 s, approximately -66.170 ms |
| Video decoder-timestamp span minus ground-truth span | -0.06616970000000322 s |
| Nominal video frame interval | 0.03377310189932495 s |
| First-to-last span mismatch exceeds one nominal video interval | Yes |
| Application synchronization status | `not_verified` |

N/FPS counts N frame periods; (N-1)/FPS measures the nominal time between first and last frames. The latter is the comparable definition for a first-to-last reference timestamp span. Equal counts do not verify synchronization.

### Ordering and sampling intervals

Interval statistics use all 1,367 consecutive differences. Standard deviations are population standard deviations, NumPy `std(ddof=0)`.

| Timestamp property | Ground truth | Video decoder timeline |
| --- | --- | --- |
| Strictly increasing | No | Yes |
| Nondecreasing | Yes | Yes |
| Decreasing intervals | 0 | 0 |
| Duplicate adjacent timestamps | One pair | None |
| Minimum interval | 0 s | Approximately 0.033773100 s |
| Maximum interval | 0.157 s | Approximately 0.033773200 s |
| Mean interval | 0.03382150694952451 s | 0.033773101901975126 s |
| Interval population standard deviation | 0.01008009067490956 s | 1.365942918008763e-08 s |
| Median interval | Approximately 0.035 s | Not needed for the synchronization conclusion |

Ground-truth samples **857 and 858**, corresponding to positions **858 and 859** when counted from one, both have timestamp **29.023 s**. There is exactly one zero-length interval. Both measurements remain present and unchanged.

### Origin of video timestamps

The application reads `CAP_PROP_POS_MSEC` after every successful `capture.read()` and divides by 1,000 to obtain seconds. All 1,368 returned values are usable under its finite/nonnegative/strict-order checks. The explicit `index/FPS` fallback was **not** used in this run. The raw returned array and selected timestamp array are identical, and the independent decode reproduced them exactly.

However, the returned timestamps match `frame_index / metadata_FPS` within **4.996415725599945e-08 s**, approximately 50 ns. This strongly suggests a nominal container/backend presentation timeline. It does not establish independently measured camera acquisition timestamps. The available files and this OpenCV interface cannot prove whether the backend internally synthesized these values from FPS or read equivalent container timing.

### Additional same-index diagnostic

For diagnostic purposes only, subtracting the video timestamp from the ground-truth timestamp at the same index yields:

| Statistic of `ground_truth_time[i] - video_time[i]` | Value |
| --- | --- |
| Minimum | -0.02870539999999977 s |
| Maximum | 0.29486809999999863 s |
| Mean | 0.10521862368421062 s |

This comparison does **not** establish that same-index observations are paired. It demonstrates that the two numerical timelines differ within the recording, beyond the endpoint difference. The largest difference approaches 295 ms under this provisional index comparison.

Unresolved synchronization issues are the duplicate reference timestamp, irregular reference intervals, differing spans, unknown shared-clock relationship, and unknown actual per-frame/reference pairing. Both timelines start at zero, but that alone does not demonstrate simultaneous acquisition. No truncation, padding, interpolation, time shifting, or synchronization correction was applied.

## 4. Implementation Verification

### Video loading and frame preservation

`src/video_loader.py` opens the original file through `cv2.VideoCapture`. With `--video-backend auto`, Windows explicitly selects `cv2.CAP_MSMF`; other platforms use OpenCV's default backend. Users can choose `auto`, `any`, `msmf`, or `ffmpeg`.

The first sequential pass counts actual successful reads, records timestamps, and checks consistent dimensions and dtype. A second sequential pass saves representative indices selected with `np.linspace(0, count - 1, min(5, count), dtype=int)`. No random frame seeking is used. Capture resources are released in `finally` blocks.

| Output image | Original frame index | Decoder timestamp (s) | Independent pixel comparison |
| --- | --- | --- | --- |
| `frame_01.png` | 0 | 0.0000000 | Identical |
| `frame_02.png` | 341 | 11.5166277 | Identical |
| `frame_03.png` | 683 | 23.0670286 | Identical |
| `frame_04.png` | 1025 | 34.6174294 | Identical |
| `frame_05.png` | 1367 | 46.1678303 | Identical |

Each saved PNG is 640 x 480. Reloading each PNG with OpenCV and comparing it with its corresponding freshly decoded frame using `np.array_equal` passed for all five images. This confirms preservation of the decoded pixel arrays; it does not compare against an unavailable pre-encoding camera buffer. The AVI itself is never rewritten or transcoded.

### BGR-to-RGB handling

OpenCV returns BGR arrays. `cv2.imwrite` receives those arrays directly, using its expected channel order. PNG files open as RGB images in Pillow. The helper `frame_for_matplotlib()` uses `cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)` for a future `imshow` call, and its channel swapping is unit-tested. Stage 1 does not actually display video frames with Matplotlib; Matplotlib is used for the reference plots.

### Ground-truth parsing and plotting

`src/ground_truth_loader.py` reads UTF-8 text with optional BOM handling, requires exactly three nonempty rows, splits on whitespace, converts each token with `float()`, and stores `float64` arrays. It checks equal sample counts, finite timestamps, sufficient samples, positive recording span, and timestamp ordering. Decreasing timestamps are rejected; duplicate timestamps are reported and retained. Unexpected formats produce descriptive errors instead of silently selecting another layout.

The three plots use the original parsed values against the original timestamps. The zoom changes only the displayed x-axis limits to the first 10 seconds. No reference samples are resampled or modified. The plots use the noninteractive Agg backend, have labelled axes and units, and are 1,650 x 600 pixels. All three plots and all five saved frames were visually inspected.

### Processing restrictions and evaluation boundary

Inspection of all five project Python files confirms no application of image resizing, cropping, intensity normalization, image enhancement, signal filtering, face detection, facial landmarks, skin masks, predefined facial ROIs, deep learning, superpixel segmentation, temporal propagation, rPPG extraction, or video-derived heart-rate estimation.

Ordinary video decoding, channel-order conversion in the helper, numeric parsing, statistical summaries, and plot rendering are present. No Stage 1 code can establish whether the supplied dataset was processed before it arrived; preservation refers to the files and decoded arrays supplied here.

Ground-truth values are used only for inspection, reference plots, and evaluation-related timing checks. `inspect_video()` receives no PPG or HR arrays and does not use reference values to choose frames. Keeping ground truth out of future extraction, region selection, and quality scoring is an explicit project requirement; continued compliance must be reviewed when those stages exist.

## 5. Execution Results

### Environment

| Component | Observed version or path |
| --- | --- |
| Python executable | `C:/CODING/rppg_btp/.venv/Scripts/python.exe` |
| Python | 3.13.13 |
| OpenCV package | `opencv-contrib-python==5.1.0.95` |
| OpenCV runtime `cv2.__version__` | 5.1.0 |
| NumPy | 2.5.5 |
| Matplotlib | 3.11.2 |
| Pillow, used for independent PNG verification | 13.0.0 |

Only `opencv-contrib-python` is installed among the OpenCV package variants; `opencv-python` and headless variants are absent. `requirements.txt` pins the three direct project dependencies.

### Commands and outcomes

The following commands were executed again during this verification, rather than relying only on the previous implementation report.

From `C:/CODING/rppg_btp`:

```powershell
.\.venv\Scripts\python.exe Temporal_Superpixel_rPPG\main.py --video vid.avi --ground-truth ground_truth.txt --output-dir Temporal_Superpixel_rPPG\outputs\stage1
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pip list --format=json
```

The actual-data execution exited with status **0** and regenerated all nine expected inspection outputs. Dependency checking reported **No broken requirements found**. Package listing succeeded.

From `C:/CODING/rppg_btp/Temporal_Superpixel_rPPG`:

```powershell
..\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Result: **7 tests passed**, `OK`, exit status **0**. The measured unittest execution time was **4.576 s**.

| Test method | Result |
| --- | --- |
| `test_irregular_intervals_and_original_values` | Passed |
| `test_rejects_unexpected_formats` | Passed, including seven malformed-input subcases |
| `test_reports_nonfinite_measurements_without_filling` | Passed |
| `test_duplicate_timestamps_reported_and_retained` | Passed |
| `test_short_video_full_frames_and_rgb_conversion` | Passed |
| `test_unreadable_video` | Passed |
| `test_equal_counts_do_not_verify_sync_or_confuse_duration_with_span` | Passed |

An additional inline Python audit was supplied through a PowerShell here-string to `.\.venv\Scripts\python.exe -`. It independently loaded the original reference using `np.loadtxt`, decoded all 1,368 original video frames with MSMF, compared the five output PNGs against the matching decoded arrays, reproduced timestamp arrays, verified all eight PNGs with Pillow, checked summary statistics, recomputed input hashes, and checked availability of `cv2.ximgproc.createSuperpixelSLIC` without calling it. All assertions passed, exit status **0**. This audit ran from standard input and created no additional Python source file.

### Errors, warnings, and historical implementation issues

- The current actual-dataset rerun completed without a fatal error. Its metadata warnings correctly state that failed reads do not uniquely identify EOF and that decoder timestamps do not establish acquisition timing.
- The reference warnings identify the duplicate timestamp and irregular sampling intervals. They remain factual data limitations, rather than corrected measurements.
- The unreadable-video unit test deliberately opens an empty AVI. MSMF emitted a warning that the backend could not capture that file by name. The expected exception was caught and the test passed; this warning did not concern the actual dataset.
- During the earlier implementation, the initial strict timestamp check rejected the duplicate at samples 857/858. The current implementation reports and retains it, and a regression test covers this behavior.
- Earlier implementation testing encountered an FFmpeg first-frame failure, including a Windows native access violation. MSMF was selected and has now successfully completed repeated full decodes. The FFmpeg failure was not deliberately reproduced during this review; its underlying cause remains unresolved, and other backends/platforms are not certified by these results.
- Earlier dependency installation was initially blocked by sandbox network restrictions, then succeeded with network access. No new dependency installation was required for this verification.

### Original-data integrity

The fresh application's before/after SHA256 values matched. An independent current hash computation also matched those values and the original implementation baseline:

```text
C:/CODING/rppg_btp/vid.avi
cbe1743bed513aa31c5177f73101dbee223beafa08255e406a44634d95a08a14

C:/CODING/rppg_btp/ground_truth.txt
6ec2611db62dbfc3d8f5941e82a60c16cc4e88b46fb517ca27870bc64c917d70
```

Both supplied original files remain unchanged.

## 6. Generated Files

### All project Python source files

The list excludes installed dependencies in `.venv` and generated bytecode in `__pycache__`.

```text
C:/CODING/rppg_btp/Temporal_Superpixel_rPPG/main.py
C:/CODING/rppg_btp/Temporal_Superpixel_rPPG/src/__init__.py
C:/CODING/rppg_btp/Temporal_Superpixel_rPPG/src/video_loader.py
C:/CODING/rppg_btp/Temporal_Superpixel_rPPG/src/ground_truth_loader.py
C:/CODING/rppg_btp/Temporal_Superpixel_rPPG/tests/test_inspection.py
```

### Generated inspection outputs and this report

```text
C:/CODING/rppg_btp/Temporal_Superpixel_rPPG/outputs/stage1/frame_01.png
C:/CODING/rppg_btp/Temporal_Superpixel_rPPG/outputs/stage1/frame_02.png
C:/CODING/rppg_btp/Temporal_Superpixel_rPPG/outputs/stage1/frame_03.png
C:/CODING/rppg_btp/Temporal_Superpixel_rPPG/outputs/stage1/frame_04.png
C:/CODING/rppg_btp/Temporal_Superpixel_rPPG/outputs/stage1/frame_05.png
C:/CODING/rppg_btp/Temporal_Superpixel_rPPG/outputs/stage1/ground_truth_ppg.png
C:/CODING/rppg_btp/Temporal_Superpixel_rPPG/outputs/stage1/ground_truth_hr.png
C:/CODING/rppg_btp/Temporal_Superpixel_rPPG/outputs/stage1/ground_truth_ppg_10sec.png
C:/CODING/rppg_btp/Temporal_Superpixel_rPPG/outputs/stage1/metadata_summary.json
C:/CODING/rppg_btp/Temporal_Superpixel_rPPG/outputs/stage1/stage1_verification_report.md
```

All eight PNGs passed structural verification. The five frame PNGs are RGB, 640 x 480; the three plot PNGs are RGBA, 1,650 x 600. The JSON retains both 1,368-element video timestamp arrays, original-input hashes, reference statistics, representative indices, software versions, and synchronization discrepancies. The report adds independently measured PPG extrema, video interval standard deviation, same-index timing differences, and pixel comparisons without changing the JSON schema.

Supporting project files inspected include `README.md`, `requirements.txt`, and the Stage 1 specification at `C:/CODING/rppg_btp/stages/stage_01_prompt.md`. The original data remains in the workspace root; `dataset/subject1/` contains only its placeholder.

## 7. Final Assessment

**Successfully verified:** both originals are readable and unchanged; the video repeatedly yields 1,368 full-resolution, three-channel `uint8` frames; all three reference rows contain 1,368 numeric finite values; reference statistics and timing anomalies have been measured; five PNGs preserve the corresponding decoded pixel arrays; all three reference plots and the metadata summary are generated successfully; all seven tests pass; and the code respects Stage 1 processing restrictions.

**Unresolved:** physiological/video synchronization is not verified. The duplicate reference timestamp, irregular intervals, duration mismatch, same-index timeline differences, and uncertain acquisition-clock provenance remain. The FFmpeg backend failure also remains unresolved; MSMF is the verified operational path. A successful frame count cannot rule out all acquisition losses, repeated source frames, decoder concealment, or corruption invisible to these checks.

**Readiness for Stage 2:** the video is ready for whole-frame SLIC segmentation development using the verified MSMF loading path. OpenCV's `ximgproc.createSuperpixelSLIC` entry point is present in the installed contrib package, but no segmentation was invoked or validated. Ground-truth timing limitations do not prevent image-only whole-frame segmentation; they must be addressed before treating later video-derived signals as synchronized with the reference for physiological evaluation. Stage 2 must continue to use only video pixels for segmentation and selection.

**Assumptions requiring external/manual verification:** confirm that these two files belong to the same intended subject and recording; confirm the expected UBFC row meanings, timestamp units, and reference sensor provenance; determine whether the reference samples are intended to pair one-to-one with video frames; establish the clock origin and any acquisition/processing delay; and investigate the duplicate timestamp and long intervals using dataset documentation or acquisition records. The supplied unlabelled text and decoded video alone cannot settle those questions. No timing correction should be inferred solely from equal counts or imposed silently.

**Stage 1 execution is successful. Synchronization remains explicitly unverified. Stage 2 has not been implemented or executed.**
