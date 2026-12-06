"""Summarize the authorized 150-frame experiments without reading reference data."""
import csv
import hashlib
import json
from pathlib import Path


def main():
    root = Path(__file__).resolve().parent / 'outputs/stage3_1/benchmarks150_20261201'
    runs = json.loads((root / 'benchmark_runs.json').read_text())
    assert len(runs) == 8 and all(r['frames'] == 150 and r['validation']['passed'] for r in runs)
    assert all(r['source_start_frame'] == 0 and r['fallback_reason'] is None for r in runs)
    before = json.loads((root / 'stage3_preservation_before.json').read_text())
    project = Path(__file__).resolve().parent
    changed = [name for name, digest in before.items()
               if hashlib.sha256((project / name).read_bytes()).hexdigest() != digest]
    assert not changed, changed
    (root / 'stage3_preservation_after.json').write_text(json.dumps({'checked': len(before), 'changed': changed}, indent=2))
    extra = []
    for run in runs:
        tiny_births = births = 0
        with (root / run['name'] / 'region_tracking_metadata.csv').open() as stream:
            for row in csv.DictReader(stream):
                if int(row['frame_index']) > 0 and int(row['birth_frame']) == int(row['frame_index']):
                    births += 1
                    tiny_births += int(row['area_pixels']) < 25
        extra.append({'name': run['name'], 'new_ids': births, 'new_ids_under_25_pixels': tiny_births,
                      'new_ids_per_transition': births / 149, 'refresh_reasons': run['refresh_reasons']})
    (root / 'fragmentation_detail.json').write_text(json.dumps(extra, indent=2))
    rows = list(csv.DictReader((root / 'benchmark_comparison.csv').open()))
    def table(keys):
        lines = ['| ' + ' | '.join(title for _, title in keys) + ' |',
                 '|' + '|'.join('---' for _ in keys) + '|']
        for row in rows:
            values = []
            for key, _ in keys:
                value = row[key]
                try:
                    value = f'{float(value):.3f}' if '.' in value else value
                except ValueError:
                    pass
                values.append(value)
            lines.append('| ' + ' | '.join(values) + ' |')
        return '\n'.join(lines)
    speed = table([('name','Configuration'),('synchronized_compute_seconds','Flow compute s'),
                   ('flow_total_seconds','Flow with transfers s'),('processing_seconds','Pipeline s'),
                   ('external_process_seconds','Whole process s'),('processing_fps','FPS'),
                   ('gpu_util_mean_percent','GPU mean %'),('gpu_util_peak_percent','GPU peak %'),
                   ('peak_device_vram_mib','Sampled peak VRAM MiB')])
    stability = table([('name','Configuration'),('retention_mean','Retention'),
                       ('all_id_lifetime_median_frames','Median lifetime frames'),
                       ('all_id_lifetime_mean_frames','Mean lifetime frames'),
                       ('births_after_initial','New IDs'),('retired','Retirements'),
                       ('valid_pixel_fraction','Valid pixel coverage'),('accepted_iou_mean','Accepted MC IoU'),
                       ('refresh_count','SLIC refreshes')])
    baseline = next(r for r in rows if r['backend']=='cuda' and r['variant']=='baseline')
    cpu = next(r for r in rows if r['backend']=='cpu' and r['variant']=='baseline')
    fragmentation = '\n'.join('| ' + e['name'] + ' | ' + str(e['new_ids_under_25_pixels']) + ' | ' + f"{e['new_ids_per_transition']:.2f}" + ' | ' + str(e['refresh_reasons']) + ' |' for e in extra)
    propagation = [r for r in rows if r['backend']=='cuda' and r['variant']=='propagation']
    min_churn_ratio = min(float(r['births_after_initial']) for r in propagation) / float(baseline['births_after_initial'])
    max_propagation_life = max(float(r['all_id_lifetime_mean_frames']) for r in propagation)
    report = f'''# Stage 3.1 benchmark verification — 1 December 2026

All eight configurations completed on identical consecutive source frames 0–149 at native 640 × 480 resolution using `.venv-cuda`, OpenCV 5.1.0 and four CPU threads. Each run passed persisted geometry, lifecycle, map hash and timeline validation. CUDA was explicitly requested for CUDA runs; every run reports no fallback. No ground truth was opened. No full-video run or Stage 4 work was performed.

## Speed and GPU measurements

{speed}

Flow compute uses synchronized forward and backward Farneback calls for 149 transitions. Flow total adds grayscale conversion, upload and download. Pipeline time excludes two warm-up flow calls and post-run validation; whole-process time includes startup, provenance hashing, warm-up, validation and telemetry polling. FPS is 150 / pipeline seconds. Timings overlap in phase breakdowns and must not all be added together.

NVIDIA telemetry is sampled approximately every 0.25 s plus query overhead during the subprocess lifetime. Mean/peak utilization and peak memory are whole-device samples including other applications, not process-exclusive readings or a guaranteed instantaneous VRAM maximum. CPU runs can therefore also show GPU activity. Raw telemetry, exact commands and execution logs accompany each run.

CUDA baseline flow-compute speedup is {float(cpu['synchronized_compute_seconds'])/float(baseline['synchronized_compute_seconds']):.2f}×; pipeline speedup is {float(cpu['processing_seconds'])/float(baseline['processing_seconds']):.2f}×. Remaining SLIC, propagation checks, association, storage and validation use CPU work.

## Stability and propagation

{stability}

Baseline names include an unused `r5` CLI argument; baseline SLIC runs every transition regardless of that argument. The initial partition is reused identically from Stage 2 for all configurations.

| Configuration | New IDs smaller than 25 pixels | New IDs per transition | Refresh reasons (can overlap) |
|---|---|---|---|
{fragmentation}

The propagation variant backward-warps existing IDs, rejects inconsistent motion/appearance/area/anchor support, and partitions valid propagated regions plus disconnected invalid holes. SLIC refreshes at the configured interval or earlier on degradation. Actual refresh counts and reasons are recorded, so the intervals are maximum periodic gaps rather than guarantees of fixed schedules.

New IDs and retirements measure fragmentation proxies, not proven anatomical identity errors. Tiny-hole births are quantified in `fragmentation_detail.json`. Lifetimes include every ID, including tiny and censored tracks. Coverage is accepted predecessor-consistent tracked pixels, not merely partition completeness (all partitions cover the frame). IoU is motion-compensated and accepted-match-only; it is conditional on successful association. Propagated shapes are compared with their own warped predecessors, which can inflate IoU without establishing faithful tissue boundaries. High coverage/IoU must be assessed alongside births and lifetimes.

## Selected configuration

**Use CUDA with the every-frame SLIC baseline as the conservative Stage 3.1 default for review.** Propagation reduces segmentation work, but its fragmentation and lifetime costs must justify the speed gain. The baseline offers verified GPU speedup with the existing partition behavior and avoids promoting high propagation IoU alone as evidence of stability. This selection is provisional for this short segment, not physiological validation or full-video approval.

Every tested CUDA propagation interval creates at least {min_churn_ratio:.2f}× as many new IDs as the CUDA baseline. Their best mean lifetime is {max_propagation_life:.2f} observations, versus {float(baseline['all_id_lifetime_mean_frames']):.2f} for the baseline. Before promoting propagation, investigate local repair/merging of invalid hole components and stable region granularity while retaining explicit invalidity masks; do not merge holes into existing tracks merely to inflate retention.

## Verification and limits

- All {len(before)} pre-existing Stage 3 artifacts match their pre-benchmark SHA256 hashes; see preservation manifests.
- Minimal diagnostics: first/last samples, numeric metadata and compressed label/validity maps required for validation; no dense candidate logs or intermediate sample overlays.
- 54 regression tests passed before benchmarking, including real CUDA translation/parity verification.
- One measurement per configuration, fixed sequential order; cache, thermal and background-app effects remain. No confidence interval or timing-repeatability claim is made.
- Only one 150-frame prefix was evaluated; motion diversity and long-term lifetimes remain unverified. No ground truth was used for tuning or selection.
- Benchmark CSV, plots, per-run summaries, fragmentation detail and raw telemetry are in `benchmarks150_20261201/`. Stop here for review before longer runs.
'''
    (root / 'benchmark_comparison.md').write_text(speed + '\n\n' + stability + '\n', encoding='utf-8')
    (root.parent / 'stage3_1_benchmark_verification_20261201.md').write_text(report, encoding='utf-8')
    (root / 'selected_configuration.json').write_text(json.dumps({'flow_backend':'cuda', 'variant':'baseline',
        'slic_every_frame':True, 'threads':4, 'selection':'stability and speed balance on frames 0..149',
        'full_video_authorized':False, 'stage4_implemented':False}, indent=2))
    print('Report and comparison tables saved; Stage 3 preservation verified.')


if __name__ == '__main__':
    main()
