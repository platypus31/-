"""畫圖的小工具：把網格從固定的方向畫成有明暗的圖，上面可以疊線。只給技術驗證看結果用。"""

from __future__ import annotations

import numpy as np
from matplotlib.axes import Axes
from matplotlib.collections import PolyCollection

from spikes.common.mesh import Floats, Ints

# 每個視圖：畫面的右方向、上方向（看的方向是右 × 上，指向觀看者）
VIEWS: dict[str, tuple[tuple[float, float, float], tuple[float, float, float]]] = {
    'lateral': ((1, 0, 0), (0, 0, 1)),  # 站在外側看（右腳的外側在 −Y），鞋頭朝右
    'medial': ((-1, 0, 0), (0, 0, 1)),  # 站在內側看，鞋頭朝左
    'top': ((1, 0, 0), (0, 1, 0)),  # 從上面往下看
    'front': ((0, 1, 0), (0, 0, 1)),  # 站在鞋頭前面往後跟看
    'back': ((0, -1, 0), (0, 0, 1)),
    'quarter': ((0.82, -0.57, 0.0), (0.2, 0.29, 0.93)),  # 外側前上方
}


def view_axes(view: str) -> tuple[Floats, Floats, Floats]:
    right, up = (np.array(v, dtype=float) for v in VIEWS[view])
    right /= np.linalg.norm(right)
    up = up - right * float(up @ right)
    up /= np.linalg.norm(up)
    return right, up, np.cross(right, up)


def project(points: Floats, view: str) -> Floats:
    right, up, _ = view_axes(view)
    return np.stack([points @ right, points @ up], axis=-1)


def shaded(ax: Axes, vertices: Floats, triangles: Ints, view: str, *, color: str = '#d8d2c4') -> None:
    """把網格畫成有明暗的圖。只畫面向觀看者的三角形，由遠到近畫。"""
    _, _, toward = view_axes(view)
    a, b, c = (vertices[triangles[:, i]] for i in range(3))
    normal = np.cross(b - a, c - a)
    normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-12)
    facing = normal @ toward
    light = np.array([0.35, -0.45, 0.82]) / np.linalg.norm([0.35, -0.45, 0.82])
    shade = 0.45 + 0.55 * np.clip(normal @ light, 0, 1)
    visible = facing > 0
    depth = ((a + b + c) / 3 @ toward)[visible]
    order = np.argsort(depth)
    polygons = np.stack([project(p, view) for p in (a, b, c)], axis=1)[visible][order]
    base = np.array([int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)])
    colors = np.clip(shade[visible][order, None] * base[None, :], 0, 1)
    ax.add_collection(PolyCollection(list(polygons), facecolors=colors, edgecolors=colors, linewidths=0.2))
    ax.set_aspect('equal')
    ax.autoscale()


def visible_mask(normals: Floats, view: str) -> np.ndarray:
    """這些表面法線從這個方向看是不是朝著正面。只看法線，不處理被別的部位擋住的情形。"""
    _, _, toward = view_axes(view)
    return np.asarray(normals @ toward > 0)
