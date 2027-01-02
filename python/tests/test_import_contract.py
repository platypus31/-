"""製成核心的匯入規則真的擋得住違規。

規則寫在 pyproject.toml 的 [tool.importlinter]，由 lint-imports 檢查，現在有兩條：
核心不載入 Blender、正式程式不引用技術驗證（``spikes/``）。這裡把同一份規則套在一個
故意違規的假套件上，確認它會失敗；不然規則寫錯了（或被拿掉了）也不會有人發現。
"""

import subprocess
import sysconfig
import tomllib
from pathlib import Path
from typing import Any

import pytest

from shoemaker.paths import repo_root

BLENDER = '製成核心不載入 Blender'
SPIKES = '正式程式不引用技術驗證'


def _settings() -> dict[str, Any]:
    document = tomllib.loads((repo_root() / 'pyproject.toml').read_text(encoding='utf-8'))
    settings: dict[str, Any] = document['tool']['importlinter']
    return settings


def _listed(names: list[str]) -> str:
    return ''.join(f'\n    {name}' for name in names)


def _run_contracts(tmp_path: Path, source: str) -> subprocess.CompletedProcess[str]:
    """把 pyproject.toml 裡的每一條規則原樣套在假的 shoemaker 套件上。"""
    settings = _settings()

    package = tmp_path / 'shoemaker'
    (package / 'patterns').mkdir(parents=True)
    (package / '__init__.py').write_text('', encoding='utf-8')
    (package / 'patterns' / '__init__.py').write_text('', encoding='utf-8')
    (package / 'patterns' / 'flatten.py').write_text(source, encoding='utf-8')

    lines = [
        '[importlinter]',
        f'root_packages = {_listed(settings["root_packages"])}',
        f'include_external_packages = {settings["include_external_packages"]}',
    ]
    for contract in settings['contracts']:
        lines += [
            '',
            f'[importlinter:contract:{contract["id"]}]',
            f'name = {contract["name"]}',
            f'type = {contract["type"]}',
            f'source_modules = {_listed(contract["source_modules"])}',
            f'forbidden_modules = {_listed(contract["forbidden_modules"])}',
        ]
    (tmp_path / '.importlinter').write_text('\n'.join(lines) + '\n', encoding='utf-8')

    command = Path(sysconfig.get_path('scripts')) / 'lint-imports'
    return subprocess.run(
        [str(command), '--no-cache'], cwd=tmp_path, capture_output=True, text=True, check=False
    )


def test_both_rules_are_configured() -> None:
    """兩條規則都在；少了一條，下面的測試會因為找不到名字而失敗，這裡先把原因說清楚。"""
    contracts = {contract['name']: contract for contract in _settings()['contracts']}
    assert set(contracts) == {BLENDER, SPIKES}
    assert 'bpy' in contracts[BLENDER]['forbidden_modules']
    assert contracts[SPIKES]['forbidden_modules'] == ['spikes']
    for contract in contracts.values():
        assert contract['type'] == 'forbidden'
        assert contract['source_modules'] == ['shoemaker']


def test_core_with_allowed_imports_passes(tmp_path: Path) -> None:
    result = _run_contracts(tmp_path, 'import json\n\nimport numpy\n\nVALUE = json.dumps(numpy.pi)\n')
    assert result.returncode == 0, result.stdout + result.stderr
    assert f'{BLENDER} KEPT' in result.stdout
    assert f'{SPIKES} KEPT' in result.stdout


@pytest.mark.parametrize(
    'source',
    [
        'import bpy\n',
        'from bpy import types\n',
        'import bmesh\n',
        'from mathutils import Vector\n',
        'def lazy():\n    import bpy\n    return bpy\n',
        'from shoemaker_blender import scene\n',
    ],
)
def test_core_importing_blender_is_rejected(tmp_path: Path, source: str) -> None:
    result = _run_contracts(tmp_path, source)
    assert result.returncode != 0, result.stdout + result.stderr
    assert f'{BLENDER} BROKEN' in result.stdout
    assert f'{SPIKES} KEPT' in result.stdout
    assert 'shoemaker.patterns.flatten' in result.stdout


@pytest.mark.parametrize(
    'source',
    [
        'import spikes\n',
        'from spikes.common.mesh import weld\n',
        'import spikes.common.flatten as flatten\n',
        'from spikes.s10_realism import assemble\n',
        'def lazy():\n    from spikes.common import charts\n    return charts\n',
    ],
)
def test_core_importing_spikes_is_rejected(tmp_path: Path, source: str) -> None:
    result = _run_contracts(tmp_path, source)
    assert result.returncode != 0, result.stdout + result.stderr
    assert f'{SPIKES} BROKEN' in result.stdout
    assert f'{BLENDER} KEPT' in result.stdout
    assert 'shoemaker.patterns.flatten' in result.stdout
