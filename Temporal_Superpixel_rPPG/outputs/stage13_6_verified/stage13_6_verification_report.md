# Stage 13.6 · Lifetime bias and short-tracklet spectral aggregation

The primary results cover eight historical 20 s windows across two development recordings. Five overlapping, 1 s-offset recording_02 windows provide sensitivity. Reported HR uses the historical nominal-zero assumption. Physical synchronization remains unverified. Strict HR errors are unavailable. All rates use aggregate spectra without waveform reconstruction.

## 1. Eligibility and conventional crop coverage

| Recording | Grid | Duration | Added ID-anchor memberships | Distinct added IDs | Long-only crop area-time | All-local crop area-time | Added-only crop area-time |
|---|---|---:|---:|---:|---:|---:|---:|
| original_recording | primary | 4 s | 183 | 74 | 38.3% | 51.4% | 13.1% |
| original_recording | primary | 8 s | 78 | 43 | 38.2% | 46.4% | 8.2% |
| recording_02 | primary | 4 s | 329 | 104 | 6.2% | 34.5% | 28.2% |
| recording_02 | primary | 8 s | 162 | 60 | 6.2% | 24.1% | 18.0% |
| recording_02 | secondary | 4 s | 330 | 106 | 6.1% | 33.9% | 27.8% |
| recording_02 | secondary | 8 s | 165 | 66 | 6.1% | 23.0% | 16.9% |

Crop figures are union-mask pixel-area-time ratios over saved frames with available crop geometry. Repeated IDs and overlapping anchors reuse observations. Crop intersection does not establish tissue identity.

Stage 13.5 full-window RGB IDs were reproduced exactly in its three windows. Its short-tracklet comparison used a fixed motion-compensated cohort, anchor-only extraction and nonoverlapping 8 s starts. Stage 13.6 uses whole-mask RGB, native contiguous context and 4 s-spaced 8 s starts. The table below compares only common anchors and shows why short-tracklet denominators differ.

| Historical clip | Duration | Method | 13.5 spectra / seeded added IDs | 13.6 PSDs / complete added RGB IDs |
|---|---:|---|---:|---:|
| original_recording_20_40 | 4 s | chrom | 279/343 | 66/70 |
| original_recording_20_40 | 4 s | pos | 279/343 | 66/70 |
| original_recording_20_40 | 8 s | chrom | 109/138 | 16/16 |
| original_recording_20_40 | 8 s | pos | 109/138 | 16/16 |
| recording_02_10_30 | 4 s | chrom | 191/224 | 57/61 |
| recording_02_10_30 | 4 s | pos | 191/224 | 57/61 |
| recording_02_10_30 | 8 s | chrom | 77/87 | 18/18 |
| recording_02_10_30 | 8 s | pos | 77/87 | 18/18 |
| recording_02_30_50 | 4 s | chrom | 179/210 | 55/58 |
| recording_02_30_50 | 4 s | pos | 179/210 | 55/58 |
| recording_02_30_50 | 8 s | chrom | 69/84 | 11/11 |
| recording_02_30_50 | 8 s | pos | 69/84 | 11/11 |

## 2. Short-only spectral evidence

| Recording | Grid | Duration | Method | Population | PSD / RGB memberships | Dominant within 5 / evaluable | Top-three within 5 / evaluable | Median bin spacing (BPM) |
|---|---|---:|---|---|---:|---:|---:|---:|
| original_recording | primary | 4 | chrom | added_only | 173/183 | 6/172 | 14/173 | 15.1 |
| original_recording | primary | 4 | chrom | shared_long | 1215/1215 | 37/1206 | 65/1215 | 15.1 |
| original_recording | primary | 4 | pos | added_only | 173/183 | 5/161 | 8/173 | 15.1 |
| original_recording | primary | 4 | pos | shared_long | 1215/1215 | 34/1181 | 69/1215 | 15.1 |
| original_recording | primary | 8 | chrom | added_only | 78/78 | 8/78 | 19/78 | 7.5 |
| original_recording | primary | 8 | chrom | shared_long | 972/972 | 94/972 | 244/972 | 7.5 |
| original_recording | primary | 8 | pos | added_only | 78/78 | 6/78 | 22/78 | 7.5 |
| original_recording | primary | 8 | pos | shared_long | 972/972 | 78/971 | 209/972 | 7.5 |
| recording_02 | primary | 4 | chrom | added_only | 313/329 | 20/310 | 28/313 | 15.0 |
| recording_02 | primary | 4 | chrom | shared_long | 2590/2590 | 119/2574 | 214/2590 | 15.0 |
| recording_02 | primary | 4 | pos | added_only | 313/329 | 19/299 | 34/313 | 15.0 |
| recording_02 | primary | 4 | pos | shared_long | 2590/2590 | 105/2473 | 235/2590 | 15.0 |
| recording_02 | primary | 8 | chrom | added_only | 162/162 | 29/162 | 41/162 | 7.5 |
| recording_02 | primary | 8 | chrom | shared_long | 2072/2072 | 162/2070 | 432/2072 | 7.5 |
| recording_02 | primary | 8 | pos | added_only | 162/162 | 23/159 | 40/162 | 7.5 |
| recording_02 | primary | 8 | pos | shared_long | 2072/2072 | 130/2033 | 396/2072 | 7.5 |
| recording_02 | secondary | 4 | chrom | added_only | 317/330 | 31/313 | 46/317 | 15.0 |
| recording_02 | secondary | 4 | chrom | shared_long | 2595/2595 | 149/2581 | 257/2595 | 15.0 |
| recording_02 | secondary | 4 | pos | added_only | 317/330 | 33/298 | 44/317 | 15.0 |
| recording_02 | secondary | 4 | pos | shared_long | 2595/2595 | 119/2481 | 254/2595 | 15.0 |
| recording_02 | secondary | 8 | chrom | added_only | 165/165 | 31/165 | 49/165 | 7.5 |
| recording_02 | secondary | 8 | chrom | shared_long | 2076/2076 | 156/2076 | 445/2076 | 7.5 |
| recording_02 | secondary | 8 | pos | added_only | 165/165 | 24/159 | 43/165 | 7.5 |
| recording_02 | secondary | 8 | pos | shared_long | 2076/2076 | 148/2036 | 415/2076 | 7.5 |

Five BPM is narrower than a typical local bin. The 0.6 BPM display-grid increment does not change the native resolution. Top-three proximity has multiple chance opportunities. A candidate can have a valid PSD while its dominant peak is unresolved. Exports provide 3, 5 and 10 BPM denominators, same-ID contrasts, and added-population weight and peak shares.

The added population supplied additional plausible-frequency candidates, most clearly at 8 s in recording_02. In its primary CHROM anchors, 29/162 added dominant peaks were within 5 BPM against 162/2,070 shared-long peaks. Most added peaks still missed that band around the conditional target, and the added spectra produced no equal-weight within-5 gain in the final rates. These observations leave the origin of the local peaks unresolved.

## 3. Rate accuracy and coverage

### Primary grid

| Recording | Method | Duration | Branch | Weight | Rates / planned | Within 5 / planned | Incorrect rates | MAE | RMSE | Bias |
|---|---|---:|---|---|---:|---:|---:|---:|---:|---:|
| original_recording | chrom | 4 s | T-all | bounded | 3/3 | 0/3 | 3 | 17.4 | 18.6 | -17.4 |
| original_recording | chrom | 4 s | T-long | bounded | 3/3 | 0/3 | 3 | 17.6 | 18.8 | -17.6 |
| original_recording | chrom | 4 s | T-new | bounded | 3/3 | 0/3 | 3 | 29.0 | 33.1 | -29.0 |
| original_recording | chrom | 4 s | T-all | equal | 3/3 | 0/3 | 3 | 17.4 | 18.6 | -17.4 |
| original_recording | chrom | 4 s | T-long | equal | 3/3 | 0/3 | 3 | 17.6 | 18.8 | -17.6 |
| original_recording | chrom | 4 s | T-new | equal | 3/3 | 0/3 | 3 | 27.4 | 31.1 | -27.4 |
| original_recording | chrom | 8 s | T-all | bounded | 3/3 | 1/3 | 2 | 16.8 | 22.6 | -16.8 |
| original_recording | chrom | 8 s | T-long | bounded | 3/3 | 1/3 | 2 | 24.4 | 29.8 | -24.4 |
| original_recording | chrom | 8 s | T-new | bounded | 3/3 | 1/3 | 2 | 14.4 | 18.7 | -14.4 |
| original_recording | chrom | 8 s | T-all | equal | 3/3 | 1/3 | 2 | 17.0 | 22.8 | -17.0 |
| original_recording | chrom | 8 s | T-long | equal | 3/3 | 1/3 | 2 | 24.4 | 29.8 | -24.4 |
| original_recording | chrom | 8 s | T-new | equal | 3/3 | 1/3 | 2 | 14.4 | 18.7 | -14.4 |
| original_recording | chrom | 20 s | T20 | bounded | 3/3 | 0/3 | 3 | 25.2 | 25.5 | -25.2 |
| original_recording | chrom | 20 s | T20 | equal | 3/3 | 0/3 | 3 | 25.2 | 25.5 | -25.2 |
| original_recording | chrom | 20 s | H3 | historical | 2/3 | 0/3 | 2 | 35.2 | 35.6 | -35.2 |
| original_recording | chrom | 20 s | T0 | historical | 1/3 | 0/3 | 1 | 37.5 | 37.5 | -37.5 |
| original_recording | pos | 4 s | T-all | bounded | 3/3 | 0/3 | 3 | 17.6 | 21.6 | -17.6 |
| original_recording | pos | 4 s | T-long | bounded | 3/3 | 0/3 | 3 | 7.8 | 7.8 | -7.8 |
| original_recording | pos | 4 s | T-new | bounded | 3/3 | 0/3 | 3 | 31.6 | 33.7 | -15.2 |
| original_recording | pos | 4 s | T-all | equal | 3/3 | 0/3 | 3 | 17.6 | 21.6 | -17.6 |
| original_recording | pos | 4 s | T-long | equal | 3/3 | 0/3 | 3 | 17.4 | 21.6 | -17.4 |
| original_recording | pos | 4 s | T-new | equal | 3/3 | 0/3 | 3 | 31.6 | 33.7 | -15.2 |
| original_recording | pos | 8 s | T-all | bounded | 3/3 | 0/3 | 3 | 16.8 | 19.5 | -16.8 |
| original_recording | pos | 8 s | T-long | bounded | 3/3 | 1/3 | 2 | 7.0 | 9.4 | -7.0 |
| original_recording | pos | 8 s | T-new | bounded | 3/3 | 0/3 | 3 | 23.1 | 25.4 | -1.6 |
| original_recording | pos | 8 s | T-all | equal | 3/3 | 0/3 | 3 | 16.8 | 19.5 | -16.8 |
| original_recording | pos | 8 s | T-long | equal | 3/3 | 0/3 | 3 | 16.8 | 19.5 | -16.8 |
| original_recording | pos | 8 s | T-new | equal | 3/3 | 0/3 | 3 | 34.1 | 34.5 | -12.6 |
| original_recording | pos | 20 s | T20 | bounded | 3/3 | 1/3 | 2 | 17.8 | 21.8 | -17.8 |
| original_recording | pos | 20 s | T20 | equal | 3/3 | 1/3 | 2 | 17.8 | 21.8 | -17.8 |
| original_recording | pos | 20 s | H3 | historical | 3/3 | 0/3 | 3 | 23.0 | 23.7 | -23.0 |
| original_recording | pos | 20 s | T0 | historical | 2/3 | 1/3 | 1 | 7.5 | 9.6 | -7.5 |
| recording_02 | chrom | 4 s | T-all | bounded | 5/5 | 0/5 | 5 | 32.2 | 33.1 | -32.2 |
| recording_02 | chrom | 4 s | T-long | bounded | 5/5 | 0/5 | 5 | 32.2 | 33.1 | -32.2 |
| recording_02 | chrom | 4 s | T-new | bounded | 5/5 | 2/5 | 3 | 17.8 | 22.6 | -17.8 |
| recording_02 | chrom | 4 s | T-all | equal | 5/5 | 0/5 | 5 | 32.2 | 33.1 | -32.2 |
| recording_02 | chrom | 4 s | T-long | equal | 5/5 | 0/5 | 5 | 32.2 | 33.1 | -32.2 |
| recording_02 | chrom | 4 s | T-new | equal | 5/5 | 1/5 | 4 | 20.8 | 24.0 | -20.8 |
| recording_02 | chrom | 8 s | T-all | bounded | 5/5 | 0/5 | 5 | 35.2 | 35.3 | -35.2 |
| recording_02 | chrom | 8 s | T-long | bounded | 5/5 | 0/5 | 5 | 35.3 | 35.4 | -35.3 |
| recording_02 | chrom | 8 s | T-new | bounded | 5/5 | 2/5 | 3 | 20.7 | 26.8 | -20.2 |
| recording_02 | chrom | 8 s | T-all | equal | 5/5 | 0/5 | 5 | 35.2 | 35.3 | -35.2 |
| recording_02 | chrom | 8 s | T-long | equal | 5/5 | 0/5 | 5 | 35.3 | 35.4 | -35.3 |
| recording_02 | chrom | 8 s | T-new | equal | 5/5 | 1/5 | 4 | 26.6 | 29.9 | -26.1 |
| recording_02 | chrom | 20 s | T20 | bounded | 5/5 | 0/5 | 5 | 36.6 | 36.7 | -36.6 |
| recording_02 | chrom | 20 s | T20 | equal | 5/5 | 0/5 | 5 | 36.6 | 36.7 | -36.6 |
| recording_02 | chrom | 20 s | H3 | historical | 4/5 | 1/5 | 3 | 27.7 | 31.7 | -27.2 |
| recording_02 | chrom | 20 s | T0 | historical | 4/5 | 0/5 | 4 | 30.2 | 30.7 | -30.2 |
| recording_02 | pos | 4 s | T-all | bounded | 5/5 | 1/5 | 4 | 34.8 | 39.1 | -34.8 |
| recording_02 | pos | 4 s | T-long | bounded | 5/5 | 0/5 | 5 | 41.0 | 41.8 | -41.0 |
| recording_02 | pos | 4 s | T-new | bounded | 5/5 | 2/5 | 3 | 17.0 | 23.6 | -17.0 |
| recording_02 | pos | 4 s | T-all | equal | 5/5 | 0/5 | 5 | 41.0 | 41.8 | -41.0 |
| recording_02 | pos | 4 s | T-long | equal | 5/5 | 0/5 | 5 | 41.1 | 41.9 | -41.1 |
| recording_02 | pos | 4 s | T-new | equal | 5/5 | 2/5 | 3 | 17.0 | 23.6 | -17.0 |
| recording_02 | pos | 8 s | T-all | bounded | 5/5 | 0/5 | 5 | 43.6 | 43.9 | -43.6 |
| recording_02 | pos | 8 s | T-long | bounded | 5/5 | 0/5 | 5 | 44.2 | 44.6 | -44.2 |
| recording_02 | pos | 8 s | T-new | bounded | 5/5 | 3/5 | 2 | 13.8 | 21.2 | -13.2 |
| recording_02 | pos | 8 s | T-all | equal | 5/5 | 0/5 | 5 | 43.6 | 43.9 | -43.6 |
| recording_02 | pos | 8 s | T-long | equal | 5/5 | 0/5 | 5 | 44.2 | 44.6 | -44.2 |
| recording_02 | pos | 8 s | T-new | equal | 5/5 | 0/5 | 5 | 40.1 | 41.1 | -40.1 |
| recording_02 | pos | 20 s | T20 | bounded | 5/5 | 1/5 | 4 | 40.1 | 44.8 | -39.6 |
| recording_02 | pos | 20 s | T20 | equal | 5/5 | 0/5 | 5 | 45.9 | 46.6 | -45.9 |
| recording_02 | pos | 20 s | H3 | historical | 5/5 | 1/5 | 4 | 40.4 | 45.1 | -40.0 |
| recording_02 | pos | 20 s | T0 | historical | 0/5 | 0/5 | 0 | — | — | — |

### Secondary grid

| Recording | Method | Duration | Branch | Weight | Rates / planned | Within 5 / planned | Incorrect rates | MAE | RMSE | Bias |
|---|---|---:|---|---|---:|---:|---:|---:|---:|---:|
| recording_02 | chrom | 4 s | T-all | bounded | 5/5 | 0/5 | 5 | 32.3 | 33.1 | -32.3 |
| recording_02 | chrom | 4 s | T-long | bounded | 5/5 | 0/5 | 5 | 32.3 | 33.1 | -32.3 |
| recording_02 | chrom | 4 s | T-new | bounded | 5/5 | 1/5 | 4 | 23.9 | 28.8 | -23.9 |
| recording_02 | chrom | 4 s | T-all | equal | 5/5 | 0/5 | 5 | 32.3 | 33.1 | -32.3 |
| recording_02 | chrom | 4 s | T-long | equal | 5/5 | 0/5 | 5 | 32.3 | 33.1 | -32.3 |
| recording_02 | chrom | 4 s | T-new | equal | 5/5 | 0/5 | 5 | 29.7 | 32.2 | -29.7 |
| recording_02 | chrom | 8 s | T-all | bounded | 5/5 | 0/5 | 5 | 36.0 | 36.1 | -36.0 |
| recording_02 | chrom | 8 s | T-long | bounded | 5/5 | 0/5 | 5 | 36.6 | 36.8 | -36.6 |
| recording_02 | chrom | 8 s | T-new | bounded | 5/5 | 3/5 | 2 | 14.7 | 22.3 | -13.4 |
| recording_02 | chrom | 8 s | T-all | equal | 5/5 | 0/5 | 5 | 36.0 | 36.1 | -36.0 |
| recording_02 | chrom | 8 s | T-long | equal | 5/5 | 0/5 | 5 | 36.6 | 36.8 | -36.6 |
| recording_02 | chrom | 8 s | T-new | equal | 5/5 | 2/5 | 3 | 22.1 | 27.8 | -20.9 |
| recording_02 | chrom | 20 s | T20 | bounded | 5/5 | 0/5 | 5 | 35.7 | 36.1 | -35.7 |
| recording_02 | chrom | 20 s | T20 | equal | 5/5 | 0/5 | 5 | 35.6 | 36.0 | -35.6 |
| recording_02 | chrom | 20 s | H3 | historical | 5/5 | 1/5 | 4 | 30.7 | 34.2 | -30.3 |
| recording_02 | chrom | 20 s | T0 | historical | 4/5 | 0/5 | 4 | 38.2 | 38.2 | -38.2 |
| recording_02 | pos | 4 s | T-all | bounded | 5/5 | 1/5 | 4 | 35.5 | 39.7 | -35.5 |
| recording_02 | pos | 4 s | T-long | bounded | 5/5 | 1/5 | 4 | 37.9 | 42.1 | -37.9 |
| recording_02 | pos | 4 s | T-new | bounded | 5/5 | 1/5 | 4 | 30.8 | 35.6 | -30.8 |
| recording_02 | pos | 4 s | T-all | equal | 5/5 | 1/5 | 4 | 37.9 | 42.1 | -37.9 |
| recording_02 | pos | 4 s | T-long | equal | 5/5 | 1/5 | 4 | 37.9 | 42.1 | -37.9 |
| recording_02 | pos | 4 s | T-new | equal | 5/5 | 1/5 | 4 | 30.8 | 35.6 | -30.8 |
| recording_02 | pos | 8 s | T-all | bounded | 5/5 | 0/5 | 5 | 45.6 | 45.8 | -45.6 |
| recording_02 | pos | 8 s | T-long | bounded | 5/5 | 0/5 | 5 | 44.3 | 44.5 | -44.3 |
| recording_02 | pos | 8 s | T-new | bounded | 5/5 | 4/5 | 1 | 6.1 | 11.6 | -4.9 |
| recording_02 | pos | 8 s | T-all | equal | 5/5 | 0/5 | 5 | 45.5 | 45.7 | -45.5 |
| recording_02 | pos | 8 s | T-long | equal | 5/5 | 0/5 | 5 | 44.3 | 44.5 | -44.3 |
| recording_02 | pos | 8 s | T-new | equal | 5/5 | 2/5 | 3 | 21.7 | 29.1 | -21.6 |
| recording_02 | pos | 20 s | T20 | bounded | 5/5 | 1/5 | 4 | 39.7 | 44.4 | -39.3 |
| recording_02 | pos | 20 s | T20 | equal | 5/5 | 0/5 | 5 | 46.4 | 47.0 | -46.4 |
| recording_02 | pos | 20 s | H3 | historical | 5/5 | 1/5 | 4 | 39.7 | 44.4 | -39.3 |
| recording_02 | pos | 20 s | T0 | historical | 0/5 | 0/5 | 0 | — | — | — |

## 4. Paired effects of added IDs and duration

| Recording | Grid | Duration | Method | Contrast | Matched rates / windows | Within-5 gains / losses | Newly wrong rates | Matched mean absolute-error change (BPM) |
|---|---|---:|---|---|---:|---:|---:|---:|
| original_recording | primary | 4 | chrom | T-all vs T-long | 3/3 | 0/0 | 0 | -0.20 |
| original_recording | primary | 4 | chrom | T-long vs T20 | 3/3 | 0/0 | 0 | -7.60 |
| original_recording | primary | 4 | pos | T-all vs T-long | 3/3 | 0/0 | 0 | 0.20 |
| original_recording | primary | 4 | pos | T-long vs T20 | 3/3 | 0/1 | 0 | -0.40 |
| original_recording | primary | 8 | chrom | T-all vs T-long | 3/3 | 0/0 | 0 | -7.40 |
| original_recording | primary | 8 | chrom | T-long vs T20 | 3/3 | 1/0 | 0 | -0.80 |
| original_recording | primary | 8 | pos | T-all vs T-long | 3/3 | 0/0 | 0 | 0.00 |
| original_recording | primary | 8 | pos | T-long vs T20 | 3/3 | 0/1 | 0 | -1.00 |
| recording_02 | primary | 4 | chrom | T-all vs T-long | 5/5 | 0/0 | 0 | 0.00 |
| recording_02 | primary | 4 | chrom | T-long vs T20 | 5/5 | 0/0 | 0 | -4.44 |
| recording_02 | primary | 4 | pos | T-all vs T-long | 5/5 | 0/0 | 0 | -0.12 |
| recording_02 | primary | 4 | pos | T-long vs T20 | 5/5 | 0/0 | 0 | -4.80 |
| recording_02 | primary | 8 | chrom | T-all vs T-long | 5/5 | 0/0 | 0 | -0.12 |
| recording_02 | primary | 8 | chrom | T-long vs T20 | 5/5 | 0/0 | 0 | -1.32 |
| recording_02 | primary | 8 | pos | T-all vs T-long | 5/5 | 0/0 | 0 | -0.60 |
| recording_02 | primary | 8 | pos | T-long vs T20 | 5/5 | 0/0 | 0 | -1.68 |
| recording_02 | secondary | 4 | chrom | T-all vs T-long | 5/5 | 0/0 | 0 | 0.00 |
| recording_02 | secondary | 4 | chrom | T-long vs T20 | 5/5 | 0/0 | 0 | -3.36 |
| recording_02 | secondary | 4 | pos | T-all vs T-long | 5/5 | 0/0 | 0 | 0.00 |
| recording_02 | secondary | 4 | pos | T-long vs T20 | 5/5 | 1/0 | 0 | -8.52 |
| recording_02 | secondary | 8 | chrom | T-all vs T-long | 5/5 | 0/0 | 0 | -0.60 |
| recording_02 | secondary | 8 | chrom | T-long vs T20 | 5/5 | 0/0 | 0 | 0.96 |
| recording_02 | secondary | 8 | pos | T-all vs T-long | 5/5 | 0/0 | 0 | 1.20 |
| recording_02 | secondary | 8 | pos | T-long vs T20 | 5/5 | 0/0 | 0 | -2.16 |

Negative matched changes favor the first branch. Gains and losses also count changes in availability. The matched export retains each exact window, both reasons and both weights.

### Historical crop control

| Recording | Grid | Duration | Method | Resolved / planned | Within 5 / planned |
|---|---|---:|---|---:|---:|
| original_recording | primary | 4 | chrom | 15/15 | 0/15 |
| original_recording | primary | 4 | pos | 15/15 | 0/15 |
| original_recording | primary | 8 | chrom | 12/12 | 7/12 |
| original_recording | primary | 8 | pos | 12/12 | 6/12 |
| original_recording | primary | 20 | chrom | 3/3 | 1/3 |
| original_recording | primary | 20 | pos | 3/3 | 1/3 |
| recording_02 | primary | 4 | chrom | 25/25 | 8/25 |
| recording_02 | primary | 4 | pos | 25/25 | 8/25 |
| recording_02 | primary | 8 | chrom | 20/20 | 20/20 |
| recording_02 | primary | 8 | pos | 20/20 | 19/20 |
| recording_02 | primary | 20 | chrom | 5/5 | 5/5 |
| recording_02 | primary | 20 | pos | 5/5 | 5/5 |
| recording_02 | secondary | 4 | chrom | 25/25 | 9/25 |
| recording_02 | secondary | 4 | pos | 25/25 | 9/25 |
| recording_02 | secondary | 8 | chrom | 20/20 | 19/20 |
| recording_02 | secondary | 8 | pos | 20/20 | 20/20 |
| recording_02 | secondary | 20 | chrom | 5/5 | 5/5 |
| recording_02 | secondary | 20 | pos | 5/5 | 5/5 |

The crop control applies the same filter and shared support to cached crop RGB. Detection gaps restart CHROM phase and shorten usable context.

## 5. Decision

All 32 equal-weight primary T-all versus T-long comparisons resolved in both branches. Adding IDs changed zero within-5 outcomes. The bounded weights produced one gain and one loss across the same contrasts. The secondary grid produced zero within-5 changes under either weighting. The clearest matched MAE reduction was original-recording 8 s CHROM, from 24.37 to 16.97 BPM over three windows. The reduction did not repeat at a comparable magnitude in recording_02.

Holding IDs fixed and shortening duration yielded one within-5 gain and two losses against T20 in the equal-weight primary comparisons. The historical recording_02 crop retained useful 8 s evidence, with 20/20 CHROM and 19/20 POS primary anchors within 5 BPM. At 4 s both methods reached 8/25, consistent with the coarser native resolution limiting a 5 BPM test.

The rate rule emitted 6 false positives in pulse-free fixture-branch combinations. The fragmented pulse and phase/polarity controls show that rate recovery is possible when added tracklets contain shared pulse evidence. The periodic nuisance controls show that the same rule can favor a nuisance peak. An independent development recording with documented physical synchronization is the most defensible next experiment. It can determine whether the added spectra carry usable pulse evidence and support a later bounded comparison of tracklet discrimination or temporally propagated segmentation. No branch is promoted.

## 6. Integrity and runtime

7 new synthetic tests and 170 existing regressions passed. Verified 261 archived digests at preparation and evaluation entry and exit. Verified 2 sensitive archived digests against their historical seals after the prediction freeze. Rechecked all 21 sealed prediction artifacts and 85 cache and configuration inputs. T0 rates and status agreed exactly with archived F0 replay. H3 uses the unchanged archived Stage 13.4 results. Recordings 03 and 04 remained inventory-only, and the run used zero video decodes, flow, segmentation or tracking calls.

| Phase | Wall seconds | Peak process working set (MiB) |
|---|---:|---:|
| Preparation | 96.5 | 264.7 |
| Prediction | 237.9 | 526.5 |
| Evaluation | 96.2 | 872.6 |

Preparation time includes test subprocess completion. Peak working set is measured in each phase's Python process. Raw Stage 5 sensitivity was omitted. Reference-free numeric maps use saved IDs at identical frames, and no image was synthesized.

[Summary](stage13_6_summary.json) · [Preregistration](preregistration.json) · [Frozen config](frozen_config.json) · [Input manifest](input_manifest.json) · [Prediction freeze](prediction_freeze.json) · [Prediction reads](prediction/access_receipt.json) · [Post-freeze reads](reference_informed/access_receipt.json)

[Conditional rates](reference_informed/conditional_rates.csv) · [Exact paired windows](reference_informed/matched_rates.csv) · [Crop coverage](reference_informed/crop_by_anchor.csv) · [Signal opportunity counts](reference_informed/proximity_counts.csv) · [Historical feasibility](reference_informed/stage13_5_feasibility.csv) · [Plots](plots) · [Synthetic results](synthetic_controls.csv)

The completed run uses the fresh `stage13_6_verified` suffix. The first attempt stopped at the historical reference schema join. During the rerun, the guarded evaluator stopped while loading the plotting backend. The evaluation entry point now loads plotting dependencies with synthetic inputs before the guarded data reads. Evaluation was repeated against the same verified prediction seal, with no settings or rates changed.

Run from the project directory with an unused output suffix.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
..\.venv-cuda\Scripts\python.exe -B stage13_6.py prepare --output outputs/stage13_6_repro
..\.venv-cuda\Scripts\python.exe -B stage13_6.py predict --output outputs/stage13_6_repro
..\.venv-cuda\Scripts\python.exe -B stage13_6_evaluate.py --output outputs/stage13_6_repro
```
