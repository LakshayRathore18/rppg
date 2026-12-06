# Stage 13.4 — Literature-guided rPPG recovery experiments

## Scope

Execute only after Stage 13.3 spatial-pooling results are frozen. Do not interrupt that experiment. This is a bounded development study on the original recording and recording_02, not held-out validation. V1, V2-A, V2-B and Stage 13.3 outputs remain immutable. Do not access recordings 03/04, run video decoding, SLIC, optical flow, or install/rebuild OpenCV. Use existing RGB/candidate caches, maps, metadata, and historical predictions. If a necessary cache or source detail is missing, document the blocker rather than silently substituting an algorithm.

The objective remains full-frame, face-independent temporal-superpixel rPPG. No face ROI, landmarks, fixed skin-colour threshold, pretrained model, reference HR, or reference PPG may enter prediction. Historical face-ROI results and reference values are permitted only after the prediction freeze for retrospective evaluation. The two development recordings have unverified synchronization and provenance. Preserve strict and conditional nominal-zero evaluation policies. Do not tune frequency bounds to observed HR.

## Literature to inspect and cite

- Bobbia et al., Real-Time Temporal Superpixels for Unsupervised Remote Photoplethysmography (2018), especially sections 2.2, 2.3 and 3.2: https://openaccess.thecvf.com/content_cvpr_2018_workshops/papers/w27/Bobbia_Real-Time_Temporal_Superpixels_CVPR_2018_paper.pdf
- Bobbia et al., Unsupervised skin tissue segmentation for remote photoplethysmography (DOI 10.1016/j.patrec.2017.10.017): https://doi.org/10.1016/j.patrec.2017.10.017
- Wang et al., Algorithmic Principles of Remote PPG: https://doi.org/10.1109/TBME.2016.2609282
- rPPG-Toolbox POS reference implementation: https://github.com/ubicomplab/rPPG-Toolbox/blob/main/unsupervised_methods/methods/POS_WANG.py
- Wang et al., Amplitude-selective filtering for remote-PPG (2017), Algorithm 1 and section 4.3: https://pmc.ncbi.nlm.nih.gov/articles/PMC5480591/
- Wang et al., Unsupervised Subject Detection via Remote PPG (2015): https://pubmed.ncbi.nlm.nih.gov/26186760/

Record which source details were actually verified, source version/commit if available, and every implementation deviation. Do not call these experiments an exact IBIS or VPS reproduction. The 2018 paper's SNR equation uses a decibel ratio but its weight equation explicitly uses 10**SNR; this is not the conventional dB-to-power conversion 10**(SNR/10). Distinguish both, do not silently fix it, and use stable numerical exponentiation.

## 1. Pre-register the limited experiment before prediction

Read Stage 5–9, 12B, 13.1–13.3 code/configuration/reports. Verify candidate filtering, overlap-add counts, RGB ordering, exact timestamps, validity masks, and source identities. Stage 5 reported no shared POS postfilter, while CHROM filtered its projections. Stage 6 computes autocorrelation on linearly detrended candidate traces. Thus broadband noise may reduce POS periodicity independently of in-band peak quality. Confirm this from the actual code, not just the reports.

Use the original recording's primary grid and recording_02's primary and secondary grids separately. Keep the same complete 20-second windows and exact sample membership. Do not patch frame-zero CHROM gaps or join disjoint tracks. Use fixed inputs, deterministic ordering and immutable output directories. Choose the configurations below before seeing new evaluation results. If Stage 13.3 has a pooled cache, document its frozen result; do not pick an oracle-best pool or combine overlapping pools as independent votes. Primary comparisons use S1 single-superpixel RGB/candidates, so each change can be isolated. Pooling can be evaluated separately later.

## 2. Experiment F — Filtering and periodicity (cached candidates)

F0: exact historical candidate and downstream replay.

F1: apply one common zero-phase SOS Butterworth bandpass (prototype order 2, 0.7–3.5 Hz single-pass cutoffs, explicit padding) to both POS and CHROM candidate streams, independently within each contiguous valid run. Preserve validity, no interpolation. Declare a minimum run length adequate for filtering and track edge effects; do not fabricate padding observations. This is an experimental common postfilter, not identical to the toolbox's 0.75–3 Hz filter. Recompute Stage 6 features and run unchanged V1 selector/fusion/HR estimator. Do not modify Stage 7 thresholds. Retain raw candidates separately.

Compare out-of-band power, in-band peak frequency, periodicity, half-window support, resolved counts, passed-gate counts, group selection and fused outcomes. The filter itself induces autocorrelation and can make noise appear periodic, so also report synthetic band-limited noise and nuisance controls. Check whether 45 BPM or other near-band-edge peaks correspond to edge leakage or trend. No narrowing the band based on reference values.

## 3. Experiment H — Paper-inspired harmonic weighting and fusion

Use identical F1 streams and exact eligibility. This branch bypasses the custom Stage 7 minimum group size, dominance and hard periodicity gates, and Stage 8 anchor correlation gate. It is a separately labelled comparator, not a replacement for V1.

For each valid track, obtain a reference-free fundamental-frequency hypothesis from the existing spectral estimator (record the ambiguity). Compute in-band power near the hypothesized fundamental and its second harmonic, using the union of ±0.10 Hz neighborhoods intersected with the existing 0.7–3.5 Hz band. Never double count bins, invent harmonics outside the available band, or treat a missing second harmonic as proof against pulse. Report fundamental-only and harmonic-available populations. This fixed tolerance and band adapt the paper to our existing protocol, rather than claiming the authors used these exact settings.

Calculate the harmonic-to-residual power ratio and decibel score with explicit finite power floors and saturation flags. H1 uses normalized linear power-ratio weights (stable equivalent of 10**(SNR_dB/10)). H2 is a diagnostic using the printed 2018 weighting (10**SNR_dB) with log-space normalization. Report effective contributor count, maximum weight, and saturation. Do not select one convention after viewing target errors. Use all eligible resolved nondegenerate traces, preserving missing samples and windows. First use mean-removed, unit-RMS traces with natural polarity; report raw-amplitude weighted and sign-aligned versions as separate, clearly marked diagnostics only if feasible. Never align to the reference. Natural polarity cancellation is a genuine possible failure. Require at least two contributing traces for a primary estimate; report any one-region dominance. Apply the frozen HR estimator without forcing peaks. No top group winner or reference-frequency weighting.

H3: phase-insensitive weighted average of normalized candidate PSDs using H1 weights, followed by the same frequency peak resolution policy. This branch predicts rate only, not a fused waveform. Report it separately so it cannot be misrepresented as rPPG waveform recovery. Use same bin grid and in-band normalization; report all candidate and aggregate peaks, including competing peaks. Do not claim agreement equals physiology.

## 4. Experiment A — Amplitude-selective prefilter (cached raw RGB)

Implement the published ASF idea as a separate branch before POS/CHROM. Read Algorithm 1 and its Fourier scaling carefully: normalized fractional RGB, FFT coefficients divided by length, R-channel amplitude threshold, same frequency weights on all channels, conjugate symmetry, correctly scaled inverse FFT and original DC restoration. Test roundtrip identity with all weights=1; do not accidentally introduce a 1/N gain from FFT convention. Use paper defaults of 128 samples, a_max=0.002, delta=0.0001 as one fixed initial setting (not a universal physiological limit). Document overlap-add, boundary handling, minimum support, DC treatment and exact weight treatment at zero amplitude. Preserve the original RGB table and validity; do not bridge gaps. No face mask or target-frequency fit. Apply ASF before the existing POS/CHROM extractors, then the same F1 postfilter and H1 fusion. Compare to F1+H1, isolating prefiltering. Do not run a parameter sweep. The source ASF experiments used skin-region traces; benefits on full-frame superpixels are unproven.

If a verified ASF implementation is not feasible, omit A and report why. No invented implementation claimed as published.

## 5. Synthetic controls (required before real prediction)

- Known weak RGB pulse plus independent broadband noise; check recovery without a reference at prediction time.
- Strong periodic common-mode intensity with no pulse; record false acceptance and frequency.
- Genuine shared pulse across many adjacent regions; verify a method does not automatically reject it for sharing a frequency.
- Weak pulse plus stronger periodic artifact in a different band; test ASF amplitude attenuation, not arbitrary removal of frequency bands.
- Pulse and nuisance at the same frequency; demonstrate identifiability limitations, not guaranteed rejection.
- Near-edge trend and harmonic-dominant pulse, spectral peak ties, no harmonic in-band, negative polarity, constant traces, missing samples and short runs.
- Fourier roundtrip and filter reproducibility; exact timestamps and deterministic results.

## 6. Freeze and evaluate

Prediction phase may access only whitelisted development caches, source/config and no reference-derived oracle tables, face ROI or target values. Hash predictions/config before reference evaluation. Evaluation uses existing time-weighted reference windows and conditional nominal-zero policy; strict errors remain blank when synchronization is unavailable. Reconcile unchanged V1 results. Keep all failed windows and their reasons. Report per-recording/grid/method coverage, valid-window MAE/RMSE/bias, exact matched-window errors and count, and proportion of all planned windows with error <=5 BPM (conditional on assumed synchronization). Do not assign zero error to abstentions. Report coverage/error jointly; no significance tests from overlapping windows. Report spectral peak distributions, candidate eligibility, score/fusion weight concentration and failure mechanisms. Use Stage 13.3 results only as a separate frozen comparison. Retrospective spatial review must label missing exact frames and distinguish visible backdrop from merely outside-ROI.

## 7. Output and stop

Create outputs/stage13_4/ (or fresh suffix) with frozen_config.json, source_notes.md, prediction_freeze.json, candidate/filter diagnostics, harmonic/weight diagnostics, synthetic test receipts, waveform and PSD tables, coverage and matched comparisons, plots, input/output digests and stage13_4_verification_report.md. Run regression tests and verify prior hashes. Record runtime. Summarize which of F1, H1/H2/H3 and A helped or hurt and why, including any failure to recover signal. Do not pick a final algorithm solely from the smallest error on these two development videos. No new tracking runs, held-out validation, threshold tuning, or combined search over all parameters. Stop for review.

If no branch improves evidence, recommend a separately authorized 20–30 second stable-pixel/IBIS tracking comparison with known synthetic pulse and independent nuisance controls. Author's temporal code: https://github.com/xapha/IBIS_Temporal . That is not part of this run.
