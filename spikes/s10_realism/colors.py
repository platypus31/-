"""顏色的色號：把設計檔裡的顏色（螢幕上的色值）對到色卡上的色號。

設計檔的顏色是色值（#rrggbb），只管螢幕上看起來的樣子。打樣要的是色卡上的色號（例如 Pantone 的色號），
所以每一個顏色要再帶一筆「色彩系統、色號、近似色值」：

    {"system": "示範色卡", "code": "D-023", "name": "亮橘", "hex": "#e4572e"}

色卡是一份 CSV，欄位是 system、code、name、hex。專案裡只放一份自己編的示範色卡
（swatches.example.csv），因為各家色票的對照表是有授權的資料，不能放進版本庫。
自己買的色票資料另外存成同樣格式的 CSV，放在 private/（不進版本庫），用這一支對：

    python -m spikes.s10_realism.colors private/我的色卡.csv

對法是在 CIE Lab 色彩空間裡找最近的一個（色差 ΔE*ab，一九七六年的算法）。ΔE 在 2 以內肉眼幾乎分不出來；
超過 5 就是色卡上沒有夠接近的顏色，要請人挑。螢幕上的顏色都是近似值，最後以實體色票為準。
"""

from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
EXAMPLE = HERE / 'swatches.example.csv'
FIELDS = ('system', 'code', 'name', 'hex')
HEX = re.compile(r'^#[0-9a-fA-F]{6}$')
CLOSE = 2.0  # ΔE 在這以內算同一個顏色
FAR = 5.0  # ΔE 超過這個就是色卡上沒有夠接近的


def read_swatches(path: Path) -> list[dict[str, Any]]:
    """讀一份色卡。欄位不對、色值寫錯、色號重複都會指出是第幾行，不會悄悄略過。"""
    problems: list[str] = []
    swatches: list[dict[str, Any]] = []
    seen: dict[tuple[str, str], int] = {}
    with path.open(encoding='utf-8-sig', newline='') as file:
        reader = csv.DictReader(file)
        missing = [field for field in FIELDS if field not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f'{path.name}：少了欄位 {"、".join(missing)}（要有 {"、".join(FIELDS)}）')
        for line, row in enumerate(reader, start=2):
            entry = {field: (row[field] or '').strip() for field in FIELDS}
            if not any(entry.values()):
                continue
            if not entry['system'] or not entry['code']:
                problems.append(f'第 {line} 行：system 與 code 都要填')
                continue
            if not HEX.match(entry['hex']):
                problems.append(f'第 {line} 行：色值要寫成 #rrggbb，現在是「{entry["hex"]}」')
                continue
            key = (entry['system'], entry['code'])
            if key in seen:
                problems.append(f'第 {line} 行：{entry["system"]} {entry["code"]} 和第 {seen[key]} 行重複')
                continue
            seen[key] = line
            entry['hex'] = entry['hex'].lower()
            entry['lab'] = lab(entry['hex'])
            swatches.append(entry)
    if problems:
        raise ValueError(f'{path.name}：\n  ' + '\n  '.join(problems))
    if not swatches:
        raise ValueError(f'{path.name}：一個顏色都沒有')
    return swatches


def lab(color: str) -> tuple[float, float, float]:
    """#rrggbb（sRGB）換成 CIE Lab（D65 光源）。"""
    linear = []
    for k in (1, 3, 5):
        value = int(color[k : k + 2], 16) / 255
        linear.append(value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4)
    r, g, b = linear
    xyz = (
        (0.4124564 * r + 0.3575761 * g + 0.1804375 * b) / 0.95047,
        0.2126729 * r + 0.7151522 * g + 0.0721750 * b,
        (0.0193339 * r + 0.1191920 * g + 0.9503041 * b) / 1.08883,
    )
    fx, fy, fz = (v ** (1 / 3) if v > 216 / 24389 else (24389 / 27 * v + 16) / 116 for v in xyz)
    return (116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz))


def delta_e(first: tuple[float, float, float], second: tuple[float, float, float]) -> float:
    return float(sum((a - b) ** 2 for a, b in zip(first, second, strict=True)) ** 0.5)


def nearest(color: str, swatches: list[dict[str, Any]]) -> dict[str, Any]:
    """色卡上最接近這個顏色的一格，加上色差。"""
    here = lab(color)
    best = min(swatches, key=lambda swatch: delta_e(here, swatch['lab']))
    return {
        'system': best['system'],
        'code': best['code'],
        'name': best['name'],
        'hex': best['hex'],
        'delta_e': round(delta_e(here, best['lab']), 1),
    }


def used(shoe: dict[str, Any]) -> dict[str, dict[str, list[str]]]:
    """設計檔的每一個配色用了哪些顏色，各用在哪幾個零件上。"""
    found: dict[str, dict[str, list[str]]] = {}
    for colorway_id, colorway in shoe['colorways'].items():
        colors = found.setdefault(f'{colorway_id} {colorway["name"]}', {})
        for part_id, chosen in colorway['assign'].items():
            part = shoe['parts'][part_id]
            colors.setdefault(chosen['color'].lower(), []).append(f'{part["label"]} {part["name"]}')
    return found


def match(shoe: dict[str, Any], swatches: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """每一個配色的每一個顏色對到哪一個色號。"""
    return {
        colorway: [
            {'color': color, 'parts': parts, **nearest(color, swatches)} for color, parts in colors.items()
        ]
        for colorway, colors in used(shoe).items()
    }


def main() -> None:
    card = Path(sys.argv[1]) if len(sys.argv) > 1 else EXAMPLE
    swatches = read_swatches(card)
    shoe = json.loads((HERE / 'runner.shoe.json').read_text(encoding='utf-8'))
    print(f'色卡：{card.name}（{len(swatches)} 色）')
    for colorway, rows in match(shoe, swatches).items():
        print(f'\n配色 {colorway}')
        for row in rows:
            note = (
                ''
                if row['delta_e'] <= CLOSE
                else '　←色卡上沒有夠接近的'
                if row['delta_e'] > FAR
                else '　←接近，請對實體色票'
            )
            parts = '、'.join(row['parts'][:3]) + ('…' if len(row['parts']) > 3 else '')
            print(
                f'  {row["color"]}  →  {row["system"]} {row["code"]} {row["name"]}'
                f'（{row["hex"]}，ΔE {row["delta_e"]:g}）{note}　{parts}'
            )


if __name__ == '__main__':
    main()
