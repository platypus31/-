"""紙版上的設計線：把細節與上片的邊線換到每一片紙版上。

淨版只有外形。版師拿到之後還要知道車線走在哪裡、孔打在哪裡、上面那一片壓到哪裡；沒有這些，就得回頭對著
3D 或設計稿一個一個量。這裡把楦面地圖上算好的位置（``shoemaker.shoe.details``）換到攤平的片上
（``FlatMesh.from_chart``），分成四種，也就是 DXF 的四個圖層：

| 種類 | 內容 |
|---|---|
| ``STITCH`` | 要車的：車線（直線車與人字車都畫它的中心線）、套結 |
| ``HOLE`` | 要打穿的孔：沖孔、鞋眼、透氣孔。圓的大小就是孔的大小 |
| ``DECO`` | 做在表面、不車也不打穿的：壓紋線、熱熔膠條、花樣的格線與框線（都畫中心線），印刷的網點 |
| ``OVERLAY`` | 壓在上面的那一片的邊線，對位用 |

**上片的邊線只畫在緊貼在它底下的那一片上。** 一個地方疊了三層時，最上面那一片的邊畫在中間那一片上，
不畫在最底下那一片：貼的時候對的是它直接壓著的那一片。和這一片自己的邊重合的部分也不畫（那裡已經有裁斷線）。

位置都是照攤平的網格換的，所以和外形一樣帶著攤平的變形：線的長度會差一點，孔的大小不變。
"""

from collections.abc import Iterator, Mapping
from typing import Any

import numpy as np
import shapely

import shoemaker.pack.patterns as patterns
from shoemaker.last.charts import refine
from shoemaker.mesh import Floats
from shoemaker.pack.patterns import MarkCircle, MarkLine, Marks, Piece
from shoemaker.shared import constants
from shoemaker.shoe.details import DetailMarks
from shoemaker.shoe.regions import Region, part_edges
from shoemaker.shoe.space import LastSpace

__all__ = [
    'DECO',
    'HOLE',
    'MARK_LAYERS',
    'ON_OWN_EDGE',
    'OVERLAY',
    'SHORTEST_OVERLAY',
    'STITCH',
    'Marker',
    'piece_marks',
]

STITCH, HOLE, DECO, OVERLAY = 'STITCH', 'HOLE', 'DECO', 'OVERLAY'

MARK_LAYERS = (STITCH, HOLE, DECO, OVERLAY)
"""設計線的種類，照畫的先後。"""

SHORTEST_OVERLAY = 1.0
"""上片的邊線短於這個長度（公釐）的不畫：兩片只擦到一點點邊的地方，畫出來只是一個點。"""

ON_OWN_EDGE = 0.01
"""上片的邊線離這一片自己的邊不到這麼遠（公釐），而且這樣走了 ``SHORTEST_OVERLAY`` 以上，就當成和裁斷線重合，不畫。
從重合的那一段轉出去的線，開頭也會少掉這麼一點；比裁切的精度小得多。"""

ALONG_SLACK = 1e-6
"""拿掉重合的那一段時，兩頭多拿掉這麼一點（公釐）：比紙版的精度小，只是讓計算不會留下長度是零的碎線。"""


def piece_marks(
    space: LastSpace,
    piece: Piece,
    part_id: str,
    details: Mapping[str, DetailMarks],
    regions: Mapping[str, Mapping[str, Region]],
) -> Marks:
    """一個零件的紙版上的設計線。一份設計要畫很多片時用 ``Marker``，零件的邊才不會每一片都重算。"""
    return Marker(space, details, regions).marks(piece, part_id)


class Marker:
    """替一份設計的每一片紙版畫設計線。

    ``details`` 是算好的細節（``shoemaker.shoe.details.design_marks``），每一片只用做在它上面的；
    ``regions`` 是每個零件在每張地圖上的區域（``Assembly.regions``），找上片的邊線要用。
    """

    def __init__(
        self,
        space: LastSpace,
        details: Mapping[str, DetailMarks],
        regions: Mapping[str, Mapping[str, Region]],
    ) -> None:
        self.space = space
        self.details = details
        self.regions = regions
        self._edges: dict[str, dict[str, shapely.MultiLineString]] = {}

    def marks(self, piece: Piece, part_id: str) -> Marks:
        """這個零件的紙版上的設計線。"""
        drawn = _Drawn()
        for detail_id, made in self.details.items():
            if made.part != part_id:
                continue
            source = f'details.{detail_id}'
            for line in made.lines:
                layer = STITCH if line.kind == 'stitch' else DECO
                drawn.line(layer, source, line.chart, line.path, closed=line.closed)
            for tack in made.tacks:
                for chart, path in tack.lines:
                    drawn.line(STITCH, source, chart, path)
            for hole in made.holes:
                drawn.circle(HOLE, source, hole.chart, hole.center, hole.radius)
            for dot in made.dots:
                drawn.circle(DECO, source, dot.chart, dot.center, dot.radius)
        for other, chart, path in self._overlays(part_id):
            drawn.line(OVERLAY, f'parts.{other}', chart, path)
        return drawn.on(piece)

    def edges(self, part_id: str) -> dict[str, shapely.MultiLineString]:
        if part_id not in self._edges:
            self._edges[part_id] = part_edges(self.space, part_id)
        return self._edges[part_id]

    def _overlays(self, part_id: str) -> Iterator[tuple[str, str, Floats]]:
        """壓在這一片上面的每個零件的邊線，落在「這一片緊貼在它底下」的地方的部分：（哪個零件、哪張地圖、折線）。"""
        parts = self.space.shoe['parts']
        layer = parts[part_id]['layer']
        mine, own = self.regions[part_id], self.edges(part_id)
        for other in sorted(parts):
            above = parts[other]['layer']
            if above <= layer:
                continue
            edges = self.edges(other)
            for chart in constants().charts:
                if chart not in mine or chart not in edges:
                    continue
                seen = shapely.intersection(edges[chart], mine[chart])
                between = [
                    self.regions[each][chart]
                    for each in sorted(parts)
                    if layer < parts[each]['layer'] < above and chart in self.regions[each]
                ]
                if between:
                    seen = shapely.difference(seen, shapely.union_all(between))
                if chart in own:
                    seen = _off_own_edge(seen, own[chart])
                if seen.geom_type == 'MultiLineString':
                    seen = shapely.line_merge(seen)
                for part in shapely.get_parts(seen):
                    if part.geom_type == 'LineString' and part.length >= SHORTEST_OVERLAY:
                        yield other, chart, np.asarray(part.coords)


class _Drawn:
    """一片紙版上要畫的東西，還在地圖座標上。攢好之後每張地圖一次換到紙版上：

    換座標要先替那張地圖上的三角形建一份查找表，一條線建一次的話，一片幾十條線就建幾十次。
    """

    def __init__(self) -> None:
        self._lines: list[tuple[str, str, str, Floats, bool]] = []
        self._circles: list[tuple[str, str, str, tuple[float, float], float]] = []

    def line(self, layer: str, source: str, chart: str, path: Floats, *, closed: bool = False) -> None:
        # 換過去之前先加密：地圖上的直線在紙版上是彎的
        self._lines.append((layer, source, chart, refine(np.asarray(path, dtype=np.float64)), closed))

    def circle(self, layer: str, source: str, chart: str, center: tuple[float, float], radius: float) -> None:
        self._circles.append((layer, source, chart, center, radius))

    def on(self, piece: Piece) -> Marks:
        """換到這一片紙版上，捨入到紙版的精度。順序和放進來的一樣。"""
        charts = dict.fromkeys([each[2] for each in self._lines] + [each[2] for each in self._circles])
        flat: dict[tuple[str, int], Floats] = {}
        for chart in charts:
            paths = [(index, each[3]) for index, each in enumerate(self._lines) if each[2] == chart]
            centers = [each[3] for each in self._circles if each[2] == chart]
            points = np.vstack([*(path for _, path in paths), np.array(centers).reshape(-1, 2)])
            moved = np.asarray(np.round(piece.flat.from_chart(chart, points), patterns.DECIMALS) + 0.0)
            start = 0
            for index, path in paths:
                flat['line', index] = moved[start : start + len(path)]
                start += len(path)
            for index in (k for k, each in enumerate(self._circles) if each[2] == chart):
                flat['circle', index] = moved[start]
                start += 1
        lines = []
        for index, (layer, source, _, _, closed) in enumerate(self._lines):
            path = flat['line', index]
            path = path[np.concatenate([[True], np.any(np.diff(path, axis=0) != 0, axis=1)])]
            if closed and len(path) > 1 and np.array_equal(path[0], path[-1]):
                path = path[:-1]
            else:
                closed = False
            if len(path) >= (3 if closed else 2):
                lines.append(MarkLine(layer, source, path, closed))
        circles = [
            MarkCircle(
                layer, source, (float(flat['circle', index][0]), float(flat['circle', index][1])), radius
            )
            for index, (layer, source, _, _, radius) in enumerate(self._circles)
        ]
        return Marks(tuple(lines), tuple(circles))


def _off_own_edge(seen: Any, own: Any) -> Any:
    """拿掉沿著這一片自己的邊走的部分。只是穿過邊的不算：對位的線要一路畫到裁斷線，不在它前面一點點停下來。"""
    beside = shapely.intersection(seen, shapely.buffer(own, ON_OWN_EDGE))
    if beside.geom_type == 'MultiLineString':
        beside = shapely.line_merge(beside)
    along = [
        part
        for part in shapely.get_parts(beside)
        if part.geom_type == 'LineString' and part.length >= SHORTEST_OVERLAY
    ]
    if not along:
        return seen
    return shapely.difference(seen, shapely.buffer(shapely.MultiLineString(along), ALONG_SLACK))
