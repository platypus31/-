"""設計檔：升級舊版本。案例是和 TypeScript 端共用的（``fixtures/shoe/upgrade/``）。

每一組案例是同一個設計在各個版本的樣子：``<名稱>.v<版本>.shoe.json``。舊版本的檔讀進來、
照標準寫法寫出來，要和現在這一版的那個檔逐位元組相同。TypeScript 端的對應在
``packages/model/tests/shoe.test.ts``。

製成核心只讀設計檔、不寫（``docs/ARCHITECTURE.md`` 的原則 8），所以「照標準寫法寫出來」
只在這個測試裡：欄位的順序讀產生出來的形狀定義（``schema/shoemaker.shoe.schema.json``，順序就是
TypeScript 端形狀定義的順序），排版照 ``packages/model/src/serialize.ts`` 的規則。這個寫法先用
``fixtures/shoe/valid/`` 的範例檔確認過和 TypeScript 端寫出來的一樣，才拿來比升級的結果。
"""

import copy
import json
import re
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from shoemaker.paths import repo_root
from shoemaker.shared import constants
from shoemaker.shoe import ShoeFormatError, parse_shoe, read_json, shoe_shape_problems, upgrade_shoe
from shoemaker.shoe.upgrade import SHOE_UPGRADES

FIXTURES = repo_root() / 'fixtures' / 'shoe'
UPGRADE = FIXTURES / 'upgrade'
CURRENT = constants().shoe_version
NAME = re.compile(r'^(?P<name>[a-z0-9-]+)\.v(?P<version>\d+)\.shoe\.json$')
SCHEMA: dict[str, Any] = json.loads(
    (repo_root() / 'schema' / 'shoemaker.shoe.schema.json').read_text(encoding='utf-8')
)


def _versions() -> dict[str, list[int]]:
    """每一組案例有哪些版本的檔。"""
    found: dict[str, list[int]] = {}
    for path in sorted(UPGRADE.iterdir()):
        match = NAME.match(path.name)
        assert match, f'{path.name}：檔名要寫成 <名稱>.v<版本>.shoe.json'
        found.setdefault(match['name'], []).append(int(match['version']))
    return found


def _path(name: str, version: int) -> Path:
    return UPGRADE / f'{name}.v{version}.shoe.json'


def _file(name: str, version: int) -> dict[str, Any]:
    document: dict[str, Any] = json.loads(_path(name, version).read_text(encoding='utf-8'))
    return document


OLDER = [
    (name, version) for name, versions in _versions().items() for version in versions if version < CURRENT
]


# ── 測試用的標準寫法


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


def _ordered(value: Any, schema: dict[str, Any]) -> Any:
    """欄位照形狀定義的順序排；以代號或目錄編號為鍵的區塊照鍵排；清單保留原來的順序。"""
    schema = _branch(schema, value)
    if isinstance(value, dict):
        properties: dict[str, Any] | None = schema.get('properties')
        if properties is not None:
            assert set(value) <= set(properties)
            return {key: _ordered(value[key], properties[key]) for key in properties if key in value}
        return {key: _ordered(value[key], schema['additionalProperties']) for key in sorted(value)}
    if isinstance(value, list):
        prefix: list[dict[str, Any]] = schema.get('prefixItems', [])
        return [
            _ordered(child, prefix[index] if index < len(prefix) else schema['items'])
            for index, child in enumerate(value)
        ]
    return value


def _scalar(value: Any) -> str:
    """單一的值寫成 JSON，數字的寫法和 JavaScript 一樣（120.0 寫成 120，不用科學記號）。"""
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, int):
        return str(value)
    assert isinstance(value, float)
    if value == int(value):
        return str(int(value))
    text = repr(value)
    return format(Decimal(text), 'f') if 'e' in text else text


def _is_primitive(value: Any) -> bool:
    return not isinstance(value, dict | list)


def _is_flat_list(value: Any) -> bool:
    return isinstance(value, list) and all(_is_primitive(child) for child in value)


def _is_inline(value: Any) -> bool:
    if _is_primitive(value) or _is_flat_list(value):
        return True
    return isinstance(value, dict) and all(
        _is_primitive(child) or _is_flat_list(child) for child in value.values()
    )


def _inline(value: Any) -> str:
    if _is_primitive(value):
        return _scalar(value)
    if isinstance(value, list):
        return '[' + ', '.join(_inline(child) for child in value) + ']'
    if not value:
        return '{}'
    entries = (f'{json.dumps(key, ensure_ascii=False)}: {_inline(child)}' for key, child in value.items())
    return '{ ' + ', '.join(entries) + ' }'


def _write(value: Any, indent: str) -> str:
    if _is_inline(value):
        return _inline(value)
    inner = f'{indent}  '
    if isinstance(value, list):
        return '[\n' + ',\n'.join(f'{inner}{_write(child, inner)}' for child in value) + f'\n{indent}]'
    lines = (
        f'{inner}{json.dumps(key, ensure_ascii=False)}: {_write(child, inner)}'
        for key, child in value.items()
    )
    return '{\n' + ',\n'.join(lines) + f'\n{indent}}}'


def shoe_text(shoe: dict[str, Any]) -> str:
    """讀進來的設計檔照標準寫法寫成文字：UTF-8、兩格縮排、結尾一個換行。"""
    return _write(_ordered(shoe, SCHEMA), '') + '\n'


@pytest.mark.parametrize('name', ['minimal', 'toe-cap'])
def test_the_test_writer_reproduces_the_examples_byte_for_byte(name: str) -> None:
    """範例檔是 TypeScript 端寫出來的，而且用到每一個欄位：這裡的寫法寫得出一樣的位元組才能拿來比。"""
    path = FIXTURES / 'valid' / f'{name}.shoe.json'
    assert shoe_text(parse_shoe(read_json(path))) == path.read_text(encoding='utf-8')


@pytest.mark.parametrize(
    ('value', 'expected'),
    [
        (120.0, '120'),
        (22.5, '22.5'),
        (0.045, '0.045'),
        (0.000001, '0.000001'),
        (0.00005, '0.00005'),
        (-0.5, '-0.5'),
        (7, '7'),
        (True, 'true'),
        (None, 'null'),
        ('示範 "色卡"', '"示範 \\"色卡\\""'),
    ],
)
def test_the_test_writer_formats_values_like_javascript(value: object, expected: str) -> None:
    assert _scalar(value) == expected


# ── 升級


def test_there_are_upgrade_cases_for_every_older_version() -> None:
    versions = _versions()
    assert len(versions) >= 2
    for name, found in versions.items():
        # 每一組都有現在這一版的檔（升級後該長的樣子），和至少一個舊版本的檔
        assert CURRENT in found, name
        assert min(found) < CURRENT, name
    assert {version for _, version in OLDER} == set(range(CURRENT))
    # 每個舊版本都有下一步，才一路升得到現在的版本
    assert set(SHOE_UPGRADES) == set(range(CURRENT))


@pytest.mark.parametrize(
    ('name', 'version'), OLDER, ids=[f'{name} 第 {version} 版' for name, version in OLDER]
)
def test_older_files_upgrade_to_the_current_file_byte_for_byte(name: str, version: int) -> None:
    before = _file(name, version)
    assert before['version'] == version
    original = copy.deepcopy(before)
    shoe = parse_shoe(before, _path(name, version).name)
    assert shoe['version'] == CURRENT
    assert shoe_text(shoe) == _path(name, CURRENT).read_text(encoding='utf-8')
    # 升級回傳新的一份，不改讀進來的那一份
    assert before == original


@pytest.mark.parametrize('name', sorted(_versions()))
def test_current_files_read_back_unchanged(name: str) -> None:
    path = _path(name, CURRENT)
    document = read_json(path)
    assert upgrade_shoe(document) is document
    assert shoe_text(parse_shoe(document)) == path.read_text(encoding='utf-8')


def test_the_draft_example_is_the_example_from_before_the_freeze() -> None:
    """第 0 版的範例升級之後，就是現在的範例拿掉第 1 版才有的內容。"""
    upgraded = parse_shoe(_file('toe-cap', 0))
    assert upgraded['details'] == {}
    assert upgraded['inner'] == {}
    assert 'sole' not in upgraded
    assert 'lace' not in upgraded
    for colorway in upgraded['colorways'].values():
        assert colorway['details'] == {}
        assert colorway['sole'] == {}
    draft = _file('toe-cap', 0)
    for block in ('points', 'edges', 'parts', 'groups', 'materials', 'brief', 'last', 'catalog'):
        assert upgraded[block] == draft[block], block


def test_upgrade_keeps_what_it_does_not_know() -> None:
    draft = _file('minimal', 0)
    # 已經有的區塊不會被空的蓋掉；不認得的欄位原樣留著，交給形狀檢查去說
    odd = {**draft, 'details': {'d_x': {'kind': 'tack'}}, 'lining': 1, 'colorways': {'cw_a': 7}}
    upgraded = upgrade_shoe(odd)
    assert isinstance(upgraded, dict)
    assert upgraded['version'] == CURRENT
    assert upgraded['details'] == {'d_x': {'kind': 'tack'}}
    assert upgraded['lining'] == 1
    assert upgraded['colorways'] == {'cw_a': 7}
    assert odd['version'] == 0
    problems = shoe_shape_problems('x', upgraded)
    assert 'x （檔案開頭）：不認得的欄位 lining' in problems
    assert 'x colorways.cw_a：型別應為物件' in problems


@pytest.mark.parametrize(
    'document',
    [
        None,
        [],
        'shoemaker.shoe',
        {'format': 'shoemaker.last', 'version': 0},
        {'format': 'shoemaker.shoe'},
        {'format': 'shoemaker.shoe', 'version': '0'},
        {'format': 'shoemaker.shoe', 'version': True},
        {'format': 'shoemaker.shoe', 'version': False},
        {'format': 'shoemaker.shoe', 'version': None},
        {'format': 'shoemaker.shoe', 'version': 0.5},
        {'format': 'shoemaker.shoe', 'version': -1},
        {'format': 'shoemaker.shoe', 'version': CURRENT},
        {'format': 'shoemaker.shoe', 'version': CURRENT + 1},
        {'format': 'shoemaker.shoe', 'version': 1e300},
    ],
)
def test_upgrade_leaves_alone_what_it_cannot_upgrade(document: object) -> None:
    """不是設計檔、版本看不出來、比現在新：原樣交給形狀檢查去說哪裡不對。"""
    before = copy.deepcopy(document)
    assert upgrade_shoe(document) is document
    assert document == before


def test_a_whole_number_written_as_a_decimal_is_still_a_version() -> None:
    """JSON 不分整數與小數，``0.0`` 和 ``0`` 是同一個版本（TypeScript 端讀進來也是同一個數字）。"""
    draft = _file('minimal', 0)
    assert parse_shoe({**draft, 'version': 0.0}) == parse_shoe(draft)


def test_newer_files_are_refused() -> None:
    document = {**_file('minimal', CURRENT), 'version': CURRENT + 1}
    with pytest.raises(ShoeFormatError) as caught:
        parse_shoe(document, 'new.shoe.json')
    assert len(caught.value.problems) == 1
    assert caught.value.problems[0].startswith('new.shoe.json version：')


def test_a_broken_older_file_is_reported_not_repaired() -> None:
    draft = _file('toe-cap', 0)
    del draft['points']
    with pytest.raises(ShoeFormatError) as caught:
        parse_shoe(draft, 'old.shoe.json')
    assert caught.value.problems == ['old.shoe.json （檔案開頭）：缺欄位 points']
