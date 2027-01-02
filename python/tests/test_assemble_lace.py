"""鞋帶：穿的順序、每一道都在鞋面上面、長度。

「紙盒鞋楦」的前中線是一條直的稜線（x = 0），兩側的面往後張開；鞋眼對稱地放在兩側，鞋帶要翻過這條稜線。
左右對稱，所以順序、長度與高低都看得出對不對。
"""

import math
from typing import Any

import numpy as np
import pytest

from shoemaker.assemble import lace as lace_module
from shoemaker.assemble.lace import CLEARANCE, DIP, ROWS, SIDES, Lace, lace
from shoemaker.assemble.stack import Assembly
from shoemaker.errors import CodedError
from shoemaker.last.charts import LastCharts
from shoemaker.mesh import Floats, Ints, closed_problems, signed_volume
from shoemaker.shoe.details import DetailMarks, HoleMark
from shoemaker.shoe.space import LastSpace

WIDTH, THICK = 4.0, 1.5
OUT = 14.0
"""鞋眼離中線多遠。"""


def _over_front(
    shoe: dict[str, Any], part_id: str, layer: int, reach: float, low: float, high: float
) -> None:
    """跨過前中線的長方形：中線上的比例從 ``low`` 到 ``high``。比例 0.5 是高度 10，5/6 是 30。"""
    heights = [float(np.interp(t, (0, 0.5, 5 / 6, 1), (0, 10, 30, 40))) for t in (low, high)]
    places: list[dict[str, Any]] = [
        {'on': 'front-center', 't': low},
        {'on': 'lateral', 'at': (reach, heights[0])},
        {'on': 'lateral', 'at': (reach, heights[1])},
        {'on': 'front-center', 't': high},
        {'on': 'medial', 'at': (reach, heights[1])},
        {'on': 'medial', 'at': (reach, heights[0])},
    ]
    names = [f'p_{part_id}_{k}' for k in range(6)]
    shoe['points'] |= dict(zip(names, places, strict=True))
    loop = []
    for k in range(6):
        ends = {'from': names[k], 'to': names[(k + 1) % 6], 'h1': [0, 0], 'h2': [0, 0]}
        shoe['edges'][f'e_{part_id}_{k}'] = {'on': 'lateral' if k < 3 else 'medial', **ends}
        loop.append({'edge': f'e_{part_id}_{k}', 'dir': 1})
    shoe['parts'][part_id] = {'layer': layer, 'boundary': loop}


def _assembly(last: LastCharts, bump: float | None = None) -> Assembly:
    """一片 1 公釐厚、蓋住鞋背的零件；``bump`` 是中間再疊一片多厚的。"""
    shoe: dict[str, Any] = {'points': {}, 'edges': {}, 'parts': {}}
    _over_front(shoe, 'part_base', 1, 30, 0.1, 0.95)
    thickness = {'part_base': 1.0}
    if bump is not None:
        _over_front(shoe, 'part_bump', 2, 6, 0.2, 0.9)
        thickness['part_bump'] = bump
    return Assembly(LastSpace(last, shoe), thickness)


def _eyes(chart: str, heights: list[float]) -> DetailMarks:
    holes = tuple(
        HoleMark(f'd_{chart}', 'eyelets', chart, (OUT, y), 2.0, index) for index, y in enumerate(heights)
    )
    return DetailMarks(f'd_{chart}', 'eyelets', 'part_base', holes=holes)


def _laced(assembly: Assembly, lateral: list[float], medial: list[float]) -> Lace:
    marks = {'d_l': _eyes('lateral', lateral), 'd_m': _eyes('medial', medial)}
    return lace(assembly, marks, WIDTH, THICK)


def _inside(points: Floats, corners: Floats, triangles: Ints) -> int:
    """有幾個點埋在這塊封閉的實體裡（從點看出去，整個表面佔的立體角是一整圈）。"""
    found = 0
    for point in points:
        a, b, c = (corners[triangles[:, k]] - point for k in range(3))
        sizes = [np.linalg.norm(each, axis=1) for each in (a, b, c)]
        top = np.einsum('ij,ij->i', a, np.cross(b, c))
        bottom = sizes[0] * sizes[1] * sizes[2] + (a * b).sum(axis=1) * sizes[2]
        bottom += (b * c).sum(axis=1) * sizes[0] + (c * a).sum(axis=1) * sizes[1]
        found += abs(float(np.arctan2(top, bottom).sum())) > math.pi
    return found


def _strand(made: Lace, number: int) -> Floats:
    """一道鞋帶的表面，去掉鑽進鞋眼的兩頭。"""
    size = ROWS * SIDES
    return made.points[number * size :][2 * SIDES : size - 2 * SIDES]


def _ends(made: Lace) -> list[tuple[int, int]]:
    """每一道從哪裡到哪裡：（高度，在哪一側），內側的高度寫成負的。"""
    return [
        tuple(round(float(math.copysign(point[1], point[2]))) for point in (path[0], path[-1]))  # type: ignore[misc]
        for path in made.strands
    ]


def test_laces_cross_from_the_toe_up(paper_last: LastCharts) -> None:
    made = _laced(_assembly(paper_last), [10, 20, 30], [10, 20, 30])
    assert _ends(made) == [(10, -10), (10, -20), (-10, 20), (20, -30), (-20, 30)]


def test_order_comes_from_the_shoe_not_from_the_list(paper_last: LastCharts) -> None:
    """繞著開口走一圈時，內側的鞋眼是從上往下列的。照清單的順序穿，鞋帶會整個打叉。"""
    straight = _laced(_assembly(paper_last), [10, 20, 30], [10, 20, 30])
    turned = _laced(_assembly(paper_last), [10, 20, 30], [30, 20, 10])
    assert _ends(turned) == _ends(straight)
    assert turned.length == pytest.approx(straight.length)


def test_every_strand_is_solid(paper_last: LastCharts) -> None:
    made = _laced(_assembly(paper_last), [10, 25], [10, 25])
    size = ROWS * SIDES
    assert len(made.points) == 3 * size
    each = made.triangles.reshape(3, -1, 3)
    for number, triangles in enumerate(each):
        mine = triangles - number * size
        assert closed_problems(mine) == []
        assert signed_volume(made.points[number * size :][:size], mine) > 0


@pytest.mark.parametrize('bump', [None, 4.0])
def test_laces_stay_above_everything_they_cross(paper_last: LastCharts, bump: float | None) -> None:
    """中間疊了一片 4 公釐厚的（像鞋舌的泡棉）也一樣：整條帶子的表面沒有一點埋在任何一片裡。"""
    assembly = _assembly(paper_last, bump)
    made = _laced(assembly, [10, 25], [10, 25])
    points = np.vstack([_strand(made, number) for number in range(3)])
    for part_id in assembly.parts:
        solid = assembly.part(part_id)
        assert _inside(points, solid.points, solid.triangles) == 0
    # 這個量法真的看得出來：往裡壓兩公釐就埋進去了
    solid = assembly.part('part_base')
    assert _inside(points + np.array([2, 0, 0]), solid.points, solid.triangles) > 0


def test_lace_is_as_long_as_the_way_over_the_ridge(paper_last: LastCharts) -> None:
    """一對鞋眼拉一道。帶子中心離楦面 d，兩端離中線 14：拉緊的線沿著平面走到稜線的外面再回來。"""
    made = _laced(_assembly(paper_last), [20], [20])
    (path,) = made.strands
    assert made.length == pytest.approx(float(np.linalg.norm(np.diff(path, axis=0), axis=1).sum()))
    # 沿著楦面是 2 × 14；帶子在外面 1 + CLEARANCE + 半個厚度的地方，要多繞一點，再加兩端鑽進鞋眼的部分
    rise = 1 + CLEARANCE + THICK / 2
    assert 2 * OUT < made.length < 2 * (OUT + rise + CLEARANCE + THICK / 2 + DIP + 1)
    assert path[:, 1] == pytest.approx(20)
    # 左右對稱
    assert path[:, 2] == pytest.approx(-path[::-1, 2])


def test_the_second_strand_goes_over_the_first(paper_last: LastCharts) -> None:
    made = _laced(_assembly(paper_last), [10, 25], [10, 25])
    size = ROWS * SIDES
    each = made.triangles.reshape(3, -1, 3)
    for one, other in ((1, 2), (2, 1)):
        corners = made.points[other * size :][:size]
        assert _inside(_strand(made, one), corners, each[other] - other * size) == 0
    _, under, over = made.strands
    half = ROWS // 2
    assert over[half][0] < under[half][0] - THICK  # 鞋背朝 −x


def test_ends_go_into_the_eyelets_and_fit(paper_last: LastCharts) -> None:
    made = _laced(_assembly(paper_last), [20], [20])
    (path,) = made.strands
    hole = np.array([0.8 * OUT, 20, 0.6 * OUT]) + np.array([-0.6, 0, 0.8]) * (1 - DIP)
    assert path[0] == pytest.approx(hole)
    first, middle = made.points[:SIDES], made.points[12 * SIDES : 13 * SIDES]
    assert np.ptp(first[:, 1]) < 2 * 2 * 0.8 + 1e-6  # 鞋眼的直徑是 4，兩邊各留一點
    assert np.ptp(middle[:, 1]) == pytest.approx(WIDTH, rel=0.1)


@pytest.mark.parametrize(('lateral', 'medial'), [([10, 20], [10]), ([], []), ([], [10])])
def test_eyelets_that_do_not_pair_up_are_refused(
    paper_last: LastCharts, lateral: list[float], medial: list[float]
) -> None:
    with pytest.raises(CodedError) as caught:
        _laced(_assembly(paper_last), lateral, medial)
    assert caught.value.code == 'lace-eyelets'
    assert f'外側有 {len(lateral)} 個鞋眼、內側有 {len(medial)} 個' in caught.value.message


def test_nothing_under_the_lace_is_refused(paper_last: LastCharts, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lace_module, 'REACH', -1.0)
    with pytest.raises(CodedError) as caught:
        _laced(_assembly(paper_last), [20], [20])
    assert caught.value.code == 'lace-off-last'
