"""讀成品包：哪一雙鞋、哪一腳、3D 檔在哪、每一樣東西是什麼材料。

只用標準函式庫：拿到成品包的資料夾就能讀，不需要製成核心。
"""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

__all__ = ['GLB', 'ROWS', 'VERSION', 'Item', 'Pack', 'PackError', 'read_pack']

VERSION = 0
"""讀得懂的成品包版本（``manifest.json`` 的 ``version``）。"""

GLB, ROWS = '3d/shoe.glb', 'bom.json'
"""這一層用到的兩個檔。"""


class PackError(Exception):
    """成品包不能用。``code`` 給程式認，``str()`` 是給人看的說明。"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True, slots=True)
class Item:
    """零件表的一列裡，這一層用得到的部分。"""

    source: str
    """設計檔裡的代號；3D 檔的節點用它認是哪一列。"""
    kind: str
    name: str
    material_class: str | None


@dataclass(frozen=True, slots=True)
class Pack:
    folder: Path
    glb: Path
    shoe: str
    """設計檔的代號。"""
    revision: int
    colorway: str | None
    foot: str
    """``left`` 或 ``right``：決定從哪一邊看是外側。"""
    size: str | None
    glb_hash: str
    items: dict[str, Item]
    """鍵是 ``Item.source``。"""


def read_pack(folder: Path) -> Pack:
    """讀一個成品包的資料夾。缺檔、不是成品包、版本太新、檔案和清單記的不一樣，都丟 ``PackError``。"""
    if not folder.is_dir():
        raise PackError('pack-not-found', f'找不到成品包的資料夾：{folder}')
    manifest = _json(folder / 'manifest.json', 'manifest-missing', 'manifest-unreadable')
    if not isinstance(manifest, dict) or manifest.get('format') != 'shoemaker.pack':
        raise PackError(
            'not-a-pack', f'{folder / "manifest.json"} 不是成品包的清單（format 應為 shoemaker.pack）'
        )
    version = manifest.get('version')
    if not isinstance(version, int) or isinstance(version, bool) or version < 0:
        raise PackError('not-a-pack', f'成品包的版本應為整數，現在是 {version!r}')
    if version > VERSION:
        raise PackError(
            'pack-too-new',
            f'這個成品包是第 {version} 版，這支程式只讀得懂到第 {VERSION} 版；請更新程式',
        )
    try:
        outputs = {entry['path']: entry['hash'] for entry in manifest['outputs']}
        shoe, patterns = manifest['shoe'], manifest['patterns']
        pack = Pack(
            folder=folder,
            glb=folder / GLB,
            shoe=str(shoe['id']),
            revision=int(shoe['revision']),
            colorway=manifest.get('colorway'),
            foot=str(patterns['foot']),
            size=patterns.get('size'),
            glb_hash=str(outputs.get(GLB, '')),
            items={},
        )
    except (KeyError, TypeError, ValueError) as error:
        raise PackError('manifest-unreadable', f'成品包的清單少了欄位或寫法不對：{error!r}') from error
    if pack.foot not in ('left', 'right'):
        raise PackError('manifest-unreadable', f'清單裡的「哪一腳」應為 left 或 right，現在是 {pack.foot!r}')
    for name in (GLB, ROWS):
        if name not in outputs:
            raise PackError('pack-file-missing', f'成品包的清單裡沒有 {name}')
        path = folder / name
        if not path.is_file():
            raise PackError('pack-file-missing', f'成品包裡少了 {name}')
        found = 'sha256:' + hashlib.sha256(path.read_bytes()).hexdigest()
        if found != outputs[name]:
            raise PackError(
                'pack-file-changed',
                f'{name} 和清單記的不一樣：成品包做好之後被改過，或是沒有複製完整。請重新產生成品包',
            )
    rows = _json(folder / ROWS, 'pack-file-missing', 'bom-unreadable')
    try:
        for row in rows['rows']:
            item = Item(str(row['source']), str(row['kind']), str(row['name']), row.get('material_class'))
            pack.items[item.source] = item
    except (KeyError, TypeError) as error:
        raise PackError('bom-unreadable', f'零件表（{ROWS}）少了欄位或寫法不對：{error!r}') from error
    return pack


def _json(path: Path, missing: str, unreadable: str) -> Any:
    if not path.is_file():
        raise PackError(missing, f'找不到 {path}')
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise PackError(unreadable, f'{path} 讀不懂：{error}') from error
