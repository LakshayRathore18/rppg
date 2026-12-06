# Stage 11 verification report

This retrospective comparison uses the original recording and Stage 10 Assumption A. The video and reference share a nominal zero origin. Physical synchronization and same-subject provenance are unverified. The reference target is the exact stored time-weighted mean reported HR.

## Detector amendment and video verification

CUDA OpenCV 5.1.0 lists xobjdetect, objdetect and cudaobjdetect as disabled. Attempted classifier construction through cv2.xobjdetect.CascadeClassifier failed because the module was absent. The existing CPU environment loaded the specified Haar XML and ran detectMultiScale on 24 actual frames. The smoke produced 24/24 usable ROIs. Detector Python 3.13.13, OpenCV 5.1.0, NumPy 2.5.5. XML SHA-256 is a71c83e9d0ffd53a00fdb3f1fd91905149d8d001e1076eabc32f2edb945f8ef3. Both environments were preserved.

Unchanged .venv-cuda decoded the AVI sequentially using MSMF at 640 x 480, 29.609362 FPS and 1,368 frames. The decoded index and both timestamps matched the frozen time basis at every frame. Read termination occurred after the expected count. OpenCV does not distinguish EOF from an error at that point. Every raw worker payload matched its decoded BGR SHA-256. The audit found 5 pixel-exact Stage 1 lossless images and 9 exact original Stage 4 region means at stored spot checks. Earlier artifacts did not contain an all-frame decoded pixel digest. Stage 3 label-map hashes verify labels.

The single-face policy accepted **1368/1368** frames (valid 1368). Accepted areas ranged from 10137 to 11385 pixels. The crop can include eyes, mouth, hair or background. Visual review of frames 0, 296, 592, 683, 888 and 1367 found the crop centered over the forehead, eyes, nose and mouth, with modest movement between examples. There was no detection failure to illustrate. The face ROI CHROM first-window abstention came from the zero-weight sample at frame 0.

- POS candidate coverage was 1368/1368 frame samples. Candidate status counts were {'valid': 1368}.
- CHROM candidate coverage was 1366/1368 frame samples. Candidate status counts were {'zero_hann_weight': 2, 'valid': 1366}.

The final 183 frames lie outside the planned grid.

## Native results

| Pipeline | Window (s) | Reference BPM | Predicted BPM | Signed error BPM | Absolute error BPM | Decision |
|---|---|---:|---:|---:|---:|---|
| Face ROI POS | [0, 20) | 112.36694725 | 95.868 | -16.499 | 16.499 | exploratory_unvalidated |
| Face ROI POS | [10, 30) | 111.01415525 | 102.032 | -8.982 | 8.982 | exploratory_unvalidated |
| Face ROI POS | [20, 40) | 112.52414450 | 114.036 | 1.512 | 1.512 | exploratory_unvalidated |
| Face ROI CHROM | [0, 20) | 112.36694725 | unavailable | unavailable | unavailable | invalid_candidate_samples |
| Face ROI CHROM | [10, 30) | 111.01415525 | 99.031 | -11.983 | 11.983 | exploratory_unvalidated |
| Face ROI CHROM | [20, 40) | 112.52414450 | 114.036 | 1.512 | 1.512 | exploratory_unvalidated |
| Superpixel POS | [0, 20) | 112.36694725 | 98.864 | -13.503 | 13.503 | exploratory_unvalidated |
| Superpixel POS | [10, 30) | 111.01415525 | unavailable | unavailable | unavailable | no_group_with_minimum_distinct_ids |
| Superpixel POS | [20, 40) | 112.52414450 | 111.035 | -1.489 | 1.489 | exploratory_unvalidated |
| Superpixel CHROM | [0, 20) | 112.36694725 | unavailable | unavailable | unavailable | chrom_hann_zero_endpoint |
| Superpixel CHROM | [10, 30) | 111.01415525 | unavailable | unavailable | unavailable | insufficient_disjoint_dominance, ambiguous_competing_groups |
| Superpixel CHROM | [20, 40) | 112.52414450 | 75.024 | -37.500 | 37.500 | exploratory_unvalidated |

| Pipeline / scope | Predicted | Reference available | Evaluable | MAE BPM | RMSE BPM | Bias BPM |
|---|---:|---:|---:|---:|---:|---:|
| Face ROI POS / all planned | 3/3 | 3/3 | 3/3 | 8.997 | 10.881 | -7.990 |
| Face ROI POS / originally common | 2/2 | 2/2 | 2/2 | 5.247 | 6.441 | -3.735 |
| Face ROI CHROM / all planned | 2/3 | 3/3 | 2/3 | 6.747 | 8.540 | -5.235 |
| Face ROI CHROM / originally common | 2/2 | 2/2 | 2/2 | 6.747 | 8.540 | -5.235 |
| Superpixel POS / all planned | 2/3 | 3/3 | 2/3 | 7.496 | 9.606 | -7.496 |
| Superpixel POS / originally common | 1/2 | 2/2 | 1/2 | 1.489 | 1.489 | -1.489 |
| Superpixel CHROM / all planned | 1/3 | 3/3 | 1/3 | 37.500 | 37.500 | -37.500 |
| Superpixel CHROM / originally common | 1/2 | 2/2 | 1/2 | 37.500 | 37.500 | -37.500 |

## Matched comparisons

A single matched window gives one absolute error for both MAE and RMSE. The matched CSV includes exact references, predictions, errors and pairwise absolute-error differences.

### roi vs superpixel pos

Matched **2/3** windows.

- [0, 20) s included.
- [10, 30) s excluded because superpixel_pos=selection_rejected/no_group_with_minimum_distinct_ids.
- [20, 40) s included.

| Pipeline | MAE BPM | RMSE BPM | Bias BPM |
|---|---:|---:|---:|
| Face ROI POS | 9.005 | 11.715 | -7.493 |
| Superpixel POS | 7.496 | 9.606 | -7.496 |

### roi vs superpixel chrom

Matched **1/3** windows.

- [0, 20) s excluded because face_roi_chrom=algorithmically_unavailable/invalid_candidate_samples; superpixel_chrom=algorithmically_unavailable/chrom_hann_zero_endpoint.
- [10, 30) s excluded because superpixel_chrom=selection_rejected/insufficient_disjoint_dominance, ambiguous_competing_groups.
- [20, 40) s included.

| Pipeline | MAE BPM | RMSE BPM | Bias BPM |
|---|---:|---:|---:|
| Face ROI CHROM | 1.512 | 1.512 | 1.512 |
| Superpixel CHROM | 37.500 | 37.500 | -37.500 |

### roi pos vs chrom

Matched **2/3** windows.

- [0, 20) s excluded because face_roi_chrom=algorithmically_unavailable/invalid_candidate_samples.
- [10, 30) s included.
- [20, 40) s included.

| Pipeline | MAE BPM | RMSE BPM | Bias BPM |
|---|---:|---:|---:|
| Face ROI POS | 5.247 | 6.441 | -3.735 |
| Face ROI CHROM | 6.747 | 8.540 | -5.235 |

### superpixel pos vs chrom

Matched **1/3** windows.

- [0, 20) s excluded because superpixel_chrom=algorithmically_unavailable/chrom_hann_zero_endpoint.
- [10, 30) s excluded because superpixel_pos=selection_rejected/no_group_with_minimum_distinct_ids; superpixel_chrom=selection_rejected/insufficient_disjoint_dominance, ambiguous_competing_groups.
- [20, 40) s included.

| Pipeline | MAE BPM | RMSE BPM | Bias BPM |
|---|---:|---:|---:|
| Superpixel POS | 1.489 | 1.489 | -1.489 |
| Superpixel CHROM | 37.500 | 37.500 | -37.500 |

### all four

Matched **1/3** windows.

- [0, 20) s excluded because face_roi_chrom=algorithmically_unavailable/invalid_candidate_samples; superpixel_chrom=algorithmically_unavailable/chrom_hann_zero_endpoint.
- [10, 30) s excluded because superpixel_pos=selection_rejected/no_group_with_minimum_distinct_ids; superpixel_chrom=selection_rejected/insufficient_disjoint_dominance, ambiguous_competing_groups.
- [20, 40) s included.

| Pipeline | MAE BPM | RMSE BPM | Bias BPM |
|---|---:|---:|---:|
| Face ROI POS | 1.512 | 1.512 | 1.512 |
| Face ROI CHROM | 1.512 | 1.512 | 1.512 |
| Superpixel POS | 1.489 | 1.489 | -1.489 |
| Superpixel CHROM | 37.500 | 37.500 | -37.500 |

## Interpretation and verification

The face ROI minus superpixel CHROM absolute-error differences were -35.989 BPM. Lower ROI error is consistent with an effect of the spatial pipeline. Pooling, tracking, selection and fusion vary together, so their effects cannot be isolated. This is development evidence from one recording. Choosing a method would require new recordings and a frozen protocol. Optional selected and retained superpixel overlays were omitted. Stage 12 was outside this run.

Ran 126 tests in 15.296s. The decoder, signal processing and evaluation process used Python 3.13.13, NumPy 2.5.5, SciPy 1.18.1 and Matplotlib 3.11.2 on Windows-11-10.0.26300-SP0 with Intel64 Family 6 Model 151 Stepping 2, GenuineIntel. The prediction phase took 146.569 s, including 131.656 s for decoding, detection, RGB measurement and example images. Evaluation and audits took 6.326 s through plotting. The audit reloaded the frozen tables, checked crop means and resolved FFT peaks, reconciled all 12 native rows, recomputed coverage and errors, and reproduced the original Stage 10 superpixel metrics and matched result.

## Commands

    C:\CODING\rppg_btp\.venv-cuda\Scripts\python.exe -B stage11.py smoke --output outputs/stage11_amended_smoke
    C:\CODING\rppg_btp\.venv-cuda\Scripts\python.exe -B stage11.py predict --output outputs/stage11_amended --smoke outputs/stage11_amended_smoke --test-results C:\Users\Lakshay\AppData\Local\Temp\rppg_stage11_amended_regressions.txt
    C:\CODING\rppg_btp\.venv-cuda\Scripts\python.exe -B stage11.py evaluate --output outputs/stage11_amended --roi-review "Visual review of frames 0, 296, 592, 683, 888 and 1367 found the crop centered over the forehead, eyes, nose and mouth, with modest movement between examples. There was no detection failure to illustrate. The face ROI CHROM first-window abstention came from the zero-weight sample at frame 0."

[Run summary](stage11_summary.json) | [Frozen config](stage11_config.json) | [Prediction freeze](baseline_prediction_freeze.json) | [Regression log](test_results.txt) | [Detection diagnostics](detection_diagnostics.json)

[Native windows](comparison_windows.csv) | [Metrics](comparison_metrics.csv) | [Matched windows](matched_comparisons.csv)

[ROI examples](plots/roi_examples.png) | [Candidate waveforms](plots/baseline_waveforms.png) | [Baseline spectra](plots/baseline_psd.png) | [HR comparison](plots/hr_four_methods.png) | [Errors](plots/absolute_error_comparison.png) | [Coverage](plots/coverage_comparison.png)
