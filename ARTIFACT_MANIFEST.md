# Artifact manifest

The Git archive keeps stage-native paths for reports, configuration snapshots, verification logs, compact metrics and comparisons, predictions, and a representative set of reviewed figures. Local run directories retain additional files used by the original computations.

| Local-only artifact | Purpose | Reconstruction or source |
| --- | --- | --- |
| Source recordings and reference streams | Canonical original video and physiological inputs | Use the real local originals or obtain the corresponding permitted provider material. Verify path, identity and expected digest against the approved manifest. See [DATASET_MANIFEST.md](DATASET_MANIFEST.md). |
| `label_maps/`, `validity_maps/`, `*.npy`, and `*.npz` | Numeric segmentation labels, propagated support, validity masks, and compact internal arrays | Use the saved Stage 2 or Stage 3/3.1/3.2 configuration, compatible decoder, and corresponding stage command in the [project README](Temporal_Superpixel_rPPG/README.md). Preserve frame membership and shape. |
| Dense RGB, candidate, and signal caches | Per-frame colour and signal sequences used by downstream stages | Stage 4 rebuilds aligned RGB; Stages 5–8 construct candidate traces and replay scoring and fusion. Verify input hashes and retained timestamps before reuse. |
| Compressed CSV series and oversized CSV/JSON diagnostics | High-volume per-sample, event, map, or trace evidence | Consult the source report and reproduce from its approved upstream checkpoint and output settings. Compact aggregate, matched, and prediction exports provide many comparisons directly. |
| Stage 12B and Stage 14.1B native extraction caches | Pilot extraction checkpoints and sealed native-frame evidence | Follow the original stage prompt, report, and access rules. Verify fingerprint, frame provenance and input/output seals. Rebuild only with experiment approval. |
| Source movies, rendered MP4s, and dense image sequences | Motion inputs and frame-by-frame visual evidence | Use the local video or the stage-specific saved preview/export command. Representative images and motion overlays are indexed in [VISUAL_INDEX.md](VISUAL_INDEX.md). |
| `.venv/`, `.venv-cuda/`, `.cuda-build/`, and Python bytecode | Interpreter environments, compiled OpenCV/CUDA, and local runtime cache | Recreate environment from the pinned requirements and [CPU/CUDA setup](Temporal_Superpixel_rPPG/README.md). Verify the backend with `cuda_smoke.py` when applicable. |
| Duplicate, transient, or interrupted artifacts | Local debugging, recovery, and operational evidence | Look for the corresponding archived report, log, receipt, or canonical copy. Interrupted attempts may lack complete inputs or figure sets. |

V2.05 retains the complete spatial and face caches, traces, spectra, and the first seal attempt locally. The V2.05 checkpoint and recovery receipts record their exact hashes and the byte-for-byte prediction replay.

## Archive selection and verification

- File types stay narrowly scoped. The root `.gitignore` keeps inputs and cache formats local. The nested output `.gitignore` records exact reviewed figures and text exceptions. Add new figure paths only after review, and keep the repository private.
- The archive selected representative images across historical stages, using at most 16 per output family and generally at most eight in one image directory. Full frame series remain local. The size screen capped text diagnostics at 1 MiB and most images at 2 MiB, with up to 4 MiB for reviewed montages.
- Byte-identical outputs were archived once. Original reports and links were preserved. A link to an omitted image, duplicate, raw stream, or local cache may need the original workspace.
- For verification, use the archived commands, test logs, summaries, and digest receipts. Run only authorized reproductions in fresh local output directories, and stop if the data, decoder, backend, or expected seal differs.

V2.07 archives the reporting-only script, aggregate and row-provenance tables, source receipt, Markdown review materials and derived figures. Its SHA-256 manifest seals all package files. The local overlay paths in the visual index remain subject to the original permissions. [V2.07 verification](Temporal_Superpixel_rPPG/outputs/v2_07_final_reporting/final_verification_report.md)
