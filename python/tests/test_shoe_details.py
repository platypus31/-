"""細節在楦面地圖上的位置：規格（``docs/spec/shoe-file.md`` 的「位置怎麼算」）每一條規則各一個案例。

大部分在「紙盒鞋楦」（``conftest.paper_last``）上測：兩張地圖都是 100×40 的長方形，左邊是前中線、
下緣是楦底線，中線上比例 t 是 0、0.5、5/6、1 的地方高度是 0、10、30、40。零件用方形的，
所以每個位置都手算得出來。最後用範例鞋確認真的、彎的零件也全部算得出來。
"""

import math
from typing import Any

import numpy as np
import pytest
import shapely

from shoemaker.errors import CodedError
from shoemaker.last.charts import LastCharts, load, refine
from shoemaker.paths import repo_root
from shoemaker.shoe import read_shoe
from shoemaker.shoe.details import DetailMarks, LineMark, design_marks, detail_marks
from shoemaker.shoe.regions import part_edges, part_regions
from shoemaker.shoe.space import LastSpace

type Loop = list[dict[str, Any]]
type Place = tuple[Any, ...]

LATERAL, MEDIAL = 'lateral', 'medial'
NEAR = 1e-6


class Design:
    """一個零件加一個細節的設計檔。線的代號照畫的順序是 ``e_0``、``e_1``……"""

    def __init__(self, last: LastCharts) -> None:
        self.last = last
        self.shoe: dict[str, Any] = {'points': {}, 'edges': {}, 'parts': {}, 'details': {}}
        self._ids: dict[Place, str] = {}

    def _point(self, place: Place) -> str:
        if place not in self._ids:
            self._ids[place] = f'p_{len(self._ids)}'
            on, *rest = place
            self.shoe['points'][self._ids[place]] = (
                {'on': on, 't': rest[0]} if len(rest) == 1 else {'on': on, 'at': rest}
            )
        return self._ids[place]

    def loop(self, *steps: Any) -> Loop:
        """點、線、點、線……：線是它畫在哪裡，最後一條接回第一個點。"""
        places, lines = steps[::2], steps[1::2]
        made: Loop = []
        for index, on in enumerate(lines):
            edge_id = f'e_{len(self.shoe["edges"])}'
            ends = (self._point(places[index]), self._point(places[(index + 1) % len(places)]))
            edge: dict[str, Any] = {'on': on, 'from': ends[0], 'to': ends[1]}
            if on in (LATERAL, MEDIAL):
                edge |= {'h1': [0, 0], 'h2': [0, 0]}
            self.shoe['edges'][edge_id] = edge
            made.append({'edge': edge_id, 'dir': 1})
        return made

    def polygon(self, *corners: tuple[float, float]) -> Loop:
        return self.loop(*[step for x, y in corners for step in ((LATERAL, x, y), LATERAL)])

    def box(self, x0: float, y0: float, x1: float, y1: float) -> Loop:
        """逆時針：下、右、上、左。"""
        return self.polygon((x0, y0), (x1, y0), (x1, y1), (x0, y1))

    def over_front(self, reach: float = 30) -> Loop:
        """跨過前中線的長方形，高度 10 到 30：外側 下、右、上，再到內側 上、右、下。"""
        low, high = ('front-center', 0.5), ('front-center', 5 / 6)
        return self.loop(
            *(low, LATERAL, (LATERAL, reach, 10), LATERAL, (LATERAL, reach, 30), LATERAL),
            *(high, MEDIAL, (MEDIAL, reach, 30), MEDIAL, (MEDIAL, reach, 10), MEDIAL),
        )

    def part(self, boundary: Loop, *holes: Loop, name: str = 'part_x', layer: int = 1) -> None:
        self.shoe['parts'][name] = {'layer': layer, 'boundary': boundary, 'holes': list(holes)}

    def make(self, kind: str, **fields: Any) -> DetailMarks:
        self.shoe['details']['d_x'] = {'kind': kind, 'part': 'part_x', **fields}
        return detail_marks(LastSpace(self.last, self.shoe), 'd_x')


@pytest.fixture
def design(paper_last: LastCharts) -> Design:
    return Design(paper_last)


def _backward(loop: Loop) -> Loop:
    return [{'edge': segment['edge'], 'dir': -segment['dir']} for segment in reversed(loop)]


def _is(path: Any, *points: tuple[float, float]) -> bool:
    return len(path) == len(points) and np.allclose(path, points, atol=NEAR)


def _centers(marks: DetailMarks) -> list[tuple[float, float]]:
    return [(round(hole.center[0], 4), round(hole.center[1], 4)) for hole in marks.holes]


# ── 內縮線 ────────────────────────────────────────────────────────────────────


def test_convex_corners_stay_sharp(design: Design) -> None:
    design.part(design.box(20, 5, 60, 25))
    marks = design.make('emboss-line', inset=3, width=1)
    (line,) = marks.lines
    assert _is(line.path, (23, 8), (57, 8), (57, 22), (23, 22), (23, 8))
    assert (line.chart, line.role, line.run, line.closed, line.width) == (LATERAL, 'inset', 0, True, 1)
    assert line.stitches is None
    assert line.style is None
    assert marks.dropped == ()


def test_line_follows_the_boundary_direction(design: Design) -> None:
    """零件順時針列的時候，內縮線也順時針走，從第一條線開始。"""
    design.part(_backward(design.box(20, 5, 60, 25)))
    (line,) = design.make('bead', inset=3, width=1).lines
    assert _is(line.path, (23, 8), (23, 22), (57, 22), (57, 8), (23, 8))


def test_concave_corner_is_an_arc(design: Design) -> None:
    """L 形，缺右上角，內凹的角在 (40, 15)。"""
    design.part(design.polygon((20, 5), (60, 5), (60, 15), (40, 15), (40, 25), (20, 25)))
    (line,) = design.make('stitch', inset=4).lines
    # 下 32、右 2、上 16、圓弧、豎 6、頂 12、左 12
    assert line.length == pytest.approx(32 + 2 + 16 + 4 * math.pi / 2 + 6 + 12 + 12, abs=1e-3)
    arc = line.path[(line.path[:, 0] < 40 - NEAR) & (line.path[:, 0] > 36 + NEAR) & (line.path[:, 1] > 10)]
    assert len(arc) > 20
    assert np.allclose(np.hypot(*(arc - [40, 15]).T), 4, atol=NEAR)


def test_zero_inset_is_the_edge_itself(design: Design) -> None:
    design.part(design.box(20, 5, 60, 25))
    (line,) = design.make('stitch', inset=0, edges=['e_0']).lines
    assert _is(line.path, (20, 5), (60, 5))


def test_listed_edges_only(design: Design) -> None:
    """只列下緣：兩端停在轉角的平分線上。順序與方向照邊界，和列的順序無關。"""
    design.part(design.box(20, 5, 60, 25))
    (line,) = design.make('bead', inset=2, width=1, edges=['e_0']).lines
    assert _is(line.path, (22, 7), (58, 7))
    assert not line.closed
    (line,) = design.make('bead', inset=2, width=1, edges=['e_1', 'e_0']).lines
    assert _is(line.path, (22, 7), (58, 7), (58, 23))


def test_runs_are_split_and_start_where_the_listing_starts(design: Design) -> None:
    """列了第一條與最後一條：兩條接在一起，從最後一條開始。中間隔開的是兩段，照邊界的順序編號。"""
    design.part(design.box(20, 5, 60, 25))
    (line,) = design.make('bead', inset=2, width=1, edges=['e_0', 'e_3']).lines
    assert _is(line.path, (22, 23), (22, 7), (58, 7))
    first, second = design.make('bead', inset=2, width=1, edges=['e_2', 'e_0']).lines
    assert _is(first.path, (22, 7), (58, 7))
    assert _is(second.path, (58, 23), (22, 23))
    assert (first.run, second.run, second.offset) == (0, 1, 0)


def test_arc_belongs_to_either_edge_of_the_corner(design: Design) -> None:
    """內凹的角是兩條線共有的最近點，只列其中一條，圓弧也整段算。"""
    design.part(design.polygon((20, 5), (60, 5), (60, 15), (40, 15), (40, 25), (20, 25)))
    for edge, end in (('e_2', 0), ('e_3', -1)):
        (line,) = design.make('bead', inset=4, width=1, edges=[edge]).lines
        other = line.path[-1] if end == 0 else line.path[0]
        assert np.allclose(other, (36, 15) if end == 0 else (40, 11), atol=NEAR)


def test_holes_need_to_be_listed_but_always_keep_their_distance(design: Design) -> None:
    """挖空離下緣 3：沿外圈離邊 2 的線，在挖空的附近被切斷；斷掉的地方不佔長度。"""
    design.part(design.box(20, 5, 60, 25), _backward(design.box(35, 8, 45, 20)))
    lines = design.make('bead', inset=2, width=1, edges=['e_0']).lines
    reach = math.sqrt(4 - 1)
    assert _is(lines[0].path, (22, 7), (35 - reach, 7))
    assert _is(lines[1].path, (45 + reach, 7), (58, 7))
    assert (lines[0].run, lines[1].run) == (0, 0)
    assert lines[1].offset == pytest.approx(13 - reach)
    (around,) = design.make('bead', inset=1, width=1, edges=['e_4', 'e_5', 'e_6', 'e_7']).lines
    assert around.length == pytest.approx(2 * (10 + 12) + 2 * math.pi, abs=1e-3)
    assert all(line.run == 0 for line in design.make('bead', inset=1, width=1).lines)
    assert sum(line.length for line in design.make('bead', inset=1, width=1).lines) == pytest.approx(112)


def test_center_line_is_not_an_edge(design: Design) -> None:
    """跨過中線的零件：線走到中線就換到另一張地圖接著走，不沿著中線走；弧長接著數。"""
    design.part(design.over_front())
    one, two = design.make('stitch', inset=2, pitch=5).lines
    assert (one.chart, two.chart) == (LATERAL, MEDIAL)
    assert _is(one.path, (0, 12), (28, 12), (28, 28), (0, 28))
    assert _is(two.path, (0, 28), (28, 28), (28, 12), (0, 12))
    assert (one.run, two.run) == (0, 0)
    assert one.offset == 0
    assert two.offset == pytest.approx(72)
    assert one.stitches is not None
    assert two.stitches is not None
    # 72 ÷ 5：第 15 針（75）落在內側 3 公釐的地方
    assert len(one.stitches) == 15
    assert np.allclose(two.stitches[0], (3, 28))


def test_line_without_room_is_reported(design: Design) -> None:
    design.part(design.box(20, 5, 60, 25))
    marks = design.make('stitch', inset=10.5)
    assert marks.lines == ()
    assert [(lost.what, lost.reason, lost.index) for lost in marks.dropped] == [('line', 'no-room', 0)]


# ── 車線 ──────────────────────────────────────────────────────────────────────


def test_stitches_start_at_the_start_of_every_run(design: Design) -> None:
    design.part(design.box(20, 5, 60, 25))
    first, second = design.make('stitch', inset=2, pitch=10, edges=['e_0', 'e_2']).lines
    assert first.stitches is not None
    assert first.directions is not None
    assert second.stitches is not None
    assert second.directions is not None
    assert _is(first.stitches, (22, 7), (32, 7), (42, 7), (52, 7))
    assert np.allclose(first.directions, (1, 0))
    assert _is(second.stitches, (58, 23), (48, 23), (38, 23), (28, 23))
    assert np.allclose(second.directions, (-1, 0))


def test_no_stitch_starts_at_the_very_end(design: Design) -> None:
    """長 36、針距 12：三針剛好走完，終點不再起一針。轉角的那一針朝著下一條邊走。"""
    design.part(design.box(20, 5, 60, 25))
    (line,) = design.make('stitch', inset=2, pitch=12, edges=['e_0']).lines
    assert line.stitches is not None
    assert len(line.stitches) == 3
    (line,) = design.make('stitch', inset=2, pitch=12, edges=['e_0', 'e_1']).lines
    assert line.stitches is not None
    assert line.directions is not None
    assert np.allclose(line.stitches[3], (58, 7))
    assert np.allclose(line.directions[3], (0, 1))


def test_stitch_style(design: Design) -> None:
    design.part(design.box(20, 5, 60, 25))
    (line,) = design.make('stitch', inset=2).lines
    assert (line.style, line.width, line.stitches) == ('straight', None, None)
    (line,) = design.make('stitch', inset=2, style='zigzag', pitch=3).lines
    assert line.style == 'zigzag'


# ── 沖孔 ──────────────────────────────────────────────────────────────────────


def test_punch_row_counts_every_run_from_zero(design: Design) -> None:
    """每段長 36、每 10 一個：0、10、20、30，剩下的 6 不排。半徑輪流，第二段重新數。"""
    design.part(design.box(20, 5, 60, 25))
    marks = design.make('punch-row', inset=2, step=10, radii=[1, 0.5, 0.4], edges=['e_0', 'e_2'])
    assert _centers(marks) == [(22, 7), (32, 7), (42, 7), (52, 7), (58, 23), (48, 23), (38, 23), (28, 23)]
    assert [hole.radius for hole in marks.holes] == [1, 0.5, 0.4, 1] * 2
    assert [(hole.run, hole.index) for hole in marks.holes] == [(r, k) for r in (0, 1) for k in range(4)]


def test_punch_row_reaches_the_end_when_it_divides_evenly(design: Design) -> None:
    design.part(design.box(20, 5, 60, 25))
    marks = design.make('punch-row', inset=2, step=12, radii=[1], edges=['e_0'])
    assert _centers(marks) == [(22, 7), (34, 7), (46, 7), (58, 7)]


def test_closed_punch_row_does_not_punch_the_start_twice(design: Design) -> None:
    """一圈長 104、每 13 一個：8 個，第 9 個就是第 1 個。"""
    design.part(design.box(20, 5, 60, 25))
    assert len(design.make('punch-row', inset=2, step=13, radii=[1]).holes) == 8
    design = Design(design.last)
    design.part(design.over_front())  # 頭尾都停在中線上、在兩張地圖：72 + 72
    assert len(design.make('punch-row', inset=2, step=12, radii=[1]).holes) == 12


def test_hole_cutting_the_edge_is_kept_and_flagged(design: Design) -> None:
    design.part(design.box(20, 5, 60, 25))
    marks = design.make('punch-row', inset=2, step=12, radii=[2, 2.5], edges=['e_0'])
    assert [hole.over_edge for hole in marks.holes] == [False, True, False, True]


# ── 鞋眼 ──────────────────────────────────────────────────────────────────────


def test_eyelets_keep_the_written_order(design: Design) -> None:
    """兩條邊接起來長 40 + 20 = 60：0.9 在右邊、0.25 在下緣。編號照寫的順序。"""
    design.part(design.box(20, 5, 60, 25))
    marks = design.make('eyelets', edges=['e_1', 'e_0'], inset=5, at=[0.9, 0.25, 0.5], radius=2)
    assert _centers(marks) == [(55, 19), (35, 10), (50, 10)]
    assert [hole.index for hole in marks.holes] == [0, 1, 2]
    assert {hole.radius for hole in marks.holes} == {2}


def test_eyelet_on_a_corner_uses_the_line_before(design: Design) -> None:
    """接點 (60, 5) 用前一條線（下緣）的方向：往上退。用後一條的話會是 (55, 5)。"""
    design.part(design.box(20, 5, 60, 25))
    marks = design.make('eyelets', edges=['e_0', 'e_1'], inset=5, at=[0.666667], radius=2)
    assert _centers(marks) == [(60, 10)]


def test_eyelets_follow_the_boundary_direction(design: Design) -> None:
    design.part(_backward(design.box(20, 5, 60, 25)))
    marks = design.make('eyelets', edges=['e_0'], inset=5, at=[0, 0.25], radius=2)
    assert _centers(marks) == [(60, 10), (50, 10)]


def test_eyelets_on_a_curve_use_the_curve(design: Design) -> None:
    """下緣是半徑 20 的四分之一圓弧：孔的中心都在半徑 16 的圓上，角度照弧長平分。"""
    pull = 20 * 4 / 3 * math.tan(math.pi / 8)
    design.part(design.polygon((40, 10), (60, 30), (40, 30)))
    design.shoe['edges']['e_0'] |= {'h1': [pull, 0], 'h2': [0, -pull]}
    marks = design.make('eyelets', edges=['e_0'], inset=4, at=[0, 0.3, 0.77, 1], radius=1)
    for hole, ratio in zip(marks.holes, (0, 0.3, 0.77, 1), strict=True):
        angle = ratio * math.pi / 2
        assert hole.center == pytest.approx((40 + 16 * math.sin(angle), 30 - 16 * math.cos(angle)), abs=0.01)


def test_eyelets_along_a_center_line_edge(design: Design) -> None:
    """邊就是中線的一段（高度 10 到 30）：往零件那一邊退。"""
    design.part(
        design.loop(
            *(('front-center', 5 / 6), 'front-center', ('front-center', 0.5), LATERAL),
            *((LATERAL, 30, 10), LATERAL, (LATERAL, 30, 30), LATERAL),
        )
    )
    marks = design.make('eyelets', edges=['e_0'], inset=6, at=[0.25], radius=1)
    assert _centers(marks) == [(6, 25)]
    assert marks.holes[0].chart == LATERAL


def test_eyelet_outside_the_part_is_reported(design: Design) -> None:
    """三角形的尖角附近，往裡退 5 會跑到對面那條邊的外面。"""
    design.part(design.polygon((20, 5), (60, 5), (60, 25)))
    marks = design.make('eyelets', edges=['e_0'], inset=5, at=[0.1, 0.5], radius=1)
    assert [hole.index for hole in marks.holes] == [1]
    (lost,) = marks.dropped
    assert (lost.what, lost.reason, lost.index, lost.chart) == ('hole', 'outside-part', 0, LATERAL)
    assert lost.where == pytest.approx((24, 10))


# ── 透氣孔 ────────────────────────────────────────────────────────────────────


def test_perforation_rows_on_both_sides(design: Design) -> None:
    """比例 0.5、2/3、5/6 的高度是 10、20、30；每排離中線 4 與 9 各一個，兩側都有。"""
    design.part(design.over_front())
    marks = design.make(
        'perforation', line='front-center', **{'from': 0.5, 'to': 5 / 6}, count=3, insets=[4, 9], radius=1
    )
    one_side = [(4, 10), (9, 10), (4, 20), (9, 20), (4, 30), (9, 30)]
    assert _centers(marks) == one_side * 2
    assert [hole.chart for hole in marks.holes] == [MEDIAL] * 6 + [LATERAL] * 6
    assert [hole.index for hole in marks.holes] == [0, 1, 2, 3, 4, 5] * 2
    assert [hole.over_edge for hole in marks.holes] == [True, True, False, False, True, True] * 2


def test_single_perforation_row_is_in_the_middle(design: Design) -> None:
    design.part(design.over_front())
    marks = design.make(
        'perforation', line='front-center', **{'from': 0.5, 'to': 5 / 6}, count=1, insets=[4], radius=1
    )
    assert _centers(marks) == [(4, 20), (4, 20)]


def test_perforation_outside_the_part_is_reported(design: Design) -> None:
    """下緣的楦底線只在外側；零件從 x = 20 到 60、高度 5 到 25。"""
    design.part(design.box(20, 5, 60, 25))
    marks = design.make(
        'perforation', line='feather-lateral', **{'from': 0.1, 'to': 0.5}, count=3, insets=[3, 8], radius=1
    )
    assert _centers(marks) == [(30, 8), (50, 8)]
    assert [hole.index for hole in marks.holes] == [3, 5]
    assert [lost.index for lost in marks.dropped] == [0, 1, 2, 4]


# ── 套結 ──────────────────────────────────────────────────────────────────────


def test_tack_directions(design: Design) -> None:
    design.part(design.over_front())
    place = {'line': 'front-center', 't': 2 / 3, 'inset': 8, 'length': 6, 'width': 1.5}
    for direction, heading, path in (
        ('across', (1, 0), ((5, 20), (11, 20))),
        ('along', (0, 1), ((8, 17), (8, 23))),
    ):
        tacks = design.make('tack', **place, direction=direction).tacks
        assert [tack.chart for tack in tacks] == [MEDIAL, LATERAL]
        for tack in tacks:
            assert tack.center == pytest.approx((8, 20))
            assert tack.direction == pytest.approx(heading)
            assert (tack.length, tack.width, tack.over_edge) == (6, 1.5, False)
            ((chart, line),) = tack.lines
            assert chart == tack.chart
            assert _is(line, *path)


def test_tack_on_the_center_line_is_one(design: Design) -> None:
    """在線上的只有一處：垂直的兩側各半截，順著線的就在線上。"""
    design.part(design.over_front())
    place = {'line': 'front-center', 't': 2 / 3, 'inset': 0, 'length': 6, 'width': 1.5}
    (across,) = design.make('tack', **place, direction='across').tacks
    assert [chart for chart, _ in across.lines] == [MEDIAL, LATERAL]
    assert all(_is(line, (0, 20), (3, 20)) for _, line in across.lines)
    assert not across.over_edge
    (along,) = design.make('tack', **place, direction='along').tacks
    ((_, line),) = along.lines
    assert _is(line, (0, 17), (0, 23))
    assert not along.over_edge


def test_tack_reaching_over_the_center_line(design: Design) -> None:
    """離中線 1、長 6：有 2 公釐越過中線，算在另一張地圖上。"""
    design.part(design.over_front())
    tacks = design.make(
        'tack', line='front-center', t=2 / 3, inset=1, length=6, width=1, direction='across'
    ).tacks
    assert len(tacks) == 2
    for tack in tacks:
        (own, near), (other, far) = tack.lines
        assert own == tack.chart != other
        assert _is(near, (0, 20), (4, 20))
        assert _is(far, (0, 20), (2, 20))
        assert not tack.over_edge


def test_tack_outside_the_part(design: Design) -> None:
    """中心在外面的不做；中心在裡面、有一截出去的照做，標出來，只留裡面的部分。"""
    design.part(design.over_front())
    place = {'line': 'front-center', 'inset': 27, 'length': 10, 'width': 1, 'direction': 'across'}
    tacks = design.make('tack', t=2 / 3, **place).tacks
    assert [tack.over_edge for tack in tacks] == [True, True]
    assert tacks[0].lines[0][1][-1] == pytest.approx((30, 20), abs=2e-3)
    marks = design.make('tack', t=0.25, **place)
    assert marks.tacks == ()
    assert [(lost.what, lost.reason) for lost in marks.dropped] == [('tack', 'outside-part')] * 2
    assert len(design.make('tack', t=0.25, **place | {'inset': 0}).dropped) == 1


# ── 花樣 ──────────────────────────────────────────────────────────────────────


def _offsets(lines: list[LineMark], angle: float, middle: tuple[float, float]) -> list[float]:
    """每條格線離中心多遠（垂直於線的方向），順便確認方向真的是 ``angle``。"""
    across = np.array([-math.sin(math.radians(angle)), math.cos(math.radians(angle))])
    found = []
    for line in lines:
        ends = (line.path - middle) @ across
        assert ends[0] == pytest.approx(ends[-1], abs=NEAR)
        found.append(round(float(ends[0]), 5))
    return sorted(found)


def test_diamond_lines_pass_through_the_middle(design: Design) -> None:
    """範圍是 (22, 7) 到 (58, 23)，中心 (40, 15)；兩組線都通過中心、每隔 5 一條、只在範圍裡。"""
    design.part(design.box(20, 5, 60, 25))
    marks = design.make('pattern', motif='diamond', pitch=5, angle=30, margin=2, width=0.5)
    area = shapely.box(22, 7, 58, 23).buffer(1e-3)
    most = math.floor((18 * math.sin(math.radians(30)) + 8 * math.cos(math.radians(30))) / 5)
    for family, angle in enumerate((30, -30)):
        lines = [line for line in marks.lines if line.run == family]
        assert _offsets(lines, angle, (40, 15)) == [5 * k for k in range(-most, most + 1)]
    assert all(area.covers(shapely.LineString(line.path)) for line in marks.lines)
    assert {(line.role, line.width) for line in marks.lines} == {('grid', 0.5)}


def test_pattern_keeps_clear_and_draws_a_frame(design: Design) -> None:
    """下緣另外讓開 6：範圍變成 (22, 11) 到 (58, 23)，中心跟著移到 (40, 17)。"""
    design.part(design.box(20, 5, 60, 25))
    marks = design.make(
        'pattern',
        motif='diamond',
        pitch=5,
        angle=45,
        margin=2,
        width=0.5,
        frame=True,
        clear={'edges': ['e_0'], 'distance': 6},
    )
    (frame,) = [line for line in marks.lines if line.role == 'frame']
    assert frame.closed
    assert shapely.Polygon(frame.path).symmetric_difference(shapely.box(22, 11, 58, 23)).area < 1e-3
    grid = [line for line in marks.lines if line.role == 'grid' and line.run == 0]
    assert 0 in _offsets(grid, 45, (40, 17))


def test_pattern_frame_has_no_line_on_the_center(design: Design) -> None:
    """跨過中線的零件，兩側各算各的；範圍一直到中線，框線在中線斷開。"""
    design.part(design.over_front())
    marks = design.make('pattern', motif='diamond', pitch=5, angle=0, margin=2, width=0.5, frame=True)
    for side in (LATERAL, MEDIAL):
        (frame,) = [line for line in marks.lines if (line.role, line.chart) == ('frame', side)]
        assert not frame.closed
        assert frame.length == pytest.approx(28 + 16 + 28, abs=0.01)
        # 角度是 0：兩組線方向相同，只算一組。範圍高 12 到 28，中心在 20
        grid = [line for line in marks.lines if (line.role, line.chart) == ('grid', side)]
        assert sorted(round(float(line.path[0, 1]), 5) for line in grid) == [15, 20, 25]
        assert all(line.length == pytest.approx(28) for line in grid)


def test_pattern_without_room_is_reported(design: Design) -> None:
    design.part(design.box(20, 5, 60, 25))
    marks = design.make('pattern', motif='diamond', pitch=5, angle=45, margin=11, width=0.5, frame=True)
    assert (marks.lines, [lost.reason for lost in marks.dropped]) == ((), ['no-room'])


# ── 印刷 ──────────────────────────────────────────────────────────────────────


def test_halftone_rows_are_staggered(design: Design) -> None:
    """框 (30, 10) 到 (40, 16)，間距 4：第一排 30、34、38，第二排錯開 2，排距 4 × √3 ÷ 2。"""
    design.part(design.box(20, 5, 60, 25))
    fields: dict[str, Any] = {'on': LATERAL, 'motif': 'halftone', 'pitch': 4, 'margin': 0}
    marks = design.make('print', **fields, box=[[30, 10], [40, 16]], dots=[0.5, 1.5])
    rise = 4 * math.sqrt(3) / 2
    expected = [(30, 10), (34, 10), (38, 10), (32, 10 + rise), (36, 10 + rise), (40, 10 + rise)]
    assert np.allclose([dot.center for dot in marks.dots], expected)
    assert [dot.radius for dot in marks.dots] == pytest.approx([0.5, 0.9, 1.3, 0.7, 1.1, 1.5])
    assert marks.holes == ()
    # 兩個點對調：位置不變，漸變反過來
    swapped = design.make('print', **fields, box=[[40, 16], [30, 10]], dots=[0.5, 1.5])
    assert np.allclose([dot.center for dot in swapped.dots], expected)
    assert [dot.radius for dot in swapped.dots] == pytest.approx([1.5, 1.1, 0.7, 1.3, 0.9, 0.5])


def test_halftone_stays_off_the_edge(design: Design) -> None:
    """框比零件大：只印離邊 3 以上的。第一排 y = 8 剛好離下緣 3，x 要在 23 到 57。"""
    design.part(design.box(20, 5, 60, 25))
    fields: dict[str, Any] = {'on': LATERAL, 'motif': 'halftone', 'pitch': 5, 'dots': [1, 1], 'margin': 3}
    marks = design.make('print', **fields, box=[[8, 8], [80, 9]])
    assert [dot.center for dot in marks.dots] == [(x, 8) for x in range(23, 58, 5)]
    other = design.make('print', **fields | {'on': MEDIAL}, box=[[8, 8], [80, 9]])
    assert (other.dots, [lost.reason for lost in other.dropped]) == ((), ['no-room'])


# ── 被蓋住、貼著楦底線；設計檔有問題 ──────────────────────────────────────────


def test_covered_and_feather_parts_are_still_made(design: Design) -> None:
    """下緣就是楦底線、上面又整片蓋住：線照樣整條算出來。"""
    foot = ('feather-lateral', 0.2), ('feather-lateral', 0.6)
    boundary = design.loop(
        foot[0], 'feather-lateral', foot[1], LATERAL, (LATERAL, 60, 20), LATERAL, (LATERAL, 20, 20), LATERAL
    )
    design.part(boundary)
    design.part(boundary, name='part_top', layer=5)
    (line,) = design.make('stitch', inset=2).lines
    assert line.length == pytest.approx(2 * (36 + 16))
    assert shapely.Polygon(line.path).symmetric_difference(shapely.box(22, 2, 58, 18)).area < NEAR


def test_problems_are_named(design: Design) -> None:
    design.part(design.box(20, 5, 60, 25))
    design.polygon((70, 5), (80, 5), (80, 9))
    for code, fields in (
        ('detail-edge-missing', {'edges': ['e_99']}),
        ('detail-edge-not-on-part', {'edges': ['e_5']}),
        ('detail-part-missing', {'part': 'part_gone'}),
        ('detail-kind-unknown', {'kind': 'glitter'}),
    ):
        design.shoe['details']['d_x'] = {'kind': 'bead', 'part': 'part_x', 'inset': 1, 'width': 1} | fields
        with pytest.raises(CodedError) as caught:
            detail_marks(LastSpace(design.last, design.shoe), 'd_x')
        assert caught.value.code == code
    with pytest.raises(CodedError, match=r'details\.d_gone'):
        detail_marks(LastSpace(design.last, design.shoe), 'd_gone')


# ── 範例鞋 ────────────────────────────────────────────────────────────────────


@pytest.fixture(scope='module')
def example() -> LastSpace:
    shoe = read_shoe(repo_root() / 'data' / 'examples' / 'runner.shoe.json')
    return LastSpace(load(repo_root() / 'data' / 'lasts' / 'demo-c'), shoe)


@pytest.fixture(scope='module')
def example_marks(example: LastSpace) -> dict[str, DetailMarks]:
    return design_marks(example)


EXPECTED = {
    #              筆  線  孔  網點 套結
    'stitch': (14, 26, 0, 0, 0),
    'emboss-line': (4, 12, 0, 0, 0),
    'bead': (2, 2, 0, 0, 0),
    'punch-row': (2, 0, 45, 0, 0),
    'eyelets': (2, 0, 12, 0, 0),
    'perforation': (1, 0, 64, 0, 0),
    'pattern': (2, 59, 0, 0, 0),
    'print': (2, 0, 0, 444, 0),
    'tack': (3, 0, 0, 0, 6),
}
STITCHED = 3721.8
"""全部車線加起來的長度（公釐）。"""


def test_every_detail_of_the_example_shoe(example: LastSpace, example_marks: dict[str, DetailMarks]) -> None:
    """32 筆、九種全部算得出來。每種：幾筆、幾條線、幾個孔、幾個網點、幾處套結。"""
    assert list(example_marks) == list(example.shoe['details'])
    counted: dict[str, tuple[int, ...]] = {}
    for marks in example_marks.values():
        mine = (1, len(marks.lines), len(marks.holes), len(marks.dots), len(marks.tacks))
        counted[marks.kind] = tuple(
            a + b for a, b in zip(counted.get(marks.kind, (0,) * 5), mine, strict=True)
        )
    assert counted == EXPECTED
    assert [lost for marks in example_marks.values() for lost in marks.dropped] == []
    assert not any(hole.over_edge for marks in example_marks.values() for hole in marks.holes)
    assert not any(tack.over_edge for marks in example_marks.values() for tack in marks.tacks)
    stitched = [line for marks in example_marks.values() if marks.kind == 'stitch' for line in marks.lines]
    assert sum(line.length for line in stitched) == pytest.approx(STITCHED, abs=0.5)


def test_example_lines_keep_exactly_their_distance(
    example: LastSpace, example_marks: dict[str, DetailMarks]
) -> None:
    """彎的邊也一樣：內縮線上的每一處離邊都剛好是 ``inset``。沒指定邊的，總長和另一種算法（往外長再取輪廓）一致。"""
    for detail_id, marks in example_marks.items():
        detail = example.shoe['details'][detail_id]
        if detail['kind'] not in ('stitch', 'emboss-line', 'bead'):
            continue
        edges, regions = part_edges(example, marks.part), part_regions(example, marks.part)
        for chart, region in regions.items():
            mine = [line for line in marks.lines if line.chart == chart]
            points = np.vstack([refine(line.path, 0.5) for line in mine])
            away = shapely.distance(edges[chart], shapely.points(points))
            assert np.abs(away - detail['inset']).max() < 1e-3, detail_id
            if 'edges' not in detail:
                outline = edges[chart].buffer(detail['inset'], quad_segs=64).boundary.intersection(region)
                assert sum(line.length for line in mine) == pytest.approx(outline.length, abs=0.1)


def test_example_marks_can_be_put_on_the_last(
    example: LastSpace, example_marks: dict[str, DetailMarks]
) -> None:
    """3D 那一邊直接拿來用：每條線、每個孔都升得到楦面上，沒有超出地圖。"""
    for marks in example_marks.values():
        for line in marks.lines:
            example.lookup[line.chart].to_3d_many(refine(line.path))
        for hole in (*marks.holes, *marks.dots):
            example.lookup[hole.chart].to_3d_many(np.array([hole.center]))
        for tack in marks.tacks:
            for chart, path in tack.lines:
                example.lookup[chart].to_3d_many(refine(path))
