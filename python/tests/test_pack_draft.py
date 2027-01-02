"""網頁的「製成初稿」用的入口：做出來的和指令列一樣；做不出來時說得清楚，不丟例外。"""

import io
import json
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from shoemaker.catalog import CatalogFiles
from shoemaker.cli import main
from shoemaker.pack.draft import Draft, draft, where, zipped
from shoemaker.paths import repo_root

RUNNER = repo_root() / 'data' / 'examples' / 'runner.shoe.json'
type Change = Callable[[dict[str, Any]], object]


@pytest.fixture(scope='module')
def made() -> tuple[Draft, list[tuple[str, int, int]]]:
    said: list[tuple[str, int, int]] = []
    return draft(RUNNER, report=lambda *step: said.append(step)), said


@pytest.fixture
def changed(tmp_path: Path) -> Callable[[Change], Path]:
    """把範例檔改掉一處，存成另一個檔。"""

    def make(change: Change) -> Path:
        shoe = json.loads(RUNNER.read_bytes())
        change(shoe)
        path = tmp_path / 'mine.shoe.json'
        path.write_text(json.dumps(shoe, ensure_ascii=False), encoding='utf-8')
        return path

    return make


def test_draft_is_the_same_pack_as_the_command(
    made: tuple[Draft, list[tuple[str, int, int]]], tmp_path: Path
) -> None:
    assert main(['pack', str(RUNNER), '--out', str(tmp_path / 'out')]) == 0
    written = {
        path.relative_to(tmp_path / 'out').as_posix(): path.read_bytes()
        for path in (tmp_path / 'out').rglob('*')
        if path.is_file()
    }
    assert made[0].files == written


def test_summary_has_everything_the_page_shows(made: tuple[Draft, list[tuple[str, int, int]]]) -> None:
    summary = json.loads(made[0].summary())
    assert summary['status'] == 'made'
    assert '不可直接打樣' in summary['notice']
    assert summary['files']['3d/shoe.glb'] == len(made[0].files['3d/shoe.glb'])
    places = {finding['code']: finding['where'] for finding in summary['findings']}
    assert places == {'details-not-made': '細節', 'lace-not-made': '鞋帶'}


def test_a_finding_about_the_whole_design_says_so(changed: Callable[[Change], Path]) -> None:
    """估不出重量不是哪一個零件的問題：位置要寫「整份設計」，不能是空的。"""
    result = draft(changed(lambda shoe: shoe['materials']['m_strobel'].pop('density')))
    assert result.status == 'made'
    places = {finding['code']: finding['where'] for finding in json.loads(result.summary())['findings']}
    assert places['weight-unknown'] == '整份設計'


def test_progress_names_every_part_once_and_in_order(
    made: tuple[Draft, list[tuple[str, int, int]]],
) -> None:
    doing = [step for step in made[1] if step[2]]
    total = doing[0][2]
    assert [step[1] for step in doing] == list(range(1, total + 1))
    assert all(step[2] == total for step in doing)
    assert doing[0][0] == '做零件：鞋面前片'
    assert [step[0] for step in made[1] if not step[2]] == [
        '讀設計檔、鞋楦與鞋底',
        '檢查設計',
        '算車線與孔的位置',
        '寫出紙版、3D 與零件表',
    ]


def test_unknown_last_is_explained(changed: Callable[[Change], Path]) -> None:
    result = draft(changed(lambda shoe: shoe['last'].update(id='last_elsewhere')))
    assert (result.status, result.files) == ('last', {})
    assert 'last_elsewhere' in result.message
    assert 'last_democ' in result.problems[0]


def test_another_version_of_the_last_is_a_design_error(changed: Callable[[Change], Path]) -> None:
    result = draft(changed(lambda shoe: shoe['last'].update(hash='sha256:' + '0' * 64)))
    assert result.status == 'design'
    assert [(each['code'], each['where']) for each in result.findings] == [('last-mismatch', '鞋楦')]


def test_design_errors_point_at_parts_by_name(changed: Callable[[Change], Path]) -> None:
    def same_layer(shoe: dict[str, Any]) -> None:
        for part in shoe['parts'].values():
            part['layer'] = 1

    result = draft(changed(same_layer))
    assert (result.status, result.files) == ('design', {})
    errors = [each for each in result.findings if each['severity'] == 'error']
    assert result.message.startswith(f'設計有 {len(errors)} 個錯誤')
    assert all(each['where'].startswith('零件 ') for each in errors)
    told = '\n'.join(each['where'] + each['message'] for each in errors)
    assert '和「8 鞋頭防撞片」都在第 1 層' in told
    assert not any(code in told for code in ('part_', 'lateral', 'medial'))


@pytest.mark.parametrize(
    ('content', 'said'),
    [
        (b'\x89PNG\r\n\x1a\n\xff\xfe', '不是文字檔'),
        (b'{"format": ', '不是合法的 JSON'),
        (b'{"format": "shoemaker.shoe", "width": NaN}', 'NaN'),
        (b'[]', '格式不對'),
        (b'{"format": "shoemaker.library", "version": 1}', '格式不對'),
    ],
    ids=['圖片', '寫到一半', '不是數字', '不是物件', '別的格式'],
)
def test_files_that_are_not_designs_are_explained(tmp_path: Path, content: bytes, said: str) -> None:
    path = tmp_path / 'x.shoe.json'
    path.write_bytes(content)
    result = draft(path)
    assert (result.status, result.files) == ('unreadable', {})
    assert said in ' '.join([result.message, *result.problems])


def test_places_read_like_the_drawing(builtin_catalog: CatalogFiles) -> None:
    shoe = json.loads(RUNNER.read_bytes())
    edge = shoe['parts']['part_vamp']['boundary'][0]['edge']
    assert where('', shoe, builtin_catalog) == '整份設計'
    assert where('parts.part_vamp', shoe, builtin_catalog) == '零件 1 鞋面前片'
    assert where('parts.part_gone', shoe, builtin_catalog) == '零件 part_gone'
    assert '1 鞋面前片' in where(f'edges.{edge}', shoe, builtin_catalog)
    assert where('inner.UR-001', shoe, builtin_catalog).startswith('夾層 ')
    assert 'UR-001' not in where('inner.UR-001', shoe, builtin_catalog)
    assert where('unheard.of', shoe, builtin_catalog) == 'unheard.of'


def test_archive_opens_as_one_folder_and_is_reproducible() -> None:
    files = {'README.txt': '說明'.encode(), '3d/shoe.glb': bytes(1000)}
    data = zipped(files, '我的鞋')
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        assert archive.testzip() is None
        assert {name: archive.read(name) for name in archive.namelist()} == {
            f'我的鞋/{name}': content for name, content in files.items()
        }
    assert zipped(dict(reversed(files.items())), '我的鞋') == data
