# Stage 14.1C · Frozen provisional pilot evaluation

The results below use the exploratory first-timestamp-rebased nominal-zero scenario. Provider subject/session identity, clock mapping and physical synchronization remain unverified. Strict accuracy is unavailable. The video was opened for hashing only. The single pilot reference was opened for evaluation after seal verification.

## Short-only comparison

| Grid | Method | Weighting | T-new matched result |
|---|---|---|---|
| primary | CHROM | bounded | No lower matched MAE against either comparator |
| primary | CHROM | equal | No lower matched MAE against either comparator |
| primary | POS | bounded | Lower matched MAE against one comparator |
| primary | POS | equal | No lower matched MAE against either comparator |
| secondary | CHROM | bounded | No lower matched MAE against either comparator |
| secondary | CHROM | equal | No lower matched MAE against either comparator |
| secondary | POS | bounded | No lower matched MAE against either comparator |
| secondary | POS | equal | No lower matched MAE against either comparator |

Negative Δ favors T-new. Gains and losses count within-5 BPM flips among jointly evaluable pairs. Coverage-only differences are exported separately in the matched metrics.

| Grid | Method | Weight | Comparator | Paired / planned | T-new MAE | Comparator MAE | Δ BPM | Within-5 gain / loss |
|---|---|---|---|---:|---:|---:|---:|---:|
| primary | POS | equal | T-long | 5 / 5 | 57.04 | 45.76 | 11.28 | 0 / 0 |
| primary | POS | equal | T-all | 5 / 5 | 57.04 | 47.20 | 9.84 | 0 / 0 |
| primary | POS | bounded | T-long | 5 / 5 | 54.28 | 60.64 | -6.36 | 0 / 0 |
| primary | POS | bounded | T-all | 5 / 5 | 54.28 | 47.20 | 7.08 | 0 / 0 |
| primary | CHROM | equal | T-long | 5 / 5 | 61.36 | 49.84 | 11.52 | 0 / 0 |
| primary | CHROM | equal | T-all | 5 / 5 | 61.36 | 48.40 | 12.96 | 0 / 0 |
| primary | CHROM | bounded | T-long | 5 / 5 | 61.60 | 49.72 | 11.88 | 0 / 0 |
| primary | CHROM | bounded | T-all | 5 / 5 | 61.60 | 48.40 | 13.20 | 0 / 0 |
| secondary | POS | equal | T-long | 5 / 5 | 48.23 | 42.23 | 6.00 | 0 / 0 |
| secondary | POS | equal | T-all | 5 / 5 | 48.23 | 45.23 | 3.00 | 0 / 0 |
| secondary | POS | bounded | T-long | 5 / 5 | 63.11 | 42.23 | 20.88 | 0 / 0 |
| secondary | POS | bounded | T-all | 5 / 5 | 63.11 | 45.23 | 17.88 | 0 / 0 |
| secondary | CHROM | equal | T-long | 5 / 5 | 51.23 | 45.23 | 6.00 | 0 / 0 |
| secondary | CHROM | equal | T-all | 5 / 5 | 51.23 | 46.07 | 5.16 | 0 / 0 |
| secondary | CHROM | bounded | T-long | 5 / 5 | 51.23 | 46.67 | 4.56 | 0 / 0 |
| secondary | CHROM | bounded | T-all | 5 / 5 | 51.23 | 46.07 | 5.16 | 0 / 0 |

**Primary bounded POS.** Lower matched MAE against one comparator on the frozen pilot. Stage 13.6 recorded a bounded short-only POS improvement on recording_02 under its historical conditional alignment policy. The development observations below retain their original policy labels.

| Recording | Grid | Branch | Available for error / planned | MAE (BPM) | Within 5 |
|---|---|---|---:|---:|---:|
| original_recording | primary | T-long | 3 / 3 | 6.97 | 1 |
| original_recording | primary | T-all | 3 / 3 | 16.77 | 0 |
| original_recording | primary | T-new | 3 / 3 | 23.06 | 0 |
| recording_02 | primary | T-long | 5 / 5 | 44.19 | 0 |
| recording_02 | primary | T-all | 5 / 5 | 43.59 | 0 |
| recording_02 | primary | T-new | 5 / 5 | 13.78 | 3 |
| recording_02 | secondary | T-long | 5 / 5 | 44.25 | 0 |
| recording_02 | secondary | T-all | 5 / 5 | 45.57 | 0 |
| recording_02 | secondary | T-new | 5 / 5 | 6.14 | 4 |
| subject_04_placeholder | primary | T-all | 5 / 5 | 47.20 | 0 |
| subject_04_placeholder | primary | T-long | 5 / 5 | 60.64 | 0 |
| subject_04_placeholder | primary | T-new | 5 / 5 | 54.28 | 0 |
| subject_04_placeholder | secondary | T-all | 5 / 5 | 45.23 | 0 |
| subject_04_placeholder | secondary | T-long | 5 / 5 | 42.23 | 0 |
| subject_04_placeholder | secondary | T-new | 5 / 5 | 63.11 | 0 |

## Coverage and timing

The frozen table has 156 resolved predictions across 180 planned rows. 156 rows support exploratory errors. The reference supports 10 of 10 distinct grid/window bounds. Face ROI is a conventional comparator. Overlapping windows and grids share observations, and the pilot supplies only one recording.

| Grid | Method | Branch | Weight | Resolved / supported / evaluable / planned | MAE (BPM) | Within 5 |
|---|---|---|---|---:|---:|---:|
| primary | CHROM | Face ROI | historical | 3 / 5 / 3 / 5 | 107.49 | 0 |
| primary | CHROM | T-all | bounded | 5 / 5 / 5 / 5 | 48.40 | 0 |
| primary | CHROM | T-all | equal | 5 / 5 / 5 / 5 | 48.40 | 0 |
| primary | CHROM | T-long | bounded | 5 / 5 / 5 / 5 | 49.72 | 0 |
| primary | CHROM | T-long | equal | 5 / 5 / 5 / 5 | 49.84 | 0 |
| primary | CHROM | T-new | bounded | 5 / 5 / 5 / 5 | 61.60 | 0 |
| primary | CHROM | T-new | equal | 5 / 5 / 5 / 5 | 61.36 | 0 |
| primary | CHROM | T20 | equal | 5 / 5 / 5 / 5 | 42.64 | 0 |
| primary | CHROM | V1 | historical | 1 / 5 / 1 / 5 | 57.89 | 0 |
| primary | POS | Face ROI | historical | 4 / 5 / 4 / 5 | 86.17 | 0 |
| primary | POS | T-all | bounded | 5 / 5 / 5 / 5 | 47.20 | 0 |
| primary | POS | T-all | equal | 5 / 5 / 5 / 5 | 47.20 | 0 |
| primary | POS | T-long | bounded | 5 / 5 / 5 / 5 | 60.64 | 0 |
| primary | POS | T-long | equal | 5 / 5 / 5 / 5 | 45.76 | 0 |
| primary | POS | T-new | bounded | 5 / 5 / 5 / 5 | 54.28 | 0 |
| primary | POS | T-new | equal | 5 / 5 / 5 / 5 | 57.04 | 0 |
| primary | POS | T20 | equal | 5 / 5 / 5 / 5 | 25.84 | 1 |
| primary | POS | V1 | historical | 0 / 5 / 0 / 5 | — | 0 |
| secondary | CHROM | Face ROI | historical | 3 / 5 / 3 / 5 | 81.31 | 0 |
| secondary | CHROM | T-all | bounded | 5 / 5 / 5 / 5 | 46.07 | 0 |
| secondary | CHROM | T-all | equal | 5 / 5 / 5 / 5 | 46.07 | 0 |
| secondary | CHROM | T-long | bounded | 5 / 5 / 5 / 5 | 46.67 | 0 |
| secondary | CHROM | T-long | equal | 5 / 5 / 5 / 5 | 45.23 | 0 |
| secondary | CHROM | T-new | bounded | 5 / 5 / 5 / 5 | 51.23 | 0 |
| secondary | CHROM | T-new | equal | 5 / 5 / 5 / 5 | 51.23 | 0 |
| secondary | CHROM | T20 | equal | 5 / 5 / 5 / 5 | 49.67 | 0 |
| secondary | CHROM | V1 | historical | 2 / 5 / 2 / 5 | 58.91 | 0 |
| secondary | POS | Face ROI | historical | 3 / 5 / 3 / 5 | 82.31 | 0 |
| secondary | POS | T-all | bounded | 5 / 5 / 5 / 5 | 45.23 | 0 |
| secondary | POS | T-all | equal | 5 / 5 / 5 / 5 | 45.23 | 0 |
| secondary | POS | T-long | bounded | 5 / 5 / 5 / 5 | 42.23 | 0 |
| secondary | POS | T-long | equal | 5 / 5 / 5 / 5 | 42.23 | 0 |
| secondary | POS | T-new | bounded | 5 / 5 / 5 / 5 | 63.11 | 0 |
| secondary | POS | T-new | equal | 5 / 5 / 5 / 5 | 48.23 | 0 |
| secondary | POS | T20 | equal | 5 / 5 / 5 / 5 | 36.70 | 1 |
| secondary | POS | V1 | historical | 0 / 5 / 0 / 5 | — | 0 |

Archived decoder and raw reference origins were 0.000000 s and 0.000000 s. The historical evaluator integrates the reported HR row over exact bounds with piecewise-linear interpolation and no extrapolation. Stage 13.6 used the saved clock axes under an assumed common zero. This scenario explicitly subtracts each origin, which produces the same numerical axes when both starts are zero.

Reference duplicate groups totaled 0. The largest window support gap was 0.093 s against the frozen 0.25 s limit.

## Archived spectra and contribution

- primary CHROM T-new bounded peaks in BPM were 72.0, 80.4, 105.0, 150.0, 75.0. Its largest single-ID weight was 0.18, with minimum effective ID count 11.20.
- primary POS T-new bounded peaks in BPM were 60.0, 112.2, 127.8, 60.0, 61.8. Its largest single-ID weight was 0.19, with minimum effective ID count 11.18.
- secondary CHROM T-new bounded peaks in BPM were 75.0, 75.0, 105.0, 97.8, 90.0. Its largest single-ID weight was 0.18, with minimum effective ID count 10.93.
- secondary POS T-new bounded peaks in BPM were 60.0, 120.0, 127.2, 60.0, 105.0. Its largest single-ID weight was 0.18, with minimum effective ID count 10.90.

The most frequent archived bounded-weight peak values and counts were [(75.0, 12), (82.2, 8), (105.0, 7), (90.0, 5), (60.0, 5)]. Repeated peaks are compatible with persistent periodic structure. Their physiological or nuisance origin remains unresolved. Archived ID weights describe concentration. A crop-based classification is unavailable for this pilot.

## Verification

Verified 243 source hashes before and after evaluation. Runtime through summary generation was 60.3 seconds. The regression and exact-join fixtures passed. Other recordings were outside the dataset access boundary. The study did not run extraction, tune parameters or promote a branch.

[Regression log](regression_results.txt) · [Matched metrics](matched_metrics.csv) · [Strict status](strict_status.csv) · [Historical matched contrasts](historical_matched_comparison.csv) · [Primary and secondary rate plots](plots/)
