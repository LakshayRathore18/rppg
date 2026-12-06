# Independent development intake and evaluation

**Status:** `awaiting_new_development_data`. The workspace inventory showed the two existing development recordings and the reserved recordings 03 and 04. No authorized new development recording or subject provenance was supplied. Intake, predictions and evaluation are pending. The project team should request access via the official provider using its institution and approved terms. [PURE official request instructions](https://www.tu-ilmenau.de/neurob/data-sets-code/pulse-rate-detection-dataset-pure) · [UBFC official source](https://sites.google.com/view/ybenezeth/ubfcrppg)

## Source and deterministic selection

PURE is the first option. Its documentation describes head-motion conditions and parallel camera and finger-oximeter recordings, with nominal rates of 30 and 60 Hz. The provider requires a request from an academic institution and gives a dataset-request contact on its official page. UBFC is an alternative when new subject and session identities, provenance, consent and usable timing can be established. Parallel capture or timestamps alone leave physical alignment unverified. [PURE acquisition and access](https://www.tu-ilmenau.de/neurob/data-sets-code/pulse-rate-detection-dataset-pure) · [UBFC acquisition](https://sites.google.com/view/ybenezeth/ubfcrppg)

1. Obtain an authorized metadata inventory and provider documentation. Verify that the provider subject/session keys are distinct from current development material and reserved recordings 03/04. Keep the held-out assets sealed.
2. Before opening physiological values or inspecting performance, sort eligible provider subject keys lexicographically after trimming surrounding whitespace. Select the first two distinct subjects with a provider-labeled steady session and a slow-translation session. Break ties by provider session key in lexicographic order. If fewer than two matched-condition subjects are authorized, retain the same metadata order and document the missing condition before freezing the roster. Seek at least two subjects before making a comparison.
3. Freeze the roster, inclusion or metadata-exclusion reasons, condition codes, clock policy, adapter source and version, planned windows, segmentation settings and access allowlist. Record hash receipts for all inputs. Preserve one development result per subject as the unit of interpretation. Keep overlapping windows descriptive within recording. Plan a larger subject-level test on new subjects after this bounded development comparison.

## Intake checklist

- Capture source and provider contact, consent or license basis, authorized uses, acquisition session, camera and PPG model, anonymized subject key, raw-file hashes and separation evidence. Document any permitted derived-data access and sharing controls.
- Preserve native frame order and absolute per-frame timestamps. Record time units and origins for both clocks, timestamp source and clock-domain relationship, duplicate and gap counts, monotonicity and dropped-frame audit. Record trigger, shared-clock or calibration evidence independently of algorithm output, plus documented offsets, drift and sensor/filter latency where available.
- Confirm reference channel identity and PPG waveform availability. Record provider HR units, quality flags, clipping, missing duration, dropout checks and reference-availability rules. Preserve original values. Use the saved reported HR for the frozen conditional policy when compatible. A standalone waveform-derived reference would require its own frozen quality and derivation rule before evaluation.
- Pass the frozen Stage 5 clock check for native processing. If the clock varies beyond its limits, first freeze and validate an adapter on synthetic timing fixtures. Proposed adapter policy uses a uniform grid derived from documented nominal FPS and original frame timestamps, linear RGB interpolation only between consecutive observed frames in the same continuous ID run, and no extrapolation or gap bridging. Preserve the exact native observations and export an index-to-time and interpolation receipt. Mark incompatible comparators unavailable until equivalent support and extraction are demonstrated.
- Assign `verified_physical_sync` only when independent evidence establishes alignment and accounts for known sensor latency. Otherwise use `documented_timestamp_alignment_unverified_physical` when the clock mapping is documented, or `conditional_nominal_zero_unverified` when a common nominal origin is explicitly supported. If no documented relationship or justified nominal origin exists, keep rate errors unavailable. No offset or latency may be fitted from predicted rates.

## Frozen comparators and planned evaluation

Keep POS and CHROM separate. The set is historical V1, T20 equal, and 8 s T-long, T-all and T-new with each of the exact Stage 13.6 equal and bounded weights. For a newly authorized recording, V1 requires replay through equivalent historical eligibility, selection and fusion with the frozen settings. Record incompatibility if those assumptions cannot be met. The short-tracklet methods require an equivalent contiguous observed-ID RGB stream. Use native 20 s windows with the historical 10 s stride and four 8 s anchors at offsets 0, 4, 8 and 12 s. Freeze any alternate-grid sensitivity analysis beforehand and keep it separate.

Generate no candidate memberships, features, scores or predictions from crops, anatomy or references. Seal prediction files and settings before evaluating. Report availability and abstention denominators, within-5-BPM out of planned, conditional or strict MAE/RMSE/bias where supported, and paired T-all versus T-long at matched windows and weights. Include T-new as a short-only diagnostic. Report per-subject direction and condition separately. A crop comparison is retrospective and optional only after the seal. [Frozen comparator contract](frozen_comparators.json)

## Planned commands

The following command is implemented and audits only historical, already frozen outputs. Use a fresh suffix.

```powershell
..\.venv-cuda\Scripts\python.exe -B stage13_7_audit.py --output outputs/stage13_7_repro
```

The dataset adapter and new-data stage commands below are **plans**. Implement and freeze them after authorized intake and reviewer approval of the metadata-only roster.

```text
python independent_development.py intake --manifest <authorized-manifest> --freeze-adapter
python independent_development.py predict --intake-seal <seal> --comparators <frozen-config>
python independent_development.py evaluate --prediction-seal <seal> --reference-policy <frozen-policy>
```

The project team can supply the [intake manifest template](new_recording_manifest_template.json) after receiving authorized access. Preserve the planned minimum subject count and keep recordings 03/04 reserved for a later final evaluation.
