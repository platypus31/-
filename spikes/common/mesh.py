"""三角網格的基本工具：合併重合的頂點、邊、面積、封閉性、邊界。

只用 numpy。網格用兩個陣列表示：`vertices`（n×3 的浮點數）與 `triangles`（m×3 的整數）。
"""

from __future__ import annotations

from collections import defaultdict

import numpy as np
from numpy.typing import NDArray

Floats = NDArray[np.float64]
Ints = NDArray[np.int64]


def weld(vertices: Floats, triangles: Ints, tolerance: float = 1e-9) -> tuple[Floats, Ints, Ints]:
    """合併重合的頂點，丟掉退化的三角形。回傳新的頂點、三角形，以及舊編號到新編號的對照。"""
    keys = np.round(vertices / tolerance).astype(np.int64)
    _, first, inverse = np.unique(keys, axis=0, return_index=True, return_inverse=True)
    inverse = inverse.reshape(-1)
    # 照第一次出現的順序編號，結果才不受排序方式影響
    order = np.argsort(first, kind='stable')
    rank = np.empty_like(order)
    rank[order] = np.arange(len(order))
    remap = rank[inverse]
    welded = vertices[first[order]]
    faces = remap[triangles]
    keep = (faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 0] != faces[:, 2])
    return welded, faces[keep], remap


def cross2(a: Floats, b: Floats) -> Floats:
    """平面向量的叉積（純量）。"""
    return np.asarray(a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0])


def triangle_areas(vertices: Floats, triangles: Ints) -> Floats:
    """三角形的面積。平面上的網格回傳有正負號的面積（逆時針為正）。"""
    a, b, c = (vertices[triangles[:, i]] for i in range(3))
    if vertices.shape[1] == 2:
        return cross2(b - a, c - a) / 2
    return np.asarray(np.linalg.norm(np.cross(b - a, c - a), axis=1) / 2)


def signed_volume(vertices: Floats, triangles: Ints) -> float:
    a, b, c = (vertices[triangles[:, i]] for i in range(3))
    return float(np.einsum('ij,ij->i', a, np.cross(b, c)).sum() / 6)


def directed_edge_counts(triangles: Ints) -> dict[tuple[int, int], int]:
    counts: dict[tuple[int, int], int] = defaultdict(int)
    for a, b, c in triangles.tolist():
        counts[(a, b)] += 1
        counts[(b, c)] += 1
        counts[(c, a)] += 1
    return counts


def closed_problems(triangles: Ints) -> list[str]:
    """封閉而且方向一致的網格：每一條有方向的邊恰好出現一次，而且反方向的那一條也在。"""
    counts = directed_edge_counts(triangles)
    repeated = sum(1 for count in counts.values() if count > 1)
    unmatched = sum(1 for (a, b) in counts if (b, a) not in counts)
    problems = []
    if repeated:
        problems.append(f'{repeated} 條邊被同方向的三角形重複使用（方向不一致或有重疊）')
    if unmatched:
        problems.append(f'{unmatched} 條邊沒有對面的三角形（有破洞）')
    return problems


def boundary_loops(triangles: Ints) -> list[list[int]]:
    """沒有封閉的網格的邊界，照三角形的方向串成一圈一圈的頂點。"""
    counts = directed_edge_counts(triangles)
    following = {a: b for (a, b) in counts if (b, a) not in counts}
    loops = []
    while following:
        start = next(iter(following))
        loop = [start]
        current = following.pop(start)
        while current != start:
            loop.append(current)
            current = following.pop(current)
        loops.append(loop)
    return loops


def unique_edges(triangles: Ints) -> Ints:
    edges = np.concatenate([triangles[:, [0, 1]], triangles[:, [1, 2]], triangles[:, [2, 0]]])
    return np.unique(np.sort(edges, axis=1), axis=0)


def polyline_length(points: Floats) -> float:
    return float(np.linalg.norm(np.diff(points, axis=0), axis=1).sum())


def cumulative_length(points: Floats) -> Floats:
    steps = np.linalg.norm(np.diff(points, axis=0), axis=1)
    return np.concatenate([[0.0], np.cumsum(steps)])


def submesh(vertices: Floats, triangles: Ints) -> tuple[Floats, Ints, Ints]:
    """只留下這些三角形用到的頂點，重新編號。回傳新的頂點、三角形，以及新編號對應的舊編號。"""
    used = np.unique(triangles)
    lookup = np.full(len(vertices), -1, dtype=np.int64)
    lookup[used] = np.arange(len(used))
    return vertices[used], lookup[triangles], used
