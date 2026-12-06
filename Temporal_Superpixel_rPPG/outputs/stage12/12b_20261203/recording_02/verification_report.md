# Stage 12B pilot verification · recording_02

Processed all **2,050** frames at 29.919890 FPS and 640×480 through the frozen CPU SLIC/Farneback tracker. The face Haar worker shared the decoded bytes and produced a separate baseline RGB cache. Each cache was used by both POS and CHROM.

## Inventory and synchronization

The three supplied pairs have distinct file hashes relative to one another and the development inputs. Exact file hashes cannot establish subject independence or exclude overlap after re-encoding. Original dataset, subject IDs, session labels and acquisition synchronization remain unknown.

The supplied three-row layout is compatible with the project reference loader. Dataset documentation describes PPG waveform and HR collection, while the origin of these specific files remains undocumented. [UBFC-RPPG dataset documentation](https://sites.google.com/view/ybenezeth/ubfcrppg)

The supplied reference spans 0.000–68.501 s. The sequential decoder clock ends at 68.4828721 s. The primary validation policy treats synchronization as unavailable. The separate conditional comparison assumes the supplied pair shares nominal zero and integrates reported HR with the unchanged Stage 10 rule. Both clocks were checked before applying that assumption. Predictions and configuration were frozen and hashed before evaluating reference values.

Reference inspection after freeze found nonfinite values by channel of {'ppg': 0, 'heart_rate': 0, 'timestamps': 0}. There were 0 duplicate reference timestamps.

## Native predictions and conditional error

Evaluation policy shown is **conditional nominal zero unverified**. Window coverage uses resolved predictions out of complete planned windows. Sample coverage measures usable waveform samples. The strict synchronization results are available in the same tables under a separate policy.

| Grid | Pipeline | Planned | Resolved | Rejected or unavailable | Evaluable | Window coverage | Sample coverage | MAE | RMSE | Bias |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| primary | SP POS | 5 | 0 | 5 | 0 | 0% | 0.0% | — | — | — |
| primary | SP CHROM | 5 | 4 | 1 | 4 | 80% | 80.0% | 30.205 | 30.722 | -30.205 |
| primary | Face POS | 5 | 5 | 0 | 5 | 100% | 100.0% | 1.394 | 1.637 | -0.995 |
| primary | Face CHROM | 5 | 4 | 1 | 4 | 80% | 100.0% | 1.445 | 1.730 | -0.945 |
| secondary | SP POS | 5 | 0 | 5 | 0 | 0% | 0.0% | — | — | — |
| secondary | SP CHROM | 5 | 4 | 1 | 4 | 80% | 80.0% | 38.157 | 38.188 | -38.157 |
| secondary | Face POS | 5 | 5 | 0 | 5 | 100% | 100.0% | 1.303 | 1.565 | -0.935 |
| secondary | Face CHROM | 5 | 5 | 0 | 5 | 100% | 100.0% | 1.303 | 1.565 | -0.935 |

Errors are in BPM. Bias is prediction minus reference.

### Exact matched comparisons

| Grid | Comparison | Matched / planned | Matched MAE (BPM) |
|---|---|---:|---|
| primary | roi vs superpixel pos | 0 / 5 | — |
| primary | roi vs superpixel chrom | 4 / 5 | Face CHROM 1.445, SP CHROM 30.205 |
| primary | roi pos vs chrom | 4 / 5 | Face POS 1.445, Face CHROM 1.445 |
| primary | superpixel pos vs chrom | 0 / 5 | — |
| primary | all four | 0 / 5 | — |
| secondary | roi vs superpixel pos | 0 / 5 | — |
| secondary | roi vs superpixel chrom | 4 / 5 | Face CHROM 1.398, SP CHROM 38.157 |
| secondary | roi pos vs chrom | 5 / 5 | Face POS 1.303, Face CHROM 1.303 |
| secondary | superpixel pos vs chrom | 0 / 5 | — |
| secondary | all four | 0 / 5 | — |

### Abstentions and excluded windows

- primary / SP POS · selection_rejected (5)
- primary / SP CHROM · algorithmically_unavailable (1), valid_estimate (4)
- primary / Face POS · valid_estimate (5)
- primary / Face CHROM · algorithmically_unavailable (1), valid_estimate (4)
- secondary / SP POS · selection_rejected (5)
- secondary / SP CHROM · valid_estimate (4), fusion_rejected (1)
- secondary / Face POS · valid_estimate (5)
- secondary / Face CHROM · valid_estimate (5)

- Primary planned 5 complete windows. Exclusions were [50,70) incomplete_timeline, [60,80) incomplete_timeline.
- Secondary planned 5 complete windows. Exclusions were [51,71) incomplete_timeline, [61,81) incomplete_timeline.

## Tracking, selection and ROI

Observed 302,642 superpixels across frames and 7,470 distinct persistent IDs. Tracking recorded 7,325 births, 7,322 retirements, 3,429 single-frame IDs, and 0 IDs with internal gaps. Interframe retention was 97.6%.
Median lifetime was 2.0 frames (p05–p95 1.0–62.0). Median inherited confidence was 0.856 (p05–p95 0.538–0.941). Haar ROI coverage was 2050/2050 frames. ROI status counts were {'valid': 2050}.

| Grid | Window (s) | Pipeline | Eligible | Selected | Frequency span (Hz) | Retained | Fusion |
|---|---|---|---:|---:|---:|---:|---|
| primary | [0,20) | SP POS | 101 | 0 | — | 0 | selection_rejected |
| primary | [0,20) | SP CHROM | 0 | 0 | — | 0 | algorithmically_unavailable |
| primary | [10,30) | SP POS | 104 | 0 | — | 0 | selection_rejected |
| primary | [10,30) | SP CHROM | 104 | 9 | 0.100 | 7 | valid |
| primary | [20,40) | SP POS | 101 | 0 | — | 0 | selection_rejected |
| primary | [20,40) | SP CHROM | 101 | 8 | 0.100 | 4 | valid |
| primary | [30,50) | SP POS | 106 | 0 | — | 0 | selection_rejected |
| primary | [30,50) | SP CHROM | 106 | 4 | 0.100 | 2 | valid |
| primary | [40,60) | SP POS | 106 | 0 | — | 0 | selection_rejected |
| primary | [40,60) | SP CHROM | 106 | 6 | 0.150 | 2 | valid |
| secondary | [1,21) | SP POS | 101 | 0 | — | 0 | selection_rejected |
| secondary | [1,21) | SP CHROM | 101 | 17 | 0.200 | 11 | valid |
| secondary | [11,31) | SP POS | 103 | 0 | — | 0 | selection_rejected |
| secondary | [11,31) | SP CHROM | 103 | 11 | 0.100 | 9 | valid |
| secondary | [21,41) | SP POS | 101 | 0 | — | 0 | selection_rejected |
| secondary | [21,41) | SP CHROM | 101 | 9 | 0.100 | 3 | valid |
| secondary | [31,51) | SP POS | 108 | 0 | — | 0 | selection_rejected |
| secondary | [31,51) | SP CHROM | 108 | 8 | 0.100 | 3 | valid |
| secondary | [41,61) | SP POS | 106 | 0 | — | 0 | selection_rejected |
| secondary | [41,61) | SP CHROM | 105 | 4 | 0.150 | 1 | rejected |

The midpoint overlays use exact decoded pixels and matching map IDs. 9 overlays had both selected pixels and a valid conventional ROI.
Selected pixel overlap with the conventional crop ranged from 0.0% to 0.0% across those overlays (median 0.0%).
Selection outside that crop may include the subject or background. The images show the spatial evidence alongside abstentions.

## Runtime, storage and regression

Extraction took 55.7 min. Downstream prediction took 53.0 s, and evaluation and diagnostic plots took 5.1 s before final export. The run stored 115.0 MiB before the final report and summary. The existing extraction timer measures CPU tracking and Stage 4 RGB together.
The regression suite ran 138 tests with exit code 0.

| Prepared recording | Frames | Estimated extraction min | Estimated extraction MiB |
|---|---:|---:|---:|
| recording_03 | 1448 | 39.3 | 62.2 |
| recording_04 | 2023 | 55.0 | 86.9 |

Estimates scale measured extraction linearly by frame count and exclude downstream analysis.

## Interpretation and next runs

The pilot describes one additional supplied recording. Subject independence and physiological generalization remain unverified. Recordings 03 and 04 are inventory-only. Their raw HR and PPG values remain sealed pending their own prediction freezes. Their timestamp gaps can affect reference support.

Confirm original acquisition IDs, pair provenance, access permissions, and synchronization before treating these recordings as independent physiological validation. The development comparison is descriptive and keeps its original window denominators.

Run each command from the project directory following approval for that recording.

    & 'C:\CODING\rppg_btp\.venv-cuda\Scripts\python.exe' '-B' 'stage12b.py' '--batch' '12b_20261203' '--recording' 'recording_03' '--approval' '12B'
    & 'C:\CODING\rppg_btp\.venv-cuda\Scripts\python.exe' '-B' 'stage12b.py' '--batch' '12b_20261203' '--recording' 'recording_04' '--approval' '12B'

Resume from a verified completed stage by adding --resume to the relevant command.

[Inventory](../dataset_inventory.csv) · [Predictions and freeze](prediction_01/prediction_freeze.json) · [Native metrics](evaluation_01/robustness_metrics.csv) · [Matched windows](evaluation_01/matched_comparisons.csv) · [Reference timing](evaluation_01/reference_timing_diagnostics.json) · [Runtime](evaluation_01/runtime.csv) · [Tests](evaluation_01/test_results.txt)

[HR, MAE, RMSE and coverage](evaluation_01/plots/hr_error_coverage.png) · [Primary waveforms and spectra](evaluation_01/plots/waveforms_spectra_primary.png) · [Secondary waveforms and spectra](evaluation_01/plots/waveforms_spectra_secondary.png) · [Development recording comparison](evaluation_01/plots/development_descriptive.png) · [Tracking map](extraction_01/clean_0000.png) · [Exact overlay index](evaluation_01/plots/selected_region_overlays/review.csv) · [Detector review](evaluation_01/plots/roi_review/detector_review.csv)
