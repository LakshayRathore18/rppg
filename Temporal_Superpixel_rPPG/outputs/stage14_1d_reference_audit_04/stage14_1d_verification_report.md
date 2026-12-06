# Stage 14.1D · Reference integrity and conventional baseline

**The large exploratory errors reproduce. The reported-HR channel is unreliable as a pulse-rate target for this pilot.** In both grids, the entire third window contains reported values of 2–8 BPM while the contact waveform has a spectral peak near 132 BPM and both beat-picking polarities give about 130 BPM. The provider reader, subject/session pairing and video-to-sensor clock mapping remain unverified. Strict accuracy remains unavailable.

## Reported-HR replay

Indices are zero-based. Means use the saved half-open bounds, separate first-timestamp rebasing of the decoder and contact clocks (both origins 0 s), support brackets at both endpoints, and a piecewise-linear trapezoid integral with a 0.25 s maximum bracket gap. Sample means and full value distributions are exported for diagnosis. No clipping, rescaling, offset search or sample exclusion was used.

| Grid | Window (s) | Samples | Reported mean (BPM) | Median | Min–max | Samples ≤10 | Contact spectrum (BPM) | Positive / negative beats (BPM) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Primary | [0, 20) | 593 | 97.599165 | 110 | 1–127 | 94 | 125.81 | 121.21 / 121.21 |
| Primary | [10, 30) | 593 | 45.419810 | 6 | 1–127 | 394 | 131.80 | 129.87 / 129.87 |
| Primary | [20, 40) | 595 | 5.051821 | 6 | 2–8 | 595 | 131.80 | 129.87 / 129.87 |
| Primary | [30, 50) | 589 | 23.124164 | 5 | 1–127 | 496 | 131.80 | 129.87 / 129.87 |
| Primary | [40, 60) | 589 | 54.405815 | 5 | 1–127 | 341 | 128.80 | 129.87 / 129.87 |
| Secondary | [1, 21) | 592 | 92.429465 | 110 | 1–127 | 124 | 125.81 | 121.21 / 121.21 |
| Secondary | [11, 31) | 592 | 39.585875 | 6 | 1–127 | 422 | 134.79 | 129.87 / 129.87 |
| Secondary | [21, 41) | 595 | 5.132271 | 6 | 2–8 | 595 | 131.80 | 129.87 / 129.87 |
| Secondary | [31, 51) | 590 | 24.084401 | 6 | 1–127 | 493 | 131.80 | 129.87 / 129.87 |
| Secondary | [41, 61) | 589 | 60.279626 | 5 | 1–127 | 311 | 128.80 | 129.87 / 129.87 |

All 180 frozen prediction rows and all archived aggregate and matched results reproduce within floating-point tolerance. The maximum signed-error difference across 156 evaluable rows is 1.42 × 10⁻¹⁴ BPM. The replay checks grid, method, branch, weighting, duration, exact bounds and frame endpoints. Timestamp cadence supports seconds and the frozen predictions are in BPM. No parsing, unit conversion, numerical integration or exact-join discrepancy was detected under the archived schema.

Primary Face CHROM predicted exactly 132.02451620338982 BPM in the following three windows. The table shows the raw archived targets and signed errors. All three errors are positive.

| Window (s) | Archived reported-HR mean (BPM) | Signed and absolute error (BPM) |
|---|---:|---:|
| [10, 30) | 45.4198101925 | 86.60470601088983 |
| [20, 40) | 5.051821250000001 | 126.97269495338982 |
| [30, 50) | 23.124163807500004 | 108.90035239588981 |

The mean is 107.49258445338982 BPM. Face POS adds the first window, where 119.81920406091373 BPM differs from 97.59916475 BPM by 22.220039310913734 BPM, yielding MAE 86.1744481677708. Bounded POS T-new averages 54.27951089999999 BPM over five supported predictions. For T-long POS, only [20, 40) differs between the two weightings. At 127.2 and 52.8 BPM, bounded and equal both exceed the 5.051821250000001 BPM target, so their absolute errors differ by 74.4 BPM and their five-window MAEs by 14.88 BPM (60.64 versus 45.76).

Under the historical conditional policy, primary bounded POS T-new had a 16.09 BPM higher matched MAE than T-long on the original recording and a 30.42 BPM lower matched MAE on recording_02. This pilot's reproduced 6.36 BPM reduction is conditional on its disputed target. Each comparison is within one recording and neither historical recording was reopened.

[Window audit](reference_window_audit.csv) · [All predictions and errors](independent_error_replay.csv) · [Aggregate metrics](independent_metrics.csv) · [Matched metrics](independent_matched_metrics.csv) · [Archived historical matched summaries](../stage14_1c/historical_matched_comparison.csv)

## Contact waveform and reference integrity

The candidate HR row ranges from 1 to 127 BPM, with median 7 BPM across the recording. Repeated values include multi-second plateaus, and adjacent changes reach 126 BPM. The upper boundary and transitions into low values are compatible with a device encoding or export problem, including a possible wrap or invalid code. The evidence cannot distinguish those mechanisms. The rows were inspected in their archived order and kept at their original scale. The provider's basic reader was inaccessible, and the toolbox independently confirms the waveform row only. [Schema and provenance](reference_schema_and_provenance.md)

The timestamps are strictly increasing. Their median interval is 0.033 s and there are zero duplicates. A 0.340 s gap lies outside all ten evaluated support brackets. Within the evaluated brackets, the longest gap is 0.093 s. All windows have numerical support for the archived integral. Numerical support does not establish the validity of the HR values.

The spectrum uses linear interpolation to a uniform, half-open grid at 30.303 Hz from the median positive contact timestamp interval, linear detrending, a Hann taper and an unpadded FFT with about 3 BPM native spacing. The search stays in 0.7–3.5 Hz. Candidate peaks are separated by at least two native bins. The in-band power fraction is 0.686–0.820, and all spectral peaks are between 125.81 and 134.79 BPM. The full spectrum is plotted with the band marked. Samples equal to either window extremum total about 0.34% per window, with no extremum plateau suggested by this count. The waveform never becomes constant across a full window. This check cannot certify sensor clipping limits.

The beat diagnostic applies a third-order Butterworth 0.7–3.5 Hz band-pass forward and backward, then detects positive and negative extrema separately. The prominence threshold is half the filtered signal's standard deviation, with a minimum spacing of ceil(sample rate / 3.5) samples. One second is excluded at each filter edge. Intervals longer than 1/0.7 s are flagged and omitted from the diagnostic median. The CSV records intervals, beat counts and variability by polarity. At least three plausible intervals per polarity are required. A rate split over 6 BPM, interval coefficient of variation over 0.2, or fewer than 80% plausible intervals flags ambiguity. Both polarities passed those checks in all ten windows. The two methods share the same contact signal and can share artifacts. The waveform-derived rates remain diagnostics, and the reported-HR errors retain their original target.

[Raw rows and timestamp intervals](plots/reference_rows_and_intervals.png) · [Waveform diagnostics](reference_ppg_diagnostics.csv) · [Reference comparison plot](plots/contact_vs_reported_hr.png) · [Representative spectrum and beat marks](plots/contact_primary_2.png)

## Conventional face ROI

The sealed Stage 12B producer called the Stage 11 face candidate extraction and window-scoring functions, with the pilot's measured 29.505479 FPS supplied to candidate and spectrum settings. The audit checks frame indices and clock equality across the provenance, ROI RGB and candidate caches and confirms the exact frame membership of each archived window waveform. Twelve native cached PNGs match their sealed decoder and worker BGR pixel hashes. Recomputed crop coordinates and R/G/B means agree exactly on those frames. The early, middle and late overlays show the crop over the central face, including the eyes and part of the mouth. Remaining frames have archived coordinates and RGB statistics only.

The face detector accepted 2,015 of 2,016 frames. The final primary window has 589 valid face observations out of 590. Frame 1488 had multiple detections and the frozen complete-window rule rejected POS. CHROM also had zero Hann weight at the adjacent run endpoints, frames 1487 and 1489. Both methods abstained for the last two secondary windows for the same reason, as those windows contain frame 1488. First-window primary CHROM abstained because frame 0 has zero Hann weight. Exact cached pixels for frame 1488 are unavailable.

The five resolved windows with repeated 132.0245 BPM peaks across both Face methods show periodicity close to the corresponding contact spectral peaks of 131.80–134.79 BPM. A later shared pulse-like component is plausible. Pairing and physiological attribution remain uncertain. The superpixel spectral export compares 140 frozen spectra descriptively. For example, primary bounded POS T-new leads with 127.8 BPM in the third window, near the 131.80 BPM contact peak, and leads with 60 BPM in the first and fourth windows, well below the contact peaks. No peak was selected using the reference.

[Face audit](roi_signal_audit.csv) · [Local crop overlays](plots/roi_crop_overlays.png) · [Last primary ROI window](plots/roi_primary_4.png) · [Frozen spectra comparison](frozen_spectral_comparison.csv) · [Predictions versus reported HR](plots/predictions_vs_reported_primary.png) · [Predictions versus waveform diagnostics](plots/predictions_vs_waveform_primary.png)

## Decision for review

The smallest justified step is to recover the provider's reader and its HR encoding and invalid-value semantics, along with documentation tying both files to the same provider session and mapping the clocks including latency. If these cannot be recovered, select one structurally valid development pilot using a predeclared metadata-only rule. Require verifiable pairing and timing and use a fixed structural tie-break such as shortest complete eligible duration. If the provider documents a schema or decoder defect, propose a versioned correction and replay the existing seal before considering algorithm changes. The current pilot cannot adjudicate strict extraction quality or justify promoting a branch.

The successful audit ran for 57.3 seconds through numerical summary generation. All 269 recorded input digests matched before and after. Only the pilot video (hashing), pilot reference, dataset README and archived artifacts were accessed for the audit. Synthetic fixtures passed. No new decode, physiological file from another recording, new pilot, or algorithm change was involved.

[Decision matrix](decision_matrix.csv) · [Summary](stage14_1d_summary.json) · [Tests](test_log.txt) · [Input digests](input_hash_receipt.json) · [Output digests](output_hash_receipt.json)
