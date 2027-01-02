"""把一片曲面攤平，並報告攤平之後變形了多少。

紙版是零件從楦面攤到平面上的樣子。鞋楦是雙向彎的曲面，攤平一定會有地方被拉長或擠短；這個模組
做兩件事，兩件都要可信：

- ``flatten``：用「盡量剛性」的做法攤平（Liu 等，2008）。先解一次保角的攤平（Lévy 等，2002）當起點，
  再反覆修正，讓每個三角形盡量只有旋轉、不變形，也就是盡量守住長度；修到座標不再移動為止。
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

要最小化的能量和技術驗證三的實驗程式（``spikes/common/flatten.py``）相同，走到最低點的方法不同：
實驗程式只用穩的那一種走法，細長的零件要幾千輪才停得下來。``spikes/parity/geometry.py`` 在示範鞋楦上
確認兩邊走到同一個地方。
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import NamedTuple

import numpy as np
from scipy.sparse import block_diag, coo_array, csc_array
from scipy.sparse.csgraph import connected_components
from scipy.sparse.linalg import splu

from shoemaker.errors import CodedError
from shoemaker.mesh import Floats, Ints, check_triangles, check_vertices, unique_edges

__all__ = [
    'SETTLED',
    'Distortion',
    'DistortionSummary',
    'Flattened',
    'LengthChange',
    'conformal',
    'distortion',
    'flatten',
    'length_change',
]

MAX_ITERATIONS = 100
"""「盡量剛性」最多修正幾輪。

示範設計檔的每一片與三支示範鞋楦的半面都在 7 到 11 輪之內穩定，所以用完一百輪代表網格有問題，
不是還要再等一下。
"""

SETTLED = 1e-6
"""一輪裡移動最多的頂點不超過這麼多公釐，就算穩定了。

接近答案時每一輪的誤差大約變成平方，所以停下來的時候離答案遠比這個數字近。它是紙版座標的精度
（千分之一公釐）的千分之一，又比浮點數的雜訊（實測 1e-8 上下）大，不會停不下來。
"""

WARM_UP = 5
"""前幾輪用穩的走法。保角的起點面積縮放得厲害，一開始就用快的走法要反覆打折，反而比較慢。"""

_SHARES = (1.0, 0.75, 0.5, 0.25)
"""快的走法裡，旋轉的影響算幾成；不行才換下一個。"""

_TINY_STEP = 1e-4
"""一步比這還小（公釐）就不再比較能量。"""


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
    """是不是在輪數用完之前就穩定下來了。沒有的話座標還在變，不能當紙版用。"""
    energy: float
    """最後的能量：每條邊「攤平後的樣子」和「照最接近的旋轉擺的樣子」差多少，平方後加權加總。"""
    moved: float
    """最後一輪移動最多的頂點走了多遠（公釐）。穩定之後，它就是座標離答案還差多少的估計。"""


class _Fit(NamedTuple):
    """某一個擺法和「每個三角形各自只准旋轉」差多少。"""

    energy: float
    cos: Floats
    """每個三角形最接近的旋轉（m×1）。"""
    sin: Floats
    size: Floats
    """那個旋轉有多確定（m×1）：三角形原樣攤著時最大，被擠到快要翻面時接近零。"""


class _Rigid:
    """「盡量剛性」的能量，以及往它的最低點走一步的兩種走法。"""

    def __init__(self, corners: Floats, triangles: Ints, count: int) -> None:
        following = [1, 2, 0]
        # 邊 (i, i+1) 對面的角是 i+2；權重是那個角的餘切
        cot = np.empty((len(corners), 3))
        for corner in range(3):
            u = corners[:, (corner + 1) % 3] - corners[:, corner]
            v = corners[:, (corner + 2) % 3] - corners[:, corner]
            cot[:, corner] = np.einsum('ij,ij->i', u, v) / (u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0])
        self._weights = np.stack([cot[:, 2], cot[:, 0], cot[:, 1]], axis=1)
        self._local = corners - corners[:, following]  # 每個三角形三條邊原本的樣子（三角形數 × 3 × 2）
        self._triangles = triangles
        self._following = following
        self._count = count
        # 三角形原樣攤著時，每個角被它的兩條邊拉住的力；轉了多少，這個力就跟著轉多少
        along = self._weights[:, :, None] * self._local
        self._pull = along - np.roll(along, 1, axis=1)

        # 每條邊 (a → b) 在方程式左邊是 w·(x_a − x_b)
        a, b = triangles.reshape(-1), triangles[:, following].reshape(-1)
        w = self._weights.reshape(-1)
        self._corner = a
        self._laplacian = csc_array(
            coo_array(
                (
                    np.concatenate([w, w, -w, -w]),
                    (np.concatenate([a, b, a, b]), np.concatenate([a, b, b, a])),
                ),
                shape=(count, count),
            )
        )
        self._both = csc_array(block_diag([self._laplacian, self._laplacian], format='csc'))
        # 固定第一個頂點，去掉整體平移的自由度
        try:
            self._solver = splu(csc_array(self._laplacian[1:][:, 1:]))
        except RuntimeError as error:
            raise CodedError('flatten-singular', 'triangles', f'攤平的方程組解不出來（{error}）') from error

    def fit(self, positions: Floats) -> _Fit:
        """每個三角形最接近的旋轉，以及照那些旋轉算的能量。

        平面上的旋轉只有一個角度，讓「旋轉後的原樣」和「攤平後的樣子」最接近的那個角度可以直接寫出來：
        cos 與 sin 正比於下面兩個加權和。
        """
        tri = positions[self._triangles]
        flat = tri - tri[:, self._following]
        x, y = flat[:, :, 0], flat[:, :, 1]
        local_x, local_y = self._local[:, :, 0], self._local[:, :, 1]
        cos = (self._weights * (x * local_x + y * local_y)).sum(axis=1)
        sin = (self._weights * (y * local_x - x * local_y)).sum(axis=1)
        size = np.hypot(cos, sin)
        still = size == 0  # 三條邊都縮成一點的三角形沒有方向可言，維持不轉
        cos = np.where(still, 1.0, cos / np.where(still, 1.0, size))[:, None]
        sin = np.where(still, 0.0, sin / np.where(still, 1.0, size))[:, None]
        off_x, off_y = x - (cos * local_x - sin * local_y), y - (sin * local_x + cos * local_y)
        energy = 0.5 * float((self._weights * (off_x**2 + off_y**2)).sum())
        return _Fit(energy, cos, sin, size[:, None])

    def _downhill(self, positions: Floats, fit: _Fit) -> tuple[Floats, Floats]:
        """能量在每個頂點上下降最快的方向（n×2），以及每個三角形三個角被拉的力（m×3×2）。"""
        pull_x, pull_y = self._pull[:, :, 0], self._pull[:, :, 1]
        turned = np.stack([fit.cos * pull_x - fit.sin * pull_y, fit.sin * pull_x + fit.cos * pull_y], axis=2)
        gathered = [
            np.bincount(self._corner, turned[:, :, axis].reshape(-1), self._count) for axis in range(2)
        ]
        return np.stack(gathered, axis=1) - self._laplacian @ positions, turned

    def steady_step(self, positions: Floats, fit: _Fit) -> Floats:
        """旋轉先固定，讓大家盡量照各自的旋轉擺：能量一定下降，從多差的起點開始都穩，但越走越慢。"""
        step = np.zeros_like(positions)
        step[1:] = self._solver.solve(self._downhill(positions, fit)[0][1:])
        return step

    def quick_step(self, positions: Floats, fit: _Fit, pins: tuple[int, int]) -> Floats:
        """把「頂點一動、旋轉也跟著轉」算進去（牛頓法）：接近答案時，每一輪離答案的距離大約變成平方。

        離答案還遠時，這樣算的曲面可能不是往上開口的碗，走下去會停在不是最低點的地方。分解矩陣時看得出來
        （對角線上有負的），這時把旋轉的影響打折再試；折到底就是 ``steady_step``。
        """
        count = self._count
        downhill, turned = self._downhill(positions, fit)
        # 每個三角形的旋轉對六個座標的變化率
        scale = 1.0 / np.sqrt(np.maximum(fit.size, np.finfo(np.float64).tiny))
        row = np.repeat(np.arange(len(self._triangles)), 3)
        turning = coo_array(
            (
                np.concatenate(
                    [-(turned[:, :, 1] * scale).reshape(-1), (turned[:, :, 0] * scale).reshape(-1)]
                ),
                (np.concatenate([row, row]), np.concatenate([self._corner, self._corner + count])),
            ),
            shape=(len(self._triangles), 2 * count),
        ).tocsr()
        softening = turning.T @ turning
        # 整片可以平移、旋轉而能量不變：固定第一個釘點，以及第二個釘點在旋轉時動得比較多的那個座標
        first, second = pins
        apart = np.abs(positions[second] - positions[first])
        held = second + count if apart[0] >= apart[1] else second
        free = np.setdiff1d(np.arange(2 * count), [first, first + count, held])
        right = downhill.T.reshape(-1)[free]
        for share in _SHARES:
            matrix = csc_array(self._both - share * softening)[free][:, free]
            try:
                # 不換列的對稱分解：對角線全是正的，才是往上開口的碗
                factor = splu(
                    csc_array(matrix),
                    permc_spec='MMD_AT_PLUS_A',
                    diag_pivot_thresh=0.0,
                    options={'SymmetricMode': True},
                )
            except RuntimeError:
                continue
            if np.array_equal(factor.perm_r, factor.perm_c) and (factor.U.diagonal() > 0).all():
                step = np.zeros(2 * count)
                step[free] = factor.solve(right)
                return np.asarray(step.reshape(2, count).T, dtype=np.float64)
        return self.steady_step(positions, fit)


def flatten(
    vertices: Floats,
    triangles: Ints,
    pins: tuple[int, int],
    *,
    max_iterations: int = MAX_ITERATIONS,
    tolerance: float = SETTLED,
) -> Flattened:
    """把一片曲面攤平，盡量守住每個三角形原本的形狀與大小。

    ``vertices`` 是 n×3 的 3D 位置，``triangles`` 是 m×3 的頂點編號；網格要是連在一起、有邊界的一片，
    每個頂點都有用到。``pins`` 是起點（保角攤平）釘住的兩個頂點，通常選外圍上離得最遠的兩個。

    先走幾輪穩的（``_Rigid.steady_step``），再換成快的（``quick_step``），走到一輪裡沒有頂點移動超過
    ``tolerance`` 公釐為止。停止的條件看的是**位置**，不是能量：細長的零件整片慢慢彎過去的時候，
    能量幾乎不變，看能量會以為已經停了（實測還差 0.14 公釐）。

    同樣的輸入得到同樣的輸出：沒有亂數，矩陣的分解是單執行緒的。換一台機器時，數學函式庫走的路徑
    不同，最後幾位會不一樣；所以寫成檔案時要捨入，跨機器比對要用容差（決策紀錄 0018）。
    """
    _check_surface(vertices, triangles)
    corners = _local_corners(vertices, triangles)
    pins = _check_pins(vertices, pins)
    shape = _Rigid(corners, triangles, len(vertices))
    positions = _conformal(vertices, triangles, corners, pins)
    fit = shape.fit(positions)
    moved = math.inf
    iterations = 0
    converged = False
    while iterations < max_iterations and not converged:
        iterations += 1
        steady = iterations <= WARM_UP
        step = shape.steady_step(positions, fit) if steady else shape.quick_step(positions, fit, pins)
        reach = float(np.linalg.norm(_finite(step), axis=1).max())
        portion = 1.0
        following = shape.fit(positions + step)
        # 走過頭（能量反而變高）就少走一點。很小的一步不用比：能量的差已經小於浮點數的捨入
        while reach * portion > _TINY_STEP and not following.energy <= fit.energy:
            portion /= 2
            following = shape.fit(positions + portion * step)
        positions = positions + portion * step
        fit = following
        moved = reach * portion
        converged = not steady and portion == 1.0 and moved <= tolerance
    return Flattened(_finite(positions), iterations, converged, fit.energy, moved)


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
