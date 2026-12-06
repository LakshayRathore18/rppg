# Stage 3.1 — RTX 3050 (6 GB) GPU acceleration and temporal superpixel stability

Act as a senior computer vision and GPU performance engineer working directly in my existing Windows VS Code project. Implement **only Stage 3.1**. Do not implement Stage 4, POS, CHROM, pulsatility or heart-rate estimation. The eventual project will compare POS and CHROM using the same cached per-region RGB data.

## 0. Target hardware and GPU requirements (mandatory)

My machine has an NVIDIA GeForce RTX 3050 with 6 GB VRAM, on Windows. Prioritize this specific NVIDIA GPU, not an integrated graphics adapter. RTX 3050 is Ampere; expected CUDA compute capability is 8.6 (`sm_86`), but verify the actual device locally. The primary goal is genuine CUDA optical flow plus improved temporal propagation, not a GPU presence check.

- Select the RTX 3050 by detected device identity; do not assume device index 0. Record model, PCI/device identity where available, driver, compute capability, total/free VRAM and active processes. Run `nvidia-smi --query-gpu=index,name,driver_version,memory.total,memory.free,utilization.gpu --format=csv` and inspect `nvidia-smi` output during actual work. Windows WDDM can limit per-process telemetry; report unavailable counters honestly.
- CUDA-enabled OpenCV Farneback is the preferred classical GPU implementation. If a suitable OpenCV build must be prepared, use official OpenCV/opencv_contrib compatible source versions, CUDA toolkit supported by the installed driver and compiler, and matching Python/NumPy ABI; ensure `WITH_CUDA=ON`, Ampere 8.6 code generation (`CUDA_ARCH_BIN=8.6` or the build system's equivalent), CUDA optical-flow bindings, `ximgproc`, and MSMF availability. Verify the actual configuration, not merely the flags. Do not assume existing Python 3.13 wheels are CUDA-enabled. A separate compatible Python environment is permitted after approval; retain the original environment and pins. Do not automatically install a new driver or compile for hours without approval. If setup is blocked, give the exact actionable setup plan and stop claiming GPU acceleration.
- Keep native 640 x 480 resolution and stream consecutive frames. Reuse two resident grayscale frame buffers and flow/work buffers; avoid uploading the same frame twice where practical. Use float32 flow and int32 persistent labels; no lossy half-precision label conversion. Do not load the full video or all dense flows onto the GPU. At this resolution, one two-channel float32 flow field is approximately 2.34 MiB, so 6 GB VRAM should be ample for a streaming classical pipeline, subject to measured workspace overhead and available memory. Aim for below 3 GB incremental GPU memory and leave at least 1 GB free when practical; these are engineering budgets, not measured requirements. Measure peak use, handle out-of-memory clearly, and do not silently switch to CPU.
- CPU decoding and CPU SLIC refinement are acceptable. Standard `ximgproc.SLIC` is not a CUDA SLIC implementation; do not falsely label it as GPU accelerated. Optimize its frequency separately. Optional GPU overlap/reduction operations should only be added if profiling shows a benefit after transfers; avoid unnecessary PyTorch/CuPy dependencies. No pretrained models or training.
- A GPU-only flow run must pass a real CUDA kernel smoke test before benchmarking. Explicit CUDA mode must fail with a clear error if CUDA is unavailable. Default to the verified CUDA mode for RTX 3050 experiments; any CPU comparison must be explicitly labelled. Do not promise real-time FPS or a fixed speedup until measured.
- Keep short development runs bounded: begin with 10–20 frames for GPU smoke tests, then a matched 60-frame benchmark, followed by up to 150 frames for the selected variants. Ask before launching expensive compilation or the full 1,368-frame run. Report setup time separately from processing time.

## 1. Existing project and baseline

Inspect the actual workspace and reuse existing modules and tests. Do not recreate the project.

- Workspace: `C:/CODING/rppg_btp`; project: `Temporal_Superpixel_rPPG/`.
- Input: `../vid.avi` relative to the project root; 640 x 480, 1,368 frames, 29.609362 FPS; use the proven MSMF decoding backend.
- Existing environment: `../.venv/Scripts/python.exe` (Python 3.13.13 and OpenCV contrib 5.1.0 as reported by Stage 3; verify locally).
- Reuse the exact Stage 2 initialization `outputs/stage2/first_frame_labels.npy`: 149 regions; target SLIC count 150, region size 45, ruler 10, iterations 10.
- Read `stage3.py`, `src/temporal_propagation.py`, `src/region_tracker.py`, `src/label_storage.py`, existing tests, and `outputs/stage3/stage3_summary.json` / verification report.
- Preserve all Stage 1–3 artifacts, CLI behavior, original files and dependency pins. Write new results under `outputs/stage3_1/` and use a separate entry point (e.g. `stage3_1.py`).

Previous measured baseline (reference only; rebenchmark on identical prefixes): CPU bidirectional Farneback, independent full-resolution SLIC each frame, overlap association; 0.783 processing FPS, 1,747 s processing, 1,948 s through validation; optical flow 660 s, segmentation 565 s, association 285 s. Mean transition retention 94.08%; median track lifetime two observations; 12,270 IDs total, 12,121 births after initialization; 91 tracks with observed span >=20 s; full 20-second windows contain 83/79/81 covering IDs. Many long-lived tracks are background. All 38 tests passed. The baseline is structurally valid, not established same-tissue tracking. Do not claim accuracy from retention alone.

## 2. First: prove that GPU computing actually works

Before modifying algorithms, inspect the machine:

- Enumerate adapters using PowerShell `Get-CimInstance Win32_VideoController`; run `nvidia-smi` if available (GPU model, driver, VRAM); inspect `nvcc --version` if installed. Record failures as well as successes.
- In the existing Python environment record Python version, `cv2.__version__`, `cv2.getBuildInformation()`, `cv2.cuda.getCudaEnabledDeviceCount()` where available, CUDA optical flow bindings and SLIC availability. An adapter, CUDA namespace, or driver alone is not proof of an executable CUDA kernel.
- Standard official pip OpenCV wheels are CPU-only. Do not reinstall the same wheel expecting CUDA. Do not confuse a driver-reported CUDA version with an installed toolkit.
- If a working CUDA-enabled OpenCV build exists, test GPU upload, CUDA Farneback forward and backward calculations on synthetic translated textured frames, synchronization and download. Use actual supported Python API signatures discovered locally. Verify finite flow, shape, correct direction/displacement and CPU parity within a justified tolerance. Record wall times including transfers and synchronization.
- If NVIDIA CUDA is available but the installed OpenCV lacks CUDA, investigate a compatible, trustworthy CUDA-enabled OpenCV build (matching Python ABI, driver/toolkit, contrib and MSMF requirements) or an isolated environment with a compatible GPU backend. Prefer official documentation/build instructions, not random binary wheels. Do not overwrite the working environment. Before a lengthy source compilation, large downloads, driver changes, or incompatible dependency changes, report requirements and ask for approval; do not start them automatically.
- If CUDA is not available, check whether a genuinely accelerated classical alternative (e.g. OpenCL Farneback via UMat, if the specific operation is supported) runs on the GPU. OpenCL availability or UMat alone is not proof; verify device selection and actual execution with available profiling/trace evidence. A CuPy/PyTorch operation unrelated to optical flow is not evidence that flow uses GPU.
- Do not introduce pretrained optical-flow models, deep learning, face detection, landmarks, skin thresholds or ground truth. If a classical GPU flow backend cannot be made operational safely, report the exact blocker and keep CPU optimization as a separately labelled option. Do not claim GPU success or silently fall back.
- Implement explicit `--flow-backend cpu|cuda|opencl|auto` (only expose implemented backends, clearly reject unsupported selections). Explicit GPU mode must fail fast when unavailable. `auto` must report the resolved backend and any fallback reason. Print and save backend per phase; CPU SLIC/association is acceptable and must be labelled as such.

References: https://github.com/opencv/opencv-python ; https://docs.opencv.org/5.0/main_modules/classcv_1_1cuda_1_1FarnebackOpticalFlow.html ; https://developer.nvidia.com/cuda/gpus . Check version-appropriate APIs locally.

## 3. Separate GPU speedup from tracking algorithm changes

Implement two independently testable improvements:

A. **GPU-only baseline:** keep the Stage 3 SLIC, bidirectional flow settings and association gates unchanged. Replace flow computation with the verified GPU backend, reuse buffers and flow objects, and avoid needless transfers. Preserve native coordinates, nearest-neighbour integer label handling, direction, validity checks, and FP/FB consistency. CPU and GPU algorithms need not yield bitwise identical flow; report numerical and tracking differences. This is the controlled acceleration comparison.

B. **Temporal propagation with adaptive refinement:** start with exact Stage 2 labels, then propagate existing persistent regions into the next frame using motion. Do not run full independent SLIC on every frame by default. Use a configurable periodic refresh (start with intervals 5 and 10 frames for short benchmark) plus adaptive refresh when valid-flow support, geometry/area, appearance consistency or boundary evidence degrades. Refine labels using current-frame colour/spatial evidence, adjacency and connectivity. Implement a conservative policy for holes, occlusions, competing matches, disconnected regions, splits and merges. Do not fill arbitrary pixels into an existing track simply to maintain IDs. Separate full-frame partition labels from per-pixel/region tracking validity; uncertain assignments must be marked invalid or assigned fresh IDs. Preserve never-reused IDs, no gap reconnection, and no unrelated-region concatenation. Avoid long-term drift by revalidation/refinement. Report every refresh reason and actual refresh rate. Do not call this exact IBIS; it is an optical-flow propagation/refinement baseline.

Keep original BGR frames unchanged for future RGB measurement. If flow is estimated at lower resolution as an optional speed variant, correctly scale vectors back to native coordinates and validate on synthetic translations; never reduce saved frame/label resolution. Do not change multiple settings silently. Do not weaken quality gates merely to improve lifetime numbers.

## 4. Reduce unnecessary CPU work and output overhead

Profile the existing code and optimize actual hotspots (compact label indexing, vectorized overlap/metadata reductions, avoiding redundant Lab conversions/connected-component passes when safe, avoiding repeated decoding or redundant plots). Preserve validation semantics and test equivalence. Compare OpenCV thread counts only on a short benchmark; prevent oversubscription. Cache or reuse buffers. Synchronize GPU work before timing and include host/device transfer costs. Keep sequential frame processing; do not skip frames or process only every nth frame.

Add diagnostic modes `minimal` and `full`. Minimal saves numeric label maps and essential tracking/validity metadata, manifest and summary; no huge candidate CSV, exhaustive overlay replay or full MP4 unless requested. Full retains detailed diagnostics. Benchmark equivalent output settings and report diagnostic/postprocessing costs separately. Preserve full validation for acceptance of any chosen final configuration, but do not repeatedly run expensive audits while debugging.

## 5. Benchmark plan — do not waste another hour

- Run synthetic fixtures first: stationary image, known translation, border entry/exit, occlusion/reappearance, split/merge, gradual appearance changes, and repeated refresh. Check known correspondence, valid masks, no ID reuse, no drift or accidental continuation through occlusion. Add tests comparing CPU and supported GPU flow and verifying explicit GPU failure behavior.
- Short benchmark: same first 60 consecutive frames (or a smaller initial smoke test), same input/init/parameters/output mode, warm-up excluded and separately reported. Compare existing CPU baseline, GPU-only baseline if supported, optimized CPU and optimized GPU propagation if available. Use same diagnostic mode for comparisons, repeated short timing runs where feasible, and state exact denominators. Capture GPU device/utilization/VRAM during actual flow execution (e.g. `nvidia-smi` process/compute monitoring where supported), CPU time, flow kernel time, transfer time, SLIC/refinement, association, I/O, validation and end-to-end FPS. GPU telemetry alone is insufficient: also show kernel/API execution proof. Do not fabricate timings or claim speedup from asynchronous enqueue timings.
- Advance only promising configurations to a 150-frame test. Include a short consecutive motion segment of the real video, initialized consistently within that segment and without accessing ground truth. Do not compare different clips as if equivalent.
- For persistence evaluation use a longer consecutive segment sufficient to measure a 20-second span (about 594 frames at the reported FPS), only after short benchmarks pass and with explicit user approval for this longer run if expensive. A 150-frame prefix spans only about five seconds and cannot establish 20-second persistence. Report per-window availability only for complete windows.
- **Stop after short benchmarks and report the best configuration, projected full-run cost and limitations. Do not automatically launch the 1,368-frame run.** Wait for my explicit instruction. No invented speed guarantee; a substantial end-to-end speedup is a target, not an acceptance claim.

## 6. Tracking quality metrics and acceptance

For each comparable run report mean/median ID retention, births/retirements per frame, all-ID lifetime distribution (including censoring), active count, valid pixel/region coverage, accepted IoU/support and unmatched fraction, FB errors, refresh count, and track/pixel coverage of >=5/10/20 s where observable. Include fixed-ID visualizations of the moving subject and background, not only the longest tracks. Inspect boundary drift and identity switches; use synthetic known correspondences to quantify correctness. Optional manual review of a few subject patches is for validation only, never for face/skin ROI selection or algorithm inputs. Longer background tracks or simply retaining IDs do not prove tissue tracking or physiological suitability.

Ensure every full label map is native-resolution int32, complete, nonnegative and connected per ID (or split explicitly); valid masks distinguish uncertain observations. Every accepted observation must have correct index, timestamp, lifecycle and provenance. No silently skipped frames, no reuse of retired IDs, no fabricated valid measurements. Retain Stage 3 numeric storage interface or supply a tested backwards-compatible reader. Record validity support for Stage 4. Keep raw timestamp and nominal timestamp distinctions; no ground-truth synchronization assumptions. Ground truth must not be opened, even for tuning. Verify prior outputs and original video remain unchanged.

Selection criteria: choose a configuration only if synthetic tracking correctness and structural checks pass, real-video correspondence diagnostics do not materially degrade, and measured speed/stability improve or tradeoffs are clearly justified. Set numeric goals from matched baseline measurements, not from reference pulse. Do not lower thresholds to manufacture better statistics. If results remain poor, state why and propose next focused changes. Run all existing 38 regression tests plus new tests.

## 7. Required outputs

Save `outputs/stage3_1/` with:
- `gpu_diagnostics.json` and `gpu_diagnostics.txt`: adapter, driver, environment, API checks, actual device/backend proof, fallback/blockers.
- `benchmark_comparison.csv` and `benchmark_comparison.png`: same-clip metrics and phase timings, CPU vs GPU and propagation variants.
- `tracking_stability_comparison.png`, representative fixed-ID overlays and validity maps for tested variants.
- Per-run `label_maps/` chunks + manifest and region tracking metadata (including validity and refresh reason), sufficient for future RGB extraction.
- `test_results.txt`, `stage3_1_summary.json`, `stage3_1_verification_report.md`.

In the report include exact commands, environment, code changes, tested configurations, actual GPU-executed operations vs CPU operations, measured timing including transfers, peak memory if available, tracking quality metrics and limitations, synthetic and regression results, projected full-run time clearly labelled as extrapolated, and whether the selected configuration is ready for a full run. Clearly state if GPU acceleration is blocked. Document exact reproducible CLI commands in README. Do not run Stage 4 or open ground truth.

Start now with RTX 3050 GPU/environment diagnostics and the short benchmark plan. Do not claim completion of a full-video optimization that has not actually been run.
