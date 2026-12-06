# Project structure

```text
rppg_btp/
  AGENTS.md                       Research approvals, boundaries, and publication workflow
  PROJECT_CONTEXT.md              Methodology, architecture, and limitations
  RESEARCH_LOG.md                  Chronological results and links to original evidence
  LATEST_RESULTS.md                Stage 14 findings and interpretation
  CURRENT_TASK.md                  Review status and prospective colour-grouping study
  VISUAL_INDEX.md                  Selected archived research figures
  DATASET_MANIFEST.md              Dataset paths, formats, and access boundaries
  ARTIFACT_MANIFEST.md             Local-only artifacts and reconstruction instructions
  stages/                         Original executable-stage prompts and design notes
  research_progress_visuals_prompt.md
                                  Specification for the existing progress figures
  Temporal_Superpixel_rPPG/
    README.md                     Detailed run instructions and historical observations
    main.py, stage*.py            Stage entry points from inspection through Stage 14.1E
    benchmark_stage*.py          Engineering benchmarks and review entry points
    build_opencv_cuda.ps1        Local CUDA OpenCV build
    requirements*.txt            CPU and CUDA dependency pins
    src/                          Segmentation, tracking, signals, selection, evaluation
    tests/                        Synthetic, unit, regression, and pilot tests
    outputs/                      Local full results and Git archive of reviewed artifacts
      stage1 ... stage12/         Inspection, tracking, signals, calibration, and pilots
      stage13_*/                  Failure analysis and controlled recovery studies
      stage14_1*/                 Intake, sealed predictions, audit, and waveform targets
      progress_visual_summary/    Method and failure summary figures
      research_progress_share/    Annotated figures and provenance
    dataset/                     Optional local dataset layout (excluded)
  vid.avi, ground_truth.txt      Original development source and reference (excluded)
  datasets/                      Additional recordings and provider data (excluded)
  .venv/, .venv-cuda/, .cuda-build/
                                  Local environments and build output (excluded)
```

Existing stage directories and filenames are retained so archived tables, figures, prompts, and reports can cross-reference one another. Reports may refer to local-only inputs, animations, per-sample arrays, or other unarchived diagnostic images. The placeholders in [DATASET_MANIFEST.md](DATASET_MANIFEST.md) and the inventory in [ARTIFACT_MANIFEST.md](ARTIFACT_MANIFEST.md) describe those dependencies.
