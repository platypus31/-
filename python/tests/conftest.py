"""各測試共用的準備。"""

import copy
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from shoemaker.catalog import CatalogFiles, read_files
from shoemaker.paths import catalog_dir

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
