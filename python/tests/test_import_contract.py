"""「製成核心不載入 Blender」這條規則真的擋得住違規。

規則寫在 pyproject.toml 的 [tool.importlinter]，由 lint-imports 檢查。這裡把同一條規則
套在一個故意違規的假套件上，確認它會失敗；不然規則寫錯了也不會有人發現。
"""

import subprocess
import sysconfig
import tomllib
from pathlib import Path

import pytest

from shoemaker.paths import repo_root


def _run_contract(tmp_path: Path, source: str) -> subprocess.CompletedProcess[str]:
    settings = tomllib.loads((repo_root() / 'pyproject.toml').read_text(encoding='utf-8'))['tool'][
        'importlinter'
    ]
    (contract,) = settings['contracts']

    package = tmp_path / 'shoemaker'
    (package / 'patterns').mkdir(parents=True)
    (package / '__init__.py').write_text('', encoding='utf-8')
    (package / 'patterns' / '__init__.py').write_text('', encoding='utf-8')
    (package / 'patterns' / 'flatten.py').write_text(source, encoding='utf-8')

    lines = [
        '[importlinter]',
        f'root_packages = {"".join(f"\n    {name}" for name in settings["root_packages"])}',
        f'include_external_packages = {settings["include_external_packages"]}',
        '',
        f'[importlinter:contract:{contract["id"]}]',
        f'name = {contract["name"]}',
        f'type = {contract["type"]}',
        f'source_modules = {"".join(f"\n    {name}" for name in contract["source_modules"])}',
        f'forbidden_modules = {"".join(f"\n    {name}" for name in contract["forbidden_modules"])}',
    ]
    (tmp_path / '.importlinter').write_text('\n'.join(lines) + '\n', encoding='utf-8')

    command = Path(sysconfig.get_path('scripts')) / 'lint-imports'
    return subprocess.run(
        [str(command), '--no-cache'], cwd=tmp_path, capture_output=True, text=True, check=False
    )


def test_core_without_blender_imports_passes(tmp_path: Path) -> None:
    result = _run_contract(tmp_path, 'import json\n\nVALUE = json.dumps(1)\n')
    assert result.returncode == 0, result.stdout + result.stderr
    assert '製成核心不載入 Blender KEPT' in result.stdout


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
    result = _run_contract(tmp_path, source)
    assert result.returncode != 0, result.stdout + result.stderr
    assert '製成核心不載入 Blender BROKEN' in result.stdout
    assert 'shoemaker.patterns.flatten' in result.stdout
