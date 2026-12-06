# Stage 4 verification and tracking suitability

Status: **complete_video**. Accounted for **1368 frames, 204,781 observations, 12,270 distinct IDs**.

Original input: `C:\CODING\rppg_btp\vid.avi`. Persisted maps: `C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3/label_maps`. Decoder: MSMF, [480, 640], 29.609362 FPS. Last decoder time 46.167830300 s.

Interpreter: `C:\CODING\rppg_btp\.venv-cuda\Scripts\python.exe`. No installation or environment changes.

```powershell
Set-Location 'C:\CODING\rppg_btp\Temporal_Superpixel_rPPG'
C:\CODING\rppg_btp\.venv-cuda\Scripts\python.exe C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\stage4.py
```

Full-resolution unmodified decoded uint8 pixels were reduced in explicit RGB order using compact observed IDs and float64 bincount sums. No blur, resize, normalization, temporal filtering, skin threshold or reference selection. Every short track is preserved; absent samples have no row and IDs are never joined.

The extraction streams one frame and one persisted map at a time; the existing reader buffers at most one 50-map chunk. Compact scalar observation traces are retained for diagnostics, not the decoded video.

## Alignment, validity and integrity

Verified input SHA256 against the Stage 3 baseline, exact Stage 3 map-manifest/metadata/lifetime hashes, chunk hashes and per-frame map hashes. Video/map/metadata indices, both timestamps, FPS, backend, shape, observed ID sets, region areas, birth ages and gap-free lifecycles were checked. Full runs require EOF in every stream. Counts reconcile with the selected Stage 3 audit. Prefix smoke runs deliberately stop before EOF and do not claim full-count reconciliation.

All 204,781 stored observations reloaded with exact RGB/timestamp/trace equality. 9 targeted direct mask means are stored in JSON; no independent full video replay was needed.

Observation types: `{"initial": 149, "inherited": 192511, "birth": 12121}`. Missing confidence: 12,270. Initial/birth scores are blank/None; zero inherited confidence remains zero. A valid spatial mean is independent of correspondence reliability. Geometric confidence is IoU × current support × valid flow coverage; it is not calibrated probability.

Selected Stage 3 chunks contain maps, frame indices and timestamps only; no persisted per-pixel flow/visibility masks. Region-level valid_flow_coverage is preserved as metadata and is not a mask. Full-region means are retained.

Selected input hashes were unchanged before/after. Stat inventories (size and nanosecond modification time) were unchanged for all 464 prior artifacts. This inventory is distinct from the content hashes recorded for selected inputs/maps. The original ground_truth.txt was never opened, even for hashing; only video provenance fields from existing summaries were used.

## Track availability

Inclusive comparison: last_timestamp - first_timestamp >= D (tolerance 1e-6 s); consecutive indices, no gaps. One observation has span 0 s. No extra 1/FPS is added.

| Minimum span | Decoder / nominal IDs | Fraction all IDs | Mean pixel coverage | Accepted confidence mean / p05 |
| --- | --- | --- | --- | --- |
| 1.6 s | 349 / 349 | 2.8443% | 78.5575% | 0.7841097923554882 / 0.4471323590356665 |
| 5 s | 154 / 154 | 1.2551% | 70.6331% | 0.7955447183522227 / 0.4817523354583215 |
| 10 s | 113 / 113 | 0.9209% | 66.4697% | 0.8014039239825916 / 0.5002584579084692 |
| 20 s | 91 / 91 | 0.7416% | 61.3887% | 0.8069786177016025 / 0.5221484799783579 |

Coverage uses retrospectively eligible full regions over the entire run, including periods with no eligible pixels. It is not skin coverage. Per-track confidence means/p05 and pooled accepted-observation distributions are separate in JSON.

A track covers both real-time endpoints: first <= start and last >= start+20, tolerance 1e-6 s; full windows only. Confidence distributions exclude unavailable birth/initial scores. Coverage is retrospective full-region pixel area, not valid tissue area.

| Window (s) | Tracks covering endpoints | Mean pixel coverage |
| --- | --- | --- |
| 0–20 | 83 | 60.0125% |
| 10–30 | 79 | 57.5860% |
| 20–40 | 81 | 58.7707% |

All-ID median lifetime: 2.0 observations; median decoder span 0.03377310000000033 s. End-censored durations are lower bounds. A 1.6 s window is a useful short POS processing-window diagnostic; it cannot establish robust heart-rate estimation.

## Abrupt changes and visual diagnostics

Descriptive flags only: |area[t]-area[t-1]|/area[t-1] > 0.25; max absolute R/G/B step > 10 decoded levels. Not signal-quality gates or proof of identity switches.

Across 192,511 within-ID transitions: 11,216 area flags and 5,362 RGB flags. Per-track maxima/counts, centroid path lengths, raw means and accepted-score summaries are in track_rgb_summary.csv. No temporal changes were removed or repaired.

Within full Stage 3 decoder-span strata [0,1.6),[1.6,5),[5,20),[20,inf), select low/median/high mean accepted confidence (round quantile index; ID tie-break); add smallest one-observation ID and six fixed frame-0 image probes. Diagnostic only; no region eligibility/ROI scoring.

Each selected track has raw RGB, area, centroid displacement and geometric confidence plots. Missing confidence appears as a gap. Selected-track overlays show first/middle/last observations. Overview images mark all >=20 s IDs, and separate original PNGs provide visual context; yellow tint and green boundaries are drawing only. The smoke overview uses full-artifact lifetimes for illustration; its availability metrics use only the observed prefix.

## Reuse and schema

`rgb_observations.csv.gz` is the reusable long table: one row per observed (frame_index,persistent_id), all Stage 3 columns retained, plus mean_r/mean_g/mean_b, decoder_backend, observation_valid and correspondence_score_available. Coordinates/motion are pixels, area is pixel count, timestamps are seconds, raw means are decoded levels [0,255]. Half-open bounding boxes preserve Stage 3 definitions. IDs/counts are integer, arithmetic is float64, flags boolean; unavailable values are blank. Exact per-column types/units are in stage4_summary.json.

```python
from src.rgb_extraction import iter_rgb_observations
for row in iter_rgb_observations('outputs/stage4/rgb_observations.csv.gz'):
    rgb = (row['mean_r'], row['mean_g'], row['mean_b'])
    # Later consumers share these same observations; do not impute missing IDs.
```

`track_rgb_summary.csv` contains one row per ID with observed endpoints/spans, censoring, score availability, area statistics, raw temporal channel means and abrupt-change diagnostics. It does not replace the raw table.

## Runtime

Extraction wall: 145.582 s (9.397 FPS); total measured through final integrity checks: 222.804 s. Final manifest/report serialization is excluded. No real-time claim.

```json
{
  "provenance_and_setup": 2.939374099994893,
  "decode": 14.182305700000143,
  "map_read_hash_verify": 8.825377600238426,
  "metadata_read": 22.999679099884816,
  "alignment_and_rgb_reductions": 73.56548410022515,
  "table_write_and_aggregation": 22.518101400186424,
  "overlays_and_pixel_spot_checks": 3.390710099818534,
  "end_of_stream_checks": 0.00588199999765493,
  "track_diagnostics_and_plots": 42.10130809999828,
  "storage_reload_verification": 29.2515706000122,
  "final_integrity_checks": 2.9285464999993565
}
```

## Suitability and stopping point

Structural success does not establish useful subject tissue correspondence. Every-frame independent SLIC and geometric one-to-one overlap matching can change region extent, drift, fragment, or accept incorrect tissue. Region-level flow support cannot identify which original pixels are valid. Long background tracks and stable RGB means can be misleading. Reference synchronization and acquisition timing remain unverified; nominal/decoder timestamps may come from container FPS rather than a physiological reference clock.

A separate visual-review and test addendum below records the actual assessment. If plausible stable subject regions are scarce or contaminated, a targeted Stage 3.2 hole-repair/stability experiment is needed before controlled POS/CHROM work. The CUDA every-frame SLIC implementation remains provisional for future tracking runs; this stage reuses the complete CPU baseline. No tracking rerun, face/landmark analysis, POS, CHROM, pulse scoring, fusion or HR estimation was performed. Stop at Stage 4.

Outputs: `C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage4`. Raw table, track summary and generated plots/overlays are content-hashed in JSON; the JSON/report do not self-hash.

## Executed tests and visual review - 1 December 2026

All **63 tests passed in 8.695 s**: 54 existing regression methods and 9 new Stage 4 methods. The early/extra-stream test covers six separate video/map/metadata failure cases. Reference-parser regressions use only temporary synthetic fixtures; the original dataset reference file was never opened. Tests use synthetic flow/segmentation fixtures; the source video was not retracked.

Exact commands executed from the project directory:

```powershell
..\.venv-cuda\Scripts\python.exe -m unittest discover -s tests -v
..\.venv-cuda\Scripts\python.exe stage4.py --max-frames 30 --output outputs/stage4/smoke30
..\.venv-cuda\Scripts\python.exe stage4.py
```

These extraction commands refuse to overwrite the saved tables. A repeat run needs a fresh output subdirectory, for example `--output outputs/stage4/review_repeat`; the saved data and loader can be reviewed without decoding again.

The 30-frame smoke passed with **4,472 observations and 361 IDs**, exact table reload, alignment/area checks, targeted original-pixel means and unchanged selected inputs. Smoke extraction took **7.138 s**, and its measured total including diagnostics was **33.583 s**. The subsequent single full extraction took **145.582 s** (9.397 FPS), and **222.804 s** through final integrity checks, excluding import/startup and final serialization. The full table is **27,173,695 bytes**; the track summary is **2,944,325 bytes**. There are **18 fixed-sample raw RGB plots and 59 overlay/original PNGs**. No second full video decode or full tracking/map audit was performed.

### Observed suitability

The >=20 s overlays at frames **0, 683 and 1367** show predominantly wall/background coverage, plus clothing and hair. A few plausible subject regions exist. Their presence does not establish that enough clean, stable tissue traces exist for a controlled physiological POS/CHROM comparison.

- **Forehead ID 68** spans the full 46.1678303 s. It looks plausibly located on the forehead at the reviewed times, but its footprint extends downward by the end. Area ranges from **2,184 to 4,104 pixels**, with **174 consecutive jumps >25%**, a maximum relative area step of **59.08%**, and a maximum centroid step of **21.38 px**. Its mean geometric confidence is **0.8313**, while its p05 is **0.5265**. In the raw plot, repeated geometry and RGB deviations become especially apparent after about 24 s. Absence of >10-level RGB steps does not make its changing support clean.
- **Cheek/under-eye ID 80**, identified by visual inspection of the overview and checked at original image pixel (380,280), also spans the full video. It has **107 area jumps >25%**, area **1,580 to 3,226 pixels**, **6 RGB steps >10 levels**, and a maximum channel step of **32.88 levels**. Its mean confidence **0.8635** does not resolve the changing eye/face boundary.
- **ID 52** lies across hair/forehead boundaries and has **63 area jumps >25%**. Long-lived labels on or near the subject do not necessarily isolate useful tissue.
- **Wall ID 76** has very stable raw means while its centroid and confidence fluctuate. **Background ID 15** has high mean confidence (**0.9849**) yet isolated area and RGB spikes. These counterexamples show why lifetime, stable means and accepted-only confidence cannot certify tissue identity. Some overlay headers obscure top-edge details; clean original frame PNGs retain the full image.
- **Short ID 2368** shows a large RGB transition over only two observations with low accepted confidence. **Single-observation ID 12** retains valid RGB while its confidence plot is empty, as required for unavailable correspondence evidence.

These are diagnostic observations, not anatomical labels or an automatic region-selection input. Visual checks are sparse in time and cannot quantify ID-switch or tissue-accuracy rates.

Across the **91 tracks spanning >=20 s**, **25** have at least one area jump >25% and **19** have at least one RGB step >10 levels. Pooled accepted confidence is **0.8070** (p05 **0.5221**), but the distribution of per-track mean confidence has median **0.8182** and minimum **0.6128**. There is no calibrated reliable-track count. The **83 / 79 / 81** full-window counts are structural eligibility counts only.

**Decision:** raw extraction and reuse pass. Stable subject correspondence is insufficiently established for a controlled physiological POS/CHROM comparison. A **targeted Stage 3.2 hole-repair/stability experiment is warranted** before that comparison, because plausible subject tracks are sparse and show support-change contamination. The existing traces can support implementation diagnostics, with their limitations retained. Do not force a physiological readiness pass.

A future, separately requested stability experiment should preserve all raw observations and compare support/centroid continuity against the provisional CUDA every-frame SLIC baseline on matched segments. No Stage 3.2 experiment, ROI selection, pulse processing or Stage 5 work was started.

Reviewed paths and exact per-track excerpts are in [stage4_review_evidence.json](stage4_review_evidence.json). Representative views:

- [Forehead RGB/area/centroid/confidence](plots/track_00068_raw_rgb.png)
- [Stable background counterexample](plots/track_00076_raw_rgb.png)
- [Short-track example](plots/track_02368_raw_rgb.png)
- [Unavailable-confidence example](plots/track_00012_raw_rgb.png)
- [Long-track coverage at start](overlays/long20s_frame_0000.png), [middle](overlays/long20s_frame_0683.png), [end](overlays/long20s_frame_1367.png)
- [Forehead footprint at end](overlays/track_00068_frame_1367.png)

The input video SHA256 before and after was `cbe1743bed513aa31c5177f73101dbee223beafa08255e406a44634d95a08a14`. The manifest records selected-input before/after hashes, every map chunk hash, output hashes and final Stage 4 source hashes. Existing Stage 3/3.1 maps and other prior outputs were unchanged. Acquisition/reference synchronization and physiological timing remain unresolved.
