"""零件在楦面地圖上蓋住哪一塊：由線網的邊界圍出區域。

設計檔的零件只列出「邊界是哪幾條線」。往後的每一步（厚度、細節、紙版）要的是「哪裡是零件的裡面」，
所以先在這裡把線圍成多邊形。規格的定義（``docs/spec/shoe-file.md`` 的「位置怎麼算」）：

- **區域**：外圈圍起來的範圍扣掉挖空的。跨過中線的零件在兩張地圖上各有一塊，各自計算。
- **邊**：``boundary`` 與 ``holes`` 列出的那些線。跨過中線時沿著中線補上的那一段**不是**零件的邊，
  車線不會沿著它走，所以區域（``part_regions``）和邊（``part_edges``）分成兩個函式。

**跨過中線怎麼補。** 兩張地圖在中線接在一起。邊界走到中線、跨到另一張地圖之後，這張地圖上只剩一段
沒有封口的線，要沿著中線補起來。補哪一段由一條規則決定：沿著中線從頭走到尾，碰到這張地圖上的邊界一次，
裡外就換一次；一開始在外面。所以把碰到的地方照比例排好，第一個到第二個是裡面、第三個到第四個是裡面……
挖空的邊界用同一條規則一起算，所以挖空跨過中線、零件在一張地圖上分成兩塊，都不需要特別處理。

**繞鞋子一整圈的零件**（例如整圈的圍條）碰到前中線的次數是單數，只有一圈邊界分不出哪一邊是裡面：
要把上緣與下緣一圈放在 ``boundary``、另一圈放在 ``holes``，兩圈之間就是零件。只給一圈會被擋下。

這裡不檢查區域有沒有超出地圖（``LastSpace.off_chart`` 的事），也不處理零件之間的疊合。

代號（位置是 ``parts.<代號>``，匯入的設計圖有很多片，訊息一定要說是哪一片）：

| 代號 | 意思 |
|---|---|
| ``part-missing`` | 設計檔裡沒有這個零件 |
| ``part-edge-missing`` | 邊界用到不存在的線（和診斷同一個代號） |
| ``part-boundary-open`` | 邊界沒有首尾相接（和診斷同一個代號） |
| ``part-boundary-crosses`` | 邊界自己交叉，或兩圈邊界互相交叉 |
| ``part-region-empty`` | 邊界沒有圍出任何範圍 |
| ``part-wraps-around`` | 邊界繞了鞋子一整圈，但沒有另一圈可以配成一條帶子 |
| ``part-hole-outside`` | 挖空的部分不在零件裡面 |
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
import shapely

from shoemaker.errors import CodedError
from shoemaker.mesh import Floats
from shoemaker.shared import constants
from shoemaker.shoe.check import line_parameter
from shoemaker.shoe.space import LastSpace

__all__ = ['AREA_SLACK', 'Region', 'part_edges', 'part_regions', 'polygons_of', 'wraps_around']

type Region = shapely.Polygon | shapely.MultiPolygon
"""一個零件在一張地圖上的範圍。外圈逆時針、挖空順時針。分成不相連的幾塊時是 ``MultiPolygon``。"""

type Segment = Mapping[str, Any]
type Loop = Sequence[Segment]

AREA_SLACK = 1e-6
"""面積在這以下當成沒有（平方公釐）：浮點數的捨入沿著幾百公釐的邊累積起來，遠小於這個數字。"""


@dataclass(frozen=True, slots=True)
class _Arc:
    """一圈邊界在一張地圖上、兩端都停在中線上的一段。"""

    path: Floats
    ends: tuple[tuple[str, float], tuple[str, float]]
    """起點與終點各在哪一條中線的哪個比例。"""


@dataclass(frozen=True, slots=True)
class _Traced:
    """一圈邊界拆開放到兩張地圖上。整圈都在一張地圖上、沒碰到中線時，``ring`` 就是那一圈。"""

    arcs: dict[str, list[_Arc]]
    ring: tuple[str, Floats] | None = None

    def wraps(self) -> bool:
        """是不是繞了鞋子一整圈：碰到某一條中線的次數是單數。"""
        for arcs in self.arcs.values():
            lines = [line for arc in arcs for line, _ in arc.ends]
            if any(lines.count(line) % 2 for line in lines):
                return True
        return False


def polygons_of(region: Region) -> list[shapely.Polygon]:
    """區域的每一塊，照原本的順序。"""
    return [region] if isinstance(region, shapely.Polygon) else list(region.geoms)


def part_regions(space: LastSpace, part_id: str) -> dict[str, Region]:
    """一個零件在每張地圖上的區域。零件沒有碰到的地圖不在結果裡。

    邊界從哪一段開始、順時針還是逆時針，都得到同一塊範圍。
    """
    part, at = _part(space, part_id)
    boundary = _trace(space, part['boundary'], at)
    holes = [_trace(space, hole, at) for hole in part.get('holes', [])]
    around = [loop for loop in (boundary, *holes) if loop.wraps()]
    if around and (len(around) != 2 or not boundary.wraps()):
        raise CodedError(
            'part-wraps-around',
            at,
            f'有 {len(around)} 圈邊界繞了鞋子一整圈；繞一圈的零件要剛好兩圈：'
            'boundary 一圈、holes 一圈，兩圈之間是零件',
        )
    regions = _regions(space, [boundary, *holes], at)
    for index, hole in enumerate(holes):
        # 整圈在一張地圖上的挖空，組多邊形的時候已經確認在零件裡面。跨過中線的是和外圈一起配對的：
        # 它如果不在零件裡面，配對的結果會把它自己變成零件的一塊，所以回頭確認兩者沒有重疊
        if hole.ring is not None or hole.wraps():
            continue
        for chart, gone in _regions(space, [hole], at).items():
            if chart in regions and regions[chart].intersection(gone).area > AREA_SLACK:
                raise CodedError('part-hole-outside', at, f'第 {index + 1} 個挖空的部分不在零件裡面')
    return regions


def part_edges(space: LastSpace, part_id: str) -> dict[str, shapely.MultiLineString]:
    """一個零件真正的邊，在每張地圖上各是哪幾條折線：照 ``boundary``、``holes`` 列出的順序與方向。

    「離邊多遠」要用它來量。沿著中線補上的那一段不在裡面，所以跨過中線的零件在中線附近離邊很遠。
    自己列出來的沿著中線的線是零件的邊，兩張地圖上（只要零件在那裡有區域）都算。
    """
    part, at = _part(space, part_id)
    loops = [part['boundary'], *part.get('holes', [])]
    for loop in loops:
        _check_closed(space, loop, at)
    segments = [segment for loop in loops for segment in loop]
    own = {chart for segment in segments if (chart := _own_chart(space, segment)) is not None}
    found: dict[str, shapely.MultiLineString] = {}
    for chart in constants().charts:
        if chart in own:
            paths = [
                _oriented(space, segment, chart)
                for segment in segments
                if _own_chart(space, segment) in (chart, None)
            ]
            found[chart] = shapely.MultiLineString(paths)
    return found


def wraps_around(space: LastSpace, part_id: str) -> bool:
    """這個零件是不是繞鞋子一整圈的帶子。這種零件是一個筒，不切開就攤不平。"""
    part, at = _part(space, part_id)
    return _trace(space, part['boundary'], at).wraps()


# ── 把一圈邊界拆到兩張地圖上 ──────────────────────────────────────────────────


def _part(space: LastSpace, part_id: str) -> tuple[Mapping[str, Any], str]:
    part: Mapping[str, Any] | None = space.shoe['parts'].get(part_id)
    at = f'parts.{part_id}'
    if part is None:
        raise CodedError('part-missing', at, '設計檔裡沒有這個零件')
    return part, at


def _ends(space: LastSpace, segment: Segment) -> tuple[str, str]:
    """照走的方向，這一段的起點與終點。"""
    edge = space.shoe['edges'][segment['edge']]
    start, end = edge['from'], edge['to']
    return (start, end) if segment['dir'] == 1 else (end, start)


def _check_closed(space: LastSpace, loop: Loop, at: str) -> None:
    for segment in loop:
        if segment['edge'] not in space.shoe['edges']:
            raise CodedError('part-edge-missing', at, f'邊界用到不存在的線 {segment["edge"]}')
    if not loop:
        raise CodedError('part-boundary-open', at, '邊界是空的')
    for index, segment in enumerate(loop):
        following = loop[(index + 1) % len(loop)]
        if _ends(space, segment)[1] != _ends(space, following)[0]:
            raise CodedError(
                'part-boundary-open',
                at,
                f'邊界沒有封口：{segment["edge"]} 的終點不是 {following["edge"]} 的起點',
            )


def _own_chart(space: LastSpace, segment: Segment) -> str | None:
    """這一段只在哪一張地圖上。沿著中線走的線兩張都有，回傳 ``None``。"""
    on: str = space.shoe['edges'][segment['edge']]['on']
    sides = constants().line_charts.get(on, (on,))
    return sides[0] if len(sides) == 1 else None


def _oriented(space: LastSpace, segment: Segment, chart: str) -> Floats:
    path = space.on_map(segment['edge'], chart)
    return path if segment['dir'] == 1 else path[::-1]


def _trace(space: LastSpace, loop: Loop, at: str) -> _Traced:
    """把一圈邊界拆成每張地圖上的幾段。

    沿著中線走的線不用留下：它兩端的位置已經記在前後兩段的端點上，中線上哪一段是裡面由配對決定。
    """
    _check_closed(space, loop, at)
    charts = [_own_chart(space, segment) for segment in loop]
    if all(chart is None for chart in charts):
        raise CodedError('part-region-empty', at, '整圈邊界都沿著中線走，沒有圍出任何範圍')
    # 換地圖、或剛離開中線上的線的地方，是新的一段
    starts = [i for i, chart in enumerate(charts) if chart is not None and charts[i - 1] != chart]
    if not starts:
        chart = charts[0]
        assert chart is not None  # 沒有換過地圖，也不是全部都在中線上
        return _Traced({}, (chart, _joined(space, loop, chart)[:-1]))
    arcs: dict[str, list[_Arc]] = {}
    for start in starts:
        chart = charts[start]
        assert chart is not None
        run = [loop[start]]
        while charts[(start + len(run)) % len(loop)] == chart:
            run.append(loop[(start + len(run)) % len(loop)])
        first, last = _ends(space, run[0])[0], _ends(space, run[-1])[1]
        path = _joined(space, run, chart)
        arcs.setdefault(chart, []).append(
            _Arc(path, (_on_center(space, first, at), _on_center(space, last, at)))
        )
    return _Traced(arcs)


def _joined(space: LastSpace, run: Loop, chart: str) -> Floats:
    """接在一起的幾段線連成一條折線，接點只留一個。"""
    pieces = [_oriented(space, segment, chart) for segment in run]
    return np.vstack([pieces[0], *[piece[1:] for piece in pieces[1:]]])


def _on_center(space: LastSpace, point_id: str, at: str) -> tuple[str, float]:
    """這個點在哪一條中線的哪個比例。鞋頭點、後跟點也算在中線上（比例 0）。"""
    for line, sides in constants().line_charts.items():
        if len(sides) > 1:
            t = line_parameter(dict(space.shoe['points'][point_id]), line)
            if t is not None:
                return line, t
    raise CodedError('part-boundary-open', at, f'邊界在點 {point_id} 換了地圖，但這個點不在中線上')


# ── 在一張地圖上圍成多邊形 ────────────────────────────────────────────────────


def _regions(space: LastSpace, loops: Sequence[_Traced], at: str) -> dict[str, Region]:
    """幾圈邊界（第一圈是外圈）在每張地圖上圍出的區域。"""
    found: dict[str, Region] = {}
    for chart in constants().charts:
        shells = _closed_along_center(
            space, chart, [arc for loop in loops for arc in loop.arcs.get(chart, [])]
        )
        outer, *holes = loops
        if outer.ring is not None and outer.ring[0] == chart:
            shells.append(outer.ring[1])
        gaps = [hole.ring[1] for hole in holes if hole.ring is not None and hole.ring[0] == chart]
        if not shells and not gaps:
            continue
        found[chart] = _assembled(shells, gaps, at, chart)
    if not found:  # 每張地圖都沒有東西：不會發生，_trace 已經擋掉整圈在中線上的
        raise CodedError('part-region-empty', at, '邊界沒有圍出任何範圍')
    return found


def _closed_along_center(space: LastSpace, chart: str, arcs: Sequence[_Arc]) -> list[Floats]:
    """把兩端停在中線上的幾段，沿著中線接成封閉的圈。"""
    # 每條中線上，碰到的地方照比例排好，兩個兩個配成「裡面」
    partner: dict[tuple[int, int], tuple[int, int]] = {}
    stops: dict[str, list[tuple[float, int, int]]] = {}
    for index, arc in enumerate(arcs):
        for end, (line, t) in enumerate(arc.ends):
            stops.setdefault(line, []).append((t, index, end))
    for touched in stops.values():
        touched.sort()
        for (_, a, a_end), (_, b, b_end) in zip(touched[::2], touched[1::2], strict=True):
            partner[(a, a_end)] = (b, b_end)
            partner[(b, b_end)] = (a, a_end)

    rings: list[Floats] = []
    used: set[int] = set()
    for first in range(len(arcs)):
        if first in used:
            continue
        pieces: list[Floats] = []
        index, entered = first, 0
        while index not in used:
            used.add(index)
            arc = arcs[index]
            pieces.append(arc.path if entered == 0 else arc.path[::-1])
            line, leaving = arc.ends[1 - entered]
            index, entered = partner[(index, 1 - entered)]
            arriving = arcs[index].ends[entered][1]
            pieces.append(space.line_piece(line, leaving, arriving, chart)[1:-1])
        rings.append(np.vstack(pieces))
    return rings


def _assembled(shells: Sequence[Floats], gaps: Sequence[Floats], at: str, chart: str) -> Region:
    """把外圈與挖空的圈組成區域，確認沒有交叉、挖空的都在裡面。"""
    solids = [_solid(ring, at, chart) for ring in shells]
    inside: list[list[Floats]] = [[] for _ in solids]
    for ring in gaps:
        gone = _solid(ring, at, chart)
        owner = next((index for index, solid in enumerate(solids) if solid.covers(gone)), None)
        if owner is None:
            raise CodedError('part-hole-outside', at, f'{chart} 的地圖上有挖空的部分不在零件裡面')
        inside[owner].append(ring)
    pieces = [
        shapely.orient_polygons(shapely.Polygon(shell, holes))
        for shell, holes in zip(shells, inside, strict=True)
    ]
    region = pieces[0] if len(pieces) == 1 else shapely.MultiPolygon(pieces)
    if not region.is_valid:
        raise CodedError(
            'part-boundary-crosses',
            at,
            f'{chart} 的地圖上，零件的幾圈邊界互相交叉（{shapely.is_valid_reason(region)}）',
        )
    return region


def _solid(ring: Floats, at: str, chart: str) -> shapely.Polygon:
    if len(ring) < 3:
        raise CodedError('part-region-empty', at, f'{chart} 的地圖上，邊界沒有圍出任何範圍')
    solid = shapely.Polygon(ring)
    if not solid.is_valid:
        raise CodedError(
            'part-boundary-crosses',
            at,
            f'{chart} 的地圖上，零件的邊界自己交叉了（{shapely.is_valid_reason(solid)}）',
        )
    if solid.area <= AREA_SLACK:
        raise CodedError('part-region-empty', at, f'{chart} 的地圖上，邊界圍出的面積是零')
    return solid
