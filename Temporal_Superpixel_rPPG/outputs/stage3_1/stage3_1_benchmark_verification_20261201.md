# Stage 3.1 benchmark verification — 1 December 2026

All eight configurations completed on identical consecutive source frames 0–149 at native 640 × 480 resolution using `.venv-cuda`, OpenCV 5.1.0 and four CPU threads. Each run passed persisted geometry, lifecycle, map hash and timeline validation. CUDA was explicitly requested for CUDA runs; every run reports no fallback. No ground truth was opened. No full-video run or Stage 4 work was performed.

## Speed and GPU measurements

| Configuration | Flow compute s | Flow with transfers s | Pipeline s | Whole process s | FPS | GPU mean % | GPU peak % | Sampled peak VRAM MiB |
|---|---|---|---|---|---|---|---|---|
| cpu_baseline_r5_repeat1 | 43.897 | 44.092 | 204.410 | 230.256 | 0.734 | 6.099 | 50.000 | 352.000 |
| cuda_baseline_r5_repeat1 | 12.460 | 13.434 | 174.417 | 200.289 | 0.860 | 11.934 | 95.000 | 618.000 |
| cpu_propagation_r5_repeat1 | 43.895 | 44.096 | 171.346 | 201.173 | 0.875 | 8.092 | 54.000 | 379.000 |
| cuda_propagation_r5_repeat1 | 12.127 | 13.080 | 129.840 | 158.269 | 1.155 | 10.038 | 100.000 | 570.000 |
| cpu_propagation_r10_repeat1 | 42.542 | 42.739 | 162.788 | 194.073 | 0.921 | 11.659 | 82.000 | 485.000 |
| cuda_propagation_r10_repeat1 | 12.726 | 13.748 | 137.658 | 169.227 | 1.090 | 11.400 | 90.000 | 355.000 |
| cpu_propagation_r15_repeat1 | 44.032 | 44.230 | 165.311 | 189.602 | 0.907 | 2.271 | 41.000 | 331.000 |
| cuda_propagation_r15_repeat1 | 11.086 | 12.112 | 136.340 | 169.128 | 1.100 | 14.851 | 88.000 | 511.000 |

Flow compute uses synchronized forward and backward Farneback calls for 149 transitions. Flow total adds grayscale conversion, upload and download. Pipeline time excludes two warm-up flow calls and post-run validation; whole-process time includes startup, provenance hashing, warm-up, validation and telemetry polling. FPS is 150 / pipeline seconds. Timings overlap in phase breakdowns and must not all be added together.

NVIDIA telemetry is sampled approximately every 0.25 s plus query overhead during the subprocess lifetime. Mean/peak utilization and peak memory are whole-device samples including other applications, not process-exclusive readings or a guaranteed instantaneous VRAM maximum. CPU runs can therefore also show GPU activity. Raw telemetry, exact commands and execution logs accompany each run.

CUDA baseline flow-compute speedup is 3.52×; pipeline speedup is 1.17×. Remaining SLIC, propagation checks, association, storage and validation use CPU work.

## Stability and propagation

| Configuration | Retention | Median lifetime frames | Mean lifetime frames | New IDs | Retirements | Valid pixel coverage | Accepted MC IoU | SLIC refreshes |
|---|---|---|---|---|---|---|---|---|
| cpu_baseline_r5_repeat1 | 0.942 | 2.000 | 15.400 | 1309 | 1305 | 0.858 | 0.821 | 149 |
| cuda_baseline_r5_repeat1 | 0.941 | 2.000 | 15.379 | 1311 | 1307 | 0.858 | 0.821 | 149 |
| cpu_propagation_r5_repeat1 | 0.820 | 2.000 | 4.808 | 6778 | 6774 | 0.966 | 0.964 | 30 |
| cuda_propagation_r5_repeat1 | 0.820 | 2.000 | 4.792 | 6824 | 6820 | 0.966 | 0.964 | 30 |
| cpu_propagation_r10_repeat1 | 0.814 | 2.000 | 4.811 | 7653 | 7518 | 0.978 | 0.978 | 16 |
| cuda_propagation_r10_repeat1 | 0.812 | 2.000 | 4.835 | 7600 | 7596 | 0.979 | 0.977 | 15 |
| cpu_propagation_r15_repeat1 | 0.812 | 2.000 | 4.954 | 7600 | 7596 | 0.984 | 0.982 | 11 |
| cuda_propagation_r15_repeat1 | 0.814 | 2.000 | 4.964 | 7756 | 7635 | 0.986 | 0.983 | 10 |

Baseline names include an unused `r5` CLI argument; baseline SLIC runs every transition regardless of that argument. The initial partition is reused identically from Stage 2 for all configurations.

| Configuration | New IDs smaller than 25 pixels | New IDs per transition | Refresh reasons (can overlap) |
|---|---|---|---|
| cpu_baseline_r5_repeat1 | 0 | 8.79 | {'baseline_every_frame': 149} |
| cuda_baseline_r5_repeat1 | 0 | 8.80 | {'baseline_every_frame': 149} |
| cpu_propagation_r5_repeat1 | 4592 | 45.49 | {'periodic': 29, 'area_or_anchor_degradation': 3} |
| cuda_propagation_r5_repeat1 | 4626 | 45.80 | {'periodic': 29, 'area_or_anchor_degradation': 2} |
| cpu_propagation_r10_repeat1 | 5295 | 51.36 | {'periodic': 12, 'area_or_anchor_degradation': 4} |
| cuda_propagation_r10_repeat1 | 5266 | 51.01 | {'periodic': 14, 'area_or_anchor_degradation': 1} |
| cpu_propagation_r15_repeat1 | 5276 | 51.01 | {'periodic': 9, 'area_or_anchor_degradation': 2} |
| cuda_propagation_r15_repeat1 | 5412 | 52.05 | {'periodic': 8, 'area_or_anchor_degradation': 2} |

The propagation variant backward-warps existing IDs, rejects inconsistent motion/appearance/area/anchor support, and partitions valid propagated regions plus disconnected invalid holes. SLIC refreshes at the configured interval or earlier on degradation. Actual refresh counts and reasons are recorded, so the intervals are maximum periodic gaps rather than guarantees of fixed schedules.

New IDs and retirements measure fragmentation proxies, not proven anatomical identity errors. Tiny-hole births are quantified in `fragmentation_detail.json`. Lifetimes include every ID, including tiny and censored tracks. Coverage is accepted predecessor-consistent tracked pixels, not merely partition completeness (all partitions cover the frame). IoU is motion-compensated and accepted-match-only; it is conditional on successful association. Propagated shapes are compared with their own warped predecessors, which can inflate IoU without establishing faithful tissue boundaries. High coverage/IoU must be assessed alongside births and lifetimes.

## Selected configuration

**Use CUDA with the every-frame SLIC baseline as the conservative Stage 3.1 default for review.** Propagation reduces segmentation work, but its fragmentation and lifetime costs must justify the speed gain. The baseline offers verified GPU speedup with the existing partition behavior and avoids promoting high propagation IoU alone as evidence of stability. This selection is provisional for this short segment, not physiological validation or full-video approval.

Every tested CUDA propagation interval creates at least 5.21× as many new IDs as the CUDA baseline. Their best mean lifetime is 4.96 observations, versus 15.38 for the baseline. Before promoting propagation, investigate local repair/merging of invalid hole components and stable region granularity while retaining explicit invalidity masks; do not merge holes into existing tracks merely to inflate retention.

## Verification and limits

- All 130 pre-existing Stage 3 artifacts match their pre-benchmark SHA256 hashes; see preservation manifests.
- Minimal diagnostics: first/last samples, numeric metadata and compressed label/validity maps required for validation; no dense candidate logs or intermediate sample overlays.
- 54 regression tests passed before benchmarking, including real CUDA translation/parity verification.
- One measurement per configuration, fixed sequential order; cache, thermal and background-app effects remain. No confidence interval or timing-repeatability claim is made.
- Only one 150-frame prefix was evaluated; motion diversity and long-term lifetimes remain unverified. No ground truth was used for tuning or selection.
- Benchmark CSV, plots, per-run summaries, fragmentation detail and raw telemetry are in `benchmarks150_20261201/`. Stop here for review before longer runs.
