"""正式模組和實驗程式的對照：設計檔放到鞋楦上的位置、零件的區域。

``shoemaker.shoe.space`` 與 ``shoemaker.shoe.regions`` 是照 ``spikes/common/design.py``、``parts.py`` 改寫的，
區域怎麼跨過中線換了一條規則（沿著中線兩兩配對）。這支指令把三份示範設計檔的每個點、每條線、
每個零件兩邊各算一次，差超過 1e-6（公釐、平方公釐）就以失敗結束。

    uv run --group spikes python -m spikes.parity.shoe
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import shapely

from shoemaker.last.charts import load
from shoemaker.shoe import read_shoe
from shoemaker.shoe.regions import part_edges, part_regions
from shoemaker.shoe.space import LastSpace
from spikes.common import charts as old_charts
from spikes.common import design as old_design
from spikes.common import parts as old_parts
from spikes.parity.geometry import LIMIT, ROOT, SIDES, gap
from spikes.s10_realism.assemble import Shoe3D, load_shoe

SHOES = (
    ('spikes/s2_last_charts/example.shoe.json', 'demo-a'),
    ('spikes/s10_realism/runner.shoe.json', 'demo-c'),
    ('spikes/s10_realism/runner-b.shoe.json', 'demo-c'),
)


def compare(path: Path, last: str) -> dict[str, tuple[int, float]]:
    """每一種東西比了幾個、最大差多少。"""
    shoe = read_shoe(path)
    new = LastSpace(load(ROOT / 'data' / 'lasts' / last), shoe)
    old = old_design.LastSpace(old_charts.load(ROOT / 'data' / 'lasts' / last)[2])
    found: dict[str, tuple[int, float]] = {}

    def check(what: str, value: float) -> None:
        count, worst = found.get(what, (0, 0.0))
        found[what] = (count + 1, max(worst, value))

    for point_id, point in shoe['points'].items():
        if 'inset' in point:  # 實驗程式沒有這種點；它的 beside 在下面另外比
            continue
        check('點在 3D 的位置（公釐）', gap(new.in_3d(point_id), old.in_3d(point)))
        for chart in new.charts_of(point_id):
            check('點在地圖上的位置（公釐）', gap(new.on_chart(point_id, chart), old.on_chart(point, chart)))
    for edge_id, edge in shoe['edges'].items():
        check('線在 3D 的折線（公釐）', gap(new.in_space(edge_id), old.in_space(shoe, edge_id)))
        for chart in new.charts.charts:
            if edge['on'] == chart or (edge['on'], chart) in old.line_uv:
                check(
                    '線在地圖上的折線（公釐）',
                    gap(new.on_map(edge_id, chart), old.on_map(shoe, edge_id, chart)),
                )
    for part_id, part in shoe['parts'].items():
        regions = part_regions(new, part_id)
        theirs = old_parts.loop_regions(old, shoe, part['boundary'])
        check('零件在哪幾張地圖上（不一樣是 1）', 0.0 if set(regions) == set(theirs) else 1.0)
        for chart, region in regions.items():
            other = shapely.Polygon(theirs[chart])
            check('零件的區域：沒有重疊的面積（平方公釐）', region.symmetric_difference(other).area)
            check('零件的區域：外框（公釐）', gap(np.array(region.bounds), np.array(other.bounds)))
    return found


def compare_edges_and_insets() -> dict[str, tuple[int, float]]:
    """零件真正的邊，以及往裡偏的點：驗證十的組裝程式才有的兩件事。"""
    shoe = load_shoe('runner.shoe.json')
    old = Shoe3D(shoe)
    new = LastSpace(load(ROOT / 'data' / 'lasts' / 'demo-c'), shoe)
    worst = 0.0
    count = 0
    for part_id in shoe['parts']:
        for chart, lines in part_edges(new, part_id).items():
            worst = max(worst, float(shapely.hausdorff_distance(lines, old.outline[part_id][chart])))
            count += 1
    found = {'零件真正的邊：兩邊最遠差多少（公釐）': (count, worst)}
    for line in ('front-center', 'back-center'):
        ts = np.linspace(0, 1, 101)
        differences = [
            gap(new.beside(line, float(t), 9.0, side), old.beside(side, line, float(t), 9.0))
            for side in SIDES
            for t in ts
        ]
        found[f'離 {line} 9 公釐的點（公釐）'] = (len(differences), max(differences))
    return found


def main() -> int:
    print('# 設計檔放到鞋楦上：正式模組和實驗程式的對照\n')
    print(f'門檻：差在 {LIMIT:g} 以內。')
    failed = False
    results = [(f'{Path(path).name}（{last}）', compare(ROOT / path, last)) for path, last in SHOES]
    results.append(('runner.shoe.json：邊與往裡偏的點', compare_edges_and_insets()))
    for name, found in results:
        print(f'\n## {name}\n\n| 比什麼 | 個數 | 最大的差 | |\n|---|---:|---:|---|')
        for what, (count, worst) in found.items():
            good = worst <= LIMIT
            failed = failed or not good
            print(f'| {what} | {count} | {worst:.3g} | {"通過" if good else "**超過門檻**"} |')
    print('\n**有結果超過門檻。**' if failed else '\n全部在門檻以內。')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
