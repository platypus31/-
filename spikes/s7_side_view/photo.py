"""技術驗證七用的「照片」。

真的鞋款照片不能放進專案，所以用示範鞋楦自己做：把範例設計的線畫在示範鞋楦上，
再用一台有透視的鏡頭拍成圖。這樣每條線在照片上的位置是算得出來的，描完可以對答案。

鏡頭離得越近，透視越明顯（靠近鏡頭的那一面看起來比較大），所以同一組線做了幾種距離。

執行：uv run --group spikes python -m spikes.s7_side_view.photo
產出：out/photos/<視圖>-<距離>.png 與 out/photos/photos.json（每張圖的尺寸、對位用的兩個點、每條線在圖上的位置）
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.collections import LineCollection, PolyCollection

from spikes.common.charts import load
from spikes.common.design import LastSpace
from spikes.common.mesh import Floats, Ints
from spikes.common.plot import view_axes

HERE = Path(__file__).parent
ROOT = HERE.parent.parent
LAST = ROOT / 'data' / 'lasts' / 'demo-a'
SHOE = ROOT / 'spikes' / 's2_last_charts' / 'example.shoe.json'
OUT = HERE / 'out' / 'photos'

VIEWS = ('lateral', 'medial', 'top')
# 鏡頭到鞋楦中心的距離（公釐）。None 是沒有透視的正投影，當對照組。
DISTANCES: dict[str, float | None] = {'ortho': None, '3000': 3000.0, '1500': 1500.0, '800': 800.0}
PIXELS_PER_MM = 4.0
MARGIN_MM = 18.0
# 對位用的兩個點：鞋頭尖與後跟底。兩個都在基準線上，位置從鞋楦套件算得出來。
ANCHORS = {'toe': ('front-center', 0.0), 'heel': ('back-center', 0.0)}


def camera(points: Floats, view: str, center: Floats, distance: float | None) -> tuple[Floats, Floats]:
    """把 3D 的點投到照片上（公釐，通過鞋楦中心、垂直於視線的那個平面上的尺寸）。也回傳深度。"""
    right, up, toward = view_axes(view)
    relative = points - center
    depth = relative @ toward
    flat = np.stack([relative @ right, relative @ up], axis=-1)
    if distance is None:
        return flat, depth
    return flat * (distance / (distance - depth))[:, None], depth


def draw(
    path: Path,
    vertices: Floats,
    triangles: Ints,
    lines: dict[str, Floats],
    view: str,
    distance: float | None,
) -> dict[str, Any]:
    center = (vertices.min(axis=0) + vertices.max(axis=0)) / 2
    flat, depth = camera(vertices, view, center, distance)
    _, _, toward = view_axes(view)
    a, b, c = (vertices[triangles[:, i]] for i in range(3))
    normal = np.cross(b - a, c - a)
    normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-12)
    # 有透視時，「正面」要看從鏡頭到這個三角形的方向，不是固定的視線方向
    centroid = (a + b + c) / 3
    to_camera = toward[None, :] if distance is None else (center + toward * distance)[None, :] - centroid
    facing = np.einsum('ij,ij->i', normal, np.broadcast_to(to_camera, normal.shape)) > 0
    light = np.array([0.35, -0.45, 0.82])
    light /= np.linalg.norm(light)
    shade = 0.5 + 0.5 * np.clip(normal @ light, 0, 1)
    order = np.argsort(depth[triangles].mean(axis=1)[facing])
    polygons = flat[triangles][facing][order]
    base = np.array([0.86, 0.83, 0.78])
    colors = np.clip(shade[facing][order, None] * base[None, :], 0, 1)

    low = flat.min(axis=0) - MARGIN_MM
    high = flat.max(axis=0) + MARGIN_MM
    width, height = (np.ceil((high - low) * PIXELS_PER_MM)).astype(int)
    fig = plt.figure(figsize=(width / 100, height / 100), dpi=100)
    ax = fig.add_axes((0, 0, 1, 1))
    ax.add_collection(PolyCollection(list(polygons), facecolors=colors, edgecolors=colors, linewidths=0.3))

    def to_pixels(points: Floats) -> Floats:
        """照片上的位置（像素，原點在左上角，往下是正的）。"""
        return np.stack(
            [(points[:, 0] - low[0]) * PIXELS_PER_MM, (high[1] - points[:, 1]) * PIXELS_PER_MM], axis=-1
        )

    drawn: dict[str, list[list[float]]] = {}
    segments = []
    for name, line in lines.items():
        on_photo, line_depth = camera(line, view, center, distance)
        drawn[name] = np.round(to_pixels(on_photo), 3).tolist()
        # 只畫朝著鏡頭這一面的線（用深度粗略判斷：在鞋楦中心平面的這一側）
        if view == 'top' or float(np.median(line_depth)) > -1.0:
            segments.append(on_photo)
    ax.add_collection(LineCollection(segments, colors='#2b2b2b', linewidths=1.6, capstyle='round'))
    ax.set_xlim(low[0], high[0])
    ax.set_ylim(low[1], high[1])
    ax.set_aspect('equal')
    ax.axis('off')
    fig.patch.set_facecolor('#f4f2ee')
    fig.savefig(path, dpi=100, facecolor=fig.get_facecolor())
    plt.close(fig)
    return {
        'width': int(width),
        'height': int(height),
        'lines': drawn,
        'to_pixels': to_pixels,
        'center': center,
    }


def main() -> None:
    vertices, triangles, charts = load(LAST)
    space = LastSpace(charts)
    shoe = json.loads(SHOE.read_text(encoding='utf-8'))
    lines = {edge_id: space.in_space(shoe, edge_id) for edge_id in sorted(shoe['edges'])}
    anchors = {name: space.in_3d({'on': line, 't': t}) for name, (line, t) in ANCHORS.items()}
    OUT.mkdir(parents=True, exist_ok=True)
    document: dict[str, Any] = {
        'note': '示範鞋楦自己做的圖，不是真的鞋款照片。',
        'pixels_per_mm': PIXELS_PER_MM,
        'photos': {},
    }
    for view in VIEWS:
        for label, distance in DISTANCES.items():
            name = f'{view}-{label}'
            info = draw(OUT / f'{name}.png', vertices, triangles, lines, view, distance)
            points = np.array(list(anchors.values()))
            on_photo, _ = camera(points, view, info['center'], distance)
            pixels = np.round(info['to_pixels'](on_photo), 3).tolist()
            document['photos'][name] = {
                'file': f'{name}.png',
                'view': view,
                'camera_distance_mm': distance,
                'width': info['width'],
                'height': info['height'],
                'anchors': dict(zip(anchors, pixels, strict=True)),
                'lines': info['lines'],
            }
    (OUT / 'photos.json').write_text(
        json.dumps(document, ensure_ascii=False, separators=(',', ':')) + '\n', encoding='utf-8'
    )
    print(f'寫了 {len(document["photos"])} 張圖到 {OUT.relative_to(ROOT)}')


if __name__ == '__main__':
    main()
