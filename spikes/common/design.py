"""把設計檔裡的點與線放到一支鞋楦上：算出每條線在地圖上與 3D 的樣子，以及把設計換到另一支鞋楦。

設計檔的形狀見 `docs/spec/shoe-file.md`。這裡直接讀 JSON 讀進來的字典。
"""

from __future__ import annotations

import copy
from typing import Any

import numpy as np

from shoemaker.geom.bezier import flatten as flatten_cubic
from shoemaker.shoe.check import line_parameter
from spikes.common.charts import SIDES, ChartLookup, LastCharts, line_in_chart, line_point, refine
from spikes.common.mesh import Floats

Shoe = dict[str, Any]
LINE_SIDES = {
    'front-center': SIDES,
    'back-center': SIDES,
    'feather-lateral': ('lateral',),
    'feather-medial': ('medial',),
}


def unit(vector: Floats) -> Floats:
    return np.asarray(vector / np.linalg.norm(vector))


def angle_between(a: Floats, b: Floats) -> float:
    """兩個方向的夾角（度）。"""
    cosine = float(np.clip(unit(a) @ unit(b), -1.0, 1.0))
    return float(np.degrees(np.arccos(cosine)))


class LastSpace:
    """一支鞋楦的查表工具：兩張地圖、四條基準線。"""

    def __init__(self, charts: LastCharts) -> None:
        self.data = charts
        self.lookup = {side: ChartLookup(chart) for side, chart in charts.charts.items()}
        # 每條基準線在相鄰的地圖上的位置（邊界上的一串點）
        self.line_uv = {
            (name, side): line_in_chart(charts.charts[side], charts.lines[name], charts.charts[side].uv)
            for name, sides in LINE_SIDES.items()
            for side in sides
        }

    # ── 點 ──

    def on_chart(self, point: dict[str, Any], side: str) -> Floats:
        """一個點在某張地圖上的位置。掛在基準線上的點落在地圖的邊界上。"""
        if 'at' in point:
            if point['on'] != side:
                raise ValueError(f'這個點在 {point["on"]} 的地圖上，不在 {side}')
            return np.array(point['at'], dtype=float)
        for name, sides in LINE_SIDES.items():
            t = line_parameter(point, name)
            if t is not None and side in sides:
                return line_point(self.data.lines[name], t, self.line_uv[(name, side)])
        raise ValueError(f'基準線 {point["on"]} 不在 {side} 的地圖邊界上')

    def in_3d(self, point: dict[str, Any]) -> Floats:
        if 'at' in point:
            return self.lookup[point['on']].to_3d(np.array(point['at'], dtype=float))
        return line_point(self.data.lines[point['on']], point['t'])

    # ── 線 ──

    def cubic(self, shoe: Shoe, edge: dict[str, Any]) -> Floats:
        """地圖上的曲線的四個控制點（4×2）。控制桿存的是相對於端點的位移。"""
        start = self.on_chart(shoe['points'][edge['from']], edge['on'])
        end = self.on_chart(shoe['points'][edge['to']], edge['on'])
        return np.array([start, start + np.array(edge['h1']), end + np.array(edge['h2']), end])

    def on_map(self, shoe: Shoe, edge_id: str, side: str | None = None) -> Floats:
        """一條線在地圖上的折線。沿著基準線走的線要指定看哪一張地圖。"""
        edge = shoe['edges'][edge_id]
        if 'h1' in edge:
            curve = tuple((float(p[0]), float(p[1])) for p in self.cubic(shoe, edge))
            return np.array(flatten_cubic(curve))  # type: ignore[arg-type]
        name = edge['on']
        chart = side if side is not None else LINE_SIDES[name][0]
        return self._along(shoe, edge, self.line_uv[(name, chart)])

    def in_space(self, shoe: Shoe, edge_id: str) -> Floats:
        """一條線在 3D 的折線。"""
        edge = shoe['edges'][edge_id]
        if 'h1' in edge:
            return self.lookup[edge['on']].to_3d_many(refine(self.on_map(shoe, edge_id)))
        return self._along(shoe, edge, self.data.lines[edge['on']].points)

    def _along(self, shoe: Shoe, edge: dict[str, Any], values: Floats) -> Floats:
        line = self.data.lines[edge['on']]
        start = line_parameter(shoe['points'][edge['from']], edge['on'])
        end = line_parameter(shoe['points'][edge['to']], edge['on'])
        if start is None or end is None:
            raise ValueError('沿著基準線走的線，兩個端點都要在那條基準線上')
        low, high = min(start, end), max(start, end)
        inside = (line.t > low) & (line.t < high)
        ts = np.concatenate([[low], line.t[inside], [high]])
        points = np.stack([np.interp(ts, line.t, values[:, k]) for k in range(values.shape[1])], axis=1)
        return points if start <= end else points[::-1]

    def loop_in_space(self, shoe: Shoe, loop: list[dict[str, Any]]) -> Floats:
        """一圈邊界在 3D 的折線（頭尾相接的地方只留一個點）。"""
        pieces = []
        for segment in loop:
            points = self.in_space(shoe, segment['edge'])
            pieces.append(points if segment['dir'] == 1 else points[::-1])
        return np.vstack([piece[:-1] for piece in pieces])

    # ── 跨過中線 ──

    def _frame(
        self, name: str, t: float, side: str, heading: Floats
    ) -> tuple[Floats, Floats, Floats, Floats]:
        """中線上一點旁邊那個三角形的資料：中線的方向、三角形平面上垂直中線並指向三角形裡面的方向、
        地圖到 3D 的換算、這個點在地圖上的位置。`heading` 是在這張地圖上要往哪裡走，用來挑三角形。"""
        line = self.data.lines[name]
        look = self.lookup[side]
        position = line_point(line, t, self.line_uv[(name, side)])
        along = unit(line_point(line, min(t + 1e-4, 1.0)) - line_point(line, max(t - 1e-4, 0.0)))
        triangle = look.triangle_toward(position, heading)
        chart = look.chart
        corners = chart.points[chart.triangles[triangle]]
        normal = unit(np.cross(corners[1] - corners[0], corners[2] - corners[0]))
        inward = unit(np.cross(normal, along))
        if (corners.mean(axis=0) - line_point(line, t)) @ inward < 0:
            inward = -inward
        return along, inward, look.jacobian(chart.points, triangle), position

    def _inward_on_map(self, name: str, t: float, side: str) -> Floats:
        """中線上一點，在這張地圖上指向地圖裡面的方向。"""
        boundary = self.line_uv[(name, side)]
        line = self.data.lines[name]
        tangent = line_point(line, min(t + 1e-3, 1.0), boundary) - line_point(
            line, max(t - 1e-3, 0.0), boundary
        )
        normal = unit(np.array([-tangent[1], tangent[0]]))
        chart = self.data.charts[side]
        center = chart.uv.mean(axis=0)
        return normal if (center - line_point(line, t, boundary)) @ normal > 0 else -normal

    def crossing(
        self, name: str, t: float, arriving_side: str, arriving: Floats, leaving: Floats | None = None
    ) -> dict[str, Any]:
        """一條線從 `arriving_side` 的地圖走到中線上比例 t 的地方，接到另一張地圖繼續走。

        `arriving` 是到達時在地圖上的行進方向。回傳「順著走下去」在另一張地圖上的方向：
        把兩邊的三角形沿著中線攤平成同一個平面，方向保持不變。
        給了 `leaving`（另一張地圖上實際離開的方向）就另外量它和「順著走」差幾度。
        """
        other = SIDES[1 - SIDES.index(arriving_side)]
        along, inward_a, to_space_a, _ = self._frame(name, t, arriving_side, -arriving)
        travel = to_space_a @ arriving
        a, b = float(travel @ along), float(travel @ -inward_a)  # 沿著中線、穿過中線

        guess = self._inward_on_map(name, t, other)
        straight = guess
        for _ in range(3):
            _, inward_b, to_space_b, _ = self._frame(name, t, other, straight)
            target = a * along + b * inward_b
            straight = np.linalg.lstsq(to_space_b, target, rcond=None)[0]
        result: dict[str, Any] = {
            'direction': straight,
            # 兩邊的三角形本身夾幾度（曲面在這裡彎多少，和線怎麼畫無關）
            'surface_bend': angle_between(-inward_a, inward_b),
        }
        if leaving is not None:
            _, inward_b, to_space_b, _ = self._frame(name, t, other, leaving)
            out = to_space_b @ leaving
            result['turn_in_space'] = angle_between(travel, out)
            result['turn_on_surface'] = angle_between(
                np.array([a, b]), np.array([float(out @ along), float(out @ inward_b)])
            )
        return result


def transfer(shoe: Shoe, source: LastSpace, target: LastSpace, *, naive_handles: bool = False) -> Shoe:
    """把設計從一支鞋楦換到另一支：經過通用座標。

    - 掛在基準線上的點不用動：比例 t 在每支鞋楦上的意思都一樣。
    - 地圖上的點：來源地圖 → 通用座標 → 目標地圖。
    - 控制桿：乘上「來源地圖上移動一公釐，目標地圖上移動多少」。同一個點的兩支控制桿用同一個換算，
      原本成一直線的換過去還是一直線，線條不會出現折角。
    `naive_handles` 改用「把控制點當成一個位置換過去再相減」，只拿來對照。
    """
    result = copy.deepcopy(shoe)
    for point_id, point in shoe['points'].items():
        if 'at' in point:
            side = point['on']
            shared = source.lookup[side].to_shared(np.array(point['at'], dtype=float))
            result['points'][point_id]['at'] = [float(v) for v in target.lookup[side].from_shared(shared)]

    for edge_id, edge in shoe['edges'].items():
        if 'h1' not in edge:
            continue
        side = edge['on']
        for end, handle in (('from', 'h1'), ('to', 'h2')):
            offset = np.array(edge[handle], dtype=float)
            if not offset.any():
                continue
            point = shoe['points'][edge[end]]
            here = source.on_chart(point, side)
            there = target.on_chart(result['points'][edge[end]], side)
            if naive_handles:
                tip = target.lookup[side].from_shared(source.lookup[side].to_shared(here + offset))
                result['edges'][edge_id][handle] = [float(v) for v in tip - there]
                continue
            look_a, look_b = source.lookup[side], target.lookup[side]
            to_shared = look_a.jacobian(look_a.chart.shared, look_a.triangle_toward(here, offset))
            moved = to_shared @ offset
            # 目標那一邊：在通用座標上往同一個方向走一點點，看進到哪個三角形
            step = moved / np.linalg.norm(moved) * 1e-7
            triangle = look_b.by_shared.locate(look_b.to_shared(there) + step)[0]
            from_shared = np.linalg.inv(look_b.jacobian(look_b.chart.shared, triangle))
            result['edges'][edge_id][handle] = [float(v) for v in from_shared @ moved]
    return result
