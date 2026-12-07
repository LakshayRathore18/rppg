# Temporal Superpixel rPPG: Stages 1–6

Stage 1 loads and inspects an original video and its UBFC-rPPG Dataset 2
evaluation reference. It saves five full-resolution frames, three reference
plots, and a JSON metadata summary. Stage 2 adds whole-frame spatial SLIC
initialization. Stage 3 adds a motion-compensated spatial-region tracker.
Stage 4 exports raw superpixel RGB and Stage 5 extracts diagnostic POS and
CHROM candidates from the saved observations.
Stage 6 computes reference-free spectral and tracking diagnostics on those candidates.

## V2 development freeze

G2 bounded P1 (V2.06 T0) is frozen for professor review. The review package includes the method schematic, archived comparisons and stage-specific reproduction links. [Final research summary](outputs/v2_07_final_reporting/final_research_summary.md) ? [Verification and runnable entry points](outputs/v2_07_final_reporting/final_verification_report.md)

## Actual input layout

The supplied originals were found at `C:\CODING\rppg_btp\vid.avi` and
`C:\CODING\rppg_btp\ground_truth.txt`. They remain in place. The preferred
`dataset/subject1/` directory is provided but contains no copied data.

```text
rppg_btp/
  .venv/
  .gitignore
  plan.md
  vid.avi                         # unchanged original
  ground_truth.txt                # unchanged original
  Temporal_Superpixel_rPPG/
    dataset/subject1/.gitkeep
    src/__init__.py
    src/video_loader.py
    src/ground_truth_loader.py
    tests/test_inspection.py
    outputs/stage1/
    main.py
    requirements.txt
    .gitignore
    README.md
```

## Setup and execution (PowerShell)

Run from the workspace root, `C:\CODING\rppg_btp`. A project virtual
environment was created because none existed in this workspace.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r Temporal_Superpixel_rPPG\requirements.txt
.\.venv\Scripts\python.exe Temporal_Superpixel_rPPG\main.py --video vid.avi --ground-truth ground_truth.txt --output-dir Temporal_Superpixel_rPPG\outputs\stage1
```

The pinned versions are the versions used for the successful dataset run
(Python 3.13.13). Install only `opencv-contrib-python`, which supplies `cv2`;
do not also install `opencv-python` or headless OpenCV packages in this environment.
The initial sandboxed dependency download was blocked; installation succeeded
with network access. `pip check` subsequently reported no broken requirements.

Alternatively, run from the project directory:

```powershell
Set-Location C:\CODING\rppg_btp\Temporal_Superpixel_rPPG
..\.venv\Scripts\python.exe main.py --video ..\vid.avi --ground-truth ..\ground_truth.txt
..\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Explicit input/output paths are relative to the current working directory.
If inputs are omitted, defaults look for each filename in the project's
`dataset/subject1/`, then the workspace's `dataset/subject1/`, then the
workspace root. The default output is always the project's `outputs/stage1/`.
Use a separate output directory for each recording. Rerunning replaces the
named inspection outputs, without modifying the source data.

`--video-backend auto` uses OpenCV Media Foundation (`MSMF`) on Windows and
OpenCV's default elsewhere. Optional alternatives are `msmf`, `ffmpeg`, and
`any`. During testing, OpenCV 5.1's FFmpeg backend opened this AVI but failed
on its first frame, including a native access violation. MSMF successfully
decoded all 1,368 frames. The Windows default therefore explicitly selects
MSMF; no source conversion or transcoding is involved.

## Inspection behavior

`video_loader.py` sequentially decodes the entire recording to obtain an
actual readable-frame count, rather than trusting metadata or random seeking.
A second sequential pass saves frames distributed from first to last:
indices 0, 341, 683, 1025, and 1367 for this dataset. For fewer than five
frames it saves all available frames. Every capture is released in `finally`.
Only one full-resolution frame is retained in memory at a time.

OpenCV decodes BGR and `cv2.imwrite` saves those BGR arrays correctly. The
`frame_for_matplotlib` helper converts BGR to RGB before `imshow` if needed;
the reference plots do not display video images. There is no cropping,
resizing, filtering, enhancement, segmentation, face detection, landmark
detection, skin masking, ROI selection, deep learning, or rPPG estimation.

Both nominal frame timing (`index/FPS`) and usable decoder timestamps are
distinguished in the summary. The decoder-reported per-frame timestamps
are retained; if they are nonfinite, negative, or fail strict ordering, the
loader instead records a nominal timeline derived from FPS and warns about
the limitation. Even valid decoder timestamps may come from container FPS
and do not prove actual acquisition times. An OpenCV failed read cannot
distinguish EOF from all possible decoder failures; successful-read counts
and metadata counts are reported separately.

`ground_truth_loader.py` requires exactly three numeric, nonempty rows with
equal lengths: PPG, reference heart rate (BPM), and timestamps (seconds).
Unexpected row layouts, nonnumeric tokens, missing files, decreasing times,
nonfinite timestamps, or a nonpositive recording span produce clear errors
and a nonzero exit code. Duplicate timestamps are retained and explicitly
reported. Nonfinite PPG/HR values are counted, left unchanged, and excluded
only from HR summary statistics. An omitted token cannot be inferred from
whitespace alone; empty rows and unequal counts are detected.

Plots use original measurements and timestamps with no sample removal,
filtering, padding, interpolation, or resampling. The zoom spans the first
10 seconds from the reference's first timestamp (or all available time).
PPG amplitude is labelled in dataset units because no physical amplitude
unit is specified in the text file. Ground truth is strictly an evaluation
reference; future extraction, region selection, and quality scoring must
use only video data.

## Actual results

| Video property | Observed value |
| --- | --- |
| Width x height | 640 x 480 pixels |
| Metadata FPS | 29.609362 |
| Metadata / decoded frames | 1,368 / 1,368 |
| Estimated duration, N/FPS | 46.201603398 s |
| Nominal first-to-last span, (N-1)/FPS | 46.167830296 s |
| Decoder first-to-last timestamp span | 46.167830300 s |
| Frame dtype / channels | uint8 / 3 (BGR) |
| Decoder backend | MSMF |

| Reference property | Observed value |
| --- | --- |
| Rows / samples per row | 3 / 1,368 |
| First / last timestamp | 0 / 46.234 s |
| Recording span | 46.234 s |
| Average effective frequency, (N-1)/span | 29.566985335 Hz |
| Interval min / max | 0 / 0.157 s |
| Interval mean / median / std | 0.033821507 / 0.035 / 0.010080091 s |
| Reference HR min / max / mean | 106 / 116 / 112.273903509 BPM |
| Nonfinite values | 0 in all three rows |
| Ordering | Nondecreasing, with one duplicate timestamp |

Zero-based samples **857 and 858 both have timestamp 29.023 s**. No sample
was removed or corrected. The effective frequency is an average
sample-count/span rate; it does not imply uniform or strictly ordered sampling.
Sampling intervals vary, including the zero-length interval.

The video nominal first-to-last span is **0.066169704 s shorter** than the
reference span, exceeding one nominal frame interval (0.033773102 s).
Comparing N/FPS instead would yield a 0.032396602 s difference; these are
different duration definitions. Equal sample counts do not establish shared
start time, clock alignment, or per-frame pairing. Synchronization status
is deliberately **not_verified**. All discrepancies are saved in JSON.

SHA256 hashes were identical before and after the successful run:

```text
vid.avi:
cbe1743bed513aa31c5177f73101dbee223beafa08255e406a44634d95a08a14
ground_truth.txt:
6ec2611db62dbfc3d8f5941e82a60c16cc4e88b46fb517ca27870bc64c917d70
```

## Outputs and validation

The successful command above generated these actual-data outputs:

```text
outputs/stage1/
  frame_01.png
  frame_02.png
  frame_03.png
  frame_04.png
  frame_05.png
  ground_truth_ppg.png
  ground_truth_hr.png
  ground_truth_ppg_10sec.png
  metadata_summary.json
```

The JSON contains video metadata, all decoder/effective frame timestamps,
reference statistics and duplicate details, synchronization discrepancies,
software versions, output paths, and before/after source hashes. All five
saved frames preserve 640 x 480 resolution. Plots have labelled axes,
titles, and units, and were visually checked.

Seven focused tests passed, covering malformed formats, nonfinite values,
duplicate timestamps, irregular sampling, a short video, unreadable input,
channel order, and duration-versus-span semantics. Temporary synthetic inputs
are used only inside tests; all saved Stage 1 results are from the supplied
original recording. The full actual-dataset execution exited successfully.

## Stage 2: whole-frame spatial SLIC

The separate `stage2.py` entry point leaves the Stage 1 CLI and outputs intact.
It uses the installed contrib dependency and working MSMF backend; no packages
were reinstalled or upgraded. Run from the project directory:

```powershell
Set-Location C:\CODING\rppg_btp\Temporal_Superpixel_rPPG
..\.venv\Scripts\python.exe stage2.py --video ..\vid.avi --video-backend msmf --output-dir outputs\stage2
..\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

From the workspace root, the equivalent execution command is:

```powershell
.\.venv\Scripts\python.exe Temporal_Superpixel_rPPG\stage2.py --video vid.avi --video-backend msmf --output-dir Temporal_Superpixel_rPPG\outputs\stage2
```

Stage 2 accepts only video as measurement input. Its optional `--stage1-summary`
reads the existing video indices/timestamps and video integrity baseline for
verification; no PPG, HR, or reference timestamp values are accessed or used.
If that summary is absent, the specified smoke-test indices are still used,
and the unavailable baseline comparison is reported. The original reference
file is never opened by Stage 2. There is no `--ground-truth` option.

Defaults are `--target-count 150 --compactness 10.0 --iterations 10
--min-element-size 25`. The connectivity parameter is a percentage (0..100),
not a pixel count. Each call converts the unchanged uint8 BGR frame once to
OpenCV uint8 CIELAB (`L*` mapped to 0..255, a*/b* offset by 128), explicitly
selects `cv2.ximgproc.SLIC`, runs iterations, and enforces connectivity. No
Gaussian blur, resizing or intensity normalization is applied. RGB means use
only the original pixels. Invalid frames or parameters fail clearly; there is
no algorithm or dependency fallback if contrib fails.

Region size is `max(2, round(sqrt(H*W/target_count)))`. Inputs must be nonempty
uint8 H x W x 3 arrays with both dimensions at least two; targets must be
integer counts from 1 to H*W, and the resulting region size must fit the
shorter frame dimension. Compactness must be finite and positive; iterations
must be a positive integer.

After OpenCV connectivity enforcement, label IDs are canonicalized and every
label is checked with 4-connected component analysis. Remaining disconnected
islands are explicitly split into separate local IDs, never arbitrarily
merged to reach a target count. The before/after counts and mapping are
recorded. This correction path is covered by a diagonal-islands test.

Metadata describes area in pixels, zero-based centroid coordinates (x=column,
y=row), half-open bounding boxes `[xmin,xmax) x [ymin,ymax)`, original mean
RGB intensities in 0..255 units, and sorted neighbour IDs sharing horizontal
or vertical pixel boundaries. Adjacency is symmetric and excludes self.
CSV columns encode these units; neighbour lists are JSON arrays inside CSV
cells. `first_frame_adjacency.json` also documents conventions. Labels are
lossless int32 `.npy`, not a coloured image. Region-map colours are cosmetic.

The measured first-frame study (other settings fixed) produced:

| Target | Region size | Actual regions | Area min / median / mean / max (pixels) |
| --- | --- | --- | --- |
| 100 | 55 | 103 | 723 / 3140 / 2982.524 / 5279 |
| 150 | 45 | 149 | 522 / 2151 / 2061.745 / 3343 |
| 250 | 35 | 241 | 305 / 1318 / 1274.689 / 2044 |
| 400 | 28 | 375 | 211 / 838 / 819.200 / 1815 |

All runs assigned all 307,200 pixels and had no disconnected labels remaining.
Default independent samples at indices 0, 341, 683, 1025 and 1367 produced
149, 150, 149, 147 and 151 regions. These are separate spatial segmentations;
IDs are not persistent across frames. Only the first-frame labels and spatial
metadata initialize future tracking. The default 150 is provisional and was
not tuned using physiology. Higher counts visibly subdivide uniform background
and scene detail more finely; several hair/clothing regions remain irregular.
Spatial validity does not establish temporal stability or pulse quality.

Files added to the implementation:

```text
stage2.py
src/superpixel_segmentation.py
tests/test_superpixel_segmentation.py
```

The existing `src/video_loader.py` adds a sequential sampled-frame generator
without changing the Stage 1 loading functions or CLI. New outputs are:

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
  samples/frame_0000_boundaries.png
  samples/frame_0341_boundaries.png
  samples/frame_0683_boundaries.png
  samples/frame_1025_boundaries.png
  samples/frame_1367_boundaries.png
  stage2_summary.json
  stage2_verification_report.md
```

The standalone frame images are original resolution. The comparison is a
labelled 2 x 2 Matplotlib figure using the same display scale for all settings.
Boundary overlays mark both pixels on unlike horizontal/vertical label pairs
in green; other pixels retain their original colours. IDs are placed near
centroids and can be crowded, so a clean boundary-only image is also saved.
For nonconvex regions the mathematical centroid need not lie within the region.

Runtimes use `perf_counter` wall time: SLIC time includes BGR2LAB, construction,
iteration, OpenCV connectivity enforcement and label retrieval; total time also
includes explicit component checks/splitting, metadata and validation. Both
exclude decoding, visualization and disk I/O. They are single observations,
not controlled benchmarks. The first-frame default result reuses its matching
study run; it is not a second independent timing measurement.

The CLI emits measured JSON and a report. Post-execution independent checks,
test results and visual observations are appended to the delivered report;
rerunning regenerates that report's automatic portion. Select a separate
output directory for another recording. Stage 2 refuses paths overlapping
Stage 1 outputs, verifies the video SHA256 baseline when available, and checks
that the entire Stage 1 output manifest is unchanged. Ground-truth timing
limitations from Stage 1 remain unresolved and unchanged.

Stage 2 itself performs no temporal tracking or optical flow. Stage 3 below
adds those functions. RGB time series, pulse extraction, physiological scoring,
fusion and heart-rate estimation remain unimplemented.

## Stage 3: temporal superpixel baseline

Stage 3 combines bidirectional dense Farneback flow, nearest-neighbour label
propagation, current-frame SLIC and deterministic mutual-best overlap matching.
This is a practical baseline, not an exact IBIS implementation. Persistent IDs
are hypotheses of spatial correspondence, not verified tissue identities.

From the project directory, use the existing environment and working backend:

```powershell
Set-Location C:\CODING\rppg_btp\Temporal_Superpixel_rPPG
..\.venv\Scripts\python.exe stage3.py --video ..\vid.avi --video-backend msmf --init-labels outputs\stage2\first_frame_labels.npy --output-dir outputs\stage3\debug --max-frames 150
..\.venv\Scripts\python.exe stage3.py --video ..\vid.avi --video-backend msmf --init-labels outputs\stage2\first_frame_labels.npy --output-dir outputs\stage3
..\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The first implementation debug run completed tracking but exposed a NumPy
inverse-index shape bug in postprocessing. Its artifacts were preserved. The
corrected, verified debug execution uses `--output-dir outputs\stage3\debug\verified`;
the saved-sequence audit is also exercised by the synthetic video test. The
full run uses the same geometric configuration. No gates were relaxed or
settings selected using reference measurements. Use a new output directory
for another execution: existing label chunks and summaries are not overwritten.

The CLI exposes `--max-frames`, `--chunk-size` (50 by default), all Farneback
parameters, FB threshold and overlap gates; `--help` documents them. It has no
ground-truth input. Stage 1 JSON supplies only the video count, decoder timeline
and integrity baseline; Stage 2 supplies exact initial labels, image, region
metadata and SLIC configuration. The original ground-truth file is not opened,
even for hashing. Earlier-stage artifacts are hashed before and after execution.

Frame zero must match the Stage 2 PNG pixel-exactly. Its label map must be
int32, full-coverage, contiguous, connected and consistent with the saved
region CSV and adjacency. Persistent IDs initially equal those local IDs;
initial match metrics are unavailable, not assigned perfect scores.

For consecutive frames, flow-only grayscale images feed Farneback with
`pyr_scale=.5, levels=3, winsize=21, iterations=3, poly_n=5, poly_sigma=1.2,
flags=0`. Backward flow at current q gives previous p=q+B(q). Direct int32
indexing uses nearest integer `floor(p+.5)` after bounds checks; no float
interpolation or unsupported int32 `remap` is used for IDs. Forward vectors
are bilinearly sampled at p. Nonfinite/out-of-bounds/unsupported samples and
forward-backward error above 1.5 pixels are invalid. Only the temporary warp
contains -1. Flow units are pixels per frame pair, not pixels per second.

Each current frame uses the exact Stage 2 SLIC settings. Local IDs and
persistent IDs remain separate. Compact-index overlap tables use only valid
warped pixels and allocate by observed region counts, not maximum ID. For
intersection I, full current area Ac, and valid warped previous area Ap:
`IoU=I/(Ac+Ap-I)`, current support `I/Ac`, previous support `I/Ap`. Valid-flow
coverage uses all valid warped pixels in the current region divided by Ac.
Pair motion/error diagnostics use valid pixels overlapping that particular pair.

Default inclusive gates are IoU >=.35, current support >=.50, previous support
>=.50 and valid coverage >=.60. Only eligible candidates participate in
mutual-best ranking. Top-minus-second eligible IoU must be >=.05 in both
directions; without a second candidate no margin is required. Ties within
1e-12 are rejected even if the requested margin is zero. Numeric IDs sort
deterministically but do not break ambiguous ties by forcing inheritance.

Unmatched current regions receive monotone fresh IDs. Unmatched predecessors
retire immediately and never reconnect across gaps. At most one child or
predecessor inherits through a potential split/merge. Diagnostic links require
at least 10 pixels and .10 support in both directions, and are not proven
lineage. No appearance or skin-colour gate is used. Geometric confidence is
`IoU * current_support * valid_flow_coverage` for accepted matches only; birth
match fields remain blank. It is neither a probability nor a physiological
quality score. Original RGB pixels are not normalized and no RGB traces are
written; unused colour statistics internal to the reused Stage 2 routine are
discarded by tracking.

Outputs include:

```text
outputs/stage3/
  label_maps/chunk_*.npz
  label_maps/manifest.json
  frame_tracking_metrics.csv
  region_tracking_metadata.csv
  track_lifetimes.csv
  tracking_events.csv
  candidate_matches.csv.gz
  temporal_superpixels.mp4          # checked AVI/MJPG fallback if writer unavailable
  samples/*_boundaries.png
  samples/*_fixed_ids.png
  samples/motion_episode_*_triplet.png
  tracking_statistics.png
  track_persistence.png
  stage3_summary.json
  stage3_verification_report.md
  debug/                           # separate prefix/debug artifacts
```

CSV conventions: centroids use zero-based x=column/y=row in pixels; bounding
boxes are half-open `[xmin,xmax) x [ymin,ymax)`; flow/motion/error units are
pixels per frame pair. Empty match fields mean unavailable. `spatial_valid`
and `temporal_match_valid` are separate. Initial and unmatched births are valid
spatial observations with no established inherited match. Event links are
previous IDs for births/merge candidates and current local IDs for retirement/
split candidates; ambiguity reasons identify the direction. Candidate evidence
contains every positive overlap, eligibility, final decision and rejection reason.

Every final persistent map is full-coverage int32; active IDs are noncontiguous
after initialization and each occupies one connected SLIC partition. Maps are
written incrementally in compressed NPZ chunks, each immediately reloaded and
compared exactly. The manifest records exact indices/timestamps, shape, dtype,
archive SHA256 and uncompressed map SHA256. A post-run pass checks all maps,
metadata geometry, connectivity and gap-free lifecycles. End-of-video/prefix
tracks are right-censored; observed spans do not predict eventual lifetimes.

Stage 4 can read maps without loading the full recording:

```python
from src.label_storage import iter_label_maps

for frame_index, persistent_ids, decoder_seconds, nominal_seconds in iter_label_maps(
    "outputs/stage3/label_maps"
):
    # persistent_ids is int32; this example intentionally extracts no signal.
    pass
```

The cosmetic video is lossy visualization only. Fixed colours derive from a
deterministic hash of persistent IDs, overlaid on original frames. Decoded
video length is checked against processed count. Sample indices include
0,1,2,30,149,341,683,1025,1367 when available. Two separated high-motion
transitions provide adjacent triplets, selected by valid-pixel motion p95.
The timeline plot intentionally selects 25 longest observed tracks; aggregate
all-region metrics, failures and lifetime distributions are reported separately.

Quantitative review excludes frame zero from transition retention denominators.
Accepted-only IoU/support/error statistics must be read with birth/retirement
counts so accepted matches cannot conceal fragmentation. Full 20-second
windows start every 10 seconds on the nominal timeline; incomplete trailing
windows are excluded. Long-track pixel fractions are retrospective using
complete observed lifetimes. Both decoder and nominal spans are reported.

The report records measured runtimes for decoding, flow, segmentation,
association and storage/visualization, plus processing FPS, postprocessing and
actual storage. No real-time claim is made. Existing nominal-like video timing
and unverified reference synchronization remain unchanged. Independent SLIC
can jitter or fragment tracks; flow can fail under low texture, occlusion or
motion. Stable background IDs cannot establish reliable pulse observations.
Stage 4 readiness requires review of long-track coverage and correspondence
quality, not just structural validity. No Stage 4 work is implemented.

### Verified Stage 3 results on the supplied recording

The complete 1,368-frame run succeeded, with 204,781 region observations and
12,270 distinct IDs. All saved maps and lifecycle/geometry checks passed;
38 tests passed (19 prior-stage regressions and 19 temporal tests). The MP4
decoded to exactly 1,368 frames. The source video and all 26 Stage 1/2 output
hashes were preserved. The original ground-truth file was never opened.

Mean transition retention was 0.940824 and accepted-only mean IoU 0.823767.
There were 12,121 unmatched births after initialization, 12,119 retirements,
and 151 end-censored tracks. Median observed lifetime was only two frames.
Tracks covering the full nominal 0..20, 10..30 and 20..40-second windows numbered
83, 79 and 81. A total of 91 tracks had an observed span of at least 20 seconds,
0.741646% of all created IDs. Their retrospective pixel fraction averaged
61.388724%, including background; these are geometric observations, not pulse
quality or tissue-identity evidence.

Numeric maps occupy 27,703,825 compressed bytes in 28 NPZ chunks, versus
1,680,998,400 uncompressed map bytes. Processing took 1,747.337906 seconds
(0.782905 FPS), followed by 198.499306 seconds of postprocessing. The MP4 writer
requested 29.609362 FPS; the verified visualization reports 29.610065053313 FPS,
a small container-rate discrepancy. Numeric indices and timestamps remain exact.

The independent audit checked all 997,484 positive-overlap candidate formulas
and decisions and all accepted confidence/frame means. All 15 sampled-frame
overlays reconstructed exactly from persisted maps, CSV and fresh source frames.
The complete measured review, commands, tests and output inventory are in
`outputs/stage3/stage3_verification_report.md`. Structural acceptance is met;
substantial fragmentation and unverified correspondence warrant refinement and
validation before treating downstream Stage 4 results as research-ready.

### Stage 3.1 CUDA environment

Verified on 1 December 2026: 20 synthetic GPU flow pairs passed, a 10-frame
video tracking run completed on CUDA without fallback, and all 54 tests passed
in the CUDA environment. Current evidence is in
`outputs/stage3_1/gpu_ready_check/` and `outputs/stage3_1/cuda_tracking_smoke/`.

Use `../.venv-cuda/Scripts/python.exe` for GPU work. The original `.venv`
contains a CPU-only OpenCV wheel. The separate CUDA environment uses the local
OpenCV/contrib 5.1.0 build for the RTX 3050 (compute capability 8.6).
CUDA DLL directories are loaded within that environment by `sitecustomize.py`.
Do not install a pip OpenCV wheel into `.venv-cuda`; it would replace this build.

From `Temporal_Superpixel_rPPG`, verify actual CUDA Farneback execution on
20 synthetic frame pairs, including stationary and moving textures, both flow
directions, finite downloaded vectors, displacement and CPU agreement:

```powershell
..\.venv-cuda\Scripts\python.exe cuda_smoke.py --output outputs/stage3_1/cuda_kernel_smoke.json
..\.venv-cuda\Scripts\python.exe stage3_1.py --diagnostics-only --output-dir outputs/stage3_1/gpu_ready_check
```

The diagnostics command exits 0 only after its own real GPU flow check succeeds;
it exits 2 when CUDA is unavailable or incorrect. Evidence files are protected
from overwrite, so choose a fresh output path for subsequent checks.

After the smoke evidence exists, run a bounded tracking segment explicitly on
the GPU:

```powershell
..\.venv-cuda\Scripts\python.exe stage3_1.py --flow-backend cuda --variant baseline --max-frames 10 --output-dir outputs/stage3_1/cuda_tracking_smoke
```

Explicit CUDA mode fails if unavailable. Optical flow runs on CUDA; SLIC,
association and other tracking work use the CPU. GPU availability alone does
not establish an end-to-end speedup. Stage 3.1 development runs are limited to
2–150 frames. Historical setup diagnostics and the original setup proposal are
retained in `outputs/stage3_1/stage3_1_verification_report.md`.

### Stage 4 raw RGB extraction

Stage 4 reuses the complete Stage 3 CPU maps and decodes the original `../vid.avi`
with MSMF. It does not run flow, SLIC or tracking. The provisional CUDA
every-frame SLIC choice applies only to future tracking experiments.

From this project directory, the commands used on 1 December 2026 were:

```powershell
..\.venv-cuda\Scripts\python.exe -m unittest discover -s tests -v
..\.venv-cuda\Scripts\python.exe stage4.py --max-frames 30 --output outputs/stage4/smoke30
..\.venv-cuda\Scripts\python.exe stage4.py
```

All 63 tests passed. The smoke extracted 4,472 observations over 30 frames.
The complete extraction accounted for 1,368 frames, 204,781 observations and
12,270 IDs. Extraction took 145.582 seconds; measured time including diagnostics,
storage reload checks and input integrity checks was 222.804 seconds.
The raw table is `outputs/stage4/rgb_observations.csv.gz` (27,173,695 bytes).
Existing outputs are protected from overwrite; use a fresh subdirectory of
`outputs/stage4/` for another run.

```python
from src.rgb_extraction import iter_rgb_observations

for row in iter_rgb_observations("outputs/stage4/rgb_observations.csv.gz"):
    rgb = (row["mean_r"], row["mean_g"], row["mean_b"])
    # Keep frame_index, persistent_id and both timestamps with these samples.
```

Each row preserves every original Stage 3 observation column, full-region RGB
means in decoded [0,255] units, decoder identity and separate mean-validity and
score-availability flags. Nullable scores reload as `None`, not zero. Float64
RGB values and timestamps round-trip exactly. There are no per-pixel validity
masks in the selected Stage 3 maps. No missing samples are filled or IDs joined.
The JSON manifest documents the complete schema, provenance, hashes and timings.

There are 349 / 154 / 113 / 91 tracks with observed endpoint spans of at least
1.6 / 5 / 10 / 20 seconds. The 20-second windows starting at 0, 10 and 20 seconds
have 83 / 79 / 81 structurally eligible tracks. Most long-track coverage is
background. The inspected forehead and cheek tracks have substantial spatial
support changes; a targeted Stage 3.2 hole-repair/stability experiment is warranted
before treating these tracks as a controlled physiological comparison input.
This is a diagnostic finding, not an automatic ROI selection rule.

See `outputs/stage4/stage4_verification_report.md`, `stage4_summary.json`,
`track_rgb_summary.csv`, and the `plots/` and `overlays/` subdirectories.
Stage 4 stops at raw RGB and tracking suitability.

## Stage 5 diagnostic POS and CHROM

From this project directory, use the existing CUDA virtual environment. SciPy is
pinned in `requirements.cuda.txt`. Stage 5 runs on the CPU and reads saved RGB tables.

```powershell
..\.venv-cuda\Scripts\python.exe -m pip install --no-deps scipy==1.18.1
..\.venv-cuda\Scripts\python.exe -m unittest discover -s tests -v
..\.venv-cuda\Scripts\python.exe stage5.py --stage32 outputs/stage3_2/validation_20261203
..\.venv-cuda\Scripts\python.exe stage5.py --help
```

The default input is `outputs/stage4/rgb_observations.csv.gz` with
`stage4_summary.json` beside it. Use `--input` and `--input-summary` for a different
saved Stage 4 table and its provenance. Use `--output` with a new directory for a
separate run. The default output is `outputs/stage5`. The optional `--stage32`
argument adds saved matched short segments.
To run just that diagnostic after a primary run, add `--stage32-only` and
`--output outputs/stage5/stage3_2_diagnostic`.

The output includes native POS sums and CHROM Hann-weighted sums with sample
validity, reconstruction counts and weights, per-track coverage, rejected-window
reasons and fixed-probe plots. The verification report distinguishes continuous
sample availability from elapsed span. These are diagnostic candidates and
their physiological accuracy has not been established.

## Stage 6 pulsatility and signal-quality diagnostics

From this project directory, run with the existing CUDA virtual environment.
Stage 6 processes the saved CPU Stage 3 candidates and Stage 4 observations.

```powershell
..\.venv-cuda\Scripts\python.exe -m unittest discover -s tests -v
..\.venv-cuda\Scripts\python.exe -m unittest discover -s tests -p test_pulsatility.py -k synthetic_smoke -v
..\.venv-cuda\Scripts\python.exe stage6.py
```

The default output is `outputs/stage6`. For a separate run, pass `--output`
with a new directory. Use `--help` for source paths, analysis bands,
window and stride settings. Supply `--test-results` to archive an existing
test log alongside the measurements.

The verification report, eligibility table, feature table, window summary and
plots compare native and paired availability under strict timestamp windows.
All scores are reference-free diagnostics. Stage 6 leaves regions unselected.

## Stage 7 unsupervised dynamic region selection

From this project directory, use the existing interpreter. The selector runs on
the CPU using the saved Stage 4 observations, Stage 5 candidates, Stage 6 feature
and eligibility tables, and representative Stage 3 label maps.

```powershell
..\.venv-cuda\Scripts\python.exe stage7.py --help
cmd /c '..\.venv-cuda\Scripts\python.exe -m unittest discover -s tests -v > stage7_tests.tmp.txt 2>&1'
..\.venv-cuda\Scripts\python.exe stage7.py --test-results stage7_tests.tmp.txt --output outputs/stage7_reproduction
```

The default output is `outputs/stage7`. Use a fresh directory for each run.
`--config` accepts a JSON object with overrides for the fields in the saved
configuration's `selector` object. Defaults are provisional engineering
thresholds.

- [Verification report](outputs/stage7/stage7_verification_report.md) gives
  primary outcomes, threshold sensitivity, fixed probe ranks, runtime and limitations.
- [Window summary](outputs/stage7/window_selection_summary.csv) carries every
  POS and CHROM native and paired window, including unavailable or abstaining windows.
- [Quality scores](outputs/stage7/region_quality_scores.csv) preserve raw and
  normalized evidence, ranks, gates and rejection reasons. The manifest links
  the verified Stage 6 eligibility inventory for other tracks.
- [Frequency groups](outputs/stage7/frequency_groups.csv) include winning and
  competing groups with representative-frame label adjacency.
  [Selected regions](outputs/stage7/selected_regions.csv) are in descending Q
  order within each window, with suggested weights for a later stage.
- [Manifest](outputs/stage7/stage7_summary.json),
  [frozen configuration](outputs/stage7/stage7_config.json) and
  [alternate anchor](outputs/stage7/stage6_anchor_one_nominal_frame/summary.json)
  record provenance, hashes, selection rules and window coverage.

POS and CHROM are selected independently. The [0,20) s CHROM window is
unavailable because of the Hann zero endpoint. The two subsequent windows
support common-population comparisons. Candidate quality, consensus frequency,
and mean selected Q are exploratory diagnostics. Stage 7 stops at selected IDs
and suggested weights for later fusion.

## Stage 8 quality-weighted signal fusion

Run from the project directory with the existing Python environment. Stage 8
reads the frozen Stage 7 selections and the saved Stage 5 candidates at the
exact Stage 6 frame indices. Use a fresh output directory for each run.

```powershell
..\.venv-cuda\Scripts\python.exe stage8.py --help
..\.venv-cuda\Scripts\python.exe -m unittest discover -s tests -v
..\.venv-cuda\Scripts\python.exe -m unittest discover -s tests -p test_signal_fusion.py -k synthetic_smoke -v
..\.venv-cuda\Scripts\python.exe stage8.py --output outputs/stage8_reproduction --test-results outputs/stage8/test_results.txt
```

The default destination is `outputs/stage8`. The optional `--test-results`
argument archives the combined passing regression and smoke logs.

- [Window samples](outputs/stage8/fused_window_signals.csv.gz) are the
  authoritative product. POS and CHROM and their native and paired experiments
  stay separate. Every planned frame is present, including unavailable
  values. The primary waveform uses linear detrending, population-standard-deviation
  normalization, an inclusive absolute Pearson correlation threshold of 0.20,
  zero-lag polarity correction and at least two retained regions.
- [Window outcomes](outputs/stage8/fusion_window_summary.csv) and
  [regional weights](outputs/stage8/fusion_region_weights.csv) retain the frozen
  inputs, fusion exclusions, polarity, final weights and cancellation diagnostics.
  [Correlations](outputs/stage8/pairwise_correlations.csv),
  [normalized traces](outputs/stage8/constituent_window_signals.csv.gz),
  [PSD](outputs/stage8/window_psd.csv), and
  [spectral metrics](outputs/stage8/window_spectral_metrics.csv) support comparison
  with the diagnostic uniform and unaligned sums.
- [Timeline](outputs/stage8/fused_timeline.csv) has a row for every source
  frame in each experiment. Touching windows have different segment IDs.
  Multiple valid contributors at a frame are marked as unmerged, with their
  individual samples retained in the window table.
- [Verification report](outputs/stage8/stage8_verification_report.md),
  [manifest](outputs/stage8/stage8_summary.json), and
  [overview](outputs/stage8/plots/fusion_overview.png) document the observed
  availability, tests, hashes, and descriptive evidence. Retrospective spatial
  figures use the verified saved label maps at frames 296 and 888.

The normalized signals are dimensionless and exploratory. Later spectral
analysis should use independent valid windows.

## Stage 9 candidate heart-rate estimation

From the project directory, run Stage 9 with the existing interpreter.
It reads the frozen Stage 8 windows at the verified video FPS and uses the
original FFT peak bin in the 0.7–3.5 Hz band. Each method and population keeps
its own results. The timeline is checked for integrity and kept out of the
estimator.

```powershell
..\.venv-cuda\Scripts\python.exe stage9.py --help
..\.venv-cuda\Scripts\python.exe -m unittest discover -s tests -v
..\.venv-cuda\Scripts\python.exe -m unittest discover -s tests -p test_heart_rate.py -k synthetic_smoke -v
..\.venv-cuda\Scripts\python.exe stage9.py --output outputs/stage9_reproduction --test-results outputs/stage9/test_results.txt
```

The default destination is `outputs/stage9`. Use a fresh output directory for
reproduction. `--test-results` archives the combined passing test and smoke logs.

- [Window estimates](outputs/stage9/heart_rate_windows.csv) preserve all twelve
  decisions, including blank estimates for unavailable or unresolved windows.
- [Paired comparison](outputs/stage9/heart_rate_paired_comparison.csv) records
  both planned common windows. A BPM difference requires a candidate from each method.
- [Verification report](outputs/stage9/stage9_verification_report.md) and
  [manifest](outputs/stage9/heart_rate_summary.json) document coverage, spectral
  ambiguity, input hashes and independent recomputation. The saved uniform-weight
  waveforms have a separate diagnostic.

BPM values are exploratory. The approximately 3 BPM bin spacing describes the
estimator's frequency grid.

## Stage 10 exploratory reference evaluation

Run from the project directory. Stage 10 verifies the supplied reference
against the Stage 1 checksum and compares the frozen Stage 9 window estimates
with mean reported HR. Time alignment assumes a shared zero origin and
remains physically unverified.

```powershell
..\.venv-cuda\Scripts\python.exe stage10.py --help
..\.venv-cuda\Scripts\python.exe -m unittest discover -s tests -v
..\.venv-cuda\Scripts\python.exe -m unittest discover -s tests -p test_evaluation.py -k synthetic_smoke -v
..\.venv-cuda\Scripts\python.exe stage10.py --ground-truth ..\ground_truth.txt --output outputs/stage10_reproduction --test-results outputs/stage10/test_results.txt
```

The default destination is `outputs/stage10`. Use a fresh output directory.
The optional test-log flag archives the combined regression and smoke logs.
An alternate reference path must contain a byte-identical copy of the original.

- [Reference windows](outputs/stage10/reference_windows.csv) give the primary
  time-weighted HR, half-open raw sample means, and same-index sensitivity
  means. Primary integration uses linear boundary limits and a maximum
  supporting interval of 0.25 s.
- [Evaluation rows](outputs/stage10/evaluation_windows.csv) retain the full
  Stage 9 grid. [Metrics](outputs/stage10/evaluation_metrics.csv) report error
  denominators, and the [paired comparison](outputs/stage10/paired_comparison.csv)
  uses only the common planned windows with shared reference coverage.
- [Verification report](outputs/stage10/stage10_verification_report.md) and
  [manifest](outputs/stage10/stage10_summary.json) document timing, provenance,
  sensitivity, plots, and limitations.

Waveform overlays use separately standardized traces on their saved clocks.
The results describe one recording and remain conditional on timing alignment.

## Stage 11: Conventional Haar face ROI comparison

The approved compatibility amendment uses the existing CPU environment
for the Haar classifier and keeps MSMF decoding, Stage 5 POS/CHROM,
Stage 8 normalization, Stage 9 estimation and Stage 10 evaluation in
the existing CUDA Python environment. The worker receives raw native
BGR pixels over a pipe. SHA-256 confirms that each payload matches the
decoded frame. Both methods share one saved ROI RGB table. Frames with
no usable single-face ROI remain missing.

Run from this directory. Choose fresh output directories if repeating
a smoke or prediction run.

```powershell
..\.venv-cuda\Scripts\python.exe -B -m unittest discover -s tests -v 2>&1 | Out-File -Encoding utf8 stage11_tests.log
..\.venv-cuda\Scripts\python.exe -B stage11.py smoke --output outputs/stage11_amended_smoke
..\.venv-cuda\Scripts\python.exe -B stage11.py predict --output outputs/stage11_amended --smoke outputs/stage11_amended_smoke --test-results stage11_tests.log
..\.venv-cuda\Scripts\python.exe -B stage11.py evaluate --output outputs/stage11_amended
```

Smoke and prediction block access to the original reference file and
Stage 10 directory. Evaluation first verifies the prediction freeze and
then reads the stored Stage 10 reference and compares four pipelines
over the original absolute windows. See the Stage 11 verification
report for native coverage and the exact matched intersections.

## Stage 12 robustness validation

Stage 12A inventories local inputs, freezes the protocol and prior artifacts,
runs the regression suite, and checks 30 clean and 30 translated frames.
The harness runs the historical CPU SLIC/Farneback algorithm with 12 OpenCV
threads through the existing CUDA Python environment. The separate CPU Haar
worker receives the same frame bytes for the conventional baselines.
The two short clips exercise transport, tracking, RGB extraction and expected
candidate abstention. Run results live under `outputs/stage12/<run_id>/`.
Every command requires a fresh run ID.

```powershell
..\.venv-cuda\Scripts\python.exe -B stage12.py prepare --run-id 12a_20261203
```

Read the verification report and `runtime_budget.csv` in the Stage 12A run
for measured smoke timings and extrapolated pilot time and storage.
The extrapolation covers decoding, tracking, detector and cache writes.

The two commands below require separate approval for their respective stage.
Replace the pilot JSON path with a documented local recording manifest.
The stress command processes one clean/translation pair with identical
650-frame context. Both grids preserve absolute timestamp membership and
retain the CHROM Hann endpoint. The 1 s anchor was frozen before results.

```powershell
..\.venv-cuda\Scripts\python.exe -B stage12.py pilot --run-id 12b_first_pilot --protocol-run 12a_20261203 --recording-config 'path\to\recording.json' --approval 12B
..\.venv-cuda\Scripts\python.exe -B stage12.py stress --run-id 12c_translation_pair --protocol-run 12a_20261203 --approval 12C
```

The pilot manifest documents `recording_id`, pseudonymous `subject_id`,
`session`, `condition`, `subject_evidence`, `license_access`, `video`,
`width`, `height`, `frame_count`, `fps`, and `timestamp_source`. Resolve
relative video and optional `reference` paths from the manifest directory.
For Stage 10-compatible references, declare `reference_format` as
`ubfc_three_rows_ppg_hr_seconds`, supply `reference_units`, and declare
`reference_clock` as `documented_shared_zero` with
`synchronization_evidence` when the acquisition supports that alignment.
Videos with missing or unsupported references contribute coverage and
quality diagnostics. Raw PPG requires a separately approved reference
construction. The prediction freeze binds the configuration and caches
before the evaluator opens reference values.

### Stage 12B local recording pilot

The local-recording wrapper reads the verified Stage 12A configuration and
inventories `../datasets/recording_02`, `recording_03`, and `recording_04`.
It probes each video header and decoder endpoints, hashes each file, and
inspects the reference timestamp row and signal token counts. Subject and
capture provenance stay unknown where the local files carry no documentation.
The authorized pilot uses only `recording_02`.

```powershell
..\.venv-cuda\Scripts\python.exe -B stage12b.py --recording recording_02 --approval 12B --phase extract
..\.venv-cuda\Scripts\python.exe -B stage12b.py --recording recording_02 --approval 12B --resume
```

A regular invocation without `--phase extract` runs the approved recording
through evaluation. The two-phase invocation creates a reusable extraction
checkpoint first. `--resume` verifies completed extraction and prediction
fingerprints before reusing them. An interruption inside an unfinished stage
leaves that attempt intact and creates a new attempt for that stage only.
The inventory, manifests and per-recording outputs live under
`outputs/stage12/12b_20261203/` by default.

The signed accuracy metrics use the Stage 10 time-weighted reported HR rule.
For a pair with unknown synchronization, the strict evaluation marks the
reference unavailable. A separately labeled sensitivity uses shared nominal
zero if the supplied reference and both video clocks start at zero and the
reference metadata is compatible. Neither path searches for a time shift.
Both methods consume the same per-pipeline RGB cache and both grids keep
the frozen complete-window and no-missing-sample rules.
