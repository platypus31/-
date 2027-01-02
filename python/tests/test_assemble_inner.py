"""夾層的硬件：後跟硬襯、鞋頭硬襯、中底布。

「紙盒鞋楦」上外形是四分之一個橢圓、底面是菱形，面積與體積都有公式可以對；
示範鞋楦上確認量出來的長度與高度就是設計檔寫的數字。
"""

import dataclasses
import math
from typing import Any

import numpy as np
import pytest

from shoemaker.assemble.inner import TUCK, inner_part, inner_sheet, supported
from shoemaker.errors import CodedError
from shoemaker.last.charts import LastCharts, load
from shoemaker.mesh import Floats, boundary_loops, closed_problems
from shoemaker.paths import repo_root
from shoemaker.shoe.space import LastSpace


def _space(last: LastCharts, **inner: dict[str, Any]) -> LastSpace:
    """只有夾層硬件的設計檔。參數名稱不能有連字號，所以 ``UR_003`` 代表 ``UR-003``。"""
    coded = {code.replace('_', '-'): spec for code, spec in inner.items()}
    return LastSpace(last, {'points': {}, 'edges': {}, 'parts': {}, 'inner': coded})


@pytest.mark.parametrize(('code', 'end'), [('UR-001', 0.0), ('UR-003', 80.0)])
def test_stiffener_is_a_quarter_ellipse_on_each_side(paper_last: LastCharts, code: str, end: float) -> None:
    """長 30、高 20：兩側各是四分之一個橢圓。一個在鞋頭（x = 0），一個在後跟（x = 80）。"""
    spec = {'thickness': 1.2, 'reach': 30, 'height': 20}
    sheet = inner_sheet(_space(paper_last, **{code: spec}), code)
    # 用 128 邊形代替橢圓，面積少萬分之四
    assert sheet.area() == pytest.approx(2 * math.pi * 30 * 20 / 4, rel=5e-4)
    assert len(boundary_loops(sheet.triangles)) == 1
    assert sheet.points[:, 1].max() == pytest.approx(20)
    assert np.abs(sheet.points[:, 0] - end).max() == pytest.approx(30 * 0.8)
    assert sheet.points[:, 2].max() == pytest.approx(-sheet.points[:, 2].min())


@pytest.mark.parametrize('code', ['UR-001', 'UR-003'])
def test_stiffener_sits_inside_the_last_surface(paper_last: LastCharts, code: str) -> None:
    """硬襯往楦面裡面長：貼著面布的那一面在裡面 ``TUCK``，另一面再往裡一個厚度；沒有一點在楦面外面。

    長出來的厚度只差在往哪一邊，兩邊的體積都是正的、都封閉，所以要直接看頂點在哪一側。
    """
    space = _space(paper_last, **{code: {'thickness': 1.2, 'reach': 30, 'height': 20}})
    sheet, solid = inner_sheet(space, code), inner_part(space, code)
    count = len(sheet.points)
    # 鞋楦的中軸在 x = 40、z = 0；沿著法線走是離它越來越遠，法線才真的朝外
    assert (
        np.einsum('ij,ij->i', sheet.normals, sheet.points - [40, 0, 0])[sheet.points[:, 1] == 0] > 0
    ).all()
    offset = np.einsum(
        'ij,ij->i', solid.points - np.tile(sheet.points, (2, 1)), np.tile(sheet.normals, (2, 1))
    )
    assert offset[:count] == pytest.approx(-TUCK)
    assert offset[count:] == pytest.approx(-TUCK - 1.2)


def test_insole_board_is_the_bottom_of_the_last(paper_last: LastCharts) -> None:
    """紙盒鞋楦的底是對角線 80 與 60 的菱形；中底布在它下面，往下長厚度。"""
    solid = inner_part(_space(paper_last, IN_002={'thickness': 1.5}), 'IN-002')
    assert closed_problems(solid.triangles) == []
    assert solid.volume() == pytest.approx(80 * 60 / 2 * 1.5)
    assert solid.points[:, 1].max() == pytest.approx(-TUCK)
    assert solid.points[:, 1].min() == pytest.approx(-TUCK - 1.5)


def _reached(line: Floats, points: Floats) -> Floats:
    """落在一條 3D 折線上的那些點，各自在沿著線走多遠的地方。"""
    start, along = line[:-1], np.diff(line, axis=0)
    length = np.linalg.norm(along, axis=1)
    walked = np.concatenate([[0.0], np.cumsum(length)])
    offset = points[:, None, :] - start[None]
    ratio = np.clip((offset * along).sum(axis=2) / length**2, 0, 1)
    gap = np.linalg.norm(offset - ratio[:, :, None] * along, axis=2)
    nearest = gap.argmin(axis=1)
    row = np.arange(len(points))
    return np.asarray((walked[nearest] + ratio[row, nearest] * length[nearest])[gap[row, nearest] < 1e-6])


@pytest.mark.parametrize('name', ['demo-a', 'demo-b', 'demo-c'])
def test_sizes_are_measured_on_the_last(name: str) -> None:
    """硬襯沿著楦底線、中線蓋到多遠，就是設計檔寫的數字（在鞋楦上量，不是在地圖上量）。"""
    last = load(repo_root() / 'data' / 'lasts' / name)
    space = _space(
        last,
        UR_001={'thickness': 0.8, 'reach': 50, 'height': 35},
        UR_003={'thickness': 1.2, 'reach': 70, 'height': 45},
        IN_002={'thickness': 1},
    )
    toe, heel = inner_sheet(space, 'UR-001').points, inner_sheet(space, 'UR-003').points
    lines = {line: data.points for line, data in last.lines.items()}
    assert _reached(lines['front-center'], toe).max() == pytest.approx(35, abs=1e-6)
    assert _reached(lines['back-center'], heel).max() == pytest.approx(45, abs=1e-6)
    for feather in ('feather-lateral', 'feather-medial'):
        assert _reached(lines[feather], toe).max() == pytest.approx(50, abs=1e-6)
        # 後跟的從線的另一頭量
        assert _reached(lines[feather][::-1], heel).max() == pytest.approx(70, abs=1e-6)
    for code in ('UR-001', 'UR-003', 'IN-002'):
        assert len(boundary_loops(inner_sheet(space, code).triangles)) == 1
        solid = inner_part(space, code)
        assert closed_problems(solid.triangles) == []
        assert solid.volume() > 0


def test_sizes_left_out_use_the_defaults() -> None:
    """長度與高度可以不寫，結果和寫了預設值一樣。"""
    last = load(repo_root() / 'data' / 'lasts' / 'demo-c')
    written = _space(last, UR_003={'thickness': 1, 'reach': 64, 'height': 46})
    left_out = _space(last, UR_003={'thickness': 1})
    assert np.array_equal(inner_part(written, 'UR-003').points, inner_part(left_out, 'UR-003').points)


@pytest.mark.parametrize(
    ('inner', 'code', 'problem'),
    [
        ({}, 'UR-003', 'inner-missing'),
        ({'UR_005': {'thickness': 1}}, 'UR-005', 'inner-unsupported'),
        ({'UR_003': {'thickness': 1, 'reach': 101}}, 'UR-003', 'inner-too-long'),  # 楦底線長 100
        ({'UR_001': {'thickness': 1, 'reach': 30, 'height': 41}}, 'UR-001', 'inner-too-long'),  # 中線長 40
    ],
)
def test_what_cannot_be_made_is_rejected(
    paper_last: LastCharts, inner: dict[str, dict[str, Any]], code: str, problem: str
) -> None:
    with pytest.raises(CodedError) as error:
        inner_part(_space(paper_last, **inner), code)
    assert (error.value.code, error.value.at) == (problem, f'inner.{code}')


def test_supported_codes() -> None:
    assert [code for code in ('UR-001', 'UR-003', 'IN-002', 'UR-005') if supported(code)] == [
        'UR-001',
        'UR-003',
        'IN-002',
    ]


def test_last_whose_bottom_does_not_end_at_the_feather_line_is_rejected(paper_last: LastCharts) -> None:
    """楦底線如果不是底面的邊，中底布就會做成別的形狀；寧可說不會做。"""
    feather = paper_last.lines['feather-lateral']
    short = dataclasses.replace(
        feather, vertices=feather.vertices[:-2], t=feather.t[:-2], points=feather.points[:-2]
    )
    space = _space(paper_last, IN_002={'thickness': 1})
    space.charts = dataclasses.replace(paper_last, lines={**paper_last.lines, 'feather-lateral': short})
    with pytest.raises(CodedError) as error:
        inner_sheet(space, 'IN-002')
    assert error.value.code == 'last-bottom-missing'
