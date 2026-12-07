# Contactless heart-rate estimation from colour-grouped superpixels

**Development freeze for professor review · 7 December 2026**

Can full-frame video support heart-rate estimation without a face crop? V1 used tracked superpixels to preserve local colour signals across frames. Persistent IDs could still drift across anatomy or follow background, and the original POS selector frequently abstained. V2 treats each frame’s SLIC regions as spatial samples and pools colour across frames using fixed chromaticity prototypes. Projection filtering before POS alpha estimation produced the strongest result that passed its development screen.

## Frozen method

V2.03 G2 bounded P1, replayed as V2.04 S0 and V2.06 T0, fits eight deterministic prototypes on the first two native seconds. Soft chromaticity membership and pixel area weight the pooled RGB. In 1.6 s blocks, P1 divides each channel by its block mean, forms the two POS projections, and bandpasses both at 0.7–3.5 Hz before computing their standard-deviation ratio. It overlap-adds the combined projections, applies the frozen F1 filter, and combines group spectra with bounded weights to estimate one heart rate per 20 s window. Both filters use offline zero-phase processing. The main path retains the inherited shared POS/CHROM support mask for compatibility. Face ROI POS is a separate baseline, and contact FFT rates enter only at evaluation. The tracking-free extractor uses per-frame SLIC, with no face detection, persistent IDs or optical flow. [Method schematic](methodology_diagram.png) · [Freeze and verification](final_verification_report.md)

## Primary grid

Cells show MAE in BPM and joint windows in parentheses. Planned and contact-supported counts are shared across methods. Video labels denote five development recordings. Distinct subjects and independence remain unverified.

| Video | Recording | Planned / contact | V1 POS | P0 | P1 / T0 | T1 | G2 CHROM | Face ROI POS |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Video 1 | `original_recording` | 3 / 3 | 7.44 (2) | 27.09 (3) | 6.09 (3) | 5.16 (3) | 14.24 (3) | 6.01 (3) |
| Video 2 | `recording_02` | 5 / 5 | Unavailable (0) | 0.17 (5) | 0.17 (5) | 0.70 (5) | 0.17 (5) | 0.17 (5) |
| Video 3 | `subject_04_placeholder` | 5 / 5 | Unavailable (0) | 18.56 (5) | 3.56 (5) | 4.08 (5) | 3.04 (5) | 1.67 (4) |
| Video 4 | `subject_01_placeholder` | 5 / 3 | Not tested | 29.34 (3) | 15.26 (3) | 13.38 (3) | 23.34 (3) | 2.86 (2) |
| Video 5 | `subject_02_placeholder` | 5 / 5 | Not tested | 8.49 (5) | 6.15 (5) | 3.69 (5) | 9.57 (5) | 0.14 (5) |

V1 uses the historical original selector and the archived Stage 14.1E contact FFT comparison. It predicted 2/3 windows on Video 1 and 0/5 on each of Videos 2 and 3. Videos 4 and 5 had no V1 test. T20 was a distinct tracklet control. [Primary table](final_primary_comparison.csv) · [Coverage, RMSE and signed bias](final_coverage.csv)

| Matched primary comparison | Joint / planned | First MAE | Second MAE |
| --- | ---: | ---: | ---: |
| P1 / T0 vs P0 | 21/23 | 5.40 | 14.54 |
| P1 / T0 vs T1 | 21/23 | 5.40 | 4.67 |
| P1 / T0 vs G2 CHROM | 21/23 | 5.40 | 8.41 |
| P1 / T0 vs Face ROI POS | 19/23 | 5.62 | 1.68 |
| T1 vs Face ROI POS | 19/23 | 4.16 | 1.68 |

Matched MAEs weight each joint window equally. On the original four recordings, P1 reduced matched MAE from 16.43 to 5.17 BPM on 16 windows (68.5% lower). The five-recording reduction was 62.9%. Video 2 showed close agreement at 0.17 BPM. Video 4 remained the largest P1 error at 15.26 BPM on three supported windows. [Exact matches](final_matched_comparisons.csv) · [Primary rates by recording](primary_hr_traces.png)

## Decision and limits

**Retain P1 / T0 for development.** On the prospective Video 5 transfer, P0, P1 and Face ROI POS reached 8.49, 6.15 and 0.14 BPM respectively on all five windows. P1 missed the 5 BPM ceiling. T1 later reached 3.69 BPM on that recording in retrospective development. Pooled T1 met the 5 BPM MAE goal and preserved 23/23 predicted windows, but reduced within-5 performance from 15/23 to 14/23 planned (15/21 to 14/21 joint), failing the predeclared preservation criterion. On the overlapping secondary grid, T0 and T1 reached 6.86 and 2.97 BPM on 18/20 jointly supported windows. S1 and S2 also remain experimental. CHROM stays a frozen comparator. [Secondary table](final_secondary_comparison.csv) · [Accuracy and coverage](accuracy_coverage.png)

These are conditional results on known recordings with overlapping windows within and across grids. Physical synchronization remains unverified. The exploratory clock rebases first timestamps to nominal zero and uses no fitted time shift. An archived 0.878 s contact gap excludes two windows per grid while retaining them in planned counts. Native FFT spacing is about 3 BPM, and the 0.6 BPM grid interpolates spectral estimates. Matching a contact rate does not establish physiological origin. Coherent pulse-free nuisance still emitted 67.8 BPM. T1 can use future windows and also followed sustained nuisance. Conventional Face ROI POS had lower MAE on exact matches. The evidence supports offline rate estimation on development data. Waveform recovery, clinical performance, real-time operation and independent-subject generalization remain unvalidated.

Future review should prioritize synchronized independent recordings and testing ways to reject coherent nuisance while preserving coverage. Algorithm development is paused for professor review. [Experiment history](experiment_history.md) · [Presentation outline](presentation_outline.md)
