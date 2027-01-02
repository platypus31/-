"""要比的那份工作：同一支程式在本機的 Python 與瀏覽器裡的 Python 各跑一次。

只用正式的核心（``shoemaker``）與它的依賴，不知道自己在哪裡跑。回傳的東西分三種：花的時間、
結果的數字（座標用 64 位元浮點數原樣帶出去，比對才看得到最後幾位）、環境的版本。

在本機直接跑：``uv run python -m spikes.s12_core_in_browser.work 輸出檔.json``
"""

from __future__ import annotations

import base64
import io
import json
import platform
import sys
import time
from collections.abc import Callable
from importlib.metadata import version
from pathlib import Path
from typing import Any

import ezdxf
import numpy as np
import shapely
from scipy.sparse import coo_array
from scipy.sparse.csgraph import connected_components

from shoemaker.flatten import distortion, flatten
from shoemaker.last.charts import Chart, ChartLookup, load
from shoemaker.mesh import boundary_loops, triangle_areas, weld
from shoemaker.paths import repo_root

LASTS = ('demo-a', 'demo-b', 'demo-c')
SIDES = ('lateral', 'medial')
LIBRARIES = ('numpy', 'scipy', 'shapely', 'ezdxf', 'jsonschema')
REPEATS = 5
POINTS = 10_000

Floats = np.ndarray
Ints = np.ndarray


def _pack(array: Floats) -> dict[str, Any]:
    data = np.ascontiguousarray(array, dtype='<f8')
    return {'shape': list(data.shape), 'base64': base64.b64encode(data.tobytes()).decode()}


def _timed[Result](call: Callable[[], Result], repeats: int = REPEATS) -> tuple[Result, list[float]]:
    """連做幾次，每一次花幾秒都記下來（第一次可能比較慢，不丟掉）。"""
    seconds = []
    for _ in range(repeats):
        started = time.perf_counter()
        result = call()
        seconds.append(time.perf_counter() - started)
    return result, seconds


def half(chart: Chart) -> tuple[Floats, Ints]:
    """整張地圖那一半的楦面：攤平最壞的情況。內側的地圖是鏡射的，繞向轉回來才和楦面一致。"""
    triangles = chart.triangles if chart.name == 'lateral' else chart.triangles[:, ::-1]
    return chart.points, np.ascontiguousarray(triangles)


def piece(chart: Chart) -> tuple[Floats, Ints]:
    """像零件大小的一片：地圖中間一個橢圓蓋住的三角形。

    真的零件還沒有正式的程式可以切，所以用大小差不多的一塊代替（面積記在結果裡）。
    """
    low, high = chart.uv.min(axis=0), chart.uv.max(axis=0)
    offset = (chart.uv[chart.triangles].mean(axis=1) - (low + high) / 2) / ((high - low) / 2)
    _, triangles = half(chart)
    picked = triangles[(offset[:, 0] / 0.45) ** 2 + (offset[:, 1] / 0.6) ** 2 < 1]
    soup = chart.points[picked.reshape(-1)]
    welded = weld(soup, np.arange(len(soup), dtype=np.int64).reshape(-1, 3), 1e-6)
    # 橢圓可能被地圖的邊切成不相連的幾塊；只留最大的一塊
    links = welded.triangles
    start, end = links.reshape(-1), np.roll(links, -1, axis=1).reshape(-1)
    count = len(welded.vertices)
    graph = coo_array((np.ones(len(start)), (start, end)), shape=(count, count))
    label = connected_components(graph, directed=False)[1]
    biggest = np.bincount(label[links[:, 0]]).argmax()
    kept = links[label[links[:, 0]] == biggest]
    used, compact = np.unique(kept, return_inverse=True)
    return welded.vertices[used], compact.reshape(-1, 3).astype(np.int64)


def flatten_case(vertices: Floats, triangles: Ints) -> dict[str, Any]:
    loop = np.array(boundary_loops(triangles)[0])
    far = int(loop[np.argmax(np.linalg.norm(vertices[loop] - vertices[loop[0]], axis=1))])
    pins = (int(loop[0]), far)
    flat, seconds = _timed(lambda: flatten(vertices, triangles, pins))
    report, report_seconds = _timed(lambda: distortion(vertices, triangles, flat.positions))
    return {
        'vertices': len(vertices),
        'triangles': len(triangles),
        'area_cm2': float(triangle_areas(vertices, triangles).sum() / 100),
        'iterations': flat.iterations,
        'converged': flat.converged,
        'seconds': seconds,
        'report_seconds': report_seconds,
        'positions': _pack(flat.positions),
        'edge_ratio': _pack(report.edge_ratio),
    }


def lookup_case(chart: Chart) -> dict[str, Any]:
    """一萬個地圖上的點換成 3D。"""
    lookup, build = _timed(lambda: ChartLookup(chart), 1)
    picked = np.arange(POINTS) % len(chart.triangles)
    # 固定的內插比例，不用亂數：不同版本的函式庫，亂數的順序可能不同
    weights = np.array([0.2, 0.3, 0.5])
    uv = np.einsum('j,ijk->ik', weights, chart.uv[chart.triangles[picked]])
    points, seconds = _timed(lambda: lookup.to_3d_many(uv))
    return {'points': POINTS, 'build_seconds': build, 'seconds': seconds, 'positions': _pack(points)}


def polygon_case(chart: Chart) -> dict[str, Any]:
    """零件外形會用到的平面運算：聯集、差集、往外偏移。"""
    outline = shapely.Polygon(chart.uv[np.array(boundary_loops(chart.triangles)[0])])
    center = outline.representative_point()
    hole, patch = center.buffer(12.0), shapely.box(center.x, center.y, center.x + 60, center.y + 15)

    def run() -> shapely.Geometry:
        return outline.difference(hole).union(patch).buffer(8.0, join_style='mitre')

    shape, seconds = _timed(run)
    return {'seconds': seconds, 'area_mm2': float(shape.area), 'length_mm': float(shape.length)}


def dxf_case(positions: Floats) -> dict[str, Any]:
    """把一圈外形寫成 DXF 的文字、再讀回來。"""

    def run() -> tuple[str, Floats]:
        document = ezdxf.new('R2010', setup=False)
        document.modelspace().add_lwpolyline(np.round(positions, 3).tolist(), close=True)
        text = io.StringIO()
        document.write(text)
        again = ezdxf.read(io.StringIO(text.getvalue()))
        line = next(iter(again.modelspace().query('LWPOLYLINE')))
        return text.getvalue(), np.array(line.get_points('xy'))

    (text, points), seconds = _timed(run)
    return {
        'seconds': seconds,
        'bytes': len(text),
        'read_back_max_difference_mm': float(np.abs(points - np.round(positions, 3)).max()),
        'outline': _pack(points),
    }


def run() -> dict[str, Any]:
    result: dict[str, Any] = {
        'versions': {
            'python': platform.python_version(),
            'platform': sys.platform,
            **{name: version(name) for name in LIBRARIES},
        },
        'load': {},
        'flatten': {},
        'lookup': {},
    }
    for name in LASTS:
        # 讀套件時會用 jsonschema 檢查中繼資料的形狀、核對每個檔的指紋
        last, result['load'][name] = _timed(lambda name=name: load(repo_root() / 'data' / 'lasts' / name))
        for side in SIDES:
            chart = last.charts[side]
            result['flatten'][f'{name} {side} 半面'] = flatten_case(*half(chart))
            result['flatten'][f'{name} {side} 一片'] = flatten_case(*piece(chart))
            result['lookup'][f'{name} {side}'] = lookup_case(chart)
        if name == 'demo-a':
            chart = last.charts['lateral']
            result['polygon'] = polygon_case(chart)
            result['dxf'] = dxf_case(chart.uv[np.array(boundary_loops(chart.triangles)[0])])
    return result


if __name__ == '__main__':
    Path(sys.argv[1]).write_text(json.dumps(run(), ensure_ascii=False), encoding='utf-8')
