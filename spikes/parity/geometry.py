"""正式模組和實驗程式的對照：網格、攤平、楦面地圖。

階段 1a 把 ``spikes/common/`` 的做法改寫成正式的製成核心（``python/shoemaker/``）。改寫不是搬檔案：
合併頂點的方法換了、攤平走到最低點的方法換了、查表不再借用畫圖函式庫。這支指令在三支示範鞋楦上
把兩邊各跑一次，確認該一樣的地方差在 1e-6 公釐以內，並把刻意不一樣的地方另外列出來。

    uv run --group spikes python -m spikes.parity.geometry

印出來的是 Markdown 的表格（CI 會貼到執行摘要）。有任何一項超過門檻就以失敗結束。
只有 ``spikes/`` 可以同時引用兩邊；正式程式不引用 ``spikes/``（``lint-imports`` 擋著）。
"""

from __future__ import annotations

import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import shapely

from shoemaker import flatten as new_flatten
from shoemaker import mesh as new_mesh
from shoemaker.last import charts as new_charts
from spikes.common import charts as old_charts
from spikes.common import flatten as old_flatten
from spikes.common import mesh as old_mesh
from spikes.s10_realism.assemble import flat_triangles, vertex_normals

ROOT = Path(__file__).resolve().parents[2]
LASTS = ('demo-a', 'demo-b', 'demo-c')
SIDES = ('lateral', 'medial')

LIMIT = 1e-6
"""該一樣的結果最多差這麼多：長度是公釐，比值是相對值。"""

WELD = 1e-6
"""驗證十合併零件頂點用的距離。"""

POINTS = 10_000

REST_ROUNDS = 1200
"""實驗程式的攤平要走這麼多輪，示範鞋楦的半面才真的不動（它平常一兩百輪就停）。"""

Floats = np.ndarray
Ints = np.ndarray


@dataclass
class Report:
    """一支鞋楦的對照結果：要過門檻的、只記錄的、花的時間。"""

    checked: list[tuple[str, float, str]] = field(default_factory=list)
    noted: list[tuple[str, str]] = field(default_factory=list)
    timed: list[tuple[str, float, float]] = field(default_factory=list)

    def check(self, what: str, value: float, unit: str = '公釐') -> None:
        self.checked.append((what, float(value), unit))

    def note(self, what: str, value: str) -> None:
        self.noted.append((what, value))

    def time(self, what: str, new: float, old: float) -> None:
        self.timed.append((what, new, old))

    def failures(self) -> list[str]:
        return [what for what, value, _ in self.checked if not value <= LIMIT]


def gap(a: Floats, b: Floats) -> float:
    """兩個陣列最大的差；形狀不一樣就是無限大。"""
    if a.shape != b.shape:
        return float('inf')
    return float(np.abs(np.asarray(a, dtype=float) - np.asarray(b, dtype=float)).max()) if a.size else 0.0


def misfit(a: Floats, b: Floats) -> float:
    """平面上的兩組點，整片旋轉、平移到最接近之後，最遠的一點還差多少（不准鏡射）。"""
    a, b = a - a.mean(axis=0), b - b.mean(axis=0)
    angle = np.arctan2((a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]).sum(), (a * b).sum())
    turn = np.array([[np.cos(angle), np.sin(angle)], [-np.sin(angle), np.cos(angle)]])
    return float(np.linalg.norm(a @ turn - b, axis=1).max())


def mismatches(a: Ints, b: Ints) -> float:
    """兩個整數陣列有幾個位置不一樣；形狀不一樣就是無限大。"""
    return float((a != b).sum()) if a.shape == b.shape else float('inf')


def clock[Result](call: Callable[[], Result]) -> tuple[Result, float]:
    """執行一次，回傳結果與花的秒數。"""
    started = time.perf_counter()
    result = call()
    return result, time.perf_counter() - started


# ── 讀檔 ──────────────────────────────────────────────────────────────────────


def compare_loading(report: Report, folder: Path) -> tuple[new_charts.LastCharts, old_charts.LastCharts]:
    (vertices, triangles, old), old_seconds = clock(lambda: old_charts.load(folder))
    new, new_seconds = clock(lambda: new_charts.load(folder))
    report.time('讀一個鞋楦套件（正式的多了指紋與形狀的檢查）', new_seconds, old_seconds)
    report.check('讀檔：鞋楦的頂點', gap(new.vertices, vertices))
    report.check('讀檔：鞋楦的三角形（不一樣的個數）', mismatches(new.triangles, triangles), '個')
    report.check(
        '讀檔：每個頂點的法線', gap(new.normals, vertex_normals(vertices, triangles)), '（單位向量）'
    )
    for side in SIDES:
        a, b = new.charts[side], old.charts[side]
        report.check(f'讀檔：{side} 地圖的座標', max(gap(a.uv, b.uv), gap(a.points, b.points)))
        report.check(f'讀檔：{side} 的通用座標', gap(a.shared, b.shared), '（通用座標）')
        report.check(
            f'讀檔：{side} 地圖的三角形與頂點（不一樣的個數）',
            mismatches(a.triangles, b.triangles) + mismatches(a.vertices, b.vertices),
            '個',
        )
    for name, line in old.lines.items():
        report.check(
            f'讀檔：基準線 {name}',
            max(gap(new.lines[name].t, line.t), mismatches(new.lines[name].vertices, line.vertices)),
            '（比例）',
        )
    report.check(
        '帶號體積（相對差）',
        abs(
            new_mesh.signed_volume(new.vertices, new.triangles) / old_mesh.signed_volume(vertices, triangles)
            - 1
        ),
        '相對',
    )
    both_closed = not new_mesh.closed_problems(new.triangles) and not old_mesh.closed_problems(triangles)
    report.check('封閉檢查：兩邊都說鞋楦是封閉的', 0.0 if both_closed else float('inf'), '')
    return new, old


# ── 焊接與邊界 ────────────────────────────────────────────────────────────────


def compare_weld(report: Report, label: str, soup: Floats) -> None:
    """同一堆互不相干的三角形，兩邊各自合併頂點，再各自找邊界。"""
    triangles = np.arange(len(soup), dtype=np.int64).reshape(-1, 3)
    (old_vertices, old_triangles, old_remap), old_seconds = clock(
        lambda: old_mesh.weld(soup, triangles, WELD)
    )
    welded, new_seconds = clock(lambda: new_mesh.weld(soup, triangles, WELD))
    report.time(f'焊接：{label}（{len(triangles)} 個三角形）', new_seconds, old_seconds)
    if len(welded.vertices) == len(old_vertices):
        report.check(f'焊接：{label}，頂點', gap(welded.vertices, old_vertices))
        report.check(
            f'焊接：{label}，三角形（不一樣的個數）', mismatches(welded.triangles, old_triangles), '個'
        )
        report.check(
            f'焊接：{label}，新舊編號的對照（不一樣的個數）', mismatches(welded.remap, old_remap), '個'
        )
        report.check(
            f'邊界環：{label}（兩邊不一樣就是 1）',
            0.0
            if new_mesh.boundary_loops(welded.triangles) == old_mesh.boundary_loops(old_triangles)
            else 1.0,
            '',
        )
        return
    # 頂點數不同：實驗程式把座標量化到格子再比對，剛好落在格線兩側的點不會合併。
    # 正式的做法真的比距離，所以只會合併得更多；確認「實驗程式合併的，正式的也都合併了」。
    groups = np.full(len(old_vertices), -1, dtype=np.int64)
    groups[old_remap] = welded.remap
    coarser = bool((groups[old_remap] == welded.remap).all())
    report.check(f'焊接：{label}，實驗程式合併的頂點正式的也都合併了', 0.0 if coarser else float('inf'), '')
    report.check(
        f'焊接：{label}，同一個角在兩邊的位置', gap(welded.vertices[welded.remap], old_vertices[old_remap])
    )
    old_loops = len(old_mesh.boundary_loops(old_triangles))
    new_loops = len(new_mesh.boundary_loops(welded.triangles))
    report.note(
        f'焊接：{label}',
        f'實驗程式留下 {len(old_vertices)} 個頂點、{old_loops} 圈邊界；正式的是 {len(welded.vertices)} 個、'
        f'{new_loops} 圈。多出來的 {len(old_vertices) - len(welded.vertices)} 個是量化到格子時漏掉、'
        '其實重合的頂點（裂縫）',
    )


def part_like_soup(chart: old_charts.Chart, lookup: old_charts.ChartLookup) -> Floats:
    """像零件一樣從地圖上切一塊下來：一個歪的橢圓和地圖的交集，切成互不相干的三角形，再換到 3D。"""
    low, high = chart.uv.min(axis=0), chart.uv.max(axis=0)
    center, size = (low + high) / 2, (high - low) / 2
    angle = np.linspace(0, 2 * np.pi, 96, endpoint=False)
    ring = center + np.stack([0.55 * size[0] * np.cos(angle), 0.8 * size[1] * np.sin(angle + 0.3)], axis=1)
    flat = flat_triangles(chart, shapely.Polygon(ring))
    return lookup.to_3d_many(flat.reshape(-1, 2))


# ── 攤平 ──────────────────────────────────────────────────────────────────────


def compare_flatten(report: Report, label: str, vertices: Floats, triangles: Ints) -> None:
    loop = np.array(new_mesh.boundary_loops(triangles)[0])
    far = int(loop[np.argmax(np.linalg.norm(vertices[loop] - vertices[loop[0]], axis=1))])
    pins = (int(loop[0]), far)

    old_start = old_flatten.lscm(vertices, triangles, pins)
    report.check(
        f'攤平：{label}，保角的起點', gap(new_flatten.conformal(vertices, triangles, pins), old_start)
    )
    usual, old_seconds = clock(lambda: old_flatten.arap(vertices, triangles, old_start))
    # 兩邊最小化同一個能量，停下來的條件不同：實驗程式看能量，還差一截就停了。所以讓它多走很多輪，
    # 真的不動了再比；整片可以轉動而能量不變，先轉到同一個方向
    old_result = old_flatten.arap(vertices, triangles, old_start, max_iterations=REST_ROUNDS, tolerance=-1.0)
    new_result, new_seconds = clock(lambda: new_flatten.flatten(vertices, triangles, pins))
    report.time(
        f'攤平：{label}（{len(vertices)} 個頂點，{new_result.iterations} 輪）', new_seconds, old_seconds
    )
    report.check(
        f'攤平：{label}，座標（實驗程式多走到 {REST_ROUNDS} 輪，轉到同一個方向再比）',
        misfit(new_result.positions, old_result.uv),
    )
    report.note(
        f'攤平：{label}，停下來的地方',
        f'正式的 {new_result.iterations} 輪，最後一輪移動 {new_result.moved:.1g} 公釐；實驗程式照原本的條件 '
        f'{usual.iterations} 輪就停，離不動的位置還有 {misfit(usual.uv, old_result.uv):.2g} 公釐',
    )

    old_report = old_flatten.report(vertices, triangles, old_result.uv)
    new_report = new_flatten.distortion(vertices, triangles, new_result.positions)
    report.check(
        f'誤差報告：{label}，每條邊與每個三角形的比值',
        max(
            gap(new_report.edge_ratio, old_report.edge_ratio),
            gap(new_report.stretch_max, old_report.stretch_max),
            gap(new_report.stretch_min, old_report.stretch_min),
            gap(new_report.area_ratio, old_report.area_ratio),
        ),
        '相對',
    )
    old_summary = old_report.summary()
    new_summary = new_report.summary()
    worst = max(abs(getattr(new_summary, key) - value) for key, value in old_summary.items())
    report.check(f'誤差報告：{label}，摘要的每一個數字', worst, '相對')
    report.note(
        f'攤平：{label}',
        f'邊長最多差 {new_summary.edge_strain_max:.2%}，翻面 {new_summary.flipped} 個；'
        f'{"已" if new_result.converged else "沒有"}在輪數用完前穩定',
    )


# ── 查表 ──────────────────────────────────────────────────────────────────────


def compare_lookup(report: Report, side: str, chart: new_charts.Chart, old_chart: old_charts.Chart) -> None:
    (new, build_seconds) = clock(lambda: new_charts.ChartLookup(chart))
    old = old_charts.ChartLookup(old_chart)
    rng = np.random.default_rng(20270102)
    picked = rng.integers(0, len(chart.triangles), POINTS)
    weights = rng.dirichlet((1.0, 1.0, 1.0), POINTS)
    uv = np.einsum('ij,ijk->ik', weights, chart.uv[chart.triangles[picked]])

    old_first, first_seconds = clock(lambda: old.to_3d_many(uv))
    old_points, old_seconds = clock(lambda: old.to_3d_many(uv))
    new_points, new_seconds = clock(lambda: new.to_3d_many(uv))
    report.time(
        f'查表：{side}，{POINTS} 個點換成 3D（實驗程式第二次呼叫，三角形的索引已經建好）',
        new_seconds,
        old_seconds,
    )
    report.time(
        f'查表：{side}，準備（正式的在建立時、實驗程式在第一次呼叫時）',
        build_seconds,
        first_seconds - old_seconds,
    )
    _, slow_seconds = clock(lambda: [old.by_uv.locate(point) for point in uv[:500]])
    report.time(
        f'查表：{side}，{POINTS} 個點，對照實驗程式自己的逐點查找（用 500 個點推算）',
        new_seconds,
        slow_seconds * POINTS / 500,
    )

    report.check(f'查表：{side}，地圖換成 3D', max(gap(new_points, old_points), gap(old_first, old_points)))
    report.check(
        f'查表：{side}，地圖換成通用座標', gap(new.to_shared_many(uv), old.to_shared_many(uv)), '（通用座標）'
    )
    report.check(
        f'查表：{side}，地圖上內插法線',
        gap(new.values_many(uv, chart.normals), old.values_many(uv, chart.normals)),
        '（單位向量）',
    )
    shared = old.to_shared_many(uv)
    report.check(
        f'查表：{side}，通用座標換回地圖', gap(new.from_shared_many(shared), old.from_shared_many(shared))
    )
    found = new.locate_3d(new_points)
    report.check(f'查表：{side}，3D 找回地圖（正式的才有；和出發的點比）', gap(new.mix(found, chart.uv), uv))

    # ── 查找的方法換了之後不一樣的地方（只記錄；位置仍然要一樣）──
    finder = old._finders['uv']  # 實驗程式沒有公開的取法；第一次查過之後才有
    edges = new_mesh.unique_edges(chart.triangles)
    for what, points, expected in (
        ('三角形的邊的中點', chart.uv[edges].mean(axis=1), chart.points[edges].mean(axis=1)),
        ('三角形的頂點', chart.uv, chart.points),
    ):
        located = new.locate(points)
        theirs = np.asarray(finder(points[:, 0], points[:, 1]))
        report.check(
            f'邊上的點：{side}，{what}換成 3D',
            max(gap(new.to_3d_many(points), old.to_3d_many(points)), gap(new.to_3d_many(points), expected)),
        )
        report.note(
            f'邊上的點：{side}，{what}（{len(points)} 個）',
            f'畫圖函式庫有 {int((theirs < 0).sum())} 個說找不到（實驗程式再逐點找一次），'
            f'有 {int(((theirs >= 0) & (theirs != located.triangle)).sum())} 個選了另一個三角形；'
            '正式的一律選編號最小的，沒有找不到的',
        )

    ring = np.array(new_mesh.boundary_loops(chart.triangles)[0])
    start, end = chart.uv[ring], chart.uv[np.roll(ring, -1)]
    outward = np.stack([(end - start)[:, 1], -(end - start)[:, 0]], axis=1)
    outward /= np.linalg.norm(outward, axis=1, keepdims=True)
    for push in (1e-7, 5e-4, 0.5, 5.0):
        outside = (start + end) / 2 + outward * push
        located = new.locate(outside)
        nearest = new.mix(located, chart.points)
        extrapolated, raised = [], 0
        for index, point in enumerate(outside):
            try:
                extrapolated.append(float(np.linalg.norm(old.to_3d_many(point[None])[0] - nearest[index])))
            except ValueError:
                raised += 1
        try:
            new.to_3d_many(outside)
            answer = '照常換算（貼回邊界）'
        except new_charts.OutsideChartError as error:
            answer = f'丟出錯誤，列出 {len(error.indices)} 個點'
        report.note(
            f'界外的點：{side}，從邊界往外 {push:g} 公釐（{len(outside)} 個）',
            f'正式的回報離地圖 {located.distance.min():.3g} 到 {located.distance.max():.3g} 公釐，{answer}；'
            f'實驗程式往外延伸，算出的位置離楦面上最近的位置最多 {max(extrapolated, default=0.0):.3g} 公釐'
            + (f'，另有 {raised} 個點丟出「找不到三角形」' if raised else ''),
        )


# ── 主程式 ────────────────────────────────────────────────────────────────────


def compare_last(name: str) -> Report:
    report = Report()
    new, old = compare_loading(report, ROOT / 'data' / 'lasts' / name)
    soups = []
    for side in SIDES:
        chart = new.charts[side]
        # 內側的地圖是鏡射的，三角形的繞向和楦面上相反；接成一片之前先轉回來
        corners = chart.points[chart.triangles]
        soups.append((corners[:, ::-1] if side == 'medial' else corners).reshape(-1, 3))
        compare_flatten(report, f'{side} 半面', chart.points, chart.triangles)
        compare_lookup(report, side, chart, old.charts[side])
    compare_weld(report, '兩張地圖的三角形拆散再合併（跨過中線）', np.vstack(soups))
    compare_weld(report, 'lateral 半面的三角形拆散再合併', soups[0])
    lookup = old_charts.ChartLookup(old.charts['lateral'])
    compare_weld(report, '從 lateral 地圖切一塊下來（像零件）', part_like_soup(old.charts['lateral'], lookup))
    return report


def show(name: str, report: Report) -> None:
    print(f'\n## {name}\n')
    print('| 該一樣的結果 | 最大的差 | 單位 | |')
    print('|---|---:|---|---|')
    for what, value, unit in report.checked:
        print(f'| {what} | {value:.3g} | {unit} | {"通過" if value <= LIMIT else "**超過門檻**"} |')
    print('\n| 刻意不一樣的地方、其他紀錄 | |')
    print('|---|---|')
    for what, text in report.noted:
        print(f'| {what} | {text} |')
    print('\n| 花的時間 | 正式（毫秒） | 實驗程式（毫秒） |')
    print('|---|---:|---:|')
    for what, new, old in report.timed:
        print(f'| {what} | {new * 1000:.1f} | {old * 1000:.1f} |')


def main() -> int:
    print('# 正式模組和實驗程式的對照\n')
    print(f'門檻：該一樣的結果差在 {LIMIT:g} 以內（長度是公釐，比值是相對值，個數要是 0）。')
    failed: list[str] = []
    for name in LASTS:
        report = compare_last(name)
        show(name, report)
        failed += [f'{name}：{what}' for what in report.failures()]
    print()
    if failed:
        print(f'**{len(failed)} 項超過門檻：**\n')
        for what in failed:
            print(f'- {what}')
        return 1
    print('全部在門檻以內。')
    return 0


if __name__ == '__main__':
    sys.exit(main())
