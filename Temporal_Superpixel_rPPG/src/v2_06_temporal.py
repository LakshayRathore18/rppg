"""Offline sequence selection on frozen P1 spectra."""

from collections import defaultdict
from decimal import Decimal, localcontext
from itertools import groupby
from math import log

import numpy as np

from src.tracklet_spectra import GRID
from src.v2_04_selection import candidate_sources
from v2_01 import require


TOLERANCE = 1e-12
STRIDE = 10.
RADIUS = .1


def candidates(rate, power, groups, common):
    if rate['predicted_bpm'] is None:
        return []
    sources = candidate_sources(rate, power, groups)
    base = int(np.argmin(abs(GRID * 60 - rate['predicted_bpm'])))
    require(abs(GRID[base] * 60 - rate['predicted_bpm']) <= TOLERANCE and base in sources,
            'Resolved T0 missing from its aggregate candidates')
    rows = []
    for index, origins in sorted(sources.items()):
        band = abs(GRID - GRID[index]) <= RADIUS + TOLERANCE
        rows.append(dict(index=index, bpm=float(60 * GRID[index]), sources=origins,
                         aggregate_mass=float(power[band].sum()), group_mass=float(common[band].sum()),
                         unchanged=index == base))
    maximum = max(row['aggregate_mass'] for row in rows)
    group_maximum = max(row['group_mass'] for row in rows)
    require(np.isfinite(maximum) and maximum > 0 and np.isfinite(group_maximum) and group_maximum > 0,
            'Invalid candidate-mass normalization')
    for row in rows:
        row['aggregate_normalized'] = row['aggregate_mass'] / maximum
        row['group_normalized'] = row['group_mass'] / group_maximum
        row['emission'] = log(max(row['aggregate_normalized'], TOLERANCE))
    return rows


def transition(first, second, spacing):
    return -min(.5 * ((second['bpm'] - first['bpm']) / (15 * spacing / 10)) ** 2, 2.)


def best_path(lattice, starts):
    """Find the global score maximum, then resolve ties against that maximum."""
    if len(lattice) == 1:
        return [next(row for row in lattice[0] if row['unchanged'])]
    # Accumulate the computed floating-point terms at higher precision so
    # backtracking does not add a new tie tolerance at each window.
    with localcontext() as context:
        context.prec = 50
        return _best_path(lattice, starts)


def _best_path(lattice, starts):
    # For each candidate, keep the maximum suffix score at every exact T0 count.
    suffix = [{} for _ in lattice]
    for pos in reversed(range(len(lattice))):
        for row in lattice[pos]:
            scores = {}
            keep = int(row['unchanged'])
            if pos == len(lattice) - 1:
                scores[keep] = Decimal(row['emission'])
            else:
                for following in lattice[pos + 1]:
                    term = Decimal(transition(row, following, starts[pos + 1] - starts[pos]))
                    for count, score in suffix[pos + 1][following['index']].items():
                        total = Decimal(row['emission']) + term + score
                        scores[keep + count] = max(total, scores.get(keep + count, Decimal('-Infinity')))
            suffix[pos][row['index']] = scores
    maximum = max(score for scores in suffix[0].values() for score in scores.values())
    count = max(n for scores in suffix[0].values() for n, score in scores.items()
                if maximum - score <= Decimal('1e-12'))
    path = []
    threshold = maximum - Decimal('1e-12')
    for pos, rows in enumerate(lattice):
        options = []
        for row in sorted(rows, key=lambda row: row['index']):
            incoming = Decimal(transition(path[-1], row, starts[pos] - starts[pos - 1])) if path else Decimal(0)
            score = suffix[pos][row['index']].get(count, Decimal('-Infinity'))
            options.append((row, incoming, score))
        row, incoming, _ = next(item for item in options if item[1] + item[2] >= threshold)
        path.append(row)
        threshold = threshold - incoming - Decimal(row['emission'])
        count -= int(row['unchanged'])
    return path


def select(windows):
    by_sequence = defaultdict(list)
    for row in windows:
        by_sequence[row['recording'], row['grid']].append(row)
    result = []
    for _, sequence in sorted(by_sequence.items()):
        sequence.sort(key=lambda row: row['start_seconds'])
        segment = 0
        previous = None
        buckets = []
        for row in sequence:
            if (previous is None or not previous['candidates'] or not row['candidates'] or
                    abs(row['start_seconds'] - previous['start_seconds'] - STRIDE) > TOLERANCE):
                segment += 1
            buckets.append((segment, row))
            previous = row
        for segment, bucket in groupby(buckets, key=lambda item: item[0]):
            rows = [row for _, row in bucket]
            if not rows[0]['candidates']:
                result.append(rows[0] | dict(segment=segment, t1_bpm=None, changed=False))
                continue
            starts = [row['start_seconds'] for row in rows]
            path = best_path([row['candidates'] for row in rows], starts)
            previous = None
            score = 0.
            for pos, (row, choice) in enumerate(zip(rows, path, strict=True)):
                incoming = transition(previous, choice, starts[pos] - starts[pos - 1]) if previous else 0.
                score += incoming + choice['emission']
                result.append(row | dict(segment=segment, t1_bpm=row['t0_bpm'] if choice['unchanged'] else choice['bpm'],
                                         changed=not choice['unchanged'], selected_index=choice['index'],
                                         selected_sources=choice['sources'], selected_emission=choice['emission'],
                                         incoming_transition=incoming, cumulative_score=score))
                previous = choice
    return result
