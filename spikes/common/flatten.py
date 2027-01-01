"""把一片曲面攤平，並報告攤平之後變形了多少。

兩種攤平：
- `lscm`：保角（Lévy 等，2002）。解一次線性方程式，形狀的角度保持得好，但面積會縮放。
- `arap`：盡量保持每個三角形的原樣（Liu 等，2008）。從保角的結果出發反覆修正，長度保持得好。

`report` 算的誤差是這個驗證真正要確認的東西：它說的數字要對，之後才能拿來告訴版師「這片攤平後哪裡變形多少」。
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.sparse import coo_matrix, csc_matrix
from scipy.sparse.linalg import splu

from spikes.common.mesh import Floats, Ints, unique_edges


def local_corners(vertices: Floats, triangles: Ints) -> Floats:
    """每個三角形攤在自己的平面上之後三個角的座標（三角形數 × 3 × 2）。第一個角在原點，第一條邊在 +x 上。"""
    a, b, c = (vertices[triangles[:, i]] for i in range(3))
    ab, ac = b - a, c - a
    length = np.linalg.norm(ab, axis=1)
    ex = ab / length[:, None]
    normal = np.cross(ab, ac)
    ey = np.cross(normal / np.linalg.norm(normal, axis=1, keepdims=True), ex)
    corners = np.zeros((len(triangles), 3, 2))
    corners[:, 1, 0] = length
    corners[:, 2, 0] = np.einsum('ij,ij->i', ac, ex)
    corners[:, 2, 1] = np.einsum('ij,ij->i', ac, ey)
    return corners


def _cotangents(corners: Floats) -> Floats:
    """每個三角形三個角的餘切（三角形數 × 3）。"""
    cot = np.empty((len(corners), 3))
    for i in range(3):
        u = corners[:, (i + 1) % 3] - corners[:, i]
        v = corners[:, (i + 2) % 3] - corners[:, i]
        cot[:, i] = np.einsum('ij,ij->i', u, v) / (u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0])
    return cot


def lscm(vertices: Floats, triangles: Ints, pins: tuple[int, int]) -> Floats:
    """保角攤平。`pins` 是固定住的兩個頂點：第一個放在原點，第二個放在 +x 上、距離等於它們在 3D 的距離。"""
    corners = local_corners(vertices, triangles)
    count = len(vertices)
    x, y = corners[:, :, 0], corners[:, :, 1]
    # 每個三角形的條件：Σ W_j·(u_j + i·v_j) = 0，W_j 是對邊寫成複數
    real = np.stack([x[:, 2] - x[:, 1], x[:, 0] - x[:, 2], x[:, 1] - x[:, 0]], axis=1)
    imag = np.stack([y[:, 2] - y[:, 1], y[:, 0] - y[:, 2], y[:, 1] - y[:, 0]], axis=1)
    doubled = (x[:, 1] - x[:, 0]) * (y[:, 2] - y[:, 0]) - (x[:, 2] - x[:, 0]) * (y[:, 1] - y[:, 0])
    scale = 1.0 / np.sqrt(doubled)
    real, imag = real * scale[:, None], imag * scale[:, None]

    rows = np.repeat(np.arange(len(triangles)), 3)
    cols = triangles.reshape(-1)
    size = len(triangles)
    # 未知數排成 [u..., v...]；每個三角形兩列：實部與虛部
    matrix = coo_matrix(
        (
            np.concatenate([real.ravel(), -imag.ravel(), imag.ravel(), real.ravel()]),
            (
                np.concatenate([rows, rows, rows + size, rows + size]),
                np.concatenate([cols, cols + count, cols, cols + count]),
            ),
        ),
        shape=(2 * size, 2 * count),
    ).tocsc()

    first, second = pins
    fixed = np.array([first, second, first + count, second + count])
    distance = float(np.linalg.norm(vertices[second] - vertices[first]))
    known = np.array([0.0, distance, 0.0, 0.0])
    free = np.setdiff1d(np.arange(2 * count), fixed)
    right = -(matrix[:, fixed] @ known)
    reduced = matrix[:, free]
    solution = splu(csc_matrix(reduced.T @ reduced)).solve(reduced.T @ right)
    flat = np.empty(2 * count)
    flat[free] = solution
    flat[fixed] = known
    return np.stack([flat[:count], flat[count:]], axis=1)


@dataclass(frozen=True)
class ArapResult:
    uv: Floats
    iterations: int
    energy: float


def arap(
    vertices: Floats,
    triangles: Ints,
    initial: Floats,
    *,
    max_iterations: int = 400,
    tolerance: float = 1e-11,
) -> ArapResult:
    """從 `initial` 出發，反覆做兩件事：替每個三角形找最接近的旋轉；解一次方程式讓所有三角形盡量照那個旋轉擺。"""
    corners = local_corners(vertices, triangles)
    cot = _cotangents(corners)
    count = len(vertices)
    nxt = [1, 2, 0]
    # 邊 (i, i+1) 對面的角是 i+2
    weights = np.stack([cot[:, 2], cot[:, 0], cot[:, 1]], axis=1)
    edge_local = np.stack([corners[:, i] - corners[:, nxt[i]] for i in range(3)], axis=1)

    rows, cols, values = [], [], []
    for i in range(3):
        a, b, w = triangles[:, i], triangles[:, nxt[i]], weights[:, i]
        rows += [a, b, a, b]
        cols += [a, b, b, a]
        values += [w, w, -w, -w]
    laplacian = coo_matrix(
        (np.concatenate(values), (np.concatenate(rows), np.concatenate(cols))), shape=(count, count)
    ).tocsc()
    # 固定第一個頂點，去掉整體平移的自由度
    free = np.arange(1, count)
    solver = splu(csc_matrix(laplacian[free][:, free]))
    coupling = laplacian[free][:, [0]].toarray()

    uv = initial.copy()
    anchor = uv[0].copy()
    total = float(np.abs(weights).sum()) or 1.0
    previous = np.inf
    energy = np.inf
    iterations = 0
    for iterations in range(1, max_iterations + 1):  # noqa: B007
        tri_uv = uv[triangles]
        edge_uv = np.stack([tri_uv[:, i] - tri_uv[:, nxt[i]] for i in range(3)], axis=1)
        covariance = np.einsum('ti,tia,tib->tab', weights, edge_uv, edge_local)
        u, _, vt = np.linalg.svd(covariance)
        flip = np.linalg.det(u @ vt) < 0
        u[flip, :, 1] *= -1
        rotation = u @ vt
        target = np.einsum('tab,tib->tia', rotation, edge_local)
        energy = 0.5 * float(np.einsum('ti,tia->', weights, (edge_uv - target) ** 2))
        if abs(previous - energy) <= tolerance * total:
            break
        previous = energy
        right = np.zeros((count, 2))
        for i in range(3):
            contribution = weights[:, i, None] * target[:, i]
            np.add.at(right, triangles[:, i], contribution)
            np.add.at(right, triangles[:, nxt[i]], -contribution)
        solved = solver.solve(right[free] - coupling * anchor[None, :])
        uv = np.vstack([anchor[None, :], solved])
    return ArapResult(uv, iterations, energy)


@dataclass(frozen=True)
class Distortion:
    """攤平之後的變形。長度比與面積比都是「攤平後 ÷ 原本」。"""

    edge_ratio: Floats  # 每條邊的長度比
    stretch_max: Floats  # 每個三角形拉得最多的方向的長度比
    stretch_min: Floats  # 每個三角形縮得最多的方向的長度比
    area_ratio: Floats  # 每個三角形的面積比
    area: Floats  # 每個三角形原本的面積
    flipped: int  # 翻面的三角形個數

    def summary(self) -> dict[str, float]:
        strain = self.edge_ratio - 1.0
        weight = self.area / self.area.sum()
        return {
            'edges': float(len(self.edge_ratio)),
            'edge_strain_max': float(np.abs(strain).max()),
            'edge_strain_rms': float(np.sqrt(np.mean(strain**2))),
            'edge_strain_p95': float(np.percentile(np.abs(strain), 95)),
            'stretch_max': float(self.stretch_max.max()),
            'stretch_min': float(self.stretch_min.min()),
            'area_ratio_min': float(self.area_ratio.min()),
            'area_ratio_max': float(self.area_ratio.max()),
            'area_total_ratio': float((self.area_ratio * weight).sum()),
            'angle_distortion_max': float((self.stretch_max / self.stretch_min).max()),
            'flipped': float(self.flipped),
        }


def report(vertices: Floats, triangles: Ints, uv: Floats) -> Distortion:
    """量攤平的變形。每條邊比長度；每個三角形算攤平這個動作的兩個主伸縮量。"""
    edges = unique_edges(triangles)
    before = np.linalg.norm(vertices[edges[:, 0]] - vertices[edges[:, 1]], axis=1)
    after = np.linalg.norm(uv[edges[:, 0]] - uv[edges[:, 1]], axis=1)

    corners = local_corners(vertices, triangles)
    source = np.stack([corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]], axis=2)
    tri_uv = uv[triangles]
    image = np.stack([tri_uv[:, 1] - tri_uv[:, 0], tri_uv[:, 2] - tri_uv[:, 0]], axis=2)
    jacobian = image @ np.linalg.inv(source)
    singular = np.linalg.svd(jacobian, compute_uv=False)
    determinant = np.linalg.det(jacobian)
    area = 0.5 * np.abs(np.linalg.det(source))
    return Distortion(
        edge_ratio=after / before,
        stretch_max=singular[:, 0],
        stretch_min=singular[:, 1],
        area_ratio=np.abs(determinant),
        area=area,
        flipped=int((determinant <= 0).sum()),
    )


def flatten(vertices: Floats, triangles: Ints, pins: tuple[int, int], method: str = 'arap') -> Floats:
    """攤平一片曲面。`method` 是 'lscm' 或 'arap'。"""
    conformal = lscm(vertices, triangles, pins)
    if method == 'lscm':
        # 保角的結果大小不定，縮放到總面積和原本一樣
        before = report(vertices, triangles, conformal)
        return conformal / np.sqrt((before.area_ratio * before.area).sum() / before.area.sum())
    if method == 'arap':
        return arap(vertices, triangles, conformal).uv
    raise ValueError(f'不認得的攤平方法：{method}')
