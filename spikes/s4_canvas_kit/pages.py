"""驗證四的材料包要印的圖：兩張楦面地圖、兩張側面圖、一張示範頁。

四張圖畫的是同一組東西（格線、基準線、基準點、中線上的刻度），差別只在「地圖上的一個位置畫在紙上的哪裡」：
地圖就畫在地圖座標上；側面圖先把那個位置換到鞋楦上，再從側面看。所以側面圖上的淡格線，
就是地圖那些格線搬到鞋楦上的樣子。紙本做不出「即時預覽」，這是最接近的替代。

內側的兩張都照「站在內側看過去」的方向畫，鞋頭朝左。鞋楦套件裡內側的地圖是翻過來存的（鞋頭朝 +x，
和外側同一個方向）；印出來時翻回去，地圖才和它的側面圖對得上。框上標的仍然是檔案裡的座標。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import shapely

from spikes.common.charts import LastCharts, line_in_chart, line_point, load, refine
from spikes.common.design import LastSpace
from spikes.common.mesh import Floats, boundary_loops, triangle_areas
from spikes.common.parts import loop_regions
from spikes.common.print_pages import GREY, INK, PALE, Box, Canvas, Page, Tile, tiles, wrap

HERE = Path(__file__).parent
ROOT = HERE.parent.parent
LAST = ROOT / 'data' / 'lasts' / 'demo-c'
SHOE = ROOT / 'spikes' / 's10_realism' / 'runner.shoe.json'

SIDES = ('lateral', 'medial')
SIDE_NAMES = {'lateral': '外側', 'medial': '內側'}
KIND_NAMES = {'chart': '楦面地圖', 'side': '側面圖'}
FEATHER = {'lateral': 'feather-lateral', 'medial': 'feather-medial'}
TOP = {'lateral': 'top-lateral', 'medial': 'top-medial'}
GRID_MM = 10  # 每 10 mm 一條淡格線
BOLD_MM = 50  # 每 50 mm 一條加深、標數字
MID = '#8d9096'
LANDMARKS = {  # 基準點：名稱、標在外形的外面還是裡面。在中線上的標在裡面，免得和刻度的數字疊在一起
    'toe': ('鞋頭點', 'out'),
    'heel': ('後跟點', 'out'),
    'top-front': ('統口前端', 'out'),
    'top-back': ('統口後端', 'out'),
    'ball-lateral': ('掌圍點', 'in'),
    'ball-medial': ('掌圍點', 'in'),
    'vamp': ('口門點', 'in'),
    'counter': ('後跟上緣', 'in'),
}
# 示範頁上色的三片，就是請顧問畫的三條分界線。用設計檔裡的零件代號找
HIGHLIGHT = {
    'part_bumper': ('#c8442b', '鞋頭片'),
    'part_eyestay': ('#1f6fa8', '鞋眼片'),
    'part_counter': ('#2e8a57', '後跟片'),
}
NOTES = {
    'chart': '淡格線每 10 mm 一條，框上的數字是地圖座標（mm）。中線旁的數字是刻度，兩張地圖上同一個數字是同一點。',
    'side': '淡格線是地圖的格線搬到鞋楦上、從側面看的樣子，數字和地圖相同；靠中線的地方是側著看的，會擠在一起。',
}
ABOUT_LAST = '示範鞋楦 C（慢跑鞋型，歐碼 42 右腳）是程式算的外形，只供流程示範；基準點的位置是暫定的。'


@dataclass(frozen=True)
class Last:
    vertices: Floats
    triangles: Any
    charts: LastCharts
    space: LastSpace


def load_last(folder: Path = LAST) -> Last:
    vertices, triangles, charts = load(folder)
    return Last(vertices, triangles, charts, LastSpace(charts))


def _unit(vector: Any) -> Floats:
    vector = np.asarray(vector, dtype=float)
    return np.asarray(vector / max(float(np.linalg.norm(vector)), 1e-12))


class Drawing:
    """一張 1:1 的圖：某個半面的地圖，或某一側的側面圖。"""

    def __init__(self, last: Last, kind: str, side: str) -> None:
        self.last = last
        self.kind = kind
        self.side = side
        self.sign = 1.0 if side == 'lateral' else -1.0  # 內側照從內側看的方向畫，左右翻過來
        self.chart = last.charts.charts[side]
        self.lookup = last.space.lookup[side]
        self.ring = self.chart.uv[boundary_loops(self.chart.triangles)[0]]  # 地圖的外形（地圖座標）
        low, high = self.ring.min(axis=0), self.ring.max(axis=0)
        # 地圖座標的框：往外取到整十
        self.frame_uv: Box = (
            float(np.floor(low[0] / GRID_MM) * GRID_MM),
            float(np.floor(low[1] / GRID_MM) * GRID_MM),
            float(np.ceil(high[0] / GRID_MM) * GRID_MM),
            float(np.ceil(high[1] / GRID_MM) * GRID_MM),
        )
        self.lines = {  # 這張圖上的四條邊：名稱、在地圖上的位置、每個點的比例 t
            name: (label, self._line_uv(name), last.charts.lines[name].t)
            for name, label in (
                (FEATHER[side], f'{SIDE_NAMES[side]}楦底線'),
                ('front-center', '前中線'),
                ('back-center', '後中線'),
                (TOP[side], '統口邊'),
            )
        }
        self.outline = self.place(self.ring)
        self.center = self.outline.mean(axis=0)
        if kind == 'side':
            self.silhouette = self._silhouette()
            low, high = self.silhouette.min(axis=0), self.silhouette.max(axis=0)
            self.extent: Box = (low[0] - 24.0, low[1] - 16.0, high[0] + 24.0, high[1] + 18.0)
        else:
            u0, v0, u1, v1 = self.frame_uv
            corners = self.place(np.array([[u0, v0], [u1, v1]]))
            low, high = corners.min(axis=0), corners.max(axis=0)
            self.extent = (low[0] - 11.0, low[1] - 14.0, high[0] + 11.0, high[1] + 14.0)

    @property
    def title(self) -> str:
        return f'{SIDE_NAMES[self.side]}{KIND_NAMES[self.kind]}'

    def _line_uv(self, name: str) -> Floats:
        return line_in_chart(self.chart, self.last.charts.lines[name], self.chart.uv)

    def place(self, uv: Any) -> Floats:
        """地圖上的位置畫在這張圖的哪裡。"""
        uv = np.asarray(uv, dtype=float)
        if self.kind == 'chart':
            return np.asarray(uv * np.array([self.sign, 1.0]))
        points = self.lookup.to_3d_many(uv)
        return np.stack([self.sign * points[:, 0], points[:, 2]], axis=1)

    def _silhouette(self) -> Floats:
        """整支鞋楦（含楦底）從側面看的輪廓。"""
        flat = self.last.vertices[:, [0, 2]] * np.array([self.sign, 1.0])
        corners = flat[self.last.triangles]
        keep = np.abs(triangle_areas(flat, self.last.triangles)) > 1e-9
        shape = shapely.union_all(shapely.polygons(corners[keep]))
        if shape.geom_type != 'Polygon':
            shape = max(shape.geoms, key=lambda piece: piece.area)
        return np.array(shape.exterior.coords)[:-1]

    # ── 格線 ──

    def grid(self) -> list[tuple[str, int, Floats]]:
        """地圖外形裡面的格線：方向（x 或 y）、座標值、在地圖上的兩個端點。"""
        region = shapely.Polygon(self.ring)
        u0, v0, u1, v1 = self.frame_uv
        found: list[tuple[str, int, Floats]] = []
        for axis, start, stop in (('x', u0, u1), ('y', v0, v1)):
            for value in range(int(start), int(stop) + 1, GRID_MM):
                ruler = (
                    shapely.LineString([(value, v0 - 5), (value, v1 + 5)])
                    if axis == 'x'
                    else shapely.LineString([(u0 - 5, value), (u1 + 5, value)])
                )
                crossing = region.intersection(ruler)
                pieces = crossing.geoms if hasattr(crossing, 'geoms') else [crossing]
                for piece in pieces:
                    if piece.geom_type == 'LineString' and piece.length > 0.05:
                        found.append((axis, value, np.array(piece.coords)))
        return found

    def _draw_grid(self, canvas: Canvas, *, numbers: bool, size: float) -> None:
        pale, bold = [], []
        for axis, value, ends in self.grid():
            path = self.place(refine(ends, 1.0)) if self.kind == 'side' else self.place(ends)
            (bold if value % BOLD_MM == 0 else pale).append(path)
            if numbers and self.kind == 'side' and value % BOLD_MM == 0:
                # 側面圖上沒有框，數字寫在格線上：x 的線靠楦底線三分之一的地方，y 的線靠中間
                along = refine(ends, 1.0)
                order = np.argsort(along[:, 1] if axis == 'x' else along[:, 0])
                at = path[order[int(len(order) * (0.33 if axis == 'x' else 0.45))]]
                canvas.text(
                    float(at[0]),
                    float(at[1]),
                    f'{axis} {value}',
                    size=size,
                    color=GREY,
                    ha='center',
                    va='center',
                    backing=True,
                    z=1.6,
                )
        canvas.segments(pale, width=0.1, color=PALE, z=1)
        canvas.segments(bold, width=0.16, color=MID, z=1.2)

    def _draw_frame(self, canvas: Canvas, *, size: float) -> None:
        """地圖外面的框：每 10 mm 一個小刻度，每 50 mm 標地圖座標。"""
        u0, v0, u1, v1 = self.frame_uv
        corners = np.array([[u0, v0], [u1, v0], [u1, v1], [u0, v1]])
        canvas.line(self.place(corners), width=0.15, color=MID, closed=True, z=1.5)
        ticks = []
        for value in range(int(u0), int(u1) + 1, GRID_MM):
            length = 2.0 if value % BOLD_MM == 0 else 1.0
            for v, inward, away in ((v0, 1.0, (0.0, -1.0)), (v1, -1.0, (0.0, 1.0))):
                ticks.append(self.place([[value, v], [value, v + inward * length]]))
                if value % BOLD_MM == 0:
                    canvas.label(
                        self.place([[value, v]])[0], away, str(value), distance=1.4, size=size, color=GREY
                    )
        for value in range(int(v0), int(v1) + 1, GRID_MM):
            length = 2.0 if value % BOLD_MM == 0 else 1.0
            for u, inward in ((u0, 1.0), (u1, -1.0)):
                ticks.append(self.place([[u, value], [u + inward * length, value]]))
                if value % BOLD_MM == 0:
                    away = (-inward * self.sign, 0.0)
                    canvas.label(
                        self.place([[u, value]])[0], away, str(value), distance=1.4, size=size, color=GREY
                    )
        canvas.segments(ticks, width=0.15, color=MID, z=1.5)

    # ── 基準線、刻度、基準點 ──

    def _outward(self, path: Floats, index: int) -> Floats:
        """一條邊上某個點，垂直於邊、指向外形外面的方向。"""
        ahead = path[min(index + 1, len(path) - 1)] - path[max(index - 1, 0)]
        normal = _unit([-ahead[1], ahead[0]])
        return normal if (path[index] - self.center) @ normal > 0 else -normal

    def _at(self, name: str, t: float) -> tuple[Floats, Floats]:
        """基準線上比例 t 的位置（圖上的座標）與那裡往外的方向。"""
        _, uv, _ = self.lines[name]
        line = self.last.charts.lines[name]
        at = self.place(line_point(line, t, uv)[None, :])[0]
        before = self.place(line_point(line, max(t - 0.01, 0.0), uv)[None, :])[0]
        after = self.place(line_point(line, min(t + 0.01, 1.0), uv)[None, :])[0]
        normal = _unit([-(after - before)[1], (after - before)[0]])
        return at, normal if (at - self.center) @ normal > 0 else -normal

    def _draw_lines(self, canvas: Canvas, *, small: bool, size: float) -> None:
        if self.kind == 'side':
            canvas.line(self.silhouette, width=0.3, color=INK, closed=True, z=2)
        for name, (label, uv, _) in self.lines.items():
            canvas.line(self.place(uv), width=0.45, z=4)
            center_line = name in ('front-center', 'back-center')
            if center_line:
                ticks = []
                for step in range(1, 10):
                    at, away = self._at(name, step / 10)
                    ticks.append([at, at + away * 1.8 / canvas.scale])
                    if step % 2 == 0 or not small:  # 縮小版的刻度擠，只標偶數
                        canvas.label(at, away, str(step * 10), distance=2.3, size=size - 1.0)
                canvas.segments(ticks, width=0.25, color=INK, z=4)
            # 後中線短，名稱寫在中間，避開下面三分之一那裡的格線數字
            t: float | None = {'front-center': 0.3, 'back-center': 0.5}.get(name, 0.55)
            if not small:
                t = self._name_at(canvas, name, t)
            if t is None:
                continue
            at, away = self._at(name, t)
            if center_line and not small:
                # 中線的外面有刻度的數字，名稱寫在裡面；縮小版裡面要畫設計的線，名稱寫到數字的外面
                canvas.label(at, -away, label, distance=3.0, size=size + 1.0, backing=True)
            else:
                canvas.label(at, away, label, distance=6.5 if center_line else 3.0, size=size + 1.0)

    def _name_at(self, canvas: Canvas, name: str, preferred: float) -> float | None:
        """一條邊的名稱寫在哪裡（比例 t）。

        分頁的時候每一頁各寫一次，挑離這一頁左右兩邊都夠遠的位置，名稱才不會被頁面的邊切掉；
        這條邊沒有經過這一頁就不寫。
        """
        window = canvas.visible()
        if window is None:
            return preferred
        room = 22.0 / canvas.scale
        choices = [t / 40 for t in range(2, 39)]
        inside = [t for t in choices if window[0] + room < self._at(name, t)[0][0] < window[2] - room]
        return min(inside, key=lambda t: abs(t - preferred)) if inside else None

    def _draw_landmarks(self, canvas: Canvas, *, small: bool, size: float) -> None:
        local = {int(vertex): index for index, vertex in enumerate(self.chart.vertices)}
        for key, (label, where) in LANDMARKS.items():
            vertex = self.last.charts.landmarks.get(key)
            if vertex not in local:
                continue
            at = self.place(self.chart.uv[local[vertex]][None, :])[0]
            away = _unit(at - self.center) * (1.0 if where == 'out' else -1.0)
            canvas.dot(float(at[0]), float(at[1]), radius=0.6 if small else 0.9, z=5.5)
            if where == 'out' or not small:  # 縮小版裡面要畫設計的線，寫在裡面的名稱省掉
                canvas.label(at, away, label, distance=2.8, size=size, backing=where == 'in')

    def draw(self, canvas: Canvas, *, small: bool = False) -> None:
        """畫出這張圖。`small` 是示範頁用的縮小版：字小一點，不標格線的數字。"""
        size = 5.0 if small else 6.5
        self._draw_grid(canvas, numbers=not small, size=size - 0.5)
        if self.kind == 'chart' and not small:
            self._draw_frame(canvas, size=size)
        self._draw_lines(canvas, small=small, size=size)
        self._draw_landmarks(canvas, small=small, size=size)

    # ── 示範：把一份設計檔的線畫上去 ──

    def draw_design(self, canvas: Canvas, shoe: dict[str, Any]) -> list[str]:
        """設計檔裡落在這個半面的線，以及上色的三片。回傳這張圖上標了哪幾片。"""
        space = self.last.space
        here = {self.side, 'front-center', 'back-center', FEATHER[self.side]}

        def path(edge_id: str) -> Floats:
            return self.place(refine(space.on_map(shoe, edge_id, self.side), 1.0))

        canvas.segments(
            [path(edge_id) for edge_id, edge in shoe['edges'].items() if edge['on'] in here],
            width=0.18,
            color=INK,
            z=4.5,
        )
        shown = []
        for part_id, (color, name) in HIGHLIGHT.items():
            part = shoe['parts'][part_id]
            region = loop_regions(space, shoe, part['boundary']).get(self.side)
            if region is None:
                continue
            closed = np.vstack([region, region[:1]])
            canvas.fill(self.place(refine(closed, 1.0)), color=color, alpha=0.22, z=2.5)
            for segment in part['boundary']:
                if shoe['edges'][segment['edge']]['on'] in here:
                    canvas.line(path(segment['edge']), width=0.5, color=color, z=5)
            shown.append(name)
        return shown


def drawings(last: Last) -> list[Drawing]:
    """材料包的四張 1:1 的圖，照印的順序。"""
    return [Drawing(last, kind, side) for kind in ('chart', 'side') for side in SIDES]


@dataclass(frozen=True)
class Placed:
    """一張圖在某一頁上的一段，給自我檢查用。"""

    title: str
    tile: Tile
    extent: Box
    area: Box


def one_to_one_pages(paper: str, last: Last, total: int, first: int = 1) -> tuple[list[Page], list[Placed]]:
    """四張 1:1 的圖，一頁放不下的切成左右幾頁。`total` 是整份 PDF 的頁數，印在頁首。"""
    pages: list[Page] = []
    placed: list[Placed] = []
    for drawing in drawings(last):
        area = Page(paper).area
        for tile in tiles(drawing.extent, area):
            page = Page(paper)
            part = '' if tile.count == 1 else f'　第 {tile.index + 1}／{tile.count} 張（由左到右接起來）'
            number = first + len(pages)
            page.header(f'{drawing.title}　1:1{part}', f'{paper} 版　第 {number}／{total} 頁')
            page.calibration([NOTES[drawing.kind], ABOUT_LAST])
            canvas = page.place(tile)
            drawing.draw(canvas)
            page.seam(canvas, tile)
            pages.append(page)
            placed.append(Placed(drawing.title, tile, drawing.extent, area))
    return pages, placed


def page_count(paper: str, last: Last) -> int:
    area = Page(paper).area
    return sum(len(tiles(drawing.extent, area)) for drawing in drawings(last)) + 1


def demo_page(
    paper: str, last: Last, shoe: dict[str, Any], number: int, total: int
) -> tuple[Page, dict[str, Any]]:
    """示範頁：一份現成的設計畫在兩張地圖上，下面是同一組線在側面圖上的樣子。縮小到一頁放得下。"""
    page = Page(paper)
    x0, y0, x1, y1 = page.area
    gap_x, gap_y, caption, notes_room = 6.0, 4.0, 5.0, 25.0
    pad_x, pad_y = 13.5, 7.0  # 外形四周留給名稱的空間（印在紙上的公釐）
    columns = {side: (Drawing(last, 'chart', side), Drawing(last, 'side', side)) for side in SIDES}

    def shape(drawing: Drawing) -> Box:
        ring = drawing.silhouette if drawing.kind == 'side' else drawing.outline
        low, high = ring.min(axis=0), ring.max(axis=0)
        return (float(low[0]), float(low[1]), float(high[0]), float(high[1]))

    column_width = (x1 - x0 - gap_x) / 2
    widest = max(shape(d)[2] - shape(d)[0] for pair in columns.values() for d in pair)
    heights = [max(shape(pair[row])[3] - shape(pair[row])[1] for pair in columns.values()) for row in (0, 1)]
    scale = min(
        (column_width - 2 * pad_x) / widest,
        (y1 - y0 - notes_room - gap_y - 2 * caption - 4 * pad_y) / sum(heights),
    )
    scale = float(np.floor(scale * 20) / 20)  # 取到 5% 的整數倍，頁面上好寫
    page.header(
        f'示範頁：一雙現成的慢跑鞋設計，畫在地圖上與側面圖上　縮成 {scale:.0%}，不是 1:1',
        f'{paper} 版　第 {number}／{total} 頁',
    )
    page.calibration(
        [
            f'這一頁的圖縮成 {scale:.0%}，只用來看地圖和側面圖怎麼對應，不要拿來量尺寸；兩把校正尺仍然是實際的 100 mm。',
            ABOUT_LAST,
        ]
    )
    top = y1
    shown: dict[str, list[str]] = {}
    for row in (0, 1):
        height = heights[row] * scale + 2 * pad_y
        for column, side in enumerate(SIDES):
            drawing = columns[side][row]
            sx0, sy0, sx1, _ = shape(drawing)
            left = x0 + column * (column_width + gap_x)
            bottom = top - caption - height
            origin = (
                left + (column_width - (sx1 - sx0) * scale) / 2 - sx0 * scale,
                bottom + pad_y - sy0 * scale,
            )
            page.canvas.text(left, top - 3.6, f'{drawing.title}（縮成 {scale:.0%}）', size=8)
            canvas = Canvas(
                page, origin=origin, scale=scale, window=(left, bottom, left + column_width, top - caption)
            )
            drawing.draw(canvas, small=True)
            shown[drawing.title] = drawing.draw_design(canvas, shoe)
        top -= caption + height + gap_y
    y = top - 3.2
    x = x0
    page.canvas.text(x, y, '顏色：', size=8)
    x += 10.0
    for color, name in HIGHLIGHT.values():
        page.canvas.fill(
            [(x, y - 0.4), (x + 5.0, y - 0.4), (x + 5.0, y + 2.6), (x, y + 2.6)], color=color, alpha=0.22
        )
        page.canvas.line(
            [(x, y - 0.4), (x + 5.0, y - 0.4), (x + 5.0, y + 2.6), (x, y + 2.6)], color=color, closed=True
        )
        page.canvas.text(x + 6.2, y, f'{name}的分界線', size=8)
        x += 34.0
    page.canvas.line([(x, y + 1.1), (x + 5.0, y + 1.1)], width=0.18)
    page.canvas.text(x + 6.2, y, '這雙鞋其餘的線', size=8)
    lines = [
        '怎麼看：上排是地圖，下排是同一側的側面圖，同一個顏色是同一片零件。'
        '線畫到前中線或後中線，就到另一張地圖從同一個刻度接著畫：例如鞋頭片的線，在兩張地圖上都停在前中線的同一個刻度。',
        '這只是示範，請畫您自己的設計，位置不必照它。靠近中線的地方，側面圖是側著看的，地圖上畫得開的線在那裡會擠在一起。',
    ]
    y -= 1.0
    for line in lines:
        for row_text in wrap(line, 8.0, x1 - x0):
            y -= 4.1
            page.canvas.text(x0, y, row_text, size=8)
    return page, {
        'scale': float(scale),
        'parts_shown': shown,
        'text_bottom': float(y),
        'area_bottom': float(y0),
    }
