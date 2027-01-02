"""網頁要帶的套件清單跟著核心的依賴走；兩種環境的結果真的有在比。

清單與指紋在 ``apps/making/runtime.json``，工具在 ``tools/``（不是套件，所以照檔案路徑載入）。
"""

import copy
import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shoemaker.paths import repo_root


def _tool(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, repo_root() / 'tools' / f'{name}.py')
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


pin = _tool('pin_runtime')
PROJECT = (repo_root() / 'pyproject.toml').read_text('utf-8')
LOCK = (repo_root() / 'uv.lock').read_text('utf-8')


@pytest.fixture
def manifest() -> dict[str, Any]:
    document: dict[str, Any] = json.loads(pin.MANIFEST.read_text('utf-8'))
    return document


def test_the_list_matches_what_the_core_depends_on(manifest: dict[str, Any]) -> None:
    assert pin.problems(manifest, PROJECT, LOCK) == []


def test_a_new_dependency_missing_from_the_browser_is_caught(manifest: dict[str, Any]) -> None:
    """核心多依賴一個套件，網頁那一份沒有跟著更新。matplotlib 在鎖定檔裡，但核心不用它。"""
    project = PROJECT.replace('dependencies = [', 'dependencies = [\n  "matplotlib>=3.10",', 1)
    found = '\n'.join(pin.problems(manifest, project, LOCK))
    assert '核心依賴 matplotlib，但網頁要帶的清單裡沒有它' in found
    assert '核心依賴 pillow，' in found  # matplotlib 自己要的也要帶


@pytest.mark.parametrize('name', ['scipy', 'rpds-py'])
def test_a_package_dropped_from_the_list_is_caught(manifest: dict[str, Any], name: str) -> None:
    """``scipy`` 是直接寫的依賴，``rpds-py`` 是別的套件帶進來的；少了哪一種都算不下去。"""
    manifest['files'] = [entry for entry in manifest['files'] if entry['name'] != name]
    assert f'核心依賴 {name}，但網頁要帶的清單裡沒有它' in '\n'.join(pin.problems(manifest, PROJECT, LOCK))


def test_a_version_below_the_minimum_is_caught(manifest: dict[str, Any]) -> None:
    for entry in manifest['files']:
        if entry['name'] == 'numpy':
            entry['version'] = '1.26.4'
    assert pin.problems(manifest, PROJECT, LOCK) == ['清單裡的 numpy 是 1.26.4，核心要求 >=2.3']


def test_a_package_nobody_needs_is_caught(manifest: dict[str, Any]) -> None:
    extra = {**manifest['files'][-1], 'name': 'leftover', 'group': 'package', 'path': 'x.whl'}
    manifest['files'].append(extra)
    assert '清單裡有 leftover，但核心沒有用到它' in '\n'.join(pin.problems(manifest, PROJECT, LOCK))


def test_only_dependencies_for_the_browser_count() -> None:
    """pytest 在 Windows 上另外要 colorama；瀏覽器裡用不到，不要帶。"""
    found = pin.closure(['pytest'], pin.read_lock(LOCK))
    assert 'pluggy' in found
    assert 'colorama' not in found


# ── 兩種環境的比對（tools/core_parity.py） ───────────────────────────────────

parity = _tool('core_parity')


@pytest.fixture
def measured() -> dict[str, Any]:
    return {
        'files': ['bom.json'],
        'findings': [],
        'rows': [{'source': 'parts.a', 'name': 'a', 'area_cm2': 1.25, 'grams': 2.0}],
        'pieces': {'A': [[[0.0, 0.0], [10.0, 0.0], [10.0, 5.0]]]},
        'solids': {'part_a': [[[0.0, 0.0, 1.0]]]},
    }


def test_differences_below_the_limit_pass(measured: dict[str, Any]) -> None:
    other = copy.deepcopy(measured)
    other['pieces']['A'][0][1][0] += 1e-7
    other['rows'][0]['area_cm2'] += 0.01  # 剛好在中間的數字，兩邊各進一邊
    assert parity.compare(measured, other) == []


def _shift(key: str, name: str) -> Any:
    def change(document: dict[str, Any]) -> None:
        document[key][name][0][0][0] += 1e-5

    return change


@pytest.mark.parametrize(
    ('change', 'said'),
    [
        (_shift('pieces', 'A'), '紙版的座標差 1e-05 公釐'),
        (_shift('solids', 'part_a'), '3D的座標差 1e-05 公釐'),
        (lambda each: each['rows'][0].update(area_cm2=1.28), '零件表 parts.a 的 area_cm2'),
        (lambda each: each['rows'][0].update(grams=None), '零件表 parts.a 的 grams'),
        (lambda each: each['files'].append('x'), '檔案清單不一樣'),
        (lambda each: each['rows'].pop(), '零件表的列不一樣'),
    ],
)
def test_differences_above_the_limit_are_caught(measured: dict[str, Any], change: Any, said: str) -> None:
    other = copy.deepcopy(measured)
    change(other)
    assert said in '\n'.join(parity.compare(measured, other))


def test_parity_tool_says_how_to_use_it(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    assert parity.main([]) == 2
    assert 'measure' in capsys.readouterr().out
    for name, width in (('a', 10.0), ('b', 10.1)):
        document = {'files': [], 'findings': [], 'rows': [], 'solids': {'s': [[[0.0]]]}}
        (tmp_path / name).write_text(json.dumps({**document, 'pieces': {'A': [[[width, 0.0]]]}}))
    assert parity.main(['compare', str(tmp_path / 'a'), str(tmp_path / 'a')]) == 0
    assert parity.main(['compare', str(tmp_path / 'a'), str(tmp_path / 'b')]) == 1
