"""把成品包的 3D 檔放進 Blender：指定材質、打光、擺相機、算圖、存檔。

只有這個模組載入 Blender。場景的單位是公尺、Z 朝上（3D 檔最上面的節點負責從公釐換過來），
所以每個零件自己的座標仍然是公釐，和成品包其他的檔對得上。
"""

import time
from pathlib import Path
from typing import Any

import bpy
import numpy as np
from mathutils import Matrix, Vector

from shoemaker_blender.looks import Look, look_for
from shoemaker_blender.pack import Pack, PackError
from shoemaker_blender.views import LENS, SENSOR, VIEWS, Floats, View, direction, frame, place

__all__ = ['bounds', 'cameras', 'dress', 'load', 'render', 'save', 'settings', 'stage', 'version']

SKY_COLOR, SKY_STRENGTH = (0.86, 0.87, 0.9, 1.0), 0.5
"""天空照在鞋子上的光。"""

BACKDROP = (0.78, 0.79, 0.81, 1.0)
"""相機直接看到的背景。和照明用的天空分開，背景要多亮不會改到鞋子上的光。"""
LIGHTS = (
    # 名稱、從鞋子指向光的方向（X 往鞋頭、Y 往左、Z 往上）、強度、光源的大小（度；越大影子越柔）
    ('key', (0.3, 0.0, 0.95), 2.6, 30.0),
    ('left', (0.1, 0.8, 0.6), 0.9, 50.0),
    ('right', (0.1, -0.8, 0.6), 0.9, 50.0),
)
"""光是左右對稱的，所以從外側看和從內側看一樣亮，不用每個鏡位各打一組。"""


def version() -> str:
    """Blender 的版本，寫進報告。"""
    return str(bpy.app.version_string)


def load(pack: Pack) -> list[Any]:
    """清空場景，讀進成品包的 3D 檔。回傳每一個零件的物件（有 ``source`` 的那些），照名稱排。"""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    try:
        bpy.ops.import_scene.gltf(filepath=str(pack.glb))
    except RuntimeError as error:  # Blender 的匯入功能讀不懂這個檔時丟的是這一種
        raise PackError('glb-unreadable', f'{pack.glb} 不是 Blender 讀得懂的 3D 檔：{error}') from error
    found = [each for each in bpy.data.objects if each.type == 'MESH' and 'source' in each]
    if not found:
        raise PackError('glb-empty', f'{pack.glb} 裡沒有認得出來的零件')
    return sorted(found, key=lambda each: each.name)


def dress(objects: list[Any], pack: Pack) -> tuple[list[dict[str, Any]], list[str]]:
    """照零件表的材料類別替每個零件套上質感。回傳每個零件用了什麼，以及要讓人知道的事。"""
    parts, notes = [], []
    for each in objects:
        source = str(each['source'])
        item = pack.items.get(source)
        if item is None:
            notes.append(f'{each.name}（{source}）不在零件表裡，用預設的質感')
        material_class = item.material_class if item else None
        family, look, known = look_for(material_class)
        if not known:
            notes.append(f'{each.name} 的材料類別 {material_class} 這支程式不認得，用預設的質感')
        for slot in each.material_slots:
            if slot.material is not None:
                _apply(slot.material, look)
        each['material_class'] = material_class or ''
        each['look'] = family
        parts.append(
            {
                'source': source,
                'object': each.name,
                # 名稱用零件表的：它分了內外側（反光片（外側）），3D 檔裡的沒有分
                'name': item.name if item else str(each.get('name', '')),
                'material_class': material_class,
                'look': family,
            }
        )
    return parts, notes


def _apply(material: Any, look: Look) -> None:
    nodes, links = material.node_tree.nodes, material.node_tree.links
    shader = next(node for node in nodes if node.bl_idname == 'ShaderNodeBsdfPrincipled')
    for socket, value in (
        ('Roughness', look.roughness),
        ('Sheen Weight', look.sheen),
        ('Coat Weight', look.coat),
        ('Coat Roughness', look.coat_roughness),
        ('Metallic', look.metallic),
        ('Subsurface Weight', look.subsurface),
        ('Subsurface Scale', 0.002),  # 公尺：光透進去大約兩公釐
    ):
        shader.inputs[socket].default_value = value
    if look.grain is None:
        return
    size, depth = look.grain
    # 用零件自己的座標（公釐）算雜訊：不需要紋理座標，換鏡位、拆開來，紋路都跟著零件
    where = nodes.new('ShaderNodeTexCoord')
    scaled = nodes.new('ShaderNodeMapping')
    scaled.inputs['Scale'].default_value = (1 / size, 1 / size, 1 / size)
    noise = nodes.new('ShaderNodeTexNoise')
    noise.inputs['Scale'].default_value = 1.0
    noise.inputs['Detail'].default_value = 2.0
    bump = nodes.new('ShaderNodeBump')
    bump.inputs['Strength'].default_value = 1.0
    bump.inputs['Distance'].default_value = depth / 1000  # 場景是公尺
    links.new(where.outputs['Object'], scaled.inputs['Vector'])
    links.new(scaled.outputs['Vector'], noise.inputs['Vector'])
    links.new(noise.outputs['Fac'], bump.inputs['Height'])
    links.new(bump.outputs['Normal'], shader.inputs['Normal'])


def bounds(objects: list[Any]) -> Floats:
    """每個零件外框的八個角在場景裡的位置（公尺）。相機照這些點取景。"""
    corners = [each.matrix_world @ Vector(corner) for each in objects for corner in each.bound_box]
    return np.array([tuple(corner) for corner in corners], dtype=np.float64)


def stage(points: Floats) -> None:
    """地板、光、天空。地板貼著鞋子的最低點。

    地板只接影子，本身畫成背景的顏色：從側面看不會有一條地平線，背景是乾淨的一片。
    """
    scene = bpy.context.scene
    low, reach = float(points[:, 2].min()), 50.0
    floor = bpy.data.meshes.new('floor')
    floor.from_pydata(
        [(-reach, -reach, low), (reach, -reach, low), (reach, reach, low), (-reach, reach, low)],
        [],
        [(0, 1, 2, 3)],
    )
    ground = bpy.data.objects.new('floor', floor)
    ground.is_shadow_catcher = True
    scene.collection.objects.link(ground)

    for name, toward, strength, angle in LIGHTS:
        data = bpy.data.lights.new(name, 'SUN')
        data.energy = strength
        data.angle = float(np.radians(angle))
        light = bpy.data.objects.new(f'light-{name}', data)
        light.matrix_world = _facing(np.array(toward), np.zeros(3), 'right')  # 太陽光只看方向
        scene.collection.objects.link(light)

    world = bpy.data.worlds.new('world')
    if world.node_tree is None:  # 舊一點的 Blender 要先打開才有節點
        world.use_nodes = True
    nodes, links = world.node_tree.nodes, world.node_tree.links
    sky = nodes.get('Background')
    sky.inputs['Color'].default_value = SKY_COLOR
    sky.inputs['Strength'].default_value = SKY_STRENGTH
    backdrop = nodes.new('ShaderNodeBackground')
    backdrop.inputs['Color'].default_value = BACKDROP
    backdrop.inputs['Strength'].default_value = 1.0
    seen = nodes.new('ShaderNodeLightPath')
    either = nodes.new('ShaderNodeMixShader')
    links.new(seen.outputs['Is Camera Ray'], either.inputs['Fac'])
    links.new(sky.outputs['Background'], either.inputs[1])
    links.new(backdrop.outputs['Background'], either.inputs[2])
    links.new(
        either.outputs['Shader'],
        next(node for node in nodes if node.bl_idname == 'ShaderNodeOutputWorld').inputs['Surface'],
    )
    scene.world = world


def _facing(toward: Floats, eye: Floats, foot: str) -> Any:
    """放在 ``eye``、背對 ``toward`` 看過去的物件要用的矩陣（相機與光都是朝自己的 -Z 看）。"""
    right, up, toward = frame(toward, foot)
    rows = [
        [*axis, position] for axis, position in zip(np.stack([right, up, toward], axis=1), eye, strict=True)
    ]
    return Matrix([[float(value) for value in row] for row in rows] + [[0.0, 0.0, 0.0, 1.0]])


def cameras(points: Floats, foot: str, aspect: float, views: tuple[View, ...] = VIEWS) -> dict[str, Any]:
    """每個鏡位一台相機，名稱是 ``view-鏡位``。存成 Blender 檔之後可以直接切換、重算。"""
    made = {}
    for view in views:
        data = bpy.data.cameras.new(f'view-{view.name}')
        data.lens, data.sensor_width, data.sensor_fit = LENS, SENSOR, 'HORIZONTAL'
        data.clip_start, data.clip_end = 0.01, 200.0
        camera = bpy.data.objects.new(f'view-{view.name}', data)
        toward = direction(view, foot)
        camera.matrix_world = _facing(toward, place(points, toward, foot, aspect=aspect), foot)
        bpy.context.scene.collection.objects.link(camera)
        made[view.name] = camera
    return made


def settings(size: tuple[int, int], samples: int) -> None:
    """算圖的設定。沒有顯示卡的機器只有 Cycles 算得出來（技術驗證一），所以固定用它、用處理器算。"""
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = samples
    scene.cycles.seed = 0
    try:  # 去雜訊不是每一種 Blender 都有編進去；沒有就不用，圖會粗一點
        scene.cycles.denoiser = 'OPENIMAGEDENOISE'
        scene.cycles.use_denoising = True
    except TypeError:
        scene.cycles.use_denoising = False
    scene.render.resolution_x, scene.render.resolution_y = size
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    # 白色的鞋面與中底很容易過曝，用保留亮部層次的色調
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.look = 'AgX - Medium High Contrast'


def render(camera: Any, target: Path) -> float:
    """從這台相機算一張圖，存到 ``target``。回傳花了幾秒。"""
    scene = bpy.context.scene
    scene.camera = camera
    scene.render.filepath = str(target)
    start = time.perf_counter()
    bpy.ops.render.render(write_still=True)
    return time.perf_counter() - start


def save(target: Path, camera: Any) -> None:
    """存成 Blender 檔。打開時用的是 ``camera`` 那個鏡位。"""
    bpy.context.scene.camera = camera
    bpy.context.preferences.filepaths.save_version = 0  # 不留 .blend1 備份檔
    bpy.ops.wm.save_as_mainfile(filepath=str(target), compress=True, check_existing=False)
