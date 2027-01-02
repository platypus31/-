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
from bpy_extras.object_utils import world_to_camera_view  # type: ignore[import-not-found]
from mathutils import Vector  # type: ignore[import-not-found]

from spikes.common.mesh import Floats
from spikes.s10_realism.assemble import (
    SYSTEMS,
    Shoe3D,
    Solid,
    dashes,
    load_shoe,
    merge,
    system_of,
    tube,
    weight,
    zigzag,
)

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
    'microfiber': {'roughness': 0.94, 'sheen': 0.85, 'pattern': ('grain', 0.28, 0.06, 0.86)},
    'leather': {'roughness': 0.46, 'coat': 0.12, 'pattern': ('grain', 1.5, 0.16, 0.9)},
    'nylon': {'roughness': 0.52, 'sheen': 0.25, 'pattern': ('ribs', 0.55, 0.12, 0.86)},
    'ink': {'roughness': 0.5},
    'stiffener': {'roughness': 0.5, 'pattern': ('grain', 0.8, 0.05, 0.93)},
    'strobel': {'roughness': 0.95, 'sheen': 0.3, 'pattern': ('grain', 0.6, 0.10, 0.88)},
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
    if solid.crisp:
        mesh.set_sharp_from_angle(angle=math.radians(40.0))
    if solid.uv is not None:
        layer = mesh.uv_layers.new(name='cloth')
        layer.data.foreach_set('uv', solid.uv[solid.triangles.reshape(-1)].reshape(-1))
    mesh.update()
    made = bpy.data.objects.new(solid.name, mesh)
    bpy.context.scene.collection.objects.link(made)
    return made


def exploded(solids: list[Solid]) -> dict[str, Floats]:
    """拆開來看的時候每一件往哪裡移：照疊合的順序一層一層往外，鞋底一層一層往下。

    鞋舌、鞋眼片、鞋帶沿著同一個方向排成一串，看得出誰壓著誰；兩側的片往外，鞋頭與後跟的片各往前後。
    夾在中間的硬件（後跟硬襯、鞋頭硬襯、中底布）只在這張圖上看得到。
    """
    by_name = {solid.name: solid for solid in solids}
    lift = np.array([0.0, 0.0, 0.42])
    instep = by_name['part_eyestay'].normal
    heel = by_name['part_counter'].normal
    toe = by_name['part_bumper'].normal
    along_instep = {'part_tongue': 26.0, 'part_label': 40.0, 'part_eyestay': 62.0}
    behind = {
        'heel_stiffener': 22.0,
        'part_counter': 46.0,
        'part_reflectl': 60.0,
        'part_reflectm': 60.0,
        'part_strip': 64.0,
        'part_tab': 84.0,
    }
    ahead = {'toe_puff': 20.0, 'part_bumper': 44.0}
    below = {
        'insole': -26.0,
        'strobel': -46.0,
        'midsole_upper': -80.0,
        'midsole_lower': -110.0,
        'shank': -134.0,
        'outsole': -150.0,
        'outsole_tread': -168.0,
        'outsole_wear': -168.0,
    }
    moves: dict[str, Floats] = {}
    for solid in solids:
        if solid.name in along_instep:
            moves[solid.name] = instep * along_instep[solid.name]
        elif solid.name in behind:
            moves[solid.name] = (heel + lift) * behind[solid.name]
        elif solid.name in ahead:
            moves[solid.name] = (toe + lift * 0.5) * ahead[solid.name]
        elif solid.name in below:
            moves[solid.name] = np.array([0.0, 0.0, below[solid.name]])
        elif solid.kind == 'part':
            far = 0.0 if solid.layer == 1.0 else 8.0 + 18.0 * (solid.layer - 1.0)
            moves[solid.name] = (solid.normal + lift) * far
    for solid in solids:
        if solid.owner:
            moves[solid.name] = moves[solid.owner]
        elif solid.kind == 'lace':
            moves[solid.name] = instep * 104.0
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
    flip: bool = False,
    colorway: str | None = None,
    size: tuple[int, int] = (1500, 940),
    samples: int = 96,
) -> dict[str, Any]:
    started = time.perf_counter()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _materials.clear()
    built_shoe = Shoe3D(load_shoe(shoe_file), colorway=colorway).build()
    solids = [solid for solid in built_shoe if apart or not solid.hidden]
    moves = exploded(solids) if apart else {}
    placed = []
    for solid in solids:
        move = moves.get(solid.name, np.zeros(3))
        if flip:  # 底朝上放在桌上：繞著前後的軸轉半圈
            solid.points = solid.points * np.array([1.0, -1.0, -1.0])
        add(solid, move)
        placed.append(solid.points + move)
    built = time.perf_counter() - started
    stage(np.vstack(placed), toward, size, samples)
    bpy.context.scene.render.filepath = str(target)
    bpy.ops.render.render(write_still=True)
    anchors = {}
    if apart:  # 每一件在圖上的位置（0 到 1，左下角是原點）：取最靠近這一件中心的那個點
        scene = bpy.context.scene
        bpy.context.view_layer.update()
        for solid, points in zip(solids, placed, strict=True):
            spot = points[np.argmin(np.linalg.norm(points - points.mean(axis=0), axis=1))]
            seen = world_to_camera_view(scene, scene.camera, Vector(spot.tolist()))
            anchors[solid.name] = [round(float(seen.x), 4), round(float(seen.y), 4)]
    return {
        'file': target.name,
        **({'anchors': anchors} if anchors else {}),
        'objects': len(solids),
        'triangles': int(sum(len(solid.triangles) for solid in solids)),
        'materials': len(_materials),
        'samples': samples,
        'size': list(size),
        'denoised': bool(bpy.context.scene.cycles.use_denoising),
        'build_seconds': round(built, 1),
        'seconds': round(time.perf_counter() - started, 1),
    }


PICTURES: dict[str, tuple[str, str, dict[str, Any]]] = {
    'hero': ('runner.shoe.json', 'render-hero.png', {'toward': (0.42, -0.84, 0.34)}),
    'apart': (
        'runner.shoe.json',
        'render-exploded.png',
        {'toward': (0.42, -0.84, 0.34), 'apart': True, 'size': (1500, 1300)},
    ),
    'top': ('runner.shoe.json', 'render-top.png', {'toward': (0.30, -0.42, 0.86)}),
    'bottom': ('runner.shoe.json', 'render-bottom.png', {'toward': (0.26, 0.40, 0.88), 'flip': True}),
    'medial': ('runner.shoe.json', 'render-medial.png', {'toward': (0.30, 0.90, 0.30)}),
    'hero-b': ('runner-b.shoe.json', 'render-hero-b.png', {'toward': (0.42, -0.84, 0.34)}),
    'hero-cw': (
        'runner.shoe.json',
        'render-hero-cw.png',
        {'toward': (0.42, -0.84, 0.34), 'colorway': 'cw_b'},
    ),
}


# ── 材料與車線的樣片板 ─────────────────────────────────────────────────────────

TILE, TILE_PITCH, TILE_HEIGHT = 46.0, 58.0, 3.0
TILE_ROW = 70.0  # 排與排之間比格與格之間寬：每一格底下要寫兩行字（名字、質感參數），不可以蓋到下一排
SWATCHES: list[dict[str, Any]] = [  # 一格一種基本材料：材料類別、圖上的名字、顏色
    {'class': 'mesh', 'name': '工程網布', 'color': '#eeeeea'},
    {'class': 'knit', 'name': '針織布', 'color': '#9aa1a8'},
    {'class': 'nylon', 'name': '尼龍平織布', 'color': '#4a5266'},
    {'class': 'microfiber', 'name': '超纖絨面', 'color': '#59617a'},
    {'class': 'synthetic-leather', 'name': '合成皮', 'color': '#23262b'},
    {'class': 'leather', 'name': '牛皮', 'color': '#ddd8cb'},
    {'class': 'tpu-film', 'name': 'TPU 膜（熱貼）', 'color': '#e4572e'},
    {'class': 'reflective', 'name': '反光膜', 'color': '#c9ced3'},
    {'class': 'webbing', 'name': '織帶', 'color': '#e4572e'},
    {'class': 'polyester', 'name': '織標布', 'color': '#23262b'},
    {'class': 'lining', 'name': '內裡布', 'color': '#4a4f57'},
    {'class': 'eva-foam', 'name': 'EVA 泡棉', 'color': '#f6f5f1'},
    {'class': 'rubber-compound', 'name': '橡膠', 'color': '#2a2c30'},
    {'class': 'tpu', 'name': 'TPU 射出', 'color': '#e4572e'},
    {'class': 'stiffener', 'name': '熱塑片（硬襯）', 'color': '#c9b48a'},
    # 車線的樣片：底下一片布，上面疊一片，沿著邊車。rows 是（離邊幾公釐、樣式）
    {
        'name': '單針',
        'base': ('mesh', '#eeeeea'),
        'over': ('synthetic-leather', '#23262b'),
        'rows': [(2.0, 'straight')],
        'thread': {'length': 2.6, 'gap': 0.8, 'radius': 0.28, 'color': '#f2f0e8'},
    },
    {
        'name': '雙針',
        'base': ('mesh', '#eeeeea'),
        'over': ('synthetic-leather', '#23262b'),
        'rows': [(2.0, 'straight'), (4.4, 'straight')],
        'thread': {'length': 2.6, 'gap': 0.8, 'radius': 0.28, 'color': '#f2f0e8'},
    },
    {
        'name': '人字車',
        'base': ('knit', '#9aa1a8'),
        'over': ('reflective', '#c9ced3'),
        'rows': [(2.6, 'zigzag')],
        'thread': {'length': 2.6, 'gap': 0.8, 'radius': 0.24, 'color': '#8a9097'},
    },
    {
        'name': '粗線長針距',
        'base': ('microfiber', '#59617a'),
        'over': ('leather', '#ddd8cb'),
        'rows': [(2.8, 'straight')],
        'thread': {'length': 4.2, 'gap': 1.2, 'radius': 0.45, 'color': '#6b5a48'},
    },
    {
        'name': '對比色線',
        'base': ('mesh', '#eeeeea'),
        'over': ('microfiber', '#59617a'),
        'rows': [(2.0, 'straight'), (4.4, 'straight')],
        'thread': {'length': 2.6, 'gap': 0.8, 'radius': 0.28, 'color': '#e4572e'},
    },
]


def _edge(t: Any) -> Any:
    """0 到 1 之間：中間是平的，靠近兩頭圓圓地降到 0。"""
    return 1.0 - (2.0 * np.asarray(t) - 1.0) ** 8


def _tile_height(x: Any, y: Any) -> Any:
    return TILE_HEIGHT * _edge(np.asarray(x) / TILE) * _edge(np.asarray(y) / TILE)


def _sheet(
    x0: float, x1: float, y0: float, y1: float, bump: float, count: int = 56
) -> tuple[Floats, Any, Floats]:
    """樣片上的一塊面：貼著樣片的表面，bump 不是 0 的話是疊在上面的一片（邊緣收到底下那一片上）。"""
    u = np.linspace(0.0, 1.0, count)
    x, y = np.meshgrid(x0 + u * (x1 - x0), y0 + u * (y1 - y0), indexing='ij')
    over = bump * np.minimum(1.0, 6.0 * _edge(u)[:, None] * _edge(u)[None, :]) if bump else 0.0
    points = np.stack([x, y, _tile_height(x, y) + over], axis=-1).reshape(-1, 3)
    index = np.arange(count * count).reshape(count, count)
    a, b, c, d = index[:-1, :-1], index[1:, :-1], index[1:, 1:], index[:-1, 1:]
    triangles = np.concatenate(
        [np.stack([a, b, c], -1).reshape(-1, 3), np.stack([a, c, d], -1).reshape(-1, 3)]
    )
    return points, triangles, points[:, :2].copy()


def _swatch(index: int, spec: dict[str, Any]) -> list[Solid]:
    kind, color = spec.get('base') or (spec['class'], spec['color'])
    points, triangles, uv = _sheet(0.0, TILE, 0.0, TILE, 0.0)
    made = [Solid(f'swatch{index}', 'part', spec['name'], points, triangles, kind, color, 1.0, uv=uv)]
    if 'over' not in spec:
        return made
    low, left, right, top = TILE * 0.42, 5.0, TILE - 5.0, TILE - 5.0
    points, triangles, uv = _sheet(left, right, low, top, 1.1)
    made.append(
        Solid(f'swatch{index}-over', 'part', spec['name'], points, triangles, *spec['over'], 2.0, uv=uv)
    )
    thread = spec['thread']
    tubes = []
    for inset, style in spec['rows']:
        x = np.linspace(left + 2.5, right - 2.5, 90)
        flat = np.stack([x, np.full_like(x, low + inset)], axis=1)
        if style == 'zigzag':
            flat = zigzag(flat, 1.4, 2.6)
        path = np.column_stack([flat, _tile_height(flat[:, 0], flat[:, 1]) + 1.1 + thread['radius'] * 0.55])
        normal = np.tile([0.0, 0.0, 1.0], (len(path), 1))
        if style == 'zigzag':
            tubes.append((path, normal))
        else:
            tubes += dashes(path, normal, thread['length'], thread['gap'], thread['radius'])
    points, triangles = merge(
        [tube(p, n, thread['radius'], thread['radius'], 6, closed=True) for p, n in tubes]
    )
    made.append(
        Solid(f'swatch{index}-thread', 'stitch', '車線', points, triangles, 'thread', thread['color'], 2.5)
    )
    return made


def swatches(target: Path, *, size: tuple[int, int] = (1500, 1260), samples: int = 96) -> dict[str, Any]:
    """一張板子：十五種基本材料各一格，加五格車線的樣片。名字由 sheet.py 寫上去。"""
    started = time.perf_counter()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _materials.clear()
    placed, fronts = [], {}
    for index, spec in enumerate(SWATCHES):
        origin = np.array([(index % 5) * TILE_PITCH, -(index // 5) * TILE_ROW, 0.0])
        for solid in _swatch(index, spec):
            add(solid, origin)
            placed.append(solid.points + origin)
        fronts[index] = origin + np.array([TILE / 2, -2.5, 0.0])
    frame = np.vstack([*placed, *[spot + np.array([0.0, -7.0, 0.0]) for spot in fronts.values()]])
    stage(frame, (0.0, -0.52, 0.86), size, samples)
    scene = bpy.context.scene
    scene.render.filepath = str(target)
    bpy.ops.render.render(write_still=True)
    bpy.context.view_layer.update()
    anchors = {}
    for index, spot in fronts.items():
        seen = world_to_camera_view(scene, scene.camera, Vector(spot.tolist()))
        anchors[str(index)] = [round(float(seen.x), 4), round(float(seen.y), 4)]
    return {
        'file': target.name,
        'tiles': [
            {'name': spec['name'], 'class': spec.get('class'), 'look': PBR.get(spec.get('class', ''))}
            for spec in SWATCHES
        ],
        'anchors': anchors,
        'materials': len(_materials),
        'samples': samples,
        'size': list(size),
        'seconds': round(time.perf_counter() - started, 1),
    }


def export(shoe_file: str = 'runner.shoe.json') -> dict[str, Any]:
    """把組好的鞋存成 Blender 檔與 glTF，讓人在 Blender 裡打開接著看、接著改。

    每一件是一個物件，照結構系統分到集合裡，名字是「代號 名稱」，材料類別與估計的重量寫在自訂屬性。
    時間軸的第 12 到 60 格是從組好到拆開的動畫。單位設成公釐。
    """
    started = time.perf_counter()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _materials.clear()
    solids = Shoe3D(load_shoe(shoe_file)).build()
    by_name = {solid.name: solid for solid in solids}
    moves = exploded(solids)
    scene = bpy.context.scene
    scene.unit_settings.system = 'METRIC'
    scene.unit_settings.scale_length = 0.001
    scene.unit_settings.length_unit = 'MILLIMETERS'
    scene.frame_start, scene.frame_end = 1, 72
    root = bpy.data.objects.new('鞋', None)
    scene.collection.objects.link(root)
    collections: dict[str, Any] = {}
    everywhere = []
    for solid in solids:
        made = add(solid, np.zeros(3))
        owner = by_name[solid.owner] if solid.owner else solid
        code = solid.code or owner.code or ''
        system = system_of(code) if code else 'upper'
        if system not in collections:
            collections[system] = bpy.data.collections.new(SYSTEMS[system])
            scene.collection.children.link(collections[system])
        scene.collection.objects.unlink(made)
        collections[system].objects.link(made)
        made.parent = root
        made.name = f'{code} {solid.label}（{solid.name}）'
        made['code'] = code
        made['material_class'] = solid.material
        made['estimated_grams'] = round(weight(solid), 2)
        made['hidden_when_assembled'] = solid.hidden
        move = moves.get(solid.name, np.zeros(3))
        for frame, place in ((1, np.zeros(3)), (12, np.zeros(3)), (60, move), (72, move)):
            made.location = Vector(place.tolist())
            made.keyframe_insert('location', frame=frame)
        everywhere += [solid.points, solid.points + move]
    stage(np.vstack(everywhere), (0.42, -0.84, 0.34), (1500, 1300), 96)
    scene.frame_set(1)
    OUT.mkdir(exist_ok=True)
    blend = OUT / 'runner.blend'
    bpy.ops.wm.save_as_mainfile(filepath=str(blend), compress=True)
    result: dict[str, Any] = {
        'blend': blend.name,
        'blend_bytes': blend.stat().st_size,
        'objects': len(solids),
        'collections': {SYSTEMS[name]: len(made.objects) for name, made in collections.items()},
    }
    glb = OUT / 'runner.glb'
    try:
        root.scale = (0.001, 0.001, 0.001)  # glTF 的單位是公尺
        bpy.ops.export_scene.gltf(filepath=str(glb), export_format='GLB', export_animations=False)
        result.update({'glb': glb.name, 'glb_bytes': glb.stat().st_size})
    except (AttributeError, RuntimeError) as problem:
        result['glb_problem'] = str(problem).strip().splitlines()[-1]
    result['seconds'] = round(time.perf_counter() - started, 1)
    return result


def main_all() -> dict[str, Any]:
    """正式的圖。PNG 放在 out/（不進版本庫），結果頁用的 JPEG 由 collect.py 轉。"""
    OUT.mkdir(exist_ok=True)
    results = {}
    for name, (shoe_file, file, options) in PICTURES.items():
        results[name] = picture(shoe_file, OUT / file, **options)
        print(name, json.dumps(results[name], ensure_ascii=False))
    results['materials'] = swatches(OUT / 'render-materials.png')
    print('materials', json.dumps(results['materials'], ensure_ascii=False))
    results['export'] = export()
    print('export', json.dumps(results['export'], ensure_ascii=False))
    (OUT / 'render.json').write_text(
        json.dumps(results, ensure_ascii=False, indent=2) + '\n', encoding='utf-8'
    )
    return results


def main() -> None:
    """不帶參數：四張正式的圖。帶名字與 --quick：只算指定的幾張，小張、取樣少，用來試。"""
    if 'export' in sys.argv[1:]:
        print('export', json.dumps(export(), ensure_ascii=False))
        return
    if 'materials' in sys.argv[1:]:
        quick = {'size': (750, 630), 'samples': 24} if '--quick' in sys.argv else {}
        OUT.mkdir(exist_ok=True)
        print(
            'materials', json.dumps(swatches(OUT / 'try-render-materials.png', **quick), ensure_ascii=False)
        )
        return
    wanted = [name for name in sys.argv[1:] if name in PICTURES]
    if not wanted:
        main_all()
        return
    OUT.mkdir(exist_ok=True)
    quick = '--quick' in sys.argv
    for name in wanted:
        shoe_file, file, options = PICTURES[name]
        if quick:
            wide, tall = options.get('size', (1500, 940))
            options = {**options, 'size': (wide // 2, tall // 2), 'samples': 24}
        print(name, json.dumps(picture(shoe_file, OUT / f'try-{file}', **options), ensure_ascii=False))


if __name__ == '__main__':
    main()
