# Stage 9 — Heart-rate estimation from frozen POS and CHROM fused signals

## Objective and scope
Implement only Stage 9 of the existing face-independent temporal-superpixel rPPG project. Estimate candidate heart rates from the already generated Stage 8 fused waveforms, independently for POS and CHROM. This is an exploratory, reference-free estimation stage, not physiological validation. Do not open, hash, parse, plot, or use `ground_truth.txt` or reference-derived values; accuracy evaluation is Stage 10. Do not change Stage 5–8 algorithms, thresholds, selection decisions, polarity, weights, or window anchors. Do not decode video, rerun SLIC/optical flow/tracking, extract RGB, or repeat fusion. No GPU acceleration is needed for this small numerical workload.

Use the existing project at `C:/CODING/rppg_btp/Temporal_Superpixel_rPPG` and `.venv-cuda/Scripts/python.exe` (resolve relative to project root as needed). Reuse NumPy, SciPy, Matplotlib and existing project helpers. Do not install or upgrade dependencies unless a genuine blocker is documented. Inspect the actual workspace and persisted schemas before coding. Preserve all existing artifacts; use a fresh `outputs/stage9/` or a new non-overwriting run folder.

## Frozen inputs and expected handoff
Read the actual Stage 8 `fused_window_signals.csv.gz`, `fused_timeline.csv`, `stage8_summary.json`, `stage8_config.json` and relevant frozen window-level decisions/diagnostics. Resolve actual filenames through the manifest; do not guess schemas or copy numbers from this specification as measurements. Use Stage 8 authoritative per-window primary waveforms for estimation, not the stitched visualization timeline. Use saved uniform and unaligned diagnostics only as separately labeled optional comparisons if available. Verify source hashes before and after, exact keys and times, sample counts, finite valid observations, unique frame indices, and consistent valid/expected counts. Keep the existing reference access guard; do not traverse prior metadata fields containing physiological reference statistics.

The supplied Stage 8 report describes 1,368 video frames at 29.609362 FPS, 12 window/method/population decisions and 7,108 window sample rows. Confirm these against saved outputs. Expected primary availability (not a target to force):

| Window | POS native | POS paired | CHROM native | CHROM paired |
|---|---|---|---|---|
| [0,20) s | 593 valid samples | unavailable | unavailable | unavailable |
| [10,30) s | rejected | rejected | rejected | rejected |
| [20,40) s | 592 valid samples | 592 valid samples | 592 valid samples | 592 valid samples |

CHROM's first window lacks the initial Hann-weighted sample; no filling, extrapolation or anchor change is allowed. Later rejected windows reflect Stage 7 abstention. Native and paired entries can contain identical waveforms; do not count them as independent experiments. Only [20,40) is expected to be a common valid comparison. Preserve incomplete trailing-video coverage separately from selection rejection.

## Implementation
1. Implement a small modular `src/heart_rate.py` and `stage9.py` CLI; inspect existing naming conventions. Add `tests/test_heart_rate.py`, README usage and a frozen configuration JSON. Keep Stage 8 outputs untouched.
2. Validate each primary window. Require all expected samples, correct absolute frame membership, strictly increasing consecutive indices, finite samples, and agreement of decoder/nominal clocks using existing Stage 6/8 semantics. Use the verified video FPS rather than assuming 30. If a window is not valid, retain its reason and blank numeric estimates. A constant or numerically degenerate waveform must not yield a peak.
3. Use the same spectral estimator as Stage 6/8 where possible: linear detrend, periodic Hann window, one-sided periodogram PSD density, NFFT=N, frequency bins based on actual FPS. Use the shared predeclared 0.7–3.5 Hz search band (42–210 BPM); do not narrow it using this subject's reference or retrospective probe results. No extra filtering or smoothing for the primary path. Use the strongest in-band interior local peak with explicit edge, no-peak, tie/ambiguity, and low-power handling. Reuse existing power floors and ambiguity definitions if applicable and document them. Never choose a peak because it agrees with another method or a visually identified skin region.
4. For each valid/resolved window, output dominant bin frequency in Hz and BPM = 60 × frequency. The native bin spacing is FPS/N, approximately 0.05 Hz or 3 BPM. Report this resolution; it is not an error bound or confidence interval. If optional parabolic interpolation of the log PSD around a valid interior peak is added, export it separately as a diagnostic, with guarded finite nonzero curvature and bounded sub-bin offset. Do not claim extra accuracy from interpolation or zero padding. Keep the un-interpolated bin result primary.
5. Record peak power, concentration, reference-free spectral SNR proxy, competing peaks, harmonic ambiguity, periodicity if available, selected and retained IDs, inherited fusion diagnostics and exact window bounds. Reuse the Stage 6 harmonic-ambiguity criterion where possible. Distinguish numeric candidate availability from physiological confidence. For a resolved but harmonically ambiguous peak, export the candidate with a low-confidence/ambiguity flag, not a silently corrected fundamental. Do not invent a new physiological gate or override frozen abstentions. If there is no resolvable peak, report no estimate. Report disagreement between methods without resolving it by averaging or choosing whichever looks plausible.
6. Primary heart-rate result table must include all 12 original decisions, with explicit statuses (valid estimate, unresolved spectrum, algorithmically unavailable, selection rejected, fusion rejected as applicable), and source/method/population/window keys. Include expected and valid samples, decoder and nominal timestamps, resolution, peak Hz/BPM, confidence flags and Stage 8 provenance. Blank missing results, never zero BPM. Include one paired comparison row per planned common window, with absolute BPM difference only when both estimates are available. Report number of planned/eligible/resolved/common windows and coverage denominators. Do not average missing windows, infer estimates for rejected windows or treat touching/overlapping windows as independent subjects. Optional native aggregate BPM is descriptive only and must state how many windows it represents; no accuracy statistics yet.
7. Diagnostic plots: fused waveform with exact times and missing spans; per-valid-window PSD with 0.7–3.5 Hz search band, marked dominant peak and competing peaks if present; POS/CHROM window-level candidate BPM plot at window centers with gaps for missing data; comparison of quality-weighted versus uniform averaging only if already saved, and separately labeled. Do not draw connecting lines across rejected windows or invent a continuous instantaneous HR curve. Do not compare waveform amplitude across POS and CHROM as a physiological quantity. Avoid decoding original images; the earlier CHROM apparent background association and POS possible skin association are qualitative post-hoc concerns only. Keep numeric results frozen and do not alter predictions based on them.

## Tests and verification
- Synthetic sinusoids with known frequencies at the actual FPS (including bin-aligned and off-bin examples); verify FFT frequency/BPM conversion and expected resolution.
- Constant, near-zero, nonfinite, missing, duplicate, out-of-order and inconsistent timestamp cases; explicit abstention propagation and no interpolation across gaps.
- Competing/harmonic peaks and band-edge/no-local-peak cases; verify ambiguity flags and deterministic handling.
- Native/paired duplication and common-window intersection; test that unavailable windows are retained but excluded from BPM differences.
- Verify periodogram consistency with existing Stage 6/8 helper and direct independent recomputation of at least one actual valid waveform from the persisted Stage 8 table. Confirm that primary predictions are independent of any optional diagnostic comparisons.
- Run all regression tests, the actual Stage 9 CLI and independent persisted-output reload. Check keys, timestamps, counts, missing fields, formulas, hashes and unchanged input artifacts. Log exact executed commands and measured runtimes. Do not invent results. If actual saved schemas differ, adapt the reader while retaining the above semantics and report the difference.

## Required outputs
Use a new output directory and include at least:
- `heart_rate_windows.csv`: all original decisions and candidate estimates/statuses.
- `heart_rate_paired_comparison.csv`: common planned windows, availability and differences where defined.
- `heart_rate_summary.json`: measured counts, coverage, actual FPS, configuration, timings, input/output hash manifest, limitations.
- `stage9_config.json`: frozen algorithm settings.
- `plots/`: waveform/PSD/window BPM and any optional saved fusion comparator figures.
- `test_results.txt`: actual regression and smoke logs.
- `stage9_verification_report.md`: table of actual POS and CHROM BPM by window, status and confidence flags, peak resolution, availability/coverage, disagreement, tests, runtime, commands, generated files, any implementation deviations and unresolved issues.

Suggested PowerShell commands from project root (adjust CLI paths after implementing, and preserve earlier runs):

```powershell
..\.venv-cuda\Scripts\python.exe -m unittest discover -s tests -v
..\.venv-cuda\Scripts\python.exe stage9.py --help
..\.venv-cuda\Scripts\python.exe stage9.py
```

## Stop condition
Stage 9 is successful if candidate estimates and abstentions are reproducibly computed from frozen Stage 8 signals and tests pass, even if estimates disagree or look implausible. Do not claim medical validity, tracking accuracy, or POS/CHROM superiority. Stage 8's apparently background-derived CHROM selection and unresolved tracking quality remain risks. Ground-truth synchronization (duplicate and irregular timestamps, clock mismatch) must be addressed separately at Stage 10, with coverage-aware comparisons and no retrospective tuning on this video. Only one expected common valid window means any later method comparison will be preliminary. Do not implement Stage 10, facial baselines, new tracking, or robustness testing. Finish with the verification report and stop.
