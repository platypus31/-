"""升級：把舊版本的設計檔變成現在的版本。

TypeScript 端有同一套步驟（``packages/model/src/upgrade.ts``）。格式凍結之後（第 1 版起），
每次變更兩邊各加一個函式，並在 ``fixtures/shoe/upgrade/`` 放升級前後的案例，兩種語言都要過。

升級函式收到的是還沒檢查過形狀的 JSON，所以只動它認得的地方，其餘原樣留著，
形狀對不對交給後面的檢查。現在是第幾版讀的是 ``schema/shoemaker.constants.json``，不另外寫一份。
"""

import math
from collections.abc import Callable
from typing import Any

from shoemaker.shared import constants

__all__ = ['SHOE_FORMAT', 'SHOE_UPGRADES', 'upgrade_shoe']

SHOE_FORMAT = 'shoemaker.shoe'

type Json = dict[str, Any]


def _from_draft(file: Json) -> Json:
    """第 0 版（凍結之前的草稿）到第 1 版：多了細節、夾層的硬件，配色方案多了細節與鞋底的顏色。

    舊檔沒有這些內容，所以補上空的區塊；原來的欄位都不變。
    """
    colorways = file.get('colorways')
    if isinstance(colorways, dict):
        colorways = {
            key: {'details': {}, 'sole': {}, **colorway} if isinstance(colorway, dict) else colorway
            for key, colorway in colorways.items()
        }
    upgraded = {'details': {}, 'inner': {}, **file, 'version': 1}
    if 'colorways' in file:
        upgraded['colorways'] = colorways
    return upgraded


SHOE_UPGRADES: dict[int, Callable[[Json], Json]] = {0: _from_draft}
"""每個舊版本怎麼升到下一版。鍵是升級前的版本。"""


def upgrade_shoe(document: object) -> object:
    """把讀進來的 JSON 升級到現在的版本；回傳新的一份，不改原來的。

    不是設計檔、版本看不出來、找不到升級的步驟或已經是現在的版本時原樣回傳（讓形狀檢查去說哪裡不對）。
    """
    if not isinstance(document, dict) or document.get('format') != SHOE_FORMAT:
        return document
    current = constants().shoe_version
    file: Json = document
    while True:
        version = file.get('version')
        # 是非值在 Python 裡也是整數，但它不是版本號
        if isinstance(version, bool) or not isinstance(version, int | float) or not math.isfinite(version):
            return file
        if version != math.floor(version) or version >= current:
            return file
        step = SHOE_UPGRADES.get(int(version))
        if step is None:
            return file
        file = step(file)
