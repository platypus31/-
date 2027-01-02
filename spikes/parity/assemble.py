"""正式模組和實驗程式的對照：鞋面的零件疊起來、長出厚度。

``shoemaker.assemble`` 是照 ``spikes/s10_realism/assemble.py`` 改寫的。這支指令把慢跑鞋的兩份設計檔、
每個配色方案的每個零件兩邊各做一次。頂點的編號順序兩邊不同，所以比的是「每個頂點到另一邊最近的頂點」。

    uv run --group spikes python -m spikes.parity.assemble

刻意不一樣的有四處：

- **楦底線與統口邊上的法線。** 實驗程式把楦底、楦頂面的三角形也平均進去，邊上的法線倒了約五十度，碰到
  楦底線的零件厚度長歪；正式的只用鞋面的三角形（``docs/spec/last-package.md`` 的「鞋面的法線」）。
  所以每個零件做兩次：一次換回實驗程式的法線，確認**其餘的做法**和實驗程式一樣（前面幾欄，有門檻）；
  一次用正式的法線，把差多少列在最後兩欄（只記錄，這是實驗程式的錯，不是要追上的目標）。
- 中線上的頂點：兩張地圖算出來的高度不同時，實驗程式用先算的那一邊，正式的取高的。
- 中線上多餘的頂點：設計檔把中線分成好幾段時，實驗程式在每個接點多放一個頂點；正式的只留鞋楦自己的頂點。
  接點本來就在直線小段上，外形不變，所以中線附近只確認「正式的每個頂點，實驗程式都有」。
- 切細的條件：實驗程式看「層次是 3 以上」，正式的看「底下有沒有別的片」，所以層次 2 的前掌側飾片現在也切細。
"""

from __future__ import annotations

import sys
from dataclasses import replace

import numpy as np
from scipy.spatial import cKDTree

from shoemaker.assemble.stack import Assembly
from shoemaker.last.charts import LastCharts, load
from shoemaker.mesh import closed_problems
from shoemaker.shoe.space import LastSpace
from spikes.parity.geometry import LIMIT, ROOT
from spikes.s10_realism.assemble import Shoe3D, load_shoe

CENTER_LIMIT = 0.02
"""中線上取高的那條規則，最多讓頂點移動這麼多（公釐）；超過就不是這條規則造成的。"""


def furthest(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """a 的每個頂點到 b 最近的頂點多遠。"""
    return np.asarray(cKDTree(b).query(a)[0])


def with_old_normals(last: LastCharts) -> LastCharts:
    """同一支鞋楦，鞋面的法線換成實驗程式的算法（整支鞋楦的三角形一起平均）。"""
    charts = {
        name: replace(chart, normals=last.normals[chart.vertices]) for name, chart in last.charts.items()
    }
    return replace(last, charts=charts)


def main() -> int:
    print('# 鞋面的零件：正式模組和實驗程式的對照\n')
    print(f'門檻：中線以外的頂點差在 {LIMIT:g} 公釐以內，中線上的在 {CENTER_LIMIT} 公釐以內；每一片都封閉。')
    print(
        '\n| 設計檔、配色、零件 | 中線以外（公釐） | 中線上（公釐） | 體積（相對差） | |'
        ' 用正式的法線：頂點最多移動（公釐） | 用正式的法線：體積（相對差） |'
    )
    print('|---|---:|---:|---:|---|---:|---:|')
    failed = False
    last = load(ROOT / 'data' / 'lasts' / 'demo-c')
    center = cKDTree(np.vstack([last.lines[name].points for name in ('front-center', 'back-center')]))
    for file in ('runner.shoe.json', 'runner-b.shoe.json'):
        for colorway in load_shoe(file)['colorways']:
            shoe = load_shoe(file)
            old = Shoe3D(shoe, colorway=colorway)
            for part_id, pad in old.extras['padding'].items():
                shoe['parts'][part_id]['padding'] = {'thickness': pad['peak'], 'reach': pad['reach']}
            thickness = {part: stock['thickness'] for part, stock in old.stock.items()}
            new = Assembly(LastSpace(with_old_normals(last), shoe), thickness)
            final = Assembly(LastSpace(last, shoe), thickness)
            for part_id in shoe['parts']:
                ours, theirs, corrected = new.part(part_id), old.part(part_id), final.part(part_id)
                # 兩次的網格是同一片，只有法線不同，所以頂點一個對一個
                moved = float(np.linalg.norm(corrected.points - ours.points, axis=1).max())
                sheet = new.sheet(part_id)
                split_finer = len(ours.points) > 2 * len(theirs.points)
                # 高度最多幾公釐，所以離中線 8 公釐以內才可能是中線上的頂點長出來的
                here = furthest(ours.points, theirs.points)
                there = furthest(theirs.points, ours.points)
                our_center = center.query(ours.points)[0] < 8
                their_center = center.query(theirs.points)[0] < 8
                both_sides = len(sheet.places) == 2
                away = float(there[~their_center].max(initial=0.0))
                near = 0.0
                if not split_finer:  # 切得比較細的那幾片，正式的多出來的頂點在實驗程式裡找不到對象
                    away = max(away, float(here[~our_center].max(initial=0.0)))
                    near = float(here[our_center].max(initial=0.0))
                good = (
                    away <= LIMIT
                    and near <= (CENTER_LIMIT if both_sides else LIMIT)
                    and closed_problems(ours.triangles) == []
                )
                failed = failed or not good
                note = '通過' if good else '**超過門檻**'
                print(
                    f'| {file} {colorway} {part_id} | {away:.2g} | {near:.2g} | '
                    f'{ours.volume() / theirs.volume() - 1:+.2g} | {note}'
                    f'{"（這一片現在切得比較細）" if split_finer else ""} | '
                    f'{moved:.2g} | {corrected.volume() / theirs.volume() - 1:+.2g} |'
                )
    print('\n**有結果超過門檻。**' if failed else '\n全部在門檻以內。')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
