# V2.06 verification · POS temporal frequency consistency

**The development screen failed.** Primary MAE on the same 21 contact-supported windows was 5.40 BPM for T0 and 4.67 BPM for T1. Within-5 counts were 15/23 and 14/23 planned. The 5 BPM development goal was met.

## Primary contact FFT

| Scope | T0 MAE | T1 MAE | T1 predicted / target / joint / planned |
| --- | ---: | ---: | ---: |
| pooled_five | 5.40 | 4.67 | 23 / 21 / 21 / 23 |
| development_four | 5.17 | 4.97 | 18 / 16 / 16 / 18 |
| former_transfer_one | 6.15 | 3.69 | 5 / 5 / 5 / 5 |
| original_recording | 6.09 | 5.16 | 3 / 3 / 3 / 3 |
| recording_02 | 0.17 | 0.70 | 5 / 5 / 5 / 5 |
| subject_04_placeholder | 3.56 | 4.08 | 5 / 5 / 5 / 5 |
| subject_01_placeholder | 15.26 | 13.38 | 5 / 3 / 3 / 5 |
| subject_02_placeholder | 6.15 | 3.69 | 5 / 5 / 5 / 5 |

## Exact pooled comparisons

| Grid | Comparison | Joint | MAE A / B (BPM) |
| --- | --- | ---: | ---: |
| primary | T0 / T1 | 21 | 5.40 / 4.67 |
| primary | T0 / P0 | 21 | 5.40 / 14.54 |
| primary | T0 / Face ROI POS | 19 | 5.62 / 1.68 |
| primary | T0 / Frozen G2 CHROM | 21 | 5.40 / 8.41 |
| primary | T1 / P0 | 21 | 4.67 / 14.54 |
| primary | T1 / Face ROI POS | 19 | 4.16 / 1.68 |
| primary | T1 / Frozen G2 CHROM | 21 | 4.67 / 8.41 |
| secondary | T0 / T1 | 18 | 6.86 / 2.97 |
| secondary | T0 / P0 | 18 | 6.86 / 12.20 |
| secondary | T0 / Face ROI POS | 15 | 6.82 / 1.07 |
| secondary | T0 / Frozen G2 CHROM | 18 | 6.86 / 12.46 |
| secondary | T1 / P0 | 18 | 2.97 / 12.20 |
| secondary | T1 / Face ROI POS | 15 | 2.98 / 1.07 |
| secondary | T1 / Frozen G2 CHROM | 18 | 2.97 / 12.46 |

Primary and secondary windows overlap and are scored separately. Both grids contain overlapping windows within recordings. All five recordings are known development data. Physical synchronization and independent-subject performance remain unverified. The frozen V2.05 transfer screen failed.

## Screen and diagnostics

- Lower pooled primary mae · Pass
- At least three recordings improved · Pass
- Preserve prediction coverage · Pass
- Preserve primary within 5 planned · Fail
- Synthetic false resolutions and historical accuracy · Pass
- Preserve abrupt and ramp within 5 · Pass

T1 changed 12 primary and 10 secondary windows. The transition table records both emissions, the selected transition, nearby native candidates, and changed neighboring errors. A close group peak does not establish physiological origin. The 0.6 BPM common grid is an interpolation coordinate. Native spacing is retained in the per-window files.

## Synthetic and engineering verification

| Fixture | T0 outcomes | T1 outcomes |
| --- | --- | --- |
| historical | 8 abstained, 8 within 5, 9 wrong resolved, 1 false resolved | 8 abstained, 8 within 5, 9 wrong resolved, 1 false resolved |
| transient | 4 within 5, 1 wrong resolved | 5 within 5 |
| steady_low | 4 within 5, 1 wrong resolved | 5 within 5 |
| sustained_nuisance | 5 wrong resolved | 5 wrong resolved |
| abrupt | 5 within 5 | 5 within 5 |
| ramp | 5 within 5 | 5 within 5 |
| missing_support | 2 wrong resolved, 2 within 5, 1 abstained | 4 within 5, 1 abstained |
| pulse_free | 5 false resolved | 5 false resolved |

The historical fixtures each provide a single window. T1 returned their exact T0 results, including the 67.8 BPM coherent chromatic false resolution. Historical multi-window source spectra were unavailable. The new deterministic sequences exercise transient and sustained interference, low pulse rates, abrupt changes, ramps, missing support, and pulse-free interference. See the per-window outcomes for persistence and errors following a rate change.

The historical P1 aggregate and weighted group common-grid mass were algebraically identical. The replay reconstructed their stored spectra exactly, so T1 used aggregate mass alone. The sequence uses preceding and future windows and runs offline. Ties use a single 1e-12 absolute tolerance from the global maximum. The implementation accumulates the calculated floating-point terms at 50-digit decimal precision before tie resolution.

The separately sealed evaluation took 5.39 s. It used only archived contact FFT summaries with the frozen nominal-zero clock and support rules. No raw reference values, source frames, or held-out recordings were opened.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
..\.venv-cuda\Scripts\python.exe -B v2_06.py predict
..\.venv-cuda\Scripts\python.exe -B v2_06.py evaluate
```

- [Registration](registration.json) · [Replay](replay_receipt.json) · [Regression](regression_results.txt) · [Prediction seal](prediction_freeze.json)
- [Metrics](evaluation/metrics.csv) · [Matched metrics](evaluation/matched_metrics.csv) · [Changed windows](evaluation/candidate_transitions.csv)
- [Synthetic outcome by window](synthetic_outcomes.csv) · [Evaluation receipt](evaluation/evaluation_receipt.json)
- [Primary rates](evaluation/primary_rates.png) · [Candidate paths](evaluation/candidate_paths.png) · [Accuracy and coverage](evaluation/accuracy_coverage.png)
