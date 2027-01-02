"""楦面地圖：讀鞋楦套件的網格與地圖，在地圖座標、3D 位置與通用座標之間換算。

設計檔裡的線都畫在「楦面地圖」上（``docs/adr/0002-lines-on-the-last-surface.md``）：內側、外側各一張
攤平的圖，單位公釐。製成段要把地圖上的點換成鞋楦上的 3D 位置與法線，零件才長得出厚度。
地圖與 3D 用的是同一組三角形，地圖上任何一點靠它所在的三角形內插，所以來回換算只差浮點數的捨入
（``docs/adr/0016-last-charts-and-shared-coordinates.md``）。

這個模組做兩件事：

- **讀**：``load(folder)`` 讀一個鞋楦套件。套件完不完整、指紋對不對交給 ``shoemaker.last`` 檢查，
  這裡只負責把 ``surface.json`` 與 ``charts.json`` 的內容讀成陣列，並確認陣列彼此對得上。
- **查**：``ChartLookup`` 把地圖上的一批點換成 3D 位置、法線、通用座標，或從 3D 找回地圖。

**落在地圖外面的點不會被外插。** 實驗程式遇到界外的點，會拿最近的三角形往外延伸算出一個位置，
不說一聲；結果是零件超出鞋楦的那一段被悄悄畫到楦面之外。這裡的規矩是：

- ``locate`` 一定回報每個點離地圖多遠（公釐），界外的點給的是「地圖上最近的位置」，不是延伸出去的位置。
- ``to_3d_many`` 這些換算在有點超出 ``tolerance`` 時丟 ``OutsideChartError``，說出是第幾個點、超出多少。
  容許的範圍預設是設計檔的座標精度（0.001 公釐）：存檔時捨入造成的那一點點出界會被貼回邊界上。

**落在三角形邊上的點歸給編號最小的三角形。** 離某個三角形的邊不到 1e-9 公釐就算在它上面；同時在好幾個
三角形上時選編號最小的。地圖在邊的兩側是連續的，選哪一個算出來的位置都一樣（差在 1e-9 公釐以內），
但規則寫死之後，兩種語言、不同的機器才會挑到同一個三角形。

產生地圖的程式（攤平半面、對到通用座標的外框）不在這裡：那是做示範鞋楦的工具，在 ``spikes/``。

代號：

| 代號 | 意思 |
|---|---|
| ``last-package-invalid`` | 鞋楦套件沒通過 ``shoemaker last check`` |
| ``last-data-missing`` | 套件裡沒有網格或地圖的資料檔 |
| ``last-data-shape`` | 資料檔的內容不是預期的樣子 |
| ``last-surface-open`` | 鞋楦的網格沒有封閉，分不出裡外 |
| ``chart-triangle-degenerate`` | 地圖上有面積是零的三角形 |
| ``chart-triangle-flipped`` | 地圖上有翻面的三角形（地圖摺到自己身上） |
| ``chart-point-shape`` | 要查的點不是 n×2（或 n×3）的有限數字 |
| ``chart-values-shape`` | 要內插的值和地圖的頂點對不上 |
| ``outside-chart`` | 有點落在地圖外面（``OutsideChartError``） |
| ``line-not-on-chart`` | 基準線不在這張地圖的邊界上 |
| ``line-parameter`` | 基準線上的比例不在 0 到 1 之間 |
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np
from scipy.spatial import cKDTree

from shoemaker.errors import CodedError
from shoemaker.last import METADATA, fingerprint, package_problems
from shoemaker.mesh import (
    Floats,
    Ints,
    check_triangles,
    closed_problems,
    signed_volume,
    triangle_areas,
    triangle_keys,
    vertex_normals,
)
from shoemaker.shared import constants
from shoemaker.shoe import read_json

__all__ = [
    'CHARTS_FILE',
    'LIFT_SPACING',
    'ON_CHART',
    'ON_EDGE',
    'ON_SHARED',
    'ON_SHARED_EDGE',
    'SURFACE_FILE',
    'Chart',
    'ChartLookup',
    'DatumLine',
    'LastCharts',
    'Located',
    'Locator',
    'OutsideChartError',
    'line_in_chart',
    'line_point',
    'load',
    'refine',
    'with_upper_normals',
]

SURFACE_FILE = 'surface.json'
CHARTS_FILE = 'charts.json'
SURFACE_FORMAT = 'shoemaker.last.surface'
CHARTS_FORMAT = 'shoemaker.last.charts'
DATA_VERSION = 0
"""這兩個資料檔還是草稿（``docs/spec/last-package.md``），沒有列進 ``schema/``；形狀由這裡檢查。"""

LIFT_SPACING = 0.5
"""地圖上的折線換到 3D 之前，先加密到相鄰兩點不超過這個距離（公釐）。兩種語言用同一個數字。"""

ON_EDGE = 1e-9
"""離三角形的邊這麼近就算在邊上（公釐）。遠小於資料檔的精度（1e-5），遠大於浮點數的捨入（1e-13）。"""

ON_CHART = 1e-3
"""離地圖這麼近還算在地圖上（公釐），會被貼回邊界。等於設計檔存座標的精度。"""

ON_SHARED = 1e-6
"""通用座標上「還算在外框裡」的距離。通用座標的一個單位大約是一個楦長，所以這相當於萬分之幾公釐。"""

ON_SHARED_EDGE = 1e-12
"""通用座標上「算在邊上」的距離。資料檔存到小數 9 位，浮點數的捨入在 1e-16 上下。"""

_PAIRS_PER_CHUNK = 250_000
"""一次最多比這麼多對（點、邊界邊）或（點、三角形）；分批做，記憶體才不會隨點數暴增。"""


# ── 資料 ──────────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Chart:
    """一張地圖。頂點用這張地圖自己的編號；陣列都不能改寫。"""

    name: str
    """``lateral``（外側）或 ``medial``（內側）。"""
    vertices: Ints
    """每個頂點在整支鞋楦網格裡的編號。"""
    triangles: Ints
    """m×3，用地圖自己的編號；在地圖上一律逆時針。"""
    points: Floats
    """每個頂點的 3D 位置（n×3，公釐）。"""
    normals: Floats
    """每個頂點朝鞋楦外面的單位法線（n×3），只用鞋面的三角形算（``with_upper_normals``）。
    零件的厚度沿著它長出去。"""
    uv: Floats
    """每個頂點在地圖上的位置（n×2，公釐）。"""
    shared: Floats
    """每個頂點的通用座標（n×2）。"""


@dataclass(frozen=True, slots=True)
class DatumLine:
    """一條基準線：鞋楦上的一條 3D 折線，也是相鄰地圖的邊界。"""

    name: str
    vertices: Ints
    """線上的頂點在整支鞋楦網格裡的編號，照 ``t`` 由小到大。"""
    t: Floats
    """每個頂點在線上的比例（0 到 1）。比例由鞋楦套件定義，設計檔只記數字。"""
    points: Floats
    """每個頂點的 3D 位置。"""


@dataclass(frozen=True, slots=True)
class LastCharts:
    """一支鞋楦：整支的網格、兩張地圖、基準線與基準點。"""

    last_id: str
    fingerprint: str
    """套件的指紋。設計檔綁定的是不是這一支，比的就是它與 ``last_id``。"""
    template: str
    """通用座標用的外框名稱。"""
    foot: str
    """哪一腳：``left`` 或 ``right``。照這支鞋楦做出來的紙版就是這一腳的，另一腳要鏡射。"""
    size: str
    """尺碼：尺碼系統與數值中間一個空格，像 ``EU 42``。數值是文字（有半號與寬度的寫法）。"""
    vertices: Floats
    """整支鞋楦的頂點（n×3，公釐）。"""
    triangles: Ints
    """整支鞋楦的三角形，一律朝外（從外面看是逆時針）。"""
    normals: Floats
    """整支鞋楦每個頂點朝外的單位法線，楦底與楦頂面的三角形也算在內。楦底線與統口是折角，
    那裡的法線是兩面的平均，不能拿來長鞋面零件的厚度；零件用 ``Chart.normals``。"""
    charts: Mapping[str, Chart]
    lines: Mapping[str, DatumLine]
    landmarks: Mapping[str, int]
    """基準點：名稱 → 整支鞋楦網格裡的頂點編號。"""


# ── 讀 ────────────────────────────────────────────────────────────────────────


def _shape_error(at: str, message: str) -> CodedError:
    return CodedError('last-data-shape', at, message)


def _field(document: Mapping[str, Any], key: str, kind: type, at: str) -> Any:
    value = document.get(key)
    if not isinstance(value, kind):
        names: dict[type, str] = {dict: '物件', list: '清單', str: '文字'}
        raise _shape_error(f'{at} {key}', f'要是{names[kind]}')
    return value


def _floats(document: Mapping[str, Any], key: str, width: int, at: str) -> Floats:
    """一串數字，每 ``width`` 個一組。"""
    value = _field(document, key, list, at)
    if len(value) % width or not all(type(number) in (int, float) for number in value):
        raise _shape_error(f'{at} {key}', f'要是一串數字，個數是 {width} 的倍數')
    return np.array(value, dtype=np.float64).reshape(-1, width)


def _indices(document: Mapping[str, Any], key: str, width: int, limit: int, at: str) -> Ints:
    """一串編號，每 ``width`` 個一組，都在 0 到 ``limit - 1`` 之間。"""
    value = _field(document, key, list, at)
    if len(value) % width or not all(type(number) is int for number in value):
        raise _shape_error(f'{at} {key}', f'要是一串整數，個數是 {width} 的倍數')
    if value and not (min(value) >= 0 and max(value) < limit):
        raise _shape_error(f'{at} {key}', f'編號要在 0 到 {limit - 1} 之間')
    return np.array(value, dtype=np.int64).reshape(-1, width)


def _document(folder: Path, name: str, expected: str) -> dict[str, Any]:
    document = read_json(folder / name)
    if not isinstance(document, dict):
        raise _shape_error(name, '最外層要是物件')
    if document.get('format') != expected or document.get('version') != DATA_VERSION:
        raise _shape_error(
            name,
            f'要是 {expected} 第 {DATA_VERSION} 版，'
            f'讀到的是 {document.get("format")} 第 {document.get("version")} 版',
        )
    return document


def _frozen[Array: np.ndarray[Any, Any]](array: Array) -> Array:
    """讀進來的陣列是很多地方共用的，鎖起來不准改寫；要改的人得自己複製一份。"""
    array.setflags(write=False)
    return array


def _surface(folder: Path) -> tuple[Floats, Ints, Floats]:
    document = _document(folder, SURFACE_FILE, SURFACE_FORMAT)
    vertices = _floats(document, 'vertices', 3, SURFACE_FILE)
    triangles = _indices(document, 'triangles', 3, len(vertices), SURFACE_FILE)
    problems = closed_problems(triangles)
    volume = 0.0 if problems else signed_volume(vertices, triangles)
    if problems or volume == 0:
        raise CodedError(
            'last-surface-open',
            f'{SURFACE_FILE} triangles',
            '鞋楦的網格要是封閉的，才分得出哪一面朝外：' + ('；'.join(problems) or '體積是零'),
        )
    if volume < 0:  # 三角形朝裡面：整支翻過來，法線才會朝外
        triangles = triangles[:, ::-1].copy()
    return vertices, triangles, vertex_normals(vertices, triangles)


def _chart(name: str, document: Mapping[str, Any], surface: Floats) -> Chart:
    """讀一張地圖。法線先留空：跨過中線的頂點要兩張地圖都讀進來才算得出來。"""
    at = f'{CHARTS_FILE} charts.{name}'
    ids = _indices(document, 'vertices', 1, len(surface), at).reshape(-1)
    if len(np.unique(ids)) != len(ids):
        raise _shape_error(f'{at} vertices', '同一個頂點列了不只一次')
    triangles = _indices(document, 'triangles', 3, len(ids), at)
    uv = _floats(document, 'uv', 2, at)
    shared = _floats(document, 'shared', 2, at)
    for key, values in (('uv', uv), ('shared', shared)):
        if len(values) != len(ids):
            raise _shape_error(
                f'{at} {key}', f'要有 {len(ids)} 個位置（每個頂點一個），讀到 {len(values)} 個'
            )
    if len(triangles) == 0:
        raise _shape_error(f'{at} triangles', '地圖上沒有三角形')
    flipped = np.flatnonzero(triangle_areas(uv, triangles) <= 0)
    if len(flipped):
        raise CodedError(
            'chart-triangle-flipped',
            f'{at} triangles[{int(flipped[0])}]',
            f'地圖上的三角形要一律逆時針而且有面積（共 {len(flipped)} 個不是）',
        )
    return Chart(
        name,
        _frozen(ids),
        _frozen(triangles),
        _frozen(surface[ids]),
        np.zeros((len(ids), 3)),
        _frozen(uv),
        _frozen(shared),
    )


def with_upper_normals(charts: Mapping[str, Chart], vertices: Floats, triangles: Ints) -> dict[str, Chart]:
    """替每張地圖填上法線：只用兩張地圖（鞋面）的三角形算。

    ``vertices`` 與 ``triangles`` 是整支鞋楦的網格，三角形要已經朝外。

    - **楦底與楦頂面的三角形不算。** 楦底線與統口是接近直角的折角；把另一面也平均進來的話，邊上的法線會往
      那一面倒約五十度，碰到楦底線的零件厚度就長歪，還會伸到楦底下面。
    - **兩張地圖的三角形一起算。** 中線上的頂點兩側都有鞋面；各算各的會有兩個方向，零件在中線上就會裂開。

    地圖的三角形要都是鞋楦網格的三角形，每個頂點都要用到；不是的話法線沒有意義，丟 ``last-data-shape``。
    """
    size = len(vertices)
    surface = triangle_keys(triangles, size)
    mine = {name: triangle_keys(chart.vertices[chart.triangles], size) for name, chart in charts.items()}
    for name, keys in mine.items():
        foreign = np.flatnonzero(~np.isin(keys, surface))
        if len(foreign):
            raise _shape_error(
                f'{CHARTS_FILE} charts.{name} triangles[{int(foreign[0])}]',
                f'這個三角形不是鞋楦網格裡的三角形（共 {len(foreign)} 個）',
            )
        unused = np.setdiff1d(np.arange(len(charts[name].vertices)), charts[name].triangles)
        if len(unused):
            raise _shape_error(
                f'{CHARTS_FILE} charts.{name} vertices[{int(unused[0])}]',
                f'這個頂點沒被地圖的任何三角形用到（共 {len(unused)} 個）',
            )
    upper = triangles[np.isin(surface, np.concatenate(list(mine.values())))]
    used, packed = np.unique(upper, return_inverse=True)
    normals = np.zeros((size, 3))
    normals[used] = vertex_normals(vertices[used], packed.reshape(-1, 3).astype(np.int64))
    return {name: replace(chart, normals=_frozen(normals[chart.vertices])) for name, chart in charts.items()}


def _line(name: str, document: Mapping[str, Any], surface: Floats) -> DatumLine:
    at = f'{CHARTS_FILE} lines.{name}'
    ids = _indices(document, 'vertices', 1, len(surface), at).reshape(-1)
    t = _floats(document, 't', 1, at).reshape(-1)
    if len(ids) < 2 or len(t) != len(ids):
        raise _shape_error(at, '線上至少要兩個頂點，而且每個頂點各有一個比例 t')
    if t[0] != 0 or t[-1] != 1 or (np.diff(t) <= 0).any():
        raise _shape_error(f'{at} t', '比例要從 0 排到 1，每個頂點都要比前一個大')
    points = surface[ids]
    still = np.flatnonzero(np.linalg.norm(np.diff(points, axis=0), axis=1) == 0)
    if len(still):
        raise _shape_error(
            f'{at} vertices[{int(still[0]) + 1}]', '和前一個頂點在同一個位置，線在這裡沒有方向'
        )
    return DatumLine(name, _frozen(ids), _frozen(t), _frozen(points))


def load(folder: Path) -> LastCharts:
    """讀一個鞋楦套件的網格與地圖。

    先用 ``shoemaker.last.package_problems`` 確認套件完整、每個檔的指紋都對（和 ``shoemaker last check``
    是同一個檢查）；有問題就不往下讀，因為指紋不對的地圖上畫的線會落在錯的地方。

    讀進來之後另外確認：鞋楦的網格封閉（三角形朝裡面的話整支翻成朝外）；共用的固定值裡列的每張地圖、
    每條基準線都在；基準線上的頂點都是相鄰地圖的頂點；地圖的三角形都是鞋楦網格的三角形。任何一項不對都丟 ``CodedError``，
    位置寫到是哪個檔的哪個欄位。
    """
    if not (folder / METADATA).is_file():
        raise CodedError('last-package-invalid', folder.name, f'找不到 {METADATA}，這不是鞋楦套件的資料夾')
    problems = package_problems(folder)
    if problems:
        raise CodedError(
            'last-package-invalid',
            folder.name,
            f'鞋楦套件有 {len(problems)} 個問題（{problems[0]}）；請執行 shoemaker last check 看全部',
        )
    metadata = read_json(folder / METADATA)
    if not isinstance(metadata, dict):  # package_problems 已經檢查過形狀，這裡只是讓型別檢查知道
        raise CodedError('last-package-invalid', folder.name, f'{METADATA} 的最外層要是物件')
    listed = {entry['path'] for entry in metadata['files']}
    for name in (SURFACE_FILE, CHARTS_FILE):
        if name not in listed:
            raise CodedError(
                'last-data-missing',
                f'{folder.name}/{name}',
                '這個鞋楦套件沒有這個資料檔（只有中繼資料的套件不能拿來製成）',
            )

    vertices, triangles, normals = _surface(folder)
    document = _document(folder, CHARTS_FILE, CHARTS_FORMAT)
    template = _field(document, 'template', str, CHARTS_FILE)
    shared = constants()

    chart_documents = _field(document, 'charts', dict, CHARTS_FILE)
    charts: dict[str, Chart] = {}
    for name in shared.charts:
        if not isinstance(chart_documents.get(name), dict):
            raise _shape_error(f'{CHARTS_FILE} charts', f'少了 {name} 這張地圖')
        charts[name] = _chart(name, chart_documents[name], vertices)
    charts = with_upper_normals(charts, vertices, triangles)

    line_documents = _field(document, 'lines', dict, CHARTS_FILE)
    lines: dict[str, DatumLine] = {}
    for name, sides in shared.line_charts.items():
        if not isinstance(line_documents.get(name), dict):
            raise _shape_error(f'{CHARTS_FILE} lines', f'少了 {name} 這條基準線')
        lines[name] = _line(name, line_documents[name], vertices)
        for side in sides:
            _local_ids(charts[side], lines[name])
    for name, line_document in line_documents.items():
        if name not in lines:
            if not isinstance(line_document, dict):
                raise _shape_error(f'{CHARTS_FILE} lines.{name}', '要是物件')
            lines[name] = _line(name, line_document, vertices)

    landmarks = _field(document, 'landmarks', dict, CHARTS_FILE)
    for name, vertex in landmarks.items():
        if type(vertex) is not int or not 0 <= vertex < len(vertices):
            raise _shape_error(f'{CHARTS_FILE} landmarks.{name}', f'要是 0 到 {len(vertices) - 1} 的頂點編號')

    return LastCharts(
        last_id=metadata['id'],
        fingerprint=fingerprint(folder),
        template=template,
        foot=metadata['foot'],
        size=f'{metadata["size"]["system"]} {metadata["size"]["value"]}',
        vertices=_frozen(vertices),
        triangles=_frozen(triangles),
        normals=_frozen(normals),
        charts=charts,
        lines=lines,
        landmarks=dict(landmarks),
    )


# ── 基準線 ────────────────────────────────────────────────────────────────────


def _local_ids(chart: Chart, line: DatumLine) -> Ints:
    """基準線的每個頂點在這張地圖裡是第幾個。"""
    size = int(max(chart.vertices.max(), line.vertices.max())) + 1
    local = np.full(size, -1, dtype=np.int64)
    local[chart.vertices] = np.arange(len(chart.vertices), dtype=np.int64)
    found: Ints = local[line.vertices]
    missing = np.flatnonzero(found < 0)
    if len(missing):
        raise CodedError(
            'line-not-on-chart',
            f'lines.{line.name}',
            f'這條線的第 {int(missing[0])} 個頂點不在 {chart.name} 的地圖上（共 {len(missing)} 個）',
        )
    return found


def line_in_chart(chart: Chart, line: DatumLine, values: Floats) -> Floats:
    """基準線的每個頂點在這張地圖上的某種座標。

    ``values`` 是地圖頂點的座標（例如 ``chart.uv``）；回傳的每一列對應線上的一個頂點。
    掛在基準線上的點沒有自己的地圖座標，要靠這個把「線上的比例」換成地圖邊界上的位置。
    """
    if len(values) != len(chart.vertices):
        raise CodedError(
            'chart-values-shape',
            'values',
            f'要有 {len(chart.vertices)} 列（{chart.name} 地圖的每個頂點一列）',
        )
    return np.asarray(values[_local_ids(chart, line)], dtype=np.float64)


def line_point(line: DatumLine, t: float, values: Floats | None = None) -> Floats:
    """基準線上比例 ``t`` 的位置。

    ``values`` 是線上每個頂點的某種座標（例如 ``line_in_chart`` 算出來的地圖座標）；不給就是 3D 位置。
    相鄰兩個頂點之間照比例直線內插。``t`` 不在 0 到 1 之間時丟 ``CodedError``，不悄悄夾到端點。
    """
    if not (math.isfinite(t) and 0.0 <= t <= 1.0):
        raise CodedError('line-parameter', f'lines.{line.name}', f'比例 t 要在 0 到 1 之間，收到 {t}')
    source = line.points if values is None else values
    if len(source) != len(line.t):
        raise CodedError(
            'chart-values-shape', 'values', f'要有 {len(line.t)} 列（{line.name} 線上的每個頂點一列）'
        )
    return np.array([np.interp(t, line.t, source[:, column]) for column in range(source.shape[1])])


def refine(points: Floats, spacing: float = LIFT_SPACING) -> Floats:
    """把折線加密到相鄰兩點不超過 ``spacing``。原本的點都留著，新的點等分原本的每一段。

    地圖上的一段直線換到楦面上是彎的（楦面本身是彎的）。地圖上幾乎是直線的曲線只有兩三個點，
    不先加密就換過去，連起來會切過楦面（實測偏到 7 公釐）。
    """
    if points.ndim != 2 or not (math.isfinite(spacing) and spacing > 0):
        raise CodedError('chart-point-shape', 'points', '折線要是 n×k 的陣列，間距要是正數')
    if len(points) < 2:
        return points.copy()
    start, end = points[:-1], points[1:]
    # 個數與索引要用平台自己的整數（intp）：32 位元的 Python（瀏覽器裡的執行環境）不收 int64 的重複次數
    pieces = np.maximum(1, np.ceil(np.linalg.norm(end - start, axis=1) / spacing).astype(np.intp))
    segment = np.repeat(np.arange(len(pieces)), pieces)
    step = np.arange(len(segment)) - np.repeat(np.cumsum(pieces) - pieces, pieces)
    # 每一段的第 0 步是原本的起點，原樣照抄；其餘的步從起點往終點內插
    inner = start[segment] + (end[segment] - start[segment]) * (step / pieces[segment])[:, None]
    refined = np.where((step == 0)[:, None], start[segment], inner)
    return np.vstack([refined, points[-1:]])


# ── 查 ────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Located:
    """一批點各自落在哪裡。"""

    triangle: Ints
    """每個點所在的三角形；不在任何三角形上的點，是離它最近的那個三角形。"""
    weights: Floats
    """n×3 的重心座標，都不是負的、加起來是 1。界外的點給的是最近的位置，不是往外延伸的位置。"""
    distance: Floats
    """每個點離這片三角形多遠（公釐，或查的那種座標的單位）。落在上面的是 0。"""


class OutsideChartError(CodedError):
    """有點落在地圖外面。``indices`` 是第幾個點，``distance`` 是各自超出多少。"""

    def __init__(self, at: str, points: Floats, indices: Ints, distance: Floats, unit: str) -> None:
        worst = int(np.argmax(distance))
        where = '、'.join(f'{value:.3f}' for value in points[indices[worst]])
        super().__init__(
            'outside-chart',
            at,
            f'{len(indices)} 個點落在外面，最遠的是第 {int(indices[worst])} 個點（{where}），'
            f'超出 {float(distance[worst]):.6g} {unit}',
        )
        self.indices = indices
        self.distance = distance


def _check_points(points: Floats, width: int, at: str) -> None:
    if (
        not isinstance(points, np.ndarray)
        or points.ndim != 2
        or points.shape[1] != width
        or points.dtype.kind != 'f'
    ):
        raise CodedError('chart-point-shape', at, f'要查的點要是 n×{width} 的浮點數陣列')
    if not np.isfinite(points).all():
        bad = np.flatnonzero(~np.isfinite(points).all(axis=1))
        raise CodedError('chart-point-shape', f'{at}[{int(bad[0])}]', '座標不是有限的數字')


class Locator:
    """在平面上的一組三角形裡找「這個點在哪一個三角形、重心座標是多少」。

    用格子加速：每一格記下外框碰到它的三角形，查的時候只看點所在那一格裡的三角形。
    建好之後不會再變；同一個 ``Locator`` 可以重複查。

    規則（和格子切多細無關）：

    1. 點離某個三角形的每一條邊都不超過 ``on_edge``（在裡面，或剛好在邊上）就算落在它上面。
    2. 落在好幾個三角形上時（在共用的邊或頂點上），選編號最小的。
    3. 不落在任何三角形上的點是界外：回報它到最近的邊界邊的距離，位置給邊界上最近的那一點。
    """

    def __init__(self, positions: Floats, triangles: Ints, *, on_edge: float, at: str = 'triangles') -> None:
        """``positions`` 是頂點在平面上的位置（n×2），``triangles`` 是 m×3 的頂點編號。

        三角形不能有面積是零的，繞向要全部相同（不然這片三角形摺到自己身上，一個點會同時在兩個地方）。
        ``at`` 是錯誤訊息裡怎麼稱呼這片三角形。
        """
        _check_points(positions, 2, at)
        check_triangles(triangles, len(positions), at=at)
        if len(triangles) == 0:
            raise CodedError('chart-triangle-degenerate', at, '沒有三角形可以查')
        corners = positions[triangles]
        origin = corners[:, 0]
        first = corners[:, 1] - origin
        second = corners[:, 2] - origin
        doubled = first[:, 0] * second[:, 1] - first[:, 1] * second[:, 0]
        flat = np.flatnonzero(doubled == 0)
        if len(flat):
            raise CodedError(
                'chart-triangle-degenerate', f'{at}[{int(flat[0])}]', f'三角形的面積是零（共 {len(flat)} 個）'
            )
        turned = np.flatnonzero(np.sign(doubled) != np.sign(doubled[0]))
        if len(turned):
            raise CodedError(
                'chart-triangle-flipped',
                f'{at}[{int(turned[0])}]',
                f'這個三角形的繞向和第一個相反（共 {len(turned)} 個）；這片三角形摺到自己身上了',
            )
        self._at = at
        self._on_edge = on_edge
        self._count = len(triangles)
        self._origin = origin
        self._first = first
        self._second = second
        self._doubled = doubled
        # 每個角到對邊的高。重心座標乘上它就是點到那條邊的距離，「在邊上」才能用公釐來定義
        opposite = np.stack(
            [
                np.linalg.norm(corners[:, 2] - corners[:, 1], axis=1),
                np.linalg.norm(second, axis=1),
                np.linalg.norm(first, axis=1),
            ],
            axis=1,
        )
        self._height = np.abs(doubled)[:, None] / opposite

        # 格子：大約一個三角形一格，格子接近正方形
        self._low = positions.min(axis=0)
        span = positions.max(axis=0) - self._low
        size = math.sqrt(float(span[0] * span[1]) / len(triangles))
        self._cells = np.clip(np.ceil(span / size), 1, 4096).astype(np.int64)
        self._step = span / self._cells
        low = self._cell(corners.min(axis=1) - on_edge)
        high = self._cell(corners.max(axis=1) + on_edge)
        wide = high[:, 1] - low[:, 1] + 1
        covered = ((high[:, 0] - low[:, 0] + 1) * wide).astype(np.intp)  # 原因見 refine
        owner = np.repeat(np.arange(len(triangles), dtype=np.int64), covered)
        nth = np.arange(len(owner), dtype=np.int64) - np.repeat(np.cumsum(covered) - covered, covered)
        cell = (low[owner, 0] + nth // wide[owner]) * self._cells[1] + low[owner, 1] + nth % wide[owner]
        # 穩定排序：同一格裡的三角形維持編號由小到大，「選編號最小的」才只要取第一個
        order = np.argsort(cell, kind='stable')
        self._bucket = owner[order]
        self._bucket_start = np.searchsorted(cell[order], np.arange(int(self._cells.prod()) + 1))

        # 邊界：只被一個三角形用到的邊，照（三角形、第幾個角）的順序
        start = triangles.astype(np.int64).reshape(-1)
        end = np.roll(triangles, -1, axis=1).astype(np.int64).reshape(-1)
        lonely = np.flatnonzero(~np.isin(end * len(positions) + start, start * len(positions) + end))
        if len(lonely) == 0:  # 平面上繞向一致的三角形不可能沒有邊界；沒有就是疊了不只一層
            raise CodedError('chart-triangle-flipped', at, '這片三角形沒有邊界，不是攤在平面上的一片')
        self._edge_triangle = lonely // 3
        self._edge_corner = lonely % 3
        self._edge_start = positions[start[lonely]]
        self._edge_along = positions[end[lonely]] - self._edge_start
        self._edge_length2 = (self._edge_along**2).sum(axis=1)

    def _cell(self, points: Floats) -> Ints:
        """每個點在第幾格。外框以外的點算在最靠近的那一格（先夾住再轉成整數，很遠的點才不會溢位）。"""
        index = np.clip(np.floor((points - self._low) / self._step), 0, self._cells - 1)
        return np.asarray(index, dtype=np.int64)

    def locate(self, points: Floats) -> Located:
        """找出每個點落在哪個三角形、重心座標是多少、離這片三角形多遠。``points`` 是 n×2。"""
        _check_points(points, 2, 'points')
        count = len(points)
        triangle = np.full(count, -1, dtype=np.int64)
        weights = np.zeros((count, 3))
        distance = np.zeros(count)
        if count == 0:
            return Located(triangle, weights, distance)

        cell = self._cell(points)
        key = cell[:, 0] * self._cells[1] + cell[:, 1]
        begin = self._bucket_start[key]
        offered = (self._bucket_start[key + 1] - begin).astype(np.intp)  # 原因見 refine
        first_pair = np.cumsum(offered) - offered
        asker = np.repeat(np.arange(count, dtype=np.int64), offered)
        nth = np.arange(len(asker), dtype=np.int64) - np.repeat(first_pair, offered)
        candidate = self._bucket[np.repeat(begin, offered) + nth]

        offset = points[asker] - self._origin[candidate]
        first, second, doubled = self._first[candidate], self._second[candidate], self._doubled[candidate]
        w1 = (offset[:, 0] * second[:, 1] - offset[:, 1] * second[:, 0]) / doubled
        w2 = (first[:, 0] * offset[:, 1] - first[:, 1] * offset[:, 0]) / doubled
        w0 = 1.0 - w1 - w2
        # 重心座標乘上那個角的高，就是點離對邊多遠（在三角形外面那一側是負的）
        height = self._height[candidate]
        depth = np.minimum(np.minimum(w0 * height[:, 0], w1 * height[:, 1]), w2 * height[:, 2])
        on_it = depth >= -self._on_edge
        # 每個點的候選三角形已經照編號排好，第一個「落在上面」的就是編號最小的
        rank = np.where(on_it, np.arange(len(asker), dtype=np.int64), len(asker))
        asked = offered > 0
        chosen = np.full(count, len(asker), dtype=np.int64)
        if asked.any():
            chosen[asked] = np.minimum.reduceat(rank, first_pair[asked])
        inside = chosen < len(asker)
        pair = chosen[inside]
        triangle[inside] = candidate[pair]
        weights[inside] = np.stack([w0[pair], w1[pair], w2[pair]], axis=1)
        # 在容差內、但算出來稍微在邊外面的點：貼回邊上，重心座標才不會有負的
        if (weights < 0).any():
            below = (weights < 0).any(axis=1)
            clipped = np.maximum(weights[below], 0.0)
            weights[below] = clipped / clipped.sum(axis=1, keepdims=True)

        outside = np.flatnonzero(~inside)
        if len(outside):
            self._nearest_boundary(points, outside, triangle, weights, distance)
        return Located(triangle, weights, distance)

    def _nearest_boundary(
        self, points: Floats, outside: Ints, triangle: Ints, weights: Floats, distance: Floats
    ) -> None:
        """界外的點：找最近的邊界邊，把結果填進 ``triangle``、``weights``、``distance``。

        距離一樣時選先出現的邊界邊（三角形編號小的）。
        """
        chunk = max(1, _PAIRS_PER_CHUNK // len(self._edge_start))
        for begin in range(0, len(outside), chunk):
            ids = outside[begin : begin + chunk]
            offset = points[ids][:, None, :] - self._edge_start[None, :, :]
            ratio = np.clip(
                (offset * self._edge_along[None, :, :]).sum(axis=2) / self._edge_length2, 0.0, 1.0
            )
            gap = offset - ratio[:, :, None] * self._edge_along[None, :, :]
            squared = (gap**2).sum(axis=2)
            edge = np.argmin(squared, axis=1)
            row = np.arange(len(ids))
            along = ratio[row, edge]
            corner = self._edge_corner[edge]
            triangle[ids] = self._edge_triangle[edge]
            weights[ids, corner] = 1.0 - along
            weights[ids, (corner + 1) % 3] = along
            distance[ids] = np.sqrt(squared[row, edge])


def _dot(a: Floats, b: Floats) -> Floats:
    """一列一列各自的內積。"""
    return np.asarray(np.einsum('ij,ij->i', a, b), dtype=np.float64)


def closest_on_triangles(points: Floats, corners: Floats) -> tuple[Floats, Floats]:
    """每個 3D 點到對應的那個三角形最近的位置：回傳（距離，重心座標）。

    先投影到三角形的平面；投影落在三角形外面的，改成三條邊上最近的位置。
    """
    a, b, c = corners[:, 0], corners[:, 1], corners[:, 2]
    ab, ac = b - a, c - a
    normal = np.cross(ab, ac)
    offset = points - a
    d00, d01, d11 = _dot(ab, ab), _dot(ab, ac), _dot(ac, ac)
    d20, d21 = _dot(offset, ab), _dot(offset, ac)
    denominator = d00 * d11 - d01 * d01
    v = (d11 * d20 - d01 * d21) / denominator
    w = (d00 * d21 - d01 * d20) / denominator
    weights = np.stack([1.0 - v - w, v, w], axis=1)
    height = np.abs(_dot(offset, normal)) / np.sqrt(_dot(normal, normal))
    distance = np.where((v >= 0) & (w >= 0) & (v + w <= 1), height, np.inf)
    for first, second in ((0, 1), (1, 2), (2, 0)):
        start, end = corners[:, first], corners[:, second]
        segment = end - start
        ratio = np.clip(_dot(points - start, segment) / _dot(segment, segment), 0.0, 1.0)
        away = points - (start + ratio[:, None] * segment)
        gap = np.sqrt(_dot(away, away))
        better = gap < distance
        on_edge = np.zeros_like(weights)
        on_edge[:, first] = 1.0 - ratio
        on_edge[:, second] = ratio
        weights = np.where(better[:, None], on_edge, weights)
        distance = np.where(better, gap, distance)
    return distance, weights


class ChartLookup:
    """一張地圖的各種換算：地圖 ↔ 3D ↔ 通用座標。

    建的時候就把查表要用的格子與鄰近搜尋都準備好（示範鞋楦的一張地圖約 30 毫秒），之後不再改變，
    也沒有「用到才算」的暫存。地圖換成 3D 一次查一萬個點約 10 到 20 毫秒；3D 找回地圖要確認是最近的，
    一萬個點約半秒到一秒。

    ``*_many`` 的換算在有點落在地圖外面（超出 ``tolerance``）時丟 ``OutsideChartError``。
    想自己處理界外的點（例如製成前的診斷要說出是哪個零件、超出多少），先呼叫 ``locate``，
    看過 ``distance`` 之後再用 ``mix`` 內插。
    """

    def __init__(self, chart: Chart) -> None:
        self.chart = chart
        self.by_uv = Locator(chart.uv, chart.triangles, on_edge=ON_EDGE, at=f'{chart.name} 的地圖')
        self.by_shared = Locator(
            chart.shared, chart.triangles, on_edge=ON_SHARED_EDGE, at=f'{chart.name} 的通用座標'
        )
        self._corners = chart.points[chart.triangles]
        flat = np.flatnonzero(triangle_areas(chart.points, chart.triangles) == 0)
        if len(flat):
            raise CodedError(
                'chart-triangle-degenerate',
                f'{chart.name} 的楦面[{int(flat[0])}]',
                f'三角形在鞋楦上的面積是零（共 {len(flat)} 個）',
            )
        centers = self._corners.mean(axis=1)
        self._centers = cKDTree(centers)
        # 三角形上離中心最遠的是某個角；用它估計「中心這麼遠的三角形，最近也有多遠」
        self._reach = float(np.linalg.norm(self._corners - centers[:, None, :], axis=2).max())

    # ── 共用 ──

    def locate(self, uv: Floats) -> Located:
        """地圖上的一批點各自落在哪個三角形，離地圖多遠。不丟界外的錯誤，由呼叫端決定怎麼處理。"""
        return self.by_uv.locate(uv)

    def mix(self, found: Located, values: Floats) -> Floats:
        """用查到的三角形與重心座標，內插地圖頂點上的任何一種值（每個頂點一列）。"""
        if values.ndim != 2 or len(values) != len(self.chart.vertices):
            raise CodedError(
                'chart-values-shape',
                'values',
                f'要是 {len(self.chart.vertices)} 列的陣列（{self.chart.name} 地圖的每個頂點一列）',
            )
        return np.asarray(
            np.einsum('ij,ijk->ik', found.weights, values[self.chart.triangles[found.triangle]]),
            dtype=np.float64,
        )

    def _on(self, locator: Locator, points: Floats, tolerance: float, unit: str) -> Located:
        found = locator.locate(points)
        off = np.flatnonzero(found.distance > tolerance)
        if len(off):
            what = '地圖' if locator is self.by_uv else '通用座標的外框'
            raise OutsideChartError(f'{self.chart.name} 的{what}', points, off, found.distance[off], unit)
        return found

    # ── 地圖 → 其他 ──

    def to_3d_many(self, uv: Floats, *, tolerance: float = ON_CHART) -> Floats:
        """地圖上的一批點（n×2，公釐）在鞋楦上的 3D 位置（n×3）。"""
        return self.mix(self._on(self.by_uv, uv, tolerance, '公釐'), self.chart.points)

    def normals_many(self, uv: Floats, *, tolerance: float = ON_CHART) -> Floats:
        """地圖上的一批點在鞋楦上朝外的單位法線（n×3）。零件的厚度沿著它長出去。"""
        normals = self.mix(self._on(self.by_uv, uv, tolerance, '公釐'), self.chart.normals)
        return np.asarray(normals / np.linalg.norm(normals, axis=1, keepdims=True), dtype=np.float64)

    def values_many(self, uv: Floats, values: Floats, *, tolerance: float = ON_CHART) -> Floats:
        """地圖上的一批點，內插地圖頂點上的任何一種值（``values`` 每個頂點一列）。"""
        return self.mix(self._on(self.by_uv, uv, tolerance, '公釐'), values)

    def to_shared_many(self, uv: Floats, *, tolerance: float = ON_CHART) -> Floats:
        """地圖上的一批點的通用座標（n×2）。"""
        return self.mix(self._on(self.by_uv, uv, tolerance, '公釐'), self.chart.shared)

    # ── 其他 → 地圖 ──

    def from_shared_many(self, shared: Floats, *, tolerance: float = ON_SHARED) -> Floats:
        """通用座標上的一批點在這張地圖上的位置（n×2，公釐）。"""
        return self.mix(self._on(self.by_shared, shared, tolerance, '（通用座標）'), self.chart.uv)

    def locate_3d(self, points: Floats) -> Located:
        """3D 的一批點（n×3）各自離這張地圖在鞋楦上的哪個位置最近。

        回傳的 ``distance`` 是點到那個位置的 3D 距離：點在楦面上就是 0，浮在楦面外面（例如已經加了厚度）
        或超出這張地圖的範圍就是正的，要不要接受由呼叫端決定。地圖上的位置用 ``mix(found, chart.uv)`` 取。

        找的時候不知道原本在哪個三角形：先取中心最近的幾個三角形算距離，再確認沒列進來的三角形不可能
        更近；不能確認就多取幾個再算，所以結果是確實最近的，不是碰運氣。一樣近的（差在 ``ON_EDGE`` 以內）
        選編號最小的三角形。
        """
        _check_points(points, 3, 'points')
        count = len(points)
        triangle = np.full(count, -1, dtype=np.int64)
        weights = np.zeros((count, 3))
        distance = np.zeros(count)
        total = len(self.chart.triangles)
        pending = np.arange(count, dtype=np.int64)
        take = min(16, total)
        while len(pending):
            unsure: list[Ints] = []
            chunk = max(1, _PAIRS_PER_CHUNK // take)
            for begin in range(0, len(pending), chunk):
                ids = pending[begin : begin + chunk]
                asked = points[ids]
                reached, near = self._centers.query(asked, k=take)
                reached = np.asarray(reached, dtype=np.float64).reshape(len(ids), take)
                near = np.asarray(near, dtype=np.int64).reshape(len(ids), take)
                gap, pair_weights = closest_on_triangles(
                    np.repeat(asked, take, axis=0), self._corners[near.reshape(-1)]
                )
                gap = gap.reshape(len(ids), take)
                closest = gap.min(axis=1)
                tied = gap <= closest[:, None] + ON_EDGE
                best = np.where(tied, near, total).min(axis=1)
                slot = np.argmax(near == best[:, None], axis=1)
                row = np.arange(len(ids))
                # 沒列進來的三角形，中心至少和列進來的最後一個一樣遠，
                # 所以它上面最近的點至少有「那個距離 − 三角形的半徑」這麼遠
                sure = (closest + ON_EDGE < reached[:, -1] - self._reach) | (take == total)
                done = ids[sure]
                triangle[done] = best[sure]
                weights[done] = pair_weights.reshape(len(ids), take, 3)[row, slot][sure]
                distance[done] = gap[row, slot][sure]
                unsure.append(ids[~sure])
            pending = np.concatenate(unsure)
            take = min(take * 4, total)
        return Located(triangle, weights, distance)
