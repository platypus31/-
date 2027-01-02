"""形狀檢查：讀的是 schema/ 裡由 TypeScript 產生的定義。"""

import json

import pytest

from shoemaker.formats import ecma_pattern, shape_problems
from shoemaker.paths import repo_root, schema_path


def test_every_schema_file_is_a_valid_schema_named_after_its_format() -> None:
    files = sorted((repo_root() / 'schema').glob('*.schema.json'))
    assert files, 'schema/ 是空的，請執行 npm run schema'
    for path in files:
        schema = json.loads(path.read_text(encoding='utf-8'))
        format_name = path.name.removesuffix('.schema.json')
        assert schema['title'] == format_name
        assert schema['$schema'] == 'https://json-schema.org/draft/2020-12/schema'
        assert schema_path(format_name) == path
        # 每個格式的文件都用 format 欄位說自己是什麼，值就是格式名稱。
        # 有好幾種寫法的格式（操作）每一種都要有。
        for variant in schema.get('oneOf', [schema]):
            assert variant['properties']['format'] == {'type': 'string', 'const': format_name}
        assert shape_problems('x', format_name, {'format': format_name}) != []


def test_unknown_format_is_an_error() -> None:
    with pytest.raises(ValueError, match=r'沒有 shoemaker\.nothing 這個格式的定義'):
        shape_problems('x.json', 'shoemaker.nothing', {})


def test_a_document_that_is_not_an_object() -> None:
    assert shape_problems('x.json', 'shoemaker.catalog', []) == ['x.json （檔案開頭）：型別應為物件']


def test_every_pattern_carries_its_own_message() -> None:
    """有格式要求的字串都要帶一句給人看的說明，不然錯誤訊息只剩一串正規表示式。"""

    def walk(node: object, trail: str) -> None:
        if isinstance(node, dict):
            if 'pattern' in node:
                assert isinstance(node.get('errorMessage'), str), f'{trail} 的 pattern 沒有 errorMessage'
            for key, child in node.items():
                walk(child, f'{trail}.{key}')
        elif isinstance(node, list):
            for index, child in enumerate(node):
                walk(child, f'{trail}.{index}')

    for path in (repo_root() / 'schema').glob('*.schema.json'):
        walk(json.loads(path.read_text(encoding='utf-8')), path.name)


def _patterns() -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []

    def walk(node: object, trail: str) -> None:
        if isinstance(node, dict):
            if isinstance(node.get('pattern'), str):
                found.append((trail, node['pattern']))
            for key, child in node.items():
                walk(child, f'{trail}.{key}')
        elif isinstance(node, list):
            for index, child in enumerate(node):
                walk(child, f'{trail}.{index}')

    for path in sorted((repo_root() / 'schema').glob('*.schema.json')):
        walk(json.loads(path.read_text(encoding='utf-8')), path.name)
    return found


def test_patterns_only_use_syntax_that_means_the_same_in_both_languages() -> None:
    """樣式在 TypeScript 那一邊寫，Python 這一邊也要判斷出同樣的結果，所以只准用兩邊意思相同的寫法。

    不准的：``\\d``、``\\w``、``\\s``、``\\b`` 這類簡寫（兩種語言認定的字元不同），
    往回看的斷言與具名群組（寫法不同），以及空的字元集合（意思不同）。
    """
    allowed_escapes = set('trnu.\\-/()[]{}+*?|^$')
    patterns = _patterns()
    assert patterns, '格式定義裡一個樣式都沒有，這個測試沒有檢查到任何東西'
    for trail, pattern in patterns:
        escapes = {
            pattern[i + 1]
            for i, char in enumerate(pattern[:-1])
            if char == '\\' and (i == 0 or pattern[i - 1] != '\\')
        }
        assert escapes <= allowed_escapes, (
            f'{trail}：{pattern} 用了兩種語言意思不同的簡寫 {sorted(escapes - allowed_escapes)}'
        )
        for construct in ('(?<', '(?P', '[]', '[^]'):
            assert construct not in pattern, f'{trail}：{pattern} 用了 {construct}'


@pytest.mark.parametrize(
    ('pattern', 'text', 'matches'),
    [
        ('^[0-9]{3}$', '123', True),
        ('^[0-9]{3}$', '123\n', False),  # Python 原本的 $ 會放過結尾的換行
        ('^[0-9]{3}$', '1234', False),
        ('^a$|^b$', 'b', True),
        ('^a$|^b$', 'b\n', False),
        ('^[$]$', '$', True),  # 字元集合裡的 $ 是一般字元
        ('^[$]$', '$\n', False),
        ('^\\$$', '$', True),  # 跳脫過的 $ 是一般字元
        ('[^ \\t\\r\\n\\u3000]', ' \t\u3000', False),
        ('[^ \\t\\r\\n\\u3000]', ' a ', True),
    ],
)
def test_pattern_matching_follows_javascript_rules(pattern: str, text: str, matches: bool) -> None:
    assert (ecma_pattern(pattern).search(text) is not None) is matches


def test_trailing_newline_is_not_accepted() -> None:
    document = {'format': 'shoemaker.catalog', 'version': '0.1.0\n'}
    problems = shape_problems('catalog.json', 'shoemaker.catalog', document)
    assert 'catalog.json version：版本要寫成 1.2.3 的形式' in problems
