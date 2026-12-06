# V2.01 cache-only colour-grouped superpixel feasibility

**G2 bounded met the prospective screen for CHROM on 3/3 recording sets and for POS on 2/3.** The 23 historical windows yielded 230 planned grouping predictions across the five weighting variants and two extractors. The three recordings are provisional development evidence under the Stage 14.1E exploratory nominal-zero clock. Physical synchronization and independent-subject validation remain unavailable.

## Primary comparison with T20 equal

| Recording | Method | G2 weight | Joint / planned | G2 / T20 resolved | Matched G2 / T20 MAE (BPM) | Matched within 5 G2 / T20 |
|---|---|---|---:|---:|---:|---:|
| original_recording | chrom | bounded | 3/3 | 3/3 | 14.24 / 23.09 | 1 / 0 |
| original_recording | chrom | equal | 3/3 | 3/3 | 8.17 / 23.09 | 1 / 0 |
| original_recording | pos | bounded | 3/3 | 3/3 | 27.09 / 19.76 | 1 / 0 |
| original_recording | pos | equal | 3/3 | 3/3 | 27.29 / 19.76 | 1 / 0 |
| recording_02 | chrom | bounded | 5/5 | 5/5 | 0.17 / 35.47 | 5 / 0 |
| recording_02 | chrom | equal | 5/5 | 5/5 | 9.70 / 35.47 | 4 / 0 |
| recording_02 | pos | bounded | 5/5 | 5/5 | 0.17 / 44.71 | 5 / 0 |
| recording_02 | pos | equal | 5/5 | 5/5 | 9.70 / 44.71 | 4 / 0 |
| subject_04_placeholder | chrom | bounded | 5/5 | 5/5 | 3.04 / 46.72 | 4 / 0 |
| subject_04_placeholder | chrom | equal | 5/5 | 5/5 | 20.96 / 46.72 | 1 / 0 |
| subject_04_placeholder | pos | bounded | 5/5 | 5/5 | 18.56 / 59.92 | 3 / 0 |
| subject_04_placeholder | pos | equal | 5/5 | 5/5 | 18.56 / 59.92 | 3 / 0 |

The screen requires lower matched MAE, more matched within-5 windows, and at least the same coverage on two of the three primary recording sets. The check is shown separately for POS and CHROM. G2 bounded improved CHROM and had higher POS MAE on the original recording. Both variants resolved 13/13 primary windows per method. G2 equal lowered primary matched MAE in 5/6 comparisons. G2 bounded lowered matched error in 4/4 secondary comparisons. Secondary grids share frames with primary grids. G2 equal and T20 equal share the pooling rule. The bounded-vs-equal comparison includes a weighting difference. T20 bounded is also tabulated from the sealed historical tracklet outputs.

## Primary native coverage and within-5 counts

| Recording | Method | Variant | Resolved / planned | Within 5 / resolved | Within 5 / planned | MAE (BPM) |
|---|---|---|---:|---:|---:|---:|
| original_recording | chrom | G0 single | 3/3 | 2/3 | 2/3 | 5.16 |
| original_recording | chrom | G1 bounded | 3/3 | 0/3 | 0/3 | 17.09 |
| original_recording | chrom | G1 equal | 3/3 | 0/3 | 0/3 | 17.09 |
| original_recording | chrom | G2 bounded | 3/3 | 1/3 | 1/3 | 14.24 |
| original_recording | chrom | G2 equal | 3/3 | 1/3 | 1/3 | 8.17 |
| original_recording | pos | G0 single | 3/3 | 2/3 | 2/3 | 4.24 |
| original_recording | pos | G1 bounded | 3/3 | 1/3 | 1/3 | 19.36 |
| original_recording | pos | G1 equal | 3/3 | 1/3 | 1/3 | 29.29 |
| original_recording | pos | G2 bounded | 3/3 | 1/3 | 1/3 | 27.09 |
| original_recording | pos | G2 equal | 3/3 | 1/3 | 1/3 | 27.29 |
| recording_02 | chrom | G0 single | 5/5 | 3/5 | 3/5 | 19.59 |
| recording_02 | chrom | G1 bounded | 5/5 | 3/5 | 3/5 | 16.24 |
| recording_02 | chrom | G1 equal | 5/5 | 3/5 | 3/5 | 16.24 |
| recording_02 | chrom | G2 bounded | 5/5 | 5/5 | 5/5 | 0.17 |
| recording_02 | chrom | G2 equal | 5/5 | 4/5 | 4/5 | 9.70 |
| recording_02 | pos | G0 single | 5/5 | 0/5 | 0/5 | 49.27 |
| recording_02 | pos | G1 bounded | 5/5 | 1/5 | 1/5 | 37.46 |
| recording_02 | pos | G1 equal | 5/5 | 0/5 | 0/5 | 41.06 |
| recording_02 | pos | G2 bounded | 5/5 | 5/5 | 5/5 | 0.17 |
| recording_02 | pos | G2 equal | 5/5 | 4/5 | 4/5 | 9.70 |
| subject_04_placeholder | chrom | G0 single | 5/5 | 1/5 | 1/5 | 21.48 |
| subject_04_placeholder | chrom | G1 bounded | 5/5 | 3/5 | 3/5 | 22.40 |
| subject_04_placeholder | chrom | G1 equal | 5/5 | 3/5 | 3/5 | 22.40 |
| subject_04_placeholder | chrom | G2 bounded | 5/5 | 4/5 | 4/5 | 3.04 |
| subject_04_placeholder | chrom | G2 equal | 5/5 | 1/5 | 1/5 | 20.96 |
| subject_04_placeholder | pos | G0 single | 5/5 | 1/5 | 1/5 | 34.32 |
| subject_04_placeholder | pos | G1 bounded | 5/5 | 4/5 | 4/5 | 6.76 |
| subject_04_placeholder | pos | G1 equal | 5/5 | 4/5 | 4/5 | 6.76 |
| subject_04_placeholder | pos | G2 bounded | 5/5 | 3/5 | 3/5 | 18.56 |
| subject_04_placeholder | pos | G2 equal | 5/5 | 3/5 | 3/5 | 18.56 |

## Matched G2 bounded comparisons with V1 and G0

| Recording | Method | Control | Joint / planned | G2-only / control-only resolved | Δ matched MAE (BPM) |
|---|---|---|---:|---:|---:|
| original_recording | chrom | G0 | 3/3 | 0 / 0 | 9.08 |
| original_recording | chrom | V1 | 1/3 | 2 / 0 | -38.75 |
| original_recording | pos | G0 | 3/3 | 0 / 0 | 22.85 |
| original_recording | pos | V1 | 2/3 | 1 / 0 | 32.05 |
| recording_02 | chrom | G0 | 5/5 | 0 / 0 | -19.42 |
| recording_02 | chrom | V1 | 4/5 | 1 / 0 | -28.90 |
| recording_02 | pos | G0 | 5/5 | 0 / 0 | -49.10 |
| recording_02 | pos | V1 | 0/5 | 5 / 0 | — |
| subject_04_placeholder | chrom | G0 | 5/5 | 0 / 0 | -18.44 |
| subject_04_placeholder | chrom | V1 | 1/5 | 4 / 0 | -50.58 |
| subject_04_placeholder | pos | G0 | 5/5 | 0 / 0 | -15.76 |
| subject_04_placeholder | pos | V1 | 0/5 | 5 / 0 | — |

Negative paired MAE differences favor G2. Coverage-only counts distinguish changes in resolution from changes in error over common windows. The metric tables retain both grids, both methods, every variant and the five frozen reference targets. The spectral-agreement and beat sensitivities use the same contact wave. Reported HR retains its archived encoding.

## Candidate availability and support

| Recording | Method | G2 bounded candidate top 1 / top 3 windows | Candidate top 3, final outside 5 or abstained | Final within 5 |
|---|---|---:|---:|---:|
| original_recording | chrom | 1/3 of 3 | 2 | 1/3 |
| original_recording | pos | 1/3 of 3 | 2 | 1/3 |
| recording_02 | chrom | 5/5 of 5 | 0 | 5/5 |
| recording_02 | pos | 5/5 of 5 | 0 | 5/5 |
| subject_04_placeholder | chrom | 4/5 of 5 | 1 | 4/5 |
| subject_04_placeholder | pos | 4/4 of 5 | 1 | 3/5 |

Candidate proximity and oracle error require the evaluation target and are nondeployable. Windows with available near-target group peaks and poor pooled results motivate testing discrimination or aggregation in a separately approved study. The [candidate diagnostics](candidate_diagnostics.csv) record concentration. [Candidate stability](candidate_stability.csv) gives adjacent-window peak jumps. [Support](group_support_summary.csv) includes effective area, Kish counts, gaps and jump sizes.

| Recording | Frames | Groups | Calibration frames | G1 supported group-frames | G2 supported group-frames |
|---|---:|---:|---:|---:|---:|
| original_recording | 1368 | 8 | 60 | 10782/10944 | 10942/10944 |
| recording_02 | 2050 | 8 | 60 | 16400/16400 | 16400/16400 |
| subject_04_placeholder | 2016 | 8 | 60 | 15420/16128 | 16128/16128 |

## Method and integrity

The fixed prototypes use the first two native seconds and those calibration frames also contribute to prediction. Grouping uses the full cached V1 SLIC partitions and downstream rules independent of tracking IDs. Timings measure cache processing. The design takes inspiration from Wang et al.’s intensity-normalized patch colours. It uses fixed Lloyd prototypes and area-weighted raw RGB, whereas FVP uses per-frame SVD masks and spatial statistics. [Full video pulse extraction](https://doi.org/10.1364/BOE.9.003898)

T20 requires complete RGB within each anchor, followed by an 80% shared contiguous POS/CHROM interior and historical edge trimming. Native FFT spacing was 2.997–3.079 BPM over supported candidates. The common interpolation grid is 0.6 BPM and adds no true resolution. Group traces are plotted individually. Aggregate spectra produce only rates.

Synthetic pulse-free cases returned 0/30 false resolved rates. [Synthetic stress results](synthetic_results.md) · [Regression log](regression_results.txt)

Prediction plus setup and tests took 150.0 s. Evaluation and plot export took 7.2 s. Prediction read only the explicit historical cache and metadata allowlist. Digests for the selected prior RGB, clock and label caches and the selected legacy rate artifacts matched before and after their respective phase. Raw recordings and reference streams were outside the run. Before the guarded run, schema inspection displayed the archived target CSV header and field names of the Stage 12B face prediction JSON. The run consumed those values only after the V2.01 prediction seal.

The first evaluation stopped at a Git text digest mismatch. The manifest, policy and target table matched the archive after CRLF normalization. The evaluator now checks exact archive content after that normalization and receipts the local bytes separately. Evaluation reused the original seal. The evaluation receipt records both evaluator code digests.

Run from the project directory with an unused output name. Both commands used the existing CUDA Python environment for its SciPy and Matplotlib packages. Computation was CPU-only.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
..\.venv-cuda\Scripts\python.exe -B v2_01.py predict --output outputs/v2_01_colour_grouping
..\.venv-cuda\Scripts\python.exe -B v2_01.py evaluate --output outputs/v2_01_colour_grouping
```

[Prediction freeze](prediction_freeze.json) · [Prediction access receipt](prediction_access_receipt.json) · [Evaluation receipt](evaluation_receipt.json) · [Method settings](frozen_config.json) · [Native metrics](metrics.csv) · [Matched metrics](matched_metrics.csv) · [Primary comparison plot](plots/primary_comparison.png) · [Prototype swatches](plots/group_colours.png)

Participant overlays use cached frame PNGs matched to native pixel, label and weight receipts. They are retained locally. No branch is promoted.

The separate archive audit matched 224/224 artifact entries across the Stage 13.6 and 14.1B prediction seals and the Stage 12B and 14.1B extraction checkpoints. [Historical integrity receipt](historical_integrity.json)
