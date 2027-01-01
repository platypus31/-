"""把一份設計檔組成一雙看得出是鞋的東西：每個零件一片有厚度的網格，加上鞋底、鞋帶、鞋眼與車線。

向量設計稿（sheet.py）與算圖（render.py）用的是同一份幾何，兩邊畫出來的才會是同一雙鞋。

設計檔裡只有鞋面的線、零件、材料與顏色。下面這些設計檔還放不進去，先寫在這個檔的常數裡：
每種材料的厚度、哪些零件有泡棉、哪些邊有車線與幾道、鞋眼的位置、鞋帶的穿法、鞋底的外形。
它們就是 README「格式要補的」那張表的來源。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import shapely
from scipy.spatial import cKDTree

from spikes.common.charts import load
from spikes.common.design import LastSpace
from spikes.common.mesh import Floats, Ints, boundary_loops, signed_volume, weld
from spikes.common.parts import loop_regions

HERE = Path(__file__).parent
ROOT = HERE.parent.parent
LAST = ROOT / 'data' / 'lasts' / 'demo-a'
FEATHER = {'lateral': 'feather-lateral', 'medial': 'feather-medial'}

# ── 設計檔還放不進去的東西 ─────────────────────────────────────────────────────

THICKNESS = {
    'mesh': 1.2,
    'knit': 1.4,
    'synthetic-leather': 1.2,
    'tpu-film': 0.5,
    'webbing': 1.1,
    'polyester': 0.6,
    'reflective': 0.3,
}
LIFT = {1: 0.0, 2: 1.2, 3: 1.25, 4: 2.5, 5: 3.1}  # 每一層離楦面多高（下面那幾層的厚度）
PADDING = {'TC-001': (3.6, 7.0, 0.0), 'TC-006': (3.2, 7.0, 1.2)}  # 泡棉：最厚處、從邊緣到最厚處的距離、墊高
STITCH_ROWS = {  # 哪些零件沿著邊車線，各離邊幾公釐
    'UP-009': (2.0, 4.4),
    'UP-011': (2.0, 4.4),
    'TC-006': (2.2,),
    'TC-005': (1.4,),
    'TC-009': (1.6,),
    'UP-003': (2.2,),
    'UP-004': (2.2,),
}
STITCH_LENGTH, STITCH_GAP, THREAD = 2.6, 0.8, 0.28
EYELETS = (0.06, 0.215, 0.37, 0.525, 0.68, 0.835)  # 沿著鞋舌開口的邊，由上往前
EYELET_INSET, EYELET_RADIUS = 6.5, 1.9
LACE_WIDTH, LACE_THICK = 5.2, 1.5
SOLE = {
    'forefoot': 21.0,  # 前掌的總厚度（含大底）
    'outsole': 3.6,
    'rocker_from': 176.0,  # 從這裡往鞋頭開始翹
    'rocker': 24.0,
    'bevel_from': 42.0,  # 後跟的斜切
    'bevel': 11.0,
}


@dataclass
class Solid:
    name: str
    kind: str  # part、midsole、outsole、lace、eyelet、stitch
    label: str
    points: Floats
    triangles: Ints
    material: str  # 材料類別
    color: str
    layer: float
    uv: Floats | None = None  # 公釐。布料的紋理照這個座標鋪
    faces: Ints | None = None  # 每個三角形是外面（0）、裡面（1）還是邊（2）
    owner: str | None = None  # 車線、鞋眼跟著哪個零件走
    code: str | None = None
    number: str | None = None
    normal: Floats = field(default_factory=lambda: np.zeros(3))  # 拆開的時候往哪裡移


class Shoe3D:
    def __init__(self, shoe: dict[str, Any]) -> None:
        self.shoe = shoe
        self.vertices, self.triangles, charts = load(LAST)
        self.space = LastSpace(charts)
        if signed_volume(self.vertices, self.triangles) < 0:
            self.triangles = self.triangles[:, ::-1]
        self.normals = vertex_normals(self.vertices, self.triangles)
        self.tree = cKDTree(self.vertices)
        self.chart_normals = {side: self.normals[chart.vertices] for side, chart in charts.charts.items()}
        colorway = next(iter(shoe['colorways'].values()))['assign']
        self.assign = {part: (shoe['materials'][a['material']], a['color']) for part, a in colorway.items()}
        self.regions = {
            part_id: loop_regions(self.space, shoe, part['boundary'])
            for part_id, part in shoe['parts'].items()
        }
        self.outline = {part_id: self._true_boundary(part_id) for part_id in shoe['parts']}

    # ── 地圖上的點 → 3D ──

    def lift(self, side: str, uv: Floats, height: Floats | float) -> Floats:
        lookup = self.space.lookup[side]
        return lookup.to_3d_many(uv) + self.normal_at(side, uv) * np.asarray(height).reshape(-1, 1)

    def normal_at(self, side: str, uv: Floats) -> Floats:
        normals = self.space.lookup[side].values_many(uv, self.chart_normals[side])
        return normals / np.linalg.norm(normals, axis=1, keepdims=True)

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

    # ── 零件 ──

    def part(self, part_id: str) -> Solid:
        part = self.shoe['parts'][part_id]
        material, color = self.assign[part_id]
        thickness = THICKNESS[material['class']]
        peak, reach, raised = PADDING.get(part['code'], (0.0, 1.0, LIFT[part['layer']]))
        rounds = 1 if peak else 0
        all_uv, all_side, tris = [], [], []
        for side, polygon in self.regions[part_id].items():
            flat = flat_triangles(self.space.data.charts[side], shapely.Polygon(polygon))
            for _ in range(rounds):
                flat = subdivide(flat)
            if side == 'medial':  # 內側的地圖是翻面的
                flat = flat[:, ::-1, :]
            all_uv.append(flat.reshape(-1, 2))
            all_side += [side] * (len(flat) * 3)
            tris.append(flat)
        uv = np.vstack(all_uv)
        sides = np.array(all_side)
        height = np.full(len(uv), raised)
        base = np.empty((len(uv), 3))
        outer = np.empty((len(uv), 3))
        for side in self.regions[part_id]:
            mask = sides == side
            if peak:
                depth = shapely.distance(shapely.points(uv[mask]), self.outline[part_id][side])
                height[mask] += peak * np.sqrt(1 - (1 - np.minimum(depth / reach, 1)) ** 2)
            base[mask] = self.lift(side, uv[mask], raised if not peak else raised * 0.0 + LIFT[1])
            outer[mask] = self.lift(side, uv[mask], height[mask] + thickness)
        soup = np.arange(len(uv), dtype=np.int64).reshape(-1, 3)
        _, triangles, remap = weld(self.space_points(uv, sides), soup, tolerance=1e-6)
        count = int(remap.max()) + 1
        first = np.full(count, -1, dtype=np.int64)
        first[remap[::-1]] = np.arange(len(remap))[::-1]
        outer, base, uv = outer[first], base[first], uv[first]
        points, faces, kinds = shell(outer, base, triangles)
        return Solid(
            name=part_id,
            kind='part',
            label=part['name'],
            points=points,
            triangles=faces,
            material=material['class'],
            color=color,
            layer=float(part['layer']),
            uv=np.vstack([uv, uv]),
            faces=kinds,
            code=part['code'],
            number=part['label'],
            normal=unit((outer - base).mean(axis=0)),
        )

    def space_points(self, uv: Floats, sides: np.ndarray) -> Floats:
        points = np.empty((len(uv), 3))
        for side in np.unique(sides):
            mask = sides == side
            points[mask] = self.space.lookup[str(side)].to_3d_many(uv[mask])
        return points

    def top_height(self, part_id: str, side: str, uv: Floats) -> Floats:
        """零件外表面離楦面多高。車線、鞋眼要放在這個高度上。"""
        part = self.shoe['parts'][part_id]
        thickness = THICKNESS[self.assign[part_id][0]['class']]
        peak, reach, raised = PADDING.get(part['code'], (0.0, 1.0, LIFT[part['layer']]))
        height = np.full(len(uv), raised + thickness)
        if peak:
            depth = shapely.distance(shapely.points(uv), self.outline[part_id][side])
            height += peak * np.sqrt(1 - (1 - np.minimum(depth / reach, 1)) ** 2)
        return height

    # ── 車線 ──

    def stitch_paths(self, part_id: str) -> list[tuple[Floats, Floats]]:
        """這個零件上每一道車線的路徑與那裡的法線。被上面的零件蓋住的、貼著楦底線的不車。"""
        part = self.shoe['parts'][part_id]
        rows = STITCH_ROWS.get(part['code'], ())
        above = [
            other
            for other, data in self.shoe['parts'].items()
            if data['layer'] > part['layer']
            or (data['layer'] == part['layer'] and other != part_id and data['code'] in PADDING)
        ]
        paths: list[tuple[Floats, Floats]] = []
        for side, polygon in self.regions[part_id].items():
            if not rows:
                break
            region = shapely.Polygon(polygon)
            feather = shapely.LineString(self.space.line_uv[(FEATHER[side], side)])
            hidden = shapely.union_all(
                [shapely.Polygon(self.regions[o][side]).buffer(0.3) for o in above if side in self.regions[o]]
            )
            for inset in rows:
                inner = region.buffer(-inset)
                for ring in rings(inner):
                    line = shapely.LineString(ring)
                    spots = np.arange(0.0, line.length, 0.25)
                    uv = np.array([line.interpolate(s).coords[0] for s in spots])
                    dots = shapely.points(uv)
                    keep = (
                        (shapely.distance(dots, self.outline[part_id][side]) < inset + 0.25)
                        & (shapely.distance(dots, feather) > 5.0)
                        & ~shapely.contains(hidden, dots)
                    )
                    for run in runs(keep):
                        if len(run) * 0.25 < STITCH_LENGTH * 2:
                            continue
                        height = self.top_height(part_id, side, uv[run])
                        paths.append(
                            (self.lift(side, uv[run], height + THREAD * 0.35), self.normal_at(side, uv[run]))
                        )
        return paths

    def stitches(self, part_id: str) -> Solid | None:
        part = self.shoe['parts'][part_id]
        tubes = [dash for path, normal in self.stitch_paths(part_id) for dash in dashes(path, normal)]
        if not tubes:
            return None
        points, triangles = merge(
            [tube(path, normal, THREAD, THREAD, 6, closed=True) for path, normal in tubes]
        )
        return Solid(
            name=f'stitch_{part_id}',
            kind='stitch',
            label='車線',
            points=points,
            triangles=triangles,
            material='thread',
            color='#f2f0e8' if self.assign[part_id][1] != '#eeeeea' else '#9aa1a8',
            layer=float(part['layer']) + 0.5,
            owner=part_id,
        )

    # ── 鞋眼與鞋帶 ──

    def eyelets(self) -> tuple[dict[str, Floats], dict[str, Floats], list[Solid]]:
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
            for fraction in EYELETS:
                at = np.array(line.interpolate(fraction, normalized=True).coords[0])
                toward = np.array(stay.interpolate(stay.project(shapely.Point(at))).coords[0]) - at
                uv.append(at + unit(toward) * EYELET_INSET)
            uv_array = np.array(uv)[::-1]  # 第 0 個在最前面
            height = self.top_height('part_eyestay', side, uv_array)
            centers[side] = self.lift(side, uv_array, height)
            normals[side] = self.normal_at(side, uv_array)
            for center, normal in zip(centers[side], normals[side], strict=True):
                around = circle(center + normal * 0.12, normal, EYELET_RADIUS + 0.55)
                rings_.append(tube(around, np.tile(normal, (len(around), 1)), 0.55, 0.32, 8, loop=True))
                holes.append(disc(center + normal * 0.06, normal, EYELET_RADIUS))
        ring_points, ring_triangles = merge(rings_)
        hole_points, hole_triangles = merge(holes)
        solids = [
            Solid(
                'eyelet_rings',
                'eyelet',
                '鞋帶孔',
                ring_points,
                ring_triangles,
                'tpu',
                '#3a3d42',
                6.0,
                owner='part_eyestay',
            ),
            Solid(
                'eyelet_holes',
                'eyelet',
                '鞋帶孔',
                hole_points,
                hole_triangles,
                'hole',
                '#0c0c0d',
                5.9,
                owner='part_eyestay',
            ),
        ]
        return centers, normals, solids

    def laces(self, centers: dict[str, Floats], normals: dict[str, Floats]) -> Solid:
        lateral, medial = centers['lateral'], centers['medial']
        segments = [(lateral[0], normals['lateral'][0], medial[0], normals['medial'][0], 0.0)]
        for k in range(len(lateral) - 1):
            segments.append((lateral[k], normals['lateral'][k], medial[k + 1], normals['medial'][k + 1], 0.0))
            segments.append((medial[k], normals['medial'][k], lateral[k + 1], normals['lateral'][k + 1], 1.7))
        pieces = []
        for start, n_start, end, n_end, over in segments:
            path, normal = self.over_the_instep(start, n_start, end, n_end, over)
            pieces.append(tube(path, normal, LACE_WIDTH / 2, LACE_THICK / 2, 10, closed=True, with_uv=True))
        points, triangles, uv = merge_uv(pieces)
        return Solid('laces', 'lace', '鞋帶', points, triangles, 'lace', '#f4f2ec', 7.0, uv=uv, code='AC-001')

    def over_the_instep(
        self, start: Floats, n_start: Floats, end: Floats, n_end: Floats, over: float
    ) -> tuple[Floats, Floats]:
        """從一個鞋眼跨過鞋舌到另一個鞋眼的路徑：直線上的每個點往外推到楦面，再墊到鞋舌上面。"""
        s = np.linspace(0, 1, 48)
        chord = start + (end - start) * s[:, None]
        outward = unit(n_start + n_end)
        a, b, c = (self.vertices[self.triangles[:, i]] for i in range(3))
        surface = chord.copy()
        for index, origin in enumerate(chord - outward * 40):
            distance = ray(origin, outward, a, b, c)
            if distance is not None:
                surface[index] = origin + outward * distance
        # 兩端本來就在鞋眼片的表面上，中間要墊到鞋舌的泡棉上面
        base = start + (end - start) * s[:, None]
        rise = (surface - base) @ outward
        rise = np.maximum(rise - rise[[0, -1]].mean() * (1 - np.sin(np.pi * s)), 0)
        pad = PADDING['TC-001'][0] + THICKNESS['knit'] - LIFT[4] - THICKNESS['synthetic-leather']
        height = rise + (pad + over) * np.sin(np.pi * s) ** 0.8 + LACE_THICK * 0.5
        height[[0, -1]] = -1.2  # 兩端鑽進鞋眼
        height[[1, -2]] = 0.1
        path = smooth(base + outward * height[:, None], 2)
        path[0], path[-1] = base[0] - outward * 1.2, base[-1] - outward * 1.2
        return path, np.tile(outward, (len(path), 1))

    # ── 鞋底 ──

    def sole(self) -> list[Solid]:
        count = 110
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
            inward *= np.sign(np.einsum('ij,ij->i', inward, np.array([130.0, 35.0]) - uv))[:, None]
            here = self.space.lookup[side].to_3d_many(uv)
            x = here[:, 0]
            # 側牆包上來的高度：後跟最高，足弓最低，鞋頭再高一點
            cup = 4.0 + 9.0 * np.clip((95 - x) / 95, 0, 1) ** 1.3 + 4.5 * np.clip((x - 215) / 65, 0, 1) ** 1.5
            up = uv + inward * cup[:, None]
            top_inner.append(self.lift(side, up, 2.7))
            top_outer.append(self.lift(side, up, 5.4))
            feather.append(here)
        rim_in, rim_out, edge = (
            smooth(np.vstack(ring), 2, loop=True) for ring in (top_inner, top_outer, feather)
        )
        flat = edge[:, :2]
        tangent = np.roll(flat, -1, axis=0) - np.roll(flat, 1, axis=0)
        outward = np.stack([tangent[:, 1], -tangent[:, 0]], axis=1)
        outward /= np.linalg.norm(outward, axis=1, keepdims=True)
        if np.einsum('ij,ij->i', outward, flat - flat.mean(axis=0)).sum() < 0:
            outward = -outward
        outward = smooth(outward, 3, loop=True)
        outward /= np.linalg.norm(outward, axis=1, keepdims=True)
        x = edge[:, 0]
        ground = edge[:, 2].min() - SOLE['forefoot']
        bottom = (
            ground
            + SOLE['rocker'] * np.clip((x - SOLE['rocker_from']) / (x.max() - SOLE['rocker_from']), 0, 1) ** 2
            + SOLE['bevel'] * np.clip((SOLE['bevel_from'] - x) / (SOLE['bevel_from'] - x.min()), 0, 1) ** 2
        )
        heel = np.clip((150 - x) / 150, 0, 1)
        reach = np.einsum('ij,ij->i', rim_out[:, :2] - flat, outward)
        bulge = np.maximum(reach + 1.6, 4.0 + 6.0 * heel)
        groove_at = 0.30 + 0.28 * heel  # 側牆上那道溝從前往後慢慢往下走
        mid_low = bottom + SOLE['outsole']
        span = rim_out[:, 2] - mid_low

        def ring(extend: Floats | float, z: Floats) -> Floats:
            return np.column_stack([flat + outward * np.asarray(extend).reshape(-1, 1), z])

        footbed = ring(-3.5, edge[:, 2] - 0.3)
        midsole_rings = [
            footbed,
            rim_in,
            rim_out,
            ring(bulge, rim_out[:, 2] - span * (groove_at - 0.10)),
            ring(bulge - 1.3, rim_out[:, 2] - span * groove_at),
            ring(bulge + 0.6, rim_out[:, 2] - span * (groove_at + 0.10)),
            ring(bulge + 0.4, mid_low + span * 0.12),
            ring(bulge - 0.8, mid_low),
        ]
        outsole_rings = [
            ring(bulge - 0.5, mid_low + 0.01),
            ring(bulge - 0.3, mid_low - SOLE['outsole'] * 0.5),
            ring(bulge - 1.6, bottom),
        ]
        insole_rings = [
            ring(-4.2, edge[:, 2] + 0.1),
            ring(-3.8, edge[:, 2] + 1.6),
            ring(-5.2, edge[:, 2] + 2.2),
        ]
        solids = []
        for name, kind, label, rings_, material, color, code in (
            ('insole', 'insole', '鞋墊', insole_rings, 'knit', '#3b4048', 'IN-001'),
            ('midsole', 'midsole', '中底主體', midsole_rings, 'eva-foam', '#f6f5f1', 'MD-001'),
            ('outsole', 'outsole', '大底主體', outsole_rings, 'rubber-compound', '#2a2c30', 'OS-001'),
        ):
            points, triangles = loft(rings_)
            uv = np.column_stack([points[:, 0], points[:, 2]])
            layer = {'insole': -0.5, 'midsole': -1.0, 'outsole': -2.0}[kind]
            if kind == 'insole':
                uv = points[:, :2].copy()
            solids.append(
                Solid(name, kind, label, points, triangles, material, color, layer, uv=uv, code=code)
            )
        return solids

    # ── 全部 ──

    def build(self) -> list[Solid]:
        solids = [self.part(part_id) for part_id in self.shoe['parts']]
        solids += [s for s in (self.stitches(part_id) for part_id in self.shoe['parts']) if s is not None]
        centers, normals, eyelets = self.eyelets()
        solids += eyelets
        solids.append(self.laces(centers, normals))
        solids += self.sole()
        return solids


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


def dashes(path: Floats, normal: Floats) -> list[tuple[Floats, Floats]]:
    """把一條線切成一針一針。每一針的兩頭往下沉一點，看起來像線穿進布裡。"""
    lengths = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))])
    pitch = STITCH_LENGTH + STITCH_GAP
    count = int(lengths[-1] // pitch)
    made = []
    for index in range(count):
        at = index * pitch + STITCH_GAP / 2 + np.linspace(0, STITCH_LENGTH, 4)
        points = np.stack([np.interp(at, lengths, path[:, k]) for k in range(3)], axis=1)
        normals = np.stack([np.interp(at, lengths, normal[:, k]) for k in range(3)], axis=1)
        points[[0, -1]] -= normals[[0, -1]] * THREAD * 0.9
        made.append((points, normals))
    return made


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


def loft(rings_: list[Floats]) -> tuple[Floats, Ints]:
    """幾圈點數相同的環，一圈接一圈連起來，頭尾各用一片蓋子封住。"""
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
        outline = shapely.Polygon(rings_[row][:, :2])
        lookup = {tuple(np.round(p, 6)): i for i, p in enumerate(rings_[row][:, :2])}
        for triangle in shapely.constrained_delaunay_triangles(outline).geoms:
            corners = [lookup.get(tuple(np.round(p, 6))) for p in triangle.exterior.coords[:3]]
            if None in corners:
                continue
            face = [row * count + int(c) for c in corners if c is not None]
            faces.append(np.array([face[::-1] if flip else face]))
    return points, np.vstack(faces)


def load_shoe(name: str) -> dict[str, Any]:
    return json.loads((HERE / name).read_text(encoding='utf-8'))
