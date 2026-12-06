# Stage 13.3 · Local spatial pooling and candidate-signal feasibility

The experiment compared Stage 5 POS and CHROM on raw RGB from individual superpixels and fixed three- and five-ID neighborhoods in the original recording and recording_02. All three configurations remain experimental. V1, V2-A and V2-B remain frozen. Physical synchronization is unverified, so there are zero evaluable strict HR errors. This stage produced candidate spectra and descriptive comparisons. It produced no new HR estimate or selector.

## Matched evidence and candidate availability

The target windows are 20 s at native FPS. S1, P3 and P5 use up to 2 s of actual RGB samples per side. Persistent neighbors share a 4-connected edge in at least two of the first, lower midpoint and last frames. The group uses fixed membership and normalized median target areas. Each P3/P5 comparison recomputes its anchor alone with identical input bounds. Duplicate memberships count once in population totals and each anchor stays visible in matched rows. Groups and windows overlap.

| Recording / grid | Method | S1 valid / resolved / groups | P3 valid / resolved / groups | P5 valid / resolved / groups |
|---|---|---:|---:|---:|
| original_recording / primary | CHROM | 160/160/243 | 145/145/219 | 105/105/158 |
| original_recording / primary | POS | 243/236/243 | 219/212/219 | 158/147/158 |
| recording_02 / primary | CHROM | 417/417/518 | 390/389/484 | 298/296/368 |
| recording_02 / primary | POS | 518/456/518 | 484/394/484 | 368/286/368 |
| recording_02 / secondary | CHROM | 519/518/519 | 485/484/485 | 372/371/372 |
| recording_02 / secondary | POS | 519/456/519 | 485/392/485 | 372/300/372 |

Each quality cell below shows increased / decreased pairs. The parenthesized value is the number with a measurement on both traces, including unchanged values. The candidate support statistic is the geometric mean of the two half-window neighborhood power ratios. The exports include per-window counts, the availability of both traces, and frequency and entropy changes.

| Recording / grid | Method | Pool | Concentration | Periodicity | Half-window support |
|---|---|---|---:|---:|---:|
| original_recording / primary | CHROM | P3 | 79/68 (147) | 74/73 (147) | 64/83 (147) |
| original_recording / primary | CHROM | P5 | 50/55 (105) | 60/45 (105) | 46/59 (105) |
| original_recording / primary | POS | P3 | 114/94 (208) | 109/99 (208) | 91/117 (208) |
| original_recording / primary | POS | P5 | 68/73 (141) | 69/72 (141) | 74/67 (141) |
| recording_02 / primary | CHROM | P3 | 210/188 (398) | 208/190 (398) | 203/195 (398) |
| recording_02 / primary | CHROM | P5 | 168/128 (296) | 158/138 (296) | 163/133 (296) |
| recording_02 / primary | POS | P3 | 209/171 (380) | 183/197 (380) | 201/179 (380) |
| recording_02 / primary | POS | P5 | 158/108 (266) | 111/155 (266) | 155/111 (266) |
| recording_02 / secondary | CHROM | P3 | 282/214 (496) | 248/248 (496) | 252/243 (496) |
| recording_02 / secondary | CHROM | P5 | 209/161 (370) | 201/169 (370) | 200/170 (370) |
| recording_02 / secondary | POS | P3 | 209/170 (379) | 191/188 (379) | 193/186 (379) |
| recording_02 / secondary | POS | P5 | 158/122 (280) | 118/162 (280) | 160/120 (280) |

## Conditional frequency proximity

The target is the frozen reported HR under the nominal-zero assumption. The 5 BPM summary below uses resolved groups for dominant fractions and groups with at least one interior peak for oracle fractions. At most three peaks were ranked by power with minimum 0.10 Hz separation on the original FFT grid. The oracle checks whether any listed peak falls near the target. It has more opportunities for a chance match and cannot establish a physiological source. The exports include 3 and 10 BPM and the exact per-window, candidate and paired denominators.

| Recording / grid | Method | Config | Dominant groups / resolved | Dominant windows | Top-three groups / with peaks | Top-three windows | Matched dominant gains / losses (both resolved) |
|---|---|---|---:|---:|---:|---:|---:|
| original_recording / primary | CHROM | S1 | 11/160 | 2/3 | 37/160 | 2/3 | — |
| original_recording / primary | CHROM | P3 | 9/145 | 2/3 | 29/145 | 2/3 | 9/8 (147) |
| original_recording / primary | CHROM | P5 | 12/105 | 2/3 | 37/105 | 2/3 | 10/6 (105) |
| original_recording / primary | POS | S1 | 14/236 | 3/3 | 49/243 | 3/3 | — |
| original_recording / primary | POS | P3 | 11/212 | 3/3 | 32/219 | 3/3 | 9/8 (208) |
| original_recording / primary | POS | P5 | 8/147 | 3/3 | 22/158 | 3/3 | 8/8 (141) |
| recording_02 / primary | CHROM | S1 | 31/417 | 4/5 | 93/417 | 4/5 | — |
| recording_02 / primary | CHROM | P3 | 26/389 | 4/5 | 81/390 | 4/5 | 23/24 (398) |
| recording_02 / primary | CHROM | P5 | 18/296 | 3/5 | 58/298 | 4/5 | 16/17 (296) |
| recording_02 / primary | POS | S1 | 28/456 | 5/5 | 91/518 | 5/5 | — |
| recording_02 / primary | POS | P3 | 20/394 | 4/5 | 76/484 | 5/5 | 20/18 (380) |
| recording_02 / primary | POS | P5 | 7/286 | 4/5 | 50/368 | 5/5 | 6/11 (266) |
| recording_02 / secondary | CHROM | S1 | 41/518 | 5/5 | 115/519 | 5/5 | — |
| recording_02 / secondary | CHROM | P3 | 23/484 | 4/5 | 88/485 | 5/5 | 20/33 (496) |
| recording_02 / secondary | CHROM | P5 | 11/371 | 3/5 | 70/372 | 5/5 | 10/25 (370) |
| recording_02 / secondary | POS | S1 | 27/456 | 5/5 | 83/519 | 5/5 | — |
| recording_02 / secondary | POS | P3 | 19/392 | 5/5 | 77/485 | 5/5 | 14/18 (379) |
| recording_02 / secondary | POS | P5 | 12/300 | 4/5 | 49/372 | 5/5 | 12/15 (280) |

## What the experiment supports

1. Pooling produced more increases than decreases in all three matched quality measures in 4/12 method/grid/size comparisons. These measures describe spectral structure and temporal repeatability. The fixed-seed fixtures showed that pooling reduces independent noise while preserving coherent nuisance and allowing mixed-phase patches to cancel a known pulse. The leave-group-out common-mode and motion tables show associations without attributing a cause.
2. At 5 BPM, the alternative-peak search added 316 S1, 275 P3 and 218 P5 candidate-windows over the dominant counts across the three grids. When an interior alternative was near the target, dominant-peak ranking limited frequency proximity. Rows with no near listed peak leave extraction feasibility unresolved because a weaker component may exist and the reference clock is unverified.
3. Across the 12 pooled method/grid/size comparisons, dominant proximity gains outnumbered losses in 4, and losses outnumbered gains in 7. Population coverage exceeded S1 in 0 comparisons. The per-window exports show where gains and losses occurred. The two recording_02 grids share samples, and both recordings are development data.
4. The paired losses in the table show cases where pooling moved a plausible-frequency singleton away from the target. The retrospective midpoint crop diagnostic was unavailable for 0/6732 candidate-windows. Crop overlap describes location only. The frozen face ROI traces yielded 24/26 resolved descriptive spectra. Neither diagnostic identifies the physical source of an oscillation.
5. The development evidence does not justify promoting a pooling configuration or changing the selector. A bounded investigation of retained pixel support through tracking would help distinguish stable subject support from mixtures of changing regions before further selector work.

For original_recording primary CHROM P3, median midpoint crop overlap was 0.0% for far groups (136 with crop support) and 0.0% for near groups (9 with crop support). The near/far table gives the corresponding distributions by grid and method.

## Context and integrity checks

On joint interior support the median per-candidate maximum absolute waveform difference from historical extraction was 0 across 1280 candidates for POS, 0 across 397 candidates for CHROM with an unchanged overlap phase, and 0.00147 across 883 candidates for shifted CHROM. The exact phase fixture and the original versus clipped trace audit distinguish CHROM window re-anchoring from target support loss. The historical full-track singleton rows are exported separately from matched S1.
Target failure reasons by affected unique group and method were {'zero_hann_weight': 475}. The context audit gives recording clipping, observation-limited endpoints and actual Hann/tail statuses. Numeric label footprints were used for both recordings. Original exact RGB frame pixels were unavailable for retrospective display.

All 6 synthetic tests and 158 regression tests passed. Development cache processing performed zero video decodes and zero tracking calls. Recordings 03 and 04 stayed held out. The evaluation verified the Stage 13.2 freeze and 88 additional historical artifact digests, and verified the new freeze at entry and exit.

| Phase | Wall time (s) | Peak working set (MiB) |
|---|---:|---:|
| preparation | 39.0 | 98.3 |
| prediction | 121.3 | 561.8 |
| evaluation | 28.1 | 347.6 |

[Frozen configuration](stage13_3_config.json) · [Preregistration](preregistration.json) · [Feature freeze](prediction_freeze.json) · [Access receipt](prediction/prediction_run.json) · [Synthetic tests](synthetic_results.txt) · [Regression suite](regression_results.txt)

[Matched quality and frequency plots](plots/matched_quality_and_dominant_frequencies.png) · [Conditional coverage plot](reference_informed/plots/near_reference_coverage.png) · [Reference diagnostics](reference_informed)
- [original recording primary matched footprint and traces](reference_informed/plots/original_recording_primary_matched_example.png)
- [recording 02 primary matched footprint and traces](reference_informed/plots/recording_02_primary_matched_example.png)
- [recording 02 secondary matched footprint and traces](reference_informed/plots/recording_02_secondary_matched_example.png)

Reproduce from the project directory using a fresh destination.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
..\.venv-cuda\Scripts\python.exe -B stage13_3.py prepare --output outputs/stage13_3_reproduction
..\.venv-cuda\Scripts\python.exe -B stage13_3.py predict --output outputs/stage13_3_reproduction
..\.venv-cuda\Scripts\python.exe -B stage13_3.py evaluate --output outputs/stage13_3_reproduction
```
