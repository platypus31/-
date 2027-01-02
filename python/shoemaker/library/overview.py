"""素材庫總覽（``docs/library-overview.md``）：目錄的分類加上起始素材包，整理成一份給人讀的清單。

總覽的內容全部來自目錄資料與素材包；要改總覽，請改資料後重新產生，不要直接改總覽。
"""

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from shoemaker.catalog import CatalogFiles
from shoemaker.library import PAYLOAD_FORMATS

TIER = {'classic': '經典', 'trend': '流行', 'avant': '前衛'}
STATUS = {'idea': '只有文字', 'draft': '草稿', 'reviewed': '已確認'}
VISIBILITY = {'public': '公開', 'private': '私有'}
FORMAT_NAMES = {'shoemaker.last': '鞋楦套件'}
DASH = '—'

type Entry = Mapping[str, Any]


def _table(header: Sequence[str], rows: Iterable[Sequence[object]]) -> list[str]:
    lines = ['| ' + ' | '.join(header) + ' |', '|' + '|'.join(['---'] * len(header)) + '|']
    lines.extend('| ' + ' | '.join(str(cell).replace('|', '／') for cell in row) + ' |' for row in rows)
    return lines


def _style(item: Entry) -> str:
    style = item.get('style')
    if style is None:
        return DASH
    return ' '.join([TIER[style['tier']], *style['years']])


def _listing(names: Sequence[str], limit: int = 8) -> str:
    """列出前幾個名稱；太多就寫「等 N 種」。"""
    return '、'.join(names[:limit]) + (f' 等 {len(names)} 種' if len(names) > limit else '')


def build(files: CatalogFiles, pack: Entry) -> str:
    """產生總覽的全文。目錄與素材包都要先通過檢查。"""
    components: list[Entry] = [c for c in files.components['components'] if not c.get('deprecated')]
    zones: list[Entry] = files.library['zones']
    shelves: list[Entry] = files.library['shelves']
    systems: list[Entry] = files.library['systems']
    items: list[Entry] = pack['items']
    excluded: list[Entry] = pack.get('excluded', [])

    zone = {e['id']: e['zh'] for e in zones}
    shelf = {e['id']: e['zh'] for e in shelves}
    system = {e['id']: e['zh'] for e in systems}
    by_code = {c['code']: c for c in components}
    with_payload = [item for item in items if item['payload'] is not None]

    out = [
        '# 素材庫總覽',
        '',
        '> 這份總覽由 `shoemaker library overview` 依 `data/catalog/` 與起始素材包'
        '（`data/library/starter/library.json`）的資料產生。'
        '請不要直接修改這個檔案；要改內容，請改資料後重新產生。',
        '',
        f'目錄版本 {files.manifest["version"]}：零件種類 {len(components)} 種。'
        f'素材包「{pack["name"]["zh"]}」（{VISIBILITY[pack["visibility"]]}）：素材 {len(items)} 筆，'
        f'其中 {len(with_payload)} 筆有內容，其餘 {len(items) - len(with_payload)} 筆只有文字說明、還沒有內容。',
        '',
        '## 怎麼讀這份總覽',
        '',
        '「零件種類」是目錄裡的分類，回答「鞋子上有哪些種類的零件」，例如鞋頭硬襯、中底主體。'
        '「素材」是素材包裡一筆可以重複使用的東西，例如某一種鞋頭的做法、某一支鞋楦、某一種配色。',
        '',
        '兩者用同樣的三種分法：',
        '',
        '- **結構系統**：從工程的角度看，它負責什麼（第一節）。只有零件種類有。',
        '- **庫別**：東西放在哪一個庫（第二、三節）。',
        '- **部位**：在鞋子的哪一段（第二節的欄）。',
        '',
        '每一種分法的值與意思寫在 `docs/spec/catalog.md`；素材卡片的欄位寫在 `docs/spec/library.md`。',
    ]

    # ── 一、結構系統
    structural = [e for e in systems if e['id'] not in ('accessory', 'joining')]
    out += [
        '',
        '## 一、結構系統',
        '',
        f'一雙鞋由 {len(structural)} 個結構系統組成，另外有配件、接合與製程兩類不算結構的東西。'
        '每個零件種類剛好屬於其中一個。',
        '',
    ]
    out += _table(
        ('系統', '負責什麼', '零件種類'),
        [
            (
                e['zh'],
                e['scope'].removesuffix('。'),
                f'{sum(1 for c in components if c["system"] == e["id"])} 種',
            )
            for e in systems
        ],
    )
    for e in systems:
        members = [c for c in components if c['system'] == e['id']]
        out += ['', f'### {e["zh"]}（{len(members)} 種）', '', e['scope'], '']
        out += _table(
            ('編號', '名稱', '部位', '庫別'),
            [(c['code'], c['zh'], zone[c['zone']], shelf[c['shelf']]) for c in members],
        )

    # ── 二、庫別 × 部位
    def count(rows: Iterable[Entry], shelf_id: str, zone_id: str | None = None) -> int:
        return sum(
            1 for row in rows if row['shelf'] == shelf_id and (zone_id is None or row['zone'] == zone_id)
        )

    def cell(shelf_id: str, zone_id: str | None = None) -> str:
        types, cards = count(components, shelf_id, zone_id), count(items, shelf_id, zone_id)
        return DASH if types == 0 and cards == 0 else f'{types}／{cards}'

    out += [
        '',
        '## 二、庫別 × 部位',
        '',
        '每一格是「零件種類的數目／素材包裡素材的數目」；兩個都是 0 的格子寫「—」。',
    ]
    # 舉一格當例子：找第一個兩邊都有東西的格子，數字才不會和表格對不上
    example = next(
        (
            (row, column)
            for row in shelves
            for column in zones
            if count(components, row['id'], column['id']) and count(items, row['id'], column['id'])
        ),
        None,
    )
    if example is not None:
        row, column = example
        type_count = count(components, row['id'], column['id'])
        card_count = count(items, row['id'], column['id'])
        out += [
            f'例如{row["zh"]}、{column["zh"]}那一格是 {type_count}／{card_count}：'
            f'目錄裡放在{row["zh"]}、部位是{column["zh"]}的零件種類有 {type_count} 種，'
            f'素材包裡這樣的素材有 {card_count} 筆。',
        ]
    out += ['']
    out += _table(
        ('庫別', *(e['zh'] for e in zones), '合計'),
        [(e['zh'], *(cell(e['id'], z['id']) for z in zones), cell(e['id'])) for e in shelves],
    )
    out += [
        '',
        '鞋楦庫、範本庫、材料庫、配色庫收的不是零件，所以零件種類那一邊一定是 0。',
    ]

    # ── 三、各庫的內容
    out += ['', '## 三、各庫的內容']
    for e in shelves:
        types = [c for c in components if c['shelf'] == e['id']]
        cards = [item for item in items if item['shelf'] == e['id']]
        out += ['', f'### {e["zh"]}', '', e['scope'], '']
        if types:
            out += [f'**零件種類（{len(types)} 種）**', '']
            out += _table(
                ('編號', '名稱', '部位', '結構系統'),
                [(c['code'], c['zh'], zone[c['zone']], system[c['system']]) for c in types],
            )
        else:
            out += ['這個庫收的不是零件，所以沒有零件種類。']
        out += ['', f'**起始素材包（{len(cards)} 筆）**', '']
        if cards:
            out += _table(
                ('名稱', '部位', '風格', '狀態', '對到的零件種類'),
                [
                    (
                        item['name']['zh'],
                        zone[item['zone']],
                        _style(item),
                        STATUS[item['status']],
                        '、'.join(f'{code} {by_code[code]["zh"]}' for code in item['types']) or DASH,
                    )
                    for item in cards
                ],
            )
        else:
            out += ['還沒有素材。']

    # ── 四、沒有搬的
    out += [
        '',
        f'## 四、沒有從舊版搬過來的條目（{len(excluded)} 筆）',
        '',
        '素材規則不收商標與品牌識別（例如各家的標誌、特定的側邊條紋），設計裡只用通用做法取代。'
        '下列舊版條目的本質是識別標誌，或有這方面的疑慮，所以沒有搬。'
        '如果其中有應該留下的，請改寫成通用的做法再加進素材包。',
        '',
    ]
    out += _table(
        # 名稱是照卡片的寫法改寫過的通用描述，不是舊版原來的名稱，所以欄名不寫「舊版名稱」
        ('舊版代號', '是什麼', '為什麼沒有搬'),
        [(f'`{entry["legacy"]}`', entry['name'], entry['reason']) for entry in excluded],
    )
    out += [
        '',
        '另外有兩類舊資料整批沒有搬：材料的色號、顏色名稱、色值與廠商（公開的素材庫沒有色彩系統的對照表，'
        '這些屬於私有的材料表），以及參考鞋款的樣本（`legacy/data/refs.json`，是另一種東西，要怎麼收還沒決定）。',
    ]

    # ── 五、還缺什麼
    out += [
        '',
        '## 五、各庫還缺什麼',
        '',
        '「有內容的」是指卡片後面真的接了可以用的東西（形狀、檔案），不是只有文字說明。',
        '',
    ]
    rows = []
    for e in shelves:
        cards = [item for item in items if item['shelf'] == e['id']]
        ready = [item for item in cards if item['payload'] is not None]
        covered = {code for item in cards for code in item['types']}
        uncovered = [c['zh'] for c in components if c['shelf'] == e['id'] and c['code'] not in covered]
        notes = []
        if not cards:
            notes.append('一筆素材都沒有')
        elif not ready:
            notes.append('全部只有文字說明，還沒有內容')
        elif len(ready) < len(cards):
            notes.append(f'{len(cards) - len(ready)} 筆只有文字')
        if e['id'] not in PAYLOAD_FORMATS:
            notes.append('內容要用什麼格式還沒定')
        if uncovered:
            notes.append(f'還沒有素材的零件種類：{_listing(uncovered)}')
        payload_format = PAYLOAD_FORMATS.get(e['id'])
        rows.append(
            (
                e['zh'],
                len(cards),
                len(ready),
                FORMAT_NAMES.get(payload_format, payload_format) if payload_format else '還沒定',
                '；'.join(notes) or DASH,
            )
        )
    out += _table(('庫別', '素材', '有內容的', '內容的格式', '還缺什麼'), rows)
    if with_payload:
        out += ['', '有內容的素材：' + '、'.join(item['name']['zh'] for item in with_payload) + '。']
    out += [
        '',
        '真實鞋楦、供應商的資料屬於私有資料，不會放進公開的素材包；它們放在私有的素材包裡（見 `docs/spec/library.md`）。',
    ]
    return '\n'.join(out) + '\n'
