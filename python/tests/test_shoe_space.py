"""設計檔放到鞋楦上：點、線在地圖上與 3D 的位置。

主要在「紙盒鞋楦」（``conftest.paper_last``）上測：地圖是長方形，折一下就是 3D，每個位置都手算得出來。
示範鞋楦上只測紙盒測不到的事：邊界是彎的時候，往裡偏的點方向與距離對不對。
"""

import dataclasses
import math
from collections.abc import Callable
from typing import Any

import numpy as np
import pytest

from shoemaker.errors import CodedError
from shoemaker.last.charts import LastCharts, OutsideChartError, load
from shoemaker.mesh import Floats
from shoemaker.paths import repo_root
from shoemaker.shoe.space import LastSpace

type Shoe = dict[str, Any]

EXACT = 1e-12


def _straight(start: str, end: str, chart: str = 'lateral') -> dict[str, Any]:
    return {'on': chart, 'from': start, 'to': end, 'h1': [0, 0], 'h2': [0, 0]}


def _shoe() -> Shoe:
    """紙盒鞋楦上的幾個點與幾條線。這裡只放 ``LastSpace`` 會讀的區塊。"""
    return {
        'points': {
            'p_a': {'on': 'lateral', 'at': [30, 20]},
            'p_b': {'on': 'lateral', 'at': [80, 20]},
            'p_m': {'on': 'medial', 'at': [80, 20]},
            'p_toe': {'on': 'front-center', 't': 0},
            'p_heel': {'on': 'back-center', 't': 0},
            'p_front': {'on': 'front-center', 't': 0.75},
            'p_back': {'on': 'back-center', 't': 0.25},
            'p_foot': {'on': 'feather-lateral', 't': 0.3},
            'p_in': {'on': 'front-center', 't': 0.5, 'inset': {'by': 9, 'toward': 'lateral'}},
            'p_inm': {'on': 'front-center', 't': 0.5, 'inset': {'by': 9, 'toward': 'medial'}},
        },
        'edges': {
            'e_line': _straight('p_a', 'p_b'),
            'e_curve': {'on': 'lateral', 'from': 'p_in', 'to': 'p_back', 'h1': [10, 20], 'h2': [-10, 20]},
            'e_front': {'on': 'front-center', 'from': 'p_toe', 'to': 'p_front'},
            'e_down': {'on': 'front-center', 'from': 'p_front', 'to': 'p_toe'},
            'e_foot': {'on': 'feather-lateral', 'from': 'p_toe', 'to': 'p_heel'},
        },
    }


@pytest.fixture
def space(paper_last: LastCharts) -> LastSpace:
    return LastSpace(paper_last, _shoe())


def _fold(uv: Floats) -> Floats:
    """紙盒鞋楦的答案：外側地圖上的位置折成 3D。"""
    x, y = uv[:, 0], uv[:, 1]
    return np.column_stack([0.8 * x, y, 0.6 * np.minimum(x, 100 - x)])


def _length(points: Floats) -> float:
    return float(np.linalg.norm(np.diff(points, axis=0), axis=1).sum())


# ── 點 ────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ('point', 'chart', 'expected'),
    [
        ('p_a', 'lateral', (30, 20)),
        ('p_m', 'medial', (80, 20)),
        # 比例 0.75 在 t = 0.5（高 10）與 t = 1（高 40）的正中間
        ('p_front', 'lateral', (0, 25)),
        ('p_front', 'medial', (0, 25)),
        ('p_back', 'lateral', (100, 5)),
        ('p_foot', 'lateral', (30, 0)),
        ('p_toe', 'medial', (0, 0)),
        ('p_heel', 'lateral', (100, 0)),
        ('p_in', 'lateral', (9, 10)),
        ('p_inm', 'medial', (9, 10)),
    ],
)
def test_points_on_the_chart(space: LastSpace, point: str, chart: str, expected: tuple[float, float]) -> None:
    assert space.on_chart(point, chart).tolist() == pytest.approx(expected, abs=EXACT)


@pytest.mark.parametrize(
    ('point', 'expected'),
    [
        ('p_a', (24, 20, 18)),
        ('p_b', (64, 20, 12)),
        ('p_m', (64, 20, -12)),
        ('p_front', (0, 25, 0)),
        ('p_foot', (24, 0, 18)),
        ('p_in', (7.2, 10, 5.4)),
        ('p_inm', (7.2, 10, -5.4)),
    ],
)
def test_points_in_space(space: LastSpace, point: str, expected: tuple[float, float, float]) -> None:
    assert space.in_3d(point).tolist() == pytest.approx(expected, abs=EXACT)


def test_charts_a_point_is_on(space: LastSpace) -> None:
    both = {'lateral', 'medial'}
    for point, expected in (
        ('p_a', {'lateral'}),
        ('p_front', both),
        ('p_toe', both),
        ('p_foot', {'lateral'}),
        ('p_in', {'lateral'}),
        ('p_inm', {'medial'}),
    ):
        assert set(space.charts_of(point)) == expected


@pytest.mark.parametrize(
    ('line', 'toward', 't', 'expected'),
    [
        ('front-center', 'lateral', 0.0, (4, 0)),  # 端點：另一側夠不到，用單邊的方向
        ('front-center', 'medial', 1.0, (4, 40)),
        ('back-center', 'lateral', 0.25, (96, 5)),  # 後中線的裡面在另一邊
        ('back-center', 'medial', 0.75, (96, 25)),
        ('feather-lateral', 'lateral', 0.6, (60, 4)),
        ('feather-medial', 'medial', 0.05, (5, 4)),
    ],
)
def test_beside_goes_straight_into_the_chart(
    space: LastSpace, line: str, toward: str, t: float, expected: tuple[float, float]
) -> None:
    assert space.beside(line, t, 4.0, toward).tolist() == pytest.approx(expected, abs=1e-9)


@pytest.mark.parametrize('name', ['demo-a', 'demo-b', 'demo-c'])
def test_beside_keeps_its_distance_on_curved_lasts(name: str) -> None:
    """真的楦面地圖邊界是彎的：往裡偏的點要在地圖裡面，離起點剛好是 ``by``，離整條線也差不多是 ``by``。"""
    last = load(repo_root() / 'data' / 'lasts' / name)
    space = LastSpace(last, {'points': {}, 'edges': {}})
    for line in ('front-center', 'back-center'):
        for toward in ('lateral', 'medial'):
            boundary = space.line_on_chart(line, toward)
            for t in (0.2, 0.34, 0.5, 0.66, 0.8):
                here = space.beside(line, t, 0.0, toward)
                there = space.beside(line, t, 5.0, toward)
                assert space.lookup[toward].locate(there[None]).distance[0] == 0, (line, toward, t)
                assert math.dist(here, there) == pytest.approx(5.0, abs=1e-9)
                # 方向如果歪了，到整條線最近的距離會明顯比 5 小
                start, along = boundary[:-1], np.diff(boundary, axis=0)
                ratio = np.clip(((there - start) * along).sum(axis=1) / (along**2).sum(axis=1), 0, 1)
                nearest = np.linalg.norm(start + ratio[:, None] * along - there, axis=1).min()
                assert 4.9 < nearest <= 5.0 + 1e-9, (line, toward, t)


# ── 線 ────────────────────────────────────────────────────────────────────────


def test_line_follows_the_fold_instead_of_cutting_through(space: LastSpace) -> None:
    """地圖上的直線跨過折痕：3D 要順著折過去，長度不變（折紙不伸縮）；不加密的話會直接切過去。"""
    assert space.on_map('e_line').tolist() == [[30, 20], [80, 20]]
    points = space.in_space('e_line')
    assert points[0].tolist() == pytest.approx((24, 20, 18), abs=EXACT)
    assert points[-1].tolist() == pytest.approx((64, 20, 12), abs=EXACT)
    assert points[:, 2].max() == pytest.approx(30, abs=EXACT)
    assert _length(points) == pytest.approx(50, abs=1e-9)
    assert math.dist(points[-1], points[0]) < 41


def test_curve_on_the_map_and_in_space(space: LastSpace) -> None:
    expected = np.array([[9, 10], [19, 30], [90, 25], [100, 5]])
    assert np.abs(space.cubic('e_curve') - expected).max() < 1e-9
    on_map = space.on_map('e_curve', 'lateral')
    assert on_map[0].tolist() == pytest.approx((9, 10), abs=1e-9)
    assert on_map[-1].tolist() == pytest.approx((100, 5), abs=1e-9)
    in_space = space.in_space('e_curve')
    assert _length(in_space) == pytest.approx(_length(on_map), abs=0.25)  # 只差在跨過折痕的那一小格
    # 每一點都在折起來的紙上
    x, z = in_space[:, 0], in_space[:, 2]
    assert np.abs(z - 0.75 * np.minimum(x, 80 - x)).max() < 1e-9


def test_edge_along_a_line_passes_every_vertex(space: LastSpace) -> None:
    for chart in ('lateral', 'medial'):
        assert space.on_map('e_front', chart).tolist() == [[0, 0], [0, 10], [0, 25]]
    assert space.in_space('e_front').tolist() == [[0, 0, 0], [0, 10, 0], [0, 25, 0]]
    assert space.in_space('e_down').tolist() == [[0, 25, 0], [0, 10, 0], [0, 0, 0]]
    # 楦底線只有一張地圖，可以不說看哪一張
    foot = space.on_map('e_foot')
    assert foot[:, 0].tolist() == [0, 10, 25, 40, 50, 70, 100]
    assert np.abs(space.in_space('e_foot') - _fold(foot)).max() < EXACT


def test_loop_in_space_joins_without_repeating_corners(paper_last: LastCharts) -> None:
    """外側地圖下半部的一圈：楦底線、後中線、一條橫線、前中線。"""
    shoe = _shoe()
    shoe['points']['p_f'] = {'on': 'front-center', 't': 0.5}
    shoe['points']['p_b2'] = {'on': 'back-center', 't': 0.5}
    shoe['edges'] |= {
        'e_back': {'on': 'back-center', 'from': 'p_heel', 'to': 'p_b2'},
        'e_top': _straight('p_f', 'p_b2'),
        'e_up': {'on': 'front-center', 'from': 'p_toe', 'to': 'p_f'},
    }
    loop = [
        {'edge': 'e_foot', 'dir': 1},
        {'edge': 'e_back', 'dir': 1},
        {'edge': 'e_top', 'dir': -1},
        {'edge': 'e_up', 'dir': -1},
    ]
    space = LastSpace(paper_last, shoe)
    points = space.loop_in_space(loop)
    steps = np.linalg.norm(np.roll(points, -1, axis=0) - points, axis=1)
    assert steps.min() > 0
    assert steps.sum() == pytest.approx(2 * (100 + 10), abs=1e-9)
    assert space.loop_in_space([]).shape == (0, 3)


# ── 超出地圖 ──────────────────────────────────────────────────────────────────


def test_places_off_the_chart_are_listed(paper_last: LastCharts) -> None:
    shoe = _shoe()
    shoe['points']['p_b']['at'] = [103, 44]  # 右上角外面：3、4、5 的直角三角形
    shoe['points']['p_in']['inset']['by'] = 120
    shoe['edges'] = {
        'e_line': _straight('p_a', 'p_b'),
        # 兩端都在地圖上，中間鼓到下緣外面：只看端點抓不到它
        'e_sag': {**_straight('p_foot', 'p_heel'), 'h1': [0, -8], 'h2': [0, -8]},
        'e_fine': _straight('p_a', 'p_heel'),
    }
    space = LastSpace(paper_last, shoe)
    found = {off.at: off for off in space.off_chart()}
    assert list(found) == ['points.p_b', 'points.p_in', 'edges.e_line', 'edges.e_sag']
    assert found['points.p_b'].distance == pytest.approx(5, abs=1e-9)
    assert found['points.p_b'].where == (103, 44)
    assert found['points.p_in'].distance == pytest.approx(20, abs=1e-9)
    assert found['edges.e_sag'].distance == pytest.approx(6, abs=0.01)  # 曲線中點：0.75 × 8

    with pytest.raises(OutsideChartError, match=r'points\.p_b'):
        space.in_3d('p_b')
    with pytest.raises(OutsideChartError, match=r'edges\.e_sag'):
        space.in_space('e_sag')


def test_nothing_is_listed_when_everything_is_on_the_chart(space: LastSpace) -> None:
    assert space.off_chart() == []


# ── 弄壞就被擋下 ──────────────────────────────────────────────────────────────

type Ask = Callable[[LastSpace], object]

BAD_EDGES: dict[str, dict[str, Any]] = {
    'e_lost': _straight('p_a', 'p_zz'),
    'e_across': _straight('p_a', 'p_m'),
    'e_beside': {'on': 'front-center', 'from': 'p_toe', 'to': 'p_in'},
}
BAD_POINT = {'on': 'feather-lateral', 't': 0.5, 'inset': {'by': 3, 'toward': 'medial'}}

REJECTED: dict[str, tuple[Ask, str, str]] = {
    '沒有這個點': (lambda s: s.on_chart('p_zz', 'lateral'), 'point-missing', 'points.p_zz'),
    '沒有這條線': (lambda s: s.on_map('e_zz'), 'edge-missing', 'edges.e_zz'),
    '沒有這張地圖': (lambda s: s.on_chart('p_a', 'top'), 'chart-unknown', 'points.p_a'),
    '點在另一張地圖上': (lambda s: s.on_chart('p_a', 'medial'), 'point-not-on-chart', 'points.p_a'),
    '點在另一側的楦底線上': (lambda s: s.on_chart('p_foot', 'medial'), 'point-not-on-chart', 'points.p_foot'),
    '往裡偏的點不在另一張地圖上': (
        lambda s: s.on_chart('p_in', 'medial'),
        'point-not-on-chart',
        'points.p_in',
    ),
    '楦底線往另一側偏': (lambda s: s.in_3d('p_bad'), 'point-inset-off-chart', 'points.p_bad'),
    '線的端點不存在': (lambda s: s.on_map('e_lost'), 'edge-endpoint-missing', 'edges.e_lost.to'),
    '線的端點在另一張地圖上': (
        lambda s: s.in_space('e_across'),
        'edge-endpoint-off-chart',
        'edges.e_across.to',
    ),
    '沿著基準線的線，端點不在線上': (
        lambda s: s.in_space('e_beside'),
        'edge-endpoint-off-line',
        'edges.e_beside.to',
    ),
    '問一條線在另一張地圖上': (lambda s: s.on_map('e_line', 'medial'), 'edge-not-on-chart', 'edges.e_line'),
    '問楦底線在另一張地圖上': (lambda s: s.on_map('e_foot', 'medial'), 'edge-not-on-chart', 'edges.e_foot'),
    '沿著中線的線沒說看哪一張地圖': (
        lambda s: s.on_map('e_front'),
        'edge-chart-ambiguous',
        'edges.e_front',
    ),
    '沿著基準線的線沒有控制點': (lambda s: s.cubic('e_front'), 'edge-follows-line', 'edges.e_front'),
    '基準線的比例超出範圍': (
        lambda s: s.line_piece('front-center', 0.2, 1.2),
        'line-parameter',
        'lines.front-center',
    ),
    '沒有這條基準線': (lambda s: s.line_piece('waist', 0.2, 0.4), 'line-unknown', 'lines.waist'),
    '偏的距離不是數字': (
        lambda s: s.beside('front-center', 0.2, math.nan, 'lateral'),
        'point-inset-distance',
        'lines.front-center',
    ),
}


@pytest.mark.parametrize('name', REJECTED)
def test_broken_shoes_and_questions_are_rejected(paper_last: LastCharts, name: str) -> None:
    ask, code, at = REJECTED[name]
    shoe = _shoe()
    shoe['points']['p_bad'] = BAD_POINT
    shoe['edges'] |= BAD_EDGES
    with pytest.raises(CodedError) as error:
        ask(LastSpace(paper_last, shoe))
    assert (error.value.code, error.value.at) == (code, at)


def test_last_without_a_line_is_rejected(paper_last: LastCharts) -> None:
    lines = {name: line for name, line in paper_last.lines.items() if name != 'back-center'}
    with pytest.raises(CodedError, match='back-center') as error:
        LastSpace(dataclasses.replace(paper_last, lines=lines), _shoe())
    assert error.value.code == 'last-data-missing'


def test_line_that_is_not_on_the_border_is_rejected(paper_last: LastCharts) -> None:
    """基準線走到地圖裡面去，就分不出哪一邊是裡面，往裡偏的點會偏錯邊。"""
    lateral = paper_last.charts['lateral']
    inside = lateral.vertices[lateral.uv[:, 0] == 25]
    moved = dataclasses.replace(
        paper_last.lines['front-center'], vertices=inside, points=paper_last.vertices[inside]
    )
    broken = dataclasses.replace(paper_last, lines={**paper_last.lines, 'feather-lateral': moved})
    with pytest.raises(CodedError) as error:
        LastSpace(broken, _shoe())
    assert error.value.code == 'line-not-on-chart'
