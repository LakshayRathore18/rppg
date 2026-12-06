# V2.02 verification · Independent native SLIC and frozen transfer

## Bounded engineering check

Independent SLIC reproduced all 90 archived Stage 3 partitions modulo local label renaming on the original recording. The check segmented frames 0–59 and 593–622. Frame 593 was the first decoder timestamp at or after 20 s (20.0274494 s). MSMF decoded 623 consecutive frames. The totals include 533 frames traversed without segmentation. Across checked frames, each partition covered all 307,200 native pixels in 145–154 connected regions. Splitting the archived persistent maps into four-connected components added zero regions.

Both directions of best-region pixel overlap were 100%. A direct reduction of each archived label map reproduced the Stage 4 area and RGB rows exactly. Native SLIC and cached partitions had identical per-region areas and RGB after mapping region IDs by common pixels. The maximum error between area-weighted region RGB and direct full-frame pixel RGB was 0 decoded levels in this check, with a float64 absolute tolerance of 1e-10. G0, hard G1, and soft G2 pooled areas and RGB matched exactly. The first two native seconds supplied one set of frozen centres for the comparisons. Reversing the calibration rows left those centres identical. Changing the persistent IDs and reversing the resulting reduction rows left all group areas and means identical. Two repeat extractions each at frames 0, 59, and 593 gave identical labels, areas, and RGB.

The comparison used the archived source video hash, native MSMF times, indices, geometry, the Stage 3 map chunk and per-frame seals, and the Stage 4 RGB cache hash. The selected bytes matched before and after the check. The verified Stage 3 code maps each existing SLIC region to one persistent ID. The new adapter uses Stage 2 and 3 native SLIC settings (target 150, region size 45 px, Lab, ruler 10, ten iterations, 25% minimum element size, four-connected split) and native RGB reduction. The check supports removing tracking from the spatial input on the sampled original frames. Its scope is spatial input equivalence on those frames.

The call audit traced the new adapter through `segment_frame`, `connected_label_components`, and `reduce_rgb`. It uses local IDs, ignores SLIC metadata and adjacency in prediction, and makes no tracker, temporal propagation, or optical-flow calls. A test replaces the Farneback entry point with a failing stub and exercises the adapter. Group prediction consumes only area, RGB and native clock arrays. The Stage 11 detector has a separate frame-payload worker and supplies only its own control rates.

Engineering took 165.94 s including checks and tests. Sequential decoding took 26.66 s and spatial extraction including the six repeat runs took 49.79 s. The machine used an Intel Core i5-12450HX, CPU OpenCV 5.1.0, 12 OpenCV threads, and one thread each for OpenBLAS and OpenMP. MSMF supplied native decoder timestamps.

- [Per-frame equivalence](engineering_equivalence.csv)
- [Engineering gate and selected frames](engineering_gate.json)
- [Engineering timings](timings.json)
- [Engineering provenance](engineering_provenance.json)
- [Engineering access receipt](prediction_access_receipt.json)

## Synthetic nuisance and recovery checks

The historical flat, pulse-free background-only, and absent-group fixtures resolved 0/30 rates. An additional frozen-config check with coloured nuisance on the two background patches resolved 0/10. With a 67.2 BPM chromatic nuisance affecting all patches, G2 equal and G2 bounded returned 67.8 BPM for both CHROM and POS, a total of 4/10 false resolved rows with no simulated pulse. The result shows that the frozen spectral gates can accept coherent chromatic variation in the pulse band. Selection constants were frozen.

- [Historical fixtures](synthetic_results.md)
- [Frozen-config nuisance check](pulse_free_nuisance.csv)
- [Regression log](test_log.txt)

The first regression attempt found an incorrect expectation in the new connectivity fixture. Both labels in that toy map had disconnected regions. The fixture was corrected to isolate one disconnected label. The second engineering attempt stopped before decoding because the sealed V2.01 settings and input manifest used Windows line endings and the Git blobs used LF. The retry verified the files against the Git archive after newline normalization and accepted their exact sealed checkout byte digests.



## Frozen supplementary transfer

The selected archived pair was `subject_01_placeholder`. It was the shortest structurally passing unprocessed pair in the Stage 14.1A inventory. The user confirmed official UBFC distribution and academic-use authorization. The pair matched both archived SHA-256 fingerprints and sizes. Provider subject and session identity, pairing, and physical synchronization remain unverified. The intake used opaque reference hashing. During extraction and prediction, the workspace guard rejected attempts to open the raw reference, historical reference diagnostics, and historical targets. Only the selected video path was passed to the native decoder. The Haar worker consumed the exact native BGR frame payload and verified frame index and SHA-256.

MSMF decoded all 2,020 frames at 640 × 480 with zero skipped frames or early read failures. The native decoder clock measured 29.590537009 FPS from 0 to 68.2312727 s. The method used the matching video metadata rate of 29.590537 FPS for sampling, with a maximum decoder-versus-nominal drift of 0.000000050 s. The first 30 frames took 20.74 s and estimated 1,396.60 s and 18.02 MB for the complete run. Actual extraction took 968.92 s, including 66.72 s decode, 826.32 s independent SLIC and RGB reduction, and 74.26 s for the separate face control. Prediction and cache export took 4.49 s. The maximum observed RGB conservation error was 0 decoded levels. A complete extraction checkpoint records the files and identities. The run completed without resuming.

Sixty native calibration frames contributed to the eight prototypes and stayed in prediction. Every G2 group had support in 2,020/2,020 frames. Hard G1 had support in 16,131/16,160 group-frames. Across G2 groups, the 95th percentile of absolute frame-to-frame group area change ranged from 0.217% to 0.791% of the frame area. The frozen Stage 11 worker produced a valid ROI on 2,002/2,020 frames and returned multiple detections on the other 18. It abstained on the first window of each grid for CHROM and POS. Group rate predictions use individual group waveforms and aggregated spectra to emit rates.

Five complete half-open 20 s windows begin at 0, 10, 20, 30, and 40 s on the primary grid. The separate sensitivity grid uses starts of 1, 11, 21, 31, and 41 s. Partial tails are excluded under the frozen rule. Both grids retain exact native frame endpoints. The run sealed all 120 planned rate rows, including Face ROI, before reading reference values. The evaluator checked the rate population, SHA-256 seals, and exact reference join keys.

- [Frozen configuration](frozen_config.json) · [Transfer provenance](transfer/input_provenance.json) · [Prefix timing](transfer/prefix_timing.json) · [Extraction and prediction timings](transfer/timings.json)
- [Window plan](transfer/planned_windows.json) · [Predictions](transfer/predictions.csv) · [Prediction seal](transfer/prediction_freeze.json) · [Access receipt](transfer/prediction_access_receipt.json)
- [Prototype centres](transfer/group_centres.csv) · [Group support](transfer/group_support_summary.csv) · [Candidate peaks and spectral metadata](transfer/candidate_spectra_index.csv) · [Representative spectra](transfer/candidate_spectra.png)

## Exploratory waveform comparison

The Stage 14.1E policy used the contact waveform FFT as primary. The contact stream had 2,020 finite samples per row, ordered timestamps in seconds, zero duplicates, and a 0.033 s median interval. Its last timestamp was 68.269 s. Each clock started at zero, so separate first-timestamp rebasing gave the same bounds and reported-HR means as nominal-zero alignment. The assumed common origin has no independent physical clock evidence. The evaluator applied no offset, drift, or latency fitting.

A 0.878 s contact gap exceeded the frozen 0.25 s support limit. It made primary [20,40) and [30,50) and sensitivity [21,41) and [31,51) unsupported for waveform, beats, and reported HR. These windows remain in every applicable planned denominator. The FFT and both beat polarities agreed in all three supported windows on each grid under the 6 BPM criterion. These tests share the same contact waveform. Raw reported HR had no observed samples below 42 BPM in the planned windows. Its supported means agreed with the contact FFT to within 0.68 BPM and the two gap-affected means per grid were flagged unavailable. The new recording supplies provisional supplementary development evidence. Strict synchronization, independent-subject validation, and clinical accuracy remain unestablished.

Contact FFT spacing was 2.995 BPM. Video candidate FFT spacing was 2.999–3.082 BPM after shared support and historical edge trimming. The common 0.6 BPM interpolation grid adds no physical frequency resolution. Small changes such as the 0.20 BPM MAE difference between equal and bounded G2 CHROM are descriptive.

### Primary native results

The contact target supports 3/5 planned primary windows for every row. Within-threshold counts use the joint samples listed in the same row.

| Method | Variant | Resolved / planned | Joint / planned | MAE BPM | RMSE BPM | Bias BPM | Within 3 / 5 / 10 BPM |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| CHROM | Face ROI single | 4/5 | 2/5 | 2.86 | 2.86 | -2.86 | 2/2/2 |
| CHROM | G0 single | 5/5 | 3/5 | 21.14 | 34.92 | -21.02 | 2/2/2 |
| CHROM | G1 bounded | 5/5 | 3/5 | 4.62 | 5.50 | -4.62 | 2/2/3 |
| CHROM | G1 equal | 5/5 | 3/5 | 4.62 | 5.50 | -4.62 | 2/2/3 |
| CHROM | G2 bounded | 5/5 | 3/5 | 23.34 | 28.68 | -23.22 | 1/1/1 |
| CHROM | G2 equal | 5/5 | 3/5 | 23.14 | 28.47 | -23.02 | 1/1/1 |
| POS | Face ROI single | 4/5 | 2/5 | 2.86 | 2.86 | -2.86 | 2/2/2 |
| POS | G0 single | 5/5 | 3/5 | 43.22 | 51.84 | -43.22 | 1/1/1 |
| POS | G1 bounded | 5/5 | 3/5 | 59.42 | 59.73 | -59.42 | 0/0/0 |
| POS | G1 equal | 5/5 | 3/5 | 59.42 | 59.73 | -59.42 | 0/0/0 |
| POS | G2 bounded | 5/5 | 3/5 | 29.34 | 35.90 | -29.22 | 1/1/1 |
| POS | G2 equal | 5/5 | 3/5 | 29.34 | 35.90 | -29.22 | 1/1/1 |

### Primary exact matched results

Every row compares the frozen bounded G2 variant with its control on the same supported windows. Positive MAE differences favour the control.

| Method | Control | Joint / planned | G2 bounded MAE | Control MAE | Difference BPM |
| --- | --- | ---: | ---: | ---: | ---: |
| CHROM | G0 single | 3/5 | 23.34 | 21.14 | +2.19 |
| CHROM | G1 equal | 3/5 | 23.34 | 4.62 | +18.72 |
| CHROM | G1 bounded | 3/5 | 23.34 | 4.62 | +18.72 |
| CHROM | G2 equal | 3/5 | 23.34 | 23.14 | +0.20 |
| CHROM | Face ROI single | 2/5 | 19.50 | 2.86 | +16.64 |
| POS | G0 single | 3/5 | 29.34 | 43.22 | -13.88 |
| POS | G1 equal | 3/5 | 29.34 | 59.42 | -30.08 |
| POS | G1 bounded | 3/5 | 29.34 | 59.42 | -30.08 |
| POS | G2 equal | 3/5 | 29.34 | 29.34 | 0.00 |
| POS | Face ROI single | 2/5 | 21.00 | 2.86 | +18.14 |

**The primary transfer screen failed.** Bounded G2 CHROM maintained 5/5 resolved coverage and had 2.19 BPM higher MAE than G0 and 0.20 BPM higher MAE than equal G2 on the same three supported primary windows. Bounded POS improved over G0 by 13.88 BPM and tied equal G2 at 29.34 BPM. Face ROI had lower matched error on its two supported primary windows for both methods and had one fewer resolved window per method. Both G1 CHROM weightings yielded 4.62 BPM on the three supported primary windows. This one-recording comparison does not justify promoting a variant.

On the overlapping 1 s offset grid, G2 bounded CHROM had 23.94 BPM MAE versus 21.94 for G0 and 23.94 for equal G2 on three joint windows. G2 bounded POS had 20.06 BPM MAE versus 40.82 for G0 and 20.06 for equal G2. All five group predictions per variant and method remained resolved. These overlapping windows are a timing sensitivity check.

### Historical context

The V2.01 original, recording_02, and earlier provisional pilot had bounded G2 CHROM MAEs of 14.24, 0.17, and 3.04 BPM, compared with 23.09, 35.47, and 46.72 BPM for T20 equal. The corresponding POS MAEs were 27.09, 0.17, and 18.56 BPM, compared with 19.76, 44.71, and 59.92 BPM. The primary derivations use the same exploratory waveform policy and different recordings. The historical joint denominators were 3, 5, and 5 respectively. The near-zero differences on recording_02 indicate close spectral-bin agreement. The new transfer used the independent spatial adapter and has no temporal T20 or V1 control. The historical and current recordings supply separate descriptive results.

- [Reference diagnostics](evaluation/reference_window_diagnostics.csv) · [Native metrics](evaluation/metrics.csv) · [Exact matched metrics](evaluation/matched_metrics.csv) · [Historical V2.01 metrics](evaluation/historical_v2_01_descriptive.csv)
- [Evaluation receipt](evaluation/evaluation_receipt.json) · [Primary rates](evaluation/primary_rates.png) · [Primary error and coverage](evaluation/primary_error_and_coverage.png)

## Reproduction and review

Use an isolated checkout with the required local inputs and caches and a fresh canonical run directory. The following commands run from `Temporal_Superpixel_rPPG/`.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
..\.venv-cuda\Scripts\python.exe -B v2_02.py engineering
..\.venv-cuda\Scripts\python.exe -B v2_02_transfer.py --confirmed-official-academic-use
..\.venv-cuda\Scripts\python.exe -B v2_02_evaluate.py
```

All 192 tests passed in the final regression. The source commit was `ac5e845b4e6b5d22733e937f42c6ed5eb073ce4c`. The receipts record code and configuration hashes. Frame 0 geometry and dominant-membership overlays are local, with frame and label hashes saved in the overlay receipt because redistribution permission for identifiable derivatives was unconfirmed. Local caches retain compact spatial observations and complete spectra. The private archive includes compact tables, receipts, and three derived plots.

V2.02 supports the tracking-free adapter and leaves the primary grouping method unpromoted. Review candidate availability and coherent nuisance before considering a separately approved follow-up.
