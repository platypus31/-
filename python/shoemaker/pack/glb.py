"""組好的鞋寫成 glTF 的單檔格式（``.glb``）。

一般的 3D 軟體與網頁都打得開，可以轉、可以一個一個零件藏起來。每個零件是一個節點，照結構系統分組；
零件的內部代號、目錄編號、中文名稱放在節點的 ``extras``。

座標照原本的公釐、Z 朝上存，由最上面的節點換成格式規定的公尺、Y 朝上。這樣檔案裡的數字和其他輸出對得起來。
法線讓布料看起來是平滑的：一片布的外面、裡面、側邊各算各的，轉角才是利的。沒有給分面的實體（鞋底）不寫法線，
軟體會照格式的規定把每個三角形畫成平的。

**拆解圖是檔案裡的一段動畫**，名稱是 ``explode``，長 1 秒：第 0 秒是組好的樣子，第 1 秒每個零件搬到拆開的位置
（``Body.pull``），中間是直線走過去。用的是格式本來就有的動畫，所以一般的 3D 軟體都能播、能停在中間；
沒有任何零件要搬動時不寫這一段。搬多少是製成核心算的（``shoemaker.assemble.explode``），看的軟體只負責播。

自己寫檔，不用函式庫：同樣的輸入要得到逐位元組相同的檔，而且要的只是這個格式的一小部分。
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from shoemaker.mesh import Floats, Ints, vertex_normals

__all__ = ['DEFAULT_COLOR', 'EXPLODE', 'Body', 'write_glb']

DEFAULT_COLOR = '#b8b8b8'
"""配色方案沒有指定顏色的零件用這個灰。"""

EXPLODE = 'explode'
"""拆解圖那一段動畫的名稱。看的程式用這個名稱找。"""

FLOAT, UNSIGNED_INT = 5126, 5125
ARRAY_BUFFER, ELEMENT_ARRAY_BUFFER = 34962, 34963


@dataclass(frozen=True, slots=True)
class Body:
    """放進 3D 檔的一個實體。"""

    name: str
    """節點的名稱，只用英數。"""
    group: str
    """放在哪一組（結構系統的代號）。"""
    color: str | None
    """``#rrggbb``。"""
    extras: dict[str, Any]
    points: Floats
    triangles: Ints
    faces: Ints | None = None
    """每個三角形在哪一面；同一面的才互相平滑。"""
    pull: tuple[float, float, float] = (0.0, 0.0, 0.0)
    """拆解圖上整個搬動多少（公釐，和 ``points`` 同一個座標）。都是 0 就是不動。"""


def write_glb(bodies: Sequence[Body]) -> bytes:
    """把幾個實體寫成一個 ``.glb`` 檔的內容。組照第一次出現的順序排。"""
    writer = _Writer()
    groups: dict[str, list[int]] = {}
    nodes: list[dict[str, Any]] = [{}]
    meshes, materials = [], []
    for index, body in enumerate(bodies):
        meshes.append({'name': body.name, 'primitives': [{**writer.add(body), 'material': index}]})
        materials.append(_material(body))
        groups.setdefault(body.group, []).append(len(nodes))
        nodes.append({'name': body.name, 'mesh': index, 'extras': body.extras})
    moved = [(1 + index, body.pull) for index, body in enumerate(bodies) if any(body.pull)]
    tops = []
    for group, children in groups.items():
        tops.append(len(nodes))
        nodes.append({'name': group, 'children': children})
    half = float(np.sqrt(0.5))
    nodes[0] = {'name': 'shoe', 'rotation': [-half, 0, 0, half], 'scale': [0.001] * 3, 'children': tops}
    document = {
        'asset': {'version': '2.0', 'generator': 'shoemaker'},
        'scene': 0,
        'scenes': [{'nodes': [0]}],
        'nodes': nodes,
        'meshes': meshes,
        'materials': materials,
        **({'animations': [writer.explode(moved)]} if moved else {}),
        'accessors': writer.accessors,
        'bufferViews': writer.views,
        'buffers': [{'byteLength': len(writer.data)}],
    }
    text = json.dumps(document, ensure_ascii=False, separators=(',', ':')).encode()
    text += b' ' * (-len(text) % 4)
    chunks = [(b'JSON', text), (b'BIN\0', bytes(writer.data))]
    body_bytes = b''.join(len(data).to_bytes(4, 'little') + kind + data for kind, data in chunks)
    return b'glTF' + (2).to_bytes(4, 'little') + (12 + len(body_bytes)).to_bytes(4, 'little') + body_bytes


class _Writer:
    """把陣列依序放進一塊位元組，記下各在哪裡。"""

    def __init__(self) -> None:
        self.data = bytearray()
        self.views: list[dict[str, Any]] = []
        self.accessors: list[dict[str, Any]] = []

    def add(self, body: Body) -> dict[str, Any]:
        points, normals, triangles = _shaded(body)
        attributes = {'POSITION': self._array(points, bounds=True)}
        if normals is not None:
            attributes['NORMAL'] = self._array(normals)
        return {'attributes': attributes, 'indices': self._indices(triangles)}

    def explode(self, moved: Sequence[tuple[int, tuple[float, float, float]]]) -> dict[str, Any]:
        """拆解圖的動畫。``moved`` 是要搬動的節點與各自搬多少；時間兩格（0 與 1 秒）大家共用一份。"""
        times = np.array([0.0, 1.0], dtype='<f4')
        clock = self._put(times.tobytes(), None, FLOAT, 2, 'SCALAR', {'min': [0.0], 'max': [1.0]})
        samplers, channels = [], []
        for node, pull in moved:
            stops = np.array([(0.0, 0.0, 0.0), pull], dtype='<f4')
            samplers.append(
                {
                    'input': clock,
                    'output': self._put(stops.tobytes(), None, FLOAT, 2, 'VEC3', {}),
                    'interpolation': 'LINEAR',
                }
            )
            channels.append({'sampler': len(samplers) - 1, 'target': {'node': node, 'path': 'translation'}})
        return {'name': EXPLODE, 'samplers': samplers, 'channels': channels}

    def _array(self, values: Floats, *, bounds: bool = False) -> int:
        stored = values.astype('<f4')
        extra = {'min': stored.min(axis=0).tolist(), 'max': stored.max(axis=0).tolist()} if bounds else {}
        return self._put(stored.tobytes(), ARRAY_BUFFER, FLOAT, len(stored), 'VEC3', extra)

    def _indices(self, triangles: Ints) -> int:
        stored = triangles.reshape(-1).astype('<u4')
        return self._put(stored.tobytes(), ELEMENT_ARRAY_BUFFER, UNSIGNED_INT, len(stored), 'SCALAR', {})

    def _put(
        self, data: bytes, target: int | None, component: int, count: int, kind: str, extra: dict[str, Any]
    ) -> int:
        """``target`` 是頂點或索引才有；動畫的資料不是給顯示卡的，格式規定不寫。"""
        view = {'buffer': 0, 'byteOffset': len(self.data), 'byteLength': len(data)}
        self.views.append(view if target is None else {**view, 'target': target})
        self.data += data  # 每一項都是四個位元組的倍數，所以一直是對齊的
        self.accessors.append(
            {
                'bufferView': len(self.views) - 1,
                'componentType': component,
                'count': count,
                'type': kind,
                **extra,
            }
        )
        return len(self.accessors) - 1


def _shaded(body: Body) -> tuple[Floats, Floats | None, Ints]:
    """頂點、法線與三角形。有分面的話，每一面用自己的一份頂點。"""
    points = np.round(body.points, 4)  # 最後幾位會跟著處理器跑，不寫進檔案
    if body.faces is None:
        return points, None, body.triangles
    every_point, every_normal, every_triangle = [], [], []
    start = 0
    for face in np.unique(body.faces):
        used, packed = np.unique(body.triangles[body.faces == face], return_inverse=True)
        triangles = packed.reshape(-1, 3).astype(np.int64)
        every_point.append(points[used])
        every_normal.append(np.round(vertex_normals(body.points[used], triangles), 4))
        every_triangle.append(triangles + start)
        start += len(used)
    normals = np.vstack(every_normal)
    return (
        np.vstack(every_point),
        normals / np.linalg.norm(normals, axis=1, keepdims=True),
        np.vstack(every_triangle),
    )


def _material(body: Body) -> dict[str, Any]:
    color = body.color or DEFAULT_COLOR
    channels = [int(color[start : start + 2], 16) / 255 for start in (1, 3, 5)]
    # 網頁的色碼是給螢幕看的，格式要的是線性的亮度
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return {
        'name': body.name,
        'pbrMetallicRoughness': {
            'baseColorFactor': [*(round(c, 6) for c in linear), 1],
            'metallicFactor': 0,
            'roughnessFactor': 0.85,
        },
    }
