"""驗證三：攤平模組的誤差報告本身算得對不對？

做三件事：
1. 可以完全攤平的形狀（圓柱、圓錐）：攤平後的誤差應該小於 0.1%，位置也要對得上解析解。
2. 已知變形量的案例：報告說的數字要等於手算的數字。
3. 把示範鞋楦的半面攤平，看實際的變形量有多大（給驗證二與之後的攤平參考）。

執行：uv run --group spikes python -m spikes.s3_flatten_check.run
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib
import numpy as np
from scipy.spatial import Delaunay

matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import PolyCollection

from spikes.common.demo_last import DEMO_LASTS, REGIONS, build
from spikes.common.flatten import arap, flatten, lscm, report
from spikes.common.mesh import Floats, Ints, submesh, unique_edges

HERE = Path(__file__).parent
LIMIT = 1e-3  # 通過標準：0.1%


def grid(columns: int, rows: int) -> tuple[Floats, Ints]:
    """參數平面上排整齊的格子，每格切成兩個三角形。"""
    u, v = np.meshgrid(np.linspace(0, 1, columns + 1), np.linspace(0, 1, rows + 1), indexing='ij')
    index = np.arange((columns + 1) * (rows + 1)).reshape(columns + 1, rows + 1)
    a, b, c, d = index[:-1, :-1], index[1:, :-1], index[1:, 1:], index[:-1, 1:]
    triangles = np.concatenate(
        [np.stack([a, b, c], -1).reshape(-1, 3), np.stack([a, c, d], -1).reshape(-1, 3)]
    )
    return np.stack([u.ravel(), v.ravel()], axis=1), triangles


def scattered(count: int, seed: int) -> tuple[Floats, Ints]:
    """參數平面上亂撒的點（邊界上等距），三角形的邊不會對齊曲面的直紋。"""
    rng = np.random.default_rng(seed)
    side = round(np.sqrt(count))
    edge = np.linspace(0, 1, side + 1)
    border = np.concatenate(
        [
            np.stack([edge, np.zeros_like(edge)], 1),
            np.stack([edge, np.ones_like(edge)], 1),
            np.stack([np.zeros(side - 1), edge[1:-1]], 1),
            np.stack([np.ones(side - 1), edge[1:-1]], 1),
        ]
    )
    cell = (
        np.stack(np.meshgrid(np.arange(1, side), np.arange(1, side), indexing='ij'), -1).reshape(-1, 2)
    ) / side
    inner = cell + rng.uniform(-0.3, 0.3, cell.shape) / side
    points = np.vstack([border, inner])
    return points, Delaunay(points).simplices.astype(np.int64)


def cylinder(params: Floats, columns: int | None = None) -> tuple[Floats, Floats]:
    """半圈圓柱（半徑 40、高 100）。回傳 3D 的點與展開圖的正確答案。

    網格對齊直紋時（給了 `columns`），網格本身是一個多邊形柱，展開的寬度是弦長的總和，不是弧長；
    正確答案照弦長算，才是這個網格真正的展開圖。
    """
    radius, height = 40.0, 100.0
    angle = np.pi * params[:, 0]
    points = np.stack([radius * np.cos(angle), radius * np.sin(angle), height * params[:, 1]], axis=1)
    if columns is None:
        across = radius * angle
    else:
        across = params[:, 0] * columns * 2 * radius * np.sin(np.pi / columns / 2)
    return points, np.stack([across, height * params[:, 1]], axis=1)


def cone(params: Floats, columns: int | None = None) -> tuple[Floats, Floats]:
    """圓錐的一段（半頂角 25°，離頂點 60 到 160，繞 200°）。回傳 3D 的點與展開圖的正確答案。

    網格對齊直紋時是一個多邊形錐：相鄰兩條直紋在展開圖上的夾角要照兩條直紋實際的夾角算。
    """
    half = np.radians(25.0)
    turn = np.radians(200.0)
    slant = 60.0 + 100.0 * params[:, 1]
    around = turn * params[:, 0]
    radius = slant * np.sin(half)
    points = np.stack([radius * np.cos(around), radius * np.sin(around), slant * np.cos(half)], axis=1)
    if columns is None:
        unrolled = around * np.sin(half)
    else:
        between = np.arccos(np.sin(half) ** 2 * np.cos(turn / columns) + np.cos(half) ** 2)
        unrolled = params[:, 0] * columns * between
    # 展開圖的角度往負的方向轉：參數平面是（繞、離頂點），換成極座標時方向會反過來
    return points, np.stack([slant * np.cos(unrolled), -slant * np.sin(unrolled)], axis=1)


def cap(params: Floats) -> tuple[Floats, Floats]:
    """球冠（半徑 50，四個角的極角是 60°）。回傳 3D 的點，與「等距方位投影」這個已知的攤平方式的結果。"""
    radius = 50.0
    disk = (2 * params - 1) / np.sqrt(2)
    polar = np.radians(60.0) * np.linalg.norm(disk, axis=1)
    around = np.arctan2(disk[:, 1], disk[:, 0])
    points = radius * np.stack(
        [np.sin(polar) * np.cos(around), np.sin(polar) * np.sin(around), np.cos(polar)], axis=1
    )
    return points, radius * polar[:, None] * np.stack([np.cos(around), np.sin(around)], axis=1)


def fit(moving: Floats, target: Floats) -> Floats:
    """用旋轉與平移（不縮放、不翻面）把 moving 疊到 target 上。"""
    a, b = moving - moving.mean(0), target - target.mean(0)
    u, _, vt = np.linalg.svd(a.T @ b)
    if np.linalg.det(u @ vt) < 0:
        u[:, -1] *= -1
    return a @ (u @ vt) + target.mean(0)


def far_pins(points: Floats) -> tuple[int, int]:
    first = int(np.argmin(points[:, 0] + points[:, 1] + points[:, 2]))
    return first, int(np.argmax(np.linalg.norm(points - points[first], axis=1)))


def developable() -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for name, surface in (('圓柱', cylinder), ('圓錐', cone)):
        meshes = [
            ('對齊直紋的格子 40×30', grid(40, 30), 40),
            ('亂撒的點，約 900 個', scattered(900, seed=1), None),
            ('亂撒的點，約 3600 個', scattered(3600, seed=2), None),
        ]
        for label, (params, triangles), columns in meshes:
            points, exact = surface(params, columns)
            for method in ('lscm', 'arap'):
                uv = flatten(points, triangles, far_pins(points), method)
                summary = report(points, triangles, uv).summary()
                offset = float(np.linalg.norm(fit(uv, exact) - exact, axis=1).max())
                rows.append(
                    {
                        'surface': name,
                        'mesh': label,
                        'method': method,
                        'vertices': len(points),
                        'edge_strain_max': summary['edge_strain_max'],
                        'area_error': abs(summary['area_total_ratio'] - 1),
                        'position_error_mm': offset,
                        'flipped': int(summary['flipped']),
                        'pass': bool(summary['edge_strain_max'] < LIMIT and summary['flipped'] == 0),
                    }
                )
    return rows


def known_distortion() -> list[dict[str, object]]:
    """報告的數字對不對：拿已經知道答案的變形來比。"""
    rows: list[dict[str, object]] = []

    # 一、平面上的網格，x 方向拉長 5%、y 方向縮短 3%。每條邊的長度比可以直接算。
    params, triangles = scattered(900, seed=3)
    flat = np.stack([params[:, 0] * 120, params[:, 1] * 80, np.zeros(len(params))], axis=1)
    uv = flat[:, :2] * np.array([1.05, 0.97])
    result = report(flat, triangles, uv)
    edges = unique_edges(triangles)
    direction = flat[edges[:, 1], :2] - flat[edges[:, 0], :2]
    expected = np.linalg.norm(direction * np.array([1.05, 0.97]), axis=1) / np.linalg.norm(direction, axis=1)
    rows.append(
        {
            'case': '平面，x 拉長 5%、y 縮短 3%',
            'checks': {
                '每條邊的長度比和手算的差最多': float(np.abs(result.edge_ratio - expected).max()),
                '最大伸長量（應為 1.05）': float(result.stretch_max.max()),
                '最大伸長量的最小值（應為 1.05）': float(result.stretch_max.min()),
                '最小伸長量（應為 0.97）': float(result.stretch_min.min()),
                '面積比（應為 1.0185）': float(result.area_ratio.mean()),
            },
            'pass': bool(
                np.abs(result.edge_ratio - expected).max() < 1e-12
                and np.abs(result.stretch_max - 1.05).max() < 1e-12
                and np.abs(result.stretch_min - 0.97).max() < 1e-12
                and np.abs(result.area_ratio - 1.05 * 0.97).max() < 1e-12
            ),
        }
    )

    # 二、球冠用等距方位投影攤平：沿經線不變（1），沿緯線是 θ/sin θ。
    # 報告量的是每個三角形上的平均變形，解析值取在三角形的中心，兩者會差一點，差距和三角形的大小成正比：
    # 網格加密一倍，差距應該縮成一半，而且一路往 0 靠近。
    deviations = []
    for size in (30, 60, 120, 240):
        params, triangles = grid(size, size)
        points, projected = cap(params)
        result = report(points, triangles, projected)
        center = points[triangles].mean(axis=1)
        polar = np.arccos(np.clip(center[:, 2] / np.linalg.norm(center, axis=1), -1, 1))
        expected_max = np.where(polar > 1e-9, polar / np.sin(polar), 1.0)
        deviations.append(
            {
                'grid': size,
                'max_stretch_deviation': float(np.abs(result.stretch_max - expected_max).max()),
                'min_stretch_deviation': float(np.abs(result.stretch_min - 1.0).max()),
                'reported_stretch_max': float(result.stretch_max.max()),
                'expected_stretch_max': float(np.radians(60) / np.sin(np.radians(60))),
            }
        )
    ratios = [
        deviations[i]['max_stretch_deviation'] / deviations[i + 1]['max_stretch_deviation'] for i in range(3)
    ]
    rows.append(
        {
            'case': '球冠，等距方位投影',
            'checks': {'各種網格密度': deviations, '加密一倍後差距縮小的倍數': ratios},
            'pass': bool(
                deviations[-1]['max_stretch_deviation'] < 2e-3
                and deviations[-1]['min_stretch_deviation'] < 2e-3
                and 1.8 < min(ratios) <= max(ratios) < 2.2
            ),
        }
    )
    return rows


def draw_patch(ax: plt.Axes, uv: Floats, triangles: Ints, values: Floats, limit: float, title: str) -> None:
    collection = PolyCollection(list(uv[triangles]), array=values, cmap='coolwarm', edgecolors='none')
    collection.set_clim(-limit, limit)
    ax.add_collection(collection)
    ax.set_aspect('equal')
    ax.autoscale()
    ax.set_title(title, fontsize=9)
    ax.axis('off')
    plt.colorbar(collection, ax=ax, shrink=0.7, label='area change')


def lasts() -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    figure, axes = plt.subplots(len(DEMO_LASTS) * 2, 2, figsize=(15, 4.6 * len(DEMO_LASTS) * 2))
    for n, (name, shape) in enumerate(DEMO_LASTS.items()):
        mesh = build(shape)
        for m, side in enumerate(('lateral', 'medial')):
            faces = mesh.triangles[mesh.regions == REGIONS.index(side)]
            points, triangles, original = submesh(mesh.vertices, faces)
            new = {int(old): i for i, old in enumerate(original)}
            pins = (new[mesh.landmarks['heel']], new[mesh.landmarks['toe']])
            conformal = lscm(points, triangles, pins)
            solved = arap(points, triangles, conformal)
            for k, (method, uv) in enumerate(
                (('lscm', flatten(points, triangles, pins, 'lscm')), ('arap', solved.uv))
            ):
                result = report(points, triangles, uv)
                summary = result.summary()
                lines = {}
                for line in (f'feather-{side}', 'front-center', 'back-center'):
                    ids = [new[v] for v in mesh.lines[line]]
                    before = float(np.linalg.norm(np.diff(points[ids], axis=0), axis=1).sum())
                    after = float(np.linalg.norm(np.diff(uv[ids], axis=0), axis=1).sum())
                    lines[line] = {'mm_3d': before, 'mm_flat': after, 'difference_mm': after - before}
                rows.append(
                    {
                        'last': name,
                        'side': side,
                        'method': method,
                        'vertices': len(points),
                        'iterations': solved.iterations if method == 'arap' else 1,
                        **{
                            key: summary[key]
                            for key in ('edge_strain_max', 'edge_strain_rms', 'edge_strain_p95')
                        },
                        'stretch_max': summary['stretch_max'],
                        'stretch_min': summary['stretch_min'],
                        'area_ratio_min': summary['area_ratio_min'],
                        'area_ratio_max': summary['area_ratio_max'],
                        'flipped': int(summary['flipped']),
                        'lines': lines,
                    }
                )
                draw_patch(
                    axes[2 * n + m, k], uv, triangles, result.area_ratio - 1, 0.15, f'{name} {side} {method}'
                )
    figure.tight_layout()
    figure.savefig(HERE / 'last-halves.png', dpi=70)
    plt.close(figure)
    return rows


def main() -> None:
    results = {'developable': developable(), 'known': known_distortion(), 'lasts': lasts()}
    (HERE / 'results.json').write_text(
        json.dumps(results, ensure_ascii=False, indent=2) + '\n', encoding='utf-8'
    )

    print('一、可以完全攤平的形狀（標準：邊長誤差小於 0.1%）')
    for row in results['developable']:
        print(
            f'  {"通過" if row["pass"] else "沒過"}  {row["surface"]} {row["mesh"]} {row["method"]}：'
            f'邊長誤差最多 {row["edge_strain_max"]:.2e}，面積誤差 {row["area_error"]:.2e}，'
            f'和解析解的位置差最多 {row["position_error_mm"]:.2e} mm'
        )
    print('二、已知變形量的案例')
    for row in results['known']:
        print(f'  {"通過" if row["pass"] else "沒過"}  {row["case"]}')
        for key, value in row['checks'].items():
            print(f'        {key}：{value}')
    print('三、示範鞋楦的半面')
    for row in results['lasts']:
        print(
            f'  {row["last"]} {row["side"]} {row["method"]}：邊長誤差最多 {row["edge_strain_max"]:.1%}、'
            f'均方根 {row["edge_strain_rms"]:.2%}；面積比 {row["area_ratio_min"]:.3f} 到 {row["area_ratio_max"]:.3f}；'
            f'翻面 {row["flipped"]} 個；'
            + '、'.join(f'{key} 差 {value["difference_mm"]:+.2f} mm' for key, value in row['lines'].items())
        )
    failed = [row for group in ('developable', 'known') for row in results[group] if not row['pass']]
    print(f'\n{"全部通過" if not failed else f"有 {len(failed)} 項沒過"}')
    raise SystemExit(1 if failed else 0)


if __name__ == '__main__':
    main()
