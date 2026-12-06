# Stage 4 verification and tracking suitability

Status: **smoke_prefix**. Accounted for **30 frames, 4,472 observations, 361 distinct IDs**.

Original input: `C:\CODING\rppg_btp\vid.avi`. Persisted maps: `C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage3/label_maps`. Decoder: MSMF, [480, 640], 29.609362 FPS. Last decoder time 0.979420000 s.

Interpreter: `C:\CODING\rppg_btp\.venv-cuda\Scripts\python.exe`. No installation or environment changes.

```powershell
Set-Location 'C:\CODING\rppg_btp\Temporal_Superpixel_rPPG'
C:\CODING\rppg_btp\.venv-cuda\Scripts\python.exe C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\stage4.py --max-frames 30 --output outputs/stage4/smoke30
```

Full-resolution unmodified decoded uint8 pixels were reduced in explicit RGB order using compact observed IDs and float64 bincount sums. No blur, resize, normalization, temporal filtering, skin threshold or reference selection. Every short track is preserved; absent samples have no row and IDs are never joined.

The extraction streams one frame and one persisted map at a time; the existing reader buffers at most one 50-map chunk. Compact scalar observation traces are retained for diagnostics, not the decoded video.

## Alignment, validity and integrity

Verified input SHA256 against the Stage 3 baseline, exact Stage 3 map-manifest/metadata/lifetime hashes, chunk hashes and per-frame map hashes. Video/map/metadata indices, both timestamps, FPS, backend, shape, observed ID sets, region areas, birth ages and gap-free lifecycles were checked. Full runs require EOF in every stream. Counts reconcile with the selected Stage 3 audit. Prefix smoke runs deliberately stop before EOF and do not claim full-count reconciliation.

All 4,472 stored observations reloaded with exact RGB/timestamp/trace equality. 9 targeted direct mask means are stored in JSON; no independent full video replay was needed.

Observation types: `{"initial": 149, "inherited": 4111, "birth": 212}`. Missing confidence: 361. Initial/birth scores are blank/None; zero inherited confidence remains zero. A valid spatial mean is independent of correspondence reliability. Geometric confidence is IoU × current support × valid flow coverage; it is not calibrated probability.

Selected Stage 3 chunks contain maps, frame indices and timestamps only; no persisted per-pixel flow/visibility masks. Region-level valid_flow_coverage is preserved as metadata and is not a mask. Full-region means are retained.

Selected input hashes were unchanged before/after. Stat inventories (size and nanosecond modification time) were unchanged for all 464 prior artifacts. This inventory is distinct from the content hashes recorded for selected inputs/maps. The original ground_truth.txt was never opened, even for hashing; only video provenance fields from existing summaries were used.

## Track availability

Inclusive comparison: last_timestamp - first_timestamp >= D (tolerance 1e-6 s); consecutive indices, no gaps. One observation has span 0 s. No extra 1/FPS is added.

| Minimum span | Decoder / nominal IDs | Fraction all IDs | Mean pixel coverage | Accepted confidence mean / p05 |
| --- | --- | --- | --- | --- |
| 1.6 s | 0 / 0 | 0.0000% | 0.0000% | None / None |
| 5 s | 0 / 0 | 0.0000% | 0.0000% | None / None |
| 10 s | 0 / 0 | 0.0000% | 0.0000% | None / None |
| 20 s | 0 / 0 | 0.0000% | 0.0000% | None / None |

Coverage uses retrospectively eligible full regions over the entire run, including periods with no eligible pixels. It is not skin coverage. Per-track confidence means/p05 and pooled accepted-observation distributions are separate in JSON.

A track covers both real-time endpoints: first <= start and last >= start+20, tolerance 1e-6 s; full windows only. Confidence distributions exclude unavailable birth/initial scores. Coverage is retrospective full-region pixel area, not valid tissue area.

| Window (s) | Tracks covering endpoints | Mean pixel coverage |
| --- | --- | --- |

All-ID median lifetime: 5.0 observations; median decoder span 0.1350924 s. End-censored durations are lower bounds. A 1.6 s window is a useful short POS processing-window diagnostic; it cannot establish robust heart-rate estimation.

## Abrupt changes and visual diagnostics

Descriptive flags only: |area[t]-area[t-1]|/area[t-1] > 0.25; max absolute R/G/B step > 10 decoded levels. Not signal-quality gates or proof of identity switches.

Across 4,111 within-ID transitions: 237 area flags and 106 RGB flags. Per-track maxima/counts, centroid path lengths, raw means and accepted-score summaries are in track_rgb_summary.csv. No temporal changes were removed or repaired.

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

Extraction wall: 7.138 s (4.203 FPS); total measured through final integrity checks: 33.583 s. Final manifest/report serialization is excluded. No real-time claim.

```json
{
  "provenance_and_setup": 3.6049108000006527,
  "decode": 1.7778045000013663,
  "map_read_hash_verify": 0.2520764000073541,
  "metadata_read": 0.45590240000456106,
  "alignment_and_rgb_reductions": 1.4078048999799648,
  "table_write_and_aggregation": 0.41284830002405215,
  "overlays_and_pixel_spot_checks": 2.7958326999651035,
  "track_diagnostics_and_plots": 19.59131299999717,
  "storage_reload_verification": 0.6504309000010835,
  "final_integrity_checks": 2.5976296000008006
}
```

## Suitability and stopping point

Structural success does not establish useful subject tissue correspondence. Every-frame independent SLIC and geometric one-to-one overlap matching can change region extent, drift, fragment, or accept incorrect tissue. Region-level flow support cannot identify which original pixels are valid. Long background tracks and stable RGB means can be misleading. Reference synchronization and acquisition timing remain unverified; nominal/decoder timestamps may come from container FPS rather than a physiological reference clock.

A separate visual-review and test addendum below records the actual assessment. If plausible stable subject regions are scarce or contaminated, a targeted Stage 3.2 hole-repair/stability experiment is needed before controlled POS/CHROM work. The CUDA every-frame SLIC implementation remains provisional for future tracking runs; this stage reuses the complete CPU baseline. No tracking rerun, face/landmark analysis, POS, CHROM, pulse scoring, fusion or HR estimation was performed. Stop at Stage 4.

Outputs: `C:\CODING\rppg_btp\Temporal_Superpixel_rPPG\outputs\stage4\smoke30`. Raw table, track summary and generated plots/overlays are content-hashed in JSON; the JSON/report do not self-hash.
