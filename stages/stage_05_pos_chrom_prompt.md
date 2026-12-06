# Stage 5 — Parallel POS and CHROM candidate signal extraction (diagnostic)

## Objective and scope
Implement ONLY Stage 5 in the existing `C:/CODING/rppg_btp/Temporal_Superpixel_rPPG` project. Convert saved per-superpixel RGB traces into separate candidate rPPG waveforms using POS and CHROM. The goal is to establish that both algorithms work and investigate candidate signal behavior, NOT to claim physiological accuracy or solve tracking stability. Do not run optical flow, SLIC, tracking, video decoding or Stage 4 again. Do not open ground_truth.txt, reference waveform/HR fields, or use the known reference HR for any choices. No facial detection, skin thresholds, landmarks, pretrained models, dynamic physiological selection, fusion, heart-rate estimation or accuracy evaluation in this stage.

## Existing inputs and limitations
- Primary input: `outputs/stage4/rgb_observations.csv.gz`, loaded with `src.rgb_extraction.iter_rgb_observations`. Inspect `stage4_summary.json` only for extraction schema/provenance fields. Use explicit `mean_r`, `mean_g`, `mean_b`, `frame_index`, `persistent_id`, decoder/nominal seconds and validity metadata. Existing Stage 4 contains 204,781 observations, 12,270 IDs, 1,368 frames, 29.609362 FPS, and 46.1678303 s first-to-last span. Do not hardcode these counts instead of verifying them.
- Existing full-video Stage 4 traces are from the original CPU Stage 3 maps, not the short CUDA repair experiment. Many tracks are short; full-region RGB includes changing pixel support and has no per-pixel support mask. Preserve this limitation.
- Optional secondary diagnostic: reuse the already saved Stage 3.2 matched 150-frame SLIC and repaired run tables in `outputs/stage3_2/validation_20261203`. Inspect actual paths and schemas, use existing full-region RGB and eligible supported RGB separately, preserve source absolute frame indices and segment identity. Do not reconstruct missing support or mix segments/track IDs across runs. If tables cannot be located or parsed, explicitly report this and continue with Stage 4. Five-second clips are NOT adequate for the planned 20-second evaluation. Do not start a longer tracking run.
- Stage 3.2 repair decreased abrupt changes but increased spatial-only births and did not prevent gradual drift. Every-frame SLIC remains provisional default. Neither method has established tissue correspondence or physiological accuracy.

## Implementation
Use the existing `.venv-cuda/Scripts/python.exe` environment. NumPy and SciPy CPU operations are appropriate for these small 1D traces. Check SciPy availability; if missing, install a compatible version in that environment and record the dependency/version, without replacing CUDA OpenCV or disturbing the original environment. No GPU dependency or video processing is necessary. Reuse existing project conventions. Suggested files: `stage5.py`, `src/pos.py`, `src/chrom.py`, `src/candidate_signals.py`, `tests/test_candidate_signals.py`. Provide CLI help, configurable output directory, input source and window/filter parameters, and document commands. Never overwrite existing results. Write to `outputs/stage5/` or an explicitly new subdirectory.

### 1. Shared trace preparation
- Read the long table once; check unique (frame,ID) keys, timestamp order, finite RGB, valid observations, channel order, valid intensity range, and measured sampling rate. Use float64. Preserve original data and metadata unchanged.
- Group by ID and by consecutive valid observations. Break on missing/invalid samples, index gaps, and unsupported observations in the optional supported stream; do not fill gaps, join IDs or concatenate disjoint runs. Save reason codes for unusable windows and samples. Birth observations may be valid spatial RGB, but missing correspondence scores are not perfect confidence; keep them distinguishable.
- Check that video times are sufficiently uniform for discrete-time algorithms; report nominal-like timing and use verified video FPS/indices, not the reference sample rate. If a stream is materially irregular, flag it instead of silently assuming uniform sampling. No interpolation for this dataset unless explicitly documented and separately approved.
- Default internal processing window 1.6 s (ceil(1.6*FPS) = 48 samples at this video's FPS). Distinguish window sample count from elapsed first-to-last span (47/FPS about 1.587 s). Report eligibility using exact implementation sample counts, separately from elapsed-duration diagnostics. Keep short tracks in accounting even if no complete window is possible.
- Normalize each RGB channel within each complete window by its temporal mean, guarding near-zero means. Track invalidity explicitly; no zero-filling of unknown pulse estimates or arbitrary epsilon-amplified flat signals. Use a documented numerical tolerance for degenerate projected signals.

### 2. POS (primary)
Reference: Wang et al., Algorithmic Principles of Remote PPG (2017), https://doi.org/10.1109/TBME.2016.2609282 .
For each complete local window, using mean-normalized channels R,G,B:
```
S1 = G - B
S2 = -2*R + G + B
alpha = std(S1) / std(S2)
h = S1 + alpha*S2
h = h - mean(h)
```
Use one-frame stride and the published overlap-add convention. Record exact window rounding, std convention, handling of degenerate windows, and contribution counts per sample. If using overlap-count normalization, distinguish this variant from the canonical summed output and preserve canonical output or document both. Do not silently switch to a different projection or sign. Save the candidate before any optional common postfilter. Do not interpret all candidate waveforms as true pulses.

### 3. CHROM (comparison)
Reference: de Haan & Jeanne, Robust Pulse Rate From Chrominance-Based rPPG (2013), https://doi.org/10.1109/TBME.2013.2266196 . Implementation reference: https://github.com/ubicomplab/rPPG-Toolbox/blob/main/unsupervised_methods/methods/CHROME_DEHAAN.py .
For each complete 1.6 s local window, using the same normalized RGB:
```
X = 3*R - 2*G
Y = 1.5*R + G - 1.5*B
Xf = bandpass(X)
Yf = bandpass(Y)
alpha = std(Xf) / std(Yf)
h = Xf - alpha*Yf
```
Use a documented zero-phase bandpass implementation (initial configurable 0.7–3.5 Hz, not tuned to this subject), filter X and Y before computing alpha, then Hann-windowed overlap-add with 50% overlap. Verify filter padding is feasible at the actual window length, handle failure explicitly, and document filter order and endpoints. Save candidate and reconstruction weights/counts. Treat zero Hann-weight edges as unavailable, not measured zero. A different published filter choice is acceptable if disclosed; don't label an adaptation as exact reproduction. Do not add padding outside a valid run. Document tail handling and compare only mutually valid samples in paired diagnostics.

### 4. Common diagnostics and fair comparison
- Keep native POS and CHROM processing differences, including CHROM's intrinsic filter. Optional identical post-filtered diagnostic signals may be saved separately, but do not overwrite native signals or imply the two algorithms are mathematically identical.
- Use the same input samples and eligibility policy, timestamps, RGB ordering and predefined parameter policy. Report method-specific usable samples and intersection coverage; do not select only flattering results. Do not choose region subsets based on reference or tune filter bands using the known HR.
- Produce raw RGB and aligned POS/CHROM plots for a small fixed diagnostic set: Stage 4 IDs 68, 80, 52, 76, 15, and short-track examples if present. These are retrospective probes, NOT automatic region selection or training data. Include background and changing-region examples; show gaps and validity. Plot longer traces and a common zoom where valid. No pulse-quality ranking, peak HR reporting, fusion, or physiological accuracy claims yet.
- Optional Stage 3.2 paired short-clip diagnostics: compare native candidate traces from full and supported RGB for each method, using matched initial-overlap probes already documented and matched timestamps. Never assume equivalent numerical IDs across runs. Separate control vs repair and full vs supported coverage. Do not promote a tracker based on smoothness or amplitude alone.
- Measure extraction runtime per method, shared input loading time and overall runtime. Report CPU execution and memory approach. Avoid a large grid of experiments, per-window PNG files or reruns. One synthetic test run and one full saved-table extraction are enough. If using a smoke run, use a bounded subset of saved tracks, not video decoding.

## Tests and acceptance
Use automated tests for synthetic known RGB pulse (choose a generic frequency independent of this recording, e.g. 1.25 Hz), common multiplicative illumination, noise, RGB channel ordering and reference projection formulas. Check recovered dominant frequency on sufficiently long synthetic signals only, allowing sign and scale differences, not as a real-data HR estimate. Verify constant/zero channels and near-zero std, short runs, gaps, birth/missing confidence, exact sample alignment, overlap-add and boundary handling, method-specific validity, and repeatable outputs. Include an independent direct-formula or trusted-reference comparison on an adequate synthetic fixture, with differences explained. Run existing regression tests and new tests; report actual results. Never fabricate tests or measurements.

## Outputs
- `outputs/stage5/candidate_signals.csv.gz` (or documented equivalent): source/run/stream, frame index, persistent ID, timestamps, separate POS and CHROM sample values and validity flags, reconstruction counts/weights, input/geometry metadata keys. Include invalid rows with blank/NaN candidates and explicit status, or a separate exhaustive coverage table that reconciles them. No zero substitution.
- `track_candidate_summary.csv`: per-ID duration, valid run/window counts for both, usable sample counts/intersection, skip reasons; no HR or quality-based region ranking.
- `plots/`: fixed diagnostic plots with timestamps, axes, method labels and invalid gaps; optional short-clip paired plots in separate subfolder.
- `stage5_summary.json`: input hashes, configuration, sample rate, window lengths, counts, per-method validity coverage, runtime, test summary, output inventory and limitations.
- `stage5_verification_report.md`: measured results, exact commands, tests, source changes, candidate availability at 1.6, 5, 10 and 20 s (distinguish continuous sample availability from elapsed span), method-native and joint valid coverage, diagnostic observations and unresolved issues. Record whether there are enough candidate tracks on plausible subject regions to justify later diagnostic pulsatility scoring, without claiming those signals are physiological. Preserve input artifacts and previous outputs; verify hashes for selected inputs.

Stop after Stage 5. Do not implement Stage 6 or perform any ground-truth evaluation, full-video tracking rerun, or longer Stage 3.2 experiment. Report what works and what remains uncertain, even if the candidates appear noisy. Both POS and CHROM are to be implemented independently and compared later under matched evaluation conditions. The next decision will use actual candidate outputs to determine whether further tracking work is warranted.
