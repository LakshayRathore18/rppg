# Stage 13.2 · Experimental evidence and dependence-aware consensus

The experiment used the original recording and recording_02, whose acquisition provenance and physical synchronization are unverified. Results describe these two development recordings. Windows overlap and strict synchronization yielded no evaluable HR errors.

- Recording_02 primary resolved 0/1/1 POS and 4/2/2 CHROM windows for V1/A/B respectively, out of five planned per method.
- Recording_02 secondary resolved 0/1/1 POS and 4/2/1 CHROM windows for V1/A/B respectively, out of five planned per method.

The soft score recovered 24 primary-grid and 26 secondary-grid recording_02 POS candidate-windows within 5 BPM of the conditional target. Both variants selected groups containing none of those candidates. Their one resolved POS estimate on each grid was 45.03 BPM, with errors of 66.41 BPM on primary and 66.11 BPM on secondary. On the original recording, neither variant resolved a window. Both variants selected one POS group there, and the unchanged fusion coherence check rejected it.

V2-B reduced the score of 224 supported groups across the three grids. On recording_02 CHROM, it kept A's selected membership in every window where both variants selected and abstained in one additional secondary-grid window. The CHROM fused peaks remained within 0.10 Hz of their respective group centers. This run showed a reduction in redundancy scores and a loss of coverage, with no observed recovery from the low-frequency CHROM groups. No selected A group center was within 5 BPM of the conditional reference, so the development recordings gave no such A group with which to assess B's suppression of a plausible-frequency selection. The synthetic shared-pulse fixture directly showed that the rule can suppress one.

## Frozen protocol

V1 replayed the frozen native selector and Stage 8/9 outputs. V2-A used the preregistered bounded candidate score and ordinary frequency grouping. V2-B assigned one maximum-Q vote per connected common-mode cluster, with a two-cluster minimum for selection. Pairwise correlation was computed from the linearly detrended equal-channel average of window-relative RGB over exact shared frames. V1 dominance and ambiguity tests also included supported singleton and one-cluster competitors. The ordinary sum-Q upper bound covered unsupported B competitors conservatively. All variants used the existing Stage 8 fusion and Stage 9 estimator. The proposed and final cluster masses show how fusion changed B's representation. Stage 8 still applies a two-ID test.

H measures support of the full-window peak in both absolute temporal halves. Each half uses a linearly detrended Hann PSD. The numerator is frequency-band power within the larger of 0.10 Hz and one half bin. The denominator is the maximum neighborhood band power over centers on that half's in-band grid. An unavailable half contributes zero. The full-window Stage 6 resolution requirements and the frozen 0.7–3.5 Hz band were applied. Candidate confidence and harmonic availability flags remain in the evidence table. All windows retained their exact decoder and nominal membership. The frame-zero CHROM failures remain algorithmic unavailability.

## Synthetic verification

- Both variants recovered the independent 1.50 Hz group.
- With duplicated 1.10 Hz nuisance patches, A selected 1.10 Hz and B selected the diverse 1.50 Hz group.
- When genuine synthetic pulse IDs shared common-mode brightness, B reduced them to one vote and abstained.
- A 90° phase-shifted nuisance evaded some redundancy edges. The split nuisance counted as two votes in the fixture, and B still selected the larger diverse group.

[Synthetic test log](synthetic_results.txt) · [Full regression log](regression_results.txt)

## Native estimates and conditional accuracy

The MAE, RMSE and signed bias below use the saved time-weighted reported-HR targets and the same unverified nominal-zero alignment as Stages 10 and 12B. Coverage is resolved over planned complete windows. The conventional ROI rows are descriptive historical comparisons. The strict-policy table keeps all prediction counts and has empty errors.

| Recording / grid | Method | Variant | Resolved / planned | Evaluable | MAE | RMSE | Bias |
|---|---|---|---:|---:|---:|---:|---:|
| original_recording / primary | POS | V1 | 2/3 | 2 | 7.50 | 9.61 | -7.50 |
| original_recording / primary | POS | V2-A | 0/3 | 0 | — | — | — |
| original_recording / primary | POS | V2-B | 0/3 | 0 | — | — | — |
| original_recording / primary | CHROM | V1 | 1/3 | 1 | 37.50 | 37.50 | -37.50 |
| original_recording / primary | CHROM | V2-A | 0/3 | 0 | — | — | — |
| original_recording / primary | CHROM | V2-B | 0/3 | 0 | — | — | — |
| recording_02 / primary | POS | V1 | 0/5 | 0 | — | — | — |
| recording_02 / primary | POS | V2-A | 1/5 | 1 | 66.41 | 66.41 | -66.41 |
| recording_02 / primary | POS | V2-B | 1/5 | 1 | 66.41 | 66.41 | -66.41 |
| recording_02 / primary | CHROM | V1 | 4/5 | 4 | 30.20 | 30.72 | -30.20 |
| recording_02 / primary | CHROM | V2-A | 2/5 | 2 | 36.94 | 36.94 | -36.94 |
| recording_02 / primary | CHROM | V2-B | 2/5 | 2 | 36.94 | 37.11 | -36.94 |
| recording_02 / secondary | POS | V1 | 0/5 | 0 | — | — | — |
| recording_02 / secondary | POS | V2-A | 1/5 | 1 | 66.11 | 66.11 | -66.11 |
| recording_02 / secondary | POS | V2-B | 1/5 | 1 | 66.11 | 66.11 | -66.11 |
| recording_02 / secondary | CHROM | V1 | 4/5 | 4 | 38.16 | 38.19 | -38.16 |
| recording_02 / secondary | CHROM | V2-A | 2/5 | 2 | 36.80 | 36.80 | -36.80 |
| recording_02 / secondary | CHROM | V2-B | 1/5 | 1 | 37.51 | 37.51 | -37.51 |
| original_recording / primary | POS | face_roi | 3/3 | 3 | 9.00 | 10.88 | -7.99 |
| original_recording / primary | CHROM | face_roi | 2/3 | 2 | 6.75 | 8.54 | -5.24 |
| recording_02 / primary | POS | face_roi | 5/5 | 5 | 1.39 | 1.64 | -0.99 |
| recording_02 / primary | CHROM | face_roi | 4/5 | 4 | 1.44 | 1.73 | -0.95 |
| recording_02 / secondary | POS | face_roi | 5/5 | 5 | 1.30 | 1.57 | -0.93 |
| recording_02 / secondary | CHROM | face_roi | 5/5 | 5 | 1.30 | 1.57 | -0.93 |

| Recording / grid | Method | Pair | Matched / planned | Matched MAE left → right |
|---|---|---|---:|---:|
| original_recording / primary | POS | V1 → V2-A | 0/3 | — → — |
| original_recording / primary | POS | V1 → V2-B | 0/3 | — → — |
| original_recording / primary | CHROM | V1 → V2-A | 0/3 | — → — |
| original_recording / primary | CHROM | V1 → V2-B | 0/3 | — → — |
| original_recording / primary | POS | V2-A → V2-B | 0/3 | — → — |
| original_recording / primary | CHROM | V2-A → V2-B | 0/3 | — → — |
| recording_02 / primary | POS | V1 → V2-A | 0/5 | — → — |
| recording_02 / primary | POS | V1 → V2-B | 0/5 | — → — |
| recording_02 / primary | CHROM | V1 → V2-A | 2/5 | 35.44 → 36.94 |
| recording_02 / primary | CHROM | V1 → V2-B | 2/5 | 35.44 → 36.94 |
| recording_02 / primary | POS | V2-A → V2-B | 1/5 | 66.41 → 66.41 |
| recording_02 / primary | CHROM | V2-A → V2-B | 2/5 | 36.94 → 36.94 |
| recording_02 / secondary | POS | V1 → V2-A | 0/5 | — → — |
| recording_02 / secondary | POS | V1 → V2-B | 0/5 | — → — |
| recording_02 / secondary | CHROM | V1 → V2-A | 2/5 | 36.80 → 36.80 |
| recording_02 / secondary | CHROM | V1 → V2-B | 1/5 | 37.51 → 37.51 |
| recording_02 / secondary | POS | V2-A → V2-B | 1/5 | 66.11 → 66.11 |
| recording_02 / secondary | CHROM | V2-A → V2-B | 1/5 | 37.51 → 37.51 |

Recording_02 V1 POS abstained on both grids, so comparisons with V1 have no matched POS error there. The matched export also includes A versus B and all cross-method comparisons on the exact same windows. Abstention reasons and sample coverage are in the metrics export.

[Window-level results](reference_informed/evaluation_windows.csv) · [Coverage, errors and abstentions](reference_informed/metrics.csv) · [Exact matched rows](reference_informed/matched_windows.csv) · [Matched metrics](reference_informed/matched_metrics.csv)

## Candidate recovery and dependence effects

The stored Stage 13.1 counts were reproduced per window from exact candidate keys. The reference-informed counts below are candidate-window opportunities. They provide no evidence of physiological signal origin on their own.

| Recording / grid | Method | V1 gate pass → V2 Q pass | Newly passing candidates | Newly passing within 5 BPM | Selected within 5 BPM V1 / A / B |
|---|---|---:|---:|---:|---:|
| original_recording / primary | POS | 7 → 210 | 203 |  11 | 2 / 0 / 0 |
| original_recording / primary | CHROM | 14 → 151 | 137 |  12 | 0 / 0 / 0 |
| recording_02 / primary | POS | 3 → 409 | 406 |  24 | 0 / 0 / 0 |
| recording_02 / primary | CHROM | 57 → 391 | 334 |  30 | 0 / 0 / 0 |
| recording_02 / secondary | POS | 0 → 410 | 410 |  26 | 0 / 0 / 0 |
| recording_02 / secondary | CHROM | 86 → 480 | 394 |  37 | 0 / 0 / 0 |

| Recording / grid | Method | A / B selected windows | B changed A group IDs | Supported B groups condensed | Unsupported B groups | B fused with fewer than two clusters |
|---|---|---:|---:|---:|---:|---:|
| original_recording / primary | POS | 1 / 1 | 0 / 1 | 4 | 0 | 0 |
| original_recording / primary | CHROM | 0 / 0 | 0 / 0 | 4 | 0 | 0 |
| recording_02 / primary | POS | 2 / 1 | 0 / 1 | 61 | 0 | 0 |
| recording_02 / primary | CHROM | 2 / 2 | 0 / 2 | 41 | 0 | 0 |
| recording_02 / secondary | POS | 2 / 2 | 1 / 2 | 58 | 0 | 0 |
| recording_02 / secondary | CHROM | 2 / 1 | 0 / 1 | 56 | 0 | 0 |

Connected components can merge regions transitively. A physically coherent pulse can share common-mode brightness, and two phase-shifted or spatially local artifacts can evade a zero-lag correlation threshold. The dependence scores quantify the behavior of this proxy. The saved brightness, motion and RGB associations remain inconclusive about physical causes.

## Fusion and plausible-frequency groups

| Recording / grid | Method | Variant | Valid fused / selected | Resolved peak within 0.10 Hz of group / resolved | B retained cluster counts in valid windows |
|---|---|---|---:|---:|---|
| original_recording / primary | POS | V1 | 2/2 | 2/2 | — |
| original_recording / primary | POS | V2-A | 0/1 | 0/0 | — |
| original_recording / primary | POS | V2-B | 0/1 | 0/0 | — |
| original_recording / primary | CHROM | V1 | 1/1 | 1/1 | — |
| original_recording / primary | CHROM | V2-A | 0/0 | 0/0 | — |
| original_recording / primary | CHROM | V2-B | 0/0 | 0/0 | — |
| recording_02 / primary | POS | V1 | 0/0 | 0/0 | — |
| recording_02 / primary | POS | V2-A | 1/2 | 1/1 | — |
| recording_02 / primary | POS | V2-B | 1/1 | 1/1 | 18→7 |
| recording_02 / primary | CHROM | V1 | 4/4 | 4/4 | — |
| recording_02 / primary | CHROM | V2-A | 2/2 | 2/2 | — |
| recording_02 / primary | CHROM | V2-B | 2/2 | 2/2 | 19→10, 18→8 |
| recording_02 / secondary | POS | V1 | 0/0 | 0/0 | — |
| recording_02 / secondary | POS | V2-A | 1/2 | 1/1 | — |
| recording_02 / secondary | POS | V2-B | 1/2 | 1/1 | 18→6 |
| recording_02 / secondary | CHROM | V1 | 4/5 | 4/4 | — |
| recording_02 / secondary | CHROM | V2-A | 2/2 | 2/2 | — |
| recording_02 / secondary | CHROM | V2-B | 1/1 | 1/1 | 22→12 |

No A group center was within 5 BPM of the conditional HR.

## Retrospective spatial review

The exact-frame montages use hash-verified cached RGB pixels and same-frame numeric persistent IDs. Blank panels explicitly identify missing source pixels. Conventional crop overlap is computed only for this retrospective comparison. Outside-crop regions can be backdrop, hair, clothing or other subject regions. The pair table measures midpoint four-connected adjacency and centroid distance using saved coordinates.

Visual review confirms that A and B both selected and retained backdrop tiles in the recording_02 primary [10,30) and [20,40) s CHROM windows and secondary [11,31) s CHROM window. A also retained backdrop tiles in secondary [21,41) s, where B abstained. Exact pixels were available for 11 of the 13 review midpoints. The two missing recording_02 images at frames 1496 and 1526 are marked in the montages. The same-frame label maps still support quantitative overlap at those frames. [Primary CHROM overlays](plots/spatial_recording_02_primary_chrom.png) · [Secondary CHROM overlays](plots/spatial_recording_02_secondary_chrom.png)

| Recording / grid | Variant | CHROM selections intersecting crop / known overlap |
|---|---|---:|
| original_recording / primary | V1 | 0/4 |
| original_recording / primary | V2-A | 0/0 |
| original_recording / primary | V2-B | 0/0 |
| recording_02 / primary | V1 | 0/27 |
| recording_02 / primary | V2-A | 1/58 |
| recording_02 / primary | V2-B | 1/58 |
| recording_02 / secondary | V1 | 0/49 |
| recording_02 / secondary | V2-A | 0/52 |
| recording_02 / secondary | V2-B | 0/30 |

**original_recording · primary**

[Selection and coverage](plots/selection_coverage_original_recording_primary.png) · [Soft evidence](plots/candidate_evidence_original_recording_primary.png) · [Group scores and clusters](plots/group_redundancy_original_recording_primary.png) · [Spectra](plots/candidate_fused_spectra_original_recording_primary.png) · [POS overlays](plots/spatial_original_recording_primary_pos.png) · [CHROM overlays](plots/spatial_original_recording_primary_chrom.png) · [Conditional HR and error](reference_informed/plots/hr_error_coverage_original_recording_primary.png)

**recording_02 · primary**

[Selection and coverage](plots/selection_coverage_recording_02_primary.png) · [Soft evidence](plots/candidate_evidence_recording_02_primary.png) · [Group scores and clusters](plots/group_redundancy_recording_02_primary.png) · [Spectra](plots/candidate_fused_spectra_recording_02_primary.png) · [POS overlays](plots/spatial_recording_02_primary_pos.png) · [CHROM overlays](plots/spatial_recording_02_primary_chrom.png) · [Conditional HR and error](reference_informed/plots/hr_error_coverage_recording_02_primary.png)

**recording_02 · secondary**

[Selection and coverage](plots/selection_coverage_recording_02_secondary.png) · [Soft evidence](plots/candidate_evidence_recording_02_secondary.png) · [Group scores and clusters](plots/group_redundancy_recording_02_secondary.png) · [Spectra](plots/candidate_fused_spectra_recording_02_secondary.png) · [POS overlays](plots/spatial_recording_02_secondary_pos.png) · [CHROM overlays](plots/spatial_recording_02_secondary_chrom.png) · [Conditional HR and error](reference_informed/plots/hr_error_coverage_recording_02_secondary.png)

## Verification and limits

All 152 tests passed, including 9 new tests. 1306 prior files matched their SHA-256 fingerprints. The prediction allowlist covered only the original and recording_02 caches and archived superpixel artifacts, plus configuration and source. The evaluation phase verified the prediction freeze at entry and exit. Frozen V1 selection, waveform and Stage 9 outputs replayed successfully. Reversing candidate input order reproduced A/B group results, and repeating fusion and Stage 9 reproduced the corresponding outputs.

The pipeline used cached observations and exact saved frames. It performed zero video decodes and zero tracking calls. The Stage 12 record documents recordings 03 and 04 as inventory-only, and Stage 13.2 did not open their data. No evidence in the reviewed receipts showed processing beyond the documented inventory. This experiment supports further analysis on selection and dependence, with the physical source and robustness of the candidate oscillations still unresolved.

Preparation took 24.2 s, prediction 55.0 s and evaluation 39.0 s. Peak working sets were 198.5 MiB for prediction and 1459.8 MiB for evaluation.

[Frozen configuration](stage13_2_config.json) · [Code and input manifest](preregistration.json) · [Prediction freeze](prediction_freeze.json) · [Prediction access receipt](prediction/prediction_run.json)

Reproduce in the project directory with a fresh destination.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
..\.venv-cuda\Scripts\python.exe -B stage13_2.py prepare --output outputs/stage13_2_reproduction
..\.venv-cuda\Scripts\python.exe -B stage13_2.py predict --output outputs/stage13_2_reproduction
..\.venv-cuda\Scripts\python.exe -B stage13_2.py evaluate --output outputs/stage13_2_reproduction
```
