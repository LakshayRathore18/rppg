# Stage 14.1D — Reference integrity and conventional-baseline diagnostic

## Objective

Investigate the anomalously large exploratory errors on `subject_04_placeholder` after Stage 14.1C. Do not redesign the superpixel algorithm, adopt a branch, or process the remaining recordings. The reference-free predictions are already sealed. Determine whether the evidence supports a reference-reader/evaluation issue, reference quality problem, pairing uncertainty, conventional ROI failure, or genuinely poor pulse extraction. Multiple causes may coexist; an inconclusive outcome is acceptable.

## Scope and preservation

- Work only on the provisional pilot `C:/CODING/rppg_btp/datasets/UBFC_new/subject_04_placeholder/` and its Stage 14.1B/C artifacts. Use already archived original/recording_02 summary metrics for comparison; do not reopen other recordings or their physiological files. The pilot is supplementary development, not verified independent-subject validation.
- Read the existing source, manifests, prediction seal, evaluation reports and exact window rows. Locate actual paths instead of assuming names. Preserve all source inputs, historic output directories and algorithms. Use a fresh `outputs/stage14_1d_reference_audit/` destination (or a new suffix if it exists).
- Verify seals and input digests before and after the audit. Do not silently fix or overwrite results. Any verified bug warrants a documented separate correction proposal, not a change to frozen results in this stage.
- Reference-informed investigation is allowed now only because the predictions are frozen. Do not select a new prediction, change filters or optimize clock offsets against the reference. Do not call the nominal-zero policy physical synchronization. Keep strict errors unavailable absent independently documented clock mapping, including latency.

## A. Independently verify the provider reference format and pairing

Consult the official provider page and its basic reference reader if accessible: https://sites.google.com/view/ybenezeth/ubfcrppg . Record exact source, access date, and relevant schema, including row index, units and timestamp semantics. If the provider reader is inaccessible, explicitly mark this limitation; do not pretend the schema was verified. Secondary cross-check: https://github.com/ubicomplab/rPPG-Toolbox (UBFC loader; its waveform reader is not by itself confirmation of the reported-HR row).

- Independently parse the exact sealed pilot text file using whitespace-delimited numeric parsing, not the existing evaluator's parsing helper. Export raw row lengths, first/last 12 values, min/max, median, percentiles, unique counts, nonfinite counts, zero/negative counts, and timestamp interval and duplicate statistics. Keep these exports local; do not upload identifiable participant data.
- Verify what the provider means by each row. Expected schema is contact PPG, reported HR, timestamps in seconds, but verify rather than choose the row that matches the video. Print the actual range and per-window distribution of the reported HR row. Flag unusual values, abrupt changes, flatlines, repeated values, possible missing-value sentinels, and long gaps; these are diagnostic flags, not automatic exclusions or clipping. Do not convert units by choosing the scale that reduces error.
- Verify the actual SHA-256 of `vid.avi` and `ground_truth.txt` against the intake and frozen pilot receipts. Inspect local download/ZIP metadata and original folder mapping if present; record whether same-subject pairing can be established. Matching lengths/hashes to receipts only establish identity of local files, not correct pairing or independent subjects. Do not invent subject IDs, open held-outs, or download new data.

## B. Recompute reported-HR errors independently

- Use all ten exact saved half-open window bounds (five primary and five secondary), both original origins, and the frozen rebased nominal-zero policy. Verify timestamp units, offset subtraction, bounds, index keys, method/branch/weight/grid, and prediction units. Check that HR was read from the intended row, with no PPG amplitude, timestamps, SpO2 or other quantity substituted.
- Independently compute time-weighted reported HR using piecewise linear integration with boundary interpolation, no extrapolation, and the archived support-gap rule (0.25 s). Use an independent trapezoid implementation and compare against the archived evaluator on synthetic constant/ramp/missing-support fixtures and the exact pilot windows. Duplicate handling, if needed, must match the frozen policy. Also report sample mean as a labeled diagnostic, not replacement.
- Export a ten-row table with window/grid, reported-HR time-weighted mean, min/max/median, actual reference samples, support gap, and diagnostic flags. Export all frozen predictions with signed error, absolute error and status; recompute MAE/RMSE/bias, within-5 counts and matched comparisons. Check exact unrounded predictions and rows before explaining rounding differences.
- Specifically reconcile the reported primary Face CHROM predictions (~132 BPM in three windows) with MAE 107.49, Face POS MAE 86.17, and T-new bounded POS MAE 54.28. Show the exact three Face CHROM reference values and errors. Check primary T-long bounded vs equal POS: the rounded tables differ by 74.4 BPM in only the third prediction, and the reported MAEs differ by 14.88 BPM; determine whether this matches the actual target and unrounded rows. Do not assume a bug based solely on an unusual aggregate.

## C. Contact PPG waveform reference cross-check

Use the provider-confirmed contact PPG row and its timestamps, independently of any video prediction. Do not call derived rates verified ground truth. Produce two diagnostic rates per exact window where feasible:

1. Frequency-domain estimate: validate timestamp support, use an explicitly documented uniform resampling grid based on the observed reference cadence only where support is adequate, linear detrending, Hann spectrum and frozen 0.7–3.5 Hz search with native window resolution stated. Record peak, second candidate peak, concentration and quality limitations. A broad spectrum plot may reveal power outside that band; do not silently widen the estimator or force a pulse peak.
2. Time-domain estimate: predeclare a band-pass and peak-detection rule with physiologically plausible interbeat spacing (consistent with the frozen band); inspect both signal polarity conventions by a fixed, reference-only rule, or report them separately. Report number of beats, intervals, median rate, variability, and unavailable/ambiguous status. No parameter search against reported HR or video.

Plot raw PPG, timestamps/intervals, reported-HR trace, contact PPG spectra and beat markers. Show reported HR versus both waveform-derived diagnostics per window, including disagreement, ambiguity, low power, clipping/flatline, inadequate support and edge effects. Reference waveform and reported HR originate from the same sensor; agreement does not prove synchronization or pairing. A plausible alternative peak is not proof of physiology. Never substitute a waveform-derived target because it agrees better with video. If reporting exploratory errors against the waveform-derived target, keep these in a separate clearly labeled secondary table with its own availability rules, and retain the original reported-HR metrics unchanged.

## D. Conventional ROI and signal quality audit

- Inspect the archived Face ROI RGB cache, face detection status, crop boxes, waveform, spectral peaks, and baseline abstention reasons for all ten windows. Verify that the baseline uses the actual pilot video, channel order, FPS, sample membership and frozen Stage 11 implementation. Check especially the last primary window and the repeated ~132 BPM peaks.
- Plot actual cached ROI RGB, POS/CHROM signals and spectra, including the leading three separated peaks and band limits. Use cached genuine frames and crop coordinates for early/middle/late overlays where available. Missing exact pixels must be labeled; do not draw a plausible face or infer a crop. No new full-video decode, SLIC, optical flow, or tracking. If crucial evidence is unavailable, report it and propose a separate bounded diagnostic, rather than silently rerunning the pipeline.
- Compare frozen superpixel spectra with the contact PPG spectral diagnostics descriptively after verifying the prediction seal. No reference-guided peak selection, cross-correlation alignment search, branch selection or threshold tuning.

## E. Decision and deliverables

Produce:
- `stage14_1d_verification_report.md`, `stage14_1d_summary.json`
- `reference_schema_and_provenance.md`, `raw_row_summary.csv`, `reference_window_audit.csv`, `reference_ppg_diagnostics.csv`, `independent_error_replay.csv`, `roi_signal_audit.csv`, `decision_matrix.csv`
- plots: raw reference rows, timestamp intervals, reference PPG/HR comparison, per-window contact PPG spectra and peak marks, conventional ROI RGB/POS/CHROM spectra, frozen predictions versus reported HR and waveform-derived diagnostics separately. Use actual data and readable axes/units.
- input/output digests, test log, source notes, explicit data-access scope and runtime. Keep all plots and data local to the project.

Answer these questions in simple terms:
1. What are the actual reported-HR values in the ten windows? Are the unusually high errors reproduced exactly?
2. Does the provider-confirmed PPG waveform support the reported-HR row? Where is the reference unusable or uncertain?
3. Is there a demonstrable parsing, units, integration, join, or pairing issue? Which is verified versus only suspected?
4. Does the archived conventional ROI show a plausible pulse signal, correct crop and adequate coverage? Why did it abstain where it did?
5. What is the next smallest justified experiment? If reference/pairing is unusable, seek documented provider pairing or another structurally valid pilot selected by a predeclared metadata-only rule, not by HR values or model performance. If the evaluator is incorrect, propose a versioned fix and replay on existing sealed predictions. If the reference and ROI are credible but the method fails, propose a bounded segmentation redesign/discrimination test on development data only. If inconclusive, state the missing evidence.

Run synthetic tests for schema errors, row permutation, units mismatch flags, known integration targets, missing support, known PPG tone and dropout, exact joins and unchanged seals. Do not modify raw or historical data. Stop for review; do not start the next pilot or algorithm changes.
