# Stage 14.1E waveform-derived reference verification

The replay uses the frozen exploratory first-timestamp-rebased nominal-zero policy on each development recording. Strict physical synchronization remains unavailable. All accuracy results concern frozen rates. Overlapping windows and grids share observations. The three recordings provide no independent-subject validation.

## Contact targets and clock checks

| Recording | Grid | FFT resolved | Both beats accepted | FFT and beats agree | Max rebased vs archived HR delta (BPM) |
|---|---|---:|---:|---:|---:|
| original_recording | primary | 3/3 | 3/3 | 2/3 | 0.00 |
| recording_02 | primary | 5/5 | 5/5 | 5/5 | 0.00 |
| recording_02 | secondary | 5/5 | 5/5 | 5/5 | 0.00 |
| subject_04_placeholder | primary | 5/5 | 5/5 | 5/5 | 0.00 |
| subject_04_placeholder | secondary | 5/5 | 5/5 | 5/5 | 0.00 |

subject_04_placeholder decoder/contact first timestamps were 0 / 0 s. The contact row had 0 duplicate groups and 0 excess samples. Global median contact interval was 0.033 s.

original_recording decoder/contact first timestamps were 0 / 0 s. The contact row had 1 duplicate groups and 1 excess samples. Global median contact interval was 0.035 s.

recording_02 decoder/contact first timestamps were 0 / 0 s. The contact row had 0 duplicate groups and 0 excess samples. Global median contact interval was 0.033 s.

Pilot primary [20,40) reproduced 5.05 BPM reported HR, 131.80 BPM contact FFT, and 129.87 / 129.87 BPM positive/negative beat rates. Both methods share one sensor and can share harmonics or artifacts.

## Does pilot Face ROI agree with the contact waveform?

The table gives within-5 counts over jointly evaluable windows and includes the planned count. The original reported-HR comparison remains a separate target.

| Grid | Method | Target | Joint / planned | Within 5 / joint | MAE (BPM) |
|---|---|---|---:|---:|---:|
| primary | chrom | archived_reported_hr | 3/5 | 0/3 | 107.49 |
| primary | chrom | negative_beat | 3/5 | 3/3 | 2.15 |
| primary | chrom | positive_beat | 3/5 | 3/3 | 2.15 |
| primary | chrom | spectral | 3/5 | 3/3 | 0.23 |
| primary | chrom | spectral_agreement | 3/5 | 3/3 | 0.23 |
| primary | pos | archived_reported_hr | 4/5 | 0/4 | 86.17 |
| primary | pos | negative_beat | 4/5 | 4/4 | 1.96 |
| primary | pos | positive_beat | 4/5 | 4/4 | 1.96 |
| primary | pos | spectral | 4/5 | 3/4 | 1.67 |
| primary | pos | spectral_agreement | 4/5 | 3/4 | 1.67 |
| secondary | chrom | archived_reported_hr | 3/5 | 0/3 | 81.31 |
| secondary | chrom | negative_beat | 3/5 | 3/3 | 2.83 |
| secondary | chrom | positive_beat | 3/5 | 3/3 | 2.83 |
| secondary | chrom | spectral | 3/5 | 2/3 | 3.93 |
| secondary | chrom | spectral_agreement | 3/5 | 2/3 | 3.93 |
| secondary | pos | archived_reported_hr | 3/5 | 0/3 | 82.31 |
| secondary | pos | negative_beat | 3/5 | 3/3 | 1.83 |
| secondary | pos | positive_beat | 3/5 | 3/3 | 1.83 |
| secondary | pos | spectral | 3/5 | 2/3 | 2.93 |
| secondary | pos | spectral_agreement | 3/5 | 2/3 | 2.93 |

Across the two methods and overlapping grids, 10/13 jointly evaluable Face ROI rows were within 5 BPM of the FFT, out of 20 planned rows. This is a descriptive row count.

## Does T-new beat matched T-long or T-all?

Each cell reports mean paired absolute-error difference in BPM and the joint denominator. Negative means T-new had lower error. Each row uses the same method, weighting and tracklet duration for both branches. Differences between target policies are descriptive.

| Recording | Grid | Method | Duration | Weight | Control | FFT | Positive beat | Negative beat | Archived HR |
|---|---|---|---:|---|---|---:|---:|---:|---:|
| original_recording | primary | chrom | 4 | bounded | T-all | 11.60 (3/3) | 11.60 (3/3) | 11.60 (3/3) | 11.60 (3/3) |
| original_recording | primary | chrom | 4 | bounded | T-long | 11.40 (3/3) | 11.40 (3/3) | 11.40 (3/3) | 11.40 (3/3) |
| original_recording | primary | chrom | 8 | bounded | T-all | -3.27 (3/3) | -2.40 (3/3) | -2.40 (3/3) | -2.40 (3/3) |
| original_recording | primary | chrom | 8 | bounded | T-long | -10.87 (3/3) | -10.00 (3/3) | -10.00 (3/3) | -10.00 (3/3) |
| original_recording | primary | chrom | 4 | equal | T-all | 10.00 (3/3) | 10.00 (3/3) | 10.00 (3/3) | 10.00 (3/3) |
| original_recording | primary | chrom | 4 | equal | T-long | 9.80 (3/3) | 9.80 (3/3) | 9.80 (3/3) | 9.80 (3/3) |
| original_recording | primary | chrom | 8 | equal | T-all | -3.47 (3/3) | -2.60 (3/3) | -2.60 (3/3) | -2.60 (3/3) |
| original_recording | primary | chrom | 8 | equal | T-long | -10.87 (3/3) | -10.00 (3/3) | -10.00 (3/3) | -10.00 (3/3) |
| original_recording | primary | pos | 4 | bounded | T-all | 18.07 (3/3) | 16.57 (3/3) | 16.57 (3/3) | 13.99 (3/3) |
| original_recording | primary | pos | 4 | bounded | T-long | 27.87 (3/3) | 26.37 (3/3) | 26.37 (3/3) | 23.79 (3/3) |
| original_recording | primary | pos | 8 | bounded | T-all | 6.80 (3/3) | 9.77 (3/3) | 9.77 (3/3) | 6.29 (3/3) |
| original_recording | primary | pos | 8 | bounded | T-long | 15.73 (3/3) | 16.20 (3/3) | 16.20 (3/3) | 16.09 (3/3) |
| original_recording | primary | pos | 4 | equal | T-all | 18.07 (3/3) | 16.57 (3/3) | 16.57 (3/3) | 13.99 (3/3) |
| original_recording | primary | pos | 4 | equal | T-long | 18.27 (3/3) | 16.77 (3/3) | 16.77 (3/3) | 14.19 (3/3) |
| original_recording | primary | pos | 8 | equal | T-all | 17.80 (3/3) | 20.77 (3/3) | 20.77 (3/3) | 17.29 (3/3) |
| original_recording | primary | pos | 8 | equal | T-long | 17.80 (3/3) | 20.77 (3/3) | 20.77 (3/3) | 17.29 (3/3) |
| recording_02 | primary | chrom | 4 | bounded | T-all | -14.40 (5/5) | -14.40 (5/5) | -14.40 (5/5) | -14.40 (5/5) |
| recording_02 | primary | chrom | 4 | bounded | T-long | -14.40 (5/5) | -14.40 (5/5) | -14.40 (5/5) | -14.40 (5/5) |
| recording_02 | primary | chrom | 8 | bounded | T-all | -13.66 (5/5) | -15.00 (5/5) | -15.00 (5/5) | -14.46 (5/5) |
| recording_02 | primary | chrom | 8 | bounded | T-long | -13.78 (5/5) | -15.12 (5/5) | -15.12 (5/5) | -14.58 (5/5) |
| recording_02 | primary | chrom | 4 | equal | T-all | -11.40 (5/5) | -11.40 (5/5) | -11.40 (5/5) | -11.40 (5/5) |
| recording_02 | primary | chrom | 4 | equal | T-long | -11.40 (5/5) | -11.40 (5/5) | -11.40 (5/5) | -11.40 (5/5) |
| recording_02 | primary | chrom | 8 | equal | T-all | -8.33 (5/5) | -9.12 (5/5) | -9.12 (5/5) | -8.58 (5/5) |
| recording_02 | primary | chrom | 8 | equal | T-long | -8.45 (5/5) | -9.24 (5/5) | -9.24 (5/5) | -8.70 (5/5) |
| recording_02 | primary | pos | 4 | bounded | T-all | -17.94 (5/5) | -17.88 (5/5) | -17.88 (5/5) | -17.88 (5/5) |
| recording_02 | primary | pos | 4 | bounded | T-long | -24.00 (5/5) | -24.00 (5/5) | -24.00 (5/5) | -24.00 (5/5) |
| recording_02 | primary | pos | 8 | bounded | T-all | -29.02 (5/5) | -30.36 (5/5) | -30.36 (5/5) | -29.82 (5/5) |
| recording_02 | primary | pos | 8 | bounded | T-long | -29.62 (5/5) | -30.96 (5/5) | -30.96 (5/5) | -30.42 (5/5) |
| recording_02 | primary | pos | 4 | equal | T-all | -24.00 (5/5) | -24.00 (5/5) | -24.00 (5/5) | -24.00 (5/5) |
| recording_02 | primary | pos | 4 | equal | T-long | -24.12 (5/5) | -24.12 (5/5) | -24.12 (5/5) | -24.12 (5/5) |
| recording_02 | primary | pos | 8 | equal | T-all | -3.48 (5/5) | -3.48 (5/5) | -3.48 (5/5) | -3.48 (5/5) |
| recording_02 | primary | pos | 8 | equal | T-long | -4.08 (5/5) | -4.08 (5/5) | -4.08 (5/5) | -4.08 (5/5) |
| recording_02 | secondary | chrom | 4 | bounded | T-all | -8.34 (5/5) | -8.40 (5/5) | -8.40 (5/5) | -8.40 (5/5) |
| recording_02 | secondary | chrom | 4 | bounded | T-long | -8.34 (5/5) | -8.40 (5/5) | -8.40 (5/5) | -8.40 (5/5) |
| recording_02 | secondary | chrom | 8 | bounded | T-all | -19.95 (5/5) | -22.41 (5/5) | -22.41 (5/5) | -21.32 (5/5) |
| recording_02 | secondary | chrom | 8 | bounded | T-long | -20.55 (5/5) | -23.01 (5/5) | -23.01 (5/5) | -21.92 (5/5) |
| recording_02 | secondary | chrom | 4 | equal | T-all | -2.52 (5/5) | -2.52 (5/5) | -2.52 (5/5) | -2.52 (5/5) |
| recording_02 | secondary | chrom | 4 | equal | T-long | -2.52 (5/5) | -2.52 (5/5) | -2.52 (5/5) | -2.52 (5/5) |
| recording_02 | secondary | chrom | 8 | equal | T-all | -13.06 (5/5) | -14.97 (5/5) | -14.97 (5/5) | -13.88 (5/5) |
| recording_02 | secondary | chrom | 8 | equal | T-long | -13.66 (5/5) | -15.57 (5/5) | -15.57 (5/5) | -14.48 (5/5) |
| recording_02 | secondary | pos | 4 | bounded | T-all | -4.68 (5/5) | -4.68 (5/5) | -4.68 (5/5) | -4.68 (5/5) |
| recording_02 | secondary | pos | 4 | bounded | T-long | -7.08 (5/5) | -7.08 (5/5) | -7.08 (5/5) | -7.08 (5/5) |
| recording_02 | secondary | pos | 8 | bounded | T-all | -38.07 (5/5) | -40.53 (5/5) | -40.53 (5/5) | -39.44 (5/5) |
| recording_02 | secondary | pos | 8 | bounded | T-long | -36.75 (5/5) | -39.21 (5/5) | -39.21 (5/5) | -38.12 (5/5) |
| recording_02 | secondary | pos | 4 | equal | T-all | -7.08 (5/5) | -7.08 (5/5) | -7.08 (5/5) | -7.08 (5/5) |
| recording_02 | secondary | pos | 4 | equal | T-long | -7.08 (5/5) | -7.08 (5/5) | -7.08 (5/5) | -7.08 (5/5) |
| recording_02 | secondary | pos | 8 | equal | T-all | -22.54 (5/5) | -23.88 (5/5) | -23.88 (5/5) | -23.78 (5/5) |
| recording_02 | secondary | pos | 8 | equal | T-long | -21.34 (5/5) | -22.68 (5/5) | -22.68 (5/5) | -22.58 (5/5) |
| subject_04_placeholder | primary | chrom | 8 | bounded | T-all | -2.80 (5/5) | -2.03 (5/5) | -2.03 (5/5) | 13.20 (5/5) |
| subject_04_placeholder | primary | chrom | 8 | bounded | T-long | -1.24 (5/5) | -0.47 (5/5) | -0.47 (5/5) | 11.88 (5/5) |
| subject_04_placeholder | primary | chrom | 8 | equal | T-all | -2.56 (5/5) | -1.79 (5/5) | -1.79 (5/5) | 12.96 (5/5) |
| subject_04_placeholder | primary | chrom | 8 | equal | T-long | -1.12 (5/5) | -0.35 (5/5) | -0.35 (5/5) | 11.52 (5/5) |
| subject_04_placeholder | primary | pos | 8 | bounded | T-all | -5.40 (5/5) | -5.40 (5/5) | -5.40 (5/5) | 7.08 (5/5) |
| subject_04_placeholder | primary | pos | 8 | bounded | T-long | 8.04 (5/5) | 8.04 (5/5) | 8.04 (5/5) | -6.36 (5/5) |
| subject_04_placeholder | primary | pos | 8 | equal | T-all | -7.92 (5/5) | -7.92 (5/5) | -7.92 (5/5) | 9.84 (5/5) |
| subject_04_placeholder | primary | pos | 8 | equal | T-long | -9.36 (5/5) | -9.36 (5/5) | -9.36 (5/5) | 11.28 (5/5) |
| subject_04_placeholder | secondary | chrom | 8 | bounded | T-all | -2.28 (5/5) | -2.28 (5/5) | -2.28 (5/5) | 5.16 (5/5) |
| subject_04_placeholder | secondary | chrom | 8 | bounded | T-long | -1.68 (5/5) | -1.68 (5/5) | -1.68 (5/5) | 4.56 (5/5) |
| subject_04_placeholder | secondary | chrom | 8 | equal | T-all | -2.28 (5/5) | -2.28 (5/5) | -2.28 (5/5) | 5.16 (5/5) |
| subject_04_placeholder | secondary | chrom | 8 | equal | T-long | -3.12 (5/5) | -3.12 (5/5) | -3.12 (5/5) | 6.00 (5/5) |
| subject_04_placeholder | secondary | pos | 8 | bounded | T-all | -17.88 (5/5) | -17.88 (5/5) | -17.88 (5/5) | 17.88 (5/5) |
| subject_04_placeholder | secondary | pos | 8 | bounded | T-long | -14.88 (5/5) | -14.88 (5/5) | -14.88 (5/5) | 20.88 (5/5) |
| subject_04_placeholder | secondary | pos | 8 | equal | T-all | -3.00 (5/5) | -3.00 (5/5) | -3.00 (5/5) | 3.00 (5/5) |
| subject_04_placeholder | secondary | pos | 8 | equal | T-long | 0.00 (5/5) | 0.00 (5/5) | 0.00 (5/5) | 6.00 (5/5) |

- original_recording, primary. T-new had lower spectral-target MAE in 4/16 evaluable configurations and higher MAE in 12/16. Ties accounted for 0, with 0 unavailable comparisons.
- recording_02, primary. T-new had lower spectral-target MAE in 16/16 evaluable configurations and higher MAE in 0/16. Ties accounted for 0, with 0 unavailable comparisons.
- recording_02, secondary. T-new had lower spectral-target MAE in 16/16 evaluable configurations and higher MAE in 0/16. Ties accounted for 0, with 0 unavailable comparisons.
- subject_04_placeholder, primary. T-new had lower spectral-target MAE in 7/8 evaluable configurations and higher MAE in 1/8. Ties accounted for 0, with 0 unavailable comparisons.
- subject_04_placeholder, secondary. T-new had lower spectral-target MAE in 7/8 evaluable configurations and higher MAE in 0/8. Ties accounted for 1, with 0 unavailable comparisons.

## Are the two waveform estimators consistent?

Use the agreement counts above and the beat columns in the matched table. The spectral-agreement sensitivity keeps only windows where both beat polarities passed and are within 6 BPM of the FFT. The beat-only targets retain their own supported denominators. Candidate and runner-up powers and interval arrays are in the diagnostics.

## Are low-frequency superpixel rates still common?

The predeclared descriptive threshold is below 90 BPM. Counts include overlapping windows and repeated configurations.

| Recording | Grid | V1 and tracklet rates below 90 BPM / resolved |
|---|---|---:|
| original_recording | primary | 38/87 |
| recording_02 | primary | 124/144 |
| recording_02 | secondary | 121/144 |
| subject_04_placeholder | primary | 47/71 |
| subject_04_placeholder | secondary | 49/72 |

## Remaining uncertainty and intake checks

The provider pairing, oximeter HR-code semantics, clock offset, latency and drift are unresolved. The waveform reference may contain motion or harmonics. Another expensive run should follow verified provider session pairing, terms and file hashes, independent clock mapping, and a fixed structural intake checklist for row schema, finite samples, clock direction, duplicates, support brackets and gaps. Freeze the waveform and reported-HR policies and run a reference-only screen before extraction. Keep a strict unavailable status when physical timing cannot be verified.

## Integrity

Pilot reproduced 10 windows across 28 archived diagnostic fields, and the sealed rate table retained all 180 planned rows and 156 resolved rates. Historical rates and archived error arithmetic were verified. Input hashes matched before and after replay. The open log excludes held-out and other UBFC recordings. No video decode or extraction occurred.

Replay wall time was 29.69 s. Peak evaluator working set was 462.0 MiB. Regression runtime is recorded separately.

[Policy](frozen_reference_policy.json) · [Sources](source_notes.md) · [Diagnostics](reference_window_diagnostics.csv) · [Metrics](metrics.csv) · [Matched windows](matched_windows.csv) · [Hash verification](hash_verification.json) · [Plots](plots)
