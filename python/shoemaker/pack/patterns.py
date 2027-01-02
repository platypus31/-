"""把每個零件攤平成一片紙版。

攤的是零件貼在楦面上的那一片（``assemble.sheet``），和長厚度用的是同一份區域。每一片單獨攤平，
再轉到最省地方的方向、左下角放在原點；只有旋轉與平移，不縮放、不鏡射，朝上的是鞋子的外面。

**這是淨版的外形**：沒有縫份、沒有搭接量、沒有結幫的加量，也沒有扣掉底下那些片的厚度。
楦面是雙向彎的，攤平一定有誤差，每一片都附上誤差的摘要（``Piece.distortion``），要和紙版一起交出去。

**攤平沒有穩定下來就不出紙版**（``pattern-unsettled``），不是附一句警告。紙版的座標寫到千分之一公釐，沒穩定的
那一片差多少是不知道的（實測過的曾經差到 0.14 公釐，而且看不出來）；正常的零件十輪上下就穩定，
用完一百輪代表網格本身有問題，等再久也不會好。

代號（位置是 ``parts.<代號>`` 或 ``inner.<編號>``）：

| 代號 | 意思 |
|---|---|
| ``pattern-wraps-around`` | 零件繞了鞋子一整圈，要先切開 |
| ``pattern-unsettled`` | 攤平的輪數用完了，座標還在移動 |
| ``flatten-…``、``mesh-…`` | 這一片的網格攤不平（意思見 ``shoemaker.flatten``、``shoemaker.mesh``） |
"""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np
import shapely

from shoemaker.assemble.inner import inner_sheet
from shoemaker.assemble.sheet import Sheet, cut_sheet
from shoemaker.errors import CodedError
from shoemaker.flatten import DistortionSummary, distortion, flatten
from shoemaker.last.charts import ON_CHART, ON_EDGE, Locator, OutsideChartError
from shoemaker.mesh import Floats, Ints, boundary_loops, triangle_areas
from shoemaker.shoe.regions import part_regions, wraps_around
from shoemaker.shoe.space import LastSpace

__all__ = [
    'DECIMALS',
    'SHORTEST',
    'FlatMesh',
    'MarkCircle',
    'MarkLine',
    'Marks',
    'Piece',
    'inner_piece',
    'lay_out',
    'part_piece',
    'pieces',
]

DECIMALS = 3
"""紙版的座標存到小數第幾位（公釐）。

攤平用到的數學函式庫會依處理器走不同的路徑，算出來的座標最後幾位會不同；不捨入的話，
換一台機器檔案就有上千行不同，沒辦法比對。捨入之後絕大多數的座標相同，但剛好落在兩格中間的還是可能差一格，
所以跨機器比對要容許最後一位差 1，不能只比指紋。千分之一公釐遠小於裁切的精度。
"""

SHORTEST = 0.01
"""外形上比這還短的線段併掉（公釐）。遠小於裁切的精度，遠大於座標的捨入。"""

TIE = 1e-6
"""擺正的時候，兩個方向差在這個比例以內就算一樣好。"""

SPECK = 1e-9
"""地圖上比這還小的三角形，找點的時候跳過（平方公釐）。"""

LABEL_LIMIT = 4
"""標號超過幾個字就不放進片名：DXF 的 R12 版圖塊名稱最多 31 個字。"""


@dataclass(frozen=True, slots=True)
class FlatMesh:
    """攤平的網格：楦面地圖上的任何位置，在這一片紙版上是哪裡。

    紙版的外形只是一串點，看不出哪一段是設計檔的哪一條線。之後要做的縫份、剪口、車線、鞋眼都是地圖上的點或線，
    用這個換到紙版上；外形的某一段是哪一條線，也是把那條線換過來就知道。
    """

    positions: Floats
    """每個頂點在紙版上的位置（n×2，公釐）。和 ``Piece.outline`` 同一個座標系，但沒有捨入。"""
    triangles: Ints
    """在紙版上逆時針（朝上的是鞋子的外面）。"""
    charts: tuple[str, ...]
    side: Ints
    """每個三角形在哪一張地圖上（``charts`` 的第幾個）。中底布沒有地圖，是 −1。"""
    corner_uv: Floats
    """每個三角形的三個角在它那張地圖上的位置（m×3×2）。"""

    def from_chart(self, chart: str, uv: Floats, *, tolerance: float = ON_CHART) -> Floats:
        """地圖上的一批點（n×2）在紙版上的位置（n×2，沒有捨入）。

        點要在這一片的範圍裡：離它超過 ``tolerance`` 就丟 ``OutsideChartError``，不往外延伸。

        地圖上的一條線換過來之前要先加密（``shoemaker.last.charts.refine``），理由和換到 3D 一樣：
        地圖上的直線在紙版上是彎的。
        """
        if chart not in self.charts:
            raise CodedError('chart-unknown', 'chart', f'這一片不在 {chart} 的地圖上')
        mine = self.side == self.charts.index(chart)
        corners, triangles = self.corner_uv[mine], self.triangles[mine]
        area = np.linalg.det(np.stack([corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]], axis=1))
        solid = np.abs(area) > SPECK  # 面積幾乎是零的找不出裡外；點落在上面時，旁邊的三角形就在容差裡
        corners, triangles, area = corners[solid], triangles[solid], area[solid]
        turned = area < 0  # 內側的地圖是鏡射的
        corners[turned], triangles[turned] = corners[turned][:, ::-1], triangles[turned][:, ::-1]
        soup = np.arange(3 * len(triangles), dtype=np.int64).reshape(-1, 3)
        found = Locator(corners.reshape(-1, 2), soup, on_edge=ON_EDGE).locate(uv)
        off = np.flatnonzero(found.distance > tolerance)
        if len(off):
            raise OutsideChartError(f'{chart} 的地圖上，這一片的範圍', uv, off, found.distance[off], '公釐')
        return np.asarray(
            np.einsum('ij,ijk->ik', found.weights, self.positions[triangles[found.triangle]]),
            dtype=np.float64,
        )


@dataclass(frozen=True, slots=True, eq=False)
class MarkLine:
    """紙版上的一條設計線。"""

    layer: str
    """哪一種（``shoemaker.pack.marks`` 的 ``MARK_LAYERS``），也是 DXF 的圖層名稱。"""
    source: str
    """設計檔裡的哪一個對象：細節是 ``details.<代號>``，上片的邊線是 ``parts.<上片的代號>``。"""
    path: Floats
    """紙版座標的折線（n×2，公釐，已捨入）。頭尾相接的不重複第一點。"""
    closed: bool = False


@dataclass(frozen=True, slots=True)
class MarkCircle:
    """紙版上的一個圓：要打的孔，或印刷的網點。"""

    layer: str
    source: str
    center: tuple[float, float]
    radius: float


@dataclass(frozen=True, slots=True, eq=False)
class Marks:
    """一片紙版上的設計線：做這一片的時候要照著車、照著打、照著對位的東西。"""

    lines: tuple[MarkLine, ...] = ()
    circles: tuple[MarkCircle, ...] = ()

    def __bool__(self) -> bool:
        return bool(self.lines or self.circles)


@dataclass(frozen=True, slots=True)
class Piece:
    """攤平好的一片。座標的單位是公釐，都在第一象限。"""

    name: str
    """片名：標號、目錄編號、零件代號，只有大寫英數與連字號（例如 ``17-UP-012-STRIP``）。"""
    source: str
    """設計檔裡的哪一個對象（例如 ``parts.part_strip``、``inner.UR-003``）。"""
    code: str | None
    """目錄編號；設計檔還沒指定種類時是 ``None``。"""
    outline: Floats
    """外形（n×2），逆時針，最後一點不重複第一點。"""
    holes: tuple[Floats, ...]
    """挖空的部分，順時針。"""
    center_lines: tuple[Floats, ...]
    """前中線、後中線在這一片上的位置。版師對稱與對位要用它。只到中線為止的零件沒有（中線就是它的邊）。"""
    surface_area: float
    """攤平之前在楦面上的面積（平方公釐）。"""
    flat_area: float
    """攤平之後的面積。"""
    distortion: DistortionSummary
    converged: bool
    """攤平是不是走到座標不再移動為止。``lay_out`` 遇到沒有的會擋下，所以它做出來的一定是 ``True``。"""
    moved: float
    """攤平的最後一輪，移動最多的頂點走了多遠（公釐）：座標離答案還差多少的估計。"""
    flat: FlatMesh
    """攤平的網格：把地圖上的點與線換到這一片紙版上。"""
    marks: Marks = Marks()
    """設計線（``shoemaker.pack.marks.piece_marks`` 算的）。只攤平、還沒畫上去的片是空的。"""


def pieces(space: LastSpace) -> list[Piece]:
    """設計檔的每一片紙版：先是鞋面的零件，再是夾層的硬件，各照代號排。"""
    shoe = space.shoe
    made = [part_piece(space, part_id) for part_id in sorted(shoe['parts'])]
    return made + [inner_piece(space, code) for code in sorted(shoe.get('inner', {}))]


def part_piece(space: LastSpace, part_id: str) -> Piece:
    """一個零件的紙版。"""
    at = f'parts.{part_id}'
    regions = part_regions(space, part_id)
    if wraps_around(space, part_id):
        raise CodedError(
            'pattern-wraps-around',
            at,
            '這一片繞了鞋子一整圈，攤不平；要先切開（通常在後中線），拆成接起來的片',
        )
    part: Mapping[str, Any] = space.shoe['parts'][part_id]
    code = part.get('code')
    label = part.get('label', '')
    numbered = label if re.fullmatch(f'[0-9A-Za-z]{{1,{LABEL_LIMIT}}}', label) else None
    return lay_out(
        cut_sheet(space, regions, at),
        name=_name(numbered, code, part_id.removeprefix('part_')),
        source=at,
        code=code,
    )


def inner_piece(space: LastSpace, code: str) -> Piece:
    """一種夾層硬件的紙版。"""
    return lay_out(inner_sheet(space, code), name=_name(code), source=f'inner.{code}', code=code)


def _name(*words: str | None) -> str:
    return '-'.join(word for word in words if word).upper()


def lay_out(sheet: Sheet, *, name: str, source: str, code: str | None) -> Piece:
    """把一片網格攤平、擺正，取出外形、挖空與中線。

    攤平的模組只知道自己收到一片網格，錯誤說的是第幾個三角形。這裡補上是哪一片（``source``），代號不變。
    """
    try:
        return _laid_out(sheet, name=name, source=source, code=code)
    except CodedError as error:
        if error.at == source:
            raise
        raise CodedError(error.code, source, f'攤不平，{error.at}：{error.message}') from error


def _laid_out(sheet: Sheet, *, name: str, source: str, code: str | None) -> Piece:
    loops = boundary_loops(sheet.triangles)
    # 起點的擺法：第一圈邊界的第一點，和離它最遠的那一點
    rim = sheet.points[loops[0]]
    far = int(np.argmax(np.linalg.norm(rim - rim[0], axis=1)))
    settled = flatten(sheet.points, sheet.triangles, (loops[0][0], loops[0][far]))
    if not settled.converged:
        raise CodedError(
            'pattern-unsettled',
            source,
            f'攤平走了 {settled.iterations} 輪座標還在移動（最後一輪 {settled.moved:.2g} 公釐），尺寸不能相信；'
            '網格裡可能有極細長的三角形',
        )
    flat = settled.positions
    report = distortion(sheet.points, sheet.triangles, flat)
    # 攤平之後圍出最大面積的那一圈是外形，其餘是挖空
    outer = max(loops, key=lambda loop: shapely.Polygon(flat[loop]).area)
    placed = _upright(flat, flat[outer])
    rings = [_clean(placed[loop], closed=True) for loop in loops]
    outline = next(ring for ring, loop in zip(rings, loops, strict=True) if loop is outer)
    return Piece(
        name=name,
        source=source,
        code=code,
        outline=outline,
        holes=tuple(ring for ring in rings if ring is not outline),
        center_lines=tuple(_clean(placed[run], closed=False) for run in _center_runs(sheet)),
        surface_area=sheet.area(),
        flat_area=float(np.abs(triangle_areas(flat, sheet.triangles)).sum()),
        distortion=report.summary(),
        converged=settled.converged,
        moved=settled.moved,
        flat=FlatMesh(placed, sheet.triangles, tuple(sheet.places), sheet.side, sheet.corner_uv),
    )


def _clean(path: Floats, *, closed: bool) -> Floats:
    """捨入到 ``DECIMALS``，並去掉太短的線段（``SHORTEST``），包括捨入之後重複的點。

    裁床與開檔的軟體遇到長度是零或幾乎是零的線段，會當成另一個起點或直接報錯。一段太短時，兩個端點裡拿掉
    對外形影響比較小的那一個，所以轉角會留下。不封閉的線（中線記號）兩頭不動。
    """
    kept = np.round(path, DECIMALS) + 0.0  # 加零讓 −0 變成 0
    fewest = 3 if closed else 2
    while len(kept) > fewest:
        following = np.roll(kept, -1, axis=0)
        length = np.linalg.norm(following - kept, axis=1)
        if not closed:
            length[-1] = np.inf
        shortest = int(np.argmin(length))
        if length[shortest] >= SHORTEST:
            break
        choices = [shortest, (shortest + 1) % len(kept)]
        if not closed:
            choices = [index for index in choices if 0 < index < len(kept) - 1]
        kept = np.delete(kept, min(choices, key=lambda index: _sticks_out(kept, index)), axis=0)
    return kept


def _sticks_out(path: Floats, index: int) -> float:
    """拿掉這一點，外形最多移動多少：它離「前一點到後一點」那條直線段多遠。"""
    before, here, after = path[index - 1], path[index], path[(index + 1) % len(path)]
    return float(shapely.distance(shapely.Point(here), shapely.LineString([before, after])))


def _upright(flat: Floats, outline: Floats) -> Floats:
    """轉到外接長方形面積最小的方向，長邊朝 x，左下角在原點。

    用外接長方形而不是頂點的主軸：主軸會被頂點的疏密帶歪，頂點擠在哪一邊，紙版就往哪一邊斜。

    對稱的外形有好幾個方向一樣好（正方形轉四分之一圈、三角形貼著任何一邊）。一樣好的裡面選轉得最少的，
    轉得一樣多的選逆時針的；「一樣」都留容差，座標差在最後幾位（換一台機器就會）時才不會換到另一個方向。
    """
    hull = shapely.get_coordinates(shapely.convex_hull(shapely.MultiPoint(outline)))[:-1]
    sides = np.diff(np.vstack([hull, hull[:1]]), axis=0)
    length = np.linalg.norm(sides, axis=1)
    sides = sides[length > TIE * length.max()] / length[length > TIE * length.max()][:, None]
    # 面積最小的外接長方形一定有一邊貼著凸包的一邊
    across = np.stack([-sides[:, 1], sides[:, 0]], axis=1)
    wide, high = np.ptp(hull @ sides.T, axis=0), np.ptp(hull @ across.T, axis=0)
    size = float(length.max())
    best = wide * high <= (wide * high).min() + TIE * size * size
    along = np.concatenate(
        [sides[best & (wide >= high - TIE * size)], across[best & (high >= wide - TIE * size)]]
    )
    # 長邊沒有頭尾，所以每個方向都取轉得比較少的那一頭：角度在 −90 到 90 度之間，剛好垂直的算 90
    angle = np.arctan2(along[:, 1], along[:, 0])
    angle = np.pi / 2 - np.mod(np.pi / 2 - angle + TIE, np.pi) + TIE
    least = np.abs(angle) <= np.abs(angle).min() + TIE
    turn = float(angle[least].max())
    spin = np.array([[np.cos(turn), -np.sin(turn)], [np.sin(turn), np.cos(turn)]])
    return np.asarray(flat @ spin - (outline @ spin).min(axis=0), dtype=np.float64)


def _center_runs(sheet: Sheet) -> Iterable[list[int]]:
    """跨過中線的零件，中線上的頂點依序連成幾段。中線被挖空切斷時分成兩段。

    中線就是兩張地圖相接的地方：一條邊兩側的三角形在不同的地圖上，它就在中線上。只看「兩端都在中線上」不夠：
    中線彎的地方，鞋楦有三個角都在中線上的三角形，它有一條邊是跳過中間那個頂點的捷徑。
    中線剛好是零件的邊時只有一側有三角形，不用畫。
    """
    start = sheet.triangles.reshape(-1)
    end = np.roll(sheet.triangles, -1, axis=1).reshape(-1)
    side = np.repeat(sheet.side, 3)
    size = len(sheet.points)
    forward, backward = start * size + end, end * size + start
    order = np.argsort(forward, kind='stable')
    place = np.minimum(np.searchsorted(forward[order], backward), len(order) - 1)
    opposite = order[place]
    crossing = (forward[opposite] == backward) & (side != side[opposite]) & (start < end)
    after: dict[int, list[int]] = {}
    center = np.stack([start, end], axis=1)[crossing]
    pairs: list[list[int]] = center[np.lexsort((center[:, 1], center[:, 0]))].tolist()
    for a, b in pairs:
        after.setdefault(a, []).append(b)
        after.setdefault(b, []).append(a)
    ends = sorted(vertex for vertex, near in after.items() if len(near) == 1)
    seen: set[int] = set()
    for first in ends:
        if first in seen:
            continue
        run = [first]
        seen.add(first)
        while following := [vertex for vertex in after[run[-1]] if vertex not in seen]:
            run.append(following[0])
            seen.add(following[0])
        yield run
