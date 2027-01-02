"""細節做成 3D：車線、膠條、壓紋、孔、網點、套結。

在「紙盒鞋楦」（``conftest.paper_last``）上量。外側地圖 x 在 10 到 40 之間是一個平面，地圖上的 (x, y)
離楦面 h 的地方是 (0.8x − 0.6h, y, 0.6x + 0.8h)；內側的 z 是負的。反過來算就知道每個頂點在地圖上的哪裡、
離楦面多高，所以這裡的數字都是手算的。
"""

import math
from dataclasses import replace
from typing import Any

import numpy as np
import pytest

from shoemaker.assemble.stack import GAP, HOLE_ROOM, Assembly
from shoemaker.assemble.trim import (
    BEAD_HEIGHT,
    DEFAULT_PITCH,
    DOT_SIDES,
    FLAT,
    RING_HEIGHT,
    RING_LAP,
    RING_WIDTH,
    SINK,
    STITCH_GAP,
    TACK_HEIGHT,
    THREAD_HEIGHT,
    ZIGZAG_SWING,
    Trim,
    trim,
)
from shoemaker.last.charts import LastCharts
from shoemaker.mesh import Floats, Ints, closed_problems, signed_volume, triangle_areas
from shoemaker.shoe.details import DetailMarks, design_marks
from shoemaker.shoe.space import LastSpace

LATERAL, MEDIAL = 'lateral', 'medial'
THICK = 1.0
STITCH_TRIANGLES = 20

type Box = tuple[float, float, float, float]


class Design:
    """幾個方形的零件加幾筆細節，每一片厚 ``THICK``（``thick`` 可以另外給）。"""

    def __init__(self, last: LastCharts) -> None:
        self.last = last
        self.shoe: dict[str, Any] = {'points': {}, 'edges': {}, 'parts': {}, 'details': {}}
        self.thick: dict[str, float] = {}

    def _part(self, places: list[tuple[Any, ...]], lines: list[str], layer: int, thick: float) -> str:
        part_id = f'part_{len(self.shoe["parts"]) + 1}'
        names = [f'p_{part_id}_{k}' for k in range(len(places))]
        for name, (on, *rest) in zip(names, places, strict=True):
            self.shoe['points'][name] = {'on': on, 't': rest[0]} if len(rest) == 1 else {'on': on, 'at': rest}
        loop = []
        for k, on in enumerate(lines):
            edge = f'e_{part_id}_{k}'
            self.shoe['edges'][edge] = {
                'on': on,
                'from': names[k],
                'to': names[(k + 1) % len(names)],
                'h1': [0, 0],
                'h2': [0, 0],
            }
            loop.append({'edge': edge, 'dir': 1})
        self.shoe['parts'][part_id] = {'layer': layer, 'boundary': loop}
        self.thick[part_id] = thick
        return part_id

    def box(self, box: Box, layer: int = 1, chart: str = LATERAL, thick: float = THICK) -> str:
        """逆時針的長方形：下、右、上、左。"""
        x0, y0, x1, y1 = box
        corners = [(chart, x0, y0), (chart, x1, y0), (chart, x1, y1), (chart, x0, y1)]
        return self._part(corners, [chart] * 4, layer, thick)

    def over_front(self, reach: float = 30, layer: int = 1) -> str:
        """跨過前中線的長方形，高度 10 到 30，兩側各伸出 ``reach``。"""
        low, high = ('front-center', 0.5), ('front-center', 5 / 6)
        places = [
            low,
            (LATERAL, reach, 10),
            (LATERAL, reach, 30),
            high,
            (MEDIAL, reach, 30),
            (MEDIAL, reach, 10),
        ]
        return self._part(places, [LATERAL] * 3 + [MEDIAL] * 3, layer, THICK)

    def detail(self, part_id: str, kind: str, **fields: Any) -> str:
        detail_id = f'd_{len(self.shoe["details"]) + 1}'
        self.shoe['details'][detail_id] = {'kind': kind, 'part': part_id, **fields}
        return detail_id

    def edge(self, part_id: str, index: int) -> str:
        edge: str = self.shoe['parts'][part_id]['boundary'][index]['edge']
        return edge

    def assembled(self) -> tuple[Assembly, dict[str, DetailMarks]]:
        space = LastSpace(self.last, self.shoe)
        marks = design_marks(space)
        holes: dict[str, list[Any]] = {}
        for each in marks.values():
            holes.setdefault(each.part, []).extend(each.holes)
        return Assembly(space, self.thick, holes), marks

    def trim(self, detail_id: str) -> Trim:
        assembly, marks = self.assembled()
        return trim(assembly, marks[detail_id], self.shoe['details'][detail_id])


@pytest.fixture
def design(paper_last: LastCharts) -> Design:
    return Design(paper_last)


def _flat(points: Floats, chart: str = LATERAL) -> tuple[Floats, Floats]:
    """平面那一塊的頂點在地圖上的位置、離楦面多高。"""
    x, y, z = (points * [1, 1, 1 if chart == LATERAL else -1]).T
    return np.column_stack([0.8 * x + 0.6 * z, y]), -0.6 * x + 0.8 * z


def _pieces(made: Trim) -> list[tuple[Floats, Ints]]:
    """拆成互不相連的幾塊，照第一個頂點的順序。"""
    owner = np.arange(len(made.points))
    while True:
        lowest = owner[made.triangles].min(axis=1)
        new = owner.copy()
        for corner in range(3):
            np.minimum.at(new, made.triangles[:, corner], lowest)
        if np.array_equal(new, owner):
            break
        owner = new
    found = []
    for first in np.unique(owner):
        mine = made.triangles[owner[made.triangles[:, 0]] == first]
        used, packed = np.unique(mine, return_inverse=True)
        found.append((made.points[used], packed.reshape(-1, 3)))
    return found


def _outward(made: Trim, chart: str = LATERAL) -> Floats:
    """每個三角形的法線朝外的程度：1 是正對外面，−1 是翻面。"""
    a, b, c = (made.points[made.triangles[:, k]] for k in range(3))
    normal = np.cross(b - a, c - a)
    normal /= np.linalg.norm(normal, axis=1, keepdims=True)
    return np.asarray(normal @ np.array([-0.6, 0, 0.8 if chart == LATERAL else -0.8]))


# ── 車線 ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize('chart', [LATERAL, MEDIAL])
def test_every_stitch_is_one_solid_piece_lying_on_the_part(design: Design, chart: str) -> None:
    """26×30 的零件往裡 3：一圈 20×24 的線，長 88，針距 4 是 22 針。"""
    made = design.trim(design.detail(design.box((12, 5, 38, 35), chart=chart), 'stitch', inset=3, pitch=4))
    assert made.length == pytest.approx(88)
    assert made.count is None
    stitches = _pieces(made)
    assert len(stitches) == 22
    assert len(made.triangles) == 22 * STITCH_TRIANGLES
    for points, triangles in stitches:
        assert closed_problems(triangles) == []
        assert signed_volume(points, triangles) > 0
    _, height = _flat(made.points, chart)
    assert (height.min(), height.max()) == pytest.approx((THICK - SINK, THICK + THREAD_HEIGHT))
    # 第一針從角（15, 8）開始往 +x：兩頭各留半個間隙
    where, height = _flat(stitches[0][0], chart)
    assert where[:, 0].min() == pytest.approx(15 + 4 * STITCH_GAP / 2)
    assert where[:, 0].max() == pytest.approx(19 - 4 * STITCH_GAP / 2)
    assert where[:, 1].mean() == pytest.approx(8)
    # 兩頭沒有高出零件的表面，看起來才是線鑽進布裡
    ends = np.isclose(where[:, 0], where[:, 0].min()) | np.isclose(where[:, 0], where[:, 0].max())
    assert height[ends].max() == pytest.approx(THICK)


def test_stitches_start_where_the_design_says(design: Design) -> None:
    part = design.box((12, 5, 38, 35))
    detail = design.detail(part, 'stitch', inset=3, pitch=3.5, edges=[design.edge(part, 0)])
    assembly, marks = design.assembled()
    (line,) = marks[detail].lines
    assert line.stitches is not None
    made = trim(assembly, marks[detail], design.shoe['details'][detail])
    firsts = [_flat(points)[0][:, 0].min() for points, _ in _pieces(made)]
    assert firsts == pytest.approx((line.stitches[:, 0] + 3.5 * STITCH_GAP / 2).tolist())


def test_stitch_without_a_pitch_uses_the_default(design: Design) -> None:
    part = design.box((12, 5, 38, 35))
    made = design.trim(design.detail(part, 'stitch', inset=4, edges=[design.edge(part, 1)]))
    # 右邊往裡 4、上下各到 9 與 31：長 22
    assert made.length == pytest.approx(22)
    assert len(_pieces(made)) == math.ceil(22 / DEFAULT_PITCH)


def test_stitch_count_goes_on_across_the_centre_line(design: Design) -> None:
    """上緣從外側走到內側，各 27 公釐；針距 4 的第 7 針（24 到 28）跨過中線，兩側各畫一截，間隙不重算。"""
    part = design.over_front()
    detail = design.detail(
        part, 'stitch', inset=3, pitch=4, edges=[design.edge(part, 2), design.edge(part, 3)]
    )
    stitches = [points for points, _ in _pieces(design.trim(detail))]
    starts = sorted(
        float(_flat(points, MEDIAL)[0][:, 0].min()) for points in stitches if points[:, 2].max() < -6
    )
    # 內側的第一條從弧長 27 開始。完整的針起點是 28、32……，兩頭各縮 0.44，所以在 x = 13.44、17.44……
    # （x 不到 10 的地方法線不同，位置換不回來，不看）
    medial = [x for x in starts if x > 11]
    assert medial == pytest.approx([13.44, 17.44, 21.44, 25.44], abs=1e-6)


def test_zigzag_swings_to_both_sides(design: Design) -> None:
    part = design.box((12, 5, 38, 35))
    detail = design.detail(part, 'stitch', inset=5, pitch=2, style='zigzag', edges=[design.edge(part, 0)])
    made = design.trim(detail)
    slopes = []
    for points, _ in _pieces(made):
        where, _ = _flat(points)
        start = where[np.isclose(where[:, 0], where[:, 0].min(), atol=0.2)][:, 1].mean()
        end = where[np.isclose(where[:, 0], where[:, 0].max(), atol=0.2)][:, 1].mean()
        slopes.append(np.sign(end - start))
    assert slopes == [-1, 1] * 4
    where, _ = _flat(made.points)
    swing = np.abs(where[:, 1] - 10).max()
    assert ZIGZAG_SWING * 0.7 < swing < ZIGZAG_SWING + 0.3
    assert made.length == pytest.approx(16)  # 人字車量的是中心線


def test_zigzag_stays_on_its_side_across_the_centre_line(design: Design) -> None:
    """內側的地圖是鏡射的，地圖上的左邊是鞋子的另一邊：跨過中線的那一針，兩截要在同一個高度接起來。"""
    part = design.over_front()
    edges = [design.edge(part, 2), design.edge(part, 3)]
    made = design.trim(design.detail(part, 'stitch', inset=3, pitch=4, style='zigzag', edges=edges))
    halves = [points for points, _ in _pieces(made) if np.abs(points[:, 2]).min() < 0.2]
    assert len(halves) == 2
    meets = [float(points[np.abs(points[:, 2]) < 0.2][:, 1].mean()) for points in halves]
    assert abs(meets[0] - 27) > 0.4  # 24 到 28 的那一針走到 27，已經擺到另一側一半
    # 兩截的斷面垂直於各自的方向，所以差一點點；擺到另一側的話會差 1.1
    assert meets[0] == pytest.approx(meets[1], abs=0.15)


# ── 條與細帶 ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize('chart', [LATERAL, MEDIAL])
def test_bead_is_a_raised_closed_ring(design: Design, chart: str) -> None:
    made = design.trim(
        design.detail(design.box((12, 5, 37.4, 34.7), chart=chart), 'bead', inset=3, width=1.2)
    )
    assert made.length == pytest.approx(86.2)
    assert closed_problems(made.triangles) == []
    assert signed_volume(made.points, made.triangles) > 0
    where, height = _flat(made.points, chart)
    assert (height.min(), height.max()) == pytest.approx((THICK - SINK, THICK + BEAD_HEIGHT))
    # 一圈 19.4×23.7 的線，兩邊各 0.6：排點的間距除不盡，四個角還是要留著
    assert np.ptp(where, axis=0) == pytest.approx([20.6, 24.9])
    low, high = where.min(axis=0), where.max(axis=0)
    for corner in ((low[0], low[1]), (high[0], low[1]), (high[0], high[1]), (low[0], high[1])):
        assert np.hypot(*(where - corner).T).min() < 1e-6


def test_open_bead_has_both_ends_closed(design: Design) -> None:
    part = design.box((12, 5, 38, 35))
    made = design.trim(design.detail(part, 'bead', inset=3, width=1, edges=[design.edge(part, 0)]))
    assert closed_problems(made.triangles) == []
    assert signed_volume(made.points, made.triangles) > 0


@pytest.mark.parametrize('chart', [LATERAL, MEDIAL])
def test_embossed_line_is_a_band_lying_on_the_surface(design: Design, chart: str) -> None:
    made = design.trim(
        design.detail(design.box((12, 5, 38, 35), chart=chart), 'emboss-line', inset=3, width=1)
    )
    _, height = _flat(made.points, chart)
    assert height == pytest.approx(THICK + FLAT)
    assert FLAT < GAP  # 比兩片之間的縫還薄，蓋住的地方才不會碰到上面的片
    assert _outward(made, chart) == pytest.approx(1)
    assert triangle_areas(made.points, made.triangles).sum() == pytest.approx(88)
    assert made.length == pytest.approx(88)


def test_long_lines_do_not_become_thousands_of_triangles(design: Design) -> None:
    """算位置那一步在內凹的轉角每 0.04 公釐一點；照用的話檔案會大上十幾倍。"""
    part = design.box((12, 5, 38, 35))
    made = design.trim(design.detail(part, 'emboss-line', inset=3, width=1))
    assert len(made.triangles) == 2 * 88


def test_same_line_drawn_from_another_point_gives_the_same_shape(design: Design) -> None:
    """一圈從哪一點開始、線往哪個方向，各版本的幾何函式庫不同；做出來的頂點要一樣。"""
    part = design.box((12, 5, 38, 35))
    detail = design.detail(part, 'pattern', pitch=5.3, angle=40, margin=3, width=0.6, frame=True)
    assembly, marks = design.assembled()
    found = marks[detail]
    spec = design.shoe['details'][detail]
    turned = []
    for line in found.lines:
        path = line.path[::-1]
        if line.closed:
            path = np.vstack([path[2:-1], path[:3]])
        turned.append(replace(line, path=path))
    one, other = (trim(assembly, each, spec) for each in (found, replace(found, lines=tuple(turned))))
    assert any(line.closed for line in found.lines)
    assert np.allclose(one.points, other.points, atol=1e-9)
    assert (one.length, one.count) == (None, None)
    assert _outward(one) == pytest.approx(1)


def test_tack_is_a_short_bar(design: Design) -> None:
    part = design.over_front()
    detail = design.detail(
        part, 'tack', line='front-center', t=2 / 3, inset=20, length=6, width=1.6, direction='across'
    )
    made = design.trim(detail)
    assert (made.count, made.length) == (2, None)
    lateral = made.points[made.points[:, 2] > 0]
    where, height = _flat(lateral)
    assert where.min(axis=0) == pytest.approx([17, 19.2])
    assert where.max(axis=0) == pytest.approx([23, 20.8])
    assert height.max() == pytest.approx(THICK + TACK_HEIGHT)
    for points, triangles in _pieces(made):
        assert signed_volume(points, triangles) > 0


def test_prints_are_discs_on_the_surface(design: Design) -> None:
    part = design.box((12, 5, 38, 35))
    box = [[15, 10], [35, 30]]
    detail = design.detail(
        part, 'print', on=LATERAL, motif='halftone', box=box, pitch=5, dots=[1, 1], margin=1
    )
    made = design.trim(detail)
    _, marks = design.assembled()
    assert made.count == len(marks[detail].dots) > 10
    assert len(made.triangles) == made.count * DOT_SIDES
    assert _flat(made.points)[1] == pytest.approx(THICK + FLAT)
    assert _outward(made) == pytest.approx(1)
    corner = DOT_SIDES / 2 * math.sin(2 * math.pi / DOT_SIDES)
    assert triangle_areas(made.points, made.triangles).sum() == pytest.approx(made.count * corner)


# ── 被蓋住、疊在別片上 ────────────────────────────────────────────────────────


def test_what_lies_under_another_part_stays_in_the_gap(design: Design) -> None:
    """上面那片只有 0.2 厚，膠條高 0.55：不壓低的話會從上面那片穿出來。"""
    low = design.box((12, 5, 38, 35))
    design.box((20, 0, 30, 40), layer=2, thick=0.2)
    made = design.trim(design.detail(low, 'bead', inset=3, width=1))
    where, height = _flat(made.points)
    under = (where[:, 0] >= 20) & (where[:, 0] <= 30)
    assert under.any()
    assert height[under].max() <= THICK + GAP
    assert height[~under].max() == pytest.approx(THICK + BEAD_HEIGHT)


def test_details_ride_on_what_is_underneath(design: Design) -> None:
    """上片壓在 1 公釐厚的下片上：車線在 1 + 縫 + 上片的厚度那麼高的地方。"""
    design.box((11, 2, 39, 38))
    top = design.box((14, 5, 36, 35), layer=2, thick=0.7)
    made = design.trim(design.detail(top, 'stitch', inset=3, pitch=4))
    assert _flat(made.points)[1].max() == pytest.approx(1 + GAP + 0.7 + THREAD_HEIGHT)


# ── 孔 ────────────────────────────────────────────────────────────────────────


def _eyelets(design: Design, part: str, inset: float, at: list[float], radius: float = 2) -> str:
    return design.detail(part, 'eyelets', edges=[design.edge(part, 0)], inset=inset, at=at, radius=radius)


def test_holes_are_really_cut_through_their_own_part_only(design: Design) -> None:
    low = design.box((11, 2, 39, 38))
    part = design.box((12, 5, 38, 35), layer=2)
    top = design.box((11.5, 3, 38.5, 37), layer=3)
    plain = Assembly(LastSpace(design.last, design.shoe), design.thick)
    detail = _eyelets(design, part, 10, [0.25, 0.75])
    assembly, marks = design.assembled()
    assert assembly.openings[part] == marks[detail].holes
    solid = assembly.part(part)
    assert closed_problems(solid.triangles) == []
    lost = plain.part(part).volume() - solid.volume()
    assert lost == pytest.approx(2 * math.pi * 2**2 * THICK)
    # 孔的地方真的沒有材料
    where, _ = _flat(solid.points[solid.triangles].mean(axis=1))
    for hole in marks[detail].holes:
        assert np.hypot(*(where - hole.center).T).min() > 1.9
    # 底下與上面的片不動：上面那片是跨過去的，不會陷進孔裡
    for other in (low, top):
        assert assembly.part(other).volume() == pytest.approx(plain.part(other).volume())


def test_eyelet_has_a_ring_around_the_hole(design: Design) -> None:
    part = design.box((12, 5, 38, 35))
    made = design.trim(_eyelets(design, part, 10, [0.25, 0.75]))
    assert (made.count, made.uncut, made.length) == (2, 0, None)
    rings = _pieces(made)
    assert len(rings) == 2
    for (points, triangles), x in zip(rings, (18.5, 31.5), strict=True):
        assert closed_problems(triangles) == []
        assert signed_volume(points, triangles) > 0
        where, height = _flat(points)
        away = np.hypot(*(where - [x, 15]).T)
        # 環是十六邊形，角上多出百分之二
        assert away.min() == pytest.approx(2 - RING_LAP, abs=0.02)
        assert away.max() == pytest.approx(2 - RING_LAP + RING_WIDTH, abs=0.02)
        assert height.max() == pytest.approx(THICK + RING_HEIGHT)


def test_cut_holes_leave_nothing_to_draw_but_are_counted(design: Design) -> None:
    part = design.box((12, 5, 38, 35))
    detail = design.detail(part, 'punch-row', inset=6, step=4, radii=[1, 0.5], edges=[design.edge(part, 0)])
    made = design.trim(detail)
    assert made.count == 4  # 線從 18 到 32，長 14
    assert (len(made.points), len(made.triangles), made.uncut) == (0, 0, 0)


@pytest.mark.parametrize(
    ('inset', 'at', 'uncut'),
    [
        (2 + HOLE_ROOM + 0.01, [0.5], 0),
        (2 + HOLE_ROOM - 0.01, [0.5], 1),  # 離邊太近
        (10, [0.4, 0.4 + (4 + HOLE_ROOM + 0.01) / 26], 0),
        (10, [0.4, 0.4 + (4 + HOLE_ROOM - 0.01) / 26], 2),  # 兩個孔太近，兩個都不切
    ],
)
def test_holes_too_close_to_cut_are_left_whole(
    design: Design, inset: float, at: list[float], uncut: int
) -> None:
    part = design.box((12, 5, 38, 35))
    detail = _eyelets(design, part, inset, at)
    assembly, marks = design.assembled()
    made = trim(assembly, marks[detail], design.shoe['details'][detail])
    assert (made.uncut, made.count) == (uncut, len(at))
    assert len(assembly.openings[part]) == len(at) - uncut
    assert closed_problems(assembly.part(part).triangles) == []


def test_a_hole_over_the_centre_line_is_shown_as_a_disc(design: Design) -> None:
    """離中線 0.5、半徑 1 的孔伸到另一張地圖：不切，貼一個圓片，而且是完整的圓，沒有擠在中線上。"""
    part = design.over_front()
    detail = design.detail(
        part, 'perforation', line='front-center', **{'from': 0.6, 'to': 0.7}, count=1, insets=[0.5], radius=1
    )
    made = design.trim(detail)
    assert (made.count, made.uncut) == (2, 2)
    assert len(made.triangles) == 2 * DOT_SIDES
    for points, triangles in _pieces(made):
        rim = np.linalg.norm(points[:-1] - points[-1], axis=1)
        assert rim == pytest.approx(1, abs=0.35)
        # 擠在中線上的話只剩 2.4 左右
        assert triangle_areas(points, triangles).sum() > 2.8
