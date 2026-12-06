# Stage 8 quality-weighted signal fusion

Reconciled 12 frozen Stage 7 decisions and 14 selected-region rows. The full original CPU Stage 3 source contains 1,368 frames, 204,781 observations and 12,270 persistent IDs at 29.609362 FPS.

## Primary window outcomes

| Window (s) | Method | Population | Selected IDs | Retained IDs | Anchor | Valid / expected | Status or reason |
|---|---|---|---|---|---:|---:|---|
| 0–20 | POS | native | 68, 80 | 68, 80 | 68 | 593 / 593 | valid |
| 0–20 | POS | paired | — | — | — | 0 / 593 | paired_unavailable_chrom_hann_zero_endpoint |
| 0–20 | CHROM | native | — | — | — | 0 / 593 | chrom_hann_zero_endpoint |
| 0–20 | CHROM | paired | — | — | — | 0 / 593 | chrom_hann_zero_endpoint |
| 10–30 | POS | native | — | — | — | 0 / 592 | no_group_with_minimum_distinct_ids |
| 10–30 | POS | paired | — | — | — | 0 / 592 | no_group_with_minimum_distinct_ids |
| 10–30 | CHROM | native | — | — | — | 0 / 592 | insufficient_disjoint_dominance + ambiguous_competing_groups |
| 10–30 | CHROM | paired | — | — | — | 0 / 592 | insufficient_disjoint_dominance + ambiguous_competing_groups |
| 20–40 | POS | native | 80, 5425 | 80, 5425 | 80 | 592 / 592 | valid |
| 20–40 | POS | paired | 80, 5425 | 80, 5425 | 80 | 592 / 592 | valid |
| 20–40 | CHROM | native | 145, 137, 9, 115 | 145, 115 | 145 | 592 / 592 | valid |
| 20–40 | CHROM | paired | 145, 137, 9, 115 | 145, 115 | 145 | 592 / 592 | valid |

Primary values are dimensionless. A linear least-squares trend was removed and each nondegenerate residual was divided by its population standard deviation. The highest-weight valid region anchored zero-lag Pearson correlation. Absolute correlation of at least 0.20 passed the gate, with a rounding tolerance of 1e-12. At least two distinct coherent regions were required. Retained Stage 7 weights were divided by their retained mass.

| Window (s) | Method | Population | Weight mass | Effective count | RMS | Cancellation ratio | Weighted r before / after |
|---|---|---|---:|---:|---:|---:|---:|
| 0–20 | POS | native | 1.000 | 1.961 | 0.824 | 0.824 | 0.345 / 0.345 |
| 20–40 | POS | native | 1.000 | 2.000 | 0.796 | 0.796 | 0.267 / 0.267 |
| 20–40 | POS | paired | 1.000 | 2.000 | 0.796 | 0.796 | 0.267 / 0.267 |
| 20–40 | CHROM | native | 0.498 | 1.868 | 0.796 | 0.796 | -0.211 / 0.211 |
| 20–40 | CHROM | paired | 0.498 | 1.868 | 0.796 | 0.796 | -0.211 / 0.211 |

Pairwise correlations after polarity correction were averaged with weight products over distinct retained pairs. Cancellation ratio divides fused RMS by the final-weighted sum of constituent RMS values. High coherence can arise from shared background motion or illumination. The synthetic shared-motion test passed the gate.

## Diagnostics

| Native window | Method | Correlations to anchor by ID | Quality RMS | Uniform RMS | Unaligned RMS | Concentration of primary vs constituent range |
|---|---|---|---:|---:|---:|---|
| 0–20 s | POS | 68 (1.000), 80 (0.345) | 0.824 | 0.820 | 0.824 | 0.398 vs 0.319–0.378 (above range) |
| 20–40 s | POS | 80 (1.000), 5425 (0.267) | 0.796 | 0.796 | 0.796 | 0.300 vs 0.186–0.310 (within range) |
| 20–40 s | CHROM | 145 (1.000), 137 (-0.062), 9 (-0.142), 115 (-0.211) | 0.796 | 0.778 | 0.471 | 0.354 vs 0.151–0.275 (above range) |

Uniform weighting uses the same signed retained traces. The unaligned diagnostic uses all frozen selections with their original weights wherever every region can be normalized. No lag or additional primary filter was applied. PSD uses the Stage 6 linear-detrend Hann periodogram over the 0.7–3.5 Hz diagnostic band.

## Availability and timeline

| Experiment | Valid / planned | Valid / common planned | Algorithmically unavailable | Selection rejected | Fusion rejected | Valid timeline frames |
|---|---:|---:|---:|---:|---:|---:|
| pos/native | 2 / 3 | 1 / 2 | 0 | 1 | 0 | 1185 |
| pos/paired | 1 / 3 | 1 / 2 | 1 | 1 | 0 | 592 |
| chrom/native | 1 / 3 | 1 / 2 | 1 | 1 | 0 | 592 |
| chrom/paired | 1 / 3 | 1 / 2 | 1 | 1 | 0 | 592 |

The only common valid paired window was [20,40) s (592 samples). Both methods abstained in [10,30). In [20,40), the selected-ID intersection was zero and the Stage 7 group centers differed by 0.600 Hz. The difference remains an unresolved disagreement.

Timeline values come from accepted authoritative windows. A rejected overlapping window contributes zero observations while any accepted window retains its own samples. Single-contributor segments restart at a handoff, including consecutive frames from touching windows. Frames with multiple accepted contributors are marked ambiguous and kept as separate observations in the per-window table. Frames 1185–1367 are unavailable. Stage 9 can use each valid window independently.

## Retrospective spatial review

The frozen waveform tables were hashed before the representative label maps were rendered. Exact matching source images for frames 296 and 888 were unavailable in the saved frame set. The plots show label geometry and retention.

- At frame 888 all four CHROM regions appear outside the subject outline. Retained IDs 145 and 115 look like lower-left background. Excluded ID 137 lies beside 145 at the lower-left edge, and excluded ID 9 lies at the upper edge.
- At frame 888 retained POS ID 5425 appears to follow the upper cheek and temple near the outer face boundary. The map cannot establish skin coverage.

These are visual impressions from the saved label boundaries. Actual tissue identity and pulse origin remain indeterminate.

- [POS labels at source frame 296](plots/spatial_pos_frame_0296.png)
- [POS labels at source frame 888](plots/spatial_pos_frame_0888.png)
- [CHROM labels at source frame 888](plots/spatial_chrom_frame_0888.png)

## Verification and reproducibility

Independently reloaded the saved tables and reconciled 7,108 window sample rows, 5,472 full-timeline rows, original and final weights, exact timestamps, weighted sums, missing values and segment boundaries. Verified 13 input hashes before and after execution. The reference-file access guard was active.

All **102 regression tests** passed in **7.271 s**. The separate synthetic smoke passed in **0.758 s**. [Test log](test_results.txt)

| Phase | Seconds |
|---|---:|
| loading and exact handoff checks | 9.128 |
| fusion and spectral diagnostics | 0.235 |
| table exports and freeze | 0.645 |
| plotting | 3.281 |
| validation | 0.889 |
| overall before reports | 14.181 |

```powershell
..\.venv-cuda\Scripts\python.exe stage8.py --test-results C:\Users\Lakshay\AppData\Local\Temp\rppg_stage8_regression_and_smoke.txt
```

Source changes are `stage8.py`, `src/signal_fusion.py`, `tests/test_signal_fusion.py` and the README Stage 8 section.

Structural pass covers one video with limited common coverage. Polarity, spectral concentration and cancellation are descriptive diagnostics. The optional anchor-only trace and additional diagnostic filter were omitted. Spatial plots use verified label maps alone.

[Output and hash manifest](stage8_summary.json) · [Frozen settings](stage8_config.json) · [Window samples](fused_window_signals.csv.gz) · [Timeline](fused_timeline.csv) · [Overview](plots/fusion_overview.png)
