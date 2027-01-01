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
from shoemaker.shoe import normalize, read_json, round_half_up, shoe_shape_problems
from shoemaker.shoe.check import Diagnostic, describe, diagnose, has_errors, is_on_chart, line_parameter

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


def catalog_for(builtin: CatalogFiles, deprecated: list[str]) -> CatalogFiles:
    """測試用的目錄：版本固定成案例假設的那一版；可以把幾個零件種類當成已經停用。"""
    components = copy.deepcopy(builtin.components)
    for component in components['components']:
        if component['code'] in deprecated:
            component['deprecated'] = True
    manifest = {**builtin.manifest, 'version': DIAGNOSTIC_FILE['catalogVersion']}
    return replace(builtin, manifest=manifest, components=components)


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
    assert len(set(names)) == len(names) > 40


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
        '（add-edge、move-point、split-edge、create-part、assign）'
    ]
    assert shape_problems('x', 'shoemaker.operation', []) == ['x （檔案開頭）：型別應為物件']
    split = {'op': 'split-edge', 'id': 'e_q1', 't': 1, 'point': 'p_mid', 'edge': 'e_new'}
    assert shape_problems('x', 'shoemaker.operation', split) == ['x t：要小於 1，現在是 1']
    clear = {'op': 'assign', 'colorway': 'cw_a', 'part': 'part_toecap', 'material': None, 'color': 7}
    assert shape_problems('x', 'shoemaker.operation', clear) == ['x color：型別應為字串或空值（null）']


# ── 診斷


def test_diagnostic_case_names_are_unique() -> None:
    names = [case['name'] for case in DIAGNOSTIC_CASES]
    assert len(set(names)) == len(names) == 53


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
    assert describe(warning) == 'groups.g_x：這個群組裡沒有任何線或零件'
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


# ── 指令列


def test_cli_passes_on_the_examples(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(['shoe', 'check', *(str(valid_path(name)) for name in VALID)]) == 0
    assert capsys.readouterr().out == (
        'minimal.shoe.json：錯誤 0 個、警告 0 個\ntoe-cap.shoe.json：錯誤 0 個、警告 0 個\n'
    )


def _write(tmp_path: Path, name: str, edits: list[dict[str, Any]]) -> Path:
    path = tmp_path / name
    document = apply_edits(_json(valid_path('toe-cap')), edits)
    path.write_text(json.dumps(document, ensure_ascii=False), encoding='utf-8')
    return path


def test_cli_warnings_do_not_fail(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = _write(tmp_path, 'warn.shoe.json', [{'set': '/groups/g_x', 'value': {'name': '空的'}}])
    assert main(['shoe', 'check', str(path)]) == 0
    assert capsys.readouterr().out == (
        'warn.shoe.json：錯誤 0 個、警告 1 個\n  - 警告 groups.g_x：這個群組裡沒有任何線或零件\n'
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
    path = _write(tmp_path, 'shape.shoe.json', [{'set': '/version', 'value': 1}])
    assert main(['shoe', 'check', str(path)]) == 1
    assert capsys.readouterr().out == (
        'shape.shoe.json：格式不對，問題 1 個\n  - shape.shoe.json version：應為 0，現在是 1\n'
    )


def test_cli_reports_unreadable_files_without_a_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(['shoe', 'check', str(tmp_path / 'nowhere.shoe.json')]) == 2
    assert capsys.readouterr().err.startswith('沒辦法執行：')
    bad = tmp_path / 'bad.shoe.json'
    bad.write_text('{ "format": ', encoding='utf-8')
    assert main(['shoe', 'check', str(bad)]) == 2
    assert capsys.readouterr().err.startswith('沒辦法執行：bad.shoe.json 不是合法的 JSON（第 1 行')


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
