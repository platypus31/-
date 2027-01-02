"""一片材料：楦面地圖上的一塊範圍變成貼著鞋楦的網格，再長出厚度。

鞋面的零件、夾層的硬襯都是這樣來的，攤平成紙版用的也是同一片網格，所以做法只寫在這一個地方：

1. ``cut_sheet``：拿地圖的三角形和範圍取交集。整個在範圍裡的三角形原樣留下，被邊界切到的只留裡面那一塊。
   地圖和楦面是同一組三角形，每個點都用它所在的三角形換成 3D，所以這一片確實貼在鞋楦上。
2. ``thicken``：每個頂點沿著鞋楦的法線往外推，裡面一層、外面一層，邊上圍一圈，成為封閉的實體。

**兩張地圖在中線上要接得起來。** 兩邊的三角形在中線上共用同一批頂點，但其中一邊可能多切了一刀
（底下有一片只到中線的零件），那個點在另一邊沒有對應的頂點，網格就裂開一條看不見的縫。
所以切完之後把兩邊在中線上的頂點補成一樣的；補完還有縫就丟錯誤，不讓裂開的網格流到重量與紙版去。

代號（位置由呼叫端給，例如 ``parts.part_vamp``）：

| 代號 | 意思 |
|---|---|
| ``sheet-off-chart`` | 範圍有一處超出楦面地圖，超過設計檔座標的精度 |
| ``sheet-split`` | 沿著別的零件的邊切開之後，面積和原來的不一樣 |
| ``sheet-broken`` | 網格接不起來：只在一個點相接，或中間有裂縫 |
| ``sheet-thickness`` | 厚度不是正數 |
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

import numpy as np
import shapely

from shoemaker.errors import CodedError
from shoemaker.last.charts import ON_CHART, Chart
from shoemaker.mesh import Floats, Ints, boundary_loops, signed_volume, triangle_areas, weld
from shoemaker.shared import constants
from shoemaker.shoe.regions import Region
from shoemaker.shoe.space import LastSpace

__all__ = ['EDGE', 'INSIDE', 'OUTSIDE', 'Place', 'Sheet', 'Solid', 'cut_sheet', 'thicken']

WELD = 1e-6
"""兩個頂點在 3D 相距這麼近就是同一個（公釐）。"""

ON_LINE = 1e-7
"""離中線這麼近就是在中線上（公釐）。"""

SPLIT_DUST = 1e-9
"""沿著別的零件的邊切開時，比這還小的碎片丟掉（平方公釐）。"""

CELL_DUST = 1e-10
"""一個三角形被邊界切剩的部分比這還小就丟掉（平方公釐）。"""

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
    uv: Floats
    """每個頂點在地圖上的位置（中線上的頂點取先列出的那張地圖）。"""
    places: Mapping[str, Place]
    """每張地圖上有哪些頂點。"""

    def evaluate(self, height: Callable[[str, Floats], Floats]) -> Floats:
        """每個頂點的高度。``height(地圖, uv)`` 回傳一批位置離楦面多高。

        中線上的頂點兩張地圖各算一次、取高的：底下那片如果只在中線的一側，
        上面那片在中線上就要已經爬到它上面，不然它的邊會從中線那裡穿出來。
        """
        found = np.full(len(self.points), -np.inf)
        for chart, place in self.places.items():
            np.maximum.at(found, place.ids, height(chart, place.uv))
        return found

    def area(self) -> float:
        """貼在楦面上的面積（平方公釐）。"""
        return float(triangle_areas(self.points, self.triangles).sum())


@dataclass(frozen=True, slots=True)
class Solid:
    """一塊有厚度的實體。它是封閉的，體積才有意義。"""

    points: Floats
    triangles: Ints
    faces: Ints
    """每個三角形在哪一面：``OUTSIDE``、``INSIDE``、``EDGE``。"""
    uv: Floats
    """每個頂點在地圖上的位置（公釐），布料的紋理照這個座標鋪。"""

    def volume(self) -> float:
        """體積（立方公釐）。"""
        return signed_volume(self.points, self.triangles)

    def outer_area(self) -> float:
        """朝外那一面的面積（平方公釐）。"""
        return float(triangle_areas(self.points, self.triangles[self.faces == OUTSIDE]).sum())


# ── 切 ────────────────────────────────────────────────────────────────────────


def cut_sheet(
    space: LastSpace,
    regions: Mapping[str, Region],
    at: str,
    *,
    along: Mapping[str, Sequence[Region]] | None = None,
    rounds: int = 0,
) -> Sheet:
    """把地圖上的範圍切成一片貼著鞋楦的網格。

    ``along`` 是每張地圖上要沿著切開的形狀（疊在底下的零件）：三角形不會跨過它們的邊，
    上面那片才能在邊上整個墊高，而不是從斜面穿出來。``rounds`` 是每個三角形再四等分幾次。
    ``at`` 是錯誤訊息裡怎麼稱呼這一片。
    """
    flats: dict[str, Floats] = {}
    for name in constants().charts:
        if name not in regions:
            continue
        chart, region = space.charts.charts[name], regions[name]
        _check_on_chart(space, name, region, at)
        pieces = _split(region, (along or {}).get(name, ()), at)
        flats[name] = np.vstack([_flat_triangles(chart, piece) for piece in pieces])
    if not flats:
        raise CodedError('sheet-broken', at, '沒有任何範圍')
    flats = _share_center_points(space, flats)
    for _ in range(rounds):
        flats = {name: _quarter(flat) for name, flat in flats.items()}
    return _joined(space, flats, at)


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


def _split(region: Region, shapes: Sequence[Region], at: str) -> list[shapely.Polygon]:
    """沿著幾個形狀的邊切開：每切一次，分成在那個形狀裡面的與外面的。"""
    pieces = _polygons(region)
    for shape in shapes:
        pieces = [
            polygon
            for piece in pieces
            for part in (piece.intersection(shape), piece.difference(shape))
            for polygon in _polygons(part)
            if polygon.area > SPLIT_DUST
        ]
    lost = region.area - sum(piece.area for piece in pieces)
    if abs(lost) > 1e-6 * max(region.area, 1.0):
        raise CodedError('sheet-split', at, f'沿著底下零件的邊切開之後，面積差了 {lost:.3g} 平方公釐')
    return pieces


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


def _flat_triangles(chart: Chart, region: shapely.Polygon) -> Floats:
    """範圍切成三角形（m×3×2，地圖座標，逆時針）。"""
    corners = chart.uv[chart.triangles]
    cells = np.asarray(shapely.polygons(corners))
    shapely.prepare(region)
    whole = shapely.contains(region, cells)
    cut = shapely.intersects(region, cells) & ~whole
    pieces = [corners[whole]]
    for overlap in shapely.intersection(region, cells[cut]):
        for polygon in _polygons(overlap):
            if polygon.area < CELL_DUST:
                continue
            for triangle in shapely.constrained_delaunay_triangles(polygon).geoms:
                pieces.append(shapely.get_coordinates(triangle)[None, :3])
    flat = np.vstack(pieces)
    turned = _doubled(flat) < 0
    flat[turned] = flat[turned][:, ::-1]
    return flat


def _quarter(flat: Floats) -> Floats:
    """每個三角形從三邊的中點切成四個。"""
    a, b, c = flat[:, 0], flat[:, 1], flat[:, 2]
    ab, bc, ca = (a + b) / 2, (b + c) / 2, (c + a) / 2
    four = ((a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca))
    return np.concatenate([np.stack(corners, axis=1) for corners in four])


# ── 兩張地圖接起來 ────────────────────────────────────────────────────────────


def _share_center_points(space: LastSpace, flats: Mapping[str, Floats]) -> dict[str, Floats]:
    """一張地圖在中線上有的頂點，另一張也要有：沒有的就把那個三角形切成兩個。"""
    result = dict(flats)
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
            # 內插的自變數要一直變大，所以中線要沒有長度是零的小段；鞋楦套件的網格保證這一點
            stops[side] = np.unique(np.interp(shapely.line_locate_point(path, near), walked, t))
        everywhere = np.unique(np.concatenate(list(stops.values())))
        for side in sides:
            border = space.line_on_chart(line, side)
            places = np.stack([np.interp(everywhere, t, border[:, k]) for k in range(2)], axis=1)
            result[side] = _with_points(result[side], places)
    return result


def _with_points(flat: Floats, points: Floats) -> Floats:
    """讓這些點成為頂點：點落在某個三角形的邊的中間時，從那個點把三角形切成兩個。

    已經是頂點的不動。只用在地圖的邊界上，所以一個點最多切到一個三角形。
    """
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
    return flat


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
    every_uv = np.vstack(list(corners.values()))
    soup = np.arange(len(points), dtype=np.int64).reshape(-1, 3)
    vertices, triangles, remap = weld(points, soup, WELD)
    _, first_copy = np.unique(remap, return_index=True)

    places: dict[str, Place] = {}
    begin = 0
    for name, uv in corners.items():
        ids, copy = np.unique(remap[begin : begin + len(uv)], return_index=True)
        places[name] = Place(ids, uv[copy])
        begin += len(uv)
    _check_whole(vertices, triangles, at)
    return Sheet(vertices, normals[first_copy], triangles, every_uv[first_copy], places)


def _check_whole(points: Floats, triangles: Ints, at: str) -> None:
    """網格沒有裂縫：每一圈邊界都要圍出面積。頂點對不上留下的縫，兩側重合，圍出來的面積是零。"""
    try:
        loops = boundary_loops(triangles)
    except CodedError as error:
        raise CodedError('sheet-broken', at, f'切出來的網格接不起來（{error.message}）') from error
    for loop in loops:
        ring = points[loop]
        enclosed = np.cross(ring, np.roll(ring, -1, axis=0)).sum(axis=0) / 2
        if float(np.linalg.norm(enclosed)) < WELD:
            where = '、'.join(f'{value:.2f}' for value in ring[0])
            raise CodedError('sheet-broken', at, f'切出來的網格有一條裂縫，在鞋楦上的（{where}）附近')


# ── 長厚度 ────────────────────────────────────────────────────────────────────


def thicken(sheet: Sheet, low: Floats, high: Floats, at: str) -> Solid:
    """長出厚度：每個頂點的裡面離楦面 ``low``、外面離楦面 ``high``（公釐，沿著鞋楦的法線）。"""
    thin = np.flatnonzero(~(high - low > 0))
    if len(thin):
        raise CodedError('sheet-thickness', at, f'有 {len(thin)} 個地方的厚度不是正數')
    count = len(sheet.points)
    faces = [sheet.triangles, sheet.triangles[:, ::-1] + count]
    kinds = [np.full(len(sheet.triangles), OUTSIDE), np.full(len(sheet.triangles), INSIDE)]
    for loop in boundary_loops(sheet.triangles):
        ring = np.array(loop, dtype=np.int64)
        following = np.roll(ring, -1)
        rim = np.concatenate(
            [
                np.stack([ring, ring + count, following + count], axis=1),
                np.stack([ring, following + count, following], axis=1),
            ]
        )
        faces.append(rim)
        kinds.append(np.full(len(rim), EDGE))
    outer = sheet.points + sheet.normals * high[:, None]
    inner = sheet.points + sheet.normals * low[:, None]
    return Solid(
        points=np.vstack([outer, inner]),
        triangles=np.vstack(faces),
        faces=np.concatenate(kinds).astype(np.int64),
        uv=np.vstack([sheet.uv, sheet.uv]),
    )
