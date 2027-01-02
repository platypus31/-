"""鞋面的零件一片疊在一片上面：每一片在每個位置離楦面多高。

零件的高度不是「一層一個固定的數字」，是「底下已經疊了多高」，所以上面的片順著底下的片起伏，
配色換了比較厚的材料也不會互相穿過去。規則：

- **底下有多高**（``under``）：層次比它低的零件在這個位置的外表面，取最高的，再加一點縫（``GAP``）。
  出了底下那片的邊，在 ``RAMP`` 的距離內平滑降回去，上面的片才不會在邊上折出鋸齒。
- **外表面多高**（``top_height``）：底下的高度，加上泡棉，加上材料的厚度。細節（車線、鞋眼）放在這個高度上。

材料多厚由呼叫端給（``Assembly`` 的 ``thickness``），這裡只管幾何：同一份設計換配色、
或匯入的檔還沒有材料、要先用暫定值，都是給不同的數字。``part_thickness`` 從設計檔的配色方案取。

同一層的兩片如果重疊，這裡不知道誰在上面，會互相穿過去；那要在製成前的診斷擋下。
"""

from collections.abc import Mapping
from typing import Any

import numpy as np
import shapely

from shoemaker.assemble.sheet import Sheet, Solid, cut_sheet, thicken
from shoemaker.errors import CodedError
from shoemaker.mesh import Floats
from shoemaker.shoe.regions import Region, part_edges, part_regions
from shoemaker.shoe.space import LastSpace

__all__ = ['GAP', 'RAMP', 'Assembly', 'part_thickness']

RAMP = 1.2
"""上面的片跨過底下那片的邊時，用這麼寬的斜坡降下去（公釐）。設計檔沒有這個欄位，是製成核心的設定。"""

GAP = 0.05
"""疊在一起的兩片之間留的縫（公釐）。沒有縫的話兩個面重合，算圖時會閃爍，也分不出誰在上面。"""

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


class Assembly:
    """鞋面的每一片各疊在多高的地方。

    建立時算好每個零件的區域與邊，零件的邊界有問題在這時候就會丟錯誤；高度與網格是問的時候才算。
    """

    def __init__(self, space: LastSpace, thickness: Mapping[str, float]) -> None:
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
        depth = shapely.distance(shapely.points(uv), self.edges[part_id][chart])
        still = 1 - np.minimum(depth / pad['reach'], 1)
        return np.asarray(pad['thickness'] * np.sqrt(1 - still**2), dtype=np.float64)

    def top_height(self, part_id: str, chart: str, uv: Floats) -> Floats:
        """這個零件的外表面離楦面多高。"""
        return np.asarray(
            self.under(part_id, chart, uv) + self.padding(part_id, chart, uv) + self.thickness[part_id],
            dtype=np.float64,
        )

    def sheet(self, part_id: str) -> Sheet:
        """這個零件貼在楦面上的那一片，沿著底下那些零件的邊切開。

        要起伏的零件（底下有別的片，或有泡棉）三角形再切細一次：斜坡只有 ``RAMP`` 寬，
        照鞋楦原本的三角形大小會折成一道稜。
        """
        regions = self.regions[part_id]
        beneath = {chart: self.beneath(part_id, chart) for chart in regions}
        uneven = any(beneath.values()) or 'padding' in self._part(part_id)
        return cut_sheet(
            self.space,
            regions,
            f'parts.{part_id}',
            along={
                chart: [self.regions[other][chart] for other in under] for chart, under in beneath.items()
            },
            rounds=1 if uneven else 0,
        )

    def part(self, part_id: str) -> Solid:
        """一個零件的實體：貼著底下那些片，長出泡棉與材料的厚度。"""
        self._part(part_id)
        sheet = self.sheet(part_id)
        low = sheet.evaluate(lambda chart, uv: self.under(part_id, chart, uv))
        pad = sheet.evaluate(lambda chart, uv: self.padding(part_id, chart, uv))
        return thicken(sheet, low, low + pad + self.thickness[part_id], f'parts.{part_id}')
