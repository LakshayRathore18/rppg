# Research workspace instructions

This repository studies contactless pulse estimation from temporally tracked superpixels. Start with [PROJECT_CONTEXT.md](PROJECT_CONTEXT.md), [LATEST_RESULTS.md](LATEST_RESULTS.md), and [CURRENT_TASK.md](CURRENT_TASK.md). Read the stage prompt and corresponding verification report before changing a stage.

## Approval and roles

- ChatGPT handles literature review, research questions, methodology, experiment plans, and interpretation. Codex handles implementation, tests, approved runs, and reporting.
- Get explicit approval before implementing or launching a new research experiment. Follow-up experiments, full-video runs, dataset acquisition, and new recording access each require the applicable approval.
- Keep the historical archive on `main` and develop on `experiment/colour-grouping`. Preserve completed work, preserve checkpoint tags, and use ordinary Git commits. Keep the repository private and verify visibility before uploading research artifacts.

## Data and experimental constraints

- Preserve input recordings, original reference files, prior outputs, and saved checkpoints. Use a fresh run directory and capture input, configuration, and output provenance. Resume only when checkpoint identity and completion checks pass.
- Keep `recording_03` and `recording_04` held out. Use the supplementary development pilot only within its existing authorization. Dataset intake and reuse should follow [DATASET_MANIFEST.md](DATASET_MANIFEST.md).
- Freeze extraction, candidate selection, and predictions before opening reference measurements for evaluation. Ground truth is evaluation-only. Avoid tuning thresholds, chosen windows, or time alignment against observed errors.
- Distinguish engineering verification, conditional development evidence, strict evaluation, and independent-subject validation. Keep windows with missing predictions or references in planned denominators. Report both native coverage and exact matched comparisons, including grid and overlap caveats.
- Track participant-image permissions. Keep original videos, raw physiological files, raw datasets, large caches, binaries, local environments, temporary files, and credentials local. Review any images, metrics, logs, and reports before staging. See [ARTIFACT_MANIFEST.md](ARTIFACT_MANIFEST.md).

## After an approved experiment

1. Run relevant verification tests and retain the commands, configuration, failures, integrity checks, and reproducible results.
2. Update [LATEST_RESULTS.md](LATEST_RESULTS.md) and [CURRENT_TASK.md](CURRENT_TASK.md). Append the outcome to [RESEARCH_LOG.md](RESEARCH_LOG.md) and add useful visuals to [VISUAL_INDEX.md](VISUAL_INDEX.md).
3. Include useful new reports, compact metrics, plots, and approved images. Audit the staged files and sizes, then commit and push to the experimental branch.
4. Stop for review before starting another experiment.
