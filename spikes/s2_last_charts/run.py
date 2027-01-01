"""技術驗證二：楦面地圖與通用座標。

回答的問題：設計線能不能只存成「地圖上的座標」，需要 3D 時再查表換算？一支鞋楦上畫的線能不能搬到另一支？

執行：uv run --group spikes python -m spikes.s2_last_charts.run

結果印在畫面上，並寫到 results.json 與三張圖。結論見同一個資料夾的 README.md。
有任何一項沒過，以 1 結束。
"""

from __future__ import annotations

import copy
import gzip
import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.collections import LineCollection
from scipy.spatial import cKDTree

from shoemaker.geom.bezier import flatten as flatten_cubic
from shoemaker.geom.bezier import split as split_cubic
from spikes.common.charts import (
    CENTER_LINES,
    FEATHER,
    LANDMARK_T,
    SIDES,
    TEMPLATES,
    Chart,
    ChartLookup,
    LastCharts,
    build_charts,
    chart_kinks,
    chart_quality,
    line_in_chart,
    line_point,
    load,
    refine,
    with_template,
)
from spikes.common.demo_last import DEMO_LASTS, build
from spikes.common.design import LINE_SIDES, LastSpace, Shoe, angle_between, transfer, unit
from spikes.common.flatten import flatten, report
from spikes.common.mesh import Floats, cumulative_length, polyline_length, triangle_areas, unique_edges
from spikes.common.parts import loop_regions, part_mesh, region_area
from spikes.common.plot import project, shaded

HERE = Path(__file__).parent
ROOT = HERE.parent.parent
LASTS = ROOT / 'data' / 'lasts'

ROUND_TRIP_LIMIT = 0.1  # mm
CROSSING_LIMIT = 2.0  # 度
LANGUAGE_LIMIT = 0.01  # mm
FILE_DECIMALS = 3  # 設計檔的座標留到 0.001 mm


# ── 小工具 ────────────────────────────────────────────────────────────────────


def closest_on_triangles(point: Floats, corners: Floats) -> tuple[Floats, Floats]:
    """一個 3D 點到幾個三角形各自最近的位置：回傳（距離，重心座標）。"""
    a, b, c = corners[:, 0], corners[:, 1], corners[:, 2]
    ab, ac = b - a, c - a
    normal = np.cross(ab, ac)
    offset = point - a
    # 投影到三角形的平面，算重心座標；落在外面的改成到三條邊最近的位置
    d00, d01, d11 = (ab * ab).sum(1), (ab * ac).sum(1), (ac * ac).sum(1)
    d20, d21 = (offset * ab).sum(1), (offset * ac).sum(1)
    denominator = d00 * d11 - d01 * d01
    v = (d11 * d20 - d01 * d21) / denominator
    w = (d00 * d21 - d01 * d20) / denominator
    weights = np.stack([1 - v - w, v, w], axis=1)
    height = np.abs((offset * normal).sum(1)) / np.linalg.norm(normal, axis=1)
    distance = np.where((weights >= 0).all(axis=1), height, np.inf)
    for first, second in ((0, 1), (1, 2), (2, 0)):
        start, end = corners[:, first], corners[:, second]
        segment = end - start
        ratio = np.clip(((point - start) * segment).sum(1) / (segment * segment).sum(1), 0, 1)
        gap = np.linalg.norm(point - (start + ratio[:, None] * segment), axis=1)
        better = gap < distance
        candidate = np.zeros_like(weights)
        candidate[:, first] = 1 - ratio
        candidate[:, second] = ratio
        weights = np.where(better[:, None], candidate, weights)
        distance = np.where(better, gap, distance)
    return distance, weights


def hausdorff(first: Floats, second: Floats, step: float = 0.1) -> float:
    """兩條折線離多遠：兩邊各自密密地取點，找對方最近的點，取最大的距離。"""

    def dense(points: Floats) -> Floats:
        travelled = cumulative_length(points)
        count = max(2, int(np.ceil(travelled[-1] / step)) + 1)
        at = np.linspace(0, travelled[-1], count)
        return np.stack([np.interp(at, travelled, points[:, k]) for k in range(points.shape[1])], axis=1)

    a, b = dense(first), dense(second)
    return float(max(cKDTree(b).query(a)[0].max(), cKDTree(a).query(b)[0].max()))


def rounded(shoe: Shoe) -> Shoe:
    """存檔時會發生的事：座標留到小數三位。"""
    result = copy.deepcopy(shoe)
    for point in result['points'].values():
        if 'at' in point:
            point['at'] = [round(v, FILE_DECIMALS) for v in point['at']]
    for edge in result['edges'].values():
        for handle in ('h1', 'h2'):
            if handle in edge:
                edge[handle] = [round(v, FILE_DECIMALS) for v in edge[handle]]
    return result


def crossings(shoe: Shoe) -> list[dict[str, Any]]:
    """設計裡跨過中線的地方：一個在中線上的點，兩張地圖各有一條曲線接到它。"""
    found = []
    for point_id, point in shoe['points'].items():
        if 'at' in point or point['on'] not in CENTER_LINES:
            continue
        ends: dict[str, list[tuple[str, str]]] = {side: [] for side in SIDES}
        for edge_id, edge in shoe['edges'].items():
            if 'h1' not in edge:
                continue
            for end, handle in (('from', 'h1'), ('to', 'h2')):
                if edge[end] == point_id:
                    ends[edge['on']].append((edge_id, handle))
        if len(ends['lateral']) == 1 and len(ends['medial']) == 1:
            found.append(
                {
                    'point': point_id,
                    'line': point['on'],
                    't': point['t'],
                    'lateral': ends['lateral'][0],
                    'medial': ends['medial'][0],
                }
            )
    return found


def smooth_joints(shoe: Shoe) -> list[tuple[str, tuple[str, str], tuple[str, str]]]:
    """地圖上的點，剛好接兩條曲線，而且兩支控制桿成一直線：畫的人要的是圓滑的接點。"""
    found = []
    for point_id, point in shoe['points'].items():
        if 'at' not in point:
            continue
        ends = [
            (edge_id, handle)
            for edge_id, edge in shoe['edges'].items()
            if 'h1' in edge
            for end, handle in (('from', 'h1'), ('to', 'h2'))
            if edge[end] == point_id and any(edge[handle])
        ]
        if len(ends) == 2 and joint_angle(shoe, ends[0], ends[1]) < 0.05:
            found.append((point_id, ends[0], ends[1]))
    return found


def joint_angle(shoe: Shoe, first: tuple[str, str], second: tuple[str, str]) -> float:
    """兩支控制桿離「成一直線」差幾度。"""
    a = np.array(shoe['edges'][first[0]][first[1]], dtype=float)
    b = np.array(shoe['edges'][second[0]][second[1]], dtype=float)
    return angle_between(-a, b)


def curve_edges(shoe: Shoe) -> list[str]:
    return [edge_id for edge_id, edge in shoe['edges'].items() if 'h1' in edge]


# ── 實驗 ──────────────────────────────────────────────────────────────────────


def experiment_charts(charts: dict[str, LastCharts]) -> dict[str, Any]:
    """甲、地圖本身：變形多少、有沒有翻面、直線過去折幾度、離側面圖多遠。"""
    result: dict[str, Any] = {}
    for name, last in charts.items():
        for side, chart in last.charts.items():
            quality = chart_quality(chart)
            kinks = chart_kinks(chart)
            side_view = chart.points[:, [0, 2]]
            away = np.linalg.norm(chart.uv - side_view, axis=1)
            skew = {}
            for template in TEMPLATES:
                other = with_template(last, template).charts[side]
                flat = np.column_stack([chart.uv, np.zeros(len(chart.uv))])
                stretch = report(flat, chart.triangles, other.shared)
                ratio = stretch.stretch_max / stretch.stretch_min
                skew[template] = {
                    'mean': float((ratio * stretch.area).sum() / stretch.area.sum()),
                    'p95': float(np.percentile(ratio, 95)),
                    'flipped': int((triangle_areas(other.shared, other.triangles) <= 0).sum()),
                }
            result[f'{name}/{side}'] = {
                'shared_skew': skew,
                'vertices': len(chart.uv),
                'triangles': len(chart.triangles),
                'edge_strain_max': quality['edge_strain_max'],
                'edge_strain_rms': quality['edge_strain_rms'],
                'flipped': int(quality['flipped']),
                'shared_flipped': int((triangle_areas(chart.shared, chart.triangles) <= 0).sum()),
                'kink_median_deg': float(np.median(kinks)),
                'kink_p99_deg': float(np.percentile(kinks, 99)),
                'kink_max_deg': float(kinks.max()),
                'from_side_view_mean_mm': float(away.mean()),
                'from_side_view_max_mm': float(away.max()),
            }
    return result


def experiment_round_trip(
    charts: dict[str, LastCharts], spaces: dict[str, LastSpace], shoe: Shoe
) -> dict[str, Any]:
    """乙、地圖 → 3D → 只靠 3D 位置找回地圖。找的時候不知道原本在哪個三角形。"""
    random = np.random.default_rng(20270101)
    result: dict[str, Any] = {}
    for name, last in charts.items():
        for side, chart in last.charts.items():
            corners = chart.points[chart.triangles]
            tree = cKDTree(corners.mean(axis=1))
            look = spaces[name].lookup[side]
            area = triangle_areas(chart.points, chart.triangles)
            picked = random.choice(len(area), size=2000, p=area / area.sum())
            weights = random.dirichlet((1, 1, 1), size=2000)
            samples = np.einsum('ij,ijk->ik', weights, chart.uv[chart.triangles[picked]])
            if name == 'demo-a':  # 範例設計的線上的點也一起測
                on_lines = [
                    spaces[name].on_map(shoe, e) for e in curve_edges(shoe) if shoe['edges'][e]['on'] == side
                ]
                samples = np.vstack([samples, *on_lines])
            worst_map = worst_space = 0.0
            for uv in samples:
                point = look.to_3d(uv)
                near = tree.query(point, k=16)[1]
                distance, found = closest_on_triangles(point, corners[near])
                best = int(np.argmin(distance))
                back = found[best] @ chart.uv[chart.triangles[near[best]]]
                worst_map = max(worst_map, float(np.linalg.norm(back - uv)))
                worst_space = max(worst_space, float(distance[best]))
            result[f'{name}/{side}'] = {
                'points': len(samples),
                'max_map_mm': worst_map,
                'max_space_mm': worst_space,
            }
    result['limit_mm'] = ROUND_TRIP_LIMIT
    result['pass'] = all(v['max_map_mm'] <= ROUND_TRIP_LIMIT for v in result.values() if isinstance(v, dict))
    return result


def naive_leaving(space: LastSpace, line: str, t: float, arriving: Floats) -> Floats:
    """不查楦面、只看地圖：把兩張地圖當成沿著中線對摺的同一張紙。"""
    frames = {}
    for side in SIDES:
        boundary = space.line_uv[(line, side)]
        datum = space.data.lines[line]
        tangent = unit(
            line_point(datum, min(t + 1e-3, 1.0), boundary) - line_point(datum, max(t - 1e-3, 0.0), boundary)
        )
        inward = space._inward_on_map(line, t, side)
        frames[side] = (tangent, inward)
    along, outward = float(arriving @ frames['lateral'][0]), float(arriving @ -frames['lateral'][1])
    return along * frames['medial'][0] + outward * frames['medial'][1]


def measure_crossings(space: LastSpace, shoe: Shoe) -> list[dict[str, Any]]:
    rows = []
    for crossing in crossings(shoe):
        lateral_edge, lateral_handle = crossing['lateral']
        medial_edge, medial_handle = crossing['medial']
        arriving = -np.array(shoe['edges'][lateral_edge][lateral_handle], dtype=float)
        leaving = np.array(shoe['edges'][medial_edge][medial_handle], dtype=float)
        measured = space.crossing(crossing['line'], crossing['t'], 'lateral', arriving, leaving)
        naive = space.crossing(
            crossing['line'],
            crossing['t'],
            'lateral',
            arriving,
            naive_leaving(space, crossing['line'], crossing['t'], arriving),
        )
        rows.append(
            {
                'point': crossing['point'],
                'line': crossing['line'],
                't': crossing['t'],
                'turn_on_surface_deg': measured['turn_on_surface'],
                'turn_in_space_deg': measured['turn_in_space'],
                'surface_bend_deg': measured['surface_bend'],
                'naive_turn_on_surface_deg': naive['turn_on_surface'],
            }
        )
    return rows


def experiment_crossing(space: LastSpace, shoe: Shoe) -> dict[str, Any]:
    """丙、一條線跨過中線接到另一張地圖，在楦面上是不是順的。"""
    rows = measure_crossings(space, shoe)
    return {
        'crossings': rows,
        'limit_deg': CROSSING_LIMIT,
        'pass': all(row['turn_on_surface_deg'] <= CROSSING_LIMIT for row in rows),
        'pass_measured_in_space': all(row['turn_in_space_deg'] <= CROSSING_LIMIT for row in rows),
    }


def experiment_parts(space: LastSpace, shoe: Shoe) -> tuple[dict[str, Any], dict[str, Any]]:
    """丁、零件：邊界封不封閉、兩種算法的面積對不對得上、單獨攤平之後變形多少。"""
    result: dict[str, Any] = {}
    drawings: dict[str, Any] = {}
    for part_id, part in shoe['parts'].items():
        loop = part['boundary']
        pieces = []
        for segment in loop:
            points = space.in_space(shoe, segment['edge'])
            pieces.append(points if segment['dir'] == 1 else points[::-1])
        gap = max(
            float(np.linalg.norm(pieces[i][-1] - pieces[(i + 1) % len(pieces)][0]))
            for i in range(len(pieces))
        )
        regions = loop_regions(space, shoe, loop)
        clipped = sum(region_area(space.data.charts[side], polygon)[1] for side, polygon in regions.items())
        mesh = part_mesh(space, regions)
        meshed = float(triangle_areas(mesh.points, mesh.triangles).sum())
        outline = mesh.points[mesh.outline]
        far = int(np.argmax(np.linalg.norm(outline - outline[0], axis=1)))
        flat = flatten(mesh.points, mesh.triangles, (mesh.outline[0], mesh.outline[far]), 'arap')
        quality = report(mesh.points, mesh.triangles, flat).summary()
        ring = [*mesh.outline, mesh.outline[0]]
        result[part_id] = {
            'code': part['code'],
            'charts': sorted(regions),
            'closing_gap_mm': gap,
            'area_by_clipping_mm2': clipped,
            'area_by_mesh_mm2': meshed,
            'area_difference': abs(clipped - meshed) / meshed,
            'flat_edge_strain_max': quality['edge_strain_max'],
            'flat_edge_strain_rms': quality['edge_strain_rms'],
            'flat_area_ratio': quality['area_total_ratio'],
            'flat_flipped': int(quality['flipped']),
            'outline_on_last_mm': polyline_length(mesh.points[ring]),
            'outline_flat_mm': polyline_length(flat[ring]),
        }
        drawings[part_id] = {'flat': flat, 'triangles': mesh.triangles, 'ring': ring, 'mesh': mesh}
    result['pass'] = all(
        v['closing_gap_mm'] <= 1e-6 and v['area_difference'] <= 1e-3 and v['flat_flipped'] == 0
        for v in result.values()
        if isinstance(v, dict)
    )
    return result, drawings


def experiment_languages(space: LastSpace, shoe: Shoe) -> dict[str, Any]:
    """戊、TypeScript 與 Python 各自算同一條線。"""
    done = subprocess.run(
        [
            'npx',
            'tsx',
            'spikes/s2_last_charts/lift.ts',
            'data/lasts/demo-a',
            'spikes/s2_last_charts/example.shoe.json',
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    theirs = json.loads(done.stdout)
    worst_map = worst_space = 0.0
    same_counts = True
    for edge_id in shoe['edges']:
        on_map, in_space = space.on_map(shoe, edge_id), space.in_space(shoe, edge_id)
        other_map, other_space = np.array(theirs[edge_id]['map']), np.array(theirs[edge_id]['space'])
        if other_map.shape != on_map.shape:
            same_counts = False
            continue
        worst_map = max(worst_map, float(np.abs(other_map - on_map).max()))
        worst_space = max(worst_space, float(np.abs(other_space - in_space).max()))
    return {
        'edges': len(shoe['edges']),
        'same_point_counts': same_counts,
        'max_map_mm': worst_map,
        'max_space_mm': worst_space,
        'limit_mm': LANGUAGE_LIMIT,
        'pass': same_counts and max(worst_map, worst_space) <= LANGUAGE_LIMIT,
    }


def migrate_curve(curve: Floats, old: ChartLookup, new: Chart, pieces: int) -> Floats:
    """把舊地圖上的一條曲線換到新地圖（兩張地圖是同一片網格的兩種攤法）。先切成幾段再換。"""
    parts: list[Any] = [tuple((float(p[0]), float(p[1])) for p in curve)]
    while len(parts) < pieces:
        parts = [half for part in parts for half in split_cubic(part, 0.5)]
    polylines = []
    for part in parts:
        control = np.array(part)
        ends = []
        for end, inner in ((0, 1), (3, 2)):
            offset = control[inner] - control[end]
            triangle = old.triangle_toward(control[end], offset)
            weights = old.by_uv.barycentric(triangle, control[end])
            corners = old.chart.triangles[triangle]
            position = np.asarray(weights) @ new.uv[corners]
            ends.append((position, position + old.jacobian(new.uv, triangle) @ offset))
        moved = (ends[0][0], ends[0][1], ends[1][1], ends[1][0])
        polylines.append(np.array(flatten_cubic(tuple((float(p[0]), float(p[1])) for p in moved))))  # type: ignore[arg-type]
    return np.vstack([polylines[0], *[p[1:] for p in polylines[1:]]])


def experiment_algorithm_swap(shoe: Shoe, drawings: dict[str, Any]) -> dict[str, Any]:
    """己、換攤平的演算法。

    （一）生產用的攤平：輸入是零件的 3D 網格，設計檔不參與，所以換演算法不會動到設計檔。
    （二）連地圖都重算（同一支鞋楦出新版套件）：設計要轉過去，量轉過去之後線在楦面上移動了多少。
    """
    before = hashlib.sha256((HERE / 'example.shoe.json').read_bytes()).hexdigest()
    mesh = drawings['part_toecap']['mesh']
    outline = mesh.points[mesh.outline]
    far = int(np.argmax(np.linalg.norm(outline - outline[0], axis=1)))
    pins = (mesh.outline[0], mesh.outline[far])
    by_method = {
        method: report(mesh.points, mesh.triangles, flatten(mesh.points, mesh.triangles, pins, method))
        for method in ('arap', 'lscm')
    }
    after = hashlib.sha256((HERE / 'example.shoe.json').read_bytes()).hexdigest()

    mesh_a = build(DEMO_LASTS['demo-a'])
    old_space = LastSpace(build_charts(mesh_a, method='arap'))
    new_charts = build_charts(mesh_a, method='lscm')
    moved: dict[str, dict[str, float]] = {}
    for pieces in (1, 2, 4):
        worst: dict[str, float] = {}
        for edge_id in curve_edges(shoe):
            edge = shoe['edges'][edge_id]
            side = edge['on']
            old, new = old_space.lookup[side], new_charts.charts[side]
            original = old.to_3d_many(refine(old_space.on_map(shoe, edge_id)))
            on_new = migrate_curve(old_space.cubic(shoe, edge), old, new, pieces)
            new_look = ChartLookup(new)
            worst[edge_id] = hausdorff(original, new_look.to_3d_many(refine(on_new)))
        moved[str(pieces)] = {
            'max_mm': max(worst.values()),
            'median_mm': float(np.median(list(worst.values()))),
        }
    return {
        'design_file_unchanged': before == after,
        'toecap_flat_strain_rms': {
            method: quality.summary()['edge_strain_rms'] for method, quality in by_method.items()
        },
        'rechart_line_shift': moved,
        'pass': before == after,
    }


def experiment_transfer(spaces: dict[str, LastSpace], shoe: Shoe) -> tuple[dict[str, Any], Shoe]:
    """庚、把設計從鞋楦 A 搬到鞋楦 B，再搬回來。"""
    a, b = spaces['demo-a'], spaces['demo-b']
    result: dict[str, Any] = {}

    on_b = transfer(shoe, a, b)
    back = transfer(on_b, b, a)
    stored_b = rounded(on_b)
    stored_back = rounded(transfer(stored_b, b, a))
    for label, again in (('exact', back), ('through_files', stored_back)):
        points = [
            float(np.linalg.norm(np.array(again['points'][p]['at']) - np.array(point['at'])))
            for p, point in shoe['points'].items()
            if 'at' in point
        ]
        space_gap = [
            float(np.linalg.norm(a.in_3d(again['points'][p]) - a.in_3d(point)))
            for p, point in shoe['points'].items()
            if 'at' in point
        ]
        handles = [
            float(np.linalg.norm(np.array(again['edges'][e][h]) - np.array(shoe['edges'][e][h])))
            for e in curve_edges(shoe)
            for h in ('h1', 'h2')
        ]
        curves = [hausdorff(a.in_space(shoe, e), a.in_space(again, e)) for e in curve_edges(shoe)]
        result[f'round_trip_{label}'] = {
            'points_on_map_max_mm': max(points),
            'points_in_space_max_mm': max(space_gap),
            'handles_max_mm': max(handles),
            'curves_in_space_max_mm': max(curves),
        }

    datum = {p: point for p, point in shoe['points'].items() if 'at' not in point}
    result['datum_points'] = len(datum)
    result['datum_points_unchanged'] = all(on_b['points'][p] == point for p, point in datum.items())
    result['chart_points_inside'] = all(
        min(b.lookup[point['on']].by_uv.locate(np.array(point['at']))[1]) >= -1e-9
        for point in on_b['points'].values()
        if 'at' in point
    )

    joints = smooth_joints(shoe)
    naive = transfer(shoe, a, b, naive_handles=True)
    result['smooth_joints'] = {
        'count': len(joints),
        'kink_max_deg': max(joint_angle(on_b, first, second) for _, first, second in joints),
        'kink_max_deg_naive': max(joint_angle(naive, first, second) for _, first, second in joints),
    }

    before = measure_crossings(b, on_b)
    repaired = copy.deepcopy(on_b)
    for crossing in crossings(on_b):
        lateral_edge, lateral_handle = crossing['lateral']
        medial_edge, medial_handle = crossing['medial']
        arriving = -np.array(on_b['edges'][lateral_edge][lateral_handle], dtype=float)
        length = float(np.linalg.norm(on_b['edges'][medial_edge][medial_handle]))
        straight = (
            unit(b.crossing(crossing['line'], crossing['t'], 'lateral', arriving)['direction']) * length
        )
        repaired['edges'][medial_edge][medial_handle] = [float(v) for v in straight]
    after = measure_crossings(b, repaired)
    result['crossings_after_transfer_deg'] = {row['point']: row['turn_on_surface_deg'] for row in before}
    result['crossings_after_repair_deg'] = {row['point']: row['turn_on_surface_deg'] for row in after}

    # 照控制點搬過去的曲線，和「曲線上每個點各自搬過去」差多少
    deviation, deviation_naive = {}, {}
    for edge_id in curve_edges(shoe):
        side = shoe['edges'][edge_id]['on']
        there = b.lookup[side].from_shared_many(
            a.lookup[side].to_shared_many(refine(a.on_map(shoe, edge_id)))
        )
        image = b.lookup[side].to_3d_many(there)
        deviation[edge_id] = hausdorff(image, b.in_space(on_b, edge_id))
        deviation_naive[edge_id] = hausdorff(image, b.in_space(naive, edge_id))
    result['curve_vs_pointwise_mm'] = {
        'max': max(deviation.values()),
        'median': float(np.median(list(deviation.values()))),
        'worst_edge': max(deviation, key=lambda e: deviation[e]),
        'max_naive': max(deviation_naive.values()),
    }
    result['pass'] = (
        result['round_trip_through_files']['points_in_space_max_mm'] <= ROUND_TRIP_LIMIT
        and result['datum_points_unchanged']
        and result['chart_points_inside']
        and result['smooth_joints']['kink_max_deg'] <= 0.01
        and max(result['crossings_after_repair_deg'].values()) <= CROSSING_LIMIT
    )
    return result, repaired


def experiment_parameter() -> dict[str, Any]:
    """辛、基準線上的比例 t 要不要用基準點對齊。

    不對齊（只照弧長）的話，A 的基準點搬到 B 上，會離 B 自己的基準點多遠？
    """
    meshes = {name: build(shape) for name, shape in DEMO_LASTS.items()}
    plain = {name: build_charts(mesh, landmarks=False) for name, mesh in meshes.items()}
    result = {}
    for line, anchors in LANDMARK_T.items():
        for landmark, _ in anchors:
            at = {}
            for name, charts in plain.items():
                datum = charts.lines[line]
                at[name] = float(
                    datum.t[np.flatnonzero(datum.vertices == meshes[name].landmarks[landmark])[0]]
                )
            length = polyline_length(plain['demo-b'].lines[line].points)
            result[landmark] = {
                't_on_a': at['demo-a'],
                't_on_b': at['demo-b'],
                'miss_on_b_mm': abs(at['demo-a'] - at['demo-b']) * length,
            }
    return result


def package_sizes() -> dict[str, Any]:
    result = {}
    for name in DEMO_LASTS:
        for path in sorted((LASTS / name).iterdir()):
            raw = path.read_bytes()
            result[f'{name}/{path.name}'] = {
                'bytes': len(raw),
                'gzip_bytes': len(gzip.compress(raw, mtime=0)),
            }
    return result


# ── 圖 ────────────────────────────────────────────────────────────────────────


def draw_charts(charts: dict[str, LastCharts], spaces: dict[str, LastSpace]) -> None:
    figure, axes = plt.subplots(2, 2, figsize=(18, 9))
    for row, (name, last) in enumerate(charts.items()):
        for column, side in enumerate(SIDES):
            chart, axis = last.charts[side], axes[row, column]
            edges = unique_edges(chart.triangles)
            axis.add_collection(
                LineCollection(
                    np.stack([chart.uv[edges[:, 0]], chart.uv[edges[:, 1]]], axis=1),
                    colors='0.88',
                    linewidths=0.2,
                )
            )
            look = spaces[name].lookup[side]
            low, high = chart.shared.min(axis=0), chart.shared.max(axis=0)
            grid = [('#3b6fb6', 0, u) for u in np.arange(0.05, high[0], 0.05)]
            grid += [('#c0504d', 1, v) for v in np.arange(np.ceil(low[1] / 0.025) * 0.025, high[1], 0.025)]
            for color, axis_index, level in grid:
                other = 1 - axis_index
                points = []
                for value in np.linspace(low[other], high[other], 240):
                    shared = np.empty(2)
                    shared[axis_index], shared[other] = level, value
                    try:
                        triangle, weights = look.by_shared.locate(shared)
                    except ValueError:
                        continue
                    if min(weights) >= -1e-9:
                        points.append(np.asarray(weights) @ chart.uv[chart.triangles[triangle]])
                if len(points) > 1:
                    line = np.array(points)
                    axis.plot(line[:, 0], line[:, 1], color=color, linewidth=0.7)
            for line, color in (
                (FEATHER[side], 'black'),
                ('front-center', '#2e8b57'),
                ('back-center', '#7d5ba6'),
            ):
                points = line_in_chart(chart, last.lines[line], chart.uv)
                axis.plot(points[:, 0], points[:, 1], color=color, linewidth=1.6)
            axis.set_aspect('equal')
            axis.autoscale()
            axis.grid(True, linewidth=0.3)
            axis.set_title(
                f'{name} / {side}: chart (mm) with shared-coordinate grid (u every 0.05, v every 0.025)'
            )
    figure.tight_layout()
    figure.savefig(HERE / 'charts.png', dpi=70)
    plt.close(figure)


def draw_transfer(lasts: dict[str, Any], spaces: dict[str, LastSpace], designs: dict[str, Shoe]) -> None:
    figure, axes = plt.subplots(2, 3, figsize=(21, 9))
    for row, name in enumerate(designs):
        vertices, triangles = lasts[name]
        space, shoe = spaces[name], designs[name]
        for column, (view, sides) in enumerate(
            (('lateral', ('lateral',)), ('medial', ('medial',)), ('top', SIDES))
        ):
            axis = axes[row, column]
            shaded(axis, vertices, triangles, view)
            for edge_id, edge in shoe['edges'].items():
                on = (edge['on'],) if edge['on'] in SIDES else LINE_SIDES[edge['on']]
                if not set(on) & set(sides):
                    continue
                points = project(space.in_space(shoe, edge_id), view)
                axis.plot(points[:, 0], points[:, 1], color='#c8402a', linewidth=1.3)
            axis.set_aspect('equal')
            axis.axis('off')
            axis.set_title(f'{name}: {view} view')
    figure.tight_layout()
    figure.savefig(HERE / 'transfer.png', dpi=70)
    plt.close(figure)


def draw_parts(drawings: dict[str, Any]) -> None:
    figure, axes = plt.subplots(2, 3, figsize=(18, 10))
    for axis, (part_id, drawing) in zip(axes.ravel(), drawings.items(), strict=True):
        flat, triangles = drawing['flat'], drawing['triangles']
        edges = unique_edges(triangles)
        axis.add_collection(
            LineCollection(
                np.stack([flat[edges[:, 0]], flat[edges[:, 1]]], axis=1), colors='0.8', linewidths=0.25
            )
        )
        ring = flat[drawing['ring']]
        axis.plot(ring[:, 0], ring[:, 1], color='black', linewidth=1.4)
        axis.set_aspect('equal')
        axis.autoscale()
        axis.grid(True, linewidth=0.3)
        axis.set_title(f'{part_id}: flattened on its own (mm)')
    figure.tight_layout()
    figure.savefig(HERE / 'parts.png', dpi=70)
    plt.close(figure)


# ── 主程式 ────────────────────────────────────────────────────────────────────


def tidy(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: tidy(v) for key, v in value.items()}
    if isinstance(value, list):
        return [tidy(v) for v in value]
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (float, np.floating)):
        return float(f'{float(value):.4g}')
    if isinstance(value, np.integer):
        return int(value)
    return value


def main() -> None:
    shoe = json.loads((HERE / 'example.shoe.json').read_text(encoding='utf-8'))
    lasts, charts = {}, {}
    for name in DEMO_LASTS:
        vertices, triangles, loaded = load(LASTS / name)
        lasts[name] = (vertices, triangles)
        charts[name] = loaded
    spaces = {name: LastSpace(loaded) for name, loaded in charts.items()}

    results: dict[str, Any] = {}
    results['charts'] = experiment_charts(charts)
    results['round_trip'] = experiment_round_trip(charts, spaces, shoe)
    results['crossing'] = experiment_crossing(spaces['demo-a'], shoe)
    results['parts'], drawings = experiment_parts(spaces['demo-a'], shoe)
    results['languages'] = experiment_languages(spaces['demo-a'], shoe)
    results['algorithm_swap'] = experiment_algorithm_swap(shoe, drawings)
    results['transfer'], on_b = experiment_transfer(spaces, shoe)
    square = {name: LastSpace(with_template(loaded, 'square')) for name, loaded in charts.items()}
    results['transfer_with_square_template'], _ = experiment_transfer(square, shoe)
    del results['transfer_with_square_template']['pass']  # 只是對照，不算進結果
    results['parameter'] = experiment_parameter()
    results['package_sizes'] = package_sizes()

    draw_charts(charts, spaces)
    draw_transfer(lasts, spaces, {'demo-a': shoe, 'demo-b': on_b})
    draw_parts(drawings)

    results = tidy(results)
    (HERE / 'results.json').write_text(
        json.dumps(results, ensure_ascii=False, indent=2) + '\n', encoding='utf-8'
    )
    print(json.dumps(results, ensure_ascii=False, indent=1))
    verdicts = {
        name: block['pass'] for name, block in results.items() if isinstance(block, dict) and 'pass' in block
    }
    print('\n各項結果：' + '、'.join(f'{name} {"過" if ok else "沒過"}' for name, ok in verdicts.items()))
    if not all(verdicts.values()):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
