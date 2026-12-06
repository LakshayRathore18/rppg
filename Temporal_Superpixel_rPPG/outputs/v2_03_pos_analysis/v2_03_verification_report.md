# V2.03 verification · POS projection-filter ablation

**P1 passed the predeclared development screen.** G2 bounded P1 reduced primary matched MAE from **16.43 to 5.17 BPM**, with improvement on three of four recordings and a tie on `recording_02`. Both methods resolved all 18 planned primary windows. The contact FFT was available for 16. P0 remains the frozen baseline and P1 is eligible for further development. The four recordings are known development data with overlapping windows, provisional subject identities, and unverified physical synchronization.

## Primary G2 bounded results

| Recording | Planned | Contact-supported and joint | P0 MAE (BPM) | P1 MAE (BPM) |
| --- | ---: | ---: | ---: | ---: |
| `original_recording` | 3 | 3 | 27.09 | 6.09 |
| `recording_02` | 5 | 5 | 0.17 | 0.17 |
| `subject_01_placeholder` | 5 | 3 | 29.34 | 15.26 |
| `subject_04_placeholder` | 5 | 5 | 18.56 | 3.56 |
| Window-weighted | 18 | 16 | 16.43 | 5.17 |
| Equal-recording | 18 | 16 | 18.79 | 6.27 |

Primary RMSE fell from 29.36 to 11.33 BPM and signed bias shifted from −16.25 to −4.52 BPM. Rates within 5 BPM increased from 10/16 to 12/16 jointly supported and from 10/18 to 12/18 planned. Primary native P1 and exact matched-support sensitivities gave the same G2 bounded rate metrics. The archived 0.878 s contact gap left two primary and two secondary windows without contact targets. On the overlapping secondary grid, both variants resolved 15/15, with 13/15 jointly supported. Matched MAE was 12.03 BPM for P0 and 6.26 BPM for P1, with 9/15 planned within 5 BPM for both. The secondary improvement came from `subject_04_placeholder`. The other two secondary recording means tied.

Face ROI POS had lower matched error on the two joint primary windows for `subject_01_placeholder` (2.86 versus 21.00 BPM) and on the four joint windows for `subject_04_placeholder` (1.67 versus 3.75 BPM). Original-recording G0 POS had 4.24 BPM MAE versus 6.09 BPM for P1 on three joint windows. P1 had lower matched primary error than historical T20 equal POS on all three recordings where that control existed. V1 POS had only two joint primary windows across those recordings. Frozen bounded G2 CHROM had lower error on `subject_04_placeholder` (3.04 versus 3.56 BPM), tied on `recording_02`, and had higher error on the original and `subject_01_placeholder` recordings. POS is the primary method.

- [Native metrics](evaluation/metrics.csv)
- [Exact paired metrics](evaluation/matched_metrics.csv)
- [Per-window errors and reference sensitivities](evaluation/per_window_errors.csv)
- [Screen and support sensitivity summary](evaluation/summary.json)

## What the failure analysis shows

| Primary G2 bounded outcome | P0 | P1 |
| --- | ---: | ---: |
| Selected rate within 5 BPM | 10 | 12 |
| Near target in aggregate secondary peaks | 3 | 1 |
| Near target only in individual group top three | 1 | 1 |
| No group or aggregate top-three peak within 5 BPM | 2 | 2 |
| No contact target | 2 | 2 |

For the original recording at [20, 40) and `subject_01_placeholder` at [0, 20), P1 selected rates of 111.0 and 123.6 BPM. Both P0 aggregates already carried reference-near secondary peaks. The individual top-three candidate set also broadened in these windows, from three to four qualifying groups and from two to three, respectively. The full-run G2 native group dominant peak changed in 65 of 263 jointly usable group-window spectra. Pooling rules stayed fixed. The results show that projection filtering can change the ordering of already available peaks through changes to group spectra.

At `subject_04_placeholder` [20, 40), P1 shifted from 51.0 to 126.0 BPM against 131.80 BPM, with a near-target aggregate secondary peak still available. The original recording [0, 20) retained reference-near group peaks without a corresponding aggregate top-three peak. Two windows still had no group or aggregate top-three peak within 5 BPM, including `subject_01_placeholder` [10, 30), which stayed at 78.0 BPM against 119.81 BPM. The remaining failures support testing selection separately from whether the group spectra contain a usable candidate. All reference-near candidate counts are post-hoc diagnostics.

In G2 across both grids, 263 of 264 group-window spectra were usable in each variant. The fixed P0 shared interior and P1 main intersection matched for all 264 G2 group-window slots. P1's native admissible span differed in 33 of those slots. The main comparison retained 448 near-F1-edge group samples in each variant, counting repeated support on overlapping windows. G2 source FFT spacing on the matched interiors was 2.997–3.082 BPM. The interpolated 0.6 BPM grid does not increase native frequency resolution. In the figures, group curves use normalized native-bin mass and the aggregate uses normalized common-grid mass. Peak positions are comparable across curves and their heights use different bin widths.

The median across usable G2 group windows of the median absolute block-to-block alpha change rose from 0.0028 to 0.0355. The primary median absolute signed peak-band association for effective area was 0.576 in P0 and 0.558 in P1. It was 0.539 and 0.538 for group RGB sum, 0.450 and 0.444 for whole-frame RGB sum, 0.361 and 0.370 for group-area changes, and 0.430 and 0.419 for group RGB changes. The median absolute pairwise POS correlation was 0.162 and 0.160, across G2 pair-window-peak rows on common support. These are descriptive associations on overlapping intervals. RGB sums can carry pulse and soft membership shares pixels across groups. The associations do not establish the source of a peak.

The nuisance analysis detrended and Hann-tapered proxy and POS values on the same contiguous supported samples. At each group candidate, the signed association is the real part of the summed Fourier cross-products within ±0.1 Hz, normalized by the two spectral-vector norms. Proxy mass uses the same peak band relative to the 0.7–3.5 Hz band. Group area uses pixels, its first difference uses pixels per frame, RGB sum uses decoded-channel levels, and RGB change uses the Euclidean frame-to-frame change in decoded levels. Pairwise group correlation uses linear detrending on shared samples. Group peak contributions use common-grid spectral mass multiplied by each historical pooling weight.

- [Candidate availability and failure categories](evaluation/candidate_failure_categories.csv)
- [First-window per-group support, spectra and alpha](diagnostic_examples.csv)
- [Weighted contribution at aggregate peaks](contributions.csv)
- [Original](original_recording_diagnostics.png) · [Recording 02](recording_02_diagnostics.png) · [Subject 01](subject_01_placeholder_diagnostics.png) · [Subject 04](subject_04_placeholder_diagnostics.png)

## Verification and reproducibility

The run verified 24 historical prediction inputs against both Git text content and applicable SHA-256 seals, recording exact local-byte hashes. It used saved V2.01 pooled RGB and area and reconstructed the V2.02 traces from the sealed spatial cache in deterministic group order. The archive contained the necessary RGB. The V2.02 writer defined the ragged NPZ schema, which the isolated V2.03 loader validated against the extraction checkpoint. The replay matched all 165 canonical POS predictions and 561 group-window support records. All 1,255 compared saved spectrum arrays, including one grid array per recording, were numerically identical. A preliminary check caught a string-versus-integer mismatch for CSV group IDs. Explicit integer parsing resolved it before the sealed run.

P1 applied the existing third-order SOS filter to both POS projections before estimating alpha, then used the same stride-one centered overlap-add, final F1 and spectral rules. Filtering used offline zero-phase padding. Scalar equivalence, canonical P0 equality, padding, gaps, deterministic group order, support intersection, exact keys, access denial and seal failure were tested. **199 tests passed** in 49.04 s. Prediction took 227.74 s including regression, synthetic inputs, and diagnostic plots. Evaluation took 2.34 s.

The unchanged V2.01 fixtures and the V2.02 coherent nuisance fixture were reproduced. On the new stress cases, both G2 bounded variants were within 5 BPM in 7/15 pulse-present cases. Both produced one false resolved rate across five pulse-free cases. That rate was 67.8 BPM for the 67.2 BPM coherent chromatic nuisance. Achromatic brightness, constant RGB and missing support all abstained for G2 bounded. These synthetic results measure engineering behaviour on deterministic inputs.

The prediction freeze contained 330 planned P0/P1 rows, 495 native/matched-support sensitivity rows, diagnostics, code and configuration digests. The replay extracted only grouping POS rows from the mixed archived prediction CSVs. Reference evaluation then verified the seal and used only archived contact targets and frozen controls. No video decode, SLIC, optical flow, raw reference loading, or held-out access occurred. Local dense and oversized exports include `groups.csv`, `nuisance.csv`, `dependence.csv` and spectral NPZs. The archive contains representative diagnostics and compact tables.

Run from `Temporal_Superpixel_rPPG/` with the sealed local inputs and an unused output directory.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
..\.venv-cuda\Scripts\python.exe -B v2_03.py predict
..\.venv-cuda\Scripts\python.exe -B v2_03.py evaluate
```

- [Stage prompt](../../../stagesV2/V2_03_POS_failure_analysis.md)
- [Registration](registration.json) · [Settings](frozen_config.json) · [Input receipt](input_receipt.json) · [P0 replay receipt](replay_receipt.json)
- [Regression](regression_results.txt) · [Synthetic outcomes](synthetic_results.md)
- [Prediction freeze](prediction_freeze.json) · [Prediction access](prediction_access_receipt.json) · [Evaluation receipt](evaluation/evaluation_receipt.json)
