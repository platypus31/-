"""零件、材料與鞋款的目錄（``data/catalog/``）。

目錄回答「鞋子上有哪些種類的零件」「材料有哪些類別」「有哪些鞋款、各自要注意什麼」，
以及「零件與素材怎麼分類」（部位、庫別、結構系統）。欄位的意義見 ``docs/spec/catalog.md``。
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from shoemaker.paths import catalog_dir

__all__ = ['CatalogFiles', 'read_files']


@dataclass(frozen=True, slots=True)
class CatalogFiles:
    """目錄的六個檔案，內容是讀進來的 JSON。"""

    manifest: dict[str, Any]
    components: dict[str, Any]
    material_classes: dict[str, Any]
    legacy_aliases: dict[str, Any]
    categories: dict[str, Any]
    library: dict[str, Any]


def _read(path: Path) -> dict[str, Any]:
    document = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(document, dict):
        raise ValueError(f'{path.name} 的最外層要是物件')
    return document


def read_files(folder: Path | None = None) -> CatalogFiles:
    """讀進一個目錄資料夾；不給資料夾就讀專案內建的 ``data/catalog/``。"""
    folder = folder or catalog_dir()
    return CatalogFiles(
        manifest=_read(folder / 'catalog.json'),
        components=_read(folder / 'components.json'),
        material_classes=_read(folder / 'material-classes.json'),
        legacy_aliases=_read(folder / 'legacy-aliases.json'),
        categories=_read(folder / 'categories.json'),
        library=_read(folder / 'library.json'),
    )
