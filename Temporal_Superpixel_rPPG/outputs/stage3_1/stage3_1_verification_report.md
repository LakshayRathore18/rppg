> **GPU ready ? 1 December 2026 (Asia/Calcutta):** OpenCV/contrib 5.1.0 with CUDA 13.0 and sm_86 has finished compiling and is installed in `.venv-cuda`. Real bidirectional CUDA Farneback passed 20 stationary/moving synthetic pairs and CPU parity checks. A 10-frame segment of the original video completed with `backend=cuda`, no fallback, and persisted tracking validation passed. All **54 tests passed** in the CUDA environment; the preserved CPU environment passed 53 tests with the GPU test skipped. Current diagnostics independently report `gpu_ready` and exit 0. SLIC and association remain CPU operations. A matched speed benchmark has not been run.
>
> Evidence: [kernel smoke](cuda_kernel_smoke.json), [current diagnostics](gpu_ready_check/gpu_diagnostics.json), [video smoke](cuda_tracking_smoke/run_summary.json), [tests](setup/cuda_tests_20261201.txt), [telemetry](setup/cuda_smoke_telemetry_20261201.csv), [current summary](stage3_1_summary.json). The earlier summary is preserved in `setup/stage3_1_summary_before_gpu_ready_20261201.json`. Everything below is a historical checkpoint.

> **Approved setup update (30 November 2026):** The user approved CUDA installation and compilation. Official OpenCV/contrib 5.1.0 sources, an isolated Python 3.13 environment, CUDA Toolkit 13.0.2 (NVCC 13.0.88), MSVC 14.39 and Windows SDK 10.0.22621 are installed. Configuration confirms CUDA, sm_86, CUDA optical-flow bindings, ximgproc and MSMF. Compilation stops at NVCC host-platform discovery; the complete native C++ component installer is waiting for Windows administrator elevation. Actual CUDA flow execution is still unverified. **51 tests pass** in the preserved CPU environment. The earlier checkpoint below is historical; approval has already been granted and is not requested again. No benchmark or full-video optimization has completed.

# Stage 3.1 GPU setup verification checkpoint

Date: 30 November 2026, Asia/Calcutta.

**Status: blocked pending GPU setup approval. Stage 3.1 implementation is incomplete.**
This report records actual diagnostics, not a successful GPU optimization or a
tracking benchmark. No full-video run, Stage 4 or reference evaluation occurred.

## Hardware and environment

- Detected target: NVIDIA GeForce RTX 3050 6GB Laptop GPU, NVIDIA index 0
  selected by model identity, not assumed. Compute capability: **8.6**.
- UUID: `GPU-517270d7-0f7a-3f91-7fcc-1a0603d7161f`.
- PCI bus: `00000000:01:00.0`; driver **581.86**, WDDM.
- Initial query: total **6144 MiB**, free **5696 MiB**, utilization **0%**.
  These are snapshots, not measured peak working memory.
- Driver advertises CUDA 13.0 compatibility. That is not an installed toolkit.
- `nvcc --version`: executable unavailable. Standard CUDA installation directory
  absent; no CUDA environment variables found. A nonstandard install has not
  been exhaustively excluded.
- `cmake`, `cl`, `nvcc` unavailable on PATH. Standard Visual Studio `vswhere.exe`
  absent. The compiler listed in OpenCV build information describes its wheel
  builder, not proof of a locally installed compiler.
- `Get-CimInstance Win32_VideoController`: access denied in this execution
  context. NVIDIA identity remains independently available through `nvidia-smi`;
  complete adapter inventory/PNP identity is unresolved.
- NVIDIA process snapshot: Brave PID 4996 and ChatGPT PID 7656, both C+G.
  Per-process GPU memory unavailable (`N/A`) under WDDM.
- Python **3.13.13**, existing `../.venv/Scripts/python.exe`; OpenCV **5.1.0**,
  NumPy **2.5.5**. Original requirements pins remain unchanged.
- OpenCV build: CUDA modules including `cudaoptflow` unavailable; CPU SLIC and
  Media Foundation available. Full build information saved in diagnostics.

## Executable backend evidence

`cv2.cuda.getCudaEnabledDeviceCount()` returns **0**. No CUDA Farneback binding
exists in `cv2.cuda`. A real `cv2.cuda_GpuMat().upload()` attempt fails with
OpenCV error **-216: No CUDA support**, stating the library was compiled without
CUDA support. Consequently no CUDA flow kernel, transfers, GPU peak memory,
parity, speedup or processing FPS has been measured.

OpenCL is available and enabled; the selected device identifies as the NVIDIA
RTX 3050 with driver 581.86. A bounded UMat Farneback probe on synthetic
640 x 480 textured images translated by (+3,+2) returned finite flow with
interior median (2.9997768402, 1.9998511076) pixels. One call including first-use
initialization, synchronization and download took **3.3125264 seconds**.
This was an exploratory forward-flow call, not a matched benchmark. No kernel
trace/profiler evidence was captured. UMat permits fallback, so this is
**not accepted as proof of GPU optical flow** and no OpenCL backend is advertised.

The official [OpenCV Python repository](https://github.com/opencv/opencv-python)
describes its prebuilt packages as CPU-only. Reinstalling the same wheel is not
a remedy. Build options are documented in the official
[OpenCV configuration reference](https://docs.opencv.org/4.x/db/d05/tutorial_config_reference.html).

## Changes and verification

- Added `stage3_1.py`: diagnostics-only CLI, machine-readable/text capture,
  identity-based RTX selection and explicit blocked exit **2**. PowerShell may
  display its enclosing failed command as exit 1. No automatic CPU fallback.
  Existing output protection prevents accidentally overwriting diagnostics.
- Added `tests/test_stage3_1_diagnostics.py`: nonzero-index target selection,
  missing-target rejection and ambiguous-target rejection.
- Updated README with the exact supported diagnostics invocation and limitations.
- Existing Stage 3 flow, association, storage, CLI and algorithm settings unchanged.
- **41 tests passed in 3.724 seconds**, including all 38 prior tests and three
  new device-selection tests. Complete output: `test_results.txt`.
- **112 SHA256 checks passed** against existing Stage 3 provenance: original
  video, 15 original Python files, 70 full-run output artifacts and 26 Stage 1/2
  outputs. Details: `preservation_checks.json`. Stage 3 summary/report and debug
  artifacts were not covered by these pre-existing hash comparisons and were
  not modified. README was intentionally updated.
- Original `ground_truth.txt` was never opened or hashed. Regression tests use
  their own synthetic fixtures. No original frames were altered.

## Commands executed

At workspace root:

```powershell
Get-CimInstance Win32_VideoController | Select-Object Name,PNPDeviceID,DriverVersion,AdapterRAM | Format-List
nvidia-smi --query-gpu=index,name,driver_version,memory.total,memory.free,utilization.gpu --format=csv
nvidia-smi --query-gpu=index,name,uuid,pci.bus_id,compute_cap,driver_version,memory.total,memory.free,utilization.gpu --format=csv
nvidia-smi
nvcc --version
Get-Command cmake,cl,nvcc,python -ErrorAction SilentlyContinue
Get-ChildItem Env:CUDA*
```

At project root:

```powershell
..\.venv\Scripts\python.exe stage3_1.py --diagnostics-only
..\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Additional Python snippets were executed through PowerShell here-strings into
the existing interpreter: build/API inspection, CUDA upload, synthetic UMat
probe, artifact hashes, and JSON/report generation. These were diagnostic
snippets, not saved tracking algorithms. The committed diagnostic entry point
reproduces hardware/build checks; it intentionally does not rerun the exploratory
UMat flow probe. No packages or toolchains were downloaded or installed.

## Concrete proposed setup — approval required before execution

1. Install official Visual Studio 2022 Build Tools with C++ desktop workload,
   Windows SDK and a CUDA-supported MSVC toolset. Use the CUDA compiler support
   table to select the toolset explicitly; do not assume the newest MSVC works.
2. Install official CUDA Toolkit **13.0 Update 2** development components,
   retaining driver 581.86; verify that exact combination before building.
   Do not install a driver automatically. Check installation using NVIDIA's
   [versioned Windows guide](https://docs.nvidia.com/cuda/archive/13.0.2/cuda-installation-guide-microsoft-windows/index.html)
   and `nvcc --version`. Install CMake if absent.
3. Create isolated workspace `.venv-cuda` using existing Python 3.13.13's base
   interpreter; retain `.venv` and its pins. Install compatible pinned NumPy and
   Matplotlib there. Record the interpreter, import library and NumPy include
   paths. If source configuration rejects this ABI, stop and present a compatible
   Python alternative before creating it.
4. Obtain matching official **5.1.0** source tags from
   [opencv](https://github.com/opencv/opencv) and
   [opencv_contrib](https://github.com/opencv/opencv_contrib). Verify tag/commit
   identity and availability before large downloads. No random CUDA wheels.
5. Configure an isolated Release build with `WITH_CUDA=ON`,
   `CUDA_ARCH_BIN=8.6` (verify the actual generated `sm_86` flags),
   `OPENCV_EXTRA_MODULES_PATH` pointing at the matching contrib modules,
   `WITH_MSMF=ON`, `BUILD_opencv_python3=ON`, `BUILD_TESTS=OFF`,
   `BUILD_PERF_TESTS=OFF`, `BUILD_EXAMPLES=OFF`, and explicit isolated Python
   executable/library/NumPy paths. Required modules: core, imgproc, imgcodecs,
   video, videoio, python3, cudev, cudaarithm, cudaimgproc, cudaoptflow, ximgproc
   plus their resolved dependencies. No DNN/CUDNN requirement.
6. Review CMake configuration for actual CUDA optical-flow/Python bindings,
   ximgproc and MSMF, toolkit/compiler compatibility, ABI and sm_86. Only then
   compile with bounded parallelism. Setup time/disk use are unmeasured; building
   may take hours and several GB. Installation/download sizes are not fabricated.
7. Import only this isolated build, resolve CUDA ordinal by device identity,
   and pass bidirectional textured translation/stationary tests with synchronized
   downloads, finite flow, direction/displacement and CPU parity checks. Capture
   NVIDIA telemetry during actual kernels. A successful configuration alone is
   not acceptance.

No source download, build, new environment or installation above was executed.

## Bounded benchmark plan after setup approval and kernel verification

Begin with 10–20 consecutive native-resolution MSMF frames. Reuse two resident
grayscale buffers and float32 flow buffers. CPU SLIC and association remain
explicitly CPU operations. Explicit CUDA mode must fail rather than fallback.

Implement a separate GPU-only baseline with unchanged Stage 3 gates and SLIC,
then propagation/refinement variants at refresh intervals 5 and 10. Implement
and test validity masks, adaptive refresh causes, appearance/boundary checks,
holes, connectivity, occlusions, never-reused IDs and immediate retirement
before comparing persistence. These algorithms are **not yet implemented**.

Compare the same 60 consecutive frames, initialization, diagnostic mode and
thresholds across CPU baseline, verified CUDA-only baseline, optimized CPU and
CUDA propagation. Exclude and report warm-up; separate synchronized flow,
transfer, SLIC/refinement, association, I/O, validation and total wall time.
Use repeated bounded measurements and short thread-count trials. Advance only
promising configurations to 150 frames and a consistently initialized consecutive
motion segment. Full numeric/structural validation remains mandatory.

Report retention, births/retirements, all-ID lifetimes and censoring, valid
coverage, accepted overlap/support, FB errors and refresh reasons alongside
fixed-ID subject/background overlays. No 20-second persistence claim is possible
from a 150-frame prefix. A >=594-frame persistence run and the full 1368-frame
run require separate explicit approval. Stop after short benchmarks.

## Output inventory and unresolved requirements

Generated now: `gpu_diagnostics.json`, `gpu_diagnostics.txt`, `test_results.txt`,
`preservation_checks.json`, `stage3_1_summary.json`, and this report, all under
`outputs/stage3_1/`.

Benchmark CSV/plots, tracking comparisons, per-run labels/validity metadata and
overlays were **not generated**, because no accepted GPU backend or new tracking
implementation exists yet. No placeholder performance files or invented results
were produced. Backend CLI, minimal/full diagnostics, adaptive refinement and
new tracking fixtures remain pending. Existing 38 regressions do not establish
correctness of unimplemented Stage 3.1 algorithms.

**Selected configuration: none. Full-run readiness: not established. Projected
full-run time: unavailable without matched measurements. GPU acceleration:
blocked in the existing environment.** Approval is needed for the concrete
isolated CUDA build proposal above, as required by the Stage 3.1 prompt itself.
