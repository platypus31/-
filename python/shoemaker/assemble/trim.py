"""細節做成 3D：把 ``shoe.details`` 算好的線、孔、網點與套結，放到零件朝外的那一面上。

位置全部照 ``DetailMarks``，這裡只決定「看起來是什麼形狀」。哪些是真的形狀、哪些是示意，
寫在 ``docs/spec/pack.md`` 的「3D 裡的細節」；數字（針寬、膠條多高）是示範用的設定，還沒有版師確認過。

| 種類 | 形狀 |
|---|---|
| 車線 | 一針一段的線，兩頭埋進布裡；人字車左右擺 |
| 膠條 | 凸起的條；套結也是，短而高 |
| 壓紋線、花樣 | 貼在表面的深色細帶：示意，沒有真的壓下去 |
| 沖孔、透氣孔、鞋眼 | 孔是零件上真的洞（``stack.Assembly`` 的 ``holes``），這裡只加鞋眼的環，沒切的貼深色圓片 |
| 網點 | 貼在表面的圓片 |

**高度從疊合拿**（``Assembly.top_height``）：每個頂點各自查，所以細節跟著泡棉與底下的片起伏。
被上面的片蓋住的地方照做，但高度壓到兩片之間的縫裡：不壓的話，凸起來的膠條會從薄的上片穿出來。

**同一筆細節在兩種執行環境要做出一樣的頂點。** 花樣的線與框來自幾何函式庫，一圈從哪一點開始、
一條線往哪個方向，各版本不同；所以排點之前先換成固定的起點與方向（``_settled``）。
"""

import itertools
import math
from dataclasses import dataclass
from typing import Any

import numpy as np

from shoemaker.assemble.stack import HOLE_SIDES, Assembly
from shoemaker.mesh import Floats, Ints
from shoemaker.shoe.details import DetailMarks, HoleMark, LineMark

__all__ = [
    'BEAD_HEIGHT',
    'DEFAULT_PITCH',
    'FLAT',
    'RING_HEIGHT',
    'RING_WIDTH',
    'SINK',
    'STITCH_GAP',
    'TACK_HEIGHT',
    'THREAD_HEIGHT',
    'THREAD_WIDTH',
    'ZIGZAG_SWING',
    'Trim',
    'sweep_faces',
    'trim',
]

DEFAULT_PITCH = 3.0
"""車線沒寫針距時用的（公釐）。"""
STITCH_GAP = 0.22
"""一針裡線埋在布裡、看不到的部分佔針距的幾成。"""
THREAD_WIDTH, THREAD_HEIGHT = 0.56, 0.28
ZIGZAG_SWING = 1.1
"""人字車往兩側各擺多遠（公釐）。"""
BEAD_HEIGHT = 0.55
TACK_HEIGHT = 0.5
RING_WIDTH, RING_HEIGHT = 1.1, 0.35
"""鞋眼的環：布料的寬與高。內緣比孔小一點點，蓋住切口。"""
RING_LAP = 0.05
SINK = 0.08
"""凸起的東西往布裡埋多深（公釐）。零件的表面是平的小三角形，不埋一點會在彎的地方露出縫。"""
FLAT = 0.03
"""貼在表面的細帶與圓片離表面多遠。要比 ``GAP`` 小，才不會碰到上面的片。"""

SPACING = 1.0
"""沿著線多遠排一個斷面（公釐）。"""
CORNER = 0.3
"""轉得比這還急（弧度）的地方是轉角，要留著；其餘的是曲線，照 ``SPACING`` 排點就夠。"""
DOT_SIDES = 10
MITER = 2.0
"""轉角的外側最多伸長幾倍。很尖的角照實伸出去會是一根刺。"""

type Profile = tuple[tuple[float, float], ...]
"""斷面：（往左偏多少、離表面多高），從右邊排到左邊。"""


@dataclass(frozen=True, slots=True, eq=False)
class Trim:
    """一筆細節的 3D 與量到的數字。"""

    points: Floats
    triangles: Ints
    """沒有東西要畫時（孔全部是真的洞）是空的。"""
    length: float | None
    """長度（公釐）：車線、壓紋線、膠條。照設計檔規格的定義，是地圖上的弧長，和紙版上量到的只差攤平的變形；
    不是鼓起來的外表面上的長度（墊了泡棉的鞋領會多出將近一成）。別的種類沒有。"""
    count: int | None
    """做了幾個：孔、鞋眼、網點、套結。別的種類沒有。"""
    uncut: int = 0
    """有幾個孔沒辦法切成真的洞。"""


def _arc(path: Floats) -> Floats:
    return np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))])


def _along(path: Floats, lengths: Floats, at: Floats) -> Floats:
    return np.stack([np.interp(at, lengths, path[:, k]) for k in range(path.shape[1])], axis=1)


def _bars(width: float, height: float) -> Profile:
    """凸起的條：底下埋進布裡，上面是圓的。"""
    half = width / 2
    return (
        (-half, -SINK),
        (-0.7 * half, 0.7 * height),
        (0, height),
        (0.7 * half, 0.7 * height),
        (half, -SINK),
    )


def sweep_faces(rows: int, across: int, *, ring: bool, loop: bool) -> Ints:
    """一串斷面連成的三角形。頂點編號是「第幾個斷面 × 斷面幾個點 + 第幾個點」。

    ``ring``：斷面頭尾相接（實心的條）；``loop``：第一個斷面接在最後一個後面（一圈）。
    實心又不是一圈的，兩頭封起來。順著走、點從右排到左的那一面朝外。
    """
    spans, sides = rows if loop else rows - 1, across if ring else across - 1
    i, j = np.repeat(np.arange(spans), sides), np.tile(np.arange(sides), spans)
    ahead, left = (i + 1) % rows, (j + 1) % across
    a, b, c, d = i * across + j, ahead * across + j, ahead * across + left, i * across + left
    faces = [np.column_stack([a, b, c]), np.column_stack([a, c, d])]
    if ring and not loop:
        k = np.arange(1, across - 1)
        last = (rows - 1) * across
        faces.append(np.column_stack([np.zeros_like(k), k, k + 1]))
        faces.append(np.column_stack([np.full_like(k, last), last + k + 1, last + k]))
    return np.vstack(faces).astype(np.int64)


class _Canvas:
    """把地圖上的形狀放到一個零件朝外的那一面。同一張地圖的先收集起來，最後一次換成 3D。"""

    def __init__(self, assembly: Assembly, part_id: str) -> None:
        self.assembly = assembly
        self.part_id = part_id
        self._uv: dict[str, list[Floats]] = {}
        self._rise: dict[str, list[Floats]] = {}
        self._faces: dict[str, list[Ints]] = {}

    def add(self, chart: str, uv: Floats, rise: Floats, faces: Ints) -> None:
        """一塊形狀：每個頂點在地圖上的位置、離表面多高；三角形在地圖上逆時針的那一面朝外。"""
        start = sum(len(each) for each in self._uv.setdefault(chart, []))
        self._uv[chart].append(uv)
        self._rise.setdefault(chart, []).append(rise)
        self._faces.setdefault(chart, []).append(faces + start)

    def strip(
        self,
        chart: str,
        path: Floats,
        profile: Profile,
        *,
        solid: bool,
        loop: bool = False,
        rise: Floats | None = None,
    ) -> None:
        """沿著地圖上的折線拉出一條。``rise`` 是每個斷面凸出來的幾成（一針的兩頭是 0）。"""
        aside = _asides(path, loop)
        shape = np.array(profile)
        scale = np.ones(len(path)) if rise is None else rise
        uv = path[:, None] + shape[None, :, :1] * aside[:, None]
        up = np.where(shape[:, 1] > 0, shape[:, 1] * scale[:, None], shape[:, 1])
        faces = sweep_faces(len(path), len(shape), ring=solid, loop=loop)
        self.add(chart, uv.reshape(-1, 2), up.reshape(-1), faces)

    def disc(self, mark: HoleMark) -> None:
        around = _circle(mark, mark.radius, DOT_SIDES)
        ids = np.arange(DOT_SIDES)
        faces = np.column_stack([np.full(DOT_SIDES, DOT_SIDES), ids, (ids + 1) % DOT_SIDES])
        uv = np.vstack([around, mark.center])
        self.add(mark.chart, uv, np.full(len(uv), FLAT), faces.astype(np.int64))

    def made(self) -> tuple[Floats, Ints]:
        points, triangles, start = [np.empty((0, 3))], [np.empty((0, 3), dtype=np.int64)], 0
        for chart in sorted(self._uv):
            placed = on_surface(
                self.assembly,
                self.part_id,
                chart,
                np.vstack(self._uv[chart]),
                np.concatenate(self._rise[chart]),
            )
            faces = np.vstack(self._faces[chart])
            points.append(placed)
            triangles.append((faces if _faces_out(self.assembly, chart) else faces[:, ::-1]) + start)
            start += len(placed)
        return np.vstack(points), np.vstack(triangles)


def on_surface(assembly: Assembly, part_id: str, chart: str, uv: Floats, rise: Floats) -> Floats:
    """地圖上的位置換成 3D：零件的外表面再往外 ``rise``。

    超出地圖的（鞋眼的環伸過中線）用點對稱延伸：拿地圖邊上最近的那一點當中心，照裡面對稱的那一點往外推，
    不會擠成一團貼在邊上。被上面的片蓋住的地方，凸起來的部分壓到 ``FLAT``。
    """
    placed, held = _lifted(assembly, part_id, chart, uv, rise)
    off = np.flatnonzero((uv != held).any(axis=1))
    if len(off):
        inside, _ = _lifted(assembly, part_id, chart, 2 * held[off] - uv[off], rise[off])
        placed[off] = 2 * placed[off] - inside
    return placed


def _lifted(assembly: Assembly, part_id: str, chart: str, uv: Floats, rise: Floats) -> tuple[Floats, Floats]:
    """3D 的位置，以及實際用的地圖位置：超出地圖的停在邊上。"""
    lookup = assembly.space.lookup[chart]
    found = lookup.locate(uv)
    held = np.where((found.distance > 0)[:, None], lookup.mix(found, lookup.chart.uv), uv)
    normals = lookup.mix(found, lookup.chart.normals)
    normals /= np.linalg.norm(normals, axis=1, keepdims=True)
    up = np.where(assembly.covered(part_id, chart, held), np.minimum(rise, FLAT), rise)
    height = assembly.top_height(part_id, chart, held) + up
    placed: Floats = lookup.mix(found, lookup.chart.points) + normals * height[:, None]
    return placed, held


def _faces_out(assembly: Assembly, chart: str) -> bool:
    """地圖上逆時針的三角形是不是朝外。內側的地圖是鏡射的。"""
    data = assembly.space.charts.charts[chart]
    corner = data.triangles[0]
    sides = data.points[corner[1:]] - data.points[corner[0]]
    return bool(np.cross(sides[0], sides[1]) @ data.normals[corner].sum(axis=0) > 0)


def _circle(mark: HoleMark, radius: float, sides: int) -> Floats:
    angles = np.arange(sides) * 2 * math.pi / sides
    around: Floats = np.asarray(mark.center) + radius * np.column_stack([np.cos(angles), np.sin(angles)])
    return around


def _asides(path: Floats, loop: bool) -> Floats:
    """折線的每個點往左一公釐是哪裡。轉角取兩邊的中間，並伸長到兩邊的寬度都對。"""
    after = np.roll(path, -1, axis=0) - path
    if not loop:
        after[-1] = after[-2]
    after /= np.linalg.norm(after, axis=1, keepdims=True)
    before = np.roll(after, 1, axis=0)
    if not loop:
        before[0] = after[0]
    middle = after + before
    size = np.linalg.norm(middle, axis=1, keepdims=True)
    middle = np.where(size > 1e-6, middle / np.maximum(size, 1e-6), after)
    spread = np.minimum(1 / np.maximum((middle * after).sum(axis=1), 1e-6), MITER)
    left: Floats = np.column_stack([-middle[:, 1], middle[:, 0]]) * spread[:, None]
    return left


def _settled(path: Floats, closed: bool) -> Floats:
    """同一條線固定從同一點開始、往同一個方向：比較捨入過的座標，不看函式庫給的先後。"""
    rounded = np.round(path, 5)
    if not closed:
        return path if tuple(rounded[0]) <= tuple(rounded[-1]) else path[::-1]
    ring, rounded = path[:-1], rounded[:-1]
    first = int(np.lexsort((rounded[:, 1], rounded[:, 0]))[0])
    ring = np.roll(ring, -first, axis=0)
    x, y = ring.T
    if float(x @ np.roll(y, -1) - y @ np.roll(x, -1)) < 0:
        ring = np.roll(ring[::-1], 1, axis=0)
    return np.vstack([ring, ring[:1]])


def _spaced(path: Floats, closed: bool) -> Floats:
    """沿著折線重新排點：轉角留著，轉角之間等距。一圈的不重複第一點。

    算位置那一步的折線很密（圓弧每 0.04 公釐一點），照用的話一條膠條就有幾萬個三角形。
    """
    steps = np.diff(path, axis=0)
    path = np.vstack([path[:1], path[1:][np.linalg.norm(steps, axis=1) > 1e-6]])
    steps = np.diff(path, axis=0)
    heading = np.arctan2(steps[:, 1], steps[:, 0])
    turn = np.abs((np.diff(heading) + math.pi) % (2 * math.pi) - math.pi)
    lengths = _arc(path)
    stops = np.concatenate([[0.0], lengths[1:-1][turn > CORNER], lengths[-1:]])
    at = [stops[:1]]
    for start, end in itertools.pairwise(stops):
        pieces = max(1, math.ceil((end - start) / SPACING - 1e-6))
        at.append(start + (end - start) * np.arange(1, pieces + 1) / pieces)
    made = _along(path, lengths, np.concatenate(at))
    return made[:-1] if closed else made


def _stitches(canvas: _Canvas, line: LineMark, pitch: float) -> None:
    """一條車線：每一針一段。針從哪裡開始接著前一張地圖數（``LineMark.offset``）。"""
    lengths = _arc(line.path)
    total, half = float(lengths[-1]), THREAD_WIDTH / 2
    profile = ((-half, -SINK), (0.0, THREAD_HEIGHT), (half, -SINK))
    zigzag = line.style == 'zigzag'
    hand = 1.0 if _faces_out(canvas.assembly, line.chart) else -1.0
    first = math.floor((line.offset + 1e-6) / pitch)
    for number in range(first, math.ceil((line.offset + total - 1e-6) / pitch)):
        start = number * pitch - line.offset
        gap = pitch * STITCH_GAP / 2
        ends = max(start + gap, 0.0), min(start + pitch - gap, total)
        if ends[1] - ends[0] < THREAD_WIDTH / 2:  # 線的尾巴不到半個線寬：畫出來只是一個點
            continue
        at = ends[0] + (ends[1] - ends[0]) * np.array([0.0, 0.25, 0.75, 1.0])
        hole = _along(line.path, lengths, at[[0, -1]])
        # 線在兩個針孔之間是拉直的，不跟著轉角彎
        path = hole[0] + (hole[1] - hole[0]) * np.array([0.0, 0.25, 0.75, 1.0])[:, None]
        if zigzag:
            left = _asides(path, loop=False)
            swing = (1 - 2 * (at - start) / pitch) * (1 if number % 2 == 0 else -1)
            path = path + left * (hand * ZIGZAG_SWING * swing)[:, None]
        canvas.strip(line.chart, path, profile, solid=True, rise=np.array([0.0, 1.0, 1.0, 0.0]))


def trim(assembly: Assembly, marks: DetailMarks, detail: dict[str, Any]) -> Trim:
    """一筆細節的 3D。``detail`` 是設計檔裡的那一筆，只從裡面拿針距；位置都在 ``marks``。"""
    canvas = _Canvas(assembly, marks.part)
    length: float | None = None
    count: int | None = None
    uncut = 0
    if marks.kind == 'stitch':
        for line in marks.lines:
            _stitches(canvas, line, float(detail.get('pitch', DEFAULT_PITCH)))
        length = sum(line.length for line in marks.lines)
    elif marks.kind in ('bead', 'emboss-line', 'pattern'):
        raised = marks.kind == 'bead'
        for line in marks.lines:
            assert line.width is not None
            half = line.width / 2
            path = _spaced(_settled(line.path, line.closed), line.closed)
            profile = _bars(line.width, BEAD_HEIGHT) if raised else ((-half, FLAT), (half, FLAT))
            canvas.strip(line.chart, path, profile, solid=raised, loop=line.closed)
        if marks.kind != 'pattern':
            length = sum(line.length for line in marks.lines)
    elif marks.kind == 'tack':
        for tack in marks.tacks:
            for chart, axis in tack.lines:
                canvas.strip(chart, _spaced(axis, False), _bars(tack.width, TACK_HEIGHT), solid=True)
        count = len(marks.tacks)
    elif marks.kind == 'print':
        for dot in marks.dots:
            canvas.disc(dot)
        count = len(marks.dots)
    else:
        cut = set(assembly.openings.get(marks.part, ()))
        uncut = sum(hole not in cut for hole in marks.holes)
        half = RING_WIDTH / 2
        ring = ((-half, -SINK), (-0.5 * half, RING_HEIGHT), (0.5 * half, RING_HEIGHT), (half, -3 * SINK))
        for hole in marks.holes:
            if marks.kind == 'eyelets':
                path = _circle(hole, hole.radius + half - RING_LAP, HOLE_SIDES)
                canvas.strip(hole.chart, path, ring, solid=True, loop=True)
            elif hole not in cut:
                canvas.disc(hole)
        count = len(marks.holes)
    points, triangles = canvas.made()
    return Trim(points, triangles, length, count, uncut)
