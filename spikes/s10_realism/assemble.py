"""把一份設計檔組成一雙看得出是鞋的東西：每個零件一片有厚度的網格，加上鞋底、鞋帶、鞋眼與車線。

向量設計稿（sheet.py）與算圖（render.py）用的是同一份幾何，兩邊畫出來的才會是同一雙鞋。

設計檔裡只有鞋面的線、零件、材料與顏色。設計檔還放不進去的（材料的厚度、泡棉、車線、鞋眼與鞋帶、
打孔、印刷、鞋底、夾在中間的硬件）放在旁邊的 `runner.extras.json`，由 design.py 產生。
它就是 README「格式要補的」那張表的來源。

第二輪改的：零件的高度不再是每一層一個固定的數字，而是「底下已經疊了多高」，所以上面的片會順著
底下的片起伏；鞋帶壓在鞋舌上面並打了結；大底有紋路與彎曲溝；中底分上下兩層；加了從外面看不到的硬件。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import shapely
import shapely.affinity
import shapely.geometry.polygon
from scipy.spatial import cKDTree

from spikes.common.charts import load
from spikes.common.design import LastSpace
from spikes.common.mesh import Floats, Ints, boundary_loops, signed_volume, weld
from spikes.common.parts import loop_regions

HERE = Path(__file__).parent
ROOT = HERE.parent.parent
FEATHER = {'lateral': 'feather-lateral', 'medial': 'feather-medial'}

RAMP = 1.2  # 上面的片跨過底下那片的邊時，用這麼寬的斜坡爬上去
ON_THE_EDGE = 1e-6  # 離零件的邊這麼近就算在邊上（公釐）。切三角形算出來的點會差在最後幾位


def load_shoe(name: str) -> dict[str, Any]:
    return json.loads((HERE / name).read_text(encoding='utf-8'))


def load_extras() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((HERE / 'runner.extras.json').read_text(encoding='utf-8'))
    return loaded


def last_folder(shoe: dict[str, Any]) -> Path:
    """設計檔綁定的那支鞋楦在哪個資料夾。"""
    for folder in sorted((ROOT / 'data' / 'lasts').iterdir()):
        about = folder / 'last.json'
        if about.exists() and json.loads(about.read_text(encoding='utf-8'))['id'] == shoe['last']['id']:
            return folder
    raise ValueError(f'找不到鞋楦 {shoe["last"]["id"]}')


@dataclass
class Solid:
    name: str
    kind: str  # part、inner、midsole、outsole、insole、lace、eyelet、stitch、perforation、print
    label: str
    points: Floats
    triangles: Ints
    material: str  # 材料類別
    color: str
    layer: float
    uv: Floats | None = None  # 公釐。布料的紋理照這個座標鋪
    faces: Ints | None = None  # 每個三角形是外面（0）、裡面（1）還是邊（2）
    owner: str | None = None  # 車線、鞋眼、打孔、印刷跟著哪個零件走
    code: str | None = None
    number: str | None = None
    normal: Floats = field(default_factory=lambda: np.zeros(3))  # 拆開的時候往哪裡移
    hidden: bool = False  # 夾在中間，組起來以後從外面看不到
    density: float = 0.0  # g/cm³，估重量用
    foam: float = 0.0  # 泡棉的密度。有泡棉的零件，面布以外的體積算泡棉
    crisp: bool = False  # 邊是硬的：算圖時面與面之間的轉角不要抹圓（切成窄條的面抹圓了會出現一條一條的明暗）

    def volume(self) -> float:
        """立方公釐。打孔、印刷這種只有一個面的東西是 0。"""
        return abs(float(signed_volume(self.points, self.triangles)))

    def area(self) -> float:
        """外面那一面的面積，平方公釐。"""
        triangles = self.triangles if self.faces is None else self.triangles[self.faces == 0]
        a, b, c = (self.points[triangles[:, i]] for i in range(3))
        return float(np.linalg.norm(np.cross(b - a, c - a), axis=1).sum() / 2)


def layered(base: Any, over: Any) -> Any:
    """把一組設定疊在另一組上面：字典一層一層合併，清單的每一項都套用，其餘直接換掉。"""
    if isinstance(base, dict) and isinstance(over, dict):
        return {**base, **{key: layered(base.get(key), value) for key, value in over.items()}}
    if isinstance(base, list) and isinstance(over, dict):
        return [layered(item, over) for item in base]
    return over


class Shoe3D:
    def __init__(
        self, shoe: dict[str, Any], extras: dict[str, Any] | None = None, colorway: str | None = None
    ) -> None:
        self.shoe = shoe
        self.extras = extras if extras is not None else load_extras()
        self.colorway = colorway or next(iter(shoe['colorways']))
        self.extras = layered(self.extras, self.extras.get('colorways', {}).get(self.colorway, {}))
        self.vertices, self.triangles, charts = load(last_folder(shoe))
        self.space = LastSpace(charts)
        if signed_volume(self.vertices, self.triangles) < 0:
            self.triangles = self.triangles[:, ::-1]
        self.normals = vertex_normals(self.vertices, self.triangles)
        self.tree = cKDTree(self.vertices)
        self.chart_normals = {side: self.normals[chart.vertices] for side, chart in charts.charts.items()}
        colorway = shoe['colorways'][self.colorway]['assign']
        self.assign = {part: (shoe['materials'][a['material']], a['color']) for part, a in colorway.items()}
        self.stock = {part: self.extras['materials'][a['material']] for part, a in colorway.items()}
        self.regions = {
            part_id: loop_regions(self.space, shoe, part['boundary'])
            for part_id, part in shoe['parts'].items()
        }
        self.shapes = {
            part_id: {side: shapely.Polygon(polygon) for side, polygon in sides.items()}
            for part_id, sides in self.regions.items()
        }
        for sides in self.shapes.values():
            for shape in sides.values():
                shapely.prepare(shape)
        self.outline = {part_id: self._true_boundary(part_id) for part_id in shoe['parts']}
        self.thread = self.extras['stitching']['thread']
        self._stitches: dict[str, list[tuple[Floats, Floats, str, dict[str, Any]]]] = {}
        self._under_laces: Floats | None = None
        self._patterns: dict[str, list[tuple[Floats, Floats, dict[str, Any]]]] = {}
        self._flat: dict[tuple[str, str], Floats] = {}

    # ── 地圖上的點 → 3D ──

    def lift(self, side: str, uv: Floats, height: Floats | float) -> Floats:
        lookup = self.space.lookup[side]
        return lookup.to_3d_many(uv) + self.normal_at(side, uv) * np.asarray(height).reshape(-1, 1)

    def normal_at(self, side: str, uv: Floats) -> Floats:
        normals = self.space.lookup[side].values_many(uv, self.chart_normals[side])
        return normals / np.linalg.norm(normals, axis=1, keepdims=True)

    def beside(self, side: str, line: str, t: float, depth: float) -> Floats:
        """離基準線 depth 公釐的一個點（和 design.py 的 Sketch.beside 同一個算法）。"""
        step = 0.004
        here = np.asarray(self.space.on_chart({'on': line, 't': t}, side), dtype=float)
        ahead = np.asarray(self.space.on_chart({'on': line, 't': min(1.0, t + step)}, side), dtype=float)
        behind = np.asarray(self.space.on_chart({'on': line, 't': max(0.0, t - step)}, side), dtype=float)
        along = ahead - behind
        normal = np.array([-along[1], along[0]]) / np.linalg.norm(along)
        inward = normal if float(normal @ (np.array([130.0, 45.0]) - here)) > 0 else -normal
        return np.asarray(here + inward * depth)

    def _true_boundary(self, part_id: str) -> dict[str, Any]:
        """零件真正的邊，在每張地圖上各是哪幾條線。跨過中線時沿著中線補上的那一段不算。"""
        found: dict[str, list[Floats]] = {side: [] for side in self.regions[part_id]}
        for segment in self.shoe['parts'][part_id]['boundary']:
            edge = self.shoe['edges'][segment['edge']]
            for side in found:
                if edge['on'] == side or (edge['on'], side) in self.space.line_uv:
                    found[side].append(self.space.on_map(self.shoe, segment['edge'], side))
        return {
            side: shapely.MultiLineString([line for line in lines if len(line) > 1])
            for side, lines in found.items()
        }

    # ── 高度：每一片疊在底下那些片的上面 ──

    def under(self, part_id: str, side: str, uv: Floats) -> Floats:
        """這個零件底下已經疊了多高：層次比它低的零件在這個位置的外表面。

        在底下那片的範圍裡，一定比它高；出了它的邊，在 RAMP 的距離內慢慢降下來，上面的片才不會折出鋸齒。
        第二輪是在底下那片的邊「裡面」降，結果底下那片比上面那片厚的時候（配色 B 的擋泥片），
        底下那片的邊會從上面那片穿出來，圖上多一條深色的線。

        剛好在底下那片的邊上的點也算在裡面。跨過中線的零件在每張地圖上都是沿著中線切開的，
        它的頂點有一整排就在中線上；不算的話那一排不會墊高，零件會沿著中線陷進底下那片（鞋舌標陷進鞋舌）。
        """
        layer = self.shoe['parts'][part_id]['layer']
        height = np.zeros(len(uv))
        dots = shapely.points(uv)
        for other, data in self.shoe['parts'].items():
            if data['layer'] >= layer or side not in self.shapes[other]:
                continue
            inside = shapely.dwithin(self.shapes[other][side], dots, ON_THE_EDGE)
            if inside.any():
                top = self.top_height(other, side, uv[inside]) + 0.05
                height[inside] = np.maximum(height[inside], top)
            edge = self.outline[other][side]
            if edge.is_empty:
                continue
            away = shapely.distance(dots, edge)
            near = ~inside & (away < RAMP)
            if not near.any():
                continue
            foot = shapely.get_coordinates(shapely.shortest_line(dots[near], edge)).reshape(-1, 2, 2)[:, 1]
            still = 1 - away[near] / RAMP
            top = (self.top_height(other, side, foot) + 0.05) * still * still * (3 - 2 * still)
            height[near] = np.maximum(height[near], top)
        return height

    def padding(self, part_id: str, side: str, uv: Floats) -> Floats:
        pad = self.extras['padding'].get(part_id)
        if not pad:
            return np.zeros(len(uv))
        depth = shapely.distance(shapely.points(uv), self.outline[part_id][side])
        return np.asarray(pad['peak'] * np.sqrt(1 - (1 - np.minimum(depth / pad['reach'], 1)) ** 2))

    def top_height(self, part_id: str, side: str, uv: Floats) -> Floats:
        """零件外表面離楦面多高。車線、鞋眼、打孔、印刷要放在這個高度上。"""
        return np.asarray(
            self.under(part_id, side, uv) + self.padding(part_id, side, uv) + self.stock[part_id]['thickness']
        )

    def visible(self, part_id: str, side: str, margin: float) -> Any:
        """零件沒有被上面的片蓋住的範圍，離自己的邊與蓋住它的片都留 margin。"""
        layer = self.shoe['parts'][part_id]['layer']
        above = shapely.union_all(
            [
                self.shapes[other][side]
                for other, data in self.shoe['parts'].items()
                if data['layer'] > layer and side in self.shapes[other]
            ]
        )
        return self.shapes[part_id][side].buffer(-margin).difference(above.buffer(margin))

    # ── 零件 ──

    def lower_shapes(self, part_id: str, side: str) -> list[Any]:
        """疊在這個零件底下、而且和它有重疊的那些片，在這張地圖上的範圍。"""
        layer = self.shoe['parts'][part_id]['layer']
        shape = self.shapes[part_id][side]
        return [
            self.shapes[other][side]
            for other, data in self.shoe['parts'].items()
            if data['layer'] < layer
            and side in self.shapes[other]
            and shape.intersects(self.shapes[other][side])
        ]

    def part_flat(self, part_id: str, side: str) -> Floats:
        """零件在一張地圖上切成的三角形（地圖座標，還沒翻面）。

        沿著底下那些片的邊切開：三角形不跨過那些邊，上面的片才會在邊上整個墊高。
        不切的話，一個三角形一頭在底下那片裡面（墊高了）、一頭在外面（沒墊高），中間是斜的，
        底下那片的邊就從斜面穿出來。第三輪的配色 B 看得到：萊姆色的支撐片上有一條鋸齒狀的深色線。
        """
        key = (part_id, side)
        if key not in self._flat:
            part = self.shoe['parts'][part_id]
            region = shapely.Polygon(self.regions[part_id][side])
            pieces = split_by(region, self.lower_shapes(part_id, side))
            flat = np.vstack([flat_triangles(self.space.data.charts[side], piece) for piece in pieces])
            if self.extras['padding'].get(part_id) or part['layer'] >= 3:
                flat = subdivide(flat)
            self._flat[key] = flat
        return self._flat[key]

    def sheet_solid(
        self, regions: dict[str, Any], heights: Any, rounds: int, flats: dict[str, Floats] | None = None
    ) -> tuple[Floats, Ints, Ints, Floats, Floats]:
        """地圖上的一塊範圍做成一片有厚度的殼。heights(side, uv) 回傳裡面與外面各離楦面多高。

        flats 是已經切好的三角形（見 part_flat）；沒有給就照 regions 現切、細分 rounds 次。
        """
        all_uv, all_side = [], []
        for side, region in regions.items():
            if flats is not None:
                flat = flats[side]
            else:
                flat = flat_triangles(self.space.data.charts[side], region)
                for _ in range(rounds):
                    flat = subdivide(flat)
            if side == 'medial':  # 內側的地圖是翻面的
                flat = flat[:, ::-1, :]
            all_uv.append(flat.reshape(-1, 2))
            all_side += [side] * (len(flat) * 3)
        uv = np.vstack(all_uv)
        sides = np.array(all_side)
        base = np.empty((len(uv), 3))
        outer = np.empty((len(uv), 3))
        for side in regions:
            mask = sides == side
            low, high = heights(side, uv[mask])
            base[mask] = self.lift(side, uv[mask], low)
            outer[mask] = self.lift(side, uv[mask], high)
        soup = np.arange(len(uv), dtype=np.int64).reshape(-1, 3)
        _, triangles, remap = weld(self.space_points(uv, sides), soup, tolerance=1e-6)
        count = int(remap.max()) + 1
        first = np.full(count, -1, dtype=np.int64)
        first[remap[::-1]] = np.arange(len(remap))[::-1]
        outer, base, uv = outer[first], base[first], uv[first]
        points, faces, kinds = shell(outer, base, triangles)
        return points, faces, kinds, np.vstack([uv, uv]), unit((outer - base).mean(axis=0))

    def part(self, part_id: str) -> Solid:
        part = self.shoe['parts'][part_id]
        material, color = self.assign[part_id]
        pad = self.extras['padding'].get(part_id)

        def heights(side: str, uv: Floats) -> tuple[Floats, Floats]:
            return self.under(part_id, side, uv), self.top_height(part_id, side, uv)

        points, faces, kinds, uv, normal = self.sheet_solid(
            {side: shapely.Polygon(polygon) for side, polygon in self.regions[part_id].items()},
            heights,
            0,
            flats={side: self.part_flat(part_id, side) for side in self.regions[part_id]},
        )
        return Solid(
            name=part_id,
            kind='part',
            label=part['name'],
            points=points,
            triangles=faces,
            material=material['class'],
            color=color,
            layer=float(part['layer']),
            uv=uv,
            faces=kinds,
            code=part['code'],
            number=part['label'],
            normal=normal,
            density=self.stock[part_id]['density'],
            foam=pad['density'] if pad else 0.0,
        )

    def space_points(self, uv: Floats, sides: np.ndarray) -> Floats:
        points = np.empty((len(uv), 3))
        for side in np.unique(sides):
            mask = sides == side
            points[mask] = self.space.lookup[str(side)].to_3d_many(uv[mask])
        return points

    # ── 夾在中間的硬件 ──

    def inner(self) -> list[Solid]:
        """後跟硬襯、鞋頭硬襯：夾在鞋面與內裡之間，外形由位置與大小決定（之後由硬件庫提供）。"""
        spec = self.extras['inner']
        made = []
        for name, label, line, radii in (
            (
                'heel_stiffener',
                '後跟硬襯',
                'back-center',
                (spec['heel_stiffener']['reach'] + 14.0, spec['heel_stiffener']['height']),
            ),
            ('toe_puff', '鞋頭硬襯', 'front-center', (spec['toe_puff']['reach'] + 4.0, 42.0)),
        ):
            thickness = spec[name]['thickness']
            regions = {}
            for side in ('lateral', 'medial'):
                center = np.asarray(self.space.on_chart({'on': line, 't': 0.0}, side), dtype=float)
                around = shapely.Point(center).buffer(1.0, quad_segs=32)
                regions[side] = shapely.affinity.scale(around, radii[0], radii[1], origin=tuple(center))

            def heights(_side: str, uv: Floats, thickness: float = thickness) -> tuple[Floats, Floats]:
                return np.full(len(uv), -0.25 - thickness), np.full(len(uv), -0.25)

            points, faces, kinds, uv, normal = self.sheet_solid(regions, heights, 0)
            made.append(
                Solid(
                    name,
                    'inner',
                    label,
                    points,
                    faces,
                    'stiffener',
                    '#c9b48a' if name == 'heel_stiffener' else '#d8d3c4',
                    0.5,
                    uv=uv,
                    faces=kinds,
                    code=spec[name]['code'],
                    normal=normal,
                    hidden=True,
                    density=1.05 if name == 'heel_stiffener' else 0.85,
                )
            )
        return made

    # ── 車線 ──

    def stitch_paths(self, part_id: str) -> list[tuple[Floats, Floats, str, dict[str, Any]]]:
        """這個零件上每一道沿著邊走的線：路徑、那裡的法線、做法與那一道的設定。

        做法有四種：straight（車線）、zigzag（人字車）、bead（熱熔膠條，凸起來的一條）、emboss（壓紋，壓下去的一道）。
        被上面的零件蓋住的、貼著楦底線的不做。row 有 edges 的話，只做靠近那幾條邊的那一段。
        """
        if part_id in self._stitches:
            return self._stitches[part_id]
        part = self.shoe['parts'][part_id]
        rows = self.extras['stitching']['rows'].get(part_id, [])
        paths: list[tuple[Floats, Floats, str, dict[str, Any]]] = []
        self._stitches[part_id] = paths
        if not rows:
            return paths
        above = [other for other, data in self.shoe['parts'].items() if data['layer'] > part['layer']]
        lift = {'bead': 0.26, 'emboss': 0.03}
        for side in self.regions[part_id]:
            region = self.shapes[part_id][side]
            feather = shapely.LineString(self.space.line_uv[(FEATHER[side], side)])
            hidden = shapely.union_all(
                [self.shapes[o][side].buffer(0.3) for o in above if side in self.shapes[o]]
            )
            for row in rows:
                inset, style = row['inset'], row.get('style', 'straight')
                only = None
                if row.get('edges'):
                    lines = [
                        shapely.LineString(self.space.on_map(self.shoe, name, side))
                        for name in row['edges']
                        if self.shoe['edges'][name]['on'] == side
                    ]
                    if not lines:
                        continue
                    only = shapely.union_all(lines)
                for ring in rings(region.buffer(-inset)):
                    line = shapely.LineString(ring)
                    spots = np.arange(0.0, line.length, 0.25)
                    uv = np.array([line.interpolate(s).coords[0] for s in spots])
                    dots = shapely.points(uv)
                    keep = (
                        (shapely.distance(dots, self.outline[part_id][side]) < inset + 0.25)
                        & (shapely.distance(dots, feather) > 5.0)
                        & ~shapely.contains(hidden, dots)
                    )
                    if only is not None:
                        keep &= shapely.distance(dots, only) < inset + 0.3
                    for run in runs(keep):
                        if len(run) * 0.25 < self.thread['length'] * 2:
                            continue
                        along = zigzag(uv[run], 1.1, 1.8) if style == 'zigzag' else uv[run]
                        height = self.top_height(part_id, side, along) + lift.get(
                            style, self.thread['radius'] * 0.35
                        )
                        paths.append(
                            (self.lift(side, along, height), self.normal_at(side, along), style, row)
                        )
        return paths

    def stitches(self, part_id: str) -> list[Solid]:
        """車線是一段一段的線，膠條與壓紋是連續的一條。三種各做成一個物件，顏色與材質不一樣。"""
        part = self.shoe['parts'][part_id]
        radius = self.thread['radius']
        material, color = self.assign[part_id]
        thread, bead, emboss = [], [], []
        bead_color = None
        for path, normal, style, row in self.stitch_paths(part_id):
            if style == 'bead':
                width = row.get('width', 1.2) / 2
                bead.append(tube(path, normal, width, 0.3, 8, closed=True))
                bead_color = row.get('color', color)
            elif style == 'emboss':
                emboss.append(tube(path, normal, row.get('width', 0.9) / 2, 0.05, 6, closed=True))
            elif style == 'zigzag':
                thread.append(tube(path, normal, radius, radius, 6, closed=True))
            else:
                thread += [
                    tube(piece, piece_normal, radius, radius, 6, closed=True)
                    for piece, piece_normal in dashes(
                        path, normal, self.thread['length'], self.thread['gap'], radius
                    )
                ]
        made = []
        for name, kind, label, pieces, kind_material, kind_color, code, density in (
            (f'stitch_{part_id}', 'stitch', '車線', thread, 'thread', thread_color(color), 'AS-006', 1.1),
            (f'bead_{part_id}', 'trim', '熱熔膠條', bead, 'tpu', bead_color or color, 'AS-009', 1.15),
            (f'emboss_{part_id}', 'emboss', '壓紋', emboss, material['class'], pressed(color), None, 0.0),
        ):
            if not pieces:
                continue
            points, triangles = merge(pieces)
            made.append(
                Solid(
                    name=name,
                    kind=kind,
                    label=label,
                    points=points,
                    triangles=triangles,
                    material=kind_material,
                    color=kind_color,
                    layer=float(part['layer']) + 0.5,
                    owner=part_id,
                    code=code,
                    density=density,
                )
            )
        return made

    def pattern_paths(self, part_id: str) -> list[tuple[Floats, Floats, dict[str, Any]]]:
        """壓在這個零件上的花樣（目前只有菱格）：每一條線的路徑與法線。被上面的零件蓋住的地方不壓。

        花樣的範圍是零件露出來的部分往內縮 keep_off，再扣掉 clear 指定的那幾條邊附近（留給別的裝飾）。
        frame 是 True 時，範圍的外框也壓一圈，格線都收在框上。
        """
        if part_id in self._patterns:
            return self._patterns[part_id]
        paths: list[tuple[Floats, Floats, dict[str, Any]]] = []
        self._patterns[part_id] = paths
        for spec in self.extras.get('patterns', []):
            if spec['part'] != part_id:
                continue
            for side in self.shapes[part_id]:
                area = self.visible(part_id, side, spec['keep_off'])
                clear = spec.get('clear')
                if clear:
                    kept_clear = [
                        shapely.LineString(self.space.on_map(self.shoe, name, side))
                        for name in clear['edges']
                        if self.shoe['edges'][name]['on'] == side
                    ]
                    area = area.difference(shapely.union_all(kept_clear).buffer(clear['distance']))
                # 轉角修圓、太小的碎片不要：花樣是一整塊，不是散在各處的幾條線
                area = shapely.union_all(
                    [piece for piece in polygons(area.buffer(-1.2).buffer(1.2)) if piece.area > 60]
                )
                if area.is_empty:
                    continue

                if spec.get('frame'):
                    paths += [
                        self.pressed(part_id, side, shapely.LineString(ring), spec) for ring in rings(area)
                    ]
                x0, y0, x1, y1 = area.bounds
                middle = np.array([(x0 + x1) / 2, (y0 + y1) / 2])
                reach = float(np.hypot(x1 - x0, y1 - y0)) / 2 + spec['pitch']
                for angle in (spec['angle'], -spec['angle']):
                    along = np.array([np.cos(np.radians(angle)), np.sin(np.radians(angle))])
                    across = np.array([-along[1], along[0]])
                    for offset in np.arange(-reach, reach, spec['pitch']):
                        base = middle + across * offset
                        line = shapely.LineString([base - along * reach, base + along * reach])
                        for piece in shapely.get_parts(line.intersection(area)):
                            if piece.geom_type == 'LineString' and piece.length >= 1.5:
                                paths.append(self.pressed(part_id, side, piece, spec))
        return paths

    def pressed(
        self, part_id: str, side: str, line: Any, spec: dict[str, Any]
    ) -> tuple[Floats, Floats, dict[str, Any]]:
        """地圖上的一條線 → 壓在零件表面上的一道：路徑與那裡的法線。"""
        uv = np.array([line.interpolate(s).coords[0] for s in np.arange(0.0, line.length, 0.6)])
        height = self.top_height(part_id, side, uv) + 0.03
        return self.lift(side, uv, height), self.normal_at(side, uv), spec

    def patterns(self) -> list[Solid]:
        made = []
        for part_id in self.shoe['parts']:
            pieces = [
                tube(path, normal, spec.get('width', 0.8) / 2, 0.05, 6, closed=True)
                for path, normal, spec in self.pattern_paths(part_id)
                if len(path) > 2
            ]
            if not pieces:
                continue
            points, triangles = merge(pieces)
            material, color = self.assign[part_id]
            made.append(
                Solid(
                    f'pattern_{part_id}',
                    'emboss',
                    '壓紋花樣',
                    points,
                    triangles,
                    material['class'],
                    pressed(color),
                    float(self.shoe['parts'][part_id]['layer']) + 0.4,
                    owner=part_id,
                )
            )
        return made

    def tacks(self) -> list[Solid]:
        """套結：受力的地方來回密車的一小段（鞋舌口、拉環的兩端）。用對比色的線，也是一種裝飾。

        放不進零件的套結直接報錯，不默默跳過：跳過的話，圖上少一處，材料清單與說明卻照寫。
        """
        self.tack_paths: list[tuple[str, Floats, Floats]] = []
        self.tack_places = 0
        spec = self.extras.get('tacks')
        if not spec:
            return []
        pieces = []
        for tack in spec['at']:
            part_id, line = tack['part'], tack['line']
            length = tack.get('length', spec['length'])
            self.tack_places += 1
            for side in self.shapes[part_id]:
                center = self.beside(side, line, tack['t'], tack['depth'])
                inward = unit(self.beside(side, line, tack['t'], tack['depth'] + 1.0) - center)
                along = np.array([-inward[1], inward[0]]) if tack.get('along') else inward
                reach = np.linspace(-length / 2, length / 2, 40)
                uv = zigzag(center + along * reach[:, None], spec['width'] / 2, 0.75)
                if not shapely.contains(self.shapes[part_id][side], shapely.points(uv)).all():
                    raise ValueError(
                        f'套結放不進零件 {part_id}（{side}，{line} t={tack["t"]}、離線 {tack["depth"]} mm）：'
                        '超出零件的邊，請改位置或長度'
                    )
                height = self.top_height(part_id, side, uv) + self.thread['radius'] * 0.5
                path, normal = self.lift(side, uv, height), self.normal_at(side, uv)
                self.tack_paths.append((part_id, path, normal))
                pieces.append(
                    tube(path, normal, self.thread['radius'], self.thread['radius'], 6, closed=True)
                )
                if tack['depth'] == 0.0:  # 在中線上的只做一次
                    break
        if not pieces:
            return []
        points, triangles = merge(pieces)
        return [
            Solid(
                'tacks',
                'stitch',
                '套結',
                points,
                triangles,
                'thread',
                spec['color'],
                9.0,
                code='AS-006',
                density=1.1,
            )
        ]

    # ── 打孔與印刷 ──

    def dots(
        self,
        name: str,
        kind: str,
        label: str,
        part_id: str,
        spots: list[tuple[str, Floats, Floats]],
        color: str,
    ) -> Solid | None:
        """貼在零件表面上的一群小圓：打孔是深色的洞，印刷是一層油墨。spots 是（哪一側、位置、半徑）。"""
        pieces = []
        for side, uv, radius in spots:
            if not len(uv):
                continue
            centers = self.lift(side, uv, self.top_height(part_id, side, uv) + 0.04)
            normals = self.normal_at(side, uv)
            pieces += [disc(c, n, float(r), 10) for c, n, r in zip(centers, normals, radius, strict=True)]
        if not pieces:
            return None
        points, triangles = merge(pieces)
        return Solid(
            name,
            kind,
            label,
            points,
            triangles,
            'hole' if kind == 'perforation' else 'ink',
            color,
            float(self.shoe['parts'][part_id]['layer']) + 0.3,
            owner=part_id,
        )

    def perforations(self) -> list[Solid]:
        made = []
        for spec in self.extras['perforations']:
            spots = []
            if 'edge' in spec:  # 雕花：沿著零件的某一條邊排一列，大小孔照 radius 的順序輪流
                edge = self.shoe['edges'][spec['edge']]
                side = edge['on']
                line = shapely.LineString(self.space.on_map(self.shoe, spec['edge'], side))
                area = self.visible(spec['part'], side, 1.6)
                row = shapely.LineString(
                    max(rings(self.shapes[spec['part']][side].buffer(-spec['inset'])), key=len)
                )
                along = np.arange(0.0, row.length, spec['step'])
                uv = np.array([row.interpolate(s).coords[0] for s in along])
                radius = np.array([spec['radius'][k % len(spec['radius'])] for k in range(len(uv))])
                dots = shapely.points(uv)
                keep = (shapely.distance(dots, line) < spec['inset'] + 0.3) & shapely.contains(area, dots)
                spots.append((side, uv[keep], radius[keep]))
                solid = self.dots(
                    f'brogue_{spec["part"]}', 'perforation', '雕花沖孔', spec['part'], spots, '#101112'
                )
                if solid is not None:
                    made.append(solid)
                continue
            for side in self.shapes[spec['part']]:
                area = self.visible(spec['part'], side, 2.4)
                uv = np.array(
                    [
                        self.beside(
                            side, spec['line'], float(t) + (spec['step'] / 2 if row % 2 else 0.0), depth
                        )
                        for row, depth in enumerate(spec['depths'])
                        for t in np.arange(spec['from'], spec['to'], spec['step'])
                    ]
                )
                uv = uv[shapely.contains(area, shapely.points(uv))]
                spots.append((side, uv, np.full(len(uv), spec['radius'])))
            solid = self.dots(f'perf_{spec["part"]}', 'perforation', '透氣孔', spec['part'], spots, '#101112')
            if solid is not None:
                made.append(solid)
        return made

    def prints(self) -> list[Solid]:
        made = []
        for spec in self.extras['prints']:
            side = spec['side']
            if side not in self.shapes[spec['part']]:
                continue
            x0, y0, x1, y1 = spec['box']
            pitch = spec['pitch']
            feather = shapely.LineString(self.space.line_uv[(FEATHER[side], side)])
            area = self.visible(spec['part'], side, spec['keep_off']).difference(feather.buffer(7.0))
            grid = np.array(
                [
                    (x + (pitch / 2 if row % 2 else 0.0), y)
                    for row, y in enumerate(np.arange(y0, y1, pitch * 0.866))
                    for x in np.arange(x0, x1, pitch)
                ]
            )
            small, large = spec['radius']
            radius = small + (large - small) * np.clip((grid[:, 0] - x0) / (x1 - x0), 0, 1) ** 1.5
            keep = shapely.contains(area, shapely.points(grid)) & (radius > small + 0.08)
            solid = self.dots(
                f'print_{spec["part"]}',
                'print',
                '印刷',
                spec['part'],
                [(side, grid[keep], radius[keep])],
                spec['color'],
            )
            if solid is not None:
                made.append(solid)
        return made

    # ── 鞋眼與鞋帶 ──

    def eyelets(self) -> tuple[dict[str, Floats], dict[str, Floats], list[Solid]]:
        spec = self.extras['eyelets']
        centers: dict[str, Floats] = {}
        normals: dict[str, Floats] = {}
        rings_: list[tuple[Floats, Ints]] = []
        holes: list[tuple[Floats, Ints]] = []
        for side, tag in (('lateral', 'l'), ('medial', 'm')):
            gap = np.vstack(
                [
                    self.space.on_map(self.shoe, f'e_gap{tag}{k}', side)[(1 if k > 1 else 0) :]
                    for k in (1, 2, 3)
                ]
            )
            stay = shapely.LineString(
                np.vstack([self.space.on_map(self.shoe, f'e_stay{tag}{k}', side) for k in (1, 2, 3)])
            )
            line = shapely.LineString(gap)
            uv = []
            for fraction in spec['along']:
                at = np.array(line.interpolate(fraction, normalized=True).coords[0])
                toward = np.array(stay.interpolate(stay.project(shapely.Point(at))).coords[0]) - at
                uv.append(at + unit(toward) * spec['inset'])
            uv_array = np.array(uv)[::-1]  # 第 0 個在最前面
            height = self.top_height('part_eyestay', side, uv_array)
            centers[side] = self.lift(side, uv_array, height)
            normals[side] = self.normal_at(side, uv_array)
            for center, normal in zip(centers[side], normals[side], strict=True):
                around = circle(center + normal * 0.12, normal, spec['radius'] + 0.55)
                rings_.append(tube(around, np.tile(normal, (len(around), 1)), 0.55, 0.32, 8, loop=True))
                holes.append(disc(center + normal * 0.06, normal, spec['radius']))
        ring_points, ring_triangles = merge(rings_)
        hole_points, hole_triangles = merge(holes)
        layer = float(self.shoe['parts']['part_eyestay']['layer'])
        solids = [
            Solid(
                'eyelet_rings',
                'eyelet',
                '鞋帶孔',
                ring_points,
                ring_triangles,
                'tpu',
                spec['color'],
                layer + 1.0,
                owner='part_eyestay',
                code='AC-003',
                density=1.18,
            ),
            Solid(
                'eyelet_holes',
                'eyelet',
                '鞋帶孔',
                hole_points,
                hole_triangles,
                'hole',
                '#0c0c0d',
                layer + 0.9,
                owner='part_eyestay',
            ),
        ]
        return centers, normals, solids

    def laces(self, centers: dict[str, Floats], normals: dict[str, Floats]) -> list[Solid]:
        """鞋帶：最前面一道橫的，往上交叉穿，最上面打一個結。每一道都壓在鞋舌上面。"""
        spec = self.extras['lace']
        half_width, half_thick = spec['width'] / 2, spec['thick'] / 2
        lateral, medial = centers['lateral'], centers['medial']
        segments = [(lateral[0], normals['lateral'][0], medial[0], normals['medial'][0], 0.0)]
        for k in range(len(lateral) - 1):
            segments.append((lateral[k], normals['lateral'][k], medial[k + 1], normals['medial'][k + 1], 0.0))
            segments.append((medial[k], normals['medial'][k], lateral[k + 1], normals['lateral'][k + 1], 1.7))
        pieces = []
        for start, n_start, end, n_end, over in segments:
            path, normal = self.over_the_instep(start, n_start, end, n_end, over)
            pieces.append(tube(path, normal, half_width, half_thick, 10, closed=True, with_uv=True))
        tips: list[tuple[Floats, Ints]] = []
        if spec.get('bow'):
            path, normal = self.over_the_instep(
                lateral[-1], normals['lateral'][-1], medial[-1], normals['medial'][-1], 0.6
            )
            pieces.append(tube(path, normal, half_width, half_thick, 10, closed=True, with_uv=True))
            bow, tips = self.bow(lateral[-1], normals['lateral'][-1], medial[-1], normals['medial'][-1])
            pieces += bow
        points, triangles, uv = merge_uv(pieces)
        layer = float(self.shoe['parts']['part_eyestay']['layer']) + 2.0
        made = [
            Solid(
                'laces',
                'lace',
                '鞋帶',
                points,
                triangles,
                'lace',
                spec['color'],
                layer,
                uv=uv,
                code='AC-001',
                density=0.55,
            )
        ]
        if tips:
            tip_points, tip_triangles = merge(tips)
            made.append(
                Solid(
                    'lace_tips',
                    'lace',
                    '鞋帶頭',
                    tip_points,
                    tip_triangles,
                    'tpu',
                    spec['tip'],
                    layer + 0.1,
                    code='AC-002',
                    density=1.18,
                )
            )
        return made

    def under_the_laces(self) -> Floats:
        """鞋帶底下會碰到的表面：鞋舌、鞋舌標與鞋眼片外面那一面的點。"""
        if self._under_laces is None:
            found = []
            for part_id in ('part_tongue', 'part_label', 'part_eyestay'):
                solid = self.part(part_id)
                assert solid.faces is not None
                found.append(solid.points[np.unique(solid.triangles[solid.faces == 0])])
            self._under_laces = np.vstack(found)
        return self._under_laces

    def clear_above(self, on_last: Floats, outward: Floats, extra: float) -> Floats:
        """楦面上的這幾個點要沿著 outward 抬多高，才會在鞋舌、鞋舌標與鞋眼片的上面再多 extra。

        表面上的點是網格的頂點，幾公釐才有一個，所以每一點取附近最近的幾個頂點裡最高的那一個，
        再往上包成一條平順的線（平均之後不可以比原來低）。
        """
        surface = self.under_the_laces()
        first = unit(np.cross(outward, np.array([1.0, 0.0, 0.0])))
        second = np.cross(outward, first)
        tree = cKDTree(np.column_stack([surface @ first, surface @ second]))
        _, found = tree.query(
            np.column_stack([on_last @ first, on_last @ second]), k=8, distance_upper_bound=7.0
        )
        missing = found >= len(surface)
        heights = np.einsum('ijk,k->ij', surface[np.where(missing, 0, found)] - on_last[:, None, :], outward)
        top = np.where(missing, -np.inf, heights).max(axis=1)
        need = np.where(np.isfinite(top), top + extra, 0.0)
        for _ in range(4):
            need = np.maximum(need, np.convolve(np.pad(need, 3, mode='edge'), np.ones(7) / 7, mode='valid'))
        return np.asarray(need)

    def tongue_top(self) -> float:
        """鞋舌最厚的地方離楦面多高。"""
        return float(self.extras['padding']['part_tongue']['peak'] + self.stock['part_tongue']['thickness'])

    def on_top(self, points: Floats, outward: Floats, cover: Floats) -> Floats:
        """把一串點沿著 outward 放到楦面外 cover 的高度。"""
        a, b, c = (self.vertices[self.triangles[:, i]] for i in range(3))
        placed = points.copy()
        for index, origin in enumerate(points - outward * 70):
            distance = ray(origin, outward, a, b, c)
            if distance is not None:
                placed[index] = origin + outward * (distance + cover[index])
        return placed

    def above(self, points: Floats, outward: Floats, cover: Floats, extra: float) -> Floats:
        """把一串點放到楦面外 cover 的高度，而且不可以比底下的鞋舌、鞋眼片低。"""
        on_last = self.on_top(points, outward, np.zeros(len(points)))
        high = np.maximum(cover, self.clear_above(on_last, outward, extra))
        return np.asarray(on_last + outward * high[:, None])

    def over_the_instep(
        self, start: Floats, n_start: Floats, end: Floats, n_end: Floats, over: float
    ) -> tuple[Floats, Floats]:
        """從一個鞋眼跨過鞋舌到另一個鞋眼的路徑。

        兩端在鞋眼片的表面上；中間要在鞋舌的泡棉上面，所以高度從「鞋眼片有多高」換成「鞋舌有多高」。
        第一輪把中間的高度算成離鞋眼片多高，結果鞋帶埋在鞋舌底下。
        """
        thick = self.extras['lace']['thick']
        s = np.linspace(0, 1, 48)
        outward = unit(n_start + n_end)
        chord = start + (end - start) * s[:, None]
        on_last = self.on_top(chord, outward, np.zeros(len(s)))
        at_ends = np.array([(start - on_last[0]) @ outward, (end - on_last[-1]) @ outward])
        flat = at_ends[0] + (at_ends[1] - at_ends[0]) * s
        middle = np.sin(np.pi * s) ** 0.7
        cover = flat * (1 - middle) + (self.tongue_top() + 0.3 + over + thick / 2) * middle
        # 上面是估的。再對一次：每一點都要比正下方的鞋舌、鞋眼片高出半條鞋帶的厚度，
        # 不然鞋帶剛離開鞋眼、爬上鞋舌泡棉的那一段會埋進鞋舌裡（第二輪有一成的點是這樣）
        need = self.clear_above(on_last, outward, thick / 2 + 0.35 + over)
        cover = np.maximum(cover, need)
        path = smooth(on_last + outward * cover[:, None], 2)
        path[0], path[-1] = start - outward * 1.2, end - outward * 1.2  # 兩端鑽進鞋眼
        path[1], path[-2] = start + outward * 0.1, end + outward * 0.1
        return path, np.tile(outward, (len(path), 1))

    def bow(
        self, left: Floats, n_left: Floats, right: Floats, n_right: Floats
    ) -> tuple[list[tuple[Floats, Ints, Floats]], list[tuple[Floats, Ints]]]:
        """最上面的蝴蝶結：一個結、兩個圈、兩條鬆開的帶頭（各有一個鞋帶頭）。"""
        spec = self.extras['lace']
        half_width, half_thick = spec['width'] / 2, spec['thick'] / 2
        outward = unit(n_left + n_right)
        across = right - left
        across = unit(across - outward * float(across @ outward))
        forward = np.cross(outward, across)
        if forward[0] < 0:  # 往鞋頭的方向
            forward = -forward
        knot = (left + right) / 2
        base = self.tongue_top() + spec['thick'] * 1.6 + 0.5  # 在最上面那一道鞋帶上面
        clear = spec['thick'] * 1.5 + 0.5  # 圈與帶頭壓在交叉的鞋帶上面，所以比鞋舌多高出一條鞋帶
        pieces, tips = [], []
        theta = np.linspace(0, 1, 44)
        tau = np.linspace(0, 1, 34)
        for sign in (-1.0, 1.0):
            loop = (
                knot
                + across * (sign * 17.0 * np.sin(np.pi * theta))[:, None]
                + forward * (4.6 * np.sin(2 * np.pi * theta) * sign + 7.0 * np.sin(np.pi * theta))[:, None]
            )
            path = smooth(self.above(loop, outward, base - 1.8 * np.sin(np.pi * theta), clear), 1)
            pieces.append(
                tube(
                    path,
                    np.tile(outward, (len(path), 1)),
                    half_width,
                    half_thick,
                    10,
                    closed=True,
                    with_uv=True,
                )
            )
            end = (
                knot
                + across * (sign * (3.0 + 11.0 * tau))[:, None]
                + forward * (2.0 + 30.0 * tau**1.15)[:, None]
            )
            path = smooth(self.above(end, outward, base + 0.8 - 2.6 * tau, clear), 1)
            normal = np.tile(outward, (len(path), 1))
            pieces.append(tube(path[:-6], normal[:-6], half_width, half_thick, 10, closed=True, with_uv=True))
            tips.append(tube(path[-8:], normal[-8:], half_width * 0.6, half_thick * 1.3, 10, closed=True))
        bar = knot + forward * np.linspace(-3.4, 3.4, 6)[:, None]
        path = self.on_top(bar, outward, np.full(len(bar), base + 1.1))
        pieces.append(
            tube(
                path,
                np.tile(outward, (len(path), 1)),
                half_width * 0.9,
                half_thick * 1.7,
                10,
                closed=True,
                with_uv=True,
            )
        )
        return pieces, tips

    # ── 鞋底 ──

    def sole(self) -> list[Solid]:
        """鞋墊、中底布、中底（上下兩層）、中足抗扭片、大底（底片加紋路）。

        外形由 extras 的幾個數字決定。之後鞋底會是一個套件（像鞋楦那樣，由 CAD 或掃描提供外形）。
        """
        spec = self.extras['sole']
        colors = spec['colors']
        count = 210
        top_inner: list[Floats] = []
        top_outer: list[Floats] = []
        feather: list[Floats] = []
        for side, ts in (
            ('lateral', np.linspace(0, 1, count, endpoint=False)),
            ('medial', np.linspace(1, 0, count, endpoint=False)),
        ):
            line = self.space.data.lines[FEATHER[side]]
            in_chart = self.space.line_uv[(FEATHER[side], side)]
            uv = np.stack([np.interp(ts, line.t, in_chart[:, k]) for k in range(2)], axis=1)
            ahead = np.stack(
                [np.interp(np.clip(ts + 0.004, 0, 1), line.t, in_chart[:, k]) for k in range(2)], axis=1
            )
            behind = np.stack(
                [np.interp(np.clip(ts - 0.004, 0, 1), line.t, in_chart[:, k]) for k in range(2)], axis=1
            )
            along = ahead - behind
            inward = np.stack([-along[:, 1], along[:, 0]], axis=1)
            inward /= np.linalg.norm(inward, axis=1, keepdims=True)
            inward *= np.sign(np.einsum('ij,ij->i', inward, np.array([130.0, 45.0]) - uv))[:, None]
            here = self.space.lookup[side].to_3d_many(uv)
            x = here[:, 0]
            # 側牆包上來的高度：後跟最高，足弓最低，鞋頭再高一點
            cup = 4.0 + 9.0 * np.clip((95 - x) / 95, 0, 1) ** 1.3 + 4.5 * np.clip((x - 215) / 65, 0, 1) ** 1.5
            up = uv + inward * cup[:, None]
            top_inner.append(self.lift(side, up, 2.7))
            top_outer.append(self.lift(side, up, 5.4))
            feather.append(here)
        rim_in, rim_out, edge = (
            smooth(np.vstack(ring), 4, loop=True) for ring in (top_inner, top_outer, feather)
        )
        flat = edge[:, :2]
        tangent = np.roll(flat, -1, axis=0) - np.roll(flat, 1, axis=0)
        outward = np.stack([tangent[:, 1], -tangent[:, 0]], axis=1)
        outward /= np.linalg.norm(outward, axis=1, keepdims=True)
        if np.einsum('ij,ij->i', outward, flat - flat.mean(axis=0)).sum() < 0:
            outward = -outward
        outward = smooth(outward, 6, loop=True)
        outward /= np.linalg.norm(outward, axis=1, keepdims=True)
        x = edge[:, 0]
        x_min, x_max = float(x.min()), float(x.max())
        ground = float(edge[:, 2].min()) - spec['forefoot']

        def floor(at: Floats) -> Floats:
            """鞋底最下面的那個面：前掌往上翹，後跟斜切。只跟前後的位置有關。"""
            return np.asarray(
                ground
                + spec['rocker']
                * np.clip((at - spec['rocker_from']) / (x_max - spec['rocker_from']), 0, 1) ** 2
                + spec['bevel'] * np.clip((spec['bevel_from'] - at) / (spec['bevel_from'] - x_min), 0, 1) ** 2
            )

        bottom = floor(x)
        heel = np.clip((150 - x) / 150, 0, 1)
        reach = np.einsum('ij,ij->i', rim_out[:, :2] - flat, outward)
        bulge = np.maximum(reach + 1.6, 4.0 + 6.0 * heel)
        split = spec['split'] - 0.12 + 0.24 * heel  # 上下兩層的分界從前往後慢慢往下走
        mid_low = bottom + spec['outsole']
        span = rim_out[:, 2] - mid_low
        # 下層側牆上的直溝：後跟到足弓這一段
        arc = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(flat, axis=0), axis=1))])
        window = np.clip((x - 8) / 30, 0, 1) * np.clip((168 - x) / 40, 0, 1)
        flute = -1.1 * (0.5 + 0.5 * np.cos(2 * np.pi * arc / 8.4)) * window

        def ring(extend: Floats | float, z: Floats) -> Floats:
            return np.column_stack([flat + outward * np.asarray(extend).reshape(-1, 1), z])

        split_z = rim_out[:, 2] - span * split

        def low_at(extend: Floats) -> Floats:
            """中底的底面在往外推了 extend 的那一圈上有多高。要用那一圈真正的前後位置來算：
            鞋頭與後跟的尖端往外推了以後，位置和楦底線差好幾公釐，鞋底在那裡又是翹起來的。"""
            return floor((flat + outward * np.asarray(extend).reshape(-1, 1))[:, 0]) + spec['outsole']

        upper_rings = [
            ring(-3.5, edge[:, 2] - 0.3),
            rim_in,
            rim_out,
            ring(bulge, rim_out[:, 2] - span * (split - 0.10)),
            ring(bulge - 1.5, split_z),
        ]
        lower_rings = [
            ring(bulge - 1.5, split_z - 0.01),
            ring(bulge + 1.0 + flute, rim_out[:, 2] - span * (split + 0.10)),
            ring(bulge + 0.7 + flute * 0.7, low_at(bulge + 0.7 + flute * 0.7) + span * 0.12),
            ring(bulge - 0.8, low_at(bulge - 0.8)),
        ]
        insole_rings = [
            ring(-4.2, edge[:, 2] + 0.1),
            ring(-3.8, edge[:, 2] + 1.6),
            ring(-5.2, edge[:, 2] + 2.2),
        ]
        strobel_rings = [
            ring(-1.2, edge[:, 2] - 0.35),
            ring(-1.2, edge[:, 2] - 0.35 - self.extras['inner']['strobel']['thickness']),
        ]
        solids = []
        for name, kind, label, rings_, material, color, code, layer, density, hidden in (
            (
                'insole',
                'insole',
                '可拆式鞋墊',
                insole_rings,
                'knit',
                colors['insole'],
                'IN-001',
                -0.5,
                0.14,
                False,
            ),
            (
                'strobel',
                'inner',
                '針車中底布',
                strobel_rings,
                'strobel',
                '#e6e2d6',
                'IN-002',
                -0.7,
                0.28,
                True,
            ),
            (
                'midsole_upper',
                'midsole',
                '中底上層',
                upper_rings,
                'eva-foam',
                colors['upper'],
                'MD-002',
                -1.0,
                0.16,
                False,
            ),
            (
                'midsole_lower',
                'midsole',
                '中底下層',
                lower_rings,
                'eva-foam',
                colors['lower'],
                'MD-003',
                -1.2,
                0.21,
                False,
            ),
        ):
            # 中底下層的底面貼著大底的底片，要跟著彎的底面走，不能從底片露出來。
            # 底面現在有一大半露在外面，所以它和側牆之間是一道稜（見 loft）
            points, triangles = loft(rings_, bands=5.0 if name == 'midsole_lower' else 0.0)
            uv = (
                points[:, :2].copy()
                if kind in ('insole', 'inner')
                else np.column_stack([points[:, 0], points[:, 2]])
            )
            solids.append(
                Solid(
                    name,
                    kind,
                    label,
                    points,
                    triangles,
                    material,
                    color,
                    layer,
                    uv=uv,
                    code=code,
                    density=density,
                    hidden=hidden,
                )
            )
        self.sole_lines = {'split': ring(bulge - 1.5, split_z), 'rim': rim_out}

        # ── 大底：橡膠只放在會磨到的地方，其餘露出中底。每一塊橡膠底下有一層薄底片，紋路是一整片連續的流線
        tread = spec['tread']
        outline = shapely.Polygon(flat + outward * (bulge - 0.6)[:, None]).buffer(0)
        self.sole_outline = outline
        layout = tread_layout(outline, tread)
        self.tread_zones, self.tread_flow = layout['zones'], layout['flow']
        self.tread_count = sum(len(zone['blocks']) for zone in layout['zones'])
        rubber = shapely.union_all([pod for zone in layout['zones'] for pod in zone['pods']])
        web = rubber.buffer(tread['flange'], quad_segs=8).intersection(outline.buffer(-0.4))
        lug, total, depth = spec['lug'], spec['outsole'], tread['depth']

        def web_top(xy: Floats) -> Floats:
            return floor(xy[:, 0]) + total

        def web_bottom(xy: Floats) -> Floats:
            return floor(xy[:, 0]) + lug

        def groove_floor(xy: Floats) -> Floats:
            return floor(xy[:, 0]) + depth

        def tread_bottom(xy: Floats) -> Floats:
            return floor(xy[:, 0])

        pieces = [prism(piece, web_top, web_bottom, 4.0, banded=True) for piece in polygons(web)]
        points, triangles = merge(pieces)
        solids.append(
            Solid(
                'outsole',
                'outsole',
                '大底底片',
                points,
                triangles,
                'rubber-compound',
                colors['outsole'],
                -2.0,
                uv=points[:, :2].copy(),
                code='OS-001',
                density=1.12,
                crisp=True,
            )
        )
        # 每一塊橡膠（pod）底面再刻紋路。紋路刻得比橡膠塊淺，所以溝底還是同一塊膠。
        # 橡膠塊的邊與稜線的肩都是圓的（模子做出來的樣子），所以用 molded，不用直上直下的 prism
        for compound, pod_name, block_name, label, code in (
            ('outsole', 'outsole_tread', 'tread_blocks', '大底橡膠塊', 'OS-005'),
            ('wear', 'outsole_wear', 'wear_blocks', '大底耐磨區', 'OS-007'),
        ):
            zones = [zone for zone in layout['zones'] if zone['compound'] == compound]
            pods = [
                molded(pod, web_bottom, groove_floor, tread['pod_shoulder'])
                for zone in zones
                for pod in zone['pods']
            ]
            blocks = [
                molded(block, groove_floor, tread_bottom, tread['shoulder'])
                for zone in zones
                for block in zone['blocks']
            ]
            for name, kind, title, pieces_, layer, owner in (
                (pod_name, 'outsole', label, pods, -2.1, None),
                (block_name, 'tread', f'{label}的紋路', blocks, -2.2, pod_name),
            ):
                points, triangles = merge(pieces_)
                solids.append(
                    Solid(
                        name,
                        kind,
                        title,
                        points,
                        triangles,
                        'rubber-compound',
                        colors[compound],
                        layer,
                        uv=points[:, :2].copy(),
                        owner=owner,
                        code=code,
                        density=1.15,
                    )
                )
        # ── 中足抗扭片：一片硬的 TPU，嵌在露出來的中底底面，上面兩條補強肋
        shank = self.extras['inner']['shank']
        plate = melted(layout['frame'], shank['blobs'], shank['melt']).difference(web.buffer(3.0))
        plate = plate.intersection(outline.buffer(-6.0)).buffer(-2.0).buffer(2.0)
        thickness = shank['thickness']

        def plate_top(xy: Floats) -> Floats:
            return floor(xy[:, 0]) + total + 0.3

        def plate_bottom(xy: Floats) -> Floats:
            return floor(xy[:, 0]) + total + 0.3 - thickness

        def rib_bottom(xy: Floats) -> Floats:
            return floor(xy[:, 0]) + total + 0.3 - thickness - 0.9

        blocks = [molded(piece, plate_top, plate_bottom, 0.6) for piece in polygons(plate)]
        # 補強肋順著抗扭片的走向：中心線是每個橢圓的中心連起來的線，兩條肋各在它的一側
        spine = shapely.LineString([layout['frame'].place(*blob['at']) for blob in shank['blobs']])
        for offset in (-2.5, 2.5):
            rib = plate.buffer(-2.6).intersection(spine.offset_curve(offset).buffer(1.1))
            blocks += [
                molded(piece, plate_bottom, rib_bottom, 0.6) for piece in polygons(rib) if piece.area > 6
            ]
        points, triangles = merge(blocks)
        solids.append(
            Solid(
                'shank',
                'outsole',
                '中足抗扭片',
                points,
                triangles,
                'tpu',
                colors['shank'],
                -1.6,
                uv=points[:, :2].copy(),
                code=shank['code'],
                density=1.2,
            )
        )
        return solids

    # ── 全部 ──

    def build(self) -> list[Solid]:
        solids = [self.part(part_id) for part_id in self.shoe['parts']]
        for part_id in self.shoe['parts']:
            solids += self.stitches(part_id)
        solids += self.patterns()
        solids += self.tacks()
        solids += self.perforations()
        solids += self.prints()
        centers, normals, eyelets = self.eyelets()
        solids += eyelets
        solids += self.laces(centers, normals)
        solids += self.inner()
        solids += self.sole()
        return solids


SYSTEMS = {  # 結構系統：零件照功能分的一種看法。Blender 檔的集合、拆解紀錄都用它
    'upper': '鞋面系統',
    'toe': '鞋頭系統',
    'heel': '後跟系統',
    'midfoot-support': '中足支撐系統',
    'insole': '內部承托系統',
    'midsole': '中底系統',
    'outsole': '大底系統',
    'accessory': '配件',
    'joining': '接合與製程',
}
_SYSTEM_BY_CODE = {
    'UP-006': 'toe',
    'UR-001': 'toe',
    'UP-011': 'heel',
    'UP-012': 'heel',
    'UR-003': 'heel',
    'TC-009': 'heel',
    'UR-005': 'midfoot-support',
    'UR-006': 'midfoot-support',
    'MD-009': 'midfoot-support',
}
_SYSTEM_BY_MODULE = {'IN': 'insole', 'MD': 'midsole', 'OS': 'outsole', 'AC': 'accessory', 'AS': 'joining'}
_catalog: dict[str, dict[str, Any]] = {}


def catalog_entry(code: str) -> dict[str, Any]:
    if not _catalog:
        listed = json.loads((ROOT / 'data' / 'catalog' / 'components.json').read_text(encoding='utf-8'))
        _catalog.update({component['code']: component for component in listed['components']})
    return _catalog.get(code, {})


def system_of(code: str) -> str:
    """零件屬於哪個結構系統。零件目錄有寫就用目錄的，沒有就照代號猜。"""
    listed = catalog_entry(code).get('system')
    if listed in SYSTEMS:
        return str(listed)
    return _SYSTEM_BY_CODE.get(code, _SYSTEM_BY_MODULE.get(code[:2], 'upper'))


def weight(solid: Solid) -> float:
    """估計的重量（公克）：體積乘密度。有泡棉的零件，面布算面布的密度，其餘的體積算泡棉。"""
    volume = solid.volume()
    if solid.foam:
        cloth = min(solid.area() * 1.4, volume)  # 面布的體積大約是面積乘上布厚
        return (cloth * solid.density + (volume - cloth) * solid.foam) / 1000
    return volume * solid.density / 1000


def pressed(color: str) -> str:
    """壓紋的那一道看起來的顏色：深色的料壓下去會反一點光，淺色的料會暗一點。"""
    r, g, b = (int(color[k : k + 2], 16) / 255 for k in (1, 3, 5))
    dark = 0.299 * r + 0.587 * g + 0.114 * b < 0.45
    mixed = [c + (1 - c) * 0.2 if dark else c * 0.8 for c in (r, g, b)]
    return '#' + ''.join(f'{round(c * 255):02x}' for c in mixed)


def thread_color(under: str) -> str:
    """深色的零件用淺色線，淺色的零件用灰線。"""
    r, g, b = (int(under[i : i + 2], 16) / 255 for i in (1, 3, 5))
    return '#f2f0e8' if 0.299 * r + 0.587 * g + 0.114 * b < 0.55 else '#8a9097'


# ── 幾何的小工具 ───────────────────────────────────────────────────────────────


def unit(vector: Floats) -> Floats:
    return vector / np.linalg.norm(vector)


def vertex_normals(points: Floats, triangles: Ints) -> Floats:
    a, b, c = (points[triangles[:, i]] for i in range(3))
    face = np.cross(b - a, c - a)
    normals = np.zeros_like(points)
    for i in range(3):
        np.add.at(normals, triangles[:, i], face)
    return normals / np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12)


def flat_triangles(chart: Any, region: Any) -> Floats:
    """零件在一張地圖上的範圍，切成三角形（地圖座標）。做法和 spikes/common/parts.py 的 part_mesh 相同。"""
    corners = chart.uv[chart.triangles]
    cells = shapely.polygons(corners)
    shapely.prepare(region)
    whole = shapely.contains(region, cells)
    cut = shapely.intersects(region, cells) & ~whole
    pieces = [corners[whole]]
    for overlap in shapely.intersection(region, cells[cut]):
        for piece in polygons(overlap):
            if piece.area < 1e-10:
                continue
            for triangle in shapely.constrained_delaunay_triangles(piece).geoms:
                flat = np.array(triangle.exterior.coords)[:3]
                edge_a, edge_b = flat[1] - flat[0], flat[2] - flat[0]
                if edge_a[0] * edge_b[1] - edge_a[1] * edge_b[0] < 0:
                    flat = flat[::-1]
                pieces.append(flat[None, :, :])
    return np.vstack(pieces)


def split_by(region: Any, shapes: list[Any]) -> list[Any]:
    """把一塊範圍沿著幾個形狀的邊切開：每切一次，分成在那個形狀裡面的與外面的。

    用的是多邊形的交集與差集。先試過「把那些形狀的邊線當刀、重新圍出多邊形」，
    但線的端點只要離範圍的邊差一點點（浮點數的最後幾位）就接不上，整塊都不會被切開。
    """
    pieces = [region]
    for shape in shapes:
        cut: list[Any] = []
        for piece in pieces:
            for part in (piece.intersection(shape), piece.difference(shape)):
                cut += [polygon for polygon in polygons(part) if polygon.area > 1e-9]
        pieces = cut
    if abs(sum(piece.area for piece in pieces) - region.area) > 1e-6 * max(region.area, 1.0):
        raise ValueError('切開之後的面積和原來的不一樣')
    return pieces


def polygons(geometry: Any) -> list[Any]:
    if geometry.geom_type == 'Polygon':
        return [geometry]
    if geometry.geom_type in ('MultiPolygon', 'GeometryCollection'):
        return [part for child in geometry.geoms for part in polygons(child)]
    return []


def rings(geometry: Any) -> list[Floats]:
    return [np.asarray(polygon.exterior.coords) for polygon in polygons(geometry) if polygon.area > 4]


def subdivide(flat: Floats) -> Floats:
    a, b, c = flat[:, 0], flat[:, 1], flat[:, 2]
    ab, bc, ca = (a + b) / 2, (b + c) / 2, (c + a) / 2
    return np.concatenate(
        [np.stack(t, axis=1) for t in ((a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca))]
    )


def shell(outer: Floats, inner: Floats, triangles: Ints) -> tuple[Floats, Ints, Ints]:
    """一片有厚度的殼：外面、裡面，加上沿著邊界的一圈。"""
    count = len(outer)
    faces = [triangles, triangles[:, ::-1] + count]
    kinds = [np.zeros(len(triangles), dtype=np.int64), np.ones(len(triangles), dtype=np.int64)]
    for loop in boundary_loops(triangles):
        ring = np.array(loop)
        following = np.roll(ring, -1)
        rim = np.concatenate(
            [
                np.stack([ring, ring + count, following + count], axis=1),
                np.stack([ring, following + count, following], axis=1),
            ]
        )
        faces.append(rim)
        kinds.append(np.full(len(rim), 2, dtype=np.int64))
    return np.vstack([outer, inner]), np.vstack(faces), np.concatenate(kinds)


def runs(keep: np.ndarray) -> list[np.ndarray]:
    """一串真假值裡每一段連續為真的位置。"""
    indices = np.flatnonzero(keep)
    if not len(indices):
        return []
    breaks = np.flatnonzero(np.diff(indices) > 1) + 1
    return [part for part in np.split(indices, breaks) if len(part) > 1]


def dashes(
    path: Floats, normal: Floats, length: float, gap: float, radius: float
) -> list[tuple[Floats, Floats]]:
    """把一條線切成一針一針。每一針的兩頭往下沉一點，看起來像線穿進布裡。"""
    lengths = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))])
    pitch = length + gap
    count = int(lengths[-1] // pitch)
    made = []
    for index in range(count):
        at = index * pitch + gap / 2 + np.linspace(0, length, 4)
        points = np.stack([np.interp(at, lengths, path[:, k]) for k in range(3)], axis=1)
        normals = np.stack([np.interp(at, lengths, normal[:, k]) for k in range(3)], axis=1)
        points[[0, -1]] -= normals[[0, -1]] * radius * 0.9
        made.append((points, normals))
    return made


def zigzag(path: Floats, amplitude: float, pitch: float) -> Floats:
    """沿著一條線左右來回的人字針（地圖座標）。"""
    lengths = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))])
    at = np.arange(0.0, lengths[-1], pitch / 2)
    if len(at) < 3:
        return path
    points = np.stack([np.interp(at, lengths, path[:, k]) for k in range(2)], axis=1)
    tangent = np.gradient(points, axis=0)
    across = np.stack([-tangent[:, 1], tangent[:, 0]], axis=1)
    across /= np.maximum(np.linalg.norm(across, axis=1, keepdims=True), 1e-9)
    sign = np.where(np.arange(len(at)) % 2 == 0, 1.0, -1.0)
    return np.asarray(points + across * (amplitude * sign)[:, None])


def bands(polygon: Any, width: float) -> list[Any]:
    """把一個外形切成前後方向一條一條的（每條寬 width）。切線對齊 width 的整數倍，不同的零件會切在同樣的位置。

    鞋底的面前後是彎的、左右是平的。頂面與底面的三角形前後拉得太長，中間就是直的，
    和彎的面差到一公釐以上：大底的底片因此比中底高，中底從底片露出來。
    """
    x_low, y_low, x_high, y_high = polygon.bounds
    if x_high - x_low <= width:
        return [polygon]
    pieces = []
    for left in np.arange(np.floor(x_low / width) * width, x_high, width):
        strip = polygon.intersection(shapely.box(left, y_low - 1.0, left + width, y_high + 1.0))
        pieces += [piece for piece in polygons(strip) if piece.area > 1e-9]
    return pieces


def prism(
    polygon: Any, top: Any, bottom: Any, step: float = 0.0, banded: bool = False
) -> tuple[Floats, Ints]:
    """一個平面上的外形往下拉成一塊。頂面與底面的高度各由一個函式決定（傳入 xy，回傳 z）。

    step 大於 0 時，邊上每 step 加一個點。banded 是 True 時，頂面與底面也切成 step 寬的窄條再分三角形
    （見 bands）；只有又寬又要貼著彎面的那一片需要（大底的底片），小塊的橡膠不必。
    """
    polygon = shapely.geometry.polygon.orient(polygon.segmentize(step) if step else polygon, 1.0)
    xy: list[tuple[float, float]] = []
    index: dict[tuple[float, float], int] = {}

    def vertex(point: Any) -> int:
        key = (round(float(point[0]), 5), round(float(point[1]), 5))
        if key not in index:
            index[key] = len(xy)
            xy.append((float(point[0]), float(point[1])))
        return index[key]

    rim = []
    for ring in [polygon.exterior, *polygon.interiors]:
        ids = [vertex(point) for point in np.asarray(ring.coords)[:-1]]
        rim += list(zip(ids, ids[1:] + ids[:1], strict=True))
    caps = []
    for piece in bands(polygon, step) if banded and step else [polygon]:
        for triangle in shapely.constrained_delaunay_triangles(piece).geoms:
            flat = np.array(triangle.exterior.coords)[:3]
            edge_a, edge_b = flat[1] - flat[0], flat[2] - flat[0]
            if edge_a[0] * edge_b[1] - edge_a[1] * edge_b[0] < 0:
                flat = flat[::-1]
            caps.append([vertex(point) for point in flat])
    flat_points = np.array(xy)
    count = len(flat_points)
    points = np.vstack(
        [
            np.column_stack([flat_points, top(flat_points)]),
            np.column_stack([flat_points, bottom(flat_points)]),
        ]
    )
    cap = np.array(caps, dtype=np.int64)
    sides = np.array(
        [[a, a + count, b + count] for a, b in rim] + [[a, b + count, b] for a, b in rim], dtype=np.int64
    )
    return points, np.vstack([cap, cap[:, ::-1] + count, sides])


def molded(polygon: Any, top: Any, bottom: Any, shoulder: float, step: float = 0.8) -> tuple[Floats, Ints]:
    """像 prism，但朝地面的那一面的邊是圓的：離邊 shoulder 以內的地方沿著四分之一圓往上收。

    模子做出來的橡膠塊與稜線是這個樣子，刀切的直角邊看起來像積木。做法是在離邊 0.2、0.55、1 倍
    shoulder 的地方各加一圈點，每一圈之間各自分三角形；圈上的點兩邊共用，所以整塊是封閉的。
    """
    rim_shape = shapely.geometry.polygon.orient(polygon.segmentize(step), 1.0)
    xy: list[tuple[float, float]] = []
    index: dict[tuple[float, float], int] = {}

    def vertex(point: Any) -> int:
        key = (round(float(point[0]), 5), round(float(point[1]), 5))
        if key not in index:
            index[key] = len(xy)
            xy.append((float(point[0]), float(point[1])))
        return index[key]

    def triangles_of(shape: Any) -> list[list[int]]:
        found = []
        for piece in polygons(shape):
            for triangle in shapely.constrained_delaunay_triangles(piece).geoms:
                corners = np.array(triangle.exterior.coords)[:3]
                edge_a, edge_b = corners[1] - corners[0], corners[2] - corners[0]
                if edge_a[0] * edge_b[1] - edge_a[1] * edge_b[0] < 0:
                    corners = corners[::-1]
                found.append([vertex(point) for point in corners])
        return found

    rim = []
    for ring_ in [rim_shape.exterior, *rim_shape.interiors]:
        ids = [vertex(point) for point in np.asarray(ring_.coords)[:-1]]
        rim += list(zip(ids, ids[1:] + ids[:1], strict=True))
    lid = triangles_of(rim_shape)  # 貼著上面那一層的面：看不到，不必細
    outer, face = rim_shape, []
    for share in (0.2, 0.55, 1.0):
        inner = rim_shape.buffer(-shoulder * share, quad_segs=4)
        inner = shapely.union_all([piece for piece in polygons(inner) if piece.area > 0.02]).segmentize(step)
        face += triangles_of(outer.difference(inner) if not inner.is_empty else outer)
        outer = inner
        if outer.is_empty:
            break
    face += triangles_of(outer)
    flat_points = np.array(xy)
    count = len(flat_points)
    from_edge = shapely.distance(shapely.points(flat_points), rim_shape.boundary)
    back = 1.0 - np.clip(from_edge / shoulder, 0.0, 1.0)
    rise = shoulder * (1.0 - np.sqrt(1.0 - back**2))
    points = np.vstack(
        [
            np.column_stack([flat_points, top(flat_points)]),
            np.column_stack([flat_points, bottom(flat_points) + rise]),
        ]
    )
    sides = np.array(
        [[a, a + count, b + count] for a, b in rim] + [[a, b + count, b] for a, b in rim], dtype=np.int64
    )
    return points, np.vstack(
        [np.array(lid, dtype=np.int64), np.array(face, dtype=np.int64)[:, ::-1] + count, sides]
    )


class SoleFrame:
    """鞋底自己的座標：沿鞋長是公釐，橫向是比例（−1 外側邊、0 中線、+1 內側邊）。

    鞋底前寬後窄、中線也不是直的。橡膠塊與紋路用這個座標寫，換一個鞋底外形時還會落在對的地方。
    """

    def __init__(self, outline: Any) -> None:
        x_low, y_low, x_high, y_high = outline.bounds
        self.bounds = (x_low, y_low, x_high, y_high)
        self.xs = np.linspace(x_low + 0.5, x_high - 0.5, 400)
        middle, half = [], []
        for x in self.xs:
            cut = outline.intersection(shapely.LineString([(x, y_low - 5), (x, y_high + 5)]))
            middle.append((cut.bounds[1] + cut.bounds[3]) / 2)
            half.append((cut.bounds[3] - cut.bounds[1]) / 2)
        both = smooth(np.column_stack([middle, half]), 12)
        self.middle = both[:, 0]
        self.half = np.maximum(both[:, 1], 14.0)  # 頭尾收尖的地方半寬趨近 0，除下去會爆，給一個下限

    def across(self, x: Floats, y: Floats) -> Floats:
        return np.asarray((y - np.interp(x, self.xs, self.middle)) / np.interp(x, self.xs, self.half))

    def place(self, along: float, across: float) -> tuple[float, float]:
        middle = float(np.interp(along, self.xs, self.middle))
        return along, middle + across * float(np.interp(along, self.xs, self.half))


def melted(frame: SoleFrame, blobs: list[dict[str, Any]], melt: float) -> Any:
    """幾個橢圓融成一塊：先聯集，再「先脹後縮」，相鄰的橢圓之間就補成圓滑的頸。"""
    shapes = []
    for blob in blobs:
        x, y = frame.place(*blob['at'])
        shape = shapely.affinity.scale(shapely.Point(0, 0).buffer(1.0, quad_segs=24), *blob['size'])
        shape = shapely.affinity.rotate(shape, blob.get('turn', 0.0), origin=(0, 0))
        shapes.append(shapely.affinity.translate(shape, x, y))
    return shapely.union_all(shapes).buffer(melt, quad_segs=16).buffer(-melt, quad_segs=16)


def along_the_sole(stations: list[dict[str, float]], key: str, x: Floats) -> Floats:
    """沿鞋長內插一個數值。站與站之間是平滑的（兩端的切線是平的），不是折線。"""
    at = np.array([station['at'] for station in stations])
    value = np.array([station.get(key, 0.0) for station in stations])
    index = np.clip(np.searchsorted(at, x) - 1, 0, len(at) - 2)
    u = np.clip((x - at[index]) / (at[index + 1] - at[index]), 0.0, 1.0)
    u = u * u * (3 - 2 * u)
    return np.asarray(value[index] * (1 - u) + value[index + 1] * u)


def flow_lines(frame: SoleFrame, flow: dict[str, Any]) -> tuple[list[Floats], list[float], dict[str, Any]]:
    """一整片連續的流線。回傳每一條溝的中線、每一條的溝寬，以及這片流線的幾個量。

    做法是一個純量場 f(x, y)，它的等值線就是溝。f 大致等於沿鞋長的位置，再扣掉斜（lean）、弧（bow）、
    小波浪（wave）、大波浪（meander）與壓力中心的推開（swells）。只要 f 沿鞋長一直變大，等值線就
    每一條都從鞋底的外側邊走到內側邊、彼此不交叉，所以溝一定通到邊。不是這樣就直接報錯，不畫。
    """
    grain = 0.25
    x_low, y_low, x_high, y_high = frame.bounds
    xs = np.arange(x_low - 40, x_high + 40, grain)
    ys = np.arange(y_low - 6, y_high + 6.001, 0.4)
    x, y = np.meshgrid(xs, ys)
    t = np.clip(frame.across(x, y), -1.08, 1.08)
    stations = flow['stations']
    shape = along_the_sole(stations, 'lean', x) * t + along_the_sole(stations, 'bow', x) * (1 - t**2)
    wave = flow['wave']
    turn = 2 * np.pi * (y / wave['length'] + x / wave['drift'])
    ripple = along_the_sole(stations, 'zig', x) * (2 / np.pi) * np.arcsin(wave['sharp'] * np.sin(turn))
    ripple = ripple * (1 - wave['fade'] * np.clip(np.abs(t), 0, 1) ** 2)
    meander = flow.get('meander')
    slow = (
        meander['swing'] * np.sin(2 * np.pi * (y / meander['length'] + x / meander['drift']))
        if meander
        else 0.0
    )
    push = np.zeros_like(x)
    for swell in flow.get('swells', []):
        cx, cy = frame.place(*swell['at'])
        reach = swell['reach']
        near = np.exp(-((x - cx) ** 2 + (y - cy) ** 2) / (2 * reach**2))
        push += swell['push'] * (x - cx) * near
    f = x - shape - ripple - slow - push
    least = float((np.diff(f, axis=1) / grain).min())
    if least <= 0.05:
        raise ValueError(f'流線會互相交叉：場沿鞋長不是一直變大（最小的斜率 {least:.2f}）')
    # 間距沿鞋長變化：g(u) = ∫ du / pitch(u)，溝在 g 是整數的地方
    g = np.concatenate([[0.0], np.cumsum(grain / along_the_sole(stations, 'pitch', xs[:-1]))])
    levels = np.interp(np.arange(np.ceil(g[0]), np.floor(g[-1]) + 1), g, xs)
    flex = flow.get('flex', {'at': [], 'groove': 0.0})
    widened = {int(np.argmin(np.abs(levels - at))) for at in flex['at']}
    lines, widths = [], []
    for index, level in enumerate(levels):
        line_x = np.array([np.interp(level, f[row], xs) for row in range(len(ys))])
        lines.append(np.column_stack([line_x, ys]))
        own = float(along_the_sole(stations, 'groove', np.array([level]))[0])
        widths.append(flex['groove'] if index in widened else own)
    return lines, widths, {'least_slope': round(least, 3), 'flex_grooves': len(widened)}


def tread_layout(outline: Any, spec: dict[str, Any]) -> dict[str, Any]:
    """大底：每一塊橡膠的外形，與刻完紋路以後的稜線。

    橡膠塊（pods）是幾個橢圓融成的，超出鞋底的部分切掉，所以橡膠貼著鞋底的邊、有機的外形朝裡面。
    耐磨區先放，一般橡膠讓它，中間留一道溝。紋路是一整片流線（見 flow_lines），每一塊橡膠扣掉溝
    剩下的就是稜線（blocks）。溝都從鞋底的一邊通到另一邊，稜線裡不會有封閉的凹洞（水排不出去）。
    """
    frame = SoleFrame(outline)
    ground = outline.buffer(-spec['edge'])
    windows = shapely.union_all(
        [melted(frame, window['blobs'], window.get('melt', spec['melt'])) for window in spec['windows']]
    )
    lines, widths, facts = flow_lines(frame, spec['flow'])
    grooves = shapely.union_all(
        [
            shapely.LineString(line).buffer(width / 2, quad_segs=6)
            for line, width in zip(lines, widths, strict=True)
        ]
    )
    corner, taken = spec['corner'], shapely.Polygon()
    zones = []
    for pod in sorted(spec['pods'], key=lambda item: item.get('compound', 'outsole') != 'wear'):
        shape = melted(frame, pod['blobs'], pod.get('melt', spec['melt'])).intersection(ground)
        shape = shape.difference(windows).difference(taken.buffer(spec['gap']))
        shape = shape.buffer(-corner, quad_segs=12).buffer(corner, quad_segs=12)
        pods = [piece.simplify(0.03) for piece in polygons(shape) if piece.area > 80]
        taken = shapely.union_all([taken, *pods])
        blocks = []
        for piece in pods:
            ridges = piece.difference(grooves).buffer(-0.15).buffer(0.15)
            blocks += [block.simplify(0.03) for block in polygons(ridges) if block.area > spec['smallest']]
        zones.append(
            {
                'id': pod['id'],
                'name': pod['name'],
                'compound': pod.get('compound', 'outsole'),
                'pattern': 'flow',
                'pods': pods,
                'blocks': blocks,
                'closed_pockets': sum(len(block.interiors) for block in blocks),
            }
        )
    order = [pod['id'] for pod in spec['pods']]
    zones.sort(key=lambda zone: order.index(zone['id']))
    # 真的刻到橡膠的溝有幾條；其中有幾條的兩端沒有都走出鞋底（應該是 0）
    rubber = shapely.union_all([pod for zone in zones for pod in zone['pods']])
    cutting = [line for line in lines if shapely.LineString(line).intersects(rubber)]
    ends = np.array([line[[0, -1]] for line in cutting]).reshape(-1, 2)
    facts['grooves'] = len(cutting)
    facts['grooves_ending_inside'] = int(shapely.contains_xy(outline, ends[:, 0], ends[:, 1]).sum())
    return {'zones': zones, 'flow': facts, 'frame': frame}


def smooth(values: Floats, reach: int, *, loop: bool = False) -> Floats:
    kernel = np.hanning(2 * reach + 3)[1:-1]
    kernel /= kernel.sum()
    padded = (
        np.concatenate([values[-reach:], values, values[:reach]])
        if loop
        else np.pad(values, ((reach, reach), (0, 0)), mode='edge')
    )
    return np.stack([np.convolve(padded[:, k], kernel, mode='valid') for k in range(values.shape[1])], axis=1)


def circle(center: Floats, normal: Floats, radius: float, count: int = 20) -> Floats:
    side = unit(np.cross(normal, [0.3, 0.5, 0.8]))
    other = np.cross(normal, side)
    angles = np.linspace(0, 2 * np.pi, count, endpoint=False)
    return center + radius * (np.cos(angles)[:, None] * side + np.sin(angles)[:, None] * other)


def disc(center: Floats, normal: Floats, radius: float, count: int = 20) -> tuple[Floats, Ints]:
    around = circle(center, normal, radius, count)
    index = np.arange(count)
    triangles = np.stack([np.full(count, count), index, np.roll(index, -1)], axis=1)
    return np.vstack([around, center]), triangles


def tube(
    path: Floats,
    normal: Floats,
    half_width: float,
    half_thick: float,
    around: int,
    *,
    closed: bool = False,
    loop: bool = False,
    with_uv: bool = False,
) -> Any:
    """沿著一條路徑的管子。截面是橢圓：寬的方向貼著表面，薄的方向是法線。"""
    tangent = np.roll(path, -1, axis=0) - np.roll(path, 1, axis=0) if loop else np.gradient(path, axis=0)
    tangent /= np.linalg.norm(tangent, axis=1, keepdims=True)
    across = np.cross(tangent, normal)
    across /= np.linalg.norm(across, axis=1, keepdims=True)
    up = np.cross(across, tangent)
    angles = np.linspace(0, 2 * np.pi, around, endpoint=False)
    points = (
        path[:, None, :]
        + half_width * np.cos(angles)[None, :, None] * across[:, None, :]
        + half_thick * np.sin(angles)[None, :, None] * up[:, None, :]
    ).reshape(-1, 3)
    rows = len(path)
    faces = []
    for i in range(rows if loop else rows - 1):
        j = (i + 1) % rows
        k = np.arange(around)
        k2 = (k + 1) % around
        faces.append(np.stack([i * around + k, i * around + k2, j * around + k2], axis=1))
        faces.append(np.stack([i * around + k, j * around + k2, j * around + k], axis=1))
    triangles = np.vstack(faces)
    if closed and not loop:
        points = np.vstack([points, path[0], path[-1]])
        k = np.arange(around)
        k2 = (k + 1) % around
        triangles = np.vstack(
            [
                triangles,
                np.stack([np.full(around, rows * around), k2, k], axis=1),
                np.stack(
                    [np.full(around, rows * around + 1), (rows - 1) * around + k, (rows - 1) * around + k2],
                    axis=1,
                ),
            ]
        )
    if with_uv:
        length = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))])
        uv = np.stack([np.repeat(length, around), np.tile(np.cos(angles) * half_width, rows)], axis=1)
        if closed:
            uv = np.vstack([uv, [0, 0], [length[-1], 0]])
        return points, triangles, uv
    return points, triangles


def merge(pieces: list[tuple[Floats, Ints]]) -> tuple[Floats, Ints]:
    points, triangles, start = [], [], 0
    for piece_points, piece_triangles in pieces:
        points.append(piece_points)
        triangles.append(piece_triangles + start)
        start += len(piece_points)
    return np.vstack(points), np.vstack(triangles)


def merge_uv(pieces: list[tuple[Floats, Ints, Floats]]) -> tuple[Floats, Ints, Floats]:
    points, triangles = merge([(p, t) for p, t, _ in pieces])
    return points, triangles, np.vstack([uv for _, _, uv in pieces])


def ray(origin: Floats, direction: Floats, a: Floats, b: Floats, c: Floats) -> float | None:
    """一條射線最後一次穿出網格的距離（從裡面往外找表面）。"""
    edge1, edge2 = b - a, c - a
    p = np.cross(direction, edge2)
    det = np.einsum('ij,ij->i', edge1, p)
    ok = np.abs(det) > 1e-12
    inverse = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
    s = origin - a
    u = np.einsum('ij,ij->i', s, p) * inverse
    q = np.cross(s, edge1)
    v = (q @ direction) * inverse
    t = np.einsum('ij,ij->i', edge2, q) * inverse
    hit = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 0)
    return float(t[hit].max()) if hit.any() else None


def banded_cap(ring_: Floats, first: int, following: int, width: float) -> tuple[Floats, list[list[int]]]:
    """封住一圈環的蓋子，切成前後方向很窄的一條一條再分三角形。

    鞋底的底面前後是彎的（前掌翹起來），左右是平的。蓋子的三角形如果前後拉得很長，
    中間就是直的，和彎的底面差到一公釐以上。大底的底片也是同樣的毛病（見 bands），
    兩邊各歪各的，中底下層就有兩小塊從底片露出來，底面圖上是兩個白點。
    切成窄條之後，每個三角形前後最多 width 公釐，和彎的底面差不到 0.01 mm。
    條與條的分界落在環的邊上，那些新的點的高度取那條邊上的內插，所以和側牆之間沒有縫。
    """
    flat = ring_[:, :2]
    outline = shapely.Polygon(flat)
    closed = np.vstack([flat, flat[:1]])
    around = shapely.LineString(closed)
    travelled = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(closed, axis=0), axis=1))])
    heights = np.concatenate([ring_[:, 2], ring_[:1, 2]])
    lookup = {tuple(np.round(p, 6)): first + i for i, p in enumerate(flat)}
    added: list[tuple[float, float, float]] = []
    faces: list[list[int]] = []
    for piece in bands(outline, width):
        for triangle in shapely.constrained_delaunay_triangles(piece).geoms:
            corners = np.array(triangle.exterior.coords)[:3]
            edge_a, edge_b = corners[1] - corners[0], corners[2] - corners[0]
            if edge_a[0] * edge_b[1] - edge_a[1] * edge_b[0] > 0:  # 底面朝下：從上面看是順時針
                corners = corners[::-1]
            face = []
            for corner in corners:
                key = tuple(np.round(corner, 6))
                if key not in lookup:
                    at = around.project(shapely.Point(corner))
                    lookup[key] = following + len(added)
                    added.append((corner[0], corner[1], float(np.interp(at, travelled, heights))))
                face.append(lookup[key])
            faces.append(face)
    return np.array(added, dtype=float).reshape(-1, 3), faces


def loft(rings_: list[Floats], bands: float = 0.0) -> tuple[Floats, Ints]:
    """幾圈點數相同的環，一圈接一圈連起來，頭尾各用一片蓋子封住。

    bands 大於 0 時，最後一圈的蓋子切成這麼寬的窄條（見 banded_cap），而且蓋子用自己的一圈點，
    不和側牆共用。共用的話，算圖把那一圈點的方向取成底面與側牆的平均，底面就被帶出一條一條的明暗；
    整件都照夾角分稜又會在側牆的溝上切出幾道不該有的摺痕。兩圈點的位置完全相同，所以沒有縫。
    """
    count = len(rings_[0])
    points = np.vstack(rings_)
    faces = []
    k = np.arange(count)
    k2 = (k + 1) % count
    for row in range(len(rings_) - 1):
        low, high = row * count, (row + 1) * count
        faces.append(np.stack([low + k, low + k2, high + k2], axis=1))
        faces.append(np.stack([low + k, high + k2, high + k], axis=1))
    for row, flip in ((0, True), (len(rings_) - 1, False)):
        if bands > 0 and not flip:
            own = len(points)
            points = np.vstack([points, rings_[row]])
            added, cap = banded_cap(rings_[row], own, len(points), bands)
            points = np.vstack([points, added])
            faces.append(np.array(cap, dtype=np.int64))
            continue
        outline = shapely.Polygon(rings_[row][:, :2])
        lookup = {tuple(np.round(p, 6)): i for i, p in enumerate(rings_[row][:, :2])}
        for triangle in shapely.constrained_delaunay_triangles(outline).geoms:
            corners = [lookup.get(tuple(np.round(p, 6))) for p in triangle.exterior.coords[:3]]
            if None in corners:
                continue
            face = [row * count + int(c) for c in corners if c is not None]
            faces.append(np.array([face[::-1] if flip else face]))
    return points, np.vstack(faces)
