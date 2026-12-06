# Stage 13.2 — Version 2 candidate evidence and dependence-aware consensus prototype

## Goal and scope

Implement a separate, experimental Version 2 selector for the face-independent temporal-superpixel rPPG project. Stage 13.1 identified the frozen Stage 7 candidate gates and frequency-group selection as the first redesign targets. Do not rebuild tracking or replace the proposed method with face ROI extraction. This stage is a bounded development experiment, not a claim of physiological validation.

Use ONLY the original development recording and recording_02. Keep recording_03 and recording_04 sealed as held-out recordings: do not decode, inspect their physiological references, compute features, select parameters, or run their pipelines. If an earlier agent already accessed them beyond the inventory, report that fact and do not claim they are untouched.

Stage 13.1 evidence to reproduce from saved tables, not use as selector inputs:
- Original POS: 14 candidate-windows within 5 BPM of conditional reference; 12 failed candidate gates.
- Recording_02 primary POS: 518 eligible, 456 resolved, 28 within 5 BPM, 27 of those failed candidate gates. Only three candidate-windows passed every gate; no group met the minimum size in any window. Secondary POS: 27/27 near-reference candidate-windows failed the gates.
- Recording_02 primary CHROM: 34 candidate-windows within 5 BPM, none selected; all 27 selected rows were outside the conventional crop. Several exact-frame overlays show backdrop tiles. Wrong group frequencies were preserved by fusion.
- Global brightness, region motion and RGB channel diagnostics are inconclusive as causal explanations. Do not assume brightness subtraction or hard motion rejection will fix the method.
- Frequency proximity to reported HR is an oracle diagnostic, not proof of physiological origin.

## 1. Isolation, provenance and frozen comparisons

Read the actual Stage 5–13.1 code, manifests, schemas, feature definitions, and reports. Reuse the verified cached RGB, candidate waveforms, Stage 6 metadata, and numerical label maps where needed. Use the existing `.venv-cuda/Scripts/python.exe` environment for numerical CPU work. No new packages unless explicitly necessary and approved. No video decode, SLIC, optical flow, tracking, or full RGB re-extraction. Do not alter POS or CHROM reconstruction, CHROM endpoint handling, window lengths, frequency band, primary clock, Stage 8 coherence rules, Stage 9 estimator, or the Stage 10 evaluation policy.

Keep V1 source and every prior result unchanged. Implement new modules and entry point, e.g. `src/selection_v2.py`, `stage13_2.py`, `tests/test_selection_v2.py`. Use new output paths only. Record source/configuration hashes and the exact input files. Do not read Stage 13.1 `reference_informed` outputs, reference HR/PPG, conventional ROI traces, anatomical probe labels, or reference-derived candidate ranks in the prediction process. Do not import them through a mixed-purpose helper. Historical reports inform the motivation only. No face detector, landmarks, fixed ROI, skin-colour threshold, learned model, or location prior. Frame coordinates and adjacency can be used only for neutral spatial diagnostics, not as a facial prior.

Run the original primary grid and recording_02 primary and secondary grids exactly as frozen. Keep them separate. Use native candidate populations independently for POS and CHROM; any paired-population experiment must be labeled separately, not substituted for native results. Preserve the original ineligibility reasons, endpoint failures, and planned-window denominators. No interpolation or gap filling. Validate exact joins by recording, grid, method, window, ID and frame index/timestamp. Never concatenate tracks or overlapping windows as independent observations.

## 2. Pre-register three configurations

Before running any development comparisons, freeze the following configurations. They are engineering hypotheses, not physiological cutoffs. Any necessary implementation amendment must be written and hashed before prediction and explained; no tuning based on observed HR errors or desired regions.

- V1: replay/verify frozen native selection decisions and corresponding Stage 8/9 predictions. Do not rewrite them.
- V2-A: replace abrupt periodicity and half-peak gates with bounded soft evidence; retain ordinary frequency-group consensus.
- V2-B: same V2-A candidate evidence plus redundancy-aware frequency-group scoring based on raw photometric common-mode dependence.

Do not launch a threshold grid search. Run exactly these two new variants. If the proposed redundancy method cannot be implemented from available cached data, report V2-B as blocked rather than silently substituting an unrelated algorithm.

## 3. V2 candidate evidence (shared by A and B)

A complete valid 20 s waveform, finite nondegenerate in-band spectral power, and a resolved interior full-window peak under the existing Stage 6 method remain necessary. No forced peak, no half/double frequency substitution, no alternate-peak search in this experiment. Reuse the same 0.7–3.5 Hz band, detrending and Hann periodogram. Export every excluded candidate and reason.

For each resolved candidate, compute five components bounded [0,1]:
- S = Stage 6 peak concentration, clipped to [0,1].
- P = max(0, clipped Stage 6 autocorrelation periodicity); negative correlations do not contribute positive evidence. An unavailable value is flagged and contributes zero, not a fabricated measurement.
- H = support for the full-window frequency in BOTH temporal halves. Split using the existing absolute midpoint. Independently linearly detrend and compute the same Hann PSD on each half. Let r=max(0.10 Hz, half-bin width) for that half. Compute the in-band PSD mass within r of the full-window peak, divided by the maximum such mass over centers on that half's in-band frequency grid, using the same radius and band restriction. Bound to [0,1] and record numerator, denominator and radius. If the half lacks usable power under the existing spectral floor, its component is unavailable and contributes zero. H is the geometric mean of the two half support components. A missing dominant half peak does not automatically reject an otherwise valid full-window signal. This measures support, not precise half-window HR or physical frequency stability. Export old half-peak statuses alongside H.
- G = clip(1 - Stage 6 fraction of area jumps >25%,0,1).
- T = clip(Stage 6 mean available inherited tracking confidence,0,1).

For unavailable G or T record the reason and use zero contribution (no renormalization, no imputation as perfect tracking). Preserve raw feature availability flags. Reject nonfinite final score. Compute Q = 0.30*S + 0.30*P + 0.25*H + 0.10*G + 0.05*T. Multiply by 0.8 for known harmonic ambiguity; unknown ambiguity must be explicitly flagged and conservatively receive the same penalty. Keep raw scores and penalty. Do not add a duplicate SNR feature derived from S.

Remove the old hard concentration >=0.15, periodicity >=0.10 and half-frequency difference <=0.25 Hz gates for these experimental variants. Instead require Q>=0.20 as a single provisional minimum and at least two distinct contributing IDs at group level. This is not an automatic relaxation or guarantee of a result. No singleton fallback. Export counts of recovered candidates, which V1 gates they failed, and all candidate score components. The fixed Q floor, component weights and half support definition are exploratory choices, not validated criteria. Do not change them after the run to improve coverage.

## 4. V2-A frequency groups

Reuse V1 grouping logic wherever possible. Build groups around observed resolved peaks using +/-0.10 Hz membership (no transitive frequency chaining). Only Q-eligible IDs enter. Preserve deterministic ordering, tie handling, distinct IDs and duplicate-membership elimination. Group score is sum Q; proposed member weights are Q/sum Q.

Use the existing group rules, including minimum two IDs, 1.20x dominance over the strongest disjoint competitor (singletons can compete), and competing-group ambiguity (reuse exact frozen predicate and record it). When no disjoint alternative exists, preserve the existing unavailable comparison behavior. No forced winner. Export every group, score, membership, runner-up evidence, status and abstention reason.

## 5. V2-B dependence-aware frequency groups

The hypothesis is that many patches with similar raw brightness changes should not automatically count as many independent votes. This does NOT classify those patches as background or prove independence. A true pulse may also induce correlated brightness changes. Keep V2-A as an ablation control.

Use the exact same Q-eligible IDs and frequency groups as A. For each member, take the cached mean R,G,B over the exact window. Divide each channel by its own finite positive temporal mean and subtract one. Compute equal-channel mean (common-mode) trace and linearly detrend it. Compute pairwise zero-lag Pearson correlation on exact shared frames. A degenerate/unavailable trace or invalid correlation is flagged; do not treat unknown as evidence of independence. Do not use reference, ROI or candidate waveform correlation to form redundancy clusters.

For each group with all required traces available, connect pairs with absolute common-mode correlation >=0.80. Connected components are conservative redundancy clusters; export every edge, sign, cluster size, and spatial distances/adjacency if already available. Transitive clustering can over-collapse genuine signals; explicitly discuss this limitation. If required traces are unavailable for any group member, mark that group unsupported for B (no fallback to A); record separately from physiological rejection. A singleton with an available trace can still compete in dominance tests.

A cluster contributes only its maximum member Q to group score. Group score is the sum of these maxima, not sum of every member Q. Require >=2 distinct IDs and >=2 distinct redundancy clusters for selection. Apply the unchanged V1 dominance/ambiguity predicates using B scores and memberships; include all supported competing groups including singletons, and report unsupported competitors separately. Do not claim an absent competitor is evidence of dominance if its score is unavailable; in that case abstain if group choice cannot be resolved conservatively.

For selected groups, distribute each cluster's maximum-Q mass among its members proportionally to their Q, then normalize all masses to sum one. This caps each redundancy cluster's influence without deleting its members. Export cluster masses and per-ID weights. No new motion, global illumination, or chromatic hard rejection, no brightness subtraction, no restriction to face-shaped clusters. Carry the Stage 13.1 leave-one-out brightness, motion and RGB diagnostics into post-freeze comparisons only. This prototype tests one dependence proxy, not a validated background detector.

## 6. Unchanged downstream processing

For each new variant and method, adapt the new selections to the existing Stage 8 input contract without modifying V1 files. Call the existing fusion code, including normalization, anchor choice, sign correction, 0.20 absolute correlation gate, minimum two retained distinct IDs, and retained-weight renormalization. Do not change fusion thresholds or add a filter to rescue a bad frequency group. For B report cluster counts and masses before and after fusion: the unchanged fusion may discard a cluster or concentrate the weight again. Flag any fused B window with fewer than two retained clusters as a diagnostic limitation; do not silently add a new post-fusion gate in this comparison.

Reuse the exact Stage 9 estimator on authoritative valid per-window waveforms. Report resolved HR, unavailable/rejected status and full planned-window coverage. Do not substitute group-center BPM, candidate oracle peaks, ROI HR, reference HR, or a prediction from another overlapping window. Preserve CHROM frame-zero unavailability and all existing complete-window checks.

## 7. Synthetic verification first

Before opening development prediction data, test and log deterministic synthetic fixtures:
- A stable known sinusoidal candidate, inconsistent halves, a weak target peak in both halves with another stronger half peak, no half-band power, negative periodicity, unresolved full peak, missing geometry and harmonic flags.
- Verify half support numerator/denominator, clipping, frequency-grid boundary handling, missing-value flags and score arithmetic independently. Test different FPS, sample counts and grid offsets. Verify no false support from zero power or missing samples.
- Several distinct IDs with true shared candidate frequency but independent common-mode fluctuations; test group recovery and weights.
- Many duplicated/common-mode-correlated nuisance candidates at an incorrect frequency versus a smaller diverse group; compare A and B scores and outcomes. Also test a spatially distributed true pulse with strongly correlated common-mode traces: B may mistakenly suppress it. Test nuisance traces with phase shifts or local variations that evade zero-lag correlation. Report actual success/failure, not just the intended behavior.
- Degenerate common-mode trace, singleton groups, tied scores, near-equal competing groups, invalid timestamps, exact duplicate membership, cluster chains, and order-invariant deterministic grouping.
- Verify capped cluster weights sum correctly, invalid candidates never become valid, and fusion does not fabricate observations. A known coherent sinusoid can be nuisance; no synthetic outcome establishes physiological validity.

Run all existing regression tests plus new tests and save actual logs. Structural tests should assert exact expected arithmetic and decisions under the specified rules. Scientific stress examples may reveal limitations rather than being forced into pass expectations. Do not tune the design until every nuisance example passes.

## 8. Freeze predictions, then retrospective evaluation

Separate prediction and evaluation entry points/processes. The prediction phase must not read ground truth, reference-informed tables or conventional ROI traces. Freeze and hash configurations, selected IDs, groups, weights, fused waveforms, Stage 9 estimates and input provenance for BOTH V2 variants before any reference evaluation. Verify hashes on evaluation entry and exit.

After the freeze, use existing exact stored Stage 10/12B time-weighted HR targets and evaluation policies for the two development recordings only. Do not reread raw reference files unnecessarily. Preserve strict synchronization as unavailable and label nominal-zero results as conditional. Do not optimize offsets, infer physical synchronization, or tune weights/thresholds from errors. Existing conventional face baselines are descriptive comparison only. Never use their locations, frequencies or traces as algorithm inputs.

Report each configuration and method on each grid separately: planned/resolved/evaluable windows, abstention reasons, MAE/RMSE/bias, coverage, exact matched-window errors, and V1 versus V2 coverage/error trade-offs. When V1 POS has no valid window, no matched error improvement can be computed; report any V2 coverage separately. Include common-window comparisons across A/B and methods, and count each recording/window once per comparison. Do not pool the secondary grid with primary or claim overlapping windows are independent. Avoid significance tests or superiority claims from two development recordings. Oracle near-reference recovery may be reported after freeze, explicitly separated from reference-free outputs. Frequency proximity is not proof of tissue signal origin.

## 9. Required outputs and diagnostics

Create a fresh `outputs/stage13_2/` directory (or a new uniquely named run inside it), with:
- `stage13_2_config.json`, input/code manifests, prediction freeze and logs;
- `candidate_evidence.csv.gz` (exact keys, S/P/H/G/T, availability, Q, old gate statuses);
- `frequency_groups.csv.gz`, `redundancy_pairs.csv.gz`, `redundancy_clusters.csv`, `selected_regions.csv`, `window_decisions.csv`;
- variant/method-specific fused waveform and HR tables, with exact Stage 8/9 schemas or clearly documented adapters;
- `reference_informed/` containing conditional and strict evaluation, matched comparisons and oracle diagnostics only;
- plots: V1/A/B selection and coverage, soft evidence distributions, frequency-group score comparisons, redundancy cluster counts, candidate/fused spectra, reference/predicted HR after freeze, exact-frame spatial overlays only when cached, and error/coverage trade-offs;
- `stage13_2_summary.json`, `stage13_2_verification_report.md`, actual regression and synthetic logs, and reproducible commands.

Use saved exact source frames only for overlays; label-map-only diagrams must be labeled as such. Visual/ROI review is retrospective after freeze. Report whether backdrop selection still occurs, whether candidates near reference are recovered, whether wrong groups persist, and whether B suppresses plausible pulse groups. Record actual runtime and memory, preserve all earlier artifacts by hashes, and verify no held-out access, no video decode, no tracking, no reference leakage and deterministic replay.

## 10. Stop and report

Answer: Did soft evidence recover POS candidates and actual estimates? Did B reduce domination by redundant groups, or merely reduce coverage? Did the unchanged fusion preserve the selected group or discard diverse evidence? What conditional accuracy and coverage changes occurred on each development recording? Which failure mechanisms remain uncertain? Include all failed experiments, missing features, unavailable comparisons and deviations. Explicitly state this is exploratory development on two supplied recordings of unverified provenance/synchronization, not a held-out result.

Do not declare a production V2 winner, automatically adopt the best measured configuration, change V1, implement additional filters, optimize using the reference, or run recording_03/04. Stop after the report. Later stages will decide whether to refine selection, test targeted motion/illumination penalties, or revisit tracking before freezing one version for held-out validation.
