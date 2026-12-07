"""Deterministic candidate-spectrum sequences and archived signal-level controls."""

from collections import Counter

import numpy as np

from src.candidate_signals import Settings
from src.colour_grouping import group_traces
from src.pulsatility import Config
from src.tracklet_spectra import GRID, peaks
from src.v2_03_pos import analyze
from src.v2_04_synthetic import fixtures as historical_fixtures, specification
from src.v2_06_temporal import candidates, select
from v2_01 import OUTPUTS, read_json, read_table, require, write_json, write_table


V03 = OUTPUTS / 'v2_03_pos_analysis'
V05 = OUTPUTS / 'v2_05_frozen_pos_transfer'


def fixtures():
    """Each spectrum uses two Gaussian peaks with relative amplitudes as specified."""
    return dict(gaussian_width_bpm=2.4, nuisance_bpm=102., window_stride_seconds=10,
                criteria=dict(within_bpm=5, abrupt_and_ramp='each preserves within-5 count',
                              pulse_free='no added false-resolved cases',
                              historical='preserve within-5 count; isolated windows return exact T0'),
                sequences=[
                    dict(name='transient', pulse=[78] * 5, nuisance=[.1, .1, 1.2, .1, .1]),
                    dict(name='steady_low', pulse=[54] * 5, nuisance=[.7, .8, 1.05, .8, .7]),
                    dict(name='sustained_nuisance', pulse=[78] * 5, nuisance=[1.3] * 5),
                    dict(name='abrupt', pulse=[66, 66, 90, 90, 90], nuisance=[.45] * 5),
                    dict(name='ramp', pulse=[60, 66, 72, 78, 84], nuisance=[.6] * 5),
                    dict(name='missing_support', pulse=[78] * 5, nuisance=[1.2, .1, None, .1, 1.2]),
                    dict(name='pulse_free', pulse=[None] * 5, nuisance=[1.] * 5),
                ], historical=specification())


def outcome(row, pulse, suite):
    fields = dict(suite=suite, fixture=row['recording'], start_seconds=row['start_seconds'],
                  pulse_bpm=pulse, reason=row['reason'])
    for method in ('t0', 't1'):
        rate = row[f'{method}_bpm']
        error = abs(rate - pulse) if rate is not None and pulse is not None else None
        yield fields | dict(method=method.upper(), predicted_bpm=rate, absolute_error_bpm=error,
                            outcome='abstained' if rate is None else 'false_resolved' if pulse is None else
                            'within_5' if error <= 5 else 'wrong_resolved')


def sequence(spec, definition):
    rows = []
    for i, (pulse, nuisance) in enumerate(zip(definition['pulse'], definition['nuisance'], strict=True)):
        if nuisance is None:
            rate, choices = dict(predicted_bpm=None, reason='synthetic_missing_support'), []
        else:
            centers = GRID * 60
            width = spec['gaussian_width_bpm']
            power = nuisance * np.exp(-.5 * ((centers - spec['nuisance_bpm']) / width) ** 2)
            if pulse is not None:
                power += np.exp(-.5 * ((centers - pulse) / width) ** 2)
            power /= power.sum()
            rate = peaks(GRID, power)
            choices = candidates(rate, power, {}, power)
        rows.append(dict(recording=definition['name'], grid='primary', start_seconds=i * 10.,
                         t0_bpm=rate['predicted_bpm'], reason=rate['reason'], candidates=choices))
    return [item for row, pulse in zip(select(rows), definition['pulse'], strict=True)
            for item in outcome(row, pulse, 'spectrum_sequence')]


def archived(sp):
    settings = read_json(V03 / 'frozen_config.json')
    primary_rows = read_table(V03 / 'synthetic_predictions.csv')
    require(primary_rows == read_table(V05 / 'synthetic_predictions.csv'), 'V2.05 fixtures differ from V2.03')
    expected = {row['fixture']: row for row in primary_rows if
                (row['branch'], row['variant'], row['weighting']) == ('G2', 'P1', 'bounded')}
    seen = set()
    for suite, name, frames, clock, window, pulse, _ in historical_fixtures():
        if suite == 'v2_04':
            continue
        _, _, traces = group_traces(frames, clock, 100)
        fps = window['fps']
        extraction = Settings(**(settings['candidate'] | {'fps': fps}))
        spectral = Config(**(settings['spectral'] | {'fps': fps}))
        result, arrays = analyze([window], clock[:, 0], {'G0': traces['G0'], 'G2': traces['G2']}, extraction, spectral)
        rate, = [r for r in result['predictions'] if
                 (r['branch'], r['variant'], r['weighting']) == ('G2', 'P1', 'bounded')]
        if suite == 'v2_03':
            seen.add(name)
            saved = expected[name]
            value = float(saved['predicted_bpm']) if saved['predicted_bpm'] else None
            require(rate['predicted_bpm'] == value and rate['reason'] == saved['reason'],
                    f'Historical synthetic replay changed {name}')
        choices = []
        if rate['predicted_bpm'] is not None:
            # T1 returns T0 exactly for every isolated fixture. Construct the
            # full candidate set using the sealed writer schema anyway.
            from types import SimpleNamespace

            groups = {}
            for g in rate['group_weights']:
                freq, mass = arrays[f'w0_G2_P1_g{g}']
                spacing = next(row['native_spacing_bpm'] for row in result['groups'] if
                               (row['branch'], row['variant'], row['group']) == ('G2', 'P1', g)) / 60
                groups[g] = SimpleNamespace(spectrum=SimpleNamespace(frequency=freq, mass=mass,
                                                                    spacing=spacing, peak=peaks(freq, mass)))
            power = arrays['w0_G2_P1_bounded']
            choices = candidates(rate, power, groups, power)
        selected, = select([dict(recording=name, grid='primary', start_seconds=0.,
                                 t0_bpm=rate['predicted_bpm'], reason=rate['reason'], candidates=choices)])
        yield from outcome(selected, 60 * pulse if pulse is not None else None, suite)
    require(seen == expected.keys() and sp['historical'] == specification(), 'Historical fixture population differs')


def synthetic(out, config):
    spec = config['synthetic_sequences']
    rows = [item for definition in spec['sequences'] for item in sequence(spec, definition)]
    rows.extend(archived(spec))
    summary = {}
    for scope in ('historical', *(definition['name'] for definition in spec['sequences'])):
        summary[scope] = {method: dict(Counter(r['outcome'] for r in rows if r['method'] == method and
                           (r['suite'] != 'spectrum_sequence' if scope == 'historical' else
                            r['suite'] == 'spectrum_sequence' and r['fixture'] == scope))) for method in ('T0', 'T1')}
    write_table(out / 'synthetic_outcomes.csv', rows)
    write_json(out / 'synthetic_summary.json', summary)
