"""Verify V2.06 sequence boundaries and dynamic programming against enumeration."""

from decimal import Decimal
from itertools import product
import unittest

from src.v2_04_selection import grid_index
from src.v2_06_temporal import best_path, select, transition


def candidate(index, bpm, emission, unchanged=False):
    return dict(index=index, bpm=bpm, emission=emission, unchanged=unchanged, sources=[])


class TemporalTests(unittest.TestCase):
    def test_dp_against_enumeration(self):
        for delta in (10, 20):
            for tolerance_case in (0., 9e-13, 1.1e-12, .4):
                lattice = [[candidate(0, 60., -tolerance_case), candidate(1, 60., 0., True),
                            candidate(2, 94., -.05)],
                           [candidate(1, 60., 0.), candidate(3, 100., -.28, True)],
                           [candidate(0, 60., 0.), candidate(3, 100., 0., True)]]
                enumeration = []
                for path in product(*lattice):
                    score = sum(Decimal(c['emission']) for c in path)
                    score += sum(Decimal(transition(a, b, delta)) for a, b in zip(path, path[1:]))
                    enumeration.append((score, path))
                maximum = max(score for score, _ in enumeration)
                paths = [path for score, path in enumeration if maximum - score <= Decimal('1e-12')]
                expected = min(paths, key=lambda path: (-sum(c['unchanged'] for c in path),
                                                        tuple(c['index'] for c in path)))
                self.assertEqual(best_path(lattice, [0, delta, 2 * delta]), list(expected))

    def test_ties_use_global_tolerance(self):
        base = candidate(2, 60., -9e-13, True)
        lower, higher = candidate(0, 60., 0.), candidate(1, 60., 0.)
        self.assertEqual(best_path([[higher, base, lower], [higher, base, lower]], [0, 10]), [lower, base])
        self.assertEqual(grid_index(.705), 0)

    def test_gaps_abstentions_and_sequences(self):
        a, b = candidate(0, 60., -10., True), candidate(1, 90., 0.)
        rows = [dict(recording=recording, grid=grid, start_seconds=start,
                     t0_bpm=60. if valid else None, candidates=[a, b] if valid else [])
                for recording, grid, start, valid in (('A', 'primary', 0, True), ('A', 'primary', 10, False),
                    ('A', 'primary', 20, True), ('A', 'primary', 40, True), ('A', 'secondary', 10, True),
                    ('B', 'primary', 10, True))]
        chosen = select(rows[::-1])
        self.assertEqual(chosen, select(rows))
        self.assertEqual([r['t1_bpm'] for r in chosen], [60., None, 60., 60., 60., 60.])
        self.assertEqual([r.get('incoming_transition') for r in chosen], [0., None, 0., 0., 0., 0.])
        self.assertEqual([r['segment'] for r in chosen], [1, 2, 3, 4, 1, 1])

    def test_transition_scale_and_cap(self):
        a = candidate(0, 60., 0.)
        b = candidate(1, 90., 0.)
        self.assertEqual(transition(a, b, 10), -2.)
        self.assertEqual(transition(a, b, 20), -.5)
        self.assertEqual(transition(a, b, 1), -2.)
