"""兩種語言共用的固定值與診斷清單。

這些只在 TypeScript 定義（``packages/model/src/``、``packages/geom/src/tolerance.ts``），
``npm run schema`` 把它們寫進 ``schema/``；這裡讀產生出來的檔，不另外寫一份數字。
"""

import json
from dataclasses import dataclass
from functools import cache
from typing import Any

from shoemaker.paths import repo_root


def _read(name: str) -> dict[str, Any]:
    path = repo_root() / 'schema' / f'{name}.json'
    if not path.is_file():
        raise ValueError(f'找不到 {path.name}，請執行 npm run schema 重新產生')
    document = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(document, dict):
        raise ValueError(f'{path.name} 的最外層要是物件')
    return document


@dataclass(frozen=True, slots=True)
class Constants:
    """設計檔與鞋楦套件共用的固定值。長度的單位是公釐。"""

    charts: tuple[str, ...]
    line_charts: dict[str, tuple[str, ...]]
    """每條基準線是哪幾張地圖的邊界。"""
    junctions: dict[tuple[str, float], dict[str, float]]
    """基準線交會的地方：標準寫法（線、比例）→ 同一個位置在其他線上的比例。"""
    point_coincidence: float
    ratio_coincidence: float
    flatten_chord: float
    length_tolerance: float
    max_depth: int
    coordinate_decimals: int
    ratio_decimals: int
    measure_decimals: int
    """尺寸、距離與角度存到小數第幾位。"""
    density_decimals: int
    shoe_version: int
    """設計檔現在的格式版本；比它舊的檔讀進來時會升級。"""
    length_limit: float
    density_limit: float
    batch_limit: int
    """一個 ``batch`` 操作最多包幾個操作。"""
    joins: dict[str, str]
    """做法（零件怎麼固定在底下那一層）：代號 → 給人看的名稱。"""
    detail_kinds: dict[str, str]
    """細節的種類：代號 → 給人看的名稱。順序就是設計稿上「做法」清單的順序。"""


@cache
def constants() -> Constants:
    document = _read('shoemaker.constants')
    tolerance = document['tolerance']
    return Constants(
        charts=tuple(document['charts']),
        line_charts={line['id']: tuple(line['charts']) for line in document['datumLines']},
        junctions={
            (junction['canonical']['on'], junction['canonical']['t']): {
                same['on']: same['t'] for same in junction['also']
            }
            for junction in document['junctions']
        },
        point_coincidence=tolerance['pointCoincidence'],
        ratio_coincidence=tolerance['ratioCoincidence'],
        flatten_chord=tolerance['flattenChord'],
        length_tolerance=tolerance['length'],
        max_depth=tolerance['maxSubdivisionDepth'],
        coordinate_decimals=document['decimals']['coordinate'],
        ratio_decimals=document['decimals']['ratio'],
        measure_decimals=document['decimals']['measure'],
        density_decimals=document['decimals']['density'],
        shoe_version=document['versions']['shoe'],
        length_limit=document['limits']['length'],
        density_limit=document['limits']['density'],
        batch_limit=document['limits']['batch'],
        joins={entry['id']: entry['zh'] for entry in document['joins']},
        detail_kinds={entry['id']: entry['zh'] for entry in document['detailKinds']},
    )


@dataclass(frozen=True, slots=True)
class DiagnosticKind:
    """一種診斷：代號、嚴重程度（``error`` 或 ``warning``）與說明。"""

    code: str
    severity: str
    zh: str


@cache
def diagnostic_kinds() -> dict[str, DiagnosticKind]:
    """所有的診斷，以代號為鍵。"""
    document = _read('shoemaker.diagnostics')
    return {
        entry['code']: DiagnosticKind(entry['code'], entry['severity'], entry['zh'])
        for entry in document['diagnostics']
    }
