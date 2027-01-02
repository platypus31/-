"""把鞋底套件讀進來、放到鞋上。

套件的網格用的就是它所配的那支鞋楦的座標，所以「放到鞋上」不是搬動，而是**確認它真的配得上**：

- 設計引用的是不是這個套件（代號與指紋）；
- 套件配的是不是這支鞋楦（代號與指紋）；
- 楦底線上每一處到鞋底表面的距離，都在套件自己說的容許範圍內。鞋底是照另一支鞋楦做的、單位弄錯、
  原點不同，都會在這裡露出來。

不自動把鞋底縮放或平移到配得上：鞋底是開模的實體，動了就不是那個模子做得出來的東西。

代號：

| 代號 | 意思 |
|---|---|
| ``sole-package-invalid`` | 套件不完整、被改過，或網格有問題 |
| ``sole-mismatch`` | 設計引用的不是這個套件 |
| ``sole-last-mismatch`` | 套件配的不是這支鞋楦 |
| ``sole-does-not-fit`` | 楦底線有一處離鞋底太遠 |
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from shoemaker.catalog import CatalogFiles
from shoemaker.errors import CodedError
from shoemaker.last.charts import LastCharts, closest_on_triangles
from shoemaker.mesh import Floats, Ints, signed_volume
from shoemaker.shared import constants
from shoemaker.shoe import read_json
from shoemaker.sole import METADATA, fingerprint, package_problems

__all__ = ['SoleLayer', 'SolePackage', 'furthest_gap', 'load', 'place']


@dataclass(frozen=True, slots=True)
class SoleLayer:
    """鞋底的一層：封閉、朝外的實體。"""

    id: str
    """層的代號，配色方案用它當鍵。"""
    code: str
    name: str
    material_class: str
    density: float | None
    points: Floats
    """頂點（n×3，公釐），和鞋楦同一個座標。"""
    triangles: Ints

    def volume(self) -> float:
        return signed_volume(self.points, self.triangles)


@dataclass(frozen=True, slots=True)
class SolePackage:
    sole_id: str
    name: str
    fingerprint: str
    last_id: str
    last_fingerprint: str
    tolerance: float
    layers: tuple[SoleLayer, ...]
    """照代號排。"""


def load(folder: Path, catalog: CatalogFiles) -> SolePackage:
    """讀一個鞋底套件。先做和 ``shoemaker sole check`` 相同的檢查，有問題就不往下讀。"""
    if not (folder / METADATA).is_file():
        raise CodedError('sole-package-invalid', folder.name, f'找不到 {METADATA}，這不是鞋底套件的資料夾')
    problems = package_problems(folder, catalog)
    if problems:
        raise CodedError(
            'sole-package-invalid', folder.name, f'套件有 {len(problems)} 個問題：' + '；'.join(problems)
        )
    document: Any = read_json(folder / METADATA)
    layers = []
    for layer_id, layer in sorted(document['layers'].items()):
        mesh: Any = read_json(folder / layer['file'])
        layers.append(
            SoleLayer(
                id=layer_id,
                code=layer['code'],
                name=layer['name'],
                material_class=layer['class'],
                density=layer.get('density'),
                points=np.array(mesh['points'], dtype=np.float64),
                triangles=np.array(mesh['triangles'], dtype=np.int64),
            )
        )
    fits = document['fits']
    return SolePackage(
        sole_id=document['id'],
        name=document['name'],
        fingerprint=fingerprint(folder),
        last_id=fits['last']['id'],
        last_fingerprint=fits['last']['hash'],
        tolerance=float(fits['tolerance']),
        layers=tuple(layers),
    )


def place(sole: SolePackage, last: LastCharts, bound: dict[str, str] | None) -> tuple[SoleLayer, ...]:
    """把鞋底放到鞋上，回傳每一層。配不上就丟 ``CodedError``。

    ``bound`` 是設計檔的 ``sole``（代號與指紋）；設計還沒決定用哪一個鞋底、只是先拿一個來看的時候給 ``None``。
    """
    if bound is not None and (bound['id'], bound['hash']) != (sole.sole_id, sole.fingerprint):
        which = '同一個鞋底的另一個版本（指紋不一樣）' if bound['id'] == sole.sole_id else sole.sole_id
        raise CodedError('sole-mismatch', 'sole', f'設計引用的是 {bound["id"]}，給的是{which}')
    if (sole.last_id, sole.last_fingerprint) != (last.last_id, last.fingerprint):
        which = '同一支鞋楦的另一個版本（指紋不一樣）' if sole.last_id == last.last_id else last.last_id
        raise CodedError('sole-last-mismatch', 'sole', f'這個鞋底配的是 {sole.last_id}，給的是{which}')
    gap, where = furthest_gap(sole, last)
    if gap > sole.tolerance:
        x, y, z = where
        raise CodedError(
            'sole-does-not-fit',
            'sole',
            f'楦底線在（{x:.1f}, {y:.1f}, {z:.1f}）的地方離鞋底 {gap:.1f} 公釐，'
            f'套件說最多 {sole.tolerance:g} 公釐',
        )
    return sole.layers


def furthest_gap(sole: SolePackage, last: LastCharts) -> tuple[float, tuple[float, float, float]]:
    """楦底線離鞋底表面最遠的地方：多遠（公釐）、在哪裡。

    只量楦底線上的頂點。鞋底的表面上最近的位置可能在一個大三角形的中間，所以比的是三角形，不是頂點。
    """
    corners = np.concatenate([layer.points[layer.triangles] for layer in sole.layers])
    low, high = corners.min(axis=1), corners.max(axis=1)
    worst, where = -1.0, (0.0, 0.0, 0.0)
    feather = [line for line, sides in constants().line_charts.items() if len(sides) == 1]
    for point in np.concatenate([last.lines[line].points for line in feather]):
        # 先用每個三角形的外框估：比「最近的頂點」還遠的框，裡面不會有更近的位置
        box = np.linalg.norm(np.maximum(np.maximum(low - point, point - high), 0), axis=1)
        reach = np.linalg.norm(corners[:, 0] - point, axis=1).min()
        near = corners[box <= reach]
        gap = float(closest_on_triangles(np.broadcast_to(point, (len(near), 3)), near)[0].min())
        if gap > worst:
            worst, where = gap, (float(point[0]), float(point[1]), float(point[2]))
    return worst, where
