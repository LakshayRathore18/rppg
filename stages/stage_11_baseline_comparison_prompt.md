# Stage 11 — Conventional face ROI versus temporal-superpixel rPPG

## Objective
Implement only Stage 11 in `C:/CODING/rppg_btp/Temporal_Superpixel_rPPG`. Compare four pipelines on the same original recording:

1. Conventional detected face ROI + POS.
2. Conventional detected face ROI + CHROM.
3. Existing face-independent temporal superpixels + POS (frozen Stages 3–10).
4. Existing face-independent temporal superpixels + CHROM (frozen Stages 3–10).

The purpose is to investigate whether the large CHROM error and missing predictions are related to automatic region selection, rather than assuming CHROM itself fails. This comparison cannot isolate all causes: the ROI and superpixel pipelines differ in spatial pooling, tracking, selection and fusion. The reference errors are already known on this recording, so this is a retrospective exploratory comparison, not a blind test or held-out validation. Do not tune any pipeline on this recording's reference values. Do not implement Stage 12 or modify Stages 1–10.

## 1. Inputs, environment, preservation and freeze

- Use `../.venv-cuda/Scripts/python.exe` from the project directory; CPU processing is sufficient for the baseline. Verify actual installed versions and use existing OpenCV, NumPy, SciPy and Matplotlib. Do not replace CUDA OpenCV, install a new detector, download a model or change the environment without explicit approval.
- Source: `../vid.avi`, native 640x480, 1368 frames at 29.609362 FPS, MSMF decoder, first-to-last span 46.1678303 s. Verify from the actual Stage 1/4 metadata and source file SHA-256. Use native-resolution decoded uint8 pixels for RGB measurement, no re-encoding. Reuse the working sequential decoder; verify exact source frame indices, decoder and nominal timestamps, FPS, dimensions, EOF and provenance. Check available frame hashes if the prior pipeline actually saved them; distinguish file identity from proof of pixel-exact decoder equivalence.
- Resolve actual existing Stages 5, 6, 8, 9 and 10 configs, tables and manifests, rather than guessing filenames or APIs. In particular use the frozen Stage 9 primary HR table and Stage 10 reference windows, evaluation rows, metrics and timing policy. Verify recorded hashes. Do not rerun temporal superpixels, optical flow, SLIC, RGB extraction for the original method, selection, or fusion. The original full-video results use CPU Stage 3 tracking, not Stage 3.2 repair.
- Create `outputs/stage11/` (or a fresh explicit output directory); refuse accidental overwrites. Preserve original video/reference, prior files and frozen configs. Record before/after hashes of inputs, relevant source code and output digests. Verify that all four pipelines use the same source video and time basis.
- Before extraction, write `stage11_config.json` with exact detector, ROI, missing-frame handling, POS/CHROM parameters, estimator, planned windows and comparisons. The original evaluation has already been seen: do not claim pre-registration or blindness. Nevertheless, use two phases: extraction/prediction with a reference-file and reference-table access guard, then evaluation only after baseline RGB/candidates/predictions/config have been content-hashed and frozen. The prediction phase must not read reference HR, PPG, Stage 10 errors or use previously observed values to change decisions. Freeze settings independently of the observed baseline performance. Use separate CLI subcommands if helpful.

## 2. Implement one conventional face ROI baseline

Face detection is permitted ONLY in the separate baseline module. The proposed face-independent method and its data/decisions must remain unchanged. Do not feed face locations or skin masks into Stages 3–10 or use them to retrospectively replace selected superpixels.

A simple reproducible engineering baseline is sufficient: use the existing OpenCV frontal-face Haar cascade if it is already present (`cv2.data.haarcascades` and `haarcascade_frontalface_default.xml`, verify the actual installed path and hash). This is a conventional detector-based ROI comparator, not a claim of reproducing a particular published baseline or achieving state-of-the-art performance. If the asset is unavailable or cannot load, report the blocker and stop the detector experiment rather than silently changing detector or downloading models. Do not tune detector parameters against HR or detection coverage on this video.

Default frozen detector settings: native grayscale (conversion for detection only), scaleFactor=1.1, minNeighbors=5, minSize=(60,60), detect on every frame. Record all detections and their rectangles. For a single detected face, use it. With no detection or multiple detections mark the frame unavailable (conservative single-face policy); never pick a face based on signal quality, reported HR, or a manual correction. Record reasons and counts. No held-last ROI, interpolation, detector smoothing, face tracking or hidden fallback in the primary baseline.

Use a deterministic central-face rectangle inside the detected bounding box: relative x range [0.20,0.80), relative y range [0.15,0.85). Floor the lower edge and ceil the upper edge, clip to image bounds, and reject empty or degenerate masks. This simple crop reduces outer-boundary contamination but may include eyes, mouth, hair or background. It is not a pure-skin segmentation. Save the exact integer ROI coordinates and pixel count per frame. No manual region selection, color skin thresholds, face landmarks, HR-informed ROI selection, or choosing between several ROI variants based on the results. If actual API compatibility requires a change, document it before baseline prediction; if material, stop and report rather than substituting an unplanned detector.

From original uint8 BGR pixels compute one mean RGB triplet in explicit R,G,B order using float64 arithmetic. Share the exact same saved per-frame RGB series between POS and CHROM. Missing ROIs remain unavailable; never use zero RGB for missing values or bridge gaps. Save every frame including detection failures and timestamps. Stream decode once; do not hold the entire video in memory. Save representative original frames and ROI overlays for fixed source indices 0, 296, 592, 683, 888, 1367, plus first observed failure if any. Overlays must not affect extraction. Optional post-freeze diagnostic: use exact frames 296 and 888 with the saved Stage 3 maps and Stage 7/8 IDs to show original-image overlays of selected and retained regions for both methods. This is retrospective only, not an input for detection or scoring. Check frame alignment; if exact maps/images unavailable report it, never substitute a nearby frame.

## 3. Use identical POS and CHROM implementations and estimator

Reuse the tested Stage 5 candidate-signal functions, not a fresh approximation or an unrelated toolbox implementation. Inspect actual function signatures and configs. Apply them independently to the shared ROI RGB series, splitting runs on invalid observations or index gaps. Use the verified video clock. Preserve missing candidates, contributions and validity reasons.

- Stage 5 POS: 48-sample internal window for this FPS, one-frame stride, Wang projection, local centering, population std, canonical unnormalized overlap-add and existing numerical floors.
- Stage 5 CHROM: same 48-sample window, exact 50% overlap, projection filters before alpha, existing Butterworth order-3 prototype, 0.7–3.5 Hz, zero-phase SOS and odd extension, symmetric Hann overlap-add, existing numerical floors. Preserve zero-weight endpoints and unprocessed trailing partial windows; no endpoint imputation or interpolation. Reuse exact saved settings over these textual summaries if consistent; if conflicting report discrepancy before proceeding.
- The ROI baseline is a single signal per method. Do NOT apply the superpixel requirement of two coherent regions, Stage 7 group consensus, or Stage 8 quality weights to a single ROI. This is an intentional pipeline difference, not a missing test. On each complete valid window use the same Stage 8 linear detrend and population-standard-deviation normalization as the fused traces, or equivalent documented preprocessing; do not add a filter or tune the waveform. Use the exact Stage 9 heart-rate estimator on this primary waveform: linear detrend, periodic Hann, one-sided PSD, NFFT=N, search 0.7–3.5 Hz, unique strongest in-band interior local maximum, same degeneracy/low-power/tie rules and harmonic-ambiguity flags. BPM = 60 * peak frequency. No extra zero-padding, sub-bin interpolation, peak switching or selecting by reference proximity. Reuse the actual tested estimator.
- Use identical planned absolute half-open windows [0,20), [10,30), [20,40). Both clocks must reach the endpoint and agree in membership, as in Stage 6. Use exact expected frame sets (593, 592, 592 samples on this recording, verify). A baseline window is eligible only when every expected frame has a valid candidate for its method. No shortening windows, stitching runs, filling missing candidates, or manufacturing HR for gaps. Preserve CHROM first-window endpoint unavailability and trailing 183 frames outside the planned grid. Record detector failure, candidate failure and spectral rejection separately.
- Primary comparisons retain the existing absolute grid. Do not change the first-window anchor to rescue CHROM after seeing outcomes. A separate future protocol may define a common integer-frame grid to avoid endpoint effects, rerunning all methods consistently; this is out of scope here.

## 4. Freeze baseline predictions before evaluation

Write RGB, candidate and HR tables, exact configs, input hashes and a prediction-freeze manifest before accessing reference data or prior error tables. For every planned method/window save availability, exact timestamps/frame membership, estimate/rejection status, peak Hz, BPM, bin width, concentration, ambiguity and related existing Stage 9 diagnostics. Include invalid rows. Save actual command, run time and detector coverage. Check no GT-based decisions were made. If baseline prediction phase fails, report why and do not substitute a different ROI or loosen criteria. The evaluation phase reads frozen outputs only.

## 5. Evaluation and fair comparison

Reuse Stage 10's exact stored time-weighted mean reported HR and reference status per window (verify reference digest and policies). Assumption A remains: nominal common zero origin, physical synchronization and same-subject provenance unverified. No offset/drift fit, new alignment policy, reference-driven signal polarity, or switching to an alternate reference target. The existing Stage 10 A1/A2 sensitivity can be copied separately if helpful, but the primary reference must match exactly. Verify all original superpixel predictions and errors remain unchanged. Do not use native/paired duplicate rows as extra observations. Use actual unrounded values in calculations.

For each of the four pipelines report native predictions over all three planned windows, valid/evaluable counts, reasons, signed/absolute errors, MAE, RMSE and bias. Also separately report coverage among the two originally common planned windows [10,30), [20,40). All rates must have explicit denominators; distinguish detector frame coverage, candidate sample coverage, planned-window prediction coverage and reference availability. Missing predictions contribute no numerical error, not zero error or a fabricated penalty. Report algorithmic abstentions even if another pipeline succeeds.

Run these predeclared matched comparisons, on exact intersections of valid predictions and usable reference windows:

- Face ROI POS vs temporal-superpixel POS (spatial pipeline effect with extraction method fixed).
- Face ROI CHROM vs temporal-superpixel CHROM (same).
- Face ROI POS vs face ROI CHROM (extraction comparison within ROI baseline).
- Temporal-superpixel POS vs temporal-superpixel CHROM (reproduce existing Stage 10 matched result).
- All four pipelines on their common valid intersection (if nonempty).

For each comparison report which windows entered, which were excluded and why, n, per-window predictions, exact reference, signed/absolute errors and difference in absolute errors, then matched MAE/RMSE/bias. If n=0 show unavailable. For n=1 MAE/RMSE are one absolute error, not a robust estimate. Do not claim superiority from different native coverage or aggregate the matched sets as independent experiments. Do not calculate HR Pearson r, p-values, confidence intervals, or Bland–Altman limits with this single recording and tiny number of windows. No clinical or real-time claim. Do not turn MAE into an invented percentage accuracy.

Interpret cautiously: if ROI CHROM has much lower error than superpixel CHROM on the same window, that is consistent with a spatial selection/tracking/fusion problem, not proof of sole causality. If both fail, this does not prove CHROM itself is intrinsically inferior. Compare missing-window mechanisms and visually inspect baseline ROI placement after predictions are frozen; detector-based methods can fail in conditions not present here. Do not optimize or select a final method based on this recording alone. Treat it as development evidence; Stage 12 must use other recordings with a frozen protocol and preferably subject-disjoint development/test sets.

## 6. Required files

Suggested modules: `stage11.py`, `src/face_roi_baseline.py`, `tests/test_face_roi_baseline.py`, README Stage 11 section. Reuse existing modules without behavior changes; if shared refactoring is essential demonstrate all prior outputs unchanged with regression tests. Provide actual CLI commands and clear reference-access phase separation.

Save under the new Stage 11 output directory:

- `stage11_config.json`, `baseline_prediction_freeze.json` (settings, provenance, SHA-256).
- `baseline_roi_rgb.csv.gz`: all 1368 frame rows including invalid ROI, detection count/status, rectangle, area, RGB, timestamps.
- `baseline_candidate_signals.csv.gz`: per-frame POS/CHROM candidates, validity, contributions, reasons.
- `baseline_heart_rate_windows.csv`: six primary method/window rows including unavailable estimates, exact membership metadata and spectral diagnostics.
- `comparison_windows.csv`: four pipelines × three planned windows, exact frozen reference values and errors/statuses.
- `comparison_metrics.csv`: native and matched metrics with explicit scope/denominators.
- `matched_comparisons.csv`: named comparisons, window-level inclusion/exclusion, errors and differences. Ensure no native/paired double counting.
- `detection_diagnostics.json`: detector identity, counts, ROI areas, frame coverage, gaps and timing.
- `plots/roi_examples.png` and individual original/overlay images; optional exact selected/retained superpixel overlays at frames 296 and 888; `plots/baseline_waveforms.png`, `plots/baseline_psd.png`, `plots/hr_four_methods.png`, `plots/absolute_error_comparison.png`, `plots/coverage_comparison.png`. Plot absent values as gaps or labeled unavailable, never zeros; use clearly labeled windows rather than a continuous HR curve. Separate native and matched error comparisons. Actual data only.
- `stage11_summary.json`, `stage11_verification_report.md`, `test_results.txt`: precise counts, run commands, hardware/environment, phase runtimes, hashes, checks, errors/coverage, interpretation, limitations and Stage 12 readiness. Record omitted optional artifacts explicitly.

## 7. Tests and acceptance

Use synthetic images/detector stubs and small signals for unit tests; do not use the original reference in regression fixtures. Test ROI rounding/clipping, BGR→RGB order and direct means, no/multiple detections, invalid ROI and gap splitting, same RGB inputs to both methods, exact parity with Stage 5/9 functions on synthetic input, CHROM zero endpoint, exact timestamp membership, missing candidate windows, frozen prediction hash mismatch, reference guard, matched intersection and empty/n=1 metrics. Run full regressions (previous report 117 tests), then a short decode smoke (separate output, no reference) to check actual cascade loading and ROI geometry. Run full baseline extraction once after smoke passes; independently reload tables and recompute key values/coverage/errors, confirm unchanged original artifacts and reconcile the four pipelines. If detections are sparse, retain failures and report rather than tuning. Report actual timings, not a promised runtime. No CUDA or retracking is needed for the baseline.

STOP after Stage 11 and provide the verification report. Do not implement Stage 12, download new datasets, tune Stage 7, improve tracking, or declare one method universally better. Ask for review of the measured baseline comparison before any algorithm changes.
