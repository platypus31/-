#!/usr/bin/env python3
"""同一份設計在兩種環境（本機的 Python、瀏覽器裡的 Python）做出來的東西差多少。

    uv run python tools/core_parity.py measure 結果.json     量一份
    uv run python tools/core_parity.py compare 本機.json 瀏覽器.json

兩邊的函式庫版本不同，不可能逐位元組相同，所以用容差比。紙版檔案裡的座標只寫到千分之一公釐，直接比檔案看不出
小於它的差，也會在剛好進位的地方跳一格；這裡改成存到小數第 12 位再比，門檻照決策紀錄 0029 是 1e-6 公釐。

比的是：每一片紙版的外形與挖空、紙版上的設計線、每個實體的頂點與三角形、細節與鞋帶的 3D、零件表、
製成時看到的事、檔案清單。

紙版的外形照順序比（外形是一圈，順序就是形狀）。

設計線（車線、孔、上片的邊線）不能照順序比：一圈線從哪一點開始、幾條線誰先誰後，各版本的幾何函式庫不同。
所以一片、一種地比：兩邊的線合起來是不是同一批線（每一邊的每個點到另一邊的線的距離都在門檻以內），
總長是不是相同；兩邊的圓是不是一個對一個、圓心在門檻以內、半徑相同。

實體不能照編號比。零件是拿幾何函式庫把地圖切開、再把切出來的小塊分成三角形做出來的；小塊誰先誰後、
一個小四邊形用哪一條對角線，各版本的函式庫不同。量到過的：兩邊的點完全相同，有兩對相鄰的頂點編號
對調，另有一個約 0.3 公釐的四邊形對角線不同。那都不是形狀不同，所以這樣比：

1. 替每個頂點在另一邊找到它：要一對一，距離在門檻以內。
2. 把三角形換成另一邊的編號。只有一邊有的三角形，兩邊各自圍起來的邊界要相同（方向也相同）：
   也就是同一批點、同一塊範圍，只是裡面分成三角形的分法不同。
3. 分法不同的地方只能是零星的小塊：它們的面積不能超過整個表面的 ``SPLIT_SHARE``。沒有這一條，
   整個面都不一樣的時候第 2 條會空洞地成立（封閉的面沒有邊界，兩邊的邊界都是空的）。
4. 分法不同的影響用體積量：兩邊的體積差不能超過 ``VOLUME_RATIO``。

由 ``tools/core-in-browser.mjs`` 呼叫；它在瀏覽器的 Python 裡跑的 ``measure`` 就是這一支。
"""

import json
import sys
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np
import shapely
from scipy.spatial import cKDTree

from shoemaker.assemble.lace import Lace, lace
from shoemaker.assemble.stack import Assembly
from shoemaker.assemble.trim import Trim, trim
from shoemaker.catalog import read_files
from shoemaker.last.charts import load as load_last
from shoemaker.pack import patterns
from shoemaker.pack.draft import bound_last, draft
from shoemaker.pack.marks import MARK_LAYERS, Marker
from shoemaker.pack.patterns import Marks
from shoemaker.pack.preflight import preflight
from shoemaker.paths import repo_root
from shoemaker.shoe import read_shoe
from shoemaker.shoe.details import design_marks
from shoemaker.shoe.space import LastSpace

TOLERANCE_MM = 1e-6
"""決策紀錄 0029 的門檻。"""
SPLIT_SHARE = 1e-3
"""一個實體的表面，分成三角形的分法可以有多少和另一邊不同（面積的比例）。量到的是十萬分之一左右。"""
VOLUME_RATIO = 1e-6
"""同一個實體兩邊的體積可以差多少（比例）。這不是座標的門檻，是「同一塊範圍換一種分法」影響的上限：
重量是體積乘密度，零件表的重量捨入到 0.01 公克，這個比例連最重的零件都動不到最後一位。"""
LAST_DIGIT = {'area_cm2': 0.01, 'volume_cm3': 0.001, 'grams': 0.01, 'length_mm': 0.1}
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
    details = design_marks(space)
    holes: dict[str, list[Any]] = {}
    for each in details.values():
        holes.setdefault(each.part, []).extend(each.holes)
    assembly = Assembly(space, preflight(shoe, last, read_files()).thickness, holes)
    solids = {part_id: assembly.part(part_id) for part_id in sorted(shoe['parts'])}
    trims: dict[str, Trim | Lace] = {
        name: trim(assembly, found, shoe['details'][name]) for name, found in details.items()
    }
    trims['lace'] = lace(assembly, details, float(shoe['lace']['width']), float(shoe['lace']['thickness']))
    marker = Marker(space, details, assembly.regions)
    marks = {
        piece.name: _listed(marker.marks(piece, piece.source.removeprefix('parts.')))
        for piece in cut
        if piece.source.startswith('parts.')
    }
    return {
        'files': sorted(made.files),
        'findings': list(made.findings),
        'rows': json.loads(made.files['bom.json'])['rows'],
        'pieces': {
            piece.name: [piece.outline.tolist(), *(hole.tolist() for hole in piece.holes)] for piece in cut
        },
        'marks': {name: found for name, found in marks.items() if found},
        'solids': {part_id: [solid.points.tolist()] for part_id, solid in solids.items()},
        'faces': {part_id: solid.triangles.tolist() for part_id, solid in solids.items()},
        'trims': {
            name: made.points[made.triangles].reshape(-1, 9).tolist()
            for name, made in trims.items()
            if len(made.triangles)
        },
    }


def _listed(marks: Marks) -> dict[str, Any]:
    """一片紙版的設計線，照種類分：每條線的點、每個圓的圓心與半徑。"""
    found: dict[str, Any] = {}
    for layer in MARK_LAYERS:
        lines = [
            (np.vstack([line.path, line.path[:1]]) if line.closed else line.path).tolist()
            for line in marks.lines
            if line.layer == layer
        ]
        circles = [[*circle.center, circle.radius] for circle in marks.circles if circle.layer == layer]
        if lines or circles:
            found[layer] = {'lines': lines, 'circles': circles}
    return found


def mark_gap(name: str, one: dict[str, Any], other: dict[str, Any]) -> float:
    """同一片、同一種設計線，兩邊最多差多少（公釐）。不是同一批東西就直接說。"""
    worst = 0.0
    if len(one['circles']) != len(other['circles']) or bool(one['lines']) != bool(other['lines']):
        raise SystemExit(f'{name} 兩邊的設計線不是同一批')
    if one['circles']:
        mine, theirs = np.array(one['circles']), np.array(other['circles'])
        distance, nearest = cKDTree(theirs[:, :2]).query(mine[:, :2])
        if len(set(nearest.tolist())) != len(mine) or not np.array_equal(mine[:, 2], theirs[nearest, 2]):
            raise SystemExit(f'{name} 兩邊的圓對不起來')
        worst = float(distance.max())
    if one['lines']:
        drawn, same = (shapely.MultiLineString(each['lines']) for each in (one, other))
        worst = max(worst, float(shapely.hausdorff_distance(drawn, same)), abs(drawn.length - same.length))
    return worst


def trim_gap(name: str, one: list[Any], other: list[Any]) -> float:
    """同一筆細節（或鞋帶）的 3D，兩邊最多差多少（公釐）。

    一個三角形換成九個數字：重心，加上兩條邊的外積開根號之後的大小與方向，再加上三個角離重心的遠近。
    從哪個角開始不影響它們，翻面、變形、搬走都會。幾個三角形疊在同一個位置也沒關係：比的是
    「這邊的每一個，那邊都有一個一樣的」，兩個方向都比，個數也要相同。
    """
    if len(one) != len(other):
        raise SystemExit(f'{name} 兩邊的三角形不一樣多')

    def signature(rows: list[Any]) -> Any:
        corners = np.array(rows, dtype=float).reshape(-1, 3, 3)
        middle = corners.mean(axis=1)
        around = np.sort(np.linalg.norm(corners - middle[:, None], axis=2), axis=1)
        turned = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
        size = np.maximum(np.sqrt(np.linalg.norm(turned, axis=1, keepdims=True)), 1e-3)
        return np.hstack([middle, turned / size, around])

    mine, theirs = signature(one), signature(other)
    return max(float(cKDTree(a).query(b)[0].max()) for a, b in ((mine, theirs), (theirs, mine)))


def furthest(name: str, one: list[Any], other: list[Any]) -> float:
    """兩邊同一組座標最多差多少。點數不一樣就是形狀不一樣，直接說。"""
    if [len(ring) for ring in one] != [len(ring) for ring in other]:
        raise SystemExit(f'{name} 兩邊的點數不一樣')
    return max(float(np.abs(np.array(a) - np.array(b)).max()) for a, b in zip(one, other, strict=True))


def _turned(triangles: Any) -> set[tuple[int, ...]]:
    """每個三角形轉到編號最小的角在最前面（方向不變），方便比是不是同一個。"""
    rows = np.asarray(triangles, dtype=np.int64).reshape(-1, 3)
    first = rows.argmin(axis=1)
    turned = np.stack([rows[np.arange(len(rows)), (first + k) % 3] for k in range(3)], axis=1)
    return set(map(tuple, turned.tolist()))


def _rim(triangles: set[tuple[int, ...]]) -> set[tuple[int, int]]:
    """一批三角形圍起來的邊界（有方向的邊）：裡面的邊正反各出現一次，互相抵掉。"""
    edges = {(face[k], face[(k + 1) % 3]) for face in triangles for k in range(3)}
    return {(a, b) for a, b in edges if (b, a) not in edges}


def _area(points: Any, triangles: Any) -> float:
    corners = points[np.asarray(triangles, dtype=np.int64).reshape(-1, 3)]
    return float(
        np.linalg.norm(np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]), axis=1).sum()
        / 2
    )


def _volume(points: Any, triangles: Any) -> float:
    corners = points[np.asarray(triangles, dtype=np.int64).reshape(-1, 3)]
    return float(np.einsum('ij,ij->i', corners[:, 0], np.cross(corners[:, 1], corners[:, 2])).sum() / 6)


class SolidGap(NamedTuple):
    """兩邊的同一個實體差多少，不看頂點的先後。"""

    points_mm: float
    """頂點最多差多少公釐。"""
    renumbered: int
    """有幾個頂點在兩邊的編號不同（只是說明，不算問題）。"""
    odd: int
    """有幾個三角形只有一邊有（換成同一套編號之後；方向相反的也算）。"""
    same_patches: bool
    """只有一邊有的那些三角形，兩邊圍起來的是不是同一塊範圍。"""
    split_share: float
    """只有一邊有的那些三角形佔整個表面多少（面積的比例，取兩邊比較大的）。"""
    volume_ratio: float
    """體積差多少（比例）。"""


def solid_gap(name: str, one: dict[str, Any], other: dict[str, Any]) -> SolidGap:
    a = np.array(one['solids'][name][0], dtype=float).reshape(-1, 3)
    b = np.array(other['solids'][name][0], dtype=float).reshape(-1, 3)
    if a.shape != b.shape:
        raise SystemExit(f'{name} 兩邊的點數不一樣')
    gap, partner = cKDTree(b).query(a)
    if len(np.unique(partner)) != len(partner):
        raise SystemExit(f'{name} 有兩個頂點對到另一邊的同一個頂點，兩邊不是同一批點')
    mine = np.asarray(one['faces'][name], dtype=np.int64).reshape(-1, 3)
    here, there = _turned(partner[mine]), _turned(other['faces'][name])
    volumes = _volume(a, mine), _volume(b, other['faces'][name])
    return SolidGap(
        float(gap.max()),
        int((partner != np.arange(len(a))).sum()),
        len(here ^ there),
        _rim(here - there) == _rim(there - here),
        max(_area(b, sorted(here - there)), _area(b, sorted(there - here)))
        / max(_area(b, sorted(there)), 1e-12)
        if here ^ there
        else 0.0,
        abs(volumes[0] - volumes[1]) / max(abs(volumes[0]), 1e-12),
    )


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
        note = ''
        if key == 'solids':
            found = {name: solid_gap(name, native, browser) for name in native[key]}
            gaps = {name: each.points_mm for name, each in found.items()}
            moved = [name for name, each in found.items() if each.renumbered]
            if moved:
                note = f'；{len(moved)} 片的頂點在兩邊排的先後不同（同一批點）：{"、".join(moved)}'
            split = [
                f'{name} {each.odd} 個（佔表面 {each.split_share:.1g}）'
                for name, each in found.items()
                if each.odd and each.same_patches
            ]
            if split:
                note += f'；同一塊範圍分成三角形的分法不同：{"、".join(split)}'
            problems += [
                f'3D的三角形接法不一樣（{name}）：有 {each.odd} 個只有一邊有，圍起來的不是同一塊範圍'
                for name, each in found.items()
                if not each.same_patches
            ]
            problems += [
                f'3D的三角形接法不一樣（{name}）：分法不同的地方佔表面的 {each.split_share:.2g}，'
                f'門檻是 {SPLIT_SHARE:g}'
                for name, each in found.items()
                if each.same_patches and each.split_share > SPLIT_SHARE
            ]
            heavy = max(found, key=lambda name: found[name].volume_ratio)
            note += f'；體積最多差 {found[heavy].volume_ratio:.2g}（比例，{heavy}）'
            if found[heavy].volume_ratio > VOLUME_RATIO:
                problems.append(
                    f'3D的體積差 {found[heavy].volume_ratio:.2g}（比例，{heavy}），門檻是 {VOLUME_RATIO:g}'
                )
        else:
            gaps = {name: furthest(name, rings, browser[key][name]) for name, rings in native[key].items()}
        worst = max(gaps, key=lambda name: gaps[name])
        print(f'  {what}的座標：{len(gaps)} 片，最多差 {gaps[worst]:.2g} 公釐（{worst}）{note}')
        if gaps[worst] > TOLERANCE_MM:
            problems.append(f'{what}的座標差 {gaps[worst]:.2g} 公釐（{worst}），門檻是 {TOLERANCE_MM:g}')
    ours, theirs = native.get('marks', {}), browser.get('marks', {})
    if {name: sorted(layers) for name, layers in ours.items()} != {
        name: sorted(layers) for name, layers in theirs.items()
    }:
        problems.append('有設計線的片或種類不一樣')
    elif ours:
        gaps = {
            f'{name} 的 {layer}': mark_gap(f'{name} 的 {layer}', found, theirs[name][layer])
            for name, layers in ours.items()
            for layer, found in layers.items()
        }
        worst = max(gaps, key=lambda name: gaps[name])
        lines = sum(len(found['lines']) for layers in ours.values() for found in layers.values())
        circles = sum(len(found['circles']) for layers in ours.values() for found in layers.values())
        print(
            f'  設計線：{len(ours)} 片，{lines} 條線、{circles} 個圓，最多差 {gaps[worst]:.2g} 公釐（{worst}）'
        )
        if gaps[worst] > TOLERANCE_MM:
            problems.append(f'設計線的位置差 {gaps[worst]:.2g} 公釐（{worst}），門檻是 {TOLERANCE_MM:g}')
    ours, theirs = native.get('trims', {}), browser.get('trims', {})
    if sorted(ours) != sorted(theirs):
        problems.append('有 3D 的細節不一樣')
    elif ours:
        gaps = {name: trim_gap(name, found, theirs[name]) for name, found in ours.items()}
        worst = max(gaps, key=lambda name: gaps[name])
        count = sum(map(len, ours.values()))
        print(
            f'  細節與鞋帶的 3D：{len(ours)} 筆，{count} 個三角形，最多差 {gaps[worst]:.2g} 公釐（{worst}）'
        )
        if gaps[worst] > TOLERANCE_MM:
            problems.append(f'細節的 3D 差 {gaps[worst]:.2g} 公釐（{worst}），門檻是 {TOLERANCE_MM:g}')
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
