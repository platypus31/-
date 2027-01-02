"""要交給人的材料包（技術驗證四、五）共用的檢查：讀設計檔、換程序重跑、經過 git 之後位元組變不變。

材料包裡的 PDF 與 DXF 會提交進版本庫，再由專案的擁有者轉交給設計顧問與版師。所以要確認兩件事：
同樣的輸入每次產生的檔都一樣（不然版本控制與比對沒有意義），以及檔案存進 git 再取出來沒有被動過
（版本庫會替文字檔轉換行符號；PDF 與用 CRLF 換行的 DXF 被轉了就壞了）。
"""

from __future__ import annotations

import hashlib
import os
import platform
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from importlib import metadata
from pathlib import Path
from typing import Any

from shoemaker.last import binding_problems
from shoemaker.shoe import read_shoe as read_shoe_file

ROOT = Path(__file__).resolve().parent.parent.parent
HASH_SEEDS = (1, 2, 3)  # 換程序重跑時用的雜湊種子。Python 每次啟動，集合裡字串的順序可能不同


def read_shoe(path: Path, last: Path) -> dict[str, Any]:
    """經由正式的讀取函式讀一份設計檔，並確認它綁定的是這支鞋楦。

    `shoemaker.shoe.read_shoe` 會把舊版本的檔升級到現在的版本、檢查形狀（不對就丟例外）、
    把數字整理成檔案的精度。這裡不看版本號：格式怎麼升級由那邊決定，材料包只用點、線、零件。
    """
    shoe = read_shoe_file(path)
    unbound = binding_problems(shoe, last)
    if unbound:
        raise ValueError(f'{path.name}：' + '；'.join(unbound))
    return shoe


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def versions(*packages: str) -> dict[str, str]:
    """用到的函式庫版本。換了版本，產生的檔可能不再逐位元組相同，記下來才查得到原因。"""
    return {'python': platform.python_version(), **{name: metadata.version(name) for name in packages}}


def rerun(module: str, names: Sequence[str], here: Path, seeds: Sequence[int] = HASH_SEEDS) -> dict[str, Any]:
    """在幾個新的 Python 程序裡把整個產生器重跑一遍，每次用不同的雜湊種子，再和 `here` 裡的檔逐位元組比。

    同一個程序裡寫兩次看不出「換一次啟動就不一樣」的問題（驗證一遇過），所以要換程序。
    產生器要認得 `--out 資料夾`：把檔寫到那裡、不再往下重跑。
    """
    same: dict[str, bool] = dict.fromkeys(names, True)
    for seed in seeds:
        with tempfile.TemporaryDirectory() as folder:
            subprocess.run(
                [sys.executable, '-m', module, '--out', folder],
                check=True,
                cwd=ROOT,
                env={**os.environ, 'PYTHONHASHSEED': str(seed)},
                stdout=subprocess.DEVNULL,
            )
            for name in names:
                same[name] = same[name] and (Path(folder) / name).read_bytes() == (here / name).read_bytes()
    return {'runs': len(seeds), 'hash_seeds': list(seeds), 'same_bytes': same, 'pass': all(same.values())}


def _git(*arguments: str) -> bytes:
    return subprocess.run(['git', *arguments], cwd=ROOT, check=True, capture_output=True).stdout


def git_round_trip(path: Path) -> dict[str, Any]:
    """把檔案照版本庫的規則存成 git 物件，再取出來，和原本的位元組比。

    `git hash-object -w` 存的時候會套用 `.gitattributes`（文字檔的 CRLF 會被換成 LF）；
    `git cat-file blob` 是存進去的樣子，`git cat-file --filters` 是別人取出來會拿到的樣子。兩個都要和原檔相同。
    沒有 git、或不在版本庫裡的時候跳過，不算沒過。
    """
    name = path.resolve().relative_to(ROOT).as_posix()
    try:
        _git('rev-parse', '--git-dir')
    except (OSError, subprocess.CalledProcessError):
        return {'checked': False, 'why': '這裡不是 git 版本庫，或沒有安裝 git', 'pass': True}
    original = path.read_bytes()
    blob = _git('hash-object', '-w', '--', name).decode().strip()
    stored = _git('cat-file', 'blob', blob)
    checked_out = _git('cat-file', '--filters', f'--path={name}', blob)
    attributes = _git('check-attr', 'text', 'eol', '--', name).decode().splitlines()
    return {
        'checked': True,
        'attributes': [line.split(': ', 1)[1] for line in attributes],
        'blob': blob,
        'stored_same_bytes': stored == original,
        'checked_out_same_bytes': checked_out == original,
        'pass': stored == original and checked_out == original,
    }
