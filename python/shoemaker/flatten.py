"""把一片曲面攤平，並報告攤平之後變形了多少。

紙版是零件從楦面攤到平面上的樣子。鞋楦是雙向彎的曲面，攤平一定會有地方被拉長或擠短；這個模組
做兩件事，兩件都要可信：

- ``flatten``：用「盡量剛性」的做法攤平（Liu 等，2008）。先解一次保角的攤平（Lévy 等，2002）當起點，
  再反覆「替每個三角形找最接近的旋轉、解一次方程式讓大家盡量照那個旋轉擺」，盡量守住長度。
  為什麼選它、放棄了什麼，見 ``docs/adr/0017-flattening-as-rigid-as-possible.md``。
- ``distortion``：誤差報告。每條邊攤平後是原本的幾倍長、每個三角形兩個主方向各伸縮多少、面積變多少、
  有幾個翻面。這份報告是要拿給版師看的，說 0.5% 而實際是 3% 的話會誤導人，所以它的數字用
  有解析解的形狀檢查過（``python/tests/test_flatten.py``）。

攤平的結果可以整片旋轉、平移而不改變任何長度。``pins`` 只決定起點的擺法，不保證最後第一個點還在原點；
要擺正請在拿到結果之後自己做。

輸入不能用時丟 ``CodedError``，代號都以 ``flatten-`` 開頭：

| 代號 | 意思 |
|---|---|
| ``flatten-empty`` | 沒有三角形 |
| ``flatten-unused-vertex`` | 有頂點沒被任何三角形用到（方程組會解不出來） |
| ``flatten-degenerate-triangle`` | 有面積是零的三角形 |
| ``flatten-not-manifold`` | 同一條有方向的邊被用了兩次（三片共用一條邊，或方向不一致） |
| ``flatten-not-one-piece`` | 網格不是連在一起的一片 |
| ``flatten-closed`` | 網格沒有邊界（封閉的曲面攤不平） |
| ``flatten-pins`` | 釘住的兩個點不能用 |
| ``flatten-singular`` | 方程組解不出來，或解出不是數字的座標 |
| ``flatten-shape`` | 攤平的座標和網格對不上 |

算法來自技術驗證三的實驗程式（``spikes/common/flatten.py``）；``spikes/parity/geometry.py``
在示範鞋楦上比對兩邊的結果。
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import NamedTuple

import numpy as np
from scipy.sparse import coo_array, csc_array
from scipy.sparse.csgraph import connected_components
from scipy.sparse.linalg import splu

from shoemaker.errors import CodedError
from shoemaker.mesh import Floats, Ints, check_triangles, check_vertices, unique_edges

__all__ = [
    'Distortion',
    'DistortionSummary',
    'Flattened',
    'LengthChange',
    'conformal',
    'distortion',
    'flatten',
    'length_change',
]

MAX_ITERATIONS = 400
"""「盡量剛性」最多修正幾輪。示範鞋楦的半面要一百多輪；零件比半面小，通常更快。"""

CONVERGED = 1e-11
"""連續兩輪的能量差小於「這個數字 × 權重的總和」就停。單位是平方公釐。"""


def _local_corners(vertices: Floats, triangles: Ints) -> Floats:
    """每個三角形攤在自己的平面上之後三個角的座標（三角形數 × 3 × 2）。

    第一個角在原點，第一條邊在 +x 上，第三個角在 +y 那一側。單獨一個三角形攤平是沒有誤差的，
    所以這組座標就是「原本的形狀」，保角、盡量剛性與誤差報告都拿它當基準。
    """
    a, b, c = (vertices[triangles[:, corner]] for corner in range(3))
    ab, ac = b - a, c - a
    length = np.linalg.norm(ab, axis=1)
    normal = np.cross(ab, ac)
    doubled = np.linalg.norm(normal, axis=1)
    flat = np.flatnonzero((length == 0) | (doubled == 0))
    if len(flat):
        row = int(flat[0])
        raise CodedError(
            'flatten-degenerate-triangle',
            f'triangles[{row}]',
            f'這個三角形的面積是零（頂點 {triangles[row].tolist()}），沒有形狀可以保持（共 {len(flat)} 個）',
        )
    ex = ab / length[:, None]
    ey = np.cross(normal / doubled[:, None], ex)
    corners = np.zeros((len(triangles), 3, 2))
    corners[:, 1, 0] = length
    corners[:, 2, 0] = np.einsum('ij,ij->i', ac, ex)
    corners[:, 2, 1] = np.einsum('ij,ij->i', ac, ey)
    return corners


def _check_surface(vertices: Floats, triangles: Ints) -> None:
    """確認這是一片攤得平的曲面：連在一起、每條邊最多兩個三角形而且方向一致、有邊界。

    少了任何一項，方程組不是解不出來就是解出沒有意義的結果，而且錯誤訊息只會說矩陣是奇異的。
    """
    check_vertices(vertices, width=(3,))
    check_triangles(triangles, len(vertices))
    count = len(vertices)
    if len(triangles) == 0:
        raise CodedError('flatten-empty', 'triangles', '沒有三角形可以攤平')
    used = np.zeros(count, dtype=bool)
    used[triangles] = True
    if not used.all():
        missing = np.flatnonzero(~used)
        raise CodedError(
            'flatten-unused-vertex',
            f'vertices[{int(missing[0])}]',
            f'這個頂點沒被任何三角形用到（共 {len(missing)} 個）；請先去掉沒用到的頂點',
        )
    start = triangles.astype(np.int64).reshape(-1)
    end = np.roll(triangles, -1, axis=1).astype(np.int64).reshape(-1)
    forward = start * count + end
    edges, counts = np.unique(forward, return_counts=True)
    if (counts > 1).any():
        edge = int(edges[counts > 1][0])
        raise CodedError(
            'flatten-not-manifold',
            f'edge[{edge // count}, {edge % count}]',
            '這條邊被同方向的三角形用了不只一次：有三片共用一條邊，或三角形的方向不一致',
        )
    if np.isin(end * count + start, forward).all():
        raise CodedError('flatten-closed', 'triangles', '網格沒有邊界；封閉的曲面要先剪開才攤得平')
    linked = coo_array((np.ones(len(start), dtype=np.int8), (start, end)), shape=(count, count))
    pieces = int(connected_components(linked, directed=False)[0])
    if pieces != 1:
        raise CodedError(
            'flatten-not-one-piece', 'triangles', f'網格分成不相連的 {pieces} 片；請一片一片攤平'
        )


def _check_pins(vertices: Floats, pins: tuple[int, int]) -> tuple[int, int]:
    first, second = int(pins[0]), int(pins[1])
    count = len(vertices)
    if not (0 <= first < count and 0 <= second < count):
        raise CodedError('flatten-pins', 'pins', f'釘住的點 {(first, second)} 不在 0 到 {count - 1} 之間')
    if first == second or not np.linalg.norm(vertices[second] - vertices[first]) > 0:
        raise CodedError(
            'flatten-pins', 'pins', f'釘住的兩個點 {(first, second)} 在同一個位置，定不出方向與大小'
        )
    return first, second


def _finite(positions: Floats) -> Floats:
    if not np.isfinite(positions).all():
        raise CodedError(
            'flatten-singular', 'triangles', '解出來的座標不是有限的數字；網格裡可能有極細長的三角形'
        )
    return positions


def _conformal(vertices: Floats, triangles: Ints, corners: Floats, pins: tuple[int, int]) -> Floats:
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
    matrix = csc_array(
        coo_array(
            (
                np.concatenate([real.ravel(), -imag.ravel(), imag.ravel(), real.ravel()]),
                (
                    np.concatenate([rows, rows, rows + size, rows + size]),
                    np.concatenate([cols, cols + count, cols, cols + count]),
                ),
            ),
            shape=(2 * size, 2 * count),
        )
    )
    first, second = pins
    fixed = np.array([first, second, first + count, second + count])
    distance = float(np.linalg.norm(vertices[second] - vertices[first]))
    known = np.array([0.0, distance, 0.0, 0.0])
    free = np.setdiff1d(np.arange(2 * count), fixed)
    right = -(matrix[:, fixed] @ known)
    reduced = matrix[:, free]
    try:
        solution = splu(csc_array(reduced.T @ reduced)).solve(reduced.T @ right)
    except RuntimeError as error:
        raise CodedError('flatten-singular', 'triangles', f'保角攤平的方程組解不出來（{error}）') from error
    flat = np.empty(2 * count)
    flat[free] = solution
    flat[fixed] = known
    return _finite(np.stack([flat[:count], flat[count:]], axis=1))


def conformal(vertices: Floats, triangles: Ints, pins: tuple[int, int]) -> Floats:
    """保角攤平：角度保持得好，但面積會縮放，尺寸不能直接拿來當紙版。

    ``pins`` 是釘住的兩個頂點：第一個放在原點，第二個放在 +x 上、距離等於它們在 3D 的直線距離。
    它是 ``flatten`` 的起點，另外留著當對照（看「盡量剛性」改善了多少）。回傳每個頂點在平面上的位置。
    """
    _check_surface(vertices, triangles)
    return _conformal(vertices, triangles, _local_corners(vertices, triangles), _check_pins(vertices, pins))


@dataclass(frozen=True, slots=True)
class Flattened:
    """``flatten`` 的結果。"""

    positions: Floats
    """每個頂點在平面上的位置（n×2，公釐）。"""
    iterations: int
    """修正了幾輪。"""
    converged: bool
    """是不是在輪數用完之前就穩定下來了。沒有的話結果還能用，但還在慢慢變，應該讓使用者知道。"""
    energy: float
    """最後一次量到的能量：每條邊「攤平後的樣子」和「照最接近的旋轉擺的樣子」差多少，平方後加權加總。"""


def flatten(
    vertices: Floats,
    triangles: Ints,
    pins: tuple[int, int],
    *,
    max_iterations: int = MAX_ITERATIONS,
    tolerance: float = CONVERGED,
) -> Flattened:
    """把一片曲面攤平，盡量守住每個三角形原本的形狀與大小。

    ``vertices`` 是 n×3 的 3D 位置，``triangles`` 是 m×3 的頂點編號；網格要是連在一起、有邊界的一片，
    每個頂點都有用到。``pins`` 是起點（保角攤平）釘住的兩個頂點，通常選外圍上離得最遠的兩個。

    同樣的輸入得到同樣的輸出：沒有亂數，矩陣的分解是單執行緒的。換一台機器時，數學函式庫走的路徑
    不同，座標會差在 1e-10 公釐上下；所以寫成檔案時要捨入，跨機器比對要用容差（決策紀錄 0018）。
    """
    _check_surface(vertices, triangles)
    corners = _local_corners(vertices, triangles)
    count = len(vertices)
    following = [1, 2, 0]
    # 邊 (i, i+1) 對面的角是 i+2；權重是那個角的餘切
    cot = np.empty((len(corners), 3))
    for corner in range(3):
        u = corners[:, (corner + 1) % 3] - corners[:, corner]
        v = corners[:, (corner + 2) % 3] - corners[:, corner]
        cot[:, corner] = np.einsum('ij,ij->i', u, v) / (u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0])
    weights = np.stack([cot[:, 2], cot[:, 0], cot[:, 1]], axis=1)
    local = corners - corners[:, following]  # 每個三角形三條邊原本的樣子（三角形數 × 3 × 2）
    local_x, local_y = local[:, :, 0], local[:, :, 1]

    # 每條邊 (a → b) 在方程式左邊是 w·(x_a − x_b)，右邊是 w·(這條邊照旋轉擺好的樣子)
    a, b = triangles.reshape(-1), triangles[:, following].reshape(-1)
    w = weights.reshape(-1)
    laplacian = csc_array(
        coo_array(
            (np.concatenate([w, w, -w, -w]), (np.concatenate([a, b, a, b]), np.concatenate([a, b, b, a]))),
            shape=(count, count),
        )
    )
    edge = np.arange(len(a))
    spread = coo_array(
        (np.concatenate([w, -w]), (np.concatenate([a, b]), np.concatenate([edge, edge]))),
        shape=(count, len(a)),
    ).tocsr()
    # 固定第一個頂點，去掉整體平移的自由度
    free = np.arange(1, count)
    try:
        solver = splu(csc_array(laplacian[free][:, free]))
    except RuntimeError as error:
        raise CodedError('flatten-singular', 'triangles', f'攤平的方程組解不出來（{error}）') from error
    coupling = laplacian[free][:, [0]].toarray()

    positions = _conformal(vertices, triangles, corners, _check_pins(vertices, pins))
    anchor = positions[0].copy()
    total = float(np.abs(weights).sum()) or 1.0
    previous = np.inf
    energy = np.inf
    iterations = 0
    converged = False
    while iterations < max_iterations:
        iterations += 1
        tri = positions[triangles]
        flat = tri - tri[:, following]
        flat_x, flat_y = flat[:, :, 0], flat[:, :, 1]
        # 每個三角形最接近的旋轉。平面上的旋轉只有一個角度，讓「旋轉後的原樣」和「攤平後的樣子」最接近的
        # 那個角度可以直接寫出來：cos 與 sin 正比於下面兩個加權和。（實驗程式用奇異值分解求同一個旋轉，
        # 結果相同，但每一輪要對每個三角形各分解一次，佔掉一半以上的時間。）
        cos = (weights * (flat_x * local_x + flat_y * local_y)).sum(axis=1)
        sin = (weights * (flat_y * local_x - flat_x * local_y)).sum(axis=1)
        size = np.hypot(cos, sin)
        still = size == 0  # 三條邊都縮成一點的三角形沒有方向可言，維持不轉
        cos = np.where(still, 1.0, cos / np.where(still, 1.0, size))[:, None]
        sin = np.where(still, 0.0, sin / np.where(still, 1.0, size))[:, None]
        target_x = cos * local_x - sin * local_y
        target_y = sin * local_x + cos * local_y
        energy = 0.5 * float((weights * ((flat_x - target_x) ** 2 + (flat_y - target_y) ** 2)).sum())
        if abs(previous - energy) <= tolerance * total:
            converged = True
            break
        previous = energy
        right = spread @ np.stack([target_x.reshape(-1), target_y.reshape(-1)], axis=1)
        solved = solver.solve(right[free] - coupling * anchor[None, :])
        positions = np.vstack([anchor[None, :], solved])
    return Flattened(_finite(positions), iterations, converged, energy)


@dataclass(frozen=True, slots=True)
class DistortionSummary:
    """整片的變形摘要。比值都是「攤平後 ÷ 原本」，1 代表沒有變。"""

    edges: int
    """邊的條數。"""
    edge_strain_max: float
    """邊長變化最大的一條變了多少（0.01 是 1%）。"""
    edge_strain_rms: float
    """邊長變化的均方根。"""
    edge_strain_p95: float
    """邊長變化由小到大排，第 95% 的那一條。"""
    stretch_max: float
    """拉得最開的三角形，在它拉得最多的方向上的長度比。"""
    stretch_min: float
    """擠得最緊的三角形，在它縮得最多的方向上的長度比。"""
    area_ratio_min: float
    area_ratio_max: float
    area_total_ratio: float
    """整片的面積比。"""
    angle_distortion_max: float
    """形狀歪得最厲害的三角形：兩個主方向的長度比相除。1 是形狀沒變。"""
    flipped: int
    """翻面的三角形個數。"""


@dataclass(frozen=True, slots=True)
class Distortion:
    """攤平之後的變形。長度比與面積比都是「攤平後 ÷ 原本」。"""

    edge_ratio: Floats
    """每條邊的長度比，順序同 ``shoemaker.mesh.unique_edges``。"""
    stretch_max: Floats
    """每個三角形拉得最多的方向的長度比。"""
    stretch_min: Floats
    """每個三角形縮得最多的方向的長度比。"""
    area_ratio: Floats
    """每個三角形的面積比。"""
    area: Floats
    """每個三角形原本的面積（平方公釐）。"""
    flipped: int
    """翻面的三角形個數：攤平後頂點的繞向和原本相反。整片刻意鏡射的攤平會全部算進來。"""

    def summary(self) -> DistortionSummary:
        """整片的摘要。零件表與報告用的是這幾個數字。"""
        strain = self.edge_ratio - 1.0
        weight = self.area / self.area.sum()
        return DistortionSummary(
            edges=len(self.edge_ratio),
            edge_strain_max=float(np.abs(strain).max()),
            edge_strain_rms=float(np.sqrt(np.mean(strain**2))),
            edge_strain_p95=float(np.percentile(np.abs(strain), 95)),
            stretch_max=float(self.stretch_max.max()),
            stretch_min=float(self.stretch_min.min()),
            area_ratio_min=float(self.area_ratio.min()),
            area_ratio_max=float(self.area_ratio.max()),
            area_total_ratio=float((self.area_ratio * weight).sum()),
            angle_distortion_max=float((self.stretch_max / self.stretch_min).max()),
            flipped=self.flipped,
        )


def _check_flat(vertices: Floats, positions: Floats) -> None:
    check_vertices(positions, width=(2,), at='positions')
    if len(positions) != len(vertices):
        raise CodedError(
            'flatten-shape',
            'positions',
            f'攤平的座標有 {len(positions)} 個，網格的頂點有 {len(vertices)} 個，對不上',
        )


def distortion(vertices: Floats, triangles: Ints, positions: Floats) -> Distortion:
    """量攤平造成的變形。``positions`` 是每個頂點攤平後的位置（n×2），不限定是哪一種方法攤的。

    每條邊直接比長度。每個三角形算「原本的樣子 → 攤平後的樣子」這個線性變換的兩個奇異值，
    就是它拉得最多與縮得最多的方向上的長度比；兩者相乘是面積比。
    """
    check_vertices(vertices, width=(3,))
    check_triangles(triangles, len(vertices))
    _check_flat(vertices, positions)
    if len(triangles) == 0:
        raise CodedError('flatten-empty', 'triangles', '沒有三角形可以量')
    edges = unique_edges(triangles)
    before = np.linalg.norm(vertices[edges[:, 0]] - vertices[edges[:, 1]], axis=1)
    after = np.linalg.norm(positions[edges[:, 0]] - positions[edges[:, 1]], axis=1)

    corners = _local_corners(vertices, triangles)
    source = np.stack([corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]], axis=2)
    tri = positions[triangles]
    image = np.stack([tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]], axis=2)
    jacobian = image @ np.linalg.inv(source)
    singular = np.linalg.svd(jacobian, compute_uv=False)
    determinant = np.linalg.det(jacobian)
    return Distortion(
        edge_ratio=after / before,
        stretch_max=singular[:, 0],
        stretch_min=singular[:, 1],
        area_ratio=np.abs(determinant),
        area=0.5 * np.abs(np.linalg.det(source)),
        flipped=int((determinant <= 0).sum()),
    )


class LengthChange(NamedTuple):
    """一條線攤平前後的長度（公釐）。"""

    before: float
    after: float

    @property
    def difference(self) -> float:
        """攤平後多了多少；負的是變短。"""
        return self.after - self.before


def length_change(
    vertices: Floats, positions: Floats, path: Sequence[int] | Ints, *, closed: bool = False
) -> LengthChange:
    """沿著網格上的一串頂點走，攤平前後各有多長。

    版師在意的不只是整片的平均：楦底線、中線、零件的外圍這幾條線長了或短了多少公釐，直接決定
    幫腳夠不夠、兩片車不車得起來。``path`` 是頂點的編號；``closed`` 表示最後一個點要接回第一個
    （零件的外圍）。
    """
    check_vertices(vertices, width=(3,))
    _check_flat(vertices, positions)
    ids = np.asarray(path, dtype=np.int64)
    if ids.ndim != 1 or ((ids < 0) | (ids >= len(vertices))).any():
        raise CodedError('flatten-shape', 'path', f'線上的頂點要是 0 到 {len(vertices) - 1} 之間的一串編號')
    if closed and len(ids):
        ids = np.append(ids, ids[0])

    def travelled(points: Floats) -> float:
        return float(np.linalg.norm(np.diff(points, axis=0), axis=1).sum())

    return LengthChange(travelled(vertices[ids]), travelled(positions[ids]))
