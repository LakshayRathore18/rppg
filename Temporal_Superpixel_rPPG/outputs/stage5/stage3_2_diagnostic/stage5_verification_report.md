# Stage 5 matched short-clip diagnostics

Saved prefix and motion series, grouped by segment, run, and RGB stream. The plots compare full and eligible supported RGB candidates at mutually valid times. See [the summary](stage5_summary.json) for native and joint coverage, initial-overlap probe IDs, and paired counts. Both 150-frame segments are too short for the planned 20-second comparison.

```powershell
..\.venv-cuda\Scripts\python.exe stage5.py --stage32 outputs/stage3_2/validation_20261203 --stage32-only --output outputs/stage5/stage3_2_diagnostic
```
