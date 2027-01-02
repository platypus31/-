"""指令列不需要 Blender 就試得到的部分：參數寫錯、成品包不能用、沒有裝 Blender 的模組。"""

import sys
from pathlib import Path

import pytest

import shoemaker_blender
from shoemaker_blender.cli import main

from .conftest import FakePack


def test_a_pack_that_cannot_be_used_stops_before_anything_is_written(
    fake_pack: FakePack, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = fake_pack()
    with (folder / '3d' / 'shoe.glb').open('ab') as file:
        file.write(b'!')
    out = tmp_path / 'out'
    assert main([str(folder), '--out', str(out)]) == 1
    said = capsys.readouterr().err
    assert 'pack-file-changed' in said
    assert '3d/shoe.glb' in said
    assert not out.exists()


def test_no_such_pack(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main([str(tmp_path / 'nothing'), '--out', str(tmp_path / 'out')]) == 1
    assert 'pack-not-found' in capsys.readouterr().err


@pytest.mark.parametrize(
    'extra',
    [
        ['--size', '1600'],
        ['--size', '0x100'],
        ['--size', 'axb'],
        ['--size', '100x100x100'],
        ['--samples', '0'],
        ['--samples', 'many'],
        ['--views', 'hero,sideways'],
        ['--no-such-option'],
    ],
)
def test_arguments_that_make_no_sense(
    fake_pack: FakePack, tmp_path: Path, extra: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / 'out'
    assert main([str(fake_pack()), '--out', str(out), *extra]) == 2
    assert capsys.readouterr().err
    assert not out.exists()


def test_out_is_required(fake_pack: FakePack, capsys: pytest.CaptureFixture[str]) -> None:
    """不替人決定寫到哪裡：成品包的資料夾有清單與指紋，不往裡面加檔。"""
    assert main([str(fake_pack())]) == 2
    assert '--out' in capsys.readouterr().err


def test_help(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(['--help']) == 0
    said = capsys.readouterr().out
    for word in ('--out', '--views', '--size', '--samples', '--no-render', 'hero', 'heel'):
        assert word in said


def test_without_the_blender_module_it_says_how_to_get_it(
    fake_pack: FakePack, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """平常的環境沒有裝 Blender 的模組：要說怎麼裝、怎麼用 Blender 自己跑，不是丟一串錯誤。"""
    monkeypatch.setitem(sys.modules, 'shoemaker_blender.scene', None)  # 這樣載入它會失敗
    monkeypatch.delattr(shoemaker_blender, 'scene', raising=False)  # 同一個程序裡別的測試可能已經載入過
    out = tmp_path / 'out'
    assert main([str(fake_pack()), '--out', str(out)]) == 2
    said = capsys.readouterr().err
    assert 'uv sync --group blender' in said
    assert 'run_in_blender.py' in said
    assert not out.exists()
