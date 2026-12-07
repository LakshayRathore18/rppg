# V2.04 verification · POS peak selection

**Retain V2.03 P1.** The preregistered S2 selector increased primary matched MAE from **5.17 to 6.34 BPM** on 16 contact-supported windows. S1 reached **5.20 BPM**, with one additional window within 5 BPM. Neither selector passed its development screen. All three resolved 18/18 primary and 15/15 secondary windows.

## Primary contact FFT results

The table gives MAE in BPM, with the number of jointly supported windows in parentheses. Counts differ for Face ROI POS. See the next table for exact paired comparisons.

| Recording | Planned / contact FFT | P0 | S0 (P1 replay) | S1 | S2 | Face ROI POS | G2 CHROM |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Original | 3 / 3 | 27.09 (3) | 6.09 (3) | 13.29 (3) | 14.36 (3) | 6.01 (3) | 14.24 (3) |
| `recording_02` | 5 / 5 | 0.17 (5) | 0.17 (5) | 0.70 (5) | 0.70 (5) | 0.17 (5) | 0.17 (5) |
| `subject_01_placeholder` | 5 / 3 | 29.34 (3) | 15.26 (3) | 9.06 (3) | 14.06 (3) | 2.86 (2) | 23.34 (3) |
| `subject_04_placeholder` | 5 / 5 | 18.56 (5) | 3.56 (5) | 2.52 (5) | 2.52 (5) | 1.67 (4) | 3.04 (5) |
| Pooled | 18 / 16 | 16.43 (16) | 5.17 (16) | 5.20 (16) | 6.34 (16) | 2.23 (14) | 8.05 (16) |
| Equal-recording MAE | | 18.79 | 6.27 | 6.39 | 7.91 | 2.68 | 10.20 |

| Selector | Exact match with Face ROI POS | Exact match with G2 CHROM |
| --- | ---: | ---: |
| S0 | 5.44 vs 2.23 BPM (14) | 5.17 vs 8.05 BPM (16) |
| S1 | 5.49 vs 2.23 BPM (14) | 5.20 vs 8.05 BPM (16) |
| S2 | 6.79 vs 2.23 BPM (14) | 6.34 vs 8.05 BPM (16) |

Face ROI POS resolved 16/18 primary windows and 12/15 secondary windows. G2 CHROM resolved all planned windows and serves as a frozen comparison. Each primary selector had two additional jointly supported windows relative to Face ROI POS. Primary RMSE was 11.33, 10.43 and 13.28 BPM and bias was −4.52, −1.59 and −4.59 BPM for S0, S1 and S2 respectively. The within-5 counts were 12/16, 13/16 and 12/16 jointly supported and 12/18, 13/18 and 12/18 planned. Against S0, both S1 and S2 gained on three primary windows, lost on four and tied on nine exact matches.

On the overlapping secondary grid, 13/15 had contact FFT and all were jointly supported for the selectors. Matched MAE was 6.26, 4.25 and 5.61 BPM respectively, compared with P0 at 12.03 BPM. Within-5 counts were 9/15, 9/15 and 10/15 planned. Both selectors regressed on `recording_02` from 0.17 to 0.70 BPM. S1 also lost a previously within-5 rate on `subject_04_placeholder` [11,31). The secondary grid shares observations with the primary grid. The frozen 0.878 s contact gap left two windows per grid unsupported. Physical synchronization and independent-subject validation remain unverified.

- [Native per-recording and pooled metrics](evaluation/metrics.csv)
- [Exact paired metrics and coverage differences](evaluation/matched_metrics.csv)
- [Per-window errors and contact target sensitivities](evaluation/per_window_errors.csv)
- [Primary error and coverage](evaluation/primary_error_and_coverage.png)

## Prospective development screen

| Requirement | S1 | S2 |
| --- | --- | --- |
| Lower pooled primary matched MAE | Fail | Fail |
| Lower primary matched MAE on at least two recordings | Pass · subject 01 and subject 04 | Pass · subject 01 and subject 04 |
| Preserve primary coverage on every recording and pooled | Pass | Pass |
| Preserve primary within-5/planned count | Pass | Pass |
| Preserve historical synthetic pulse-present correctness | Pass · 8 vs 8 | Fail · 7 vs 8 |
| No increase in historical synthetic false resolutions | Pass · 1 vs 1 | Pass · 1 vs 1 |

S1 recovered one previously incorrect primary window and lost none of the previously correct ones. S2 recovered one and lost one. Both selectors retained two primary windows without a candidate within 5 BPM of the contact FFT. These target-proximity checks were computed after sealing.

- Original [0,20) accounted for most of the primary regression. Both selectors moved from 98.4 to 76.8 BPM against 110.89 BPM despite reference-near group candidates at 108.0 and 111.0 BPM. S1 and S2 favored 76.8 BPM by 0.00396 and 0.00537 over their best candidates separated by more than 6 BPM.
- Original [10,30) isolated a regression caused by the penalty. With a 104.90 BPM target, S0 and S1 selected 102.0 BPM. S2 favored 111.0 BPM by 0.00400 after penalizing 102.0 BPM more heavily.
- `subject_04_placeholder` [20,40) improved from 126.0 to 132.0 BPM against 131.80 BPM for both selectors. The S2 score at 132.0 BPM exceeded the score at 126.0 BPM by only 0.00079. The exported margin of 0.00421 uses the 123.0 BPM runner-up because the two higher-scoring peaks are separated by 6 BPM.
- `subject_01_placeholder` [10,30) had no candidate within 5 BPM of 119.81 BPM. S1 preferred 141.0 BPM and S2 preferred 81.0 BPM. Selection alone did not restore a supported rate.

Across both grids the median separated score margins were 0.02632 for S1 and 0.01504 for S2. The smallest were 0.00202 and 0.00112 respectively. They describe the spacing between scores and have no calibrated confidence interpretation. [Candidate transitions](evaluation/candidate_transitions.csv) · [Fixed first-primary-window scores](evaluation/first_primary_candidates.png)

## Synthetic controls

Across 26 historical fixtures, S0 and S1 each resolved eight correct pulse-present rates, nine off-target pulse-present rates and one pulse-free rate, with eight abstentions. S2 resolved seven correct pulse-present rates, ten off-target pulse-present rates and one pulse-free rate, with eight abstentions. At an injected 60 BPM pulse and weak 51 BPM chromatic nuisance, the area penalty moved the selected rate from 58.8 BPM to 52.2 BPM. In the additional 90 BPM pulse with synchronous area change, the winning score fell from 0.7980 to 0.4493 while the 89.4 BPM selection persisted. All selectors resolved 49.2 BPM for a 49.8 BPM low pulse and incorrectly selected 102.0 BPM in both 60 BPM pulse fixtures with competing 102.0 BPM nuisance.

The coherent 67.2 BPM pulse-free fixture returned 67.8 BPM for all three variants. Its physical patch areas are fixed, but soft memberships make effective group areas vary. A supplementary synthetic-only check after sealed evaluation held each effective group area constant at its first sample. All area terms became unavailable and neutral, and all three variants still returned 67.8 BPM. That check sits outside the preregistered screen. [Synthetic outcomes](synthetic_results.md) · [Constant effective area check](constant_effective_area_check.json)

## Integrity and reproduction

The run matched all 33 V2.03 P1 rates, 264 group-support rows and 296 stored spectral arrays. It verified exact local-byte digests for V2.03 outputs and applicable binary caches. For upstream Git text artifacts, the inherited check normalizes CRLF to LF for Git content comparison and records exact local bytes separately. The archived V2.03 registration remained the authority for the prior code set. The new registration records reuse of cached trace loaders, extraction, spectra, pooling and target joins.

V2.04 sealed all 99 planned rate rows and 561 candidate rows before reading frozen contact targets. Of 264 group windows, 263 had eligible native spectra and both half spectra. Native full-window spacing spans 3.00–3.08 BPM. Half-window spacing spans 5.98–6.17 BPM. Band mass sums to one within floating-point precision. The 0.6 BPM common grid serves as a candidate coordinate. The implementation resolves nearest-center ties toward the lower grid index within 1e-12 Hz, excludes tied dominant source bins while retaining separate lower peaks and uses sample count divided by native FPS for the minimum half duration. The area calculation uses the predeclared 1e-18 candidate-area energy and normalization floors. The eight soft groups share pixel evidence. The projection and F1 filters remain offline zero phase.

All **204 regression tests passed** in 44.26 s, including five score-level tests for the formula, peak stability, area association, ties, missing support and group ordering. Prediction took 99.45 s including verification and synthetics. Evaluation took 5.36 s. An initial preflight command incorrectly indexed the V2.03 seal result as a tuple. Repeating the read with the returned mapping verified both prior seals and caches. The Windows shell required reviewed access after standard startup failed. The scored and evaluated run completed on its first attempt. The prediction and evaluation receipts record the read boundaries and checked digests. No raw reference, video, held-out input, or participant image was read by either experiment phase.

From `Temporal_Superpixel_rPPG/`, run with all sealed local inputs and a fresh output path.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
..\.venv-cuda\Scripts\python.exe -B v2_04.py predict
..\.venv-cuda\Scripts\python.exe -B v2_04.py evaluate
```

- [Stage prompt](../../../stagesV2/V2_04_POS_peak_selection.md)
- [Configuration](frozen_config.json) · [Source registration](registration.json) · [Input receipt](input_receipt.json) · [S0 replay](s0_replay_receipt.json)
- [Prediction seal](prediction_freeze.json) · [Prediction access](prediction_access_receipt.json) · [Evaluation receipt](evaluation/evaluation_receipt.json)
- [Regression log](regression_results.txt) · [Screen outcomes](evaluation/summary.json)

The detailed real-window `candidate_scores.csv` is retained locally under the prediction seal. The private archive includes the compact transition, prediction and metric tables plus two figures composed entirely of derived scores, rates and counts. No method was promoted.
