# V2.05 verification · Frozen projection-filtered POS transfer

**The transfer screen failed.** G2 bounded P1 lowered matched primary MAE from 8.49 to 6.15 BPM on all five contact-supported windows. Both variants resolved 5/5 planned windows and achieved 3/5 within 5 BPM. P1 exceeded the preregistered 5 BPM ceiling and remains a development candidate.

## Primary contact FFT results

| Variant | Predicted / planned | Contact-supported / joint | MAE (BPM) | RMSE (BPM) | Bias (BPM) | Within 3 / 5 / 10 BPM |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| G2 bounded P0 | 5/5 | 5/5 | 8.49 | 15.22 | −8.39 | 3 / 3 / 4 |
| **G2 bounded P1** | **5/5** | **5/5** | **6.15** | **9.70** | **+1.21** | **3 / 3 / 3** |
| Face ROI POS | 5/5 | 5/5 | 0.14 | 0.16 | +0.14 | 5 / 5 / 5 |
| Frozen G2 bounded CHROM | 5/5 | 5/5 | 9.57 | 15.89 | −9.47 | 3 / 3 / 3 |
| G0 P1 | 5/5 | 5/5 | 10.24 | 13.16 | −5.39 | 2 / 2 / 2 |

Each comparison with P1 used the same five primary windows and had zero one-sided abstentions. The counts within each threshold have denominator five both as planned and jointly supported. Native-support and exact matched-support sensitivities reproduced the main G2 P0 and P1 rates on both grids. All 270 planned video-only rows resolved. The metrics retain the G0, G1 and G2 weighting controls and the contact-target sensitivities.

On the overlapping secondary grid, P1 and P0 reached 8.43 and 12.63 BPM MAE on five exact matches. Face ROI POS reached 0.14 BPM, G0 P1 reached 6.03 BPM, and frozen G2 bounded CHROM reached 10.10 BPM on the same secondary windows. The secondary grid does not enter the decision. Its windows overlap the primary grid, and the windows within each grid also overlap.

- [Native metrics](evaluation/metrics.csv) · [Exact matched metrics](evaluation/matched_metrics.csv) · [Matched windows](evaluation/matched_windows.csv)
- [Per-window signed and absolute errors](evaluation/per_window_errors.csv) · [Primary rates and coverage](evaluation/primary_rates_and_coverage.png)

## Preregistered decision

| Criterion | Outcome |
| --- | --- |
| At least three jointly evaluated primary windows | Pass · 5 |
| P1 matched MAE at most P0 matched MAE | Pass · 6.15 vs 8.49 BPM |
| P1 matched MAE at most 5 BPM | **Fail · 6.15 BPM** |
| Preserve planned prediction coverage | Pass · 5/5 for both |
| Preserve within-5/planned count | Pass · 3/5 for both |
| Unchanged historical synthetic correctness and no additional pulse-free resolutions | Pass · 300/300 archived V2.03 POS rows reproduced |

This is provisional development evidence on one supplementary recording. Provider subject/session identity, subject independence, physiological pairing, and physical synchronization remain unverified. The sub-BPM Face POS agreement describes estimates on this recording's spectral bins. The screen supports no promotion.

## Window failures and contact support

| Primary window (s) | Contact FFT | P0 | P1 | P1 absolute error | Nearest P1 top-three candidate error |
| --- | ---: | ---: | ---: | ---: | ---: |
| [0, 20) | 83.87 | 83.40 | 83.40 | 0.47 | 0.47 |
| [10, 30) | 86.87 | 54.00 | 75.00 | 11.87 | 0.23 |
| [20, 40) | 89.86 | 81.00 | 108.00 | 18.14 | 0.09 |
| [30, 50) | 83.87 | 84.00 | 84.00 | 0.13 | 0.08 |
| [40, 60) | 86.87 | 87.00 | 87.00 | 0.13 | 0.13 |

All rates and errors in the table are in BPM. P1 improved the [10, 30) window and worsened [20, 40). In both misses, at least one individual group had a top-three candidate within 0.24 BPM of the contact FFT. Neither pooled top three had a candidate within 5 BPM. Candidate-to-target proximity was computed after sealing and does not establish that the group peak was physiological. G2 POS primary native spacing was 3.00–3.08 BPM. The 0.6 BPM interpolation grid supplies candidate coordinates. The projection and F1 filters are offline and zero phase.

The reference had 2,046 samples, no duplicate timestamps, and no nonfinite waveform or reported-HR values. Both first timestamps were zero. The median positive contact interval was 0.033 s. The largest evaluated support gap was 0.094 s under the frozen 0.25 s limit. The frozen half-open plan required support at the window brackets and applied no extrapolation or fitted offset or drift. Contact FFT, positive/negative beat and agreement targets were supported on all ten windows. FFT and beat estimates agreed on all ten. The reported-HR sensitivity was supported without below-42 BPM flags. Contact FFT native spacing was 2.995 BPM. The clock policy and within-recording agreement do not establish physical synchronization.

- [Candidate proximity and native spacing](evaluation/candidate_proximity.csv) · [Group support, peaks and alpha diagnostics](groups.csv)
- [First planned primary window spectra](evaluation/first_primary_pos_spectra.png) · [Reference quality](evaluation/reference_window_diagnostics.csv)

## Engineering and provenance

The user confirmed official sourcing and academic research use for the exact `subject_02_placeholder` pair. Both sizes and SHA-256 fingerprints matched Stage 14.1A. The preflight used only opaque reference bytes for identity. This pair had prior intake inspection. V2.05 was its first recorded physiological prediction run. The source commit was `f73be88a154055cca0d8e7f3babf77b06cba0633`. Checkout text was compared with the archived Git content under CRLF/LF normalization, with exact local bytes recorded separately. The V2.04 receipt verifies historical S0 replay over 33 rates, 264 group-support rows, and 296 saved spectral arrays. [Official UBFC-rPPG distribution](https://sites.google.com/view/ybenezeth/ubfcrppg)

MSMF decoded 2,046 of 2,046 native 640 × 480 frames at 29.932847 FPS without skips. SLIC used native Lab, target 150, ruler 10, ten iterations, 25% connectivity and the frozen four-connected split. Exact area and RGB conservation passed on every frame. Maximum RGB conservation error was zero. The Haar worker confirmed the identical frame payload and returned valid ROIs for all 2,046 frames. Colour grouping fit eight prototypes on the first two native seconds. The G2 algorithm used no face observations, tracking, resizing or optical flow. The inherited POS/CHROM support intersection determines compatibility with the historical main mask. CHROM rates do not enter POS selection.

The 30-frame prefix passed in 17.75 s without duplicate extraction. It estimated 1,211 s total extraction and 9.47 MB for the uncompressed spatial arrays. The preregistered engineering budget was one decode, 3,600 s and a 128 MiB disk reserve. Actual extraction took 1,037.51 s, including 21.41 s decoding, 935.43 s spatial extraction and 79.42 s Haar. The initial prediction took 31.77 s and cache-only replay took 31.04 s. Evaluation took 8.89 s. V2.02 measured a 20.74 s prefix and projected 1,397 s for its different recording. This timing comparison is descriptive. The run used Python 3.13.13, OpenCV 5.1.0 with 12 threads, NumPy 2.5.5, SciPy 1.18.1, single-threaded BLAS and OpenMP, and a separate single-threaded CPU Haar worker.

The first seal check stopped on a denied lazy Python bytecode lookup. No physiological values were read. The original attempt and source were preserved locally, and the recovery verified the input, source, settings, native clock, and complete checkpoint. The driver preloaded the frozen dependency before installing the audit hook. Prediction was replayed in a fresh directory with zero additional video decodes. Nine output SHA-256 hashes, including predictions, diagnostics, traces and spectra, reproduced byte for byte. The final boundary receipt recorded only the three deliberate denial probes. The isolated reference worker verified the final seal before reading the selected reference, and the evaluation coordinator used compact contact targets.

All 210 tests passed on the initial and recovery runs in 53.39 s and 53.25 s. Three development tests initially expected the wrong exception type and passed after correcting their assertions. An environment probe initially failed due to PowerShell quoting and passed when run via a Python here-string. The workspace shell required approved access after its helper failed to initialize. Additional synthetic checks exercised the resolved Face POS spectrum and Stage 14.1E diagnostics and joins. The replay preserved all 300 V2.03 POS outcomes. The coherent 67.2 BPM pulse-free nuisance still produced 67.8 BPM. For the 60 BPM pulse with weak 51 BPM nuisance, both P0 and P1 returned 58.8 BPM. Strong 51 BPM nuisance pulled both to 52.2 BPM. These fixtures also retain the historical missing-support abstentions.

From `Temporal_Superpixel_rPPG/`, the first prediction used the command below. The recovery flag requires the saved complete initial attempt and matching input fingerprints. Evaluation used the final validated seal.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
..\.venv-cuda\Scripts\python.exe -B v2_05.py predict --confirmed-official-academic-use
..\.venv-cuda\Scripts\python.exe -B v2_05.py predict --confirmed-official-academic-use --recover-completed-extraction
..\.venv-cuda\Scripts\python.exe -B v2_05.py evaluate
```

- [Prompt](../../../stagesV2/V2_05_frozen_POS_transfer.md) · [Registration](registration.json) · [Frozen config](frozen_config.json) · [Window plan](planned_windows.json)
- [Input provenance](input_provenance.json) · [Extraction checkpoint](extraction_checkpoint.json) · [Prefix](prefix_timing.json) · [Timing](timings.json)
- [Regression](regression_results.txt) · [Synthetic replay](synthetic_receipt.json) · [V2.03 synthetic fixture outcomes](../v2_03_pos_analysis/synthetic_results.md)
- [Recovery](recovery_receipt.json) · [Prediction access receipt](prediction_access_receipt.json) · [Prediction seal](prediction_freeze.json) · [Reference worker receipt](evaluation/reference_access_receipt.json) · [Evaluation receipt](evaluation/evaluation_receipt.json)

The reviewed figures contain derived rates, counts and spectra. The full caches, traces, nuisance tables, duplicate synthetic outputs, and original recovery directory remain local. Physical synchronization and independence are open for review.
