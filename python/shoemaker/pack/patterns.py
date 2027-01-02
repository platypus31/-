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
from shoemaker.mesh import Floats, boundary_loops, triangle_areas
from shoemaker.shared import constants
from shoemaker.shoe.regions import part_regions, wraps_around
from shoemaker.shoe.space import LastSpace

__all__ = ['DECIMALS', 'Piece', 'inner_piece', 'lay_out', 'part_piece', 'pieces']

DECIMALS = 3
"""紙版的座標存到小數第幾位（公釐）。

攤平用到的數學函式庫會依處理器走不同的路徑，算出來的座標差在 1e-10 公釐上下；不捨入的話，
換一台機器檔案就有上千行不同，沒辦法比對。千分之一公釐遠小於裁切的精度。
"""

LABEL_LIMIT = 4
"""標號超過幾個字就不放進片名：DXF 的 R12 版圖塊名稱最多 31 個字。"""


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
    rings = [np.round(placed[loop], DECIMALS) for loop in loops]
    outline = next(ring for ring, loop in zip(rings, loops, strict=True) if loop is outer)
    return Piece(
        name=name,
        source=source,
        code=code,
        outline=outline,
        holes=tuple(ring for ring in rings if ring is not outline),
        center_lines=tuple(np.round(placed[run], DECIMALS) for run in _center_runs(sheet)),
        surface_area=sheet.area(),
        flat_area=float(np.abs(triangle_areas(flat, sheet.triangles)).sum()),
        distortion=report.summary(),
        converged=settled.converged,
        moved=settled.moved,
    )


def _upright(flat: Floats, outline: Floats) -> Floats:
    """轉到外接長方形面積最小的方向，長邊朝 x，左下角在原點。

    用外接長方形而不是頂點的主軸：主軸會被頂點的疏密帶歪，頂點擠在哪一邊，紙版就往哪一邊斜。
    """
    box = shapely.get_coordinates(shapely.minimum_rotated_rectangle(shapely.Polygon(outline)))
    sides = np.diff(box[:3], axis=0)
    along = sides[int(np.argmax(np.linalg.norm(sides, axis=1)))]
    along = along / np.linalg.norm(along)
    if along[0] < 0 or (along[0] == 0 and along[1] < 0):
        along = -along
    turned = flat @ np.array([[along[0], -along[1]], [along[1], along[0]]])
    low = (outline @ np.array([[along[0], -along[1]], [along[1], along[0]]])).min(axis=0)
    return np.asarray(turned - low, dtype=np.float64)


def _center_runs(sheet: Sheet) -> Iterable[list[int]]:
    """跨過中線的零件，中線上的頂點依序連成幾段。中線被挖空切斷時分成兩段。"""
    sides = [place.ids for place in sheet.places.values()]
    if len(sides) < len(constants().charts):
        return
    shared = np.intersect1d(sides[0], sides[1])
    on_center = np.zeros(len(sheet.points), dtype=bool)
    on_center[shared] = True
    edges = np.sort(
        np.concatenate([sheet.triangles[:, [0, 1]], sheet.triangles[:, [1, 2]], sheet.triangles[:, [2, 0]]]),
        axis=1,
    )
    # 中線裡面的邊兩側各有一個三角形，所以出現兩次；中線剛好是零件的邊時只有一次，不用畫
    edges, counts = np.unique(edges[on_center[edges].all(axis=1)], axis=0, return_counts=True)
    after: dict[int, list[int]] = {}
    for a, b in edges[counts == 2].tolist():
        after.setdefault(a, []).append(b)
        after.setdefault(b, []).append(a)
    ends = sorted(vertex for vertex, near in after.items() if len(near) == 1)
    seen: set[int] = set()
    for start in ends:
        if start in seen:
            continue
        run = [start]
        seen.add(start)
        while following := [vertex for vertex in after[run[-1]] if vertex not in seen]:
            run.append(following[0])
            seen.add(following[0])
        yield run
