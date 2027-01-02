"""楦面地圖的讀與查。

兩組案例：

- 示範鞋楦（``data/lasts/``）：地圖座標與 3D 來回換算、落在邊上與頂點上的點、界外的點、速度。
- 一支手算得出答案的小鞋楦（菱形柱，八個頂點）：每個位置都有精確的答案；
  把它的資料檔改壞，確認每一種壞法都被擋下，而且說得出是哪個欄位。
"""

import copy
import hashlib
import json
import math
import os
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from shoemaker.errors import CodedError
from shoemaker.last import charts as charts_module
from shoemaker.last import content_hash, fingerprint
from shoemaker.last.charts import (
    LIFT_SPACING,
    ON_CHART,
    Chart,
    ChartLookup,
    LastCharts,
    Locator,
    OutsideChartError,
    line_in_chart,
    line_point,
    load,
    refine,
)
from shoemaker.mesh import Floats, Ints, boundary_loops, signed_volume, triangle_areas, unique_edges
from shoemaker.paths import repo_root
from shoemaker.shared import constants
from shoemaker.shoe import read_json

DEMO_LASTS = ('demo-a', 'demo-b', 'demo-c')
SIDES = ('lateral', 'medial')

ROUND_TRIP = 1e-9
"""來回換算容許差這麼多公釐。實測是 1e-13（浮點數的捨入）；差到這個數字就是算法錯了。"""


def _demo(name: str) -> Path:
    return repo_root() / 'data' / 'lasts' / name


def _metadata(folder: Path) -> dict[str, Any]:
    document = read_json(folder / 'last.json')
    assert isinstance(document, dict)
    return document


@pytest.fixture(scope='session', params=DEMO_LASTS)
def demo(request: pytest.FixtureRequest) -> tuple[LastCharts, dict[str, ChartLookup]]:
    """三支示範鞋楦各讀一次，整組測試共用（讀進來的陣列是唯讀的，不怕被改）。"""
    charts = load(_demo(request.param))
    return charts, {side: ChartLookup(charts.charts[side]) for side in SIDES}


@pytest.fixture(scope='session')
def demo_c() -> tuple[LastCharts, dict[str, ChartLookup]]:
    charts = load(_demo('demo-c'))
    return charts, {side: ChartLookup(charts.charts[side]) for side in SIDES}


def _inside_points(uv: Floats, triangles: Ints, count: int, seed: int) -> tuple[Floats, Ints, Floats]:
    """在隨機挑的三角形裡面各取一個點：回傳（地圖座標、三角形、重心座標）。"""
    rng = np.random.default_rng(seed)
    picked = rng.integers(0, len(triangles), count)
    weights = rng.dirichlet((1.0, 1.0, 1.0), count)
    return np.einsum('ij,ijk->ik', weights, uv[triangles[picked]]), picked, weights


def _code(error: pytest.ExceptionInfo[CodedError]) -> str:
    return error.value.code


# ── 示範鞋楦：讀 ──────────────────────────────────────────────────────────────


def test_load_reads_the_package_it_was_given(demo: tuple[LastCharts, dict[str, ChartLookup]]) -> None:
    last, _ = demo
    folder = _demo(last.last_id.replace('last_demo', 'demo-'))
    assert last.fingerprint == fingerprint(folder)
    assert last.last_id == _metadata(folder)['id']
    assert last.template == 'upper'
    assert tuple(last.charts) == constants().charts
    assert set(constants().line_charts) <= set(last.lines)
    assert {'toe', 'heel'} <= set(last.landmarks)


def test_loaded_surface_is_closed_and_faces_outward(demo: tuple[LastCharts, dict[str, ChartLookup]]) -> None:
    last, _ = demo
    assert signed_volume(last.vertices, last.triangles) > 0
    assert np.abs(np.linalg.norm(last.normals, axis=1) - 1).max() < 1e-12
    # 沿法線往外推，體積變大：法線朝外
    assert signed_volume(last.vertices + last.normals, last.triangles) > signed_volume(
        last.vertices, last.triangles
    )


def test_chart_arrays_line_up_with_the_surface(demo: tuple[LastCharts, dict[str, ChartLookup]]) -> None:
    last, _ = demo
    for chart in last.charts.values():
        assert np.array_equal(chart.points, last.vertices[chart.vertices])
        # 鞋面裡面的頂點，鞋面的法線就是整支鞋楦的法線；邊界上不同（test_normals_at_the_edge…）
        inside = np.setdiff1d(np.arange(len(chart.vertices)), boundary_loops(chart.triangles)[0])
        assert np.abs(chart.normals - last.normals[chart.vertices])[inside].max() < 1e-12
        assert chart.uv.shape == chart.shared.shape == (len(chart.vertices), 2)
        assert (triangle_areas(chart.uv, chart.triangles) > 0).all()
        assert len(boundary_loops(chart.triangles)) == 1
    for line in last.lines.values():
        assert np.array_equal(line.points, last.vertices[line.vertices])
        assert (line.t[0], line.t[-1]) == (0.0, 1.0)


def test_normals_at_the_edge_of_the_upper_are_the_normals_of_the_upper(
    demo: tuple[LastCharts, dict[str, ChartLookup]],
) -> None:
    """楦底線與統口是折角：那裡的法線要是鞋面自己的，不能被楦底、楦頂面帶歪。

    和鞋面上碰到那個頂點的每個三角形比方向。鞋面本身是彎的，所以不會是零，中間值是一度；
    連楦底一起平均的話（``last.normals``），中間值是五十度。
    """
    last, _ = demo
    for chart in last.charts.values():
        a, b, c = (chart.points[chart.triangles[:, corner]] for corner in range(3))
        face = np.cross(b - a, c - a) * (1 if chart.name == 'lateral' else -1)  # 內側的地圖是鏡射的
        face /= np.linalg.norm(face, axis=1)[:, None]

        def lean(normals: Floats, chart: Chart = chart, face: Floats = face) -> Floats:
            """每個頂點的法線，和它周圍的三角形最多差幾度。"""
            found = np.zeros(len(chart.vertices))
            for corner in range(3):
                ids = chart.triangles[:, corner]
                cosine = np.einsum('ij,ij->i', normals[ids], face)
                np.maximum.at(found, ids, np.degrees(np.arccos(np.clip(cosine, -1, 1))))
            return found

        center = np.concatenate([last.lines[name].vertices for name in ('front-center', 'back-center')])
        rim = np.array(boundary_loops(chart.triangles)[0])
        rim = rim[~np.isin(chart.vertices[rim], center)]
        assert np.median(lean(chart.normals)[rim]) < 2
        assert lean(chart.normals)[rim].max() < 25  # 最大的在統口兩端，那裡的鞋面自己就有一道稜
        assert np.median(lean(last.normals[chart.vertices])[rim]) > 45


def test_both_charts_have_the_same_normals_on_the_center_lines(
    demo: tuple[LastCharts, dict[str, ChartLookup]],
) -> None:
    """中線上兩張地圖共用頂點：兩側的三角形要一起平均，法線才是同一個，零件跨過中線才不會裂開。"""
    last, _ = demo
    for name in ('front-center', 'back-center'):
        line = last.lines[name]
        a, b = (line_in_chart(chart, line, chart.normals) for chart in last.charts.values())
        assert np.array_equal(a, b)


def test_loaded_arrays_cannot_be_written_to(demo_c: tuple[LastCharts, dict[str, ChartLookup]]) -> None:
    last, _ = demo_c
    chart = last.charts['lateral']
    shared = (last.vertices, last.triangles, last.normals, chart.uv, chart.points, chart.shared)
    for array in (*shared, chart.normals):
        with pytest.raises(ValueError, match='read-only'):
            array[0] = 0


# ── 示範鞋楦：來回換算 ────────────────────────────────────────────────────────


def test_chart_to_3d_and_back(demo: tuple[LastCharts, dict[str, ChartLookup]]) -> None:
    last, lookups = demo
    for number, side in enumerate(SIDES):
        chart, lookup = last.charts[side], lookups[side]
        uv, picked, weights = _inside_points(chart.uv, chart.triangles, 1500, seed=number)

        points = lookup.to_3d_many(uv)
        expected = np.einsum('ij,ijk->ik', weights, chart.points[chart.triangles[picked]])
        assert np.abs(points - expected).max() < ROUND_TRIP

        found = lookup.locate_3d(points)
        assert found.distance.max() < ROUND_TRIP
        assert np.abs(lookup.mix(found, chart.uv) - uv).max() < ROUND_TRIP


def test_chart_to_shared_coordinates_and_back(demo: tuple[LastCharts, dict[str, ChartLookup]]) -> None:
    last, lookups = demo
    for number, side in enumerate(SIDES):
        chart, lookup = last.charts[side], lookups[side]
        uv, _, _ = _inside_points(chart.uv, chart.triangles, 1500, seed=10 + number)
        shared = lookup.to_shared_many(uv)
        assert np.abs(lookup.from_shared_many(shared) - uv).max() < ROUND_TRIP


def test_vertices_map_to_themselves(demo: tuple[LastCharts, dict[str, ChartLookup]]) -> None:
    last, lookups = demo
    for side in SIDES:
        chart, lookup = last.charts[side], lookups[side]
        assert np.abs(lookup.to_3d_many(chart.uv) - chart.points).max() < 1e-12
        assert np.abs(lookup.normals_many(chart.uv) - chart.normals).max() < 1e-12
        some = slice(None, None, 7)  # 每七個頂點查一個就夠了，這個方向比較慢
        found = lookup.locate_3d(chart.points[some])
        assert found.distance.max() < ROUND_TRIP
        assert np.abs(lookup.mix(found, chart.uv) - chart.uv[some]).max() < ROUND_TRIP


def test_normals_are_unit_length_everywhere(demo_c: tuple[LastCharts, dict[str, ChartLookup]]) -> None:
    last, lookups = demo_c
    chart = last.charts['medial']
    uv, _, _ = _inside_points(chart.uv, chart.triangles, 500, seed=5)
    normals = lookups['medial'].normals_many(uv)
    assert np.abs(np.linalg.norm(normals, axis=1) - 1).max() < 1e-12


def test_center_lines_are_the_same_place_on_both_charts(
    demo: tuple[LastCharts, dict[str, ChartLookup]],
) -> None:
    """前後中線是兩張地圖共用的邊界：從哪一張查，3D 位置都要一樣，零件跨過中線才接得起來。"""
    last, lookups = demo
    for name in ('front-center', 'back-center'):
        line = last.lines[name]
        for side in SIDES:
            on_chart = line_in_chart(last.charts[side], line, last.charts[side].uv)
            assert lookups[side].locate(on_chart).distance.max() == 0
            assert np.abs(lookups[side].to_3d_many(on_chart) - line.points).max() < 1e-12


# ── 示範鞋楦：邊上、頂點上 ────────────────────────────────────────────────────


def test_point_on_a_shared_edge_goes_to_the_lowest_numbered_triangle(
    demo_c: tuple[LastCharts, dict[str, ChartLookup]],
) -> None:
    last, lookups = demo_c
    for side in SIDES:
        chart, lookup = last.charts[side], lookups[side]
        edges = unique_edges(chart.triangles)
        lowest: dict[tuple[int, int], int] = {}
        for number, triangle in enumerate(chart.triangles.tolist()):
            for corner in range(3):
                a, b = triangle[corner], triangle[(corner + 1) % 3]
                lowest.setdefault((min(a, b), max(a, b)), number)
        expected = np.array([lowest[int(a), int(b)] for a, b in edges])

        found = lookup.locate(chart.uv[edges].mean(axis=1))
        assert np.array_equal(found.triangle, expected)
        assert found.distance.max() == 0
        assert found.weights.min() >= 0
        # 選哪一個三角形，算出來的位置都是那條邊的中點
        assert np.abs(lookup.mix(found, chart.points) - chart.points[edges].mean(axis=1)).max() < 1e-12


def test_point_on_a_vertex_goes_to_the_lowest_numbered_triangle(
    demo_c: tuple[LastCharts, dict[str, ChartLookup]],
) -> None:
    last, lookups = demo_c
    chart = last.charts['lateral']
    lowest = np.full(len(chart.uv), len(chart.triangles))
    np.minimum.at(lowest, chart.triangles.reshape(-1), np.repeat(np.arange(len(chart.triangles)), 3))
    found = lookups['lateral'].locate(chart.uv)
    assert np.array_equal(found.triangle, lowest)


def test_answer_does_not_depend_on_what_else_is_in_the_batch(
    demo_c: tuple[LastCharts, dict[str, ChartLookup]],
) -> None:
    last, lookups = demo_c
    chart, lookup = last.charts['lateral'], lookups['lateral']
    uv, _, _ = _inside_points(chart.uv, chart.triangles, 200, seed=8)
    uv = np.vstack([uv, chart.uv[:50], [[-5.0, -5.0], [1000.0, 1000.0]]])
    together = lookup.locate(uv)
    for index in range(len(uv)):
        alone = lookup.locate(uv[index : index + 1])
        assert alone.triangle[0] == together.triangle[index]
        assert np.array_equal(alone.weights[0], together.weights[index])
        assert alone.distance[0] == together.distance[index]


# ── 示範鞋楦：界外 ────────────────────────────────────────────────────────────


def _pushed_out(chart_uv: Floats, triangles: Ints, distance: float) -> tuple[Floats, Ints]:
    """邊界上每條邊的中點，往地圖外面推 ``distance``。回傳（推出去的點，每條邊的兩個頂點）。"""
    (loop,) = boundary_loops(triangles)
    ring = np.array(loop)
    ends = np.stack([ring, np.roll(ring, -1)], axis=1)
    start, end = chart_uv[ends[:, 0]], chart_uv[ends[:, 1]]
    along = end - start
    outward = np.stack([along[:, 1], -along[:, 0]], axis=1)  # 邊界逆時針繞，右手邊是外面
    outward /= np.linalg.norm(outward, axis=1, keepdims=True)
    return (start + end) / 2 + outward * distance, ends


def test_points_outside_the_chart_are_reported_not_extrapolated(
    demo_c: tuple[LastCharts, dict[str, ChartLookup]],
) -> None:
    last, lookups = demo_c
    for side in SIDES:
        chart, lookup = last.charts[side], lookups[side]
        outside, ends = _pushed_out(chart.uv, chart.triangles, 0.5)
        # 凹進去的地方，推出去的點可能反而靠近另一段邊界；只看離得最近的確實是自己那條邊的
        found = lookup.locate(outside)
        own = np.abs(found.distance - 0.5) < 1e-9
        assert own.mean() > 0.9
        assert (found.distance > 0).all()
        assert found.weights.min() >= 0
        assert np.abs(found.weights.sum(axis=1) - 1).max() < 1e-12
        # 給的是邊界上最近的位置（那條邊的中點），不是往外延伸出去的位置
        edge_middle = chart.points[ends].mean(axis=1)
        assert np.abs(lookup.mix(found, chart.points) - edge_middle)[own].max() < 1e-9

        with pytest.raises(OutsideChartError) as error:
            lookup.to_3d_many(outside)
        assert error.value.code == 'outside-chart'
        assert side in error.value.at
        assert np.array_equal(error.value.indices, np.arange(len(outside)))
        assert np.array_equal(error.value.distance, found.distance)
        assert f'{len(outside)} 個點落在外面' in str(error.value)


def test_error_names_exactly_the_points_that_are_outside(
    demo_c: tuple[LastCharts, dict[str, ChartLookup]],
) -> None:
    last, lookups = demo_c
    chart, lookup = last.charts['lateral'], lookups['lateral']
    uv, _, _ = _inside_points(chart.uv, chart.triangles, 20, seed=2)
    low = chart.uv.min(axis=0)
    uv[7] = low - [3.0, 4.0]
    uv[13] = low - [30.0, 40.0]
    for convert in (lookup.to_3d_many, lookup.normals_many, lookup.to_shared_many):
        with pytest.raises(OutsideChartError) as error:
            convert(uv)
        assert error.value.indices.tolist() == [7, 13]
        assert error.value.distance[1] > error.value.distance[0] >= 5.0 - 1e-9
        assert '最遠的是第 13 個點' in str(error.value)
    with pytest.raises(OutsideChartError):
        lookup.values_many(uv, chart.shared)


def test_nearest_boundary_position_matches_a_plain_search(
    demo_c: tuple[LastCharts, dict[str, ChartLookup]],
) -> None:
    last, lookups = demo_c
    chart, lookup = last.charts['medial'], lookups['medial']
    rng = np.random.default_rng(4)
    low, high = chart.uv.min(axis=0), chart.uv.max(axis=0)
    far = rng.uniform(low - 40, high + 40, (400, 2))
    found = lookup.locate(far)
    away = found.distance > 0
    assert 50 < away.sum() < 350

    (loop,) = boundary_loops(chart.triangles)
    start = chart.uv[loop]
    along = chart.uv[np.roll(loop, -1)] - start
    offset = far[away][:, None, :] - start[None]
    ratio = np.clip((offset * along[None]).sum(axis=2) / (along**2).sum(axis=1), 0, 1)
    plain = np.linalg.norm(offset - ratio[:, :, None] * along[None], axis=2).min(axis=1)
    assert np.abs(found.distance[away] - plain).max() < 1e-9
    # 回報的位置確實在地圖上，而且離那個點就是回報的距離
    landed = lookup.mix(found, chart.uv)
    assert np.abs(np.linalg.norm(landed - far, axis=1) - found.distance)[away].max() < 1e-9
    assert lookup.locate(landed).distance.max() < 1e-9


def test_points_barely_outside_are_put_back_on_the_edge(
    demo_c: tuple[LastCharts, dict[str, ChartLookup]],
) -> None:
    """存檔時座標捨入到千分之一公釐，邊界上的點會因此出界一點點；這種要貼回邊界，不算錯。"""
    last, lookups = demo_c
    chart, lookup = last.charts['lateral'], lookups['lateral']
    barely, ends = _pushed_out(chart.uv, chart.triangles, ON_CHART / 2)
    points = lookup.to_3d_many(barely)
    assert np.abs(points - chart.points[ends].mean(axis=1)).max() < 1e-9

    beyond, _ = _pushed_out(chart.uv, chart.triangles, ON_CHART * 2)
    with pytest.raises(OutsideChartError):
        lookup.to_3d_many(beyond)
    # 呼叫端可以自己放寬
    assert lookup.to_3d_many(beyond, tolerance=ON_CHART * 3).shape == (len(beyond), 3)


def test_point_far_from_the_surface_reports_its_distance(
    demo_c: tuple[LastCharts, dict[str, ChartLookup]],
) -> None:
    last, lookups = demo_c
    chart, lookup = last.charts['lateral'], lookups['lateral']
    uv, _, _ = _inside_points(chart.uv, chart.triangles, 300, seed=6)
    lifted = lookup.to_3d_many(uv) + 1.5 * lookup.normals_many(uv)
    found = lookup.locate_3d(lifted)
    # 沿法線抬高 1.5 公釐：離楦面最多 1.5，而且大多差不多就是 1.5（楦面彎得急的地方會小一些）
    assert found.distance.max() <= 1.5 + 1e-9
    assert np.median(found.distance) > 1.49
    assert found.distance.min() > 0.75
    # 找到的位置就在原本那個點附近：楦面平緩的地方幾乎是同一點，彎得急的地方也不會超過抬高的量太多
    moved = np.linalg.norm(lookup.mix(found, chart.uv) - uv, axis=1)
    assert np.median(moved) < 0.05
    assert moved.max() < 3.0


# ── 示範鞋楦：速度 ────────────────────────────────────────────────────────────


def test_ten_thousand_points_take_milliseconds(demo_c: tuple[LastCharts, dict[str, ChartLookup]]) -> None:
    """一次查一萬個點，實測約 10 毫秒。一個點一個點用 Python 找要一秒上下，這裡擋的是退回那種寫法。"""
    last, lookups = demo_c
    chart, lookup = last.charts['lateral'], lookups['lateral']
    uv, _, _ = _inside_points(chart.uv, chart.triangles, 10_000, seed=9)
    lookup.to_3d_many(uv[:10])
    fastest = math.inf
    for _ in range(3):
        started = time.perf_counter()
        lookup.to_3d_many(uv)
        fastest = min(fastest, time.perf_counter() - started)
    assert fastest < 0.25


# ── 基準線與加密 ──────────────────────────────────────────────────────────────


def test_line_point_walks_the_line_by_its_own_parameter(
    demo_c: tuple[LastCharts, dict[str, ChartLookup]],
) -> None:
    last, _ = demo_c
    line = last.lines['feather-lateral']
    assert np.array_equal(line_point(line, 0.0), line.points[0])
    assert np.array_equal(line_point(line, 1.0), line.points[-1])
    middle = len(line.t) // 2
    assert np.abs(line_point(line, float(line.t[middle])) - line.points[middle]).max() < 1e-12
    between = float(line.t[middle] + line.t[middle + 1]) / 2
    assert np.abs(line_point(line, between) - line.points[middle : middle + 2].mean(axis=0)).max() < 1e-9

    on_chart = line_in_chart(last.charts['lateral'], line, last.charts['lateral'].uv)
    assert line_point(line, between, on_chart).shape == (2,)


@pytest.mark.parametrize('t', [-0.01, 1.01, float('nan'), float('inf')])
def test_line_parameter_outside_the_line_is_rejected(
    demo_c: tuple[LastCharts, dict[str, ChartLookup]], t: float
) -> None:
    with pytest.raises(CodedError) as error:
        line_point(demo_c[0].lines['front-center'], t)
    assert _code(error) == 'line-parameter'
    assert error.value.at == 'lines.front-center'


def test_line_of_the_other_side_is_not_on_this_chart(
    demo_c: tuple[LastCharts, dict[str, ChartLookup]],
) -> None:
    last, _ = demo_c
    with pytest.raises(CodedError) as error:
        line_in_chart(last.charts['lateral'], last.lines['feather-medial'], last.charts['lateral'].uv)
    assert _code(error) == 'line-not-on-chart'


def test_refine_keeps_the_original_points_and_fills_in_between() -> None:
    points = np.array([[0.0, 0.0], [2.2, 0.0], [2.2, 0.3], [2.2, 0.3], [10.0, 6.0]])
    fine = refine(points)
    steps = np.linalg.norm(np.diff(fine, axis=0), axis=1)
    assert steps.max() <= LIFT_SPACING + 1e-12
    # 原本的每個點都還在，順序不變
    kept = [int(np.flatnonzero((fine == point).all(axis=1))[0]) for point in points]
    assert kept == sorted(kept)
    assert np.array_equal(fine[0], points[0])
    assert np.array_equal(fine[-1], points[-1])
    # 第一段 2.2 公釐切成五等分
    assert np.abs(fine[:6, 0] - np.linspace(0, 2.2, 6)).max() < 1e-12
    assert refine(points, spacing=100.0).tolist() == points.tolist()
    assert refine(points[:1]).tolist() == points[:1].tolist()


@pytest.mark.parametrize('spacing', [0.0, -1.0, float('nan')])
def test_refine_needs_a_positive_spacing(spacing: float) -> None:
    with pytest.raises(CodedError) as error:
        refine(np.zeros((2, 2)), spacing)
    assert _code(error) == 'chart-point-shape'


# ── 查找的規則（小的三角形，答案一眼看得出來） ────────────────────────────────


def _square() -> tuple[Floats, Ints]:
    """一個正方形切成兩個三角形，對角線從 (0,0) 到 (1,1)。"""
    positions = np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]])
    return positions, np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int64)


def test_locator_rules_on_a_square() -> None:
    locator = Locator(*_square(), on_edge=1e-9)
    found = locator.locate(
        np.array(
            [
                [0.75, 0.25],  # 第一個三角形裡面
                [0.25, 0.75],  # 第二個三角形裡面
                [0.5, 0.5],  # 對角線上：兩個都算，選編號小的
                [0.0, 0.0],  # 共用的頂點
                [1.0, 0.5],  # 邊界上
                [1.0 + 5e-10, 0.5],  # 出界不到容差：算在邊上
                [1.5, 0.5],  # 出界：最近的是右邊那條邊
                [2.0, 2.0],  # 出界：最近的是右上角
                [-3.0, 4.0],  # 出界：最近的是左上角（座標 0、1），距離是 3、3 的斜邊
            ]
        )
    )
    assert found.triangle.tolist() == [0, 1, 0, 0, 0, 0, 0, 0, 1]
    assert found.distance[:6].tolist() == [0.0] * 6
    assert found.distance[6:] == pytest.approx([0.5, math.sqrt(2), math.sqrt(18)])
    assert found.weights.min() >= 0
    assert np.abs(found.weights.sum(axis=1) - 1).max() < 1e-12
    positions, triangles = _square()
    landed = np.einsum('ij,ijk->ik', found.weights, positions[triangles[found.triangle]])
    assert landed[5:] == pytest.approx(np.array([[1.0, 0.5], [1.0, 0.5], [1.0, 1.0], [0.0, 1.0]]))


def test_locator_matches_a_plain_search_on_an_uneven_mesh() -> None:
    """格子只是加速，不能改變答案：和「每個三角形都試一遍、選編號最小的」比。"""
    rng = np.random.default_rng(11)
    side = np.linspace(0, 1, 13)
    x, y = np.meshgrid(side**2 * 90, side * 40, indexing='ij')  # 一頭密一頭疏
    positions = np.stack([x.ravel(), y.ravel()], axis=1)
    inner = ((positions > 0) & (positions < [90, 40])).all(axis=1)
    positions[inner] += rng.uniform(-0.4, 0.4, (int(inner.sum()), 2))
    index = np.arange(169, dtype=np.int64).reshape(13, 13)
    a, b, c, d = index[:-1, :-1], index[1:, :-1], index[1:, 1:], index[:-1, 1:]
    triangles = np.concatenate(
        [np.stack([a, b, c], -1).reshape(-1, 3), np.stack([a, c, d], -1).reshape(-1, 3)]
    )
    triangles = triangles[rng.permutation(len(triangles))]
    assert (triangle_areas(positions, triangles) > 0).all()

    points = np.vstack(
        [rng.uniform([0, 0], [90, 40], (600, 2)), positions, positions[triangles].mean(axis=1)]
    )
    found = Locator(positions, triangles, on_edge=1e-9).locate(points)

    corners = positions[triangles]
    origin, first, second = corners[:, 0], corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]
    doubled = first[:, 0] * second[:, 1] - first[:, 1] * second[:, 0]
    offset = points[:, None, :] - origin[None]
    w1 = (offset[:, :, 0] * second[:, 1] - offset[:, :, 1] * second[:, 0]) / doubled
    w2 = (first[:, 0] * offset[:, :, 1] - first[:, 1] * offset[:, :, 0]) / doubled
    inside = (np.minimum(np.minimum(1 - w1 - w2, w1), w2) >= -1e-12).argmax(axis=1)
    assert np.array_equal(found.triangle, inside)
    assert found.distance.max() == 0


class _Narrow:
    """假裝是 32 位元的 numpy：索引用的整數（``intp``）只有 32 位元，個數與切點給 int64 就丟錯誤。

    瀏覽器裡的 Python 就是這樣。64 位元的機器上兩種整數是同一種，寫錯了不會有任何徵兆。
    """

    intp = np.int32

    def __getattr__(self, name: str) -> Any:
        return getattr(np, name)

    @staticmethod
    def _index(values: Any) -> Any:
        kind = np.asarray(values).dtype
        if np.ndim(values) and not np.can_cast(kind, np.int32, 'safe'):
            raise TypeError(f'Cannot cast array data from {kind} to int32')
        return values

    def repeat(self, a: Any, repeats: Any, axis: int | None = None) -> Any:
        return np.repeat(a, self._index(repeats), axis=axis)

    def cumsum(self, a: Any) -> Any:  # 32 位元的平台上，int32 加起來還是 int32
        return np.cumsum(a, dtype=np.asarray(a).dtype)


def test_counts_use_the_integers_of_the_platform(monkeypatch: pytest.MonkeyPatch) -> None:
    positions, triangles = _square()
    line = np.array([[0.0, 0.0], [3.0, 4.0]])
    points = np.array([[0.25, 0.1], [0.9, 0.95], [4.0, 4.0]])
    expected = Locator(positions, triangles, on_edge=1e-9).locate(points)
    refined = refine(line)
    monkeypatch.setattr(charts_module, 'np', _Narrow())
    found = Locator(positions, triangles, on_edge=1e-9).locate(points)
    assert np.array_equal(found.triangle, expected.triangle)
    assert np.array_equal(found.weights, expected.weights)
    assert np.array_equal(refine(line), refined)


def test_locator_with_no_points_returns_nothing() -> None:
    found = Locator(*_square(), on_edge=1e-9).locate(np.zeros((0, 2)))
    assert found.triangle.shape == (0,)
    assert found.weights.shape == (0, 3)


@pytest.mark.parametrize(
    'points',
    [
        np.zeros(2),
        np.zeros((3, 3)),
        np.array([[0.0, np.nan]]),
        np.array([[np.inf, 0.0]]),
        np.zeros((2, 2), int),
    ],
)
def test_locator_rejects_points_it_cannot_use(points: Floats) -> None:
    with pytest.raises(CodedError) as error:
        Locator(*_square(), on_edge=1e-9).locate(points)
    assert _code(error) == 'chart-point-shape'


def test_locator_rejects_triangles_that_fold_over() -> None:
    positions, triangles = _square()
    folded = triangles.copy()
    folded[1] = folded[1, ::-1]
    with pytest.raises(CodedError) as error:
        Locator(positions, folded, on_edge=1e-9, at='測試的地圖')
    assert _code(error) == 'chart-triangle-flipped'
    assert error.value.at == '測試的地圖[1]'

    flat = positions.copy()
    flat[2] = [2.0, 0.0]  # 三個頂點排成一直線
    with pytest.raises(CodedError) as error:
        Locator(flat, triangles, on_edge=1e-9)
    assert _code(error) == 'chart-triangle-degenerate'

    with pytest.raises(CodedError) as error:
        Locator(positions, np.zeros((0, 3), dtype=np.int64), on_edge=1e-9)
    assert _code(error) == 'chart-triangle-degenerate'


# ── 手算得出答案的小鞋楦 ──────────────────────────────────────────────────────

LENGTH, WIDTH, HEIGHT = 100.0, 40.0, 60.0
SIDE = math.hypot(LENGTH, WIDTH)
"""菱形柱：後跟在原點、鞋頭在 (200, 0)、外側在 y = −40、內側在 y = +40，高 60。每一面斜邊長 ``SIDE``。"""

type Package = dict[str, dict[str, Any]]


def _tiny_files() -> Package:
    """菱形柱的兩個資料檔。頂點 0 到 3 是底面的後跟、外側、鞋頭、內側，4 到 7 是頂面的同一圈。"""
    ring = [(0.0, 0.0), (LENGTH, -WIDTH), (2 * LENGTH, 0.0), (LENGTH, WIDTH)]
    vertices = [[x, y, z] for z in (0.0, HEIGHT) for x, y in ring]
    triangles = [
        [0, 1, 5],
        [0, 5, 4],
        [1, 2, 6],
        [1, 6, 5],  # 外側的兩面
        [2, 3, 6],
        [3, 7, 6],
        [3, 0, 7],
        [0, 4, 7],  # 內側的兩面：斜線和地圖切在同一個方向
        [0, 2, 1],
        [0, 3, 2],  # 底
        [4, 5, 6],
        [4, 6, 7],  # 頂
    ]
    flat = [[0.0, 0.0], [SIDE, 0.0], [2 * SIDE, 0.0], [0.0, HEIGHT], [SIDE, HEIGHT], [2 * SIDE, HEIGHT]]
    lateral: dict[str, Any] = {
        'vertices': [0, 1, 2, 4, 5, 6],
        'triangles': [0, 1, 4, 0, 4, 3, 1, 2, 5, 1, 5, 4],
        'uv': [number for point in flat for number in point],
        'shared': [number / (2 * SIDE) for point in flat for number in point],
    }
    # 內側的地圖是鏡射的：鞋頭一樣朝 +x，所以三角形的繞向和楦面上相反
    medial: dict[str, Any] = {
        'vertices': [0, 3, 2, 4, 7, 6],
        'triangles': [0, 1, 4, 0, 4, 3, 1, 2, 5, 1, 5, 4],
        'uv': list(lateral['uv']),
        'shared': list(lateral['shared']),
    }
    return {
        'surface.json': {
            'format': 'shoemaker.last.surface',
            'version': 0,
            'vertices': [number for vertex in vertices for number in vertex],
            'triangles': [number for triangle in triangles for number in triangle],
        },
        'charts.json': {
            'format': 'shoemaker.last.charts',
            'version': 0,
            'template': 'upper',
            'charts': {'lateral': lateral, 'medial': medial},
            'lines': {
                'front-center': {'vertices': [2, 6], 't': [0.0, 1.0]},
                'back-center': {'vertices': [0, 4], 't': [0.0, 1.0]},
                'feather-lateral': {'vertices': [0, 1, 2], 't': [0.0, 0.5, 1.0]},
                'feather-medial': {'vertices': [0, 3, 2], 't': [0.0, 0.5, 1.0]},
            },
            'landmarks': {'heel': 0, 'toe': 2},
        },
    }


def _write_package(folder: Path, files: Package, *, listed: bool = True) -> Path:
    """把資料檔寫成一個鞋楦套件；清單裡的指紋照實際寫出去的內容算。"""
    folder.mkdir()
    metadata = _metadata(_demo('demo-c'))
    metadata['files'] = []
    for name in sorted(files):
        data = json.dumps(files[name]).encode()
        (folder / name).write_bytes(data)
        if listed:
            metadata['files'].append({'path': name, 'hash': content_hash(data)})
    (folder / 'last.json').write_text(json.dumps(metadata, ensure_ascii=False), encoding='utf-8')
    return folder


@pytest.fixture
def tiny(tmp_path: Path) -> LastCharts:
    return load(_write_package(tmp_path / 'tiny', _tiny_files()))


def test_tiny_last_loads_with_the_numbers_you_expect(tiny: LastCharts) -> None:
    assert signed_volume(tiny.vertices, tiny.triangles) == pytest.approx(2 * LENGTH * WIDTH * HEIGHT)
    assert dict(tiny.landmarks) == {'heel': 0, 'toe': 2}
    assert tiny.lines['feather-lateral'].points.tolist() == [
        [0, 0, 0],
        [LENGTH, -WIDTH, 0],
        [2 * LENGTH, 0, 0],
    ]


def test_tiny_last_chart_positions_are_exact(tiny: LastCharts) -> None:
    lateral = ChartLookup(tiny.charts['lateral'])
    medial = ChartLookup(tiny.charts['medial'])
    uv = np.array([[SIDE / 2, HEIGHT / 2], [SIDE * 1.5, HEIGHT / 4], [SIDE, HEIGHT], [0.0, 0.0]])
    assert lateral.to_3d_many(uv) == pytest.approx(
        np.array(
            [
                [LENGTH / 2, -WIDTH / 2, HEIGHT / 2],
                [LENGTH * 1.5, -WIDTH / 2, HEIGHT / 4],
                [LENGTH, -WIDTH, HEIGHT],
                [0.0, 0.0, 0.0],
            ]
        ),
        abs=1e-12,
    )
    # 內側是鏡射的：同樣的地圖座標，y 的正負號相反
    assert medial.to_3d_many(uv) == pytest.approx(lateral.to_3d_many(uv) * [1, -1, 1], abs=1e-12)
    # 法線朝外：外側的面朝 −y，內側朝 +y；前半朝 +x，後半朝 −x
    front = np.array([[SIDE * 1.5, HEIGHT / 2]])
    back = np.array([[SIDE * 0.5, HEIGHT / 2]])
    assert lateral.normals_many(front)[0, 1] < 0 < lateral.normals_many(front)[0, 0]
    assert lateral.normals_many(back)[0, 1] < 0
    assert lateral.normals_many(back)[0, 0] < 0
    assert medial.normals_many(front)[0, 1] > 0
    assert lateral.to_shared_many(uv) == pytest.approx(uv / (2 * SIDE), abs=1e-15)
    assert lateral.from_shared_many(uv / (2 * SIDE)) == pytest.approx(uv, abs=1e-12)


def test_tiny_last_outside_points_land_on_the_nearest_edge(tiny: LastCharts) -> None:
    lookup = ChartLookup(tiny.charts['lateral'])
    outside = np.array([[-1.0, HEIGHT / 2], [SIDE, HEIGHT + 2.0], [2 * SIDE + 3.0, -4.0]])
    found = lookup.locate(outside)
    assert found.distance == pytest.approx([1.0, 2.0, 5.0])
    assert lookup.mix(found, tiny.charts['lateral'].points) == pytest.approx(
        np.array([[0.0, 0.0, HEIGHT / 2], [LENGTH, -WIDTH, HEIGHT], [2 * LENGTH, 0.0, 0.0]]), abs=1e-12
    )
    with pytest.raises(OutsideChartError) as error:
        lookup.to_3d_many(outside)
    assert str(error.value) == (
        'lateral 的地圖：3 個點落在外面，最遠的是第 2 個點'
        f'（{2 * SIDE + 3:.3f}、-4.000），超出 5 公釐［outside-chart］'
    )
    with pytest.raises(OutsideChartError) as error:
        lookup.from_shared_many(np.array([[0.5, 0.1], [1.5, 0.1]]))
    assert error.value.indices.tolist() == [1]
    assert '通用座標' in error.value.at


def test_tiny_last_3d_points_find_their_place(tiny: LastCharts) -> None:
    chart = tiny.charts['lateral']
    lookup = ChartLookup(chart)
    points = np.array(
        [
            [LENGTH / 2, -WIDTH / 2, HEIGHT / 2],  # 在面上
            [LENGTH, -WIDTH - 7.0, HEIGHT / 2],  # 外側那條稜線外面 7 公釐
            [LENGTH * 1.5, -WIDTH / 2, HEIGHT + 3.0],  # 頂邊上方 3 公釐
        ]
    )
    found = lookup.locate_3d(points)
    assert found.distance == pytest.approx([0.0, 7.0, 3.0], abs=1e-12)
    assert lookup.mix(found, chart.uv) == pytest.approx(
        np.array([[SIDE / 2, HEIGHT / 2], [SIDE, HEIGHT / 2], [SIDE * 1.5, HEIGHT]]), abs=1e-12
    )
    with pytest.raises(CodedError) as error:
        lookup.locate_3d(np.zeros((2, 2)))
    assert _code(error) == 'chart-point-shape'


def test_values_must_match_the_chart(tiny: LastCharts) -> None:
    lookup = ChartLookup(tiny.charts['lateral'])
    with pytest.raises(CodedError) as error:
        lookup.values_many(np.array([[1.0, 1.0]]), np.zeros((5, 2)))
    assert _code(error) == 'chart-values-shape'


def test_foot_and_size_come_from_the_package(tmp_path: Path, tiny: LastCharts) -> None:
    """照鞋楦做出來的紙版是哪一腳的，寫在鞋楦套件裡；成品包印在紙版上的就是這裡讀到的。"""
    assert (tiny.foot, tiny.size) == ('right', 'EU 42')  # _write_package 借用示範鞋楦的 last.json
    folder = _write_package(tmp_path / 'other', _tiny_files())
    metadata = _metadata(folder)
    metadata |= {'foot': 'left', 'size': {'system': 'UK', 'value': '8.5'}}
    (folder / 'last.json').write_text(json.dumps(metadata, ensure_ascii=False), encoding='utf-8')
    other = load(folder)
    assert (other.foot, other.size) == ('left', 'UK 8.5')


def test_extra_lines_are_loaded_too(tmp_path: Path) -> None:
    files = _tiny_files()
    files['charts.json']['lines']['top-lateral'] = {'vertices': [4, 5, 6], 't': [0.0, 0.4, 1.0]}
    last = load(_write_package(tmp_path / 'tiny', files))
    assert last.lines['top-lateral'].t.tolist() == [0.0, 0.4, 1.0]


def test_surface_facing_inward_is_turned_outward(tmp_path: Path, tiny: LastCharts) -> None:
    files = _tiny_files()
    numbers = files['surface.json']['triangles']
    files['surface.json']['triangles'] = [
        number for start in range(0, len(numbers), 3) for number in numbers[start : start + 3][::-1]
    ]
    turned = load(_write_package(tmp_path / 'inward', files))
    assert signed_volume(turned.vertices, turned.triangles) > 0
    assert np.abs(turned.normals - tiny.normals).max() < 1e-12


# ── 壞掉的套件 ────────────────────────────────────────────────────────────────


def _chart(files: Package, side: str = 'lateral') -> dict[str, Any]:
    chart: dict[str, Any] = files['charts.json']['charts'][side]
    return chart


def _flip_first_triangle(files: Package) -> None:
    triangles = _chart(files)['triangles']
    triangles[0], triangles[1] = triangles[1], triangles[0]


def _make_first_triangle_flat(files: Package) -> None:
    _chart(files)['uv'][8:10] = [SIDE / 2, 0.0]  # 第 4 個頂點挪到底邊上，第一個三角形沒有面積


BROKEN: dict[str, tuple[Callable[[Package], object], str, str]] = {
    '地圖上有翻面的三角形': (_flip_first_triangle, 'chart-triangle-flipped', 'charts.lateral triangles[0]'),
    '地圖上有沒面積的三角形': (
        _make_first_triangle_flat,
        'chart-triangle-flipped',
        'charts.lateral triangles[0]',
    ),
    '地圖座標少一個': (
        lambda f: _chart(f)['uv'].__delitem__(slice(-2, None)),
        'last-data-shape',
        'charts.lateral uv',
    ),
    '地圖座標不成對': (lambda f: _chart(f)['uv'].pop(), 'last-data-shape', 'charts.lateral uv'),
    '地圖座標不是數字': (
        lambda f: _chart(f)['uv'].__setitem__(3, '12'),
        'last-data-shape',
        'charts.lateral uv',
    ),
    '通用座標少一個': (
        lambda f: _chart(f, 'medial')['shared'].__delitem__(slice(-2, None)),
        'last-data-shape',
        'charts.medial shared',
    ),
    '地圖的頂點不在鞋楦上': (
        lambda f: _chart(f)['vertices'].__setitem__(0, 99),
        'last-data-shape',
        'charts.lateral vertices',
    ),
    '地圖的頂點重複': (
        lambda f: _chart(f)['vertices'].__setitem__(1, 0),
        'last-data-shape',
        'charts.lateral vertices',
    ),
    '地圖的三角形用到不存在的頂點': (
        lambda f: _chart(f)['triangles'].__setitem__(0, 6),
        'last-data-shape',
        'charts.lateral triangles',
    ),
    '地圖的三角形不是鞋楦的三角形': (  # 同一面牆，斜線切在另一個方向
        lambda f: _chart(f)['triangles'].__setitem__(slice(0, 6), [0, 1, 3, 1, 4, 3]),
        'last-data-shape',
        'charts.lateral triangles[0]',
    ),
    '地圖的頂點沒有用到': (
        lambda f: _chart(f)['triangles'].__delitem__(slice(0, 6)),
        'last-data-shape',
        'charts.lateral vertices[0]',
    ),
    '地圖沒有三角形': (
        lambda f: _chart(f)['triangles'].clear(),
        'last-data-shape',
        'charts.lateral triangles',
    ),
    '少一張地圖': (
        lambda f: f['charts.json']['charts'].pop('medial'),
        'last-data-shape',
        'charts.json charts',
    ),
    '少一條基準線': (
        lambda f: f['charts.json']['lines'].pop('front-center'),
        'last-data-shape',
        'charts.json lines',
    ),
    '基準線跑到另一側': (
        lambda f: f['charts.json']['lines']['feather-lateral'].__setitem__('vertices', [0, 3, 2]),
        'line-not-on-chart',
        'lines.feather-lateral',
    ),
    '基準線的比例往回走': (
        lambda f: f['charts.json']['lines']['feather-medial'].__setitem__('t', [0.0, 0.7, 0.6]),
        'last-data-shape',
        'lines.feather-medial t',
    ),
    '基準線的比例重複': (
        lambda f: f['charts.json']['lines']['feather-medial'].__setitem__('t', [0.0, 1.0, 1.0]),
        'last-data-shape',
        'lines.feather-medial t',
    ),
    '基準線的頂點重複': (
        lambda f: f['charts.json']['lines']['back-center'].update(vertices=[0, 0, 4], t=[0.0, 0.5, 1.0]),
        'last-data-shape',
        'lines.back-center vertices[1]',
    ),
    '基準線只有一個點': (
        lambda f: f['charts.json']['lines']['back-center'].update(vertices=[0], t=[0.0]),
        'last-data-shape',
        'lines.back-center',
    ),
    '基準點不在鞋楦上': (
        lambda f: f['charts.json']['landmarks'].__setitem__('toe', 8),
        'last-data-shape',
        'landmarks.toe',
    ),
    '沒有外框名稱': (lambda f: f['charts.json'].pop('template'), 'last-data-shape', 'charts.json template'),
    '地圖檔是別的版本': (
        lambda f: f['charts.json'].__setitem__('version', 1),
        'last-data-shape',
        'charts.json',
    ),
    '網格檔是別的格式': (
        lambda f: f['surface.json'].__setitem__('format', 'shoemaker.last.charts'),
        'last-data-shape',
        'surface.json',
    ),
    '鞋楦破了一個洞': (
        lambda f: f['surface.json']['triangles'].__delitem__(slice(-3, None)),
        'last-surface-open',
        'surface.json triangles',
    ),
    '鞋楦的三角形用到不存在的頂點': (
        lambda f: f['surface.json']['triangles'].__setitem__(0, 8),
        'last-data-shape',
        'surface.json triangles',
    ),
    '鞋楦的座標不是三個一組': (
        lambda f: f['surface.json']['vertices'].pop(),
        'last-data-shape',
        'surface.json vertices',
    ),
}


@pytest.mark.parametrize('name', list(BROKEN))
def test_broken_data_files_are_rejected_with_the_place(tmp_path: Path, name: str) -> None:
    mutate, code, place = BROKEN[name]
    files = copy.deepcopy(_tiny_files())
    mutate(files)
    with pytest.raises(CodedError) as error:
        load(_write_package(tmp_path / 'broken', files))
    assert (_code(error), place in error.value.at) == (code, True), str(error.value)


def test_folder_that_is_not_a_package_is_rejected(tmp_path: Path) -> None:
    (tmp_path / 'empty').mkdir()
    with pytest.raises(CodedError) as error:
        load(tmp_path / 'empty')
    assert _code(error) == 'last-package-invalid'


def test_package_whose_files_were_changed_is_rejected(tmp_path: Path) -> None:
    """指紋的檢查交給 ``shoemaker.last``；這裡確認讀地圖之前真的有先問它。"""
    folder = _write_package(tmp_path / 'tiny', _tiny_files())
    charts = folder / 'charts.json'
    charts.write_text(charts.read_text(encoding='utf-8').replace('"upper"', '"other"'), encoding='utf-8')
    with pytest.raises(CodedError) as error:
        load(folder)
    assert _code(error) == 'last-package-invalid'
    assert 'charts.json' in str(error.value)
    assert 'shoemaker last check' in str(error.value)


def test_package_with_only_metadata_cannot_be_used(tmp_path: Path) -> None:
    folder = tmp_path / 'bare'
    folder.mkdir()
    metadata = _metadata(_demo('demo-c'))
    metadata['files'] = []
    (folder / 'last.json').write_text(json.dumps(metadata, ensure_ascii=False), encoding='utf-8')
    with pytest.raises(CodedError) as error:
        load(folder)
    assert _code(error) == 'last-data-missing'
    assert error.value.at == 'bare/surface.json'


# ── 結果要能重現 ──────────────────────────────────────────────────────────────

_REPRODUCE = """
import hashlib, sys
from pathlib import Path
import numpy as np
from shoemaker.last.charts import ChartLookup, load

last = load(Path(sys.argv[1]))
digest = hashlib.sha256()
for name, chart in last.charts.items():
    lookup = ChartLookup(chart)
    low, high = chart.uv.min(axis=0), chart.uv.max(axis=0)
    uv = np.random.default_rng(1).uniform(low - 2, high + 2, (400, 2))
    found = lookup.locate(uv)
    back = lookup.locate_3d(lookup.mix(found, chart.points))
    for part in (found.triangle, found.weights, found.distance, back.triangle, back.weights, last.normals):
        digest.update(np.ascontiguousarray(part).tobytes())
print(digest.hexdigest(), list(last.charts), list(last.lines))
"""


def test_lookups_give_the_same_bytes_in_another_process() -> None:
    outputs = set()
    for seed in ('0', '77'):
        done = subprocess.run(
            [sys.executable, '-c', _REPRODUCE, str(_demo('demo-a'))],
            capture_output=True,
            text=True,
            check=True,
            env={**os.environ, 'PYTHONHASHSEED': seed},
        )
        outputs.add(done.stdout.strip())
    assert len(outputs) == 1, outputs
    assert len(outputs.pop().split()[0]) == hashlib.sha256().digest_size * 2
