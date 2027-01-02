"""鞋底套件：形狀、套件完不完整、網格有沒有破洞、放到鞋上配不配得上，以及示範鞋底。"""

import json
import shutil
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import shapely

from shoemaker.assemble.inner import last_bottom
from shoemaker.catalog import CatalogFiles
from shoemaker.errors import CodedError
from shoemaker.formats import shape_problems
from shoemaker.last import content_hash
from shoemaker.last.charts import LastCharts, load
from shoemaker.mesh import signed_volume
from shoemaker.paths import repo_root
from shoemaker.sole import MESH_FORMAT, METADATA, SOLE_FORMAT, mesh_problems, package_problems
from shoemaker.sole import package as sole_package
from shoemaker.sole.demo import LUG, build

BOX = repo_root() / 'fixtures' / 'soles' / 'box'
DEMO = repo_root() / 'data' / 'soles' / 'demo-c-road'
SHAPE_CASES: list[dict[str, Any]] = json.loads(
    (repo_root() / 'fixtures' / 'soles' / 'cases' / 'shape.json').read_text(encoding='utf-8')
)['cases']


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding='utf-8'))


def _edited(document: Any, edits: list[dict[str, Any]]) -> Any:
    """照案例的改法改一份 JSON（寫法見 fixtures/README.md）。"""
    for edit in edits:
        *parents, last = edit.get('set', edit.get('remove', '')).split('/')
        if not parents:
            return edit['value']
        node = document
        for key in parents[1:]:
            node = node[int(key) if isinstance(node, list) else key]
        where = int(last) if isinstance(node, list) else last
        if 'set' in edit:
            node[where] = edit['value']
        else:
            del node[where]
    return document


@pytest.fixture
def box(tmp_path: Path) -> Path:
    folder = tmp_path / 'box'
    shutil.copytree(BOX, folder)
    return folder


def _rewrite(folder: Path, name: str, change: Callable[[Any], object], *, listed: bool = True) -> None:
    """改一個檔；``listed`` 是 ``True`` 時連清單裡的指紋一起換，只留下內容的問題。"""
    document = _json(folder / name)
    change(document)
    (folder / name).write_text(json.dumps(document), encoding='utf-8')
    if listed and name != METADATA:
        metadata = _json(folder / METADATA)
        for entry in metadata['files']:
            if entry['path'] == name:
                entry['hash'] = content_hash((folder / name).read_bytes())
        (folder / METADATA).write_text(json.dumps(metadata), encoding='utf-8')


# ── 套件 ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize('folder', [BOX, DEMO], ids=['測試用', '示範'])
def test_packages_in_the_repository_are_sound(folder: Path, builtin_catalog: CatalogFiles) -> None:
    assert package_problems(folder, builtin_catalog) == []


@pytest.mark.parametrize('case', SHAPE_CASES, ids=[case['name'] for case in SHAPE_CASES])
def test_shape_cases_shared_with_typescript(case: dict[str, Any]) -> None:
    format_name = SOLE_FORMAT if case['base'] == METADATA else MESH_FORMAT
    problems = shape_problems('x', format_name, _edited(_json(BOX / case['base']), case['edit']))
    assert problems
    for problem in problems:
        where = problem.removeprefix('x ').split('：')[0]
        assert case['at'] == '' or where == case['at'] or where.startswith(f'{case["at"]}.'), problem


@pytest.mark.parametrize(
    ('change', 'message'),
    [
        (lambda d: d['layers']['midsole'].update(code='MD-999'), '目錄裡沒有 MD-999'),
        (lambda d: d['layers']['midsole'].update({'class': 'jelly'}), '目錄裡沒有 jelly'),
        (lambda d: d['layers']['midsole'].update(file='other.json'), 'other.json 沒有列在 files 裡'),
        (lambda d: d['layers'].update(copy=d['layers']['midsole']), 'block.json 已經是另一層的網格'),
        (lambda d: d.update(layers={}), '一層都沒有'),
        (lambda d: d['files'][0].update(hash='sha256:' + '0' * 64), '內容和清單記的指紋不一樣'),
    ],
)
def test_references_inside_the_package_are_checked(
    box: Path, builtin_catalog: CatalogFiles, change: Callable[[Any], object], message: str
) -> None:
    _rewrite(box, METADATA, change)
    assert any(message in problem for problem in package_problems(box, builtin_catalog))


@pytest.mark.parametrize(
    ('change', 'message'),
    [
        (lambda d: d['triangles'].pop(), '破洞'),
        (lambda d: d['triangles'][3].__setitem__(0, 8), '頂點的編號超出範圍'),
        (lambda d: d.update(triangles=[face[::-1] for face in d['triangles']]), '三角形朝裡面'),
    ],
)
def test_meshes_that_have_no_volume_are_rejected(
    box: Path, builtin_catalog: CatalogFiles, change: Callable[[Any], object], message: str
) -> None:
    _rewrite(box, 'block.json', change)
    problems = package_problems(box, builtin_catalog)
    assert any(message in problem for problem in problems)
    with pytest.raises(CodedError) as error:
        sole_package.load(box, builtin_catalog)
    assert error.value.code == 'sole-package-invalid'


# ── 放到鞋上 ──────────────────────────────────────────────────────────────────


@pytest.fixture
def board(paper_last: LastCharts, builtin_catalog: CatalogFiles) -> sole_package.SolePackage:
    """「紙盒鞋楦」底下一塊板子：楦底線在 y = 0 的平面上，板子的上面離它剛好 2 公釐。"""
    sole = sole_package.load(BOX, builtin_catalog)
    (layer,) = sole.layers
    points = layer.points[:, [0, 2, 1]] * [1, 1, -1] - [50, 12, 0]
    return replace(
        sole,
        last_id=paper_last.last_id,
        last_fingerprint=paper_last.fingerprint,
        layers=(replace(layer, points=points),),
    )


def test_gap_is_measured_to_the_surface_not_to_the_corners(
    board: sole_package.SolePackage, paper_last: LastCharts
) -> None:
    """板子的角離楦底線幾十公釐，表面離它 2 公釐。"""
    assert board.layers[0].volume() == pytest.approx(250 * 80 * 10)
    gap, _ = sole_package.furthest_gap(board, paper_last)
    assert gap == pytest.approx(2)
    assert sole_package.place(board, paper_last, None) == board.layers


@pytest.mark.parametrize(
    ('change', 'bound', 'code'),
    [
        ({'tolerance': 1.9}, None, 'sole-does-not-fit'),
        ({'last_id': 'last_other'}, None, 'sole-last-mismatch'),
        ({'last_fingerprint': 'sha256:1'}, None, 'sole-last-mismatch'),
        ({}, {'id': 'sole_other', 'hash': 'sha256:1'}, 'sole-mismatch'),
        ({}, {'id': 'sole_box', 'hash': 'sha256:1'}, 'sole-mismatch'),
    ],
)
def test_sole_that_does_not_belong_is_rejected(
    board: sole_package.SolePackage,
    paper_last: LastCharts,
    change: dict[str, Any],
    bound: dict[str, str] | None,
    code: str,
) -> None:
    with pytest.raises(CodedError) as error:
        sole_package.place(replace(board, **change), paper_last, bound)
    assert error.value.code == code


# ── 示範鞋底 ──────────────────────────────────────────────────────────────────


@pytest.fixture(scope='module')
def runner_last() -> LastCharts:
    return load(repo_root() / 'data' / 'lasts' / 'demo-c')


def _mesh(document: Any) -> tuple[Any, Any]:
    return np.array(document['points']), np.array(document['triangles'])


def test_demo_sole_comes_from_the_program(runner_last: LastCharts) -> None:
    """專案裡的那一份沒有被手改過。用容差比：不同的處理器算出來可能差在捨入的最後一位。"""
    made = build(runner_last, 'sole_democroad', '示範鞋底（配慢跑鞋型的示範鞋楦）')
    assert sorted(made) == sorted(path.name for path in DEMO.iterdir())
    for name, data in made.items():
        document, stored = json.loads(data), _json(DEMO / name)
        if name == METADATA:
            document['files'] = stored['files']
            assert document == stored
            continue
        points, triangles = _mesh(document)
        stored_points, stored_triangles = _mesh(stored)
        assert points.shape == stored_points.shape
        assert np.abs(points - stored_points).max() < 0.0025
        assert signed_volume(points, triangles) == pytest.approx(
            signed_volume(stored_points, stored_triangles), rel=1e-4
        )


@pytest.mark.parametrize('name', ['demo-a', 'demo-b'])
def test_demo_sole_can_be_made_for_any_demo_last(name: str) -> None:
    """外形是照鞋楦量的，不是照某一支寫死的：另外兩支也要封閉，而且貼著楦底線。"""
    last = load(repo_root() / 'data' / 'lasts' / name)
    files = build(last, 'sole_x', 'x')
    for file, data in files.items():
        if file != METADATA:
            assert mesh_problems(file, json.loads(data)) == []


def test_demo_sole_leaves_room_for_the_board(runner_last: LastCharts) -> None:
    """中底的上面要在鞋楦的底面下方，中間放得下 1 公釐的中底布；不然兩塊會疊在同一個地方。"""
    bottom = last_bottom(runner_last, 'last')
    points, triangles = _mesh(_json(DEMO / 'upper.json'))
    corners = points[triangles]
    facing_up = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])[:, 2] > 0
    flat = shapely.polygons(corners[facing_up][:, :, :2])
    tree = shapely.STRtree(flat)
    checked = 0
    for x, y, z in bottom.points[::10]:
        for index in tree.query(shapely.Point(x, y), predicate='intersects'):
            a, b, c = corners[facing_up][index]
            normal = np.cross(b - a, c - a)
            top = a[2] - ((x - a[0]) * normal[0] + (y - a[1]) * normal[1]) / normal[2]
            if top > z + 3:  # 側牆往外斜的那一面，不在鞋楦的正下方
                continue
            assert z - top > 1.2
            checked += 1
    assert checked > 100


def test_grooves_reach_the_edge_so_water_can_leave() -> None:
    """止滑塊以外的範圍連著鞋底外面，是一整片；有一塊被圍住就會積水。"""
    blocks = []
    for name in ('outsole', 'wear'):
        points, triangles = _mesh(_json(DEMO / f'{name}.json'))
        corners = points[triangles]
        low = float(points[:, 2].min())
        down = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])[:, 2] < 0
        # 前掌與後跟是翹的，只看中間平的那一段；底片的底面比止滑塊高一個 LUG
        ground = down & (corners[:, :, 2].max(axis=1) < low + LUG / 4)
        blocks += list(shapely.polygons(corners[ground][:, :, :2]))
    touching = shapely.union_all(blocks).buffer(0.01)
    assert len(shapely.get_parts(touching)) > 20
    frame = shapely.box(*touching.bounds).buffer(1)
    grooves = [piece for piece in shapely.get_parts(frame.difference(touching)) if piece.area > 1]
    assert len(grooves) == 1
