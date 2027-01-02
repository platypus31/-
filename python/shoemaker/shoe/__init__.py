"""設計檔（``.shoe.json``）：讀檔、升級舊版本、檢查形狀、整理數字的精度。

製成核心只讀設計檔，不寫（``docs/ARCHITECTURE.md`` 的原則 8）。
欄位的意義見 ``docs/spec/shoe-file.md``；診斷在 ``shoemaker.shoe.check``，升級在 ``shoemaker.shoe.upgrade``。

要讀一個設計檔請用 ``read_shoe``（或手上已經是 JSON 時用 ``parse_shoe``）：它依序做升級、形狀檢查、
整理精度這三件事，和 TypeScript 端的 ``parseShoe`` 一樣。
"""

import json
import math
from collections.abc import Callable
from pathlib import Path
from typing import Any

from shoemaker.formats import shape_problems
from shoemaker.shared import constants
from shoemaker.shoe.upgrade import SHOE_FORMAT, upgrade_shoe

__all__ = [
    'SHOE_FORMAT',
    'ShoeFormatError',
    'normalize',
    'parse_shoe',
    'read_json',
    'read_shoe',
    'round_half_up',
    'shoe_shape_problems',
    'upgrade_shoe',
]


MAX_SAFE_INTEGER = 2**53 - 1
"""JavaScript 能精確表示的最大整數（``Number.MAX_SAFE_INTEGER``）。"""


class ShoeFormatError(ValueError):
    """設計檔的形狀不對，讀不進來。``problems`` 是每個問題一句話（「檔名 位置：說明」）。"""

    def __init__(self, label: str, problems: list[str]) -> None:
        super().__init__(f'{label} 的格式不對：' + '；'.join(problems))
        self.label = label
        self.problems = problems


def read_json(path: Path) -> object:
    """讀進一個 JSON 檔，還沒有檢查形狀。不是合法的 JSON 時說明是哪個檔的哪一行。

    Python 內建的讀法會收下 ``NaN``、``Infinity`` 與大到變成無限大的數字（``1e999``，或是一長串數字的整數），
    這些都不是 JSON，TypeScript 端也不收。這裡一樣擋下來，不然一個「不是數字」的座標會一路算到紙版上。

    數字的寫法不影響讀到的值：``5.0``、``5e0`` 與 ``5`` 讀進來都是整數 5。JavaScript 只有一種數字，
    TypeScript 端本來就分不出這幾種寫法；這裡不照做的話，手改過的檔在這一邊會印出「修訂 1.0」「第 5.0 層」。
    大到 TypeScript 端沒辦法當整數精確表示的數字（超過 ``MAX_SAFE_INTEGER``）維持原樣。
    """

    def not_json(word: str) -> float:
        raise ValueError(f'{path.name} 不是合法的 JSON（裡面有 {word}；數字不能是 NaN 或無限大）')

    def too_big(text: str) -> ValueError:
        shown = text if len(text) <= 24 else f'{text[:12]}…（共 {len(text)} 個字）'
        return ValueError(f'{path.name} 不是合法的 JSON（數字 {shown} 大到存不下來）')

    def finite(text: str) -> float | int:
        value = float(text)
        if not math.isfinite(value):
            raise too_big(text)
        return int(value) if value.is_integer() and abs(value) <= MAX_SAFE_INTEGER else value

    def whole(text: str) -> int:
        # 位數太多時 int() 自己就會拒絕；位數不多但轉成浮點數會溢位的（例如 1 後面 400 個 0）也要擋
        try:
            value = int(text)
            float(value)
        except (ValueError, OverflowError):
            raise too_big(text) from None
        return value

    try:
        return json.loads(
            path.read_text(encoding='utf-8'), parse_constant=not_json, parse_float=finite, parse_int=whole
        )
    except json.JSONDecodeError as error:
        raise ValueError(f'{path.name} 不是合法的 JSON（第 {error.lineno} 行：{error.msg}）') from error


def shoe_shape_problems(label: str, document: object) -> list[str]:
    """檢查設計檔的形狀，回傳問題清單；沒有問題回傳空清單。``label`` 是給人看的檔名。

    檢查的是現在這一版的形狀。舊版本的檔要先升級（``upgrade_shoe``）；``parse_shoe`` 會一起做。
    """
    return shape_problems(label, SHOE_FORMAT, document)


def parse_shoe(document: object, label: str = '設計檔') -> dict[str, Any]:
    """把讀進來的 JSON 變成設計檔：舊版本先升級，再檢查形狀，最後把數字整理成檔案的精度。

    形狀不對時丟出 ``ShoeFormatError``。回傳新的一份，不改原來的。
    """
    upgraded = upgrade_shoe(document)
    problems = shoe_shape_problems(label, upgraded)
    if problems:
        raise ShoeFormatError(label, problems)
    return normalize(upgraded)


def read_shoe(path: Path) -> dict[str, Any]:
    """讀一個設計檔（``read_json`` 加 ``parse_shoe``）。問題裡的檔名是 ``path`` 的檔名。"""
    return parse_shoe(read_json(path), path.name)


def round_half_up(value: float, decimals: int) -> float:
    """四捨五入到小數第幾位，剛好在中間時往大的方向進位；-0 寫成 0。

    和 TypeScript 端的 ``roundTo`` 算出同樣的數字（Python 內建的 ``round`` 是四捨六入五成雙，不一樣）。
    """
    factor: float = 10.0**decimals
    scaled = value * factor
    floor = math.floor(scaled)
    rounded = (floor + 1 if scaled - floor >= 0.5 else floor) / factor
    return 0.0 if rounded == 0 else rounded


type _Rounding = Callable[[Any], Any]


def _rounded(value: dict[str, Any], how: dict[str, _Rounding]) -> dict[str, Any]:
    """把 ``how`` 列出的欄位整理過；沒有的欄位略過，其他欄位原樣留著。"""
    return {**value, **{key: each(value[key]) for key, each in how.items() if key in value}}


def normalize(document: object) -> dict[str, Any]:
    """把形狀檢查過的設計檔整理成檔案的精度。

    座標、尺寸、距離、角度到小數第 3 位，比例到第 6 位，密度到第 3 位，和 TypeScript 端的
    ``canonical.ts`` 一樣（``python/tests/test_shoe_check.py`` 把範例檔裡每個數字都加一點零頭來確認沒有漏）。
    網頁存出來的檔本來就是這個精度；手改過的檔經過這一步，兩種語言看到的才是同樣的數字。
    回傳新的一份，不改原來的。文件沒檢查過形狀就拿來用是程式寫錯了，所以直接丟例外。
    """
    if not isinstance(document, dict):
        raise TypeError('設計檔的最外層要是物件；請先用 shoe_shape_problems 檢查形狀')
    shared = constants()

    def coordinate(value: float) -> float:
        return round_half_up(value, shared.coordinate_decimals)

    def ratio(value: float) -> float:
        return round_half_up(value, shared.ratio_decimals)

    def measure(value: float) -> float:
        return round_half_up(value, shared.measure_decimals)

    def density(value: float) -> float:
        return round_half_up(value, shared.density_decimals)

    def angle(value: float) -> float:
        # -180 與 180 是同一個方向，範圍不含 -180，所以剛好進位到 -180 的寫成 180
        rounded = measure(value)
        return 180.0 if rounded <= -180 else rounded

    def vector(value: list[float]) -> list[float]:
        return [coordinate(number) for number in value]

    def each(rounding: _Rounding) -> _Rounding:
        return lambda values: [rounding(value) for value in values]

    def fields(how: dict[str, _Rounding]) -> _Rounding:
        return lambda value: _rounded(value, how)

    def block(name: str, how: dict[str, _Rounding]) -> dict[str, Any]:
        return {key: _rounded(value, how) for key, value in document[name].items()}

    # 細節的欄位名稱在九種細節之間意思都一樣（inset 都是離邊的距離、at 都是比例），所以共用一張表
    detail: dict[str, _Rounding] = {
        'inset': measure,
        'pitch': measure,
        'width': measure,
        'step': measure,
        'radius': measure,
        'length': measure,
        'margin': measure,
        'radii': each(measure),
        'insets': each(measure),
        'dots': each(measure),
        'at': each(ratio),
        'from': ratio,
        'to': ratio,
        't': ratio,
        'angle': angle,
        'box': each(vector),
        'clear': fields({'distance': measure}),
    }
    normalized = {
        **document,
        'points': block('points', {'at': vector, 't': ratio, 'inset': fields({'by': measure})}),
        'edges': block('edges', {'h1': vector, 'h2': vector}),
        'parts': block(
            'parts', {'padding': fields({'thickness': measure, 'reach': measure, 'density': density})}
        ),
        'details': block('details', detail),
        'inner': block('inner', {'thickness': measure, 'reach': measure, 'height': measure}),
        'materials': block('materials', {'thickness': measure, 'density': density}),
    }
    if 'lace' in document:
        normalized['lace'] = _rounded(document['lace'], {'width': measure, 'thickness': measure})
    return normalized
