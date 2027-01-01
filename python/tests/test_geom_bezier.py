"""曲線的算法：和 ``fixtures/curves/`` 的標準答案比。

標準答案是用另一套算法算的（``fixtures/curves/make_reference.py``），
TypeScript 端（``packages/geom/tests/bezier.test.ts``）比的是同一份。
"""

import itertools
import json
import math
from typing import Any

import pytest

from shoemaker.geom.bezier import Cubic, Vec2, distance_to_segment, flatten, length, point_at, split
from shoemaker.paths import repo_root
from shoemaker.shared import constants

AGREEMENT = 0.01
"""兩種語言算出來的長度與位置，和標準答案最多差這麼多（公釐）。"""


def _cases() -> list[dict[str, Any]]:
    path = repo_root() / 'fixtures' / 'curves' / 'cubic.json'
    cases: list[dict[str, Any]] = json.loads(path.read_text(encoding='utf-8'))['cases']
    return cases


CASES = _cases()
IDS = [case['name'] for case in CASES]


def _curve(case: dict[str, Any]) -> Cubic:
    p0, p1, p2, p3 = (tuple(point) for point in case['curve'])
    return (p0, p1, p2, p3)


def _distance_to_polyline(point: Vec2, polyline: list[Vec2]) -> float:
    return min(distance_to_segment(point, a, b) for a, b in itertools.pairwise(polyline))


def test_there_are_reference_cases() -> None:
    assert len(CASES) == 20


@pytest.mark.parametrize('case', CASES, ids=IDS)
def test_position_matches_the_reference(case: dict[str, Any]) -> None:
    for sample in case['points']:
        assert math.dist(point_at(_curve(case), sample['t']), sample['at']) < 1e-9


@pytest.mark.parametrize('case', CASES, ids=IDS)
def test_length_matches_the_reference(case: dict[str, Any]) -> None:
    assert abs(length(_curve(case)) - case['length']) < AGREEMENT


@pytest.mark.parametrize('case', CASES, ids=IDS)
def test_flattened_polyline_stays_close_to_the_curve(case: dict[str, Any]) -> None:
    curve = _curve(case)
    polyline = flatten(curve)
    assert polyline[0] == curve[0]
    assert polyline[-1] == curve[3]
    tolerance = constants().flatten_chord
    for sample in case['samples']:
        assert _distance_to_polyline(tuple(sample), polyline) <= tolerance + 1e-9


@pytest.mark.parametrize('case', CASES, ids=IDS)
def test_split_halves_trace_the_same_curve(case: dict[str, Any]) -> None:
    curve = _curve(case)
    first, second = split(curve, 0.3)
    assert first[0] == curve[0]
    assert second[3] == curve[3]
    assert first[3] == second[0]
    for step in range(11):
        s = step / 10
        assert math.dist(point_at(first, s), point_at(curve, 0.3 * s)) < 1e-9
        assert math.dist(point_at(second, s), point_at(curve, 0.3 + 0.7 * s)) < 1e-9


def test_tighter_tolerance_gives_a_closer_length() -> None:
    case = next(case for case in CASES if case['length'] > 100)
    loose = abs(length(_curve(case), 1.0) - case['length'])
    tight = abs(length(_curve(case), 1e-6) - case['length'])
    assert tight <= loose
    assert tight < 1e-5


def test_a_looser_flatten_uses_fewer_points() -> None:
    case = next(case for case in CASES if case['length'] > 100)
    assert len(flatten(_curve(case), 1.0)) < len(flatten(_curve(case), 0.01))
