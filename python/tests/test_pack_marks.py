"""紙版上的設計線：車線、孔、表面的做工、上片的邊線，換到每一片紙版上。

在「紙盒鞋楦」（``conftest.paper_last``）上，楦面是平的，攤平不變形：紙版上的形狀和地圖上的一模一樣，
只差擺的位置。所以這裡量的是「線離外形多遠」「線多長」這些不管怎麼擺都不變的量。
"""

import io
import math
from dataclasses import replace
from typing import Any

import numpy as np
import pytest
import shapely
from ezdxf.filemanagement import read

from shoemaker.catalog import CatalogFiles
from shoemaker.errors import CodedError
from shoemaker.last.charts import LastCharts
from shoemaker.last.charts import load as load_last
from shoemaker.pack import build
from shoemaker.pack.build import build_pack
from shoemaker.pack.dxf import LAYERS, VERSIONS, Version, write_dxf
from shoemaker.pack.lettering import Lettering
from shoemaker.pack.marks import DECO, HOLE, MARK_LAYERS, ON_OWN_EDGE, OVERLAY, STITCH, piece_marks
from shoemaker.pack.patterns import Marks, Piece, part_piece
from shoemaker.pack.pdf import LEGEND, STYLES, write_pdf
from shoemaker.paths import repo_root
from shoemaker.shared import constants
from shoemaker.shoe import read_shoe
from shoemaker.shoe.details import design_marks, detail_marks
from shoemaker.shoe.regions import part_regions
from shoemaker.shoe.space import LastSpace

RUNNER = repo_root() / 'data' / 'examples' / 'runner.shoe.json'
LATERAL, MEDIAL = 'lateral', 'medial'
NEAR = 2e-3
"""紙版的座標捨入到 0.001 公釐，量距離時讓開這麼多。"""

type Box = tuple[float, float, float, float]


class Design:
    """幾個方形的零件加幾筆細節。零件叫 ``part_1``、``part_2``……，細節叫 ``d_1``、``d_2``……"""

    def __init__(self, last: LastCharts) -> None:
        self.last = last
        self.shoe: dict[str, Any] = {'points': {}, 'edges': {}, 'parts': {}, 'details': {}}

    def _loop(self, places: list[tuple[Any, ...]], lines: list[str]) -> list[dict[str, Any]]:
        start = len(self.shoe['points'])
        for offset, (on, *rest) in enumerate(places):
            self.shoe['points'][f'p_{start + offset}'] = (
                {'on': on, 't': rest[0]} if len(rest) == 1 else {'on': on, 'at': rest}
            )
        made = []
        for index, on in enumerate(lines):
            edge_id = f'e_{len(self.shoe["edges"])}'
            edge = {'on': on, 'from': f'p_{start + index}', 'to': f'p_{start + (index + 1) % len(places)}'}
            self.shoe['edges'][edge_id] = edge | (
                {'h1': [0, 0], 'h2': [0, 0]} if on in (LATERAL, MEDIAL) else {}
            )
            made.append({'edge': edge_id, 'dir': 1})
        return made

    def box(self, box: Box, layer: int = 1, chart: str = LATERAL) -> str:
        """逆時針的長方形：下、右、上、左。"""
        x0, y0, x1, y1 = box
        corners = [(chart, x0, y0), (chart, x1, y0), (chart, x1, y1), (chart, x0, y1)]
        return self._part(self._loop(corners, [chart] * 4), layer)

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
        return self._part(self._loop(places, [LATERAL] * 3 + [MEDIAL] * 3), layer)

    def _part(self, boundary: list[dict[str, Any]], layer: int) -> str:
        part_id = f'part_{len(self.shoe["parts"]) + 1}'
        self.shoe['parts'][part_id] = {'layer': layer, 'boundary': boundary, 'holes': []}
        return part_id

    def detail(self, part_id: str, kind: str, **fields: Any) -> str:
        detail_id = f'd_{len(self.shoe["details"]) + 1}'
        self.shoe['details'][detail_id] = {'kind': kind, 'part': part_id, **fields}
        return detail_id

    def edges(self, part_id: str) -> list[str]:
        return [segment['edge'] for segment in self.shoe['parts'][part_id]['boundary']]

    def piece(self, part_id: str) -> Piece:
        """這個零件的紙版，設計線已經畫上去。"""
        space = LastSpace(self.last, self.shoe)
        regions = {each: part_regions(space, each) for each in self.shoe['parts']}
        piece = part_piece(space, part_id)
        return _with(piece, piece_marks(space, piece, part_id, design_marks(space), regions))


def _with(piece: Piece, marks: Marks) -> Piece:
    return replace(piece, marks=marks)


@pytest.fixture
def design(paper_last: LastCharts) -> Design:
    return Design(paper_last)


def _outline(piece: Piece) -> shapely.LinearRing:
    return shapely.LinearRing(piece.outline)


def _off_the_edge(piece: Piece, points: Any) -> Any:
    """這些點離這一片的外形多遠。"""
    return shapely.distance(_outline(piece), shapely.points(np.asarray(points, dtype=np.float64)))


def _length(path: Any, closed: bool = False) -> float:
    path = np.asarray(path)
    if closed:
        path = np.vstack([path, path[:1]])
    return float(np.hypot(*np.diff(path, axis=0).T).sum())


def _total(piece: Piece, layer: str) -> float:
    return sum(_length(line.path, line.closed) for line in piece.marks.lines if line.layer == layer)


# ── 細節換到紙版上 ────────────────────────────────────────────────────


def test_stitch_line_keeps_its_distance_from_the_edge(design: Design) -> None:
    part = design.box((20, 5, 60, 25))
    design.detail(part, 'stitch', inset=3, pitch=2.5)
    piece = design.piece(part)
    (line,) = piece.marks.lines
    assert (line.layer, line.source, line.closed) == (STITCH, 'details.d_1', True)
    # 40×20 的長方形往裡 3：34×14，一圈 96；頭尾相接的不重複第一點
    assert _length(line.path, closed=True) == pytest.approx(96, abs=NEAR)
    assert not np.array_equal(line.path[0], line.path[-1])
    assert np.allclose(_off_the_edge(piece, line.path), 3, atol=NEAR)
    assert piece.marks.circles == ()


def test_line_on_part_of_the_edge_stays_open(design: Design) -> None:
    part = design.box((20, 5, 60, 25))
    design.detail(part, 'stitch', inset=3, edges=design.edges(part)[:1])
    (line,) = design.piece(part).marks.lines
    assert not line.closed
    # 只沿著下面那一條邊：兩頭各被左右兩邊擠掉 3
    assert _length(line.path) == pytest.approx(34, abs=NEAR)


def test_holes_keep_their_size_and_their_place(design: Design) -> None:
    part = design.box((20, 5, 60, 25))
    design.detail(part, 'punch-row', inset=4, step=5, radii=[1, 0.5], edges=design.edges(part)[:1])
    piece = design.piece(part)
    circles = piece.marks.circles
    # 下面那條邊往裡 4，內縮線長 32：0、5、……、30，七個
    assert [(circle.layer, circle.source) for circle in circles] == [(HOLE, 'details.d_1')] * 7
    assert [circle.radius for circle in circles] == [1, 0.5, 1, 0.5, 1, 0.5, 1]
    centers = np.array([circle.center for circle in circles])
    assert np.allclose(np.hypot(*np.diff(centers, axis=0).T), 5, atol=NEAR)
    assert np.allclose(_off_the_edge(piece, centers), 4, atol=NEAR)
    assert piece.marks.lines == ()


@pytest.mark.parametrize(
    ('kind', 'fields', 'layer', 'circles'),
    [
        ('stitch', {'inset': 2}, STITCH, False),
        ('stitch', {'inset': 2, 'style': 'zigzag'}, STITCH, False),
        ('emboss-line', {'inset': 2, 'width': 1}, DECO, False),
        ('bead', {'inset': 2, 'width': 1.5}, DECO, False),
        ('pattern', {'margin': 3, 'motif': 'diamond', 'pitch': 5, 'angle': 45, 'width': 0.4}, DECO, False),
        (
            'print',
            {
                'on': LATERAL,
                'box': [[22, 7], [58, 23]],
                'margin': 1,
                'motif': 'halftone',
                'pitch': 4,
                'dots': [0.3, 1],
            },
            DECO,
            True,
        ),
    ],
)
def test_each_kind_goes_to_its_layer(
    design: Design, kind: str, fields: dict[str, Any], layer: str, circles: bool
) -> None:
    part = design.box((20, 5, 60, 25))
    design.detail(part, kind, **fields)
    marks = design.piece(part).marks
    drawn = marks.circles if circles else marks.lines
    other = marks.lines if circles else marks.circles
    assert drawn
    assert not other
    assert {mark.layer for mark in drawn} == {layer}
    assert layer in MARK_LAYERS


def test_print_dots_grow_the_way_the_design_says(design: Design) -> None:
    part = design.box((20, 5, 60, 25))
    fields = {'on': LATERAL, 'margin': 0, 'motif': 'halftone', 'pitch': 4, 'dots': [0.3, 1.1]}
    design.detail(part, 'print', box=[[22, 15], [58, 15]], **fields)
    circles = design.piece(part).marks.circles
    # 只有一排：22、26、……、58，十個，半徑從 0.3 漸變到 1.1
    assert [circle.radius for circle in circles] == pytest.approx(np.linspace(0.3, 1.1, 10).tolist())
    centers = np.array([circle.center for circle in circles])
    assert np.allclose(np.hypot(*np.diff(centers, axis=0).T), 4, atol=NEAR)


def test_tack_is_a_stitched_line(design: Design) -> None:
    part = design.over_front()
    design.detail(part, 'tack', line='front-center', t=0.6, inset=10, length=6, width=1.2, direction='across')
    piece = design.piece(part)
    # 跨過中線的零件兩側各一處
    assert [(line.layer, line.source) for line in piece.marks.lines] == [(STITCH, 'details.d_1')] * 2
    assert [_length(line.path) for line in piece.marks.lines] == pytest.approx([6, 6], abs=NEAR)
    one, other = (shapely.LineString(line.path) for line in piece.marks.lines)
    # 兩處各離中線 10，垂直於中線，所以兩條在同一條直線上、中點相距 20
    assert one.centroid.distance(other.centroid) == pytest.approx(20, abs=NEAR)
    assert one.distance(other) == pytest.approx(14, abs=NEAR)


def test_holes_on_both_sides_of_the_center_line_all_land_on_the_piece(design: Design) -> None:
    part = design.over_front()
    design.detail(
        part,
        'perforation',
        line='front-center',
        **{'from': 0.55, 'to': 0.8},
        count=3,
        insets=[5, 12],
        radius=0.6,
    )
    piece = design.piece(part)
    circles = piece.marks.circles
    assert len(circles) == 12  # 三排 × 兩個距離 × 兩側
    centers = np.array([circle.center for circle in circles])
    assert bool(shapely.contains(shapely.Polygon(piece.outline), shapely.points(centers)).all())
    (center_line,) = piece.center_lines
    away = shapely.distance(shapely.LineString(center_line), shapely.points(centers))
    # 每一側照「第幾排、第幾個距離」的順序；外側六個之後才是內側六個
    assert away == pytest.approx([5, 12] * 6, abs=NEAR)
    assert len({tuple(center) for center in centers.round(3).tolist()}) == 12


def test_details_of_other_parts_are_left_out(design: Design) -> None:
    one, other = design.box((10, 5, 30, 25)), design.box((50, 5, 90, 25))
    design.detail(one, 'stitch', inset=2)
    design.detail(other, 'stitch', inset=4)
    (line,) = design.piece(other).marks.lines
    assert line.source == 'details.d_2'
    assert _length(line.path, closed=True) == pytest.approx(2 * (32 + 12), abs=NEAR)


def test_piece_without_details_has_no_marks(design: Design) -> None:
    piece = design.piece(design.box((20, 5, 60, 25)))
    assert not piece.marks
    assert (piece.marks.lines, piece.marks.circles) == ((), ())


# ── 上片的邊線 ────────────────────────────────────────────────────────


def test_upper_part_is_outlined_on_the_part_below(design: Design) -> None:
    below, above = design.box((12, 12, 58, 34), layer=1), design.box((20, 16, 40, 28), layer=2)
    lower, upper = design.piece(below), design.piece(above)
    assert {(line.layer, line.source) for line in lower.marks.lines} == {(OVERLAY, f'parts.{above}')}
    assert _total(lower, OVERLAY) == pytest.approx(2 * (20 + 12), abs=NEAR)
    # 上片的左邊離下片的左邊 8、下邊離 4……畫出來的線和下片外形最近的地方是 4
    points = np.vstack([line.path for line in lower.marks.lines])
    assert float(_off_the_edge(lower, points).min()) == pytest.approx(4, abs=NEAR)
    # 底下那一片的邊不畫在上面那一片上：對位是把上片放到下片上
    assert not upper.marks


def test_only_the_part_that_really_overlaps_is_outlined(design: Design) -> None:
    below, above = design.box((12, 12, 40, 30), layer=1), design.box((30, 20, 60, 38), layer=2)
    lower = design.piece(below)
    # 上片只有左下角那一塊壓在下片上：下邊的 30 到 40、左邊的 20 到 30
    assert _total(lower, OVERLAY) == pytest.approx(10 + 10, abs=NEAR)
    assert [line.source for line in lower.marks.lines] == [f'parts.{above}']


def test_edge_is_drawn_on_the_part_directly_below_it(design: Design) -> None:
    """三層：最上面那一片的邊，壓著中間那一片的部分畫在中間那一片，其餘的才畫在最底下那一片。"""
    bottom = design.box((10, 10, 60, 30), layer=1)
    middle = design.box((20, 12, 40, 28), layer=2)
    top = design.box((30, 15, 50, 25), layer=5)
    on_bottom, on_middle, on_top = (design.piece(each) for each in (bottom, middle, top))

    def drawn(piece: Piece, source: str) -> float:
        return sum(_length(line.path) for line in piece.marks.lines if line.source == f'parts.{source}')

    # 最上面那一片一圈 60：x 從 30 到 40 的那一半壓著中間那一片
    assert drawn(on_middle, top) == pytest.approx(10 + 10 + 10, abs=NEAR)
    assert drawn(on_bottom, top) == pytest.approx(10 + 10 + 10, abs=NEAR)
    assert drawn(on_bottom, middle) == pytest.approx(2 * (20 + 16), abs=NEAR)
    assert drawn(on_middle, bottom) == 0
    assert not on_top.marks


def test_edge_along_the_cut_line_is_not_drawn_twice(design: Design) -> None:
    below = design.box((12, 12, 58, 34), layer=1)
    design.box((12, 16, 40, 28), layer=2)
    lower = design.piece(below)
    # 上片的左邊和下片的左邊是同一條線：那裡已經有裁斷線，不再畫一次。其餘三邊 28、12、28 照畫，
    # 從重合的地方轉出去的兩頭各少 ON_OWN_EDGE
    assert _total(lower, OVERLAY) == pytest.approx(28 + 12 + 28 - 2 * ON_OWN_EDGE, abs=NEAR)
    points = np.vstack([line.path for line in lower.marks.lines])
    assert float(_off_the_edge(lower, points).min()) == pytest.approx(ON_OWN_EDGE, abs=NEAR)


def test_a_bare_touch_is_not_an_outline(design: Design) -> None:
    below = design.box((12, 12, 40, 30), layer=1)
    design.box((39.6, 29.5, 60, 38), layer=2)  # 只有 0.4×0.5 的一個角壓到
    assert not design.piece(below).marks


def test_parts_on_the_same_layer_do_not_outline_each_other(design: Design) -> None:
    """同一層的兩片沒有誰在上面。就算重疊（製成前會擋下，``part-overlap-same-layer``），也不互相畫邊線。"""
    one, other = design.box((12, 12, 40, 30), layer=2), design.box((30, 20, 60, 38), layer=2)
    assert not design.piece(one).marks
    assert not design.piece(other).marks


# ── 寫成檔 ────────────────────────────────────────────────────────────


@pytest.fixture
def marked(design: Design) -> Piece:
    """一片什麼都有的紙版：車線、孔、壓紋線、上片的邊線。"""
    below = design.box((12, 8, 58, 34), layer=1)
    design.box((20, 16, 40, 28), layer=2)
    design.detail(below, 'stitch', inset=2)
    design.detail(below, 'punch-row', inset=5, step=6, radii=[1.5, 0.75], edges=design.edges(below)[:1])
    design.detail(below, 'emboss-line', inset=3.5, width=1)
    return design.piece(below)


@pytest.mark.parametrize('version', VERSIONS)
def test_dxf_puts_every_mark_on_its_layer(marked: Piece, design: Design, version: Version) -> None:
    data = write_dxf([marked, design.piece('part_2')], version)
    doc = read(io.StringIO(data.decode('ascii' if version == 'R12' else 'utf-8')))
    assert set(MARK_LAYERS) <= set(LAYERS)
    assert set(MARK_LAYERS) <= {layer.dxf.name for layer in doc.layers}
    assert len({LAYERS[layer] for layer in LAYERS}) == len(LAYERS)  # 每一層的顏色都不一樣
    block = doc.blocks[marked.name]
    lines = 'POLYLINE' if version == 'R12' else 'LWPOLYLINE'
    for layer in MARK_LAYERS:
        want_lines = [line for line in marked.marks.lines if line.layer == layer]
        want_circles = [circle for circle in marked.marks.circles if circle.layer == layer]
        got_lines = list(block.query(f'{lines}[layer=="{layer}"]'))
        got_circles = list(block.query(f'CIRCLE[layer=="{layer}"]'))
        assert len(got_lines) == len(want_lines)
        assert [(round(c.dxf.center.x, 3), round(c.dxf.center.y, 3), c.dxf.radius) for c in got_circles] == [
            (*circle.center, circle.radius) for circle in want_circles
        ]
        for got, want in zip(got_lines, want_lines, strict=True):
            points = [
                tuple(point)[:2] for point in (got.points() if version == 'R12' else got.get_points('xy'))
            ]
            assert np.allclose(points, want.path, atol=1e-9)
            assert bool(got.is_closed if version == 'R12' else got.closed) == want.closed
    assert {layer: len(list(block.query(f'*[layer=="{layer}"]'))) for layer in MARK_LAYERS} == {
        STITCH: 1,
        HOLE: 7,
        DECO: 1,
        OVERLAY: 1,
    }
    # 沒有設計線的那一片，這四層是空的
    plain = doc.blocks['2']
    assert not [entity for entity in plain if entity.dxf.layer in MARK_LAYERS]


def _page_content(data: bytes, page: int) -> list[str]:
    streams = [
        chunk.split(b'\nendstream')[0].decode('ascii')
        for chunk in data.split(b'stream\n')[1:]
        if b'BT /F1' in chunk and b' cm' in chunk
    ]
    return streams[page].splitlines()


def test_pdf_draws_the_same_marks_in_four_styles(marked: Piece, design: Design) -> None:
    pdf = write_pdf([marked, design.piece('part_2')], title='T')
    first, second = _page_content(pdf.data, 0), _page_content(pdf.data, 1)
    # 每一種畫法出現一次，後面跟著那一種的線或圓；順序固定，孔最後畫
    assert [line for line in first if line in STYLES.values()] == [
        STYLES[each] for each in (OVERLAY, DECO, STITCH, HOLE)
    ]
    assert list(STYLES) == [OVERLAY, DECO, STITCH, HOLE]

    def after(style: str) -> list[str]:
        start = first.index(STYLES[style]) + 1
        rest = first[start:]
        stop = next((k for k, line in enumerate(rest) if line in STYLES.values() or line == 'Q'), len(rest))
        return rest[:stop]

    assert len(after(STITCH)) == len(after(DECO)) == len(after(OVERLAY)) == 1
    assert after(STITCH)[0].endswith(' s')  # 頭尾相接的一圈
    holes = after(HOLE)
    assert len(holes) == 7
    assert all(line.count(' c') == 4 and line.endswith(' s') for line in holes)
    # 圓真的是那個大小：四段曲線的端點離圓心都是半徑
    numbers = np.array([float(word) for word in holes[0].split() if word not in ('m', 'c', 's')]).reshape(
        -1, 2
    )
    center, radius = np.array(marked.marks.circles[0].center), marked.marks.circles[0].radius
    ends = numbers[[0, 3, 6, 9, 12]]
    assert np.allclose(np.hypot(*(ends - center).T), radius, atol=NEAR)
    assert np.allclose(np.hypot(*(numbers - center).T).max(), radius * math.hypot(1, 0.5522847498), atol=NEAR)
    # 有設計線的那一頁才印圖例；畫法不留到下一頁的外形
    assert not [line for line in second if line in STYLES.values()]
    texts = [sum(line.startswith('BT ') for line in page) for page in (first, second)]
    assert texts[0] == texts[1] + 1
    assert first.count(next(line for line in first if line.startswith('BT ') and ' 6 Td ' in line)) == 1


def test_print_dots_are_filled_in_the_pdf(design: Design) -> None:
    part = design.box((20, 5, 60, 25))
    design.detail(
        part,
        'print',
        on=LATERAL,
        box=[[22, 15], [58, 15]],
        margin=0,
        motif='halftone',
        pitch=4,
        dots=[0.3, 1],
    )
    lines = _page_content(write_pdf([design.piece(part)], title='T').data, 0)
    dots = lines[lines.index(STYLES[DECO]) + 1 :][:10]
    assert all(line.endswith(' f') and line.count(' c') == 4 for line in dots)


def test_legend_can_be_printed_with_the_embedded_font() -> None:
    assert Lettering().missing(LEGEND) == ''


def test_marks_are_the_same_bytes_every_time(marked: Piece) -> None:
    for version in VERSIONS:
        assert write_dxf([marked], version) == write_dxf([marked], version)
    assert write_pdf([marked], title='T').data == write_pdf([marked], title='T').data


# ── 範例鞋 ────────────────────────────────────────────────────────────


@pytest.fixture(scope='module')
def example() -> tuple[LastSpace, dict[str, Piece]]:
    shoe = read_shoe(RUNNER)
    space = LastSpace(load_last(repo_root() / 'data' / 'lasts' / 'demo-c'), shoe)
    details = design_marks(space)
    regions = {part_id: part_regions(space, part_id) for part_id in shoe['parts']}
    pieces = {}
    for part_id in shoe['parts']:
        piece = part_piece(space, part_id)
        pieces[part_id] = _with(piece, piece_marks(space, piece, part_id, details, regions))
    return space, pieces


def test_every_detail_of_the_example_is_on_its_own_piece(example: tuple[LastSpace, dict[str, Piece]]) -> None:
    space, pieces = example
    details = space.shoe['details']
    assert len(details) > 20
    for part_id, piece in pieces.items():
        mine = {f'details.{detail_id}' for detail_id, detail in details.items() if detail['part'] == part_id}
        drawn = {line.source for line in piece.marks.lines if line.layer != OVERLAY}
        drawn |= {circle.source for circle in piece.marks.circles}
        assert drawn == mine
    # 範例鞋九種細節都有，所以九種都換得過去
    assert {detail['kind'] for detail in details.values()} == set(constants().detail_kinds)


def test_every_mark_of_the_example_is_inside_its_piece(example: tuple[LastSpace, dict[str, Piece]]) -> None:
    _, pieces = example
    for piece in pieces.values():
        shape = shapely.Polygon(piece.outline, list(piece.holes))
        points = [line.path for line in piece.marks.lines] + [
            np.array([circle.center]) for circle in piece.marks.circles
        ]
        if points:
            assert float(shapely.distance(shape, shapely.points(np.vstack(points))).max()) < 0.01


def test_marks_of_the_example_keep_their_length(example: tuple[LastSpace, dict[str, Piece]]) -> None:
    """攤平會讓線的長度差一點，但不會差很多：每一筆沿邊的線，紙版上的總長和地圖上的差不到百分之五。"""
    space, pieces = example
    for detail_id, made in design_marks(space).items():
        on_chart = sum(line.length for line in made.lines if line.role == 'inset')
        if not on_chart:
            continue
        piece = pieces[made.part]
        flat = sum(
            _length(line.path, line.closed)
            for line in piece.marks.lines
            if line.source == f'details.{detail_id}'
        )
        assert flat == pytest.approx(on_chart, rel=0.05)


def test_example_has_outlines_where_parts_are_stacked(example: tuple[LastSpace, dict[str, Piece]]) -> None:
    space, pieces = example
    parts = space.shoe['parts']
    sources = {
        part_id: {line.source for line in piece.marks.lines if line.layer == OVERLAY}
        for part_id, piece in pieces.items()
    }
    assert sum(bool(found) for found in sources.values()) > 8
    for part_id, found in sources.items():
        for source in found:
            # 畫出來的都是疊在它上面的零件
            assert parts[source.removeprefix('parts.')]['layer'] > parts[part_id]['layer']


# ── 算不出來、放不下的要說 ────────────────────────────────────────────


EXPECTED = ('sole-missing', 'lace-bow-not-made')
"""這裡沒有給鞋底；範例的鞋帶要打蝴蝶結，3D 還不會做。和細節無關。"""


def _warnings(builtin_catalog: CatalogFiles, shoe: dict[str, Any]) -> list[tuple[str, str]]:
    last = load_last(repo_root() / 'data' / 'lasts' / 'demo-c')
    made = build_pack(shoe, last, builtin_catalog, source=RUNNER.read_bytes(), source_name=RUNNER.name)
    assert made.files
    return [(each.code, each.at) for each in made.checked.findings if each.code not in EXPECTED]


def test_example_draws_everything_without_warnings(builtin_catalog: CatalogFiles) -> None:
    assert _warnings(builtin_catalog, dict(read_shoe(RUNNER))) == []


def test_holes_that_do_not_fit_are_reported(builtin_catalog: CatalogFiles) -> None:
    shoe = dict(read_shoe(RUNNER))
    details = dict(shoe['details'])
    eyes = next(detail_id for detail_id, detail in details.items() if detail['kind'] == 'eyelets')
    punch = next(detail_id for detail_id, detail in details.items() if detail['kind'] == 'punch-row')
    stitch = next(detail_id for detail_id, detail in details.items() if detail['kind'] == 'stitch')
    details[eyes] = details[eyes] | {'inset': 60}  # 退到鞋眼片外面
    details[punch] = details[punch] | {'radii': [6]}  # 大到切出零件的邊
    details[stitch] = details[stitch] | {'inset': 200}  # 零件沒有這麼寬
    found = _warnings(builtin_catalog, shoe | {'details': details})
    assert sorted(found) == sorted(
        [
            ('detail-dropped', f'details.{eyes}'),
            ('detail-over-edge', f'details.{punch}'),
            ('detail-hole-not-cut', f'details.{punch}'),
            ('lace-not-made', 'lace'),  # 一側的鞋眼不見了，不知道怎麼穿
            ('detail-dropped', f'details.{stitch}'),
        ]
    )


def test_one_detail_that_cannot_be_worked_out_does_not_stop_the_pack(
    builtin_catalog: CatalogFiles, monkeypatch: pytest.MonkeyPatch
) -> None:
    shoe = dict(read_shoe(RUNNER))
    broken = next(iter(shoe['details']))
    real = detail_marks

    def failing(space: LastSpace, detail_id: str) -> Any:
        if detail_id == broken:
            raise CodedError('detail-edge-side', f'parts.{shoe["details"][broken]["part"]}', '零件在那裡太窄')
        return real(space, detail_id)

    def whole(space: LastSpace) -> Any:
        return {detail_id: failing(space, detail_id) for detail_id in space.shoe['details']}

    monkeypatch.setattr(build, 'design_marks', whole)
    monkeypatch.setattr(build, 'detail_marks', failing)
    last = load_last(repo_root() / 'data' / 'lasts' / 'demo-c')
    made = build_pack(shoe, last, builtin_catalog, source=RUNNER.read_bytes(), source_name=RUNNER.name)
    assert made.files
    assert [
        (each.code, each.at, each.severity)
        for each in made.checked.findings
        if each.code.startswith('detail-')
    ] == [('detail-not-drawn', f'details.{broken}', 'warning')]
