"""示範鞋底：由程式照一支鞋楦算出來的鞋底套件。

真的鞋底由 CAD 或掃描來；在拿到可以用的之前，成品包要有一個東西可以放在鞋子下面，格式也要有人真的用過一次。
這裡算的是最普通的慢跑鞋底：兩層發泡的中底、一片橡膠大底、一排一排斜的止滑塊、一片鞋墊。**形狀與紋路是
專案自己用幾個數字算出來的通用樣子，不參照任何現有的鞋底**；它只供流程示範，不能拿去開模。

做法都是「一圈一圈疊起來」（``_stacked``）：鞋底的每一層是幾圈點數相同的環，外形沿著楦底線走。
上下兩面不是一片平的蓋子，是同一圈點往鞋底的中心線收進去，每一圈各自量高度，所以貼得住鞋楦彎的底面、
也跟得上翹起來的前掌；而且不管數字怎麼調，網格一定封閉。

產生與檢查：``uv run python tools/make_demo_sole.py``。
"""

import json
from collections.abc import Callable, Sequence

import numpy as np
import shapely
from scipy.interpolate import LinearNDInterpolator

from shoemaker.assemble.inner import last_bottom
from shoemaker.errors import CodedError
from shoemaker.last import content_hash
from shoemaker.last.charts import LastCharts
from shoemaker.mesh import Floats, Ints
from shoemaker.shared import constants
from shoemaker.shoe.space import LastSpace
from shoemaker.sole import MESH_FORMAT, METADATA, SOLE_FORMAT

__all__ = ['DECIMALS', 'build']

type Height = Callable[[Floats], Floats]
"""給一批平面位置（n×2），回傳每個位置的高度。"""
type Mesh = tuple[Floats, Ints]

DECIMALS = 3
"""座標存到小數第幾位（公釐）。"""

STATIONS = 110
"""沿著每一側的楦底線取幾個點。相鄰兩點約 3 公釐。"""

BOARD = 1.3
"""中底的上面離鞋楦的底面多遠：中底布（1 公釐）加上它離鞋楦的 ``TUCK``，再留一點。"""

UPPER_ROOM = 2.7
"""側牆離楦面多遠（公釐）：讓給鞋面疊起來的厚度。"""

CORNER_SLACK = 1.5
"""側牆的位置最多可以落在地圖外面多遠（公釐）。"""

WALL = 2.7
"""側牆上緣的厚度。"""

FOREFOOT = 22.0
"""楦底線最低的地方到地面多高（公釐）：前掌的總厚度。"""

OUTSOLE = 4.2
"""大底的總厚度（底片加止滑塊）。"""

LUG = 2.6
"""止滑塊的高度。"""

ROCKER = (0.62, 24.0)
"""前掌往上翹：從鞋長的這個比例開始，到鞋尖翹起多少公釐。"""

BEVEL = (0.16, 9.0)
"""後跟斜切：鞋長的這個比例以後，到後跟尖抬起多少公釐。"""

BARS = (9.0, 2.8, 14.0)
"""止滑塊：一排與一排的距離、溝寬（公釐）、往斜後方斜幾度。"""

LANES = (-0.34, 0.34)
"""兩條縱向的溝，在鞋底寬度的哪個位置（−1 到 1）。"""

WEAR_TO = 0.3
"""鞋長的這個比例以後、靠外側的止滑塊用比較耐磨的膠。"""


def build(last: LastCharts, sole_id: str, name: str) -> dict[str, bytes]:
    """照一支鞋楦算出示範鞋底，回傳套件裡的每個檔：檔名對內容。"""
    shape = _Shape(last)
    meshes = {
        'insole': shape.insole(),
        'upper': shape.midsole_upper(),
        'lower': shape.midsole_lower(),
        'outsole': shape.outsole(wear=False),
        'wear': shape.outsole(wear=True),
    }
    described = {
        'insole': ('IN-001', '可拆式鞋墊', 'pu-foam', 0.14),
        'upper': ('MD-002', '中底上層', 'eva-foam', 0.16),
        'lower': ('MD-003', '中底下層', 'eva-foam', 0.21),
        'outsole': ('OS-001', '大底', 'rubber-compound', 1.12),
        'wear': ('OS-003', '後跟耐磨塊', 'rubber-compound', 1.15),
    }
    files: dict[str, bytes] = {}
    layers = {}
    for layer, mesh in meshes.items():
        path = f'{layer}.json'
        files[path] = _mesh_file(mesh)
        code, zh, material, density = described[layer]
        layers[layer] = {'code': code, 'name': zh, 'class': material, 'density': density, 'file': path}
    metadata = {
        'format': SOLE_FORMAT,
        'version': 0,
        'id': sole_id,
        'name': name,
        'origin': {
            'kind': 'demo',
            'note': '專案自己用參數算出來的外形與通用的紋路，只供流程示範，不參照任何現有的鞋底，'
            '不能拿去開模。產生的程式是 python/shoemaker/sole/demo.py。',
        },
        'fits': {'last': {'id': last.last_id, 'hash': last.fingerprint}, 'tolerance': 3},
        'layers': layers,
        'files': [{'path': path, 'hash': content_hash(data)} for path, data in files.items()],
    }
    text = json.dumps(metadata, ensure_ascii=False, indent=2) + '\n'
    return {METADATA: text.encode(), **files}


def _mesh_file(mesh: Mesh) -> bytes:
    points, triangles = mesh
    rounded = np.round(points, DECIMALS) + 0.0  # 加零把 -0.0 變成 0.0
    document = {
        'format': MESH_FORMAT,
        'version': 0,
        'points': rounded.tolist(),
        'triangles': triangles.tolist(),
    }
    return (json.dumps(document, separators=(',', ':')) + '\n').encode()


class _Shape:
    """從鞋楦量出來的幾圈線，以及各層怎麼用它們。"""

    def __init__(self, last: LastCharts) -> None:
        self.last = last
        space = LastSpace(last, {})
        edge, wall_in, wall_out = [], [], []
        ts = np.linspace(0, 1, STATIONS, endpoint=False)
        feathers = [(line, sides[0]) for line, sides in constants().line_charts.items() if len(sides) == 1]
        for (line, side), along in zip(feathers, (ts, 1 - ts), strict=True):
            on_edge = np.array([space.beside(line, float(t), 0.0, side) for t in along])
            lookup = space.lookup[side]
            here = lookup.to_3d_many(on_edge)
            share = (here[:, 0] - last.vertices[:, 0].min()) / np.ptp(last.vertices[:, 0])
            # 側牆包上來多高：後跟最高，足弓最低，鞋頭再高一點
            cup = (
                4 + 9 * np.clip((0.34 - share) / 0.34, 0, 1) ** 1.3 + 4 * np.clip((share - 0.77) / 0.23, 0, 1)
            )
            up = np.array(
                [space.beside(line, float(t), float(by), side) for t, by in zip(along, cup, strict=True)]
            )
            # 鞋頭與後跟的尖端是地圖的角，從那裡往裡走會落在地圖外面零點幾公釐，取地圖上最近的位置
            surface, normal = (
                change(up, tolerance=CORNER_SLACK) for change in (lookup.to_3d_many, lookup.normals_many)
            )
            edge.append(here)
            wall_in.append(surface + normal * UPPER_ROOM)
            wall_out.append(surface + normal * (UPPER_ROOM + WALL))
        # 左腳與右腳繞的方向相反，一律轉成從上面看是逆時針：往外的方向與三角形的方向都靠這一點
        turn = 1 if shapely.LinearRing(np.vstack(edge)[:, :2]).is_ccw else -1
        self.edge, self.wall_in, self.wall_out = (
            _smooth(np.vstack(rings)[::turn], 2) for rings in (edge, wall_in, wall_out)
        )
        flat = self.edge[:, :2]
        along_edge = np.roll(flat, -1, axis=0) - np.roll(flat, 1, axis=0)
        outward = np.column_stack([along_edge[:, 1], -along_edge[:, 0]])
        outward = _smooth(outward / np.linalg.norm(outward, axis=1, keepdims=True), 3)
        self.outward = outward / np.linalg.norm(outward, axis=1, keepdims=True)
        self.x_low, self.x_high = float(flat[:, 0].min()), float(flat[:, 0].max())
        self.length = self.x_high - self.x_low
        self.ground = float(self.edge[:, 2].min()) - FOREFOOT
        heel = np.clip(1 - (flat[:, 0] - self.x_low) / (0.55 * self.length), 0, 1)
        reach = ((self.wall_out[:, :2] - flat) * self.outward).sum(axis=1)
        self.bulge = np.maximum(reach + 1.6, 4 + 6 * heel)
        sheet = last_bottom(last, 'last')
        self._bottom = LinearNDInterpolator(sheet.points[:, :2], sheet.points[:, 2])
        self._rim = sheet.points

    # ── 高度 ──

    def floor(self, xy: Floats) -> Floats:
        """鞋底最下面的面：中間是平的，前掌往上翹，後跟斜切。"""
        share = (xy[:, 0] - self.x_low) / self.length
        toe = np.clip((share - ROCKER[0]) / (1 - ROCKER[0]), 0, 1.1)
        heel = np.clip((BEVEL[0] - share) / BEVEL[0], 0, 1.1)
        return np.asarray(self.ground + ROCKER[1] * toe**2 + BEVEL[1] * heel**2)

    def above_floor(self, by: float) -> Height:
        return lambda xy: self.floor(xy) + by

    def under_last(self, by: float) -> Height:
        """鞋楦底面往下 ``by`` 公釐（負的是往上）。底面外面的位置取最近的邊上那一點。"""

        def height(xy: Floats) -> Floats:
            z = np.asarray(self._bottom(xy), dtype=np.float64)
            outside = np.flatnonzero(np.isnan(z))
            if len(outside):
                gaps = np.linalg.norm(self._rim[None, :, :2] - xy[outside, None], axis=2)
                z[outside] = self._rim[gaps.argmin(axis=1), 2]
            return z - by

        return height

    # ── 各層 ──

    def ring(self, by: Floats | float, height: Floats | Height) -> Floats:
        """楦底線往外推 ``by`` 公釐（負的是往裡）的一圈。"""
        flat = self.edge[:, :2] + self.outward * np.reshape(by, (-1, 1))
        return np.column_stack([flat, height(flat) if callable(height) else height])

    def insole(self) -> Mesh:
        low, high = self.under_last(-0.1), self.under_last(-3.1)
        return _stacked([self.ring(-4.5, high), self.ring(-4.0, low)], high, low)

    def _split(self) -> Floats:
        """兩層中底的分界：在側牆的中間，從前往後慢慢往下走。"""
        bottom = self.floor(self.edge[:, :2]) + OUTSOLE
        return np.asarray(self.wall_out[:, 2] * 0.5 + bottom * 0.5)

    def midsole_upper(self) -> Mesh:
        top, split = self.under_last(BOARD), self._split()
        under = _level(self.ring(self.bulge - 1.5, split))
        return _stacked(
            [
                self.ring(-4.0, top),
                # 多這一圈，側牆才是從楦底線的外面往上走，不會從鞋楦的邊角斜切過去
                self.ring(1.5, self.edge[:, 2] - BOARD),
                self.wall_in,
                self.wall_out,
                self.ring(self.bulge, self.wall_out[:, 2] * 0.6 + split * 0.4),
                self.ring(self.bulge - 1.5, split),
            ],
            top,
            under,
        )

    def midsole_lower(self) -> Mesh:
        bottom, split = self.above_floor(OUTSOLE), self._split() - 0.02
        rim = self.ring(self.bulge - 1.5, split)
        foot = self.ring(self.bulge - 0.8, bottom)
        middle = self.ring(self.bulge + 1.0, (split + foot[:, 2]) / 2)
        return _stacked([rim, middle, foot], _level(rim), bottom)

    def outsole(self, *, wear: bool) -> Mesh:
        """一整片底片加上止滑塊；``wear`` 是 ``True`` 時只有後跟外側那幾塊耐磨的。"""
        slab_rim = self.bulge - 1.2
        top, face = self.above_floor(OUTSOLE - 0.02), self.above_floor(LUG)
        pieces = []
        if not wear:
            pieces.append(_stacked([self.ring(slab_rim, top), self.ring(slab_rim, face)], top, face))
        outline = shapely.Polygon(self.edge[:, :2] + self.outward * (slab_rim - 1.0)[:, None])
        for block in self._blocks(outline):
            if self._is_wear(block) is wear:
                pieces.append(_prism(block, self.above_floor(LUG - 0.02), self.floor))
        return _merged(pieces)

    def _is_wear(self, block: shapely.Polygon) -> bool:
        at = block.centroid
        lateral = np.sign(self._middle_of('feather-lateral') - self._middle_of('feather-medial'))
        return bool(at.x < self.x_low + WEAR_TO * self.length and (at.y - self._center(at.x)) * lateral > 0)

    def _middle_of(self, line: str) -> float:
        return float(self.last.lines[line].points[:, 1].mean())

    def _center(self, x: float) -> float:
        low, high = self._span(x)
        return (low + high) / 2

    def _span(self, x: float) -> tuple[float, float]:
        """鞋底在前後位置 ``x`` 的左右兩邊。"""
        across = shapely.LineString([(x, -500), (x, 500)])
        bounds = shapely.Polygon(self.edge[:, :2]).intersection(across).bounds
        if not bounds:
            raise CodedError('sole-demo-shape', 'last', f'鞋楦在前後位置 {x:.1f} 的地方沒有底面')
        return bounds[1], bounds[3]

    def _blocks(self, outline: shapely.Polygon) -> list[shapely.Polygon]:
        """一排一排斜的止滑塊，再用兩條縱向的溝切開。橫溝都通到鞋底的邊，水排得出去。"""
        pitch, groove, lean = BARS
        xs = np.linspace(self.x_low + 2, self.x_high - 2, 120)
        spans = np.array([self._span(float(x)) for x in xs])
        middle, half = spans.mean(axis=1), np.maximum(np.ptp(spans, axis=1) / 2, 12)
        lanes = [
            shapely.LineString(np.column_stack([xs, middle + lane * half])).buffer(groove / 2)
            for lane in LANES
        ]
        slant = np.tan(np.radians(lean))
        low, high = outline.bounds[1] - 5, outline.bounds[3] + 5
        found = []
        for start in np.arange(self.x_low - 40, self.x_high + 40, pitch):
            bar = shapely.Polygon(
                [
                    (start + slant * low, low),
                    (start + pitch - groove + slant * low, low),
                    (start + pitch - groove + slant * high, high),
                    (start + slant * high, high),
                ]
            )
            cut = shapely.set_precision(
                bar.intersection(outline).difference(shapely.union_all(lanes)), 10**-DECIMALS
            )
            found += [
                piece
                for piece in shapely.get_parts(cut)
                # 太小的、太細的一塊走幾步就掉了，不做
                if isinstance(piece, shapely.Polygon) and not piece.buffer(-1.5).is_empty and piece.area > 20
            ]
        return found


# ── 網格 ──────────────────────────────────────────────────────────────────────


def _smooth(ring: Floats, reach: int) -> Floats:
    """沿著一圈把相鄰的幾個點平均，去掉楦底線上跟著網格跳的小折角。"""
    weights = np.hanning(2 * reach + 3)[1:-1]
    weights = weights / weights.sum()
    shifted = [
        np.roll(ring, step, axis=0) * w for step, w in zip(range(-reach, reach + 1), weights, strict=True)
    ]
    return np.asarray(np.sum(shifted, axis=0), dtype=np.float64)


def _level(ring: Floats) -> Height:
    """一圈線撐起來的面：每個位置取同一個前後位置、兩側的高度照遠近平均。"""
    return LinearNDInterpolator(ring[:, :2], ring[:, 2])


CAP_STEPS = (0.15, 0.35, 0.6, 0.85)
"""蓋子往中心線收幾圈、各收到哪裡。"""


def _stacked(rings: Sequence[Floats], top: Height, bottom: Height) -> Mesh:
    """幾圈點數相同的環（從上面看都是逆時針）由上到下接起來，上下各用往中心線收的幾圈蓋住，成為封閉的網格。"""
    every = [*reversed(_inward(rings[0], top)), *rings, *_inward(rings[-1], bottom)]
    count = len(every[0])
    here = np.arange(count)
    following = np.roll(here, -1)
    faces = []
    for row in range(len(every) - 1):
        a, b = row * count, (row + 1) * count
        faces.append(np.column_stack([a + here, b + here, b + following]))
        faces.append(np.column_stack([a + here, b + following, a + following]))
    points = np.vstack(every)
    for row, turned in ((0, False), (len(every) - 1, True)):
        cap = _filled(every[row][:, :2], row * count)
        faces.append(cap[:, ::-1] if turned else cap)
    return points, np.vstack(faces)


def _inward(ring: Floats, height: Height) -> list[Floats]:
    """同一圈點往鞋底的中心線收進去的幾圈。中心線的兩端離頭尾一段距離，頭尾才收得圓。"""
    flat = ring[:, :2]
    low, high = flat[:, 0].min(), flat[:, 0].max()
    room = 0.16 * (high - low)
    outline = shapely.Polygon(flat)
    xs = np.linspace(low + room, high - room, 40)
    middle = []
    for x in xs:
        cut = outline.intersection(shapely.LineString([(x, -500), (x, 500)])).bounds
        middle.append((cut[1] + cut[3]) / 2)
    along = np.clip(flat[:, 0], xs[0], xs[-1])
    spine = np.column_stack([along, np.interp(along, xs, middle)])
    made = []
    for share in CAP_STEPS:
        inner = flat + (spine - flat) * share
        made.append(np.column_stack([inner, height(inner)]))
    return made


def _filled(ring: Floats, first: int) -> Ints:
    """一圈線裡面填滿三角形，只用圈上的點，從上面看是逆時針。"""
    ids = {tuple(point): first + index for index, point in enumerate(ring.tolist())}
    faces = []
    for triangle in shapely.constrained_delaunay_triangles(shapely.Polygon(ring)).geoms:
        corners = shapely.get_coordinates(triangle)[:3]
        a, b = corners[1] - corners[0], corners[2] - corners[0]
        order = corners if a[0] * b[1] - a[1] * b[0] > 0 else corners[::-1]
        faces.append([ids[tuple(point)] for point in order.tolist()])
    return np.array(faces, dtype=np.int64)


def _prism(outline: shapely.Polygon, top: Height, bottom: Height) -> Mesh:
    """平面上的一塊拉成柱子，上下兩面各照自己的高度。"""
    ring = shapely.get_coordinates(shapely.orient_polygons(outline).exterior)[:-1]
    count = len(ring)
    here = np.arange(count)
    following = np.roll(here, -1)
    lid = _filled(ring, 0)
    points = np.vstack([np.column_stack([ring, top(ring)]), np.column_stack([ring, bottom(ring)])])
    sides = [
        np.column_stack([here, here + count, following + count]),
        np.column_stack([here, following + count, following]),
    ]
    return points, np.vstack([lid, lid[:, ::-1] + count, *sides])


def _merged(pieces: Sequence[Mesh]) -> Mesh:
    starts = np.cumsum([0, *[len(points) for points, _ in pieces[:-1]]])
    return (
        np.vstack([points for points, _ in pieces]),
        np.vstack([triangles + start for (_, triangles), start in zip(pieces, starts, strict=True)]),
    )
