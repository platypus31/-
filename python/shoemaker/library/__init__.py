"""素材包（``library.json``）：讀檔、做出公開的複本、匯出。

素材包是一包可以重複使用的東西，每一筆用同一種卡片表頭描述自己。
欄位的意義與規則見 ``docs/spec/library.md``；檢查在 ``shoemaker.library.check``。
"""

import copy
import json
import shutil
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from shoemaker.shoe import read_json

__all__ = [
    'LAST_PAYLOAD',
    'LIBRARY_FORMAT',
    'PACK_FILE',
    'PAYLOAD_FORMATS',
    'export_public',
    'pack_file',
    'read_pack',
    'to_public',
]

LIBRARY_FORMAT = 'shoemaker.library'
PACK_FILE = 'library.json'
LAST_PAYLOAD = 'shoemaker.last'
# 內容的格式已經定下來的庫。其他庫的內容要用什麼格式還沒決定（見 docs/spec/library.md）。
PAYLOAD_FORMATS = {'last': LAST_PAYLOAD}


def pack_file(path: Path) -> Path:
    """素材包的檔案：給資料夾就是裡面的 ``library.json``，給檔案就是它自己。"""
    return path / PACK_FILE if path.is_dir() else path


def read_pack(path: Path) -> object:
    """讀進一個素材包，還沒有檢查形狀。``path`` 可以是素材包的資料夾或檔案。"""
    return read_json(pack_file(path))


def to_public(pack: Mapping[str, Any]) -> dict[str, Any]:
    """公開的複本：每一筆的 ``private`` 區塊整塊拿掉，整包標成公開。回傳新的一份，不改原來的。

    只處理表頭，和 TypeScript 端的 ``toPublic`` 做同一件事（``fixtures/library/`` 有共用的案例）。
    ``payload`` 指到的內容能不能公開，這裡不判斷。
    """
    public = copy.deepcopy(dict(pack))
    public['visibility'] = 'public'
    for item in public['items']:
        item.pop('private', None)
    return public


def export_public(pack: Mapping[str, Any], folder: Path, out: Path) -> dict[str, Any]:
    """把素材包的公開複本寫到 ``out`` 資料夾，內容一起複製過去，回傳寫出去的那一份。

    ``pack`` 要先通過檢查，``folder`` 是它所在的資料夾。每一筆的內容複製到
    ``payload/<素材代號>/`` 底下，卡片的路徑跟著改；內容沒有變，所以指紋不用動。
    ``out`` 裡已經有東西就不寫，免得把別的檔案和匯出的結果混在一起。
    """
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise ValueError(f'{out.name} 已經有東西了。請給一個空的或還不存在的資料夾')
    public = to_public(pack)
    out.mkdir(parents=True, exist_ok=True)
    for item in public['items']:
        payload = item['payload']
        if payload is None:
            continue
        source = (folder / payload['path']).resolve()
        target = Path('payload') / item['id'] / source.name
        (out / target).parent.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            shutil.copytree(source, out / target)
        else:
            shutil.copyfile(source, out / target)
        payload['path'] = target.as_posix()
    text = json.dumps(public, ensure_ascii=False, indent=2) + '\n'
    (out / PACK_FILE).write_text(text, encoding='utf-8')
    return public
