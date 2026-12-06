# Temporal Superpixel rPPG research progress

## Recommended four-file send order

1. [01 · Full-frame SLIC superpixels](01_full_frame_superpixels.png)
2. [02 · Temporal tracking](02_temporal_tracking.png)
3. [05 · Illustrative V1 POS result](05_successful_region_selection.png)
4. [07 · Failure and primary-grid results](07_failure_and_results.png)

The figures and [contact sheet](contact_sheet.png) include identifiable video frames. Confirm that the dataset terms and participant permissions allow sharing with the intended recipients before sending those images externally.

## Message for the project team and professors

The full-frame superpixel pipeline now runs from segmentation and tracking through local RGB extraction, POS and CHROM candidate generation, region selection, fusion and heart-rate estimation. A conventional Haar face crop runs as a separate baseline. One original-recording V1 POS window estimated 111.035 BPM against 112.524 BPM reported HR. Performance varied across windows. In recording_02, the superpixel POS branch produced estimates in 0 of 5 primary windows, and superpixel CHROM resolved 4 of 5 with a conditional mean absolute error of 30.205 BPM. The face ROI had conditional mean absolute errors of 1.394 BPM for POS and 1.445 BPM for CHROM on its resolved windows. Physical synchronization is unverified, so the errors are conditional on assumed nominal-zero alignment.

The overlays show that the selector can retain backdrop regions. Region support can also shift over time even when an ID persists, and a strong spectral peak alone leaves the signal source uncertain. Stage 13.2's selection variants did not improve on V1, and Stage 13.3's local pooling gave mixed candidate quality. The completed literature-guided Stage 13.4 study found that H2 produced estimates in 24 of 26 planned method-windows, with 5 within 5 BPM of the conditional reference. The frozen V1 replay produced estimates in 11 of 26, with 1 within 5 BPM. Those counts span two development recordings with overlapping windows and two grids that share observations. The experiments remain exploratory, and the evidence leaves waveform origin and a final method unresolved. [Stage 13.2 report](../stage13_2/stage13_2_complete/stage13_2_verification_report.md) · [Stage 13.3 report](../stage13_3/stage13_3_complete/stage13_3_verification_report.md) · [Stage 13.4 report](../stage13_4_verified/stage13_4_verification_report.md)

## Captions and provenance

### 01 · Full-frame SLIC

**Caption.** The cached first frame of recording_02 and its full-frame SLIC initialization map show 145 regions against a target of approximately 150.

**Example.** Frame 0000 at 0.000 s, 640 × 480 pixels. At initialization the tracker assigns the local labels directly as the first persistent IDs. Colours visualize numeric IDs.

**Sources.** [Cached pixels](../stage12/12b_20261203/recording_02/extraction_01/pixels_0000.png) · [Numeric frame chunk](../stage12/12b_20261203/recording_02/extraction_01/label_maps/chunk_000000_000049.npz) · [Frame and label hashes](../stage12/12b_20261203/recording_02/extraction_01/frame_provenance.csv) · [Stage 12B configuration](../stage12/12b_20261203/recording_02/stage12_config.json)

### 02 · Temporal tracking

**Caption.** Three consecutive numeric maps from recording_02 show how the footprints assigned to persistent IDs 21, 60 and 80 change over time.

**Example.** Frames 0598, 0599 and 0600 at decoder times 19.987, 20.020 and 20.054 s. A consecutive three-frame RGB cache was unavailable for this sequence, so all panels use numeric maps with a fixed palette for the highlighted IDs. Persistence alone cannot establish that an ID covers identical tissue across frames. ID 80 here belongs to recording_02.

**Sources.** [Maps for frames 0598–0599](../stage12/12b_20261203/recording_02/extraction_01/label_maps/chunk_000550_000599.npz) · [Map for frame 0600](../stage12/12b_20261203/recording_02/extraction_01/label_maps/chunk_000600_000649.npz) · [Frame provenance](../stage12/12b_20261203/recording_02/extraction_01/frame_provenance.csv)

### 03 · Local RGB

**Caption.** Persistent ID 80 in the original recording is highlighted on its numeric map beside 592 cached red, green and blue region means from [20, 40) s.

**Example.** Footprint from frame 0888 at 29.991 s. The traces use frames 0593–1184 and native 0–255 decoder levels. Motion, lighting and changing region support can alter the raw means alongside physiological variation.

**Sources.** [Original numeric map chunk](../stage3/label_maps/chunk_000850_000899.npz) · [Stage 4 raw RGB observations](../stage4/rgb_observations.csv.gz)

### 04 · Candidate waveforms and spectra

**Caption.** The frozen POS and CHROM candidates from original-recording ID 80 both have a dominant in-band peak at 1.851 Hz over [20, 40) s.

**Example.** Frames 0593–1184. The plotted spectra use the Stage 6 linear detrend, Hann window and one-sided power spectral density, with peak and power verified against the exported features. This retrospectively chosen region also appears in Figure 05. Matching peaks describe spectral agreement and leave their physical origin unresolved. CHROM has zero Hann reconstruction weight at frame 0000, so the frozen [0, 20) s CHROM window is unavailable.

**Sources.** [Stage 5 candidate samples](../stage5/candidate_signals.csv.gz) · [Stage 6 features](../stage6/pulsatility_features.csv.gz) · [Stage 6 verification report](../stage6/stage6_verification_report.md)

### 05 · Illustrative V1 POS result

**Caption.** V1 POS selected and retained IDs 80 and 5425 over [20, 40) s in the original recording, estimating 111.035 BPM against a time-weighted reported 112.524 BPM for a conditional absolute error of 1.489 BPM.

**Example.** The overlays and mask use exact cached frame 0888 at 29.991 s, and the weighted fused waveform uses frames 0593–1184. The weights are 50.648% and 49.352%, respectively. This retrospectively chosen successful window illustrates the pipeline. Performance varies across the planned windows. The conditional error assumes nominal-zero alignment with unverified physical synchronization.

**Sources.** [Exact source pixels](../stage11_amended/plots/frame_0888_original.png) · [Cached pixel digest](../stage11_amended/baseline_roi_rgb.csv.gz) · [Numeric label map chunk](../stage3/label_maps/chunk_000850_000899.npz) · [Map digests](../stage3/label_maps/manifest.json) · [Selection rows](../stage7/selected_regions.csv) · [Fusion weights](../stage8/fusion_region_weights.csv) · [Fused samples](../stage8/fused_window_signals.csv.gz) · [Conditional V1 evaluation](../stage10/evaluation_windows.csv)

### 06 · Face ROI comparison

**Caption.** On the same cached recording_02 frame, the Haar baseline crop covers the central face while the independently run full-frame V1 CHROM pipeline selects nine regions and retains seven.

**Example.** Primary grid, window index 1, [10, 30) s, frames 0300–0897. Both panels use frame 0598 at 19.987 s. The nine selected IDs are 0, 4, 14, 21, 27, 28, 60, 80 and 96. The seven retained IDs are 0, 14, 21, 27, 28, 60 and 80. The crop occupies x in [269, 369) and y in [187, 303) pixels. Selected pixels had 0% geometric overlap with this central crop at the displayed frame. Pixels outside the crop can include both the subject and the backdrop.

**Sources.** [Exact source pixels](../stage12/12b_20261203/recording_02/extraction_01/pixels_0598.png) · [Matching label map chunk](../stage12/12b_20261203/recording_02/extraction_01/label_maps/chunk_000550_000599.npz) · [Frame hashes](../stage12/12b_20261203/recording_02/extraction_01/frame_provenance.csv) · [Haar crop coordinates](../stage12/12b_20261203/recording_02/extraction_01/roi_rgb.json) · [Overlay review and membership](../stage12/12b_20261203/recording_02/evaluation_01/plots/selected_region_overlays/review.csv) · [V1 selection](../stage12/12b_20261203/recording_02/prediction_01/primary/selected_regions.csv) · [V1 fusion weights](../stage12/12b_20261203/recording_02/prediction_01/primary/fusion_region_weights.csv)

### 07 · Failure and results

**Caption.** In this recording_02 window, V1 CHROM retained visible backdrop tiles and estimated 75.050 BPM against 112.542 BPM reported HR, while the table gives each pipeline's primary-grid coverage and conditional MAE.

**Example.** The panel repeats Figure 06's exact frame 0598 at 19.987 s and window index 1, [10, 30) s. Its conditional absolute error is 37.493 BPM. Coverage is resolved over planned windows. Each MAE uses its own resolved windows, and the table does not match windows across methods. N/A denotes zero resolved windows. All errors use the nominal-zero assumption, with physical synchronization unverified. Visible backdrop is a qualitative annotation of this frame, and the crop-overlap calculation cannot identify the source of the oscillation.

**Sources.** [Exact source pixels](../stage12/12b_20261203/recording_02/extraction_01/pixels_0598.png) · [Matching map chunk](../stage12/12b_20261203/recording_02/extraction_01/label_maps/chunk_000550_000599.npz) · [Overlay review](../stage12/12b_20261203/recording_02/evaluation_01/plots/selected_region_overlays/review.csv) · [Frozen spectra](../stage12/12b_20261203/recording_02/prediction_01/frequency_spectra.csv) · [Recording_02 window results](../stage12/12b_20261203/recording_02/evaluation_01/robustness_windows.csv) · [Recording_02 aggregate metrics](../stage12/12b_20261203/recording_02/evaluation_01/robustness_metrics.csv) · [Original aggregate metrics](../stage11_amended/comparison_metrics.csv) · [Stage 13.2 report](../stage13_2/stage13_2_complete/stage13_2_verification_report.md) · [Stage 13.3 report](../stage13_3/stage13_3_complete/stage13_3_verification_report.md)
