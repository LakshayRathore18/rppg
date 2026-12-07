# Professor review outline

## 1. Research question and scope

Can whole-frame video support contactless heart-rate estimates without selecting a face crop? Show the separate face and contact evaluation paths in [the schematic](methodology_diagram.png).

**Speaking note** — The comparison uses five known development recordings and archived contact FFT targets.

## 2. What V1 left unresolved

V1 tracked spatial regions. Persistent IDs could still follow background or change pixel support. Original V1 POS produced rates in 2 of 13 planned primary windows across the first three recordings. T20 equal was a separate control. [Historical results](experiment_history.md)

**Speaking note** — Sparse availability motivated a change in the representation used to build RGB signals.

## 3. Spatial extraction and colour grouping

Per-frame SLIC gives area and mean RGB. The first two seconds set eight chromaticity prototypes. Soft membership and area weight the RGB pooled for each group. [Schematic](methodology_diagram.png) · [Prototype swatches](../v2_01_colour_grouping/plots/group_colours.png)

**Speaking note** — I use SLIC for spatial support and pool by colour across time without tracking region IDs.

## 4. POS projection filtering

Normalize each channel by its block mean. Bandpass both POS projections before computing alpha. Overlap-add, apply F1, then aggregate group spectra with bounded weights. [V2.03 diagnostics](../v2_03_pos_analysis/original_recording_diagnostics.png)

**Speaking note** — P0 uses unfiltered projections to compute alpha. P1 carries the filtered projections into the combination. Offline processing retains the shared POS/CHROM support mask.

## 5. Primary accuracy and remaining errors

P0 to P1 reduced matched MAE from 14.54 to 5.40 BPM on 21/23 windows. Face ROI POS reached 1.68 compared with 5.62 BPM for P1 on 19 exact matches. Video 2 showed close agreement and Video 4 retained large errors. [Matched MAE](primary_mae_comparison.png) · [Rates by recording](primary_hr_traces.png)

**Speaking note** — Quote the denominator with each comparison. The prospective Video 5 screen still failed at 6.15 BPM.

## 6. Temporal selection and the freeze

T1 used neighboring windows and reached 4.67 BPM on the primary grid. Both variants predicted 23/23, while within-5 fell from 15/23 to 14/23. [Accuracy and coverage](accuracy_coverage.png)

**Speaking note** — I retained P1/T0 because T1 missed the preservation criterion. The overlapping secondary result is a sensitivity comparison.

## 7. Limits and next research questions

Coherent nuisance can yield a plausible rate in the absence of a pulse. Reference timing is exploratory and subject independence is unverified. Windows overlap and two targets per grid are unsupported. [Verification report](final_verification_report.md)

**Speaking note** — Priorities after review are independent synchronized validation and nuisance rejection that preserves prediction coverage.
