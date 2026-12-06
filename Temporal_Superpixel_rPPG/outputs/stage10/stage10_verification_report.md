# Stage 10 reference evaluation

This evaluation uses one recording and the frozen Stage 8 and Stage 9 outputs. The reference SHA-256 matches the file recorded in Stage 1.

**Assumption A.** Reference seconds and video seconds share a nominal zero origin. Physical synchronization and same-subject provenance are unverified. No offset or drift correction was fitted. All BPM errors are conditional on this assumption and use mean reported HR as the comparison target.

## Timing and reference construction

The original three rows contain 1,368 samples each. Reference time spans 0.000–46.234 s. The video decoder span is 46.1678303 s and the nominal span is 46.1678303 s. The reference span exceeds the nominal span by 66.170 ms.

The largest raw reference interval was 0.157 s. The median interval was 0.035 s. Duplicate-time interval count was 1. Same-index reference versus nominal-clock timestamp differences had a maximum absolute value of 294.868 ms. These offsets are timing diagnostics.

Whole-record reported HR ranged from 106 to 116 BPM, with a sample mean of 112.2739 BPM. There were 0 nonfinite values across the three rows.

- At 29.023 s, observations 857, 858 (zero-based) reported 108.0, 108.0 BPM. The derived HR value is 108.000 BPM. Original observations were preserved.

The primary policy averages exact duplicate HR observations in a derived series, interpolates the exact window boundary values, and integrates the piecewise-linear HR curve. An interpolated boundary is a limit of integration. The raw sample count uses half-open membership. Unsupported boundaries or a supporting interval over 0.25 s prevent primary evaluation. A1 averages original finite timestamp-selected samples and retains duplicates. A2 averages the same-index samples under an unverified index-pairing hypothesis.

| Window (s) | Raw / unique reference samples | Largest supporting gap (s) | A weighted BPM | A1 BPM (Δ vs A) | A2 BPM (Δ vs A) |
|---|---:|---:|---:|---:|---:|
| 0–20 | 589 / 589 | 0.157 | 112.367 | 112.376 (+0.009) | 112.380 (+0.013) |
| 10–30 | 593 / 592 | 0.054 | 111.014 | 111.019 (+0.005) | 111.006 (-0.008) |
| 20–40 | 591 / 590 | 0.131 | 112.524 | 112.507 (-0.018) | 112.533 (+0.009) |

## Window errors under Assumption A

| Window (s) | Method | Population | Prediction BPM | Reference BPM | Signed error BPM | Absolute error BPM | Status or reason |
|---|---|---|---:|---:|---:|---:|---|
| 0–20 | POS | native | 98.864 | 112.367 | -13.503 | 13.503 | evaluable |
| 0–20 | POS | paired | — | 112.367 | — | — | paired_unavailable_chrom_hann_zero_endpoint |
| 0–20 | CHROM | native | — | 112.367 | — | — | chrom_hann_zero_endpoint |
| 0–20 | CHROM | paired | — | 112.367 | — | — | chrom_hann_zero_endpoint |
| 10–30 | POS | native | — | 111.014 | — | — | no_group_with_minimum_distinct_ids |
| 10–30 | POS | paired | — | 111.014 | — | — | no_group_with_minimum_distinct_ids |
| 10–30 | CHROM | native | — | 111.014 | — | — | insufficient_disjoint_dominance + ambiguous_competing_groups |
| 10–30 | CHROM | paired | — | 111.014 | — | — | insufficient_disjoint_dominance + ambiguous_competing_groups |
| 20–40 | POS | native | 111.035 | 112.524 | -1.489 | 1.489 | evaluable |
| 20–40 | POS | paired | 111.035 | 112.524 | -1.489 | 1.489 | evaluable |
| 20–40 | CHROM | native | 75.024 | 112.524 | -37.500 | 37.500 | evaluable |
| 20–40 | CHROM | paired | 75.024 | 112.524 | -37.500 | 37.500 | evaluable |

| Method | Scope | Predictions / planned | Reference / planned | Error n | MAE | RMSE | Bias |
|---|---|---:|---:|---:|---:|---:|---:|
| POS | native all planned | 2 / 3 | 3 / 3 | 2 | 7.496 | 9.606 | -7.496 |
| POS | native common planned | 1 / 2 | 2 / 2 | 1 | 1.489 | 1.489 | -1.489 |
| POS | paired matched common | 1 / 2 | 2 / 2 | 1 | 1.489 | 1.489 | -1.489 |
| CHROM | native all planned | 1 / 3 | 3 / 3 | 1 | 37.500 | 37.500 | -37.500 |
| CHROM | native common planned | 1 / 2 | 2 / 2 | 1 | 37.500 | 37.500 | -37.500 |
| CHROM | paired matched common | 1 / 2 | 2 / 2 | 1 | 37.500 | 37.500 | -37.500 |

Bias is prediction minus reference. Error summaries with one evaluable window have MAE and RMSE equal to the absolute error for that window. The two native POS windows and the single native CHROM window represent different coverage. Each paired metric uses the same matched rows. The dataset is insufficient for HR correlation, significance tests, confidence intervals, or limits of agreement.

## Matched comparison

- [10,30) s was unevaluable. POS status was `selection_rejected`, CHROM status was `selection_rejected`, and reference status was `available`.
- [20,40) s used a 112.524 BPM reference. POS signed error was -1.489 BPM and CHROM signed error was -37.500 BPM. The difference in absolute errors (POS minus CHROM) was -36.011 BPM.

The first window has native POS coverage. CHROM's Hann endpoint leaves its first window and the corresponding paired experiment unavailable. The Stage 7 abstentions in the middle window are preserved. The final 183 video frames lie outside the planned 20-second grid. Identical native and paired rows are duplicate views of the same observations.

## Waveforms and interpretation

The waveform figure overlays each valid native window with original PPG observations on their respective timestamps under Assumption A. Each trace is standardized independently for display. Relative polarity is unknown. Waveform correlation, waveform RMSE, reference-based SNR, the optional reference PPG frequency estimate and uniform-weight error comparisons were omitted. The reference PPG was used for the display only.

The Stage 8 label map made the retained CHROM regions look like background. Shared background motion or lighting is a possible explanation for that window's discrepancy. Tissue identity, tracking drift and acquisition synchronization remain unresolved. This run supplies one common evaluable window for an exploratory comparison. Broader performance and physiological validity remain unestablished.

## Verification

All **117 regression tests passed in 15.165 s**. The separate synthetic smoke passed in **0.003 s**. [Test log](test_results.txt)

Reloaded all five CSV outputs and verified 13 input hashes before and after the run. The Stage 8/9 handoff was reconciled on all twelve keys, including exact frame times and missing estimates.

A separate audit independently parsed the original reference, integrated the three window means, recomputed the reported errors and coverage, and checked the frozen Stage 8/9 and final output hashes.

| Phase | Seconds |
|---|---:|
| handoff and input identity | 1.138 |
| reference parsing and window integration | 0.072 |
| evaluation | 0.001 |
| export | 0.011 |
| plotting | 2.907 |
| validation | 0.139 |
| overall before reports | 4.267 |

```powershell
..\.venv-cuda\Scripts\python.exe stage10.py --ground-truth ..\ground_truth.txt --test-results C:\Users\Lakshay\AppData\Local\Temp\rppg_stage10_regression_and_smoke.txt
```

Source changes are `stage10.py`, `src/evaluation.py`, `tests/test_evaluation.py` and the README Stage 10 section.

[Manifest](stage10_summary.json) · [Configuration](stage10_config.json) · [Reference windows](reference_windows.csv) · [Reference timing](reference_timing_diagnostics.json) · [Evaluation rows](evaluation_windows.csv) · [Metrics](evaluation_metrics.csv) · [Paired comparison](paired_comparison.csv) · [Sensitivity](alignment_sensitivity.csv) · [HR plot](plots/hr_comparison.png) · [Absolute error plot](plots/absolute_error.png) · [Coverage plot](plots/coverage.png)

[Waveform diagnostic](plots/waveform_diagnostic.png)
