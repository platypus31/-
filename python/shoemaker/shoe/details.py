"""細節在楦面地圖上的位置：把設計檔的 ``details`` 算成線與孔。

設計檔只記「沿著哪幾條邊、離邊多遠」這些數字，算法寫在 ``docs/spec/shoe-file.md`` 的「位置怎麼算」。
這個模組照那一節逐條實作，輸出全部是**地圖座標（公釐）**，每一筆都註明在哪一張地圖上：

- 紙版把它換到攤平的片上（``shoemaker.pack.patterns.FlatMesh.from_chart``）；
- 3D 把它升到楦面上（``LastSpace.lookup[chart].to_3d_many``；線要先用 ``shoemaker.last.charts.refine`` 加密）。

這裡只算位置，不決定看起來的樣子：一針裡線跡佔多長、人字車擺多寬，是用它的那一步的事。

規格沒有寫死、這裡採用的讀法
----------------------------

- **跨過中線的一段是連著的。** 沿邊的線在中線換到另一張地圖時，針距與孔距接著數，不從頭開始；
  ``LineMark.offset`` 是這一條的開頭在整段裡的弧長。內縮線中間斷掉（零件太窄）時也接著數，斷掉的地方不佔長度。
- **內凹轉角的圓弧屬於轉角兩邊的線。** 最近的邊界點就是那個角，兩條線都有它；只列了其中一條，圓弧也整段算進來。
- **繞一整圈、頭尾相接的線**，終點就是起點，終點不再排一個孔。
- **最後不滿一個針距的地方還是有一針**（比較短的一針）：規格說的是每一針的起點，沒說剩下的不車。
- **沒寫針距的車線**只有線，沒有每一針的位置：預設的針距是用它的那一步的設定。
- **鞋眼的位置照貝茲曲線本身算**，不照折線：折線離曲線最遠 0.05 公釐，但方向可以差一兩度，
  退進去幾公釐之後就差到 0.1 公釐以上。沿著基準線走的邊，方向用基準線的定義（``LastSpace.beside``）。
- **花樣的框線不畫在中線上。** 跨過中線的零件，中線那一段不是零件的邊，畫出來鞋頭正中間會多一條線。
- **菱格的兩組線方向相同時**（角度是 0、90、180）只算一組，不然每條線會疊著做兩次。
- **套結越過中線的那一截算到另一張地圖上。** ``inset`` 是 0、順著基準線的套結跟著基準線走。

放不下的怎麼辦
----------------

規則在規格的「放不下、被蓋住、貼著楦底線的怎麼辦」：

- 中心落在零件外面的孔與套結不做，記在 ``DetailMarks.dropped``，不悄悄少一個。
- 中心在零件裡、但邊緣切到零件的邊的孔照樣算，標上 ``over_edge``。
- 整段都放不進零件的線（例如離邊的距離比零件的一半還寬）也記在 ``dropped``。
- 被上面的零件蓋住的、貼著楦底線的都照樣算。

代號（位置是 ``details.<代號>``；前四個和診斷的代號相同）：

| 代號 | 意思 |
|---|---|
| ``detail-part-missing`` | 細節所在的零件不存在 |
| ``detail-edge-missing`` | 細節提到的線不存在 |
| ``detail-edge-not-on-part`` | 細節提到的線不在這個零件的邊界上 |
| ``detail-missing`` | 設計檔裡沒有這個細節 |
| ``detail-kind-unknown`` | 不認得的種類 |
| ``detail-edge-side`` | 分不出零件在線的哪一邊（零件在那裡比 0.001 公釐還窄） |
"""

import math
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np
import shapely

from shoemaker.errors import CodedError
from shoemaker.last.charts import ON_CHART
from shoemaker.mesh import Floats
from shoemaker.shared import constants
from shoemaker.shoe.regions import AREA_SLACK, Region, part_regions
from shoemaker.shoe.space import DIRECTION_SPAN, LastSpace

__all__ = [
    'DetailMarks',
    'Dropped',
    'HoleMark',
    'LineMark',
    'TackMark',
    'design_marks',
    'detail_marks',
]

type Detail = Mapping[str, Any]
type Spot = tuple[float, float]

ARC_SAG = 1e-4
"""圓弧換成折線時，弦離圓弧最遠這麼多（公釐）。比存檔的精度小一級，接點才不會因此裂開。"""

_CLIP_SLACK = 1e-9
"""判斷「比 inset 還近」時讓開的一點點（公釐）：自己那條邊的距離剛好是 inset，捨入不能讓它把自己切掉。"""

_AT_CORNER = 1e-6
"""沿著線走到離轉角這麼近（公釐），就算到了轉角。"""


# ── 結果 ──────────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True, eq=False)
class LineMark:
    """一條線，整條都在同一張地圖上。"""

    detail: str
    kind: str
    chart: str
    path: Floats
    """地圖座標的折線（n×2，公釐）。沿邊的線照零件邊界走的方向。"""
    role: Literal['inset', 'grid', 'frame']
    """``inset`` 沿邊的內縮線、``grid`` 花樣的格線、``frame`` 花樣的外框。"""
    run: int
    """沿邊的線屬於第幾段（規格的「一段」，從 0 數）；格線是第幾組（0 是 ``angle``、1 是 ``−angle``）；外框是 0。"""
    offset: float = 0.0
    """這一條的開頭在整段裡的弧長。一段被中線或太窄的地方切成幾條時，用它把針距接起來。"""
    closed: bool = False
    """是不是頭尾相接的一圈（頭尾是同一個位置，最後一個點重複第一個點）。"""
    width: float | None = None
    """線寬（以這條線為中心，兩邊各一半）。車線沒有。"""
    style: str | None = None
    """車線的樣式：``straight`` 或 ``zigzag``。其他的線沒有。"""
    stitches: Floats | None = None
    """每一針的起點（k×2）。不是車線、或沒寫針距時是 ``None``。"""
    directions: Floats | None = None
    """每一針起點的前進方向（k×2，單位向量），和 ``stitches`` 一列對一列。人字車往它的兩側擺。"""

    @property
    def length(self) -> float:
        return float(_lengths(self.path)[-1])


@dataclass(frozen=True, slots=True)
class HoleMark:
    """一個圓：沖孔、鞋眼、透氣孔的孔，或印刷的網點。"""

    detail: str
    kind: str
    chart: str
    center: Spot
    radius: float
    index: int
    """第幾個，從 0 數。鞋眼是它在 ``at`` 裡的順序（穿鞋帶的編號）；沖孔在每一段裡各自從 0 數；
    透氣孔是「第幾排 × 每排幾個 + 排裡第幾個」，兩側相同；網點是它在框裡的順序。
    前後不連續代表中間有不做的。"""
    run: int = 0
    """沖孔屬於第幾段。其他的是 0。"""
    over_edge: bool = False
    """孔的邊緣切到零件的邊。中心還在零件裡，所以照樣算，但多半要請設計的人看一下。網點不標。"""


@dataclass(frozen=True, slots=True, eq=False)
class TackMark:
    """一處套結。"""

    detail: str
    chart: str
    """中心在哪一張地圖上。"""
    center: Spot
    direction: Spot
    """長的那個方向（單位向量）。"""
    length: float
    width: float
    lines: tuple[tuple[str, Floats], ...]
    """套結的中心線落在零件裡的部分：（哪一張地圖、折線）。越過中線的套結在兩張地圖上各一條。"""
    over_edge: bool = False
    """有一截超出零件：``lines`` 的總長比 ``length`` 短。"""


@dataclass(frozen=True, slots=True)
class Dropped:
    """放不進零件、所以沒有做的一個。"""

    detail: str
    what: Literal['hole', 'tack', 'line']
    reason: Literal['outside-part', 'no-room']
    """``outside-part``：中心在零件外面。``no-room``：零件裡沒有離邊這麼遠的地方，整段（或整片花樣）都沒有。"""
    index: int
    """第幾個孔（同 ``HoleMark.index``）、第幾段。"""
    chart: str | None = None
    where: Spot | None = None
    """本來該在的位置。整段都放不下時沒有單一的位置。"""


@dataclass(frozen=True, slots=True, eq=False)
class DetailMarks:
    """一個細節算出來的全部東西。"""

    detail: str
    kind: str
    part: str
    lines: tuple[LineMark, ...] = ()
    holes: tuple[HoleMark, ...] = ()
    """要打穿的孔：沖孔、鞋眼、透氣孔。"""
    dots: tuple[HoleMark, ...] = ()
    """印刷的網點。和孔分開，是因為網點不打穿：混在一起，裁切的人會照著打洞。"""
    tacks: tuple[TackMark, ...] = ()
    dropped: tuple[Dropped, ...] = ()


def detail_marks(space: LastSpace, detail_id: str) -> DetailMarks:
    """一個細節在楦面地圖上的線與孔。"""
    return _marks(space, detail_id, {})


def design_marks(space: LastSpace) -> dict[str, DetailMarks]:
    """整份設計檔每個細節的線與孔，照檔案裡的順序。同一個零件的區域只算一次。"""
    parts: dict[str, _Part] = {}
    return {detail_id: _marks(space, detail_id, parts) for detail_id in space.shoe['details']}


def _marks(space: LastSpace, detail_id: str, parts: 'dict[str, _Part]') -> DetailMarks:
    at = f'details.{detail_id}'
    detail: Detail | None = space.shoe['details'].get(detail_id)
    if detail is None:
        raise CodedError('detail-missing', at, '設計檔裡沒有這個細節')
    part_id = detail['part']
    if part_id not in space.shoe['parts']:
        raise CodedError('detail-part-missing', at, f'細節所在的零件 {part_id} 不存在')
    if part_id not in parts:
        parts[part_id] = _Part(space, part_id)
    part, kind = parts[part_id], detail['kind']
    if kind in ('stitch', 'emboss-line', 'bead'):
        return _edge_lines(part, detail_id, detail)
    if kind == 'punch-row':
        return _punch_row(part, detail_id, detail)
    if kind == 'eyelets':
        return _eyelets(part, detail_id, detail)
    if kind == 'perforation':
        return _perforation(part, detail_id, detail)
    if kind == 'pattern':
        return _pattern(part, detail_id, detail)
    if kind == 'print':
        return _print(part, detail_id, detail)
    if kind == 'tack':
        return _tack(part, detail_id, detail)
    raise CodedError('detail-kind-unknown', at, f'不認得這種細節：{kind}')


# ── 零件的邊 ──────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True, eq=False)
class _Side:
    """零件的一條邊在一張地圖上的樣子，照零件邊界走的方向。"""

    path: Floats
    headings: Floats
    """每一小段的方向（單位向量）。"""
    inward: int
    """零件在前進方向的左手邊（1）還是右手邊（-1）。"""


@dataclass(frozen=True, slots=True)
class _Segment:
    edge: str
    dir: int
    sides: dict[str, _Side]
    """在哪幾張地圖上是零件的邊。沿著中線走的線，只有零件靠著它的那張地圖才算。"""


@dataclass(frozen=True, slots=True)
class _Run:
    """規格的「一段」：``edges`` 列出的線裡，在同一圈邊界上連著的一串。"""

    loop: int
    segments: tuple[int, ...]
    whole: bool
    """整圈都列了。"""


class _Part:
    """一個零件的區域與邊，同一個零件的幾個細節共用。"""

    def __init__(self, space: LastSpace, part_id: str) -> None:
        self.space = space
        self.regions: dict[str, Region] = part_regions(space, part_id)
        for region in self.regions.values():
            shapely.prepare(region)
        part = space.shoe['parts'][part_id]
        self.loops = [
            [self._segment(segment, part_id) for segment in loop]
            for loop in (part['boundary'], *part.get('holes', []))
        ]
        # 每張地圖上零件的邊，拆成一小段一小段（起點、終點）：「離邊多遠」都量到這些小段
        self.walls: dict[str, tuple[Floats, Floats]] = {}
        self.edges: dict[str, shapely.MultiLineString] = {}
        for chart in self.regions:
            paths = [s.sides[chart].path for loop in self.loops for s in loop if chart in s.sides]
            self.edges[chart] = shapely.MultiLineString(paths)
            self.walls[chart] = (
                np.vstack([path[:-1] for path in paths]),
                np.vstack([path[1:] for path in paths]),
            )

    def _segment(self, segment: Mapping[str, Any], part_id: str) -> _Segment:
        edge_id = segment['edge']
        on = self.space.shoe['edges'][edge_id]['on']
        charts = constants().line_charts.get(on, (on,))
        sides: dict[str, _Side] = {}
        for chart in charts:
            if chart not in self.regions:
                continue
            path = self.space.on_map(edge_id, chart)[:: segment['dir']]
            steps = np.hypot(*np.diff(path, axis=0).T)
            path = np.vstack([path[:1], path[1:][steps > 0]])
            steps = steps[steps > 0]
            if not len(steps):
                continue
            headings = np.diff(path, axis=0) / steps[:, None]
            longest = int(np.argmax(steps))
            middle = (path[longest] + path[longest + 1]) / 2
            aside = _left(headings[longest]) * ON_CHART
            on_left = bool(shapely.contains_xy(self.regions[chart], *(middle + aside)))
            on_right = bool(shapely.contains_xy(self.regions[chart], *(middle - aside)))
            if on_left != on_right:
                sides[chart] = _Side(path, headings, 1 if on_left else -1)
        if not sides:
            raise CodedError(
                'detail-edge-side', f'parts.{part_id}', f'分不出零件在線 {edge_id} 的哪一邊，零件在那裡太窄'
            )
        return _Segment(edge_id, segment['dir'], sides)

    def holds(self, chart: str, spot: Floats) -> bool:
        """這個位置在不在零件裡。離邊不到存檔的精度也算。"""
        region = self.regions.get(chart)
        return region is not None and bool(shapely.distance(region, shapely.Point(spot)) <= ON_CHART)

    def runs(self, detail: Detail, at: str) -> list[_Run]:
        """細節沿著走的是哪幾段。"""
        wanted = detail.get('edges')
        if wanted is None:
            return [_Run(0, tuple(range(len(self.loops[0]))), whole=True)]
        self.check_edges(wanted, at)
        found: list[_Run] = []
        for loop_index, loop in enumerate(self.loops):
            listed = [segment.edge in wanted for segment in loop]
            count = len(loop)
            if all(listed):
                found.append(_Run(loop_index, tuple(range(count)), whole=True))
                continue
            for start in range(count):
                if listed[start] and not listed[start - 1]:
                    run = [start]
                    while listed[(run[-1] + 1) % count]:
                        run.append((run[-1] + 1) % count)
                    found.append(_Run(loop_index, tuple(run), whole=False))
        return found

    def check_edges(self, wanted: Sequence[str], at: str) -> None:
        on_part = {segment.edge for loop in self.loops for segment in loop}
        for edge_id in wanted:
            if edge_id not in self.space.shoe['edges']:
                raise CodedError('detail-edge-missing', at, f'細節提到的線 {edge_id} 不存在')
            if edge_id not in on_part:
                raise CodedError('detail-edge-not-on-part', at, f'線 {edge_id} 不在這個零件的邊界上')


def _left(heading: Floats) -> Floats:
    """往左轉九十度。"""
    return np.stack([-heading[..., 1], heading[..., 0]], axis=-1)


def _lengths(path: Floats) -> Floats:
    """從折線的開頭走到每個點的弧長。"""
    return np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(path, axis=0).T))])


def _spot(point: Floats) -> Spot:
    return float(point[0]), float(point[1])


# ── 內縮線 ────────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True, eq=False)
class _Piece:
    chart: str
    path: Floats


@dataclass(frozen=True, slots=True, eq=False)
class _Strand:
    """把邊往裡推 inset 之後的一串小線段，還沒切掉離別的邊太近的部分。"""

    chart: str
    path: Floats
    sag: float
    """弦離圓弧最遠多少。直的是 0。"""


def _inset_line(part: _Part, run: _Run, inset: float) -> list[_Piece]:
    """一段的內縮線：零件裡離邊剛好 ``inset``、最近的邊界點在這一段上的那些點。照邊界走的方向排好。

    做法是把每一小段邊平行往裡推、在內縮線的外側轉彎的角補上圓弧，再切掉離任何一條邊不到 ``inset``
    的部分。剩下的就是定義說的那些點，而且每一點是由哪一條邊推出來的本來就知道。
    """
    pieces: list[_Piece] = []
    for strand in _strands(part, run, inset):
        for path in _kept(part, strand, inset) if inset > 0 else [strand.path]:
            last = pieces[-1] if pieces else None
            if (
                last is not None
                and last.chart == strand.chart
                and math.dist(last.path[-1], path[0]) <= constants().point_coincidence
            ):
                pieces[-1] = _Piece(last.chart, np.vstack([last.path, path[1:]]))
            else:
                pieces.append(_Piece(strand.chart, path))
    return [piece for piece in pieces if _lengths(piece.path)[-1] > constants().point_coincidence]


def _strands(part: _Part, run: _Run, inset: float) -> Iterator[_Strand]:
    loop = part.loops[run.loop]
    count = len(loop)
    arriving: str | None = None
    for order, index in enumerate(run.segments):
        segment, before, after = loop[index], loop[index - 1], loop[(index + 1) % count]
        # 沿著中線走的邊可能兩張地圖都有：先接著上一條所在的那張
        for chart in sorted(segment.sides, key=lambda name: name != arriving):
            arriving = chart
            side = segment.sides[chart]
            if inset == 0:
                yield _Strand(chart, side.path, 0.0)
                continue
            push = _left(side.headings) * side.inward * inset
            if chart not in before.sides:
                yield from _corner(chart, side, 0, None, side.headings[0], inset)
            elif order == 0 and not run.whole:
                yield from _corner(chart, side, 0, before.sides[chart].headings[-1], side.headings[0], inset)
            for k in range(len(push)):
                yield _Strand(chart, np.stack([side.path[k] + push[k], side.path[k + 1] + push[k]]), 0.0)
                if k + 1 < len(push):
                    yield from _corner(chart, side, k + 1, side.headings[k], side.headings[k + 1], inset)
            following = after.sides[chart].headings[0] if chart in after.sides else None
            yield from _corner(chart, side, len(push), side.headings[-1], following, inset)


def _corner(
    chart: str, side: _Side, index: int, arriving: Floats | None, leaving: Floats | None, inset: float
) -> Iterator[_Strand]:
    """一個角外側的圓弧。內縮線在角的內側時沒有圓弧，兩邊推出來的線自己會相交。

    邊停在中線上時只有一邊（另一邊是 ``None``）：繞半圈，超出零件的部分之後會切掉。
    """
    if arriving is not None and leaving is not None:
        turn = math.atan2(
            arriving[0] * leaving[1] - arriving[1] * leaving[0], float(np.dot(arriving, leaving))
        )
        if turn * side.inward >= 0:
            return
        first = _left(arriving) * side.inward
    else:
        turn = -math.pi * side.inward
        if arriving is not None:
            first = _left(arriving) * side.inward
        else:
            assert leaving is not None
            first = -_left(leaving) * side.inward
    if abs(turn) * inset <= _CLIP_SLACK:
        return
    steps = _arc_steps(abs(turn), inset)
    angles = np.linspace(0.0, turn, steps + 1)
    around = np.stack(
        [
            first[0] * np.cos(angles) - first[1] * np.sin(angles),
            first[0] * np.sin(angles) + first[1] * np.cos(angles),
        ],
        axis=1,
    )
    yield _Strand(chart, side.path[index] + around * inset, inset * (1 - math.cos(abs(turn) / steps / 2)))


def _arc_steps(angle: float, radius: float) -> int:
    """半徑 ``radius`` 的圓弧轉 ``angle`` 弧度要切成幾段，弦才不會離圓弧超過 ``ARC_SAG``。"""
    widest = 2 * math.acos(max(0.0, 1 - ARC_SAG / radius))
    return max(1, math.ceil(angle / widest))


def _kept(part: _Part, strand: _Strand, inset: float) -> list[Floats]:
    """切掉離邊不到 ``inset`` 的、以及越過中線跑出零件的部分，剩下的接成折線。"""
    reach = inset - strand.sag - _CLIP_SLACK
    starts, ends = strand.path[:-1], strand.path[1:]
    near = _too_close(starts, ends, part.walls[strand.chart], reach)
    region = part.regions[strand.chart]
    pieces: list[Floats] = []
    for start, end, gone in zip(starts, ends, near, strict=True):
        for low, high in _outside(gone):
            piece = np.stack([start + (end - start) * low, start + (end - start) * high])
            for inside in _clipped(piece, region):
                if pieces and math.dist(pieces[-1][-1], inside[0]) <= _CLIP_SLACK:
                    pieces[-1] = np.vstack([pieces[-1], inside[1:]])
                else:
                    pieces.append(inside)
    return pieces


def _clipped(piece: Floats, region: Region) -> list[Floats]:
    """一小段直線在區域裡的部分，方向不變。"""
    line = shapely.LineString(piece)
    if shapely.covers(region, line):
        return [piece]
    inside = [
        np.asarray(part.coords)
        for part in shapely.get_parts(shapely.intersection(line, region))
        if part.geom_type == 'LineString' and part.length > _CLIP_SLACK
    ]
    heading = piece[1] - piece[0]
    inside = [part if np.dot(part[-1] - part[0], heading) > 0 else part[::-1] for part in inside]
    return sorted(inside, key=lambda part: float(np.dot(part[0] - piece[0], heading)))


def _outside(gone: list[tuple[float, float]]) -> Iterator[tuple[float, float]]:
    """0 到 1 之間，沒有被這些區間蓋住的部分。"""
    reached = 0.0
    for low, high in sorted(gone):
        if low > reached:
            yield reached, low
        reached = max(reached, high)
    if reached < 1.0:
        yield reached, 1.0


def _too_close(
    starts: Floats, ends: Floats, walls: tuple[Floats, Floats], reach: float
) -> list[list[tuple[float, float]]]:
    """每一小段直線上，離任何一條邊不到 ``reach`` 的是哪幾個區間（比例）。

    離一小段邊不到 ``reach`` 的範圍是一個跑道形（長方形加兩個半圓），是凸的，
    所以一條直線穿過它只會有一個區間，兩端直接解得出來。
    """
    found: list[list[tuple[float, float]]] = [[] for _ in starts]
    if reach <= 0:
        return found
    wall_start, wall_end = walls
    wall_low = np.minimum(wall_start, wall_end) - reach
    wall_high = np.maximum(wall_start, wall_end) + reach
    for first in range(0, len(starts), 512):
        chunk = slice(first, first + 512)
        low = np.minimum(starts[chunk], ends[chunk])[:, None]
        high = np.maximum(starts[chunk], ends[chunk])[:, None]
        mine, wall = np.nonzero(np.all((low < wall_high) & (high > wall_low), axis=2))
        mine = mine + first
        enters, leaves = _through_stadium(starts[mine], ends[mine], wall_start[wall], wall_end[wall], reach)
        for k in np.flatnonzero(leaves > enters):
            found[mine[k]].append((float(enters[k]), float(leaves[k])))
    return found


def _through_stadium(a: Floats, b: Floats, c: Floats, d: Floats, reach: float) -> tuple[Floats, Floats]:
    """線段 ab 在「離線段 cd 不到 ``reach``」的範圍裡的區間（比例，沒有的話起點比終點大）。一列一組。"""
    step = b - a
    enters, leaves = np.full(len(a), np.inf), np.full(len(a), -np.inf)
    square = np.sum(step * step, axis=1)

    def add(low: Floats, high: Floats, valid: Any) -> None:
        nonlocal enters, leaves
        valid = valid & (high > low)
        enters = np.where(valid, np.minimum(enters, low), enters)
        leaves = np.where(valid, np.maximum(leaves, high), leaves)

    for center in (c, d):
        from_center = a - center
        middle = -np.sum(from_center * step, axis=1) / square
        # 圓心到直線的垂直距離
        aside = np.abs(from_center[:, 0] * step[:, 1] - from_center[:, 1] * step[:, 0]) / np.sqrt(square)
        half = np.sqrt(np.maximum(reach * reach - aside * aside, 0.0) / square)
        add(middle - half, middle + half, aside < reach)
    span = d - c
    size = np.hypot(span[:, 0], span[:, 1])
    unit = span / size[:, None]
    lows, highs = [], []
    for axis, low, high in (
        (unit, np.zeros_like(size), size),
        (_left(unit), np.full_like(size, -reach), np.full_like(size, reach)),
    ):
        begin = np.sum((a - c) * axis, axis=1)
        speed = np.sum(step * axis, axis=1)
        flat = speed == 0
        safe = np.where(flat, 1.0, speed)
        one, two = (low - begin) / safe, (high - begin) / safe
        within = (begin > low) & (begin < high)
        lows.append(np.where(flat, np.where(within, -np.inf, np.inf), np.minimum(one, two)))
        highs.append(np.where(flat, np.where(within, np.inf, -np.inf), np.maximum(one, two)))
    add(np.maximum(*lows), np.minimum(*highs), True)
    return np.maximum(enters, 0.0), np.minimum(leaves, 1.0)


# ── 沿著內縮線排 ──────────────────────────────────────────────────────────────


def _is_closed(part: _Part, run: _Run, pieces: list[_Piece]) -> bool:
    """整段走完回到起點。起點剛好在中線上時，頭尾在兩張地圖上，要看兩端是不是都停在中線上。"""
    if not run.whole:
        return False
    first, last = pieces[0], pieces[-1]
    near = constants().point_coincidence
    if first.chart == last.chart:
        return math.dist(first.path[0], last.path[-1]) <= near
    return any(
        len(sides) > 1
        and all(
            shapely.distance(
                shapely.LineString(part.space.line_on_chart(line, piece.chart)), shapely.Point(end)
            )
            <= near
            for piece, end in ((first, first.path[0]), (last, last.path[-1]))
        )
        for line, sides in constants().line_charts.items()
    )


@dataclass(frozen=True, slots=True, eq=False)
class _Placed:
    """排在內縮線上的一個位置。"""

    piece: int
    point: Floats
    heading: Floats


def _placed(pieces: list[_Piece], distances: Floats) -> list[_Placed]:
    """從一段的開頭沿著內縮線走這些距離，各在哪裡、往哪個方向。剛好在轉角時用往前走的方向。"""
    along = [_lengths(piece.path) for piece in pieces]
    offsets = np.concatenate([[0.0], np.cumsum([lengths[-1] for lengths in along])])
    found = []
    for distance in distances:
        index = min(int(np.searchsorted(offsets, distance + _AT_CORNER, side='right')) - 1, len(pieces) - 1)
        path, lengths = pieces[index].path, along[index]
        here = min(distance - offsets[index], lengths[-1])
        k = min(int(np.searchsorted(lengths, here + _AT_CORNER, side='right')) - 1, len(path) - 2)
        heading = path[k + 1] - path[k]
        size = math.hypot(*heading)
        found.append(_Placed(index, path[k] + heading * (max(0.0, here - lengths[k]) / size), heading / size))
    return found


def _edge_lines(part: _Part, detail_id: str, detail: Detail) -> DetailMarks:
    """車線、壓紋線、熱熔膠條。"""
    kind, pitch = detail['kind'], detail.get('pitch')
    stitched = kind == 'stitch'
    lines: list[LineMark] = []
    dropped: list[Dropped] = []
    for run_index, run in enumerate(part.runs(detail, f'details.{detail_id}')):
        pieces = _inset_line(part, run, float(detail['inset']))
        if not pieces:
            dropped.append(Dropped(detail_id, 'line', 'no-room', run_index))
            continue
        closed = len(pieces) == 1 and _is_closed(part, run, pieces)
        sizes = [float(_lengths(piece.path)[-1]) for piece in pieces]
        placed: list[_Placed] = []
        if stitched and pitch is not None:
            # 最後一針的起點要在終點之前；剩下不到存檔精度的不算一針
            count = max(1, math.ceil((sum(sizes) - ON_CHART) / pitch))
            placed = _placed(pieces, np.arange(count) * pitch)
        for index, piece in enumerate(pieces):
            mine = [stitch for stitch in placed if stitch.piece == index]
            lines.append(
                LineMark(
                    detail_id,
                    kind,
                    piece.chart,
                    piece.path,
                    'inset',
                    run_index,
                    offset=sum(sizes[:index]),
                    closed=closed,
                    width=None if stitched else float(detail['width']),
                    style=detail.get('style', 'straight') if stitched else None,
                    stitches=(
                        np.array([stitch.point for stitch in mine]).reshape(-1, 2)
                        if stitched and pitch is not None
                        else None
                    ),
                    directions=(
                        np.array([stitch.heading for stitch in mine]).reshape(-1, 2)
                        if stitched and pitch is not None
                        else None
                    ),
                )
            )
    return DetailMarks(detail_id, kind, detail['part'], lines=tuple(lines), dropped=tuple(dropped))


# ── 孔 ────────────────────────────────────────────────────────────────────────


def _punch_row(part: _Part, detail_id: str, detail: Detail) -> DetailMarks:
    step, radii = float(detail['step']), detail['radii']
    holes: list[HoleMark] = []
    dropped: list[Dropped] = []
    for run_index, run in enumerate(part.runs(detail, f'details.{detail_id}')):
        pieces = _inset_line(part, run, float(detail['inset']))
        if not pieces:
            dropped.append(Dropped(detail_id, 'line', 'no-room', run_index))
            continue
        total = sum(float(_lengths(piece.path)[-1]) for piece in pieces)
        if _is_closed(part, run, pieces):
            count = max(1, math.ceil((total - ON_CHART) / step))
        else:
            count = math.floor((total + ON_CHART) / step) + 1
        for k, place in enumerate(_placed(pieces, np.arange(count) * step)):
            chart, radius = pieces[place.piece].chart, float(radii[k % len(radii)])
            holes.append(_hole(part, detail_id, detail, chart, place.point, radius, k, run_index))
    return DetailMarks(detail_id, detail['kind'], detail['part'], holes=tuple(holes), dropped=tuple(dropped))


def _hole(
    part: _Part,
    detail_id: str,
    detail: Detail,
    chart: str,
    center: Floats,
    radius: float,
    index: int,
    run: int = 0,
) -> HoleMark:
    room = float(shapely.distance(part.edges[chart], shapely.points(center)))
    over = room < radius - ON_CHART
    return HoleMark(detail_id, detail['kind'], chart, _spot(center), radius, index, run, over)


def _hole_or_dropped(
    part: _Part, detail_id: str, detail: Detail, spots: list[tuple[int, str, Floats]]
) -> DetailMarks:
    """中心在零件裡的打孔，在外面的記下來。"""
    radius = float(detail['radius'])
    return DetailMarks(
        detail_id,
        detail['kind'],
        detail['part'],
        holes=tuple(
            _hole(part, detail_id, detail, chart, spot, radius, index)
            for index, chart, spot in spots
            if part.holds(chart, spot)
        ),
        dropped=tuple(
            Dropped(detail_id, 'hole', 'outside-part', index, chart, _spot(spot))
            for index, chart, spot in spots
            if not part.holds(chart, spot)
        ),
    )


@dataclass(frozen=True, slots=True, eq=False)
class _Rail:
    """鞋眼沿著走的一條邊：弧長與參數的對照。參數是貝茲曲線的 u，或基準線的比例 t。"""

    segment: _Segment
    chart: str
    lengths: Floats
    params: Floats


def _rail(space: LastSpace, segment: _Segment) -> _Rail:
    edge = space.shoe['edges'][segment.edge]
    if 'h1' in edge:
        params = np.linspace(0.0, 1.0, 1025)[:: segment.dir]
        return _Rail(segment, edge['on'], _lengths(_cubic(space.cubic(segment.edge), params)[0]), params)
    chart = next(iter(segment.sides))
    side = segment.sides[chart]
    # 沿著基準線走的邊，頂點就是基準線的頂點加上兩端，比例用位置在基準線上的弧長換回來
    line = space.line_on_chart(edge['on'], chart)
    whole = shapely.LineString(line)
    data = space.charts.lines[edge['on']]
    passed = np.array([whole.project(shapely.Point(point)) for point in side.path])
    return _Rail(segment, chart, _lengths(side.path), np.interp(passed, _lengths(line), data.t))


def _cubic(control: Floats, u: Floats) -> tuple[Floats, Floats]:
    """三次貝茲曲線在參數 ``u`` 的位置與導數。"""
    p0, p1, p2, p3 = control
    u = np.asarray(u, dtype=np.float64)[:, None]
    v = 1 - u
    where = v**3 * p0 + 3 * v * v * u * p1 + 3 * v * u * u * p2 + u**3 * p3
    speed = 3 * v * v * (p1 - p0) + 6 * v * u * (p2 - p1) + 3 * u * u * (p3 - p2)
    return where, speed


def _eyelets(part: _Part, detail_id: str, detail: Detail) -> DetailMarks:
    space, inset = part.space, float(detail['inset'])
    rails = [
        _rail(space, part.loops[run.loop][index])
        for run in part.runs(detail, f'details.{detail_id}')
        for index in run.segments
    ]
    ends = np.cumsum([rail.lengths[-1] for rail in rails])
    total = float(ends[-1])
    spots = []
    for order, ratio in enumerate(detail['at']):
        distance = ratio * total
        # 剛好在接點上的算前一條線的終點
        which = int(np.searchsorted(ends, distance - constants().ratio_coincidence * total))
        rail = rails[min(which, len(rails) - 1)]
        here = float(np.clip(distance - (ends[which] - rail.lengths[-1]), 0.0, rail.lengths[-1]))
        param = float(np.interp(here, rail.lengths, rail.params))
        edge = space.shoe['edges'][rail.segment.edge]
        if 'h1' not in edge:
            spots.append((order, rail.chart, space.beside(edge['on'], param, inset, rail.chart)))
            continue
        control = space.cubic(rail.segment.edge)
        where, speed = _cubic(control, np.array([param]))
        heading = speed[0] * rail.segment.dir
        if math.hypot(*heading) < ON_CHART:
            # 控制點和端點重合的那一頭導數是零，改看旁邊一小段
            around, _ = _cubic(control, np.clip([param - 1e-3, param + 1e-3], 0.0, 1.0))
            heading = (around[1] - around[0]) * rail.segment.dir
        inward = _left(heading / math.hypot(*heading)) * rail.segment.sides[rail.chart].inward
        spots.append((order, rail.chart, where[0] + inward * inset))
    return _hole_or_dropped(part, detail_id, detail, spots)


def _perforation(part: _Part, detail_id: str, detail: Detail) -> DetailMarks:
    line, count, insets = detail['line'], detail['count'], detail['insets']
    start, end = float(detail['from']), float(detail['to'])
    spots = []
    for chart in constants().line_charts[line]:
        if chart not in part.regions:
            continue
        for row in range(count):
            t = (start + end) / 2 if count == 1 else start + (end - start) * row / (count - 1)
            for column, inset in enumerate(insets):
                spot = part.space.beside(line, min(max(t, 0.0), 1.0), float(inset), chart)
                spots.append((row * len(insets) + column, chart, spot))
    return _hole_or_dropped(part, detail_id, detail, spots)


# ── 整片的花樣 ────────────────────────────────────────────────────────────────


def _near(starts: Floats, ends: Floats, distance: float) -> Any:
    """離這些小線段不到 ``distance`` 的範圍。

    一小段一小段各自往外長再合起來，不把整條折線一次交給 ``buffer``：後者會先把折線簡化，
    誤差是距離的百分之一，離邊 11 公釐時就差 0.1 公釐。
    """
    lines = shapely.linestrings(np.stack([starts, ends], axis=1))
    quarter = _arc_steps(math.pi / 2, distance)
    return shapely.union_all(shapely.buffer(lines, distance, quad_segs=quarter))


def _pattern_area(part: _Part, chart: str, detail: Detail, at: str) -> Any:
    area: Any = part.regions[chart]
    if detail['margin'] > 0:
        area = shapely.difference(area, _near(*part.walls[chart], float(detail['margin'])))
    clear = detail.get('clear')
    if clear is not None:
        part.check_edges(clear['edges'], at)
        for loop in part.loops:
            for segment in loop:
                if segment.edge in clear['edges'] and chart in segment.sides:
                    path = segment.sides[chart].path
                    area = shapely.difference(area, _near(path[:-1], path[1:], float(clear['distance'])))
    solids = [
        piece for piece in shapely.get_parts(area) if piece.geom_type == 'Polygon' and piece.area > AREA_SLACK
    ]
    return shapely.MultiPolygon(solids)


def _pattern(part: _Part, detail_id: str, detail: Detail) -> DetailMarks:
    pitch, angle = float(detail['pitch']), float(detail['angle'])
    at = f'details.{detail_id}'
    lines: list[LineMark] = []

    def add(chart: str, geometry: Any, role: Literal['grid', 'frame'], run: int) -> None:
        for piece in shapely.get_parts(geometry):
            if piece.geom_type not in ('LineString', 'LinearRing'):
                continue
            if piece.length <= constants().point_coincidence:
                continue
            path = np.asarray(piece.coords)
            lines.append(
                LineMark(
                    detail_id,
                    detail['kind'],
                    chart,
                    path,
                    role,
                    run,
                    closed=role == 'frame' and bool(piece.is_ring),
                    width=float(detail['width']),
                )
            )

    for chart, region in part.regions.items():
        area = _pattern_area(part, chart, detail, at)
        if area.is_empty:
            continue
        x0, y0, x1, y1 = area.bounds
        middle = np.array([(x0 + x1) / 2, (y0 + y1) / 2])
        reach = math.hypot(x1 - x0, y1 - y0) / 2 + 1.0
        most = math.floor(reach / pitch)
        parallel = abs(math.sin(math.radians(2 * angle))) < 1e-9
        for family, degrees in enumerate((angle,) if parallel else (angle, -angle)):
            heading = np.array([math.cos(math.radians(degrees)), math.sin(math.radians(degrees))])
            for k in range(-most, most + 1):
                base = middle + _left(heading) * (k * pitch)
                line = shapely.LineString([base - heading * reach, base + heading * reach])
                add(chart, shapely.intersection(line, area), 'grid', family)
        if detail.get('frame'):
            outline = shapely.difference(area.boundary, _seam(part, chart, region))
            if outline.geom_type == 'MultiLineString':
                outline = shapely.line_merge(outline)
            add(chart, outline, 'frame', 0)
    dropped = () if lines else (Dropped(detail_id, 'line', 'no-room', 0),)
    return DetailMarks(detail_id, detail['kind'], detail['part'], lines=tuple(lines), dropped=dropped)


def _seam(part: _Part, chart: str, region: Region) -> Any:
    """零件區域的外圍裡不是零件的邊的部分（沿著中線補上的），往兩邊加寬一點點好拿來扣。"""
    rest = shapely.difference(region.boundary, shapely.buffer(part.edges[chart], ON_CHART))
    pieces = [piece for piece in shapely.get_parts(rest) if piece.length > constants().point_coincidence]
    return shapely.buffer(shapely.MultiLineString(pieces), 2 * ON_CHART)


# ── 印刷 ──────────────────────────────────────────────────────────────────────


def _print(part: _Part, detail_id: str, detail: Detail) -> DetailMarks:
    chart, pitch = detail['on'], float(detail['pitch'])
    region = part.regions.get(chart)
    (ax, ay), (bx, by) = detail['box']
    first, second = detail['dots']
    low_x, high_x, low_y, high_y = min(ax, bx), max(ax, bx), min(ay, by), max(ay, by)
    dots: list[HoleMark] = []
    if region is not None:
        rise = pitch * math.sqrt(3) / 2
        rows: list[Floats] = []
        for row in range(math.floor((high_y - low_y + ON_CHART) / rise) + 1):
            x = low_x + (pitch / 2 if row % 2 else 0.0)
            across = x + pitch * np.arange(math.floor((high_x - x + ON_CHART) / pitch) + 1)
            rows.append(np.column_stack([across, np.full(len(across), low_y + row * rise)]))
        grid = np.vstack(rows)
        points = shapely.points(grid)
        inside = shapely.distance(region, points) <= ON_CHART
        inside &= shapely.distance(part.edges[chart], points) >= detail['margin'] - ON_CHART
        for index in np.flatnonzero(inside):
            along = 0.0 if ax == bx else (float(grid[index, 0]) - ax) / (bx - ax)
            radius = first + (second - first) * along
            dots.append(HoleMark(detail_id, detail['kind'], chart, _spot(grid[index]), radius, int(index)))
    dropped = () if dots else (Dropped(detail_id, 'hole', 'no-room', 0, chart),)
    return DetailMarks(detail_id, detail['kind'], detail['part'], dots=tuple(dots), dropped=dropped)


# ── 套結 ──────────────────────────────────────────────────────────────────────


def _tack(part: _Part, detail_id: str, detail: Detail) -> DetailMarks:
    space, line, t, inset = part.space, detail['line'], float(detail['t']), float(detail['inset'])
    length = float(detail['length'])
    charts = [chart for chart in constants().line_charts[line] if chart in part.regions]
    places = [(chart, space.beside(line, t, inset, chart)) for chart in charts]
    held = [(chart, center) for chart, center in places if part.holds(chart, center)]
    missed = [(chart, center) for chart, center in places if not part.holds(chart, center)]
    if inset == 0:
        # 在線上的只有一處：兩張地圖上是同一個位置
        held, missed = held[:1], [] if held else missed[:1]
    tacks = []
    for chart, center in held:
        inward = space.beside(line, t, inset + 1.0, chart) - center
        direction = inward
        if detail['direction'] == 'along':
            ahead = space.beside(line, min(1.0, t + DIRECTION_SPAN), 0.0, chart)
            behind = space.beside(line, max(0.0, t - DIRECTION_SPAN), 0.0, chart)
            direction = _left(inward) * math.copysign(1.0, float(np.dot(_left(inward), ahead - behind)))
        axis = _tack_axis(part, detail, chart, center, direction, charts)
        lines = []
        for name, path in axis:
            # 沿著中線的那種，中心線就在零件的邊界上，捨入會讓它忽裡忽外：放寬到存檔的精度
            zone = shapely.buffer(part.regions[name], ON_CHART)
            shape = shapely.intersection(shapely.LineString(path), zone)
            lines += [
                (name, np.asarray(piece.coords))
                for piece in shapely.get_parts(shape)
                if piece.geom_type == 'LineString' and piece.length > constants().point_coincidence
            ]
        made = sum(float(_lengths(path)[-1]) for _, path in lines)
        tacks.append(
            TackMark(
                detail_id,
                chart,
                _spot(center),
                _spot(direction),
                length,
                float(detail['width']),
                tuple(lines),
                over_edge=made < length - constants().point_coincidence,
            )
        )
    return DetailMarks(
        detail_id,
        detail['kind'],
        detail['part'],
        tacks=tuple(tacks),
        dropped=tuple(
            Dropped(detail_id, 'tack', 'outside-part', index, chart, _spot(center))
            for index, (chart, center) in enumerate(missed)
        ),
    )


def _tack_axis(
    part: _Part, detail: Detail, chart: str, center: Floats, direction: Floats, charts: list[str]
) -> list[tuple[str, Floats]]:
    """套結的中心線，還沒切掉零件外面的部分。"""
    space, line, t, inset = part.space, detail['line'], float(detail['t']), float(detail['inset'])
    half = float(detail['length']) / 2
    if detail['direction'] == 'along':
        if inset > 0:
            return [(chart, np.stack([center - direction * half, center + direction * half]))]
        whole = space.line_on_chart(line, chart)
        lengths = _lengths(whole)
        here = float(np.interp(t, space.charts.lines[line].t, lengths))
        low, high = max(0.0, here - half), min(float(lengths[-1]), here + half)
        at = np.concatenate([[low], lengths[(lengths > low) & (lengths < high)], [high]])
        return [(chart, np.column_stack([np.interp(at, lengths, whole[:, k]) for k in range(2)]))]
    back = min(half, inset)
    axis = [(chart, np.stack([center - direction * back, center + direction * half]))]
    if half > inset:
        # 越過基準線的那一截在另一張地圖上，同樣垂直於基準線
        axis += [
            (other, np.stack([space.beside(line, t, 0.0, other), space.beside(line, t, half - inset, other)]))
            for other in charts
            if other != chart
        ]
    return axis
