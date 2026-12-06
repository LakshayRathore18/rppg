# Stage 14.1A — Independent Dataset Intake and Verification

## Objective
Verify the newly downloaded UBFC-rPPG Dataset 2 recordings and select one pilot recording using a deterministic metadata-only rule. Do not perform signal extraction or heart-rate estimation in this stage.

Project: `C:/CODING/rppg_btp/Temporal_Superpixel_rPPG/`
New dataset root: `C:/CODING/rppg_btp/datasets/UBFC_new/`
Output: `outputs/stage14_1a/` (use a fresh suffix if this directory already contains results).

## 1. Read existing protocol and preserve prior work

- Locate and read the Stage 13.7 independent development protocol, intake manifest template, frozen comparator definitions and verification report.
- Preserve V1 and every Stage 13 experimental branch, configuration, prediction and report. Do not change any existing algorithm or threshold.
- Keep recording_03 and recording_04 held out. Do not open their physiological data or decode their videos. Use existing inventory hashes for duplicate checks only.
- Use the existing Python environments and known working decoder backend. Do not install unnecessary dependencies.

## 2. Inventory new recordings

Enumerate the actual subject folders under `UBFC_new/`. For each folder:

- Record its exact downloaded subject name and original source identity. Flag placeholder names or missing provenance; do not invent subject identities.
- Verify that `vid.avi` and `ground_truth.txt` exist and are nonempty. Report unexpected or missing files.
- Record absolute paths, file sizes and SHA-256 hashes.
- Check for identical video or reference file hashes among new recordings and against previously archived dataset hashes. Distinct hashes alone do not establish distinct subjects or sessions; re-encoding can change hashes. Flag unresolved subject identity and do not describe such recordings as confirmed independent subjects.
- Record the official source (https://sites.google.com/view/ybenezeth/ubfcrppg), actual download provenance if documented, applicable dataset permissions and any missing acquisition documentation. Do not assume official provenance simply from the folder layout.

## 3. Validate video and reference structure

- Check video readability, decoder backend, native resolution, reported FPS, frame count and duration. Distinguish container/header metadata from observed decoding checks. A bounded first/last-frame or sequential-prefix check is sufficient for intake; report what was actually verified and do not claim full decode validation.
- Validate the ground-truth file structure using a read-only intake validator. Record row lengths, sample counts, timestamp units, first/last timestamp, duration, monotonicity, duplicates, nonfinite counts and clock interval statistics. Only export structural validity and timing metadata, not physiological samples, HR summaries or plots. If timestamp interpretation is ambiguous, flag it rather than guessing.
- Compare video and reference durations and sample counts. Do not infer physical synchronization from equal lengths or similar durations. Preserve the historical distinction between strict synchronization and conditional nominal-zero evaluation. Record the independent evidence required for strict evaluation, or mark it unavailable.
- Keep reference values out of pilot selection and all proposed-method inputs. If parsing physiological columns is needed to check format or finite values, isolate that validation and export only pass/fail or structural counts.

## 4. Estimate workload and select a pilot

- Estimate per-recording runtime and storage from historical Stage 12B measurements and the new video frame counts/resolution. Label these as estimates, state the scaling assumption and report available disk space if accessible.
- Apply the Stage 13.7 intake gates. Exclude missing, unreadable, duplicate or otherwise ineligible pairs from automatic processing; explicitly flag uncertain independence/provenance and do not silently approve it.
- Select one eligible pilot using a deterministic metadata-only rule: shortest estimated processing workload (native frame count for equal resolution), with natural subject-folder ordering as the tie-breaker. If Stage 13.7 already freezes a different selection rule, use that rule instead and document it. No HR values, signal quality or performance may influence the selection.
- If no recording meets the required gates, stop and report the exact blockers. A provisional pilot recommendation can be listed separately if appropriate, but is not approval to process it.

## 5. Deliverables

Save in the fresh Stage 14.1A output directory:

- `independent_development_manifest.json`: recording IDs, paths, hashes, structural metadata, provenance and identity status, clock/synchronization evidence, permissions, eligibility and blockers.
- `dataset_inventory.csv`: one row per recording with comparable metadata and estimated processing/storage costs.
- `duplicate_check.csv`: comparisons against new and archived recording fingerprints, with identity limitations.
- `pilot_selection.json`: frozen selection rule, eligible population, selected pilot (or null), justification and unresolved gates.
- `stage14_1a_summary.json`: totals, integrity results, runtime and recommended next step.
- `stage14_1a_verification_report.md`: concise human-readable report, per-recording table, duplicate checks, synchronization limitations, workload estimates, pilot selection and exact blockers.

Check manifest completeness, deterministic pilot selection, duplicate detection, timestamp validation, and the held-out restrictions. Use lightweight synthetic fixtures or existing tests where useful. Record the tests actually run and their outcomes. Verify that prior frozen artifacts and dataset files remain unchanged; use existing archival receipts for held-out files rather than opening their contents.

## 6. Stop boundary

This is intake only. Do not run SLIC, optical flow, temporal superpixel tracking, RGB extraction, POS/CHROM, region selection, fusion, HR prediction or reference accuracy evaluation. Do not process recordings 03/04. Do not modify the algorithm or tune parameters against ground truth.

The future frozen comparison includes V1, T20 equal, 8-second T-long/T-all/T-new with equal and bounded weighting for POS and CHROM separately, and conventional face ROI controls, subject to compatibility and the Stage 13.7 protocol. Do not execute those comparisons now.

Stop after generating the verification report. Print the output paths, eligibility counts, proposed pilot and any blockers for review before Stage 14.1B.
