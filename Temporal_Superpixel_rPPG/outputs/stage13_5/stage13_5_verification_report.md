# Stage 13.5 · Temporal pixel support and RGB extraction

The three predeclared 20 s primary windows used native decoder timestamps and historical persistent-ID maps. Both recordings are development material. Estimated correspondence is a proxy for material identity. Proximity uses historical nominal-zero, time-weighted reported HR. Physical synchronization remains unverified.

**R0** is the exact cached full-mask RGB mean. **R1** recomputes RGB after one 3×3 erosion per frame. **R2** averages equal-weight samples from an interior grid advected by bidirectional Farneback flow. It requires at least 16 points and 25% of the anchor grid to survive all target frames. Context uses the same cohort only where every retained point has observed RGB.

## 1. Persistent ID and estimated correspondence

| Clip | Full-window IDs | Median adjacent IoU | Median flow-warped IoU | IDs losing points / seeded | IDs with zero survivors | Median final survival | R2 support pass |
|---|---:|---:|---:|---:|---:|---:|---:|
| recording_02_10_30 | 104 | 0.912 | 0.909 | 1/104 | 0 | 1.000 | 103/104 |
| recording_02_30_50 | 106 | 0.918 | 0.915 | 0/106 | 0 | 1.000 | 105/106 |
| original_recording_20_40 | 81 | 0.904 | 0.901 | 2/81 | 0 | 1.000 | 81/81 |

Across the three windows, 3/291 seeded ID-windows lost at least one grid point, and 289/291 eligible ID-windows met the fixed-cohort floor. Point survival measures agreement with the flow consistency test. The cohort tables also count departures from the historical label, which the consistency test permits.

| Clip | IDs with surviving points that ever left their historical mask | Median fraction of survivors that left |
|---|---:|---:|
| recording_02_10_30 | 102/104 | 0.222 |
| recording_02_30_50 | 104/106 | 0.214 |
| original_recording_20_40 | 81/81 | 0.273 |

Label boundaries and advected coordinates can diverge even when forward-backward checks pass. This experiment cannot distinguish incorrect flow from changes in how the historical masks partition the same material at those coordinates.

## 2. Boundary erosion and RGB support

| Clip | Full-window R1 RGB | Median R1/R0 pixel count | Lower/higher 95th-percentile RGB jump | Median paired change |
|---|---:|---:|---:|---:|
| recording_02_10_30 | 104/104 | 0.891 | 39/65 of 104 matched | 0.007 |
| recording_02_30_50 | 106/106 | 0.891 | 34/72 of 106 matched | 0.011 |
| original_recording_20_40 | 81/81 | 0.887 | 45/36 of 81 matched | -0.005 |

## 3. Matched pulse evidence from erosion and fixed cohorts

The waveforms use Stage 5 settings on observed context. The analysis also applies the frozen F1 postfilter. Matched contrasts use common RGB timestamps and CHROM overlap phase. R2 uses future survival to fix membership. Greater concentration can also reflect a narrower nuisance spectrum.

| Clip | Method | Pair | Concentration matched / planned | Concentration gains / losses | Dominant peak within 5 BPM gains / losses (matched) | Top-three within 5 BPM gains / losses (matched) |
|---|---|---|---:|---:|---:|---:|
| recording_02_10_30 | POS | R0→R1 | 95/104 | 43/52 | 1/1 (95) | 5/3 (104) |
| recording_02_10_30 | CHROM | R0→R1 | 104/104 | 40/64 | 1/1 (104) | 5/5 (104) |
| recording_02_10_30 | POS | R0→R2 | 92/104 | 37/55 | 3/5 (92) | 18/12 (103) |
| recording_02_10_30 | CHROM | R0→R2 | 103/104 | 41/62 | 5/9 (103) | 14/19 (103) |
| recording_02_10_30 | POS | R1→R2 | 90/104 | 37/53 | 3/5 (90) | 18/14 (103) |
| recording_02_10_30 | CHROM | R1→R2 | 103/104 | 43/60 | 5/9 (103) | 13/18 (103) |
| recording_02_30_50 | POS | R0→R1 | 76/106 | 38/38 | 3/2 (76) | 4/6 (106) |
| recording_02_30_50 | CHROM | R0→R1 | 106/106 | 47/59 | 3/1 (106) | 6/3 (106) |
| recording_02_30_50 | POS | R0→R2 | 72/106 | 32/40 | 4/4 (72) | 13/12 (105) |
| recording_02_30_50 | CHROM | R0→R2 | 105/106 | 52/53 | 10/5 (105) | 14/12 (105) |
| recording_02_30_50 | POS | R1→R2 | 74/106 | 35/39 | 4/5 (74) | 12/9 (105) |
| recording_02_30_50 | CHROM | R1→R2 | 105/106 | 49/56 | 10/7 (105) | 12/13 (105) |
| original_recording_20_40 | POS | R0→R1 | 76/81 | 43/33 | 2/1 (76) | 5/5 (81) |
| original_recording_20_40 | CHROM | R0→R1 | 81/81 | 36/45 | 4/2 (81) | 5/6 (81) |
| original_recording_20_40 | POS | R0→R2 | 75/81 | 36/39 | 6/3 (75) | 12/14 (81) |
| original_recording_20_40 | CHROM | R0→R2 | 81/81 | 42/39 | 7/5 (81) | 17/13 (81) |
| original_recording_20_40 | POS | R1→R2 | 74/81 | 32/42 | 5/3 (74) | 11/13 (81) |
| original_recording_20_40 | CHROM | R1→R2 | 81/81 | 47/34 | 7/7 (81) | 17/12 (81) |

| Pair | Pipeline | Clip-method cells with more concentration gains / losses / ties | Clip-method cells with more dominant 5 BPM gains / losses / ties |
|---|---|---:|---:|
| R0→R1 | stage5 | 1 / 4 / 1 | 4 / 0 / 2 |
| R0→R1 | f1 | 1 / 5 / 0 | 4 / 2 / 0 |
| R0→R2 | stage5 | 1 / 5 / 0 | 3 / 2 / 1 |
| R0→R2 | f1 | 3 / 3 / 0 | 4 / 2 / 0 |
| R1→R2 | stage5 | 1 / 5 / 0 | 2 / 3 / 1 |
| R1→R2 | f1 | 2 / 4 / 0 | 4 / 1 / 1 |

| Clip | R2 contrast | Lower/higher 95th-percentile RGB jump | Median paired change |
|---|---|---:|---:|
| recording_02_10_30 | R0→R2 | 36/67 of 103 matched | 0.205 |
| recording_02_10_30 | R1→R2 | 33/70 of 103 matched | 0.201 |
| recording_02_30_50 | R0→R2 | 31/74 of 105 matched | 0.262 |
| recording_02_30_50 | R1→R2 | 29/76 of 105 matched | 0.246 |
| original_recording_20_40 | R0→R2 | 45/36 of 81 matched | -0.224 |
| original_recording_20_40 | R1→R2 | 42/39 of 81 matched | -0.102 |

### Native-context availability

| Clip | Branch | POS valid / planned | CHROM valid / planned | CHROM zero-Hann windows (context / target only) |
|---|---|---:|---:|---:|
| recording_02_10_30 | R0 | 104/104 | 104/104 | 0/104 |
| recording_02_10_30 | R1 | 104/104 | 104/104 | 0/104 |
| recording_02_10_30 | R2 | 103/104 | 103/104 | 0/103 |
| recording_02_30_50 | R0 | 106/106 | 106/106 | 0/106 |
| recording_02_30_50 | R1 | 106/106 | 106/106 | 0/106 |
| recording_02_30_50 | R2 | 105/106 | 105/106 | 0/105 |
| original_recording_20_40 | R0 | 81/81 | 81/81 | 0/81 |
| original_recording_20_40 | R1 | 81/81 | 81/81 | 0/81 |
| original_recording_20_40 | R2 | 81/81 | 81/81 | 0/81 |

## 4. Where evidence is available

R2 is conditioned on surviving grid points, sample count and observable context. Crop categories use exact early, middle and late frames. Areas outside the conventional crop can contain the participant.

| Clip | Crop overlap group | R2 supported / IDs | Median final survival | Median seed count |
|---|---|---:|---:|---:|
| recording_02_10_30 | any crop overlap at sampled frames | 2/2 | 1.000 | 47.000 |
| recording_02_10_30 | no crop overlap at sampled frames | 101/102 | 1.000 | 52.000 |
| recording_02_30_50 | any crop overlap at sampled frames | 2/2 | 1.000 | 39.000 |
| recording_02_30_50 | no crop overlap at sampled frames | 103/104 | 1.000 | 52.000 |
| original_recording_20_40 | any crop overlap at sampled frames | 4/4 | 1.000 | 53.000 |
| original_recording_20_40 | no crop overlap at sampled frames | 77/77 | 1.000 | 54.000 |

| Clip | Tracklet length | Outside full-window eligibility, POS spectra / planned anchor IDs | Outside full-window eligibility, CHROM spectra / planned anchor IDs |
|---|---:|---:|---:|
| recording_02_10_30 | 4 s | 191/224 | 191/224 |
| recording_02_10_30 | 8 s | 77/87 | 77/87 |
| recording_02_30_50 | 4 s | 179/210 | 179/210 |
| recording_02_30_50 | 8 s | 69/84 | 69/84 |
| original_recording_20_40 | 4 s | 279/343 | 279/343 |
| original_recording_20_40 | 8 s | 109/138 | 109/138 |

Tracklet counts are region-start observations. Their spectra use a shared interior span after CHROM endpoints and any incomplete tail. Frequency spacing is recorded per tracklet.

| Clip | Crop POS dominant BPM | Crop CHROM dominant BPM |
|---|---:|---:|
| recording_02_10_30 | 111.074 | 111.074 |
| recording_02_30_50 | 105.070 | 105.070 |
| original_recording_20_40 | 114.036 | 114.036 |

## 5. Development decision

The full-window comparisons leave the physiological source and generalization unresolved. An IBIS or propagation redesign would need a comparison against known correspondence or tissue-stable annotations. Short tracklets produced spectra for regions excluded by full-window lifetimes in 6/6 clip-duration combinations. A recovery claim would require reproducible tracklet spectra under physical synchronization. The retained-support branch needs consistent matched gains with adequate coverage in independent recordings. The diagnostic ends at candidate-level evidence without a fused rate replay.

## 6. Integrity and measured runtime

7 synthetic tests and 75 pipeline regressions passed. Verified 182 preserved digests before and after the stage, including V1, Stage 13 branch predictions and held-out inventory manifests. Recordings 03 and 04 remained inventory-only. Published total frame counts were checked against decoder headers and archived clocks and labels. Decoding stopped at each requested endpoint. After the freeze, the original clip and context also matched all 711 independent Stage 11 BGR digests.

| Clip | Verified context frames | Known pixel matches | Max RGB difference | Flow pairs computed / reused | Wall s |
|---|---:|---:|---:|---:|---:|
| recording_02_10_30 | 718 | 718 | 0 | 717/0 | 217.0 |
| recording_02_30_50 | 718 | 718 | 0 | 598/119 | 214.0 |
| original_recording_20_40 | 711 | 2 | 0 | 710/0 | 200.8 |

| Phase | Wall s | Peak working set MiB |
|---|---:|---:|
| preparation | 15.8 | 265.2 |
| prediction | 636.5 | 1658.5 |
| evaluation | 38.4 | 505.8 |

Prediction timing ends at checkpoint creation, before the final input recheck and prediction seal. Evaluation timing ends after the input and archival digest rechecks, before the final report and summary are written. The prior-reference table schema was checked using stored window bounds during implementation. Proximity and crop diagnostics ran after the full prediction freeze.

[Frozen protocol](frozen_config.json) · [Preregistration](preregistration.json) · [Prediction freeze](prediction_freeze.json) · [Access receipt](prediction/access_receipt.json) · [Summary](stage13_5_summary.json)

[Quality counts](reference_free/paired_quality_summary.csv) · [Quality associations](reference_free/quality_associations.csv) · [Quality gains and losses](reference_free/paired_quality.png) · [Conditional availability and proximity](reference_informed/proximity_counts.csv) · [Conditional matched gains and losses](reference_informed/paired_proximity.png)

- recording_02_10_30 · [Overlays](reference_free/recording_02_10_30_support_overlays.png) · [RGB and spectra](reference_free/recording_02_10_30_rgb_and_spectra.png) · [Survival and geometry](reference_free/recording_02_10_30_survival_and_geometry.png) · [Historical crop spectra](reference_informed/recording_02_10_30_roi_spectra.png)
- recording_02_30_50 · [Overlays](reference_free/recording_02_30_50_support_overlays.png) · [RGB and spectra](reference_free/recording_02_30_50_rgb_and_spectra.png) · [Survival and geometry](reference_free/recording_02_30_50_survival_and_geometry.png) · [Historical crop spectra](reference_informed/recording_02_30_50_roi_spectra.png)
- original_recording_20_40 · [Overlays](reference_free/original_recording_20_40_support_overlays.png) · [RGB and spectra](reference_free/original_recording_20_40_rgb_and_spectra.png) · [Survival and geometry](reference_free/original_recording_20_40_survival_and_geometry.png) · [Historical crop spectra](reference_informed/original_recording_20_40_roi_spectra.png)

Run from the project directory using a fresh output suffix.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
..\.venv-cuda\Scripts\python.exe -B stage13_5.py prepare --output outputs/stage13_5_reproduction
..\.venv-cuda\Scripts\python.exe -B stage13_5.py predict --output outputs/stage13_5_reproduction
..\.venv-cuda\Scripts\python.exe -B stage13_5.py evaluate --output outputs/stage13_5_reproduction
```
