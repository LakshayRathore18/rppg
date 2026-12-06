# Current research task

The completed implementation and its historical evidence form the baseline archive. This setup ends at review. The proposed colour-grouped superpixel study has no implementation, new runs, or measured outcomes.

## Proposed study, pending approval

1. Define a reference-free grouping rule before implementation. Compare adjacency-constrained groups built from robust colour descriptors or temporal colour consistency with frozen V1. Specify colour space, normalization, distance, thresholds, group-size limits, and handling of unavailable RGB support.
2. Start with small synthetic controls and explicitly approved cached development data. Isolate grouping from changes to the tracker, POS/CHROM, signal-quality thresholds, evaluation windows, and reference policy. Decide in advance whether grouping acts before extraction or during selection.
3. Test failure cases observed in the archive. Measure grouping across background/subject boundaries, illumination-driven consensus, transient faces or occlusion, tracking churn, boundary-pixel mixing, small groups, and duplicates in the physiological frequency band.
4. Freeze the exact variants, eligible inputs, coverage denominators, planned windows, paired comparisons, and promotion criteria before reference access. Report resource use and abstentions alongside matching and signal results. Do not use clinical or independent-validation language without supporting evidence.

The current scientific bottlenecks are uncertain correspondence, low-frequency nuisance, and uncertain reference clocks and identity. Colour similarity could improve spatial grouping or amplify shared illumination and backgrounds. Both are hypotheses. Use [LATEST_RESULTS.md](LATEST_RESULTS.md) and the [Stage 13.1 failure analysis](Temporal_Superpixel_rPPG/outputs/stage13_1/stage13_1_verification_report.md) to define controls before any run.
