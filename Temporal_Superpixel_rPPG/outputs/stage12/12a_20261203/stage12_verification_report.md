# Stage 12 verification report

Stage 12A status is **passed**. The regression runner executed 134 tests with exit code 0.

## Inventory and protocol

The local search found 1 video input(s). Physical synchronization and subject provenance for the development recording are unverified. Its Stage 10 Assumption A uses nominal zero origin and the exact time-weighted mean reported HR. The reference file was hashed without parsing physiological values.

Both grids use complete 20 s half-open windows at a 10 s stride with exact decoder/nominal membership. The primary grid starts at zero and the preregistered secondary grid at 1 s. Stage 12 retains the CHROM zero Hann endpoint. The CPU Stage 3 algorithm uses the historical 12 threads. The Stage 11 CPU Haar worker supplies baseline RGB only.

Descriptive development MAE was 8.997 BPM (3/3) for face ROI POS, 6.747 (2/3) for face ROI CHROM, 7.496 (2/3) for superpixel POS, and 37.500 (1/3) for superpixel CHROM. Matched POS MAE was 9.005 vs 7.496 BPM across two windows. The all-four intersection was [20,40), with absolute errors of 1.512, 1.512, 1.489 and 37.500 BPM respectively.

## Engineering smoke

- clean processed 30 frames in 27.90 s. ROI status counts were {'valid': 30}. Connected labels and byte transport passed.
- translation processed 30 frames in 26.56 s. ROI status counts were {'valid': 30}. Connected labels and byte transport passed.

The 30-frame clips cannot support 48-sample POS/CHROM extraction or 20 s HR windows. Synthetic downstream tests exercise the numerical pipeline separately.

## Stage 12B and 12C status

Stage 12B is blocked pending documented independent data and approval for one pilot. Collect multiple pseudonymous subject/session IDs, matched video and contact pulse or reported HR, acquisition timing, access permissions, and prospectively documented still, motion, illumination or occlusion conditions. Raw PPG alone requires an approved reference construction before evaluation.

Stage 12C awaits approval for one clean/translation pair. Both conditions use identical 650-frame context, including the preregistered [1,21) window where candidate support permits. Synthetic variants share one source and cannot establish independent generalization.

The 650-frame clean/translation pair extrapolates to 19.7 minutes and 112.1 MiB before downstream analysis.

## Commands

Run from the project directory after the relevant approval. The pilot requires a local recording manifest as documented in the README.

    & 'C:\CODING\rppg_btp\.venv-cuda\Scripts\python.exe' '-B' 'stage12.py' 'prepare' '--run-id' '12a_20261203'
    & 'C:\CODING\rppg_btp\.venv-cuda\Scripts\python.exe' '-B' 'stage12.py' 'pilot' '--run-id' '12b_first_pilot' '--protocol-run' '12a_20261203' '--recording-config' '<documented-recording.json>' '--approval' '12B'
    & 'C:\CODING\rppg_btp\.venv-cuda\Scripts\python.exe' '-B' 'stage12.py' 'stress' '--run-id' '12c_translation_pair' '--protocol-run' '12a_20261203' '--approval' '12C'

[Inventory](recording_inventory.csv) · [Protocol](stage12_protocol.json) · [Configuration](stage12_config.json) · [Prior hashes](prior_artifacts_manifest.json) · [Summary](stage12_summary.json) · [Tests](test_results.txt) · [Smoke](smoke_results.json) · [Budget](runtime_budget.csv) · [Planned runs](planned_runs.csv)
