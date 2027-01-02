"""一次性的搬移：把舊版的素材（``legacy/data/``）整理成起始素材包。

這支程式在目錄 0.3.0 的時候執行過一次，產生 ``data/library/starter/library.json``。
**從那之後，library.json 才是來源。** 要改素材請直接改那個檔；不要改這裡再重跑，
重跑會把之後在 library.json 做的修改蓋掉。留著這支程式，只是為了交代每一筆是怎麼來的、
哪些沒有搬、為什麼。

搬了什麼：

- ``data/lasts/`` 的三支示範鞋楦：各一張鞋楦庫的卡片，指到套件的資料夾。
- ``elements.json``（221 筆）：舊版的分類（kind）給第一個猜測，名稱決定細節；
  關鍵字分不出來的寫在下面的對照表（``ELEMENTS``）。舊版的 ``recipe`` 只給舊的繪圖程式用，不搬。
- ``company.json`` 的 ``details``（18 筆）：預設放做法庫，其中幾筆其實是配件或鞋面的做法，另外指定。
- ``company.json`` 的 ``mats``（79 筆）：同名的併成一張材料卡，只留名稱與材料類別。
  色號、顏色名稱、色值與廠商欄位不搬：公開的素材庫沒有色彩系統的對照表，那些屬於私有的材料表。
  **之後的變動**：這 75 張材料卡後來依專案擁有者的決定移到私有的素材包（``private/library/``），
  現在的起始素材包裡沒有它們。重跑這支程式會把它們放回公開的包，所以不要重跑。
- ``trends.json``（20 筆）：流行趨勢，依類型放到範本、配色、材料等庫。

**不能再重跑了（2027-01-02）**：``legacy/data/company.json`` 依專案擁有者的決定換成去識別化的
通用示範清單（筆數、順序、名稱都不同，色號全部拿掉），下面用「第幾筆」寫的對照表對不上新的檔。
所以這支程式一開始就檢查那個檔的版本，不是當初的版本就停下來。它留著只是為了交代來源。

沒有搬的：本質是品牌識別的條目（標誌、特定的側邊條紋）依素材規則不收，列在 ``EXCLUDED``，
會寫進素材包的 ``excluded``；``refs.json``（參考鞋款的樣本）是另一種東西，這次不處理。

當初是這樣執行的（現在會被上面說的版本檢查擋下）::

    uv run python tools/once/migrate_legacy_library.py
    npx prettier --write data/library/starter/library.json
"""

import hashlib
import json
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
LEGACY = ROOT / 'legacy' / 'data'
LASTS = ROOT / 'data' / 'lasts'
OUTPUT = ROOT / 'data' / 'library' / 'starter' / 'library.json'

#: 當初搬移時 ``legacy/data/company.json`` 的版本。對照表是照那一版的筆數與順序寫的。
MIGRATED_COMPANY_VERSION = 'sample-2026-12a'
CATALOG_VERSION = '0.3.0'

type Entry = dict[str, Any]


@dataclass(frozen=True)
class Place:
    """一筆素材放在哪裡：庫別、部位，以及說得準的時候它是哪幾種零件、什麼材料、適合哪些鞋款。"""

    shelf: str
    zone: str
    types: tuple[str, ...] = ()
    materials: tuple[str, ...] = ()
    categories: tuple[str, ...] = ()
    process: str | None = None


# ── 沒有搬的條目。鍵是舊版的代號。
BRAND_MARK = '本質是品牌識別的標誌。素材規則不收商標與品牌識別，設計裡只用通用做法取代。'
EXCLUDED: dict[str, str] = {
    'el04': '描述的是後來成為鞋款識別的側邊飾條（特定的側邊條紋屬於品牌識別）。'
    '單純的側邊補強片請另外寫成通用的素材。舊版已經把 el27 併進這一筆。',
    'el07': BRAND_MARK,
    'el18': BRAND_MARK + '舊版已經把 el60 併進這一筆。',
    'el25': BRAND_MARK,
    'el30': BRAND_MARK + '舊版已經把 el33 併進這一筆。',
    'el36': BRAND_MARK,
    'el37': '說明寫的是一組整體商業外觀（殼型鞋頭、側邊條紋、後跟補丁的組合），有疑慮所以先不收。'
    '單獨的橡膠鞋頭防撞片已經有 el06 與 el24。',
    'el62': BRAND_MARK,
    'el66': '說明寫的是側邊斜紋識別的早期原型，有疑慮所以先不收。',
    'company-detail-18': '描述的是特定形狀的識別牌（盾牌）。燙印與金屬牌的做法本身，之後可以另外寫成通用的做法卡。',
}

# ── elements.json：關鍵字分不出來的，直接指定。
OUTSOLE, TREAD, MIDSOLE = ('OS-001',), ('OS-005',), ('MD-001',)
PULL_TAB, LACE = ('TC-009',), ('AC-001',)
ELEMENTS: dict[str, Place] = {
    # 鞋底
    'el14': Place('midsole', 'whole'),
    'el17': Place('plate', 'whole'),
    'el20': Place('midsole', 'any'),
    'el26': Place('outsole', 'whole', ('OS-011',)),
    'el28': Place('outsole', 'whole', TREAD),
    'el41': Place('outsole', 'whole', OUTSOLE),
    'el42': Place('plate', 'whole'),
    'el47': Place('midsole', 'midfoot', ('MD-008',)),
    'el51': Place('plate', 'whole'),
    'el67': Place('plate', 'whole'),
    'el73': Place('midsole', 'any'),
    'el76': Place('plate', 'whole'),
    'el098': Place('outsole', 'whole', OUTSOLE, materials=('nr',)),
    'el099': Place('outsole', 'whole', OUTSOLE, process='硫化'),
    'el100': Place('technique', 'whole', ('AS-008',), process='沿條車縫'),
    'el102': Place('outsole', 'whole', ('OS-010',)),
    'el103': Place('outsole', 'whole', OUTSOLE, materials=('leather',)),
    'el104': Place('outsole', 'whole'),
    'el141': Place('outsole', 'whole'),
    'el192': Place('midsole', 'whole', MIDSOLE),
    'el212': Place('outsole', 'whole', ('OS-004',)),
    'el222': Place('outsole', 'whole', ('OS-006',)),
    # 後跟
    'el48': Place('outsole', 'heel', ('OS-003',)),
    'el72': Place('midsole', 'heel'),
    'el107': Place('outsole', 'heel', materials=('leather',)),
    'el109': Place('upper', 'heel'),
    'el188': Place('upper', 'heel', ('UP-011',)),
    # 鞋頭
    'el59': Place('upper', 'whole', ('UP-007',)),
    'el079': Place('upper', 'toe', ('UP-005',)),
    'el080': Place('upper', 'toe', ('UP-005',)),
    'el151': Place('upper', 'toe', ('UP-006',)),
    'el163': Place('last', 'toe'),
    # 鞋帶與閉合
    'el31': Place('upper', 'instep'),
    'el39': Place('accessory', 'instep', ('AC-001', 'AC-005')),
    'el092': Place('accessory', 'instep', ('AC-003',)),
    'el093': Place('accessory', 'instep', ('AC-012',)),
    'el094': Place('upper', 'instep', ('UP-009',)),
    'el096': Place('upper', 'instep'),
    'el207': Place('accessory', 'instep', ('AC-001', 'AC-003')),
    # 鞋面
    'el19': Place('upper', 'instep', ('TC-001',)),
    'el34': Place('upper', 'whole'),
    'el40': Place('upper', 'midfoot'),
    'el53': Place('upper', 'instep', ('TC-004',)),
    'el54': Place('upper', 'collar'),
    'el085': Place('upper', 'any'),
    'el087': Place('upper', 'instep'),
    'el088': Place('upper', 'instep'),
    'el089': Place('upper', 'instep'),
    'el090': Place('upper', 'instep', ('TC-001',)),
    'el091': Place('upper', 'collar', ('TC-007',)),
    'el136': Place('upper', 'whole', ('UP-015',)),
    'el198': Place('upper', 'whole', ('UP-015',)),
    'el213': Place('upper', 'whole', ('UP-015',)),
    'el214': Place('upper', 'midfoot', ('UP-008',)),
    # 舊版歸在「材料」、其實是別的東西的
    'el05': Place('material', 'any', materials=('leather',)),
    'el15': Place('midsole', 'whole', ('MD-006',)),
    'el23': Place('upper', 'whole'),
    'el63': Place('material', 'any', materials=('nr',)),
    'el64': Place('material', 'any', materials=('knit', 'polyester')),
    'el65': Place('material', 'any', materials=('eva-foam',)),
    'el119': Place('material', 'any', materials=('cotton',)),
    'el120': Place('material', 'any', materials=('leather',)),
    'el121': Place('material', 'any', materials=('leather',)),
    'el128': Place('outsole', 'whole', TREAD),
    'el137': Place('upper', 'collar', ('TC-003', 'TC-007')),
    'el143': Place('midsole', 'whole', MIDSOLE),
    'el147': Place('outsole', 'whole', ('OS-006',)),
    'el153': Place('upper', 'midfoot', ('UP-008',)),
    'el158': Place('upper', 'midfoot', ('UR-005',)),
    'el161': Place('upper', 'instep'),
    'el168': Place('upper', 'whole'),
    'el171': Place('upper', 'collar'),
    'el176': Place('technique', 'any'),
    'el186': Place('accessory', 'any', ('AC-010',)),
    'el204': Place('midsole', 'whole', ('MD-002',)),
    'el211': Place('technique', 'any'),
    # 舊版歸在「鞋型」、其實是楦型的
    'el58': Place('last', 'whole'),
}

# 鞋型（範本）適合哪些鞋款：只填名稱裡就寫明是哪一種鞋的。
TEMPLATE_CATEGORIES: dict[str, tuple[str, ...]] = {
    'el29': ('skate',),
    'el32': ('casual',),
    'el113': ('backpacking-boot',),
    'el114': ('dress-loafer',),
    'el115': ('oxford-derby',),
    'el116': ('oxford-derby',),
    'el117': ('boat-shoe',),
    'el118': ('casual',),
    'el129': ('road-running',),
    'el134': ('racing',),
    'el139': ('road-running',),
    'el144': ('road-running',),
    'el149': ('road-running',),
    'el154': ('hiking',),
    'el159': ('casual',),
    'el164': ('skate',),
    'el169': ('casual',),
    'el174': ('casual',),
    'el179': ('skate',),
    'el184': ('casual',),
    'el189': ('casual',),
    'el194': ('casual',),
    'el202': ('trail-running',),
    'el209': ('road-running',),
    'el218': ('road-running',),
    'max-cushion-super-shoe': ('road-running', 'racing'),
    'low-profile-racer': ('casual',),
    'chunky-dad-shoe': ('casual',),
    'mary-jane-sneaker': ('casual',),
    'ballet-sneaker': ('casual',),
    'tabi-split-toe': ('casual',),
    'gorpcore-trail-lifestyle': ('hiking',),
}

# 說明文字要改的：拿掉只對舊的繪圖程式有意義的括號，以及提到識別標誌的句子。
SUMMARIES: dict[str, str] = {
    'el118': '帆布鞋面包覆到腳踝以上，搭配一圈硫化橡膠包邊底與圓潤鞋頭防撞片，源自早期室內球類運動鞋款，是最長銷的帆布鞋輪廓語言。',
    'el169': '2026 流行鞋型 L02：超薄柔性大底配上淺分趾鞋頭與緞面絲帶式綁帶，用運動鞋的輕量結構包裝芭蕾舞鞋的浪漫細節，是本季女性穿搭圈熱門的混血休閒鞋型。',
    'el179': '2026 流行鞋型 L04：素面皮革包覆經典低筒板鞋輪廓，局部露出外露粗縫拼接與解構細節，鞋頭延續傳統足袋分趾造型，是聯名系列把前衛剪裁帶入主流運動鞋市場的代表鞋型。',
}

# 名稱裡的簡體字改成繁體（專案的文字一律用繁體中文）。鍵是舊版的名稱。
NAMES = {'后跟油边+粗縫線': '後跟油邊+粗縫線', '快乾內里': '快乾內裡'}

# ── company.json 的 details：預設是做法庫；下面幾筆是配件、鞋面或中底的做法。鍵是第幾筆（從 1 算）。
DETAILS: dict[int, Place] = {
    3: Place('midsole', 'whole', materials=('eva-foam',)),
    4: Place('accessory', 'instep', ('AC-003',), materials=('metal',)),
    6: Place('upper', 'instep'),
    9: Place('technique', 'heel'),
    11: Place('accessory', 'any', ('AC-008',)),
    13: Place('upper', 'instep'),
    14: Place('accessory', 'instep', ('AC-001', 'AC-005'), materials=('reflective',)),
    15: Place('upper', 'collar'),
}

# ── company.json 的 mats：舊版的質感代號對到材料類別；名稱看得出更準確的類別時另外指定。
TEXTURE_CLASS = {
    'suede': 'leather',
    'nylon': 'nylon',
    'knit': 'knit',
    'leather': 'leather',
    'rubber': 'rubber-compound',
    'mesh': 'mesh',
    'tpu': 'tpu',
    'eva': 'eva-foam',
}
WEBBING, SYNTHETIC, FILM = ('webbing',), ('synthetic-leather',), ('tpu-film',)
MATERIALS: dict[str, tuple[str, ...]] = {
    '高分子細線織帶': WEBBING,
    '半透mono織帶': WEBBING,
    '高分子耐磨圓織帶': WEBBING,
    '10MM織帶': WEBBING,
    '20mm後跟織帶': WEBBING,
    '隱藏式鞋眼織帶': WEBBING,
    '鞋眼織帶10mm': WEBBING,
    '50MM鬆緊帶': ('elastane',),
    '鬆緊鞋帶(雙色)': ('elastane',),
    '超纖1.0': SYNTHETIC,
    '超纖反毛1.2': SYNTHETIC,
    'KPU': SYNTHETIC,
    'Cracked PU': SYNTHETIC,
    'Iridescent PU': SYNTHETIC,
    'Textured Metallic PU': SYNTHETIC,
    'Mirror PU': SYNTHETIC,
    '超纖+TPU複合(熱切模)': ('synthetic-leather', 'tpu'),
    '霧面磨砂TPU 0.5': FILM,
    'TPU0.3': FILM,
    'TPU0.3 90%': FILM,
    '半透TPU': FILM,
    '霧黑半透TPU 0.5': FILM,
    '包覆材料(TPU覆膜)': FILM,
    '大底(庫存生膠)': ('nr',),
    '記憶泡棉(Memory Foam)': ('pu-foam',),
    # 舊版把它記成 TPU，但它不是；目錄裡沒有對應的類別，所以留空
    'rPVB': (),
}

# ── trends.json：類型對到庫別；其中四筆「細節」其實是楦型、底板、配件與大底。
TREND_SHELF = {
    'silhouette': Place('template', 'whole'),
    'detail': Place('upper', 'any'),
    'material': Place('material', 'any'),
    'color': Place('colorway', 'whole'),
}
TRENDS: dict[str, Place] = {
    'foot-shaped-toebox': Place('last', 'toe'),
    'carbon-plate-race': Place('plate', 'whole', ('MD-010',), materials=('carbon-fiber-composite',)),
    'pullcord-toggle': Place('accessory', 'instep', ('AC-001', 'AC-005')),
    'lug-trail-outsole': Place('outsole', 'whole', TREAD),
    'weatherproof-membrane-material': Place('material', 'any', materials=('eptfe', 'pu-membrane')),
    'peba-super-foam': Place('material', 'any', materials=('peba-foam',)),
    'jelly-translucent-pvc': Place('material', 'any', materials=('pvc',)),
}
TREND_GROUP = {'PERFORMANCE': '功能型', 'LIFESTYLE': '生活型', 'BOTH': '兩者'}
# 兩筆年度代表色：舊版的名稱與說明帶著色彩機構與它們的顏色名稱，這裡改成通用的寫法，色號不搬。
TREND_REWRITES: dict[str, tuple[str, str, str]] = {
    'pantone-cloud-dancer': (
        'trend-color-of-the-year-white',
        '年度代表色：暖白',
        '2026 年被色彩機構選為年度代表色的白色家族色調，訴求極簡、純淨與留白；'
        '放進鞋款設計時適合當主色，襯托金屬或亮色的細節配件。',
    ),
    'transformative-teal': (
        'trend-color-of-the-year-teal',
        '年度代表色：藍綠',
        '2026 年被趨勢機構選為年度代表色的藍綠色調，是深藍與森綠交融出的顏色，訴求生態復育的意象；'
        '適合當機能與戶外風鞋款的主色，呼應永續材質的趨勢。',
    ),
}


def _sole(entry: Entry) -> Place:
    name: str = entry['name']
    if entry['era'] == 'classic' and entry['desc'].startswith('【大底層】'):
        return Place('outsole', 'whole', TREAD)
    if '中底側牆' in name:
        return Place('midsole', 'whole', ('MD-006',))
    if '中底' in name:
        return Place('midsole', 'whole', MIDSOLE)
    if '紋' in name and '大底' in name:
        return Place('outsole', 'whole', TREAD)
    if name.endswith('底'):
        return Place('outsole', 'whole', OUTSOLE)
    raise ValueError(f'{entry["id"]} {name}：看不出是中底還是大底，請寫進 ELEMENTS')


def _heel(entry: Entry) -> Place:
    name: str = entry['name']
    if '杯' in name:
        return Place('hard-part', 'heel')
    if '領' in name:
        return Place('upper', 'collar', ('TC-006',))
    if any(word in name for word in ('拉環', '提帶', '後跟環')):
        return Place('upper', 'heel', PULL_TAB)
    if '窗' in name:
        return Place('midsole', 'heel')
    raise ValueError(f'{entry["id"]} {name}：看不出是後跟的哪一種東西，請寫進 ELEMENTS')


def _toe(entry: Entry) -> Place:
    name: str = entry['name']
    if '楦' in name:
        return Place('last', 'toe')
    if '防撞' in name:
        return Place('upper', 'toe', ('UP-006',))
    return Place('upper', 'toe')


def _upper(entry: Entry) -> Place:
    name: str = entry['name']
    if '鞋領' in name or '領口' in name:
        return Place('upper', 'collar', ('TC-006',))
    if '鞋舌' in name:
        return Place('upper', 'instep')
    if '鞋面' in name or name.endswith('面'):
        return Place('upper', 'whole')
    if any(word in name for word in ('側邊', '側身', '側片')):
        return Place('upper', 'midfoot')
    raise ValueError(f'{entry["id"]} {name}：看不出在鞋面的哪一段，請寫進 ELEMENTS')


BY_KIND: dict[str, Callable[[Entry], Place]] = {
    'sole': _sole,
    'heel': _heel,
    'toe': _toe,
    'upper': _upper,
    'lacing': lambda _entry: Place('accessory', 'instep', LACE),
    'silhouette': lambda _entry: Place('template', 'whole'),
    'material': lambda _entry: Place('material', 'any'),
    'color': lambda _entry: Place('colorway', 'whole'),
}


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding='utf-8'))


def _card(
    card_id: str,
    name: str,
    place: Place,
    *,
    summary: str | None = None,
    style: Entry | None = None,
    legacy: list[str] | None = None,
    tags: tuple[str, ...] = (),
    extra: Entry | None = None,
) -> Entry:
    """一張卡片，欄位照格式定義的順序。從舊版搬來的都只有文字（idea），還沒有形狀。"""
    card: Entry = {'id': card_id, 'shelf': place.shelf, 'name': {'zh': name}}
    if summary:
        card['summary'] = summary
    card |= {'types': list(place.types), 'zone': place.zone, 'categories': list(place.categories)}
    if style:
        card['style'] = style
    card['materials'] = list(place.materials)
    if place.process:
        card['process'] = place.process
    card |= {'version': 1, 'status': 'idea', 'payload': None, 'origin': 'legacy'}
    if legacy:
        card['legacy'] = {'ids': legacy}
    card['tags'] = list(tags)
    return card | (extra or {})


def _last_cards() -> list[Entry]:
    cards = []
    for folder in ('demo-a', 'demo-b', 'demo-c'):
        data = (LASTS / folder / 'last.json').read_bytes()
        last = json.loads(data)
        assert last['size']['system'] == 'EU', folder
        card = _card(
            f'last-{folder}',
            last['name'],
            Place('last', 'whole'),
            summary='專案自己用參數算出來的示範鞋楦，只供流程示範。不是掃描的，也不參照任何商業鞋楦；用它做出來的紙版不能拿去打樣。',
            tags=('示範',),
            extra={
                'status': 'draft',
                'origin': 'generated',
                'payload': {
                    'format': 'shoemaker.last',
                    'path': f'../../lasts/{folder}',
                    'hash': f'sha256:{hashlib.sha256(data).hexdigest()}',
                },
            },
        )
        card['size'] = {'system': 'EU', 'value': int(last['size']['value']), 'side': last['foot']}
        # size 照格式的順序排在 materials 前面
        ordered = {
            key: card[key] for key in ('id', 'shelf', 'name', 'summary', 'types', 'zone', 'categories')
        }
        cards.append(ordered | {'size': card['size']} | {k: v for k, v in card.items() if k not in ordered})
    return cards


def _element_cards(excluded: list[Entry]) -> list[Entry]:
    cards = []
    for entry in _read(LEGACY / 'elements.json'):
        legacy_id: str = entry['id']
        if legacy_id in EXCLUDED:
            excluded.append({'legacy': legacy_id, 'name': entry['name'], 'reason': EXCLUDED[legacy_id]})
            continue
        place = ELEMENTS.get(legacy_id) or BY_KIND[entry['kind']](entry)
        if legacy_id in TEMPLATE_CATEGORIES:
            place = Place(
                place.shelf, place.zone, place.types, place.materials, TEMPLATE_CATEGORIES[legacy_id]
            )
        era: str = entry['era']
        style = (
            {'tier': 'trend', 'years': [era]} if era in ('2026', '2027') else {'tier': 'classic', 'years': []}
        )
        cards.append(
            _card(
                f'el-{int(legacy_id.removeprefix("el")):03d}',
                entry['name'],
                place,
                summary=SUMMARIES.get(legacy_id, entry['desc']),
                style=style,
                legacy=list(entry['ids']),
                tags=('經典款',) if era == 'brand' else (),
            )
        )
    return cards


def _detail_cards(excluded: list[Entry]) -> list[Entry]:
    cards = []
    for number, entry in enumerate(_read(LEGACY / 'company.json')['details'], start=1):
        legacy_id = f'company-detail-{number:02d}'
        if legacy_id in EXCLUDED:
            excluded.append({'legacy': legacy_id, 'name': entry['name'], 'reason': EXCLUDED[legacy_id]})
            continue
        place = DETAILS.get(number, Place('technique', 'any'))
        cards.append(
            _card(
                f'detail-{number:02d}',
                NAMES.get(entry['name'], entry['name']),
                place,
                summary=entry['desc'],
                legacy=[legacy_id],
            )
        )
    return cards


def _material_cards() -> list[Entry]:
    """同名的材料併成一張卡（不分大小寫）；舊版的一列一個顏色，顏色不搬，所以只剩名稱與類別。"""
    grouped: dict[str, tuple[str, str, list[str]]] = {}
    for number, entry in enumerate(_read(LEGACY / 'company.json')['mats'], start=1):
        name: str = entry['name'].strip()
        _, _, ids = grouped.setdefault(name.casefold(), (name, entry['tex'], []))
        ids.append(f'company-mat-{number:02d}')
    cards = []
    for number, (name, texture, ids) in enumerate(grouped.values(), start=1):
        classes = MATERIALS.get(name, (TEXTURE_CLASS[texture],))
        cards.append(
            _card(
                f'material-{number:02d}',
                NAMES.get(name, name),
                Place('material', 'any', materials=classes),
                legacy=ids,
            )
        )
    return cards


def _trend_cards() -> list[Entry]:
    cards = []
    for entry in _read(LEGACY / 'trends.json'):
        legacy_id: str = entry['id']
        place = TRENDS.get(legacy_id, TREND_SHELF[entry['type']])
        if legacy_id in TEMPLATE_CATEGORIES:
            place = Place(
                place.shelf, place.zone, place.types, place.materials, TEMPLATE_CATEGORIES[legacy_id]
            )
        card_id, name, summary = TREND_REWRITES.get(
            legacy_id, (f'trend-{legacy_id}', entry['name'], entry['desc'])
        )
        cards.append(
            _card(
                card_id,
                name,
                place,
                summary=summary,
                style={'tier': 'trend', 'years': [str(entry['year'])]},
                legacy=[legacy_id],
                tags=(TREND_GROUP[entry['group']],),
            )
        )
    return cards


def build() -> Entry:
    excluded: list[Entry] = []
    items = [
        *_last_cards(),
        *_element_cards(excluded),
        *_detail_cards(excluded),
        *_material_cards(),
        *_trend_cards(),
    ]
    missing = set(EXCLUDED) - {entry['legacy'] for entry in excluded}
    assert not missing, f'EXCLUDED 裡有舊版找不到的代號：{sorted(missing)}'
    ids = [item['id'] for item in items]
    assert len(ids) == len(set(ids)), '卡片的代號重複'
    return {
        'format': 'shoemaker.library',
        'version': 0,
        'id': 'starter',
        'name': {'zh': '起始素材包', 'en': 'Starter pack'},
        'visibility': 'public',
        'catalog': CATALOG_VERSION,
        'items': items,
        'excluded': excluded,
    }


def main() -> int:
    found = _read(LEGACY / 'company.json').get('ver')
    if found != MIGRATED_COMPANY_VERSION:
        sys.stderr.write(
            f'不能重跑：legacy/data/company.json 現在是「{found}」，'
            f'這支程式的對照表是照「{MIGRATED_COMPANY_VERSION}」寫的。\n'
            '那個檔已經換成去識別化的示範清單；要改素材請直接改 data/library/starter/library.json。\n'
        )
        return 2
    pack = build()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(pack, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    sys.stdout.write(
        f'已寫出 {OUTPUT.relative_to(ROOT)}：素材 {len(pack["items"])} 筆，沒有搬的 {len(pack["excluded"])} 筆。'
        '請再執行 npx prettier --write 排版。\n'
    )
    return 0


if __name__ == '__main__':
    sys.exit(main())
