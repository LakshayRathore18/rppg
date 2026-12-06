# Stage 13.1 · Temporal superpixel rPPG failure analysis

Stage 7 drove every recording_02 POS abstention. CHROM frequently accepted low-frequency groups that were already far from the conditionally aligned reported HR before fusion. The cached data support selection and consensus as the first redesign targets. The origin of the shared oscillations remains uncertain.

## Scope and measurement

The audit covers all eligible candidates in the frozen native populations. The original recording has one frozen 20 s grid. Recording_02 has separate primary and 1 s-offset secondary grids. The native population includes every eligible candidate represented in the paired population. Paired selector outcomes are outside the native accuracy comparison. Reference-free exports use the frozen Stage 6 features and Stage 7 settings. Spectral error and the 3, 5 and 10 BPM oracle counts use only previously evaluated, time-weighted reported HR under the unverified nominal-zero assumption. Strict synchronization has no evaluable HR comparison for either recording. Counts describe overlapping candidate-windows. Frequency proximity alone gives no evidence of a physiological source.

## Candidate availability and selector audit

Candidate tests are ordered as in the frozen reason list. The implementation collects all failed reasons. First-failure attribution builds the sequential funnel. Missing evidence is counted by its availability test, so numerical threshold denominators exclude unavailable inputs. Geometry and tracking confidence contribute to the score. Harmonic ambiguity multiplies the score by 0.8. Their inputs have availability checks, and their values have no additional hard threshold. Passing candidates form overlapping frequency groups within ±0.10 Hz of an observed center. Selection requires at least two IDs, ranks by sum Q, and checks disjoint dominance and competing group ambiguity. Even a singleton can compete with the leader.

### original_recording · primary

| Method | All eligible / resolved | Within 3 / 5 / 10 BPM | Selected eligible / resolved | Selected within 5 | Unselected within 5 | Within 5 rejected by candidate gates | Windows with a ≤5 BPM candidate / evaluable with candidates |
|---|---:|---:|---:|---:|---:|---:|---:|
| POS | 243 / 236 | 7 / 14 / 28 | 4 / 4 | 2 | 12 | 12 | 3 / 3 |
| CHROM | 160 / 160 | 9 / 15 / 32 | 4 / 4 | 0 | 15 | 13 | 2 / 2 |

| Method | Two largest first-failure counts | ≤5 BPM candidates overlapping crop / with known overlap |
|---|---|---:|
| POS | periodicity below minimum (101), concentration below minimum (75) | 3 / 14 |
| CHROM | concentration below minimum (57), periodicity below minimum (56) | 3 / 15 |

| Window | Eligible | Resolved | Pass all candidate gates | Largest group | Selected | Outcome |
|---|---:|---:|---:|---:|---:|---|
| POS 0–20 s | 83 | 80 | 3 | 2 | 2 | selected |
| CHROM 0–20 s | 0 | 0 | 0 | 0 | 0 | chrom hann zero endpoint |
| POS 10–30 s | 79 | 78 | 2 | 1 | 0 | no group with minimum distinct ids |
| CHROM 10–30 s | 79 | 79 | 7 | 3 | 0 | insufficient disjoint dominance + ambiguous competing groups |
| POS 20–40 s | 81 | 78 | 2 | 2 | 2 | selected |
| CHROM 20–40 s | 81 | 81 | 7 | 4 | 4 | selected |

[Selection funnel](plots/original_recording_primary/selection_funnel.png) · [Gate statistics](plots/original_recording_primary/gate_rejections.png) · [Candidate quality](plots/original_recording_primary/candidate_quality.png) · [Conditional BPM distributions](reference_informed/plots/original_recording_primary/candidate_bpm_distributions.png) · [Conditional quality and error](reference_informed/plots/original_recording_primary/quality_vs_error.png)

### recording_02 · primary

| Method | All eligible / resolved | Within 3 / 5 / 10 BPM | Selected eligible / resolved | Selected within 5 | Unselected within 5 | Within 5 rejected by candidate gates | Windows with a ≤5 BPM candidate / evaluable with candidates |
|---|---:|---:|---:|---:|---:|---:|---:|
| POS | 518 / 456 | 15 / 28 / 45 | 0 / 0 | 0 | 28 | 27 | 5 / 5 |
| CHROM | 417 / 417 | 23 / 34 / 59 | 27 / 27 | 0 | 34 | 32 | 4 / 4 |

| Method | Two largest first-failure counts | ≤5 BPM candidates overlapping crop / with known overlap |
|---|---|---:|
| POS | periodicity below minimum (235), half peaks unavailable (116) | 2 / 28 |
| CHROM | periodicity below minimum (155), half difference above maximum (97) | 1 / 34 |

| Window | Eligible | Resolved | Pass all candidate gates | Largest group | Selected | Outcome |
|---|---:|---:|---:|---:|---:|---|
| POS 0–20 s | 101 | 99 | 1 | 1 | 0 | no group with minimum distinct ids |
| CHROM 0–20 s | 0 | 0 | 0 | 0 | 0 | chrom hann zero endpoint |
| POS 10–30 s | 104 | 98 | 1 | 1 | 0 | no group with minimum distinct ids |
| CHROM 10–30 s | 104 | 104 | 18 | 9 | 9 | selected |
| POS 20–40 s | 101 | 82 | 0 | 0 | 0 | no candidates passed evidence gates |
| CHROM 20–40 s | 101 | 101 | 16 | 8 | 8 | selected |
| POS 30–50 s | 106 | 78 | 0 | 0 | 0 | no candidates passed evidence gates |
| CHROM 30–50 s | 106 | 106 | 11 | 4 | 4 | selected |
| POS 40–60 s | 106 | 99 | 1 | 1 | 0 | no group with minimum distinct ids |
| CHROM 40–60 s | 106 | 106 | 12 | 6 | 6 | selected |

[Selection funnel](plots/recording_02_primary/selection_funnel.png) · [Gate statistics](plots/recording_02_primary/gate_rejections.png) · [Candidate quality](plots/recording_02_primary/candidate_quality.png) · [Conditional BPM distributions](reference_informed/plots/recording_02_primary/candidate_bpm_distributions.png) · [Conditional quality and error](reference_informed/plots/recording_02_primary/quality_vs_error.png)

### recording_02 · secondary

| Method | All eligible / resolved | Within 3 / 5 / 10 BPM | Selected eligible / resolved | Selected within 5 | Unselected within 5 | Within 5 rejected by candidate gates | Windows with a ≤5 BPM candidate / evaluable with candidates |
|---|---:|---:|---:|---:|---:|---:|---:|
| POS | 519 / 456 | 15 / 27 / 45 | 0 / 0 | 0 | 27 | 27 | 5 / 5 |
| CHROM | 518 / 518 | 34 / 44 / 75 | 49 / 49 | 0 | 44 | 42 | 5 / 5 |

| Method | Two largest first-failure counts | ≤5 BPM candidates overlapping crop / with known overlap |
|---|---|---:|
| POS | periodicity below minimum (243), half peaks unavailable (106) | 2 / 27 |
| CHROM | periodicity below minimum (177), half difference above maximum (134) | 1 / 44 |

| Window | Eligible | Resolved | Pass all candidate gates | Largest group | Selected | Outcome |
|---|---:|---:|---:|---:|---:|---|
| POS 1–21 s | 101 | 96 | 0 | 0 | 0 | no candidates passed evidence gates |
| CHROM 1–21 s | 101 | 101 | 23 | 17 | 17 | selected |
| POS 11–31 s | 103 | 97 | 0 | 0 | 0 | no candidates passed evidence gates |
| CHROM 11–31 s | 103 | 103 | 21 | 11 | 11 | selected |
| POS 21–41 s | 101 | 81 | 0 | 0 | 0 | no candidates passed evidence gates |
| CHROM 21–41 s | 101 | 101 | 17 | 9 | 9 | selected |
| POS 31–51 s | 108 | 81 | 0 | 0 | 0 | no candidates passed evidence gates |
| CHROM 31–51 s | 108 | 108 | 17 | 8 | 8 | selected |
| POS 41–61 s | 106 | 101 | 0 | 0 | 0 | no candidates passed evidence gates |
| CHROM 41–61 s | 105 | 105 | 8 | 4 | 4 | selected |

[Selection funnel](plots/recording_02_secondary/selection_funnel.png) · [Gate statistics](plots/recording_02_secondary/gate_rejections.png) · [Candidate quality](plots/recording_02_secondary/candidate_quality.png) · [Conditional BPM distributions](reference_informed/plots/recording_02_secondary/candidate_bpm_distributions.png) · [Conditional quality and error](reference_informed/plots/recording_02_secondary/quality_vs_error.png)

The oracle table gives counts and denominators for all, selected, unselected, candidate-gate rejected, gate-passing unselected, and retained subsets. The candidate error table includes centroids and exact conventional-crop overlap for spatial review. The Stage 7 group table records each candidate membership, sum Q, rank, overlap and competitor decision.

## Spatial support, illumination, motion and RGB

Full-frame mean RGB was reconstructed for every cached frame. Persistent-ID pixel counts from the numeric maps matched the RGB table exactly, and the cached full-region means covered every pixel once. Brightness is the equal-channel mean in decoded RGB units. It includes camera response, scene content and potential physiological variation. Leave-one-region-out brightness removes the tested region's per-frame area-weighted RGB contribution. Global R–G and B–G use window-mean-relative channels. New PSDs use a linearly detrended unpadded Hann periodogram with spacing FPS divided by sample count. Forward differences use one fewer sample and align to the later frame. Timing and sample counts are exported. Fields remain blank when a trace has missing or degenerate support. An isolated missing leading inherited geometry sample is trimmed with the corresponding waveform sample.

Zero-lag correlations use linear detrending. Welch magnitude-squared coherence uses 4 s Hann segments, 50% overlap and linear segment detrending. The reported value is the nearest frequency bin to the frozen candidate peak, at about 0.25 Hz resolution, typically nine segments per complete window. A descriptive association below requires coherence ≥0.5 and a dominant in-band peak within ±0.10 Hz. Counts using this screen have no inferential interpretation. A motion hit can come from x, y or relative area. Additional motion channels, confidence, flow coverage and RGB steps appear in the candidate-level table.

| Recording / grid | Selected regions overlapping crop / checked | Selected pairs ≥100 px apart | Distant pairs with brightness r ≥0.5 |
|---|---:|---:|---:|
| original_recording / primary | 4 / 8 | 3 | 0 |
| recording_02 / primary | 0 / 27 | 75 | 40 |
| recording_02 / secondary | 0 / 49 | 237 | 118 |

The recording_02 primary [10,30) and secondary [1,21) overlays visibly include backdrop tiles. The secondary [41,61) overlay also includes visible backdrop tiles and that window failed fusion. Individual outside-crop regions can include the subject, clothing, hair or other scene content. The spatial table records midpoint area, centroid, crop overlap, fused correlation and stability. The pair table reports four-connected adjacency and exact-frame centroid distance. Single-frame overlap and region-level flow summaries provide limited evidence about changing pixel support.

| Recording / grid | Method / selection | LOO coherence median | Brightness peak match | Brightness match + coherence / evaluated | Motion match + coherence / evaluated |
|---|---|---:|---:|---:|---:|
| original_recording / primary | POS / selected | 0.40 | 1 | 1 / 4 | 0 / 4 |
| original_recording / primary | CHROM / selected | 0.26 | 0 | 0 / 4 | 0 / 4 |
| original_recording / primary | POS / unselected | 0.10 | 10 | 1 / 232 | 23 / 232 |
| original_recording / primary | CHROM / unselected | 0.12 | 11 | 1 / 156 | 15 / 156 |
| recording_02 / primary | POS / selected | — | 0 | 0 / 0 | 0 / 0 |
| recording_02 / primary | CHROM / selected | 0.19 | 0 | 0 / 27 | 2 / 27 |
| recording_02 / primary | POS / unselected | 0.13 | 74 | 3 / 456 | 34 / 456 |
| recording_02 / primary | CHROM / unselected | 0.13 | 11 | 1 / 390 | 15 / 390 |
| recording_02 / secondary | POS / selected | — | 0 | 0 / 0 | 0 / 0 |
| recording_02 / secondary | CHROM / selected | 0.11 | 7 | 0 / 49 | 6 / 49 |
| recording_02 / secondary | POS / unselected | 0.13 | 75 | 2 / 456 | 30 / 456 |
| recording_02 / secondary | CHROM / unselected | 0.10 | 29 | 2 / 469 | 18 / 469 |

Brightness associations with distant regions are consistent with shared variation. A full-frame average can dilute local or opposing variations, and shared intensity can also contain physiology. Region-level motion can coincide with false spectral peaks, although the caches provide no per-pixel correspondence test. These measurements cannot establish a dominant causal role for either illumination or motion.

RGB features use window-relative channel fluctuations, the channel mean as common mode, and residual chromatic variation. The table compares the relative green share of RGB power within ±0.10 Hz of each candidate peak, detrended R–G correlation, and chromatic to common RMS. The crop control uses identical features at each selected candidate frequency. Phase is measured from the Hann Fourier cross product at the nearest full-window bin. The same-region POS–CHROM peak difference is available when both methods resolve. The near and far groups are oracle bins, with differing peak frequencies and spatial mixes. Overlap in the distributions and these confounds leave channel relationships exploratory.

| Recording / grid | Method / comparison | Rows | Green power share | R–G correlation | Chromatic / common RMS |
|---|---|---:|---:|---:|---:|
| original_recording / primary | POS / ≤5 BPM | 14 | 0.06 | 0.49 | 0.82 |
| original_recording / primary | CHROM / ≤5 BPM | 15 | 0.32 | 0.34 | 0.85 |
| original_recording / primary | POS / >10 BPM | 208 | 0.10 | 0.55 | 0.76 |
| original_recording / primary | CHROM / >10 BPM | 128 | 0.16 | 0.55 | 0.75 |
| original_recording / primary | POS / ROI at selected frequencies | 4 | 0.66 | 0.57 | 0.46 |
| original_recording / primary | CHROM / ROI at selected frequencies | 4 | 0.37 | 0.61 | 0.47 |

[Exact-frame overlays](plots/original_recording_primary/existing_spatial_overlays.png) · [Brightness spectra](plots/original_recording_primary/illumination_spectra.png) · [Motion spectra](plots/original_recording_primary/motion_spectra.png) · [RGB relationships](plots/original_recording_primary/rgb_relationships.png)

| Recording / grid | Method / comparison | Rows | Green power share | R–G correlation | Chromatic / common RMS |
|---|---|---:|---:|---:|---:|
| recording_02 / primary | POS / ≤5 BPM | 28 | 0.07 | 0.75 | 0.77 |
| recording_02 / primary | CHROM / ≤5 BPM | 34 | 0.10 | 0.51 | 0.95 |
| recording_02 / primary | POS / >10 BPM | 411 | 0.10 | 0.53 | 0.88 |
| recording_02 / primary | CHROM / >10 BPM | 358 | 0.10 | 0.49 | 1.00 |
| recording_02 / primary | POS / ROI at selected frequencies | 0 | — | — | — |
| recording_02 / primary | CHROM / ROI at selected frequencies | 27 | 0.23 | 0.86 | 0.27 |

[Exact-frame overlays](plots/recording_02_primary/existing_spatial_overlays.png) · [Brightness spectra](plots/recording_02_primary/illumination_spectra.png) · [Motion spectra](plots/recording_02_primary/motion_spectra.png) · [RGB relationships](plots/recording_02_primary/rgb_relationships.png)

| Recording / grid | Method / comparison | Rows | Green power share | R–G correlation | Chromatic / common RMS |
|---|---|---:|---:|---:|---:|
| recording_02 / secondary | POS / ≤5 BPM | 27 | 0.04 | 0.74 | 0.85 |
| recording_02 / secondary | CHROM / ≤5 BPM | 44 | 0.09 | 0.53 | 0.95 |
| recording_02 / secondary | POS / >10 BPM | 411 | 0.10 | 0.52 | 0.88 |
| recording_02 / secondary | CHROM / >10 BPM | 443 | 0.10 | 0.51 | 0.91 |
| recording_02 / secondary | POS / ROI at selected frequencies | 0 | — | — | — |
| recording_02 / secondary | CHROM / ROI at selected frequencies | 49 | 0.25 | 0.87 | 0.27 |

[Exact-frame overlays](plots/recording_02_secondary/existing_spatial_overlays.png) · [Brightness spectra](plots/recording_02_secondary/illumination_spectra.png) · [Motion spectra](plots/recording_02_secondary/motion_spectra.png) · [RGB relationships](plots/recording_02_secondary/rgb_relationships.png)


## Fusion outcomes

The check reconstructs saved weighted and uniform waveforms from retained signed constituents. The unaligned waveform is the saved all-selected diagnostic when available. Each candidate row reports fused correlation, retention, polarity and final weight. The fusion table preserves effective contributor count, cancellation, coherence, and spectral concentration. Weighted and uniform diagnostic peaks use the same periodogram, and the report uses the historical Stage 9 prediction for weighted error.

| Recording / grid | Window | Retained / selected | Effective count | Negative signs | Cancellation | Group BPM → fused diagnostic BPM | Frozen fused error | Selected median error | Best retained error | Uniform diagnostic error |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| original_recording / primary | POS 0–20 s | 2 / 2 | 1.96 | 0 | 0.82 | 98.86 → 98.86 | 13.50 | 13.50 | 13.50 | 13.50 |
| original_recording / primary | POS 20–40 s | 2 / 2 | 2.00 | 0 | 0.80 | 111.04 → 111.04 | 1.49 | 1.50 | 1.49 | 1.49 |
| original_recording / primary | CHROM 20–40 s | 2 / 4 | 1.87 | 1 | 0.80 | 75.02 → 75.02 | 37.50 | 37.50 | 37.50 | 37.50 |
| recording_02 / primary | CHROM 10–30 s | 7 / 9 | 6.86 | 0 | 0.64 | 75.05 → 75.05 | 37.49 | 37.49 | 34.49 | 37.49 |
| recording_02 / primary | CHROM 20–40 s | 4 / 8 | 3.99 | 0 | 0.68 | 75.05 → 78.05 | 33.39 | 36.39 | 33.39 | 33.39 |
| recording_02 / primary | CHROM 30–50 s | 2 / 4 | 2.00 | 0 | 0.78 | 84.06 → 81.05 | 26.96 | 25.46 | 23.96 | 26.96 |
| recording_02 / primary | CHROM 40–60 s | 2 / 6 | 1.98 | 0 | 0.80 | 83.92 → 83.92 | 22.98 | 22.98 | 22.98 | 22.98 |
| recording_02 / secondary | CHROM 1–21 s | 11 / 17 | 10.70 | 0 | 0.50 | 68.93 → 71.93 | 40.28 | 40.28 | 37.28 | 40.28 |
| recording_02 / secondary | CHROM 11–31 s | 9 / 11 | 8.65 | 0 | 0.63 | 75.05 → 75.05 | 37.51 | 37.51 | 34.50 | 37.51 |
| recording_02 / secondary | CHROM 21–41 s | 3 / 9 | 2.98 | 0 | 0.72 | 75.05 → 75.05 | 36.09 | 36.09 | 36.09 | 36.09 |
| recording_02 / secondary | CHROM 31–51 s | 3 / 8 | 2.89 | 1 | 0.68 | 66.04 → 69.05 | 38.76 | 41.76 | 38.76 | 38.76 |

Fusion can reinforce the Stage 7 group frequency. A sharper spectrum or improved zero-lag alignment is compatible with a large conditional error. Within-window differences in the table show when weighting changed the error versus typical selected candidates and the best available retained candidate. The recording_02 secondary [41,61) CHROM window retained one region, below the frozen minimum of two.

[original_recording primary](plots/original_recording_primary/fused_waveforms.png) · [recording_02 primary](plots/recording_02_primary/fused_waveforms.png) · [recording_02 secondary](plots/recording_02_secondary/fused_waveforms.png)

## Ranked failure mechanisms and Version 2 priorities

### original_recording · primary

1. **POS evidence gates and frequency consensus.** 12/14 POS candidates within 5 BPM failed an evidence gate. periodicity below minimum was the leading first failure (101 rows). Window decisions were {'no_group_with_minimum_distinct_ids': 1}.
2. **CHROM group choice and fusion.** 1/1 valid CHROM fused windows stayed within 0.10 Hz of the Stage 7 group center. 15 unselected CHROM candidate-windows were within 5 BPM. 4/8 selected candidate regions with a known midpoint crop had any overlap.
3. **Shared brightness and region motion.** The coherence and peak-match table quantifies illumination and motion associations. The cached observations cannot establish their causal contribution.
4. **RGB discrimination and tracking prerequisite.** RGB relationships are descriptive. Full-window eligible tracks already contain frequency-near POS candidates. The available evidence gives no basis to require a tracking redesign before selection research.

### recording_02 · primary

1. **POS evidence gates and frequency consensus.** 27/28 POS candidates within 5 BPM failed an evidence gate. periodicity below minimum was the leading first failure (235 rows). Window decisions were {'no_group_with_minimum_distinct_ids': 3, 'no_candidates_passed_evidence_gates': 2}.
2. **CHROM group choice and fusion.** 4/4 valid CHROM fused windows stayed within 0.10 Hz of the Stage 7 group center. 34 unselected CHROM candidate-windows were within 5 BPM. 0/27 selected candidate regions with a known midpoint crop had any overlap.
3. **Shared brightness and region motion.** The coherence and peak-match table quantifies illumination and motion associations. The cached observations cannot establish their causal contribution.
4. **RGB discrimination and tracking prerequisite.** RGB relationships are descriptive. Full-window eligible tracks already contain frequency-near POS candidates. The available evidence gives no basis to require a tracking redesign before selection research.

### recording_02 · secondary

1. **POS evidence gates and frequency consensus.** 27/27 POS candidates within 5 BPM failed an evidence gate. periodicity below minimum was the leading first failure (243 rows). Window decisions were {'no_candidates_passed_evidence_gates': 5}.
2. **CHROM group choice and fusion.** 4/4 valid CHROM fused windows stayed within 0.10 Hz of the Stage 7 group center. 44 unselected CHROM candidate-windows were within 5 BPM. 0/49 selected candidate regions with a known midpoint crop had any overlap.
3. **Shared brightness and region motion.** The coherence and peak-match table quantifies illumination and motion associations. The cached observations cannot establish their causal contribution.
4. **RGB discrimination and tracking prerequisite.** RGB relationships are descriptive. Full-window eligible tracks already contain frequency-near POS candidates. The available evidence gives no basis to require a tracking redesign before selection research.

Prioritize reference-free discrimination of repeatable candidate peaks and stronger tests of whether frequency consensus comes from independent spatial support. Examine periodicity and half-window stability jointly with group size before considering threshold changes. Next, test whether common-mode brightness, motion coherence and RGB phase provide complementary evidence on separately authorized data with documented synchronization. Compare fusion only after tracing which frequency group it receives. Track coverage and support stability as parallel diagnostics.

## Verification and reproducibility

655 input and prior-artifact SHA-256 fingerprints matched before and after processing. 61 also matched historical freeze entries. The audit checked unique recording, grid, method, region and window joins, both saved clocks, eligibility and score keys, Stage 7 selections, fusion arithmetic and full-frame RGB partition coverage. All historical prediction files covered by the manifest remained byte-identical. Only the original recording and recording_02 caches were accessed. The analysis used saved images and label maps with zero video decoding, SLIC, optical flow or tracking calls.

Elapsed before report export was 342.4 s. Analysis process peak resident memory was 456.9 MiB. The memory figure covers the analysis process. The regression suite ran in a separate process.

[Regression results](test_results.txt) · [Input fingerprints](input_hashes.json) · [Selection gates](selection_gate_analysis.csv) · [Candidate diagnostics](candidate_diagnostics.csv) · [Oracle counts](reference_informed/oracle_candidate_analysis.csv) · [Failure mechanisms](failure_mechanisms.csv)

Reproduce from the project directory with a fresh output folder.

```powershell
..\.venv-cuda\Scripts\python.exe -B stage13_1.py --output outputs/stage13_1_reproduction
```
