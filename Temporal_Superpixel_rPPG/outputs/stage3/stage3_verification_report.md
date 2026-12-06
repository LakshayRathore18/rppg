# Stage 3 Verification Report

**Verification date:** 30 November 2026 (Asia/Calcutta).  
**Project root:** `C:/CODING/rppg_btp/Temporal_Superpixel_rPPG`  
**Result:** full-video Stage 3 baseline implemented and structurally verified; research correspondence quality remains unverified. Stage 4 was not implemented.

All measurements below come from the supplied video, generated outputs, executed tests and post-run audits. This is a Farneback + independent current-frame SLIC + overlap-association baseline, **not an exact IBIS implementation**. Persistent IDs are correspondence hypotheses, not proof of tracking the same tissue. Decimal statistics are rounded for display; JSON/CSV retain full precision. In particular, small nonzero errors can round to 0.000000.

## 1. Actual execution and environment

| Property | Verified result |
| --- | --- |
| Input video | `C:\CODING\rppg_btp\vid.avi` |
| Initialization map | `C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage2\first_frame_labels.npy` |
| Source resolution / frame dtype | 640 x 480 / uint8, three-channel BGR |
| Source decoder / metadata FPS | MSMF / 29.609362 |
| Verified prior count / actual processed count | 1368 / 1368 |
| Frame indices / transitions | 0..1367 / 1367 |
| First / last decoder timestamps | 0.000000000 / 46.167830300 s |
| Last nominal timestamp, 1367/FPS | 46.167830296 s |
| Estimated video duration, 1368/FPS | 46.201603398 s |
| Actual full-run status | `complete_video`, exit status 0; no failed read silently skipped |
| Python / executable | 3.13.13 / `C:/CODING/rppg_btp/.venv/Scripts/python.exe` |
| Dependencies | opencv-contrib-python 5.1.0.95 (runtime 5.1.0), NumPy 2.5.5, Matplotlib 3.11.2 |
| OpenCV threads | 12; existing default retained |

The existing environment and dependency pins were reused. Nothing was installed or upgraded. Source decoding and visualization verification both use MSMF. The previously failing FFmpeg source-decoding path was not used.

### Commands executed

From the project root:

```powershell
..\.venv\Scripts\python.exe stage3.py --video ..\vid.avi --video-backend msmf --init-labels outputs\stage2\first_frame_labels.npy --output-dir outputs\stage3\debug --max-frames 150
..\.venv\Scripts\python.exe stage3.py --video ..\vid.avi --video-backend msmf --init-labels outputs\stage2\first_frame_labels.npy --output-dir outputs\stage3\debug\verified --max-frames 150
..\.venv\Scripts\python.exe stage3.py --video ..\vid.avi --video-backend msmf --init-labels outputs\stage2\first_frame_labels.npy --output-dir outputs\stage3
..\.venv\Scripts\python.exe -m unittest discover -s tests -v
..\.venv\Scripts\python.exe -m pip check
..\.venv\Scripts\python.exe stage3.py --help
```

The first debug command tracked 150 frames but failed its postprocessing audit; the corrected debug and full commands succeeded. The test command succeeded and its complete stdout/stderr was captured via Python subprocess into `outputs/stage3/test_results.txt`. Dependency checking returned `No broken requirements found`. Separate inline Python audits were executed through a PowerShell here-string piped to `..\.venv\Scripts\python.exe -`; their measured results are included below.

## 2. Implementation and exact configuration

Frame zero is pixel-equal to Stage 2 `first_frame.png`. Its exact int32 label map is loaded, rather than replaced with a new SLIC run. Shape, coverage, contiguous IDs, connectivity, all region CSV metrics and adjacency agree with Stage 2. The 149 initial persistent IDs are 0..148; next ID is 149. Initial match metrics are unavailable, not perfect confidence.

**Motion:** bidirectional Farneback on grayscale copies only: `pyr_scale=0.5, levels=3, winsize=21, iterations=3, poly_n=5, poly_sigma=1.2, flags=0`. Original BGR frames remain available unchanged. Flow units are pixels per consecutive frame pair, not pixels/second.

For current pixel q, backward flow gives previous coordinate p=q+B(q). Continuous coordinates are bounds-checked before direct nearest-neighbour int32 indexing, using `floor(p+0.5)` including half-up ties. Label IDs are never bilinearly interpolated or passed to unsupported int32 remap. Only forward flow vectors are bilinearly sampled at p. Samples are excluded for nonfinite flow, unsupported/out-of-bounds coordinates, or `norm(B(q)+F(p)) > 1.5` pixels. The four forward interpolation samples must be finite, a conservative rule. Invalid pixels are -1 only in the temporary warp. Both raw forward/backward fields were 100% finite on every real-video transition; bounds/consistency exclusions still apply. Flow consistency is not proof of visibility or correct motion in low texture.

**Spatial refinement:** every subsequent original-resolution frame uses explicit `cv2.ximgproc.SLIC`, target 150, region size 45 px, ruler 10.0, ten iterations, connectivity minimum element size 25 **percent**. BGR is converted once per SLIC call to OpenCV uint8 Lab. Stage 2 explicit four-connected component handling is reused. Local labels remain separate from persistent IDs. No crop, resize, blur or intensity normalization is applied.

**Association:** contingency tables use only valid warped pixels and compact observed-ID indices, never allocation based on maximum persistent ID. For positive intersection I, full current area Ac and valid warped predecessor area Ap:

```text
IoU = I / (Ac + Ap - I)
current support = I / Ac
previous support = I / Ap
valid coverage = all valid warped pixels in the current region / Ac
```

Inclusive gates are IoU >=0.35, current support >=0.50, previous support >=0.50, valid coverage >=0.60. Only eligible candidates enter deterministic mutual-best IoU ranking. In both directions, best-minus-second eligible IoU must be >=0.05; if there is no second eligible candidate, that margin is inapplicable. Exact ties within 1e-12 are rejected even if the configured margin is zero. Opposite-side IDs give deterministic sorting, not arbitrary tie acceptance. Threshold inclusivity and ambiguity are tested.

Accepted current regions inherit one predecessor ID. Unmatched regions receive fresh monotone IDs; unmatched predecessors retire immediately. No ID is duplicated within a frame, reused after retirement, reconnected across gaps or filled through missing observations. Splits/merges can preserve at most one predecessor per current region and one child per predecessor. Potential split/merge diagnostics require at least ten overlapping pixels and >=0.10 support in both directions; these links are not proven lineage. No Lab appearance gate or skin threshold is used.

Pair diagnostics include mean/median forward-backward error and median backward-motion magnitude over that pair's valid overlap. Accepted tracking confidence is `IoU * current_support * valid_coverage`: a geometric heuristic, not a calibrated probability or physiological score. CSV births/initial observations have blank predecessor, IoU, supports and confidence; spatial validity and temporal-match validity are separate. A birth can have measured current valid-flow coverage without an inherited match.

Region rows store frame/local/persistent IDs, decoder/nominal time, birth frame/time, consecutive age, area, centroid, half-open bounding box, predecessor/status, support/IoU, coverage, motion/error and confidence. Coordinates are zero-based x=column/y=row in pixels. No RGB trace is exported; unused colour means internal to the reused Stage 2 routine are discarded.

## 3. Full-video quantitative results

| Quantity | Actual result |
| --- | --- |
| Active regions min / mean / max | 142 / 149.693713 / 156 |
| Total region observations / distinct IDs | 204,781 / 12,270 |
| Births including initial / after frame zero | 12,270 / 12,121 |
| Retired / end-censored tracks | 12,119 / 151 |
| Initial IDs active at final frame | 76 / 149 |
| Accepted inherited observations | 192,511 |
| Unmatched current / previous observations | 12,121 / 12,119 |
| Current-region match opportunities excluding frame zero | 204,632 |
| Transitions with no inherited IDs | 0 / 1367 |
| Pooled inherited / previous-active ratio | 0.940776035 |

Retention is inherited IDs / previous active IDs; inherited/current fraction uses current active regions. Frame zero is excluded from transition denominators. The following are unweighted transition distributions, accepted region-pair observation distributions, or all-ID lifetimes as labelled. Motion is the median pixel motion of each accepted pair, not velocity. Accepted-only statistics exclude failures; the unmatched counts above must be retained when interpreting them.

| Metric | N | Mean | Median | p05 | p25 | p75 | p95 | p99 | Min / max |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Retention inherited/previous | 1367 | 0.940824 | 0.940789 | 0.900000 | 0.926421 | 0.959184 | 0.979592 | 0.986667 | 0.841060 / 0.993377 |
| Inherited/current fraction | 1367 | 0.940809 | 0.940789 | 0.900199 | 0.926667 | 0.959184 | 0.979550 | 0.986755 | 0.852349 / 0.993421 |
| All-pixel valid flow fraction | 1367 | 0.996422 | 0.996432 | 0.995655 | 0.996071 | 0.996771 | 0.997181 | 0.997427 | 0.994769 / 0.997669 |
| Accepted iou | 192511 | 0.823767 | 0.872473 | 0.520901 | 0.767101 | 0.921270 | 0.957210 | 0.979417 | 0.350125 / 1.000000 |
| Accepted current_support | 192511 | 0.897425 | 0.935345 | 0.665227 | 0.871886 | 0.962423 | 0.983209 | 0.997440 | 0.500000 / 1.000000 |
| Accepted previous_support | 192511 | 0.901307 | 0.938488 | 0.668906 | 0.875466 | 0.966869 | 0.987660 | 0.998465 | 0.500000 / 1.000000 |
| Accepted valid_flow_coverage | 192511 | 0.995287 | 1.000000 | 0.978451 | 0.999198 | 1.000000 | 1.000000 | 1.000000 | 0.625678 / 1.000000 |
| Accepted motion_median_pixels | 192511 | 0.030621 | 0.003061 | 0.000557 | 0.001590 | 0.044302 | 0.130399 | 0.250221 | 0.000129 / 2.061255 |
| Accepted fb_error_mean_pixels | 192511 | 0.008068 | 0.001404 | 0.000000 | 0.000002 | 0.007411 | 0.025497 | 0.107375 | 0.000000 / 0.612753 |
| Accepted fb_error_median_pixels | 192511 | 0.003408 | 0.000010 | 0.000000 | 0.000001 | 0.002581 | 0.013314 | 0.041873 | 0.000000 / 0.667791 |
| Accepted tracking_confidence | 192511 | 0.747875 | 0.810696 | 0.348848 | 0.664249 | 0.878871 | 0.934548 | 0.968346 | 0.144964 / 1.000000 |
| Lifetime observations (frames) | 12270 | 16.689568 | 2.000000 | 1.000000 | 1.000000 | 5.000000 | 26.000000 | 260.240000 | 1.000000 / 1368.000000 |
| Lifetime nominal span (s) | 12270 | 0.529885 | 0.033773 | 0.000000 | 0.000000 | 0.135092 | 0.844328 | 8.755339 | 0.000000 / 46.167830 |
| Lifetime decoder span (s) | 12270 | 0.529885 | 0.033773 | 0.000000 | 0.000000 | 0.135093 | 0.844328 | 8.755339 | 0.000000 / 46.167830 |

### Lifetimes, censoring and twenty-second windows

Lifetime distributions include every distinct ID, including right-censored end-of-video tracks. Observed spans are last minus first timestamp: two observations span one frame interval. Censored durations are lower bounds, not known eventual lifespans.

| Minimum observed span | Nominal count / % of all 12,270 IDs | Decoder count / % of all IDs |
| --- | --- | --- |
| 5 s | 154 / 1.255094% | 154 / 1.255094% |
| 10 s | 113 / 0.920945% | 113 / 0.920945% |
| 20 s | 91 / 0.741646% | 91 / 0.741646% |

Full twenty-second windows advance ten nominal seconds (50% overlap). A continuously observed ID must cover both endpoints. Incomplete trailing windows are excluded; ID lists are retained in the JSON.

| Nominal window | Covering tracks |
| --- | --- |
| 0..20 s | 83 |
| 10..30 s | 79 |
| 20..40 s | 81 |

Pixels belonging retrospectively to tracks observed for >=20 nominal seconds: mean **61.388724%**, median 61.354004%, min/max 58.464193% / 65.131185% across 1,368 frames. Per-frame fractions are in the JSON and statistics figure. This includes background and does not establish physiological usefulness.

### Candidate decisions and events

The persisted evidence has **997,484 positive-overlap candidates**, **192,511 accepted** and **804,973 rejected**. Rejections primarily fail overlap/support gates; accepted-only IoU cannot hide these failures.

| Candidate decision / rejection reason | Count |
| --- | --- |
| `accepted_mutual_best` | 192,511 |
| `iou;current_support;previous_support` | 790,123 |
| `iou;previous_support` | 4,911 |
| `iou;current_support` | 5,102 |
| `current_support` | 2,488 |
| `previous_support` | 2,269 |
| `iou` | 69 |
| `iou;current_support;previous_support;valid_coverage` | 9 |
| `iou;current_support;valid_coverage` | 2 |

Potential split events: **41,165**; potential merges: **41,105**; real-run ambiguity events: **0**. Ambiguity rejection is verified by synthetic fixtures, not claimed to have occurred in this video.

Actual examples at frame 1 (0.0337731 s): predecessor ID 1 overlaps current local regions [1,29], a potential split; predecessor ID 2 overlaps locals [2,3]; current local region 2 overlaps predecessor IDs [2,14], a potential merge. Links describe overlap structure only. They do not assign multiple children the same persistent ID or prove physical splits/merges.

## 4. Structural validation, persistence and integrity

All 1,368 final maps are `(480,640)`, int32, fully assigned and nonnegative. Every active ID corresponds to exactly one four-connected current partition; IDs need not be contiguous after initialization. Every map and observation table covers **307,200 pixels**. The full persisted audit checked **204,781 observations and 12,270 lifecycles**, with **zero disconnected label observations**. Areas, centroids, bounding boxes, active-ID counts, timestamps, consecutive ages and lifecycle lengths agree. No retired ID reappears. Frame zero is the exact Stage 2 initialization map and pixels agree with the saved Stage 2 PNG/CSV/adjacency.

Label storage is **28 compressed NPZ chunks** (50 maps each except the final 18), totaling **27,703,825 bytes**, compared with **1,680,998,400 uncompressed map bytes**. Free disk before the full run was 69,810,434,048 bytes. Frames and flows stream; only a bounded map chunk and consecutive frames/flow fields are retained, rather than the complete decoded video.

Every written chunk was immediately reloaded and compared pixel-exactly, including int32 dtype, exact indices and decoder/nominal timestamps. The manifest records archive SHA256, per-map SHA256, shapes, frame ranges and actual byte sizes. Independent replay verified all chunk/map hashes and complete index coverage.

```python
from src.label_storage import iter_label_maps

for frame_index, ids, decoder_seconds, nominal_seconds in iter_label_maps(
    "outputs/stage3/label_maps"
):
    pass  # No signal extraction is performed in this stage.
```

The separate post-run audit recomputed all **997,484** candidate formulas from stored intersections/areas, eligibility and mutual-best/tie/margin decisions; checked all accepted confidence formulas and frame means; replayed all numeric maps; and rechecked observation-ID areas and gap-free lifecycles. It passed in **66.914489 s**. Another audit reconstructed all 15 sampled overlays from persisted maps, CSV and fresh source frames: clean boundary transitions and fixed-ID images matched pixel-exactly. That audit passed in **15.307479 s**. All 34 PNGs passed structural verification.

Per-frame accepted support/confidence means and median IoU were aggregated from the persisted region observations after the full command. This changes reporting columns only, without recomputing tracking or altering gates. The same aggregation is integrated into the final CLI for future fresh runs, and is unit-tested. Source SHA256 snapshots and output data-file hashes are retained in the JSON; self-referential summary/report hashes are excluded.

Original video SHA256 before, after, and in the independent audit:

```text
cbe1743bed513aa31c5177f73101dbee223beafa08255e406a44634d95a08a14
```

It matches the Stage 1/2 baseline. All **26 Stage 1/2 output files** retain their before-run hashes, independently rechecked afterward. Existing Stage 1/2 CLIs and tests remain functional. The original ground-truth file was **not opened, hashed or modified by Stage 3**. Prior-stage JSON is accessed only for video/initialization/integrity fields; no PPG/HR/reference timestamps influence tracking.

## 5. Runtime and visualization

| Phase | Accumulated wall seconds |
| --- | --- |
| decoding | 15.598812 |
| flow | 659.850778 |
| segmentation | 565.437832 |
| association | 284.968437 |
| storage_visualization | 199.567476 |
| Processing wall time | 1747.337906 |
| Measured processing FPS | 0.782905 |
| Postprocessing | 198.499306 |
| Command wall through final validation | 1948.447296 |

Processing includes initialization, consecutive tracking, output encoding and final chunk flush. Phase sums can differ from processing wall time because of bookkeeping and measurement boundaries. Postprocessing includes full persisted-data validation, plots, motion-triplet replay and visualization decoding. The final command-wall measurement excludes final JSON/report serialization; the separate audits above add their own time. Timings are uncontrolled single-run wall observations, not real-time or comparative performance claims.

`temporal_superpixels.mp4` uses mp4v with the VideoWriter **FFMPEG encoding backend**; source/output decoding remains MSMF. The writer opened successfully and the completed MP4 decoded to exactly **1368 frames**, all 640 x 480. Requested FPS was 29.609362; the decoded output reports **29.610065053313 FPS**. Its inferred N/FPS duration is about **1.097 ms shorter** than source N/FPS, a small visualization/container rate discrepancy. No frames were dropped or numeric timestamps changed. Numeric NPZ indices/timestamps remain authoritative; the lossy video is cosmetic only.

Persistent colours use a fixed integer hash of each ID; original frames remain the background. Boundaries and optional text/header are drawing only, and never label data. No AVI fallback was needed.

## 6. Debug history, visual review and limitations

The first 150-frame debug attempt finished tracking but failed saved-map postprocessing with `object too deep for desired array`: NumPy returned a two-dimensional inverse-index array where bincount needed a flat vector. Explicit flattening fixed it. A regression in the synthetic translated-video test now executes the same geometry/lifecycle audit. Failed artifacts remain in `outputs/stage3/debug/`; the corrected successful prefix is separately stored in `outputs/stage3/debug/verified/`.

The corrected prefix checked 150 maps, 22,453 observations and 1,458 IDs; mean transition retention was 0.9415246002, median observed lifetime two frames, and 87 initial tracks survived its approximately five-second span. The full run started only after that structural audit and fixed-ID inspection. No matching thresholds, SLIC settings or FB threshold were relaxed.

A same-pair execution-only thread diagnostic measured forward/backward flow plus SLIC with 12 versus 1 OpenCV threads: flow/SLIC seconds 0.2879285/0.5928217 versus 0.2783836/0.5872210 under concurrent load. Flow difference was exactly zero and SLIC maps were equal. There was no useful measured advantage, so 12 threads were retained. This is not a controlled speed benchmark or geometry tuning. No zero-flow ablation or appearance-gate experiment was performed.

Qualitative observations from fixed-ID views at short and long intervals, both motion triplets, and both plots:

- Broad background partitions often retain IDs across the recording, while many detailed subject/clothing boundaries jitter and receive replacement IDs. These are observed spatial changes and fragmentation, not a measured true ID-switch rate.
- Hair/clothing regions can be irregular or branched. Centroid labels are crowded, particularly as IDs gain digits; clean boundary images remain available. Nonconvex centroids need not lie within their own region.
- The selected triplets are 750/751/752 and 782/783/784, selected by valid-pixel motion p95 (0.448429 and 0.327463 px/frame respectively), at least 30 frames apart. They are illustrative estimated-motion episodes, not annotated motion truth.
- `track_persistence.png` deliberately selects the 25 longest observed tracks, many broad background regions. Its long uninterrupted lines are not aggregate tracking performance. `tracking_statistics.png` and all-ID lifetimes show the large short-track population.
- No obvious source-image cropping, image-writing failure, missing scene area or colour-order failure was observed. Flow consistency and stable colours do not prove visibility, tissue identity or occlusion correctness. No annotated tracking accuracy, true ID-switch rate or physiological validity is available.

No unresolved structural failure remains. The earlier FFmpeg source-decoding problem was avoided using MSMF and not re-investigated. Raw decoder times remain nominal-like, and acquisition-clock/ground-truth synchronization remain unverified and outside scope.

### Saved sample timestamps

| Frame | Decoder time (s) | Nominal time (s) |
| --- | --- | --- |
| 0 | 0.000000000 | 0.000000000 |
| 1 | 0.033773100 | 0.033773102 |
| 2 | 0.067546200 | 0.067546204 |
| 30 | 1.013193100 | 1.013193057 |
| 149 | 5.032192200 | 5.032192183 |
| 341 | 11.516627700 | 11.516627748 |
| 683 | 23.067028600 | 23.067028597 |
| 750 | 25.329826400 | 25.329826424 |
| 751 | 25.363599500 | 25.363599526 |
| 752 | 25.397372600 | 25.397372628 |
| 782 | 26.410565700 | 26.410565685 |
| 783 | 26.444338800 | 26.444338787 |
| 784 | 26.478111900 | 26.478111889 |
| 1025 | 34.617429400 | 34.617429447 |
| 1367 | 46.167830300 | 46.167830296 |

The 750/751/752 and 782/783/784 rows are the two motion triplets; other rows are the requested fixed samples.

## 7. Tests and warnings

**38 tests passed: all 19 Stage 1/2 regressions plus 19 temporal tests**, in 5.308 seconds, exit 0. The full executed log is `outputs/stage3/test_results.txt`. Every method below passed; temporary synthetic fixtures do not populate the real-data result folder.

| Test method | Result |
| --- | --- |
| `test_inspection.test_duplicate_timestamps_reported_and_retained` | PASS |
| `test_inspection.test_irregular_intervals_and_original_values` | PASS |
| `test_inspection.test_rejects_unexpected_formats` | PASS |
| `test_inspection.test_reports_nonfinite_measurements_without_filling` | PASS |
| `test_inspection.test_equal_counts_do_not_verify_sync_or_confuse_duration_with_span` | PASS |
| `test_inspection.test_short_video_full_frames_and_rgb_conversion` | PASS |
| `test_inspection.test_unreadable_video` | PASS |
| `test_superpixel_segmentation.test_adjacency_exact_shared_edges_and_no_diagonal_only_edges` | PASS |
| `test_superpixel_segmentation.test_api_failure_is_reported_without_algorithm_fallback` | PASS |
| `test_superpixel_segmentation.test_explicit_component_split_uses_four_not_eight_connectivity` | PASS |
| `test_superpixel_segmentation.test_id_remapping_preserves_connected_assignments` | PASS |
| `test_superpixel_segmentation.test_invalid_frame_inputs` | PASS |
| `test_superpixel_segmentation.test_invalid_label_arrays_and_noncontiguous_metadata` | PASS |
| `test_superpixel_segmentation.test_invalid_parameters` | PASS |
| `test_superpixel_segmentation.test_overlays_preserve_nonboundary_pixels_and_do_not_modify_source` | PASS |
| `test_superpixel_segmentation.test_repeatability_in_installed_single_thread_configuration` | PASS |
| `test_superpixel_segmentation.test_synthetic_colour_blocks_full_coverage_and_unmodified_input` | PASS |
| `test_superpixel_segmentation.test_uniform_image_and_rgb_channel_order` | PASS |
| `test_superpixel_segmentation.test_validation_rejects_disconnected_labels_and_bad_graph` | PASS |
| `test_temporal_tracking.test_accepted_frame_aggregation_keeps_initial_metrics_unavailable` | PASS |
| `test_temporal_tracking.test_bilinear_forward_vectors_but_integer_labels` | PASS |
| `test_temporal_tracking.test_chunk_pixel_exact_large_ids_and_frame_coverage` | PASS |
| `test_temporal_tracking.test_disappearance_birth_and_no_reuse_or_gap_filling` | PASS |
| `test_temporal_tracking.test_end_to_end_translated_textured_video` | PASS |
| `test_temporal_tracking.test_estimated_farneback_on_known_textured_translation` | PASS |
| `test_temporal_tracking.test_exact_tie_rejected_even_with_zero_margin` | PASS |
| `test_temporal_tracking.test_fixed_cosmetic_colours_and_invalid_parameters` | PASS |
| `test_temporal_tracking.test_forward_backward_rejection_and_nonfinite_flow` | PASS |
| `test_temporal_tracking.test_identity_and_large_integer_ids` | PASS |
| `test_temporal_tracking.test_inclusive_gates_and_no_second_candidate_margin` | PASS |
| `test_temporal_tracking.test_known_mask_translation_recovers_inherited_ids` | PASS |
| `test_temporal_tracking.test_known_translation_direction_border_and_nearest_neighbour` | PASS |
| `test_temporal_tracking.test_margin_boundary_and_ambiguity` | PASS |
| `test_temporal_tracking.test_merge_at_most_one_predecessor_survives` | PASS |
| `test_temporal_tracking.test_split_at_most_one_child_inherits` | PASS |
| `test_temporal_tracking.test_stationary_permuted_local_ids_preserve_id_and_age` | PASS |
| `test_temporal_tracking.test_stream_rejects_duplicate_or_mismatched_raw_timestamps` | PASS |
| `test_temporal_tracking.test_stream_rejects_premature_read_and_releases_capture` | PASS |

Coverage includes identity and integer/fractional translation, nearest-neighbour border holes/direction, IDs above 65,535, invalid/nonfinite and FB-inconsistent flow, permuted local labels, inclusive gates, exact ties/small margins, split/merge/disappearance, monotone IDs/no gap reconnection, ages/censoring, chunk exactness, source-array preservation, and actual Farneback plus SLIC on an eight-frame translated textured video. Known injected-flow tests establish exact identities; estimated-flow fixtures are tested separately. Stream tests catch premature reads and duplicate/mismatched raw timestamps. The persisted-metadata and per-frame aggregation audits are exercised in tests.

The unreadable-video test intentionally opens an empty temporary AVI and emits an MSMF warning; the expected exception is caught. The SLIC API-failure test deliberately injects an error and verifies no fallback. These are expected test conditions, not real-video failures. The initial debug postprocessing failure was corrected as described above. The final full command and both independent audits succeeded.

## 8. Exact files created or modified

Paths below are relative to the project root stated at the top.

Created implementation files:

```text
stage3.py
src/temporal_propagation.py
src/region_tracker.py
src/label_storage.py
src/tracking_visualization.py
src/tracking_analysis.py
tests/test_temporal_tracking.py
```

Modified: `src/video_loader.py` (new strict sequential iterator; old APIs preserved), `src/__init__.py` (package description), and `README.md` (Stage 3 setup, commands, semantics, persistence and limitations). Existing main.py, stage2.py, ground_truth_loader.py, superpixel_segmentation.py, old test files and requirements.txt were not changed by Stage 3.

Full-run generated files, relative to `outputs/stage3/` (debug artifacts excluded):

```text
candidate_matches.csv.gz
frame_tracking_metrics.csv
label_maps/chunk_000000_000049.npz
label_maps/chunk_000050_000099.npz
label_maps/chunk_000100_000149.npz
label_maps/chunk_000150_000199.npz
label_maps/chunk_000200_000249.npz
label_maps/chunk_000250_000299.npz
label_maps/chunk_000300_000349.npz
label_maps/chunk_000350_000399.npz
label_maps/chunk_000400_000449.npz
label_maps/chunk_000450_000499.npz
label_maps/chunk_000500_000549.npz
label_maps/chunk_000550_000599.npz
label_maps/chunk_000600_000649.npz
label_maps/chunk_000650_000699.npz
label_maps/chunk_000700_000749.npz
label_maps/chunk_000750_000799.npz
label_maps/chunk_000800_000849.npz
label_maps/chunk_000850_000899.npz
label_maps/chunk_000900_000949.npz
label_maps/chunk_000950_000999.npz
label_maps/chunk_001000_001049.npz
label_maps/chunk_001050_001099.npz
label_maps/chunk_001100_001149.npz
label_maps/chunk_001150_001199.npz
label_maps/chunk_001200_001249.npz
label_maps/chunk_001250_001299.npz
label_maps/chunk_001300_001349.npz
label_maps/chunk_001350_001367.npz
label_maps/manifest.json
region_tracking_metadata.csv
samples/frame_0000_boundaries.png
samples/frame_0000_fixed_ids.png
samples/frame_0001_boundaries.png
samples/frame_0001_fixed_ids.png
samples/frame_0002_boundaries.png
samples/frame_0002_fixed_ids.png
samples/frame_0030_boundaries.png
samples/frame_0030_fixed_ids.png
samples/frame_0149_boundaries.png
samples/frame_0149_fixed_ids.png
samples/frame_0341_boundaries.png
samples/frame_0341_fixed_ids.png
samples/frame_0683_boundaries.png
samples/frame_0683_fixed_ids.png
samples/frame_1025_boundaries.png
samples/frame_1025_fixed_ids.png
samples/frame_1367_boundaries.png
samples/frame_1367_fixed_ids.png
samples/motion_0750_boundaries.png
samples/motion_0750_fixed_ids.png
samples/motion_0751_boundaries.png
samples/motion_0751_fixed_ids.png
samples/motion_0752_boundaries.png
samples/motion_0752_fixed_ids.png
samples/motion_0782_boundaries.png
samples/motion_0782_fixed_ids.png
samples/motion_0783_boundaries.png
samples/motion_0783_fixed_ids.png
samples/motion_0784_boundaries.png
samples/motion_0784_fixed_ids.png
samples/motion_episode_01_triplet.png
samples/motion_episode_02_triplet.png
stage3_summary.json
stage3_verification_report.md
temporal_superpixels.mp4
test_results.txt
track_lifetimes.csv
track_persistence.png
tracking_events.csv
tracking_statistics.png
```

Additional preserved debug locations: `outputs/stage3/debug/` contains the first attempt's 150-frame artifacts; `outputs/stage3/debug/verified/` contains the corrected complete-prefix outputs and its review. Their data is not mixed into full-run statistics. Numeric map filenames/ranges and per-map timestamps/hashes are in each run's label_maps/manifest.json.

## 9. Final assessment

**Structural Stage 3 acceptance is met:** the full recording was processed at original resolution; full coverage/connectivity and lifecycle consistency hold; saved maps reload exactly; the visualization has the full frame count; prior artifacts and video hashes match; and all 38 tests pass.

**Research readiness for Stage 4 is not established.** There are 83/79/81 covering tracks in the three twenty-second windows, so long tracks do exist. However, the all-ID median lifetime is only two observations, 12,121 unmatched births occurred after initialization, and only 0.741646% of all created IDs have an observed twenty-second span. Many stable regions are background, and long IDs do not establish reliable tissue membership. This baseline should be refined and its correspondence quality validated before treating Stage 4 results as research-ready. Its data format is ready for controlled downstream experiments, not a physiological-validity claim.

No face detection, landmarks, skin thresholds/selection, deep learning, cropping/resizing, RGB time series, CHROM, pulsatility, signal fusion, heart-rate estimation, reference evaluation or reference-driven tuning was performed. No gaps were filled or unrelated identities joined. Ground truth was not opened, including for hashing. No Stage 4 code or execution was performed.

<!-- FINAL_STORAGE -->

## 10. Final measured storage

Full-run artifacts, including this report, summary and test log: **72 files, 271,812,589 bytes**. Separately preserved debug attempts: **58 files, 71,211,822 bytes**. Entire Stage 3 output tree: **130 files, 343,024,411 bytes**. Full-run quantitative metrics exclude both debug attempts.
