# Stage 13.3 — Local spatial pooling and candidate-signal feasibility

## Purpose and decision

Stage 13.2 is complete but neither V2-A nor V2-B is promoted. V1 stays frozen. On recording_02's primary grid V2 soft scoring admitted 409 POS candidate-windows (V1 admitted 3), including 24 newly passing candidates within 5 BPM of the conditional reference, but selected none of those. Both V2 variants resolved one POS estimate at 45.03 BPM, with a 66.41 BPM error. CHROM continued selecting backdrop tiles. Both variants resolved no windows on the original recording. The dependence proxy also suppressed genuine shared synthetic pulse evidence.

Stop changing selector thresholds for now. Test whether local spatial averaging of the *raw RGB traces before POS/CHROM* can generate stronger candidate signals than individual superpixels. This is a feasibility/ablation experiment, not a new deployed selector. The aim is to improve the evidence supplied to selection rather than assume that a frequency-near peak is physiological. Local pooling is an experimental engineering hypothesis and not an established improvement or novel algorithm claim.

## 1. Scope and safeguards

- Read the Stage 4–9, Stage 12B, Stage 13.1 and Stage 13.2 implementation, frozen configs and verification reports. Resolve actual paths from manifests.
- Use only the original development recording and recording_02, with their saved native full-region RGB observations, tracking metadata, label maps, candidate traces and reference-free features. Use their existing analysis grids separately. Preserve all prior artifacts and freeze V1/A/B unchanged.
- No decoding, optical flow, SLIC, retracking, new face detector, skin thresholds, facial landmarks, pretrained models or manual ROI in candidate construction. Saved face ROI and references may be used *only* after the prediction/feature freeze for diagnostics.
- Do not open recording_03 or recording_04 data (including reference values). They remain held out; do not process them.
- Use existing .venv-cuda interpreter and existing dependencies; all new computations are CPU array operations. Do not install packages.
- Use separate modules/tests/outputs and record hashes. Separate `prepare`, `predict` (reference-free), `evaluate` phases with an input allowlist and freeze receipt, like Stage 13.2. Avoid allowing reference-informed Stage 13.1/13.2 tables into prediction.
- Strict synchronization errors remain unavailable; conditional HR comparison uses previously frozen reference targets under nominal-zero assumption. Do not fit alignment. These two recordings are development data, not independent validation.

## 2. Preregister the experiment before running it

For each existing complete 20 s window, use the same exact decoder and nominal frame membership checks, native FPS and 0.7–3.5 Hz evaluation band. Preserve the original and recording_02 primary and secondary grids separately. Define an eligible spatial anchor as an ID present with valid RGB and positive area on every frame in the window. For the three configurations below, require continuous raw RGB in a common fixed context: the target window plus at most 2 s of actual samples on each side, clipped to the recording. Use the maximal consecutive intersection of each group's member observations within that context; never bridge gaps. Report shortened context and endpoint failures. All processing is offline.

Construct local adjacency using exact numeric label maps at three predetermined target-window frames: first, midpoint (lower middle if even), last. Only edge-sharing 4-connected labels are adjacent; diagonal contacts do not count. A pair is a persistent neighbor if it shares an edge at two or more of those three frames. Use only eligible IDs. Compute contacts and ranks deterministically; rank neighbors by number of sampled frames touching, then summed shared-boundary length, then ID. No reference, candidate peaks, absolute face location, crop or RGB skin appearance in grouping.

Compare the following fixed configurations (no parameter sweep):

- **S1**: singleton control, one anchor ID.
- **P3**: anchor plus its two highest-ranked persistent neighbors (exactly three distinct IDs).
- **P5**: anchor plus its four highest-ranked persistent neighbors (exactly five distinct IDs).

If insufficient neighbors exist, record unavailable rather than silently substituting another group size. Deduplicate identical sorted memberships for population summaries; retain all anchor-to-membership links. Record overlapping memberships and Jaccard; these groups are NOT independent votes. Membership is fixed across all samples used for each candidate. No changes to existing tracker IDs or masks.

Use a primary **fixed median-area weight** for pooled RGB: for each member, median spatial area across the target window, normalized to sum one. Compute the weighted mean of raw R/G/B observations with these constant weights over the context. This prevents changing relative weights from generating additional color changes. It is not an exact current-pixel mean. Do not pool normalized pulse signals instead of raw RGB. A separate descriptive dynamic area-weighted mean may be exported only if inexpensive; do not use it to pick winners or modify the primary experiment. Record area variation, group footprint extent, adjacency persistence and any known region-level confidence. Do not claim per-pixel correspondence.

## 3. Extract and measure candidates

- Apply the exact existing Stage 5 POS and CHROM implementations independently to each group RGB context. Use the same parameters and numerical checks. Preserve the real Hann endpoints, invalid samples and reasons; no padding or filling missing observations. Analyze only the target window with full valid candidate samples, using the existing Stage 6 spectral/periodicity and half-window procedures.
- Recompute S1 on the matching group context for paired comparisons; do not silently compare context-local candidates to historical full-track extraction as if they were identical. Report original saved V1 singleton metrics as a separate descriptive comparison. Verify differences attributable to context and CHROM overlap phase (anchor CHROM windows to each group's actual context start, consistently for matched S1). Compare P3/P5 with S1 on exact anchor/window/method/identical-context keys. If contexts differ across sizes, recompute S1 for each comparison and keep separate keys.
- Report valid candidate availability, resolved peaks, concentration, spectral entropy, periodicity, half-window support, harmonic ambiguity, and tracking/geometry diagnostics. Add descriptive top three distinct interior local peaks, separated by at least 0.10 Hz, using deterministic peak rank and original FFT grid; do not choose a weaker peak using reference information. Record peak frequency, power, relative power and half-window support at that frequency. No new HR prediction, selector or fusion in this stage.
- For the pooled trace and singleton compute reference-free common-mode RGB and motion association diagnostics using the Stage 13.1 definitions if available. Leave-group-out global RGB must exclude all member areas (and use area-weighted reconstruction); report degeneracy/missing data. Do not use nuisance features as rejection gates. No claim of causal artifact suppression.

## 4. Synthetic tests before development runs

Create reproducible fixed-seed fixtures with known pulse and nuisance frequencies, independent noise, correlated background noise, mixed pulse phase and spatially adjacent background/skin-like patches (synthetic labels only). Test singleton vs pooling in each: independent noise reduction, coherent nuisance preservation, dilution/cancellation by mixed patches, and no spurious oscillation caused by area-weight changes in constant traces. Test exact weighted RGB, deterministic neighbor ordering, duplicate groups, missing support, context alignment, fixed membership, both methods and endpoint handling. Use synthetic results to verify implementation and limitations, not tune real-data settings.

## 5. Freeze then evaluate (diagnostic only)

Freeze and hash all group definitions, traces/feature tables and configuration before loading any reference or conventional ROI data. Preserve strict policy with no evaluable HR error, and separate conditional nominal-zero diagnostics. Compare S1/P3/P5 for each method and grid:

- Number of eligible, valid and resolved candidate groups; exact matched anchor/window pairs, and unique group denominators.
- Changes in concentration, periodicity, half-window support and dominant frequency; count improved and worsened pairs rather than just means.
- Dominant peak frequency proximity within 3/5/10 BPM of the frozen reference. Report per-window availability of at least one near-reference candidate, plus the fraction of resolved candidates near reference. Report all candidate and matched-pair denominators. Compare also top-three peak oracle availability, explicitly reference-informed, never a deployable estimate. More groups/peaks increase chance matches. Frequency proximity is not proof of a physiological source.
- Compare near-reference and far-reference candidate distributions; no threshold or method selection based on minimizing reference error. Report descriptive pooled vs singleton changes, including when pooling makes signals worse. Overlapping groups and windows are not independent samples.
- Optional retrospective diagnostics using existing exact-frame images, numeric maps and frozen ROI metadata: visualize local memberships for predeclared sample anchors (e.g. sorted-ID quantiles plus separately marked oracle examples), and report crop overlap without treating outside-crop as ground-truth background. Compare with frozen face ROI candidate spectra as a reference baseline only. Mark unavailable original pixels and do not decode to fill gaps.
- Do not calculate an oracle MAE as if it were a real pipeline. No final HR estimates or V3 selection. No post-hoc tuning or repeat sweeps based on these two recordings.

## 6. Outputs and final decision

Save a separate directory `outputs/stage13_3/` with frozen config, manifests, group membership table, context audit, candidate features, candidate peaks, matched singleton comparisons, per-window summary, synthetic tests, regression log, runtime/memory summary, plots, and separate `reference_informed/` diagnostics. Suggested report name `stage13_3_verification_report.md`.

Plots: group construction examples, raw RGB and candidate waveform/spectra for matched singleton and pooled traces, paired changes in quality features, frequency distributions before/after pooling, near-reference fractions and window coverage (reference-informed), and representative local footprints. Export counts of duplicate/overlapping groups and failed candidates.

The report must answer:
1. Does local RGB pooling increase repeatable pulse-like spectral evidence on matched data, or merely smooth/amplify nuisance signals?
2. Do the dominant and alternative peaks indicate weak extraction or a dominant-peak bottleneck?
3. Is any apparent gain supported across windows and both development recordings, or restricted to a few oracle examples?
4. Does pooling dilute plausible subject signals or reinforce backdrop oscillations?
5. Is there evidence to justify further selector research with pooled candidates, or should we investigate actual pixel-support tracking before trying another selector?

Report negative or inconclusive outcomes explicitly. Do not promote any configuration based on this development experiment alone. If no consistent improvements are measured, recommend a bounded tracking/pixel-support investigation or revisit the underlying face-independent research assumptions rather than another arbitrary score adjustment.

Run the full existing regression suite plus the new synthetic/unit tests, verify the prior and new frozen hashes, confirm zero video decodes and tracking calls, report runtime and peak working set. Use bounded per-window processing and cache results once. Stop at Stage 13.3; do not implement a new region selector, artifact subtraction, full-video tracking, or held-out evaluation. Provide exact reproduction commands and the verification report.
