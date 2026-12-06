# Stage 13.4 · Literature-guided rPPG recovery

This cache-only development study used the original recording’s primary grid and both grids of recording_02. F0 replayed frozen V1 on every planned window. V2-A, V2-B and Stage 13.3 were verified against their frozen digests. Strict HR error remained unavailable for every window because physical synchronization is unverified. The conditional tables use the historical time-weighted nominal-zero reference. The grids share observations.

## Conditional results

H3 is a rate-only result. Face ROI is a historical retrospective comparator. Within 5 BPM uses all planned windows as the denominator.

| Recording / grid | Method | Branch | Available / planned | MAE | RMSE | Bias | Within 5 BPM |
|---|---|---|---:|---:|---:|---:|---:|
| original_recording / primary | POS | F0 | 2/3 | 7.50 | 9.61 | -7.50 | 1/3 |
| original_recording / primary | POS | F1 | 2/3 | 7.50 | 9.61 | -7.50 | 1/3 |
| original_recording / primary | POS | H1 | 3/3 | 36.99 | 38.47 | -36.99 | 0/3 |
| original_recording / primary | POS | H2 | 3/3 | 25.99 | 28.48 | -25.99 | 0/3 |
| original_recording / primary | POS | H3 | 3/3 | 22.99 | 23.71 | -22.99 | 0/3 |
| original_recording / primary | POS | A | 3/3 | 25.99 | 30.81 | -25.99 | 0/3 |
| original_recording / primary | CHROM | F0 | 1/3 | 37.50 | 37.50 | -37.50 | 0/3 |
| original_recording / primary | CHROM | F1 | 1/3 | 11.98 | 11.98 | -11.98 | 0/3 |
| original_recording / primary | CHROM | H1 | 2/3 | 24.74 | 31.05 | -24.74 | 0/3 |
| original_recording / primary | CHROM | H2 | 2/3 | 26.24 | 31.41 | -26.24 | 0/3 |
| original_recording / primary | CHROM | H3 | 2/3 | 35.24 | 35.63 | -35.24 | 0/3 |
| original_recording / primary | CHROM | A | 2/3 | 27.74 | 31.91 | -27.74 | 0/3 |
| recording_02 / primary | POS | F0 | 0/5 | — | — | — | 0/5 |
| recording_02 / primary | POS | F1 | 4/5 | 46.51 | 46.58 | -46.51 | 0/5 |
| recording_02 / primary | POS | H1 | 4/5 | 39.26 | 45.11 | -38.76 | 1/5 |
| recording_02 / primary | POS | H2 | 5/5 | 39.80 | 44.36 | -39.40 | 1/5 |
| recording_02 / primary | POS | H3 | 5/5 | 40.40 | 45.08 | -40.00 | 1/5 |
| recording_02 / primary | POS | A | 4/5 | 39.26 | 45.11 | -38.76 | 1/5 |
| recording_02 / primary | CHROM | F0 | 4/5 | 30.20 | 30.72 | -30.20 | 0/5 |
| recording_02 / primary | CHROM | F1 | 2/5 | 36.94 | 36.94 | -36.94 | 0/5 |
| recording_02 / primary | CHROM | H1 | 4/5 | 38.45 | 38.52 | -38.45 | 0/5 |
| recording_02 / primary | CHROM | H2 | 4/5 | 19.46 | 26.67 | -18.96 | 2/5 |
| recording_02 / primary | CHROM | H3 | 4/5 | 27.71 | 31.72 | -27.21 | 1/5 |
| recording_02 / primary | CHROM | A | 4/5 | 28.46 | 32.63 | -27.96 | 1/5 |
| recording_02 / secondary | POS | F0 | 0/5 | — | — | — | 0/5 |
| recording_02 / secondary | POS | F1 | 2/5 | 50.30 | 50.35 | -50.30 | 0/5 |
| recording_02 / secondary | POS | H1 | 4/5 | 39.20 | 45.07 | -38.74 | 1/5 |
| recording_02 / secondary | POS | H2 | 5/5 | 39.71 | 44.32 | -39.34 | 1/5 |
| recording_02 / secondary | POS | H3 | 5/5 | 39.71 | 44.43 | -39.34 | 1/5 |
| recording_02 / secondary | POS | A | 4/5 | 39.20 | 45.07 | -38.74 | 1/5 |
| recording_02 / secondary | CHROM | F0 | 4/5 | 38.16 | 38.19 | -38.16 | 0/5 |
| recording_02 / secondary | CHROM | F1 | 3/5 | 37.96 | 38.00 | -37.96 | 0/5 |
| recording_02 / secondary | CHROM | H1 | 5/5 | 37.53 | 37.65 | -37.53 | 0/5 |
| recording_02 / secondary | CHROM | H2 | 5/5 | 30.11 | 33.47 | -29.74 | 1/5 |
| recording_02 / secondary | CHROM | H3 | 5/5 | 30.71 | 34.16 | -30.34 | 1/5 |
| recording_02 / secondary | CHROM | A | 5/5 | 37.53 | 37.65 | -37.53 | 0/5 |
| original_recording / primary | POS | face_roi | 3/3 | 9.00 | 10.88 | -7.99 | 1/3 |
| original_recording / primary | CHROM | face_roi | 2/3 | 6.75 | 8.54 | -5.24 | 1/3 |
| recording_02 / primary | POS | face_roi | 5/5 | 1.39 | 1.64 | -0.99 | 5/5 |
| recording_02 / primary | CHROM | face_roi | 4/5 | 1.44 | 1.73 | -0.95 | 4/5 |
| recording_02 / secondary | POS | face_roi | 5/5 | 1.30 | 1.57 | -0.93 | 5/5 |
| recording_02 / secondary | CHROM | face_roi | 5/5 | 1.30 | 1.57 | -0.93 | 5/5 |

## What changed relative to each control

- **F0 → F1.** Coverage 11 → 14 of 26 planned method-windows. Within 5 BPM 1 → 1. Across 7 exactly matched evaluable method-windows, conditional MAE was 28.53 → 28.96 BPM.
- **F1 → H1.** Coverage 14 → 22 of 26 planned method-windows. Within 5 BPM 1 → 2. Across 13 exactly matched evaluable method-windows, conditional MAE was 35.11 → 39.49 BPM.
- **H1 → H2.** Coverage 22 → 24 of 26 planned method-windows. Within 5 BPM 2 → 5. Across 22 exactly matched evaluable method-windows, conditional MAE was 37.08 → 30.30 BPM.
- **H1 → H3.** Coverage 22 → 24 of 26 planned method-windows. Within 5 BPM 2 → 4. Across 22 exactly matched evaluable method-windows, conditional MAE was 37.08 → 32.62 BPM.
- **H1 → A.** Coverage 22 → 22 of 26 planned method-windows. Within 5 BPM 2 → 3. Across 22 exactly matched evaluable method-windows, conditional MAE was 37.08 → 34.04 BPM.

### Filtering, ambiguity and nuisance

- **POS.** Gates passed 10 → 125. Resolved spectra 1148 → 1272. Both halves resolved 929 → 1248. Median paired periodicity change 0.06 and out-of-band power fraction change -0.72. F1 yielded 12 maxima at or below 0.80 Hz, including 3 within 1.5 BPM of 45. Filtering reduced sub-band power in 3/3 of those paired 45 BPM rows. The peak, sub-band energy and run-edge diagnostics support checking trend or leakage but do not identify the source.
- **CHROM.** Gates passed 157 → 239. Resolved spectra 1095 → 1095. Both halves resolved 1070 → 1095. Median paired periodicity change 0.05 and out-of-band power fraction change -0.07. F1 yielded 0 maxima at or below 0.80 Hz, including 0 within 1.5 BPM of 45. Filtering reduced sub-band power in 0/0 of those paired 45 BPM rows. The peak, sub-band energy and run-edge diagnostics support checking trend or leakage but do not identify the source.
- **H1.** One region carried at least half the weight in 0 of 24 weighted method-windows. Candidate support included 875 fundamental-only and 1492 harmonic-available opportunities. Power floors activated 0 times in weighted windows.
- **H2.** One region carried at least half the weight in 19 of 24 weighted method-windows. Candidate support included 875 fundamental-only and 1492 harmonic-available opportunities. Power floors activated 0 times in weighted windows.
- **H3.** One region carried at least half the weight in 0 of 24 weighted method-windows. Candidate support included 875 fundamental-only and 1492 harmonic-available opportunities. Power floors activated 0 times in weighted windows.
- **A.** One region carried at least half the weight in 0 of 24 weighted method-windows. Candidate support included 890 fundamental-only and 1477 harmonic-available opportunities. Power floors activated 0 times in weighted windows.

The synthetic controls recovered a shared weak pulse and also assigned rates to pulse-free controls. Opposite polarity canceled H1 while H3 recovered the shared spectral peak. The ASF Fourier fixture preserved the weak tone and reduced the strong tone’s amplitude to 1% of its input. With separate frequencies, synthetic POS H1 moved from 150 BPM to about 73 BPM after ASF. With pulse and nuisance at the same frequency, a plausible rate could not establish the signal’s origin.

Retrospective spatial review marked 12 of 78 branch/method rows with missing exact pixels. Numeric maps still provide footprints. Outside-ROI pixels were counted geometrically. The review does not classify them as visible backdrop, skin or another material.

Stage 13.3 found mixed paired proximity gains and losses and no population-coverage gain from pooling in any method/grid/size cell. These are the frozen Stage 13.3 comparisons, which used context-local S1 and P3/P5 instead of the historical singleton streams used here. The present evidence does not establish waveform origin or justify a final algorithm on these development recordings.

## Integrity and runtime

5 synthetic controls and 75 signal-pipeline regressions passed. 266 prior digests were verified. No video decode, SLIC or optical-flow run took place. The prediction allowlist excluded face ROI, reference data and recordings 03/04. The prediction freeze was verified before and after evaluation.

| Phase | Wall time (s) | Peak working set (MiB) |
|---|---:|---:|
| preparation | 26.5 | 98.0 |
| prediction | 194.1 | 293.1 |
| evaluation | 12.1 | 529.8 |

[Source notes](source_notes.md) · [Frozen config](frozen_config.json) · [Prediction freeze](prediction_freeze.json) · [Prediction tables and access receipt](prediction) · [Conditional and strict window results](reference_informed/evaluation_windows.csv) · [Matched rows](reference_informed/matched_windows.csv) · [Coverage plot](reference_informed/plots/coverage.png) · [Candidate frequency distributions](reference_informed/plots/candidate_frequency_histograms.png)

Reproduce from the project directory using a fresh output suffix.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
..\.venv-cuda\Scripts\python.exe -B stage13_4.py prepare --output outputs/stage13_4_reproduction
..\.venv-cuda\Scripts\python.exe -B stage13_4.py predict --output outputs/stage13_4_reproduction
..\.venv-cuda\Scripts\python.exe -B stage13_4.py evaluate --output outputs/stage13_4_reproduction
```
