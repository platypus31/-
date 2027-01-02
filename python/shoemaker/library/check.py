"""素材包的檢查：形狀對不對、表頭和目錄對不對得上、內容是不是卡片說的那一份。

形狀（有哪些欄位、型別、允許的值）依 ``schema/shoemaker.library.schema.json`` 檢查。
這裡另外檢查形狀管不到的事，規則的說明見 ``docs/spec/library.md``。

素材包的規則只實作在這裡一個地方。公開的包另外要照「卡片的寫法」寫名稱與說明，
字面的判斷放在 ``shoemaker.library.wording``，由這裡呼叫。
"""

from collections.abc import Hashable, Iterable, Mapping
from pathlib import Path
from typing import Any

from shoemaker.catalog import CatalogFiles
from shoemaker.formats import shape_problems
from shoemaker.last import METADATA, content_hash, fingerprint, package_problems
from shoemaker.library import LAST_PAYLOAD, LIBRARY_FORMAT, PACK_FILE, PAYLOAD_FORMATS
from shoemaker.library.wording import name_problems, summary_problems
from shoemaker.paths import repo_root

VISIBILITY_NAMES = {'public': '公開', 'private': '私有'}

type Entry = Mapping[str, Any]


def _duplicates[T: Hashable](values: Iterable[T]) -> list[T]:
    seen: set[T] = set()
    twice: list[T] = []
    for value in values:
        if value in seen and value not in twice:
            twice.append(value)
        seen.add(value)
    return twice


def default_root(folder: Path) -> Path:
    """內容可以放到哪裡為止：專案裡的素材包可以指到專案裡的任何地方，專案外的只能指到自己的資料夾裡。"""
    folder = folder.resolve()
    repo = repo_root()
    return repo if folder.is_relative_to(repo) else folder


def _check_against_catalog(problems: list[str], where: str, item: Entry, files: CatalogFiles) -> None:
    """表頭引用的代號都要在目錄裡：庫別、部位、零件編號、鞋款、材料類別。"""
    for field, table in (('shelf', 'shelves'), ('zone', 'zones')):
        if item[field] not in {entry['id'] for entry in files.library[table]}:
            problems.append(f'{where}：{field} 的值 {item[field]!r} 不在目錄的 {table} 裡')

    by_code = {component['code']: component for component in files.components['components']}
    for code in item['types']:
        component = by_code.get(code)
        if component is None:
            problems.append(f'{where}：types 的 {code} 不在零件目錄裡')
        elif component.get('deprecated'):
            problems.append(f'{where}：types 的 {code} {component["zh"]} 已停用')
        elif component['shelf'] != item['shelf']:
            problems.append(
                f'{where}：types 的 {code} {component["zh"]} 在目錄裡放在 {component["shelf"]} 庫，'
                f'和這筆素材的庫別 {item["shelf"]} 不一樣'
            )

    known = {
        'categories': ('鞋款', {category['id'] for category in files.categories['categories']}),
        'materials': ('材料類別', {material['id'] for material in files.material_classes['classes']}),
    }
    for field, (label, ids) in known.items():
        problems.extend(
            f'{where}：{field} 的 {value} 不在目錄的{label}裡' for value in item[field] if value not in ids
        )
    for field in ('types', 'categories', 'materials'):
        problems.extend(f'{where}：{field} 重複 {dup}' for dup in _duplicates(item[field]))


def _check_payload(problems: list[str], where: str, item: Entry, folder: Path, root: Path) -> None:
    """內容：狀態和有沒有內容要一致；內容要在、要在允許的範圍裡，而且是卡片記的那一份。"""
    payload: Entry | None = item['payload']
    if (item['status'] == 'idea') != (payload is None):
        problems.append(f'{where}：status 是 idea（只有文字）時 payload 要是 null，其他狀態一定要有 payload')
    if payload is None:
        return

    expected = PAYLOAD_FORMATS.get(item['shelf'])
    if expected is not None and payload['format'] != expected:
        problems.append(f'{where}：{item["shelf"]} 庫的內容格式要是 {expected}，現在是 {payload["format"]}')
    elif payload['format'] == LAST_PAYLOAD and expected != LAST_PAYLOAD:
        problems.append(f'{where}：內容是鞋楦套件（{LAST_PAYLOAD}），只能放在 last 庫')

    target = (folder / payload['path']).resolve()
    if not target.is_relative_to(root):
        problems.append(f'{where}：payload 的路徑 {payload["path"]} 走到 {root.name}/ 外面去了')
        return
    if payload['format'] == LAST_PAYLOAD:
        if not (target / METADATA).is_file():
            problems.append(
                f'{where}：payload 的路徑 {payload["path"]} 不是鞋楦套件的資料夾（找不到 {METADATA}）'
            )
            return
        inside = package_problems(target)
        problems.extend(f'{where}：鞋楦套件 {target.name} 有問題：{problem}' for problem in inside)
        actual = fingerprint(target)
    else:
        if not target.is_file():
            problems.append(f'{where}：payload 的路徑 {payload["path"]} 找不到這個檔')
            return
        actual = content_hash(target.read_bytes())
    if actual != payload['hash']:
        problems.append(
            f'{where}：內容和卡片記的指紋不一樣（內容改過，或卡片沒有跟著更新）。現在的指紋是 {actual}'
        )


def _check_wording(problems: list[str], pack: Entry) -> None:
    """公開的包：名稱與說明要照「卡片的寫法」。私有的包可以照自己的慣例寫，所以不在這裡檢查。"""
    items: list[Entry] = pack['items']
    for item in items:
        name: str = item['name']['zh']
        where = f'素材 {item["id"]} {name}'
        problems.extend(f'{where}：{problem}' for problem in name_problems(name))
        if 'summary' in item:
            problems.extend(f'{where}：{problem}' for problem in summary_problems(item['summary']))
    for name in _duplicates(item['name']['zh'] for item in items):
        same = '、'.join(item['id'] for item in items if item['name']['zh'] == name)
        problems.append(
            f'名稱重複：「{name}」（素材 {same}）。公開的包裡每張卡片的名稱要分得出來，請改到只看名稱就知道是哪一張'
        )
    for entry in pack.get('excluded', []):
        where = f'excluded 的 {entry["legacy"]} {entry["name"]}'
        problems.extend(f'{where}：{problem}' for problem in name_problems(entry['name'], about_a_mark=True))


def check(document: object, folder: Path, files: CatalogFiles, *, root: Path | None = None) -> list[str]:
    """檢查一個素材包，回傳問題清單；沒有問題回傳空清單。

    ``folder`` 是素材包所在的資料夾（內容的路徑從這裡算起），``files`` 是目錄。
    ``root`` 是內容最遠可以放到哪裡，預設見 ``default_root``。
    形狀有問題時只回報形狀的問題：後面的規則都假設形狀是對的。目錄要先通過自己的檢查。
    """
    problems = shape_problems(PACK_FILE, LIBRARY_FORMAT, document)
    if problems:
        return problems
    pack: Any = document
    items: list[Entry] = pack['items']
    limit = (root or default_root(folder)).resolve()

    current = files.manifest['version']
    if pack['catalog'] != current:
        problems.append(
            f'這一包是照目錄 {pack["catalog"]} 寫的，現在的目錄是 {current}。'
            f'請對照目錄的變動檢查每一筆的庫別、部位與零件編號，再把 catalog 改成 {current}'
        )
    problems.extend(f'素材代號重複：{dup}' for dup in _duplicates(item['id'] for item in items))

    for item in items:
        where = f'素材 {item["id"]} {item["name"]["zh"]}'
        _check_against_catalog(problems, where, item, files)
        _check_payload(problems, where, item, folder, limit)
        if pack['visibility'] == 'public' and 'private' in item:
            problems.append(f'{where}：公開的素材包不能有 private 區塊（請放在私有的包，或用公開匯出拿掉）')
        if 'legacy' in item:
            problems.extend(f'{where}：legacy.ids 重複 {dup}' for dup in _duplicates(item['legacy']['ids']))

    # 舊版的一筆只能有一個去處：搬成一張卡片，或列在沒有搬的清單裡。
    owner: dict[str, str] = {}
    for item in items:
        for legacy_id in dict.fromkeys(item.get('legacy', {}).get('ids', [])):
            if owner.setdefault(legacy_id, item['id']) != item['id']:
                problems.append(f'舊版的 {legacy_id} 同時被素材 {owner[legacy_id]} 與 {item["id"]} 認走')
    excluded: list[Entry] = pack.get('excluded', [])
    problems.extend(
        f'excluded：舊版的 {dup} 列了不只一次' for dup in _duplicates(entry['legacy'] for entry in excluded)
    )
    problems.extend(
        f'excluded：舊版的 {entry["legacy"]} 列在沒有搬的清單裡，卻又是素材 {owner[entry["legacy"]]} 的來源'
        for entry in excluded
        if entry['legacy'] in owner
    )
    if pack['visibility'] == 'public':
        _check_wording(problems, pack)
    return problems


def summary(document: object) -> str:
    """一行摘要：哪一包、公開或私有、幾筆。形狀不對時只說讀不懂。"""
    if not isinstance(document, dict) or not isinstance(document.get('items'), list):
        return '素材包（格式不對）'
    visibility = VISIBILITY_NAMES.get(str(document.get('visibility')), '？')
    return f'素材包 {document.get("id")}（{visibility}）：素材 {len(document["items"])} 筆'
