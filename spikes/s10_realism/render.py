"""用 Blender 把組好的鞋算成圖（Cycles，沒有畫面）。

每種材料類別一組參數（下面的 PBR 表）：粗糙度、絨毛光澤、清漆層、金屬度，加上照布面座標鋪的程序紋理。
布面座標就是楦面地圖上的公釐座標，所以網布的孔在圖上是真的 2.4 mm 一格，不會因為零件大小而變形。

執行：uv run --group blender --group spikes python -m spikes.s10_realism.render
"""

from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path
from typing import Any

import bpy  # type: ignore[import-not-found]
import numpy as np
from mathutils import Vector  # type: ignore[import-not-found]

from spikes.common.mesh import Floats
from spikes.s10_realism.assemble import Shoe3D, Solid, load_shoe

HERE = Path(__file__).parent
OUT = HERE / 'out'

# 材料類別 → 算圖的參數。pattern 是（紋理種類、一格幾公釐、凹凸的深淺、孔或溝有多暗）。
PBR: dict[str, dict[str, Any]] = {
    'mesh': {'roughness': 0.88, 'sheen': 0.35, 'pattern': ('holes', 2.4, 0.55, 0.45)},
    'knit': {'roughness': 0.95, 'sheen': 0.55, 'pattern': ('ribs', 1.6, 0.35, 0.75)},
    'synthetic-leather': {'roughness': 0.42, 'coat': 0.08, 'pattern': ('grain', 0.9, 0.10, 0.92)},
    'tpu-film': {'roughness': 0.16, 'coat': 0.6, 'coat_roughness': 0.08},
    'webbing': {'roughness': 0.8, 'sheen': 0.3, 'pattern': ('ribs', 0.9, 0.45, 0.7)},
    'polyester': {'roughness': 0.7, 'pattern': ('grain', 0.5, 0.08, 0.9)},
    'reflective': {'roughness': 0.26, 'metallic': 0.9},
    'eva-foam': {'roughness': 0.58, 'subsurface': 0.12, 'pattern': ('grain', 0.7, 0.045, 0.97)},
    'rubber-compound': {'roughness': 0.68, 'pattern': ('grain', 1.8, 0.12, 0.9)},
    'lace': {'roughness': 0.86, 'sheen': 0.4, 'pattern': ('braid', 1.5, 0.5, 0.78)},
    'thread': {'roughness': 0.62, 'sheen': 0.2},
    'tpu': {'roughness': 0.3, 'coat': 0.3},
    'hole': {'roughness': 1.0},
    'lining': {'roughness': 0.96, 'sheen': 0.4, 'pattern': ('ribs', 1.1, 0.2, 0.85)},
}
LINING = '#4a4f57'
LINED = {'UP-001', 'UP-003', 'UP-004', 'TC-001', 'TC-006'}  # 裡面看得到內裡的零件


def linear(color: str) -> tuple[float, float, float, float]:
    """#rrggbb 是螢幕上的顏色；算圖要的是線性的光量。"""
    channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    return (*[c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels], 1.0)


_materials: dict[tuple[str, str], Any] = {}


def material(kind: str, color: str) -> Any:
    key = (kind, color)
    if key in _materials:
        return _materials[key]
    preset = PBR[kind]
    made = bpy.data.materials.new(f'{kind}-{color}')
    if made.node_tree is None:
        made.use_nodes = True
    nodes, links = made.node_tree.nodes, made.node_tree.links
    shader = nodes.get('Principled BSDF')
    base = linear(color)
    shader.inputs['Base Color'].default_value = base
    shader.inputs['Roughness'].default_value = preset['roughness']
    for name, socket in (
        ('sheen', 'Sheen Weight'),
        ('coat', 'Coat Weight'),
        ('coat_roughness', 'Coat Roughness'),
        ('metallic', 'Metallic'),
        ('subsurface', 'Subsurface Weight'),
    ):
        if name in preset:
            shader.inputs[socket].default_value = preset[name]
    if 'subsurface' in preset:
        shader.inputs['Subsurface Scale'].default_value = 2.0
    if 'pattern' in preset:
        style, pitch, depth, dark = preset['pattern']
        coords = nodes.new('ShaderNodeTexCoord')
        mapping = nodes.new('ShaderNodeMapping')
        links.new(coords.outputs['UV'], mapping.inputs['Vector'])
        if style == 'holes':
            mapping.inputs['Rotation'].default_value = (0, 0, math.radians(45))
            mapping.inputs['Scale'].default_value = (1 / pitch, 1 / pitch, 1)
            cells = nodes.new('ShaderNodeTexVoronoi')
            cells.inputs['Scale'].default_value = 1.0
            cells.inputs['Randomness'].default_value = 0.0
            links.new(mapping.outputs['Vector'], cells.inputs['Vector'])
            height = ramp(nodes, links, cells.outputs['Distance'], 0.24, 0.40)
        elif style in ('ribs', 'braid'):
            if style == 'braid':
                mapping.inputs['Rotation'].default_value = (0, 0, math.radians(38))
            mapping.inputs['Scale'].default_value = (1 / pitch, 1 / pitch, 1)
            wave = nodes.new('ShaderNodeTexWave')
            wave.inputs['Scale'].default_value = 1.0 / (2 * math.pi) * 6.2832
            wave.inputs['Distortion'].default_value = 0.6 if style == 'ribs' else 0.0
            wave.inputs['Detail'].default_value = 1.0
            links.new(mapping.outputs['Vector'], wave.inputs['Vector'])
            height = wave.outputs['Fac']
            if style == 'braid':  # 兩個方向的斜紋疊起來
                other = nodes.new('ShaderNodeMapping')
                other.inputs['Rotation'].default_value = (0, 0, math.radians(-38))
                other.inputs['Scale'].default_value = (1 / pitch, 1 / pitch, 1)
                links.new(coords.outputs['UV'], other.inputs['Vector'])
                second = nodes.new('ShaderNodeTexWave')
                second.inputs['Scale'].default_value = 1.0
                links.new(other.outputs['Vector'], second.inputs['Vector'])
                both = nodes.new('ShaderNodeMath')
                both.operation = 'MULTIPLY'
                links.new(wave.outputs['Fac'], both.inputs[0])
                links.new(second.outputs['Fac'], both.inputs[1])
                height = both.outputs['Value']
        else:  # grain：細的不規則顆粒
            mapping.inputs['Scale'].default_value = (1 / pitch, 1 / pitch, 1)
            noise = nodes.new('ShaderNodeTexNoise')
            noise.inputs['Scale'].default_value = 1.0
            noise.inputs['Detail'].default_value = 3.0
            links.new(mapping.outputs['Vector'], noise.inputs['Vector'])
            height = noise.outputs['Fac']
        bump = nodes.new('ShaderNodeBump')
        bump.inputs['Strength'].default_value = 1.0
        bump.inputs['Distance'].default_value = depth
        links.new(height, bump.inputs['Height'])
        links.new(bump.outputs['Normal'], shader.inputs['Normal'])
        mix = nodes.new('ShaderNodeMix')
        mix.data_type = 'RGBA'
        mix.inputs[6].default_value = (base[0] * dark, base[1] * dark, base[2] * dark, 1.0)
        mix.inputs[7].default_value = base
        links.new(height, mix.inputs[0])
        links.new(mix.outputs[2], shader.inputs['Base Color'])
    _materials[key] = made
    return made


def ramp(nodes: Any, links: Any, value: Any, low: float, high: float) -> Any:
    node = nodes.new('ShaderNodeMapRange')
    node.interpolation_type = 'SMOOTHSTEP'
    node.inputs['From Min'].default_value = low
    node.inputs['From Max'].default_value = high
    links.new(value, node.inputs['Value'])
    return node.outputs['Result']


def add(solid: Solid, move: Floats) -> Any:
    mesh = bpy.data.meshes.new(solid.name)
    mesh.from_pydata((solid.points + move).tolist(), [], solid.triangles.tolist())
    smooth = np.ones(len(solid.triangles), dtype=bool)
    slots = [material(solid.material, solid.color)]
    index = np.zeros(len(solid.triangles), dtype=np.int32)
    if solid.faces is not None:
        smooth = solid.faces != 2
        if solid.code in LINED:
            slots.append(material('lining', LINING))
            index = (solid.faces == 1).astype(np.int32)
    for slot in slots:
        mesh.materials.append(slot)
    mesh.polygons.foreach_set('use_smooth', smooth)
    mesh.polygons.foreach_set('material_index', index)
    if solid.uv is not None:
        layer = mesh.uv_layers.new(name='cloth')
        layer.data.foreach_set('uv', solid.uv[solid.triangles.reshape(-1)].reshape(-1))
    mesh.update()
    made = bpy.data.objects.new(solid.name, mesh)
    bpy.context.scene.collection.objects.link(made)
    return made


def exploded(solids: list[Solid]) -> dict[str, Floats]:
    """拆開來看的時候每一件往哪裡移：照疊合的順序一層一層往外，鞋底往下。

    鞋舌、鞋眼片、鞋帶沿著同一個方向排成一串，看得出誰壓著誰；兩側的片往外，鞋頭與後跟的片各往前後。
    """
    by_name = {solid.name: solid for solid in solids}
    lift = np.array([0.0, 0.0, 0.3])
    instep = by_name['part_eyestay'].normal
    heel = by_name['part_counter'].normal
    along_instep = {'TC-001': 26.0, 'TC-005': 38.0, 'UP-009': 58.0}
    behind = {'UP-011': 38.0, 'AC-010': 50.0, 'TC-009': 66.0}
    moves: dict[str, Floats] = {}
    for solid in solids:
        if solid.kind == 'part':
            if solid.code in along_instep:
                moves[solid.name] = instep * along_instep[solid.code]
            elif solid.code in behind:
                moves[solid.name] = (heel + lift) * behind[solid.code]
            elif solid.layer == 1.0:
                moves[solid.name] = np.zeros(3)
            else:
                moves[solid.name] = (solid.normal + lift) * 36.0
    for solid in solids:
        if solid.kind in ('stitch', 'eyelet') and solid.owner:
            moves[solid.name] = moves[solid.owner]
        elif solid.kind == 'lace':
            moves[solid.name] = instep * 96.0
        elif solid.kind in ('insole', 'midsole', 'outsole'):
            moves[solid.name] = np.array(
                [0, 0, {'insole': -30.0, 'midsole': -60.0, 'outsole': -88.0}[solid.kind]]
            )
    return moves


def sun(name: str, toward: tuple[float, float, float], strength: float, angle: float) -> None:
    data = bpy.data.lights.new(name, 'SUN')
    data.energy = strength
    data.angle = math.radians(angle)
    made = bpy.data.objects.new(name, data)
    made.rotation_euler = Vector(toward).normalized().to_track_quat('Z', 'Y').to_euler()
    bpy.context.scene.collection.objects.link(made)


def stage(points: Floats, toward: tuple[float, float, float], size: tuple[int, int], samples: int) -> None:
    scene = bpy.context.scene
    low = points.min(axis=0)
    floor = bpy.data.meshes.new('floor')
    reach = 6000.0
    floor.from_pydata(
        [
            (-reach, -reach, low[2] - 0.3),
            (reach, -reach, low[2] - 0.3),
            (reach, reach, low[2] - 0.3),
            (-reach, reach, low[2] - 0.3),
        ],
        [],
        [(0, 1, 2, 3)],
    )
    paper = bpy.data.materials.new('paper')
    if paper.node_tree is None:
        paper.use_nodes = True
    paper.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value = (0.5, 0.51, 0.53, 1.0)
    paper.node_tree.nodes.get('Principled BSDF').inputs['Roughness'].default_value = 0.9
    floor.materials.append(paper)
    scene.collection.objects.link(bpy.data.objects.new('floor', floor))

    sun('key', (-0.35, -0.55, 0.78), 2.6, 28)
    sun('fill', (0.75, -0.25, 0.45), 0.55, 60)
    sun('rim', (-0.2, 0.85, 0.5), 1.0, 30)
    world = bpy.data.worlds.new('world')
    if world.node_tree is None:
        world.use_nodes = True
    background = world.node_tree.nodes.get('Background')
    background.inputs['Color'].default_value = (0.86, 0.87, 0.9, 1.0)
    background.inputs['Strength'].default_value = 0.42
    scene.world = world

    # 相機用數字擺：照要入鏡的點算出要退多遠
    direction = Vector(toward).normalized()
    data = bpy.data.cameras.new('camera')
    data.lens = 90
    data.clip_end = 20000
    camera = bpy.data.objects.new('camera', data)
    rotation = direction.to_track_quat('Z', 'Y')
    camera.rotation_euler = rotation.to_euler()
    right = np.array(rotation @ Vector((1, 0, 0)))
    up = np.array(rotation @ Vector((0, 1, 0)))
    ahead = np.array(direction)
    across, along = points @ right, points @ up
    center = (across.max() + across.min()) / 2 * right + (along.max() + along.min()) / 2 * up
    half_x = math.atan(18 / data.lens)
    half_y = math.atan(18 / data.lens * size[1] / size[0])
    back = (
        max(
            (across.max() - across.min()) / 2 / math.tan(half_x),
            (along.max() - along.min()) / 2 / math.tan(half_y),
        )
        * 1.12
    )
    camera.location = Vector((center + ahead * (float((points @ ahead).max()) + back)).tolist())
    scene.collection.objects.link(camera)
    scene.camera = camera

    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = samples
    try:
        scene.cycles.use_denoising = True
        scene.cycles.denoiser = 'OPENIMAGEDENOISE'
    except TypeError:
        scene.cycles.use_denoising = False
    scene.render.resolution_x, scene.render.resolution_y = size
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    try:  # 白色的鞋面與中底很容易過曝，用保留亮部層次的色調
        scene.view_settings.view_transform = 'AgX'
        scene.view_settings.look = 'AgX - Medium High Contrast'
    except TypeError:
        scene.view_settings.view_transform = 'Standard'


def picture(
    shoe_file: str,
    target: Path,
    *,
    toward: tuple[float, float, float],
    apart: bool = False,
    size: tuple[int, int] = (1500, 940),
    samples: int = 96,
) -> dict[str, Any]:
    started = time.perf_counter()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _materials.clear()
    solids = Shoe3D(load_shoe(shoe_file)).build()
    moves = exploded(solids) if apart else {}
    placed = []
    for solid in solids:
        move = moves.get(solid.name, np.zeros(3))
        add(solid, move)
        placed.append(solid.points + move)
    built = time.perf_counter() - started
    stage(np.vstack(placed), toward, size, samples)
    bpy.context.scene.render.filepath = str(target)
    bpy.ops.render.render(write_still=True)
    return {
        'file': target.name,
        'objects': len(solids),
        'triangles': int(sum(len(solid.triangles) for solid in solids)),
        'materials': len(_materials),
        'samples': samples,
        'size': list(size),
        'denoised': bool(bpy.context.scene.cycles.use_denoising),
        'build_seconds': round(built, 1),
        'seconds': round(time.perf_counter() - started, 1),
    }


PICTURES = {
    'hero': ('runner.shoe.json', 'render-hero.png', {'toward': (0.42, -0.84, 0.34)}),
    'apart': ('runner.shoe.json', 'render-exploded.png', {'toward': (0.42, -0.84, 0.34), 'apart': True}),
    'top': ('runner.shoe.json', 'render-top.png', {'toward': (0.30, -0.42, 0.86)}),
    'hero-b': ('runner-b.shoe.json', 'render-hero-b.png', {'toward': (0.42, -0.84, 0.34)}),
}


def main_all() -> dict[str, Any]:
    """四張正式的圖。PNG 放在 out/（不進版本庫），結果頁用的 JPEG 由 collect.py 轉。"""
    OUT.mkdir(exist_ok=True)
    results = {}
    for name, (shoe_file, file, options) in PICTURES.items():
        results[name] = picture(shoe_file, OUT / file, **options)
        print(name, json.dumps(results[name], ensure_ascii=False))
    (OUT / 'render.json').write_text(
        json.dumps(results, ensure_ascii=False, indent=2) + '\n', encoding='utf-8'
    )
    return results


def main() -> None:
    """不帶參數：四張正式的圖。帶名字與 --quick：只算指定的幾張，小張、取樣少，用來試。"""
    wanted = [name for name in sys.argv[1:] if name in PICTURES]
    if not wanted:
        main_all()
        return
    OUT.mkdir(exist_ok=True)
    quick: dict[str, Any] = {'size': (750, 470), 'samples': 24} if '--quick' in sys.argv else {}
    for name in wanted:
        shoe_file, file, options = PICTURES[name]
        print(
            name, json.dumps(picture(shoe_file, OUT / f'try-{file}', **options, **quick), ensure_ascii=False)
        )


if __name__ == '__main__':
    main()
