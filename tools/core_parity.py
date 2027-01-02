#!/usr/bin/env python3
"""同一份設計在兩種環境（本機的 Python、瀏覽器裡的 Python）做出來的東西差多少。

    uv run python tools/core_parity.py measure 結果.json     量一份
    uv run python tools/core_parity.py compare 本機.json 瀏覽器.json

兩邊的函式庫版本不同，不可能逐位元組相同，所以用容差比。紙版檔案裡的座標只寫到千分之一公釐，直接比檔案看不出
小於它的差，也會在剛好進位的地方跳一格；這裡改成存到小數第 12 位再比，門檻照決策紀錄 0029 是 1e-6 公釐。

比的是：每一片紙版的外形與挖空、每個實體的頂點、零件表、製成時看到的事、檔案清單。
由 ``tools/core-in-browser.mjs`` 呼叫；它在瀏覽器的 Python 裡跑的 ``measure`` 就是這一支。
"""

import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

from shoemaker.assemble.stack import Assembly
from shoemaker.catalog import read_files
from shoemaker.last.charts import load as load_last
from shoemaker.pack import patterns
from shoemaker.pack.draft import bound_last, draft
from shoemaker.pack.preflight import preflight
from shoemaker.paths import repo_root
from shoemaker.shoe import read_shoe
from shoemaker.shoe.space import LastSpace

TOLERANCE_MM = 1e-6
"""決策紀錄 0029 的門檻。"""
LAST_DIGIT = {'area_cm2': 0.01, 'volume_cm3': 0.001, 'grams': 0.01}
"""零件表的這幾欄捨入到哪一位。剛好在中間的數字兩邊可能各進一邊，所以容許差一格。"""


def measure() -> dict[str, Any]:
    path = repo_root() / 'data' / 'examples' / 'runner.shoe.json'
    made = draft(path)
    if made.status != 'made':
        raise SystemExit(f'範例檔做不出成品包：{made.message}')
    shoe = read_shoe(path)
    folder = bound_last(shoe)
    assert folder is not None
    last = load_last(folder)
    space = LastSpace(last, shoe)
    patterns.DECIMALS = 12  # 正式的輸出捨入到 0.001；這裡要看得到比門檻還小的差
    cut = patterns.pieces(space)
    assembly = Assembly(space, preflight(shoe, last, read_files()).thickness)
    return {
        'files': sorted(made.files),
        'findings': list(made.findings),
        'rows': json.loads(made.files['bom.json'])['rows'],
        'pieces': {
            piece.name: [piece.outline.tolist(), *(hole.tolist() for hole in piece.holes)] for piece in cut
        },
        'solids': {part_id: [assembly.part(part_id).points.tolist()] for part_id in sorted(shoe['parts'])},
    }


def furthest(name: str, one: list[Any], other: list[Any]) -> float:
    """兩邊同一組座標最多差多少。點數不一樣就是形狀不一樣，直接說。"""
    if [len(ring) for ring in one] != [len(ring) for ring in other]:
        raise SystemExit(f'{name} 兩邊的點數不一樣')
    return max(float(np.abs(np.array(a) - np.array(b)).max()) for a, b in zip(one, other, strict=True))


def compare(native: dict[str, Any], browser: dict[str, Any]) -> list[str]:
    """回傳不一樣的地方；空的就是一致。同時印出量到的差。"""
    problems = [
        f'{what}不一樣：本機 {native[key]}，瀏覽器 {browser[key]}'
        for key, what in (('files', '檔案清單'), ('findings', '製成時看到的事'))
        if native[key] != browser[key]
    ]
    for key, what in (('pieces', '紙版'), ('solids', '3D')):
        if sorted(native[key]) != sorted(browser[key]):
            problems.append(f'{what}的片不一樣')
            continue
        gaps = {name: furthest(name, rings, browser[key][name]) for name, rings in native[key].items()}
        worst = max(gaps, key=lambda name: gaps[name])
        print(f'  {what}的座標：{len(gaps)} 片，最多差 {gaps[worst]:.2g} 公釐（{worst}）')
        if gaps[worst] > TOLERANCE_MM:
            problems.append(f'{what}的座標差 {gaps[worst]:.2g} 公釐（{worst}），門檻是 {TOLERANCE_MM:g}')
    if [row['source'] for row in native['rows']] != [row['source'] for row in browser['rows']]:
        return [*problems, '零件表的列不一樣']
    for one, other in zip(native['rows'], browser['rows'], strict=True):
        for key, value in one.items():
            if key in LAST_DIGIT and value is not None and other[key] is not None:
                same = abs(value - other[key]) <= LAST_DIGIT[key] * 1.001
            else:
                same = value == other[key]
            if not same:
                problems.append(f'零件表 {one["source"]} 的 {key}：本機 {value}，瀏覽器 {other[key]}')
    weights = [sum(row['grams'] or 0 for row in each['rows']) for each in (native, browser)]
    print(f'  零件表：{len(native["rows"])} 列，合計重量 {weights[0]:.2f} 與 {weights[1]:.2f} 公克')
    return problems


def main(argv: list[str]) -> int:
    match argv:
        case ['measure', out]:
            Path(out).write_text(json.dumps(measure(), ensure_ascii=False), encoding='utf-8')
            return 0
        case ['compare', native, browser]:
            one, other = (json.loads(Path(each).read_text(encoding='utf-8')) for each in (native, browser))
            problems = compare(one, other)
            for problem in problems:
                print(f'  - {problem}')
            return 1 if problems else 0
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
