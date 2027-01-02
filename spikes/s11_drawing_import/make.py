"""技術驗證十一：產生有標準答案的測試圖與範本檔。

從驗證十的慢跑鞋設計檔與慢跑鞋型的示範鞋楦，畫出仿向量繪圖軟體轉存的 SVG：
每個視圖一個圖層、每個零件一個封閉的貝茲路徑、車線是虛線、鞋眼是小圓。
每條線在楦面上的正確位置就是設計檔裡的那條線，所以匯入回來可以對答案。

這一支刻意用 Python 寫、不共用匯入那一邊（TypeScript）的程式：
投影、貝茲擬合、圖層命名的編碼都各寫一次，量到的誤差才不是同一段程式自己對自己。

執行：uv run --no-sync python -m spikes.s11_drawing_import.make
產出：out/drawings/*.svg（四個變體與彎曲量不同的幾張舊圖）、out/drawings/on-template.outline.json（第二種來源）、
      out/truth.json（標準答案）、template.svg（要交給設計師的範本雛形）
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import shapely

from shoemaker.shoe import read_shoe
from shoemaker.shoe.check import line_parameter
from spikes.common.charts import load, refine
from spikes.common.design import LastSpace
from spikes.common.mesh import Floats
from spikes.common.parts import (
    _along_line,
    _loop_point,
    _oriented,
    _segment_side,
    _shared_center_line,
    loop_regions,
)
from spikes.common.plot import VIEWS
from spikes.s10_realism.assemble import last_folder, polygons, rings, runs

HERE = Path(__file__).parent
ROOT = HERE.parent.parent
OUT = HERE / 'out'
SHOE_FILE = ROOT / 'spikes' / 's10_realism' / 'runner.shoe.json'
EXTRAS_FILE = ROOT / 'spikes' / 's10_realism' / 'runner.extras.json'

POINTS_PER_MM = 72 / 25.4  # 向量繪圖軟體轉存 SVG 時的單位是點（1/72 英寸）
FEATHER = {'lateral': 'feather-lateral', 'medial': 'feather-medial'}
TOP_LINE = {'lateral': 'top-lateral', 'medial': 'top-medial'}
SIDES_OF_VIEW = {
    'lateral': ('lateral',),
    'medial': ('medial',),
    'top': ('lateral', 'medial'),
    'back': ('lateral', 'medial'),
}
FIT_TOLERANCE = 0.02  # 側面圖的貝茲離真正的投影最多差這麼多（公釐）
RING_TOLERANCE = 0.05  # 俯視、後視與挖掉之後的色塊：邊界是從多邊形擬合回來的，放寬一點
FACING = 0.12  # 俯視與後視只畫朝著觀看者的楦面：法線和視線的夾角餘弦大於這個值
BACK_REACH = 120.0  # 後視只畫後跟往前這麼長的一段（公釐）。更前面的會被後跟擋住，設計師也不會畫
KAPPA = 4 / 3 * (math.sqrt(2) - 1)  # 用四段貝茲畫圓的控制桿長度

# 範本上每個視圖的對位記號：離視圖外框多遠（公釐）。匯入設定裡記同一組數字
MARK_SIDE = 12.0
MARK_BELOW = 38.0
MARK_ABOVE = 10.0

VIEW_NAMES = {
    'zh': {'lateral': '外側', 'medial': '內側', 'top': '俯視', 'back': '後視', 'bottom': '底面'},
    'en': {'lateral': 'Lateral', 'medial': 'Medial', 'top': 'Top', 'back': 'Back', 'bottom': 'Bottom'},
}
ROLE_NAMES = {
    'zh': {
        'template': '範本',
        'marks': '對位記號',
        'sole': '鞋底',
        'upper': '鞋面',
        'stitching': '車線',
        'eyelets': '鞋眼',
    },
    # 英文那一份故意帶一個底線，測圖層名稱的解碼
    'en': {
        'template': 'Template',
        'marks': 'Register marks',
        'sole': 'Sole',
        'upper': 'Upper_parts',
        'stitching': 'Stitch lines',
        'eyelets': 'Eyelets',
    },
}


# ── 幾何 ──────────────────────────────────────────────────────────────────────


def view_axes(view: str) -> tuple[Floats, Floats, Floats]:
    if view == 'bottom':  # 從底下往上看，鞋頭朝右
        right, up = np.array([1.0, 0.0, 0.0]), np.array([0.0, -1.0, 0.0])
    else:
        right, up = (np.array(axis, dtype=float) for axis in VIEWS[view])
    return right, up, np.cross(right, up)


def project(points: Floats, view: str) -> Floats:
    right, up, _ = view_axes(view)
    return np.stack([points @ right, points @ up], axis=-1)


def bezier(cubic: Floats, t: Floats) -> Floats:
    s = 1 - t
    return np.asarray(
        (s**3)[:, None] * cubic[0]
        + (3 * s * s * t)[:, None] * cubic[1]
        + (3 * s * t * t)[:, None] * cubic[2]
        + (t**3)[:, None] * cubic[3]
    )


def straight(start: Floats, end: Floats) -> Floats:
    """直線：控制桿長度是零的曲線（設計檔與繪圖軟體都是這樣記）。"""
    return np.array([start, start, end, end], dtype=float)


def fit_one(points: Floats) -> tuple[Floats, float, int]:
    """用一段三次貝茲貼合一串點，兩端固定。回傳曲線、最大的偏差、偏差最大的那個點。"""
    start, end = points[0], points[-1]
    if len(points) <= 2:
        return straight(start, end), 0.0, 0
    chord = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))])
    if chord[-1] <= 1e-12:
        return straight(start, end), 0.0, 0
    t = chord / chord[-1]
    cubic = straight(start, end)
    for _ in range(6):
        s = 1 - t
        b1, b2 = 3 * s * s * t, 3 * s * t * t
        rest = points - (s**3)[:, None] * start - (t**3)[:, None] * end
        a11, a12, a22 = float(b1 @ b1), float(b1 @ b2), float(b2 @ b2)
        determinant = a11 * a22 - a12 * a12
        if abs(determinant) < 1e-14:
            break
        x1, x2 = b1 @ rest, b2 @ rest
        cubic = np.array(
            [start, (a22 * x1 - a12 * x2) / determinant, (a11 * x2 - a12 * x1) / determinant, end]
        )
        # 每個點在曲線上找更近的位置，再貼合一次
        at = bezier(cubic, t)
        first = 3 * (
            (s * s)[:, None] * (cubic[1] - cubic[0])
            + (2 * s * t)[:, None] * (cubic[2] - cubic[1])
            + (t * t)[:, None] * (cubic[3] - cubic[2])
        )
        second = 6 * (
            s[:, None] * (cubic[2] - 2 * cubic[1] + cubic[0])
            + t[:, None] * (cubic[3] - 2 * cubic[2] + cubic[1])
        )
        off = at - points
        slope = np.einsum('ij,ij->i', first, first) + np.einsum('ij,ij->i', off, second)
        step = np.where(np.abs(slope) > 1e-12, np.einsum('ij,ij->i', off, first) / slope, 0.0)
        t = np.maximum.accumulate(np.clip(t - step, 0.0, 1.0))
        t[0], t[-1] = 0.0, 1.0
    error = np.linalg.norm(bezier(cubic, t) - points, axis=1)
    worst = int(np.argmax(error))
    return cubic, float(error[worst]), worst


def fit_cubics(points: Floats, tolerance: float, depth: int = 0) -> list[Floats]:
    """用一段或幾段三次貝茲貼合一串點：一段貼不住就從偏差最大的地方切開。"""
    cubic, error, worst = fit_one(points)
    if error <= tolerance or len(points) <= 5 or depth > 14:
        return [cubic]
    cut = min(max(worst, 2), len(points) - 3)
    return fit_cubics(points[: cut + 1], tolerance, depth + 1) + fit_cubics(
        points[cut:], tolerance, depth + 1
    )


def ring_cubics(ring: Floats, tolerance: float, corner: float = 35.0, reach: float = 0.8) -> list[Floats]:
    """把一圈多邊形變回貝茲路徑：先找出轉角，轉角之間各自貼合。"""
    points = ring[:-1] if np.allclose(ring[0], ring[-1]) else ring
    if len(points) < 3:
        return []
    line = shapely.LineString(np.vstack([points, points[:1]]))
    total = float(line.length)
    along = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))])
    reach = min(reach, total / 8)
    before = shapely.get_coordinates(shapely.line_interpolate_point(line, (along - reach) % total))
    after = shapely.get_coordinates(shapely.line_interpolate_point(line, (along + reach) % total))
    a, b = points - before, after - points
    cosine = np.einsum('ij,ij->i', a, b) / np.maximum(
        np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1), 1e-12
    )
    turn = np.degrees(np.arccos(np.clip(cosine, -1.0, 1.0)))
    corners: list[int] = []
    for index in np.argsort(-turn):
        if turn[index] < corner:
            break
        gap = np.abs(along[corners] - along[index]) if corners else np.array([np.inf])
        if np.all(np.minimum(gap, total - gap) > 2 * reach):
            corners.append(int(index))
    corners.sort()
    if len(corners) < 2:
        first = corners[0] if corners else 0
        opposite = int(np.argmin(np.abs(((along - along[first]) % total) - total / 2)))
        corners = sorted({first, opposite})
    cubics: list[Floats] = []
    for k, start in enumerate(corners):
        end = corners[(k + 1) % len(corners)]
        piece = points[start : end + 1] if end > start else np.vstack([points[start:], points[: end + 1]])
        cubics += fit_cubics(piece, tolerance)
    return cubics


# ── 圖面：圖層與形狀 ──────────────────────────────────────────────────────────


@dataclass
class Shape:
    """一個形狀。座標是畫板上的公釐，y 往下。`kind` 決定寫成 SVG 的哪一種元素。"""

    name: str
    kind: str  # path、circle、ellipse、line、rect、polygon、text
    loops: list[tuple[list[Floats], bool]] = field(default_factory=list)  # path：每一圈的貝茲、是否封閉
    numbers: tuple[float, ...] = ()  # 基本形狀的參數
    points: Floats | None = None  # polygon 的頂點
    text: str = ''
    fill: str | None = None
    stroke: str | None = None
    width: float = 0.0
    dash: tuple[float, ...] = ()
    gradient: bool = False  # 用漸層填色（匯入那一邊不處理，要列在報告裡）


@dataclass
class Layer:
    name: str
    children: list[Layer | Shape] = field(default_factory=list)
    offset: tuple[float, float] | None = None  # 寫成 SVG 時放在群組的 transform 上


def circle_cubics(cx: float, cy: float, rx: float, ry: float, turn: float = 0.0) -> list[Floats]:
    """四段貝茲畫一個橢圓，從最右邊開始、往 y 增加的方向走。匯入那一邊讀 <circle> 時用同一個畫法。"""
    k = KAPPA
    unit = np.array(
        [
            [[1, 0], [1, k], [k, 1], [0, 1]],
            [[0, 1], [-k, 1], [-1, k], [-1, 0]],
            [[-1, 0], [-1, -k], [-k, -1], [0, -1]],
            [[0, -1], [k, -1], [1, -k], [1, 0]],
        ],
        dtype=float,
    )
    cosine, sine = math.cos(turn), math.sin(turn)
    # 畫板的 y 往下：視圖上逆時針轉 turn，在畫板上就是 SVG 的 rotate(−turn)
    rotate = np.array([[cosine, -sine], [sine, cosine]])
    return [(piece * [rx, ry]) @ rotate + [cx, cy] for piece in unit]


def shape_loops(shape: Shape) -> list[tuple[list[Floats], bool]]:
    """每一種形狀都換成貝茲路徑（第二種來源只存這個）。"""
    if shape.kind == 'path':
        return shape.loops
    if shape.kind == 'circle':
        cx, cy, r = shape.numbers
        return [(circle_cubics(cx, cy, r, r), True)]
    if shape.kind == 'ellipse':
        cx, cy, rx, ry, turn = shape.numbers
        return [(circle_cubics(cx, cy, rx, ry, turn), True)]
    if shape.kind == 'line':
        x1, y1, x2, y2 = shape.numbers
        return [([straight(np.array([x1, y1]), np.array([x2, y2]))], False)]
    if shape.kind == 'rect':
        x, y, w, h = shape.numbers
        corners = np.array([[x, y], [x + w, y], [x + w, y + h], [x, y + h]])
        return [([straight(corners[i], corners[(i + 1) % 4]) for i in range(4)], True)]
    if shape.kind == 'polygon':
        assert shape.points is not None
        count = len(shape.points)
        return [([straight(shape.points[i], shape.points[(i + 1) % count]) for i in range(count)], True)]
    return []


# ── 把鞋楦與設計檔擺在一起 ────────────────────────────────────────────────────


class Source:
    """設計檔、鞋楦、每個零件在地圖上的範圍，以及畫圖要用的各種換算。"""

    def __init__(self) -> None:
        # 讀設計檔一律經由 read_shoe：舊版本的檔會先升級，這裡不自己看版本號
        self.shoe = read_shoe(SHOE_FILE)
        self.extras: dict[str, Any] = json.loads(EXTRAS_FILE.read_text(encoding='utf-8'))
        self.folder = last_folder(self.shoe)
        self.vertices, self.triangles, charts = load(self.folder)
        self.space = LastSpace(charts)
        self.charts = charts
        parts = self.shoe['parts']
        self.regions = {
            part_id: loop_regions(self.space, self.shoe, part['boundary']) for part_id, part in parts.items()
        }
        self.shapes = {
            part_id: {side: shapely.Polygon(polygon) for side, polygon in sides.items()}
            for part_id, sides in self.regions.items()
        }
        # 畫的順序：層次低的先畫；同一層照代號。匯入之後的疊合順序要和它一致
        self.order = sorted(parts, key=lambda part_id: (parts[part_id]['layer'], part_id))
        catalog = json.loads((ROOT / 'data' / 'catalog' / 'components.json').read_text(encoding='utf-8'))
        english = {entry['code']: entry['en'] for entry in catalog['components']}
        self.names = {
            'zh': {part_id: part['name'] for part_id, part in parts.items()},
            'en': {part_id: english[part['code']] for part_id, part in parts.items()},
        }
        colorway = next(iter(self.shoe['colorways'].values()))
        self.colors = {part_id: entry['color'] for part_id, entry in colorway['assign'].items()}
        self._facing: dict[tuple[str, str], Any] = {}
        self.boxes = {view: self._box(view) for view in ('lateral', 'medial', 'top', 'back', 'bottom')}

    # ── 視圖 ──

    def _box(self, view: str) -> tuple[Floats, Floats]:
        flat = project(self.vertices, view)
        return flat.min(axis=0), flat.max(axis=0)

    def to_view(self, side: str, uv: Floats, view: str) -> Floats:
        """地圖上的折線在某個視圖上的樣子：先加密、換到 3D，再投影。"""
        return project(self.space.lookup[side].to_3d_many(refine(uv)), view)

    def facing(self, view: str, side: str) -> Any:
        """這張地圖上朝著這個視圖的範圍（地圖座標）。側面圖看得到自己那一側的整個半面，回傳 None。"""
        if view in ('lateral', 'medial'):
            return None
        key = (view, side)
        if key in self._facing:
            return self._facing[key]
        chart = self.charts.charts[side]
        corners = chart.points[chart.triangles]
        normal = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
        normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-12)
        center = corners.mean(axis=1)
        # 地圖上的三角形一律逆時針；換到 3D 之後法線朝外還是朝內，整張地圖是同一個答案
        sign = (
            1.0
            if float(np.einsum('ij,ij->i', normal, center - chart.points.mean(axis=0)).sum()) > 0
            else -1.0
        )
        toward = view_axes(view)[2]
        keep = sign * (normal @ toward) > FACING
        if view == 'back':
            keep &= center[:, 0] < float(self.vertices[:, 0].min()) + BACK_REACH
        area = shapely.union_all(shapely.polygons(chart.uv[chart.triangles[keep]]))
        self._facing[key] = area.buffer(0)
        return self._facing[key]

    def outline(self, view: str) -> Any:
        """整支鞋楦在這個視圖上的輪廓。"""
        corners = project(self.vertices, view)[self.triangles]
        a, b = corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]
        area = np.abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0])
        return shapely.union_all(shapely.polygons(corners[area > 1e-9])).buffer(0)

    # ── 零件 ──

    def side_pieces(self, part_id: str) -> dict[str, list[tuple[str, Floats]]]:
        """零件的邊界在每張地圖上是哪幾段：設計的線（edge），或跨過中線時沿著中線補上的那一段（center）。

        和 `spikes/common/parts.py` 的 `loop_regions` 同一個走法，差別是每一段分開留著，
        畫出來的路徑才會在設計的節點上有節點。
        """
        shoe, space = self.shoe, self.space
        loop = shoe['parts'][part_id]['boundary']
        sides = [_segment_side(shoe, segment) for segment in loop]
        for index in range(len(loop)):
            if sides[index] is None:
                back = index
                while sides[back] is None:
                    back = (back - 1) % len(loop)
                sides[index] = sides[back]
        starts = [i for i in range(len(loop)) if sides[i] != sides[i - 1]]
        found: dict[str, list[tuple[str, Floats]]] = {}
        if not starts:
            side = sides[0]
            assert side is not None
            found[side] = [
                ('edge', _oriented(space.on_map(shoe, segment['edge'], side), segment['dir']))
                for segment in loop
            ]
            return found
        for run, start in enumerate(starts):
            end = starts[(run + 1) % len(starts)]
            indices = []
            index = start
            while index != end:
                indices.append(index)
                index = (index + 1) % len(loop)
            side = sides[start]
            assert side is not None
            pieces = [
                ('edge', _oriented(space.on_map(shoe, loop[i]['edge'], side), loop[i]['dir']))
                for i in indices
            ]
            first = _loop_point(shoe, loop[indices[0]], 'from')
            last = _loop_point(shoe, loop[indices[-1]], 'to')
            line = _shared_center_line(first, last)
            closing = _along_line(space, line, side, line_parameter(last, line), line_parameter(first, line))
            pieces.append(('center', closing))
            found[side] = pieces
        return found

    def side_path(self, part_id: str, view: str) -> list[Floats] | None:
        """零件在自己那一側的側面圖上的路徑：每一段設計的線各自貼合，節點留在設計的節點上。"""
        pieces = self.side_pieces(part_id).get(view)
        if pieces is None:
            return None
        cubics: list[Floats] = []
        for _, uv in pieces:
            flat = self.to_view(view, uv, view)
            if len(flat) >= 2 and float(np.linalg.norm(np.diff(flat, axis=0), axis=1).sum()) > 1e-6:
                cubics += fit_cubics(flat, FIT_TOLERANCE)
        return cubics

    def view_polygon(self, part_id: str, view: str) -> Any:
        """零件在某個視圖上看得到的範圍（視圖座標的多邊形）。"""
        found = []
        for side in SIDES_OF_VIEW[view]:
            shape = self.shapes[part_id].get(side)
            if shape is None:
                continue
            facing = self.facing(view, side)
            for polygon in polygons(shape if facing is None else shape.intersection(facing)):
                if polygon.area < 0.5:
                    continue
                shell = self.to_view(side, np.asarray(polygon.exterior.coords), view)
                holes = [self.to_view(side, np.asarray(ring.coords), view) for ring in polygon.interiors]
                flat = shapely.Polygon(shell, holes).buffer(0)
                if not flat.is_empty:
                    found.append(flat)
        if not found:
            return shapely.Polygon()
        if len(found) == 1:
            return found[0]
        # 兩個半面在中線上接起來：各往外長一點點再縮回來，中間才不會留一條縫
        return shapely.union_all([piece.buffer(0.03) for piece in found]).buffer(-0.03)

    # ── 車線與鞋眼 ──

    def true_boundary(self, part_id: str) -> dict[str, Any]:
        """零件真正的邊，在每張地圖上各是哪幾條線（跨過中線時補上的那一段不算）。和驗證十同一個定義。"""
        return {
            side: shapely.MultiLineString([uv for kind, uv in pieces if kind == 'edge' and len(uv) > 1])
            for side, pieces in self.side_pieces(part_id).items()
        }

    def stitch_runs(self, part_id: str) -> list[tuple[str, int, dict[str, Any], Floats]]:
        """這個零件上每一道沿著邊走的線，在地圖上是哪幾段：（哪一側、第幾道、設定、地圖上的折線）。

        規則照驗證十的 `assemble.py`：沿著零件的邊往裡面退 inset；被上面的零件蓋住的、貼著楦底線的不做；
        row 有 edges 的話只做靠近那幾條邊的那一段。
        """
        parts = self.shoe['parts']
        part = parts[part_id]
        rows = self.extras['stitching']['rows'].get(part_id, [])
        thread = self.extras['stitching']['thread']
        above = [other for other, data in parts.items() if data['layer'] > part['layer']]
        outline = self.true_boundary(part_id)
        found = []
        for side in self.regions[part_id]:
            region = self.shapes[part_id][side]
            feather = shapely.LineString(self.space.line_uv[(FEATHER[side], side)])
            hidden = shapely.union_all(
                [self.shapes[o][side].buffer(0.3) for o in above if side in self.shapes[o]]
            )
            for number, row in enumerate(rows):
                inset = row['inset']
                only = None
                if row.get('edges'):
                    lines = [
                        shapely.LineString(self.space.on_map(self.shoe, name, side))
                        for name in row['edges']
                        if self.shoe['edges'][name]['on'] == side
                    ]
                    if not lines:
                        continue
                    only = shapely.union_all(lines)
                for ring in rings(region.buffer(-inset)):
                    line = shapely.LineString(ring)
                    spots = np.arange(0.0, line.length, 0.25)
                    uv = shapely.get_coordinates(shapely.line_interpolate_point(line, spots))
                    dots = shapely.points(uv)
                    keep = (
                        (shapely.distance(dots, outline[side]) < inset + 0.25)
                        & (shapely.distance(dots, feather) > 5.0)
                        & ~shapely.contains(hidden, dots)
                    )
                    if only is not None:
                        keep &= shapely.distance(dots, only) < inset + 0.3
                    for run in runs(keep):
                        if len(run) * 0.25 >= thread['length'] * 2:
                            found.append((side, number, row, uv[run]))
        return found

    def eyelets(self) -> dict[str, Floats]:
        """鞋眼在每張地圖上的位置。算法照驗證十：沿著鞋眼片的內緣照比例取點，再往外緣退 inset。"""
        spec = self.extras['eyelets']
        found = {}
        for side, tag in (('lateral', 'l'), ('medial', 'm')):
            gap = np.vstack(
                [
                    self.space.on_map(self.shoe, f'e_gap{tag}{k}', side)[(1 if k > 1 else 0) :]
                    for k in (1, 2, 3)
                ]
            )
            stay = shapely.LineString(
                np.vstack([self.space.on_map(self.shoe, f'e_stay{tag}{k}', side) for k in (1, 2, 3)])
            )
            line = shapely.LineString(gap)
            spots = []
            for fraction in spec['along']:
                at = np.array(line.interpolate(fraction, normalized=True).coords[0])
                toward = np.array(stay.interpolate(stay.project(shapely.Point(at))).coords[0]) - at
                spots.append(at + toward / np.linalg.norm(toward) * spec['inset'])
            found[side] = np.array(spots)[::-1]
        return found


# ── 把一個視圖畫成形狀 ────────────────────────────────────────────────────────


@dataclass
class Placement:
    """視圖在畫板上怎麼擺：視圖座標（公釐，y 往上）→ 畫板座標（公釐，y 往下）。"""

    view: str
    low: Floats
    high: Floats
    origin: tuple[float, float]  # 視圖外框的左上角在畫板上的位置
    distort: Distortion | None = None

    def __call__(self, flat: Floats) -> Floats:
        flat = np.atleast_2d(np.asarray(flat, dtype=float))
        if self.distort is not None:
            flat = self.distort(flat, self.low, self.high)
        return np.stack(
            [self.origin[0] + flat[:, 0] - self.low[0], self.origin[1] + self.high[1] - flat[:, 1]], axis=1
        )


@dataclass
class Distortion:
    """模擬設計師照自己的比例畫：旋轉、兩個方向不同的縮放，再加一個平滑的彎曲。"""

    turn: float  # 度
    scale: tuple[float, float]
    bend: float  # 彎曲的幅度（公釐）
    phase: float

    def __call__(self, flat: Floats, low: Floats, high: Floats) -> Floats:
        center = (low + high) / 2
        size = high - low
        u = (flat[:, 0] - center[0]) / size[0]
        v = (flat[:, 1] - center[1]) / size[1]
        bend = self.bend * np.stack(
            [
                np.sin(2 * np.pi * (0.8 * u + 0.15 + self.phase)) * np.cos(np.pi * 0.9 * v),
                np.sin(2 * np.pi * (1.1 * u - 0.2 + self.phase)) * (0.6 + 0.4 * np.cos(np.pi * v)),
            ],
            axis=1,
        )
        local = (flat - center + bend) * np.array(self.scale)
        angle = math.radians(self.turn)
        rotate = np.array([[math.cos(angle), math.sin(angle)], [-math.sin(angle), math.cos(angle)]])
        return np.asarray(local @ rotate + center)


def warp_cubics(cubics: list[Floats], place: Placement) -> list[Floats]:
    """把視圖座標的貝茲搬到畫板上。有彎曲的話不能只搬控制點：每一段取樣、搬過去、再貼合一次。"""
    if place.distort is None:
        return [place(cubic) for cubic in cubics]
    t = np.linspace(0.0, 1.0, 25)
    moved = []
    for cubic in cubics:
        if np.allclose(cubic[0], cubic[1]) and np.allclose(cubic[2], cubic[3]):
            length = float(np.linalg.norm(cubic[3] - cubic[0]))
            steps = np.linspace(0.0, 1.0, max(2, int(length / 2.0) + 1))
            line = place(cubic[0] + (cubic[3] - cubic[0]) * steps[:, None])
            moved += fit_cubics(line, FIT_TOLERANCE)
            continue
        moved.append(fit_one(place(bezier(cubic, t)))[0])
    return moved


def parts_in_view(
    source: Source, view: str, carve: bool
) -> list[tuple[str, list[tuple[list[Floats], bool]]]]:
    """這個視圖上每個零件的路徑（視圖座標），由下往上。`carve`：被上面的零件蓋住的部分挖掉。"""
    side_view = view in ('lateral', 'medial')
    flats: dict[str, Any] = {}
    for part_id in source.order:
        flat = source.view_polygon(part_id, view)
        if not flat.is_empty and flat.area >= 2.0:
            flats[part_id] = flat
    drawn = []
    names = list(flats)
    for index, part_id in enumerate(names):
        whole = flats[part_id]
        shown = whole
        if carve:
            above = shapely.union_all([flats[other] for other in names[index + 1 :]])
            shown = whole.difference(above.buffer(0.01)) if not above.is_empty else whole
        pieces = [piece for piece in polygons(shown) if piece.area >= 2.0]
        if not pieces:
            continue
        untouched = abs(shown.area - whole.area) < 1e-6 * max(whole.area, 1.0)
        if side_view and untouched:
            cubics = source.side_path(part_id, view)
            assert cubics is not None
            drawn.append((part_id, [(cubics, True)]))
            continue
        # 俯視、後視與被挖過的色塊：每一塊是一個路徑，洞是同一個路徑裡的另一圈（複合路徑）
        for piece in pieces:
            piece = piece.simplify(0.01)
            loops = [(ring_cubics(np.asarray(piece.exterior.coords), RING_TOLERANCE), True)]
            loops += [
                (ring_cubics(np.asarray(ring.coords), RING_TOLERANCE), True)
                for ring in piece.interiors
                if shapely.Polygon(ring).area >= 1.0
            ]
            drawn.append((part_id, [loop for loop in loops if loop[0]]))
    return drawn


def sole_side(source: Source, view: str) -> Floats:
    """側面圖上的鞋底色塊：自己設計的通用外形，只是示意。上緣藏在鞋面底下。"""
    line = source.charts.lines[FEATHER[view]]
    x, z = line.points[:, 0], line.points[:, 2]
    order = np.argsort(x)
    x, z = x[order], z[order]
    stations = np.linspace(x[0] - 5.0, x[-1] + 4.0, 80)
    top = np.interp(stations, x, z) + 5.0
    along = (stations - stations[0]) / (stations[-1] - stations[0])
    thick = 34.0 - 10.0 * along
    rocker = (
        14.0 * np.clip((along - 0.72) / 0.28, 0, 1) ** 2 + 6.0 * np.clip((0.12 - along) / 0.12, 0, 1) ** 2
    )
    bottom = np.interp(stations, x, z) - thick + rocker
    ring = np.vstack([np.stack([stations, top], axis=1), np.stack([stations, bottom], axis=1)[::-1]])
    flat = shapely.Polygon(ring).buffer(3.0).buffer(-3.0)
    points = np.asarray(flat.exterior.coords)
    if view == 'medial':
        points = points * [-1.0, 1.0]
    return points


def build_view(
    source: Source,
    view: str,
    place: Placement,
    language: str,
    *,
    carve: bool = False,
    template: bool = False,
    crude_sole: bool = False,
    oval_eyelets: bool = False,
) -> tuple[Layer, dict[str, Any]]:
    """一個視圖的圖層：範本（可有可無）、鞋底、鞋面、車線、鞋眼。"""
    role = ROLE_NAMES[language]
    layer = Layer(VIEW_NAMES[language][view])
    record: dict[str, Any] = {'parts': [], 'stitch_runs': 0, 'eyelets': 0}
    if template:
        layer.children.append(template_layer(source, view, place, language))
    if view == 'bottom':
        outline = source.outline('bottom').buffer(4.0).simplify(0.05)
        cubics = warp_cubics(ring_cubics(np.asarray(outline.exterior.coords), RING_TOLERANCE), place)
        sole = Shape(role['sole'], 'path', [(cubics, True)], fill='#c2c8ce')
        layer.children.append(Layer(role['sole'], [sole]))
        return layer, record
    if view in ('lateral', 'medial'):
        ring = sole_side(source, view)
        if crude_sole:
            # 粗略的鞋底：一個多邊形，填漸層。漸層匯入時不處理，要出現在「沒處理的東西」裡
            rough = shapely.Polygon(ring).simplify(1.5)
            shape = Shape(
                role['sole'],
                'polygon',
                points=place(np.asarray(rough.exterior.coords)[:-1]),
                fill='#c2c8ce',
                gradient=True,
            )
        else:
            shape = Shape(
                role['sole'],
                'path',
                [(warp_cubics(ring_cubics(ring, RING_TOLERANCE), place), True)],
                fill='#c2c8ce',
            )
        layer.children.append(Layer(role['sole'], [shape]))

    upper = Layer(role['upper'])
    for part_id, loops in parts_in_view(source, view, carve):
        moved = [(warp_cubics(cubics, place), closed) for cubics, closed in loops]
        upper.children.append(
            Shape(source.names[language][part_id], 'path', moved, fill=source.colors[part_id])
        )
        record['parts'].append(part_id)
    layer.children.append(upper)

    if view in ('lateral', 'medial'):
        thread = source.extras['stitching']['thread']
        stitching = Layer(role['stitching'])
        for part_id in source.order:
            for side, _, row, uv in source.stitch_runs(part_id):
                if side != view:
                    continue
                style = row.get('style', 'straight')
                cubics = warp_cubics(fit_cubics(source.to_view(side, uv, view), FIT_TOLERANCE), place)
                dash: tuple[float, ...] = ()
                if style == 'straight':
                    dash = (thread['length'], thread['gap'])
                elif style == 'zigzag':
                    dash = (1.2, 1.2)
                name = (
                    {'zh': '車線', 'en': 'Stitch'}[language]
                    if dash
                    else {'zh': '壓線', 'en': 'Line'}[language]
                )
                stitching.children.append(
                    Shape(
                        name,
                        'path',
                        [(cubics, False)],
                        stroke=row.get('color', '#3b3f45'),
                        width=0.35,
                        dash=dash,
                    )
                )
                record['stitch_runs'] += 1
        layer.children.append(stitching)

    spots = source.eyelets()
    radius = source.extras['eyelets']['radius']
    eyelets = Layer(role['eyelets'])
    for side in SIDES_OF_VIEW[view]:
        if view == 'back':
            continue
        facing = source.facing(view, side)
        visible = (
            np.ones(len(spots[side]), dtype=bool)
            if facing is None
            else shapely.contains(facing, shapely.points(spots[side]))
        )
        for uv in spots[side][visible]:
            center = place(source.to_view(side, uv[None, :], view))[0]
            name = {'zh': '鞋眼', 'en': 'Eyelet'}[language]
            color = source.extras['eyelets']['color']
            if oval_eyelets and place.distort is not None:
                sx, sy = place.distort.scale
                numbers = (center[0], center[1], radius * sx, radius * sy, math.radians(place.distort.turn))
                eyelets.children.append(Shape(name, 'ellipse', numbers=numbers, fill=color))
            else:
                eyelets.children.append(
                    Shape(name, 'circle', numbers=(center[0], center[1], radius), fill=color)
                )
            record['eyelets'] += 1
    if eyelets.children:
        layer.children.append(eyelets)
    return layer, record


# ── 範本 ──────────────────────────────────────────────────────────────────────


def mark_positions(low: Floats, high: Floats) -> dict[str, Floats]:
    """三個對位記號在視圖座標上的位置：外框的左下、右下、左上，各往外退一段。"""
    return {
        'A': np.array([low[0] - MARK_SIDE, low[1] - MARK_BELOW]),
        'B': np.array([high[0] + MARK_SIDE, low[1] - MARK_BELOW]),
        'C': np.array([low[0] - MARK_SIDE, high[1] + MARK_ABOVE]),
    }


def template_layer(source: Source, view: str, place: Placement, language: str) -> Layer:
    """範本的這個視圖：鞋楦的輪廓、基準線、對位記號與標題。這一層設計師不動，匯入時只讀對位記號。"""
    role = ROLE_NAMES[language]
    ink = '#9aa0a6'
    layer = Layer(role['template'])
    outline = source.outline(view).simplify(0.02)
    cubics = warp_cubics(ring_cubics(np.asarray(outline.exterior.coords), RING_TOLERANCE), place)
    layer.children.append(Shape('鞋楦輪廓', 'path', [(cubics, True)], stroke=ink, width=0.25))
    lines = {
        'lateral': ['front-center', 'back-center', 'feather-lateral', 'top-lateral'],
        'medial': ['front-center', 'back-center', 'feather-medial', 'top-medial'],
        'top': ['front-center', 'back-center', 'top-lateral', 'top-medial'],
        'back': ['back-center'],
        'bottom': ['feather-lateral', 'feather-medial'],
    }[view]
    titles = {
        'front-center': '前中線',
        'back-center': '後中線',
        'feather-lateral': '外側楦底線',
        'feather-medial': '內側楦底線',
        'top-lateral': '外側統口線',
        'top-medial': '內側統口線',
    }
    for name in lines:
        flat = project(source.charts.lines[name].points, view)
        path = warp_cubics(fit_cubics(flat, FIT_TOLERANCE), place)
        layer.children.append(
            Shape(titles[name], 'path', [(path, False)], stroke=ink, width=0.18, dash=(3.0, 1.5))
        )
    low, high = source.boxes[view]
    marks = Layer(role['marks'])
    for tag, at in mark_positions(low, high).items():
        x, y = place(at[None, :])[0]
        marks.children.append(
            Layer(
                f'記號 {tag}',
                [
                    Shape('圈', 'circle', numbers=(x, y, 1.5), stroke='#1d1f23', width=0.2),
                    Shape('橫', 'line', numbers=(x - 4.0, y, x + 4.0, y), stroke='#1d1f23', width=0.2),
                    Shape('直', 'line', numbers=(x, y - 4.0, x, y + 4.0), stroke='#1d1f23', width=0.2),
                ],
            )
        )
    layer.children.append(marks)
    corner = place(np.array([[low[0] - MARK_SIDE + 8.0, high[1] + MARK_ABOVE - 1.5]]))[0]
    layer.children.append(
        Shape('標題', 'text', numbers=(corner[0], corner[1]), text=VIEW_NAMES['zh'][view], fill='#5f6368')
    )
    return layer


# ── 寫成 SVG ──────────────────────────────────────────────────────────────────


@dataclass
class Dialect:
    """轉存時的幾種寫法。兩種都是向量繪圖軟體常見的輸出，匯入那一邊都要讀得懂。"""

    ids: str  # export：名稱照寫、空白變底線、另附 data-name；save：特殊字元寫成 _x十六進位_
    style: str  # attr：屬性；inline：style 屬性；css：<style> 裡的類別
    relative: bool  # 路徑混用相對指令與縮寫（H、V、S）


def number(value: float) -> str:
    text = f'{value:.3f}'.rstrip('0').rstrip('.')
    return '0' if text in ('-0', '') else text


class Writer:
    def __init__(self, dialect: Dialect, width: float, height: float, title: str) -> None:
        self.dialect = dialect
        self.width = width
        self.height = height
        self.title = title
        self.used: dict[str, int] = {}
        self.classes: dict[str, str] = {}
        self.body: list[str] = []
        self.gradients = 0

    # 名稱 → id

    def encode(self, name: str) -> tuple[str, str | None]:
        if self.dialect.ids == 'save':
            text = ''
            for index, char in enumerate(name):
                plain = char.isascii() and (char.isalpha() or char in '.-' or (char.isdigit() and index > 0))
                if plain:
                    text += char
                elif char == ' ':
                    text += '_'
                else:
                    code = ord(char)
                    text += f'_x{code:02X}_' if code < 256 else f'_x{code:04X}_'
            count = self.used.get(text, 0)
            self.used[text] = count + 1
            return (text if count == 0 else f'{text}_{count}_'), None
        text = ''.join('_' if char.isspace() else char for char in name)
        if text[:1].isdigit():
            text = '_' + text
        count = self.used.get(text, 0)
        self.used[text] = count + 1
        final = text if count == 0 else f'{text}-{count + 1}'
        return final, (name if final != name else None)

    def identity(self, name: str) -> str:
        final, original = self.encode(name)
        extra = f' data-name="{escape(original)}"' if original is not None else ''
        return f'id="{escape(final)}"{extra}'

    # 樣式

    def paint(self, shape: Shape) -> str:
        fields: list[tuple[str, str]] = []
        if shape.gradient:
            self.gradients += 1
            fields.append(('fill', f'url(#SVGID_{self.gradients}_)'))
        elif shape.fill is None:
            fields.append(('fill', 'none'))
        elif shape.fill != '#000000':
            color = shape.fill.upper() if self.dialect.ids == 'save' else shape.fill
            fields.append(('fill', color))
        if shape.stroke is not None:
            color = shape.stroke.upper() if self.dialect.ids == 'save' else shape.stroke
            fields.append(('stroke', color))
            fields.append(('stroke-width', number(shape.width * POINTS_PER_MM)))
            if shape.dash:
                separator = ',' if self.dialect.ids == 'save' else ' '
                fields.append(
                    ('stroke-dasharray', separator.join(number(v * POINTS_PER_MM) for v in shape.dash))
                )
        if not fields:
            return ''
        if self.dialect.style == 'attr':
            return ''.join(f' {key}="{value}"' for key, value in fields)
        text = ''.join(f'{key}:{value};' for key, value in fields)
        if self.dialect.style == 'inline':
            return f' style="{text}"'
        name = self.classes.setdefault(text, f'cls-{len(self.classes) + 1}')
        return f' class="{name}"'

    # 路徑

    def path_data(self, loops: list[tuple[list[Floats], bool]], shift: Floats) -> str:
        parts: list[str] = []
        for cubics, closed in loops:
            if not cubics:
                continue
            here = np.round((cubics[0][0] - shift) * POINTS_PER_MM, 3)
            parts.append(f'M{number(here[0])},{number(here[1])}')
            previous_control: Floats | None = None
            for index, cubic in enumerate(cubics):
                p1, p2, p3 = (np.round((point - shift) * POINTS_PER_MM, 3) for point in cubic[1:])
                is_line = np.array_equal(p1, here) and np.array_equal(p2, p3)
                relative = self.dialect.relative and index % 3 != 0
                if is_line and self.dialect.relative and p3[1] == here[1]:
                    parts.append(f'h{number(p3[0] - here[0])}' if relative else f'H{number(p3[0])}')
                elif is_line and self.dialect.relative and p3[0] == here[0]:
                    parts.append(f'v{number(p3[1] - here[1])}' if relative else f'V{number(p3[1])}')
                elif is_line:
                    parts.append(
                        f'l{number(p3[0] - here[0])},{number(p3[1] - here[1])}'
                        if relative
                        else f'L{number(p3[0])},{number(p3[1])}'
                    )
                elif (
                    self.dialect.relative
                    and previous_control is not None
                    and np.array_equal(np.round(2 * here - previous_control, 3), p1)
                ):
                    # 上一段的控制桿和這一段的成一直線、一樣長：寫成 S，第一個控制點省掉
                    if relative:
                        pairs = [p2 - here, p3 - here]
                        parts.append('s' + ' '.join(f'{number(p[0])},{number(p[1])}' for p in pairs))
                    else:
                        parts.append('S' + ' '.join(f'{number(p[0])},{number(p[1])}' for p in (p2, p3)))
                elif relative:
                    pairs = [p1 - here, p2 - here, p3 - here]
                    parts.append('c' + ' '.join(f'{number(p[0])},{number(p[1])}' for p in pairs))
                else:
                    parts.append('C' + ' '.join(f'{number(p[0])},{number(p[1])}' for p in (p1, p2, p3)))
                previous_control = None if is_line else p2
                here = p3
            if closed:
                parts.append('Z' if not self.dialect.relative else 'z')
        return ''.join(parts)

    def shape(self, shape: Shape, shift: Floats, indent: str) -> None:
        k = POINTS_PER_MM
        head = f'{indent}<{{tag}} {self.identity(shape.name)}{self.paint(shape)}'
        if shape.kind == 'path':
            data = self.path_data(shape.loops, shift)
            self.body.append(head.format(tag='path') + f' d="{data}"/>')
        elif shape.kind == 'circle':
            cx, cy, r = shape.numbers
            self.body.append(
                head.format(tag='circle')
                + f' cx="{number((cx - shift[0]) * k)}" cy="{number((cy - shift[1]) * k)}" r="{number(r * k)}"/>'
            )
        elif shape.kind == 'ellipse':
            cx, cy, rx, ry, turn = shape.numbers
            x, y = (cx - shift[0]) * k, (cy - shift[1]) * k
            # 轉過的橢圓：繪圖軟體把旋轉寫在形狀自己的 transform 上
            self.body.append(
                head.format(tag='ellipse')
                + f' cx="0" cy="0" rx="{number(rx * k)}" ry="{number(ry * k)}"'
                + f' transform="translate({number(x)} {number(y)}) rotate({number(-math.degrees(turn))})"/>'
            )
        elif shape.kind == 'line':
            x1, y1, x2, y2 = shape.numbers
            self.body.append(
                head.format(tag='line')
                + f' x1="{number((x1 - shift[0]) * k)}" y1="{number((y1 - shift[1]) * k)}"'
                + f' x2="{number((x2 - shift[0]) * k)}" y2="{number((y2 - shift[1]) * k)}"/>'
            )
        elif shape.kind == 'rect':
            x, y, w, h = shape.numbers
            self.body.append(
                head.format(tag='rect')
                + f' x="{number((x - shift[0]) * k)}" y="{number((y - shift[1]) * k)}"'
                + f' width="{number(w * k)}" height="{number(h * k)}"/>'
            )
        elif shape.kind == 'polygon':
            assert shape.points is not None
            flat = ' '.join(
                f'{number((p[0] - shift[0]) * k)},{number((p[1] - shift[1]) * k)}' for p in shape.points
            )
            self.body.append(head.format(tag='polygon') + f' points="{flat}"/>')
        elif shape.kind == 'text':
            x, y = shape.numbers
            self.body.append(
                head.format(tag='text')
                + f' x="{number((x - shift[0]) * k)}" y="{number((y - shift[1]) * k)}"'
                + f' font-size="12">{escape(shape.text)}</text>'
            )

    def layer(self, layer: Layer, shift: Floats, indent: str = '  ') -> None:
        move = ''
        if layer.offset is not None:
            move = f' transform="translate({number(layer.offset[0] * POINTS_PER_MM)},{number(layer.offset[1] * POINTS_PER_MM)})"'
            shift = shift + np.array(layer.offset)
        self.body.append(f'{indent}<g {self.identity(layer.name)}{move}>')
        for child in layer.children:
            if isinstance(child, Layer):
                self.layer(child, shift, indent + '  ')
            else:
                self.shape(child, shift, indent + '  ')
        self.body.append(f'{indent}</g>')

    def document(self, layers: list[Layer]) -> str:
        for layer in layers:
            self.layer(layer, np.zeros(2))
        width, height = number(self.width * POINTS_PER_MM), number(self.height * POINTS_PER_MM)
        head = ['<?xml version="1.0" encoding="UTF-8"?>']
        if self.dialect.ids == 'save':
            head += [
                '<!-- Generator: vector drawing application, SVG Export Plug-In  -->',
                '<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd" [',
                '  <!ENTITY ns_extend "http://ns.example.com/Extensibility/1.0/">',
                ']>',
                f'<svg version="1.1" xmlns="http://www.w3.org/2000/svg" xmlns:x="&ns_extend;" x="0px" y="0px"'
                f' width="{width}px" height="{height}px" viewBox="0 0 {width} {height}" xml:space="preserve">',
            ]
        else:
            head.append(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}">')
        head.append(f'  <title>{escape(self.title)}</title>')
        defs = []
        if self.classes:
            rules = ''.join(f'.{name}{{{text}}}' for text, name in self.classes.items())
            defs.append(f'    <style>{rules}</style>')
        for index in range(self.gradients):
            defs += [
                f'    <linearGradient id="SVGID_{index + 1}_" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="0" y2="100">',
                '      <stop offset="0" style="stop-color:#D9DDE1"/>',
                '      <stop offset="1" style="stop-color:#AEB4BA"/>',
                '    </linearGradient>',
            ]
        if defs:
            head += ['  <defs>', *defs, '  </defs>']
        return '\n'.join([*head, *self.body, '</svg>']) + '\n'


def escape(text: str) -> str:
    return text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')


def outline_document(layers: list[Layer], width: float, height: float) -> dict[str, Any]:
    """第二種來源：同一張圖存成很簡單的 JSON，每個形狀只有貝茲路徑與樣式。

    單位和 SVG 一樣是點、四捨五入到同樣的位數，讀進來之後的圖面資料才會和 SVG 那一份相同。
    """

    def rounded(point: Floats) -> list[float]:
        return [float(np.round(value * POINTS_PER_MM, 3)) for value in point]

    def walk(node: Layer | Shape) -> dict[str, Any] | None:
        if isinstance(node, Layer):
            children = [child for child in (walk(item) for item in node.children) if child is not None]
            return {'layer': node.name, 'children': children}
        if node.kind == 'text':
            return None
        loops = [
            {
                'closed': closed,
                'start': rounded(cubics[0][0]),
                'curves': [[*rounded(c[1]), *rounded(c[2]), *rounded(c[3])] for c in cubics],
            }
            for cubics, closed in shape_loops(node)
            if cubics
        ]
        entry: dict[str, Any] = {
            'shape': node.name,
            'loops': loops,
            'fill': None if node.gradient else node.fill,
        }
        if node.stroke is not None:
            entry['stroke'] = {
                'color': node.stroke,
                'width': float(np.round(node.width * POINTS_PER_MM, 3)),
                'dash': [float(np.round(v * POINTS_PER_MM, 3)) for v in node.dash],
            }
        return entry

    return {
        'format': 'shoemaker.spike.outline',
        'unit': 'pt',
        'artboard': [float(np.round(width * POINTS_PER_MM, 3)), float(np.round(height * POINTS_PER_MM, 3))],
        'layers': [walk(layer) for layer in layers],
    }


# ── 四個變體 ──────────────────────────────────────────────────────────────────

BOARD = (680.0, 520.0)
ORIGINS = {
    'lateral': (25.0, 25.0),
    'medial': (25.0, 195.0),
    'top': (25.0, 365.0),
    'back': (370.0, 25.0),
    'bottom': (370.0, 365.0),
}
# 舊圖的排法：兩個側面並排，其餘在下面
FREE_BOARD = (800.0, 420.0)
FREE_ORIGINS = {
    'lateral': (45.0, 45.0),
    'medial': (410.0, 50.0),
    'top': (50.0, 250.0),
    'back': (375.0, 225.0),
    'bottom': (490.0, 255.0),
}


def placements(
    source: Source, origins: dict[str, tuple[float, float]], bend: float | None
) -> dict[str, Placement]:
    found = {}
    for index, (view, origin) in enumerate(origins.items()):
        low, high = source.boxes[view]
        distort = None if bend is None else Distortion(2.0, (1.06, 0.94), bend, 0.07 * index)
        found[view] = Placement(view, low, high, origin, distort)
    return found


def variant(
    source: Source,
    views: tuple[str, ...],
    dialect: Dialect,
    language: str,
    *,
    title: str,
    bend: float | None = None,
    carve: bool = False,
    template: bool = True,
) -> tuple[str, list[Layer], dict[str, Any], tuple[float, float]]:
    free = bend is not None
    board = FREE_BOARD if free else BOARD
    places = placements(source, FREE_ORIGINS if free else ORIGINS, bend)
    layers = []
    record: dict[str, Any] = {}
    for view in views:
        layer, seen = build_view(
            source,
            view,
            places[view],
            language,
            carve=carve,
            template=template,
            crude_sole=free,
            oval_eyelets=free,
        )
        if free:
            # 舊圖：每個視圖的位置寫在群組的 transform 上
            layer.offset = places[view].origin
        layers.append(layer)
        record[view] = seen
    writer = Writer(dialect, board[0], board[1], title)
    return writer.document(layers), layers, record, board


def template_document(source: Source) -> str:
    """範本檔：每個視圖一個圖層，底下是鎖住的範本，上面留空的圖層給設計師畫。"""
    places = placements(source, ORIGINS, None)
    role = ROLE_NAMES['zh']
    layers = []
    for view in ('lateral', 'medial', 'top', 'back', 'bottom'):
        layer = Layer(VIEW_NAMES['zh'][view], [template_layer(source, view, places[view], 'zh')])
        empty = {
            'lateral': ('sole', 'upper', 'stitching', 'eyelets'),
            'medial': ('sole', 'upper', 'stitching', 'eyelets'),
            'top': ('upper', 'eyelets'),
            'back': ('upper',),
            'bottom': ('sole',),
        }[view]
        layer.children += [Layer(role[name]) for name in empty]
        layers.append(layer)
    writer = Writer(
        Dialect('export', 'attr', False), BOARD[0], BOARD[1], '範本：示範鞋楦 C 的五個視圖（1:1）'
    )
    return writer.document(layers)


def truth(source: Source) -> dict[str, Any]:
    """標準答案裡設計檔沒有的部分：車線有幾道、鞋眼在哪裡、每個零件多大、被蓋住多少。"""
    parts = source.shoe['parts']
    rows: dict[str, list[dict[str, Any]]] = {}
    for part_id in source.order:
        seen: dict[int, dict[str, Any]] = {}
        for side, number_, row, uv in source.stitch_runs(part_id):
            entry = seen.setdefault(
                number_,
                {'inset': row['inset'], 'style': row.get('style', 'straight'), 'sides': {}, 'length': 0.0},
            )
            entry['sides'][side] = entry['sides'].get(side, 0) + 1
            entry['length'] += float(np.linalg.norm(np.diff(uv, axis=0), axis=1).sum())
        if seen:
            rows[part_id] = [seen[key] for key in sorted(seen)]
    spots = source.eyelets()
    eyelets = [
        {
            'side': side,
            'uv': [float(v) for v in uv],
            'xyz': [float(v) for v in source.space.lookup[side].to_3d(uv)],
        }
        for side in ('lateral', 'medial')
        for uv in spots[side]
    ]
    areas: dict[str, Any] = {}
    for index, part_id in enumerate(source.order):
        entry: dict[str, Any] = {}
        for side, shape in source.shapes[part_id].items():
            above = shapely.union_all(
                [
                    source.shapes[other][side]
                    for other in source.order[index + 1 :]
                    if side in source.shapes[other]
                ]
            )
            entry[side] = {'whole': float(shape.area), 'visible': float(shape.difference(above).area)}
        areas[part_id] = entry
    return {
        'shoe': str(SHOE_FILE.relative_to(ROOT)),
        'last': str(source.folder.relative_to(ROOT)),
        'order': source.order,
        'parts': {
            part_id: {
                'code': parts[part_id]['code'],
                'name': {'zh': source.names['zh'][part_id], 'en': source.names['en'][part_id]},
                'layer': parts[part_id]['layer'],
                'color': source.colors[part_id],
                'sides': sorted(source.shapes[part_id]),
            }
            for part_id in source.order
        },
        'stitch_rows': rows,
        'eyelets': eyelets,
        'eyelet_radius': source.extras['eyelets']['radius'],
        'areas_mm2': areas,
        'marks': {'side': MARK_SIDE, 'below': MARK_BELOW, 'above': MARK_ABOVE},
        'fit_tolerance_mm': {'side_views': FIT_TOLERANCE, 'other': RING_TOLERANCE},
    }


BENDS = (0.0, 1.0, 2.0, 4.0)  # 舊圖彎曲的幅度（公釐）。2 是主要的那一張，其餘用來看誤差跟著怎麼變
FIVE = ('lateral', 'medial', 'top', 'back', 'bottom')


def main() -> None:
    source = Source()
    drawings = OUT / 'drawings'
    drawings.mkdir(parents=True, exist_ok=True)
    record: dict[str, Any] = {}

    text, layers, seen, board = variant(
        source, FIVE, Dialect('export', 'attr', True), 'zh', title='測試圖甲：畫在範本上'
    )
    (drawings / 'on-template.svg').write_text(text, encoding='utf-8')
    (drawings / 'on-template.outline.json').write_text(
        json.dumps(outline_document(layers, *board), ensure_ascii=False) + '\n', encoding='utf-8'
    )
    record['on-template'] = seen

    for bend in BENDS:
        name = 'free-scale' if bend == 2.0 else f'free-scale-bend{bend:g}'
        text, _, seen, _ = variant(
            source,
            FIVE,
            Dialect('save', 'inline', False),
            'en',
            title=f'Test drawing B: free proportions, bend {bend:g} mm',
            bend=bend,
            template=False,
        )
        (drawings / f'{name}.svg').write_text(text, encoding='utf-8')
        record[name] = {**seen, 'bend_mm': bend, 'turn_deg': 2.0, 'scale': [1.06, 0.94]}

    text, _, seen, _ = variant(
        source, ('lateral', 'top', 'back'), Dialect('export', 'css', False), 'zh', title='測試圖丙：三面圖'
    )
    (drawings / 'three-views.svg').write_text(text, encoding='utf-8')
    record['three-views'] = seen

    text, _, seen, _ = variant(
        source, FIVE, Dialect('export', 'attr', False), 'zh', title='測試圖丁：只畫看得到的部分', carve=True
    )
    (drawings / 'visible-only.svg').write_text(text, encoding='utf-8')
    record['visible-only'] = seen

    (HERE / 'template.svg').write_text(template_document(source), encoding='utf-8')
    answer = truth(source)
    answer['drawings'] = record
    (OUT / 'truth.json').write_text(json.dumps(answer, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    for name, seen in record.items():
        counts = {view: len(entry['parts']) for view, entry in seen.items() if isinstance(entry, dict)}
        print(f'{name}: 各視圖的零件數 {counts}')


if __name__ == '__main__':
    main()
