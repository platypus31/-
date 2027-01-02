"""拆解圖：投影、外輪廓、誰先畫誰後畫、編號放在哪、編號和零件表對不對得上。"""

import csv
import io
import itertools
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import shapely

from shoemaker.cli import main
from shoemaker.mesh import Floats, Ints
from shoemaker.pack import build
from shoemaker.pack.bom import HEADINGS, KINDS, Row
from shoemaker.pack.exploded import (
    AZIMUTH,
    BUBBLE,
    ELEVATION,
    FIGURE,
    PAPER,
    SIDES,
    SPREAD,
    Shown,
    callouts,
    lay_out,
    silhouette,
    view,
    write_exploded,
)
from shoemaker.paths import repo_root

RUNNER = repo_root() / 'data' / 'examples' / 'runner.shoe.json'
NEAR = 2e-3
"""紙上的座標捨入到 0.001 公釐，比的時候讓開這麼多。"""

# ── 編號 ──────────────────────────────────────────────────────────────


def _row(source: str, label: str | None = None, code: str | None = None, piece: str | None = None) -> Row:
    return Row(kind='part', label=label, source=source, code=code, name=source, piece=piece)


def test_the_label_is_the_callout() -> None:
    rows = [_row('parts.a', '1', 'UP-001', '1-UP-001-A'), _row('parts.b', '2', 'UP-001', '2-UP-001-B')]
    assert callouts(rows) == {'parts.a': '1', 'parts.b': '2'}


def test_without_a_label_the_catalog_code_is_the_callout() -> None:
    rows = [_row('parts.a', '1', 'UP-001'), _row('inner.x', None, 'UR-003'), _row('sole.y', None, 'OS-001')]
    assert callouts(rows) == {'parts.a': '1', 'inner.x': 'UR-003', 'sole.y': 'OS-001'}


def test_a_repeated_label_is_not_used() -> None:
    """兩個零件標號相同：圖上的編號要在零件表裡只對到一列，所以兩個都改用下一種。"""
    rows = [
        _row('parts.a', '7', 'UP-001', '7-UP-001-A'),
        _row('parts.b', '7', 'UP-002', '7-UP-002-B'),
        _row('parts.c', '8', 'UP-002', '8-UP-002-C'),
    ]
    assert callouts(rows) == {'parts.a': 'UP-001', 'parts.b': '7-UP-002-B', 'parts.c': '8'}


def test_a_callout_is_never_shared() -> None:
    rows = [
        _row('parts.a', 'X', 'UP-001'),
        _row('parts.b', None, 'X'),  # 目錄編號剛好和別人的標號一樣
        _row('parts.c', None, None, None),  # 什麼都沒有
        _row('parts.d', '', 'UP-004', 'P'),  # 標號是空的
    ]
    found = callouts(rows)
    assert found == {'parts.a': 'X', 'parts.b': 'parts.b', 'parts.c': 'parts.c', 'parts.d': 'UP-004'}
    assert len(set(found.values())) == len(rows)


# ── 看的方向 ──────────────────────────────────────────────────────────


@pytest.mark.parametrize(('foot', 'side'), list(itertools.product(('right', 'left'), SIDES)))
def test_view_is_three_unit_vectors_at_right_angles(foot: str, side: str) -> None:
    right, up, toward = view(foot, side)
    frame = np.array([right, up, toward])
    assert np.allclose(frame @ frame.T, np.eye(3), atol=1e-12)
    assert np.allclose(np.cross(right, up), toward, atol=1e-12)  # 紙上逆時針的面朝向眼睛
    assert right[2] == pytest.approx(0)  # 紙上的橫向是水平的
    assert up[2] > 0
    assert toward[2] == pytest.approx(np.sin(np.radians(ELEVATION)))
    assert toward[0] == pytest.approx(np.sin(np.radians(AZIMUTH)) * np.cos(np.radians(ELEVATION)))


def test_the_left_foot_from_outside_is_the_right_foot_from_inside() -> None:
    """兩腳是鏡射的：同一份實體，左腳從外側看和右腳從內側看是同一個方向，畫出來一模一樣。"""
    shown = [
        _shown('a', (0, -40, 0), (90, -20, 30)),
        _shown('b', (20, 10, 5), (60, 30, 50), (0.0, 14.0, 0.0)),
    ]
    for one, other in (('lateral', 'medial'), ('medial', 'lateral')):
        left, right = lay_out(shown, 'left', one), lay_out(shown, 'right', other)
        assert [(mark.callout, mark.at, mark.outline.wkt) for mark in left.marks] == [
            (mark.callout, mark.at, mark.outline.wkt) for mark in right.marks
        ]
    outside, inside = lay_out(shown, 'right', 'lateral'), lay_out(shown, 'right', 'medial')
    assert [mark.callout for mark in outside.marks] != [mark.callout for mark in inside.marks]


def test_the_eye_is_on_the_side_that_is_asked_for() -> None:
    """右腳的外側是 -Y、左腳的是 +Y；從內側看就在另一邊。鞋頭（+X）都偏向眼睛。"""
    assert view('right', 'lateral')[2][1] < 0
    assert view('left', 'lateral')[2][1] > 0
    assert view('right', 'medial')[2][1] > 0
    assert view('left', 'medial')[2][1] < 0
    assert view('right')[2].tolist() == view('right', 'lateral')[2].tolist()
    for foot, side in itertools.product(('right', 'left'), SIDES):
        assert view(foot, side)[2][0] > 0


# ── 外輪廓 ────────────────────────────────────────────────────────────

BOX_FACES = np.array(
    [
        [0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4],
        [1, 2, 6], [1, 6, 5], [2, 3, 7], [2, 7, 6], [3, 0, 4], [3, 4, 7],
    ]
)  # fmt: skip


def _box(low: tuple[float, float, float], high: tuple[float, float, float]) -> tuple[Floats, Ints]:
    """長方體，三角形的正面朝外。"""
    (x0, y0, z0), (x1, y1, z1) = low, high
    points = [[x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0]]
    points += [[x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]]
    return np.array(points, dtype=np.float64), BOX_FACES


def _frame(outer: float, inner: float, height: float) -> tuple[Floats, Ints]:
    """中間挖了方孔的方框（一個連在一起的實體），孔沿著 Z。"""
    corners = np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]], dtype=np.float64)
    points = [[*(corner * size), z] for z in (0.0, height) for size in (outer, inner) for corner in corners]
    faces = []
    for k in range(4):
        n = (k + 1) % 4
        o0, o1, i0, i1 = k, n, 4 + k, 4 + n  # 底面的外圈、內圈
        faces += [[8 + o0, 8 + o1, 8 + i1], [8 + o0, 8 + i1, 8 + i0]]  # 頂面
        faces += [[o0, i1, o1], [o0, i0, i1]]  # 底面
        faces += [[o0, o1, 8 + o1], [o0, 8 + o1, 8 + o0]]  # 外牆
        faces += [[i1, i0, 8 + i0], [i1, 8 + i0, 8 + i1]]  # 孔的牆
    return np.array(points), np.array(faces)


def _seen(points: Floats, foot: str = 'right', side: str = 'lateral') -> Floats:
    right, up, _ = view(foot, side)
    return np.stack([points @ right, points @ up], axis=1)


def _outline(flat: Floats, triangles: Ints) -> Any:
    """``silhouette`` 的結果；測試要看它是哪一種形狀，所以不標型別。"""
    return silhouette(flat, triangles)


def _slow(flat: Floats, triangles: Ints) -> Any:
    """笨方法：把每一個三角形的投影合起來。慢，但一定對。"""
    return shapely.union_all(np.asarray(shapely.polygons(flat[triangles]))).buffer(0)


def test_a_box_seen_straight_on_is_a_rectangle() -> None:
    points, faces = _box((0, 0, 0), (4, 2, 3))
    shape = _outline(points[:, [0, 2]], faces[:, ::-1])  # 從 -Y 看過去：X 往右、Z 往上
    assert shape.geom_type == 'Polygon'
    assert shape.bounds == (0, 0, 4, 3)
    assert shape.area == pytest.approx(12)


def test_a_box_seen_at_an_angle_covers_its_three_faces() -> None:
    """平行投影下，長方體的影子面積是三個面各自面積乘上它朝向眼睛的份量。"""
    points, faces = _box((0, 0, 0), (4, 2, 3))
    toward = view('right')[2]
    shape = _outline(_seen(points), faces)
    assert shape.area == pytest.approx(abs(toward[0]) * 6 + abs(toward[1]) * 12 + abs(toward[2]) * 8)
    assert len(shape.exterior.coords) - 1 == 6


def test_a_hole_through_the_body_stays_a_hole() -> None:
    points, faces = _frame(outer=5, inner=2, height=1)
    shape = _outline(points[:, :2], faces)  # 從正上方沿著孔看
    assert shape.area == pytest.approx(10 * 10 - 4 * 4)
    assert len(shape.interiors) == 1
    # 斜著看，孔被牆擋掉一部分，但算出來的和笨方法一樣
    for side in SIDES:
        flat = _seen(points, side=side)
        assert silhouette(flat, faces).symmetric_difference(_slow(flat, faces)).area == pytest.approx(
            0, abs=1e-9
        )


def test_only_faces_toward_the_eye_are_used() -> None:
    """沒有封閉的一片面：正面朝向眼睛時畫得出來，背向時沒有。封閉的實體兩半蓋住的範圍相同，所以只看一半。"""
    flat = np.array([[0.0, 0.0], [4.0, 0.0], [0.0, 3.0]])
    toward, away = np.array([[0, 1, 2]]), np.array([[0, 2, 1]])
    assert silhouette(flat, toward).area == pytest.approx(6)
    assert silhouette(flat, away).is_empty
    points, faces = _box((0, 0, 0), (4, 2, 3))
    for side in SIDES:
        seen = _seen(points, side=side)
        assert silhouette(seen, faces).equals(
            _outline(seen, faces[:, ::-1])
        )  # 裡外翻過來的封閉實體，輪廓相同


def test_separate_lumps_of_one_body_are_separate_shapes() -> None:
    one, faces = _box((0, 0, 0), (1, 1, 1))
    other, _ = _box((10, 0, 0), (11, 1, 1))
    shape = _outline(_seen(np.vstack([one, other])), np.vstack([faces, faces + 8]))
    assert shape.geom_type == 'MultiPolygon'
    assert len(shape.geoms) == 2
    assert shape.geoms[0].area == pytest.approx(shape.geoms[1].area)


def test_slivers_and_nothing_at_all_do_not_break_it() -> None:
    points, faces = _box((0, 0, 0), (1, 1, 1))
    flat = _seen(points)
    with_sliver = np.vstack([faces, [[0, 6, 6], [0, 0, 0]]])  # 面積是零的三角形（issue #38 那一類）
    assert silhouette(flat, with_sliver).equals(silhouette(flat, faces))
    assert silhouette(flat, np.empty((0, 3), dtype=np.int64)).is_empty
    assert silhouette(flat, faces[:, ::-1][:0]).is_empty


# ── 排版 ──────────────────────────────────────────────────────────────


def _shown(
    name: str, low: tuple[float, float, float], high: tuple[float, float, float], pull: Any = None
) -> Shown:
    points, faces = _box(low, high)
    return Shown(f'parts.{name}', name, name, name, '#336699', points, faces, pull)


def _by_name(shown: list[Shown], foot: str = 'right', side: str = 'lateral') -> dict[str, Any]:
    return {mark.callout: mark for mark in lay_out(shown, foot, side).marks}


def test_the_drawing_fills_its_frame_and_says_its_scale() -> None:
    drawing = lay_out([_shown('a', (0, 0, 0), (300, 100, 100))], 'right')
    left, bottom, right, top = FIGURE
    x0, y0, x1, y1 = drawing.marks[0].outline.bounds
    assert x0 >= left - NEAR
    assert y0 >= bottom - NEAR
    assert x1 <= right + NEAR
    assert y1 <= top + NEAR
    # 寬的那一邊頂到圖框，另一邊置中
    assert (x0, x1) == pytest.approx((left, right), abs=0.05)
    assert (y0 + y1) / 2 == pytest.approx((bottom + top) / 2, abs=0.05)
    wide = np.ptp(_seen(_box((0, 0, 0), (300, 100, 100))[0])[:, 0])
    assert drawing.scale == pytest.approx(wide / (right - left), rel=1e-6)
    assert FIGURE[2] < PAPER[0]
    assert FIGURE[3] < PAPER[1]


def test_what_is_nearer_the_eye_is_drawn_later() -> None:
    near, far = _shown('near', (0, -60, 0), (50, -50, 50)), _shown('far', (0, 50, 0), (50, 60, 50))
    assert [mark.callout for mark in lay_out([near, far], 'right').marks] == ['far', 'near']
    assert [mark.callout for mark in lay_out([far, near], 'right').marks] == ['far', 'near']
    # 換一側看、或換一腳，前後就反過來
    assert [mark.callout for mark in lay_out([near, far], 'right', 'medial').marks] == ['near', 'far']
    assert [mark.callout for mark in lay_out([near, far], 'left').marks] == ['near', 'far']


def test_pulled_apart_by_the_pull_times_the_spread() -> None:
    """蓋子往上搬 14：圖上它和底座的距離多出 14 × ``SPREAD``（實際的公釐），方向是紙上的「上」。"""
    base, low, high = _shown('base', (0, 0, 0), (100, 100, 10)), (0.0, 0.0, 10.0), (100.0, 100.0, 20.0)

    def apart(lid: Shown) -> Floats:
        drawing = lay_out([base, lid], 'right')
        marks = {mark.callout: mark for mark in drawing.marks}
        top, bottom = marks['lid'].outline.centroid, marks['base'].outline.centroid
        return np.array([top.x - bottom.x, top.y - bottom.y]) * drawing.scale

    moved = apart(_shown('lid', low, high, (0.0, 0.0, 14.0))) - apart(_shown('lid', low, high))
    assert moved == pytest.approx([0, 14 * SPREAD * view('right')[1][2]], abs=0.05)


def test_the_number_sits_on_the_part_that_can_be_seen() -> None:
    """後面那一塊有一半被前面的擋住：它的編號要放在露出來的那一半上。"""
    front, back = _shown('front', (0, -10, 0), (50, 0, 50)), _shown('back', (25, 0, 0), (110, 10, 50))
    marks = _by_name([front, back])
    for mark in marks.values():
        assert mark.outline.contains(shapely.Point(mark.at))
        assert not mark.hidden
    assert not marks['front'].outline.contains(shapely.Point(marks['back'].at))
    seen = marks['back'].outline.difference(marks['front'].outline)
    assert seen.boundary.distance(shapely.Point(marks['back'].at)) > BUBBLE


def test_something_completely_covered_is_marked_hidden() -> None:
    big, small = _shown('big', (0, -10, 0), (100, 0, 100)), _shown('small', (40, 10, 40), (50, 20, 50))
    marks = _by_name([big, small])
    assert marks['small'].hidden
    assert not marks['big'].hidden
    assert marks['small'].outline.contains(shapely.Point(marks['small'].at))
    # 從另一側看，它在前面
    assert not _by_name([big, small], side='medial')['small'].hidden


def test_numbers_keep_clear_of_each_other() -> None:
    """一排小方塊疊在一塊大板子前面：每個編號都在自己那一塊上，彼此不重疊。"""
    board = _shown('board', (0, 0, 0), (200, 10, 60))
    tiles = [_shown(f't{k}', (k * 22.0, -5, 20), (k * 22.0 + 20, 0, 40)) for k in range(9)]
    marks = _by_name([board, *tiles])
    spots = np.array([mark.at for mark in marks.values()])
    gaps = np.hypot(*(spots[:, None] - spots[None]).transpose(2, 0, 1))[np.triu_indices(len(spots), 1)]
    assert gaps.min() >= 2 * BUBBLE
    for mark in marks.values():
        assert mark.outline.contains(shapely.Point(mark.at))


def test_the_second_number_moves_away_from_the_first() -> None:
    """兩塊疊在同一個地方、看得到的範圍差不多：後放的編號要讓開先放的。"""
    one, other = _shown('one', (0, 0, 0), (60, 10, 40)), _shown('other', (0, -10, 0), (60, 0, 60))
    marks = _by_name([one, other])
    gap = np.hypot(*np.subtract(marks['one'].at, marks['other'].at))
    assert gap >= 2 * BUBBLE


def test_a_number_moves_off_one_that_is_already_there() -> None:
    """兩塊從眼睛看過去完全疊在一起：後面那一塊整個被擋住，編號只能放在同一個範圍裡，要讓開前面那一塊的。"""
    for side in SIDES:
        toward = view('right', side)[2]
        front = _shown('front', (0, 0, 0), (120, 40, 80))
        points, faces = _box((0, 0, 0), (120, 40, 80))
        back = Shown('parts.back', 'back', 'back', 'back', None, points - 300 * toward, faces)
        marks = _by_name([front, back], side=side)
        assert marks['back'].hidden
        assert marks['back'].outline.equals_exact(marks['front'].outline, NEAR)
        gap = np.hypot(*np.subtract(marks['front'].at, marks['back'].at))
        assert gap >= 2 * BUBBLE
        for mark in marks.values():
            assert mark.outline.contains(shapely.Point(mark.at))


def test_nothing_to_draw_is_an_empty_drawing() -> None:
    assert lay_out([], 'right').marks == ()
    flat = Shown('parts.x', 'x', 'x', 'x', None, np.zeros((3, 3)), np.array([[0, 1, 2]]))
    assert lay_out([flat], 'right').marks == ()


def test_same_input_same_drawing_and_same_bytes() -> None:
    shown = [
        _shown('a', (0, 0, 0), (50, 20, 30)),
        _shown('b', (10, -30, 5), (40, -10, 25), (0.0, -14.0, 0.0)),
    ]
    one, other = lay_out(shown, 'right'), lay_out(shown, 'right')
    assert [(mark.callout, mark.at, mark.outline.wkt) for mark in one.marks] == [
        (mark.callout, mark.at, mark.outline.wkt) for mark in other.marks
    ]
    assert (
        write_exploded(shown, title='T', foot='right').data
        == write_exploded(shown, title='T', foot='right').data
    )
    assert (
        write_exploded(shown, title='T', foot='right').data
        != write_exploded(shown, title='T', foot='left').data
    )


# ── 範例鞋 ────────────────────────────────────────────────────────────


@pytest.fixture(scope='module')
def example(tmp_path_factory: pytest.TempPathFactory) -> tuple[list[Shown], Path]:
    """做範例鞋的成品包時，交給拆解圖的那些東西，以及做出來的成品包。"""
    caught: list[Shown] = []
    real = write_exploded

    def catching(shown: Any, **how: Any) -> Any:
        caught.extend(shown)
        return real(shown, **how)

    out = tmp_path_factory.mktemp('exploded') / 'runner'
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(build, 'write_exploded', catching)
        assert main(['pack', str(RUNNER), '--out', str(out)]) == 0
    return caught, out


def test_everything_with_a_body_is_on_the_figure(example: tuple[list[Shown], Path]) -> None:
    shown, _ = example
    assert len(shown) == 27  # 鞋面 19 片、夾層的硬件 4 樣、鞋底 4 層
    assert len({each.callout for each in shown}) == len(shown)
    seen_somewhere: set[str] = set()
    for side in SIDES:
        drawing = lay_out(shown, 'right', side)
        assert {mark.source for mark in drawing.marks} == {each.source for each in shown}
        for mark in drawing.marks:
            assert mark.outline.buffer(NEAR).contains(shapely.Point(mark.at))
        seen_somewhere |= {mark.source for mark in drawing.marks if not mark.hidden}
        left, bottom, right, top = FIGURE
        x0, y0, x1, y1 = shapely.total_bounds([mark.outline for mark in drawing.marks])
        assert (x0, y0) >= (left - NEAR, bottom - NEAR)
        assert (x1, y1) <= (right + NEAR, top + NEAR)
    # 每一樣東西至少在其中一頁看得到
    assert seen_somewhere == {each.source for each in shown}


def test_numbers_on_the_example_do_not_pile_up(example: tuple[list[Shown], Path]) -> None:
    shown, _ = example
    for side in SIDES:
        spots = np.array([mark.at for mark in lay_out(shown, 'right', side).marks])
        gaps = np.hypot(*(spots[:, None] - spots[None]).transpose(2, 0, 1))[np.triu_indices(len(spots), 1)]
        assert gaps.min() >= 2 * BUBBLE


def test_every_number_is_one_row_of_the_parts_list(example: tuple[list[Shown], Path]) -> None:
    """issue #19 的完成標準：每個零件有編號、和 bom.csv 對得上。"""
    shown, out = example
    listed = list(csv.DictReader(io.StringIO((out / 'bom.csv').read_text(encoding='utf-8-sig'))))
    assert len(listed) > len(shown)
    # 細節與鞋帶沒有自己的實體，不在圖上；細節那幾列的標號是它做在哪個零件上
    rows = [row for row in listed if row[HEADINGS['kind']] in (KINDS['part'], KINDS['inner'], KINDS['sole'])]
    assert len(rows) == len(shown)
    for each in shown:
        label, code, piece = (HEADINGS[key] for key in ('label', 'code', 'piece'))
        matched = [row for row in rows if each.callout in (row[label], row[code], row[piece])]
        assert len(matched) == 1
        assert matched[0][HEADINGS['name']] == each.name
        assert each.piece == (matched[0][piece] or matched[0][code])


@pytest.mark.parametrize('name', ['10-TC-009-TAB', '7-TC-006-COLLAR', 'OS-003', '5-TC-005-LABEL'])
def test_the_outline_of_real_parts_matches_the_slow_way(example: tuple[list[Shown], Path], name: str) -> None:
    """真的零件（有洞的鞋領、分成好幾塊的耐磨塊、會自己擋住自己的拉環）：和把三角形一個一個合起來的結果相同。"""
    (part,) = [each for each in example[0] if each.piece == name]
    for side in SIDES:
        flat = np.round(_seen(part.points, side=side), 3)
        fast, slow = silhouette(flat, part.triangles), _slow(flat, part.triangles)
        assert fast.symmetric_difference(slow).area < 1e-6 * slow.area
