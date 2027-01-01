"""依 schema/ 裡的 JSON Schema 檢查檔案的形狀。

檔案格式只在 TypeScript 定義一次，``schema/`` 是由它產生的。這裡直接讀那些檔，
不另外寫一份形狀的規則，兩邊才不會越改越不一樣。
"""

import json
import re
from collections.abc import Iterator
from functools import cache
from typing import Any

from jsonschema import Draft202012Validator, validators
from jsonschema.exceptions import ValidationError

from shoemaker.paths import schema_path

TYPE_NAMES = {
    'string': '字串',
    'number': '數字',
    'integer': '整數',
    'boolean': '是非值',
    'array': '清單',
    'object': '物件',
    'null': '空值（null）',
}


@cache
def ecma_pattern(pattern: str) -> re.Pattern[str]:
    """把 Schema 裡的樣式編成和 JavaScript 判斷結果相同的樣式。

    樣式是在 TypeScript 那一邊寫的，兩種語言要判斷出一樣的結果。格式定義只用兩邊意思相同的寫法
    （``python/tests/test_formats.py`` 會檢查），剩下唯一的差別是 ``$``：在 Python 裡，字串結尾的
    換行符號前面也算結尾，所以 ``UP-001`` 後面多一個換行會被放過；JavaScript 不會。
    這裡把 ``$`` 換成只認真正結尾的 ``\\Z``。
    """
    parts: list[str] = []
    in_class = False
    index = 0
    while index < len(pattern):
        char = pattern[index]
        if char == '\\':
            parts.append(pattern[index : index + 2])
            index += 2
            continue
        if char == '[':
            in_class = True
        elif char == ']':
            in_class = False
        parts.append(r'\Z' if char == '$' and not in_class else char)
        index += 1
    return re.compile(''.join(parts))


def _pattern(
    _validator: object, pattern: str, instance: object, _schema: object
) -> Iterator[ValidationError]:
    if isinstance(instance, str) and not ecma_pattern(pattern).search(instance):
        yield ValidationError(f'{instance!r} does not match {pattern!r}')


# jsonschema 的型別標註沒有涵蓋 extend
_Validator = validators.extend(Draft202012Validator, {'pattern': _pattern})  # type: ignore[no-untyped-call]


@cache
def _validator(format_name: str) -> Draft202012Validator:
    path = schema_path(format_name)
    if not path.is_file():
        raise ValueError(f'沒有 {format_name} 這個格式的定義（找不到 {path.name}）')
    schema = json.loads(path.read_text(encoding='utf-8'))
    Draft202012Validator.check_schema(schema)
    validator: Draft202012Validator = _Validator(schema)
    return validator


def _show(value: object) -> str:
    return json.dumps(value, ensure_ascii=False)


def _type_names(rule: object) -> list[str]:
    names = rule if isinstance(rule, list) else [rule]
    return [TYPE_NAMES.get(str(name), str(name)) for name in names]


def _describe(error: ValidationError) -> str:
    """把一個形狀問題說成一句話。"""
    if error.context:
        # 「字串或 null」這類多選一：每個選項各有自己不符合的原因。
        # 先找型別對得上的選項，說明它為什麼不符合；都對不上就把可以用的型別列出來。
        branches: dict[object, list[ValidationError]] = {}
        for reason in error.context:
            branches.setdefault(reason.relative_schema_path[0], []).append(reason)

        def wrong_type(reasons: list[ValidationError]) -> bool:
            return any(reason.validator == 'type' and not reason.relative_path for reason in reasons)

        right_type = [reasons for reasons in branches.values() if not wrong_type(reasons)]
        if right_type:
            return _describe(right_type[0][0])
        names = [name for reason in error.context for name in _type_names(reason.validator_value)]
        return '型別應為' + '或'.join(names)

    rule: Any = error.validator_value
    value: Any = error.instance
    schema: Any = error.schema
    match error.validator:
        case 'required':
            return '缺欄位 ' + '、'.join(key for key in rule if key not in value)
        case 'additionalProperties':
            return '不認得的欄位 ' + '、'.join(sorted(set(value) - set(schema.get('properties', {}))))
        case 'pattern':
            message = schema.get('errorMessage')
            return message if isinstance(message, str) else f'格式不對（要符合 {rule}）'
        case 'enum':
            return f'值 {_show(value)} 不在允許的值裡（{"、".join(map(str, rule))}）'
        case 'const':
            return f'應為 {_show(rule)}，現在是 {_show(value)}'
        case 'type':
            return '型別應為' + '或'.join(_type_names(rule))
        case 'minItems':
            return f'至少要有 {rule} 項，現在 {len(value)} 項'
        case 'maxItems':
            return f'最多 {rule} 項，現在 {len(value)} 項'
        case _:
            return error.message


def _has(schema: object, keyword: str) -> bool:
    return isinstance(schema, dict) and keyword in schema


def _position(error: ValidationError) -> list[tuple[int, int, str]]:
    """排序用：清單裡的第幾項照數字排，欄位名稱照字母排。"""
    return [(0, part, '') if isinstance(part, int) else (1, 0, part) for part in error.absolute_path]


def shape_problems(label: str, format_name: str, document: object) -> list[str]:
    """檢查一份文件的形狀，回傳問題清單；沒有問題回傳空清單。

    ``label`` 是給人看的檔名，``format_name`` 是格式名稱（也是文件裡 ``format`` 欄位的值）。
    每個問題寫成「檔名 位置：說明」，位置用句點連接，例如 ``components.3.code``。
    """
    errors = sorted(_validator(format_name).iter_errors(document), key=_position)
    # 固定長度的清單多了一項時，「最多幾項」與「不能有多的項目」是同一件事，只說一次
    errors = [e for e in errors if not (e.validator == 'items' and _has(e.schema, 'maxItems'))]
    problems = []
    for error in errors:
        where = '.'.join(str(part) for part in error.absolute_path) or '（檔案開頭）'
        problems.append(f'{label} {where}：{_describe(error)}')
    return problems
