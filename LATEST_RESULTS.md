# Latest results

**Checkpoint: Stage 14.1E, waveform-derived reference replay.** The team kept the rates and matched windows frozen and compared them against two estimates from the contact waveform. The first-timestamp-rebased nominal-zero clock is exploratory. Physical synchrony, provider pairing, and performance across independent subjects remain unverified.

## Contact reference findings

In the provisional pilot primary `[20,40)` window, the archived reported-HR target was 5.05 BPM. The contact waveform yielded 131.80 BPM by FFT and 129.87 BPM from each beat polarity. Stage 14.1D reproduced the archived computations and identified the low values in the reported-HR row. Provider decoding and invalid-value semantics remain unresolved. The beat and spectral detectors use the same contact signal and can share artifacts or harmonics.

The waveform FFT resolved every planned window. Both beat polarities passed across the five recording/grid combinations. The FFT and beats agreed in 2/3 original primary windows and 5/5 windows in each other grid. Separate first-timestamp rebasing made no difference to the archived reported-HR target in the evaluated windows.

## Pilot face baseline against the contact FFT

| Grid | Method | Joint / planned | Within 5 BPM / joint | MAE (BPM) |
| --- | --- | ---: | ---: | ---: |
| Primary | CHROM | 3/5 | 3/3 | 0.23 |
| Primary | POS | 4/5 | 3/4 | 1.67 |
| Secondary | CHROM | 3/5 | 2/3 | 3.93 |
| Secondary | POS | 3/5 | 2/3 | 2.93 |

Across the two methods and overlapping grids, 10/13 jointly evaluable rows were within 5 BPM of the contact FFT, out of 20 planned rows. This is a descriptive row count.

## Short-tracklet comparison

Against the contact FFT, short-only T-new had lower matched MAE in 4/16 configurations on the original primary grid, 16/16 on each grid of `recording_02`, and 7/8 on each provisional-pilot grid. The remaining pilot secondary comparison tied. Comparisons are matched within recordings, methods, durations, and weights. Configuration counts share windows and are descriptive. Low-frequency superpixel predictions remain a recurring failure mode.

The archive supports preserving the conventional face control and continuing to investigate short-tracklet evidence and background nuisance. Branch promotion requires stronger paired evidence with suitable, synchronized reference data. The proposed colour-grouping direction awaits review.

- [Stage 14.1E verification report](Temporal_Superpixel_rPPG/outputs/stage14_1e_04/stage14_1e_verification_report.md)
- [Stage 14.1D reference integrity and face audit](Temporal_Superpixel_rPPG/outputs/stage14_1d_reference_audit_04/stage14_1d_verification_report.md)
- [Stage 14.1C frozen reported-HR evaluation](Temporal_Superpixel_rPPG/outputs/stage14_1c/stage14_1c_verification_report.md)
- [Current review and proposed design](CURRENT_TASK.md)
