"""設計檔：形狀與診斷。案例是和 TypeScript 端共用的（``fixtures/shoe/cases/``）。

每個案例是「拿一份範例檔，照 ``edit`` 改幾個地方」，位置用 JSON Pointer 寫。
TypeScript 端的對應在 ``packages/model/tests/``。
"""

import copy
import hashlib
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from shoemaker.catalog import CatalogFiles
from shoemaker.cli import main
from shoemaker.formats import shape_problems
from shoemaker.paths import repo_root
from shoemaker.shared import constants, diagnostic_kinds
from shoemaker.shoe import (
    ShoeFormatError,
    normalize,
    parse_shoe,
    read_json,
    read_shoe,
    round_half_up,
    shoe_shape_problems,
)
from shoemaker.shoe.check import (
    Diagnostic,
    describe,
    detail_edges,
    diagnose,
    has_errors,
    is_on_chart,
    line_parameter,
)

FIXTURES = repo_root() / 'fixtures'
VALID = ['minimal', 'toe-cap']


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding='utf-8'))


def valid_path(name: str) -> Path:
    return FIXTURES / 'shoe' / 'valid' / f'{name}.shoe.json'


def apply_edits(document: Any, edits: list[dict[str, Any]]) -> Any:
    """照案例的改法改一份 JSON，回傳新的一份。"""
    root = copy.deepcopy(document)
    for edit in edits:
        pointer: str = edit['set'] if 'set' in edit else edit['remove']
        if pointer == '':
            root = copy.deepcopy(edit['value'])
            continue
        *keys, last = pointer.split('/')[1:]
        parent = root
        for key in keys:
            parent = parent[int(key)] if isinstance(parent, list) else parent[key]
        index: Any = int(last) if isinstance(parent, list) else last
        if 'set' in edit:
            parent[index] = copy.deepcopy(edit['value'])
        else:
            del parent[index]
    return root


DIAGNOSTIC_FILE = _json(FIXTURES / 'shoe' / 'cases' / 'diagnostics.json')
DIAGNOSTIC_CASES: list[dict[str, Any]] = DIAGNOSTIC_FILE['cases']
SHAPE_CASES: list[dict[str, Any]] = _json(FIXTURES / 'shoe' / 'cases' / 'shape.json')['cases']
READING: dict[str, Any] = _json(FIXTURES / 'shoe' / 'cases' / 'reading.json')
READING_SAME: list[dict[str, Any]] = READING['same']
READING_REJECTED: list[dict[str, Any]] = READING['rejected']


def catalog_for(builtin: CatalogFiles, deprecated: list[str]) -> CatalogFiles:
    """測試用的目錄：版本固定成案例假設的那一版；可以把幾個零件種類當成已經停用。"""
    components = copy.deepcopy(builtin.components)
    for component in components['components']:
        if component['code'] in deprecated:
            component['deprecated'] = True
    manifest = {**builtin.manifest, 'version': DIAGNOSTIC_FILE['catalogVersion']}
    return replace(builtin, manifest=manifest, components=components)


def _write(tmp_path: Path, name: str, edits: list[dict[str, Any]]) -> Path:
    path = tmp_path / name
    document = apply_edits(_json(valid_path('toe-cap')), edits)
    path.write_text(json.dumps(document, ensure_ascii=False), encoding='utf-8')
    return path


# ── 範例檔


@pytest.mark.parametrize('name', VALID)
def test_valid_examples_have_no_shape_problems(name: str) -> None:
    assert shoe_shape_problems('x', _json(valid_path(name))) == []


@pytest.mark.parametrize('name', VALID)
def test_valid_examples_are_bound_to_the_fixture_last(name: str) -> None:
    last_path = FIXTURES / 'lasts' / 'fixture' / 'last.json'
    assert shape_problems('last.json', 'shoemaker.last', _json(last_path)) == []
    digest = hashlib.sha256(last_path.read_bytes()).hexdigest()
    assert _json(valid_path(name))['last'] == {'id': _json(last_path)['id'], 'hash': f'sha256:{digest}'}


@pytest.mark.parametrize('name', VALID)
def test_normalizing_a_canonical_file_changes_nothing(name: str) -> None:
    document = _json(valid_path(name))
    assert normalize(document) == document


# ── 形狀


def test_shape_case_names_are_unique() -> None:
    names = [case['name'] for case in SHAPE_CASES]
    assert len(set(names)) == len(names) == 130


@pytest.mark.parametrize('case', SHAPE_CASES, ids=[case['name'] for case in SHAPE_CASES])
def test_shape_cases_are_rejected_where_expected(case: dict[str, Any]) -> None:
    document = apply_edits(_json(valid_path(case['base'])), case['edit'])
    problems = shoe_shape_problems('x', document)
    assert problems
    for problem in problems:
        where = problem.removeprefix('x ').split('：', 1)[0]
        at = case['at']
        assert at == '' or where == at or where.startswith(f'{at}.'), problem


@pytest.mark.parametrize(
    ('edit', 'expected'),
    [
        # 靠 on 區分的多選一：只說對得上的那個選項哪裡不符合
        ({'set': '/points/p_q1/t', 'value': 0.5}, ['x points.p_q1：不認得的欄位 t']),
        ({'set': '/points/p_toe/at', 'value': [0, 0]}, ['x points.p_toe：不認得的欄位 at']),
        ({'remove': '/edges/e_bite/h1'}, ['x edges.e_bite：缺欄位 h1']),
        ({'set': '/edges/e_fc/h1', 'value': [0, 0]}, ['x edges.e_fc：不認得的欄位 h1']),
        ({'set': '/points/p_vamp/t', 'value': 1.5}, ['x points.p_vamp.t：不能大於 1，現在是 1.5']),
        ({'set': '/points/p_q1/at', 'value': [1, 2, 3]}, ['x points.p_q1.at：最多 2 項，現在 3 項']),
        ({'remove': '/points/p_q1/on'}, ['x points.p_q1：缺欄位 on']),
        ({'set': '/points/p_q1', 'value': 'lateral'}, ['x points.p_q1：型別應為物件']),
        # 每個選項都有、但不是用來區分選項的欄位，照一般的方式說
        (
            {'set': '/edges/e_bite/role', 'value': 'seam'},
            ['x edges.e_bite.role：值 "seam" 不在允許的值裡（bite-line）'],
        ),
        # on 的值一個選項都對不上：把所有選項允許的值列出來
        (
            {'set': '/points/p_q1/on', 'value': 'bottom'},
            [
                'x points.p_q1：on 的值 "bottom" 不在允許的值裡'
                '（medial、lateral、front-center、back-center、feather-medial、feather-lateral）'
            ],
        ),
        # 以代號為鍵的區塊：說出是哪一個鍵
        (
            {'set': '/points/e_x', 'value': {'on': 'lateral', 'at': [0, 0]}},
            ['x points：鍵 "e_x"：點的代號要寫成 p_ 加上小寫英數，最多 16 個字'],
        ),
        ({'set': '/revision', 'value': -1}, ['x revision：不能小於 0，現在是 -1']),
        (
            {'set': '/parts/part_toecap/boundary/0/dir', 'value': 0},
            ['x parts.part_toecap.boundary.0.dir：值 0 不在允許的值裡（1、-1）'],
        ),
    ],
)
def test_shape_messages(edit: dict[str, Any], expected: list[str]) -> None:
    assert shoe_shape_problems('x', apply_edits(_json(valid_path('toe-cap')), [edit])) == expected


def test_operation_shape_picks_the_branch_by_op() -> None:
    move = {'op': 'move-point', 'id': 'e_q1', 'to': {'on': 'lateral', 'at': [0, 0]}}
    assert shape_problems('x', 'shoemaker.operation', move) == [
        'x id：點的代號要寫成 p_ 加上小寫英數，最多 16 個字'
    ]
    assert shape_problems('x', 'shoemaker.operation', {**move, 'id': 'p_q1'}) == []
    assert shape_problems('x', 'shoemaker.operation', {'op': 'delete-everything'}) == [
        'x （檔案開頭）：op 的值 "delete-everything" 不在允許的值裡'
        '（add-edge、move-point、set-handles、split-edge、create-part、assign、remove、batch）'
    ]
    assert shape_problems('x', 'shoemaker.operation', []) == ['x （檔案開頭）：型別應為物件']
    split = {'op': 'split-edge', 'id': 'e_q1', 't': 1, 'point': 'p_mid', 'edge': 'e_new'}
    assert shape_problems('x', 'shoemaker.operation', split) == ['x t：要小於 1，現在是 1']
    clear = {'op': 'assign', 'colorway': 'cw_a', 'part': 'part_toecap', 'material': None, 'color': 7}
    assert shape_problems('x', 'shoemaker.operation', clear) == ['x color：型別應為字串或空值（null）']
    swatch = {'op': 'assign', 'colorway': 'cw_a', 'part': 'part_toecap', 'swatch': {'system': '示範色卡'}}
    assert shape_problems('x', 'shoemaker.operation', swatch) == ['x swatch：缺欄位 code']
    assert shape_problems('x', 'shoemaker.operation', {**swatch, 'swatch': None}) == []


def test_operation_shape_covers_the_operations_added_with_the_first_frozen_version() -> None:
    handles = {'op': 'set-handles', 'id': 'e_q1', 'h1': [1, 2]}
    assert shape_problems('x', 'shoemaker.operation', handles) == []
    assert shape_problems('x', 'shoemaker.operation', {**handles, 'h1': [1]}) == [
        'x h1：至少要有 2 項，現在 1 項'
    ]
    remove = {'op': 'remove', 'details': ['d_st1'], 'parts': ['part_toecap']}
    assert shape_problems('x', 'shoemaker.operation', remove) == []
    assert shape_problems('x', 'shoemaker.operation', {'op': 'remove', 'points': []}) == [
        'x points：至少要有 1 項，現在 0 項'
    ]
    batch = {'op': 'batch', 'name': '匯入', 'ops': [handles, remove]}
    assert shape_problems('x', 'shoemaker.operation', batch) == []
    # 裡面不能再包一層，也不能是空的；上限和 TypeScript 端是同一個數字
    assert shape_problems('x', 'shoemaker.operation', {'op': 'batch', 'ops': [batch]}) != []
    assert shape_problems('x', 'shoemaker.operation', {'op': 'batch', 'ops': []}) == [
        'x ops：至少要有 1 項，現在 0 項'
    ]
    limit = constants().batch_limit
    assert limit == 1000
    assert shape_problems('x', 'shoemaker.operation', {'op': 'batch', 'ops': [handles] * limit}) == []
    assert shape_problems('x', 'shoemaker.operation', {'op': 'batch', 'ops': [handles] * (limit + 1)}) == [
        f'x ops：最多 {limit} 項，現在 {limit + 1} 項'
    ]


# ── 診斷


def test_diagnostic_case_names_are_unique() -> None:
    names = [case['name'] for case in DIAGNOSTIC_CASES]
    assert len(set(names)) == len(names) == 85


@pytest.mark.parametrize('case', DIAGNOSTIC_CASES, ids=[case['name'] for case in DIAGNOSTIC_CASES])
def test_diagnostic_cases(case: dict[str, Any], builtin_catalog: CatalogFiles) -> None:
    document = apply_edits(_json(valid_path(case['base'])), case['edit'])
    assert shoe_shape_problems('x', document) == []
    found = diagnose(normalize(document), catalog_for(builtin_catalog, case.get('deprecated', [])))
    expected = [Diagnostic(entry['code'], entry['at'], entry.get('about')) for entry in case['expect']]
    assert found == expected


def test_every_diagnostic_code_has_a_case() -> None:
    covered = {entry['code'] for case in DIAGNOSTIC_CASES for entry in case['expect']}
    assert covered == set(diagnostic_kinds())


@pytest.mark.parametrize('name', VALID)
def test_examples_use_the_catalog_version_the_cases_assume(name: str) -> None:
    assert _json(valid_path(name))['catalog']['version'] == DIAGNOSTIC_FILE['catalogVersion']


def test_diagnostics_are_found_after_normalizing_precision(builtin_catalog: CatalogFiles) -> None:
    # 兩個點在檔案裡相距 0.0105 公釐，整理成 0.001 的精度之後是 0.0099，算同一個位置
    document = apply_edits(
        _json(valid_path('toe-cap')),
        [{'set': '/points/p_x', 'value': {'on': 'lateral', 'at': [120.0074, 22.5074]}}],
    )
    catalog = catalog_for(builtin_catalog, [])
    duplicate = Diagnostic('point-duplicate', 'points.p_x', 'p_q1')
    assert duplicate in diagnose(normalize(document), catalog)
    assert duplicate not in diagnose(document, catalog)


def test_severity_and_wording() -> None:
    warning = Diagnostic('group-empty', 'groups.g_x')
    error = Diagnostic('edge-endpoint-missing', 'edges.e_a9', 'p_zz')
    assert not has_errors([warning])
    assert has_errors([warning, error])
    assert not has_errors([])
    assert describe(error) == 'edges.e_a9：線的端點不存在（p_zz）'
    assert describe(warning) == 'groups.g_x：這個群組裡沒有任何線、零件或細節'
    assert {kind.severity for kind in diagnostic_kinds().values()} == {'error', 'warning'}


def test_junction_points_are_on_three_lines() -> None:
    toe = {'on': 'front-center', 't': 0}
    heel = {'on': 'back-center', 't': 0}
    assert line_parameter(toe, 'front-center') == 0
    assert line_parameter(toe, 'feather-medial') == 0
    assert line_parameter(toe, 'feather-lateral') == 0
    assert line_parameter(toe, 'back-center') is None
    assert line_parameter(heel, 'feather-medial') == 1
    assert line_parameter(heel, 'feather-lateral') == 1
    assert line_parameter({'on': 'front-center', 't': 0.5}, 'feather-medial') is None
    assert line_parameter({'on': 'medial', 'at': [0, 0]}, 'front-center') is None
    assert is_on_chart(toe, 'medial')
    assert is_on_chart(toe, 'lateral')
    assert is_on_chart({'on': 'feather-medial', 't': 0.5}, 'medial')
    assert not is_on_chart({'on': 'feather-medial', 't': 0.5}, 'lateral')
    assert not is_on_chart({'on': 'medial', 'at': [0, 0]}, 'lateral')


def test_inset_points_are_beside_the_line_not_on_it() -> None:
    plain = {'on': 'front-center', 't': 0.4}
    inset = {**plain, 'inset': {'by': 9, 'toward': 'lateral'}}
    assert line_parameter(plain, 'front-center') == 0.4
    assert line_parameter(inset, 'front-center') is None
    # 鞋頭點偏進去之後也不再是三條線的交點
    assert (
        line_parameter(
            {'on': 'front-center', 't': 0, 'inset': {'by': 2, 'toward': 'medial'}}, 'feather-medial'
        )
        is None
    )
    assert is_on_chart(plain, 'medial')
    assert is_on_chart(plain, 'lateral')
    assert is_on_chart(inset, 'lateral')
    assert not is_on_chart(inset, 'medial')
    # 偏向那條線旁邊沒有的地圖：哪一張都不算
    wrong = {'on': 'feather-medial', 't': 0.5, 'inset': {'by': 3, 'toward': 'lateral'}}
    assert not is_on_chart(wrong, 'lateral')
    assert not is_on_chart(wrong, 'medial')


def test_detail_edges_lists_the_lines_a_detail_mentions() -> None:
    details = _json(valid_path('toe-cap'))['details']
    mentioned = {detail_id: detail_edges(detail) for detail_id, detail in details.items()}
    assert {details[detail_id]['kind'] for detail_id in mentioned} == set(constants().detail_kinds)
    assert mentioned['d_st1'] == details['d_st1']['edges'] != []
    assert mentioned['d_grid'] == details['d_grid']['clear']['edges'] != []
    assert mentioned['d_perf'] == mentioned['d_print'] == mentioned['d_tack'] == []
    # 沒有指定要讓開哪些邊的花樣
    assert detail_edges({'kind': 'pattern', 'part': 'part_x', 'motif': 'quilt', 'pitch': 5}) == []
    assert detail_edges({'kind': 'bead', 'part': 'part_x', 'inset': 1, 'width': 1}) == []


# ── 精度


@pytest.mark.parametrize(
    ('value', 'decimals', 'expected'),
    [
        (120.00049, 3, 120.0),
        (22.4996, 3, 22.5),
        (-0.0004, 3, 0.0),
        (0.0005, 3, 0.001),
        (-0.0005, 3, 0.0),  # 剛好在中間時往大的方向，和 JavaScript 的 Math.round 一樣
        (2.5, 0, 3.0),
        (-2.5, 0, -2.0),
        (0.32000049, 6, 0.32),
        (0.1234567, 6, 0.123457),
        (58.125, 3, 58.125),
    ],
)
def test_rounding_matches_the_typescript_side(value: float, decimals: int, expected: float) -> None:
    rounded = round_half_up(value, decimals)
    assert rounded == expected
    assert str(rounded) != '-0.0'


def test_normalize_rounds_and_leaves_the_original_alone() -> None:
    document = apply_edits(
        _json(valid_path('toe-cap')),
        [
            {'set': '/points/p_q1/at', 'value': [120.00049, 22.4996]},
            {'set': '/points/p_vamp/t', 'value': 0.32000049},
            {'set': '/edges/e_q1/h1', 'value': [-0.0004, 0.0005]},
        ],
    )
    before = copy.deepcopy(document)
    normalized = normalize(document)
    assert document == before
    assert normalized['points']['p_q1'] == {'on': 'lateral', 'at': [120.0, 22.5]}
    assert normalized['points']['p_vamp'] == {'on': 'front-center', 't': 0.32}
    assert normalized['edges']['e_q1']['h1'] == [0.0, 0.001]
    assert normalized['edges']['e_fc'] == document['edges']['e_fc']


def _shoe_schema() -> Any:
    return _json(repo_root() / 'schema' / 'shoemaker.shoe.schema.json')


def _branch(schema: dict[str, Any], value: Any) -> dict[str, Any]:
    """多選一的形狀裡，這個值對得上的那一個選項（靠值固定的欄位分辨）。"""
    if 'oneOf' not in schema:
        return schema
    options: list[dict[str, Any]] = schema['oneOf']
    for option in options:
        properties: dict[str, Any] = option['properties']
        allowed = {
            key: sub.get('enum', [sub.get('const')])
            for key, sub in properties.items()
            if 'const' in sub or 'enum' in sub
        }
        fits = all(key not in value or value[key] in values for key, values in allowed.items())
        if fits and set(option['required']) <= set(value) <= set(properties):
            return option
    raise AssertionError(f'沒有對得上的選項：{value}')


def _nudged(value: Any, schema: dict[str, Any], count: list[int]) -> Any:
    """照形狀走過整份文件，把每個「數字」（不是整數）都加上一點存檔精度以下的零頭。"""
    schema = _branch(schema, value)
    if isinstance(value, dict):
        properties = schema.get('properties')
        return {
            key: _nudged(child, properties[key] if properties else schema['additionalProperties'], count)
            for key, child in value.items()
        }
    if isinstance(value, list):
        prefix = schema.get('prefixItems', [])
        return [
            _nudged(child, prefix[index] if index < len(prefix) else schema['items'], count)
            for index, child in enumerate(value)
        ]
    # 值固定的數字（版本、線的方向）不是量出來的，不算
    if schema.get('type') == 'number' and 'const' not in schema and 'enum' not in schema:
        count[0] += 1
        return value + 4e-8
    return value


def test_normalize_rounds_every_number_in_the_file() -> None:
    """範例檔用到每一個欄位。每個數字都加一點零頭，整理之後要全部回到原來的值：漏掉一個欄位就會被擋下。"""
    document = _json(valid_path('toe-cap'))
    count = [0]
    nudged = _nudged(document, _shoe_schema(), count)
    assert count[0] > 120
    assert nudged != document
    assert normalize(nudged) == document
    # 整數的欄位（層次、孔數、車線的股數）不是量出來的，不動
    assert nudged['parts']['part_toecap']['layer'] == document['parts']['part_toecap']['layer']
    assert nudged['revision'] == document['revision']


def test_normalize_rounds_the_new_measures_like_the_typescript_side() -> None:
    document = apply_edits(
        _json(valid_path('toe-cap')),
        [
            {'set': '/points/p_s1/inset/by', 'value': 9.00049},
            {'set': '/points/p_s1/t', 'value': 0.3400004},
            {'set': '/parts/part_collar/padding/density', 'value': 0.04549},
            {'set': '/parts/part_collar/padding/thickness', 'value': 6.0005},
            {'set': '/materials/m_eva/density', 'value': 0.2204},
            {'set': '/materials/m_eva/thickness', 'value': 1.2345678},
            {'set': '/lace/width', 'value': 5.9996},
            {'set': '/inner/UR-001/height', 'value': 52.00051},
            {'set': '/details/d_grid/angle', 'value': -179.9996},
            {'set': '/details/d_perf/from', 'value': 0.1234564},
        ],
    )
    normalized = normalize(document)
    assert normalized['points']['p_s1'] == {
        'on': 'front-center',
        't': 0.34,
        'inset': {'by': 9.0, 'toward': 'lateral'},
    }
    assert normalized['parts']['part_collar']['padding'] == {'thickness': 6.001, 'reach': 8, 'density': 0.045}
    assert (normalized['materials']['m_eva']['density'], normalized['materials']['m_eva']['thickness']) == (
        0.22,
        1.235,
    )
    assert normalized['lace']['width'] == 6.0
    assert normalized['inner']['UR-001']['height'] == 52.001
    # -180 與 180 是同一個方向，範圍不含 -180：剛好進位過去的寫成 180，存出來的檔才讀得回來
    assert normalized['details']['d_grid']['angle'] == 180.0
    assert normalized['details']['d_perf']['from'] == 0.123456
    assert shoe_shape_problems('x', normalized) == []


def test_normalize_refuses_a_document_that_was_not_checked() -> None:
    with pytest.raises(TypeError, match='請先用 shoe_shape_problems 檢查形狀'):
        normalize([])


def test_shared_constants_come_from_the_generated_file() -> None:
    shared = constants()
    assert shared.charts == ('medial', 'lateral')
    assert set(shared.line_charts) == {'front-center', 'back-center', 'feather-medial', 'feather-lateral'}
    assert shared.line_charts['front-center'] == ('medial', 'lateral')
    assert shared.point_coincidence == 0.01
    assert shared.flatten_chord == 0.05
    assert (shared.coordinate_decimals, shared.ratio_decimals) == (3, 6)
    assert (shared.measure_decimals, shared.density_decimals) == (3, 3)
    assert shared.shoe_version == 1
    assert (shared.length_limit, shared.density_limit) == (1000, 25)
    assert list(shared.joins) == ['stitched', 'bonded', 'cemented', 'welded']
    assert shared.joins['stitched'] == '車縫'
    assert list(shared.detail_kinds) == [
        'stitch',
        'emboss-line',
        'bead',
        'punch-row',
        'eyelets',
        'perforation',
        'pattern',
        'print',
        'tack',
    ]
    assert shared.detail_kinds['tack'] == '套結'


def test_shared_lists_match_what_the_shape_allows() -> None:
    """做法與細節種類的清單和形狀定義是同一個來源產生的，兩邊要對得上。"""
    schema = _shoe_schema()
    part = schema['properties']['parts']['additionalProperties']
    assert part['properties']['join']['enum'] == list(constants().joins)
    kinds = [
        option['properties']['kind']['const']
        for option in schema['properties']['details']['additionalProperties']['oneOf']
    ]
    assert kinds == list(constants().detail_kinds)
    assert schema['properties']['version']['const'] == constants().shoe_version
    thickness = schema['properties']['materials']['additionalProperties']['properties']['thickness']
    assert thickness['maximum'] == constants().length_limit
    # 下限就是存檔的精度：再小的值存檔時會變成 0，存出來的檔就讀不回來
    assert thickness['minimum'] == 10 ** -constants().measure_decimals
    density = schema['properties']['materials']['additionalProperties']['properties']['density']
    assert (density['minimum'], density['maximum']) == (
        10 ** -constants().density_decimals,
        constants().density_limit,
    )


# ── 讀檔


def test_read_shoe_checks_and_normalizes(tmp_path: Path) -> None:
    path = _write(tmp_path, 'fine.shoe.json', [{'set': '/points/p_q1/at', 'value': [120.00049, 22.4996]}])
    shoe = read_shoe(path)
    assert shoe['points']['p_q1'] == {'on': 'lateral', 'at': [120.0, 22.5]}
    assert shoe == _json(valid_path('toe-cap'))
    assert parse_shoe(_json(valid_path('minimal'))) == _json(valid_path('minimal'))


def test_read_shoe_raises_with_every_problem(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        'bad.shoe.json',
        [{'remove': '/details'}, {'set': '/materials/m_eva/thickness', 'value': 0}],
    )
    with pytest.raises(ShoeFormatError) as caught:
        read_shoe(path)
    assert caught.value.problems == [
        'bad.shoe.json （檔案開頭）：缺欄位 details',
        'bad.shoe.json materials.m_eva.thickness：不能小於 0.001，現在是 0',
    ]
    assert str(caught.value).startswith(
        'bad.shoe.json 的格式不對：bad.shoe.json （檔案開頭）：缺欄位 details；'
    )
    # 它也是 ValueError：指令列把這一類當成「沒辦法執行」回報，不會冒出一長串程式訊息
    assert isinstance(caught.value, ValueError)
    with pytest.raises(ShoeFormatError, match='設計檔 （檔案開頭）：型別應為物件'):
        parse_shoe([])


# ── 指令列


def test_cli_passes_on_the_examples(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(['shoe', 'check', *(str(valid_path(name)) for name in VALID)]) == 0
    assert capsys.readouterr().out == (
        'minimal.shoe.json：錯誤 0 個、警告 0 個\ntoe-cap.shoe.json：錯誤 0 個、警告 0 個\n'
    )


def test_cli_warnings_do_not_fail(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = _write(tmp_path, 'warn.shoe.json', [{'set': '/groups/g_x', 'value': {'name': '空的'}}])
    assert main(['shoe', 'check', str(path)]) == 0
    assert capsys.readouterr().out == (
        'warn.shoe.json：錯誤 0 個、警告 1 個\n  - 警告 groups.g_x：這個群組裡沒有任何線、零件或細節\n'
    )


def test_cli_errors_fail_and_other_files_are_still_checked(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    broken = _write(tmp_path, 'broken.shoe.json', [{'set': '/edges/e_bite/to', 'value': 'p_zz'}])
    assert main(['shoe', 'check', str(broken), str(valid_path('minimal'))]) == 1
    assert capsys.readouterr().out == (
        'broken.shoe.json：錯誤 1 個、警告 1 個\n'
        '  - 警告 points.p_b2：沒有任何線用到這個點\n'
        '  - 錯誤 edges.e_bite：線的端點不存在（p_zz）\n'
        'minimal.shoe.json：錯誤 0 個、警告 0 個\n'
    )


def test_cli_shape_problems_fail(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = _write(tmp_path, 'shape.shoe.json', [{'set': '/version', 'value': 2}])
    assert main(['shoe', 'check', str(path)]) == 1
    assert capsys.readouterr().out == (
        'shape.shoe.json：格式不對，問題 1 個\n'
        '  - shape.shoe.json version：這個檔案是第 2 版的格式，這個程式只讀得懂到第 1 版。請更新程式。\n'
    )


def test_cli_upgrades_older_files_before_checking(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """升級前的檔可以直接拿來檢查：先升級成現在的版本，再看形狀與診斷。"""
    old = FIXTURES / 'shoe' / 'upgrade' / 'toe-cap.v0.shoe.json'
    assert _json(old)['version'] == 0
    assert main(['shoe', 'check', str(old)]) == 0
    assert capsys.readouterr().out == 'toe-cap.v0.shoe.json：錯誤 0 個、警告 0 個\n'
    # 升級只補新的區塊，原來就有的問題照樣查得出來
    broken = tmp_path / 'old.shoe.json'
    document = apply_edits(_json(old), [{'set': '/edges/e_bite/to', 'value': 'p_zz'}])
    broken.write_text(json.dumps(document, ensure_ascii=False), encoding='utf-8')
    assert main(['shoe', 'check', str(broken)]) == 1
    assert '錯誤 edges.e_bite：線的端點不存在（p_zz）' in capsys.readouterr().out


def test_cli_reports_unreadable_files_without_a_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(['shoe', 'check', str(tmp_path / 'nowhere.shoe.json')]) == 2
    assert capsys.readouterr().err.startswith('沒辦法執行：')
    bad = tmp_path / 'bad.shoe.json'
    bad.write_text('{ "format": ', encoding='utf-8')
    assert main(['shoe', 'check', str(bad)]) == 2
    assert capsys.readouterr().err.startswith('沒辦法執行：bad.shoe.json 不是合法的 JSON（第 1 行')


def _rewritten(case: dict[str, Any], tmp_path: Path) -> Path:
    """照案例把範例檔的文字換掉，寫成一個檔。有一組找不到就是案例寫錯了。"""
    text = valid_path(case['base']).read_text(encoding='utf-8')
    for find, put in case['replace']:
        assert find in text, f'案例「{case["name"]}」在範例檔裡找不到 {find}'
        text = text.replace(find, put)
    path = tmp_path / 'x.shoe.json'
    path.write_text(text, encoding='utf-8')
    return path


def _exact(value: object) -> str:
    """連整數與小數的分別都看得出來的寫法（``5`` 與 ``5.0`` 用 ``==`` 比是相等的）。"""
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def test_reading_case_names_are_unique() -> None:
    names = [case['name'] for case in [*READING_SAME, *READING_REJECTED]]
    assert len(set(names)) == len(names)


@pytest.mark.parametrize('case', READING_SAME, ids=[case['name'] for case in READING_SAME])
def test_reading_cases_that_read_the_same(case: dict[str, Any], tmp_path: Path) -> None:
    original = valid_path(case['base'])
    changed = _rewritten(case, tmp_path)
    assert changed.read_text(encoding='utf-8') != original.read_text(encoding='utf-8')
    assert _exact(read_shoe(changed)) == _exact(read_shoe(original))


@pytest.mark.parametrize('case', READING_REJECTED, ids=[case['name'] for case in READING_REJECTED])
def test_reading_cases_that_are_rejected(case: dict[str, Any], tmp_path: Path) -> None:
    at = case.get('at', '')
    with pytest.raises(ValueError) as caught:  # noqa: PT011 - 兩種拒絕（不是 JSON、形狀不對）都是 ValueError
        read_shoe(_rewritten(case, tmp_path))
    if isinstance(caught.value, ShoeFormatError):
        for problem in caught.value.problems:
            where = problem.removeprefix('x.shoe.json ').split('：', 1)[0]
            assert at == '' or where == at or where.startswith(f'{at}.'), problem
    else:
        # 讀檔那一步就拒絕的（數字存不下來）沒有位置可以指
        assert at == '', caught.value
    assert case.get('says', '') in str(caught.value)


def test_a_newer_version_is_the_only_problem_reported() -> None:
    """版本比程式新的檔一定有不認得的欄位；只說「請更新程式」，不把它們一條一條列出來。"""
    document = {**_json(valid_path('toe-cap')), 'version': 2, 'future': {}, 'points': 'changed'}
    assert shoe_shape_problems('x', document) == [
        'x version：這個檔案是第 2 版的格式，這個程式只讀得懂到第 1 版。請更新程式。'
    ]
    # 別的格式的檔、看不出版本的檔照一般的形狀檢查
    assert len(shoe_shape_problems('x', {**document, 'format': 'other'})) > 1
    assert len(shoe_shape_problems('x', {**document, 'version': True})) > 1
    assert len(shoe_shape_problems('x', {**document, 'version': '2'})) > 1


def test_every_whole_number_reads_the_same_with_a_decimal_point(tmp_path: Path) -> None:
    """把範例檔裡每一個整數都寫成帶小數點的數字：讀到的內容要一模一樣。

    這樣以後加了新的整數欄位也不會漏掉（共用的案例只列了現在有的那幾個）。
    """
    for name in VALID:
        original = valid_path(name)
        spelled = tmp_path / f'{name}.shoe.json'
        floats = json.loads(original.read_text(encoding='utf-8'), parse_int=float)
        spelled.write_text(json.dumps(floats, ensure_ascii=False), encoding='utf-8')
        assert '"revision": ' in spelled.read_text(encoding='utf-8')
        assert '.0' in spelled.read_text(encoding='utf-8').split('"revision": ')[1].split(',')[0]
        assert _exact(read_shoe(spelled)) == _exact(read_shoe(original))


@pytest.mark.parametrize(
    ('text', 'expected'),
    [
        ('5.0', 5),
        ('5e0', 5),
        ('-0.0', 0),
        ('50e-1', 5),
        ('2.5', 2.5),
        ('1e3', 1000),
        ('9007199254740991.0', 2**53 - 1),
    ],
)
def test_read_json_reads_the_same_number_however_it_is_spelled(
    tmp_path: Path, text: str, expected: float
) -> None:
    good = tmp_path / 'good.json'
    good.write_text(f'{{"a": {text}}}', encoding='utf-8')
    value = read_json(good)
    assert isinstance(value, dict)
    assert _exact(value['a']) == _exact(expected)


def test_read_json_keeps_numbers_javascript_cannot_hold_exactly_as_they_are(tmp_path: Path) -> None:
    good = tmp_path / 'good.json'
    good.write_text('{"a": 1e300, "b": 9007199254740993.0}', encoding='utf-8')
    value = read_json(good)
    assert isinstance(value, dict)
    assert isinstance(value['a'], float)
    assert isinstance(value['b'], float)


@pytest.mark.parametrize('digits', [400, 5000])
def test_read_json_rejects_whole_numbers_too_big_to_hold(tmp_path: Path, digits: int) -> None:
    """一長串數字的整數 Python 存得下來，TypeScript 端會變成無限大而拒絕。兩邊要一樣。"""
    bad = tmp_path / 'bad.json'
    bad.write_text('{"a": 1' + '0' * digits + '}', encoding='utf-8')
    with pytest.raises(
        ValueError, match=r'bad\.json 不是合法的 JSON（數字 100000000000…（共 \d+ 個字） 大到存不下來）'
    ):
        read_json(bad)


def test_read_json_names_the_file_and_line(tmp_path: Path) -> None:
    bad = tmp_path / 'bad.json'
    bad.write_text('{\n  "a": 1\n  "b": 2\n}', encoding='utf-8')
    with pytest.raises(ValueError, match=r'bad\.json 不是合法的 JSON（第 3 行'):
        read_json(bad)


@pytest.mark.parametrize('number', ['NaN', 'Infinity', '-Infinity', '1e999', '-1e999'])
def test_read_json_rejects_numbers_that_are_not_json(tmp_path: Path, number: str) -> None:
    """Python 內建的讀法會收下這些，TypeScript 端不收。兩邊要一樣，不然「不是數字」的座標會混進來。"""
    bad = tmp_path / 'bad.json'
    bad.write_text(f'{{"points": {{"p_a": {{"on": "lateral", "at": [{number}, 0]}}}}}}', encoding='utf-8')
    with pytest.raises(ValueError, match=r'bad\.json 不是合法的 JSON'):
        read_json(bad)


def test_read_json_still_reads_ordinary_numbers(tmp_path: Path) -> None:
    good = tmp_path / 'good.json'
    good.write_text('{"a": [1, -2.5, 1e3, 0.001, 12345678901234567890]}', encoding='utf-8')
    assert read_json(good) == {'a': [1, -2.5, 1000.0, 0.001, 12345678901234567890]}
