"""三角網格的基本工具：合併重合的頂點、找邊界、帶號體積、封閉檢查、面積、法線。

網格用兩個陣列表示：``vertices``（n×3 的浮點數，公釐；平面上的網格是 n×2）與
``triangles``（m×3 的整數，每一列是三個頂點的編號）。製成段的每一步（零件的網格、攤平、
有厚度的實體、鞋底）都是在這兩個陣列上做事，所以先把最基本的幾件事做對。

這裡的函式有三個共同的規矩：

- **不改傳進來的陣列**，回傳新的。
- **輸出的順序只看輸入的順序**：頂點與邊界照「第一次出現」的先後編號，不靠字典或集合走訪的順序，
  所以同樣的輸入在任何一個程序裡都得到同樣的陣列，紙版的位元組才比對得起來。
- **輸入不能用時說出是哪裡**：丟 ``CodedError``，代號都以 ``mesh-`` 開頭。

| 代號 | 意思 |
|---|---|
| ``mesh-shape`` | 陣列的形狀或型別不對 |
| ``mesh-not-finite`` | 座標裡有 NaN 或無限大 |
| ``mesh-index-out-of-range`` | 三角形用到不存在的頂點 |
| ``mesh-tolerance`` | 合併的距離不是正數 |
| ``mesh-boundary-branches`` | 邊界在某個頂點分岔（兩片只在一個點相接，或三角形的方向不一致） |
| ``mesh-boundary-open`` | 邊界走不回起點 |
| ``mesh-vertex-unused`` | 有頂點沒被任何三角形用到，算不出法線 |

算法來自技術驗證二、三的實驗程式（``spikes/common/mesh.py``）；``spikes/parity/geometry.py``
在示範鞋楦上比對兩邊的結果。
"""

import math
from typing import NamedTuple

import numpy as np
from numpy.typing import NDArray
from scipy.sparse import coo_array
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

from shoemaker.errors import CodedError

__all__ = [
    'Floats',
    'Ints',
    'Welded',
    'boundary_loops',
    'check_triangles',
    'check_vertices',
    'closed_problems',
    'signed_volume',
    'triangle_areas',
    'triangle_keys',
    'unique_edges',
    'vertex_normals',
    'weld',
]

type Floats = NDArray[np.float64]
"""浮點數的陣列。座標的單位是公釐。"""

type Ints = NDArray[np.int64]
"""整數的陣列：頂點或三角形的編號。"""


def check_vertices(vertices: Floats, *, width: tuple[int, ...] = (2, 3), at: str = 'vertices') -> None:
    """確認頂點是 n×2 或 n×3 的有限浮點數；不是就丟 ``CodedError``。

    ``width`` 是允許的欄數；``at`` 是錯誤訊息裡怎麼稱呼這個陣列。
    """
    if (
        not isinstance(vertices, np.ndarray)
        or vertices.ndim != 2
        or vertices.shape[1] not in width
        or vertices.dtype.kind != 'f'
    ):
        columns = '或'.join(str(count) for count in width)
        raise CodedError('mesh-shape', at, f'頂點要是 n×{columns} 的浮點數陣列')
    bad = np.flatnonzero(~np.isfinite(vertices).all(axis=1))
    if len(bad):
        raise CodedError(
            'mesh-not-finite', f'{at}[{int(bad[0])}]', f'座標不是有限的數字（共 {len(bad)} 個頂點）'
        )


def check_triangles(triangles: Ints, vertex_count: int | None = None, *, at: str = 'triangles') -> None:
    """確認三角形是 m×3 的整數、編號沒有超出範圍；不是就丟 ``CodedError``。

    給了 ``vertex_count`` 才檢查上限（只有三角形、沒有頂點的函式不知道有幾個頂點）。
    """
    if (
        not isinstance(triangles, np.ndarray)
        or triangles.ndim != 2
        or triangles.shape[1] != 3
        or triangles.dtype.kind not in 'iu'
    ):
        raise CodedError('mesh-shape', at, '三角形要是 m×3 的整數陣列，每一列是三個頂點的編號')
    outside = triangles < 0
    if vertex_count is not None:
        outside |= triangles >= vertex_count
    bad = np.flatnonzero(outside.any(axis=1))
    if len(bad):
        row = int(bad[0])
        limit = '' if vertex_count is None else f'，頂點只有 {vertex_count} 個'
        raise CodedError(
            'mesh-index-out-of-range',
            f'{at}[{row}]',
            f'用到不存在的頂點 {triangles[row].tolist()}{limit}（共 {len(bad)} 個三角形）',
        )


class Welded(NamedTuple):
    """``weld`` 的結果。可以直接拆成三個變數：``vertices, triangles, remap = weld(...)``。"""

    vertices: Floats
    """合併之後的頂點，照原本第一次出現的先後排。"""
    triangles: Ints
    """用新編號寫的三角形；合併之後退化的（有兩個角是同一個頂點）已經丟掉。"""
    remap: Ints
    """原本的每個頂點現在是第幾個。"""


def weld(vertices: Floats, triangles: Ints, tolerance: float = 1e-9) -> Welded:
    """合併重合的頂點，丟掉因此退化的三角形。

    零件的網格是一個一個三角形各自算出來的（每個三角形三個角、互不相干），同一個位置因此有好幾份，
    而且會差在浮點數的最後幾位。合併之後相鄰的三角形才共用頂點，網格才有「邊界」「封閉」可言。

    距離不超過 ``tolerance`` 的頂點算同一個；甲靠近乙、乙靠近丙時三個一起合併。合併後的位置取
    編號最小的那一個，新的編號照每一群第一次出現的先後排，所以結果和鄰近搜尋內部的順序無關。

    實驗程式是把座標量化到 ``tolerance`` 大小的格子再比對。那樣做，兩個只差在最後一位、卻剛好落在
    格線兩側的頂點不會被合併，網格就留下一條看不見的裂縫；這裡改成真的比距離。
    """
    check_vertices(vertices)
    check_triangles(triangles, len(vertices))
    if not (math.isfinite(tolerance) and tolerance > 0):
        raise CodedError('mesh-tolerance', 'tolerance', f'合併的距離要是正數，收到 {tolerance}')
    count = len(vertices)
    if count == 0:
        return Welded(vertices.copy(), triangles.astype(np.int64), np.empty(0, dtype=np.int64))

    pairs = cKDTree(vertices).query_pairs(tolerance, output_type='ndarray')
    if len(pairs):
        near = coo_array(
            (np.ones(len(pairs), dtype=np.int8), (pairs[:, 0], pairs[:, 1])), shape=(count, count)
        )
        group = np.asarray(connected_components(near, directed=False)[1], dtype=np.int64)
    else:
        group = np.arange(count, dtype=np.int64)
    # 每一群裡編號最小的頂點當代表；群的新編號照代表的先後排，不用連通搜尋給的編號
    first = np.full(int(group.max()) + 1, count, dtype=np.int64)
    np.minimum.at(first, group, np.arange(count, dtype=np.int64))
    order = np.argsort(first, kind='stable')
    rank = np.empty_like(order)
    rank[order] = np.arange(len(order), dtype=np.int64)
    remap: Ints = rank[group]
    faces: Ints = remap[triangles]
    keep = (faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 0] != faces[:, 2])
    return Welded(vertices[first[order]], faces[keep], remap)


def _directed_edges(triangles: Ints) -> tuple[Ints, Ints, int]:
    """每個三角形的三條有方向的邊（起點、終點），照（三角形、第幾個角）的順序；以及頂點編號的上限。"""
    start = triangles.astype(np.int64).reshape(-1)
    end = np.roll(triangles, -1, axis=1).astype(np.int64).reshape(-1)
    size = int(triangles.max()) + 1 if triangles.size else 0
    return start, end, size


def boundary_loops(triangles: Ints) -> list[list[int]]:
    """沒有封閉的網格的邊界：照三角形的方向串成一圈一圈的頂點編號。

    一條邊只被一個三角形用到就是邊界。每一圈從「三角形的順序裡第一條邊界邊」的起點開始，
    圈與圈之間也照這個先後排；零件的外圍從哪個頂點開始因此是固定的，攤平時拿來釘住的點才不會
    這次是這個、下次是那個。沒有邊界（封閉的網格、或沒有三角形）回傳空清單。

    邊界在一個頂點分岔，或走不回起點時丟 ``CodedError``：那代表網格不是一片正常的曲面，
    往下攤平或加厚只會得到更難懂的錯。
    """
    check_triangles(triangles)
    start, end, size = _directed_edges(triangles)
    if size == 0:
        return []
    # 把（起點、終點）編成一個整數來比對：某條邊反方向的那一條不存在，它就是邊界
    forward = start * size + end
    lonely = ~np.isin(end * size + start, forward)
    first, then = start[lonely], end[lonely]

    following = np.full(size, -1, dtype=np.int64)
    following[first] = then
    if len(np.unique(first)) != len(first):
        seen, counts = np.unique(first, return_counts=True)
        branching = int(first[np.isin(first, seen[counts > 1])][0])
        raise CodedError(
            'mesh-boundary-branches',
            f'vertices[{branching}]',
            '邊界在這個頂點分岔：有兩片只在這一點相接，或三角形的方向不一致',
        )

    after: list[int] = following.tolist()
    visited = [False] * size
    loops: list[list[int]] = []
    for origin in first.tolist():
        if visited[origin]:
            continue
        loop: list[int] = []
        current = origin
        while not visited[current]:
            visited[current] = True
            loop.append(current)
            current = after[current]
            if current < 0:
                raise CodedError(
                    'mesh-boundary-open', f'vertices[{loop[-1]}]', '邊界走到這個頂點就斷了，接不回起點'
                )
        if current != origin:
            raise CodedError(
                'mesh-boundary-open',
                f'vertices[{current}]',
                '邊界繞進另一圈已經走過的邊界，接不回自己的起點',
            )
        loops.append(loop)
    return loops


def closed_problems(triangles: Ints) -> list[str]:
    """這個網格是不是封閉而且方向一致；回傳問題清單，沒有問題回傳空清單。

    封閉而且方向一致的意思是：每一條有方向的邊恰好出現一次，而且反方向的那一條也在。
    有體積的東西（一片有厚度的零件、鞋底）要通過這項檢查，體積與重量的數字才有意義。
    每一種問題說出有幾條邊，並指出第一條在哪兩個頂點之間。
    """
    check_triangles(triangles)
    if len(triangles) == 0:
        return ['沒有任何三角形']
    start, end, size = _directed_edges(triangles)
    edges, counts = np.unique(start * size + end, return_counts=True)
    repeated = edges[counts > 1]
    unmatched = edges[~np.isin((edges % size) * size + edges // size, edges)]

    def where(edge: np.int64) -> str:
        return f'第一條是頂點 {int(edge) // size} → {int(edge) % size}'

    problems: list[str] = []
    if len(repeated):
        problems.append(
            f'{len(repeated)} 條邊被同方向的三角形重複使用（方向不一致或有重疊），{where(repeated[0])}'
        )
    if len(unmatched):
        problems.append(f'{len(unmatched)} 條邊沒有對面的三角形（有破洞），{where(unmatched[0])}')
    return problems


def signed_volume(vertices: Floats, triangles: Ints) -> float:
    """封閉網格的體積（立方公釐），帶正負號：三角形從外面看是逆時針時為正。

    做法是把每個三角形和原點連成四面體，體積加起來；網格封閉時原點放哪裡都不影響結果。
    正負號用來判斷三角形是不是朝外（鞋楦的法線要朝外，零件才會往外長厚度）。
    網格沒有封閉時這個數字沒有意義，請先用 ``closed_problems`` 檢查。
    """
    check_vertices(vertices, width=(3,))
    check_triangles(triangles, len(vertices))
    a, b, c = (vertices[triangles[:, corner]] for corner in range(3))
    return float(np.einsum('ij,ij->i', a, np.cross(b, c)).sum() / 6)


def triangle_areas(vertices: Floats, triangles: Ints) -> Floats:
    """每個三角形的面積（平方公釐）。

    平面上的網格（頂點是 n×2）回傳帶正負號的面積，逆時針為正；用它判斷攤平或地圖有沒有翻面。
    3D 的網格回傳的一律是正的。
    """
    check_vertices(vertices)
    check_triangles(triangles, len(vertices))
    a, b, c = (vertices[triangles[:, corner]] for corner in range(3))
    if vertices.shape[1] == 2:
        ab, ac = b - a, c - a
        return np.asarray((ab[:, 0] * ac[:, 1] - ab[:, 1] * ac[:, 0]) / 2, dtype=np.float64)
    return np.asarray(np.linalg.norm(np.cross(b - a, c - a), axis=1) / 2, dtype=np.float64)


def triangle_keys(triangles: Ints, vertex_count: int) -> Ints:
    """每個三角形一個整數：用到同樣三個頂點的三角形得到同一個，不管從哪個角開始、朝哪一面。

    用來在兩組三角形之間找出同一個（例如楦面地圖的三角形在整支鞋楦的網格裡是哪幾個）。
    頂點在兩百萬個以內才不會溢位。
    """
    check_triangles(triangles, vertex_count)
    low, middle, high = np.sort(triangles.astype(np.int64), axis=1).T
    return np.asarray((low * vertex_count + middle) * vertex_count + high, dtype=np.int64)


def unique_edges(triangles: Ints) -> Ints:
    """網格所有的邊，每條一列（編號小的頂點在前），照編號排序、不重複。"""
    check_triangles(triangles)
    edges = np.concatenate([triangles[:, [0, 1]], triangles[:, [1, 2]], triangles[:, [2, 0]]])
    return np.asarray(np.unique(np.sort(edges, axis=1), axis=0), dtype=np.int64)


def vertex_normals(vertices: Floats, triangles: Ints) -> Floats:
    """每個頂點的單位法線：周圍三角形的法線照面積加權平均。

    方向跟著三角形的方向走（逆時針那一面朝外）。零件的厚度沿著鞋楦的法線長出去，
    所以鞋楦的三角形要先確認朝外（``signed_volume`` 為正）。
    有頂點沒被任何三角形用到、或周圍的法線剛好互相抵消時丟 ``CodedError``，不回傳長度是零的法線。
    """
    check_vertices(vertices, width=(3,))
    check_triangles(triangles, len(vertices))
    a, b, c = (vertices[triangles[:, corner]] for corner in range(3))
    face = np.cross(b - a, c - a)  # 長度是面積的兩倍，直接加起來就是照面積加權
    total = np.zeros_like(vertices)
    for corner in range(3):
        np.add.at(total, triangles[:, corner], face)
    length = np.linalg.norm(total, axis=1)
    flat = np.flatnonzero(length == 0)
    if len(flat):
        raise CodedError(
            'mesh-vertex-unused',
            f'vertices[{int(flat[0])}]',
            f'這個頂點沒有法線：沒被任何三角形用到，或周圍的三角形互相抵消（共 {len(flat)} 個）',
        )
    return np.asarray(total / length[:, None], dtype=np.float64)
