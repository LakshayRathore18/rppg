# Stage 12B post-run verification

All 2,050 frames were tracked once. The first resume rejected a command-provenance mismatch. The corrected resume verified and reused the extraction checkpoint. During final report generation, the report reader looked for the selected frequency span in the window table. The corrected reader joins the existing frozen selection table by grid, window and method. The second resume reused the completed prediction and evaluation artifacts.

The pilot's test log records 138 passing tests. A final regression run after the resume and report-reader corrections passed 139 tests. A subsequent resume verified the completed extraction and evaluation checkpoints and returned without writing another attempt.

## Retrospective visual review

The primary [10,30) and secondary [1,21) superpixel CHROM overlays visibly highlight multiple backdrop tiles. Both windows produced an HR estimate. The secondary [41,61) overlay also shows backdrop tiles, and fusion rejected the window. These examples are consistent with the poor conditional CHROM accuracy and show that selected spatial support can include non-skin background. The overlay observations do not identify the physical source of the spectral peaks.

[Primary resolved example](evaluation_01/plots/selected_region_overlays/primary_1_superpixel_chrom_0598.png) · [Secondary resolved example](evaluation_01/plots/selected_region_overlays/secondary_0_superpixel_chrom_0329.png) · [Secondary fusion rejection](evaluation_01/plots/selected_region_overlays/secondary_4_superpixel_chrom_1525.png)
