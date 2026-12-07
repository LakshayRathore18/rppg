# Dataset manifest

These entries are Markdown placeholders for inputs kept on the research machine. Paths are relative to the workspace root. Resolve and verify the actual inputs locally before an approved run.

| Recording or group | Local video and reference placeholders | Observed metadata and access |
| --- | --- | --- |
| Original development recording | `vid.avi` and `ground_truth.txt` | Original AVI, 640 × 480, 1,368 decoded frames, about 29.609 FPS. Three reference rows with 1,368 samples each, one duplicate timestamp, and a 46.234 s reference span. |
| Optional original default layout | `Temporal_Superpixel_rPPG/dataset/subject1/vid.avi` and `Temporal_Superpixel_rPPG/dataset/subject1/ground_truth.txt` | The loader can resolve this layout. The original inspected pair resides at the workspace root. |
| Local development pilot | `datasets/recording_02/vid.avi` and `datasets/recording_02/ground_truth.txt` | Stage 12B recorded 2,050 frames at 640 × 480. Local provenance and physical synchronization are unverified. Primary and secondary 20 s grids have five planned windows each. |
| Held-out local recordings | Corresponding pairs under `datasets/recording_03/` and `datasets/recording_04/` | Held out. Archive setup did not inspect or decode these recordings. Prior inventory and digest references are historical evidence. |
| Supplementary UBFC development intake | `datasets/UBFC_new/subject_<NN>_placeholder/vid.avi` and `ground_truth.txt` in the same folder | Four local placeholder pairs were inspected historically. Their headers reported 640 × 480 and about 29.5–29.9 FPS. Placeholder names do not establish provider identity. |
| Provisional supplementary development pilot | `datasets/UBFC_new/subject_04_placeholder/vid.avi` and `ground_truth.txt` in the same folder | Stage 14.1B processed this pair under separate provisional authorization. The header reported 640 × 480, 2,016 frames, and 29.505 FPS. Identity, reader, and clock mapping remain unverified. |
| V2.05 supplementary transfer | `datasets/UBFC_new/subject_02_placeholder/vid.avi` and `ground_truth.txt` in the same folder | The user confirmed the official source and academic research-use permission for this exact pair. Both local files matched the Stage 14.1A sizes and SHA-256 fingerprints. Provider subject/session identity, subject independence, and physical synchronization remain unverified. |

## Reference and timing

- The expected text format has three whitespace-separated numeric rows of equal length in the order contact PPG, reported HR in BPM, and timestamps in seconds. Validate finite values, lengths, ordering, duplicates, time units, support brackets, and gaps before evaluation.
- Preserve original scale and ordering. A plausible duration and matching counts cannot verify frame/sample pairing, offset, drift, latency, or shared clock origin. The original record and the pilot have separate documented timing diagnostics.
- Use source video FPS and saved decoder provenance explicitly. The project has used MSMF to decode AVI on Windows. Freeze the evaluation policy and prediction hashes before opening physiological measurements.
- The supplementary provider information describes UBFC-rPPG Dataset 2, nominally 30 FPS at 640 × 480 with a CMS50E contact device. Record the provider subject/session mapping, acquisition and timing evidence, applicable terms, and input fingerprints in the approved local manifest before new use.
- The private archive includes selected derived figures and approved participant images. Keep source video, raw reference streams, source archives, and undistributable inputs in approved local storage.

Historical provenance and qualified claims are documented in [Stage 1 inspection](Temporal_Superpixel_rPPG/outputs/stage1/stage1_verification_report.md), [Stage 12B pilot verification](Temporal_Superpixel_rPPG/outputs/stage12/12b_20261203/recording_02/verification_report.md), and [Stage 14.1A intake](Temporal_Superpixel_rPPG/outputs/stage14_1a/stage14_1a_verification_report.md).
