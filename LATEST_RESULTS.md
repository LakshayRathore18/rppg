# Latest results

## V2.07 ? Final research freeze

V2.03 G2 bounded P1 (V2.06 T0) is frozen for professor review. In the five-recording archive, matched primary MAE was 14.54 BPM for P0 and 5.40 BPM for P1 on 21/23 windows. P1 and T1 both predicted 23/23, with 15/23 and 14/23 within 5 BPM. T1?s 4.67 BPM MAE did not override its failed preservation screen. Face ROI POS was 1.68 BPM versus P1?s 5.62 BPM on 19 exact matches.

The V2.05 prospective transfer decision remains a failed screen. This reporting stage reused sealed derived rows and added no experiment or raw-data access. Algorithm development is paused.

- [Professor review summary](Temporal_Superpixel_rPPG/outputs/v2_07_final_reporting/final_research_summary.md)
- [Primary and secondary exact matches](Temporal_Superpixel_rPPG/outputs/v2_07_final_reporting/final_matched_comparisons.csv)
- [V2.07 verification](Temporal_Superpixel_rPPG/outputs/v2_07_final_reporting/final_verification_report.md)

## V2.06 · POS temporal frequency consistency

Offline T1 lowered matched primary MAE from **5.40 to 4.67 BPM** on 21 contact-supported windows and improved three of five recordings. Both selectors resolved all 23 primary and 20 secondary windows. The **development screen failed** because the primary within-5 count fell from **15/23 to 14/23** planned. Retain frozen P1 (T0). The previously declared V2.05 prospective decision remains a failed transfer screen.

Primary matched MAE went from 5.17 to 4.97 BPM on the development four and from 6.15 to 3.69 BPM on the former transfer recording. Face ROI POS reached 1.68 BPM versus T1's 4.16 BPM on their 19 exact primary matches. The overlapping secondary grid improved from 6.86 to 2.97 BPM on 18 matches. All five recordings are known development data. Synchronization and independent-subject performance remain unverified.

T1 corrected a transient competing peak in the synthetic sequence, but both selectors followed sustained nuisance and falsely resolved all five pulse-free sequence windows. Both returned 67.8 BPM for the archived single-window coherent nuisance fixture. All 214 regression tests passed, and a separate cache-only replay reproduced the sealed predictions, paths and candidates byte for byte.

- [V2.06 verification](Temporal_Superpixel_rPPG/outputs/v2_06_pos_temporal_consistency/v2_06_verification_report.md)
- [Matched metrics](Temporal_Superpixel_rPPG/outputs/v2_06_pos_temporal_consistency/evaluation/matched_metrics.csv)
- [Changed windows](Temporal_Superpixel_rPPG/outputs/v2_06_pos_temporal_consistency/evaluation/candidate_transitions.csv)

## V2.05 · Frozen POS transfer

G2 bounded P1 lowered matched primary MAE from **8.49 to 6.15 BPM** on five contact-supported windows on `subject_02_placeholder`. Both variants resolved 5/5 planned windows, with 3/5 within 5 BPM. The **transfer screen failed** because P1 exceeded the preregistered 5 BPM ceiling. On the same five windows, Face ROI POS reached 0.14 BPM, G0 P1 reached 10.24 BPM, and frozen G2 bounded CHROM reached 9.57 BPM.

Both primary P1 errors above 5 BPM retained a reference-near top-three group peak that the aggregate did not select. The overlapping secondary grid gave P1 and P0 matched MAE of 8.43 and 12.63 BPM. The exact synthetic replay retained the coherent 67.8 BPM pulse-free false resolution. P1 remains the POS development candidate, with physical synchronization and subject independence unverified.

- [V2.05 verification](Temporal_Superpixel_rPPG/outputs/v2_05_frozen_pos_transfer/v2_05_verification_report.md)
- [Matched metrics](Temporal_Superpixel_rPPG/outputs/v2_05_frozen_pos_transfer/evaluation/matched_metrics.csv)
- [Primary rates and coverage](Temporal_Superpixel_rPPG/outputs/v2_05_frozen_pos_transfer/evaluation/primary_rates_and_coverage.png)

## V2.04 · POS peak selection

V2.03 P1 remains the development method. On the same 16 contact-supported primary windows, exact matched MAE was **5.17 BPM** for the S0 replay, **5.20 BPM** for S1 and **6.34 BPM** for the preregistered S2. All three resolved 18/18 planned primary windows. S2 improved two recordings and preserved coverage and within-5/planned count, but missed the pooled MAE criterion and lost one correct pulse-present detection in the historical synthetic suite. All three selectors returned 67.8 BPM on the coherent pulse-free fixture.

On the overlapping secondary grid, matched MAE was 6.26, 4.25 and 5.61 BPM over 13 jointly supported windows. Frozen Face ROI POS had lower MAE across its 14 matched primary windows, and frozen G2 CHROM had higher MAE across its 16 matched primary windows. Physical synchronization and independent-subject validation remain unverified.

- [Stage prompt](stagesV2/V2_04_POS_peak_selection.md)
- [V2.04 verification report](Temporal_Superpixel_rPPG/outputs/v2_04_pos_peak_selection/v2_04_verification_report.md)
- [Matched metrics](Temporal_Superpixel_rPPG/outputs/v2_04_pos_peak_selection/evaluation/matched_metrics.csv)
- [Candidate transitions](Temporal_Superpixel_rPPG/outputs/v2_04_pos_peak_selection/evaluation/candidate_transitions.csv)

## V2.03 · POS projection-filter ablation

POS is the primary research method. CHROM is a frozen comparator. On four development recordings, projection filtering before POS alpha estimation lowered bounded G2 primary matched MAE from **16.43 to 5.17 BPM** on 16 jointly supported windows. Both variants resolved **18/18** planned primary windows. The within-5 count rose from 10/18 to 12/18 planned. P1 met all five predeclared development criteria and lowered MAE on three of four recordings. Exact support matching preserved the main result.

Two P1 selections were already secondary aggregate peaks under P0. Two other primary windows still lacked a reference-near top-three group or aggregate peak. The coherent 67.2 BPM pulse-free fixture returned 67.8 BPM for both variants. The stage used frozen contact targets and supports conditional development only. Physical synchronization and independent-subject status remain unverified.

- [Stage prompt](stagesV2/V2_03_POS_failure_analysis.md)
- [V2.03 verification report](Temporal_Superpixel_rPPG/outputs/v2_03_pos_analysis/v2_03_verification_report.md)
- [Primary and secondary matched metrics](Temporal_Superpixel_rPPG/outputs/v2_03_pos_analysis/evaluation/matched_metrics.csv)
- [Candidate failure categories](Temporal_Superpixel_rPPG/outputs/v2_03_pos_analysis/evaluation/candidate_failure_categories.csv)

## V2.02 · Tracking-free extraction and frozen transfer

Independent native SLIC matched 90/90 sampled original V1 partitions modulo label IDs. Raw area and RGB, G0/G1/G2 pools, and grouping after ID permutation matched exactly. The new adapter processed all 2,020 frames of the authorized supplementary development pair and sealed 120 rate rows before reading contact values.

The primary G2 bounded CHROM transfer screen failed. On the three jointly supported primary windows, MAE was **23.34 BPM** for G2 bounded, **21.14 BPM** for G0 and **23.14 BPM** for G2 equal. All three resolved 5/5 planned windows. A 0.878 s contact timestamp gap left two windows unsupported under the frozen reference policy. Bounded POS improved over G0 and tied equal G2. Face ROI had lower matched error for both methods on its two joint windows. Coherent 67.2 BPM colour variation without a pulse produced four false G2 rates of 67.8 BPM in a synthetic check.

This is provisional supplementary development evidence. Physical synchrony and independent-subject status remain unverified. The primary candidate remains unpromoted.

- [V2.02 verification report](Temporal_Superpixel_rPPG/outputs/v2_02_tracking_free_transfer/v2_02_verification_report.md)
- [Matched metrics](Temporal_Superpixel_rPPG/outputs/v2_02_tracking_free_transfer/evaluation/matched_metrics.csv)
- [Primary error and coverage](Temporal_Superpixel_rPPG/outputs/v2_02_tracking_free_transfer/evaluation/primary_error_and_coverage.png)

## V2.01 · Cache-only colour grouping

The primary G2 bounded variant passed the prospective screen against T20 equal on 3/3 CHROM and 2/3 POS primary recording sets. Both variants resolved every primary window. The 13 primary windows per method are drawn from three provisional recordings and share observations within each recording.

| Primary recording | CHROM G2 bounded / T20 equal MAE (BPM) | POS G2 bounded / T20 equal MAE (BPM) | Joint windows per method |
| --- | ---: | ---: | ---: |
| Original | 14.24 / 23.09 | 27.09 / 19.76 | 3/3 |
| `recording_02` | 0.17 / 35.47 | 0.17 / 44.71 | 5/5 |
| `subject_04_placeholder` | 3.04 / 46.72 | 18.56 / 59.92 | 5/5 |

Equal-weight G2 also had lower matched MAE than pooling-matched T20 equal in five of the six primary recording/method comparisons. Full-frame G0 had lower primary error than G2 bounded for both methods on the original recording. Frozen V1 overlap was sparse, including zero joint POS windows on the two other recordings. The tables retain all 23 windows, both grids, five grouping variants, and frozen control rates. The waveform FFT comparison uses the exploratory Stage 14.1E clock. Strict synchronization and independent-subject validation remain unavailable.

- [V2.01 verification report](Temporal_Superpixel_rPPG/outputs/v2_01_colour_grouping/v2_01_verification_report.md)
- [Matched metrics](Temporal_Superpixel_rPPG/outputs/v2_01_colour_grouping/matched_metrics.csv)
- [Primary error and coverage plot](Temporal_Superpixel_rPPG/outputs/v2_01_colour_grouping/plots/primary_comparison.png)

## Stage 14.1E · Waveform-derived reference replay

The replay kept the rates and matched windows frozen and compared them against two estimates from the contact waveform. The first-timestamp-rebased nominal-zero clock is exploratory. Physical synchrony, provider pairing, and performance across independent subjects remain unverified.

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

The archive supports preserving the conventional face control and continuing to investigate short-tracklet evidence and background nuisance. Branch promotion requires stronger paired evidence with suitable, synchronized reference data.

- [Stage 14.1E verification report](Temporal_Superpixel_rPPG/outputs/stage14_1e_04/stage14_1e_verification_report.md)
- [Stage 14.1D reference integrity and face audit](Temporal_Superpixel_rPPG/outputs/stage14_1d_reference_audit_04/stage14_1d_verification_report.md)
- [Stage 14.1C frozen reported-HR evaluation](Temporal_Superpixel_rPPG/outputs/stage14_1c/stage14_1c_verification_report.md)
- [Current review](CURRENT_TASK.md)
