# V2.01 synthetic stress results

The pulse fixture uses 109.8 BPM. The distinct-colour background nuisance uses 67.2 BPM. Candidate proximity uses ±5 BPM and the three native interior spectral peaks. Flat and absent-group cases test abstention. The regression log separately records arithmetic invariants.

| Fixture | Variant | Weight | Method | Rate (BPM) | Eligible groups | Candidate within 5, top 1 / top 3 | Outcome |
|---|---|---|---|---:|---:|---:|---|
| distinct_background | G0 | single | pos | 67.8000 | 1 | 0 / 1 | off target |
| distinct_background | G0 | single | chrom | 111.0000 | 1 | 1 / 1 | pulse within 5 |
| distinct_background | G1 | equal | pos | — | 1 | 1 / 1 | fewer_than_two_eligible_groups |
| distinct_background | G1 | bounded | pos | — | 1 | 1 / 1 | fewer_than_two_eligible_groups |
| distinct_background | G1 | equal | chrom | — | 1 | 1 / 1 | fewer_than_two_eligible_groups |
| distinct_background | G1 | bounded | chrom | — | 1 | 1 / 1 | fewer_than_two_eligible_groups |
| distinct_background | G2 | equal | pos | — | 1 | 1 / 1 | fewer_than_two_eligible_groups |
| distinct_background | G2 | bounded | pos | — | 1 | 1 / 1 | fewer_than_two_eligible_groups |
| distinct_background | G2 | equal | chrom | — | 1 | 1 / 1 | fewer_than_two_eligible_groups |
| distinct_background | G2 | bounded | chrom | — | 1 | 1 / 1 | fewer_than_two_eligible_groups |
| same_colour_dilution | G0 | single | pos | 111.0000 | 1 | 1 / 1 | pulse within 5 |
| same_colour_dilution | G0 | single | chrom | 111.0000 | 1 | 1 / 1 | pulse within 5 |
| same_colour_dilution | G1 | equal | pos | — | 1 | 0 / 1 | fewer_than_two_eligible_groups |
| same_colour_dilution | G1 | bounded | pos | — | 1 | 0 / 1 | fewer_than_two_eligible_groups |
| same_colour_dilution | G1 | equal | chrom | — | 1 | 0 / 1 | fewer_than_two_eligible_groups |
| same_colour_dilution | G1 | bounded | chrom | — | 1 | 0 / 1 | fewer_than_two_eligible_groups |
| same_colour_dilution | G2 | equal | pos | 111.0000 | 5 | 5 / 5 | pulse within 5 |
| same_colour_dilution | G2 | bounded | pos | 111.0000 | 5 | 5 / 5 | pulse within 5 |
| same_colour_dilution | G2 | equal | chrom | 111.0000 | 5 | 5 / 5 | pulse within 5 |
| same_colour_dilution | G2 | bounded | chrom | 111.0000 | 5 | 5 / 5 | pulse within 5 |
| illumination_shift | G0 | single | pos | 67.8000 | 1 | 0 / 1 | off target |
| illumination_shift | G0 | single | chrom | 111.0000 | 1 | 1 / 1 | pulse within 5 |
| illumination_shift | G1 | equal | pos | — | 1 | 1 / 1 | fewer_than_two_eligible_groups |
| illumination_shift | G1 | bounded | pos | — | 1 | 1 / 1 | fewer_than_two_eligible_groups |
| illumination_shift | G1 | equal | chrom | — | 1 | 1 / 1 | fewer_than_two_eligible_groups |
| illumination_shift | G1 | bounded | chrom | — | 1 | 1 / 1 | fewer_than_two_eligible_groups |
| illumination_shift | G2 | equal | pos | 67.8000 | 7 | 1 / 1 | off target |
| illumination_shift | G2 | bounded | pos | 67.8000 | 7 | 1 / 1 | off target |
| illumination_shift | G2 | equal | chrom | 58.8000 | 7 | 1 / 1 | off target |
| illumination_shift | G2 | bounded | chrom | 58.8000 | 7 | 1 / 1 | off target |
| pulse_free_nuisance | G0 | single | pos | — | 0 | — | no_eligible_spectrum |
| pulse_free_nuisance | G0 | single | chrom | — | 0 | — | no_eligible_spectrum |
| pulse_free_nuisance | G1 | equal | pos | — | 0 | — | fewer_than_two_eligible_groups |
| pulse_free_nuisance | G1 | bounded | pos | — | 0 | — | fewer_than_two_eligible_groups |
| pulse_free_nuisance | G1 | equal | chrom | — | 0 | — | fewer_than_two_eligible_groups |
| pulse_free_nuisance | G1 | bounded | chrom | — | 0 | — | fewer_than_two_eligible_groups |
| pulse_free_nuisance | G2 | equal | pos | — | 0 | — | fewer_than_two_eligible_groups |
| pulse_free_nuisance | G2 | bounded | pos | — | 0 | — | fewer_than_two_eligible_groups |
| pulse_free_nuisance | G2 | equal | chrom | — | 0 | — | fewer_than_two_eligible_groups |
| pulse_free_nuisance | G2 | bounded | chrom | — | 0 | — | fewer_than_two_eligible_groups |
| flat_rgb | G0 | single | pos | — | 0 | — | no_eligible_spectrum |
| flat_rgb | G0 | single | chrom | — | 0 | — | no_eligible_spectrum |
| flat_rgb | G1 | equal | pos | — | 0 | — | fewer_than_two_eligible_groups |
| flat_rgb | G1 | bounded | pos | — | 0 | — | fewer_than_two_eligible_groups |
| flat_rgb | G1 | equal | chrom | — | 0 | — | fewer_than_two_eligible_groups |
| flat_rgb | G1 | bounded | chrom | — | 0 | — | fewer_than_two_eligible_groups |
| flat_rgb | G2 | equal | pos | — | 0 | — | fewer_than_two_eligible_groups |
| flat_rgb | G2 | bounded | pos | — | 0 | — | fewer_than_two_eligible_groups |
| flat_rgb | G2 | equal | chrom | — | 0 | — | fewer_than_two_eligible_groups |
| flat_rgb | G2 | bounded | chrom | — | 0 | — | fewer_than_two_eligible_groups |
| absent_groups | G0 | single | pos | — | 0 | — | no_eligible_spectrum |
| absent_groups | G0 | single | chrom | — | 0 | — | no_eligible_spectrum |
| absent_groups | G1 | equal | pos | — | 0 | — | fewer_than_two_eligible_groups |
| absent_groups | G1 | bounded | pos | — | 0 | — | fewer_than_two_eligible_groups |
| absent_groups | G1 | equal | chrom | — | 0 | — | fewer_than_two_eligible_groups |
| absent_groups | G1 | bounded | chrom | — | 0 | — | fewer_than_two_eligible_groups |
| absent_groups | G2 | equal | pos | — | 0 | — | fewer_than_two_eligible_groups |
| absent_groups | G2 | bounded | pos | — | 0 | — | fewer_than_two_eligible_groups |
| absent_groups | G2 | equal | chrom | — | 0 | — | fewer_than_two_eligible_groups |
| absent_groups | G2 | bounded | chrom | — | 0 | — | fewer_than_two_eligible_groups |

## Membership transitions and green-channel pulse amplitude

The fixture uses the input patch's matched prototype. The diagnostic compares changing membership with membership fixed to the first synthetic frame, using the same RGB. Amplitude is fitted at the known pulse frequency over the first 10 s. The illumination shift occurs at 12 s, and frame-to-frame changes use the complete sequence.

| Fixture | Variant | Max weight jump | Frames with a weight change | Pulse-frequency membership amplitude | Pooled green amplitude | Fixed-weight green amplitude | Input patch green amplitude |
|---|---|---:|---:|---:|---:|---:|---:|
| same_colour_dilution | G1 | 1.0000 | 438 | 0.0036 | 0.0029 | 0.3750 | 0.7500 |
| same_colour_dilution | G2 | 0.0004 | 899 | 0.0000 | 0.3750 | 0.3750 | 0.7500 |
| illumination_shift | G1 | 1.0000 | 134 | 0.0000 | 0.6971 | 0.6971 | 0.7500 |
| illumination_shift | G2 | 0.0115 | 899 | 0.0000 | 0.6971 | 0.6971 | 0.7500 |

Pulse-free fixtures resolved 0 / 30 planned rows. A resolved nuisance frequency is a scientific failure case.
