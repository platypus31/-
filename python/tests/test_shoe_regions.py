"""零件在楦面地圖上的區域。

全部在「紙盒鞋楦」（``conftest.paper_last``）上測：兩張地圖都是 100×40 的長方形，左邊是前中線、
右邊是後中線、下緣是楦底線，所以每塊區域的面積與外框都手算得出來。中線上比例 t 是 0、0.5、1 的地方
高度是 0、10、40，中間照比例。
"""

from typing import Any

import numpy as np
import pytest
import shapely

from shoemaker.errors import CodedError
from shoemaker.last.charts import LastCharts
from shoemaker.shoe.regions import part_edges, part_regions, polygons_of, wraps_around
from shoemaker.shoe.space import LastSpace

type Loop = list[dict[str, Any]]

LATERAL, MEDIAL = 'lateral', 'medial'


class Sketch:
    """用很短的寫法湊出一份只有線網的設計檔。

    地圖上的點寫 ``('lateral', x, y)``，中線與楦底線上的點寫 ``('front-center', t)``；
    ``loop`` 收一串點與兩點之間的線畫在哪裡，產生一圈邊界。同一個位置只產生一個點。
    """

    def __init__(self) -> None:
        self.shoe: dict[str, Any] = {'points': {}, 'edges': {}, 'parts': {}}
        self._ids: dict[tuple[Any, ...], str] = {}

    def point(self, place: tuple[Any, ...]) -> str:
        if place not in self._ids:
            self._ids[place] = f'p_{len(self._ids)}'
            on, *rest = place
            self.shoe['points'][self._ids[place]] = (
                {'on': on, 't': rest[0]} if len(rest) == 1 else {'on': on, 'at': rest}
            )
        return self._ids[place]

    def loop(self, *steps: Any) -> Loop:
        """點、線、點、線……：線是它畫在哪裡（地圖或基準線的名稱），最後一條接回第一個點。"""
        places, lines = steps[::2], steps[1::2]
        made: Loop = []
        for index, on in enumerate(lines):
            edge_id = f'e_{len(self.shoe["edges"])}'
            start, end = self.point(places[index]), self.point(places[(index + 1) % len(places)])
            edge: dict[str, Any] = {'on': on, 'from': start, 'to': end}
            if on in (LATERAL, MEDIAL):
                edge |= {'h1': [0, 0], 'h2': [0, 0]}
            self.shoe['edges'][edge_id] = edge
            made.append({'edge': edge_id, 'dir': 1})
        return made

    def box(self, side: str, x0: float, y0: float, x1: float, y1: float) -> Loop:
        corners = [(side, x0, y0), (side, x1, y0), (side, x1, y1), (side, x0, y1)]
        return self.loop(*[step for corner in corners for step in (corner, side)])

    def across_front(self, low: float, high: float, reach: float) -> Loop:
        """跨過前中線的一片：中線上從比例 low 到 high，兩側各伸出 reach。"""
        return self.loop(
            ('front-center', high),
            LATERAL,
            (LATERAL, reach, 20),
            LATERAL,
            ('front-center', low),
            MEDIAL,
            (MEDIAL, reach, 20),
            MEDIAL,
        )

    def part(self, boundary: Loop, *holes: Loop) -> None:
        self.shoe['parts']['part_x'] = {'layer': 1, 'boundary': boundary, 'holes': list(holes)}


@pytest.fixture
def sketch() -> Sketch:
    return Sketch()


def _regions(last: LastCharts, sketch: Sketch) -> dict[str, Any]:
    return part_regions(LastSpace(last, sketch.shoe), 'part_x')


def _reversed(loop: Loop) -> Loop:
    return [{'edge': segment['edge'], 'dir': -segment['dir']} for segment in reversed(loop)]


# ── 在一張地圖上 ──────────────────────────────────────────────────────────────


def test_part_on_one_chart(paper_last: LastCharts, sketch: Sketch) -> None:
    sketch.part(sketch.box(LATERAL, 20, 5, 60, 25))
    regions = _regions(paper_last, sketch)
    assert list(regions) == [LATERAL]
    assert regions[LATERAL].equals(shapely.box(20, 5, 60, 25))


def test_holes_are_cut_out(paper_last: LastCharts, sketch: Sketch) -> None:
    sketch.part(
        sketch.box(LATERAL, 20, 5, 60, 25),
        sketch.box(LATERAL, 25, 10, 30, 15),
        _reversed(sketch.box(LATERAL, 40, 10, 50, 20)),
    )
    region = _regions(paper_last, sketch)[LATERAL]
    assert region.area == pytest.approx(800 - 25 - 100)
    assert len(region.interiors) == 2
    assert not region.contains(shapely.Point(45, 15))
    assert region.exterior.is_ccw
    assert not any(ring.is_ccw for ring in region.interiors)


def test_start_and_direction_of_the_loop_do_not_matter(paper_last: LastCharts, sketch: Sketch) -> None:
    loop = sketch.across_front(0.5, 1, 30)
    sketch.part(loop)
    expected = _regions(paper_last, sketch)
    for shift in range(len(loop)):
        for turned in (loop[shift:] + loop[:shift], _reversed(loop[shift:] + loop[:shift])):
            sketch.part(turned)
            found = _regions(paper_last, sketch)
            assert list(found) == list(expected)
            for chart, region in found.items():
                assert region.equals(expected[chart])
                assert region.exterior.is_ccw


# ── 跨過中線 ──────────────────────────────────────────────────────────────────


def test_part_across_the_front(paper_last: LastCharts, sketch: Sketch) -> None:
    """三角形的兩半：中線上從 0 到 40 公釐高，各伸出 30。沿著中線補的那一段要經過線上的每個頂點。"""
    sketch.part(sketch.across_front(0, 1, 30))
    regions = _regions(paper_last, sketch)
    assert set(regions) == {LATERAL, MEDIAL}
    for region in regions.values():
        assert region.area == pytest.approx(30 * 40 / 2)
        assert set(region.exterior.coords) == {(0, 0), (0, 10), (0, 30), (0, 40), (30, 20)}


def test_toe_cap_runs_along_both_feather_lines(paper_last: LastCharts, sketch: Sketch) -> None:
    """鞋頭片：兩側的楦底線在鞋頭點相接。鞋頭點寫成前中線的比例 0，也要認得它在中線上。"""
    toe = ('front-center', 0)
    sketch.part(
        sketch.loop(
            toe, 'feather-lateral', ('feather-lateral', 0.3), LATERAL, ('front-center', 0.5), MEDIAL,
            ('feather-medial', 0.2), 'feather-medial',
        )
    )  # fmt: skip
    regions = _regions(paper_last, sketch)
    assert regions[LATERAL].area == pytest.approx(30 * 10 / 2)
    assert regions[MEDIAL].area == pytest.approx(20 * 10 / 2)


def test_part_across_the_back(paper_last: LastCharts, sketch: Sketch) -> None:
    sketch.part(
        sketch.loop(
            ('back-center', 0.5), LATERAL, (LATERAL, 80, 30), LATERAL, ('back-center', 1), MEDIAL,
            (MEDIAL, 90, 30), MEDIAL,
        )
    )  # fmt: skip
    regions = _regions(paper_last, sketch)
    assert regions[LATERAL].area == pytest.approx(20 * 30 / 2)
    assert regions[MEDIAL].area == pytest.approx(10 * 30 / 2)


def test_half_part_that_ends_on_the_center_lines(paper_last: LastCharts, sketch: Sketch) -> None:
    """外側鞋身：前後都停在中線上，中線是它的邊。內側的地圖上什麼都沒有。"""
    sketch.part(
        sketch.loop(
            ('front-center', 0), 'feather-lateral', ('back-center', 0), 'back-center',
            ('back-center', 0.5), LATERAL, ('front-center', 0.5), 'front-center',
        )
    )  # fmt: skip
    regions = _regions(paper_last, sketch)
    assert list(regions) == [LATERAL]
    assert regions[LATERAL].area == pytest.approx(100 * 10)


def test_sides_of_different_height_step_along_the_center(paper_last: LastCharts, sketch: Sketch) -> None:
    """外側只到中線上 10 公釐高，沿著中線往上走，內側到 40：中線的那一段只是內側的邊。"""
    sketch.part(
        sketch.loop(
            ('front-center', 0), 'feather-lateral', ('feather-lateral', 0.2), LATERAL,
            ('front-center', 0.5), 'front-center', ('front-center', 1), MEDIAL,
            ('feather-medial', 0.2), 'feather-medial',
        )
    )  # fmt: skip
    regions = _regions(paper_last, sketch)
    assert regions[LATERAL].area == pytest.approx(20 * 10 / 2)
    assert regions[MEDIAL].area == pytest.approx(20 * 40 / 2)


def test_hole_across_the_center_line(paper_last: LastCharts, sketch: Sketch) -> None:
    """挖空跨過中線：兩側各少一塊，中線上補的是上下兩段，不是整段。"""
    sketch.part(sketch.across_front(0, 1, 60), sketch.across_front(0.5, 0.75, 10))
    regions = _regions(paper_last, sketch)
    for region in regions.values():
        assert region.area == pytest.approx(60 * 40 / 2 - 10 * 15 / 2)
        assert len(region.interiors) == 0
        assert shapely.LineString([(0, 10), (0, 25)]).intersection(region).length == pytest.approx(0)
        assert shapely.LineString([(0, 0), (0, 10)]).within(region.boundary)
        assert shapely.LineString([(0, 25), (0, 40)]).within(region.boundary)


def test_part_can_be_two_pieces_on_one_chart(paper_last: LastCharts, sketch: Sketch) -> None:
    """ㄈ 字形：外側是連著的一塊，內側只露出兩個角。"""
    sketch.part(
        sketch.loop(
            ('front-center', 0.1), LATERAL, (LATERAL, 50, 2), LATERAL, (LATERAL, 50, 38), LATERAL,
            ('front-center', 0.9), MEDIAL, (MEDIAL, 8, 30), MEDIAL, ('front-center', 0.75), LATERAL,
            (LATERAL, 40, 25), LATERAL, (LATERAL, 40, 5), LATERAL, ('front-center', 0.25), MEDIAL,
            (MEDIAL, 8, 4), MEDIAL,
        )
    )  # fmt: skip
    regions = _regions(paper_last, sketch)
    assert len(polygons_of(regions[LATERAL])) == 1
    assert [piece.area for piece in polygons_of(regions[MEDIAL])] == pytest.approx([9 * 8 / 2, 3 * 8 / 2])
    assert not regions[LATERAL].contains(shapely.Point(20, 15))


def _band(sketch: Sketch, low: float, high: float) -> tuple[Loop, Loop]:
    """繞鞋子一整圈的兩條水平線，高度在中線上的比例 low 與 high。"""
    return tuple(  # type: ignore[return-value]
        sketch.loop(('front-center', t), LATERAL, ('back-center', t), MEDIAL) for t in (low, high)
    )


def test_band_all_the_way_around(paper_last: LastCharts, sketch: Sketch) -> None:
    """圍條：一圈當外圈、一圈當挖空，兩圈之間是零件。哪一圈寫在 boundary 都一樣。"""
    low, high = _band(sketch, 0.25, 0.75)
    for boundary, hole in ((low, high), (high, low), (high, _reversed(low))):
        sketch.part(boundary, hole)
        regions = _regions(paper_last, sketch)
        for chart in (LATERAL, MEDIAL):
            assert regions[chart].equals(shapely.box(0, 5, 100, 25))
        assert wraps_around(LastSpace(paper_last, sketch.shoe), 'part_x')
    sketch.part(sketch.across_front(0.25, 0.75, 30))
    assert not wraps_around(LastSpace(paper_last, sketch.shoe), 'part_x')


def test_window_in_a_band_is_still_a_hole(paper_last: LastCharts, sketch: Sketch) -> None:
    low, high = _band(sketch, 0.25, 0.75)
    sketch.part(high, low, sketch.box(MEDIAL, 40, 10, 50, 20))
    regions = _regions(paper_last, sketch)
    assert regions[LATERAL].area == pytest.approx(2000)
    assert regions[MEDIAL].area == pytest.approx(1900)


# ── 真正的邊 ──────────────────────────────────────────────────────────────────


def test_closing_line_along_the_center_is_not_an_edge(paper_last: LastCharts, sketch: Sketch) -> None:
    """跨過中線的零件，中線上的點離零件的邊很遠：車線不會沿著中線走。"""
    sketch.part(sketch.across_front(0, 1, 30))
    edges = part_edges(LastSpace(paper_last, sketch.shoe), 'part_x')
    assert set(edges) == {LATERAL, MEDIAL}
    for lines in edges.values():
        assert lines.length == pytest.approx(2 * np.hypot(30, 20))
        # 中線上高 20 的點到斜邊 y = 2x／3 的距離，不是 0
        assert lines.distance(shapely.Point(0, 20)) == pytest.approx(20 * 30 / np.hypot(30, 20))


def test_center_line_drawn_as_an_edge_is_an_edge(paper_last: LastCharts, sketch: Sketch) -> None:
    sketch.part(
        sketch.loop(
            ('front-center', 0), LATERAL, (LATERAL, 30, 20), LATERAL, ('front-center', 1), 'front-center'
        ),
        sketch.box(LATERAL, 5, 18, 10, 22),
    )
    edges = part_edges(LastSpace(paper_last, sketch.shoe), 'part_x')
    assert list(edges) == [LATERAL]
    assert edges[LATERAL].distance(shapely.Point(0, 20)) == 0
    assert edges[LATERAL].distance(shapely.Point(6, 20)) == pytest.approx(1)  # 挖空的邊也是邊


# ── 弄壞就被擋下 ──────────────────────────────────────────────────────────────


def _crossed(sketch: Sketch) -> None:
    corners = [(LATERAL, 20, 5), (LATERAL, 60, 25), (LATERAL, 60, 5), (LATERAL, 20, 25)]
    sketch.part(sketch.loop(*[step for corner in corners for step in (corner, LATERAL)]))


def _open(sketch: Sketch) -> None:
    sketch.part(sketch.box(LATERAL, 20, 5, 60, 25)[:-1])


def _lost_edge(sketch: Sketch) -> None:
    sketch.part([*sketch.box(LATERAL, 20, 5, 60, 25)[:-1], {'edge': 'e_zz', 'dir': 1}])


def _there_and_back(sketch: Sketch) -> None:
    sketch.part(sketch.loop((LATERAL, 20, 5), LATERAL, (LATERAL, 60, 25), LATERAL))


def _only_center(sketch: Sketch) -> None:
    sketch.part(sketch.loop(('front-center', 0), 'front-center', ('front-center', 1), 'front-center'))


def _one_ring_around(sketch: Sketch) -> None:
    sketch.part(_band(sketch, 0.25, 0.75)[0])


def _two_rings_around_in_holes(sketch: Sketch) -> None:
    sketch.part(sketch.box(LATERAL, 20, 5, 60, 25), *_band(sketch, 0.25, 0.75))


def _hole_outside(sketch: Sketch) -> None:
    sketch.part(sketch.box(LATERAL, 20, 5, 60, 25), sketch.box(LATERAL, 70, 5, 80, 25))


def _hole_on_the_other_chart(sketch: Sketch) -> None:
    sketch.part(sketch.box(LATERAL, 20, 5, 60, 25), sketch.box(MEDIAL, 30, 10, 40, 20))


def _hole_across_the_center_outside(sketch: Sketch) -> None:
    """跨過中線的挖空整個在零件上面：照配對規則它會變成零件的第二塊，要認出來。"""
    sketch.part(sketch.across_front(0, 0.25, 30), sketch.across_front(0.75, 1, 10))


def _hole_around_the_part(sketch: Sketch) -> None:
    sketch.part(sketch.across_front(0.5, 0.75, 10), sketch.across_front(0, 1, 60))


def _holes_overlap(sketch: Sketch) -> None:
    sketch.part(
        sketch.box(LATERAL, 10, 2, 90, 38),
        sketch.box(LATERAL, 20, 10, 40, 20),
        sketch.box(LATERAL, 30, 15, 50, 30),
    )


REJECTED = {
    '邊界自己交叉': (_crossed, 'part-boundary-crosses'),
    '邊界沒封口': (_open, 'part-boundary-open'),
    '用到不存在的線': (_lost_edge, 'part-edge-missing'),
    '走過去又走回來': (_there_and_back, 'part-region-empty'),
    '整圈都在中線上': (_only_center, 'part-region-empty'),
    '只有一圈繞了整隻鞋': (_one_ring_around, 'part-wraps-around'),
    '繞整隻鞋的兩圈都寫成挖空': (_two_rings_around_in_holes, 'part-wraps-around'),
    '挖空在零件外面': (_hole_outside, 'part-hole-outside'),
    '挖空在另一張地圖上': (_hole_on_the_other_chart, 'part-hole-outside'),
    '跨過中線的挖空在零件外面': (_hole_across_the_center_outside, 'part-hole-outside'),
    '挖空比零件大': (_hole_around_the_part, 'part-hole-outside'),
    '兩個挖空重疊': (_holes_overlap, 'part-boundary-crosses'),
}


@pytest.mark.parametrize('name', REJECTED)
def test_broken_boundaries_are_rejected_by_name(paper_last: LastCharts, sketch: Sketch, name: str) -> None:
    breaks, code = REJECTED[name]
    breaks(sketch)
    with pytest.raises(CodedError) as error:
        _regions(paper_last, sketch)
    assert (error.value.code, error.value.at) == (code, 'parts.part_x')


def test_missing_part_is_rejected(paper_last: LastCharts, sketch: Sketch) -> None:
    for ask in (part_regions, part_edges):
        with pytest.raises(CodedError) as error:
            ask(LastSpace(paper_last, sketch.shoe), 'part_zz')
        assert (error.value.code, error.value.at) == ('part-missing', 'parts.part_zz')
