# Stage 3 Verification Report

**Verified 150-frame debug prefix; not the full recording.** See `outputs/stage3/stage3_verification_report.md` for the separate full-run result when completed.

## Debug execution review

The corrected prefix completed indices 0..149, with 22,453 region observations, 1,458 distinct IDs and zero disconnected label observations. All stored maps, per-region geometry/ages and track lifecycles passed the saved-sequence audit. The output MP4 decoded to exactly 150 frames. Stage 1/2 artifact hashes and the input video hash remained unchanged. The original ground-truth file was not opened.

There were 1,309 births after initialization and 1,305 retirements. Mean transition retention was 0.941524600200424, but median observed lifetime was only two frames; p25 was one frame and p75 seven frames. The all-track average was 15.399862825788752 observations, with long surviving tracks right-censored at the prefix end. Of the 149 initial IDs, 87 survived to frame 149 and had an observed span of at least five nominal/decoder seconds. The prefix cannot assess ten- or twenty-second continuity.

Accepted-only mean IoU was 0.8213710884297535 over 20,995 inherited observations. This excludes failed matches and must not hide short-track fragmentation. Most rejected positive-overlap candidates failed IoU/current-support/previous-support gates together. Flow coverage was generally high and median accepted pair motion was 0.0030508607160300016 pixels/frame pair. These observations support independent-SLIC boundary jitter and overlap gating as contributors to churn; they do not uniquely diagnose all correspondence errors.

Fixed-ID images at frames 0,1,2 and149, and adjacent triplets 41/42/43 and86/87/88, were inspected. Many broad background IDs persist, while boundaries and several subject/clothing IDs change even over adjacent frames. IDs in small irregular regions are crowded. No annotation-based ID-switch rate or tissue-identity claim is possible. Source image dimensions remain 640x480 throughout.

The original first debug execution at `outputs/stage3/debug/` finished tracking all 150 frames but failed its postprocessing audit with `object too deep for desired array`. NumPy's inverse-index array was two-dimensional where `bincount` required a flat array. Explicit flattening fixed it, and the end-to-end synthetic-video test now exercises the same persisted geometry/lifecycle audit. The failed artifacts were retained, and the corrected run used this fresh nested directory. No optical-flow or association gate was changed.

A same-frame-pair execution-only diagnostic compared OpenCV threads 12 and1. Flow/SLIC wall times were 0.2879285/0.5928217 seconds with12 threads and0.2783836/0.5872210 seconds with1, during concurrent workload. Forward flow difference was exactly zero and SLIC maps were equal. This uncontrolled measurement showed no useful speed advantage, so the existing12-thread default was retained. It is not a performance benchmark or geometry tuning experiment. No zero-flow ablation was performed.

The saved test log at `outputs/stage3/test_results.txt` now records all38 tests passing (19 prior-stage regressions and19 temporal tests), in5.308 seconds, exit0; the additional test verifies accepted-support means aggregated from persisted observation rows without fabricating frame-zero values. The expected empty-video MSMF warning occurs only in a synthetic unreadable-input test. Prefix processing wall time was181.237857 seconds (0.827642 FPS), followed by28.977589 seconds of postprocessing. No real-time claim is made. Structural validity passed, but short-track fragmentation requires a full lifetime/window review before research-readiness conclusions.

Actual corrected command, from the project directory:

```powershell
..\.venv\Scripts\python.exe stage3.py --video ..\vid.avi --video-backend msmf --init-labels outputs\stage2\first_frame_labels.npy --output-dir outputs\stage3\debug\verified --max-frames 150
```

## Scope, inputs and commands

This is a Farneback + current-frame SLIC + overlap-association baseline, not an exact IBIS implementation. Persistent IDs are correspondence hypotheses, not proof of identical tissue. No physiological extraction or reference evaluation was performed.

Video: `C:\CODING\rppg_btp\vid.avi`. Initialization: `C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage2\first_frame_labels.npy`.

```powershell
..\.venv\Scripts\python.exe stage3.py --video '..\vid.avi' --video-backend msmf --init-labels 'outputs\stage2\first_frame_labels.npy' --output-dir 'outputs\stage3\debug\verified' --max-frames 150
```

Run status: **complete_requested_prefix**. Frames: **150**, indices **0..149**, transitions **149**. First/last raw decoder timestamps: 0.000000000 / 5.032192200 s. Last nominal timestamp: 5.032192183 s. Backend: MSMF; full resolution [480, 640]; metadata FPS 29.609362.

Environment: `{"python": "3.13.13", "opencv": "5.1.0", "numpy": "2.5.5", "opencv_threads": 12}`. Dependencies were reused without installation or upgrades.

## Motion, segmentation and assignment

Flow parameters: `{"pyr_scale": 0.5, "levels": 3, "winsize": 21, "iterations": 3, "poly_n": 5, "poly_sigma": 1.2, "flags": 0, "fb_threshold_pixels": 1.5}`. Units: pixels per consecutive frame pair, not pixels/s.

SLIC parameters: `{"target_count": 150, "compactness": 10.0, "iterations": 10, "min_element_size": 25}`. Explicit cv2.ximgproc.SLIC on uint8 Lab once per call; original BGR retained. Every current SLIC label is 4-connected after Stage 2 connectivity handling. Its local IDs are separate from persistent IDs.

Association parameters: `{"min_iou": 0.35, "min_current_support": 0.5, "min_previous_support": 0.5, "min_valid_coverage": 0.6, "ambiguity_margin": 0.05, "event_min_pixels": 10, "event_min_support": 0.1}`.

For each current pixel q, p=q+B(q). Previous int32 IDs use direct nearest-neighbour indexing floor(p+0.5), after continuous-coordinate bounds checks. Only forward vectors F(p) are bilinearly interpolated. Invalid/out-of-bounds/nonfinite or FB error >1.5px (default) samples become -1 in the temporary warp. Final maps have no negative/unassigned pixels. Consistency cannot prove visibility, particularly under occlusion/low texture.

Candidate I is valid overlap, A_c is full current-region area and A_p is valid warped previous-region area. IoU=I/(A_c+A_p-I); current support=I/A_c; previous support=I/A_p; coverage=all valid warped pixels in the current region/A_c. Pair mean/median FB errors and median backward motion are computed over that pair's valid overlapping pixels. No appearance gate is used.

Gates are inclusive. Only eligible candidates enter mutual-best IoU ranking in both directions. Equal IoU ties within 1e-12 are rejected even with zero requested margin. Otherwise top-minus-second eligible IoU must meet the margin in both directions; without a second eligible candidate the margin gate is inapplicable. Ascending opposite-side IDs define deterministic sort order, not arbitrary tie acceptance. No forced matches; at most one child/predecessor inherits. Births use monotone fresh int32 IDs; unmatched previous IDs retire immediately and cannot return across gaps.

Potential splits/merges require >=10 overlap pixels and both supports >=0.10 by default. These overlap diagnostics are not proven lineage. Accepted/rejected positive-overlap candidate evidence is saved in candidate_matches.csv.gz. Confidence for accepted pairs is IoU * current support * valid coverage; it is a geometric heuristic, not a calibrated probability or physiological score. Initial/birth IoU, supports, predecessor and confidence are blank (unavailable), not perfect matches. Spatial validity and temporal match validity are distinct. Units and half-open bounding boxes follow Stage 2.

## Quantitative tracking results

Active regions min / mean / max: 145.0 / 149.686667 / 154.0. Distinct IDs: 1458. Births including initial / after frame zero: 1458 / 1309. Retired IDs: 1305; end-censored: 153; initial IDs still active finally: 87/149.

Accepted inherited observations: 20995; unmatched current observations: 1309; unmatched previous observations: 1305; current observation opportunities excluding frame zero: 22304. Transitions with zero inherited IDs: 0.

| Metric | Count | Mean | Median | p05 | p25 | p75 | p95 | p99 | Min / max |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Retention inherited/previous | 149 | 0.941525 | 0.941176 | 0.905273 | 0.925676 | 0.959732 | 0.979756 | 0.986624 | 0.859060 / 0.986667 |
| Inherited/current fraction | 149 | 0.941351 | 0.940397 | 0.904628 | 0.925676 | 0.959732 | 0.980000 | 0.986577 | 0.859060 / 0.986667 |
| All-pixel valid flow per transition | 149 | 0.996497 | 0.996517 | 0.995697 | 0.996143 | 0.996839 | 0.997271 | 0.997490 | 0.995023 / 0.997669 |
| Accepted iou | 20995 | 0.821371 | 0.869102 | 0.521021 | 0.764383 | 0.919537 | 0.955661 | 0.976457 | 0.350765 / 1.000000 |
| Accepted current_support | 20995 | 0.896133 | 0.933429 | 0.664704 | 0.868567 | 0.961783 | 0.983082 | 0.997952 | 0.500189 / 1.000000 |
| Accepted previous_support | 20995 | 0.899704 | 0.936094 | 0.666667 | 0.872258 | 0.965849 | 0.987243 | 0.998464 | 0.500000 / 1.000000 |
| Accepted valid_flow_coverage | 20995 | 0.995334 | 1.000000 | 0.978987 | 1.000000 | 1.000000 | 1.000000 | 1.000000 | 0.703237 / 1.000000 |
| Accepted motion_median_pixels | 20995 | 0.031190 | 0.003051 | 0.000581 | 0.001592 | 0.046438 | 0.130176 | 0.251342 | 0.000172 / 0.697866 |
| Accepted fb_error_mean_pixels | 20995 | 0.008653 | 0.001511 | 0.000000 | 0.000002 | 0.007703 | 0.026242 | 0.115048 | 0.000000 / 0.612753 |
| Accepted fb_error_median_pixels | 20995 | 0.003739 | 0.000010 | 0.000000 | 0.000001 | 0.002709 | 0.013603 | 0.045797 | 0.000000 / 0.667791 |
| Accepted tracking_confidence | 20995 | 0.744627 | 0.805296 | 0.348422 | 0.659541 | 0.876878 | 0.932527 | 0.964961 | 0.169267 / 1.000000 |
| Observed lifetime (frames) | 1458 | 15.399863 | 2.000000 | 1.000000 | 1.000000 | 7.000000 | 150.000000 | 150.000000 | 1.000000 / 150.000000 |
| Observed lifetime (nominal seconds) | 1458 | 0.486328 | 0.033773 | 0.000000 | 0.000000 | 0.202639 | 5.032192 | 5.032192 | 0.000000 / 5.032192 |
| Observed lifetime (decoder seconds) | 1458 | 0.486328 | 0.033773 | 0.000000 | 0.000000 | 0.202639 | 5.032192 | 5.032192 | 0.000000 / 5.032192 |

Retention excludes frame zero; unweighted frame-transition distributions plus pooled ratio. Accepted metrics are per accepted region-pair observation, not all regions/pixels. Lifetime distributions include every ID and right-censored tracks. Motion distribution is median pixel motion for each accepted pair, not velocity.

Pooled inherited/previous-active ratio: 0.9414798206278027. Accepted-only IoU must be interpreted alongside unmatched counts and retention.

### Observed long tracks and windows

| Minimum observed span | Nominal count / % all IDs | Decoder count / % all IDs |
| --- | --- | --- |
| 5 s | 87 / 5.967078% | 87 / 5.967078% |
| 10 s | 0 / 0.000000% | 0 / 0.000000% |
| 20 s | 0 / 0.000000% | 0 / 0.000000% |

Full 20-second windows starting at 0,10,20,... seconds on nominal timeline; continuous observed tracks must cover both endpoints; incomplete tail excluded. No physiological signal evaluation.

```json
[]
```

Retrospective fraction of pixels in >=20s observed nominal tracks, across all frames: {"count": 150, "mean": 0.0, "minimum": 0.0, "p05": 0.0, "p25": 0.0, "median": 0.0, "p75": 0.0, "p95": 0.0, "p99": 0.0, "maximum": 0.0}. Per-frame fractions are in the summary. End-censored observed durations are lower bounds, not known eventual lifetimes.

Event counts: `{"birth": 1458, "potential_split": 4624, "potential_merge": 4584, "retirement": 1305}`. Candidate decisions: `{"accepted_mutual_best": 20995, "iou;current_support;previous_support": 85837, "iou;previous_support": 547, "iou;current_support": 552, "current_support": 286, "previous_support": 231, "iou": 5}`.

## Structural validation, storage and runtime

Initialization: `{"passed": true, "shape": [480, 640], "dtype": "int32", "valid_pixel_count": 307200, "assigned_pixel_percentage": 100.0, "unique_label_count": 149, "nonnegative": true, "contiguous_zero_based_ids": true, "every_label_present": true, "disconnected_label_count": 0, "area_sum_pixels": 307200, "region_metadata_consistent": true, "adjacency_symmetric_no_self_edges": true, "adjacency_matches_shared_4_boundaries": true, "undirected_adjacency_edge_count": 398, "region_area_pixels": {"minimum": 522, "median": 2151.0, "mean": 2061.7449664429532, "maximum": 3343}, "first_frame_pixels_exact": true, "stage2_csv_and_adjacency_exact": true}`. Frame zero is the exact saved Stage 2 map; initial IDs equal local IDs, with no temporal match score.

Persisted full-sequence audit: `{"passed": true, "frames_checked": 150, "observations_checked": 22453, "tracks_checked": 1458, "disconnected_label_observations": 0, "all_map_hashes_and_chunk_indices_verified": true, "all_geometries_ages_and_lifecycles_consistent": true}`. It rechecks every compressed map, every active region's 4-connectivity/area/centroid/bounds, observation ages and gap-free lifecycles. Every chunk was compared pixel-exact to its in-memory maps immediately after writing. Chunk/file/map hashes are stored in label_maps/manifest.json.

Storage manifest: 150 maps in 3 chunks; compressed map bytes 3040441; uncompressed map bytes 184320000. Available disk bytes before run: 69924069376. Only a bounded chunk (default 50 maps), consecutive frames and flows are buffered; no complete decoded-video/flow sequence is retained.

Reload numeric maps with `from src.label_storage import iter_label_maps`; `for frame_index, labels, decoder_seconds, nominal_seconds in iter_label_maps('outputs/stage3/label_maps'): ...`. The lossy cosmetic video is never the label data.

Visualization: `{"codec": "mp4v", "backend": "FFMPEG", "fps_requested": 29.609362, "decoded_frames": 150, "fps_reported": 29.610065053312923, "dimensions_verified": true, "path": "C:\\CODING\\rppg_btp\\Temporal_Superpixel_rPPG\\outputs\\stage3\\debug\\verified\\temporal_superpixels.mp4"}`. Fixed ID colours use a deterministic integer hash. Original frames are the background; green boundaries, optional ID text and a header are drawing only. Writer success and exact decoded output count were checked.

Per-phase accumulated seconds: `{"decoding": 1.301209999999628, "flow": 68.67999420000342, "segmentation": 59.79433989999961, "association": 28.536082100000385, "storage_visualization": 20.626139700005297}`. Processing wall seconds / measured processing FPS: 181.237857 / 0.827642. Postprocessing seconds: 28.977589; full command wall seconds through report generation: 212.361113. Decode, flow, segmentation, association, and storage/visualization are timed separately; initialization and bookkeeping can add overhead. Storage/visualization includes CSV evidence, encoding, PNGs and chunk flush/reload. Postprocessing includes plots, persistence audit, motion-triplet replay and visualization decoding. No real-time claim.

Total output bytes excluding nested debug artifacts: 39197908; this is measured before the final JSON/report write, so final exact file/byte totals are recorded by the post-execution review.

## Preservation, tests and visual review

Input video SHA256 before / after: `cbe1743bed513aa31c5177f73101dbee223beafa08255e406a44634d95a08a14` / `cbe1743bed513aa31c5177f73101dbee223beafa08255e406a44634d95a08a14`. Baseline matched: True. Stage 1/2 output manifest unchanged: True.

The ground-truth file was not opened, including for hashing. Prior-stage JSON is used only for video metadata/init/integrity. No face detector, landmarks, skin threshold, deep learning, crop/resize, RGB trace, CHROM, pulsatility, signal fusion, HR estimation or reference evaluation exists in this stage.

Motion-episode selections (illustrative, not annotated tracking accuracy):

```json
[
  {
    "centre_frame": 87,
    "frame_indices": [
      86,
      87,
      88
    ],
    "motion_p95_pixels": 0.294759601354599,
    "path": "C:\\CODING\\rppg_btp\\Temporal_Superpixel_rPPG\\outputs\\stage3\\debug\\verified\\samples\\motion_episode_01_triplet.png",
    "selection": "highest valid-pixel backward-motion p95 transitions, >=30 frames apart; not annotated motion/accuracy"
  },
  {
    "centre_frame": 42,
    "frame_indices": [
      41,
      42,
      43
    ],
    "motion_p95_pixels": 0.267803817987442,
    "path": "C:\\CODING\\rppg_btp\\Temporal_Superpixel_rPPG\\outputs\\stage3\\debug\\verified\\samples\\motion_episode_02_triplet.png",
    "selection": "highest valid-pixel backward-motion p95 transitions, >=30 frames apart; not annotated motion/accuracy"
  }
]
```

All automated and independent-review tests, example/sample paths, actual visual findings and any debugging deviations are documented in the post-execution addendum. The 25-longest-track plot is deliberately selected and must not substitute for aggregate all-ID statistics.

## Readiness and limitations

Provisional long-track screening passed: False. Conservative screening only: >=5 observed continuous tracks in every full 20s window and mean transition retention >=0.8. Even passing requires later tracking and physiological validation; no relaxation of gates to manufacture tracks. This baseline recomputes SLIC independently and can jitter, drift, fragment or mismatch regions; no annotation-based ID-switch rate or tissue accuracy can be inferred. Consistent flow and long IDs do not establish physiological validity. Low-texture background can appear stable while useful moving structures fragment. Reference synchronization is unchanged and unverified. No Stage 4 implementation was performed.

## Output inventory

```text
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\candidate_matches.csv.gz
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\frame_tracking_metrics.csv
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\label_maps\chunk_000000_000049.npz
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\label_maps\chunk_000050_000099.npz
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\label_maps\chunk_000100_000149.npz
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\label_maps\manifest.json
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\region_tracking_metadata.csv
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\samples\frame_0000_boundaries.png
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\samples\frame_0000_fixed_ids.png
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\samples\frame_0001_boundaries.png
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\samples\frame_0001_fixed_ids.png
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\samples\frame_0002_boundaries.png
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\samples\frame_0002_fixed_ids.png
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\samples\frame_0030_boundaries.png
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\samples\frame_0030_fixed_ids.png
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\samples\frame_0149_boundaries.png
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\samples\frame_0149_fixed_ids.png
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\samples\motion_0041_boundaries.png
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\samples\motion_0041_fixed_ids.png
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\samples\motion_0042_boundaries.png
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\samples\motion_0042_fixed_ids.png
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\samples\motion_0043_boundaries.png
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\samples\motion_0043_fixed_ids.png
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\samples\motion_0086_boundaries.png
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\samples\motion_0086_fixed_ids.png
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\samples\motion_0087_boundaries.png
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\samples\motion_0087_fixed_ids.png
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\samples\motion_0088_boundaries.png
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\samples\motion_0088_fixed_ids.png
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\samples\motion_episode_01_triplet.png
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\samples\motion_episode_02_triplet.png
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\temporal_superpixels.mp4
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\track_lifetimes.csv
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\track_persistence.png
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\tracking_events.csv
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\tracking_statistics.png
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\stage3_summary.json
C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3\debug\verified\stage3_verification_report.md
```
