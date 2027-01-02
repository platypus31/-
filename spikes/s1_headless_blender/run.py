"""驗證一：Blender 的 Python 模組在沒有視窗、沒有顯示卡的環境能不能用。

執行：uv run --group blender --group spikes python -m spikes.s1_headless_blender.run

做的事：載入示範鞋楦的網格 → 用 Blender 展開半面 → 把六個零件寫成 DXF 再讀回來 →
用 CPU 算一張小圖 → 匯出 glTF。每一步計時，結果寫到 results.json。
"""

from __future__ import annotations

import json
import os
import pickle
import platform
import struct
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import bpy
import ezdxf
import numpy as np
from mathutils import Vector

from spikes.common.charts import Chart, load
from spikes.common.design import LastSpace
from spikes.common.flatten import report
from spikes.common.mesh import Floats, Ints, polyline_length, signed_volume, triangle_areas
from spikes.common.parts import PartMesh, shoelace
from spikes.common.pattern_files import (
    CALIBRATION_MM,
    LAYERS,
    VERSIONS,
    Piece,
    part_pieces,
    read_dxf,
    write_dxf,
)

HERE = Path(__file__).parent
ROOT = HERE.parent.parent
LAST = ROOT / 'data' / 'lasts' / 'demo-a'
SHOE = ROOT / 'spikes' / 's2_last_charts' / 'example.shoe.json'
OUT = HERE / 'out'  # 不進版本控制的輸出（glTF）

TIME_LIMIT_S = 300.0
THICKNESS_MM = 1.5  # 算圖時讓零件浮在楦面上的厚度，只是為了看得見，不是真實的材料厚度
NOTE = 'DEMO LAST - NOT FOR SAMPLING / NET OUTLINES WITHOUT ALLOWANCES'
COLORS = [
    (0.86, 0.33, 0.25, 1.0),
    (0.24, 0.52, 0.78, 1.0),
    (0.95, 0.72, 0.22, 1.0),
    (0.36, 0.66, 0.42, 1.0),
    (0.58, 0.42, 0.74, 1.0),
    (0.30, 0.30, 0.34, 1.0),
]

timings: dict[str, float] = {}
operators: list[str] = []  # 用到的 Blender 操作。這裡面不能有依賴視窗或視角的


@contextmanager
def timed(name: str) -> Iterator[None]:
    started = time.perf_counter()
    try:
        yield
    finally:
        timings[name] = round(time.perf_counter() - started, 3)


def call(name: str, **options: Any) -> set[str]:
    """呼叫一個 Blender 操作，並記下用了哪一個。回傳值不是 FINISHED 就當成失敗。"""
    operators.append(name)
    group, action = name.split('.')
    result: set[str] = getattr(getattr(bpy.ops, group), action)(**options)
    if result != {'FINISHED'}:
        raise RuntimeError(f'{name} 沒有完成：{result}')
    return result


# ── 一、環境 ──────────────────────────────────────────────────────────────────


def step_environment() -> dict[str, Any]:
    return {
        'python': platform.python_version(),
        'blender': bpy.app.version_string,
        'ezdxf': ezdxf.__version__,
        'numpy': np.__version__,
        'platform': platform.platform(),
        'cpus': os.cpu_count(),
        'background': bool(bpy.app.background),
        'has_screen_area': bpy.context.area is not None,
        'display': os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY') or None,
        'pass': bool(bpy.app.background)
        and sys.version_info[:2] == (3, 13)
        and bpy.app.version[:2] == (5, 2)
        and bpy.context.area is None,
    }


# ── 二、載入網格 ──────────────────────────────────────────────────────────────


def make_object(name: str, points: Floats, triangles: Ints) -> Any:
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(points.tolist(), [], triangles.tolist())
    fixed = mesh.validate()
    if fixed:
        raise RuntimeError(f'{name}：Blender 認為這個網格有問題並修改了它')
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def mesh_points(mesh: Any) -> Floats:
    flat = np.zeros(len(mesh.vertices) * 3, dtype=np.float32)
    mesh.vertices.foreach_get('co', flat)
    return flat.reshape(-1, 3).astype(float)


def step_load(vertices: Floats, triangles: Ints) -> tuple[dict[str, Any], Any]:
    obj = make_object('last', vertices, triangles)
    mesh = obj.data
    area = float(sum(polygon.area for polygon in mesh.polygons))
    expected_area = float(triangle_areas(vertices, triangles).sum())
    # bmesh 要在 bpy 之後載入。放在檔案開頭會被排序工具排到 bpy 前面，所以在這裡才載入。
    import bmesh

    work = bmesh.new()
    work.from_mesh(mesh)
    closed = all(edge.is_manifold for edge in work.edges)
    volume = float(work.calc_volume())
    work.free()
    expected_volume = abs(float(signed_volume(vertices, triangles)))
    stored = float(np.abs(mesh_points(mesh) - vertices).max())
    result = {
        'vertices': len(mesh.vertices),
        'triangles': len(mesh.polygons),
        'closed': closed,
        'area_mm2': area,
        'area_relative_difference': abs(area - expected_area) / expected_area,
        'volume_mm3': volume,
        'volume_relative_difference': abs(volume - expected_volume) / expected_volume,
        # Blender 的網格用單精度浮點數存座標，所以讀回來和原本的數字差一點點
        'stored_position_error_mm': stored,
    }
    result['pass'] = (
        result['vertices'] == len(vertices)
        and result['triangles'] == len(triangles)
        and closed
        and result['area_relative_difference'] < 1e-5
        and result['volume_relative_difference'] < 1e-5
        and stored < 1e-3
    )
    return result, obj


# ── 三、用 Blender 展開 ───────────────────────────────────────────────────────


def loop_uv(mesh: Any) -> tuple[Floats, float]:
    """每個頂點的 UV。同一個頂點在不同面上的 UV 應該相同（半面沒有接縫），回傳最大的不一致。"""
    count = len(mesh.loops)
    owner = np.zeros(count, dtype=np.int32)
    mesh.loops.foreach_get('vertex_index', owner)
    flat = np.zeros(count * 2, dtype=np.float32)
    mesh.uv_layers.active.data.foreach_get('uv', flat)
    uv = flat.reshape(-1, 2).astype(float)
    per_vertex = np.zeros((len(mesh.vertices), 2))
    per_vertex[owner] = uv
    return per_vertex, float(np.abs(uv - per_vertex[owner]).max())


def step_unwrap(chart: Chart) -> dict[str, Any]:
    obj = make_object('half', chart.points, chart.triangles)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    methods = [item.identifier for item in bpy.ops.uv.unwrap.get_rna_type().properties['method'].enum_items]
    surface_area = float(triangle_areas(chart.points, chart.triangles).sum())
    ours = report(chart.points, chart.triangles, chart.uv).summary()
    result: dict[str, Any] = {
        'ours': {
            'method': '盡量剛性（spikes/common/flatten.py），存在鞋楦套件裡的楦面地圖',
            'edge_strain_rms': ours['edge_strain_rms'],
            'edge_strain_max': ours['edge_strain_max'],
            'flipped': int(ours['flipped']),
        },
        'blender': {},
    }
    for method in methods:
        started = time.perf_counter()
        call('object.mode_set', mode='EDIT')
        call('mesh.select_all', action='SELECT')
        call('uv.unwrap', method=method, margin=0.0)
        call('object.mode_set', mode='OBJECT')
        seconds = time.perf_counter() - started
        uv, mismatch = loop_uv(obj.data)
        # Blender 把結果縮放到 0 到 1 的方框裡，原本的尺寸不見了；這裡用總面積把它放大回公釐。
        flat_area = float(triangle_areas(uv, chart.triangles).sum())
        scale = float(np.sqrt(surface_area / abs(flat_area)))
        size = uv.max(axis=0) - uv.min(axis=0)
        if flat_area < 0:  # 整張是鏡像的
            uv = uv * np.array([-1.0, 1.0])
        quality = report(chart.points, chart.triangles, uv * scale).summary()
        result['blender'][method] = {
            'seconds': round(seconds, 3),
            'fits_unit_square': bool(np.isclose(size.max(), 1.0, atol=1e-5)),
            'scale_to_mm': scale,
            'mirrored': flat_area < 0,
            'uv_mismatch_at_shared_vertices': mismatch,
            'edge_strain_rms': quality['edge_strain_rms'],
            'edge_strain_max': quality['edge_strain_max'],
            'flipped': int(quality['flipped']),
        }
    bpy.data.objects.remove(obj)
    result['pass'] = len(methods) > 0 and all(
        item['flipped'] == 0
        and item['uv_mismatch_at_shared_vertices'] < 1e-6
        and item['edge_strain_rms'] < 0.1
        for item in result['blender'].values()
    )
    return result


# ── 四、DXF ───────────────────────────────────────────────────────────────────


def ring_length(points: Floats) -> float:
    return polyline_length(np.vstack([points, points[:1]]))


HASH_SEEDS = (1, 2, 3, 4, 5, 6)
WRITE_IN_A_NEW_PROCESS = """
import pickle, sys
from pathlib import Path
from spikes.common.pattern_files import VERSIONS, write_dxf
pieces = pickle.loads(Path(sys.argv[1]).read_bytes())
for version in VERSIONS:
    write_dxf(pieces, Path(sys.argv[2]) / f'{version}.dxf', version=version, note=sys.argv[3])
"""


def written_in_new_processes(pieces: list[Piece]) -> dict[str, list[bytes]]:
    """在幾個新的 Python 程序裡各寫一次，每個程序用不同的雜湊種子。回傳每種版本寫出來的內容。

    Python 每次啟動，集合裡字串的順序都可能不同。同一個程序裡寫兩次看不出這件事，
    所以要換程序、而且把種子固定成幾個不同的值，才知道寫出來的檔會不會跟著變。
    """
    written: dict[str, list[bytes]] = {version: [] for version in VERSIONS}
    with tempfile.TemporaryDirectory() as folder:
        saved = Path(folder) / 'pieces.pickle'
        saved.write_bytes(pickle.dumps(pieces))
        for seed in HASH_SEEDS:
            target = Path(folder) / f'seed-{seed}'
            target.mkdir()
            subprocess.run(
                [sys.executable, '-c', WRITE_IN_A_NEW_PROCESS, str(saved), str(target), NOTE],
                check=True,
                cwd=ROOT,
                env={**os.environ, 'PYTHONHASHSEED': str(seed)},
            )
            for version in VERSIONS:
                written[version].append((target / f'{version}.dxf').read_bytes())
    return written


def step_dxf(pieces: list[Piece]) -> dict[str, Any]:
    result: dict[str, Any] = {
        'pieces': {
            piece.block: {
                'points': len(piece.outline),
                'perimeter_mm': ring_length(piece.outline),
                'area_mm2': shoelace(piece.outline),
                'width_mm': float(piece.outline[:, 0].max()),
                'height_mm': float(piece.outline[:, 1].max()),
            }
            for piece in pieces
        },
        'files': {},
    }
    elsewhere = written_in_new_processes(pieces)
    for version in VERSIONS:
        path = HERE / f'patterns-{version.lower()}.dxf'
        write_dxf(pieces, path, version=version, note=NOTE)
        first = path.read_bytes()
        write_dxf(pieces, path, version=version, note=NOTE)
        back = read_dxf(path)
        worst_point = worst_length = worst_area = 0.0
        codes_survive = names_survive = names_decode = True
        for piece in pieces:
            block = back['blocks'][piece.block]
            worst_point = max(worst_point, float(np.abs(block['outline'] - piece.outline).max()))
            worst_length = max(worst_length, abs(ring_length(block['outline']) - ring_length(piece.outline)))
            worst_area = max(worst_area, abs(shoelace(block['outline']) - shoelace(piece.outline)))
            codes_survive = codes_survive and block['texts']['LABEL'] == piece.code
            names_survive = names_survive and block['texts']['LABEL_ZH'] == piece.name
            names_decode = names_decode and block['texts_decoded']['LABEL_ZH'] == piece.name
        square = back['calibration']
        sides = np.linalg.norm(np.roll(square, -1, axis=0) - square, axis=1)
        item = {
            'bytes': len(first),
            'same_bytes_when_written_twice': first == path.read_bytes(),
            'same_bytes_in_new_processes': all(other == first for other in elsewhere[version]),
            'hash_seeds_tried': list(HASH_SEEDS),
            'release': back['release'],
            'units_are_mm': back['units'] == ezdxf.units.MM if version != 'R12' else None,
            'says_metric': back['metric'],
            'text_encoding': back['encoding'],
            'layers': back['layers'],
            'structure_errors': back['audit_errors'],
            'blocks': len(back['blocks']),
            'all_closed': all(block['closed'] for block in back['blocks'].values())
            and back['calibration_closed'],
            'part_codes_survive': codes_survive,
            # 中文名稱：新版直接存文字；R12 只能存成 \\U+978B 這種代碼，版房的軟體認不認得要實測（驗證五）
            'chinese_stored_as_text': names_survive,
            'chinese_recoverable': names_decode,
            'max_point_difference_mm': worst_point,
            'max_perimeter_difference_mm': worst_length,
            'max_area_difference_mm2': worst_area,
            'calibration_sides_mm': [float(side) for side in sides],
        }
        item['pass'] = (
            item['same_bytes_when_written_twice']
            and item['same_bytes_in_new_processes']
            and item['structure_errors'] == 0
            and item['blocks'] == len(pieces)
            and item['layers'] == sorted(LAYERS)
            and item['all_closed']
            and codes_survive
            and names_decode
            and (version == 'R12' or (names_survive and item['units_are_mm'] and item['says_metric']))
            and worst_point < 1e-9
            and bool(np.all(np.abs(sides - CALIBRATION_MM) < 1e-9))
        )
        result['files'][version] = item
    result['pass'] = all(item['pass'] for item in result['files'].values())
    return result


# ── 五、算圖 ──────────────────────────────────────────────────────────────────


def material(name: str, color: tuple[float, float, float, float]) -> Any:
    made = bpy.data.materials.new(name)
    made.diffuse_color = color
    if made.node_tree is None:
        made.use_nodes = True
    shader = made.node_tree.nodes.get('Principled BSDF')
    if shader is not None:
        shader.inputs['Base Color'].default_value = color
        shader.inputs['Roughness'].default_value = 0.65
    return made


def outward(points: Floats, triangles: Ints, center: Floats) -> Ints:
    """讓三角形的法線朝外（背向鞋楦的中心），加厚的時候才會往外長。"""
    a, b, c = (points[triangles[:, i]] for i in range(3))
    normals = np.cross(b - a, c - a)
    facing = float(np.einsum('ij,ij->i', normals, (a + b + c) / 3 - center).sum())
    return triangles if facing >= 0 else triangles[:, ::-1]


def build_scene(
    last: Any, vertices: Floats, meshes: dict[str, PartMesh], layers: dict[str, int]
) -> dict[str, Any]:
    scene = bpy.context.scene
    last.data.materials.append(material('last', (0.82, 0.79, 0.72, 1.0)))
    last.data.shade_smooth()
    center = vertices.mean(axis=0)
    lowest = min(layers.values())
    thickened = {}
    for index, (part_id, mesh) in enumerate(sorted(meshes.items())):
        obj = make_object(part_id, mesh.points, outward(mesh.points, mesh.triangles, center))
        obj.data.materials.append(material(part_id, COLORS[index % len(COLORS)]))
        obj.data.shade_smooth()
        # 疊在上面的片先往外墊高，再加厚。這只是讓圖上分得出上下，真正的疊合是驗證六的事。
        lift = obj.modifiers.new('lift', 'DISPLACE')
        lift.direction = 'NORMAL'
        lift.mid_level = 0.0
        lift.strength = (layers[part_id] - lowest) * THICKNESS_MM
        modifier = obj.modifiers.new('thickness', 'SOLIDIFY')
        modifier.thickness = THICKNESS_MM
        modifier.offset = 1.0
        thickened[part_id] = len(obj.data.vertices)
    # 修改器在沒有視窗時照樣會算：加厚之後頂點數至少是原本的兩倍
    graph = bpy.context.evaluated_depsgraph_get()
    evaluated = {
        part_id: len(bpy.data.objects[part_id].evaluated_get(graph).data.vertices) for part_id in thickened
    }

    # 相機與燈都用數字擺，不用「對準選取的物件」這類依賴視角的操作。
    low, high = vertices.min(axis=0), vertices.max(axis=0)
    target = Vector(((low + high) / 2).tolist())
    toward = Vector((0.45, -0.80, 0.40)).normalized()  # 從外側、偏鞋頭、略高的地方看過來
    camera_data = bpy.data.cameras.new('camera')
    camera_data.type = 'ORTHO'
    camera_data.ortho_scale = float(np.linalg.norm(high - low)) * 1.02
    camera_data.clip_end = 5000
    camera = bpy.data.objects.new('camera', camera_data)
    camera.location = target + toward * 1500
    camera.rotation_euler = toward.to_track_quat('Z', 'Y').to_euler()
    scene.collection.objects.link(camera)
    scene.camera = camera

    sun_data = bpy.data.lights.new('sun', 'SUN')
    sun_data.energy = 2.2
    sun = bpy.data.objects.new('sun', sun_data)
    sun.rotation_euler = Vector((0.2, -0.5, 0.85)).normalized().to_track_quat('Z', 'Y').to_euler()
    scene.collection.objects.link(sun)

    world = bpy.data.worlds.new('world')
    if world.node_tree is None:
        world.use_nodes = True
    background = world.node_tree.nodes.get('Background')
    if background is not None:
        background.inputs['Color'].default_value = (0.93, 0.93, 0.93, 1.0)
        background.inputs['Strength'].default_value = 0.45
    scene.world = world
    return {
        'parts': len(thickened),
        'modifiers_evaluate': all(evaluated[part_id] >= 2 * count for part_id, count in thickened.items()),
    }


def image_statistics(path: Path) -> dict[str, Any]:
    image = bpy.data.images.load(str(path))
    width, height = image.size
    pixels = np.zeros(width * height * 4, dtype=np.float32)
    image.pixels.foreach_get(pixels)
    bpy.data.images.remove(image)
    colors = pixels.reshape(height, width, 4)[:, :, :3]
    corner = colors[0, 0]
    return {
        'width': width,
        'height': height,
        'not_background': float((np.abs(colors - corner).max(axis=2) > 0.05).mean()),
        'contrast': float(colors.std()),
    }


def step_render() -> dict[str, Any]:
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = 48
    scene.cycles.use_denoising = False
    scene.render.resolution_x = 900
    scene.render.resolution_y = 560
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.view_settings.view_transform = 'Standard'
    path = HERE / 'render.png'
    scene.render.filepath = str(path)
    started = time.perf_counter()
    call('render.render', write_still=True)
    seconds = time.perf_counter() - started
    result = {
        'engine': 'CYCLES',
        'device': 'CPU',
        'samples': 48,
        'seconds': round(seconds, 2),
        'bytes': path.stat().st_size,
        **image_statistics(path),
    }
    result['pass'] = result['not_background'] > 0.1 and result['contrast'] > 0.02
    return result


OTHER_ENGINE = """
import sys, bpy
scene = bpy.context.scene
scene.render.engine = sys.argv[1]
scene.render.resolution_x = scene.render.resolution_y = 64
scene.render.filepath = sys.argv[2]
camera = bpy.data.objects.new('camera', bpy.data.cameras.new('camera'))
scene.collection.objects.link(camera)
scene.camera = camera
print(bpy.ops.render.render(write_still=True))
"""


def step_other_engines() -> dict[str, Any]:
    """另外兩個算圖引擎靠顯示卡。沒有顯示卡時可能整個程式當掉，所以放在另一個行程裡試，只記錄結果。"""
    result: dict[str, Any] = {}
    with tempfile.TemporaryDirectory() as folder:
        for engine in ('BLENDER_EEVEE', 'BLENDER_WORKBENCH'):
            target = Path(folder) / f'{engine}.png'
            try:
                done = subprocess.run(
                    [sys.executable, '-c', OTHER_ENGINE, engine, str(target)],
                    capture_output=True,
                    text=True,
                    timeout=120,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                result[engine] = {'works': False, 'why': '超過 120 秒沒有結束'}
                continue
            works = done.returncode == 0 and target.is_file()
            lines = [line for line in (done.stderr + done.stdout).splitlines() if line.strip()]
            result[engine] = {'works': works, 'exit_code': done.returncode}
            if not works:
                result[engine]['last_output'] = lines[-3:]
    return result


# ── 六、glTF ──────────────────────────────────────────────────────────────────


def step_gltf() -> dict[str, Any]:
    OUT.mkdir(exist_ok=True)
    path = OUT / 'demo.glb'
    call('export_scene.gltf', filepath=str(path), export_format='GLB', export_apply=True)
    data = path.read_bytes()
    magic, version, length = struct.unpack('<4sII', data[:12])
    chunk_length, chunk_type = struct.unpack('<I4s', data[12:20])
    document = json.loads(data[20 : 20 + chunk_length])
    result = {
        'bytes': len(data),
        'magic': magic.decode('ascii'),
        'version': version,
        'length_matches': length == len(data),
        'first_chunk': chunk_type.decode('ascii').strip(),
        'meshes': len(document.get('meshes', [])),
        'materials': len(document.get('materials', [])),
        'generator': document.get('asset', {}).get('generator'),
    }
    result['pass'] = magic == b'glTF' and version == 2 and result['length_matches'] and result['meshes'] >= 7
    return result


# ── 主程式 ────────────────────────────────────────────────────────────────────

VIEW_DEPENDENT = ('view3d.', 'uv.project_from_view', 'screen.', 'wm.window')


def tidy(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: tidy(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [tidy(item) for item in value]
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (float, np.floating)):
        return float(f'{float(value):.4g}')
    if isinstance(value, np.integer):
        return int(value)
    return value


def main() -> None:
    started = time.perf_counter()
    results: dict[str, Any] = {}
    with timed('start_empty_scene'):
        call('wm.read_factory_settings', use_empty=True)
    results['environment'] = step_environment()
    with timed('read_last_package'):
        vertices, triangles, charts = load(LAST)
    with timed('load_mesh'):
        results['load_mesh'], last = step_load(vertices, triangles)
    with timed('unwrap'):
        results['unwrap'] = step_unwrap(charts.charts['lateral'])
    with timed('flatten_parts'):
        shoe = json.loads(SHOE.read_text(encoding='utf-8'))
        pieces, meshes = part_pieces(LastSpace(charts), shoe)
    with timed('dxf'):
        results['dxf'] = step_dxf(pieces)
    with timed('build_scene'):
        layers = {part_id: int(part['layer']) for part_id, part in shoe['parts'].items()}
        results['scene'] = build_scene(last, vertices, meshes, layers)
        results['scene']['pass'] = results['scene']['modifiers_evaluate']
    with timed('render'):
        results['render'] = step_render()
    with timed('gltf'):
        results['gltf'] = step_gltf()
    with timed('other_engines'):
        results['other_engines'] = step_other_engines()

    used = sorted(set(operators))
    results['operators'] = {
        'used': used,
        'pass': not any(name.startswith(VIEW_DEPENDENT) for name in used),
    }
    total = time.perf_counter() - started
    results['time'] = {
        'steps_s': timings,
        'total_s': round(total, 2),
        'limit_s': TIME_LIMIT_S,
        'pass': total <= TIME_LIMIT_S,
    }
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
