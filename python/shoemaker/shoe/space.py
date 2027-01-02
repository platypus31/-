"""把一份設計檔放到一支鞋楦上：每個點、每條線在地圖上與 3D 的位置。

設計檔只記「在哪張地圖的哪個座標」「在哪條基準線的哪個比例」這些數字（``docs/spec/shoe-file.md``）；
它們在鞋楦上到底是哪裡，要問鞋楦套件的地圖（``shoemaker.last.charts``）。製成段的每一步
（零件的範圍、厚度、細節、紙版）都從這裡拿位置，所以規則只寫在這一個地方：

- 地圖上的點：座標就是位置。
- 掛在基準線上的點：線上比例 ``t`` 的位置。中線是兩張地圖共用的邊界，所以問的時候要說看哪一張地圖。
- 往裡偏的點：從線上比例 ``t`` 的地方，在那張地圖上垂直於基準線往地圖裡面走 ``by`` 公釐。
- 地圖上的線：三次貝茲曲線換成折線；換到 3D 之前先加密（原因見 ``shoemaker.last.charts.refine``）。
- 沿著基準線走的線：鞋楦套件那條線上的一段。

落在地圖外面的位置不會被悄悄拉回來或往外延伸：換成 3D 時丟 ``OutsideChartError``，訊息說是哪一個點、
哪一條線；要一次列出整份檔案有哪些地方超出去，用 ``LastSpace.off_chart``。

這裡假設設計檔的形狀檢查過（``shoemaker.shoe.parse_shoe``）。診斷有錯誤的檔（線的端點不存在、
端點不在那張地圖上）不會算出錯的位置，會丟帶代號的 ``CodedError``，代號和診斷的代號相同。

設計檔綁定的是不是這支鞋楦，這裡不檢查（那是 ``shoemaker.last.binding_problems`` 的事）：
把設計換到另一支鞋楦時，同一份設計要分別放到來源與目標兩支鞋楦上。
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
import shapely

from shoemaker.errors import CodedError
from shoemaker.geom.bezier import flatten as flatten_cubic
from shoemaker.last.charts import (
    LIFT_SPACING,
    ON_CHART,
    ChartLookup,
    LastCharts,
    OutsideChartError,
    line_in_chart,
    line_point,
    refine,
)
from shoemaker.mesh import Floats, boundary_loops
from shoemaker.shared import constants
from shoemaker.shoe.check import is_on_chart, line_parameter

__all__ = ['DIRECTION_SPAN', 'LastSpace', 'OffChart']

type Shoe = Mapping[str, Any]

DIRECTION_SPAN = 0.004
"""基準線在某一處的方向：取比例 ``t`` 前後各這麼多的兩處的連線（超出 0 到 1 的那一端停在端點）。

基準線在地圖上是折線，單看一小段的方向會跟著網格跳。這是技術驗證十用的做法；正式的定義要等
鞋楦套件的規格凍結（``docs/spec/shoe-file.md`` 的「要等別的東西才能回答的問題」），到時候只改這裡。
"""


@dataclass(frozen=True, slots=True)
class OffChart:
    """設計檔裡超出地圖的一個地方。"""

    at: str
    """哪一個點或哪一條線（例如 ``points.p_q1``、``edges.e_q1``）。"""
    chart: str
    """哪一張地圖。"""
    distance: float
    """超出多少公釐（線取最遠的那一處）。"""
    where: tuple[float, float]
    """最遠的那一處在地圖上的座標。"""


class LastSpace:
    """一份設計檔在一支鞋楦上的位置。

    建立的時候只準備查表用的索引（每張地圖約五十毫秒），位置都是問的時候才算，沒有偷偷記住的結果；
    所以建立之後不要再改 ``shoe``，同一個問題才會得到同一個答案。
    """

    def __init__(self, charts: LastCharts, shoe: Shoe) -> None:
        self.charts = charts
        self.shoe = shoe
        self.lookup = {name: ChartLookup(chart) for name, chart in charts.charts.items()}
        shared = constants()
        missing = [name for name in shared.charts if name not in charts.charts]
        missing += [name for name in shared.line_charts if name not in charts.lines]
        if missing:
            raise CodedError(
                'last-data-missing',
                f'鞋楦 {charts.last_id}',
                f'少了設計檔會用到的地圖或基準線：{"、".join(missing)}',
            )
        # 每張地圖的外圍。地圖是連在一起、沒有洞的一片，所以只有一圈
        self._outlines: dict[str, shapely.Polygon] = {}
        for name, chart in charts.charts.items():
            loops = boundary_loops(chart.triangles)
            if len(loops) != 1:
                raise CodedError(
                    'last-data-shape', f'{name} 的地圖', f'地圖要是沒有洞的一片，這張有 {len(loops)} 圈邊界'
                )
            self._outlines[name] = shapely.Polygon(chart.uv[loops[0]])
        # 每條基準線在它旁邊的地圖上是邊界上的一串點
        self._line_uv: dict[tuple[str, str], Floats] = {}
        # 順著比例變大的方向走，地圖的裡面在左手邊（True）還是右手邊
        self._inside_on_left: dict[tuple[str, str], bool] = {}
        for line, sides in shared.line_charts.items():
            for side in sides:
                chart = charts.charts[side]
                uv = line_in_chart(chart, charts.lines[line], chart.uv)
                self._line_uv[(line, side)] = uv
                self._inside_on_left[(line, side)] = self._which_side(line, side)

    def _which_side(self, line: str, side: str) -> bool:
        """地圖的裡面在基準線的哪一邊（左手邊是 ``True``）。

        地圖的三角形一律逆時針，所以邊界上的一條邊照三角形的方向走，裡面就在左手邊：線的每一小段
        和三角形同方向是左邊，反方向是右邊。兩個方向都有三角形的邊在地圖裡面，不是邊界；
        兩個方向都沒有的，線的那一小段根本不是網格的邊。這兩種都分不出裡外，直接擋下。
        """
        chart = self.charts.charts[side]
        size = int(max(chart.vertices.max(), self.charts.lines[line].vertices.max())) + 1
        corners = chart.vertices[chart.triangles]
        directed = (corners * size + np.roll(corners, -1, axis=1)).reshape(-1)
        start, end = self.charts.lines[line].vertices[:-1], self.charts.lines[line].vertices[1:]
        forward = np.isin(start * size + end, directed)
        backward = np.isin(end * size + start, directed)
        if not (np.all(forward & ~backward) or np.all(backward & ~forward)):
            raise CodedError(
                'line-not-on-chart',
                f'lines.{line}',
                f'這條線不是 {side} 地圖的一段邊界（地圖的裡面要一直在線的同一邊）',
            )
        return bool(forward[0])

    # ── 設計檔裡的東西 ──

    def _point(self, point_id: str, at: str | None = None) -> Mapping[str, Any]:
        point: Mapping[str, Any] | None = self.shoe['points'].get(point_id)
        if point is None:
            if at is None:
                raise CodedError('point-missing', f'points.{point_id}', '設計檔裡沒有這個點')
            raise CodedError('edge-endpoint-missing', at, f'線的端點 {point_id} 不存在')
        return point

    def _edge(self, edge_id: str) -> Mapping[str, Any]:
        edge: Mapping[str, Any] | None = self.shoe['edges'].get(edge_id)
        if edge is None:
            raise CodedError('edge-missing', f'edges.{edge_id}', '設計檔裡沒有這條線')
        return edge

    def _check_chart(self, chart: str, at: str) -> None:
        if chart not in self.lookup:
            raise CodedError('chart-unknown', at, f'沒有叫 {chart} 的地圖')

    def outline(self, chart: str) -> shapely.Polygon:
        """一張地圖的外圍，圍成一個多邊形。"""
        self._check_chart(chart, 'charts')
        return self._outlines[chart]

    # ── 基準線 ──

    def line_on_chart(self, line: str, chart: str) -> Floats:
        """一條基準線在旁邊那張地圖上的折線（n×2）：線上每個頂點一列，和 ``charts.lines[line].t`` 對齊。"""
        found = self._line_uv.get((line, chart))
        if found is None:
            raise CodedError('line-not-on-chart', f'lines.{line}', f'這條線不是 {chart} 地圖的邊界')
        return found

    def line_piece(self, line: str, start: float, end: float, chart: str | None = None) -> Floats:
        """基準線上從比例 ``start`` 走到 ``end`` 的那一段：兩端加上中間經過的每個頂點。

        給了 ``chart`` 就是那張地圖上的折線（n×2），不給是 3D 的折線（n×3）。``start`` 比 ``end`` 大時倒著走。
        沿著基準線走的線、零件跨過中線時沿著中線補上的那一段，都是這樣取的。
        """
        data = self.charts.lines.get(line)
        if data is None:
            raise CodedError('line-unknown', f'lines.{line}', '鞋楦套件裡沒有這條基準線')
        values = data.points if chart is None else self.line_on_chart(line, chart)
        for t in (start, end):
            if not (math.isfinite(t) and 0.0 <= t <= 1.0):
                raise CodedError('line-parameter', f'lines.{line}', f'比例 t 要在 0 到 1 之間，收到 {t}')
        low, high = min(start, end), max(start, end)
        between = (data.t > low) & (data.t < high)
        ts = np.concatenate([[low], data.t[between], [high]])
        piece = np.stack([np.interp(ts, data.t, values[:, k]) for k in range(values.shape[1])], axis=1)
        return piece if start <= end else piece[::-1]

    def beside(self, line: str, t: float, by: float, toward: str) -> Floats:
        """離基準線 ``by`` 公釐的位置：從線上比例 ``t`` 的地方，在 ``toward`` 那張地圖上垂直於線往裡走。

        往裡偏的點、透氣孔、套結都用這個算法（``docs/spec/shoe-file.md``）。距離是在地圖上量的。
        ``by`` 是 0 就是線上的位置。走出地圖不在這裡擋：回傳的是地圖座標，換成 3D 時才知道有沒有超出去。
        """
        boundary = self._line_uv.get((line, toward))
        if boundary is None:
            raise CodedError(
                'point-inset-off-chart',
                f'lines.{line}',
                f'{toward} 不是這條基準線旁邊的地圖，沒辦法往那一邊偏',
            )
        if not math.isfinite(by):
            raise CodedError('point-inset-distance', f'lines.{line}', f'偏的距離要是數字，收到 {by}')
        data = self.charts.lines[line]
        here = line_point(data, t, boundary)
        ahead = line_point(data, min(1.0, t + DIRECTION_SPAN), boundary)
        behind = line_point(data, max(0.0, t - DIRECTION_SPAN), boundary)
        along = ahead - behind
        length = float(np.hypot(along[0], along[1]))
        if length == 0.0:
            raise CodedError(
                'line-direction-undefined',
                f'lines.{line}',
                f'比例 {t} 前後的位置重合，取不出線在這裡的方向',
            )
        left = np.array([-along[1], along[0]]) / length
        inward = left if self._inside_on_left[(line, toward)] else -left
        return np.asarray(here + inward * by, dtype=np.float64)

    # ── 點 ──

    def charts_of(self, point_id: str) -> tuple[str, ...]:
        """這個點在哪幾張地圖上：中線上的點兩張都在，其他的點只在一張。"""
        point = self._point(point_id)
        return tuple(name for name in constants().charts if is_on_chart(dict(point), name))

    def on_chart(self, point_id: str, chart: str) -> Floats:
        """一個點在某張地圖上的位置（公釐）。

        中線上的點在兩張地圖上各有一個位置，所以一定要說看哪一張；點不在那張地圖上時丟 ``CodedError``，
        不回傳別張地圖的座標。
        """
        return self._on_chart(point_id, chart, None)

    def _on_chart(self, point_id: str, chart: str, at: str | None) -> Floats:
        point = self._point(point_id, at)
        place = at if at is not None else f'points.{point_id}'
        self._check_chart(chart, place)
        if 'at' in point:
            if point['on'] != chart:
                raise CodedError(
                    'edge-endpoint-off-chart' if at else 'point-not-on-chart',
                    place,
                    f'點 {point_id} 在 {point["on"]} 的地圖上，不在 {chart}',
                )
            return np.array(point['at'], dtype=np.float64)
        if 'inset' in point:
            inset = point['inset']
            if inset['toward'] != chart:
                raise CodedError(
                    'edge-endpoint-off-chart' if at else 'point-not-on-chart',
                    place,
                    f'點 {point_id} 是往 {inset["toward"]} 的地圖裡偏的，不在 {chart}',
                )
            if (point['on'], chart) not in self._line_uv:
                raise CodedError(
                    'point-inset-off-chart',
                    f'points.{point_id}',
                    f'{chart} 不是基準線 {point["on"]} 旁邊的地圖，沒辦法往那一邊偏',
                )
            return self.beside(point['on'], float(point['t']), float(inset['by']), chart)
        for line, sides in constants().line_charts.items():
            t = line_parameter(dict(point), line)
            if t is not None and chart in sides:
                return line_point(self.charts.lines[line], t, self._line_uv[(line, chart)])
        raise CodedError(
            'edge-endpoint-off-chart' if at else 'point-not-on-chart',
            place,
            f'點 {point_id} 掛在基準線 {point["on"]} 上，那條線不是 {chart} 地圖的邊界',
        )

    def in_3d(self, point_id: str, *, tolerance: float = ON_CHART) -> Floats:
        """一個點在鞋楦上的 3D 位置。地圖上的點（含往裡偏的）超出地圖時丟 ``OutsideChartError``。"""
        point = self._point(point_id)
        if 'at' not in point and 'inset' not in point:
            return line_point(self.charts.lines[point['on']], float(point['t']))
        chart = point['on'] if 'at' in point else point['inset']['toward']
        uv = self.on_chart(point_id, chart)
        lifted = self._lift(uv[None, :], chart, f'points.{point_id}', tolerance)
        return np.asarray(lifted[0], dtype=np.float64)

    def _lift(self, uv: Floats, chart: str, at: str, tolerance: float) -> Floats:
        try:
            return self.lookup[chart].to_3d_many(uv, tolerance=tolerance)
        except OutsideChartError as error:
            # 同一個錯誤，位置改成設計檔裡的名字：使用者認得的是哪一個點、哪一條線，不是第幾個查詢點
            raise OutsideChartError(
                f'{at}（{chart} 的地圖）', uv, error.indices, error.distance, '公釐'
            ) from error

    # ── 線 ──

    def cubic(self, edge_id: str) -> Floats:
        """地圖上的線的四個控制點（4×2）。檔案裡的控制桿存的是相對於端點的位移，這裡換成位置。"""
        edge = self._edge(edge_id)
        if 'h1' not in edge:
            raise CodedError(
                'edge-follows-line',
                f'edges.{edge_id}',
                f'這條線沿著基準線 {edge["on"]} 走，沒有自己的控制點',
            )
        chart = edge['on']
        start = self._on_chart(edge['from'], chart, f'edges.{edge_id}.from')
        end = self._on_chart(edge['to'], chart, f'edges.{edge_id}.to')
        return np.array(
            [start, start + np.array(edge['h1'], dtype=np.float64), end + np.array(edge['h2']), end],
            dtype=np.float64,
        )

    def on_map(self, edge_id: str, chart: str | None = None) -> Floats:
        """一條線在地圖上的折線（n×2），從起點走到終點。

        地圖上的線只在自己那張地圖上，``chart`` 可以不給。沿著中線走的線在兩張地圖上各有一條，
        一定要說看哪一張（不替呼叫端挑一張，挑錯了不會有任何錯誤訊息）；沿著楦底線走的線只有一張，可以不給。
        曲線換成折線的容差是設計檔的規定（``schema/shoemaker.constants.json`` 的 ``flattenChord``）。
        """
        edge = self._edge(edge_id)
        at = f'edges.{edge_id}'
        if 'h1' in edge:
            if chart is not None and chart != edge['on']:
                raise CodedError('edge-not-on-chart', at, f'這條線在 {edge["on"]} 的地圖上，不在 {chart}')
            p0, p1, p2, p3 = ((float(x), float(y)) for x, y in self.cubic(edge_id))
            return np.array(flatten_cubic((p0, p1, p2, p3)), dtype=np.float64)
        line = edge['on']
        sides = constants().line_charts.get(line, ())
        if chart is None:
            if len(sides) != 1:
                raise CodedError(
                    'edge-chart-ambiguous',
                    at,
                    f'這條線沿著 {line} 走，在 {"、".join(sides)} 的地圖上各有一條，要說看哪一張',
                )
            chart = sides[0]
        elif chart not in sides:
            raise CodedError('edge-not-on-chart', at, f'基準線 {line} 不是 {chart} 地圖的邊界')
        start, end = self._line_ends(edge_id, edge)
        return self.line_piece(line, start, end, chart)

    def _line_ends(self, edge_id: str, edge: Mapping[str, Any]) -> tuple[float, float]:
        """沿著基準線走的線，兩個端點在那條線上的比例。"""
        ends = []
        for key in ('from', 'to'):
            at = f'edges.{edge_id}.{key}'
            t = line_parameter(dict(self._point(edge[key], at)), edge['on'])
            if t is None:
                raise CodedError(
                    'edge-endpoint-off-line', at, f'點 {edge[key]} 不在這條線沿著走的基準線 {edge["on"]} 上'
                )
            ends.append(t)
        return ends[0], ends[1]

    def in_space(self, edge_id: str, *, spacing: float = LIFT_SPACING, tolerance: float = ON_CHART) -> Floats:
        """一條線在鞋楦上的 3D 折線（n×3）。

        地圖上的線先加密到相鄰兩點不超過 ``spacing`` 再換成 3D。線有一部分超出地圖時丟
        ``OutsideChartError``（位置是這條線），不把超出去的部分切掉。
        沿著基準線走的線直接取鞋楦套件那條 3D 折線上的一段，不經過地圖。
        """
        edge = self._edge(edge_id)
        if 'h1' in edge:
            return self._lift(
                refine(self.on_map(edge_id), spacing), edge['on'], f'edges.{edge_id}', tolerance
            )
        start, end = self._line_ends(edge_id, edge)
        return self.line_piece(edge['on'], start, end)

    def loop_in_space(self, loop: Sequence[Mapping[str, Any]], *, spacing: float = LIFT_SPACING) -> Floats:
        """一圈邊界在鞋楦上的 3D 折線：各段照自己的方向接起來，頭尾相接的地方只留一個點。

        回傳的最後一個點不重複第一個點；要算周長時自己把它接回去。
        """
        pieces = []
        for segment in loop:
            points = self.in_space(segment['edge'], spacing=spacing)
            pieces.append(points if segment['dir'] == 1 else points[::-1])
        if not pieces:
            return np.empty((0, 3), dtype=np.float64)
        return np.vstack([piece[:-1] for piece in pieces])

    # ── 超出地圖的地方 ──

    def off_chart(self, *, spacing: float = LIFT_SPACING, tolerance: float = ON_CHART) -> list[OffChart]:
        """設計檔裡哪些點、哪些線超出地圖：照檔案裡的順序，先點後線。沒有就是空清單。

        匯入的設計圖常有畫到楦底線外面或統口上面的線。製成段在動手之前用這個把每一處列出來，
        而不是做到一半才丟出第一個錯誤。只看地圖上的點（含往裡偏的）與地圖上的線；掛在基準線上的一定在鞋楦上。
        """
        found: list[OffChart] = []
        for point_id, point in self.shoe['points'].items():
            if 'at' in point:
                chart = point['on']
            elif 'inset' in point:
                chart = point['inset']['toward']
            else:
                continue
            uv = self.on_chart(point_id, chart)[None, :]
            found += self._off(uv, chart, f'points.{point_id}', tolerance)
        for edge_id, edge in self.shoe['edges'].items():
            if 'h1' in edge:
                uv = refine(self.on_map(edge_id), spacing)
                found += self._off(uv, edge['on'], f'edges.{edge_id}', tolerance)
        return found

    def _off(self, uv: Floats, chart: str, at: str, tolerance: float) -> list[OffChart]:
        distance = self.lookup[chart].locate(uv).distance
        worst = int(np.argmax(distance))
        if distance[worst] <= tolerance:
            return []
        where = (float(uv[worst, 0]), float(uv[worst, 1]))
        return [OffChart(at, chart, float(distance[worst]), where)]
