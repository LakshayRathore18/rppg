# Stage 6 pulsatility and signal-quality diagnostics

Processed **204,781** saved observations from **12,270** tracks at **29.609362 FPS**. The primary signals come from the full Stage 4 run and original CPU Stage 3 maps.

## Window coverage and score distributions

Windows are 20 s long with a 10 s stride and start at zero. Both clocks must reach the right endpoint. Frame timestamps are selected with [start, end) membership and must agree across decoder and nominal clocks. A track needs every expected frame with a valid candidate for the method. First-to-last sampled span is (N−1)/FPS. Distribution cells show p05 / median / p95 among resolved peaks.

| Window (s) | Samples | Bin width (Hz) | Method | Population | Eligible | Resolved | Peak concentration | Periodicity |
|---|---:|---:|---|---|---:|---:|---|---|
| 0–20 | 593 | 0.04993 | POS | native | 83 | 80 | 0.117 / 0.180 / 0.308 | -0.036 / 0.026 / 0.098 |
| 0–20 | 593 | 0.04993 | POS | paired | 0 | 0 | — | — |
| 0–20 | 593 | 0.04993 | CHROM | native | 0 | 0 | — | — |
| 0–20 | 593 | 0.04993 | CHROM | paired | 0 | 0 | — | — |
| 10–30 | 592 | 0.05002 | POS | native | 79 | 78 | 0.099 / 0.154 / 0.241 | -0.028 / 0.030 / 0.101 |
| 10–30 | 592 | 0.05002 | POS | paired | 79 | 78 | 0.099 / 0.154 / 0.241 | -0.028 / 0.030 / 0.101 |
| 10–30 | 592 | 0.05002 | CHROM | native | 79 | 79 | 0.105 / 0.157 / 0.242 | -0.077 / 0.074 / 0.194 |
| 10–30 | 592 | 0.05002 | CHROM | paired | 79 | 79 | 0.105 / 0.157 / 0.242 | -0.077 / 0.074 / 0.194 |
| 20–40 | 592 | 0.05002 | POS | native | 81 | 78 | 0.106 / 0.153 / 0.240 | -0.030 / 0.038 / 0.104 |
| 20–40 | 592 | 0.05002 | POS | paired | 81 | 78 | 0.106 / 0.153 / 0.240 | -0.030 / 0.038 / 0.104 |
| 20–40 | 592 | 0.05002 | CHROM | native | 81 | 81 | 0.112 / 0.168 / 0.275 | -0.095 / 0.080 / 0.253 |
| 20–40 | 592 | 0.05002 | CHROM | paired | 81 | 81 | 0.112 / 0.168 / 0.275 | -0.095 / 0.080 / 0.253 |

The eligibility file accounts for every ID, including tracks absent from a window. The window summary includes native exclusion reasons, eligible row counts, frequency histograms, per-feature availability and separate paired distributions. [Eligibility](window_eligibility.csv) · [Window summary](window_summary.csv) · [Distributions](plots/window_distributions.png)

- CHROM has zero eligible IDs at 0–20 s because its Stage 5 Hann reconstruction has zero weight at frame 0. The 83 IDs with full POS coverage also have Stage 4 rows at every expected frame. All 83 lack a complete CHROM window. Keeping the common 0 s anchor preserves the eligibility rule used in the later windows.
- Excluded starts: 30–50 s (incomplete timeline), 40–60 s (incomplete timeline).

## Fixed retrospective probes

Entries show candidate peak in Hz / concentration / periodicity. Probe labels are attached after scoring.

| Window (s) | Probe | POS | CHROM |
|---|---|---|---|
| 0–20 | [68 Forehead](plots/probe_00068.png) | 1.648 / 0.378 / 0.235 | Ineligible |
| 0–20 | [80 Cheek](plots/probe_00080.png) | 1.648 / 0.319 / 0.213 | Ineligible |
| 0–20 | [52 Hair / forehead boundary](plots/probe_00052.png) | 1.548 / 0.250 / 0.075 | Ineligible |
| 0–20 | [15 Background](plots/probe_00015.png) | 1.448 / 0.299 / 0.052 | Ineligible |
| 0–20 | [76 Wall](plots/probe_00076.png) | 1.748 / 0.137 / 0.059 | Ineligible |
| 10–30 | [68 Forehead](plots/probe_00068.png) | 1.651 / 0.398 / 0.229 | 1.651 / 0.189 / 0.288 |
| 10–30 | [80 Cheek](plots/probe_00080.png) | 1.751 / 0.258 / 0.143 | 1.701 / 0.398 / 0.402 |
| 10–30 | [52 Hair / forehead boundary](plots/probe_00052.png) | 1.500 / 0.203 / 0.048 | 1.500 / 0.271 / 0.127 |
| 10–30 | [15 Background](plots/probe_00015.png) | 2.201 / 0.135 / -0.013 | 2.601 / 0.148 / 0.040 |
| 10–30 | [76 Wall](plots/probe_00076.png) | 3.301 / 0.126 / 0.010 | 3.001 / 0.181 / -0.084 |
| 20–40 | [68 Forehead](plots/probe_00068.png) | 1.901 / 0.217 / 0.144 | 1.851 / 0.312 / 0.253 |
| 20–40 | [80 Cheek](plots/probe_00080.png) | 1.851 / 0.310 / 0.232 | 1.851 / 0.323 / 0.447 |
| 20–40 | [52 Hair / forehead boundary](plots/probe_00052.png) | 1.050 / 0.302 / 0.013 | 1.050 / 0.275 / 0.135 |
| 20–40 | [15 Background](plots/probe_00015.png) | 2.401 / 0.110 / -0.012 | 2.451 / 0.149 / 0.083 |
| 20–40 | [76 Wall](plots/probe_00076.png) | 2.801 / 0.122 / -0.020 | 1.150 / 0.179 / 0.072 |

## Interpretation and Stage 7 review

- The forehead and cheek had stronger concentration and periodicity than both fixed background probes in this recording. At 10–30 s the forehead had the same 1.651 Hz peak in both methods, but its concentration fell from 0.398 in POS to 0.189 in CHROM. At 20–40 s the cheek shared a 1.851 Hz peak and its CHROM halves resolved to the same bin. The forehead's POS halves differed by 0.500 Hz in that window, and 19.6% of its area steps exceeded 25%. The two plausible subject probes therefore provide different levels of consistency.
- Concentration alone also highlighted background and mixed regions. In the first window, background ID 15 reached 0.299 concentration, close to the cheek's 0.319, while its periodicity was 0.052 and its halves differed by 1.805 Hz. The hair/forehead boundary reached 0.302 POS concentration at 20–40 s with periodicity of 0.013. These five retrospectively labeled probes are too few to establish how common strong background responses are across all tracks.
- Across all eligible paired tracks with two resolved peaks, 25 of 78 pairs at 10–30 s and 28 of 78 at 20–40 s agreed within 0.10 Hz. Median between-method differences were 0.500 Hz and 0.400 Hz. Median CHROM-minus-POS concentration differences on the same resolved pairs were +0.001 and +0.012. Harmonic ambiguity was flagged in 61 of 80 resolved POS results at 0–20 s. The agreement and ambiguity evidence limits the interpretation of isolated dominant peaks.

Stage 7 should investigate whether periodicity and half-window stability, checked alongside cross-method agreement and area/centroid variation, distinguish repeatable signals from the fixed background and boundary examples. The top-concentration windows here offer diagnostic examples, and their physiological origin remains unresolved.

## Methods and limitations

- Linear detrending, periodic Hann, one-sided PSD density, NFFT=N. The search is 0.7–3.5 Hz for both methods. Peak prominence is measured on the in-band PSD. Spectral entropy is Shannon entropy on the normalized in-band bins divided by log of the bin count. The strongest in-band bin must be an interior local peak. [SciPy signal processing](https://docs.scipy.org/doc/scipy/tutorial/signal.html)
- Concentration integrates PSD × df within ±0.1 Hz of the peak over total in-band power. The dB ratio compares that share to the residual share with a 1e-12 share floor and explicit saturation flags. The minimum usable band power is max(1e-24, 1e-08 × total PSD power) to guard numerical leakage. Amplitude and out-of-band power are excluded from quality comparisons. A competing local peak near half or twice the frequency within max(df, 0.1 Hz) and at least 20% of the dominant bin power flags ambiguity.
- Periodicity uses overlap-normalized Pearson correlation of the detrended candidate at integer lags within ±10% of FPS divided by the peak frequency, restricted to plausible band lags. Consistency uses separately detrended halves split at the absolute window midpoint. Both half-bin widths and resolution statuses are exported.
- The geometry diagnostic integrates detrended area and frame-to-frame centroid displacement PSD near the candidate frequency within the same band. Area changes divide the absolute step by the preceding area. The RGB-step fraction counts steps whose largest absolute channel change exceeds 10 decoder levels. Confidence, motion and flow support use the available inherited rows from an exact Stage 4 join. Flow coverage is region-level metadata.
- Peak agreement excludes the evaluated ID and uses a ±0.1 Hz tolerance among resolved peers in each population and method. Unresolved peers are excluded from the denominator and an empty denominator yields unavailable agreement. Shared motion or illumination can produce agreement and periodicity. [Bobbia et al.](https://openaccess.thecvf.com/content_cvpr_2018_workshops/papers/w27/Bobbia_Real-Time_Temporal_Superpixels_CVPR_2018_paper.pdf)
- Stage 3 tissue correspondence and Stage 1 reference synchronization remain unverified. Stage 3.2 short clips and optional spatial heatmaps were omitted. Features remain separate and physiological validity is unresolved.

## Runtime, tests and integrity

- candidate load: 13.619 s
- stage4 join: 32.921 s
- eligibility features and peers: 13.901 s
- plots: 15.882 s
- overall before final reports: 76.960 s

Verified SHA-256 digests for 4 inputs and recorded digests for 10 output files. The report and manifest describe the output digest set. [Manifest](stage6_summary.json)

An independent reload reconciled **73,620 eligibility rows**, **403 native feature rows** and **160 eligible pairs**. It verified unique keys, half-open endpoints, the native/paired intersection, histogram totals, bounded features, peer exclusion and recorded file hashes.

```powershell
..\.venv-cuda\Scripts\python.exe -m unittest discover -s tests -v
..\.venv-cuda\Scripts\python.exe -m unittest discover -s tests -p test_pulsatility.py -k synthetic_smoke -v
..\.venv-cuda\Scripts\python.exe stage6.py --test-results ../stage6_tests.tmp.txt
```

All **84 tests** passed in **13.052 s**, including nine Stage 6 tests. The separate saved-table synthetic smoke passed in **2.569 s**. The regression suite used synthetic fixtures for video and reference-parser tests. [Test log](test_results.txt)

Stage 6 source changes are `stage6.py`, `src/pulsatility.py`, `tests/test_pulsatility.py` and the README Stage 6 section.
