"""楦面地圖與通用座標：怎麼算、怎麼存、怎麼查。

一支鞋楦的鞋面分成內側、外側兩片，各有：
- **地圖**（`uv`，公釐）：把那一片攤平，轉到「鞋頭朝 +x、往上是 +y」，看起來接近半面版。設計線存在這上面。
- **通用座標**（`shared`，0 到 1）：把同一片對到單位正方形，四個角是後跟點、鞋頭點、楦頂面前端、楦頂面後端。
  每支鞋楦的正方形都一樣，所以可以拿它當橋樑，把一支鞋楦上的位置換到另一支。

兩者都只存「每個頂點在哪裡」。地圖上任何一點的位置靠它所在的三角形內插，換成 3D、換成通用座標都是同一個三角形的內插，
所以來回換算是精確的。

這個檔是技術驗證二的實驗程式；結論寫在 `spikes/s2_last_charts/README.md`。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np
from matplotlib.tri import Triangulation
from scipy.sparse import coo_matrix, csc_matrix
from scipy.sparse.linalg import splu

from spikes.common.demo_last import REGIONS, LastMesh
from spikes.common.flatten import flatten, report
from spikes.common.mesh import Floats, Ints, cumulative_length, submesh, triangle_areas

SIDES = ('lateral', 'medial')
CENTER_LINES = ('front-center', 'back-center')
FEATHER = {'lateral': 'feather-lateral', 'medial': 'feather-medial'}
TOP_EDGE = {'lateral': 'top-lateral', 'medial': 'top-medial'}

# 基準點在基準線上的比例，所有鞋楦都一樣。有了它，「比例 0.32」在每支鞋楦上都是掌圍點，
# 而不是「從鞋頭算起弧長的 32%」。數值是暫定的，基準點的清單與位置待版師確認。
LANDMARK_T: dict[str, list[tuple[str, float]]] = {
    'feather-medial': [('ball-medial', 0.32)],
    'feather-lateral': [('ball-lateral', 0.40)],
    'front-center': [('vamp', 0.50)],
    'back-center': [('counter', 0.72)],
}

POSITION_DECIMALS = 5  # 存檔時位置留到 0.00001 mm
LIFT_SPACING = 0.5  # 地圖上的折線換到 3D 之前，先加密到相鄰兩點不超過這個距離（公釐）
SHARED_DECIMALS = 9


def line_parameters(points: Floats, anchors: list[tuple[int, float]]) -> Floats:
    """一條基準線上每個頂點的比例 t（0 到 1）。

    `anchors` 是（線上第幾個頂點、它的比例）。沒有的話 t 就是弧長的比例；
    有的話在相鄰兩個基準點之間照弧長分配。
    """
    travelled = cumulative_length(points)
    knots = [(0, 0.0), *sorted(anchors), (len(points) - 1, 1.0)]
    return np.interp(travelled, [travelled[i] for i, _ in knots], [t for _, t in knots])


def _mean_value_map(points: Floats, triangles: Ints, fixed: Ints, values: Floats) -> Floats:
    """把一片曲面對到平面上，邊界的位置固定，裡面每個頂點放在鄰居的加權平均上（均值座標的權重）。

    權重全是正的，邊界又是凸的（正方形），所以結果不會有翻面的三角形。
    """
    count = len(points)
    rows, cols, weights = [], [], []
    for corner in range(3):
        a = triangles[:, corner]
        b = triangles[:, (corner + 1) % 3]
        c = triangles[:, (corner + 2) % 3]
        ab, ac = points[b] - points[a], points[c] - points[a]
        lab, lac = np.linalg.norm(ab, axis=1), np.linalg.norm(ac, axis=1)
        cosine = np.clip(np.einsum('ij,ij->i', ab, ac) / (lab * lac), -1.0, 1.0)
        half = np.tan(np.arccos(cosine) / 2)
        rows += [a, a]
        cols += [b, c]
        weights += [half / lab, half / lac]
    matrix = coo_matrix(
        (np.concatenate(weights), (np.concatenate(rows), np.concatenate(cols))), shape=(count, count)
    ).tocsr()
    diagonal = np.asarray(matrix.sum(axis=1)).ravel()
    is_fixed = np.zeros(count, dtype=bool)
    is_fixed[fixed] = True
    free = np.flatnonzero(~is_fixed)
    # 每個自由頂點：Σ w·(x_j − x_i) = 0
    system = csc_matrix(matrix[free][:, free]) - csc_matrix(
        coo_matrix(
            (diagonal[free], (np.arange(len(free)), np.arange(len(free)))), shape=(len(free), len(free))
        )
    )
    known = np.zeros((count, 2))
    known[fixed] = values
    right = -(matrix[free][:, fixed] @ values)
    result = known.copy()
    result[free] = splu(csc_matrix(system)).solve(right)
    return result


def _side_view_frame(uv: Floats, points: Floats, side: str) -> Floats:
    """把攤平的結果轉到「鞋頭朝 +x、往上是 +y」：盡量疊到這一片從側面看的樣子（x、z）上。

    內側那一片要翻面：從內側看過去鞋頭朝左，翻過來之後兩張地圖才是同一個方向。
    """
    target = points[:, [0, 2]]
    a, b = uv - uv.mean(0), target - target.mean(0)
    u, _, vt = np.linalg.svd(a.T @ b)
    wanted = 1.0 if side == 'lateral' else -1.0
    if np.sign(np.linalg.det(u @ vt)) != wanted:
        u[:, -1] *= -1
    return a @ (u @ vt) + target.mean(0)


@dataclass(frozen=True)
class Chart:
    """一張地圖。頂點用這張地圖自己的編號；`vertices` 記它們在整支鞋楦網格裡的編號。"""

    vertices: Ints
    triangles: Ints  # 在地圖上都是逆時針
    points: Floats  # 3D 位置
    uv: Floats  # 地圖上的位置（公釐）
    shared: Floats  # 通用座標


@dataclass(frozen=True)
class DatumLine:
    vertices: Ints  # 整支鞋楦網格裡的編號，照 t 由小到大
    t: Floats
    points: Floats


@dataclass(frozen=True)
class LastCharts:
    charts: dict[str, Chart]
    lines: dict[str, DatumLine]
    landmarks: dict[str, int]


# 通用座標的外框。每支鞋楦的半面都對到同一個外框上，所以外框上的一個位置在每支鞋楦上指的是同一個地方。
#
# 'upper'：一張畫成凸形的標準半面版，長度是 1（後跟點在原點，鞋頭點在 x = 1）。四個角與四條邊的比例
#   取自一般鞋楦的半面，所以對過去幾乎不歪斜。外框一定要是凸的，裡面的點才保證不會重疊；
#   每條邊都往外鼓一點（不是直線），邊界上的三角形才不會被壓扁。
# 'square'：單位正方形。最簡單，但楦頂面的邊只有楦底線的三分之一長，卻一樣佔一整邊，格線會嚴重歪斜。
#   留著只是為了對照。
#
# 每條邊是一條二次曲線：起點、控制點、終點，照逆時針的方向。
TEMPLATES: dict[str, dict[str, tuple[tuple[float, float], tuple[float, float], tuple[float, float]]]] = {
    'upper': {
        'feather': ((0.0, 0.0), (0.62, -0.13), (1.0, 0.047)),  # 後跟點 → 鞋頭點
        'front-center': ((1.0, 0.047), (0.72, 0.21), (0.385, 0.237)),  # 鞋頭點 → 楦頂面前端
        'top': ((0.385, 0.237), (0.2275, 0.2345), (0.07, 0.22)),  # 楦頂面前端 → 後端
        'back-center': ((0.07, 0.22), (-0.01, 0.12), (0.0, 0.0)),  # 楦頂面後端 → 後跟點
    },
    'square': {
        'feather': ((0.0, 0.0), (0.5, 0.0), (1.0, 0.0)),
        'front-center': ((1.0, 0.0), (1.0, 0.5), (1.0, 1.0)),
        'top': ((1.0, 1.0), (0.5, 1.0), (0.0, 1.0)),
        'back-center': ((0.0, 1.0), (0.0, 0.5), (0.0, 0.0)),
    },
}
DEFAULT_TEMPLATE = 'upper'


def template_side(template: str, side: str, fractions: Floats) -> Floats:
    """外框的一條邊上，從起點算起、佔這條邊長度某個比例的位置。"""
    start, control, end = (np.array(p) for p in TEMPLATES[template][side])
    s = np.linspace(0.0, 1.0, 4001)[:, None]
    curve = (1 - s) ** 2 * start + 2 * s * (1 - s) * control + s**2 * end
    travelled = cumulative_length(curve)
    at = np.asarray(fractions) * travelled[-1]
    return np.stack([np.interp(at, travelled, curve[:, k]) for k in range(2)], axis=1)


def template_outline(template: str, count: int = 200) -> Floats:
    """外框的一圈（逆時針），畫圖與檢查用。"""
    fractions = np.linspace(0.0, 1.0, count, endpoint=False)
    return np.vstack([template_side(template, side, fractions) for side in TEMPLATES[template]])


def _shared_coordinates(
    points: Floats,
    triangles: Ints,
    local: dict[int, int],
    lines: dict[str, DatumLine],
    side: str,
    template: str,
) -> Floats:
    """把半面對到外框上：四條邊照比例 t 放在外框的四條邊上，裡面的點放在鄰居的加權平均上。"""
    boundary: dict[int, Floats] = {}
    placed = (
        (lines[FEATHER[side]], 'feather', lambda t: 1.0 - t),  # 楦底線的 t = 0 在鞋頭，外框的這條邊從後跟出發
        (lines['front-center'], 'front-center', lambda t: t),
        (lines[TOP_EDGE[side]], 'top', lambda t: 1.0 - t),  # 楦頂面的邊記成從後端到前端
        (lines['back-center'], 'back-center', lambda t: 1.0 - t),
    )
    for line, name, fraction in placed:
        positions = template_side(template, name, fraction(line.t))
        for vertex, position in zip(line.vertices, positions, strict=True):
            boundary[local[int(vertex)]] = position
    fixed = np.array(sorted(boundary), dtype=np.int64)
    return _mean_value_map(points, triangles, fixed, np.array([boundary[i] for i in fixed]))


def build_charts(
    mesh: LastMesh, *, method: str = 'arap', landmarks: bool = True, template: str = DEFAULT_TEMPLATE
) -> LastCharts:
    """替一支鞋楦算出兩張地圖、通用座標與基準線上的比例。

    `method` 是攤平的演算法；`landmarks` 決定比例 t 要不要用基準點對齊；`template` 是通用座標的外框。
    """
    lines: dict[str, DatumLine] = {}
    for name in (*CENTER_LINES, *FEATHER.values(), *TOP_EDGE.values()):
        ids = np.array(mesh.lines[name], dtype=np.int64)
        anchors = []
        if landmarks:
            for landmark, t in LANDMARK_T.get(name, []):
                anchors.append((int(np.flatnonzero(ids == mesh.landmarks[landmark])[0]), t))
        points = mesh.vertices[ids]
        lines[name] = DatumLine(ids, line_parameters(points, anchors), points)

    charts: dict[str, Chart] = {}
    for side in SIDES:
        faces = mesh.triangles[mesh.regions == REGIONS.index(side)]
        points, triangles, original = submesh(mesh.vertices, faces)
        local = {int(old): new for new, old in enumerate(original)}
        pins = (local[mesh.landmarks['heel']], local[mesh.landmarks['toe']])
        uv = _side_view_frame(flatten(points, triangles, pins, method), points, side)

        shared = _shared_coordinates(points, triangles, local, lines, side, template)

        # 三角形在地圖上一律逆時針，查表時才不用分兩種情形
        area = triangle_areas(uv, triangles)
        if (area > 0).all():
            pass
        elif (area < 0).all():
            triangles = triangles[:, ::-1].copy()
        else:
            raise ValueError(f'{side} 的地圖有翻面的三角形')
        charts[side] = Chart(original, triangles, points, uv, shared)
    return LastCharts(charts, lines, dict(mesh.landmarks))


def with_template(charts: LastCharts, template: str) -> LastCharts:
    """同一組地圖，通用座標換一個外框重算。"""
    result = {}
    for side, chart in charts.charts.items():
        local = {int(old): new for new, old in enumerate(chart.vertices)}
        # 算的時候三角形要照楦面原本的方向（內側的地圖是翻面的）
        shared = _shared_coordinates(chart.points, chart.triangles, local, charts.lines, side, template)
        result[side] = Chart(chart.vertices, chart.triangles, chart.points, chart.uv, shared)
    return LastCharts(result, charts.lines, charts.landmarks)


# ── 存檔與讀檔 ────────────────────────────────────────────────────────────────


def _numbers(values: Floats, decimals: int) -> list[float]:
    return [round(float(v), decimals) + 0.0 for v in values.ravel()]


def surface_document(mesh: LastMesh) -> dict[str, object]:
    return {
        'format': 'shoemaker.last.surface',
        'version': 0,
        'vertices': _numbers(mesh.vertices, POSITION_DECIMALS),
        'triangles': [int(v) for v in mesh.triangles.ravel()],
        'regions': {'names': list(REGIONS), 'of': [int(v) for v in mesh.regions]},
    }


def charts_document(charts: LastCharts) -> dict[str, object]:
    return {
        'format': 'shoemaker.last.charts',
        'version': 0,
        'template': DEFAULT_TEMPLATE,
        'charts': {
            side: {
                'vertices': [int(v) for v in chart.vertices],
                'triangles': [int(v) for v in chart.triangles.ravel()],
                'uv': _numbers(chart.uv, POSITION_DECIMALS),
                'shared': _numbers(chart.shared, SHARED_DECIMALS),
            }
            for side, chart in charts.charts.items()
        },
        'lines': {
            name: {'vertices': [int(v) for v in line.vertices], 't': _numbers(line.t, SHARED_DECIMALS)}
            for name, line in charts.lines.items()
        },
        'landmarks': dict(charts.landmarks),
    }


def dump(document: dict[str, object]) -> str:
    """一個欄位一行。陣列很長，不縮排。"""
    body = ',\n'.join(
        f'  {json.dumps(key)}: {json.dumps(value, ensure_ascii=False, separators=(",", ":"))}'
        for key, value in document.items()
    )
    return '{\n' + body + '\n}\n'


def load(folder: Path) -> tuple[Floats, Ints, LastCharts]:
    """讀一個鞋楦套件的網格與地圖。實驗都用讀回來的資料做，和之後網頁讀到的是同一份數字。"""
    surface = json.loads((folder / 'surface.json').read_text(encoding='utf-8'))
    data = json.loads((folder / 'charts.json').read_text(encoding='utf-8'))
    vertices = np.array(surface['vertices'], dtype=float).reshape(-1, 3)
    triangles = np.array(surface['triangles'], dtype=np.int64).reshape(-1, 3)
    charts = {}
    for side, chart in data['charts'].items():
        ids = np.array(chart['vertices'], dtype=np.int64)
        charts[side] = Chart(
            ids,
            np.array(chart['triangles'], dtype=np.int64).reshape(-1, 3),
            vertices[ids],
            np.array(chart['uv'], dtype=float).reshape(-1, 2),
            np.array(chart['shared'], dtype=float).reshape(-1, 2),
        )
    lines = {}
    for name, line in data['lines'].items():
        ids = np.array(line['vertices'], dtype=np.int64)
        lines[name] = DatumLine(ids, np.array(line['t'], dtype=float), vertices[ids])
    return vertices, triangles, LastCharts(charts, lines, data['landmarks'])


# ── 查表 ──────────────────────────────────────────────────────────────────────


class Locator:
    """在平面上的一組三角形裡找「這個點在哪一個三角形、重心座標是多少」。用格子加速。"""

    def __init__(self, positions: Floats, triangles: Ints, cells: int = 64) -> None:
        self.positions = positions
        self.triangles = triangles
        self.low = positions.min(axis=0)
        span = positions.max(axis=0) - self.low
        self.cells = cells
        self.step = np.maximum(span, 1e-12) / cells
        self.buckets: dict[tuple[int, int], list[int]] = {}
        corners = positions[triangles]
        first = np.floor((corners.min(axis=1) - self.low) / self.step).astype(int)
        last = np.floor((corners.max(axis=1) - self.low) / self.step).astype(int)
        for index in range(len(triangles)):
            for i in range(max(first[index, 0], 0), min(last[index, 0], cells - 1) + 1):
                for j in range(max(first[index, 1], 0), min(last[index, 1], cells - 1) + 1):
                    self.buckets.setdefault((i, j), []).append(index)

    def barycentric(self, triangle: int, point: Floats) -> tuple[float, float, float]:
        a, b, c = self.positions[self.triangles[triangle]]
        v0, v1, v2 = b - a, c - a, point - a
        denominator = v0[0] * v1[1] - v0[1] * v1[0]
        w1 = (v2[0] * v1[1] - v2[1] * v1[0]) / denominator
        w2 = (v0[0] * v2[1] - v0[1] * v2[0]) / denominator
        return float(1.0 - w1 - w2), float(w1), float(w2)

    def locate(self, point: Floats) -> tuple[int, tuple[float, float, float]]:
        """回傳（三角形、重心座標）。點在邊界外一點點也算：選「最不在外面」的那個三角形。

        同一格裡照三角形的編號由小到大找，兩種語言才會挑到同一個。
        """
        cell = np.clip(np.floor((point - self.low) / self.step).astype(int), 0, self.cells - 1)
        best = -1
        best_weights = (0.0, 0.0, 0.0)
        best_inside = -np.inf
        for reach in (0, 1, 2):
            for i in range(cell[0] - reach, cell[0] + reach + 1):
                for j in range(cell[1] - reach, cell[1] + reach + 1):
                    if max(abs(i - cell[0]), abs(j - cell[1])) != reach:
                        continue
                    for triangle in self.buckets.get((i, j), ()):
                        weights = self.barycentric(triangle, point)
                        inside = min(weights)
                        if inside > best_inside or (inside == best_inside and triangle < best):
                            best, best_weights, best_inside = triangle, weights, inside
            if best_inside >= -1e-9:
                break
        if best < 0:
            raise ValueError(f'地圖上找不到這個點附近的三角形：{point}')
        return best, best_weights


def refine(points: Floats, spacing: float = LIFT_SPACING) -> Floats:
    """把折線加密到相鄰兩點不超過 `spacing`。原本的點都留著。

    地圖上的一段直線換到楦面上是彎的（楦面本身是彎的），所以換到 3D 之前要先加密；
    不然地圖上幾乎是直線的曲線只有兩三個點，換過去連起來會切過楦面。
    """
    pieces = [points[:1]]
    for start, end in pairwise(points):
        count = max(1, int(np.ceil(float(np.linalg.norm(end - start)) / spacing)))
        steps = np.arange(1, count)[:, None] / count
        pieces += [start + (end - start) * steps, end[None, :]]
    return np.vstack(pieces)


class ChartLookup:
    """一張地圖的各種換算：地圖 ↔ 3D ↔ 通用座標。"""

    def __init__(self, chart: Chart) -> None:
        self.chart = chart
        self.by_uv = Locator(chart.uv, chart.triangles)
        self.by_shared = Locator(chart.shared, chart.triangles)
        self._finders: dict[str, Any] = {}

    def _many(self, key: str, positions: Floats, locator: Locator, points: Floats, values: Floats) -> Floats:
        """一次換算很多個點。先用快的方法找三角形，找不到的（剛好在邊界上的）再一個一個找。"""
        if key not in self._finders:
            mesh = Triangulation(positions[:, 0], positions[:, 1], self.chart.triangles)
            self._finders[key] = mesh.get_trifinder()
        found = np.asarray(self._finders[key](points[:, 0], points[:, 1]))
        result = np.empty((len(points), values.shape[1]))
        inside = found >= 0
        corners = positions[self.chart.triangles[found[inside]]]
        v0, v1 = corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]
        v2 = points[inside] - corners[:, 0]
        denominator = v0[:, 0] * v1[:, 1] - v0[:, 1] * v1[:, 0]
        w1 = (v2[:, 0] * v1[:, 1] - v2[:, 1] * v1[:, 0]) / denominator
        w2 = (v0[:, 0] * v2[:, 1] - v0[:, 1] * v2[:, 0]) / denominator
        weights = np.stack([1 - w1 - w2, w1, w2], axis=1)
        result[inside] = np.einsum('ij,ijk->ik', weights, values[self.chart.triangles[found[inside]]])
        for index in np.flatnonzero(~inside):
            result[index] = self._mix(values, *locator.locate(points[index]))
        return result

    def to_3d_many(self, uv: Floats) -> Floats:
        return self._many('uv', self.chart.uv, self.by_uv, uv, self.chart.points)

    def values_many(self, uv: Floats, values: Floats) -> Floats:
        """地圖上的一批點，內插地圖頂點上的任何一種值（例如法線）。"""
        return self._many('uv', self.chart.uv, self.by_uv, uv, values)

    def to_shared_many(self, uv: Floats) -> Floats:
        return self._many('uv', self.chart.uv, self.by_uv, uv, self.chart.shared)

    def from_shared_many(self, shared: Floats) -> Floats:
        return self._many('shared', self.chart.shared, self.by_shared, shared, self.chart.uv)

    def _mix(self, values: Floats, triangle: int, weights: tuple[float, float, float]) -> Floats:
        a, b, c = values[self.chart.triangles[triangle]]
        return np.asarray(weights[0] * a + weights[1] * b + weights[2] * c)

    def to_3d(self, uv: Floats) -> Floats:
        return self._mix(self.chart.points, *self.by_uv.locate(uv))

    def to_shared(self, uv: Floats) -> Floats:
        return self._mix(self.chart.shared, *self.by_uv.locate(uv))

    def from_shared(self, shared: Floats) -> Floats:
        return self._mix(self.chart.uv, *self.by_shared.locate(shared))

    def jacobian(self, values: Floats, triangle: int) -> Floats:
        """這個三角形上「地圖上移動一公釐，`values` 變多少」。"""
        ids = self.chart.triangles[triangle]
        uv = self.chart.uv[ids]
        image = values[ids]
        edges = np.stack([uv[1] - uv[0], uv[2] - uv[0]], axis=1)
        return np.stack([image[1] - image[0], image[2] - image[0]], axis=1) @ np.linalg.inv(edges)

    def triangle_toward(self, uv: Floats, direction: Floats) -> int:
        """從這個點往這個方向走一點點會進到哪個三角形。點在邊界或三角形的邊上時用它決定要用哪一個。"""
        length = float(np.linalg.norm(direction))
        if length == 0.0:
            return self.by_uv.locate(uv)[0]
        return self.by_uv.locate(uv + direction / length * 1e-4)[0]


def line_point(line: DatumLine, t: float, values: Floats | None = None) -> Floats:
    """基準線上比例 t 的位置。`values` 給的是線上每個頂點的某種座標；不給就是 3D 位置。"""
    source = line.points if values is None else values
    return np.array([np.interp(t, line.t, source[:, k]) for k in range(source.shape[1])])


def line_in_chart(chart: Chart, line: DatumLine, values: Floats) -> Floats:
    """基準線的每個頂點在這張地圖上的某種座標（`values` 是地圖頂點的座標）。"""
    local = {int(v): i for i, v in enumerate(chart.vertices)}
    return values[[local[int(v)] for v in line.vertices]]


def chart_quality(chart: Chart) -> dict[str, float]:
    return report(chart.points, chart.triangles, chart.uv).summary()


def chart_kinks(chart: Chart, directions: int = 36) -> Floats:
    """地圖上的一條直線換到楦面之後，在每一條網格邊上會折幾度（把兩邊的三角形攤平到同一個平面上量）。

    地圖到楦面的換算是一個三角形一個三角形各自的，相鄰兩個三角形的伸縮不一樣，直線過去就會折一下。
    每條內部的邊回傳各個方向裡最大的折角（度）。地圖完全沒有變形的話全部是 0。
    """
    triangles = chart.triangles
    owner: dict[tuple[int, int], list[tuple[int, int]]] = {}
    for index, triangle in enumerate(triangles):
        for corner in range(3):
            a, b = int(triangle[corner]), int(triangle[(corner + 1) % 3])
            owner.setdefault((min(a, b), max(a, b)), []).append((index, int(triangle[(corner + 2) % 3])))
    inner = [(edge, pair) for edge, pair in owner.items() if len(pair) == 2]
    a = np.array([edge[0] for edge, _ in inner])
    b = np.array([edge[1] for edge, _ in inner])
    frames = []
    for which in (0, 1):
        opposite = np.array([pair[which][1] for _, pair in inner])
        along = chart.points[b] - chart.points[a]
        along /= np.linalg.norm(along, axis=1, keepdims=True)
        away = chart.points[opposite] - chart.points[a]
        across = away - np.einsum('ij,ij->i', away, along)[:, None] * along
        across /= np.linalg.norm(across, axis=1, keepdims=True)
        if which == 1:  # 第二個三角形攤平後在邊的另一側
            across = -across
        # 這個三角形在地圖上的兩個邊向量 → 攤平後的兩個邊向量
        flat = np.stack([chart.uv[b] - chart.uv[a], chart.uv[opposite] - chart.uv[a]], axis=2)
        e1, e2 = chart.points[b] - chart.points[a], chart.points[opposite] - chart.points[a]
        unfolded = np.stack(
            [
                np.stack([np.einsum('ij,ij->i', e1, along), np.einsum('ij,ij->i', e2, along)], axis=1),
                np.stack([np.einsum('ij,ij->i', e1, across), np.einsum('ij,ij->i', e2, across)], axis=1),
            ],
            axis=1,
        )
        frames.append(unfolded @ np.linalg.inv(flat))
    worst = np.zeros(len(inner))
    for angle in np.linspace(0.0, np.pi, directions, endpoint=False):
        heading = np.array([np.cos(angle), np.sin(angle)])
        first, second = frames[0] @ heading, frames[1] @ heading
        cosine = np.einsum('ij,ij->i', first, second) / (
            np.linalg.norm(first, axis=1) * np.linalg.norm(second, axis=1)
        )
        worst = np.maximum(worst, np.degrees(np.arccos(np.clip(cosine, -1.0, 1.0))))
    return worst
