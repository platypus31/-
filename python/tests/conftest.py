"""各測試共用的準備。"""

import copy
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from shoemaker.catalog import CatalogFiles, read_files
from shoemaker.last.charts import Chart, DatumLine, LastCharts, load, with_upper_normals
from shoemaker.mesh import closed_problems, signed_volume, vertex_normals
from shoemaker.paths import catalog_dir, repo_root
from shoemaker.shoe import read_shoe
from shoemaker.shoe.space import LastSpace

type Mutation = Callable[[dict[str, Any]], object]

FILE_FIELDS = {
    'catalog.json': 'manifest',
    'components.json': 'components',
    'material-classes.json': 'material_classes',
    'legacy-aliases.json': 'legacy_aliases',
    'categories.json': 'categories',
    'library.json': 'library',
}


@pytest.fixture(scope='session')
def builtin_catalog() -> CatalogFiles:
    """專案內建的目錄。測試不可以改它；要改請用 ``broken_catalog``。"""
    return read_files()


@pytest.fixture
def broken_catalog(builtin_catalog: CatalogFiles) -> Callable[[str, Mutation], CatalogFiles]:
    """複製一份內建目錄，把其中一個檔案改壞。"""

    def make(file_name: str, mutate: Mutation) -> CatalogFiles:
        files = copy.deepcopy(builtin_catalog)
        mutate(getattr(files, FILE_FIELDS[file_name]))
        return files

    return make


@pytest.fixture
def catalog_copy(tmp_path: Path) -> Path:
    """內建目錄在暫存資料夾的一份複本，給需要真的讀檔的測試用。"""
    folder = tmp_path / 'catalog'
    shutil.copytree(catalog_dir(), folder)
    return folder


@pytest.fixture(scope='session')
def runner() -> LastSpace:
    """示範慢跑鞋放在它的鞋楦上：真的、彎的零件。只讀設計檔這份資料，不引用 ``spikes/`` 的程式。"""
    shoe = read_shoe(repo_root() / 'spikes' / 's10_realism' / 'runner.shoe.json')
    return LastSpace(load(repo_root() / 'data' / 'lasts' / 'demo-c'), shoe)


PAPER_X = (0.0, 10.0, 25.0, 40.0, 50.0, 70.0, 100.0)
PAPER_Y = (0.0, 10.0, 30.0, 40.0)
PAPER_T = (0.0, 0.5, 5 / 6, 1.0)


@pytest.fixture(scope='session')
def paper_last() -> LastCharts:
    """一支「紙盒鞋楦」：每個位置都手算得出來。

    兩張地圖都是 100×40 的長方形，在 x = 50 折一下立起來，兩張的左右兩邊相接，圍成一個菱形的筒：

    - 地圖上的 (x, y) 在 3D 是 (0.8x, y, ±0.6x)（x 不超過 50）或 (0.8x, y, ±0.6(100 − x))；
      外側是正的、內側是負的。折紙不伸縮，所以地圖上的長度與面積就是 3D 的長度與面積。
    - 左邊是前中線、右邊是後中線。比例 t 是 0、0.5、1 的地方高度是 0、10、40，
      中間照比例：t 刻意不等於長度的比例。
    - 下緣是兩條楦底線，t = x ÷ 100。
    - x 在 10 到 40 之間（上下都到底），四周的鞋面三角形都在同一個平面上，法線就是 (∓0.6, 0, ±0.8)
      那一個方向：那一塊長出來的厚度也算得出精確的體積，碰到楦底線與統口的零件也一樣。
    - 內側的地圖是鏡射的（在地圖上逆時針的三角形，從外面看是順時針），和真的鞋楦套件一樣。
    """
    columns, rows = len(PAPER_X), len(PAPER_Y)
    flat = np.array([(x, y) for y in PAPER_Y for x in PAPER_X])
    depth = 0.6 * np.minimum(flat[:, 0], 100 - flat[:, 0])
    lateral = np.column_stack([0.8 * flat[:, 0], flat[:, 1], depth])
    medial = lateral * [1, 1, -1]
    # 兩張地圖共用左右兩邊的頂點：內側的那一份改用外側的編號
    own = np.arange(len(flat))
    border = (flat[:, 0] == 0) | (flat[:, 0] == 100)
    both = np.concatenate([own, np.where(border, own, own + len(flat))])
    used, packed = np.unique(both, return_inverse=True)
    ids = {'lateral': packed[: len(flat)], 'medial': packed[len(flat) :]}
    vertices = np.vstack([lateral, medial])[used]

    cells = []
    for row in range(rows - 1):
        for column in range(columns - 1):
            a = row * columns + column
            cells += [(a, a + 1, a + columns + 1), (a, a + columns + 1, a + columns)]
    triangles = np.array(cells, dtype=np.int64)
    # 上下兩個開口用左右相對的頂點橫著接起來，整支才是封閉的（前後兩端左右是同一個頂點，只剩一個三角形）
    caps: list[tuple[int, ...]] = []
    for row in (0, rows - 1):
        level = slice(row * columns, (row + 1) * columns)
        near, far = ids['lateral'][level].tolist(), ids['medial'][level].tolist()
        for k in range(columns - 1):
            halves = [(near[k], near[k + 1], far[k + 1]), (near[k], far[k + 1], far[k])]
            strip = [corners for corners in halves if len(set(corners)) == 3]
            caps += strip if row else [corners[::-1] for corners in strip]
    whole = np.vstack([ids['lateral'][triangles], ids['medial'][triangles][:, ::-1], np.array(caps)])
    assert closed_problems(whole) == []
    assert signed_volume(vertices, whole) == pytest.approx(80 * 60 / 2 * 40)
    normals = vertex_normals(vertices, whole)

    left = np.arange(rows) * columns
    bottom = np.arange(columns)
    along_foot = [x / 100 for x in PAPER_X]
    lines = {
        'front-center': (ids['lateral'][left], PAPER_T),
        'back-center': (ids['lateral'][left + columns - 1], PAPER_T),
        'feather-lateral': (ids['lateral'][bottom], along_foot),
        'feather-medial': (ids['medial'][bottom], along_foot),
    }
    return LastCharts(
        last_id='last_paper',
        fingerprint='sha256:' + '0' * 64,
        template='upper',
        foot='right',
        size='EU 42',
        vertices=vertices,
        triangles=whole,
        normals=normals,
        charts=with_upper_normals(
            {
                name: Chart(name, mine, triangles, vertices[mine], normals[mine], flat, flat / 100)
                for name, mine in ids.items()
            },
            vertices,
            whole,
        ),
        lines={
            name: DatumLine(name, mine, np.array(t, dtype=np.float64), vertices[mine])
            for name, (mine, t) in lines.items()
        },
        landmarks={},
    )
