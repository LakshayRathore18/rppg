# Stage 14.1B · Provisional supplementary development pilot

**Prediction-only pilot complete and frozen.** The user confirmed the official UBFC-rPPG Dataset 2 download and authorized academic research use. Provider subject and session keys remain unknown. Physical synchronization and reference accuracy remain unavailable. Stage 14.1A's strict eligibility decision remains in effect for independent validation. [Provider page](https://sites.google.com/view/ybenezeth/ubfcrppg)

The 12-thread CPU Stage 3/4 run decoded 2016 frames via MSMF at native 640 × 480. The decoder span was 0.000000 to 68.292401 s. Maximum period error was 2.64e-06 of a frame and maximum absolute drift was 5e-08 s. All frame indices were contiguous, with zero missing decoder indices. Physical acquisition gaps were unverified. Each grid retained five complete half-open windows with exact decoder/nominal membership. The two trailing incomplete windows per grid were excluded by the frozen planner.

Full extraction took 58.75 min and the cache occupied 90.36 MiB. The 12-frame prefix projected 75.1 min including fixed startup cost. The Stage 12B estimate was 54.8 min. The prefix checkpoint passed hash verification and matched the start of the full extraction.

The label/RGB audit verified 2016 maps and 298,451 RGB observations. There were 19,941 contiguous runs and 19,941 distinct IDs. Contiguous lifetimes had median 2.0 frames and 95th percentile 23.0 frames.

## Comparator coverage

All rates are unvalidated. A dash marks an abstention. Columns list the five windows in start-time order. The primary grid starts at 0 s and the sensitivity grid at 1 s. Both use the historical 10 s stride. Face ROI is a conventional comparator with its own inputs.

| Grid | Branch | Weight | Method | Resolved / planned | Predicted rates (BPM) |
|---|---|---|---|---:|---|
| primary | Face ROI | historical | CHROM | 3 / 5 | —, 132.0, 132.0, 132.0, — |
| primary | Face ROI | historical | POS | 4 / 5 | 119.8, 132.0, 132.0, 132.0, — |
| primary | T-all | bounded | CHROM | 5 / 5 | 79.8, 105.0, 82.2, 90.0, 75.0 |
| primary | T-all | bounded | POS | 5 / 5 | 64.2, 112.8, 52.8, 90.0, 75.0 |
| primary | T-all | equal | CHROM | 5 / 5 | 79.8, 105.0, 82.2, 90.0, 75.0 |
| primary | T-all | equal | POS | 5 / 5 | 64.2, 112.8, 52.8, 90.0, 75.0 |
| primary | T-long | bounded | CHROM | 5 / 5 | 80.4, 105.0, 82.2, 90.0, 82.2 |
| primary | T-long | bounded | POS | 5 / 5 | 64.2, 112.8, 127.2, 82.8, 75.0 |
| primary | T-long | equal | CHROM | 5 / 5 | 79.8, 105.0, 82.2, 90.0, 82.2 |
| primary | T-long | equal | POS | 5 / 5 | 64.2, 112.8, 52.8, 82.8, 75.0 |
| primary | T-new | bounded | CHROM | 5 / 5 | 72.0, 80.4, 105.0, 150.0, 75.0 |
| primary | T-new | bounded | POS | 5 / 5 | 60.0, 112.2, 127.8, 60.0, 61.8 |
| primary | T-new | equal | CHROM | 5 / 5 | 72.0, 79.2, 105.0, 150.0, 75.0 |
| primary | T-new | equal | POS | 5 / 5 | 59.4, 112.2, 127.8, 60.0, 75.0 |
| primary | T20 | equal | CHROM | 5 / 5 | 86.4, 84.0, 84.0, 81.0, 81.0 |
| primary | T20 | equal | POS | 5 / 5 | 95.4, 72.0, 51.0, 54.0, 78.0 |
| primary | V1 | historical | CHROM | 1 / 5 | —, —, —, 81.0, — |
| primary | V1 | historical | POS | 0 / 5 | —, —, —, —, — |
| secondary | Face ROI | historical | CHROM | 3 / 5 | 117.0, 132.0, 132.0, —, — |
| secondary | Face ROI | historical | POS | 3 / 5 | 120.0, 132.0, 132.0, —, — |
| secondary | T-all | bounded | CHROM | 5 / 5 | 82.2, 105.0, 82.2, 82.2, 79.8 |
| secondary | T-all | bounded | POS | 5 / 5 | 60.0, 120.0, 52.8, 75.0, 75.0 |
| secondary | T-all | equal | CHROM | 5 / 5 | 82.2, 105.0, 82.2, 82.2, 79.8 |
| secondary | T-all | equal | POS | 5 / 5 | 60.0, 120.0, 52.8, 75.0, 75.0 |
| secondary | T-long | bounded | CHROM | 5 / 5 | 82.2, 105.0, 82.2, 90.0, 75.0 |
| secondary | T-long | bounded | POS | 5 / 5 | 75.0, 120.0, 52.8, 75.0, 75.0 |
| secondary | T-long | equal | CHROM | 5 / 5 | 82.2, 105.0, 82.2, 82.8, 75.0 |
| secondary | T-long | equal | POS | 5 / 5 | 75.0, 120.0, 52.8, 75.0, 75.0 |
| secondary | T-new | bounded | CHROM | 5 / 5 | 75.0, 75.0, 105.0, 97.8, 90.0 |
| secondary | T-new | bounded | POS | 5 / 5 | 60.0, 120.0, 127.2, 60.0, 105.0 |
| secondary | T-new | equal | CHROM | 5 / 5 | 75.0, 75.0, 105.0, 97.8, 90.0 |
| secondary | T-new | equal | POS | 5 / 5 | 60.0, 120.0, 52.8, 60.0, 105.0 |
| secondary | T20 | equal | CHROM | 5 / 5 | 87.0, 126.0, 84.0, 81.0, 81.0 |
| secondary | T20 | equal | POS | 5 / 5 | 93.0, 129.0, 51.0, 54.0, 78.0 |
| secondary | V1 | historical | CHROM | 2 / 5 | —, —, 60.0, 87.0, — |
| secondary | V1 | historical | POS | 0 / 5 | —, —, —, —, — |

The frozen tracklet engine emits its historical 4 s and T20 bounded diagnostics. The primary prediction table contains the requested branches only. Window-level abstention reasons, candidate and spectral diagnostics, and tracklet effective contributor counts are archived.

## Verification

- The synthetic duplicate-clock check, native-prefix schema and checkpoint roundtrip passed.
- Regression and tracklet synthetic suites passed. [Regression log](regression_results.txt) · [Synthetic log](synthetic_results.txt)
- The reference fingerprint was checked as opaque bytes before processing. Extraction and prediction used zero target reference values. Neither held-out recording was opened.
- Prediction files, settings, access receipts and extraction checkpoint are bound by SHA-256 in the seal.

[Predicted rates](prediction/unvalidated_rates.csv) · [Rate plots](plots/predicted_rates.png) · [Lifetime plot](plots/track_lifetimes.png) · [Spectral plot](plots/tracklet_spectra.png) · [Native tracking overlay](extraction/clean_0000.png) · [Prediction seal](prediction_freeze.json)

The initial export was interrupted by a blocked Matplotlib dependency load. The renderer was initialized before the prediction access guard during recovery. The saved prediction table was verified against the comparator outputs and reused. [Interruption receipt](prediction_export_interruption.json)
