"""Run the approved cache-only V2.06 prediction and evaluation phases."""

import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter

import numpy as np
import scipy

from src.tracklet_spectra import GRID, MIN_COVERAGE, MIN_OBSERVED, peaks, Spectrum
from src.v2_01_evaluation import as_rate, typed_window
from src.v2_04_selection import Group
from src.v2_06_temporal import candidates, select
from v2_01 import (OUTPUTS, PROJECT, REGRESSION, WINDOW_KEY, WORKSPACE, digest, key, project_relative,
                   read_boundary, read_json, read_table, require, unique, verify, write_json, write_table)
from v2_02 import check_boundary, git


V03 = OUTPUTS / 'v2_03_pos_analysis'
V04 = OUTPUTS / 'v2_04_pos_peak_selection'
V05 = OUTPUTS / 'v2_05_frozen_pos_transfer'
INITIAL = OUTPUTS / 'v2_05_frozen_pos_transfer_initial'
OUT = OUTPUTS / 'v2_06_pos_temporal_consistency'
PROMPT = WORKSPACE / 'stagesV2/V2_06_POS_temporal_consistency.md'
CODE = {PROMPT, PROJECT / 'v2_06.py', PROJECT / 'tests/test_v2_06_temporal.py',
        *(PROJECT / 'src' / f'v2_06_{name}.py' for name in ('temporal', 'synthetic', 'evaluate'))}
HISTORICAL = {V03: ('c8cb0cd', 330), V04: ('f73be88', 99), V05: ('368e00b', 270)}
RECORDINGS = ('original_recording', 'recording_02', 'subject_04_placeholder',
              'subject_01_placeholder', 'subject_02_placeholder')
GRID_COUNTS = {'primary': 23, 'secondary': 20}
PROBES = (WORKSPACE / 'ground_truth.txt', WORKSPACE / 'datasets/recording_03/vid.avi',
          WORKSPACE / 'datasets/recording_04/ground_truth.txt',
          V03 / 'evaluation/per_window_errors.csv', V05 / 'evaluation/contact_targets.json',
          OUTPUTS / 'stage14_1e_04/waveform_reference_targets.csv')
PREDICTION_FILES = {'registration.json', 'frozen_config.json', 'input_receipt.json', 'planned_windows.json',
                    'replay_receipt.json', 'prediction_access_receipt.json', 'regression_results.txt',
                    'predictions.csv', 'candidates.csv', 'paths.csv', 'synthetic_outcomes.csv',
                    'synthetic_summary.json'}


def archive_match(path, commit):
    saved = git('show', f'{commit}:{project_relative(path)}')
    require(saved.replace('\r\n', '\n') == path.read_text(encoding='utf-8'),
            f'Git archive differs: {path}')


def historical_inputs(check_git=True):
    inputs = {}
    for directory, (commit, rows) in HISTORICAL.items():
        path = directory / 'prediction_freeze.json'
        if check_git:
            archive_match(path, commit)
        seal = read_json(path)
        require(seal['state'] == 'complete' and not seal['reference_values_accessed'] and
                seal.get('planned_variant_rows', seal.get('planned_rates')) == rows, f'Invalid seal: {path}')
        inputs[path] = digest(path)
        require(all(Path(name).name == name for name in seal['files']), 'Unexpected historical seal path')
        inputs.update({directory / name: sha for name, sha in seal['files'].items()})
        verify({directory / 'registration.json': seal['files']['registration.json']})
        inputs.update({WORKSPACE / name: sha for name, sha in read_json(directory / 'registration.json')['code'].items()})
    receipt_path = V05 / 'recovery_receipt.json'
    verify({receipt_path: inputs[receipt_path]})
    recovery = read_json(receipt_path)
    require(recovery['initial_directory'] == project_relative(INITIAL) and
            recovery['additional_video_decodes'] == 0, 'Unexpected V2.05 recovery origin')
    initial_seal = INITIAL / 'prediction_freeze.json'
    exact = recovery['exact_replayed_outputs']
    require(len(exact) == 9 and all(inputs[V05 / name] == sha for name, sha in exact.items()),
            'V2.05 recovery disagrees with the final seal')
    inputs |= {initial_seal: recovery['initial_prediction_seal_sha256'],
               INITIAL / 'prediction_access_receipt.json': recovery['initial_access_receipt_sha256'],
               INITIAL / 'recorded_v2_05_source.py': recovery['initial_driver_sha256'],
               INITIAL / 'extraction_checkpoint.json': recovery['source_checkpoint_sha256']}
    verify({initial_seal: inputs[initial_seal]})
    initial = read_json(initial_seal)
    require(initial['state'] == 'complete' and not initial['reference_values_accessed'] and
            all(initial['files'][name] == sha for name, sha in exact.items()), 'Invalid V2.05 initial seal')
    inputs |= {INITIAL / name: sha for name, sha in exact.items()}
    verify(inputs)
    require(read_json(INITIAL / 'prediction_access_receipt.json')['denied'] == recovery['initial_receipt'],
            'V2.05 initial audit disagrees with recovery receipt')
    return inputs


def rates(directory, *, group=False):
    return (typed_window(row) for row in read_table(directory / ('groups.csv' if group else 'predictions.csv'))
            if row['variant'] == 'P1' and row['branch'] == 'G2' and (group or row['weighting'] == 'bounded'))


def normalized(mass):
    require(np.isfinite(mass).all() and np.all(mass >= 0) and abs(mass.sum() - 1) <= 1e-12,
            'Spectrum is not unit nonnegative mass')


def compare_peaks(row, resolved):
    require(json.loads(row['top_bpm']) == resolved['top_bpm'] and
            as_rate(row['predicted_bpm']) == resolved['predicted_bpm'] and row['reason'] == resolved['reason'],
            f'Historical peak resolution differs: {key(row)}')


def replay_window(window, aggregate, archive, ordinal, by_group, prior_support):
    prefix = f'w{ordinal}_G2_P1_'
    groups, mixed = {}, np.zeros_like(GRID)
    weights = {int(g): w for g, w in json.loads(aggregate['group_weights']).items()}
    eligible = []
    require(float(aggregate['fps']) == window['fps'], 'Aggregate native FPS differs')
    if weights:
        normalized(np.array(list(weights.values())))
    for group in range(8):
        row = by_group[(*key(window), group)]
        first, stop = (int(row[field]) for field in ('support_first', 'support_stop'))
        native_first, native_stop, shared_first, shared_stop = (int(row[field]) for field in
            ('p1_native_first', 'p1_native_stop', 'p0_shared_first', 'p0_shared_stop'))
        tag = f'{prefix}g{group}'
        require(float(row['fps']) == window['fps'] and row.get('spectrum_key', tag if tag in archive else '') ==
                (tag if tag in archive else ''), 'Frozen group identity differs')
        if prior_support is not None:
            old = prior_support[(*key(window), group)]
            require((old['support_first'], old['support_stop'], old['status']) ==
                    (row['support_first'], row['support_stop'], row['spectrum_status']), 'V2.04 support differs')
        if tag in archive:
            require((first, stop) == (max(native_first, shared_first), min(native_stop, shared_stop)),
                    'P1 shared interior differs')
        if tag not in archive:
            require(row['spectrum_status'] != 'valid_psd' and group not in weights, 'Missing eligible spectrum')
            continue
        require(row['spectrum_status'] == 'valid_psd' and
                window['first_frame'] <= first < stop <= window['last_frame'] + 1 and
                stop - first >= np.ceil(MIN_OBSERVED * (window['last_frame'] + 1 - window['first_frame'])),
                'Invalid shared group support')
        freq, mass = archive[tag]
        normalized(mass)
        spacing = window['fps'] / (stop - first)
        bins = np.fft.rfftfreq(stop - first, 1 / window['fps'])
        np.testing.assert_array_equal(freq, bins[(bins >= GRID[0]) & (bins <= GRID[-1])])
        require(spacing * 60 == float(row['native_spacing_bpm']), 'Frozen native spacing differs')
        peak = peaks(freq, mass)
        compare_peaks(row, peak)
        common = np.interp(GRID, freq, mass, left=0, right=0)
        common /= common.sum()
        normalized(common)
        concentration = float(row['concentration'])
        eligible.append((group, 1 + concentration))
        groups[group] = Group(Spectrum(freq, mass, common, spacing, concentration, peak, 0.),
                              slice(first, stop), row['spectrum_status'])
    require(len(eligible) == int(aggregate['eligible_groups']), 'Eligible group count differs')
    resolved_bpm = as_rate(aggregate['predicted_bpm'])
    tag = prefix + 'bounded'
    require(aggregate.get('spectrum_key', tag if tag in archive else '') ==
            (tag if tag in archive else ''), 'Frozen aggregate identity differs')
    if weights:
        raw = np.array([w for _, w in eligible])
        np.testing.assert_equal(weights, dict(zip((g for g, _ in eligible), raw / raw.sum(), strict=True)))
        for g, w in weights.items():
            mixed += w * groups[g].spectrum.common
    if tag not in archive:
        require(resolved_bpm is None, 'Resolved P1 lacks aggregate spectrum')
        return [], len(eligible), 0.
    power = archive[tag]
    normalized(power)
    np.testing.assert_array_equal(power, mixed)
    spacing = [group.spectrum.spacing for group in groups.values()]
    np.testing.assert_array_equal(json.loads(aggregate['source_spacing_bpm']),
                                  60 * np.array([min(spacing), np.median(spacing), max(spacing)]))
    resolved = peaks(GRID, power, np.median(spacing) / 2)
    if float(aggregate['coverage']) + 1e-12 < MIN_COVERAGE:
        resolved.update(reason='below_60_percent_target_support', predicted_bpm=None)
    compare_peaks(aggregate, resolved)
    return candidates(resolved, power, groups, mixed), len(eligible), float(abs(power - mixed).max())


def replay():
    all_rows, receipts = [], []
    support = unique([typed_window(row) | {'group': int(row['group'])}
                      for row in read_table(V04 / 'group_support.csv')], (*WINDOW_KEY, 'group'))
    archived_s0 = unique([typed_window(row) for row in read_table(V04 / 'predictions.csv')
                          if row['variant'] == 'S0'], WINDOW_KEY)
    for directory, windows in ((V03, read_json(V03 / 'planned_windows.json')),
                               (V05, read_json(V05 / 'planned_windows.json')['windows'])):
        archived = unique(rates(directory), WINDOW_KEY)
        by_group = unique([row | {'group': int(row['group'])} for row in rates(directory, group=True)],
                          (*WINDOW_KEY, 'group'))
        require(archived.keys() == unique(windows, WINDOW_KEY).keys() and len(by_group) == 8 * len(windows),
                'Historical P1 population differs')
        for recording in sorted({row['recording'] for row in windows}):
            local = [row for row in windows if row['recording'] == recording]
            filename = f'{recording}_spectra.npz' if directory == V03 else 'candidate_spectra.npz'
            group_count = 0
            maximum_delta = 0.
            with np.load(directory / filename, allow_pickle=False) as spectra:
                if 'grid_hz' in spectra:
                    np.testing.assert_array_equal(spectra['grid_hz'], GRID)
                for ordinal, window in enumerate(local):
                    rate = archived[key(window)]
                    if directory == V03:
                        s0 = archived_s0[key(window)]
                        require(s0['reason'] == rate['reason'] and
                                as_rate(s0['predicted_bpm']) == as_rate(rate['predicted_bpm']), 'V2.04 S0 differs')
                    scored, count, delta = replay_window(window, rate, spectra, ordinal, by_group,
                                                         support if directory == V03 else None)
                    group_count += count
                    maximum_delta = max(maximum_delta, delta)
                    all_rows.append(window | dict(t0_bpm=as_rate(rate['predicted_bpm']), reason=rate['reason'],
                                                  historical_coverage=float(rate['coverage']),
                                                  source_spacing_bpm=json.loads(rate['source_spacing_bpm'] or 'null'),
                                                  candidates=scored))
            receipts.append(dict(recording=recording, windows=len(local), eligible_group_spectra=group_count,
                                 max_aggregate_reconstruction_delta=maximum_delta, spectrum_archive=filename))
    require(Counter(row['grid'] for row in all_rows) == GRID_COUNTS and
            set(RECORDINGS) == {row['recording'] for row in all_rows}, 'V2.06 plan differs')
    return all_rows, receipts


def predictions(rows):
    selected = select(rows)
    compact = [{k: r[k] for k in (*WINDOW_KEY, 'fps', 't0_bpm', 't1_bpm', 'reason', 'changed',
                                  'historical_coverage', 'source_spacing_bpm')} for r in selected]
    traces = [{k: v for k, v in r.items() if k != 'candidates'} for r in selected]
    origins = [{k: r[k] for k in WINDOW_KEY} | c for r in selected for c in r['candidates']]
    return compact, traces, origins


def predict(out):
    from src.v2_06_synthetic import fixtures, synthetic

    start = perf_counter()
    out.mkdir(exist_ok=False)
    historical = historical_inputs()
    manifest = historical | {path: digest(path) for path in CODE}
    config = dict(band_hz=[.7, 3.5], grid_step_hz=.01, window_seconds=20, stride_seconds=10,
                  local_band_radius_hz=.1, emission_floor=1e-12, emission='log(max(A / max(A), 1e-12))',
                  group_mass='diagnostic only; algebraically identical to aggregate',
                  transition='-min(0.5 * ((f_curr_bpm-f_prev_bpm)/(15*delta_start_seconds/10))**2, 2)',
                  ties='within 1e-12 of global maximum; most T0 choices, then lowest index path',
                  coordinate_ties='absolute 1e-12 Hz proximity tolerance; smaller index wins',
                  isolated='exact T0', abstentions='preserve T0 and split at gaps', offline=True,
                  planned=GRID_COUNTS, synthetic_sequences=fixtures(),
                  screen=['lower pooled primary matched MAE', 'lower primary MAE on >=3 recordings',
                          'preserve prediction coverage by recording', 'preserve primary within-5/planned',
                          'no new false resolutions and preserve historical pulse-present within-5 count',
                          'preserve within-5 on abrupt change and ramp'], goal_mae_bpm=5)
    write_json(out / 'frozen_config.json', config)
    write_json(out / 'input_receipt.json', {project_relative(p): token for p, token in historical.items()})
    write_json(out / 'registration.json', dict(prompt=project_relative(PROMPT), reference_access=False,
               code={project_relative(p): manifest[p] for p in sorted(CODE)},
               config_sha256=digest(out / 'frozen_config.json'), inputs_sha256=digest(out / 'input_receipt.json')))
    command = [sys.executable, '-B', *REGRESSION]
    test_start = perf_counter()
    done = subprocess.run(command, cwd=PROJECT, capture_output=True, text=True, encoding='utf-8', errors='replace')
    (out / 'regression_results.txt').write_text(
        f'{subprocess.list2cmdline(command)}\nPython {sys.version}\nNumPy {np.__version__}\n'
        f'SciPy {scipy.__version__}\nElapsed {perf_counter()-test_start:.3f} seconds\n{done.stdout}{done.stderr}',
        encoding='utf-8')
    require(done.returncode == 0, 'Regression failed; see regression_results.txt')
    with read_boundary(set(manifest), out) as (reads, denied):
        try:
            check_boundary(PROBES)
            synthetic(out, config)
            rows, receipt = replay()
            write_json(out / 'planned_windows.json', [{k: r[k] for k in (*WINDOW_KEY, 'fps')} for r in rows])
            write_json(out / 'replay_receipt.json', dict(recordings=receipt, planned=GRID_COUNTS,
                       exact_cache_reconstruction=True, aggregate_and_group_mass_identical=True))
            tables = predictions(rows)
            require(tables == predictions(list(reversed(rows))), 'Ordering changed predictions or diagnostics')
            for name, table in zip(('predictions.csv', 'paths.csv', 'candidates.csv'), tables, strict=True):
                write_table(out / name, table)
            verify(manifest)
            require(dict(denied) == {project_relative(path): 1 for path in PROBES}, 'Unexpected denied read')
        finally:
            write_json(out / 'prediction_access_receipt.json', dict(allowed=sorted(map(project_relative, manifest)),
                       reads=dict(reads), denied=dict(denied), probes=list(map(project_relative, PROBES)),
                       reference_values_accessed=False, video_decode_calls=0, runtime_seconds=perf_counter()-start))
    write_json(out / 'prediction_freeze.json', dict(state='complete', planned=GRID_COUNTS,
               reference_values_accessed=False, files={name: digest(out / name) for name in sorted(PREDICTION_FILES)}))
    print(f'Sealed V2.06 predictions on {len(rows)} planned windows in {perf_counter()-start:.2f} seconds.')


def verify_seal(out):
    seal = read_json(out / 'prediction_freeze.json')
    require(seal['state'] == 'complete' and seal['planned'] == GRID_COUNTS and
            not seal['reference_values_accessed'] and seal['files'].keys() == PREDICTION_FILES,
            'V2.06 prediction seal is incomplete')
    verify({out / name: sha for name, sha in seal['files'].items()})
    registration = read_json(out / 'registration.json')
    require(registration['code'].keys() == set(map(project_relative, CODE)) and
            registration['config_sha256'] == seal['files']['frozen_config.json'] and
            registration['inputs_sha256'] == seal['files']['input_receipt.json'], 'V2.06 registration differs')
    verify({WORKSPACE / name: sha for name, sha in registration['code'].items()})
    receipt = read_json(out / 'prediction_access_receipt.json')
    require(not receipt['reference_values_accessed'] and not receipt['video_decode_calls'] and
            set(receipt['reads']) <= set(receipt['allowed']) and
            receipt['denied'] == {project_relative(path): 1 for path in PROBES}, 'V2.06 access audit differs')
    return seal


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('phase', choices=('predict', 'evaluate'))
    parser.add_argument('--out', type=Path, default=OUT)
    args = parser.parse_args()
    out = args.out.resolve()
    require(out.parent == OUTPUTS and out.name.startswith('v2_06_'), 'Use a dedicated V2.06 output directory')
    if args.phase == 'predict':
        predict(out)
    else:
        from src.v2_06_evaluate import evaluate

        evaluate(out)


if __name__ == '__main__':
    main()
