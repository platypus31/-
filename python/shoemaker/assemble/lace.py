"""鞋帶：穿過鞋眼、在鞋舌上面交叉的一條扁帶，並算出它多長。

設計檔只記鞋帶多寬、多厚（``docs/spec/shoe-file.md`` 的「鞋帶」），怎麼穿是這裡固定的穿法：

1. 兩側的鞋眼各自從鞋頭往統口排（沿前中線的位置，不看 ``at`` 寫的順序），一個對一個。
2. 最前面一對拉一道橫的；之後每一對的兩邊各往前一格交叉：外側第 k 個到內側第 k+1 個，內側第 k 個到外側第 k+1 個。
   從內側出發的那一道壓在上面。
3. 每一道都從鞋眼裡出來、跨過鞋舌、再進另一個鞋眼。

**每一道都在鞋面的上面。** 從兩個鞋眼的連線往外打直線，找到鞋楦、查那裡最外面的零件多高
（``Assembly.outermost``），帶子的寬度上量好幾排，再取「拉緊的線」：剛好跨過所有高點的凸的曲線。
用估的高度試過兩次，兩次都有一段埋進鞋舌裡（技術驗證十的第一、二輪）。

**沒有做的**：蝴蝶結、打結與兩端留的長度、鞋帶頭、鞋眼片底下的那一段。所以這裡的長度是「穿好的部分」，
不是要剪多長。

| 代號 | 意思 |
|---|---|
| ``lace-eyelets`` | 兩側的鞋眼不是一個對一個，不知道怎麼穿 |
| ``lace-off-last`` | 兩個鞋眼之間有一道找不到鞋面（連線不在鞋楦上方） |
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
import shapely

from shoemaker.assemble.stack import Assembly
from shoemaker.assemble.trim import RING_HEIGHT, on_surface, sweep_faces
from shoemaker.errors import CodedError
from shoemaker.mesh import Floats, Ints
from shoemaker.shoe.details import DetailMarks, HoleMark

__all__ = ['CLEARANCE', 'Lace', 'lace']

CLEARANCE = RING_HEIGHT + 0.05
"""帶子的底面離零件的表面至少多遠（公釐）：剛好高過鞋眼的環。"""
DIP = 0.3
"""兩端往鞋眼裡鑽多深（公釐，從零件的表面算）。"""
STATIONS = 41
"""兩個鞋眼之間量幾個位置的高度。奇數，正中間（鞋背最高的地方）才一定量得到。"""
TRACKS = 9
"""帶子的寬度上量幾排：只量中間的話，兩側會切進鞋舌標的角。

零件沿著鞋楦的法線長出去，和往外的方向不一定相同，量到的點會往旁邊跑；所以量兩倍寬，再只留帶子底下的。"""
BESIDE = 0.5
"""離帶子的邊這麼近的高點也要跨過去（公釐）。"""
ROWS = 25
"""一道鞋帶排幾個斷面。"""
SIDES = 8
REACH = 60.0
"""從鞋眼的連線往外多遠之內找鞋面（公釐）。"""


@dataclass(frozen=True, slots=True, eq=False)
class Lace:
    points: Floats
    triangles: Ints
    length: float
    """每一道沿著帶子中心的長度加起來（公釐）。"""
    strands: tuple[Floats, ...]
    """每一道帶子中心的折線，照穿的順序。"""


@dataclass(frozen=True, slots=True, eq=False)
class _Eye:
    """一個鞋眼：在零件表面上的位置與朝外的方向。"""

    along: float
    center: Floats
    normal: Floats
    radius: float


def lace(assembly: Assembly, details: Mapping[str, DetailMarks], width: float, thickness: float) -> Lace:
    """整條鞋帶。``details`` 是整份設計的細節，只用得到鞋眼。"""
    lateral, medial = _eyes(assembly, details)
    if not lateral or len(lateral) != len(medial):
        raise CodedError(
            'lace-eyelets',
            'lace',
            f'外側有 {len(lateral)} 個鞋眼、內側有 {len(medial)} 個，要兩側一樣多才知道怎麼穿',
        )
    surface = _Surface(assembly)
    strands = [surface.strand(lateral[0], medial[0], width, thickness)]
    for k in range(len(lateral) - 1):
        under = surface.strand(lateral[k], medial[k + 1], width, thickness)
        strands += [under, surface.strand(medial[k], lateral[k + 1], width, thickness, over=under)]
    triangles = [
        sweep_faces(ROWS, SIDES, ring=True, loop=False)[:, ::-1] + number * ROWS * SIDES
        for number in range(len(strands))
    ]
    paths = tuple(path for path, _ in strands)
    length = sum(float(np.linalg.norm(np.diff(path, axis=0), axis=1).sum()) for path in paths)
    return Lace(np.vstack([points for _, points in strands]), np.vstack(triangles), length, paths)


def _eyes(assembly: Assembly, details: Mapping[str, DetailMarks]) -> tuple[list[_Eye], list[_Eye]]:
    """外側、內側的鞋眼，從鞋頭往統口排。"""
    line = assembly.space.charts.lines['front-center']
    walked = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(line.points, axis=0), axis=1))])

    def along(point: Floats) -> float:
        start, step = line.points[:-1], np.diff(line.points, axis=0)
        ratio = np.clip(((point - start) * step).sum(axis=1) / (step * step).sum(axis=1), 0, 1)
        near = int(np.argmin(np.linalg.norm(start + ratio[:, None] * step - point, axis=1)))
        return float(walked[near] + ratio[near] * (walked[near + 1] - walked[near]))

    def eye(part: str, hole: HoleMark) -> _Eye:
        uv = np.array([hole.center, hole.center])
        center, above = on_surface(assembly, part, hole.chart, uv, np.array([-1.0, 0.0]))
        return _Eye(along(above), above, above - center, hole.radius)

    found: dict[str, list[_Eye]] = {'lateral': [], 'medial': []}
    for _, marks in sorted(details.items()):
        if marks.kind == 'eyelets':
            for hole in marks.holes:
                found[hole.chart].append(eye(marks.part, hole))
    return (
        sorted(found['lateral'], key=lambda each: each.along),
        sorted(found['medial'], key=lambda each: each.along),
    )


type _Strand = tuple[Floats, Floats]
"""一道鞋帶：中心的折線；表面上的點（一個斷面 ``SIDES`` 個，照折線的順序）。"""


class _Surface:
    """從外面往鞋子看，最外面的零件在哪裡。"""

    def __init__(self, assembly: Assembly) -> None:
        self.assembly = assembly
        self.names = list(assembly.space.charts.charts)
        charts = [assembly.space.charts.charts[name] for name in self.names]
        self.corners = np.vstack([chart.points[chart.triangles] for chart in charts])
        self.normals = np.vstack([chart.normals[chart.triangles] for chart in charts])
        self.uv = np.vstack([chart.uv[chart.triangles] for chart in charts])
        self.side = np.repeat(np.arange(len(charts)), [len(chart.triangles) for chart in charts])

    def heights(self, origins: Floats, outward: Floats) -> Floats:
        """從每個位置沿著 ``outward`` 打到鞋楦最外面的地方，再加上那裡的零件：表面上的點。打不到的是 NaN。

        直線都是平行的，所以壓到垂直於它們的平面上，就是「點在哪幾個三角形裡」。
        """
        first = np.cross(outward, np.eye(3)[int(np.argmin(np.abs(outward)))])
        first /= np.linalg.norm(first)
        plane = np.stack([first, np.cross(outward, first)], axis=1)
        dots, flat = origins @ plane, self.corners @ plane
        near = np.flatnonzero(
            (flat.min(axis=1) <= dots.max(axis=0)).all(axis=1)
            & (flat.max(axis=1) >= dots.min(axis=0)).all(axis=1)
        )
        flat, deep = flat[near], self.corners[near] @ outward
        ab, ac = flat[:, 1] - flat[:, 0], flat[:, 2] - flat[:, 0]
        size = ab[:, 0] * ac[:, 1] - ab[:, 1] * ac[:, 0]
        keep = np.abs(size) > 1e-12  # 側著看的三角形是一條線，打不到
        near, flat, deep, ab, ac, size = (each[keep] for each in (near, flat, deep, ab, ac, size))
        offset = dots[:, None] - flat[None, :, 0]
        v = (offset[..., 0] * ac[:, 1] - offset[..., 1] * ac[:, 0]) / size
        w = (ab[:, 0] * offset[..., 1] - ab[:, 1] * offset[..., 0]) / size
        weights = np.stack([1 - v - w, v, w], axis=2)
        away = (weights * deep).sum(axis=2) - (origins @ outward)[:, None]
        hit = (weights >= -1e-9).all(axis=2) & (np.abs(away) <= REACH)
        made = np.full((len(origins), 3), np.nan)
        found = np.flatnonzero(hit.any(axis=1))
        best = np.where(hit, away, -np.inf)[found].argmax(axis=1) if len(found) else found
        weight, rows = weights[found, best], near[best]
        points, normals, uv = (
            np.einsum('ij,ijk->ik', weight, values[rows]) for values in (self.corners, self.normals, self.uv)
        )
        normals /= np.linalg.norm(normals, axis=1, keepdims=True)
        for number, name in enumerate(self.names):
            mine = self.side[rows] == number
            if mine.any():
                top = self.assembly.outermost(name, uv[mine])
                made[found[mine]] = points[mine] + normals[mine] * top[:, None]
        return made

    def strand(
        self, start: _Eye, end: _Eye, width: float, thickness: float, over: _Strand | None = None
    ) -> _Strand:
        """從一個鞋眼跨過鞋舌到另一個鞋眼。``over`` 是要壓過去的那一道。"""
        chord = end.center - start.center
        span = float(np.linalg.norm(chord))
        along = chord / span
        outward = start.normal + end.normal
        outward = outward - along * float(outward @ along)
        outward /= np.linalg.norm(outward)
        across = np.cross(outward, along)
        lift = thickness / 2 + CLEARANCE
        tracks = np.linspace(-width, width, TRACKS)[:, None, None] * across
        stations = np.linspace(0, 1, STATIONS)[None, :, None] * chord
        high = self.heights((start.center + stations + tracks).reshape(-1, 3), outward)
        high = high[np.isfinite(high[:, 0])] + outward * lift
        high = high[np.abs((high - start.center) @ across) <= width / 2 + BESIDE]
        if not len(high):
            raise CodedError('lace-off-last', 'lace', '兩個鞋眼之間有一道鞋帶找不到底下的鞋面')
        if over is not None:
            # 下面那一道的表面也是要跨過去的高點。它的兩端在別的鞋眼裡，不在這一道底下
            _, below = over
            crossed = below[np.abs((below - start.center) @ across) <= width / 2 + BESIDE]
            high = np.vstack([high, crossed + outward * (thickness / 2 + 0.05)])
        where, height = (high - start.center) @ along, (high - start.center) @ outward
        inner = (where > 0) & (where < span)
        where = np.concatenate([[0.0], where[inner], [span]])
        height = np.concatenate([[lift], height[inner], [lift]])
        at = np.linspace(0, span, ROWS - 2)
        rise = _taut(where, height, at)
        path = start.center + at[:, None] * along + rise[:, None] * outward
        path = np.vstack([start.center - start.normal * DIP, path, end.center - end.normal * DIP])
        # 帶子比鞋眼寬：進出鞋眼的地方收窄
        full = np.full(ROWS, width / 2)
        full[[0, 1]] = min(width / 2, start.radius * 0.8)
        full[[-1, -2]] = min(width / 2, end.radius * 0.8)
        tangent = np.gradient(path, axis=0)
        sides = np.cross(outward, tangent)
        sides /= np.linalg.norm(sides, axis=1, keepdims=True)
        angles = (np.arange(SIDES) + 0.5) * 2 * math.pi / SIDES
        # 扁帶的斷面：把橢圓往四個角推，上下兩面比較平
        aside, up = np.sign(np.cos(angles)) * np.abs(np.cos(angles)) ** 0.6, np.sin(angles)
        up = up / np.abs(up).max() * thickness / 2
        points = path[:, None] + (full[:, None] * aside)[:, :, None] * sides[:, None]
        return path, (points + up[None, :, None] * outward).reshape(-1, 3)


def _taut(where: Floats, height: Floats, at: Floats) -> Floats:
    """跨過所有高點、拉緊的線在 ``at`` 這些位置多高：點的上凸包。"""
    low = float(height.min()) - 1.0
    points = np.column_stack([where, height])
    ends = np.array([[where.min(), low], [where.max(), low]])
    hull = shapely.get_coordinates(shapely.convex_hull(shapely.MultiPoint(np.vstack([points, ends]))))[:-1]
    upper = hull[hull[:, 1] > low + 1e-9]
    order = np.lexsort((upper[:, 1], upper[:, 0]))
    return np.asarray(np.interp(at, upper[order, 0], upper[order, 1]))
