"""製成前的診斷。

從一份做得出來的小設計開始（「紙盒鞋楦」外側的兩個長方形），每個測試弄壞一個地方，
確認得到那一個代號、說得出是哪一片，而且不丟例外。最後用專案的範例設計檔確認真的鞋也過得了。
"""

from typing import Any

import numpy as np
import pytest

from shoemaker.catalog import CatalogFiles
from shoemaker.last.charts import LastCharts, load
from shoemaker.pack.preflight import (
    ASSUMED_THICKNESS,
    DEFAULT_THICKNESS,
    SLIVER,
    Assumption,
    Preflight,
    preflight,
)
from shoemaker.paths import repo_root
from shoemaker.shoe import parse_shoe, read_shoe
from shoemaker.sole.package import SoleLayer, SolePackage
from shoemaker.sole.package import load as load_sole

type Box = tuple[float, float, float, float]


def _add_box(shoe: dict[str, Any], name: str, box: Box, layer: int, side: str = 'lateral') -> None:
    x0, y0, x1, y1 = box
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    for k, at in enumerate(corners):
        shoe['points'][f'p_{name}{k}'] = {'on': side, 'at': list(at)}
        shoe['edges'][f'e_{name}{k}'] = {
            'on': side,
            'from': f'p_{name}{k}',
            'to': f'p_{name}{(k + 1) % 4}',
            'h1': [0, 0],
            'h2': [0, 0],
        }
    boundary = [{'edge': f'e_{name}{k}', 'dir': 1} for k in range(4)]
    shoe['parts'][f'part_{name}'] = {'code': 'UP-001', 'layer': layer, 'boundary': boundary}


def _shoe(last: LastCharts, catalog: CatalogFiles) -> dict[str, Any]:
    shoe: dict[str, Any] = {
        'format': 'shoemaker.shoe',
        'version': 1,
        'id': 'shoe_small',
        'revision': 0,
        'name': '兩個長方形',
        'brief': {},
        'sole': {'id': 'sole_board', 'hash': 'sha256:' + '2' * 64},
        'last': {'id': last.last_id, 'hash': last.fingerprint},
        'catalog': {'version': catalog.manifest['version']},
        **{key: {} for key in ('points', 'edges', 'parts', 'details', 'groups', 'inner')},
        'materials': {'m_mesh': {'class': 'mesh', 'name': '網布', 'thickness': 1.25}},
    }
    _add_box(shoe, 'a', (10, 5, 40, 20), 1)
    _add_box(shoe, 'b', (50, 5, 80, 20), 1)
    assign = {part: {'material': 'm_mesh'} for part in shoe['parts']}
    shoe['colorways'] = {'cw_a': {'name': 'A', 'assign': assign, 'details': {}, 'sole': {}}}
    return shoe


@pytest.fixture
def small(paper_last: LastCharts, builtin_catalog: CatalogFiles) -> dict[str, Any]:
    return _shoe(paper_last, builtin_catalog)


def _codes(result: Preflight, severity: str | None = None) -> list[tuple[str, str]]:
    return [(each.code, each.at) for each in result.findings if severity in (None, each.severity)]


def _check(shoe: dict[str, Any], last: LastCharts, catalog: CatalogFiles, **options: Any) -> Preflight:
    return preflight(parse_shoe(shoe), last, catalog, **{'sole': _board(last), **options})


def _board(last: LastCharts) -> SolePackage:
    """一塊剛好貼著楦底線的板子當鞋底：除了要測鞋底的測試，其他的都不想看到「沒有鞋底」的提醒。"""
    size = np.array([[x, y, z] for z in (-40.0, 40.0) for y in (-9.0, 0.0) for x in (-10.0, 90.0)])
    faces = [[0, 2, 3, 1], [4, 5, 7, 6], [0, 1, 5, 4], [1, 3, 7, 5], [3, 2, 6, 7], [2, 0, 4, 6]]
    triangles = np.array([half for a, b, c, d in faces for half in ((a, b, c), (a, c, d))])
    layer = SoleLayer('midsole', 'MD-001', '中底', 'eva-foam', 0.2, size, triangles)
    return SolePackage(
        'sole_board', '板子', 'sha256:' + '2' * 64, last.last_id, last.fingerprint, 1.0, (layer,)
    )


def test_sound_design_has_nothing_to_report(
    small: dict[str, Any], paper_last: LastCharts, builtin_catalog: CatalogFiles
) -> None:
    result = _check(small, paper_last, builtin_catalog)
    assert result.ok
    assert (result.findings, result.assumptions) == ([], [])
    assert (result.colorway, result.thickness) == ('cw_a', {'part_a': 1.25, 'part_b': 1.25})


# ── 擋下 ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ('box', 'blocked'),
    [
        ((39, 5, 80, 20), True),
        ((40 - 2 * SLIVER, 5, 80, 20), True),
        ((40 - SLIVER / 2, 5, 80, 20), False),  # 同一條邊描了兩次，差一點點
        ((40, 5, 80, 20), False),  # 剛好共用一條邊
    ],
)
def test_parts_on_the_same_layer_may_not_overlap(
    small: dict[str, Any], paper_last: LastCharts, builtin_catalog: CatalogFiles, box: Box, blocked: bool
) -> None:
    _add_box(small, 'b', box, 1)
    result = _check(small, paper_last, builtin_catalog)
    assert result.ok is not blocked
    assert _codes(result, 'error') == ([('part-overlap-same-layer', 'parts.part_b')] if blocked else [])
    if blocked:
        assert 'part_a' in result.findings[0].message


def test_overlap_is_fine_on_another_layer_or_the_other_side(
    small: dict[str, Any], paper_last: LastCharts, builtin_catalog: CatalogFiles
) -> None:
    _add_box(small, 'b', (20, 5, 60, 20), 2)
    _add_box(small, 'c', (20, 5, 60, 20), 1, 'medial')
    small['colorways']['cw_a']['assign']['part_c'] = {'material': 'm_mesh'}
    assert _codes(_check(small, paper_last, builtin_catalog)) == []


def test_every_broken_part_is_reported_not_just_the_first(
    small: dict[str, Any], paper_last: LastCharts, builtin_catalog: CatalogFiles
) -> None:
    _add_box(small, 'a', (10, 5, 40, 20), 1)
    small['points']['p_a1'], small['points']['p_a2'] = small['points']['p_a2'], small['points']['p_a1']
    _add_box(small, 'b', (50, -3, 80, 20), 1)  # 超出楦底線三公釐
    found = _codes(_check(small, paper_last, builtin_catalog))
    assert ('part-boundary-crosses', 'parts.part_a') in found
    assert [at for code, at in found if code == 'outside-chart'] == ['edges.e_b0', 'edges.e_b1', 'edges.e_b3']


def test_lines_no_part_uses_may_leave_the_last(
    small: dict[str, Any], paper_last: LastCharts, builtin_catalog: CatalogFiles
) -> None:
    _add_box(small, 'guide', (50, -3, 80, 20), 1)
    del small['parts']['part_guide']
    assert _check(small, paper_last, builtin_catalog).ok


def test_wrong_last_stops_before_any_geometry(
    small: dict[str, Any], paper_last: LastCharts, builtin_catalog: CatalogFiles
) -> None:
    small['last']['hash'] = 'sha256:' + '1' * 64
    _add_box(small, 'b', (50, -3, 80, 20), 1)
    assert _codes(_check(small, paper_last, builtin_catalog)) == [('last-mismatch', 'last')]


def test_design_errors_are_passed_on(
    small: dict[str, Any], paper_last: LastCharts, builtin_catalog: CatalogFiles
) -> None:
    del small['edges']['e_a0']
    result = _check(small, paper_last, builtin_catalog)
    assert ('part-edge-missing', 'parts.part_a') in _codes(result, 'error')
    assert all(not finding.message.startswith('parts.') for finding in result.findings)


def test_empty_design_and_unknown_colorway(
    small: dict[str, Any], paper_last: LastCharts, builtin_catalog: CatalogFiles
) -> None:
    result = _check(small, paper_last, builtin_catalog, colorway='cw_z')
    assert _codes(result, 'error') == [('colorway-missing', 'colorways.cw_z')]
    for key in ('points', 'edges', 'parts', 'colorways'):
        small[key] = {}
    assert _codes(_check(small, paper_last, builtin_catalog), 'error') == [('no-parts', '')]


def test_stiffener_longer_than_the_shoe_is_reported(
    small: dict[str, Any], paper_last: LastCharts, builtin_catalog: CatalogFiles
) -> None:
    small['inner'] = {'UR-003': {'thickness': 1, 'reach': 900}}
    result = _check(small, paper_last, builtin_catalog)
    assert _codes(result, 'error') == [('inner-too-long', 'inner.UR-003')]
    assert result.inner == []


# ── 補值與提醒 ────────────────────────────────────────────────────────────────


def test_missing_thickness_is_assumed_and_says_so(
    small: dict[str, Any], paper_last: LastCharts, builtin_catalog: CatalogFiles
) -> None:
    small['materials']['m_knit'] = {'class': 'knit', 'name': '針織布'}
    small['materials']['m_cork'] = {'class': 'cotton', 'name': '帆布'}
    _add_box(small, 'c', (10, 22, 40, 30), 1)
    small['colorways']['cw_a']['assign'] = {
        'part_a': {'material': 'm_knit'},
        'part_b': {'material': 'm_cork'},
    }
    result = _check(small, paper_last, builtin_catalog)
    assert result.ok
    assert result.thickness == {
        'part_a': ASSUMED_THICKNESS['knit'],
        'part_b': DEFAULT_THICKNESS,
        'part_c': DEFAULT_THICKNESS,
    }
    assert [(each.at, each.value) for each in result.assumptions] == [
        (f'parts.{part}', value) for part, value in result.thickness.items()
    ]
    assert _codes(result, 'warning') == [
        ('part-thickness-assumed', 'parts.part_a'),
        ('part-thickness-assumed', 'parts.part_b'),
        ('part-material-assumed', 'parts.part_c'),
    ]


def test_design_without_any_colorway_still_goes_through(
    small: dict[str, Any], paper_last: LastCharts, builtin_catalog: CatalogFiles
) -> None:
    """匯入的設計圖剛進來的樣子：沒有配色、沒有材料、沒有零件種類。"""
    small['colorways'] = {}
    for part in small['parts'].values():
        del part['code']
    result = _check(small, paper_last, builtin_catalog)
    assert result.ok
    assert result.colorway is None
    assert result.assumptions[0] == Assumption('parts.part_a', 'thickness', DEFAULT_THICKNESS, '沒有指定材料')
    assert {code for code, _ in _codes(result)} == {
        'part-code-missing',
        'colorway-none',
        'part-material-assumed',
    }


def test_what_cannot_be_made_yet_is_announced(
    small: dict[str, Any], paper_last: LastCharts, builtin_catalog: CatalogFiles
) -> None:
    small['inner'] = {'IN-003': {'thickness': 2}}
    small['details'] = {'d_s1': {'kind': 'stitch', 'part': 'part_a', 'inset': 2}}
    small['lace'] = {'width': 5, 'thickness': 1}
    result = _check(small, paper_last, builtin_catalog)
    assert result.ok
    assert _codes(result) == [
        ('inner-unsupported', 'inner.IN-003'),
        ('details-not-made', 'details'),
        ('lace-not-made', 'lace'),
    ]
    assert '車線 1 筆' in result.findings[1].message


def test_shoe_without_a_sole_is_still_made_but_says_so(
    small: dict[str, Any], paper_last: LastCharts, builtin_catalog: CatalogFiles
) -> None:
    result = _check(small, paper_last, builtin_catalog, sole=None)
    assert result.ok
    assert (_codes(result), result.sole) == ([('sole-missing', 'sole')], ())
    del small['sole']
    result = _check(small, paper_last, builtin_catalog)
    assert _codes(result) == [('sole-unbound', 'sole')]
    assert [layer.id for layer in result.sole] == ['midsole']


def test_sole_has_to_be_the_one_the_design_names(
    small: dict[str, Any], paper_last: LastCharts, builtin_catalog: CatalogFiles
) -> None:
    small['sole']['hash'] = 'sha256:' + '3' * 64
    small['colorways']['cw_a']['sole'] = {'midsole': {'color': '#ffffff'}, 'plate': {'color': '#ffffff'}}
    assert _codes(_check(small, paper_last, builtin_catalog)) == [
        ('sole-mismatch', 'sole'),
        ('colorway-sole-layer-unknown', 'colorways.cw_a'),
    ]


def test_example_shoe_is_ready(builtin_catalog: CatalogFiles) -> None:
    """範例的厚度都寫了、同一層沒有重疊，所以只剩「還不會做」的提醒。"""
    last = load(repo_root() / 'data' / 'lasts' / 'demo-c')
    shoe = read_shoe(repo_root() / 'data' / 'examples' / 'runner.shoe.json')
    sole = load_sole(repo_root() / 'data' / 'soles' / 'demo-c-road', builtin_catalog)
    for colorway in shoe['colorways']:
        result = preflight(shoe, last, builtin_catalog, sole=sole, colorway=colorway)
        assert _codes(result) == [('details-not-made', 'details'), ('lace-not-made', 'lace')]
        assert result.assumptions == []
        assert result.inner == ['IN-002', 'UR-001', 'UR-003']
