"""正式模組和實驗程式的對照：鞋面的零件疊起來、長出厚度。

``shoemaker.assemble`` 是照 ``spikes/s10_realism/assemble.py`` 改寫的。這支指令把慢跑鞋的兩份設計檔、
每個配色方案的每個零件兩邊各做一次。

    uv run --group spikes python -m spikes.parity.assemble

**比的是高度的規則，不是網格。** 在實驗程式切出來的每個頂點的位置上，兩邊各問一次「底下疊了多高」
「泡棉多厚」，差在門檻以內；做出來的每一片都封閉。網格本身刻意不同，所以體積只記錄、不設門檻：

- **切法。** 實驗程式每一片各切各的，兩片的三角形對不上，上面那片會從三角形中間穿進下面那片
  （鞋舌標穿進鞋舌 0.18 公釐）。正式的整雙一起切，斜坡與泡棉的圓角也多切幾刀。
- **楦底線與統口邊上的法線。** 實驗程式把楦底、楦頂面的三角形也平均進去，邊上的法線倒了約五十度，碰到
  楦底線的零件厚度長歪；正式的只用鞋面的三角形（``docs/spec/last-package.md`` 的「鞋面的法線」）。
  為了分開看，體積列兩欄：換回舊法線的（只剩切法不同，最多 3%），和正式的。
- 中線上的頂點：兩張地圖算出來的高度不同時，實驗程式用先算的那一邊，正式的取高的。
"""

from __future__ import annotations

import sys
from dataclasses import replace

from shoemaker.assemble.stack import Assembly
from shoemaker.last.charts import LastCharts, load
from shoemaker.mesh import closed_problems
from shoemaker.shoe.space import LastSpace
from spikes.parity.geometry import LIMIT, ROOT, gap
from spikes.s10_realism.assemble import Shoe3D, load_shoe


def with_old_normals(last: LastCharts) -> LastCharts:
    """同一支鞋楦，鞋面的法線換成實驗程式的算法（整支鞋楦的三角形一起平均）。"""
    charts = {
        name: replace(chart, normals=last.normals[chart.vertices]) for name, chart in last.charts.items()
    }
    return replace(last, charts=charts)


def main() -> int:
    print('# 鞋面的零件：正式模組和實驗程式的對照\n')
    print(
        f'門檻：同一個位置上的高度差在 {LIMIT:g} 公釐以內；每一片都封閉。體積只記錄（切法與法線刻意不同）。'
    )
    print(
        '\n| 設計檔、配色、零件 | 底下疊了多高（公釐） | 泡棉（公釐） | |'
        ' 體積的相對差：舊法線 | 體積的相對差：正式的 |'
    )
    print('|---|---:|---:|---|---:|---:|')
    failed = False
    last = load(ROOT / 'data' / 'lasts' / 'demo-c')
    for file in ('runner.shoe.json', 'runner-b.shoe.json'):
        for colorway in load_shoe(file)['colorways']:
            shoe = load_shoe(file)
            old = Shoe3D(shoe, colorway=colorway)
            for part_id, pad in old.extras['padding'].items():
                shoe['parts'][part_id]['padding'] = {'thickness': pad['peak'], 'reach': pad['reach']}
            thickness = {part: stock['thickness'] for part, stock in old.stock.items()}
            leaning = Assembly(LastSpace(with_old_normals(last), shoe), thickness)
            new = Assembly(LastSpace(last, shoe), thickness)
            for part_id in shoe['parts']:
                below, foam = 0.0, 0.0
                for side in new.regions[part_id]:
                    uv = old.part_flat(part_id, side).reshape(-1, 2)
                    below = max(below, gap(new.under(part_id, side, uv), old.under(part_id, side, uv)))
                    foam = max(foam, gap(new.padding(part_id, side, uv), old.padding(part_id, side, uv)))
                solid, theirs = new.part(part_id), old.part(part_id).volume()
                good = below <= LIMIT and foam <= LIMIT and closed_problems(solid.triangles) == []
                failed = failed or not good
                print(
                    f'| {file} {colorway} {part_id} | {below:.2g} | {foam:.2g} | '
                    f'{"通過" if good else "**超過門檻**"} | '
                    f'{leaning.part(part_id).volume() / theirs - 1:+.2g} | {solid.volume() / theirs - 1:+.2g} |'
                )
    print('\n**有結果超過門檻。**' if failed else '\n全部在門檻以內。')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
