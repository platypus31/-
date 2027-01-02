"""鞋底套件：內容指紋、資料檔的檢查、網格有沒有破洞。

鞋底是開模成型的實體，設計檔只用代號與指紋引用一個套件（決策紀錄 0022）。做法和鞋楦套件（``shoemaker.last``）
相同：一份中繼資料加上旁邊的資料檔。欄位的意義見 ``docs/spec/sole-package.md``；讀成可以放到鞋上的樣子在
``shoemaker.sole.package``。
"""

from pathlib import Path
from typing import Any

import numpy as np

from shoemaker.catalog import CatalogFiles
from shoemaker.formats import shape_problems
from shoemaker.last import content_hash, file_problems
from shoemaker.mesh import closed_problems, signed_volume
from shoemaker.shoe import read_json

__all__ = ['MESH_FORMAT', 'METADATA', 'SOLE_FORMAT', 'fingerprint', 'mesh_problems', 'package_problems']

SOLE_FORMAT = 'shoemaker.sole'
MESH_FORMAT = 'shoemaker.sole-mesh'
METADATA = 'sole.json'


def fingerprint(folder: Path) -> str:
    """整個套件的指紋：``sole.json`` 這個檔的指紋（它記了每個資料檔的指紋）。"""
    return content_hash((folder / METADATA).read_bytes())


def package_problems(folder: Path, catalog: CatalogFiles) -> list[str]:
    """檢查一個鞋底套件的資料夾，回傳問題清單；沒有問題回傳空清單。

    依序看：中繼資料的形狀；每個資料檔都在、指紋都對、沒有多出來的檔；每一層的種類與材料類別在目錄裡、
    網格檔有列在清單裡；每個網格的形狀、三角形的編號、有沒有破洞、是不是朝外。前面的不對就不往下看，
    因為後面的問題多半是同一件事。
    """
    document: Any = read_json(folder / METADATA)
    problems = shape_problems(METADATA, SOLE_FORMAT, document)
    if problems:
        return problems
    problems = file_problems(folder, METADATA, document['files'])
    if not document['layers']:
        problems.append(f'{METADATA} layers：一層都沒有')
    codes = {component['code'] for component in catalog.components['components']}
    classes = {material['id'] for material in catalog.material_classes['classes']}
    listed = {entry['path'] for entry in document['files']}
    used: set[str] = set()
    for layer_id, layer in document['layers'].items():
        at = f'{METADATA} layers.{layer_id}'
        if layer['code'] not in codes:
            problems.append(f'{at}.code：目錄裡沒有 {layer["code"]} 這個零件種類')
        if layer['class'] not in classes:
            problems.append(f'{at}.class：目錄裡沒有 {layer["class"]} 這個材料類別')
        if layer['file'] not in listed:
            problems.append(f'{at}.file：{layer["file"]} 沒有列在 files 裡')
        elif layer['file'] in used:
            problems.append(f'{at}.file：{layer["file"]} 已經是另一層的網格')
        used.add(layer['file'])
    if problems:
        return problems
    for layer in document['layers'].values():
        problems += mesh_problems(layer['file'], read_json(folder / layer['file']))
    return problems


def mesh_problems(label: str, document: Any) -> list[str]:
    """檢查一個網格：形狀、三角形的編號、封閉、朝外。體積與重量只有在封閉又朝外的時候才有意義。"""
    problems = shape_problems(label, MESH_FORMAT, document)
    if problems:
        return problems
    points = np.array(document['points'], dtype=np.float64)
    triangles = np.array(document['triangles'], dtype=np.int64)
    beyond = np.flatnonzero((triangles >= len(points)).any(axis=1))
    if len(beyond):
        return [
            f'{label} triangles.{beyond[0]}：頂點的編號超出範圍（只有 {len(points)} 個頂點，從 0 數），'
            f'這樣的三角形有 {len(beyond)} 個'
        ]
    problems = [f'{label}：{problem}' for problem in closed_problems(triangles)]
    if not problems and signed_volume(points, triangles) <= 0:
        problems = [f'{label}：三角形朝裡面（體積是負的）；從外面看要是逆時針']
    return problems
