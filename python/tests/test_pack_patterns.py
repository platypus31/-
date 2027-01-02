"""攤平成紙版、寫成 DXF。

「紙盒鞋楦」是一張紙折出來的，所以跨過折痕、跨過中線的零件攤平後要剛好回到原來的平面形狀，
尺寸與中線的位置都有標準答案。DXF 則是寫出去再用函式庫讀回來比對。
"""

import functools
import io
import math
import os
import subprocess
import sys
from typing import Any

import numpy as np
import pytest
import shapely
from ezdxf.filemanagement import read
from ezdxf.lldxf.encoding import decode_dxf_unicode

from shoemaker.assemble.sheet import Place, Sheet, cut_sheet
from shoemaker.errors import CodedError
from shoemaker.flatten import SETTLED, flatten
from shoemaker.last.charts import LastCharts, OutsideChartError, load, refine
from shoemaker.mesh import Floats, triangle_areas
from shoemaker.pack import patterns as patterns_module
from shoemaker.pack.dxf import CALIBRATION, LAYERS, VERSIONS, Version, write_dxf
from shoemaker.pack.patterns import SHORTEST, Piece, lay_out, part_piece, pieces
from shoemaker.paths import repo_root
from shoemaker.shared import constants
from shoemaker.shoe.regions import Region
from shoemaker.shoe.space import LastSpace

EMPTY: dict[str, Any] = {'points': {}, 'edges': {}, 'parts': {}, 'inner': {}}


def _piece(last: LastCharts, name: str = 'X', **regions: Region) -> Piece:
    sheet = cut_sheet(LastSpace(last, EMPTY), regions, name)
    return lay_out(sheet, name=name, source=f'parts.{name}', code=None)


def _size(outline: Floats) -> tuple[float, float]:
    assert outline.min(axis=0).tolist() == [0, 0]
    width, height = outline.max(axis=0)
    return float(width), float(height)


def _sides(outline: Floats) -> list[float]:
    """只看轉角（方向改變超過約半度的點），每一邊的長度，照逆時針、從最長的那一邊開始。"""
    before, after = outline - np.roll(outline, 1, axis=0), np.roll(outline, -1, axis=0) - outline
    turn = before[:, 0] * after[:, 1] - before[:, 1] * after[:, 0]
    bend = np.abs(turn) / np.linalg.norm(before, axis=1) / np.linalg.norm(after, axis=1)
    corners = outline[bend > 0.01]
    length = np.linalg.norm(np.roll(corners, -1, axis=0) - corners, axis=1)
    return [float(value) for value in np.roll(length, -int(np.argmax(length)))]


# ── 攤平 ──────────────────────────────────────────────────────────────────────


def test_part_over_the_fold_unfolds_to_its_flat_shape(paper_last: LastCharts) -> None:
    piece = _piece(paper_last, lateral=shapely.box(30, 12, 80, 28))
    assert _size(piece.outline) == pytest.approx((50, 16), abs=2e-3)
    assert shapely.Polygon(piece.outline).area == pytest.approx(800, abs=0.1)
    assert piece.surface_area == pytest.approx(800)
    assert piece.flat_area == pytest.approx(800, rel=1e-6)
    assert piece.distortion.edge_strain_max < 1e-6
    assert piece.distortion.flipped == 0
    assert piece.center_lines == ()


def test_part_across_the_center_keeps_the_center_line(paper_last: LastCharts) -> None:
    """外側伸出 30、內側伸出 10：攤平後寬 40，中線在離一邊 10 的地方，從上到下。"""
    piece = _piece(paper_last, lateral=shapely.box(0, 12, 30, 28), medial=shapely.box(0, 12, 10, 28))
    assert _size(piece.outline) == pytest.approx((40, 16), abs=2e-3)
    (line,) = piece.center_lines
    assert np.ptp(line[:, 0]) <= 2e-3
    assert min(line[0, 0], 40 - line[0, 0]) == pytest.approx(10, abs=2e-3)
    assert sorted((line[0, 1], line[-1, 1])) == pytest.approx([0, 16], abs=2e-3)


def test_hole_on_the_center_line_cuts_the_mark_in_two(paper_last: LastCharts) -> None:
    half = shapely.box(0, 5, 20, 35).difference(shapely.box(0, 15, 6, 25))
    assert isinstance(half, shapely.Polygon)
    piece = _piece(paper_last, lateral=half, medial=half)
    assert len(piece.holes) == 1
    assert shapely.Polygon(piece.outline).area == pytest.approx(40 * 30, abs=0.1)
    assert shapely.Polygon(piece.holes[0]).area == pytest.approx(12 * 10, abs=0.1)
    assert shapely.Polygon(piece.outline).exterior.is_ccw
    assert not shapely.LinearRing(piece.holes[0]).is_ccw
    assert sorted(float(np.ptp(line[:, 1])) for line in piece.center_lines) == pytest.approx(
        [10, 10], abs=2e-3
    )


@pytest.mark.parametrize(('chart', 'mirrored'), [('lateral', False), ('medial', True)])
def test_outside_of_the_shoe_faces_up(paper_last: LastCharts, chart: str, mirrored: bool) -> None:
    """不等邊三角形照逆時針數三邊：外側的地圖就是從外面看的樣子，內側的地圖是鏡射的，紙版要翻回來。"""
    triangle = shapely.Polygon([(12, 12), (38, 12), (12, 28)])
    regions: dict[str, Region] = {chart: triangle}
    piece = _piece(paper_last, 'X', **regions)
    expected = [math.hypot(26, 16), 16, 26]  # 逆時針：斜邊、左邊、下邊
    if mirrored:
        expected[1:] = reversed(expected[1:])
    assert _sides(piece.outline) == pytest.approx(expected, abs=0.02)


@pytest.mark.parametrize('turn', [-85, -60, -30, 0, 30, 60, 85])
@pytest.mark.parametrize(
    'wedge',
    [[(0, 0), (40, 2), (50, 8), (40, 14), (0, 16)], [(50, 0), (50, 16), (10, 14), (0, 8), (10, 2)]],
    ids=['尖頭朝右', '尖頭朝左'],
)
def test_piece_is_not_turned_upside_down(wedge: list[tuple[int, int]], turn: float) -> None:
    """擺正只轉到最近的水平方向，不會多轉半圈：同一片從哪個角度攤出來，擺出來都一樣。

    攤平時歪了 85 度以內，擺正後尖的一頭還是朝原來那一邊。只有平的那一頭貼著外接長方形，所以不是碰巧對的。
    """
    shape = np.array(wedge, dtype=np.float64)
    angle = math.radians(turn)
    spin = np.array([[math.cos(angle), math.sin(angle)], [-math.sin(angle), math.cos(angle)]])
    turned = shape @ spin + [7.0, -3.0]
    assert patterns_module._upright(turned, turned) == pytest.approx(shape, abs=1e-9)


def _regular(count: int) -> Floats:
    around = np.arange(count) * 2 * math.pi / count
    return 20 * np.column_stack([np.cos(around), np.sin(around)])


@pytest.mark.parametrize('turn', [0.0, 0.3, math.pi / 2, 2.5])
@pytest.mark.parametrize(
    'shape',
    [
        np.array([[0.0, 0], [30, 0], [30, 30], [0, 30]]),  # 正方形：兩個方向一樣長
        np.array([[0.0, 0], [16, 0], [16, 50], [0, 50]]),  # 直立的長方形：往左轉、往右轉一樣多
        np.array([[0.0, 0], [40, 0], [20, 30]]),  # 等腰三角形：貼著任何一邊，面積都一樣
        np.array([[0.0, 0], [40, 0], [20, 20 * math.sqrt(3)]]),
        _regular(64),
    ],
    ids=['正方形', '直立的長方形', '等腰三角形', '正三角形', '圓'],
)
def test_symmetric_shapes_always_end_up_the_same_way(shape: Floats, turn: float) -> None:
    """好幾個方向一樣好的外形：座標差在最後幾位（換一台機器就會），擺出來的方向不能變。"""
    spin = np.array([[math.cos(turn), math.sin(turn)], [-math.sin(turn), math.cos(turn)]])
    outline = shape @ spin
    expected = patterns_module._upright(outline, outline)
    size = np.ptp(expected, axis=0)
    assert size[0] >= size[1] - 1e-9
    rng = np.random.default_rng(11)
    for _ in range(50):
        shaken = outline + rng.normal(0, 1e-11, outline.shape)
        assert np.abs(patterns_module._upright(shaken, shaken) - expected).max() < 1e-8


def test_tiny_steps_are_merged_and_corners_stay() -> None:
    """捨入後重複的點、短於 0.01 公釐的線段併掉；轉角的點留下，不封閉的線兩頭不動。"""
    ring = np.array(
        [[0, 0], [10, 0], [10.00001, 0.00001], [10, 0.006], [10, 5], [4.004, 5], [4, 5], [3.996, 5], [0, 5]]
    )
    cleaned = patterns_module._clean(ring, closed=True)
    step = np.linalg.norm(np.roll(cleaned, -1, axis=0) - cleaned, axis=1)
    assert step.min() >= SHORTEST
    for corner in ([0, 0], [10, 0], [10, 5], [0, 5]):
        assert corner in cleaned.tolist()
    assert shapely.Polygon(cleaned).area == pytest.approx(50, abs=1e-9)
    line = np.array([[0, 0], [0, 0.004], [0, 3], [0, 8.995], [0, 9]])
    assert patterns_module._clean(line, closed=False).tolist() == [[0, 0], [0, 3], [0, 9]]


def test_center_mark_does_not_take_a_short_cut() -> None:
    """中線彎的地方，鞋楦有三個角都在中線上的三角形。它有一條邊跳過中間的頂點，記號不能走那條捷徑。"""
    points = np.array([[0.0, 0, 0], [2, 10, 0], [0, 20, 0], [0, 30, 0], [-20, 15, 0], [20, 15, 0]])
    triangles = np.array([[0, 1, 2], [0, 2, 4], [2, 3, 4], [0, 5, 1], [1, 5, 2], [2, 5, 3]], dtype=np.int64)
    turned = triangle_areas(points[:, :2], triangles) < 0
    triangles[turned] = triangles[turned][:, ::-1]
    side = np.array([0, 0, 0, 1, 1, 1])
    places = {
        name: Place(ids, points[ids, :2])
        for name, ids in (('lateral', np.array([0, 1, 2, 3, 4])), ('medial', np.array([0, 1, 2, 3, 5])))
    }
    sheet = Sheet(points, np.tile([0.0, 0, 1], (6, 1)), triangles, places, side, points[triangles][:, :, :2])
    assert list(patterns_module._center_runs(sheet)) == [[0, 1, 2, 3]]


def test_pieces_are_named_and_ordered(paper_last: LastCharts) -> None:
    shoe: dict[str, Any] = {
        'points': {
            f'p_{i}': {'on': 'lateral', 'at': at} for i, at in enumerate([(12, 12), (38, 12), (20, 28)])
        },
        'edges': {
            f'e_{i}': {
                'on': 'lateral',
                'from': f'p_{i}',
                'to': f'p_{(i + 1) % 3}',
                'h1': [0, 0],
                'h2': [0, 0],
            }
            for i in range(3)
        },
        'inner': {'UR-003': {'thickness': 1, 'reach': 30, 'height': 20}},
    }
    loop = [{'edge': f'e_{i}', 'dir': 1} for i in range(3)]
    shoe['parts'] = {
        'part_vamp': {'layer': 1, 'boundary': loop, 'code': 'UP-001', 'label': '3'},
        'part_new': {'layer': 1, 'boundary': loop},  # 匯入的檔：還沒有種類、沒有標號
        'part_odd': {'layer': 1, 'boundary': loop, 'code': 'UP-002', 'label': '前片'},  # 標號放不進片名
    }
    made = pieces(LastSpace(paper_last, shoe))
    assert [(piece.name, piece.source, piece.code) for piece in made] == [
        ('NEW', 'parts.part_new', None),
        ('UP-002-ODD', 'parts.part_odd', 'UP-002'),
        ('3-UP-001-VAMP', 'parts.part_vamp', 'UP-001'),
        ('UR-003', 'inner.UR-003', 'UR-003'),
    ]


def test_band_around_the_shoe_cannot_be_laid_flat(paper_last: LastCharts) -> None:
    shoe: dict[str, Any] = {'points': {}, 'edges': {}, 'parts': {}}
    loops = []
    for row, t in enumerate((0.25, 0.75)):
        front, back = f'p_{row}f', f'p_{row}b'
        shoe['points'] |= {front: {'on': 'front-center', 't': t}, back: {'on': 'back-center', 't': t}}
        for side, (start, end) in (('lateral', (front, back)), ('medial', (back, front))):
            shoe['edges'][f'e_{row}{side}'] = {
                'on': side,
                'from': start,
                'to': end,
                'h1': [0, 0],
                'h2': [0, 0],
            }
        loops.append([{'edge': f'e_{row}{side}', 'dir': 1} for side in ('lateral', 'medial')])
    shoe['parts']['part_band'] = {'layer': 1, 'boundary': loops[0], 'holes': [loops[1]]}
    with pytest.raises(CodedError) as error:
        part_piece(LastSpace(paper_last, shoe), 'part_band')
    assert (error.value.code, error.value.at) == ('pattern-wraps-around', 'parts.part_band')


@pytest.mark.parametrize(
    ('part_id', 'across', 'around'),
    [
        ('part_collar', 189.400, 531.808),
        ('part_bumper', 155.010, 329.898),
        ('part_eyestay', 118.985, 467.912),
        ('part_mudl', 169.303, 350.076),
        ('part_vamp', 161.648, 516.310),
    ],
)
def test_real_parts_keep_their_flattened_size(
    runner: LastSpace, part_id: str, across: float, around: float
) -> None:
    """慢跑鞋的零件攤平後的尺寸：外形上最遠的兩點、外形一圈的長度（公釐）。

    預期的數字不是這支程式算的：用技術驗證三的做法走幾千輪、走到完全不動量出來的。前三片細長，
    舊的停止條件在它們身上差到 0.14 公釐。
    """
    piece = part_piece(runner, part_id)
    assert piece.converged
    assert piece.moved <= SETTLED
    apart = np.linalg.norm(piece.outline[:, None] - piece.outline[None], axis=2)
    assert apart.max() == pytest.approx(across, abs=0.003)
    step = np.linalg.norm(np.roll(piece.outline, -1, axis=0) - piece.outline, axis=1)
    assert step.sum() == pytest.approx(around, abs=0.03)  # 每個點各自捨入，一圈幾百段累積起來


def test_piece_that_does_not_settle_is_rejected(runner: LastSpace, monkeypatch: pytest.MonkeyPatch) -> None:
    """沒走完的攤平看起來和走完的一樣，差多少沒有人知道，所以不出這一片，並說是哪一片。"""
    monkeypatch.setattr(patterns_module, 'flatten', functools.partial(flatten, max_iterations=6))
    with pytest.raises(CodedError, match='6 輪') as error:
        part_piece(runner, 'part_collar')
    assert (error.value.code, error.value.at) == ('pattern-unsettled', 'parts.part_collar')


def test_flattening_errors_name_the_piece(paper_last: LastCharts) -> None:
    """一個零件畫成不相連的兩塊：攤平的模組說「網格分成兩片」，要補上是哪一個零件。"""
    apart = shapely.MultiPolygon([shapely.box(12, 12, 18, 18), shapely.box(25, 12, 30, 18)])
    with pytest.raises(CodedError, match='不相連的 2 片') as error:
        _piece(paper_last, 'twins', lateral=apart)
    assert (error.value.code, error.value.at) == ('flatten-not-one-piece', 'parts.twins')


# ── 地圖上的點與線換到紙版上 ──────────────────────────────────────────────────


def test_chart_points_land_where_the_paper_unfolds(paper_last: LastCharts) -> None:
    """外側伸出 30、內側伸出 10 的一片：地圖上離中線多遠，紙版上就離中線多遠，兩側各在一邊。"""
    piece = _piece(paper_last, lateral=shapely.box(0, 12, 30, 28), medial=shapely.box(0, 12, 10, 28))
    (line,) = piece.center_lines
    center = line[0, 0]
    places = np.array([[0.0, 15.0], [4.0, 15.0], [9.0, 25.0]])
    lateral, medial = (piece.flat.from_chart(side, places) for side in ('lateral', 'medial'))
    assert lateral[0] == pytest.approx(medial[0], abs=1e-6)  # 中線上的點從哪一張地圖換過來都一樣
    assert np.abs(lateral[:, 0] - center) == pytest.approx([0, 4, 9], abs=2e-3)
    assert np.abs(medial[:, 0] - center) == pytest.approx([0, 4, 9], abs=2e-3)
    assert ((lateral[1:, 0] - center) * (medial[1:, 0] - center) < 0).all()
    assert lateral[:, 1] == pytest.approx(medial[:, 1], abs=1e-6)


@pytest.mark.parametrize('part_id', ['part_vamp', 'part_quarterl', 'part_eyestay', 'part_mudm'])
def test_edges_of_the_design_make_up_the_outline(runner: LastSpace, part_id: str) -> None:
    """每一條邊界線換到紙版上都壓在外形（或挖空）上，合起來剛好蓋滿：外形的每一段都說得出是哪一條線。

    容許 0.02 公釐：外形在相鄰兩個頂點之間是直的，加密過的線貼著彎的走。
    """
    piece = part_piece(runner, part_id)
    rings = [shapely.LinearRing(ring) for ring in (piece.outline, *piece.holes)]
    part = runner.shoe['parts'][part_id]
    placed = []
    for loop in (part['boundary'], *part.get('holes', [])):
        for segment in loop:
            on = runner.shoe['edges'][segment['edge']]['on']
            sides = constants().line_charts.get(on, (on,))  # 中線兩側各有一張地圖，用這一片在的那一張
            chart = next(side for side in sides if side in piece.flat.charts)
            path = refine(runner.on_map(segment['edge'], chart))
            line = shapely.LineString(piece.flat.from_chart(chart, path))
            assert (
                line.hausdorff_distance(shapely.intersection(line, shapely.union_all(rings).buffer(0.02)))
                < 1e-9
            )
            placed.append(line.buffer(0.02))
    covered = shapely.union_all(placed)
    for ring in rings:
        assert covered.covers(ring)


def test_chart_points_off_the_piece_are_rejected(paper_last: LastCharts) -> None:
    piece = _piece(paper_last, lateral=shapely.box(12, 12, 38, 28))
    with pytest.raises(OutsideChartError, match='2 公釐') as error:
        piece.flat.from_chart('lateral', np.array([[20.0, 20.0], [40.0, 20.0]]))
    assert error.value.indices.tolist() == [1]
    with pytest.raises(CodedError) as unknown:
        piece.flat.from_chart('medial', np.array([[20.0, 20.0]]))
    assert unknown.value.code == 'chart-unknown'


# ── DXF ───────────────────────────────────────────────────────────────────────


@pytest.fixture(scope='module')
def two_pieces(paper_last: LastCharts) -> list[Piece]:
    window = shapely.box(30, 12, 80, 28).difference(shapely.box(55, 15, 65, 25))
    assert isinstance(window, shapely.Polygon)
    return [
        _piece(paper_last, 'WINDOW', lateral=window),
        _piece(paper_last, 'FRONT', lateral=shapely.box(0, 12, 30, 28), medial=shapely.box(0, 12, 10, 28)),
    ]


def _rings(layout: Any, layer: str) -> list[tuple[Floats, bool]]:
    found = []
    for entity in layout:
        if entity.dxf.layer != layer:
            continue
        if entity.dxftype() == 'LWPOLYLINE':
            found.append((np.array(entity.get_points('xy')), bool(entity.closed)))
        elif entity.dxftype() == 'POLYLINE':
            found.append((np.array([tuple(point)[:2] for point in entity.points()]), bool(entity.is_closed)))
    return found


@pytest.mark.parametrize('version', VERSIONS)
def test_dxf_reads_back_the_same_shapes(two_pieces: list[Piece], version: Version) -> None:
    data = write_dxf(two_pieces, version, names={'parts.FRONT': '鞋頭片'}, notes=['DEMO ONLY', 'NET PATTERN'])
    encoding = 'utf-8' if version == 'R2010' else 'cp1252'
    doc = read(io.StringIO(data.decode(encoding)))
    assert doc.acad_release == version
    assert doc.audit().errors == []
    assert set(LAYERS) <= {layer.dxf.name for layer in doc.layers}
    if version == 'R2010':
        assert (doc.header['$INSUNITS'], doc.header['$MEASUREMENT']) == (4, 1)  # 公釐、公制

    sheet = doc.modelspace()
    ((square, closed),) = _rings(sheet, 'CALIBRATION')
    assert closed
    assert np.ptp(square, axis=0).tolist() == [CALIBRATION, CALIBRATION]
    assert [text.dxf.text for text in sheet.query('TEXT[layer=="NOTE"]')] == ['DEMO ONLY', 'NET PATTERN']

    placed = {insert.dxf.name: insert for insert in sheet.query('INSERT')}
    assert list(placed) == ['WINDOW', 'FRONT']
    right = CALIBRATION
    for piece in two_pieces:
        block = doc.blocks.get(piece.name)
        rings = _rings(block, 'CUT')
        assert all(is_closed for _, is_closed in rings)
        for (found, _), expected in zip(rings, (piece.outline, *piece.holes), strict=True):
            assert np.abs(found - expected).max() < 1e-9
        marks = _rings(block, 'CENTER')
        assert [is_closed for _, is_closed in marks] == [False] * len(piece.center_lines)
        assert [text.dxf.text for text in block.query('TEXT[layer=="LABEL"]')] == [piece.name]
        # 片與片不重疊，也不比例放大
        insert = placed[piece.name]
        assert insert.dxf.insert.x >= right
        assert (insert.dxf.get('xscale', 1), insert.dxf.get('yscale', 1)) == (1, 1)
        right = insert.dxf.insert.x + float(piece.outline[:, 0].max())
    (chinese,) = doc.blocks.get('FRONT').query('TEXT[layer=="LABEL_ZH"]')
    assert decode_dxf_unicode(chinese.dxf.text) == '鞋頭片'


@pytest.mark.parametrize('version', VERSIONS)
def test_dxf_piece_labels_do_not_overlap(two_pieces: list[Piece], version: Version) -> None:
    """片名與中文名稱各佔一行，都在外形的下面：疊在一起的話兩行都看不清楚。"""
    data = write_dxf(two_pieces, version, names={piece.source: '鞋頭片' for piece in two_pieces})
    doc = read(io.StringIO(data.decode('utf-8' if version == 'R2010' else 'cp1252')))
    for piece in two_pieces:
        block = doc.blocks.get(piece.name)
        (name,) = block.query('TEXT[layer=="LABEL"]')
        (chinese,) = block.query('TEXT[layer=="LABEL_ZH"]')
        # 位置是基線，字從基線往上長；多留半個字高，給往下伸的筆畫與比英數高的中文字
        assert name.dxf.insert.y + 1.5 * name.dxf.height <= piece.outline[:, 1].min()
        assert chinese.dxf.insert.y + 1.5 * chinese.dxf.height <= name.dxf.insert.y
        assert chinese.dxf.insert.x == name.dxf.insert.x


def test_same_name_twice_is_rejected(two_pieces: list[Piece]) -> None:
    """圖塊的名稱重複時，後面那一片會蓋掉前面那一片，少一片也不會有人發現。"""
    with pytest.raises(CodedError, match='FRONT') as error:
        write_dxf([*two_pieces, two_pieces[1]], 'R12')
    assert error.value.code == 'pack-name-repeated'


WRITE = """
import hashlib, sys
from pathlib import Path
from shoemaker.last.charts import load
from shoemaker.pack.dxf import VERSIONS, write_dxf
from shoemaker.pack.patterns import pieces
from shoemaker.shoe.space import LastSpace
inner = {code: {'thickness': 1} for code in ('IN-002', 'UR-001', 'UR-003')}
space = LastSpace(load(Path(sys.argv[1])), {'points': {}, 'edges': {}, 'parts': {}, 'inner': inner})
made = pieces(space)
for version in VERSIONS:
    print(hashlib.sha256(write_dxf(made, version)).hexdigest())
"""


def test_dxf_is_the_same_bytes_in_another_process() -> None:
    """同樣的輸入在不同的程序、不同的雜湊種子下寫出逐位元組相同的檔。"""
    last = repo_root() / 'data' / 'lasts' / 'demo-c'
    found = set()
    for seed in ('0', '1', '12345'):
        done = subprocess.run(
            [sys.executable, '-c', WRITE, str(last)],
            capture_output=True,
            text=True,
            check=True,
            env={**os.environ, 'PYTHONHASHSEED': seed},
        )
        assert len(done.stdout.split()) == len(VERSIONS)
        found.add(done.stdout)
    assert len(found) == 1


def test_curved_pieces_report_their_distortion() -> None:
    """真的楦面攤平一定有誤差：報告要有數字，而且攤平的面積和外形對得上。"""
    last = load(repo_root() / 'data' / 'lasts' / 'demo-c')
    inner = {code: {'thickness': 1} for code in ('IN-002', 'UR-001', 'UR-003')}
    for piece in pieces(LastSpace(last, {**EMPTY, 'inner': inner})):
        assert piece.distortion.flipped == 0
        assert 0 < piece.distortion.edge_strain_max < 0.35
        assert shapely.Polygon(piece.outline).area == pytest.approx(piece.flat_area, rel=1e-4)
        assert len(piece.center_lines) == (0 if piece.code == 'IN-002' else 1)
        for ring in (piece.outline, *piece.holes):
            assert np.linalg.norm(np.roll(ring, -1, axis=0) - ring, axis=1).min() >= SHORTEST
