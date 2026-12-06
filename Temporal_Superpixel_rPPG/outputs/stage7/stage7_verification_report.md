# Stage 7 dynamic region selection

The selector used the full original CPU Stage 3 stream via Stages 4–6. The source contains 1,368 frames, 204,781 observations and 12,270 persistent IDs at 29.609362 FPS.

## Primary selections

| Window (s) | Method | Population | Eligible | Resolved | Gated | Selected IDs in Q order | Status or reason | Mean Q |
|---|---|---|---:|---:|---:|---|---|---:|
| 0–20 | POS | native | 83 | 80 | 3 | 68, 80 | selected | 0.463 |
| 0–20 | POS | paired | 0 | 0 | 0 | — | paired_unavailable_chrom_hann_zero_endpoint | — |
| 0–20 | CHROM | native | 0 | 0 | 0 | — | chrom_hann_zero_endpoint | — |
| 0–20 | CHROM | paired | 0 | 0 | 0 | — | chrom_hann_zero_endpoint | — |
| 10–30 | POS | native | 79 | 78 | 2 | — | no_group_with_minimum_distinct_ids | — |
| 10–30 | POS | paired | 79 | 78 | 2 | — | no_group_with_minimum_distinct_ids | — |
| 10–30 | CHROM | native | 79 | 79 | 7 | — | insufficient_disjoint_dominance + ambiguous_competing_groups | — |
| 10–30 | CHROM | paired | 79 | 79 | 7 | — | insufficient_disjoint_dominance + ambiguous_competing_groups | — |
| 20–40 | POS | native | 81 | 78 | 2 | 80, 5425 | selected | 0.442 |
| 20–40 | POS | paired | 81 | 78 | 2 | 80, 5425 | selected | 0.442 |
| 20–40 | CHROM | native | 81 | 81 | 7 | 145, 137, 9, 115 | selected | 0.420 |
| 20–40 | CHROM | paired | 81 | 81 | 7 | 145, 137, 9, 115 | selected | 0.420 |

Mean selected Q is the selection confidence heuristic. The selected-region table includes the individual Q values and normalized suggested weights for Stage 8.

## Availability and agreement

Frame zero CHROM statuses for the 83 complete POS tracks were `{'zero_hann_weight': 83}`. The Hann zero endpoint makes CHROM and the paired population unavailable in [0,20).
- [10,30) s has 79 eligible pairs and 78 pairs with two resolved peaks. Selected-ID intersection / union is 0 / 0, Jaccard —, and center difference — Hz.
- [20,40) s has 81 eligible pairs and 78 pairs with two resolved peaks. Selected-ID intersection / union is 0 / 6, Jaccard 0.000, and center difference 0.600 Hz.

The window table also records native agreement and consecutive-window overlap. An empty union or unavailable population has no Jaccard value. Within-population peer agreement uses other resolved peaks and is exported separately from the selection score.

## Group evidence and diagnostic sensitivity

| Window (s) | Method | Population | Leader IDs | Sum Q | Disjoint dominance | Ambiguous alternatives | Touching pairs |
|---|---|---|---|---:|---:|---:|---:|
| 0–20 | POS | native | 68, 80 | 0.927 | 2.325 | 0 | 0/1 at frame 296 |
| 10–30 | CHROM | native | 68, 80, 132 | 1.501 | 1.061 | 1 | 0/3 at frame 592 |
| 10–30 | CHROM | paired | 68, 80, 132 | 1.501 | 1.061 | 1 | 0/3 at frame 592 |
| 20–40 | POS | native | 80, 5425 | 0.885 | — | 0 | 1/1 at frame 888 |
| 20–40 | POS | paired | 80, 5425 | 0.885 | — | 0 | 1/1 at frame 888 |
| 20–40 | CHROM | native | 9, 115, 137, 145 | 1.681 | 1.604 | 0 | 1/6 at frame 888 |
| 20–40 | CHROM | paired | 9, 115, 137, 145 | 1.681 | 1.604 | 0 | 1/6 at frame 888 |

Touching pairs share a four-connected boundary at the representative source frame. Common motion or illumination can couple signals even when regions do not touch. The strongest disjoint group can include a singleton. When no disjoint group exists, the dominance comparison is unavailable and the ambiguity test still applies.

Concentration-only, unpenalized base Q and penalized Q ranks are exported for every eligible row with available inputs. Only the conservative selector supplies weights.

| Variant | Gated rows across all populations | Selected rows | Windows with changed ID sets |
|---|---:|---:|---:|
| periodicity_0.05 | 60 | 24 | 4 |
| periodicity_0.15 | 30 | 16 | 4 |
| half_difference_0.20 | 31 | 14 | 6 |
| half_difference_0.30 | 39 | 14 | 0 |

The [sensitivity table](selection_sensitivity.csv) gives counts, IDs and overlap for each window and one-factor change. Native and paired rows can represent the same track-window.

| Window (s) | Method | Population | Top concentration ID | Top base Q ID | Selected IDs |
|---|---|---|---:|---:|---|
| 0–20 | POS | native | 35 | 35 | 68, 80 |
| 0–20 | POS | paired | — | — | — |
| 0–20 | CHROM | native | — | — | — |
| 0–20 | CHROM | paired | — | — | — |
| 10–30 | POS | native | 68 | 68 | — |
| 10–30 | POS | paired | 68 | 68 | — |
| 10–30 | CHROM | native | 80 | 80 | — |
| 10–30 | CHROM | paired | 80 | 80 | — |
| 20–40 | POS | native | 80 | 63 | 80, 5425 |
| 20–40 | POS | paired | 80 | 63 | 80, 5425 |
| 20–40 | CHROM | native | 4680 | 80 | 145, 137, 9, 115 |
| 20–40 | CHROM | paired | 4680 | 80 | 145, 137, 9, 115 |

### Geometry and RGB diagnostics

Area and centroid-step spectral concentration at the candidate peak measure fractions of in-band geometry power. Centroid steps and RGB changes retain their own amplitude units. A concentrated geometry peak can coexist with small area jumps or small RGB steps.

Across native eligible rows, median area-step fraction >25% was 0.000, median centroid-step p95 was 6.042 px, and median maximum RGB-channel step was 1.130 intensity units. 11 rows had zero area steps >25% and at least 0.20 of in-band area power near the candidate peak. This descriptive count did not affect selection.

## Alternate absolute anchor

The alternate anchor was 0.033773101899324948 s. Its first decoder timestamp was 0.0337731 s and its first nominal timestamp was 0.033773101899324948 s. Common first-window coverage restored **false**.
- Alternate window 0 was excluded for `clock_window_membership_disagreement`.
- Alternate window 3 was excluded for `incomplete_timeline`.
- Alternate window 4 was excluded for `incomplete_timeline`.
- Alternate window 1 had 79 POS, 79 CHROM and 79 paired eligible IDs.
- Alternate window 2 had 81 POS, 81 CHROM and 81 paired eligible IDs.

The [alternate Stage 6 feature run](stage6_anchor_one_nominal_frame/summary.json) uses the same window checks on saved candidates.

## Fixed probes after output freeze

| Window (s) | Method | ID and label | Concentration rank | Base Q rank | Quality Q rank | Result |
|---|---|---|---:|---:|---:|---|
| 0–20 | POS | 68 Forehead | 2 | 2 | 2 | selected |
| 0–20 | POS | 80 Cheek | 4 | 3 | 4 | selected |
| 0–20 | POS | 52 Hair / forehead boundary | 10 | 25 | 22 | periodicity_below_minimum + half_difference_above_maximum |
| 0–20 | POS | 15 Background | 7 | 22 | 28 | periodicity_below_minimum + half_difference_above_maximum |
| 0–20 | POS | 76 Wall | 63 | 51 | 52 | concentration_below_minimum + periodicity_below_minimum + half_difference_above_maximum |
| 0–20 | CHROM | 68 Forehead | — | — | — | invalid_candidate_samples |
| 0–20 | CHROM | 80 Cheek | — | — | — | invalid_candidate_samples |
| 0–20 | CHROM | 52 Hair / forehead boundary | — | — | — | invalid_candidate_samples |
| 0–20 | CHROM | 15 Background | — | — | — | invalid_candidate_samples |
| 0–20 | CHROM | 76 Wall | — | — | — | invalid_candidate_samples |
| 10–30 | POS | 68 Forehead | 1 | 1 | 1 | no_group_with_minimum_distinct_ids |
| 10–30 | POS | 80 Cheek | 4 | 2 | 2 | no_group_with_minimum_distinct_ids |
| 10–30 | POS | 52 Hair / forehead boundary | 12 | 4 | 7 | periodicity_below_minimum |
| 10–30 | POS | 15 Background | 54 | 39 | 47 | concentration_below_minimum + periodicity_below_minimum + half_difference_above_maximum |
| 10–30 | POS | 76 Wall | 60 | 56 | 32 | concentration_below_minimum + periodicity_below_minimum + half_difference_above_maximum |
| 10–30 | CHROM | 68 Forehead | 15 | 6 | 11 | insufficient_disjoint_dominance + ambiguous_competing_groups |
| 10–30 | CHROM | 80 Cheek | 1 | 1 | 1 | insufficient_disjoint_dominance + ambiguous_competing_groups |
| 10–30 | CHROM | 52 Hair / forehead boundary | 3 | 3 | 3 | insufficient_disjoint_dominance + ambiguous_competing_groups |
| 10–30 | CHROM | 15 Background | 50 | 11 | 15 | concentration_below_minimum + periodicity_below_minimum |
| 10–30 | CHROM | 76 Wall | 21 | 18 | 10 | periodicity_below_minimum |
| 20–40 | POS | 68 Forehead | 8 | 28 | 27 | half_difference_above_maximum |
| 20–40 | POS | 80 Cheek | 1 | 2 | 2 | selected |
| 20–40 | POS | 52 Hair / forehead boundary | 2 | 20 | 15 | periodicity_below_minimum + half_difference_above_maximum |
| 20–40 | POS | 15 Background | 71 | 61 | 36 | concentration_below_minimum + periodicity_below_minimum + half_difference_above_maximum |
| 20–40 | POS | 76 Wall | 65 | 65 | 65 | concentration_below_minimum + periodicity_below_minimum + half_difference_above_maximum |
| 20–40 | CHROM | 68 Forehead | 3 | 2 | 5 | outside_selected_group |
| 20–40 | CHROM | 80 Cheek | 2 | 1 | 1 | outside_selected_group |
| 20–40 | CHROM | 52 Hair / forehead boundary | 6 | 36 | 28 | half_difference_above_maximum |
| 20–40 | CHROM | 15 Background | 52 | 51 | 42 | concentration_below_minimum + periodicity_below_minimum + half_difference_above_maximum |
| 20–40 | CHROM | 76 Wall | 30 | 59 | 47 | periodicity_below_minimum + half_difference_above_maximum |

Selected background controls (possible false positives) none. The [fixed probe table](fixed_probe_review.csv) includes native and paired results.

## Verification

Rebuilt and matched all 73,620 Stage 6 eligibility rows. Reloaded 403 native score rows and 320 paired score rows. The paired set is the exact intersection of method eligibility in each window. Checked weights, gates, key uniqueness, score bounds and group membership.
The supplied regression log recorded **94 tests passed in 12.737 s**.

| Phase | Seconds |
|---|---:|
| table loading and exact input joins | 66.702 |
| scoring | 0.044 |
| selection and threshold sensitivity | 0.104 |
| table exports and probe review | 0.270 |
| alternate anchor feature run | 10.671 |
| visualization | 1.114 |
| validation | 0.200 |
| overall before reports | 79.111 |
| plot layout revision | 2.856 |

Verified 13 input hashes before and after processing. The manifest records output hashes and the primary output freeze before probe review. The Stage 7 process blocked access to the physiological reference file. The regression suite used synthetic fixtures for parser and video tests.

## Scope and limitations

The comparison covers one video and two common primary windows. Tracking uncertainty, shared background periodicity and reference clock alignment remain unresolved. The synthetic shared-motion fixture demonstrates that coherent background signals can pass this selector. The group center and confidence are engineering diagnostics. Spatial diagnostics use label adjacency. Optional mask plots and Stage 3.2 clips were omitted.

[Manifest](stage7_summary.json) · [Frozen configuration](stage7_config.json) · [Regression log](test_results.txt)
