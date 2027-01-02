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
        'rows': [{'source': 'parts.a', 'name': 'a', 'area_cm2': 1.25, 'grams': 2.0, 'length_mm': 88.0}],
        'pieces': {'A': [[[0.0, 0.0], [10.0, 0.0], [10.0, 5.0]]]},
        'marks': {
            'A': {
                'STITCH': {
                    # 一圈 6×3 的線（頭尾是同一點），和一條單獨的線
                    'lines': [
                        [[1.0, 1.0], [7.0, 1.0], [7.0, 4.0], [1.0, 4.0], [1.0, 1.0]],
                        [[2.0, 2.0], [5.0, 2.0]],
                    ],
                    'circles': [],
                },
                'HOLE': {'lines': [], 'circles': [[2.0, 3.0, 0.5], [4.0, 3.0, 1.0]]},
            }
        },
        'solids': {'part_a': [[[0.0, 0.0, 1.0], [4.0, 0.0, 1.0], [0.0, 3.0, 1.0], [0.0, 0.0, 2.0]]]},
        'faces': {'part_a': [[0, 2, 1], [0, 1, 3], [1, 2, 3], [0, 3, 2]]},
        # 兩個三角形，一列是三個角的座標
        'trims': {
            'd_a': [[0.0, 0.0, 1.0, 3.0, 0.0, 1.0, 0.0, 2.0, 1.0], [5.0, 0, 0, 6.0, 0, 0, 5.0, 1.0, 0]]
        },
    }


def test_differences_below_the_limit_pass(measured: dict[str, Any]) -> None:
    other = copy.deepcopy(measured)
    other['pieces']['A'][0][1][0] += 1e-7
    other['marks']['A']['STITCH']['lines'][1][0][0] += 1e-7
    other['marks']['A']['HOLE']['circles'][0][1] -= 1e-7
    other['trims']['d_a'][0][0] += 1e-7
    other['rows'][0]['length_mm'] += 0.1
    other['rows'][0]['area_cm2'] += 0.01  # 剛好在中間的數字，兩邊各進一邊
    assert parity.compare(measured, other) == []


def test_the_same_marks_drawn_in_another_order_are_the_same(
    measured: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    """一圈線從另一點開始、倒著走，幾條線與幾個圓換了先後：畫出來是同一批東西。"""
    other = copy.deepcopy(measured)
    stitch, holes = other['marks']['A']['STITCH'], other['marks']['A']['HOLE']
    ring, single = stitch['lines']
    stitch['lines'] = [single[::-1], [ring[2], ring[1], ring[0], ring[3], ring[2]]]
    holes['circles'].reverse()
    assert parity.compare(measured, other) == []
    assert '設計線：1 片，2 條線、2 個圓，最多差 0 公釐' in capsys.readouterr().out


def test_the_same_trim_triangles_in_another_order_are_the_same(
    measured: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    """三角形換了先後、從另一個角開始寫：是同一批三角形。"""
    other = copy.deepcopy(measured)
    first, second = other['trims']['d_a']
    other['trims']['d_a'] = [second, first[3:] + first[:3]]
    assert parity.compare(measured, other) == []
    assert '細節與鞋帶的 3D：1 筆，2 個三角形' in capsys.readouterr().out


def test_a_trim_triangle_missing_on_either_side_is_caught(measured: dict[str, Any]) -> None:
    """重複的一個換掉不見的一個：個數相同，所以兩個方向都要比。"""
    other = copy.deepcopy(measured)
    other['trims']['d_a'][1] = other['trims']['d_a'][0]
    for one, another in ((measured, other), (other, measured)):
        assert '細節的 3D 差' in '\n'.join(parity.compare(one, another))


def _flipped(each: dict[str, Any]) -> None:
    row = each['trims']['d_a'][0]
    each['trims']['d_a'][0] = row[3:6] + row[:3] + row[6:]


def _shift(key: str, name: str) -> Any:
    def change(document: dict[str, Any]) -> None:
        document[key][name][0][0][0] += 1e-5

    return change


@pytest.mark.parametrize(
    ('change', 'said'),
    [
        (_shift('pieces', 'A'), '紙版的座標差 1e-05 公釐'),
        (_shift('solids', 'part_a'), '3D的座標差 1e-05 公釐'),
        (
            lambda each: each['marks']['A']['STITCH']['lines'][1][1].__setitem__(1, 2.00001),
            '設計線的位置差 1e-05 公釐（A 的 STITCH）',
        ),
        (
            lambda each: each['marks']['A']['HOLE']['circles'][0].__setitem__(0, 2.00001),
            '設計線的位置差 1e-05 公釐（A 的 HOLE）',
        ),
        (lambda each: each['marks']['A']['STITCH']['lines'].pop(), '設計線的位置差'),
        (lambda each: each['marks']['A']['HOLE']['circles'].pop(), 'A 的 HOLE 兩邊的設計線不是同一批'),
        (
            lambda each: each['marks']['A']['HOLE']['circles'][0].__setitem__(2, 0.6),
            'A 的 HOLE 兩邊的圓對不起來',
        ),
        (
            lambda each: each['marks']['A']['HOLE']['circles'].__setitem__(0, [4.0, 3.0, 1.0]),
            'A 的 HOLE 兩邊的圓對不起來',
        ),
        (lambda each: each['trims']['d_a'][1].__setitem__(2, 1e-4), '細節的 3D 差'),
        (_flipped, '細節的 3D 差'),
        (lambda each: each['trims']['d_a'].pop(), 'd_a 兩邊的三角形不一樣多'),
        (lambda each: each['trims'].pop('d_a'), '有 3D 的細節不一樣'),
        (lambda each: each['rows'][0].update(length_mm=88.3), '零件表 parts.a 的 length_mm'),
        (lambda each: each['marks']['A'].pop('HOLE'), '有設計線的片或種類不一樣'),
        (lambda each: each['marks'].pop('A'), '有設計線的片或種類不一樣'),
        (lambda each: each['rows'][0].update(area_cm2=1.28), '零件表 parts.a 的 area_cm2'),
        (lambda each: each['rows'][0].update(grams=None), '零件表 parts.a 的 grams'),
        (lambda each: each['files'].append('x'), '檔案清單不一樣'),
        (lambda each: each['rows'].pop(), '零件表的列不一樣'),
        (lambda each: each['solids']['part_a'][0].pop(), 'part_a 兩邊的點數不一樣'),
        (
            lambda each: each['faces']['part_a'][0].reverse(),
            '3D的三角形接法不一樣（part_a）：有 2 個只有一邊有，圍起來的不是同一塊範圍',
        ),
        (lambda each: each['faces']['part_a'].pop(), '3D的三角形接法不一樣（part_a）：有 1 個只有一邊有'),
    ],
)
def test_differences_above_the_limit_are_caught(measured: dict[str, Any], change: Any, said: str) -> None:
    other = copy.deepcopy(measured)
    try:
        change(other)
        heard = '\n'.join(parity.compare(measured, other))
    except SystemExit as stopped:
        heard = str(stopped)
    assert said in heard


def test_the_same_solid_points_in_another_order_are_the_same(
    measured: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    """零件的頂點誰先誰後，看幾何函式庫怎麼切：兩種環境的版本不同，同一批點的編號可以不同。"""
    other = copy.deepcopy(measured)
    points = other['solids']['part_a'][0]
    points[1], points[2] = points[2], points[1]
    # 點換了編號而三角形沒有跟著換，就是另一個形狀了：四面體的每一面都翻過來，體積變成負的
    assert '3D的體積差 2（比例，part_a）' in '\n'.join(parity.compare(measured, other))
    other['faces']['part_a'] = [
        [{1: 2, 2: 1}.get(corner, corner) for corner in face] for face in other['faces']['part_a']
    ]
    capsys.readouterr()
    assert parity.compare(measured, other) == []
    assert '1 片的頂點在兩邊排的先後不同（同一批點）：part_a' in capsys.readouterr().out
    # 紙版的外形是一圈，順序就是形狀：對調兩個點要被抓到
    ring = other['pieces']['A'][0]
    ring[1], ring[2] = ring[2], ring[1]
    assert '紙版的座標差' in '\n'.join(parity.compare(measured, other))


def _pyramid(diagonal: int, dip: float = 0.0) -> dict[str, Any]:
    """底面是正方形、很高的角錐。底面的四邊形可以用兩條對角線的任一條分成兩個三角形，它只佔表面的四千分之一。

    ``dip`` 把底面的一個角往下拉，底面就不平了。
    """
    base = [[[0, 2, 1], [0, 3, 2]], [[1, 3, 2], [1, 0, 3]]][diagonal]
    points = [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 1.0, -dip], [0.0, 1.0, 0.0], [0.5, 0.5, 2000.0]]
    return {
        'files': [],
        'findings': [],
        'rows': [],
        'pieces': {'A': [[[0.0, 0.0]]]},
        'solids': {'part_a': [points]},
        'faces': {'part_a': [*base, [0, 1, 4], [1, 2, 4], [2, 3, 4], [3, 0, 4]]},
    }


def test_the_same_patch_split_another_way_is_the_same(capsys: pytest.CaptureFixture[str]) -> None:
    """一個小四邊形用哪一條對角線，各版本的幾何函式庫不同。同一批點、同一塊範圍，不算形狀不同。"""
    assert parity.compare(_pyramid(0), _pyramid(1)) == []
    assert '同一塊範圍分成三角形的分法不同：part_a 4 個（佔表面 0.0002）' in capsys.readouterr().out
    # 那一塊不平的時候，換一條對角線就真的是另一個形狀：用體積抓
    assert '3D的體積差' in '\n'.join(parity.compare(_pyramid(0, dip=0.5), _pyramid(1, dip=0.5)))
    # 零星的小塊才算：分法不同的地方佔了表面的一大片，就不當成同一個形狀
    squat = _pyramid(0), _pyramid(1)
    for each in squat:
        each['solids']['part_a'][0][4][2] = 1.0
    assert '分法不同的地方佔表面的 0.31，門檻是 0.001' in '\n'.join(parity.compare(*squat))


def test_a_point_that_only_one_side_has_is_caught(measured: dict[str, Any]) -> None:
    """不看先後，不等於「每個點附近有點就好」：一邊多出來的點，另一邊沒有，兩個方向都要看。"""
    other = copy.deepcopy(measured)
    other['solids']['part_a'][0][3] = [4.0, 0.0, 1.0]  # 和第二個點重疊，原本的第四個點不見了
    for one, another in ((measured, other), (other, measured)):
        with pytest.raises(SystemExit) as stopped:
            parity.compare(one, another)
        assert '不是同一批點' in str(stopped.value)


def test_parity_tool_says_how_to_use_it(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    assert parity.main([]) == 2
    assert 'measure' in capsys.readouterr().out
    for name, width in (('a', 10.0), ('b', 10.1)):
        document = {
            'files': [],
            'findings': [],
            'rows': [],
            'solids': {'s': [[[0.0, 0.0, 0.0]]]},
            'faces': {'s': []},
        }
        (tmp_path / name).write_text(json.dumps({**document, 'pieces': {'A': [[[width, 0.0]]]}}))
    assert parity.main(['compare', str(tmp_path / 'a'), str(tmp_path / 'a')]) == 0
    assert parity.main(['compare', str(tmp_path / 'a'), str(tmp_path / 'b')]) == 1
