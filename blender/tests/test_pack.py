"""讀成品包：讀得到該讀的，不能用的每一種情況都說得出是哪一種。"""

import json
from pathlib import Path

import pytest

from shoemaker_blender.pack import VERSION, PackError, read_pack

from .conftest import FakePack


def test_reads_what_the_layer_needs(fake_pack: FakePack) -> None:
    folder = fake_pack()
    pack = read_pack(folder)
    assert (pack.shoe, pack.revision, pack.colorway, pack.foot, pack.size) == (
        'shoe_test',
        3,
        'cw_a',
        'left',
        'EU 42',
    )
    assert pack.glb == folder / '3d' / 'shoe.glb'
    assert pack.glb_hash.startswith('sha256:')
    assert set(pack.items) == {'parts.a', 'sole.outsole', 'details.x'}
    assert pack.items['parts.a'].material_class == 'mesh'
    assert pack.items['parts.a'].name == '鞋面前片'
    assert pack.items['details.x'].material_class is None


def test_reading_changes_nothing(fake_pack: FakePack) -> None:
    folder = fake_pack()
    before = {path: path.read_bytes() for path in sorted(folder.rglob('*')) if path.is_file()}
    read_pack(folder)
    assert {path: path.read_bytes() for path in sorted(folder.rglob('*')) if path.is_file()} == before


def test_reads_the_pack_the_core_makes(example_pack: Path) -> None:
    """兩邊的約定：製成核心寫出來的清單與零件表，這一層讀得懂，每個有實體的東西都有材料類別。"""
    pack = read_pack(example_pack)
    assert (pack.shoe, pack.revision, pack.foot, pack.size) == ('shoe_runner', 1, 'right', 'EU 42')
    bodies = [item for item in pack.items.values() if item.kind in ('part', 'inner', 'sole')]
    assert len(bodies) == 27
    assert all(item.material_class for item in bodies)
    assert json.loads((example_pack / 'manifest.json').read_text(encoding='utf-8'))['version'] == VERSION


def _problem(folder: Path) -> PackError:
    with pytest.raises(PackError) as caught:
        read_pack(folder)
    return caught.value


def test_no_such_folder(tmp_path: Path, fake_pack: FakePack) -> None:
    assert _problem(tmp_path / 'nothing').code == 'pack-not-found'
    assert _problem(fake_pack() / 'manifest.json').code == 'pack-not-found'  # 給的是檔，不是資料夾


def test_no_manifest(fake_pack: FakePack) -> None:
    folder = fake_pack()
    (folder / 'manifest.json').unlink()
    assert _problem(folder).code == 'manifest-missing'


@pytest.mark.parametrize('text', ['{', '\ufffe', ''])
def test_manifest_that_is_not_json(fake_pack: FakePack, text: str) -> None:
    folder = fake_pack()
    (folder / 'manifest.json').write_text(text, encoding='utf-8')
    assert _problem(folder).code == 'manifest-unreadable'


@pytest.mark.parametrize(
    'changes',
    [
        {'format': 'shoemaker.shoe'},
        {'format': None},
        {'version': '0'},
        {'version': True},
        {'version': -1},
        {'version': 0.0},
    ],
)
def test_not_a_pack(fake_pack: FakePack, changes: dict[str, object]) -> None:
    assert _problem(fake_pack(manifest=changes)).code == 'not-a-pack'


def test_a_list_is_not_a_pack(fake_pack: FakePack) -> None:
    folder = fake_pack()
    (folder / 'manifest.json').write_text('[]', encoding='utf-8')
    assert _problem(folder).code == 'not-a-pack'


def test_a_newer_pack_says_to_update(fake_pack: FakePack) -> None:
    """版本比程式新：要說「請更新程式」，不是說檔壞了。"""
    problem = _problem(fake_pack(manifest={'version': VERSION + 1}))
    assert problem.code == 'pack-too-new'
    assert '請更新程式' in str(problem)
    assert str(VERSION + 1) in str(problem)


@pytest.mark.parametrize(
    'changes',
    [
        {'shoe': {'id': 'x'}},
        {'shoe': None},
        {'shoe': {'id': 'x', 'revision': 'one'}},
        {'patterns': {}},
        {'patterns': {'foot': 'middle'}},
        {'outputs': [{'path': '3d/shoe.glb'}]},
        {'outputs': None},
    ],
)
def test_manifest_with_missing_or_odd_fields(fake_pack: FakePack, changes: dict[str, object]) -> None:
    assert _problem(fake_pack(manifest=changes)).code == 'manifest-unreadable'


@pytest.mark.parametrize('name', ['3d/shoe.glb', 'bom.json'])
def test_a_file_the_layer_needs_is_not_listed(fake_pack: FakePack, name: str) -> None:
    other = {'3d/shoe.glb', 'bom.json'} - {name}
    problem = _problem(fake_pack(listed=tuple(other)))
    assert problem.code == 'pack-file-missing'
    assert name in str(problem)


@pytest.mark.parametrize('name', ['3d/shoe.glb', 'bom.json'])
def test_a_listed_file_is_not_in_the_folder(fake_pack: FakePack, name: str) -> None:
    folder = fake_pack()
    (folder / name).unlink()
    problem = _problem(folder)
    assert problem.code == 'pack-file-missing'
    assert name in str(problem)


@pytest.mark.parametrize('name', ['3d/shoe.glb', 'bom.json'])
def test_a_file_changed_after_the_pack_was_made(fake_pack: FakePack, name: str) -> None:
    """成品包做好之後被改過、或沒有複製完整：指紋對不上，不拿來算圖。"""
    folder = fake_pack()
    with (folder / name).open('ab') as file:
        file.write(b' ')
    problem = _problem(folder)
    assert problem.code == 'pack-file-changed'
    assert name in str(problem)
    assert '重新產生' in str(problem)


@pytest.mark.parametrize(
    'rows', [[{'kind': 'part', 'name': 'x'}], [{'source': 'a', 'kind': 'part'}], ['row'], 'rows', None]
)
def test_parts_list_with_missing_fields(fake_pack: FakePack, rows: object) -> None:
    folder = fake_pack(rows=rows if rows is not None else 0)
    assert _problem(folder).code == 'bom-unreadable'
