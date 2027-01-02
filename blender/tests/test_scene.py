"""要 Blender 才試得到的部分：3D 檔讀得進來、材質套上了、相機拍得到、算得出圖、存的檔打得開。

平常的環境沒有裝 Blender 的模組，這個檔整個跳過。``npm run check -- blender``（CI 有一個工作跑它）
先確認模組載入得了再跑測試，所以在那裡不會默默跳過。
"""

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest

bpy = pytest.importorskip('bpy')

from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

from shoemaker_blender import scene
from shoemaker_blender.cli import main
from shoemaker_blender.looks import FAMILIES, look_for
from shoemaker_blender.pack import Pack, PackError, read_pack
from shoemaker_blender.scene import BACKDROP, LIGHTS
from shoemaker_blender.views import LENS, MARGIN, VIEWS

from .conftest import ROOT, FakePack


@pytest.fixture
def loaded(example_pack: Path) -> tuple[Pack, list[Any]]:
    pack = read_pack(example_pack)
    return pack, scene.load(pack)


def _shader(material: Any) -> Any:
    return next(node for node in material.node_tree.nodes if node.bl_idname == 'ShaderNodeBsdfPrincipled')


def test_every_body_in_the_pack_arrives(loaded: tuple[Pack, list[Any]]) -> None:
    pack, objects = loaded
    bodies = {source for source, item in pack.items.items() if item.kind in ('part', 'inner', 'sole')}
    assert {each['source'] for each in objects} == bodies
    assert len(objects) == 27
    assert [each.name for each in objects] == sorted(each.name for each in objects)
    for each in objects:
        # 中文名稱跟著進來（零件表的名稱多了內外側，所以是「開頭相同」）
        assert pack.items[each['source']].name.startswith(each['name'])
        assert len(each.data.polygons) > 0
    # 場景是公尺、Z 朝上：鞋長大約 0.3，鞋頭在 +X
    points = scene.bounds(objects)
    size = points.max(axis=0) - points.min(axis=0)
    assert 0.25 < size[0] < 0.35
    assert 0.08 < size[1] < 0.14
    assert 0.1 < size[2] < 0.16
    assert len(points) == 8 * len(objects)


def test_loading_again_starts_clean(loaded: tuple[Pack, list[Any]]) -> None:
    pack, _ = loaded
    again = scene.load(pack)
    assert len(again) == 27
    assert len([each for each in bpy.data.objects if each.type == 'MESH']) == 27


def test_a_file_that_is_not_a_shoe_is_a_pack_problem(fake_pack: FakePack, tmp_path: Path) -> None:
    """3D 檔讀得進來但裡面沒有零件（這裡用一個空的場景）：說成品包有問題，不是算出一張空的圖。"""
    empty = tmp_path / 'empty.glb'
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.export_scene.gltf(filepath=str(empty))
    pack = read_pack(fake_pack(glb=empty.read_bytes()))
    with pytest.raises(PackError) as caught:
        scene.load(pack)
    assert caught.value.code == 'glb-empty'


def test_a_file_blender_cannot_read_is_a_pack_problem(fake_pack: FakePack, tmp_path: Path) -> None:
    """指紋對、但內容不是 3D 檔（例如成品包是別的程式做的）：說成品包有問題，不是丟出 Blender 的錯誤。"""
    folder = fake_pack(glb=b'glTF' + b'\0' * 64)
    with pytest.raises(PackError) as caught:
        scene.load(read_pack(folder))
    assert caught.value.code == 'glb-unreadable'
    out = tmp_path / 'out'
    assert main([str(folder), '--out', str(out)]) == 1
    assert not out.exists()


def test_each_part_gets_the_look_of_its_material(loaded: tuple[Pack, list[Any]]) -> None:
    pack, objects = loaded
    colors = {
        each.name: tuple(_shader(each.active_material).inputs['Base Color'].default_value) for each in objects
    }
    parts, notes = scene.dress(objects, pack)
    assert notes == []
    assert [part['source'] for part in parts] == [each['source'] for each in objects]
    seen = set()
    for each, part in zip(objects, parts, strict=True):
        material_class = pack.items[each['source']].material_class
        family, look, known = look_for(material_class)
        assert known
        assert (part['material_class'], part['look'], part['object']) == (material_class, family, each.name)
        assert part['name'] == pack.items[each['source']].name
        assert (each['material_class'], each['look']) == (material_class, family)
        shader = _shader(each.active_material)
        assert shader.inputs['Roughness'].default_value == pytest.approx(look.roughness)
        assert shader.inputs['Sheen Weight'].default_value == pytest.approx(look.sheen)
        assert shader.inputs['Coat Weight'].default_value == pytest.approx(look.coat)
        assert shader.inputs['Coat Roughness'].default_value == pytest.approx(look.coat_roughness)
        assert shader.inputs['Metallic'].default_value == pytest.approx(look.metallic)
        assert shader.inputs['Subsurface Weight'].default_value == pytest.approx(look.subsurface)
        # 顏色是成品包的，這一層不改
        assert tuple(shader.inputs['Base Color'].default_value) == colors[each.name]
        bumped = shader.inputs['Normal'].is_linked
        assert bumped == (look.grain is not None)
        if look.grain is not None:
            bump = shader.inputs['Normal'].links[0].from_node
            assert bump.bl_idname == 'ShaderNodeBump'
            assert bump.inputs['Distance'].default_value == pytest.approx(look.grain[1] / 1000)
            scaled = bump.inputs['Height'].links[0].from_node.inputs['Vector'].links[0].from_node
            assert tuple(scaled.inputs['Scale'].default_value) == pytest.approx((1 / look.grain[0],) * 3)
            assert scaled.inputs['Vector'].links[0].from_socket.name == 'Object'
        seen.add(family)
    assert len(seen) >= 8  # 範例鞋用到的質感不只一兩種
    assert seen <= set(FAMILIES)


def test_what_the_layer_does_not_recognise_is_said_not_hidden(loaded: tuple[Pack, list[Any]]) -> None:
    pack, objects = loaded
    first, second = objects[0]['source'], objects[1]['source']
    odd = dict(pack.items)
    del odd[first]
    item = odd[second]
    odd[second] = type(item)(item.source, item.kind, item.name, 'unobtainium')
    strange = Pack(
        pack.folder,
        pack.glb,
        pack.shoe,
        pack.revision,
        pack.colorway,
        pack.foot,
        pack.size,
        pack.glb_hash,
        odd,
    )
    parts, notes = scene.dress(objects, strange)
    assert len(notes) == 2
    assert objects[0].name in notes[0]
    assert '不在零件表裡' in notes[0]
    assert 'unobtainium' in notes[1]
    assert [part['look'] for part in parts[:2]] == ['plain', 'plain']
    assert parts[0]['material_class'] is None


@pytest.mark.parametrize('foot', ['right', 'left'])
@pytest.mark.parametrize('aspect', [1.6, 1.0, 0.625])
def test_blender_agrees_the_whole_shoe_is_in_every_picture(
    loaded: tuple[Pack, list[Any]], foot: str, aspect: float
) -> None:
    """相機的位置是自己算的；這裡用 Blender 自己的投影再算一次，兩邊要對得上。"""
    _, objects = loaded
    points = scene.bounds(objects)
    made = scene.cameras(points, foot, aspect)
    assert list(made) == [view.name for view in VIEWS]
    scene.settings((int(400 * aspect), 400), 1)
    edge = 0.5 / MARGIN
    for view in VIEWS:
        camera = made[view.name]
        assert camera.name == f'view-{view.name}'
        assert camera.data.lens == pytest.approx(LENS)
        bpy.context.view_layer.update()
        seen = np.array(
            [tuple(world_to_camera_view(bpy.context.scene, camera, Vector(point))) for point in points]
        )
        assert np.all(seen[:, 2] > 0)  # 都在相機前面
        off = np.abs(seen[:, :2] - 0.5)
        assert off.max() <= edge + 1e-4
        assert off.max() == pytest.approx(edge, abs=1e-4)


def test_the_stage(loaded: tuple[Pack, list[Any]]) -> None:
    _, objects = loaded
    points = scene.bounds(objects)
    scene.stage(points)
    floor = bpy.data.objects['floor']
    assert floor.is_shadow_catcher
    assert max(corner[2] for corner in floor.bound_box) == pytest.approx(points[:, 2].min())
    lights = [each for each in bpy.data.objects if each.type == 'LIGHT']
    assert sorted(each.name for each in lights) == sorted(f'light-{name}' for name, *_ in LIGHTS)
    for name, toward, strength, _ in LIGHTS:
        light = bpy.data.objects[f'light-{name}']
        assert light.data.type == 'SUN'
        assert light.data.energy == pytest.approx(strength)
        # 光朝自己的 -Z 照；+Z 要指向設定的方向
        shines_from = np.array(light.matrix_world.to_3x3() @ Vector((0, 0, 1)))
        assert np.allclose(shines_from, np.array(toward) / np.linalg.norm(toward), atol=1e-6)
        assert shines_from[2] > 0.5  # 從上面照下來
    # 左右對稱：外側與內側一樣亮
    left, right = (
        np.array(next(item[1] for item in LIGHTS if item[0] == name)) for name in ('left', 'right')
    )
    assert np.allclose(left * [1, -1, 1], right)
    assert bpy.context.scene.world is not None


def _pixels(path: Path) -> np.ndarray:
    image = bpy.data.images.load(str(path))
    width, height = image.size
    return np.array(image.pixels[:], dtype=np.float64).reshape(height, width, 4)


def test_one_command_makes_pictures_a_file_and_a_report(example_pack: Path, tmp_path: Path) -> None:
    out = tmp_path / 'made'
    before = {path: path.read_bytes() for path in sorted(example_pack.rglob('*')) if path.is_file()}
    assert (
        main(
            [
                str(example_pack),
                '--out',
                str(out),
                '--size',
                '240x150',
                '--samples',
                '4',
                '--views',
                'lateral,top',
            ]
        )
        == 0
    )
    assert sorted(path.relative_to(out).as_posix() for path in out.rglob('*') if path.is_file()) == [
        'render.json',
        'renders/lateral.png',
        'renders/top.png',
        'shoe.blend',
    ]
    # 成品包原封不動
    assert {path: path.read_bytes() for path in sorted(example_pack.rglob('*')) if path.is_file()} == before

    report = json.loads((out / 'render.json').read_text(encoding='utf-8'))
    manifest = json.loads((example_pack / 'manifest.json').read_text(encoding='utf-8'))
    listed = {entry['path']: entry['hash'] for entry in manifest['outputs']}
    assert report['format'] == 'shoemaker.render'
    assert report['pack'] == {
        'shoe': 'shoe_runner',
        'revision': 1,
        'colorway': 'cw_a',
        'foot': 'right',
        'size': 'EU 42',
        'glb': listed['3d/shoe.glb'],
    }
    assert (report['engine'], report['device'], report['samples'], report['size']) == (
        'CYCLES',
        'CPU',
        4,
        [240, 150],
    )
    assert report['blender'] == bpy.app.version_string
    assert [(shot['name'], shot['file']) for shot in report['views']] == [
        ('lateral', 'renders/lateral.png'),
        ('top', 'renders/top.png'),
    ]
    assert all(shot['seconds'] > 0 for shot in report['views'])
    assert len(report['parts']) == 27
    assert report['notes'] == []

    for name in ('lateral', 'top'):
        pixels = _pixels(out / 'renders' / f'{name}.png')
        assert pixels.shape == (150, 240, 4)
        assert np.all(pixels[..., 3] == 1)  # 不透明
        corners = np.array([pixels[y, x, :3] for y in (2, -3) for x in (2, -3)])
        assert np.ptp(corners, axis=0).max() < 0.03  # 四個角都是背景，顏色一樣
        assert 0.5 < corners.mean() < 0.95  # 背景是淺灰，不是黑的也不是爆掉的白
        assert abs(corners.mean() - np.mean(BACKDROP[:3])) < 0.25
        differs = np.abs(pixels[..., :3] - corners.mean(axis=0)).max(axis=2) > 0.08
        assert 0.1 < differs.mean() < 0.7  # 鞋子占畫面的一部分
        rows, columns = np.nonzero(differs)
        assert 0.3 < columns.mean() / 240 < 0.7  # 大致在中間
        assert 0.25 < rows.mean() / 150 < 0.75
        assert columns.min() > 2  # 沒有被切到
        assert columns.max() < 237
        shoe = pixels[..., :3][differs]
        assert shoe.std() > 0.08  # 有明暗與顏色，不是一團同樣的灰

    # 存的檔打得開，零件、材質、相機都在
    bpy.ops.wm.open_mainfile(filepath=str(out / 'shoe.blend'))
    meshes = [each for each in bpy.data.objects if each.type == 'MESH' and 'source' in each]
    assert len(meshes) == 27
    assert all(each['look'] in FAMILIES for each in meshes)
    assert sorted(each.name for each in bpy.data.objects if each.type == 'CAMERA') == sorted(
        f'view-{view.name}' for view in VIEWS
    )
    assert bpy.context.scene.camera.name == f'view-{VIEWS[0].name}'
    assert bpy.context.scene.render.engine == 'CYCLES'
    assert bpy.context.scene.cycles.samples == 4  # 照給的取樣次數，不是寫死的
    assert bpy.context.scene.cycles.seed == 0
    assert (bpy.context.scene.render.resolution_x, bpy.context.scene.render.resolution_y) == (240, 150)
    assert 'floor' in bpy.data.objects
    assert not (out / 'shoe.blend1').exists()


def test_the_same_pack_twice_gives_the_same_picture(example_pack: Path, tmp_path: Path) -> None:
    """同一台機器上，同一個成品包算兩次，圖要一樣（取樣的種子是固定的）。"""
    found = []
    for name in ('one', 'two'):
        out = tmp_path / name
        assert (
            main(
                [
                    str(example_pack),
                    '--out',
                    str(out),
                    '--size',
                    '160x100',
                    '--samples',
                    '2',
                    '--views',
                    'hero',
                ]
            )
            == 0
        )
        found.append(_pixels(out / 'renders' / 'hero.png'))
    assert np.abs(found[0] - found[1]).max() < 1 / 255 + 1e-6


def test_only_the_file_when_asked_not_to_render(example_pack: Path, tmp_path: Path) -> None:
    out = tmp_path / 'made'
    assert main([str(example_pack), '--out', str(out), '--no-render']) == 0
    assert sorted(path.name for path in out.iterdir()) == ['render.json', 'shoe.blend']
    assert json.loads((out / 'render.json').read_text(encoding='utf-8'))['views'] == []
    # 同一個資料夾再做一次：蓋過去，不留 Blender 的備份檔（shoe.blend1）
    assert main([str(example_pack), '--out', str(out), '--no-render']) == 0
    assert sorted(path.name for path in out.iterdir()) == ['render.json', 'shoe.blend']


def test_the_script_for_blender_itself(example_pack: Path, tmp_path: Path) -> None:
    """``blender --background --python blender/run_in_blender.py -- …`` 用的那支腳本。

    這裡用一般的 Python 跑它（有裝 Blender 的模組），所以試到的是「``--`` 後面的參數有接對、
    不靠專案的環境也找得到這一層」；沒試到的是真的用 Blender 那支程式啟動。
    """
    out = tmp_path / 'made'
    environment = {key: value for key, value in os.environ.items() if key != 'PYTHONPATH'}
    done = subprocess.run(
        [
            sys.executable,
            str(ROOT / 'blender' / 'run_in_blender.py'),
            '--background',
            '--',
            str(example_pack),
            '--out',
            str(out),
            '--no-render',
        ],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        env=environment,
        check=False,
    )
    assert done.returncode == 0, done.stderr[-2000:]
    assert (out / 'shoe.blend').is_file()
