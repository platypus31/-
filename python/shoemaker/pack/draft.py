"""網頁上的「製成初稿」：一份設計檔進去，成品包與給人看的說明出來。

網頁在瀏覽器裡跑同一份製成核心（決策紀錄 0029、0035），這裡是它唯一的入口；指令列的 ``shoemaker pack``
走的是同一個 ``build_pack``，所以兩邊做出來的東西一樣。這個模組多做的只有三件事：

- 照設計檔記的代號與指紋，找到內建的鞋楦與鞋底（指令列也用這兩個函式）；
- 做不出來的時候不丟例外，說清楚是哪一種原因、在設計的哪裡；
- 把診斷的位置（``parts.part_vamp``）換成畫面上認得出來的名稱（「零件 1 鞋面前片」）。

畫面那一邊只負責顯示，不自己判斷、也不自己算任何數字。
"""

import io
import json
import re
import zipfile
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from shoemaker.catalog import CatalogFiles, read_files
from shoemaker.errors import CodedError
from shoemaker.last import METADATA as LAST_METADATA
from shoemaker.last import content_hash
from shoemaker.last.charts import load as load_last
from shoemaker.pack.build import NOTICE, Report, build_pack
from shoemaker.pack.preflight import Finding
from shoemaker.paths import lasts_dir, soles_dir
from shoemaker.shoe import ShoeFormatError, read_json, read_shoe
from shoemaker.sole import METADATA as SOLE_METADATA
from shoemaker.sole.package import load as load_sole

__all__ = ['Draft', 'bound_last', 'bound_sole', 'draft', 'where', 'zipped']


def bound_last(shoe: Mapping[str, Any]) -> Path | None:
    """設計綁定的鞋楦在專案內建的套件裡是哪一個資料夾；沒有就是 ``None``。"""
    return _bound_package(lasts_dir(), LAST_METADATA, shoe['last'])


def bound_sole(shoe: Mapping[str, Any]) -> Path | None:
    """設計引用的鞋底在專案內建的套件裡是哪一個資料夾；沒有引用、或找不到都是 ``None``。"""
    return _bound_package(soles_dir(), SOLE_METADATA, shoe['sole']) if 'sole' in shoe else None


def _bound_package(root: Path, metadata: str, bound: Mapping[str, str]) -> Path | None:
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


@dataclass(frozen=True, slots=True)
class Draft:
    """做初稿的結果。"""

    status: str
    """``made`` 做好了；``design`` 設計有錯誤；``unreadable`` 檔案讀不進來；``last`` 沒有它綁定的鞋楦。"""
    message: str
    """一句話的結論。"""
    problems: tuple[str, ...] = ()
    """檔案讀不進來時，每個問題一句話。"""
    findings: tuple[dict[str, str], ...] = ()
    """製成時看到的每一件事：代號、等級、位置的代號（``at``）、位置的名稱（``where``）、說明。"""
    files: dict[str, bytes] = field(default_factory=dict)
    """成品包的內容；沒有做出來時是空的。"""

    def summary(self) -> str:
        """除了檔案內容以外的部分，寫成 JSON。檔案另外拿，不在這裡。"""
        return json.dumps(
            {
                'status': self.status,
                'message': self.message,
                'notice': NOTICE,
                'problems': self.problems,
                'findings': self.findings,
                'files': {name: len(data) for name, data in self.files.items()},
            },
            ensure_ascii=False,
        )


def draft(path: Path, *, report: Report = lambda _doing, _step, _steps: None) -> Draft:
    """從一個設計檔做出成品包的初稿。

    使用者給的檔有什麼問題都不丟例外，寫在回傳的 ``Draft`` 裡。會丟出來的是程式自己的錯。
    """
    report('讀設計檔、鞋楦與鞋底', 0, 0)
    try:
        shoe = read_shoe(path)
    except ShoeFormatError as error:
        return Draft('unreadable', f'{path.name} 的格式不對，讀不進來', problems=tuple(error.problems))
    except UnicodeDecodeError:
        return Draft('unreadable', f'{path.name} 不是文字檔，讀不進來。設計檔的檔名結尾是 .shoe.json')
    except ValueError as error:
        return Draft('unreadable', f'{path.name} 讀不進來', problems=(str(error),))
    folder = bound_last(shoe)
    if folder is None:
        known = '、'.join(sorted(_known_lasts()))
        return Draft(
            'last',
            f'這份設計綁定的鞋楦 {shoe["last"]["id"]} 不在這裡，所以算不出來',
            problems=(
                f'網頁只帶了示範用的鞋楦：{known}。用自己的鞋楦畫的設計，請改用電腦上的指令'
                '（shoemaker pack 加上 --last 指定鞋楦的資料夾）。',
            ),
        )
    catalog = read_files()
    try:
        sole = bound_sole(shoe)
        made = build_pack(
            shoe,
            load_last(folder),
            catalog,
            source=path.read_bytes(),
            source_name=path.name,
            sole=load_sole(sole, catalog) if sole is not None else None,
            report=report,
        )
    except CodedError as error:
        # 鞋楦或鞋底套件本身有問題：不是設計師改得了的，原樣說出來
        return Draft('unreadable', '鞋楦或鞋底的資料有問題，算不出來', problems=(str(error),))
    findings = tuple(_told(finding, shoe, catalog) for finding in made.checked.findings)
    if not made.files:
        errors = sum(finding['severity'] == 'error' for finding in findings)
        return Draft('design', f'設計有 {errors} 個錯誤，改好之前做不出成品包', findings=findings)
    return Draft('made', '做好了', findings=findings, files=made.files)


def _known_lasts() -> list[str]:
    documents = [read_json(path) for path in lasts_dir().glob(f'*/{LAST_METADATA}')]
    return [document['id'] for document in documents if isinstance(document, dict)]


def _told(finding: Finding, shoe: Mapping[str, Any], catalog: CatalogFiles) -> dict[str, str]:
    return {
        'code': finding.code,
        'severity': finding.severity,
        'at': finding.at,
        'where': where(finding.at, shoe, catalog),
        'message': _plain(finding.message, shoe),
    }


def _plain(message: str, shoe: Mapping[str, Any]) -> str:
    """說明裡提到的其他零件也換成名稱，地圖的代號換成內外側。認不出來的字原樣留著。"""
    for part_id in shoe['parts']:
        message = re.sub(
            rf' ?(?<![\w.]){re.escape(part_id)}(?!\w) ?', f'「{_part_name(shoe, part_id)}」', message
        )
    return re.sub(r'(?<!\w)(lateral|medial) 的', lambda found: f'{SIDES[found[1]]}地圖的', message)


SIDES = {'lateral': '外側', 'medial': '內側'}
KINDS = {
    'parts': '零件',
    'edges': '線',
    'points': '點',
    'details': '細節',
    'inner': '夾層',
    'materials': '材料',
    'colorways': '配色方案',
    'groups': '群組',
    'sole': '鞋底',
    'lace': '鞋帶',
    'last': '鞋楦',
}


def where(at: str, shoe: Mapping[str, Any], catalog: CatalogFiles) -> str:
    """診斷的位置換成給人看的名稱。認不出來的原樣寫，不猜；整份檔案的問題是「整份設計」。

    線沒有名稱，所以說出它是哪幾個零件的邊：設計師認得的是零件。
    """
    if not at:
        return '整份設計'
    kind, _, rest = at.partition('.')
    if kind not in KINDS:
        return at
    key = rest.split('.')[0].split('[')[0]
    if not key:
        return KINDS[kind]
    if kind == 'inner':
        names = {entry['code']: entry['zh'] for entry in catalog.components['components']}
        return f'{KINDS[kind]} {names.get(key, key)}'
    if kind == 'parts':
        return f'零件 {_part_name(shoe, key)}'
    if kind == 'edges':
        users = [
            _part_name(shoe, part_id)
            for part_id, part in sorted(shoe['parts'].items())
            if any(
                segment['edge'] == key
                for loop in (part['boundary'], *part.get('holes', []))
                for segment in loop
            )
        ]
        return f'線 {key}' + (f'（{"、".join(users)} 的邊）' if users else '')
    found = shoe.get(kind)
    named = found.get(key, {}) if isinstance(found, Mapping) else {}
    name = named.get('name') if isinstance(named, Mapping) else None
    return f'{KINDS[kind]} {name or key}'


def _part_name(shoe: Mapping[str, Any], part_id: str) -> str:
    part = shoe['parts'].get(part_id, {})
    return ' '.join(word for word in (part.get('label'), part.get('name') or part_id) if word)


def zipped(files: Mapping[str, bytes], folder: str) -> bytes:
    """把成品包壓成一個檔，解開之後是一個資料夾。同樣的內容得到同樣的位元組：不寫壓縮的時間。"""
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, data in sorted(files.items()):
            entry = zipfile.ZipInfo(f'{folder}/{name}')
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o644 << 16
            archive.writestr(entry, data)
    return stream.getvalue()
