"""設計檔（``.shoe.json``）：讀檔、檢查形狀、整理數字的精度。

製成核心只讀設計檔，不寫（``docs/ARCHITECTURE.md`` 的原則 8）。
欄位的意義見 ``docs/spec/shoe-file.md``；診斷在 ``shoemaker.shoe.check``。
"""

import json
import math
from pathlib import Path
from typing import Any

from shoemaker.formats import shape_problems
from shoemaker.shared import constants

__all__ = ['SHOE_FORMAT', 'normalize', 'read_json', 'round_half_up', 'shoe_shape_problems']

SHOE_FORMAT = 'shoemaker.shoe'


def read_json(path: Path) -> object:
    """讀進一個 JSON 檔，還沒有檢查形狀。不是合法的 JSON 時說明是哪個檔的哪一行。

    Python 內建的讀法會收下 ``NaN``、``Infinity`` 與大到變成無限大的數字（``1e999``），
    這些都不是 JSON，TypeScript 端也不收。這裡一樣擋下來，不然一個「不是數字」的座標會一路算到紙版上。
    """

    def not_json(word: str) -> float:
        raise ValueError(f'{path.name} 不是合法的 JSON（裡面有 {word}；數字不能是 NaN 或無限大）')

    def finite(text: str) -> float:
        value = float(text)
        if not math.isfinite(value):
            raise ValueError(f'{path.name} 不是合法的 JSON（數字 {text} 大到存不下來）')
        return value

    try:
        return json.loads(path.read_text(encoding='utf-8'), parse_constant=not_json, parse_float=finite)
    except json.JSONDecodeError as error:
        raise ValueError(f'{path.name} 不是合法的 JSON（第 {error.lineno} 行：{error.msg}）') from error


def shoe_shape_problems(label: str, document: object) -> list[str]:
    """檢查設計檔的形狀，回傳問題清單；沒有問題回傳空清單。``label`` 是給人看的檔名。"""
    return shape_problems(label, SHOE_FORMAT, document)


def round_half_up(value: float, decimals: int) -> float:
    """四捨五入到小數第幾位，剛好在中間時往大的方向進位；-0 寫成 0。

    和 TypeScript 端的 ``roundTo`` 算出同樣的數字（Python 內建的 ``round`` 是四捨六入五成雙，不一樣）。
    """
    factor: float = 10.0**decimals
    scaled = value * factor
    floor = math.floor(scaled)
    rounded = (floor + 1 if scaled - floor >= 0.5 else floor) / factor
    return 0.0 if rounded == 0 else rounded


def normalize(document: object) -> dict[str, Any]:
    """把形狀檢查過的設計檔整理成檔案的精度：座標到 0.001 公釐，基準線上的比例到百萬分之一。

    網頁存出來的檔本來就是這個精度；手改過的檔經過這一步，兩種語言看到的才是同樣的數字。
    回傳新的一份，不改原來的。文件沒檢查過形狀就拿來用是程式寫錯了，所以直接丟例外。
    """
    if not isinstance(document, dict):
        raise TypeError('設計檔的最外層要是物件；請先用 shoe_shape_problems 檢查形狀')
    shared = constants()

    def vector(value: list[float]) -> list[float]:
        return [round_half_up(number, shared.coordinate_decimals) for number in value]

    def point(value: dict[str, Any]) -> dict[str, Any]:
        if 'at' in value:
            return {**value, 'at': vector(value['at'])}
        return {**value, 't': round_half_up(value['t'], shared.ratio_decimals)}

    def edge(value: dict[str, Any]) -> dict[str, Any]:
        return {**value, **{handle: vector(value[handle]) for handle in ('h1', 'h2') if handle in value}}

    return {
        **document,
        'points': {key: point(value) for key, value in document['points'].items()},
        'edges': {key: edge(value) for key, value in document['edges'].items()},
    }
