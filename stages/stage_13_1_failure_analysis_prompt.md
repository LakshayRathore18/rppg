# Stage 13.1 — Detailed Failure Analysis of Temporal Superpixel rPPG

## 1. Research objective

Our objective remains face-independent rPPG using full-frame temporal superpixels, pulsatility-based dynamic region selection and quality-weighted signal fusion.

Do not replace the proposed approach with conventional face ROI extraction, facial landmarks, skin-colour thresholds or pretrained models. The conventional facial ROI pipeline is a comparison baseline and may be used for retrospective diagnostic analysis only.

## 2. Current problem

The existing Version 1 pipeline is structurally functional, with 138 regression tests passed, but its physiological performance is unreliable.

Original recording:
- Superpixel POS MAE: 7.496 BPM.
- Superpixel CHROM MAE: 37.500 BPM.
- Superpixel POS prediction coverage: 66.67%.

Recording_02:
- Superpixel POS rejected every analysis window.
- Superpixel CHROM primary-grid MAE: 30.205 BPM.
- Superpixel CHROM secondary-grid MAE: 38.157 BPM.
- Selected regions had zero overlap with the conventional facial crop across nine reviewed overlays.
- Conventional face ROI POS achieved 1.394 BPM MAE with 100% primary-grid prediction coverage.

These errors are conditional on nominal reference synchronization. The objective of this stage is to identify the actual failure mechanisms before changing the algorithm.

## 3. Strict constraints

- Read the existing source code, README, configurations and verification reports before implementation.
- Preserve the entire existing pipeline as Version 1.
- Do not change any existing algorithm, parameter, threshold or weight.
- Do not rerun SLIC, optical flow or temporal superpixel tracking.
- Do not decode the videos again.
- Reuse all cached RGB observations, candidate signals, tracking metadata, pulsatility features, selection decisions and fusion results.
- Use only the original development recording and recording_02.
- Keep recording_03 and recording_04 untouched as held-out recordings.
- Do not execute their prediction pipelines or inspect their physiological reference values.
- Do not install unnecessary dependencies.
- Do not implement Version 2 yet.

## 4. Experiment A — Determine whether useful candidate signals exist

Analyze every eligible POS and CHROM superpixel candidate, including rejected candidates.

For each recording, method and analysis window, calculate or retrieve:

- Dominant frequency and candidate BPM.
- Spectral concentration and reference-free SNR proxy.
- Autocorrelation periodicity and spectral entropy.
- Half-window frequency consistency and harmonic ambiguity.
- Tracking confidence, region area variation, centroid motion and RGB variation.
- Existing quality score and selection/rejection status.

Use the already evaluated reference HR for retrospective error diagnostics only.

Determine:

- Whether individual superpixels contain candidate frequencies close to the reference HR.
- Whether these candidates are rejected by Stage 7.
- Whether rejected candidates outperform selected candidates.
- Whether useful candidates are concentrated in particular spatial regions.
- Whether some windows genuinely lack useful candidate signals.

Report candidate counts within 3, 5 and 10 BPM of the reference, with denominators, resolved counts and selection status. These are reference-informed oracle diagnostics, not deployable predictions or evidence of physiological signal origin. Never feed reference-derived information back into selection. Keep strict synchronization results separate from conditional nominal-zero comparisons.

## 5. Experiment B — Region-selection failure analysis

Audit every Stage 7 quality gate. For each gate, report:

- Number of candidates evaluated, passing and failing.
- Independent rejection count and sequential rejection count in the actual gate order.
- Candidates rejected exclusively by that gate and by multiple gates.

Investigate the effects of:

- Minimum spectral concentration.
- Minimum periodicity.
- Half-window frequency difference.
- Geometric tracking penalties.
- Harmonic ambiguity.
- Frequency consensus.
- Minimum group size.
- Competing frequency groups.
- Group dominance.

Distinguish hard gates, score penalties and group-level decisions according to the actual frozen implementation. For recording_02, explain exactly why POS rejected all five primary and all five secondary windows. Determine whether the primary problem is weak candidate signals, excessive thresholds, inconsistent frequency grouping or a combination of these. Do not relax thresholds during this stage.

## 6. Experiment C — Background false-positive investigation

Using existing label maps, saved source images, ROI metadata and candidate signals, investigate why CHROM selected regions outside the conventional facial ROI.

For each selected and retained region, examine:

- Spatial position and region area.
- Distance and adjacency to other selected regions.
- Overlap with the conventional facial crop.
- Temporal RGB variation and dominant frequency.
- Correlation with the fused signal.
- Geometric and photometric stability.

Use existing exact-frame overlays wherever available. Do not automatically classify every region outside the facial crop as background. Distinguish confirmed visual observations, uncertain spatial associations and unavailable evidence. The facial ROI must remain diagnostic only.

## 7. Experiment D — Illumination artifact analysis

Investigate whether global or widespread brightness fluctuations produce false heartbeat-like signals.

Using cached per-region RGB observations:

- Reconstruct full-frame mean RGB using area-weighted region means when complete, disjoint partitions and full-region means permit exact reconstruction.
- Derive global brightness and chromatic variation signals.
- Analyze their frequency spectra.
- Compare candidate frequencies against global illumination frequencies.
- Calculate candidate correlation and spectral coherence with global brightness.
- Where practical, use leave-one-region-out global signals to avoid self-correlation.
- Compare selected and rejected regions.
- Investigate whether spatially distant regions exhibit synchronized intensity oscillations.

Document limitations of reconstructing illumination signals from aggregated RGB. Global brightness can also contain physiological information, so correlation alone must not be treated as proof of an artifact. Do not apply illumination correction yet.

## 8. Experiment E — Motion artifact analysis

Using saved tracking metadata, investigate whether candidate pulse signals are associated with motion or changing pixel support.

Analyze:

- Centroid displacement.
- Horizontal and vertical centroid motion.
- Relative region area changes.
- Abrupt RGB changes.
- Geometric tracking confidence.
- Valid flow coverage, where available.

Compare their dominant frequencies and temporal relationships against the candidate pulse signals. Investigate whether incorrect CHROM frequencies coincide with periodic motion or region-boundary changes. Distinguish measurable motion associations from speculative explanations. Do not claim per-pixel correspondence accuracy when only region-level metadata exists.

## 9. Experiment F — RGB physiological consistency

Investigate whether plausible pulse-containing regions show different RGB channel relationships from suspect background regions.

Calculate diagnostic features such as:

- Relative channel fluctuations after local normalization.
- Interchannel correlations.
- Relative pulsatile power in R, G and B.
- Cross-channel phase relationships near candidate frequencies.
- Common-mode versus chromatic variation.
- POS versus CHROM frequency agreement.

Use identical analysis procedures for selected, rejected and diagnostic control regions. Do not introduce a fixed skin-colour classifier or assume one universal RGB relationship for all skin tones, cameras and illumination conditions. The purpose is to identify promising discriminative features for Version 2, not implement a new selector.

## 10. Experiment G — Fusion failure analysis

Determine whether the existing fusion method improves candidate signals or preserves misleading shared oscillations.

For every valid fused window, compare:

- Individual selected candidates.
- Retained coherent candidates.
- Existing quality-weighted fused waveform.
- Existing uniform-weighted waveform, if available.

Analyze dominant frequency changes, spectral concentration changes, signal cancellation, polarity correction, effective number of contributing regions, correlation between retained signals and retrospective candidate errors.

Identify whether fusion reinforces a wrong frequency already selected by Stage 7. Do not change the fusion algorithm.

## 11. Required visualizations

Generate:

1. Candidate BPM distributions with reference HR marked for retrospective review.
2. Quality score versus candidate absolute error.
3. Region-selection rejection funnel.
4. Per-gate rejection statistics.
5. Selected versus rejected candidate quality distributions.
6. Candidate spectra versus global brightness spectra.
7. Candidate spectra versus motion spectra.
8. RGB channel relationship plots.
9. Representative existing spatial selection overlays.
10. Individual candidate versus fused waveform comparisons.
11. A failure-mechanism summary for each recording.

Keep primary and secondary analysis grids separate. Do not fabricate missing images or features. Report unavailable diagnostics and their causes. For spectral coherence, use an explicitly documented estimator with multiple segments or other appropriate averaging; do not use single-periodogram coherence as evidence of coupling. Record frequency resolution, valid sample counts and missingness for new features.

## 12. Required outputs

Create separate outputs under:

```text
outputs/stage13_1/
├── original_recording/
├── recording_02/
├── candidate_diagnostics.csv
├── selection_gate_analysis.csv
├── oracle_candidate_analysis.csv
├── illumination_diagnostics.csv
├── motion_diagnostics.csv
├── rgb_consistency_diagnostics.csv
├── fusion_diagnostics.csv
├── failure_mechanisms.csv
├── plots/
├── stage13_1_summary.json
└── stage13_1_verification_report.md
```

Adapt paths to the existing project architecture where necessary. Do not overwrite any Stage 1–12 outputs. Isolate reference-informed outputs from reference-free diagnostics and future deployable feature inputs.

## 13. Final decision report

The verification report must answer these questions using actual measured evidence:

1. Do promising individual POS candidates already exist?
2. Are those candidates rejected by the current selector?
3. Which quality gates cause most POS abstentions?
4. Why does CHROM select incorrect frequency groups?
5. Is global illumination a major contributor?
6. Is motion or changing region support a major contributor?
7. Can RGB channel relationships help distinguish useful and misleading candidates?
8. Does fusion improve or worsen the selected signals?
9. Is tracking improvement necessary before redesigning selection?
10. Which specific improvements should be prioritized in Version 2?

Rank the suspected failure mechanisms according to the strength of evidence, not assumptions. If the evidence is insufficient, state that explicitly. Frequency proximity to the conditional reference alone does not establish a true pulse. Do not claim generalization or statistical independence from overlapping windows or the two development recordings.

## 14. Tests and verification

- Run the existing regression suite.
- Add synthetic tests for the new diagnostic features.
- Verify input hashes before and after processing.
- Verify exact recording, method, region and window joins.
- Record runtime and memory usage.
- Confirm all existing predictions remain unchanged.
- Confirm held-out recordings were not analyzed.
- Clearly isolate reference-informed diagnostics from deployable features.

## STOP CONDITION

Complete only Stage 13.1.

Do not implement background rejection, new pulsatility scores, threshold optimization, a new region selector or Version 2.

Do not process recording_03 or recording_04.

Generate the comprehensive verification report and stop for review.
