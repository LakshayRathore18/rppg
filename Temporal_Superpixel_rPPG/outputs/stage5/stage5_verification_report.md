# Stage 5 POS and CHROM verification

Stage 4 supplied **204,781 observations** across **12,270 IDs** and **1,368 frames**. Decoder timestamps span 46.167830300 s. The measured clock is 29.609361998 FPS, with 2.90e-06 maximum fractional interval error and 5.00e-08 s maximum drift. Processing uses the verified 29.609362 FPS video clock and absolute frame indices.

The shared window is **48 samples**, calculated by rounding up to the next whole sample and then to an even length (for exact 50% CHROM overlap). Its first-to-last span is **1.587336 s**. **354** IDs contain a complete input window. The timing check requires strictly increasing times, interval errors within 2%, and cumulative drift within 0.25 frame periods for both decoder and nominal clocks.

## Native coverage

| Source / run / stream | Rows | Input valid | POS | CHROM | Both methods |
|---|---:|---:|---:|---:|---:|
| stage4/original_cpu_stage3/full_region | 204,781 | 204,781 (100.00%) | 150,644 (73.56%) | 146,940 (71.75%) | 146,940 (71.75%) |

## Stage 3.2 saved short clips

Processed both saved 150-frame segments after resolving the mapping between the `repair` directory and the `propagation_repair` key in the Stage 3.2 review. The supplemental run used only the four saved region tables. The completed Stage 4 candidate extraction was retained.

| Segment and variant | RGB stream | Observations | POS valid | CHROM valid | Joint valid |
|---|---|---:|---:|---:|---:|
| Prefix SLIC | Full region | 22,453 | 16,089 | 14,888 | 14,888 |
| Prefix SLIC | Eligible supported | 22,453 | 13,731 | 12,732 | 12,732 |
| Prefix repair | Full region | 25,639 | 18,781 | 17,466 | 17,466 |
| Prefix repair | Eligible supported | 25,639 | 17,548 | 16,324 | 16,324 |
| Motion SLIC | Full region | 22,416 | 16,213 | 15,120 | 15,120 |
| Motion SLIC | Eligible supported | 22,416 | 14,508 | 13,474 | 13,474 |
| Motion repair | Full region | 25,500 | 17,950 | 16,704 | 16,704 |
| Motion repair | Eligible supported | 25,500 | 16,622 | 15,488 | 15,488 |

The prefix forehead probe had 149 paired POS and 141 paired CHROM samples under SLIC, versus 134 and 118 after repair. The motion forehead probe had 148 paired POS and 116 paired CHROM samples in each run, with a gap in the paired CHROM trace under both variants. The cheek retained 149 paired POS and 141 paired CHROM samples in each segment and variant. These comparisons use the documented initial-overlap matches and only mutually valid timestamps within each method and run. The five-second clips are too short for the planned 20-second evaluation. [Prefix plots](stage3_2_diagnostic/plots/stage3_2/prefix_paired.png) · [Motion plots](stage3_2_diagnostic/plots/stage3_2/motion_paired.png) · [Supplemental summary](stage3_2_diagnostic/stage5_summary.json)

## Continuous availability in Stage 4

Cells show IDs meeting the sample threshold / IDs meeting the elapsed threshold. Sample thresholds use ceil(seconds × FPS). Elapsed thresholds use last minus first decoder time within one contiguous run (1 µs comparison tolerance). The 1.6 s sample threshold and the configured algorithm window can diverge when rounding to an even length is required.

| Seconds | Required samples | RGB input | POS | CHROM | Joint |
|---:|---:|---:|---:|---:|---:|
| 1.6 | 48 | 354 / 349 | 354 / 349 | 256 / 256 | 256 / 256 |
| 5 | 149 | 154 / 154 | 154 / 154 | 147 / 147 | 147 / 147 |
| 10 | 297 | 113 / 113 | 113 / 113 | 111 / 111 | 111 / 111 |
| 20 | 593 | 91 / 91 | 91 / 91 | 91 / 91 | 91 / 91 |

## Fixed diagnostic probes

| ID | Stage 4 region | RGB rows | POS valid | CHROM valid | Joint valid | Longest joint span (s) |
|---:|---|---:|---:|---:|---:|---:|
| 12 | Single observation | 1 | 0 | 0 | 0 | 0.000 |
| 15 | Background | 1368 | 1368 | 1366 | 1366 | 46.100 |
| 52 | Hair / forehead boundary | 1368 | 1368 | 1366 | 1366 | 46.100 |
| 68 | Forehead | 1368 | 1368 | 1366 | 1366 | 46.100 |
| 76 | Wall | 1368 | 1368 | 1366 | 1366 | 46.100 |
| 80 | Cheek / under-eye | 1368 | 1368 | 1366 | 1366 | 46.100 |
| 2368 | Short track | 2 | 0 | 0 | 0 | 0.000 |

## Diagnostic observations

- [Forehead ID 68](plots/track_00068.png) shows wider CHROM excursions after about 24 s, during the interval where the Stage 4 review documented changes in the tracked footprint and RGB. The [hair/forehead boundary ID 52](plots/track_00052.png) also sustained both candidates for more than 46 s despite substantial support changes.
- For [cheek/under-eye ID 80](plots/track_00080.png), the largest absolute POS excursion on joint-valid samples occurs at 38.974 s, on the same frame as a 32.88-level RGB step. [Background ID 15](plots/track_00015.png) shows the same coincidence at 31.409 s with a 16.61-level step. [Wall ID 76](plots/track_00076.png) also produced oscillatory candidates from relatively stable raw RGB.
- [ID 2368](plots/track_02368.png) retained its two RGB observations, including a 21.10-level transition, and [ID 12](plots/track_00012.png) retained its single observation. Both candidate columns are blank for these tracks because neither reached the window length.

IDs 68 and 80 provide enough continuous, jointly valid data to justify later exploratory pulsatility scoring on those plausible subject regions, with IDs 15 and 76 available as background controls. The review covers a small set of retrospective probes. It leaves open whether this recording has a broader set of stable tissue tracks and whether any of the candidate structure is physiological.

## Processing and storage

- POS uses one-frame stride, the Wang et al. projection, population standard deviations (ddof=0), local waveform centering and canonical unnormalized overlap-add. [Wang et al.](https://doi.org/10.1109/TBME.2016.2609282)
- CHROM filters both projections before computing alpha. It uses a Butterworth prototype of order 3 (bandpass degree 6 per pass), 0.7–3.5 Hz single-pass cutoffs, double-pass zero-phase filtering in second-order sections and 21-sample odd extension derived within each window. Symmetric Hann-weighted sums use exact 50% overlap. The unprocessed trailing partial window and zero-Hann-weight endpoints are unavailable. This implementation adapts the toolbox's filter band and numerical representation. [de Haan and Jeanne](https://doi.org/10.1109/TBME.2013.2266196) [rPPG-Toolbox implementation](https://github.com/ubicomplab/rPPG-Toolbox/blob/main/unsupervised_methods/methods/CHROME_DEHAAN.py)
- Both methods use float64 RGB, a mean intensity floor of 1e-08 and a population standard-deviation floor of 1e-10 for each projection and the combined candidate. Invalid or missing observations split runs. There is no interpolation or shared postfilter. Method sample and rejected-window reasons are recorded.
- Sample CSV rows use source/run/stream/frame/ID keys. Optional clip frame indices and timestamps are absolute, while optional birth_frame retains the source table's segment-relative value. A missing optional observation_valid field remains blank. Birth and initial observations can supply valid RGB with unavailable correspondence. Candidate values are blank where invalid. CHROM counts include strictly positive Hann contributions and its weights sum those contributions.
- The primary table is streamed once into per-ID tuples. Computation uses vectorized windows within one run at a time on the CPU. Only fixed probes retain traces for plotting.
- Full Stage 4 RGB comes from the original CPU Stage 3 maps and has changing pixel support without per-pixel validity masks. Stage 3.2 repair improved some abrupt changes and increased spatial-only births, with gradual drift still observed. Every-frame SLIC remains provisional.

## Runtime and integrity

| Run | Shared table loading (s) | POS (s) | CHROM (s) | Overall through plots and integrity checks (s) |
|---|---:|---:|---:|---:|
| Stage 4 candidates | 35.003 | 4.834 | 1.523 | 80.796 |
| Stage 3.2 supplemental | 7.263 | 4.451 | 3.554 | 56.265 |

The first loading measurement includes the unsuccessful attempt to map the optional table variants. Overall runtime excludes Python startup and final report serialization. SHA-256 verification found seven selected inputs unchanged across the two runs. Digests and output inventory are in [stage5_summary.json](stage5_summary.json).

An independent CSV read reconciled all 204,781 Stage 4 sample rows and 12,270 per-track rows with the manifest, checked strict frame order and unique keys within tracks, and verified candidate blanks, validity flags, weights, counts and rejected-window reason totals. A separate reload reconciled 192,016 short-clip sample rows and 20,228 per-track rows across eight streams and verified that paired counts use matching absolute timestamps.
Python 3.13.13, NumPy 2.5.5, SciPy 1.18.1, Matplotlib 3.11.2.

## Commands and tests

```powershell
..\.venv-cuda\Scripts\python.exe -m pip install --no-deps scipy==1.18.1
..\.venv-cuda\Scripts\python.exe -m unittest discover -s tests -v
..\.venv-cuda\Scripts\python.exe stage5.py --stage32 outputs/stage3_2/validation_20261203 --test-log ../stage5_unittest.tmp.log
..\.venv-cuda\Scripts\python.exe stage5.py --stage32 outputs/stage3_2/validation_20261203 --stage32-only --output outputs/stage5/stage3_2_diagnostic
```

The original suite passed 75 tests in 10.490 s. The suite passed again after the optional loader fix, with 75 tests in 11.331 s including six Stage 5 tests. POS was compared against direct projection and overlap-add formulas. CHROM was compared against direct transfer-function filtering with the same cutoffs, which is algebraically equivalent to the SOS implementation within numerical tolerance. Dominant frequency was verified on the synthetic 1.25 Hz fixture. [Test log](unittest.log)

Source changes: `stage5.py`, `src/candidate_signals.py`, `tests/test_candidate_signals.py`, `requirements.cuda.txt` and the README Stage 5 section.
