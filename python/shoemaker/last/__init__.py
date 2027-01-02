"""鞋楦套件：內容指紋、資料檔的檢查、設計檔綁定的是不是這一支。

這裡只看「這個資料夾是不是一個完整、沒被動過的套件」，不看資料檔的內容（網格與地圖的格式還沒定）。
欄位的意義見 ``docs/spec/last-package.md``。
"""

import hashlib
from pathlib import Path
from typing import Any

from shoemaker.formats import shape_problems
from shoemaker.shoe import read_json

__all__ = [
    'LAST_FORMAT',
    'METADATA',
    'binding_problems',
    'content_hash',
    'file_problems',
    'fingerprint',
    'package_problems',
]

LAST_FORMAT = 'shoemaker.last'
METADATA = 'last.json'


def content_hash(data: bytes) -> str:
    """內容指紋的寫法：``sha256:`` 加上 64 個十六進位字元。"""
    return f'sha256:{hashlib.sha256(data).hexdigest()}'


def fingerprint(folder: Path) -> str:
    """整個套件的指紋：``last.json`` 這個檔的指紋（它記了每個資料檔的指紋）。"""
    return content_hash((folder / METADATA).read_bytes())


def package_problems(folder: Path) -> list[str]:
    """檢查一個鞋楦套件的資料夾，回傳問題清單；沒有問題回傳空清單。

    形狀不對就先回報形狀的問題，不往下檢查。形狀沒問題時，清單裡的每個資料檔都要在、指紋要對，
    資料夾裡也不能有清單沒列的檔：多出來的檔不在指紋的保護範圍內，改了也不會被發現。
    """
    document: Any = read_json(folder / METADATA)
    problems = shape_problems(METADATA, LAST_FORMAT, document)
    if problems:
        return problems
    return file_problems(folder, METADATA, document['files'])


def file_problems(folder: Path, metadata: str, files: list[dict[str, Any]]) -> list[str]:
    """清單列的檔都在、指紋都對、沒有多出來的檔。鞋楦與鞋底套件用同一套規則；``metadata`` 是中繼資料的檔名。"""
    problems = []
    listed = {metadata}
    for entry in files:
        name: str = entry['path']
        if name in listed:
            problems.append(f'{metadata} files：{name} 列了不只一次')
            continue
        listed.add(name)
        path = folder / name
        if not path.is_file():
            problems.append(f'{name}：清單裡有，資料夾裡沒有這個檔')
        elif content_hash(path.read_bytes()) != entry['hash']:
            problems.append(f'{name}：內容和清單記的指紋不一樣（檔案被改過，或清單沒有跟著更新）')
    present = {path.relative_to(folder).as_posix() for path in folder.rglob('*') if path.is_file()}
    problems += [f'{name}：資料夾裡有，清單裡沒有列' for name in sorted(present - listed)]
    return problems


def binding_problems(shoe: dict[str, Any], folder: Path) -> list[str]:
    """設計檔綁定的是不是這個資料夾裡的鞋楦。``shoe`` 要先檢查過形狀。"""
    last: Any = read_json(folder / METADATA)
    bound = shoe['last']
    if not isinstance(last, dict) or bound['id'] != last.get('id'):
        found = last.get('id') if isinstance(last, dict) else None
        return [f'綁定的鞋楦是 {bound["id"]}，這個資料夾裡的是 {found}']
    if bound['hash'] != fingerprint(folder):
        return [
            f'綁定的是 {bound["id"]} 的另一個版本（指紋不一樣）。'
            '鞋楦套件換過了，地圖可能不同；設計要用明確的轉換轉過去，不能直接沿用'
        ]
    return []
