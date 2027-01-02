"""夾層的硬件：後跟硬襯、鞋頭硬襯、中底布。

它們夾在面布與內裡之間，成品看不到，但零件表、重量、拆解都要算到。設計檔只記「有哪一種、多厚、多長、
多高」，外形由這裡從鞋楦推出來（``docs/adr/0022-sole-and-inner-parts-as-packages.md``）。

**硬襯**（後跟 ``UR-003``、鞋頭 ``UR-001``）：在每張地圖上是四分之一個橢圓，

- 中心是後跟點（或鞋頭點）；
- 沿著楦底線往前走 ``reach`` 公釐的地方，是它的前緣；
- 沿著後中線（或前中線）往上走 ``height`` 公釐的地方，是它的頂端。

兩個長度都在鞋楦上沿著線量，和設計檔的定義一樣，所以換一支鞋楦、地圖擺的方向不同，外形仍然合。
兩張地圖用中線上的同一個頂點，跨過中線的地方因此是連續的。

**中底布**（``IN-002``）：就是鞋楦的底面，邊緣是兩條楦底線。

硬襯放在楦面裡面一點點（``TUCK``）：第 1 版還沒有內裡的零件，鞋面直接貼著楦面算，硬襯如果放在外面會和鞋面
疊在同一個地方。這只影響拆解圖上的位置，不影響它的外形與體積。

代號：``inner-missing`` 設計檔裡沒有這一種硬件、``inner-unsupported`` 還不會算這一種、
``inner-too-long`` 長度或高度超過整條線、``last-bottom-missing`` 鞋楦的網格找不到底面。
"""

from dataclasses import dataclass

import numpy as np
import shapely
from scipy.sparse import coo_array
from scipy.sparse.csgraph import connected_components

from shoemaker.assemble.sheet import Sheet, Solid, cut_sheet, thicken
from shoemaker.errors import CodedError
from shoemaker.last.charts import LastCharts
from shoemaker.mesh import Ints, boundary_loops, vertex_normals
from shoemaker.shared import constants
from shoemaker.shoe.regions import Region
from shoemaker.shoe.space import LastSpace

__all__ = [
    'INSOLE_BOARD',
    'STIFFENERS',
    'TUCK',
    'Stiffener',
    'inner_part',
    'inner_sheet',
    'last_bottom',
    'supported',
]

TUCK = 0.25
"""硬件離楦面多遠（公釐）：硬襯往裡面放，中底布往底下放。"""

CORNERS = 128
"""一整圈橢圓用幾個點。要是 4 的倍數，頂端與前緣才剛好各有一個點。和真的橢圓最多差 0.03%。"""


@dataclass(frozen=True, slots=True)
class Stiffener:
    """一種硬襯放在哪裡，以及設計檔沒寫時用多大（技術驗證十的數字）。"""

    center: str
    """沿著哪一條中線往上。中心是它比例 0 的那一端。"""
    from_heel: bool
    """楦底線從後跟點（比例 1）往前量，還是從鞋頭點（比例 0）往後量。"""
    reach: float
    height: float


STIFFENERS = {
    'UR-001': Stiffener('front-center', from_heel=False, reach=52.0, height=42.0),
    'UR-003': Stiffener('back-center', from_heel=True, reach=64.0, height=46.0),
}
INSOLE_BOARD = 'IN-002'


def supported(code: str) -> bool:
    """這一種夾層的硬件會不會算。"""
    return code in STIFFENERS or code == INSOLE_BOARD


def inner_sheet(space: LastSpace, code: str) -> Sheet:
    """一種硬件貼在鞋楦上的那一片（還沒有厚度）。攤平成紙版用的也是它。"""
    spec = space.shoe['inner'].get(code)
    at = f'inner.{code}'
    if spec is None:
        raise CodedError('inner-missing', at, '設計檔裡沒有這一種夾層的硬件')
    if code == INSOLE_BOARD:
        return last_bottom(space.charts, at)
    kind = STIFFENERS.get(code)
    if kind is None:
        known = '、'.join([*STIFFENERS, INSOLE_BOARD])
        raise CodedError('inner-unsupported', at, f'還不會算這一種夾層的硬件（會算的是 {known}）')
    reach = float(spec.get('reach', kind.reach))
    height = float(spec.get('height', kind.height))
    return cut_sheet(space, _quarter_ellipses(space, kind, reach, height, at), at)


def inner_part(space: LastSpace, code: str) -> Solid:
    """一種硬件的實體，厚度照設計檔。"""
    sheet = inner_sheet(space, code)
    thickness = float(space.shoe['inner'][code]['thickness'])
    flat = np.full(len(sheet.points), TUCK)
    if code == INSOLE_BOARD:
        return thicken(sheet, flat, flat + thickness, f'inner.{code}')
    return thicken(sheet, -flat - thickness, -flat, f'inner.{code}')


def _walk(space: LastSpace, line: str, distance: float, at: str, *, backwards: bool = False) -> float:
    """在鞋楦上沿著一條基準線走 ``distance`` 公釐，停在哪個比例。"""
    data = space.charts.lines[line]
    walked = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(data.points, axis=0), axis=1))])
    if not 0 < distance <= walked[-1]:
        raise CodedError(
            'inner-too-long', at, f'要沿著 {line} 走 {distance:g} 公釐，但那條線只有 {walked[-1]:.1f} 公釐'
        )
    return float(np.interp(walked[-1] - distance if backwards else distance, walked, data.t))


def _quarter_ellipses(
    space: LastSpace, kind: Stiffener, reach: float, height: float, at: str
) -> dict[str, Region]:
    top = _walk(space, kind.center, height, at)
    angle = np.arange(CORNERS) * (2 * np.pi / CORNERS)
    found: dict[str, Region] = {}
    for feather, sides in constants().line_charts.items():
        if len(sides) != 1:  # 楦底線只有一張地圖；中線有兩張
            continue
        (chart,) = sides
        front = _walk(space, feather, reach, at, backwards=kind.from_heel)
        middle = space.beside(kind.center, 0.0, 0.0, chart)
        to_front = space.beside(feather, front, 0.0, chart) - middle
        to_top = space.beside(kind.center, top, 0.0, chart) - middle
        # 用中心到前緣、中心到頂端這兩個方向當軸（不一定垂直），橢圓就剛好通過那兩個點。
        # 整圈都畫，再切到只剩地圖裡面的：中線與楦底線彎出去的地方才補得滿
        oval = middle + np.outer(np.cos(angle), to_front) + np.outer(np.sin(angle), to_top)
        inside = shapely.Polygon(oval).intersection(_outline(space, chart))
        # 地圖的邊彎進來時可能切出零星的小塊，硬襯是最大的那一塊
        found[chart] = max(shapely.get_parts(inside), key=lambda piece: piece.area)
    return found


def _outline(space: LastSpace, chart: str) -> shapely.Polygon:
    data = space.charts.charts[chart]
    (loop,) = boundary_loops(data.triangles)
    return shapely.Polygon(data.uv[loop])


def last_bottom(last: LastCharts, at: str) -> Sheet:
    """鞋楦的底面：整支網格扣掉兩張地圖之後，以楦底線為邊的那一塊（另一塊是楦頂面）。

    鞋底的外形也要沿著它走，所以不放在中底布裡面。
    """
    size = len(last.vertices)

    def keys(triangles: Ints) -> Ints:
        ordered = np.sort(triangles, axis=1)
        return np.asarray((ordered[:, 0] * size + ordered[:, 1]) * size + ordered[:, 2], dtype=np.int64)

    on_charts = np.concatenate([keys(chart.vertices[chart.triangles]) for chart in last.charts.values()])
    rest = last.triangles[~np.isin(keys(last.triangles), on_charts)]
    links = (np.ones(2 * len(rest)), (np.repeat(rest[:, 0], 2), rest[:, 1:].reshape(-1)))
    group = connected_components(coo_array(links, shape=(size, size)), directed=False)[1]
    feather = [line for line, sides in constants().line_charts.items() if len(sides) == 1]
    rim = np.unique(np.concatenate([last.lines[line].vertices for line in feather]))
    faces = rest[group[rest[:, 0]] == group[rim[0]]]
    loops = boundary_loops(faces)
    if len(loops) != 1 or not np.array_equal(np.unique(loops[0]), rim):
        raise CodedError('last-bottom-missing', at, '鞋楦的網格裡找不到以楦底線為邊的底面')
    used, packed = np.unique(faces, return_inverse=True)
    triangles = packed.reshape(-1, 3).astype(np.int64)
    points = last.vertices[used]
    # 法線只用底面自己的三角形算：連側面一起算的話，邊上會往外斜四十五度，厚度就長歪了
    # 底面沒有地圖，紋理照從上往下看的 x、y 鋪
    return Sheet(points, vertex_normals(points, triangles), triangles, points[:, :2].copy(), {})
