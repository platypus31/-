"""鞋面的零件一片疊在一片上面：每一片在每個位置離楦面多高。

零件的高度不是「一層一個固定的數字」，是「底下已經疊了多高」，所以上面的片順著底下的片起伏，
配色換了比較厚的材料也不會互相穿過去。整雙鞋面用同一套三角形切開（``sheet.cut_together``），
所以「每個頂點上都比底下高」就保證三角形中間也比底下高，不會互相穿過去。規則：

- **底下有多高**（``under``）：層次比它低的零件在這個位置的外表面，取最高的，再加一點縫（``GAP``）。
  出了底下那片的邊，在 ``RAMP`` 的距離內平滑降回去，上面的片才不會在邊上折出鋸齒。
- **外表面多高**（``top_height``）：底下的高度，加上泡棉，加上材料的厚度。細節（車線、鞋眼）放在這個高度上。

材料多厚由呼叫端給（``Assembly`` 的 ``thickness``），這裡只管幾何：同一份設計換配色、
或匯入的檔還沒有材料、要先用暫定值，都是給不同的數字。``part_thickness`` 從設計檔的配色方案取。

同一層的兩片如果重疊，這裡不知道誰在上面，會互相穿過去；那要在製成前的診斷擋下。

**孔是真的洞**（``holes``，位置由 ``shoe.details`` 算）。孔的邊和零件的邊一起拿去切地圖，所以每一片的三角形
仍然對得上；挑自己的三角形時扣掉孔裡的，側壁由 ``thicken`` 長出來。三條規則：

- 孔只打穿它所屬的那一片，底下與上面的片不動：那是細節寫的意思，也才看得出孔後面是什麼。
- 高度照沒有打孔的零件算。上面的片蓋在孔上是跨過去的，不會陷進直徑一兩公釐的洞裡。
- 切下去會讓網格只剩一個點相連、或切破零件的邊的孔不切（``_openings``），由呼叫端改成示意的圓片並說出來。
"""

import math
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np
import shapely
from numpy.typing import NDArray

from shoemaker.assemble.sheet import MARGIN, Sheet, Solid, cut_together, pick_sheet, thicken
from shoemaker.errors import CodedError
from shoemaker.mesh import Floats
from shoemaker.shoe.details import HoleMark
from shoemaker.shoe.regions import Region, part_edges, part_regions
from shoemaker.shoe.space import LastSpace

__all__ = ['GAP', 'HOLE_ROOM', 'HOLE_SIDES', 'RAMP', 'Assembly', 'part_thickness']

RAMP = 1.2
"""上面的片跨過底下那片的邊時，用這麼寬的斜坡降下去（公釐）。設計檔沒有這個欄位，是製成核心的設定。"""

GAP = 0.05
"""疊在一起的兩片之間留的縫（公釐）。沒有縫的話兩個面重合，算圖時會閃爍，也分不出誰在上面。"""

RAMP_STEPS = (0.25, 0.5, 0.75, 1.0)
"""斜坡在離邊 ``RAMP`` 的幾成的地方各切一刀，做出來才是平滑的坡，不是一道稜。"""

PADDING_STEPS = tuple(1 - math.cos(math.pi / 2 * step / 5) for step in range(1, 6))
"""泡棉在離邊 ``reach`` 的幾成的地方各切一刀：四分之一圓每 18 度一刀，和真的圓最多差厚度的 1.2%。"""

CONTOUR_SLACK = 0.005
"""那幾刀和真的等距線最多差多少（公釐）。高度都是在頂點上照真的距離算的，所以只影響切在哪裡，不影響高度。"""

HOLE_SIDES = 16
"""孔切成正幾邊形。直徑 4 公釐的鞋眼，邊離真的圓不到 0.03 公釐；再多只是讓檔案變大。"""

HOLE_ROOM = 0.2
"""孔離零件的邊、離另一個孔至少要有這麼多公釐，才切成真的洞。

剛好碰到的話，網格會只剩一個點相連，整片零件都做不出來；再窄的布邊也不是真的做得出來的東西。
"""

ON_THE_EDGE = 1e-6
"""離底下那片這麼近就算在它上面（公釐）。

沿著邊切出來的頂點會差在最後幾位；跨過中線的零件有一整排頂點就在中線上，也就是底下那片範圍的邊上。
不算的話那一排不會墊高，零件會沿著中線陷進底下那片。
"""


def part_thickness(shoe: Mapping[str, Any], colorway: str) -> dict[str, float]:
    """每個零件在這個配色方案裡用的材料有多厚。

    沒有指定材料、或材料沒有寫厚度時丟 ``part-thickness-missing``：製成前的診斷要先把暫定值補好，
    這裡不自己猜一個數字。
    """
    chosen = shoe['colorways'].get(colorway)
    if chosen is None:
        raise CodedError('colorway-missing', f'colorways.{colorway}', '設計檔裡沒有這個配色方案')
    found: dict[str, float] = {}
    for part_id in shoe['parts']:
        material = chosen['assign'].get(part_id, {}).get('material')
        thickness = shoe['materials'].get(material, {}).get('thickness')
        if thickness is None:
            reason = '沒有指定材料' if material is None else f'用的材料 {material} 沒有寫厚度'
            raise CodedError(
                'part-thickness-missing', f'parts.{part_id}', f'在配色方案 {colorway} 裡{reason}'
            )
        found[part_id] = float(thickness)
    return found


def _opening(hole: HoleMark) -> shapely.Polygon:
    """孔在地圖上的形狀：面積和那個圓相同的正多邊形，挖掉的材料（重量）才不會少算。"""
    turn = 2 * math.pi / HOLE_SIDES
    reach = hole.radius * math.sqrt(turn / math.sin(turn))
    angles = np.arange(HOLE_SIDES) * turn
    around = np.column_stack([np.cos(angles), np.sin(angles)]) * reach
    return shapely.Polygon(np.asarray(hole.center) + around)


def _openings(regions: Mapping[str, Region], holes: Sequence[HoleMark]) -> tuple[HoleMark, ...]:
    """這一片的孔裡，哪些可以切成真的洞：離零件的邊、離中線、離別的孔都至少 ``HOLE_ROOM``。

    兩個孔靠太近時兩個都不切：只切其中一個的話，看起來像設計就是這樣。
    """
    found = []
    for hole in holes:
        here = shapely.Point(hole.center)
        region = regions.get(hole.chart)
        if region is None or not region.contains(here):
            continue
        if region.boundary.distance(here) < hole.radius + HOLE_ROOM:
            continue
        others = [other for other in holes if other is not hole and other.chart == hole.chart]
        if all(
            math.dist(hole.center, other.center) >= hole.radius + other.radius + HOLE_ROOM for other in others
        ):
            found.append(hole)
    return tuple(found)


class Assembly:
    """鞋面的每一片各疊在多高的地方。

    建立時算好每個零件的區域與邊，並把地圖切成大家共用的小三角形；零件的邊界有問題在這時候就會丟錯誤。
    高度與每一片的網格是問的時候才算。
    """

    def __init__(
        self,
        space: LastSpace,
        thickness: Mapping[str, float],
        holes: Mapping[str, Sequence[HoleMark]] | None = None,
    ) -> None:
        """``holes`` 是每個零件上要打的孔；不給就是沒有打孔的零件（對照與測試用）。"""
        self.space = space
        self.thickness = dict(thickness)
        parts: Mapping[str, Mapping[str, Any]] = space.shoe['parts']
        missing = [part_id for part_id in parts if part_id not in thickness]
        if missing:
            raise CodedError('part-thickness-missing', f'parts.{missing[0]}', '沒有給材料的厚度')
        self.parts = parts
        self.regions: dict[str, dict[str, Region]] = {
            part_id: part_regions(space, part_id) for part_id in parts
        }
        self.edges = {part_id: part_edges(space, part_id) for part_id in parts}
        for regions in self.regions.values():
            for region in regions.values():
                shapely.prepare(region)
        self.openings = {
            part_id: _openings(self.regions[part_id], found) for part_id, found in (holes or {}).items()
        }
        """每個零件上切成真的洞的孔。給了卻不在這裡的，沒有切。"""
        shapes = {
            chart: [regions[chart] for regions in self.regions.values() if chart in regions]
            for chart in space.charts.charts
        }
        self._tiles = cut_together(
            space, shapes, {chart: self._contours(chart) for chart in space.charts.charts}
        )

    def _contours(self, chart: str) -> list[shapely.Geometry]:
        """高度沿著彎的曲線變的地方要多切幾刀：每片泡棉邊上的圓角、每片外面的斜坡（只在上面有別的片的地方）。

        切的是「離邊一樣遠」的線；同一條線上高度幾乎一樣，兩條線之間才是坡。
        """
        found: list[shapely.Geometry] = [
            _opening(hole).exterior
            for holes in self.openings.values()
            for hole in holes
            if hole.chart == chart
        ]
        for part_id, part in self.parts.items():
            if chart not in self.regions[part_id]:
                continue
            region, edge = self.regions[part_id][chart], self.edges[part_id][chart]

            def away(
                distance: float, within: shapely.Geometry, edge: shapely.MultiLineString = edge
            ) -> shapely.Geometry:
                line = shapely.boundary(shapely.buffer(edge, distance))
                return shapely.intersection(shapely.simplify(line, CONTOUR_SLACK), within)

            if 'padding' in part:
                # 多留一點點，線才會碰到區域的邊；超出去的那一截兩頭沒有接到東西，不會切到別的地方
                near = region.buffer(2 * MARGIN)
                found += [away(step * part['padding']['reach'], near) for step in PADDING_STEPS]
            above = [
                self.regions[other][chart]
                for other, upper in self.parts.items()
                if upper['layer'] > part['layer'] and chart in self.regions[other]
            ]
            covered = shapely.union_all(above).buffer(2 * MARGIN).difference(region)
            if not covered.is_empty:
                found += [away(step * RAMP, covered) for step in RAMP_STEPS]
        return found

    def _part(self, part_id: str) -> Mapping[str, Any]:
        part = self.parts.get(part_id)
        if part is None:
            raise CodedError('part-missing', f'parts.{part_id}', '設計檔裡沒有這個零件')
        return part

    def beneath(self, part_id: str, chart: str) -> list[str]:
        """疊在這個零件底下、而且和它有重疊的零件，照設計檔裡的順序。"""
        layer = self._part(part_id)['layer']
        region = self.regions[part_id].get(chart)
        if region is None:
            return []
        return [
            other
            for other, part in self.parts.items()
            if part['layer'] < layer
            and chart in self.regions[other]
            and region.intersects(self.regions[other][chart])
        ]

    def covered(self, part_id: str, chart: str, uv: Floats) -> NDArray[np.bool_]:
        """這些位置上面有沒有別的片蓋著。"""
        layer = self._part(part_id)['layer']
        found = np.zeros(len(uv), dtype=np.bool_)
        dots = np.asarray(shapely.points(uv))
        for other, part in self.parts.items():
            if part['layer'] > layer and chart in self.regions[other]:
                found |= shapely.dwithin(self.regions[other][chart], dots, ON_THE_EDGE)
        return found

    def outermost(self, chart: str, uv: Floats) -> Floats:
        """這些位置上，最外面那一片的外表面離楦面多高；沒有任何零件的地方是 0（楦面）。"""
        height = np.zeros(len(uv))
        dots = np.asarray(shapely.points(uv))
        for part_id, regions in self.regions.items():
            if chart not in regions:
                continue
            inside = np.asarray(shapely.dwithin(regions[chart], dots, ON_THE_EDGE))
            if inside.any():
                height[inside] = np.maximum(height[inside], self.top_height(part_id, chart, uv[inside]))
        return height

    def under(self, part_id: str, chart: str, uv: Floats) -> Floats:
        """地圖上的一批位置，這個零件底下已經疊了多高（公釐）。"""
        layer = self._part(part_id)['layer']
        height = np.zeros(len(uv))
        dots = np.asarray(shapely.points(uv))
        for other, part in self.parts.items():
            if part['layer'] >= layer or chart not in self.regions[other]:
                continue
            inside = shapely.dwithin(self.regions[other][chart], dots, ON_THE_EDGE)
            if inside.any():
                top = self.top_height(other, chart, uv[inside]) + GAP
                height[inside] = np.maximum(height[inside], top)
            edge = self.edges[other][chart]
            away = np.asarray(shapely.distance(dots, edge))
            near = ~inside & (away < RAMP)
            if not near.any():
                continue
            # 斜坡從底下那片的邊上那麼高開始降；起點與終點都是平的（三次的平滑曲線）
            foot = shapely.get_coordinates(shapely.shortest_line(edge, dots[near])).reshape(-1, 2, 2)[:, 0]
            still = 1 - away[near] / RAMP
            top = (self.top_height(other, chart, foot) + GAP) * still * still * (3 - 2 * still)
            height[near] = np.maximum(height[near], top)
        return height

    def padding(self, part_id: str, chart: str, uv: Floats) -> Floats:
        """泡棉在這些位置有多厚：邊上是零，往裡 ``reach`` 之內沿著四分之一圓變厚。"""
        pad = self._part(part_id).get('padding')
        if pad is None:
            return np.zeros(len(uv))
        dots = np.asarray(shapely.points(uv))
        depth = np.asarray(shapely.distance(dots, self.edges[part_id][chart]))
        # 切出來的頂點會在邊的外面一點點；圓角在邊上最陡，差 0.00001 公釐就高出 0.006，所以外面的一律是零
        depth[~shapely.dwithin(self.regions[part_id][chart], dots, ON_THE_EDGE)] = 0.0
        still = 1 - np.minimum(depth / pad['reach'], 1)
        return np.asarray(pad['thickness'] * np.sqrt(1 - still**2), dtype=np.float64)

    def top_height(self, part_id: str, chart: str, uv: Floats) -> Floats:
        """這個零件的外表面離楦面多高。"""
        return np.asarray(
            self.under(part_id, chart, uv) + self.padding(part_id, chart, uv) + self.thickness[part_id],
            dtype=np.float64,
        )

    def sheet(self, part_id: str) -> Sheet:
        """這個零件貼在楦面上的那一片。和別的片重疊的地方，兩片用的是同一批三角形。"""
        self._part(part_id)
        regions = dict(self.regions[part_id])
        for chart in regions:
            cut = [_opening(hole) for hole in self.openings.get(part_id, ()) if hole.chart == chart]
            if cut:
                left = regions[chart].difference(shapely.union_all(cut))
                assert isinstance(left, shapely.Polygon | shapely.MultiPolygon)
                regions[chart] = left
        return pick_sheet(self.space, self._tiles, regions, f'parts.{part_id}')

    def part(self, part_id: str) -> Solid:
        """一個零件的實體：貼著底下那些片，長出泡棉與材料的厚度。"""
        sheet = self.sheet(part_id)
        low = sheet.evaluate(lambda chart, uv: self.under(part_id, chart, uv))
        # 中線上的頂點兩張地圖各算一次外表面、取高的；疊在上面的片也是這樣取，兩邊才對得上
        high = sheet.evaluate(lambda chart, uv: self.top_height(part_id, chart, uv))
        return thicken(sheet, low, high, f'parts.{part_id}')
