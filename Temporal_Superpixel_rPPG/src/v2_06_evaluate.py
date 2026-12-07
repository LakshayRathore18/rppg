"""Evaluate V2.06 only after both historical and current prediction seals verify."""

from collections import defaultdict
import json
from math import fsum
from time import perf_counter

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

from src.v2_01_evaluation import as_rate, metric, typed_window
from v2_01 import WORKSPACE, WINDOW_KEY, digest, key, project_relative, read_boundary, read_json, read_table, require
from v2_01 import unique, verify, write_json, write_table
from v2_02 import check_boundary
from v2_06 import GRID_COUNTS, HISTORICAL, RECORDINGS, V03, V05, archive_match, historical_inputs, verify_seal


METHODS = ('T0', 'T1', 'P0', 'Face ROI POS', 'Frozen G2 CHROM')
CONTROLS = {('P0', 'G2', 'bounded'): 'P0', ('frozen_CHROM', 'G2', 'bounded'): 'Frozen G2 CHROM',
            ('frozen_POS', 'Face ROI', 'historical'): 'Face ROI POS',
            ('frozen_POS', 'Face ROI', 'single'): 'Face ROI POS',
            ('frozen_Face_POS', 'Face ROI', 'single'): 'Face ROI POS'}
REPORT = 'v2_06_verification_report.md'
SCOPES = {'pooled_five': RECORDINGS, 'development_four': RECORDINGS[:4], 'former_transfer_one': RECORDINGS[4:],
          **{r: (r,) for r in RECORDINGS}}


def archive_paths():
    paths = {}
    for directory in (V03, V05):
        receipt_path = directory / 'evaluation/evaluation_receipt.json'
        archive_match(receipt_path, HISTORICAL[directory][0])
        receipt = read_json(receipt_path)
        require(receipt['prediction_freeze_sha256'] == digest(directory / 'prediction_freeze.json'),
                'Historical evaluation references a different prediction seal')
        paths[receipt_path] = digest(receipt_path)
        names = ('per_window_errors.csv',) if directory == V03 else (
            'per_window_errors.csv', 'contact_targets.json', 'reference_access_receipt.json')
        paths |= {directory / 'evaluation' / name: receipt['files'][name] for name in names}
    return paths


def archive_rates(planned):
    frozen, targets = {}, {}
    for directory in (V03, V05):
        for raw in read_table(directory / 'evaluation/per_window_errors.csv'):
            if raw['target'] != 'spectral':
                continue
            row = typed_window(raw)
            identity = key(row)
            require(identity in planned, 'Archived row outside frozen V2.06 plan')
            variant = (row['variant'], row['branch'], row['weighting'])
            if variant == ('P1', 'G2', 'bounded'):
                require(identity not in targets, 'Duplicate compact contact target')
                targets[identity] = as_rate(row['reference_bpm'])
                method = 'T0'
            else:
                method = CONTROLS.get(variant)
            if method:
                index = (*identity, method)
                require(index not in frozen, 'Duplicate frozen comparator')
                frozen[index] = (as_rate(row['predicted_bpm']), row['reason'])
    require(targets.keys() == planned.keys(), 'Missing archived FFT window')
    worker = read_json(V05 / 'evaluation/reference_access_receipt.json')
    target_path = V05 / 'evaluation/contact_targets.json'
    require(worker['prediction_freeze_sha256'] == digest(V05 / 'prediction_freeze.json') and
            worker['targets_sha256'] == digest(target_path), 'V2.05 worker seal differs')
    for row in read_json(target_path):
        if row['target'] == 'spectral':
            identity = key(row)
            require(targets[identity] == as_rate(row['reference_bpm']), 'V2.05 compact contact target differs')
    for grid, expected in (('primary', 21), ('secondary', 18)):
        require(sum(ref is not None for identity, ref in targets.items() if planned[identity]['grid'] == grid)
                == expected, 'Frozen contact support count differs')
    return frozen, targets


def statistics(rows):
    signed = [r['signed_error_bpm'] for r in rows if r['signed_error_bpm'] is not None]
    data = metric(signed, len(rows), sum(r['predicted_bpm'] is not None for r in rows))
    data['target_supported'] = sum(r['reference_bpm'] is not None for r in rows)
    data['prediction_coverage'] = data['resolved'] / data['planned']
    data['joint_coverage'] = data['jointly_supported'] / data['planned']
    for limit in (3, 5, 10):
        data[f'within_{limit}_count'] = sum(abs(value) <= limit for value in signed)
    return data


def equal_recording(rows):
    grouped = defaultdict(list)
    for row in rows:
        grouped[row['recording']].append(row)
    summaries = [statistics(group) for group in grouped.values()]
    result = {}
    for name in ('mae_bpm', 'rmse_bpm', 'bias_bpm', 'prediction_coverage', 'joint_coverage'):
        values = [row[name] for row in summaries if row[name] is not None]
        result[f'equal_recording_{name}'] = fsum(values) / len(values) if values else None
    return result


def summarize(errors):
    native, matched = [], []
    for scope, recordings in SCOPES.items():
        for grid in GRID_COUNTS:
            subset = [r for r in errors if r['recording'] in recordings and r['grid'] == grid]
            if not subset:
                continue
            identity = dict(scope=scope, grid=grid)
            by_method = {m: [r for r in subset if r['method'] == m] for m in METHODS}
            for method, local in by_method.items():
                native.append(identity | dict(method=method) | statistics(local) | equal_recording(local))
            for baseline, alternative in [('T0', 'T1'), *((m, c) for m in METHODS[:2] for c in METHODS[2:])]:
                a, b = by_method[baseline], by_method[alternative]
                pairs = list(zip(a, b, strict=True))
                require(all(key(x) == key(y) for x, y in pairs), 'Mismatched comparator window')
                exact = [(x, y) for x, y in pairs if None not in (x['signed_error_bpm'], y['signed_error_bpm'])]
                left, right = ([pair[i] for pair in exact] for i in (0, 1))
                record = identity | dict(method_a=baseline, method_b=alternative, planned=len(pairs),
                                         matched=len(exact),
                                         only_a=sum(x['signed_error_bpm'] is not None and y['signed_error_bpm'] is None
                                                    for x, y in pairs),
                                         only_b=sum(y['signed_error_bpm'] is not None and x['signed_error_bpm'] is None
                                                    for x, y in pairs),
                                         windows=[f"{x['recording']} [{x['start_seconds']:g},{x['end_seconds']:g})"
                                                  for x, _ in exact])
                for label, local in (('a', left), ('b', right)):
                    summary = statistics(local) | equal_recording(local) if local else {}
                    record |= {f'{label}_{field}': value for field, value in summary.items()}
                matched.append(record)
    return native, matched


def transitions(paths, candidate_rows, errors):
    paths_by_key = unique(paths, WINDOW_KEY)
    groups = defaultdict(list)
    for row in candidate_rows:
        groups[key(row)].append(row)
    rates = unique(errors, (*WINDOW_KEY, 'method'))
    for row in paths:
        if row['changed'] != 'True':
            continue
        identity = key(row)
        t0, t1 = (rates[(*identity, method)] for method in ('T0', 'T1'))
        first, second = t0['signed_error_bpm'], t1['signed_error_bpm']
        reference = t0['reference_bpm']
        neighbors = []
        for other_key, other in paths_by_key.items():
            if (other['recording'], other['grid'], other['segment']) != (row['recording'], row['grid'], row['segment']):
                continue
            if abs(other['start_seconds'] - row['start_seconds']) != 10:
                continue
            e0, e1 = (rates[(*other_key, method)]['signed_error_bpm'] for method in ('T0', 'T1'))
            neighbors.append(dict(start_seconds=other['start_seconds'], changed=other['changed'] == 'True',
                                  error_change_bpm=abs(e1)-abs(e0) if None not in (e0, e1) else None))
        def source_errors(candidate):
            return [abs(60 * src['native_hz'] - reference) for src in json.loads(candidate['sources'])]

        nearby = [err for candidate in groups[identity] for err in source_errors(candidate)] if reference is not None else []
        base = next(c for c in groups[identity] if c['unchanged'] == 'True')
        yield row | dict(reference_bpm=reference, t0_error_bpm=first, t1_error_bpm=second,
                         nearest_native_candidate_error_bpm=min(nearby, default=None),
                         native_candidate_within_5=any(error <= 5 for error in nearby) if nearby else None,
                         lost_within_5=abs(first) <= 5 < abs(second) if None not in (first, second) else None,
                         t0_emission=float(base['emission']), t0_sources=json.loads(base['sources']),
                         adjacent_windows=neighbors,
                         adjacent_changed_window_worsened=any(n['changed'] and n['error_change_bpm'] is not None and
                                                             n['error_change_bpm'] > 0 for n in neighbors))


def screen(native, matched, synthetic):
    index = {(r['scope'], r['method']): r for r in native if r['grid'] == 'primary'}
    pairs = {r['scope']: r for r in matched if (r['grid'], r['method_a'], r['method_b']) == ('primary', 'T0', 'T1')}
    pooled = pairs['pooled_five']
    improved = [r for r in RECORDINGS if pairs[r]['b_mae_bpm'] < pairs[r]['a_mae_bpm']]

    def count(suite, method, outcome):
        return synthetic[suite][method].get(outcome, 0)

    criteria = dict(lower_pooled_primary_mae=pooled['b_mae_bpm'] < pooled['a_mae_bpm'],
                    at_least_three_recordings_improved=len(improved) >= 3,
                    preserve_prediction_coverage=all(index[r, 'T0']['resolved'] <= index[r, 'T1']['resolved']
                                                     for r in RECORDINGS),
                    preserve_primary_within_5_planned=index['pooled_five', 'T0']['within_5_count'] <=
                                                      index['pooled_five', 'T1']['within_5_count'],
                    synthetic_false_resolutions_and_historical_accuracy=all(
                        count(suite, 'T0', 'false_resolved') >= count(suite, 'T1', 'false_resolved')
                        for suite in synthetic) and count('historical', 'T0', 'within_5') <= count('historical', 'T1', 'within_5'),
                    preserve_abrupt_and_ramp_within_5=all(count(suite, 'T0', 'within_5') <= count(suite, 'T1', 'within_5')
                                                         for suite in ('abrupt', 'ramp')))
    return dict(passed=all(criteria.values()), criteria=criteria, improved_recordings=improved,
                five_bpm_goal_met=pooled['b_mae_bpm'] <= 5., contact_supported={'primary': 21, 'secondary': 18})


def plots(destination, errors, paths, candidates, native):
    fig, axes = plt.subplots(2, 3, figsize=(13, 7), layout='constrained', sharey=True)
    for ax, recording in zip(axes.flat, RECORDINGS):
        for method, color, marker in [('T0', '#65758b', 'o'), ('T1', '#008070', '^'), ('Contact FFT', '#242535', 'x')]:
            rows = [r for r in errors if r['recording'] == recording and r['grid'] == 'primary' and
                    r['method'] == ('T0' if method == 'Contact FFT' else method)]
            value = 'reference_bpm' if method == 'Contact FFT' else 'predicted_bpm'
            ax.plot([r['start_seconds'] for r in rows], [r[value] for r in rows], color=color, marker=marker, label=method)
        ax.set(title=recording.replace('_placeholder', '').replace('_', ' '), xlabel='Window start (s)', ylabel='BPM')
    axes.flat[-1].axis('off')
    handles, labels = axes.flat[0].get_legend_handles_labels()
    axes.flat[-1].legend(handles, labels, loc='center', frameon=False)
    fig.savefig(destination / 'primary_rates.png', dpi=150)
    plt.close(fig)

    fig, axes = plt.subplots(2, 3, figsize=(13, 7), layout='constrained', sharey=True)
    for ax, recording in zip(axes.flat, RECORDINGS):
        for grid, color, shift in [('primary', '#008070', 0.), ('secondary', '#aa5d24', .55)]:
            dots = [r for r in candidates if r['recording'] == recording and r['grid'] == grid]
            rows = [r for r in paths if r['recording'] == recording and r['grid'] == grid]
            ax.scatter([r['start_seconds'] + shift for r in dots], [float(r['bpm']) for r in dots],
                       color=color, alpha=.24, s=16)
            ax.plot([r['start_seconds'] + shift for r in rows], [as_rate(r['t1_bpm']) for r in rows],
                    color=color, marker='o', label=grid)
        ax.set(title=recording.replace('_placeholder', '').replace('_', ' '), xlabel='Window start (s)', ylabel='BPM')
    axes.flat[-1].axis('off')
    handles, labels = axes.flat[0].get_legend_handles_labels()
    axes.flat[-1].legend(handles, labels, loc='center', frameon=False)
    fig.suptitle('T1 paths and candidate peaks · secondary points offset +0.55 s for readability')
    fig.savefig(destination / 'candidate_paths.png', dpi=150)
    plt.close(fig)

    fig, axes = plt.subplots(1, 2, figsize=(11, 4), layout='constrained')
    for ax, grid in zip(axes, GRID_COUNTS, strict=True):
        local = [r for r in native if r['scope'] == 'pooled_five' and r['grid'] == grid]
        ax.bar(range(len(local)), [r['mae_bpm'] for r in local], color='#4a7b91')
        ax.set(xticks=list(range(len(local))), xticklabels=['T0', 'T1', 'P0', 'Face POS', 'CHROM'],
               title=f'{grid.title()} grid', ylabel='MAE (BPM)')
        for i, row in enumerate(local):
            ax.annotate(f"{row['jointly_supported']}/{row['planned']} joint", (i, row['mae_bpm']),
                        xytext=(0, 4), textcoords='offset points', ha='center', fontsize=8)
        ax.margins(y=.2)
    fig.savefig(destination / 'accuracy_coverage.png', dpi=150)
    plt.close(fig)


def report(out, native, matched, changes, synthetic, verdict, elapsed):
    by_key = {(r['scope'], r['grid'], r['method']): r for r in native}
    first = by_key['pooled_five', 'primary', 'T0']
    second = by_key['pooled_five', 'primary', 'T1']
    status = 'passed' if verdict['passed'] else 'failed'
    lines = ['# V2.06 verification · POS temporal frequency consistency', '',
             f"**The development screen {status}.** Primary MAE on the same {second['jointly_supported']} "
             f"contact-supported windows was {first['mae_bpm']:.2f} BPM for T0 and {second['mae_bpm']:.2f} BPM for T1. "
             f"Within-5 counts were {first['within_5_count']}/{first['planned']} and "
             f"{second['within_5_count']}/{second['planned']} planned. The 5 BPM development goal was "
             f"{'met' if verdict['five_bpm_goal_met'] else 'missed'}.", '',
             '## Primary contact FFT', '', '| Scope | T0 MAE | T1 MAE | T1 predicted / target / joint / planned |',
             '| --- | ---: | ---: | ---: |']
    for scope in SCOPES:
        a, b = (by_key[scope, 'primary', method] for method in ('T0', 'T1'))
        lines.append(f"| {scope} | {a['mae_bpm']:.2f} | {b['mae_bpm']:.2f} | "
                     f"{b['resolved']} / {b['target_supported']} / {b['jointly_supported']} / {b['planned']} |")
    lines += ['', '## Exact pooled comparisons', '', '| Grid | Comparison | Joint | MAE A / B (BPM) |',
              '| --- | --- | ---: | ---: |']
    lines += [f"| {r['grid']} | {r['method_a']} / {r['method_b']} | {r['matched']} | "
              f"{r['a_mae_bpm']:.2f} / {r['b_mae_bpm']:.2f} |" for r in matched if r['scope'] == 'pooled_five']
    lines += ['', 'Primary and secondary windows overlap and are scored separately. Both grids contain overlapping '
              'windows within recordings. All five recordings are known development data. Physical synchronization '
              'and independent-subject performance remain unverified. The frozen V2.05 transfer screen failed.', '',
              '## Screen and diagnostics', '']
    lines += [f"- {name.replace('_', ' ').capitalize()} · {'Pass' if value else 'Fail'}"
              for name, value in verdict['criteria'].items()]
    lines += ['', f"T1 changed {sum(r['grid'] == 'primary' for r in changes)} primary and "
              f"{sum(r['grid'] == 'secondary' for r in changes)} secondary windows. The transition table records "
              'both emissions, the selected transition, nearby native candidates, and changed neighboring errors. '
              'A close group peak does not establish physiological origin. The 0.6 BPM common grid is an '
              'interpolation coordinate. Native spacing is retained in the per-window files.', '',
              '## Synthetic and engineering verification', '',
              '| Fixture | T0 outcomes | T1 outcomes |', '| --- | --- | --- |']
    for name, outcomes in synthetic.items():
        show = lambda method: ', '.join(f'{v} {k.replace("_", " ")}' for k, v in outcomes[method].items())
        lines.append(f"| {name} | {show('T0')} | {show('T1')} |")
    lines += ['', 'The historical fixtures each provide a single window. T1 returned their exact T0 results, '
              'including the 67.8 BPM coherent chromatic false resolution. Historical multi-window source spectra '
              'were unavailable. The new deterministic sequences exercise transient and sustained interference, '
              'low pulse rates, abrupt changes, ramps, missing support, and pulse-free interference. See the '
              'per-window outcomes for persistence and errors following a rate change.', '',
              'The historical P1 aggregate and weighted group common-grid mass were algebraically identical. '
              'The replay reconstructed their stored spectra exactly, so T1 used aggregate mass alone. '
              'The sequence uses preceding and future windows and runs offline. Ties use a single 1e-12 '
              'absolute tolerance from the global maximum. The implementation accumulates the calculated '
              'floating-point terms at 50-digit decimal precision before tie resolution.', '',
              f'The separately sealed evaluation took {elapsed:.2f} s. It used only archived contact FFT summaries '
              'with the frozen nominal-zero clock and support rules. No raw reference values, source frames, '
              'or held-out recordings were opened.', '',
              '```powershell', "$env:OPENBLAS_NUM_THREADS = '1'", "$env:OMP_NUM_THREADS = '1'",
              '..\\.venv-cuda\\Scripts\\python.exe -B v2_06.py predict',
              '..\\.venv-cuda\\Scripts\\python.exe -B v2_06.py evaluate', '```', '',
              '- [Registration](registration.json) · [Replay](replay_receipt.json) · [Regression](regression_results.txt) · [Prediction seal](prediction_freeze.json)',
              '- [Metrics](evaluation/metrics.csv) · [Matched metrics](evaluation/matched_metrics.csv) · [Changed windows](evaluation/candidate_transitions.csv)',
              '- [Synthetic outcome by window](synthetic_outcomes.csv) · [Evaluation receipt](evaluation/evaluation_receipt.json)',
              '- [Primary rates](evaluation/primary_rates.png) · [Candidate paths](evaluation/candidate_paths.png) · [Accuracy and coverage](evaluation/accuracy_coverage.png)']
    (out / REPORT).write_text('\n'.join(lines) + '\n', encoding='utf-8')


def evaluate(out):
    tick = perf_counter()
    verify_seal(out)
    previous = historical_inputs()
    require(read_json(out / 'input_receipt.json') == {project_relative(p): sha for p, sha in previous.items()},
            'Historical inputs differ from the prediction phase')
    seal_sha = digest(out / 'prediction_freeze.json')
    archived = archive_paths()
    raw_probe = WORKSPACE / 'ground_truth.txt'
    destination = out / 'evaluation'
    destination.mkdir(exist_ok=False)
    with read_boundary(set(archived) | set(previous), out) as (reads, denied):
        check_boundary([raw_probe])
        verify(archived)
        planned = unique(read_json(out / 'planned_windows.json'), WINDOW_KEY)
        frozen, targets = archive_rates(planned)
        predictions = unique([typed_window(row) for row in read_table(out / 'predictions.csv')], WINDOW_KEY)
        require(predictions.keys() == planned.keys(), 'Sealed predictions differ from plan')
        errors = []
        for identity, window in sorted(planned.items()):
            reference = targets[identity]
            row = predictions[identity]
            require(float(row['fps']) == window['fps'] and
                    (as_rate(row['t0_bpm']), row['reason']) == frozen[(*identity, 'T0')], 'T0 differs at exact archived window')
            for method in METHODS:
                rate, reason = ((as_rate(row[method.lower() + '_bpm']), row['reason']) if method in METHODS[:2] else
                                frozen.get((*identity, method), (None, 'no_frozen_prediction_row')))
                signed = rate - reference if None not in (rate, reference) else None
                errors.append(window | dict(method=method, predicted_bpm=rate, reference_bpm=reference, reason=reason,
                                            reference_reason='supported' if reference is not None else 'archived_unsupported',
                                            source_spacing_bpm=json.loads(row['source_spacing_bpm']) if method in METHODS[:2] else None,
                                            signed_error_bpm=signed, absolute_error_bpm=abs(signed) if signed is not None else None))
        native, matched = summarize(errors)
        paths = [typed_window(r) for r in read_table(out / 'paths.csv')]
        candidates = [typed_window(r) for r in read_table(out / 'candidates.csv')]
        changes = list(transitions(paths, candidates, errors))
        synthetic = read_json(out / 'synthetic_summary.json')
        verdict = screen(native, matched, synthetic)
        verify(archived)
        verify(previous)
        require(dict(denied) == {project_relative(raw_probe): 1}, 'Unexpected evaluation data access')
    plots(destination, errors, paths, candidates, native)
    verify_seal(out)
    require(seal_sha == digest(out / 'prediction_freeze.json'), 'V2.06 seal changed during evaluation')
    for name, rows in [('metrics.csv', native), ('matched_metrics.csv', matched), ('per_window_errors.csv', errors),
                       ('candidate_transitions.csv', changes)]:
        write_table(destination / name, rows)
    write_json(destination / 'summary.json', verdict)
    elapsed = perf_counter() - tick
    report(out, native, matched, changes, synthetic, verdict, elapsed)
    write_json(destination / 'evaluation_receipt.json', dict(prediction_freeze_sha256=seal_sha,
               inputs={project_relative(path): sha for path, sha in archived.items()},
               reads=dict(reads), denied=dict(denied), raw_values_accessed=False, video_decode_calls=0,
               elapsed_seconds=elapsed, files={path.name: digest(path) for path in sorted(destination.iterdir())},
               report_sha256=digest(out / REPORT)))
    print(f"V2.06 development screen {'passed' if verdict['passed'] else 'failed'}. See {out / REPORT}.")
