# Temporal superpixel rPPG project context

The research question is whether video-only temporal superpixels can preserve enough spatially local pulsatile evidence to estimate heart rate, while reducing reliance on a conventional face crop. A secondary question is where the method loses evidence or follows coherent background motion, illumination, or other nuisance signals. The current archive documents a working pipeline and several negative or mixed development results.

Professor review is the current milestone. V2.07 freezes G2 bounded P1/T0 for offline development HR estimation. On the V2 tracking-free path, SLIC provides per-frame spatial regions and colour groups provide temporal RGB series. Physical synchronization and independent-subject validation remain open. [Professor review summary](Temporal_Superpixel_rPPG/outputs/v2_07_final_reporting/final_research_summary.md)

## Pipeline

| Layer | Implementation and measurements |
| --- | --- |
| Input and inspection | `main.py`, `src/video_loader.py`, and `src/ground_truth_loader.py` inspect decoding, frame provenance, nominal versus decoder timing, and reference row structure. Stage 1 stores evidence for replay. |
| Segmentation | `stage2.py` and `src/superpixel_segmentation.py` initialize whole-frame spatial SLIC. The original target is about 150 superpixels and depends on the saved parameters. Chronological frames can yield changing region geometry. |
| Temporal tracking | `stage3.py`, `src/region_tracker.py`, and `src/temporal_propagation.py` combine optical-flow propagation, spatial overlap, assignment, persistent IDs, and lifecycle checks. Stages 3.1 and 3.2 investigate CUDA flow, adaptive refinement, and bounded label repair. |
| Signal extraction | `stage4.py` and `src/rgb_extraction.py` compute per-region RGB observations and diagnostics from aligned frames and labels. Stages 5 and 6 construct POS and CHROM traces with native availability and score windowed pulsatility, signal properties, and tracking quality. |
| Region selection and fusion | Stages 7 and 8 score and group candidates, account for competition and availability, and combine retained traces by quality. Stage 9 resolves candidate heart-rate spectra and tracks abstentions. |
| Evaluation and control | Stage 10 aligns under declared assumptions and compares frozen rates to reference targets. Stage 11 uses Haar face detection and a conventional central face ROI as a separate comparator. Stage 12 verifies engineering and performs a bounded local pilot. |
| Diagnostic variants | Stage 13 audits gates, background support, spatial pooling, spectral aggregation, nuisance resistance, stable interior support, track lifetime, and reference feasibility. Stage 14 adds supplementary intake, a frozen development pilot, reference-integrity audit, and two waveform-derived contact targets. |

## Reading results

- POS is the primary V2 research method. CHROM is a frozen comparator beginning with V2.03. The V2.03 cache-only screen compared the original POS path with projection filtering before POS alpha estimation on four known development recordings. [V2.03 verification](Temporal_Superpixel_rPPG/outputs/v2_03_pos_analysis/v2_03_verification_report.md)
- Region ID persistence measures tracking continuity. Pixel support can still drift or cross anatomical boundaries. Flow confidence, accepted-match overlap, boundary erosion, and fixed cohorts each answer different questions.
- POS and CHROM depend on valid temporal support, window membership, and sampling. Missing samples, CHROM edge weights, near-harmonic alternatives, and overlapping evaluation windows affect interpretation.
- A group of frequency-consistent regions can come from correlated nuisance or background. Coverage, frequency proximity, and conditional matched error are separate measures. Keep rejected and unsupported windows visible.
- Use Stage 10’s time-weighted reported-HR construction only with its documented policy. The historical nominal-zero and later first-timestamp-rebased comparisons are exploratory. Physical synchronization is still unverified and strict accuracy is unavailable.
- The Stage 14 pilot identifier is provisional. Provider reader, subject/session pairing, and acquisition clocks still need verification. The development recordings support error analysis and method triage. Their overlapping windows do not provide independent-subject validation.

## Operating environment

The project uses Python, NumPy, SciPy, Matplotlib, and OpenCV. Windows Media Foundation was the working decoder for the original AVI. `requirements.txt` records the CPU environment. `requirements.cuda.txt`, `build_opencv_cuda.ps1`, and `cuda_smoke.py` describe the local CUDA build and device check. The historical CUDA build had no usable Haar detector, so the conventional baseline uses the separate working CPU environment where documented.

Start with the workflow, commands, and stage-specific arguments in [the project README](Temporal_Superpixel_rPPG/README.md). See [PROJECT_STRUCTURE.md](PROJECT_STRUCTURE.md) for file locations, [DATASET_MANIFEST.md](DATASET_MANIFEST.md) for input layouts, and [RESEARCH_LOG.md](RESEARCH_LOG.md) for the experiment sequence.
