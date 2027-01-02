"""零件疊起來、長出厚度。

在「紙盒鞋楦」（``conftest.paper_last``）上測：x 在 10 到 40 的那一塊（上下都到底）是平的，
放在裡面的零件體積就是面積乘厚度，疊在上面的高度也都手算得出來。
"""

import itertools
from collections.abc import Mapping
from typing import Any

import numpy as np
import pytest
import shapely

from shoemaker.assemble import sheet as sheet_module
from shoemaker.assemble.sheet import EDGE, INSIDE, OUTSIDE, Solid, cut_sheet, thicken
from shoemaker.assemble.stack import GAP, RAMP, Assembly, part_thickness
from shoemaker.errors import CodedError
from shoemaker.last.charts import LastCharts, load
from shoemaker.mesh import Floats, boundary_loops, closed_problems
from shoemaker.paths import repo_root
from shoemaker.shoe.regions import Region
from shoemaker.shoe.space import LastSpace

type Box = tuple[float, float, float, float]

EMPTY: dict[str, Any] = {'points': {}, 'edges': {}, 'parts': {}}


def _stack(last: LastCharts, *layers: tuple[str, Box, float], **more: Mapping[str, Any]) -> Assembly:
    """幾片長方形由下往上疊：（哪一張地圖，x0、y0、x1、y1，厚度）。零件叫 part_1、part_2……"""
    shoe: dict[str, Any] = {'points': {}, 'edges': {}, 'parts': {}}
    thickness = {}
    for number, (chart, (x0, y0, x1, y1), thick) in enumerate(layers, start=1):
        names = [f'p_{number}{corner}' for corner in 'abcd']
        corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        shoe['points'] |= {name: {'on': chart, 'at': at} for name, at in zip(names, corners, strict=True)}
        loop = []
        for start, end in zip(names, [*names[1:], names[0]], strict=True):
            edge_id = f'e_{start}'
            shoe['edges'][edge_id] = {'on': chart, 'from': start, 'to': end, 'h1': [0, 0], 'h2': [0, 0]}
            loop.append({'edge': edge_id, 'dir': 1})
        part_id = f'part_{number}'
        shoe['parts'][part_id] = {'layer': number, 'boundary': loop, **more.get(part_id, {})}
        thickness[part_id] = thick
    return Assembly(LastSpace(last, shoe), thickness)


def _across_front(
    shoe: dict[str, Any], part_id: str, layer: int, reach: float, low: float, high: float, **more: Any
) -> None:
    """加一片跨過前中線的菱形：中線上從比例 low 到 high，兩側的尖端在離中線 reach、高 20 的地方。"""
    names = {corner: f'p_{part_id}_{corner}' for corner in ('high', 'lateral', 'low', 'medial')}
    shoe['points'] |= {
        names['high']: {'on': 'front-center', 't': high},
        names['lateral']: {'on': 'lateral', 'at': (reach, 20)},
        names['low']: {'on': 'front-center', 't': low},
        names['medial']: {'on': 'medial', 'at': (reach, 20)},
    }
    loop = []
    around = ('high', 'lateral', 'low', 'medial', 'high')
    for start, end in itertools.pairwise(around):
        side = 'lateral' if 'lateral' in (start, end) else 'medial'
        edge_id = f'e_{part_id}_{start}'
        ends = {'from': names[start], 'to': names[end]}
        shoe['edges'][edge_id] = {'on': side, **ends, 'h1': [0, 0], 'h2': [0, 0]}
        loop.append({'edge': edge_id, 'dir': 1})
    shoe['parts'][part_id] = {'layer': layer, 'boundary': loop, **more}


def _heights(assembly: Assembly, part_id: str, *places: tuple[float, float]) -> list[float]:
    return list(assembly.under(part_id, 'lateral', np.array(places, dtype=np.float64)))


def _is_sound(solid: Solid) -> bool:
    return closed_problems(solid.triangles) == [] and solid.volume() > 0


# ── 一片 ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize('chart', ['lateral', 'medial'])
def test_flat_part_has_exact_volume(paper_last: LastCharts, chart: str) -> None:
    """內側的地圖是鏡射的：體積要是正的（三角形朝外），不是剛好反過來。"""
    solid = _stack(paper_last, (chart, (12, 12, 38, 28), 1.5)).part('part_1')
    assert _is_sound(solid)
    assert solid.volume() == pytest.approx(26 * 16 * 1.5)
    assert solid.outer_area() == pytest.approx(26 * 16)
    assert set(solid.faces) == {OUTSIDE, INSIDE, EDGE}
    # 朝外的面在楦面外面 1.5，貼底的面就在楦面上（平面的方程式：0.6x ∓ 0.8z = 0）
    side = 1 if chart == 'lateral' else -1
    away = solid.points @ [-0.6, 0, 0.8 * side]
    assert away == pytest.approx(np.repeat([1.5, 0.0], len(solid.points) // 2), abs=1e-9)


@pytest.mark.parametrize('chart', ['lateral', 'medial'])
@pytest.mark.parametrize('box', [(12, 0, 38, 10), (12, 30, 38, 40), (12, 0, 38, 40)])
def test_part_reaching_the_feather_line_or_the_top_has_exact_volume(
    paper_last: LastCharts, chart: str, box: Box
) -> None:
    """碰到楦底線（y = 0）或統口（y = 40）的零件，邊上的厚度和中間一樣，也不伸到楦底下面。"""
    x0, y0, x1, y1 = box
    solid = _stack(paper_last, (chart, box, 1.5)).part('part_1')
    assert _is_sound(solid)
    assert solid.volume() == pytest.approx((x1 - x0) * (y1 - y0) * 1.5)
    assert solid.points[:, 1].min() == pytest.approx(y0, abs=1e-9)
    assert solid.points[:, 1].max() == pytest.approx(y1, abs=1e-9)


def test_part_over_the_fold_and_the_center_line_is_one_piece(paper_last: LastCharts) -> None:
    """跨過前中線的範圍，兩張地圖的三角形在中線上接成一片：只有一圈外圍，面積是兩邊加起來。"""
    space = LastSpace(paper_last, EMPTY)
    regions: dict[str, Region] = {
        'lateral': shapely.Polygon([(0, 5), (60, 20), (0, 35)]),
        'medial': shapely.Polygon([(0, 5), (30, 20), (0, 35)]),
    }
    sheet = cut_sheet(space, regions, 'parts.part_x')
    assert sheet.area() == pytest.approx(60 * 30 / 2 + 30 * 30 / 2)
    assert len(boundary_loops(sheet.triangles)) == 1
    solid = thicken(sheet, np.zeros(len(sheet.points)), np.ones(len(sheet.points)), 'parts.part_x')
    assert _is_sound(solid)


def test_hole_goes_all_the_way_through(paper_last: LastCharts) -> None:
    space = LastSpace(paper_last, EMPTY)
    ring = shapely.box(12, 12, 38, 28).difference(shapely.box(20, 15, 30, 25))
    assert isinstance(ring, shapely.Polygon)
    sheet = cut_sheet(space, {'lateral': ring}, 'x')
    flat = np.zeros(len(sheet.points))
    solid = thicken(sheet, flat, flat + 2, 'x')
    assert len(boundary_loops(sheet.triangles)) == 2
    assert _is_sound(solid)
    assert solid.volume() == pytest.approx((26 * 16 - 100) * 2)


@pytest.mark.parametrize('name', ['demo-a', 'demo-b', 'demo-c'])
def test_sheets_on_curved_lasts_are_whole(name: str) -> None:
    """真的鞋楦上：跨過前中線、又沿著別的形狀切開的一片，接得起來、封得住，內縮之後面積變小。"""
    last = load(repo_root() / 'data' / 'lasts' / name)
    space = LastSpace(last, EMPTY)
    regions: dict[str, shapely.Polygon] = {}
    for chart in ('lateral', 'medial'):
        outline = shapely.Polygon(last.charts[chart].uv[boundary_loops(last.charts[chart].triangles)[0]])
        middle = shapely.Point(space.line_piece('front-center', 0.5, 0.5, chart)[0])
        around = middle.buffer(40).intersection(outline)
        assert isinstance(around, shapely.Polygon)
        regions[chart] = around
    # 只有外側底下有一片：中線上多切的那幾刀，內側沒有
    under = regions['lateral'].intersection(shapely.Point(regions['lateral'].exterior.coords[0]).buffer(33))
    assert isinstance(under, shapely.Polygon)
    sheet = cut_sheet(space, regions, 'x', along={'lateral': [under]}, rounds=1)
    assert len(boundary_loops(sheet.triangles)) == 1
    flat = np.zeros(len(sheet.points))
    assert _is_sound(thicken(sheet, flat, flat + 1.2, 'x'))


# ── 疊起來 ────────────────────────────────────────────────────────────────────


def test_upper_part_sits_on_the_lower_one(paper_last: LastCharts) -> None:
    assembly = _stack(paper_last, ('lateral', (12, 12, 38, 28), 1.5), ('lateral', (20, 15, 30, 25), 0.5))
    assert assembly.beneath('part_2', 'lateral') == ['part_1']
    assert _heights(assembly, 'part_1', (25, 20)) == [0]
    assert _heights(assembly, 'part_2', (25, 20), (12, 12)) == pytest.approx([1.5 + GAP] * 2)
    top = assembly.top_height('part_2', 'lateral', np.array([[25.0, 20.0]]))
    assert top[0] == pytest.approx(1.5 + GAP + 0.5)
    solid = assembly.part('part_2')
    assert _is_sound(solid)
    assert solid.volume() == pytest.approx(10 * 10 * 0.5)


@pytest.mark.parametrize('chart', ['lateral', 'medial'])
def test_ramp_comes_down_outside_the_edge(paper_last: LastCharts, chart: str) -> None:
    """底下那片的邊在 x = 24（不在鞋楦的頂點上）：裡面與邊上是全高，往外 RAMP 之內平滑降到零（中間剛好一半）。"""
    assembly = _stack(paper_last, (chart, (12, 12, 24, 28), 2.0), (chart, (12, 12, 38, 28), 1.0))
    full = 2.0 + GAP
    places = [(23.9, 20), (24, 20), (24 + RAMP / 2, 20), (24 + RAMP, 20), (30, 20)]
    found = assembly.under('part_2', chart, np.array(places, dtype=np.float64))
    assert found == pytest.approx([full, full, full / 2, 0, 0], abs=1e-9)
    # 三角形沿著底下的邊切開；斜坡中間也有頂點，不然從全高一路直直降到鞋楦的下一個頂點（x = 25、40）
    sheet = assembly.sheet('part_2')
    x = sheet.places[chart].uv[:, 0]
    assert np.isclose(x, 24).sum() >= 2
    assert ((x > 24.1) & (x < 24 + RAMP / 2 + 0.1)).sum() >= 2
    solid = assembly.part('part_2')
    assert _is_sound(solid)
    # 材料到哪裡都是一樣厚。斜坡上量的是沿著法線的厚度，所以體積還是面積乘厚度
    assert solid.volume() == pytest.approx(26 * 16 * 1.0)


@pytest.mark.parametrize('chart', ['lateral', 'medial'])
def test_closing_along_the_center_is_not_an_edge(paper_last: LastCharts, chart: str) -> None:
    """跨過前中線的泡棉片：沿著中線補上的那一段不是邊，泡棉在中線上是最厚的，不會凹下去。

    疊在它上面的片因此也在同一個高度；中線兩側都要這樣。
    """
    foam = {'padding': {'thickness': 4, 'reach': 5, 'density': 0.05}}
    shoe: dict[str, Any] = {'points': {}, 'edges': {}, 'parts': {}}
    _across_front(shoe, 'part_low', 1, 38, 0, 1, **foam)
    _across_front(shoe, 'part_top', 2, 20, 0.6, 0.7)
    assembly = Assembly(LastSpace(paper_last, shoe), {'part_low': 1.0, 'part_top': 1.0})
    near_center = np.array([[0.0, 20.0], [0.5, 20.0], [2.0, 20.0]])
    assert assembly.padding('part_low', chart, near_center) == pytest.approx([4, 4, 4])
    assert assembly.under('part_top', chart, near_center) == pytest.approx([5 + GAP] * 3)


def test_highest_of_the_parts_below_counts(paper_last: LastCharts) -> None:
    """兩片並排、第三片跨過它們：各自的高度，不是加起來；疊在一起的才會累加。"""
    assembly = _stack(
        paper_last,
        ('lateral', (12, 12, 24, 28), 1.0),
        ('lateral', (18, 12, 30, 28), 0.5),
        ('lateral', (12, 12, 38, 28), 0.7),
    )
    assert _heights(assembly, 'part_3', (14, 20), (21, 20), (28, 20), (36, 20)) == pytest.approx(
        [1.0 + GAP, 1.0 + GAP + 0.5 + GAP, 0.5 + GAP, 0]
    )


def test_padding_rises_from_the_edge(paper_last: LastCharts) -> None:
    """泡棉：邊上是零，往裡 reach 之後是最厚的，中間是四分之一圓。"""
    foam = {'padding': {'thickness': 4, 'reach': 5, 'density': 0.05}}
    assembly = _stack(paper_last, ('lateral', (12, 12, 38, 28), 1.0), part_1=foam)
    places = np.array([[12.0, 20.0], [14.0, 20.0], [17.0, 20.0], [25.0, 20.0]])
    assert assembly.padding('part_1', 'lateral', places) == pytest.approx([0, 4 * 0.8, 4, 4])
    assert assembly.top_height('part_1', 'lateral', places) == pytest.approx([1, 4.2, 5, 5])
    solid = assembly.part('part_1')
    assert _is_sound(solid)
    assert 26 * 16 * 1.0 < solid.volume() < 26 * 16 * 5.0


def test_center_line_takes_the_higher_side(paper_last: LastCharts) -> None:
    """底下那片只在外側、停在中線上。上面跨過中線的那片，中線上的頂點要照外側的高度墊起來。"""
    space = LastSpace(paper_last, EMPTY)
    band: dict[str, Region] = {side: shapely.box(0, 12, 20, 28) for side in ('lateral', 'medial')}
    sheet = cut_sheet(space, band, 'x', along={'lateral': [shapely.box(0, 15, 9, 25)]})

    def height(chart: str, uv: Floats) -> Floats:
        return np.full(len(uv), 3.0 if chart == 'lateral' else 1.0)

    found = sheet.evaluate(height)
    on_center = np.isclose(sheet.points[:, 0], 0)
    assert on_center.sum() >= 4
    assert (found[on_center] == 3).all()
    assert (found[sheet.points[:, 2] < -1e-9] == 1).all()


# ── 弄壞就被擋下 ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ('low', 'high', 'message'),
    [
        (5, 35, '有一條裂縫'),  # 縫的兩頭停在鞋楦的頂點（高 10 與 30），整條在零件裡面
        (12, 28, '接不起來'),  # 中間沒有鞋楦的頂點：縫一路裂到零件的外圍
    ],
)
def test_center_points_missing_on_one_side_are_caught(
    paper_last: LastCharts, monkeypatch: pytest.MonkeyPatch, low: float, high: float, message: str
) -> None:
    """外側在中線上多切了幾刀、內側沒有：不補齊的話網格會裂開，要擋下來，不是靜靜地留著縫。"""
    space = LastSpace(paper_last, EMPTY)
    band: dict[str, Region] = {side: shapely.box(0, low, 20, high) for side in ('lateral', 'medial')}
    along = {'lateral': [shapely.box(0, 15, 9, 25)]}
    assert len(boundary_loops(cut_sheet(space, band, 'x', along=along).triangles)) == 1
    monkeypatch.setattr(sheet_module, '_share_center_points', lambda _space, flats: dict(flats))
    with pytest.raises(CodedError, match=message) as error:
        cut_sheet(space, band, 'x', along=along)
    assert error.value.code == 'sheet-broken'


def test_region_off_the_chart_is_rejected(paper_last: LastCharts) -> None:
    """超出楦底線的那一塊不能悄悄切掉：說出少了多少、是哪一片。"""
    assembly = _stack(paper_last, ('lateral', (12, -3, 38, 28), 1.0))
    with pytest.raises(CodedError, match='78') as error:  # 26 × 3
        assembly.part('part_1')
    assert (error.value.code, error.value.at) == ('sheet-off-chart', 'parts.part_1')


@pytest.mark.parametrize('chart', ['lateral', 'medial'])
@pytest.mark.parametrize(('deep', 'wide'), [(0.5, 0.4), (0.2, 1.0), (0.01, 20.0), (0.002, 0.5)])
def test_small_bump_off_the_chart_is_rejected(
    paper_last: LastCharts, chart: str, deep: float, wide: float
) -> None:
    """往楦底線外面凸一小塊：面積再小，外形就是少了那一塊，不能悄悄切掉。"""
    bump = shapely.box(12, 0, 88, 28).union(shapely.box(40, -deep, 40 + wide, 1))
    assert isinstance(bump, shapely.Polygon)
    with pytest.raises(CodedError, match=f'{deep:g} 公釐') as error:
        cut_sheet(LastSpace(paper_last, EMPTY), {chart: bump}, 'parts.part_x')
    assert (error.value.code, error.value.at) == ('sheet-off-chart', 'parts.part_x')


def test_rounding_off_the_chart_is_allowed(paper_last: LastCharts) -> None:
    """設計檔的座標存到千分之一公釐，捨入造成的那一點點超出不算錯。"""
    region = shapely.box(12, -0.0009, 38, 28)
    sheet = cut_sheet(LastSpace(paper_last, EMPTY), {'lateral': region}, 'x')
    assert sheet.area() == pytest.approx(26 * 28)


def test_area_lost_while_splitting_is_caught(paper_last: LastCharts, monkeypatch: pytest.MonkeyPatch) -> None:
    """沿著別的零件的邊切開，只是切開，面積不會變。少了一塊（這裡把「太小就丟掉」的門檻調大）要擋下來。"""
    space = LastSpace(paper_last, EMPTY)
    region: dict[str, Region] = {'lateral': shapely.box(12, 12, 38, 28)}
    along = {'lateral': [shapely.box(12, 12, 14, 28)]}  # 切出來 2 × 16
    assert cut_sheet(space, region, 'x', along=along).area() == pytest.approx(26 * 16)
    monkeypatch.setattr(sheet_module, 'SPLIT_DUST', 33.0)
    with pytest.raises(CodedError, match='32') as error:
        cut_sheet(space, region, 'parts.part_x', along=along)
    assert (error.value.code, error.value.at) == ('sheet-split', 'parts.part_x')


def test_pieces_touching_at_one_corner_are_rejected(paper_last: LastCharts) -> None:
    corner = shapely.MultiPolygon([shapely.box(12, 12, 20, 20), shapely.box(20, 20, 28, 28)])
    with pytest.raises(CodedError) as error:
        cut_sheet(LastSpace(paper_last, EMPTY), {'lateral': corner}, 'parts.part_x')
    assert (error.value.code, error.value.at) == ('sheet-broken', 'parts.part_x')


@pytest.mark.parametrize('thick', [0.0, -1.0, float('nan')])
def test_thickness_must_be_positive(paper_last: LastCharts, thick: float) -> None:
    with pytest.raises(CodedError) as error:
        _stack(paper_last, ('lateral', (12, 12, 38, 28), thick)).part('part_1')
    assert (error.value.code, error.value.at) == ('sheet-thickness', 'parts.part_1')


def test_every_part_needs_a_thickness(paper_last: LastCharts) -> None:
    space = _stack(paper_last, ('lateral', (12, 12, 38, 28), 1.0)).space
    with pytest.raises(CodedError) as error:
        Assembly(space, {})
    assert (error.value.code, error.value.at) == ('part-thickness-missing', 'parts.part_1')


def test_thickness_comes_from_the_colorway() -> None:
    shoe: dict[str, Any] = {
        'parts': {'part_a': {}, 'part_b': {}},
        'materials': {'m_thin': {'thickness': 0.5}, 'm_thick': {'thickness': 2}, 'm_unknown': {}},
        'colorways': {
            'cw_a': {'assign': {'part_a': {'material': 'm_thin'}, 'part_b': {'material': 'm_thick'}}},
            'cw_b': {'assign': {'part_a': {'material': 'm_thick'}, 'part_b': {'material': 'm_unknown'}}},
            'cw_c': {'assign': {'part_b': {'material': 'm_thin'}}},
        },
    }
    assert part_thickness(shoe, 'cw_a') == {'part_a': 0.5, 'part_b': 2.0}
    for colorway, code, at in (
        ('cw_b', 'part-thickness-missing', 'parts.part_b'),  # 材料沒有寫厚度
        ('cw_c', 'part-thickness-missing', 'parts.part_a'),  # 沒有指定材料
        ('cw_z', 'colorway-missing', 'colorways.cw_z'),
    ):
        with pytest.raises(CodedError) as error:
            part_thickness(shoe, colorway)
        assert (error.value.code, error.value.at) == (code, at)
