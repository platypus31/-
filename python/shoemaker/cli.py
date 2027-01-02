"""指令列入口：``shoemaker <指令>``。

結束代碼：0 沒有問題；1 檢查出問題；2 沒辦法執行（參數不對、檔案讀不到）。
"""

import argparse
import datetime
import json
import shutil
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from shoemaker import __version__
from shoemaker import sole as sole_package
from shoemaker.catalog import CatalogFiles, read_files
from shoemaker.catalog.check import check, summary
from shoemaker.catalog.review import build
from shoemaker.last import binding_problems, content_hash, fingerprint, package_problems
from shoemaker.last.charts import load as load_last
from shoemaker.library import check as library_check
from shoemaker.library import export_public, pack_file, read_pack
from shoemaker.library import overview as library_overview
from shoemaker.pack.build import build_pack
from shoemaker.paths import lasts_dir, repo_root, soles_dir, starter_pack_dir
from shoemaker.shared import diagnostic_kinds
from shoemaker.shoe import normalize, read_json, read_shoe, shoe_shape_problems, upgrade_shoe
from shoemaker.shoe.check import describe, diagnose
from shoemaker.sole.package import load as load_sole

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
    return _written(output, build(files), '目錄資料', 'shoemaker catalog review', check_only=check_only)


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


def _sole_check(folders: Sequence[Path], files: CatalogFiles) -> int:
    """檢查鞋底套件：中繼資料、每個檔的指紋、引用的代號，以及每一層的網格是不是封閉。"""
    failed = False
    for folder in folders:
        problems = sole_package.package_problems(folder, files)
        failed = failed or bool(problems)
        if problems:
            print(f'{folder.name}：問題 {len(problems)} 個')
            for problem in problems:
                print('  -', problem)
        else:
            print(f'{folder.name}：沒有問題，指紋 {sole_package.fingerprint(folder)}')
    return 1 if failed else 0


def _written(output: Path, text: str, source: str, hint: str, *, check_only: bool) -> int:
    """寫出一份由資料產生的文件；``check_only`` 時只比對現有的檔是不是最新的。"""
    if check_only:
        current = output.read_text(encoding='utf-8') if output.is_file() else ''
        if current != text:
            print(f'{output.name} 和{source}不一致，請執行 {hint} 重新產生，並把結果一起提交。')
            return 1
        print(f'{output.name} 是最新的')
        return 0
    output.write_text(text, encoding='utf-8')
    print(f'已產生 {output.name}（{len(text.splitlines())} 行）')
    return 0


def _pack_problems(path: Path, files: CatalogFiles) -> tuple[object, list[str]]:
    """讀一個素材包並檢查。``path`` 可以是素材包的資料夾或檔案。"""
    document = read_pack(path)
    return document, library_check.check(document, pack_file(path).parent, files)


def _library_check(paths: Sequence[Path], files: CatalogFiles) -> int:
    """檢查素材包：形狀、表頭引用的代號在不在目錄裡、內容的指紋對不對。"""
    failed = False
    for path in paths:
        document, problems = _pack_problems(path, files)
        failed = failed or bool(problems)
        print(f'{library_check.summary(document)}，問題 {len(problems)} 個')
        for problem in problems:
            print('  -', problem)
    return 1 if failed else 0


def _library_ready(path: Path, files: CatalogFiles, what: str) -> Any | None:
    """目錄與素材包都沒有問題才往下做；有問題就說明並回傳 ``None``。"""
    if check(files):
        print(f'目錄有問題，要先修好才能{what}。請執行 shoemaker catalog check 看內容。')
        return None
    document, problems = _pack_problems(path, files)
    if problems:
        print(f'素材包有 {len(problems)} 個問題，要先修好才能{what}。請執行 shoemaker library check 看內容。')
        return None
    return document


def _library_export(source: Path, out: Path, files: CatalogFiles) -> int:
    """把素材包的公開複本寫到另一個資料夾：拿掉每一筆的 private 區塊，內容一起複製過去。"""
    pack = _library_ready(source, files, '匯出')
    if pack is None:
        return 1
    public = export_public(pack, pack_file(source).parent, out)
    problems = library_check.check(public, out, files, root=out)
    print(f'已匯出到 {out.name}：{library_check.summary(public)}，問題 {len(problems)} 個')
    for problem in problems:
        print('  -', problem)
    sensitive = [item['name']['zh'] for item in public['items'] if item['origin'] in ('measured', 'supplier')]
    if sensitive:
        print(
            f'注意：有 {len(sensitive)} 筆素材的來源是量測或供應商（{"、".join(sensitive)}）。'
            '匯出只拿掉 private 區塊，不判斷內容本身能不能公開；公開之前請自己確認。'
        )
    return 1 if problems else 0


def _may_be_committed(path: Path) -> bool:
    """這個位置是不是在專案裡、又不在 ``private/`` 底下：也就是寫在這裡的東西可能被提交出去。"""
    root = repo_root().resolve()
    place = path.resolve()
    return place.is_relative_to(root) and not place.is_relative_to(root / 'private')


def _library_overview(pack: Path, files: CatalogFiles, output: Path | None, *, check_only: bool) -> int:
    """產生素材庫總覽。沒有指定輸出檔時寫到專案的 ``docs/library-overview.md``。

    私有素材包的總覽會列出每一筆素材的名稱，所以不能寫到專案裡會被提交的地方：預設的輸出檔是
    公開的文件，直接蓋過去的話，下一次提交就把私有的內容帶出去了。只檢查（``check_only``）時也一樣擋，
    不然會拿私有的總覽去和公開的文件比，說它「不一致、請重新產生」，等於叫人去蓋掉它。
    """
    document = _library_ready(pack, files, '產生總覽')
    if document is None:
        return 1
    public = repo_root() / 'docs' / 'library-overview.md'
    if document['visibility'] != 'public' and _may_be_committed(output or public):
        where = (
            '預設的輸出檔 docs/library-overview.md 是公開的文件'
            if output is None
            else f'{output.name} 在專案裡'
        )
        print(f'這是私有的素材包，它的總覽不能寫進會被提交的地方（{where}）。')
        print('請用 --output 指定 private/ 底下或專案以外的位置。')
        return 1
    output = output or public
    text = library_overview.build(files, document)
    return _written(output, text, '目錄與素材包的資料', 'shoemaker library overview', check_only=check_only)


def _shoe_check(paths: Sequence[Path], files: CatalogFiles, last: Path | None) -> int:
    """檢查設計檔。形狀不對、綁定的鞋楦不對、或有「錯誤」等級的診斷就算沒過；只有「警告」不算。

    舊版本的檔先升級成現在的版本再檢查（和讀檔時一樣），所以升級前的檔可以直接拿來檢查。
    """
    failed = False
    for path in paths:
        document = upgrade_shoe(read_json(path))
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


def _bound_package(root: Path, metadata: str, bound: dict[str, str]) -> Path | None:
    """在專案內建的套件裡找設計檔引用的那一個。

    代號與指紋都對的優先；只有代號對的也回傳，讓製成前的診斷去說「是另一個版本」，比「找不到」清楚。
    """
    same_id = None
    for path in sorted(root.glob(f'*/{metadata}')):
        document = read_json(path)
        if isinstance(document, dict) and document.get('id') == bound['id']:
            if content_hash(path.read_bytes()) == bound['hash']:
                return path.parent
            same_id = same_id or path.parent
    return same_id


def _pack(
    path: Path,
    out: Path,
    files: CatalogFiles,
    *,
    last: Path | None,
    sole: Path | None,
    colorway: str | None,
    date: str | None,
) -> int:
    """從設計檔做出成品包。有「錯誤」就不寫任何檔，以 1 結束；只有警告時照樣做，以 0 結束。"""
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise ValueError(f'{out} 已經有東西了。請給一個空的或還不存在的資料夾，才不會和舊的成品包混在一起')
    shoe = read_shoe(path)
    last = last or _bound_package(lasts_dir(), 'last.json', shoe['last'])
    if last is None:
        raise ValueError(f'專案裡沒有設計綁定的鞋楦 {shoe["last"]["id"]}，請用 --last 指定它的資料夾')
    if sole is None and 'sole' in shoe:
        sole = _bound_package(soles_dir(), sole_package.METADATA, shoe['sole'])
    made = build_pack(
        shoe,
        load_last(last),
        files,
        source=path.read_bytes(),
        source_name=path.name,
        sole=load_sole(sole, files) if sole is not None else None,
        colorway=colorway,
        date=date,
    )
    for finding in made.checked.findings:
        where = f'{finding.at}：' if finding.at else ''
        print(f'  - {SEVERITY_NAMES[finding.severity]} {where}{finding.message}［{finding.code}］')
    if not made.files:
        print(f'{path.name}：有錯誤，沒有做出成品包')
        return 1
    _write_all(out, made.files)
    print(f'{path.name}：成品包在 {out}，{len(made.files)} 個檔。先看裡面的 README.txt')
    return 0


PARTIAL = '.partial'
"""寫到一半的成品包暫放的資料夾（在輸出資料夾裡面）。"""


def _write_all(out: Path, files: Mapping[str, bytes]) -> None:
    """每個檔都寫成功，成品包才出現在 ``out``。

    先寫到 ``out`` 裡面的暫存資料夾，全部寫完再搬出來（同一個磁碟上搬動不用再寫一次內容）。
    寫到一半失敗（磁碟滿了、沒有權限）就把暫存資料夾刪掉：少幾個檔、或有一個檔被截斷的成品包
    看起來像完整的，比沒有更糟（決策紀錄 0032）。
    """
    created = not out.exists()
    staging = out / PARTIAL
    try:
        staging.mkdir(parents=True)
        for name, content in files.items():
            target = staging / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        for child in sorted(staging.iterdir()):
            child.replace(out / child.name)
        staging.rmdir()
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        if created and out.is_dir() and not any(out.iterdir()):
            out.rmdir()
        raise


def _date(text: str) -> str:
    try:
        return datetime.date.fromisoformat(text).isoformat()
    except ValueError as error:
        raise argparse.ArgumentTypeError(f'日期要寫成 2027-01-31 的樣子，收到 {text}') from error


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

    pack = commands.add_parser('pack', help='從設計檔做出成品包：紙版、零件表、3D')
    pack.add_argument('file', type=Path, metavar='設計檔', help='要做的設計檔（.shoe.json）')
    pack.add_argument('--out', type=Path, required=True, metavar='DIR', help='空的或還不存在的資料夾')
    pack.add_argument('--colorway', default=None, metavar='代號', help='用哪一個配色方案（預設是第一個）')
    pack.add_argument(
        '--last', type=Path, default=None, metavar='DIR', help='鞋楦套件（預設在專案的 data/lasts/ 裡找）'
    )
    pack.add_argument(
        '--sole', type=Path, default=None, metavar='DIR', help='鞋底套件（預設在專案的 data/soles/ 裡找）'
    )
    pack.add_argument(
        '--date',
        type=_date,
        default=None,
        metavar='YYYY-MM-DD',
        help='寫進清單的日期。不給就不寫：同樣的輸入才會得到一模一樣的檔',
    )
    pack.add_argument('--catalog', type=Path, default=None, dest='dir', help=folder_help)

    last = commands.add_parser('last', help='鞋楦套件')
    last_actions = last.add_subparsers(dest='action', required=True, metavar='動作')
    last_check = last_actions.add_parser('check', help='檢查套件的中繼資料與每個資料檔的指紋')
    last_check.add_argument('folders', type=Path, nargs='+', metavar='資料夾', help='鞋楦套件的資料夾')

    sole = commands.add_parser('sole', help='鞋底套件')
    sole_actions = sole.add_subparsers(dest='action', required=True, metavar='動作')
    sole_check = sole_actions.add_parser(
        'check', help='檢查套件的中繼資料、每個資料檔的指紋，以及網格有沒有破洞'
    )
    sole_check.add_argument('folders', type=Path, nargs='+', metavar='資料夾', help='鞋底套件的資料夾')
    sole_check.add_argument('--catalog', type=Path, default=None, dest='dir', help=folder_help)

    library = commands.add_parser('library', help='素材包')
    library_actions = library.add_subparsers(dest='action', required=True, metavar='動作')
    pack_help = '素材包的資料夾（讀裡面的 library.json），或素材包的檔案'
    library_check_parser = library_actions.add_parser(
        'check', help='檢查素材包的形狀、引用的代號與內容的指紋'
    )
    library_check_parser.add_argument('packs', type=Path, nargs='+', metavar='素材包', help=pack_help)
    library_check_parser.add_argument('--catalog', type=Path, default=None, dest='dir', help=folder_help)
    library_export = library_actions.add_parser('export', help='把素材包匯出成另一份')
    library_export.add_argument(
        '--public', action='store_true', required=True, help='匯出公開的複本：拿掉每一筆的 private 區塊'
    )
    library_export.add_argument('pack', type=Path, metavar='素材包', help=pack_help)
    library_export.add_argument('out', type=Path, metavar='輸出資料夾', help='空的或還不存在的資料夾')
    library_export.add_argument('--catalog', type=Path, default=None, dest='dir', help=folder_help)
    library_overview_parser = library_actions.add_parser(
        'overview', help='產生素材庫總覽（目錄的分類加上起始素材包）'
    )
    library_overview_parser.add_argument(
        '--pack', type=Path, default=None, help='素材包（預設是專案的 data/library/starter/）'
    )
    library_overview_parser.add_argument('--catalog', type=Path, default=None, dest='dir', help=folder_help)
    library_overview_parser.add_argument(
        '--output',
        type=Path,
        default=None,
        help='輸出檔（預設是 docs/library-overview.md；私有的素材包一定要指定，而且要在 private/ 底下或專案以外）',
    )
    library_overview_parser.add_argument(
        '--check', action='store_true', help='只檢查總覽是不是最新的，不寫檔'
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == 'last':
            return _last_check(args.folders)
        files = read_files(args.dir)
        if args.command == 'shoe':
            return _shoe_check(args.files, files, args.last)
        if args.command == 'pack':
            return _pack(
                args.file,
                args.out,
                files,
                last=args.last,
                sole=args.sole,
                colorway=args.colorway,
                date=args.date,
            )
        if args.command == 'sole':
            return _sole_check(args.folders, files)
        if args.command == 'library':
            if args.action == 'check':
                return _library_check(args.packs, files)
            if args.action == 'export':
                return _library_export(args.pack, args.out, files)
            return _library_overview(
                args.pack or starter_pack_dir(), files, args.output, check_only=args.check
            )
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
