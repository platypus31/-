"""把零件從設計檔變成楦面上的一塊：算它在每張地圖上的範圍、面積，以及一片可以拿去攤平的網格。

這是製成段「取出零件」那一步的雛形，用來回答技術驗證二的問題：零件能不能只在地圖上組成，再換回 3D？
還沒處理的情形寫在 `spikes/s2_last_charts/README.md`。
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise
from typing import Any

import numpy as np
import shapely
from matplotlib.path import Path as Outline

from shoemaker.shoe.check import line_parameter
from spikes.common.charts import CENTER_LINES, SIDES, Chart, ChartLookup
from spikes.common.design import LINE_SIDES, LastSpace, Shoe
from spikes.common.mesh import Floats, Ints, boundary_loops, triangle_areas, weld


def shoelace(polygon: Floats) -> float:
    x, y = polygon[:, 0], polygon[:, 1]
    return float(0.5 * (x @ np.roll(y, -1) - y @ np.roll(x, -1)))


def _segment_side(shoe: Shoe, segment: dict[str, Any]) -> str | None:
    """這一段邊界在哪一張地圖上。沿著中線走的線兩張都算，回傳 None，由前後的線決定。"""
    edge = shoe['edges'][segment['edge']]
    sides = (edge['on'],) if edge['on'] in SIDES else LINE_SIDES[edge['on']]
    return sides[0] if len(sides) == 1 else None


def loop_regions(space: LastSpace, shoe: Shoe, loop: list[dict[str, Any]]) -> dict[str, Floats]:
    """一圈邊界在每張地圖上圍出來的多邊形。

    邊界跨過中線到另一張地圖時，這張地圖上的那一段要沿著中線補回來才會封閉。
    只處理「跨出去和跨回來在同一條中線上」的情形。
    """
    sides = [_segment_side(shoe, segment) for segment in loop]
    known = [side for side in sides if side is not None]
    if not known:
        raise NotImplementedError('整圈都在中線上的邊界')
    # 沿著中線走的線，歸到它前面那一段所在的地圖
    for index in range(len(loop)):
        if sides[index] is None:
            back = index
            while sides[back] is None:
                back = (back - 1) % len(loop)
            sides[index] = sides[back]
    # 從一個「換地圖」的地方開始走，每一段連續在同一張地圖上的邊界是一個 run
    starts = [i for i in range(len(loop)) if sides[i] != sides[i - 1]]
    regions: dict[str, Floats] = {}
    if not starts:
        side = sides[0]
        assert side is not None
        pieces = [_oriented(space.on_map(shoe, s['edge'], side), s['dir'])[:-1] for s in loop]
        regions[side] = np.vstack(pieces)
        return regions
    for run, start in enumerate(starts):
        end = starts[(run + 1) % len(starts)]
        indices = []
        index = start
        while index != end:
            indices.append(index)
            index = (index + 1) % len(loop)
        side = sides[start]
        assert side is not None
        if side in regions:
            raise NotImplementedError('同一張地圖上有兩段分開的邊界（繞一整圈的零件）')
        pieces = [_oriented(space.on_map(shoe, loop[i]['edge'], side), loop[i]['dir']) for i in indices]
        path = np.vstack([pieces[0], *[piece[1:] for piece in pieces[1:]]])
        first, last = _loop_point(shoe, loop[indices[0]], 'from'), _loop_point(shoe, loop[indices[-1]], 'to')
        line = _shared_center_line(first, last)
        closing = _along_line(space, line, side, line_parameter(last, line), line_parameter(first, line))
        regions[side] = np.vstack([path, closing[1:-1]])
    return regions


def _oriented(points: Floats, direction: int) -> Floats:
    return points if direction == 1 else points[::-1]


def _loop_point(shoe: Shoe, segment: dict[str, Any], end: str) -> dict[str, Any]:
    edge = shoe['edges'][segment['edge']]
    key = end if segment['dir'] == 1 else ('to' if end == 'from' else 'from')
    return dict(shoe['points'][edge[key]])


def _shared_center_line(a: dict[str, Any], b: dict[str, Any]) -> str:
    for name in CENTER_LINES:
        if line_parameter(a, name) is not None and line_parameter(b, name) is not None:
            return name
    raise NotImplementedError('邊界從一條中線跨出去、從另一條中線跨回來（繞一整圈的零件）')


def _along_line(space: LastSpace, name: str, side: str, start: float | None, end: float | None) -> Floats:
    assert start is not None
    assert end is not None
    line = space.data.lines[name]
    values = space.line_uv[(name, side)]
    low, high = min(start, end), max(start, end)
    inside = (line.t > low) & (line.t < high)
    ts = np.concatenate([[low], line.t[inside], [high]])
    points = np.stack([np.interp(ts, line.t, values[:, k]) for k in range(2)], axis=1)
    return points if start <= end else points[::-1]


# ── 面積 ──────────────────────────────────────────────────────────────────────


def _clip(polygon: Floats, triangle: Floats) -> Floats:
    """把多邊形切到只剩三角形裡面的部分（三角形是逆時針的）。"""
    result = polygon
    for k in range(3):
        a, b = triangle[k], triangle[(k + 1) % 3]
        if len(result) == 0:
            break
        edge = b - a
        offset = result - a
        side = edge[0] * offset[:, 1] - edge[1] * offset[:, 0]
        nxt = np.roll(result, -1, axis=0)
        side_next = np.roll(side, -1)
        output = []
        for i in range(len(result)):
            if side[i] >= 0:
                output.append(result[i])
            if (side[i] >= 0) != (side_next[i] >= 0):
                ratio = side[i] / (side[i] - side_next[i])
                output.append(result[i] + ratio * (nxt[i] - result[i]))
        result = np.array(output) if output else np.empty((0, 2))
    return result


def region_area(chart: Chart, polygon: Floats) -> tuple[float, float]:
    """一個地圖上的多邊形蓋住多少面積：回傳（地圖上的面積，換回楦面的面積）。

    每個三角形各算自己被蓋住的部分，再乘上那個三角形「楦面面積 ÷ 地圖面積」的比例。
    """
    flat = triangle_areas(chart.uv, chart.triangles)
    curved = triangle_areas(chart.points, chart.triangles)
    outline = Outline(polygon)
    inside = outline.contains_points(chart.uv)
    corners = inside[chart.triangles]
    # 多邊形的頂點落在哪些三角形附近：這些三角形要實際去切
    low = polygon.min(axis=0)
    high = polygon.max(axis=0)
    tri_uv = chart.uv[chart.triangles]
    overlaps = ((tri_uv.max(axis=1) >= low) & (tri_uv.min(axis=1) <= high)).all(axis=1)
    touched = np.zeros(len(chart.triangles), dtype=bool)
    look = ChartLookup(chart)
    dense = _densify(polygon, 0.25)
    for point in dense:
        try:
            touched[look.by_uv.locate(point)[0]] = True
        except ValueError:
            continue
    cut = overlaps & (touched | (corners.any(axis=1) & ~corners.all(axis=1)))
    full = corners.all(axis=1) & ~cut
    flat_total = float(flat[full].sum())
    curved_total = float(curved[full].sum())
    positive = polygon if shoelace(polygon) > 0 else polygon[::-1]
    for index in np.flatnonzero(cut):
        piece = _clip(positive, tri_uv[index])
        if len(piece) < 3:
            continue
        covered = abs(shoelace(piece))
        flat_total += covered
        curved_total += covered * curved[index] / flat[index]
    return flat_total, curved_total


def _densify(polygon: Floats, step: float) -> Floats:
    points = []
    closed = np.vstack([polygon, polygon[:1]])
    for a, b in pairwise(closed):
        count = max(1, int(np.ceil(np.linalg.norm(b - a) / step)))
        points.append(a + (b - a) * np.linspace(0, 1, count, endpoint=False)[:, None])
    return np.vstack(points)


# ── 網格 ──────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class PartMesh:
    points: Floats  # 3D
    triangles: Ints
    outline: list[int]  # 外圍一圈的頂點
    flat_area: float  # 各張地圖上多邊形面積的總和（檢查用）


def _polygons(geometry: Any) -> list[Any]:
    """交集的結果裡所有的多邊形。只碰到一個點或一條線的部分不算。"""
    if geometry.geom_type == 'Polygon':
        return [geometry]
    if geometry.geom_type in ('MultiPolygon', 'GeometryCollection'):
        return [part for child in geometry.geoms for part in _polygons(child)]
    return []


def part_mesh(space: LastSpace, regions: dict[str, Floats]) -> PartMesh:
    """把零件在各張地圖上的範圍變成一片 3D 網格：地圖的網格和零件範圍的交集。

    整個在範圍裡的三角形原樣留下；被邊界切到的三角形只留範圍裡的那一塊，再切成小三角形。
    每個新的點都落在某個已知的三角形裡，用那個三角形內插就得到 3D 位置。
    兩張地圖在中線上用的是同一批點，所以跨過中線的零件接得起來。
    """
    all_points: list[Floats] = []
    flat_area = 0.0
    for side, polygon in regions.items():
        chart = space.data.charts[side]
        region = shapely.Polygon(polygon)
        if not region.is_valid:
            raise ValueError(f'{side}：零件的邊界自己交叉了')
        flat_area += float(region.area)
        corners_uv = chart.uv[chart.triangles]
        corners_3d = chart.points[chart.triangles]
        cells = shapely.polygons(corners_uv)
        shapely.prepare(region)
        whole = shapely.contains(region, cells)
        cut = shapely.intersects(region, cells) & ~whole
        pieces: list[Floats] = [corners_3d[whole]]
        for index, overlap in zip(np.flatnonzero(cut), shapely.intersection(region, cells[cut]), strict=True):
            a, b, c = corners_uv[index]
            to_weights = np.linalg.inv(np.array([[b[0] - a[0], c[0] - a[0]], [b[1] - a[1], c[1] - a[1]]]))
            for piece in _polygons(overlap):
                if piece.area < 1e-10:
                    continue
                for triangle in shapely.constrained_delaunay_triangles(piece).geoms:
                    flat = np.array(triangle.exterior.coords)[:3]
                    if (flat[1] - flat[0])[0] * (flat[2] - flat[0])[1] - (flat[1] - flat[0])[1] * (
                        flat[2] - flat[0]
                    )[0] < 0:
                        flat = flat[::-1]
                    inner = (flat - a) @ to_weights.T
                    weights = np.column_stack([1 - inner.sum(axis=1), inner])
                    pieces.append((weights @ corners_3d[index])[None, :, :])
        lifted = np.vstack(pieces)
        if side == 'medial':  # 內側的地圖是翻面的，三角形的方向要翻回來才會一致朝外
            lifted = lifted[:, ::-1, :]
        all_points.append(lifted)
    corners = np.vstack(all_points)
    soup = np.arange(len(corners) * 3, dtype=np.int64).reshape(-1, 3)
    vertices, triangles, _ = weld(corners.reshape(-1, 3), soup, tolerance=1e-6)
    loops = boundary_loops(triangles)
    if len(loops) != 1:
        raise ValueError(f'零件的網格應該只有一圈邊界，卻有 {len(loops)} 圈')
    return PartMesh(vertices, triangles, loops[0], flat_area)
