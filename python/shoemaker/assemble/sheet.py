"""一片材料：楦面地圖上的一塊範圍變成貼著鞋楦的網格，再長出厚度。

鞋面的零件、夾層的硬襯都是這樣來的，攤平成紙版用的也是同一片網格，所以做法只寫在這一個地方：

1. ``cut_sheet``：拿地圖的三角形和範圍取交集。整個在範圍裡的三角形原樣留下，被邊界切到的只留裡面那一塊。
   地圖和楦面是同一組三角形，每個點都用它所在的三角形換成 3D，所以這一片確實貼在鞋楦上。
   會疊在一起的幾片用 ``cut_together`` 一起切、``pick_sheet`` 各自挑，三角形才對得上，疊起來才不會穿過去。
2. ``thicken``：每個頂點沿著鞋楦的法線往外推，裡面一層、外面一層，邊上圍一圈，成為封閉的實體。

**兩張地圖在中線上要接得起來。** 兩邊的三角形在中線上共用同一批頂點，但其中一邊可能多切了一刀
（一起切的別的零件只到中線），那個點在另一邊沒有對應的頂點，網格就裂開一條看不見的縫。
所以切完之後把兩邊在中線上的頂點補成一樣的；補完還有縫就丟錯誤，不讓裂開的網格流到重量與紙版去。

代號（位置由呼叫端給，例如 ``parts.part_vamp``）：

| 代號 | 意思 |
|---|---|
| ``sheet-off-chart`` | 範圍有一處超出楦面地圖，超過設計檔座標的精度 |
| ``sheet-split`` | 幾片一起切開之後，挑出來的面積和原來的不一樣 |
| ``sheet-broken`` | 網格接不起來：只在一個點相接，或中間有裂縫 |
| ``sheet-thickness`` | 厚度不是正數 |
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

import numpy as np
import shapely
from numpy.typing import NDArray

from shoemaker.errors import CodedError
from shoemaker.last.charts import ON_CHART, Chart
from shoemaker.mesh import (
    Floats,
    Ints,
    boundary_loops,
    signed_volume,
    triangle_areas,
    triangle_keys,
    weld,
)
from shoemaker.shared import constants
from shoemaker.shoe.regions import Region
from shoemaker.shoe.space import LastSpace

__all__ = [
    'EDGE',
    'INSIDE',
    'MARGIN',
    'OUTSIDE',
    'Place',
    'Sheet',
    'Solid',
    'Textured',
    'Tiles',
    'cut_sheet',
    'cut_together',
    'pick_sheet',
    'thicken',
]

WELD = 1e-6
"""兩個頂點在 3D 相距這麼近就是同一個（公釐）。"""

ON_LINE = 1e-7
"""離中線這麼近就是在中線上（公釐）。"""

MARGIN = 1e-3
"""一起切的時候，線的範圍比地圖往外多這麼一圈（公釐）。多出來的在換成三角形時照地圖切掉。"""

FUSE = 5e-5
"""一起切的時候，兩個頂點在地圖上相距這麼近就併成一個（公釐）。

不同零件的線常常幾乎重合（兩片的斜坡沿著同一條邊），夾出來的縫窄到浮點數分不清楚。比這還窄的縫直接合起來。
它遠小於紙版的精度（千分之一公釐）。
"""

SEAM = 1e-4
"""比這還窄的裂縫縫起來（公釐）。是 ``FUSE`` 的兩倍：併頂點最多讓一條邊的兩端各移動這麼多。"""

SEAM_ROUNDS = 8
"""最多縫幾輪。一輪會把所有找得到的縫都縫一次，通常一兩輪就好。"""

OUTSIDE, INSIDE, EDGE = 0, 1, 2
"""實體的三角形屬於哪一面：朝外的面、貼著底下的面、側邊。"""


@dataclass(frozen=True, slots=True)
class Place:
    """一片網格在某張地圖上的頂點。"""

    ids: Ints
    """頂點在這片網格裡的編號。"""
    uv: Floats
    """同一個頂點在這張地圖上的位置。中線上的頂點在兩張地圖上各有一個位置。"""


@dataclass(frozen=True, slots=True)
class Sheet:
    """貼在鞋楦上的一片，還沒有厚度。"""

    points: Floats
    """每個頂點在楦面上的位置（n×3，公釐）。"""
    normals: Floats
    """鞋楦在那裡朝外的單位法線。"""
    triangles: Ints
    """從外面看是逆時針。"""
    places: Mapping[str, Place]
    """每張地圖上有哪些頂點。"""
    side: Ints
    """每個三角形在第幾張地圖上（``places`` 的順序）。沒有地圖的（中底布）是 −1。"""
    corner_uv: Floats
    """每個三角形的三個角在**它自己那張地圖**上的位置（m×3×2）。中線上的頂點在兩張地圖上的座標差好幾公釐，
    所以座標跟著三角形的角走，不跟著頂點走。"""

    def evaluate(self, height: Callable[[str, Floats], Floats]) -> Floats:
        """每個頂點的高度。``height(地圖, uv)`` 回傳一批位置離楦面多高。

        中線上的頂點兩張地圖各算一次、取高的：底下那片如果只在中線的一側，
        上面那片在中線上就要已經爬到它上面，不然它的邊會從中線那裡穿出來。
        """
        found = np.full(len(self.points), -np.inf)
        for chart, place in self.places.items():
            with np.errstate(invalid='ignore'):  # 厚度不是數字時留著，thicken 會說出來
                np.maximum.at(found, place.ids, height(chart, place.uv))
        return found

    def area(self) -> float:
        """貼在楦面上的面積（平方公釐）。"""
        return float(triangle_areas(self.points, self.triangles).sum())


@dataclass(frozen=True, slots=True)
class Textured:
    """一塊實體，中線上的頂點拆開之後的樣子。三角形的個數與順序和 ``Solid`` 一樣。"""

    points: Floats
    triangles: Ints
    uv: Floats
    """每個頂點的紋理座標（n×2，公釐）。"""
    vertex: Ints
    """每個頂點是 ``Solid`` 的第幾個。"""


@dataclass(frozen=True, slots=True)
class Solid:
    """一塊有厚度的實體。它是封閉的，體積才有意義。"""

    points: Floats
    triangles: Ints
    faces: Ints
    """每個三角形在哪一面：``OUTSIDE``、``INSIDE``、``EDGE``。"""
    corner_uv: Floats
    """每個三角形的三個角在地圖上的位置（m×3×2，公釐），布料的紋理照這個座標鋪。

    座標跟著三角形的角走，不跟著頂點走：中線上的頂點兩側共用（網格才封閉、體積才有意義），
    在兩張地圖上的座標卻差好幾公釐。要一個頂點一組座標的用 ``textured``。
    """

    def volume(self) -> float:
        """體積（立方公釐）。"""
        return signed_volume(self.points, self.triangles)

    def outer_area(self) -> float:
        """朝外那一面的面積（平方公釐）。"""
        return float(triangle_areas(self.points, self.triangles[self.faces == OUTSIDE]).sum())

    def textured(self) -> Textured:
        """一個頂點一組紋理座標的網格，給 3D 檔與算圖用：座標不只一組的頂點（中線上的）拆成幾份。

        紋理座標只從這裡取。拆開之後網格在中線上不再相連，不能拿來算體積；頂點的順序固定。
        """
        vertex = self.triangles.reshape(-1)
        uv = self.corner_uv.reshape(-1, 2)
        # 同一個頂點在同一張地圖上的座標是同一個數字，所以直接比相等
        corners, copy = np.unique(np.column_stack([vertex, uv]), axis=0, return_inverse=True)
        original = corners[:, 0].astype(np.int64)
        return Textured(
            points=self.points[original],
            triangles=copy.reshape(-1, 3).astype(np.int64),
            uv=corners[:, 1:],
            vertex=original,
        )


# ── 切 ────────────────────────────────────────────────────────────────────────


def cut_sheet(space: LastSpace, regions: Mapping[str, Region], at: str) -> Sheet:
    """把地圖上的範圍切成一片貼著鞋楦的網格。``at`` 是錯誤訊息裡怎麼稱呼這一片。

    單獨的一片用這個（硬襯、紙版）。會和別的片疊在一起的，用 ``cut_together``。
    """
    flats: dict[str, Floats] = {}
    for name in constants().charts:
        if name in regions:
            _check_on_chart(space, name, regions[name], at)
            cells = _Cells(space.charts.charts[name])
            flats[name] = np.vstack([cells.within(piece) for piece in _polygons(regions[name])])
    if not flats:
        raise CodedError('sheet-broken', at, '沒有任何範圍')
    shared = _share_center_points(space, flats)
    return _joined(space, {name: flat for name, (flat, _) in shared.items()}, at)


@dataclass(frozen=True, slots=True)
class Tiles:
    """一張地圖切成的小三角形。幾片疊在一起的零件都從這裡挑自己範圍裡的那些。"""

    inside: Floats
    """所有的線把地圖分成幾塊，一個零件在一塊裡不是全有就是全無。這是每一塊裡面的一個點（n×2），
    用來問這一塊在不在零件裡。"""
    flat: Floats
    """小三角形（m×3×2，地圖座標，逆時針）。"""
    face: Ints
    """每個小三角形在哪一塊。"""


def cut_together(
    space: LastSpace, regions: Mapping[str, Sequence[Region]], lines: Mapping[str, Sequence[shapely.Geometry]]
) -> dict[str, Tiles]:
    """幾片會疊在一起的零件，用同一套線切開地圖：每張地圖上所有零件的邊，加上另外給的線（``lines``）。

    為什麼要一起切：兩片的高度都只在頂點上算，頂點之間是平的。各切各的，兩片的三角形對不上，
    頂點上量起來上面那片比較高，三角形中間仍然可能穿過去。用同一套三角形，只要每個頂點上都比較高，
    整個三角形就都比較高。

    ``regions`` 與 ``lines`` 是每張地圖上的形狀與線；回傳的給 ``pick_sheet`` 挑。超出地圖的部分在挑的時候擋。
    """
    found: dict[str, Tiles] = {}
    for name in constants().charts:
        shapes = regions.get(name, ())
        if not shapes:
            continue
        drawn = [shape.boundary for shape in shapes] + list(lines.get(name, ()))
        outline = space.outline(name)
        frame = shapely.boundary(shapely.buffer(outline, MARGIN, join_style='mitre'))
        net = shapely.union_all([frame, *_past_the_rim(outline, drawn)])
        faces = np.asarray(shapely.get_parts(shapely.polygonize([net])))
        # 問一塊屬於誰，要拿它在地圖裡面的點來問：貼著外圍的細長塊可能大半在外面那一圈
        on_chart = shapely.intersection(faces, outline)
        faces, on_chart = faces[shapely.area(on_chart) > 0], on_chart[shapely.area(on_chart) > 0]
        largest = [max(shapely.get_parts(piece), key=shapely.area) for piece in on_chart]
        inside = shapely.get_coordinates(shapely.point_on_surface(largest))
        used = np.any([shapely.contains_xy(shape, inside) for shape in shapes], axis=0)
        cells = _Cells(space.charts.charts[name])
        pieces = [cells.within(face) for face in faces[used]]
        owner = np.repeat(np.arange(len(pieces)), [len(piece) for piece in pieces])
        found[name] = Tiles(inside[used], np.vstack(pieces), owner.astype(np.int64))
    fused = _fused(space, {name: tiles.flat for name, tiles in found.items()})
    # 一片零件在中線上多切的那幾刀，另一張地圖上也要有
    shared = _share_center_points(space, {name: flat for name, (flat, _) in fused.items()})
    return {
        name: Tiles(tiles.inside, shared[name][0], tiles.face[fused[name][1]][shared[name][1]])
        for name, tiles in found.items()
    }


def _fused(space: LastSpace, flats: Mapping[str, Floats]) -> dict[str, tuple[Floats, Ints]]:
    """把擠在一起的頂點（相距不到 ``FUSE``）併成一個，丟掉因此壓扁的三角形。

    兩條線幾乎重合、或線幾乎壓在鞋楦三角形的頂點上時，會留下一堆極小的三角形。它們對形狀
    沒有影響，卻會讓合併頂點的時候有的併、有的不併。在這裡一次併乾淨，而且是整雙一起，
    所以疊在一起的兩片仍然用同一批頂點。

    中線上的頂點另外處理：併到中線上的同一個比例，兩張地圖才會得到同一個 3D 位置。
    回傳每張地圖剩下的三角形，以及各自是原本的第幾個。
    """
    corners = {name: flat.reshape(-1, 2).copy() for name, flat in flats.items()}
    settled = {name: np.zeros(len(uv), dtype=bool) for name, uv in corners.items()}
    for line, sides in constants().line_charts.items():
        if len(sides) < 2:
            continue
        data = space.charts.lines[line]
        walked = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(data.points, axis=0), axis=1))])
        stops = list(walked)  # 鞋楦自己的頂點不動，別人併到它們上面
        found: dict[str, tuple[Ints, Floats]] = {}
        for side in sides:
            if side not in corners:
                continue
            border = space.line_on_chart(line, side)
            path = shapely.LineString(border)
            dots = np.asarray(shapely.points(corners[side]))
            near = np.flatnonzero(shapely.dwithin(path, dots, FUSE))
            on_chart = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(border, axis=0), axis=1))])
            found[side] = (near, np.interp(shapely.line_locate_point(path, dots[near]), on_chart, walked))
        for place in np.unique(np.concatenate([places for _, places in found.values()] or [walked])):
            if np.abs(np.array(stops) - place).min() > FUSE:
                stops.append(float(place))
        ordered = np.sort(np.array(stops))
        for side, (near, places) in found.items():
            nearest = ordered[np.argmin(np.abs(places[:, None] - ordered[None]), axis=1)]
            border = space.line_on_chart(line, side)
            corners[side][near] = np.stack(
                [np.interp(nearest, walked, border[:, k]) for k in range(2)], axis=1
            )
            settled[side][near] = True
    result: dict[str, tuple[Floats, Ints]] = {}
    for name, uv in corners.items():
        # 併的時候留編號最小的那一個，所以把中線上的排前面：併到別人那裡就離開中線了
        order = np.argsort(~settled[name], kind='stable')
        number = np.empty(len(uv), dtype=np.int64)
        number[order] = np.arange(len(uv))
        vertices, _, remap = weld(uv[order], number.reshape(-1, 3), FUSE)
        triangles = remap[number].reshape(-1, 3)
        kept = np.flatnonzero((triangles != np.roll(triangles, -1, axis=1)).all(axis=1))
        result[name] = (vertices[triangles[kept]], kept)
    return result


def pick_sheet(space: LastSpace, tiles: Mapping[str, Tiles], regions: Mapping[str, Region], at: str) -> Sheet:
    """從一起切好的小三角形裡，挑出一個零件範圍裡的，成為一片網格。"""
    flats: dict[str, Floats] = {}
    for name, region in regions.items():
        _check_on_chart(space, name, region, at)
        mine = np.flatnonzero(shapely.contains_xy(region, tiles[name].inside))
        flat = tiles[name].flat[np.isin(tiles[name].face, mine)]
        lost = region.area - float(_doubled(flat).sum() / 2)
        # 容許整圈邊都差一個座標精度（超出地圖的已經擋掉，最多也只有這麼多）
        if abs(lost) > ON_CHART * region.length:
            raise CodedError(
                'sheet-split', at, f'{name} 的地圖切開之後，這一片的面積差了 {lost:.3g} 平方公釐'
            )
        flats[name] = flat
    return _joined(space, flats, at)


def _past_the_rim(outline: shapely.Polygon, drawn: Sequence[shapely.Geometry]) -> list[shapely.LineString]:
    """整理要拿來切地圖的線，讓它們一路畫到地圖外面那一圈。

    停在地圖外圍上的線，端點和外圍會差在浮點數的最後一位，可能差一點點沒碰到，那一塊就圍不起來。
    所以從端點垂直往外多畫一段，超過外面那一圈；沿著外圍走的那幾段和外圍是同一條線，拿掉。
    """
    rim = shapely.get_coordinates(shapely.orient_polygons(outline).exterior)
    start, along = rim[:-1], np.diff(rim, axis=0)
    length = np.linalg.norm(along, axis=1)
    # 外圍逆時針繞，右手邊是外面
    outward = np.stack([along[:, 1], -along[:, 0]], axis=1) / length[:, None]

    def beyond(end: Floats) -> Floats | None:
        """端點在外圍上的話，往外 ``2 × MARGIN`` 的位置。"""
        ratio = np.clip(((end - start) * along).sum(axis=1) / length**2, 0, 1)
        gap = np.linalg.norm(end - start - ratio[:, None] * along, axis=1)
        side = int(np.argmin(gap))
        return end + outward[side] * 2 * MARGIN if gap[side] < 2 * ON_LINE else None

    along_rim = outline.exterior.buffer(ON_LINE, quad_segs=2)
    found: list[shapely.LineString] = []
    for line in shapely.get_parts(shapely.difference(np.asarray(drawn, dtype=object), along_rim)):
        for part in shapely.get_parts(line):
            points = shapely.get_coordinates(part)
            if part.geom_type != 'LineString' or len(points) < 2:
                continue
            first, last = beyond(points[0]), beyond(points[-1])
            pieces = [points if point is None else point[None] for point in (first, None, last)]
            pieces = [
                piece
                for piece, keep in zip(pieces, (first is not None, True, last is not None), strict=True)
                if keep
            ]
            found.append(shapely.LineString(np.vstack(pieces)))
    return found


def _check_on_chart(space: LastSpace, name: str, region: Region, at: str) -> None:
    """範圍不能超出地圖：切的時候只會留下地圖裡面的部分，超出去的會不見。

    看的是超出**多遠**，不是多大一塊：又窄又深的一塊面積很小，但零件的外形就是少了那一塊。
    容許的是設計檔座標的捨入（``ON_CHART``），和 ``LastSpace.off_chart`` 同一個數字。
    """
    beyond = region.difference(space.outline(name))
    # 邊和楦底線重合的零件，相減的結果會留下寬度在 1e-12 上下的碎片；它們的距離一樣量得到，會過門檻
    corners = shapely.get_coordinates(beyond.segmentize(1.0))
    if len(corners) == 0:
        return
    distance = np.asarray(shapely.distance(space.outline(name), shapely.points(corners)))
    worst = int(np.argmax(distance))
    if distance[worst] > ON_CHART:
        where = '、'.join(f'{value:.2f}' for value in corners[worst])
        raise CodedError(
            'sheet-off-chart',
            at,
            f'有 {beyond.area:.3g} 平方公釐超出 {name} 的地圖（不在鞋楦的鞋面上），'
            f'最遠的在（{where}），超出 {distance[worst]:.3g} 公釐',
        )


def _polygons(geometry: shapely.Geometry) -> list[shapely.Polygon]:
    """交集的結果裡所有的多邊形。只碰到一個點或一條線的部分不算。"""
    if isinstance(geometry, shapely.Polygon):
        return [] if geometry.is_empty else [geometry]
    if isinstance(geometry, shapely.MultiPolygon | shapely.GeometryCollection):
        return [polygon for child in geometry.geoms for polygon in _polygons(child)]
    return []


def _doubled(flat: Floats) -> Floats:
    """平面上每個三角形面積的兩倍，逆時針為正。"""
    first, second = flat[:, 1] - flat[:, 0], flat[:, 2] - flat[:, 0]
    return np.asarray(first[:, 0] * second[:, 1] - first[:, 1] * second[:, 0], dtype=np.float64)


class _Cells:
    """一張地圖的三角形，可以很快找出碰到某個形狀的是哪幾個。"""

    def __init__(self, chart: Chart) -> None:
        self._corners = chart.uv[chart.triangles]
        self._cells = np.asarray(shapely.polygons(self._corners))
        self._tree = shapely.STRtree(self._cells)

    def within(self, region: shapely.Polygon) -> Floats:
        """範圍切成三角形（m×3×2，地圖座標，逆時針）。"""
        shapely.prepare(region)
        near = np.sort(self._tree.query(region, predicate='intersects'))  # 照編號排，結果才固定
        whole = shapely.contains(region, self._cells[near])
        pieces = [self._corners[near[whole]]]
        for overlap in shapely.intersection(region, self._cells[near[~whole]]):
            for polygon in _polygons(overlap):
                # 再小的碎片都留著：丟掉的話，它兩側的三角形就接不起來
                for triangle in shapely.constrained_delaunay_triangles(polygon).geoms:
                    pieces.append(shapely.get_coordinates(triangle)[None, :3])
        flat = np.vstack(pieces)
        turned = _doubled(flat) < 0
        flat[turned] = flat[turned][:, ::-1]
        return flat


# ── 兩張地圖接起來 ────────────────────────────────────────────────────────────


def _share_center_points(space: LastSpace, flats: Mapping[str, Floats]) -> dict[str, tuple[Floats, Ints]]:
    """一張地圖在中線上有的頂點，另一張也要有：沒有的就把那個三角形切成兩個。

    回傳每張地圖切完的三角形，以及各自是從原本的第幾個切出來的。
    """
    result = dict(flats)
    origin = {name: np.arange(len(flat), dtype=np.int64) for name, flat in flats.items()}
    for line, sides in constants().line_charts.items():
        if len(sides) < 2 or not all(side in result for side in sides):
            continue
        t = space.charts.lines[line].t
        stops: dict[str, Floats] = {}
        for side in sides:
            border = space.line_on_chart(line, side)
            walked = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(border, axis=0), axis=1))])
            path = shapely.LineString(border)
            dots = np.asarray(shapely.points(result[side].reshape(-1, 2)))
            near = dots[shapely.dwithin(path, dots, ON_LINE)]
            # 內插的自變數要一直變大，所以中線要沒有長度是零的小段：中線的每一小段都是地圖上某個三角形的邊，
            # 而讀鞋楦套件時檢查過地圖的三角形都有面積
            stops[side] = np.unique(np.interp(shapely.line_locate_point(path, near), walked, t))
        everywhere = np.unique(np.concatenate(list(stops.values())))
        for side in sides:
            border = space.line_on_chart(line, side)
            places = np.stack([np.interp(everywhere, t, border[:, k]) for k in range(2)], axis=1)
            # 只有一整條邊在中線上的三角形才可能要切；先挑出來，不用每個點都看過整張地圖
            on_line = shapely.dwithin(
                shapely.LineString(border), shapely.points(result[side].reshape(-1, 2)), ON_LINE
            )
            touching = np.asarray(on_line).reshape(-1, 3).sum(axis=1) >= 2
            cut, source = _with_points(result[side][touching], places)
            rows = np.concatenate([np.flatnonzero(~touching), np.flatnonzero(touching)[source]])
            order = np.argsort(rows, kind='stable')
            result[side] = np.concatenate([result[side][~touching], cut])[order]
            origin[side] = origin[side][rows[order]]
    return {name: (flat, origin[name]) for name, flat in result.items()}


def _with_points(flat: Floats, points: Floats) -> tuple[Floats, Ints]:
    """讓這些點成為頂點：點落在某個三角形的邊的中間時，從那個點把三角形切成兩個。

    已經是頂點的不動。只用在地圖的邊界上，所以一個點最多切到一個三角形。
    另外回傳每個三角形是從原本的第幾個切出來的。
    """
    source = np.arange(len(flat), dtype=np.int64)
    for point in points:
        start = flat
        along = np.roll(flat, -1, axis=1) - start
        # 多邊形切三角形偶爾會多出兩個角重合的（合併頂點時會丟掉）；它的邊沒有「中間」，不會被切到
        length = np.maximum(np.linalg.norm(along, axis=2), np.finfo(np.float64).tiny)
        offset = point - start
        walked = (offset * along).sum(axis=2) / length
        aside = np.abs(along[:, :, 0] * offset[:, :, 1] - along[:, :, 1] * offset[:, :, 0]) / length
        hit = np.argwhere((aside < ON_LINE) & (walked > WELD) & (walked < length - WELD))
        if len(hit) == 0:
            continue
        row, corner = (int(value) for value in hit[0])
        a, b, c = (flat[row, (corner + step) % 3] for step in range(3))
        halves = np.array([[a, point, c], [point, b, c]])
        flat = np.concatenate([flat[:row], halves, flat[row + 1 :]])
        source = np.insert(source, row, source[row])
    return flat, source


def _joined(space: LastSpace, flats: Mapping[str, Floats], at: str) -> Sheet:
    """每張地圖上互不相干的三角形換到 3D，合併重合的頂點，成為一片網格。"""
    corners: dict[str, Floats] = {}
    for name, flat in flats.items():
        # 內側的地圖是鏡射的：地圖上逆時針的三角形從外面看是順時針，要轉回來。整張地圖都同一個方向，看一個就知道
        chart = space.charts.charts[name]
        corner = chart.triangles[0]
        sides = chart.points[corner[1:]] - chart.points[corner[0]]
        outward = float(np.cross(sides[0], sides[1]) @ chart.normals[corner].sum(axis=0))
        corners[name] = (flat if outward > 0 else flat[:, ::-1]).reshape(-1, 2)
    points = np.vstack([space.lookup[name].to_3d_many(uv) for name, uv in corners.items()])
    normals = np.vstack([space.lookup[name].normals_many(uv) for name, uv in corners.items()])
    soup = np.arange(len(points), dtype=np.int64).reshape(-1, 3)
    vertices, _, remap = weld(points, soup, WELD)
    _, first_copy = np.unique(remap, return_index=True)
    triangles = remap[soup]
    side = np.repeat(np.arange(len(corners), dtype=np.int64), [len(uv) // 3 for uv in corners.values()])
    whole = (triangles != np.roll(triangles, -1, axis=1)).all(axis=1)  # 合併之後兩個角相同的，沒有面積
    triangles, side = triangles[whole], side[whole]
    folded = _folded(triangles, len(vertices))
    triangles, side = triangles[~folded], side[~folded]

    # 每個頂點在每張地圖上的位置。中線上的頂點兩張都有，其他的只有一張，另一張留 NaN
    on_chart = np.full((len(corners), len(vertices), 2), np.nan)
    begin = 0
    for number, uv in enumerate(corners.values()):
        ids, copy = np.unique(remap[begin : begin + len(uv)], return_index=True)
        on_chart[number, ids] = uv[copy]
        begin += len(uv)
    triangles, side = _zipped(vertices, triangles, side, on_chart)
    _check_whole(vertices, triangles, at)

    used, packed = np.unique(triangles, return_inverse=True)  # 去掉沒有三角形用到的頂點
    triangles = packed.reshape(-1, 3).astype(np.int64)
    on_chart, first_copy = on_chart[:, used], first_copy[used]
    places: dict[str, Place] = {}
    for number, name in enumerate(corners):
        ids = np.unique(triangles[side == number])
        places[name] = Place(ids, on_chart[number, ids])
    return Sheet(
        points=vertices[used],
        normals=normals[first_copy],
        triangles=triangles,
        places=places,
        side=side,
        corner_uv=on_chart[side[:, None], triangles],
    )


def _folded(triangles: Ints, vertex_count: int) -> NDArray[np.bool_]:
    """哪些三角形是對摺的一對：同樣三個頂點、一正一反，疊在一起等於沒有。

    兩條線交在離頂點不到 ``WELD`` 的地方時，合併頂點會把旁邊極小的三角形拉到翻面，和它的鄰居疊成一對。
    整對拿掉，兩側的三角形剛好接起來。
    """
    keys = triangle_keys(triangles, vertex_count)
    # 三個編號由小到大繞是正的還是反的
    a, b, c = triangles.T
    positive = ((a < b).astype(np.int64) + (b < c) + (c < a)) == 2
    both = np.intersect1d(keys[positive], keys[~positive])
    return np.asarray(np.isin(keys, both), dtype=np.bool_)


def _zipped(points: Floats, triangles: Ints, side: Ints, on_chart: Floats) -> tuple[Ints, Ints]:
    """把細到看不見的裂縫縫起來。

    一條線幾乎壓在鞋楦的三角形的邊上時，一側的三角形在線的端點多了一個頂點，另一側算出來的那一小塊
    面積是零、不見了，網格就裂開一條兩側重合的縫。找出停在別人邊上的頂點，從那裡把對面的三角形切成兩個。

    只縫寬度在 ``SEAM`` 以內的；真的缺了一塊的不會動，留給 ``_check_whole`` 擋下。

    ``side`` 是每個三角形在第幾張地圖，切出來的跟著原本的那一個。縫在中線上時，補進去的頂點可能在這張地圖上
    還沒有位置：照它在那條邊上的比例填進 ``on_chart``。
    """
    for _ in range(SEAM_ROUNDS):
        if _problem(points, triangles) is None:
            break
        start = triangles.reshape(-1)
        end = np.roll(triangles, -1, axis=1).reshape(-1)
        size = len(points)
        lonely = np.flatnonzero(~np.isin(end * size + start, start * size + end))
        loose = np.unique(start[lonely])  # 沒有對面的邊的頂點，才可能停在別人的邊上
        a, along = points[start[lonely]], points[end[lonely]] - points[start[lonely]]
        length = np.linalg.norm(along, axis=1)
        offset = points[loose][None] - a[:, None]
        walked = np.einsum('eva,ea->ev', offset, along) / length[:, None]
        aside = np.linalg.norm(offset - (walked / length[:, None])[:, :, None] * along[:, None], axis=2)
        hit = (aside < SEAM) & (walked > WELD) & (walked < length[:, None] - WELD)
        pieces: list[Ints] = []
        owners: list[Ints] = []
        split = np.zeros(len(triangles), dtype=bool)
        for edge in np.flatnonzero(hit.any(axis=1)):
            row, corner = divmod(int(lonely[edge]), 3)
            if split[row]:  # 同一個三角形有兩條邊要切的，下一輪再切另一條
                continue
            split[row] = True
            order = np.argsort(walked[edge][hit[edge]], kind='stable')
            stops = loose[hit[edge]][order]
            first, second, third = (int(triangles[row, (corner + step) % 3]) for step in range(3))
            chain = np.array([first, *stops.tolist(), second], dtype=np.int64)
            pieces.append(np.stack([chain[:-1], chain[1:], np.full(len(chain) - 1, third)], axis=1))
            owners.append(np.full(len(chain) - 1, side[row]))
            mine = on_chart[side[row]]
            ratio = (walked[edge][hit[edge]][order] / length[edge])[:, None]
            between = mine[first] + ratio * (mine[second] - mine[first])
            mine[stops] = np.where(np.isnan(mine[stops]), between, mine[stops])
        if not pieces:
            break
        triangles = np.concatenate([triangles[~split], *pieces])
        side = np.concatenate([side[~split], *owners])
        # 停下來的頂點剛好是第三個角的，切出來的三角形有兩個角相同：整片壓扁了，丟掉
        flat = (triangles == np.roll(triangles, -1, axis=1)).any(axis=1)
        triangles, side = triangles[~flat], side[~flat]
    return triangles, side


def _problem(points: Floats, triangles: Ints) -> str | None:
    """網格哪裡接不起來；沒有問題是 ``None``。

    每一圈邊界都要圍出面積。頂點對不上留下的縫，兩側重合，圍出來的面積是零。
    """
    try:
        loops = boundary_loops(triangles)
    except CodedError as error:
        return f'切出來的網格接不起來（{error.message}）'
    for loop in loops:
        ring = points[loop]
        enclosed = np.cross(ring, np.roll(ring, -1, axis=0)).sum(axis=0) / 2
        if float(np.linalg.norm(enclosed)) < WELD:
            where = '、'.join(f'{value:.2f}' for value in ring[0])
            return f'切出來的網格有一條裂縫，在鞋楦上的（{where}）附近'
    return None


def _check_whole(points: Floats, triangles: Ints, at: str) -> None:
    """網格接得起來、沒有裂縫；不是就丟 ``sheet-broken``。"""
    problem = _problem(points, triangles)
    if problem is not None:
        raise CodedError('sheet-broken', at, problem)


# ── 長厚度 ────────────────────────────────────────────────────────────────────


def thicken(sheet: Sheet, low: Floats, high: Floats, at: str) -> Solid:
    """長出厚度：每個頂點的裡面離楦面 ``low``、外面離楦面 ``high``（公釐，沿著鞋楦的法線）。"""
    thin = np.flatnonzero(~(high - low > 0))
    if len(thin):
        raise CodedError('sheet-thickness', at, f'有 {len(thin)} 個地方的厚度不是正數')
    count = len(sheet.points)
    faces = [sheet.triangles, sheet.triangles[:, ::-1] + count]
    kinds = [np.full(len(sheet.triangles), OUTSIDE), np.full(len(sheet.triangles), INSIDE)]
    corner_uv = [sheet.corner_uv, sheet.corner_uv[:, ::-1]]
    # 側邊的紋理座標跟著它貼著的那個三角形：每條有方向的邊，起點與終點在那張地圖上的位置
    start = sheet.triangles.reshape(-1)
    end = np.roll(sheet.triangles, -1, axis=1).reshape(-1)
    from_uv = sheet.corner_uv.reshape(-1, 2)
    to_uv = np.roll(sheet.corner_uv, -1, axis=1).reshape(-1, 2)
    edges = start * count + end
    order = np.argsort(edges, kind='stable')
    for loop in boundary_loops(sheet.triangles):
        ring = np.array(loop, dtype=np.int64)
        following = np.roll(ring, -1)
        rim = np.concatenate(
            [
                np.stack([ring, ring + count, following + count], axis=1),
                np.stack([ring, following + count, following], axis=1),
            ]
        )
        own = order[np.searchsorted(edges[order], ring * count + following)]
        here, there = from_uv[own], to_uv[own]
        corner_uv.append(
            np.concatenate([np.stack([here, here, there], axis=1), np.stack([here, there, there], axis=1)])
        )
        faces.append(rim)
        kinds.append(np.full(len(rim), EDGE))
    outer = sheet.points + sheet.normals * high[:, None]
    inner = sheet.points + sheet.normals * low[:, None]
    return Solid(
        points=np.vstack([outer, inner]),
        triangles=np.vstack(faces),
        faces=np.concatenate(kinds).astype(np.int64),
        corner_uv=np.concatenate(corner_uv),
    )
