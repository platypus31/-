"""指令列入口：``shoemaker <指令>``。

結束代碼：0 沒有問題；1 檢查出問題；2 沒辦法執行（參數不對、檔案讀不到）。
"""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from shoemaker import __version__
from shoemaker.catalog import CatalogFiles, read_files
from shoemaker.catalog.check import check, summary
from shoemaker.catalog.review import build
from shoemaker.last import binding_problems, fingerprint, package_problems
from shoemaker.paths import repo_root
from shoemaker.shared import diagnostic_kinds
from shoemaker.shoe import normalize, read_json, shoe_shape_problems
from shoemaker.shoe.check import describe, diagnose

SEVERITY_NAMES = {'error': '錯誤', 'warning': '警告'}


def _catalog_check(files: CatalogFiles) -> int:
    problems = check(files)
    print(f'{summary(files)}，問題 {len(problems)} 個')
    for problem in problems:
        print('  -', problem)
    return 1 if problems else 0


def _catalog_review(files: CatalogFiles, output: Path, *, check_only: bool) -> int:
    problems = check(files)
    if problems:
        print(
            f'目錄有 {len(problems)} 個問題，要先修好才能產生審核清單。請執行 shoemaker catalog check 看內容。'
        )
        return 1
    text = build(files)
    if check_only:
        current = output.read_text(encoding='utf-8') if output.is_file() else ''
        if current != text:
            print(
                f'{output.name} 和目錄資料不一致，請執行 shoemaker catalog review 重新產生，並把結果一起提交。'
            )
            return 1
        print(f'{output.name} 是最新的')
        return 0
    output.write_text(text, encoding='utf-8')
    print(f'已產生 {output.name}（{len(text.splitlines())} 行）')
    return 0


def _last_check(folders: Sequence[Path]) -> int:
    """檢查鞋楦套件的資料夾：中繼資料的形狀、每個資料檔的指紋、有沒有清單沒列的檔。"""
    failed = False
    for folder in folders:
        problems = package_problems(folder)
        failed = failed or bool(problems)
        if problems:
            print(f'{folder.name}：問題 {len(problems)} 個')
            for problem in problems:
                print('  -', problem)
        else:
            print(f'{folder.name}：沒有問題，指紋 {fingerprint(folder)}')
    return 1 if failed else 0


def _shoe_check(paths: Sequence[Path], files: CatalogFiles, last: Path | None) -> int:
    """檢查設計檔。形狀不對、綁定的鞋楦不對、或有「錯誤」等級的診斷就算沒過；只有「警告」不算。"""
    failed = False
    for path in paths:
        document = read_json(path)
        problems = shoe_shape_problems(path.name, document)
        if problems:
            failed = True
            print(f'{path.name}：格式不對，問題 {len(problems)} 個')
            for problem in problems:
                print('  -', problem)
            continue
        shoe = normalize(document)
        unbound = binding_problems(shoe, last) if last is not None else []
        if unbound:
            failed = True
            print(f'{path.name}：鞋楦對不上')
            for problem in unbound:
                print('  -', problem)
            continue
        found = diagnose(shoe, files)
        kinds = diagnostic_kinds()
        counts = {
            severity: sum(kinds[diagnostic.code].severity == severity for diagnostic in found)
            for severity in SEVERITY_NAMES
        }
        failed = failed or counts['error'] > 0
        print(
            f'{path.name}：' + '、'.join(f'{SEVERITY_NAMES[key]} {count} 個' for key, count in counts.items())
        )
        for diagnostic in found:
            print(f'  - {SEVERITY_NAMES[kinds[diagnostic.code].severity]} {describe(diagnostic)}')
    return 1 if failed else 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog='shoemaker', description='製鞋匠的製成核心。')
    parser.add_argument('--version', action='version', version=f'shoemaker {__version__}')
    commands = parser.add_subparsers(dest='command', required=True, metavar='指令')

    catalog = commands.add_parser('catalog', help='零件與材料目錄')
    actions = catalog.add_subparsers(dest='action', required=True, metavar='動作')
    folder_help = '目錄資料夾（預設是專案的 data/catalog/）'

    check_parser = actions.add_parser('check', help='檢查目錄資料的形狀與規則')
    check_parser.add_argument('--dir', type=Path, default=None, help=folder_help)

    review_parser = actions.add_parser('review', help='產生給設計顧問確認的審核清單')
    review_parser.add_argument('--dir', type=Path, default=None, help=folder_help)
    review_parser.add_argument(
        '--output', type=Path, default=None, help='輸出檔（預設是 docs/catalog-review.md）'
    )
    review_parser.add_argument('--check', action='store_true', help='只檢查清單是不是最新的，不寫檔')

    shoe = commands.add_parser('shoe', help='設計檔（.shoe.json）')
    shoe_actions = shoe.add_subparsers(dest='action', required=True, metavar='動作')
    shoe_check = shoe_actions.add_parser('check', help='檢查設計檔的形狀，並列出診斷')
    shoe_check.add_argument('files', type=Path, nargs='+', metavar='檔案', help='要檢查的設計檔')
    shoe_check.add_argument('--catalog', type=Path, default=None, dest='dir', help=folder_help)
    shoe_check.add_argument(
        '--last',
        type=Path,
        default=None,
        metavar='DIR',
        help='鞋楦套件的資料夾。給了就檢查設計檔綁定的是不是這一支（代號與指紋）',
    )

    last = commands.add_parser('last', help='鞋楦套件')
    last_actions = last.add_subparsers(dest='action', required=True, metavar='動作')
    last_check = last_actions.add_parser('check', help='檢查套件的中繼資料與每個資料檔的指紋')
    last_check.add_argument('folders', type=Path, nargs='+', metavar='資料夾', help='鞋楦套件的資料夾')
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == 'last':
            return _last_check(args.folders)
        files = read_files(args.dir)
        if args.command == 'shoe':
            return _shoe_check(args.files, files, args.last)
        if args.action == 'check':
            return _catalog_check(files)
        output = args.output or repo_root() / 'docs' / 'catalog-review.md'
        return _catalog_review(files, output, check_only=args.check)
    except (OSError, json.JSONDecodeError, ValueError) as error:
        # 檔案讀不到、不是合法的 JSON：說清楚是哪個檔，不丟一長串追蹤訊息
        print(f'沒辦法執行：{error}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
