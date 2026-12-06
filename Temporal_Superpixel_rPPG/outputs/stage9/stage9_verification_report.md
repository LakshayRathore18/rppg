# Stage 9 candidate heart-rate estimation

Stage 9 read 1,368 source frames and 7,108 frozen window sample rows at 29.609362 FPS. The estimator used authoritative Stage 8 per-window primary waveforms.

## Candidate estimates

| Window (s) | Method | Population | Valid / expected samples | Status or reason | Peak (Hz) | Candidate BPM | Bin spacing (BPM) | Confidence flag |
|---|---|---|---:|---|---:|---:|---:|---|
| 0–20 | POS | native | 593 / 593 | valid_estimate | 1.647739 | 98.86 | 2.996 | exploratory_unvalidated |
| 0–20 | POS | paired | 0 / 593 | paired_unavailable_chrom_hann_zero_endpoint | — | — | 2.996 | unavailable |
| 0–20 | CHROM | native | 0 / 593 | chrom_hann_zero_endpoint | — | — | 2.996 | unavailable |
| 0–20 | CHROM | paired | 0 / 593 | chrom_hann_zero_endpoint | — | — | 2.996 | unavailable |
| 10–30 | POS | native | 0 / 592 | no_group_with_minimum_distinct_ids | — | — | 3.001 | unavailable |
| 10–30 | POS | paired | 0 / 592 | no_group_with_minimum_distinct_ids | — | — | 3.001 | unavailable |
| 10–30 | CHROM | native | 0 / 592 | insufficient_disjoint_dominance + ambiguous_competing_groups | — | — | 3.001 | unavailable |
| 10–30 | CHROM | paired | 0 / 592 | insufficient_disjoint_dominance + ambiguous_competing_groups | — | — | 3.001 | unavailable |
| 20–40 | POS | native | 592 / 592 | valid_estimate | 1.850585 | 111.04 | 3.001 | exploratory_unvalidated |
| 20–40 | POS | paired | 592 / 592 | valid_estimate | 1.850585 | 111.04 | 3.001 | exploratory_unvalidated |
| 20–40 | CHROM | native | 592 / 592 | valid_estimate | 1.250395 | 75.02 | 3.001 | exploratory_unvalidated |
| 20–40 | CHROM | paired | 592 / 592 | valid_estimate | 1.250395 | 75.02 | 3.001 | exploratory_unvalidated |

Bin spacing is FPS divided by sample count, or roughly 0.05 Hz and 3 BPM. It quantifies grid resolution. The estimator used linear detrending, a periodic Hann window, and a one-sided PSD with NFFT equal to the sample count. It searched 0.7–3.5 Hz and required a unique strongest in-band maximum at an interior local peak. Tied dominant bins, edge maxima, degenerate signals and low in-band power produce explicit unresolved statuses.

Spectral concentration is the fraction of in-band power near the peak. The dB ratio is the reference-free proxy of peak-neighborhood power versus remaining in-band power. Harmonic ambiguity uses the Stage 6 criterion and flags possible half- or double-frequency competition. A resolved ambiguous bin stays in the results with a low-confidence flag.

## Paired comparison and coverage

| Common window (s) | POS BPM | CHROM BPM | Absolute difference (BPM) | Common waveform samples |
|---|---:|---:|---:|---:|
| 10–30 | — | — | — | 0 |
| 20–40 | 111.04 | 75.02 | 36.01 | 592 |

Paired differences use the unrounded candidate values.

| Experiment | Algorithmically available / planned | Eligible fused / planned | Resolved / planned | Resolved / common planned |
|---|---:|---:|---:|---:|
| pos/native | 3 / 3 | 2 / 3 | 2 / 3 | 1 / 2 |
| pos/paired | 2 / 3 | 1 / 3 | 1 / 3 | 1 / 2 |
| chrom/native | 2 / 3 | 1 / 3 | 1 / 3 | 1 / 2 |
| chrom/paired | 2 / 3 | 1 / 3 | 1 / 3 | 1 / 2 |

Both methods had resolved estimates in 1 of 2 common planned windows. Native and paired waveforms were exactly identical in 2 valid method/window combinations, so those duplicates represent the same observations. Algorithmic unavailability in the first CHROM and paired windows reflects the initial Hann endpoint. Stage 7 abstention explains the [10,30) window decisions.

The trailing interval contains 183 source frames (1185–1367) beyond the last complete planned window. It contributes no estimates. Touching or overlapping windows remain separate records of one video.

## Saved weighting diagnostic

The saved uniform-weight waveforms changed the candidate BPM or its availability in 0 of 5 comparisons. The primary table was frozen before this diagnostic. See the [weighting table](saved_uniform_diagnostic.csv) and [weighting plot](plots/saved_uniform_diagnostic.png).

## Verification and reproducibility

Direct SciPy recomputation matched the shared spectral estimator on 5 valid frozen waveforms. Resolved peaks and spectral diagnostics also matched the Stage 8 metrics. Reload checks reconciled the decision grid, blank unavailable estimates, timestamp alignment and BPM formulas. Verified 6 input hashes before and after the run. Reference access was guarded, and estimation used saved window waveforms alone.

A separate reload recomputed all five resolved bins using NumPy FFT, checked exact window keys, timestamps, formulas and missing fields, and verified the recorded Stage 8 and Stage 9 hashes.

All **110 regression tests passed in 15.412 s**. The separate synthetic smoke passed in **0.041 s**. [Test log](test_results.txt)

| Phase | Seconds |
|---|---:|
| loading and exact handoff validation | 1.184 |
| estimation | 0.048 |
| export and saved weight diagnostic | 0.125 |
| plotting | 4.730 |
| validation and reloads | 0.051 |
| overall before reports | 6.141 |

```powershell
..\.venv-cuda\Scripts\python.exe stage9.py --test-results C:\Users\Lakshay\AppData\Local\Temp\rppg_stage9_regression_and_smoke.txt
```

Source changes are `stage9.py`, `src/heart_rate.py`, `tests/test_heart_rate.py` and the README Stage 9 section.

Stage 9 uses one video and a single common valid comparison. The candidate estimates remain exploratory. Stage 8 label maps suggested a background association for retained CHROM regions and a possible facial association for one POS region. Tissue identity, tracking quality and reference synchronization remain unresolved. Primary estimates use the observed frequency bins without sub-bin interpolation.

[Window table](heart_rate_windows.csv) · [Paired comparison](heart_rate_paired_comparison.csv) · [Competing peaks](spectral_peaks.csv) · [Configuration](stage9_config.json) · [Manifest](heart_rate_summary.json) · [Waveforms](plots/waveforms.png) · [PSD](plots/window_psd.png) · [Candidate BPM](plots/candidate_bpm.png)
