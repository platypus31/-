"""拆解圖：每一樣東西往哪裡拉、拉多遠。"""

import math
from collections.abc import Mapping
from typing import Any

import numpy as np
import pytest

from shoemaker.assemble.explode import AXES, SOLE_STEP, STEP, depths, facing, part_pull, sole_pulls
from shoemaker.assemble.sheet import EDGE, INSIDE, OUTSIDE, Solid
from shoemaker.assemble.stack import Assembly
from shoemaker.last.charts import LastCharts
from shoemaker.shoe.space import LastSpace

type Box = tuple[float, float, float, float]


def _stack(last: LastCharts, *layers: tuple[str, Box, int]) -> Assembly:
    """幾片長方形：（哪一張地圖，x0、y0、x1、y1，層次）。零件叫 part_1、part_2……"""
    shoe: dict[str, Any] = {'points': {}, 'edges': {}, 'parts': {}}
    for number, (chart, (x0, y0, x1, y1), layer) in enumerate(layers, start=1):
        names = [f'p_{number}{corner}' for corner in 'abcd']
        corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        shoe['points'] |= {name: {'on': chart, 'at': at} for name, at in zip(names, corners, strict=True)}
        loop = []
        for start, end in zip(names, [*names[1:], names[0]], strict=True):
            shoe['edges'][f'e_{start}'] = {'on': chart, 'from': start, 'to': end, 'h1': [0, 0], 'h2': [0, 0]}
            loop.append({'edge': f'e_{start}', 'dir': 1})
        shoe['parts'][f'part_{number}'] = {'layer': layer, 'boundary': loop}
    return Assembly(LastSpace(last, shoe), dict.fromkeys(shoe['parts'], 1.0))


def _faces(*faces: tuple[tuple[float, float, float], float, int]) -> Solid:
    """幾個平的面拼成的一塊：（朝哪裡，面積，是哪一面）。只有朝向與面積是對的，不是封閉的實體。"""
    points: list[Any] = []
    triangles: list[list[int]] = []
    kinds: list[int] = []
    for normal, area, kind in faces:
        n = np.array(normal, dtype=np.float64)
        n /= np.linalg.norm(n)
        helper = np.array([1.0, 0, 0]) if abs(n[0]) < 0.9 else np.array([0, 1.0, 0])
        u = np.cross(n, helper)
        u /= np.linalg.norm(u)
        v = np.cross(n, u)
        start = len(points)
        points += [np.zeros(3), u * 2 * area, v]  # 面積是 area，法線是 n
        triangles.append([start, start + 1, start + 2])
        kinds.append(kind)
    return Solid(np.array(points), np.array(triangles), np.array(kinds), np.zeros((len(triangles), 3, 2)))


# ── 疊在第幾層 ────────────────────────────────────────────────────────


def test_depth_counts_what_is_really_underneath(paper_last: LastCharts) -> None:
    assembly = _stack(
        paper_last,
        ('lateral', (12, 12, 38, 28), 1),
        ('lateral', (20, 15, 30, 25), 2),  # 壓在第一片上
        ('lateral', (22, 17, 28, 23), 3),  # 壓在前兩片上
    )
    assert depths(assembly) == {'part_1': 1, 'part_2': 2, 'part_3': 3}


def test_depth_ignores_the_layer_number_when_nothing_is_below(paper_last: LastCharts) -> None:
    # 層次寫得很大，但底下沒有別的零件：它直接貼著楦面，和第一片一樣是 1
    assembly = _stack(paper_last, ('lateral', (12, 12, 20, 20), 1), ('lateral', (30, 12, 38, 20), 7))
    assert depths(assembly) == {'part_1': 1, 'part_2': 1}


def test_depth_follows_the_deepest_part_below(paper_last: LastCharts) -> None:
    assembly = _stack(
        paper_last,
        ('lateral', (12, 12, 38, 28), 1),
        ('lateral', (12, 12, 22, 28), 2),
        ('lateral', (16, 14, 34, 26), 5),  # 底下有第一片（1）與第二片（2）：取深的
        ('lateral', (30, 14, 36, 18), 3),  # 只壓到第一片；層次比上一片低，所以不在它上面
    )
    assert depths(assembly) == {'part_1': 1, 'part_2': 2, 'part_3': 3, 'part_4': 2}


def test_depth_looks_at_each_chart_on_its_own(paper_last: LastCharts) -> None:
    # 兩片在地圖上的數字一樣，但一片在外側、一片在內側：沒有疊在一起
    assembly = _stack(paper_last, ('lateral', (12, 12, 38, 28), 1), ('medial', (12, 12, 38, 28), 2))
    assert depths(assembly) == {'part_1': 1, 'part_2': 1}


def test_real_shoe_parts_are_deeper_than_everything_below_them(runner: LastSpace) -> None:
    # 深度只看誰和誰重疊，和多厚無關，厚度隨便給
    assembly = Assembly(runner, dict.fromkeys(runner.shoe['parts'], 1.0))
    found = depths(assembly)
    assert set(found) == set(runner.shoe['parts'])
    stacked = 0
    for part_id, depth in found.items():
        below = {other for chart in assembly.regions[part_id] for other in assembly.beneath(part_id, chart)}
        assert depth == 1 + max((found[other] for other in below), default=0)
        stacked += bool(below)
    assert stacked > 5  # 範例鞋真的有疊了好幾層的，不是每一片都是 1


# ── 朝哪一個軸 ────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ('normal', 'axis'),
    [
        ((0, 0, 1), (0, 0, 1)),
        ((0, -1, 0), (0, -1, 0)),
        ((0, 1, 0), (0, 1, 0)),
        ((-1, 0, 0), (-1, 0, 0)),
        ((1, 0, 0), (1, 0, 0)),
        ((0.6, 0, 0.8), (0, 0, 1)),  # 斜的取份量最大的軸
        ((0.8, 0, 0.6), (1, 0, 0)),
        ((0.1, -0.9, 0.4), (0, -1, 0)),
    ],
)
def test_facing_is_the_axis_the_outside_mostly_points_along(
    normal: tuple[float, float, float], axis: tuple[float, float, float]
) -> None:
    assert facing(_faces((normal, 50, OUTSIDE))).tolist() == list(axis)


def test_facing_only_counts_the_outside() -> None:
    solid = _faces(((0, 0, 1), 10, OUTSIDE), ((0, -1, 0), 500, INSIDE), ((1, 0, 0), 500, EDGE))
    assert facing(solid).tolist() == [0, 0, 1]


def test_facing_of_a_part_that_wraps_round_is_what_is_left_over() -> None:
    # 繞過後跟的零件：內外兩側一樣大、互相抵消，剩下朝後的那一段
    solid = _faces(((0, -1, 0), 300, OUTSIDE), ((0, 1, 0), 300, OUTSIDE), ((-1, 0, 0), 40, OUTSIDE))
    assert facing(solid).tolist() == [-1, 0, 0]


def test_facing_weighs_by_area() -> None:
    solid = _faces(((0, 0, 1), 30, OUTSIDE), ((0, -1, 0), 31, OUTSIDE))
    assert facing(solid).tolist() == [0, -1, 0]


def test_facing_never_points_down() -> None:
    assert (0.0, 0.0, -1.0) not in AXES
    for normal in [(0, 0, -1), (0.3, 0, -0.9), (0, -0.2, -0.9)]:
        assert facing(_faces((normal, 50, OUTSIDE)))[2] == 0


def test_facing_breaks_a_tie_the_same_way_every_time() -> None:
    # 往上與往外側一樣多：照 AXES 的順序取往上，不看浮點數最後一位誰大
    for nudge in (-1e-13, 0.0, 1e-13):
        solid = _faces(((0, 0, 1), 50, OUTSIDE), ((0, -1, 0), 50 + nudge, OUTSIDE))
        assert facing(solid).tolist() == [0, 0, 1]


# ── 拉多遠 ────────────────────────────────────────────────────────────


def test_part_is_pulled_one_step_per_depth() -> None:
    solid = _faces(((0, -1, 0), 50, OUTSIDE))
    assert part_pull(solid, 1) == (0.0, -STEP, 0.0)
    assert part_pull(solid, 3) == (0.0, -3 * STEP, 0.0)
    # 沒有負的零：寫進檔案的位元組才不會跟著符號變
    assert all(math.copysign(1, value) == 1 for value in part_pull(solid, 3) if value == 0)


def test_sole_layers_drop_in_order_of_height() -> None:
    def layer(height: float) -> Any:
        return np.array([[0, 0, height - 1], [1, 0, height + 1], [0, 1, height]], dtype=np.float64)

    # 誰在上面看高度。代號照字母排剛好和高度相反，照代號排的話會整個顛倒
    layers: Mapping[str, Any] = {'a_outsole': layer(-9), 'c_insole': layer(4), 'b_midsole': layer(-2)}
    assert sole_pulls(layers) == {
        'c_insole': (0.0, 0.0, -SOLE_STEP),
        'b_midsole': (0.0, 0.0, -2 * SOLE_STEP),
        'a_outsole': (0.0, 0.0, -3 * SOLE_STEP),
    }


def test_sole_layers_at_the_same_height_go_by_name() -> None:
    same = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], dtype=np.float64)
    assert sole_pulls({'b': same, 'a': same}) == {
        'a': (0.0, 0.0, -SOLE_STEP),
        'b': (0.0, 0.0, -2 * SOLE_STEP),
    }
    assert sole_pulls({}) == {}
