#!/usr/bin/env python3
"""發佈前的品牌名掃描。

專案的素材規則：不放品牌、型號、專有技術名稱、廠商名稱、logo。這支工具把專案裡的文字檔
（以及打包好的網頁）對過一遍黑名單 tools/brand_blacklist.txt，命中就以 1 結束。

用法：python3 tools/brand_scan.py                  掃整個專案
      python3 tools/brand_scan.py --require-dist   同上，而且 dist/ 裡一定要有打包好的網頁（CI 用）
      python3 tools/brand_scan.py 檔案 [檔案 …]    只掃指定的檔案

掃的範圍：git 管理的檔案，加上還沒提交、但沒被 .gitignore 排除的檔案，所以新檔案在提交前就會被掃到。
檔名本身也會掃。另外掃 dist/ 底下打包好的網頁（內嵌的圖片資料先剔除）。
不掃內容的：黑名單本身、套件鎖定檔（內容來自套件庫，不是專案自己寫的）、不是文字的檔案。

結束代碼：0 沒有命中；1 有命中；2 沒辦法執行。
"""

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BLACKLIST = ROOT / 'tools' / 'brand_blacklist.txt'
SKIP_CONTENT = {'tools/brand_blacklist.txt', 'package-lock.json', 'uv.lock'}
DATA_URI = re.compile(r'data:[a-z]+/[a-z0-9.+-]+;base64,[A-Za-z0-9+/=]+')

type Hits = dict[str, int]


def load_patterns() -> dict[str, re.Pattern[str]]:
    """黑名單的每個詞各一個比對樣式。英數的詞前後不能緊接英文字母，中文的詞只要出現就算。"""
    words = [line.strip().lower() for line in BLACKLIST.read_text(encoding='utf-8').splitlines()]
    patterns = {}
    for word in filter(None, words):
        ascii_word = re.fullmatch(r'[a-z0-9 .\-]+', word) is not None
        patterns[word] = re.compile(
            rf'(?<![a-z]){re.escape(word)}(?![a-z])' if ascii_word else re.escape(word)
        )
    return patterns


def count_hits(text: str, patterns: dict[str, re.Pattern[str]]) -> Hits:
    text = DATA_URI.sub('', text).lower()
    counts = {word: len(pattern.findall(text)) for word, pattern in patterns.items()}
    return {word: count for word, count in counts.items() if count}


def read_text(path: Path) -> str | None:
    """文字檔的內容；不是文字檔（圖片、3D 檔）回傳 None。"""
    try:
        return path.read_text(encoding='utf-8')
    except UnicodeDecodeError:
        return None


def project_files() -> list[Path]:
    listing = subprocess.run(
        ['git', 'ls-files', '--cached', '--others', '--exclude-standard', '-z'],
        cwd=ROOT,
        capture_output=True,
        check=True,
    )
    names = [name for name in listing.stdout.decode('utf-8').split('\0') if name]
    # 已經刪掉但還沒提交的檔案也會被列出來，略過
    return [ROOT / name for name in names if (ROOT / name).is_file()]


def label(path: Path) -> str:
    return path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else str(path)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description='品牌名掃描')
    parser.add_argument('files', nargs='*', type=Path, help='只掃這些檔案（不給就掃整個專案）')
    parser.add_argument('--require-dist', action='store_true', help='dist/ 裡沒有打包好的網頁就算失敗')
    args = parser.parse_args(argv)

    patterns = load_patterns()
    if args.files:
        files = [path.resolve() for path in args.files]
        missing = [str(path) for path in files if not path.is_file()]
        if missing:
            print(f'找不到檔案：{"、".join(missing)}', file=sys.stderr)
            return 2
        built: list[Path] = []
    else:
        files = project_files()
        built = sorted((ROOT / 'dist').rglob('*.html'))
        if args.require_dist and not built:
            print('dist/ 裡沒有打包好的網頁，請先執行 npm run build', file=sys.stderr)
            return 2

    hits: dict[str, Hits] = {}
    names_only = 0
    for path in [*files, *built]:
        name = label(path)
        found = count_hits(name, patterns)
        text = None if name in SKIP_CONTENT else read_text(path)
        if text is None:
            names_only += 1
        else:
            for word, count in count_hits(text, patterns).items():
                found[word] = found.get(word, 0) + count
        if found:
            hits[name] = found

    scope = (
        f'掃了 {len(files) + len(built)} 個檔案（其中打包好的網頁 {len(built)} 個；{names_only} 個只掃檔名）'
    )
    if not args.files and not built:
        scope += '；dist/ 還沒打包，這次沒有掃到打包結果'
    print(f'{scope}，品牌名命中 {len(hits)} 個檔案')
    for name, found in hits.items():
        print(f'  - {name}：' + '、'.join(f'{word} ×{count}' for word, count in found.items()))
    return 1 if hits else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
