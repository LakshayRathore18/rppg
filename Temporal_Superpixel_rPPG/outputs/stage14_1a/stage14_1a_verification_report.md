# Stage 14.1A · Independent dataset intake

**Pilot selection stopped.** 3 of 4 pairs passed structural intake. 0 met all eligibility gates. Selected pilot: none.

The local README describes a manual download and asks for placeholder folders to be renamed. No provider subject/session mapping or download receipt was supplied. The provider describes 42 Dataset 2 recordings shared for research, a Logitech C920 at nominal 30 FPS and 640 × 480, a CMS50E reference and a time-sensitive math task. The provider requests citation of Bobbia et al. The local consent and authorized-use basis, redistribution terms and acquisition metadata remain undocumented. [UBFC-rPPG provider page](https://sites.google.com/view/ybenezeth/ubfcrppg)

| Folder | Header video | Prefix decoded | Reference row lengths | Video / reference span (s) | Δ span (s) | Extraction (min / MiB) |
|---|---|---:|---|---:|---:|---:|
| subject_01_placeholder | 640 × 480, 29.591 FPS, 2020 frames | 8 | [2020, 2020, 2020] | 68.231 / 68.269 | 0.038 | 54.9 / 86.8 |
| subject_02_placeholder | 640 × 480, 29.933 FPS, 2046 frames | 8 | [2046, 2046, 2046] | 68.320 / 68.232 | -0.088 | 55.6 / 87.9 |
| subject_03_placeholder | 640 × 480, 29.748 FPS, 2034 frames | 8 | [2034, 2034, 2034] | 68.341 / 68.366 | 0.025 | 55.3 / 87.4 |
| subject_04_placeholder | 640 × 480, 29.505 FPS, 2016 frames | 8 | [2016, 2016, 2016] | 68.292 / 68.329 | 0.037 | 54.8 / 86.6 |

The video span is the nominal first-to-last frame interval, (frames − 1) / FPS. Nominal container duration, frames / FPS, is in the inventory. The MSMF check decoded up to eight sequential frames per video. Middle and tail frames were outside the check. Reference row counts, numeric validity and interval statistics are in the manifest. Seconds are interpreted under the expected Dataset 2 three-row format. Local clock origins and mapping are unknown.

SHA-256 checks found 0 matching pairs across 22 comparisons. Distinct hashes do not establish distinct subjects or sessions. Re-encoding can change hashes. Recordings 03 and 04 were represented only by their archived fingerprints.

Similar spans and matching counts supply no physical alignment evidence. Strict evaluation requires independently documented clock mapping, shared trigger or calibration, and evidence accounting for offset, drift and sensor/filter latency. The historical conditional nominal-zero policy also requires a justified common origin. No such origin was supplied for these pairs. A bounded decoder probe does not validate the Stage 5 native processing clock.

Stage 12B measured 3342.6 seconds and 88.1 MiB for extraction of 2,050 frames at 640 × 480. Extraction runtime and artifact bytes scale linearly with frame count × native pixel area; Stage 12B hardware and settings assumed. Estimates exclude existing source files and future comparator outputs. Available disk space was 19.34 GiB.

## Pilot eligibility

Stage 13.7 provider subject key (trimmed, lexicographic), then provider session key within condition. Prefer the frozen steady and slow-translation roster. Use its first recording for a one-recording pilot, without waiving the two-subject comparison minimum.

The frozen provider-key order takes precedence over shortest-workload ordering. Placeholder folder numbers cannot stand in for provider keys. No provisional recording was nominated.

- Provider subject/session mapping and separation from development and held-out subjects are unverified.
- Download source receipt, consent or permission basis, and authorized uses for the local pairs are undocumented.
- Native frame acquisition timestamps and Stage 5 clock compatibility are unverified.
- Clock policy, compatible adapter freeze, reviewer-approved roster and prediction allowlist are pending.
- Video prefix or reference structural validation did not pass.
- subject_03_placeholder has 1 duplicate reference timestamp(s).

Supply provider identity and permission records and clock documentation for review before Stage 14.1B.

## Verification

- Passed. Synthetic reference shape, numeric validity, duplicate and backward timestamps.
- Passed. Synthetic equal, distinct and missing fingerprints.
- Passed. Synthetic provider-key/session ordering, whitespace trimming and exclusion.
- Passed. Live manifest fields, eligibility consistency, pair coverage and order invariance.
- Passed. Live unchanged size/mtime snapshot, frozen output SHA-256 and raw input SHA-256; held-outs receipt-only.

Checked 367 prior sealed output hashes with 0 archive mismatches. Intake elapsed 32.8 seconds before summary and report writes. No signal extraction, rate prediction, or reference evaluation ran.
