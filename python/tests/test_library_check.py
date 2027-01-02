"""素材包：形狀、規則、公開的複本、匯出、總覽與指令列。

每一條規則都有一個「把資料弄壞，檢查就抓得到」的案例（``CASES``）。
公開的包的寫法另外有一組（``WORDING_CASES``）：同一個案例放在公開的包上要被擋下，放在私有的包上要通過。
形狀的案例是和 TypeScript 端共用的（``fixtures/library/``），對應在 ``packages/library/tests/``。
"""

import copy
import json
import shutil
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from shoemaker.catalog import CatalogFiles
from shoemaker.cli import main
from shoemaker.last import content_hash, fingerprint
from shoemaker.library import PAYLOAD_FORMATS, export_public, pack_file, read_pack, to_public
from shoemaker.library.check import check, default_root, summary
from shoemaker.library.overview import build
from shoemaker.library.wording import SUMMARY_MAX, SUMMARY_MIN, name_problems, summary_problems
from shoemaker.paths import repo_root, starter_pack_dir

FIXTURES = repo_root() / 'fixtures'
VALID = ['minimal', 'full', 'full-public']
SHAPE_CASES: list[dict[str, Any]] = json.loads(
    (FIXTURES / 'library' / 'invalid' / 'shape.json').read_text(encoding='utf-8')
)['cases']
TREAD = '測試用的大底紋路（不是真的形狀檔）\n'.encode()
# 測試用的素材包裡三張卡片的名稱。照公開的寫法寫，匯出成公開的複本才不會被寫法的規則擋下
CARD_NAMES = {'last-a': '測試鞋楦', 'toe-a': '測試鞋頭片', 'tread-a': '測試大底紋路'}

type Pack = dict[str, Any]
type Mutation = Callable[[Pack], object]


def valid_path(name: str) -> Path:
    return FIXTURES / 'library' / 'valid' / f'{name}.library.json'


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding='utf-8'))


def apply_edits(document: Any, edits: list[dict[str, Any]]) -> Any:
    """照案例的改法改一份 JSON，回傳新的一份。寫法和 ``fixtures/shoe/cases/`` 的一樣。"""
    root = copy.deepcopy(document)
    for edit in edits:
        pointer: str = edit['set'] if 'set' in edit else edit['remove']
        if pointer == '':
            root = copy.deepcopy(edit['value'])
            continue
        *keys, last = pointer.split('/')[1:]
        parent = root
        for key in keys:
            parent = parent[int(key)] if isinstance(parent, list) else parent[key]
        index: Any = int(last) if isinstance(parent, list) else last
        if 'set' in edit:
            parent[index] = copy.deepcopy(edit['value'])
        else:
            del parent[index]
    return root


def at_version(files: CatalogFiles, version: str) -> CatalogFiles:
    """同一份目錄，版本當成指定的那一版：範例素材包不用跟著目錄改版。"""
    return replace(files, manifest={**files.manifest, 'version': version})


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    """一個素材包的資料夾，裡面有兩份內容：一個鞋楦套件、一個單獨的檔案。"""
    pack = tmp_path / 'pack'
    shutil.copytree(FIXTURES / 'lasts' / 'fixture', pack / 'lasts' / 'fixture')
    (pack / 'shapes').mkdir()
    (pack / 'shapes' / 'tread.txt').write_bytes(TREAD)
    return pack


@pytest.fixture
def good(folder: Path, builtin_catalog: CatalogFiles) -> Pack:
    """沒有問題的私有素材包：有內容的鞋楦、只有文字的鞋頭片、有內容的大底。"""

    def card(card_id: str, shelf: str, zone: str, **more: object) -> dict[str, Any]:
        base = {
            'id': card_id,
            'shelf': shelf,
            'name': {'zh': CARD_NAMES[card_id]},
            'types': [],
            'zone': zone,
            'categories': [],
            'materials': [],
            'version': 1,
            'status': 'idea',
            'payload': None,
            'origin': 'original',
            'tags': [],
        }
        return base | more

    last = {
        'format': 'shoemaker.last',
        'path': 'lasts/fixture',
        'hash': fingerprint(folder / 'lasts/fixture'),
    }
    tread = {'format': 'text/plain', 'path': 'shapes/tread.txt', 'hash': content_hash(TREAD)}
    return {
        'format': 'shoemaker.library',
        'version': 0,
        'id': 'test-pack',
        'name': {'zh': '測試用的素材包'},
        'visibility': 'private',
        'catalog': builtin_catalog.manifest['version'],
        'items': [
            card('last-a', 'last', 'whole', status='draft', payload=last, private={'code': 'T-1'}),
            card(
                'toe-a',
                'upper',
                'toe',
                types=['UP-005'],
                categories=['casual'],
                materials=['leather'],
                legacy={'ids': ['old-1', 'old-2']},
            ),
            card('tread-a', 'outsole', 'whole', types=['OS-005'], status='reviewed', payload=tread),
        ],
        'excluded': [{'legacy': 'old-9', 'name': '舊的標誌', 'reason': '識別標誌不收'}],
    }


def test_the_good_pack_has_no_problems(good: Pack, folder: Path, builtin_catalog: CatalogFiles) -> None:
    assert check(good, folder, builtin_catalog) == []
    assert summary(good) == '素材包 test-pack（私有）：素材 3 筆'


def test_the_starter_pack_has_no_problems(builtin_catalog: CatalogFiles) -> None:
    pack: Any = read_pack(starter_pack_dir())
    assert check(pack, starter_pack_dir(), builtin_catalog) == []
    assert pack['visibility'] == 'public'
    # 示範鞋楦的卡片記的是套件現在的指紋
    lasts = {item['id']: item for item in pack['items'] if item['payload'] is not None}
    assert set(lasts) == {'last-demo-a', 'last-demo-b', 'last-demo-c'}
    for item in lasts.values():
        target = starter_pack_dir() / item['payload']['path']
        assert item['payload']['hash'] == fingerprint(target)
        assert item['size']['side'] == _json(target / 'last.json')['foot']
        assert str(item['size']['value']) == _json(target / 'last.json')['size']['value']


def test_the_starter_pack_carries_no_colour_codes_or_old_renderer_fields() -> None:
    """舊版的色號、色值、廠商欄位與繪圖用的 recipe 都不搬（形狀本來就不收，這裡連文字一起看）。"""
    text = pack_file(starter_pack_dir()).read_text(encoding='utf-8')
    for word in ('"recipe"', '"hex"', '"code"', '"vendor"', '"pantone"', '"tex"'):
        assert word not in text, word


def test_the_starter_pack_carries_no_company_material_samples() -> None:
    """公司的材料樣本放私有的素材包，不在公開的包裡（專案擁有者的決定）。

    舊版的清單每一筆的代號是 company-mat-NN；公開的包裡不能有任何一張卡片認它當來源。
    """
    pack: Any = read_pack(starter_pack_dir())
    claimed = [
        (item['id'], old)
        for item in pack['items']
        for old in item.get('legacy', {}).get('ids', [])
        if old.startswith('company-mat-')
    ]
    assert claimed == []


def test_the_starter_pack_only_uses_the_tags_the_spec_lists() -> None:
    """起始素材包的標籤要單獨看得懂，而且都列在規格的「卡片的寫法」裡。

    標籤的用字整體還沒有固定成清單（別的包可以用自己的標籤），所以這不是檢查的規則，只守住起始素材包：
    以前有一個「兩者」，意思是同時屬於生活型與功能型，單獨看不出來。要加新的標籤，先在規格裡加上它的意思。
    """
    pack: Any = read_pack(starter_pack_dir())
    used = {tag for item in pack['items'] for tag in item['tags']}
    assert used <= {'示範', '經典款', '生活型', '功能型'}, used


def test_the_design_sheet_cards_carry_no_year_and_no_old_source() -> None:
    """整理自設計稿的那一批（代號是 sheet- 或 mat- 開頭）只公開「是什麼、用在哪裡」。

    設計稿是哪一年、哪一季的不公開，所以流行的年份留空；它們不是從舊版搬的，所以沒有舊版的代號；
    全部是看著資料重寫的文字，還沒有形狀。
    """
    pack: Any = read_pack(starter_pack_dir())
    cards = [item for item in pack['items'] if item['id'].startswith(('sheet-', 'mat-'))]
    assert cards
    for item in cards:
        assert item['origin'] == 'redrawn', item['id']
        assert item['status'] == 'idea', item['id']
        assert 'legacy' not in item, item['id']
        assert item.get('style', {}).get('years', []) == [], item['id']


def test_the_starter_pack_cards_all_have_a_summary_in_one_or_two_sentences() -> None:
    """起始素材包幾乎都只有文字，說明就是卡片全部的內容：每一張都要有，而且是一到兩句。"""
    pack: Any = read_pack(starter_pack_dir())
    for item in pack['items']:
        assert 1 <= item['summary'].count('。') <= 2, item['id']


# ── 規則：把好的素材包弄壞


def _item(pack: Pack, card_id: str) -> dict[str, Any]:
    found: dict[str, Any] = next(item for item in pack['items'] if item['id'] == card_id)
    return found


def _set(card_id: str, **fields: object) -> Mutation:
    return lambda pack: _item(pack, card_id).update(fields)


def _payload(card_id: str, **fields: object) -> Mutation:
    return lambda pack: _item(pack, card_id)['payload'].update(fields)


CASES: list[tuple[str, Mutation, str]] = [
    (
        '素材的代號重複',
        _set('toe-a', id='last-a'),
        '素材代號重複：last-a',
    ),
    (
        '零件編號不在目錄裡',
        _set('toe-a', types=['UP-999']),
        '素材 toe-a 測試鞋頭片：types 的 UP-999 不在零件目錄裡',
    ),
    (
        '零件種類在目錄裡放的庫和卡片不一樣',
        _set('toe-a', types=['MD-001']),
        'types 的 MD-001 中底主體 在目錄裡放在 midsole 庫，和這筆素材的庫別 upper 不一樣',
    ),
    (
        '卡片換了庫別，零件種類沒有跟著換',
        _set('tread-a', shelf='midsole'),
        'types 的 OS-005 大底止滑齒／紋路 在目錄裡放在 outsole 庫，和這筆素材的庫別 midsole 不一樣',
    ),
    (
        '零件種類重複',
        _set('toe-a', types=['UP-005', 'UP-005']),
        'toe-a 測試鞋頭片：types 重複 UP-005',
    ),
    (
        '鞋款不在目錄裡',
        _set('toe-a', categories=['moon-boot']),
        'categories 的 moon-boot 不在目錄的鞋款裡',
    ),
    (
        '鞋款重複',
        _set('toe-a', categories=['casual', 'casual']),
        'categories 重複 casual',
    ),
    (
        '材料類別不在目錄裡',
        _set('toe-a', materials=['unobtainium']),
        'materials 的 unobtainium 不在目錄的材料類別裡',
    ),
    (
        '材料類別重複',
        _set('toe-a', materials=['leather', 'leather']),
        'materials 重複 leather',
    ),
    (
        '只有文字的素材卻有內容',
        _set('tread-a', status='idea'),
        'tread-a 測試大底紋路：status 是 idea（只有文字）時 payload 要是 null',
    ),
    (
        '草稿沒有內容',
        _set('toe-a', status='draft'),
        'toe-a 測試鞋頭片：status 是 idea（只有文字）時 payload 要是 null，其他狀態一定要有 payload',
    ),
    (
        '確認過的素材沒有內容',
        _set('tread-a', payload=None),
        'tread-a 測試大底紋路：status 是 idea',
    ),
    (
        '內容的路徑走到允許的範圍外面',
        _payload('tread-a', path='../outside.txt'),
        'payload 的路徑 ../outside.txt 走到 pack/ 外面去了',
    ),
    (
        '鞋楦套件的路徑走到允許的範圍外面',
        _payload('last-a', path='../../lasts/fixture'),
        'payload 的路徑 ../../lasts/fixture 走到 pack/ 外面去了',
    ),
    (
        '內容的檔案不存在',
        _payload('tread-a', path='shapes/missing.txt'),
        'payload 的路徑 shapes/missing.txt 找不到這個檔',
    ),
    (
        '內容指到資料夾，不是檔案',
        _payload('tread-a', path='shapes'),
        'payload 的路徑 shapes 找不到這個檔',
    ),
    (
        '鞋楦套件的資料夾不存在',
        _payload('last-a', path='lasts/missing'),
        'payload 的路徑 lasts/missing 不是鞋楦套件的資料夾（找不到 last.json）',
    ),
    (
        '鞋楦的內容指到單獨的檔案',
        _payload('last-a', path='shapes/tread.txt'),
        'payload 的路徑 shapes/tread.txt 不是鞋楦套件的資料夾',
    ),
    (
        '鞋楦套件的指紋和卡片記的不一樣',
        _payload('last-a', hash='sha256:' + '0' * 64),
        'last-a 測試鞋楦：內容和卡片記的指紋不一樣',
    ),
    (
        '單獨的檔案的指紋和卡片記的不一樣',
        _payload('tread-a', hash='sha256:' + 'f' * 64),
        f'tread-a 測試大底紋路：內容和卡片記的指紋不一樣（內容改過，或卡片沒有跟著更新）。現在的指紋是 {content_hash(TREAD)}',
    ),
    (
        '鞋楦庫的內容不是鞋楦套件的格式',
        _payload('last-a', format='text/plain'),
        'last 庫的內容格式要是 shoemaker.last，現在是 text/plain',
    ),
    (
        '鞋楦套件放在別的庫',
        _payload('tread-a', format='shoemaker.last'),
        'tread-a 測試大底紋路：內容是鞋楦套件（shoemaker.last），只能放在 last 庫',
    ),
    (
        '公開的素材包有私有區塊',
        lambda pack: pack.update(visibility='public'),
        'last-a 測試鞋楦：公開的素材包不能有 private 區塊',
    ),
    (
        '同一張卡片的舊版代號重複',
        _set('toe-a', legacy={'ids': ['old-1', 'old-1']}),
        'toe-a 測試鞋頭片：legacy.ids 重複 old-1',
    ),
    (
        '舊版的一筆被兩張卡片認走',
        _set('tread-a', legacy={'ids': ['old-2']}),
        '舊版的 old-2 同時被素材 toe-a 與 tread-a 認走',
    ),
    (
        '沒有搬的清單裡同一筆列了兩次',
        lambda pack: pack['excluded'].append(dict(pack['excluded'][0])),
        'excluded：舊版的 old-9 列了不只一次',
    ),
    (
        '列在沒有搬的清單裡，卻又搬了',
        lambda pack: pack['excluded'].append({'legacy': 'old-1', 'name': 'x', 'reason': 'y'}),
        'excluded：舊版的 old-1 列在沒有搬的清單裡，卻又是素材 toe-a 的來源',
    ),
    (
        '素材包是照別的目錄版本寫的',
        lambda pack: pack.update(catalog='0.1.0'),
        '這一包是照目錄 0.1.0 寫的，現在的目錄是',
    ),
]


def test_case_titles_are_unique() -> None:
    titles = [title for title, _, _ in CASES]
    assert len(set(titles)) == len(titles)


@pytest.mark.parametrize(
    ('mutate', 'expected'), [case[1:] for case in CASES], ids=[case[0] for case in CASES]
)
def test_each_rule_catches_a_broken_pack(
    mutate: Mutation, expected: str, good: Pack, folder: Path, builtin_catalog: CatalogFiles
) -> None:
    mutate(good)
    problems = check(good, folder, builtin_catalog)
    assert any(expected in problem for problem in problems), problems


def test_one_broken_rule_gives_one_problem(good: Pack, folder: Path, builtin_catalog: CatalogFiles) -> None:
    """一個地方弄壞只回報一個問題，不會連帶冒出一串。"""
    _item(good, 'toe-a')['materials'] = ['unobtainium']
    assert check(good, folder, builtin_catalog) == [
        '素材 toe-a 測試鞋頭片：materials 的 unobtainium 不在目錄的材料類別裡'
    ]


def test_a_private_pack_may_carry_private_blocks(
    good: Pack, folder: Path, builtin_catalog: CatalogFiles
) -> None:
    assert good['visibility'] == 'private'
    assert 'private' in _item(good, 'last-a')
    assert check(good, folder, builtin_catalog) == []


# ── 卡片的寫法：只管公開的包（docs/spec/library.md 的「卡片的寫法」）


def _name(card_id: str, name: str) -> Mutation:
    return _set(card_id, name={'zh': name})


def _summary(text: str) -> Mutation:
    return _set('toe-a', summary=text)


def _excluded_name(name: str) -> Mutation:
    return lambda pack: pack['excluded'][0].update(name=name)


WORDING_CASES: list[tuple[str, Mutation, str]] = [
    (
        '名稱用加號把兩件事併在一起',
        _name('toe-a', '膠印+高週波'),
        '素材 toe-a 膠印+高週波：名稱裡有「+」。一張卡片只寫一件事：本來就成對的兩件事用「與」連接',
    ),
    (
        '名稱用斜線把兩件事併在一起',
        _name('toe-a', '內腰紅標/綠標'),
        '名稱裡有「/」。一張卡片只寫一件事',
    ),
    (
        '名稱用全形的斜線也一樣',
        _name('toe-a', '鞋口／鞋領'),
        '名稱裡有「／」。一張卡片只寫一件事',
    ),
    (
        '名稱用星號寫數量',
        _name('toe-a', '泡棉*2'),
        '名稱裡有「*」。一張卡片只寫一件事',
    ),
    (
        '名稱用頓號把兩件事併在一起',
        _name('toe-a', '加厚鞋領、鞋舌'),
        '名稱裡有「、」。一張卡片只寫一件事',
    ),
    (
        '名稱用半形的括號',
        _name('toe-a', '做舊處理(上蠟)'),
        '素材 toe-a 做舊處理(上蠟)：名稱裡有半形的標點「(」「)」，請改用全形的「（」「）」',
    ),
    (
        '名稱裡有標誌的英文',
        _name('toe-a', 'Logo 電繡'),
        '素材 toe-a Logo 電繡：名稱裡有「Logo」。公開的素材包不收標誌與商標',
    ),
    (
        '名稱裡有標誌的中文',
        _name('toe-a', '側邊標誌'),
        '名稱裡有「標誌」。公開的素材包不收標誌與商標',
    ),
    (
        '名稱裡有識別牌',
        _name('toe-a', '金屬識別牌'),
        '名稱裡有「識別」。公開的素材包不收標誌與商標',
    ),
    (
        '名稱裡有尺寸',
        _name('toe-a', '8MM 泡棉中底'),
        '素材 toe-a 8MM 泡棉中底：名稱裡有尺寸或規格「8MM」。名稱只寫它是什麼，數字寫進說明或 measured',
    ),
    (
        '名稱裡有角度的規格',
        _name('toe-a', '360 度鞋帶'),
        '名稱裡有尺寸或規格「360 度」',
    ),
    (
        '名稱裡有年份',
        _name('toe-a', '2026 流行配色'),
        '名稱裡有「2026」。名稱不寫年份；流行的年份寫在 style.years',
    ),
    (
        '名稱裡有「年度」',
        _name('toe-a', '年度代表色'),
        '名稱裡有「年度」。名稱不寫年份',
    ),
    (
        '名稱附英文對照',
        _name('toe-a', '做舊上蠟（Vintage waxed treatment）'),
        '名稱裡有英文「Vintage」「waxed」「treatment」。名稱只寫中文，英文名稱寫在 name.en',
    ),
    (
        '名稱裡有沒翻譯的英文單字',
        _name('toe-a', '側邊 stripe 飾條'),
        '名稱裡有英文「stripe」',
    ),
    (
        '名稱的中文與英數之間沒有空格',
        _name('toe-a', 'D環鞋帶孔'),
        '素材 toe-a D環鞋帶孔：名稱的中文與英數之間要留一個半形空格（「D環」要寫成「D 環」）',
    ),
    (
        '兩張卡片的名稱一樣',
        _name('tread-a', CARD_NAMES['toe-a']),
        '名稱重複：「測試鞋頭片」（素材 toe-a、tread-a）。公開的包裡每張卡片的名稱要分得出來',
    ),
    (
        '說明沒有用句號結尾',
        _summary('鞋頭外面包一片橡膠防撞片，保護鞋頭不被磨破'),
        '素材 toe-a 測試鞋頭片：說明要以句號「。」結尾',
    ),
    (
        '說明用半形的逗號',
        _summary('鞋頭外面包一片橡膠防撞片,保護鞋頭不被磨破。'),
        '素材 toe-a 測試鞋頭片：說明裡有半形的標點「,」，請改用全形的「，」',
    ),
    (
        '說明用半形的分號與冒號',
        _summary('兩個功能:鞋頭外面包一片橡膠防撞片;保護鞋頭不被磨破。'),
        '說明裡有半形的標點「:」「;」，請改用全形的「：」「；」',
    ),
    (
        '說明用半形的括號',
        _summary('鞋頭外面包一片橡膠防撞片(有肋紋)，保護鞋頭不被磨破。'),
        '說明裡有半形的標點「(」「)」，請改用全形的「（」「）」',
    ),
    (
        '說明太短',
        _summary('橡膠防撞片。'),
        '素材 toe-a 測試鞋頭片：說明有 6 個字，太短了（要在 12 到 100 個字之間）',
    ),
    (
        '說明太長',
        _summary('鞋頭外面包一片橡膠防撞片，' * 8 + '保護鞋頭。'),
        '說明有 109 個字，太長了（要在 12 到 100 個字之間）',
    ),
    (
        '說明超過兩句',
        _summary('鞋頭外面包一片橡膠防撞片。邊緣車一圈縫線。保護鞋頭不被磨破。'),
        '素材 toe-a 測試鞋頭片：說明有 3 句，請收成一到兩句',
    ),
    (
        '說明的中文與英數之間沒有空格',
        _summary('鞋頭外面包一片TPU防撞片，保護鞋頭不被磨破。'),
        '說明的中文與英數之間要留一個半形空格（「片T」要寫成「片 T」）',
    ),
    (
        '說明的數字與單位之間沒有空格',
        _summary('橡膠大底上排列 4–5mm 高的顆粒齒紋，重點是抓地力。'),
        '說明裡的數字與單位之間要空一格（「5mm」要寫成「5 mm」）',
    ),
    (
        '沒有搬的清單裡，名稱用斜線併寫',
        _excluded_name('金屬牌/燙印標誌'),
        'excluded 的 old-9 金屬牌/燙印標誌：名稱裡有「/」。一張卡片只寫一件事',
    ),
    (
        '沒有搬的清單裡，名稱附英文',
        _excluded_name('金屬 logo 牌'),
        'excluded 的 old-9 金屬 logo 牌：名稱裡有英文「logo」',
    ),
]


def test_wording_case_titles_are_unique() -> None:
    titles = [title for title, _, _ in WORDING_CASES]
    assert len(set(titles)) == len(titles)


@pytest.mark.parametrize(
    ('mutate', 'expected'), [case[1:] for case in WORDING_CASES], ids=[case[0] for case in WORDING_CASES]
)
def test_each_wording_rule_catches_a_broken_public_pack(
    mutate: Mutation, expected: str, good: Pack, folder: Path, builtin_catalog: CatalogFiles
) -> None:
    """同一個寫法：公開的包被擋下，而且只回報這一個問題；私有的包照樣通過。"""
    public = to_public(good)
    assert check(public, folder, builtin_catalog) == []
    mutate(public)
    problems = check(public, folder, builtin_catalog)
    assert len(problems) == 1, problems
    assert expected in problems[0]

    mutate(good)
    assert good['visibility'] == 'private'
    assert check(good, folder, builtin_catalog) == []


def test_a_private_pack_may_keep_its_own_wording(
    good: Pack,
    folder: Path,
    tmp_path: Path,
    builtin_catalog: CatalogFiles,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """私有的包（例如自己公司的材料表）照樣本原來的寫法寫，檢查不擋；匯出成公開的複本時才會被列出來。"""
    _item(good, 'toe-a').update(name={'zh': 'logo印+高週波'}, summary='logo以膠印/亮油方式呈現')
    _item(good, 'tread-a').update(name={'zh': '8MM EVA*2'}, summary='中底以8mm EVA雙層疊加增加緩震厚度')
    _item(good, 'last-a').update(name={'zh': '8MM EVA*2'})
    good['excluded'][0]['name'] = '金屬盾牌logo牌/銀箔燙印logo'
    assert check(good, folder, builtin_catalog) == []

    _write(folder, good)
    assert main(['library', 'check', str(folder)]) == 0
    assert main(['library', 'export', '--public', str(folder), str(tmp_path / 'public')]) == 1
    out = capsys.readouterr().out
    assert '素材 toe-a logo印+高週波：名稱裡有「+」' in out
    assert '名稱重複：「8MM EVA*2」（素材 last-a、tread-a）' in out
    assert 'excluded 的 old-9 金屬盾牌logo牌/銀箔燙印logo：名稱裡有「/」' in out


def test_excluded_names_may_say_what_mark_was_left_out(
    good: Pack, folder: Path, builtin_catalog: CatalogFiles
) -> None:
    """沒有搬的清單本來就在說明不收的是哪一個標誌，所以名稱可以出現「標誌」；格式的規則照樣要守。"""
    public = to_public(good)
    public['excluded'][0]['name'] = '盾牌形金屬標誌牌與銀箔燙印標誌'
    assert check(public, folder, builtin_catalog) == []


@pytest.mark.parametrize(
    'name',
    [
        '華夫格大底',
        '膠印與高週波壓合',
        'TPU 鞋頭防撞片',
        'ePTFE 防水透氣膜',
        'D 環鞋帶孔',
        'T 字帶',
        '示範鞋楦 A（運動鞋型）',
        '3D 列印中底',
    ],
)
def test_names_in_the_house_style_pass(name: str) -> None:
    """大寫的縮寫、單一個字母、全形括號都是允許的寫法。"""
    assert name_problems(name) == []


def test_a_size_in_a_name_is_reported_once() -> None:
    """尺寸已經指出來了，就不再為同一個字多報「沒有空格」與「英文」。"""
    assert len(name_problems('帆船鞋360度鞋帶')) == 1
    assert len(name_problems('8mm泡棉中底')) == 1
    assert len(name_problems('logo電繡')) == 1


@pytest.mark.parametrize(
    'text',
    [
        '橡膠大底上排列 4–5 mm 高的顆粒齒紋，前掌另外貼一層耐磨橡膠。重點是鬆軟地面的抓地力。',
        '比傳統 EVA 泡棉輕，回彈高。',
        'PEBA（聚醚嵌段醯胺）用超臨界發泡的做法做成泡棉；比傳統的泡棉輕。',
        '字' * (SUMMARY_MIN - 1) + '。',
        '字' * (SUMMARY_MAX - 1) + '。',
    ],
)
def test_summaries_in_the_house_style_pass(text: str) -> None:
    assert summary_problems(text) == []


def test_a_last_package_with_problems_is_reported(
    good: Pack, folder: Path, builtin_catalog: CatalogFiles
) -> None:
    """套件的資料夾裡多了清單沒列的檔：卡片的指紋還是對的，但套件自己不完整。"""
    (folder / 'lasts' / 'fixture' / 'extra.obj').write_text('v 0 0 0\n', encoding='utf-8')
    assert check(good, folder, builtin_catalog) == [
        '素材 last-a 測試鞋楦：鞋楦套件 fixture 有問題：extra.obj：資料夾裡有，清單裡沒有列'
    ]


def test_changing_the_last_package_is_noticed(
    good: Pack, folder: Path, builtin_catalog: CatalogFiles
) -> None:
    path = folder / 'lasts' / 'fixture' / 'last.json'
    path.write_text(path.read_text(encoding='utf-8').replace('"42"', '"43"'), encoding='utf-8')
    problems = check(good, folder, builtin_catalog)
    assert len(problems) == 1
    assert f'現在的指紋是 {fingerprint(folder / "lasts/fixture")}' in problems[0]


def test_changing_a_payload_file_is_noticed(good: Pack, folder: Path, builtin_catalog: CatalogFiles) -> None:
    (folder / 'shapes' / 'tread.txt').write_bytes(TREAD + b'x')
    problems = check(good, folder, builtin_catalog)
    assert len(problems) == 1
    assert '素材 tread-a 測試大底紋路：內容和卡片記的指紋不一樣' in problems[0]


def test_deprecated_part_types_are_reported(
    good: Pack, folder: Path, broken_catalog: Callable[[str, Mutation], CatalogFiles]
) -> None:
    def retire(data: dict[str, Any]) -> None:
        next(c for c in data['components'] if c['code'] == 'UP-005')['deprecated'] = True

    problems = check(good, folder, broken_catalog('components.json', retire))
    assert problems == ['素材 toe-a 測試鞋頭片：types 的 UP-005 鞋頭外覆片 已停用']


@pytest.mark.parametrize(
    ('table', 'entry_id', 'expected'),
    [
        ('shelves', 'upper', "素材 toe-a 測試鞋頭片：shelf 的值 'upper' 不在目錄的 shelves 裡"),
        ('zones', 'toe', "素材 toe-a 測試鞋頭片：zone 的值 'toe' 不在目錄的 zones 裡"),
    ],
)
def test_shelf_and_zone_must_exist_in_the_catalog(
    table: str,
    entry_id: str,
    expected: str,
    good: Pack,
    folder: Path,
    broken_catalog: Callable[[str, Mutation], CatalogFiles],
) -> None:
    """形狀只收目錄現在有的庫別與部位，所以這條規則要把目錄的那一項拿掉才會踩到。"""

    def drop(data: dict[str, Any]) -> None:
        data[table] = [entry for entry in data[table] if entry['id'] != entry_id]

    assert expected in check(good, folder, broken_catalog('library.json', drop))


def test_shape_problems_come_first_and_alone(good: Pack, folder: Path, builtin_catalog: CatalogFiles) -> None:
    """形狀不對時只回報形狀的問題：後面的規則都假設形狀是對的。"""
    good['catalog'] = '0.1.0'
    good['items'][0]['shelf'] = 'sole'
    problems = check(good, folder, builtin_catalog)
    assert len(problems) == 1
    assert problems[0].startswith('library.json items.0.shelf：值 "sole" 不在允許的值裡')


def test_summary_of_something_that_is_not_a_pack() -> None:
    assert summary([]) == '素材包（格式不對）'
    assert summary({'id': 'x', 'visibility': 'public', 'items': []}) == '素材包 x（公開）：素材 0 筆'


def test_payloads_of_a_pack_in_the_repo_may_point_anywhere_in_the_repo(tmp_path: Path) -> None:
    """專案裡的素材包可以指到專案裡別的資料夾（示範鞋楦在 data/lasts/）；專案外的只能指到自己裡面。"""
    assert default_root(starter_pack_dir()) == repo_root()
    assert default_root(tmp_path) == tmp_path.resolve()


def test_only_the_last_shelf_has_a_payload_format_so_far() -> None:
    """其他庫的內容格式還沒定（docs/spec/library.md）；定了一種，這裡與總覽要一起改。"""
    assert PAYLOAD_FORMATS == {'last': 'shoemaker.last'}


# ── 兩種語言共用的範例與案例


@pytest.mark.parametrize('name', VALID)
def test_valid_examples_pass_every_check(name: str, builtin_catalog: CatalogFiles) -> None:
    pack = _json(valid_path(name))
    files = at_version(builtin_catalog, pack['catalog'])
    assert check(pack, valid_path(name).parent, files) == []


def test_the_public_example_is_the_public_copy_of_the_full_one() -> None:
    """和 TypeScript 端的 ``toPublic`` 用同一份答案。"""
    full = _json(valid_path('full'))
    before = copy.deepcopy(full)
    assert to_public(full) == _json(valid_path('full-public'))
    assert full == before
    assert to_public(to_public(full)) == to_public(full)


def test_a_newer_pack_only_says_to_update_the_program(
    good: Pack, folder: Path, builtin_catalog: CatalogFiles
) -> None:
    """版本比程式新的包一定有不認得的欄位；只說「請更新程式」，和 TypeScript 端同一句話。"""
    good['version'] = 1
    good['items'][0]['future'] = True
    assert check(good, folder, builtin_catalog) == [
        'library.json version：這個檔案是第 1 版的格式，這個程式只讀得懂到第 0 版。請更新程式。'
    ]


def test_shape_case_names_are_unique() -> None:
    names = [case['name'] for case in SHAPE_CASES]
    assert len(set(names)) == len(names) > 60


@pytest.mark.parametrize('case', SHAPE_CASES, ids=[case['name'] for case in SHAPE_CASES])
def test_shape_cases_are_rejected_where_expected(case: dict[str, Any], builtin_catalog: CatalogFiles) -> None:
    document = apply_edits(_json(valid_path(case['base'])), case['edit'])
    problems = check(document, valid_path(case['base']).parent, builtin_catalog)
    assert problems
    for problem in problems:
        assert problem.startswith('library.json '), problem
        where = problem.removeprefix('library.json ').split('：', 1)[0]
        at = case['at']
        assert at == '' or where == at or where.startswith(f'{at}.'), problem


SIZES = (
    'weight',
    'thickness',
    'hardness',
    'density',
    'stack-heel',
    'stack-forefoot',
    'length',
    'width',
    'girth',
)
"""量出來的大小。這份清單在這裡重寫一次：Schema 把哪一項漏掉了，下面的測試才看得出來。"""


def _measured(measure: str, value: float) -> Any:
    document = _json(valid_path('full'))
    document['items'][1].setdefault('measured', {})[measure] = {
        'value': value,
        'unit': '單位',
        'basis': 'measured',
    }
    return document


@pytest.mark.parametrize('measure', SIZES)
@pytest.mark.parametrize('value', [0, -0.5])
def test_a_measured_size_must_be_above_zero(
    measure: str, value: float, builtin_catalog: CatalogFiles
) -> None:
    """負的厚度或重量沒有意義，放進來會一路算到重量與 3D，所以讀檔的時候就擋。"""
    problems = check(_measured(measure, value), valid_path('full').parent, builtin_catalog)
    assert problems == [f'library.json items.1.measured.{measure}.value：要大於 0，現在是 {value}']


@pytest.mark.parametrize('measure', SIZES)
def test_the_smallest_measured_size_is_accepted(measure: str, builtin_catalog: CatalogFiles) -> None:
    assert check(_measured(measure, 0.001), valid_path('full').parent, builtin_catalog) == []


@pytest.mark.parametrize('value', [0, -4])
def test_a_measured_drop_may_be_zero_or_negative(value: float, builtin_catalog: CatalogFiles) -> None:
    """前後落差是兩個厚度相減：平底的是零，前掌比後跟高的是負的。"""
    assert check(_measured('drop', value), valid_path('full').parent, builtin_catalog) == []


def test_every_measure_has_a_rule() -> None:
    """清單多了一項而沒有決定它能不能是零或負的，這裡會擋。"""
    schema = _json(repo_root() / 'schema' / 'shoemaker.library.schema.json')
    measured = schema['properties']['items']['items']['properties']['measured']
    assert set(measured['properties']) == {*SIZES, 'drop'}


# ── 匯出公開的複本


def test_export_writes_a_public_copy_with_its_payloads(
    good: Pack, folder: Path, tmp_path: Path, builtin_catalog: CatalogFiles
) -> None:
    before = copy.deepcopy(good)
    out = tmp_path / 'out'
    public = export_public(good, folder, out)

    assert good == before
    assert _json(out / 'library.json') == public
    assert public['visibility'] == 'public'
    assert all('private' not in item for item in public['items'])
    assert [item['payload'] and item['payload']['path'] for item in public['items']] == [
        'payload/last-a/fixture',
        None,
        'payload/tread-a/tread.txt',
    ]
    assert (out / 'payload' / 'tread-a' / 'tread.txt').read_bytes() == TREAD
    assert fingerprint(out / 'payload' / 'last-a' / 'fixture') == before['items'][0]['payload']['hash']
    # 匯出的結果自己就是一個完整的素材包：內容都在資料夾裡，不用再往外找
    assert check(public, out, builtin_catalog, root=out) == []
    assert 'T-1' not in (out / 'library.json').read_text(encoding='utf-8')


def test_export_refuses_a_folder_that_already_has_files(good: Pack, folder: Path, tmp_path: Path) -> None:
    out = tmp_path / 'out'
    out.mkdir()
    (out / 'notes.txt').write_text('x', encoding='utf-8')
    with pytest.raises(ValueError, match='已經有東西了'):
        export_public(good, folder, out)
    assert sorted(path.name for path in out.iterdir()) == ['notes.txt']


# ── 總覽


def test_overview_lists_every_part_type_item_and_excluded_entry(builtin_catalog: CatalogFiles) -> None:
    pack: Any = read_pack(starter_pack_dir())
    text = build(builtin_catalog, pack)
    assert text.endswith('\n')
    assert text == build(builtin_catalog, pack)
    for heading in (
        '## 一、結構系統',
        '## 二、庫別 × 部位',
        '## 三、各庫的內容',
        '## 四、',
        '## 五、各庫還缺什麼',
    ):
        assert heading in text, heading
    for component in builtin_catalog.components['components']:
        assert f'| {component["code"]} | {component["zh"]} |' in text, component['code']
    for item in pack['items']:
        assert f'| {item["name"]["zh"].replace("|", "／")} |' in text, item['id']
    for entry in pack['excluded']:
        assert f'| `{entry["legacy"]}` | {entry["name"]} |' in text, entry['legacy']
    for table in ('shelves', 'systems'):
        for entry in builtin_catalog.library[table]:
            assert f'### {entry["zh"]}' in text, entry['id']


def test_overview_counts_add_up(builtin_catalog: CatalogFiles) -> None:
    """矩陣每一列的「合計」等於那個庫的零件種類與素材的數目。"""
    pack: Any = read_pack(starter_pack_dir())
    text = build(builtin_catalog, pack)
    for shelf in builtin_catalog.library['shelves']:
        types = sum(1 for c in builtin_catalog.components['components'] if c['shelf'] == shelf['id'])
        cards = sum(1 for item in pack['items'] if item['shelf'] == shelf['id'])
        rows = [line for line in text.splitlines() if line.startswith(f'| {shelf["zh"]} | ')]
        assert any(row.endswith(f'| {types}／{cards} |') for row in rows), shelf['id']
        assert f'**起始素材包（{cards} 筆）**' in text or pack['id'] != 'starter'


def test_overview_of_a_pack_without_items_or_excluded_entries(builtin_catalog: CatalogFiles) -> None:
    pack = _json(valid_path('minimal'))
    text = build(builtin_catalog, pack | {'items': []})
    assert '一筆素材都沒有' in text
    assert '## 四、沒有從舊版搬過來的條目（0 筆）' in text


# ── 指令列


def _write(folder: Path, pack: Pack) -> Path:
    path = folder / 'library.json'
    path.write_text(json.dumps(pack, ensure_ascii=False), encoding='utf-8')
    return path


def test_cli_check_passes_on_the_starter_pack(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(['library', 'check', str(starter_pack_dir())]) == 0
    out = capsys.readouterr().out
    assert out.startswith('素材包 starter（公開）：素材 ')
    assert out.endswith('筆，問題 0 個\n')


def test_cli_check_accepts_a_pack_file_and_several_packs(capsys: pytest.CaptureFixture[str]) -> None:
    paths = [str(valid_path('minimal')), str(starter_pack_dir() / 'library.json')]
    assert main(['library', 'check', *paths]) == 0
    assert capsys.readouterr().out.count('問題 0 個') == 2


def test_cli_check_lists_problems_and_fails(
    good: Pack, folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _item(good, 'toe-a')['types'] = ['UP-999']
    _write(folder, good)
    assert main(['library', 'check', str(folder)]) == 1
    out = capsys.readouterr().out
    assert '素材包 test-pack（私有）：素材 3 筆，問題 1 個' in out
    assert '  - 素材 toe-a 測試鞋頭片：types 的 UP-999 不在零件目錄裡' in out


def test_cli_check_fails_when_any_pack_has_problems(
    good: Pack, folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    good['catalog'] = '0.1.0'
    _write(folder, good)
    assert main(['library', 'check', str(starter_pack_dir()), str(folder)]) == 1
    assert '問題 0 個' in capsys.readouterr().out


def test_cli_check_reports_a_missing_pack_without_a_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(['library', 'check', str(tmp_path / 'nowhere')]) == 2
    assert capsys.readouterr().err.startswith('沒辦法執行：')


def test_cli_export_public(
    good: Pack, folder: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _write(folder, good)
    out = tmp_path / 'public'
    assert main(['library', 'export', '--public', str(folder), str(out)]) == 0
    assert '已匯出到 public：素材包 test-pack（公開）：素材 3 筆，問題 0 個' in capsys.readouterr().out
    exported = _json(out / 'library.json')
    assert exported['visibility'] == 'public'
    assert main(['library', 'check', str(out)]) == 0


def test_cli_export_warns_about_measured_and_supplier_items(
    good: Pack, folder: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """匯出只拿掉 private 區塊，不判斷內容能不能公開；來源是量測或供應商的要提醒人自己確認。"""
    _item(good, 'last-a')['origin'] = 'measured'
    _write(folder, good)
    assert main(['library', 'export', '--public', str(folder), str(tmp_path / 'public')]) == 0
    out = capsys.readouterr().out
    assert '注意：有 1 筆素材的來源是量測或供應商（測試鞋楦）' in out


def test_cli_export_needs_the_public_flag(good: Pack, folder: Path, tmp_path: Path) -> None:
    _write(folder, good)
    with pytest.raises(SystemExit) as stop:
        main(['library', 'export', str(folder), str(tmp_path / 'public')])
    assert stop.value.code == 2


def test_cli_export_refuses_a_pack_with_problems(
    good: Pack, folder: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    good['catalog'] = '0.1.0'
    _write(folder, good)
    out = tmp_path / 'public'
    assert main(['library', 'export', '--public', str(folder), str(out)]) == 1
    assert '素材包有 1 個問題，要先修好才能匯出' in capsys.readouterr().out
    assert not out.exists()


def test_cli_export_into_a_used_folder_is_reported_without_a_traceback(
    good: Pack, folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _write(folder, good)
    assert main(['library', 'export', '--public', str(folder), str(folder)]) == 2
    assert '已經有東西了' in capsys.readouterr().err


def test_overview_in_the_repo_is_up_to_date(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(['library', 'overview', '--check']) == 0
    assert 'library-overview.md 是最新的' in capsys.readouterr().out


def test_cli_overview_writes_and_checks_a_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    output = tmp_path / 'overview.md'
    assert main(['library', 'overview', '--output', str(output), '--check']) == 1
    assert '請執行 shoemaker library overview 重新產生' in capsys.readouterr().out
    assert main(['library', 'overview', '--output', str(output)]) == 0
    assert output.read_text(encoding='utf-8').startswith('# 素材庫總覽\n')
    assert main(['library', 'overview', '--output', str(output), '--check']) == 0
    output.write_text(output.read_text(encoding='utf-8') + '手改的一行\n', encoding='utf-8')
    assert main(['library', 'overview', '--output', str(output), '--check']) == 1


def test_cli_overview_of_a_private_pack_never_lands_in_the_public_document(
    good: Pack, folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """私有素材包的總覽列出每一筆素材的名稱；預設的輸出檔是公開的文件，不指定輸出就會把它蓋掉。

    只檢查的時候也要擋：拿私有的總覽去比公開的文件，會說「不一致、請重新產生」，等於叫人去蓋掉它。
    """
    _write(folder, good)
    public = repo_root() / 'docs' / 'library-overview.md'
    before = public.read_bytes()
    try:
        for more in ([], ['--check']):
            assert main(['library', 'overview', '--pack', str(folder), *more]) == 1
            said = capsys.readouterr().out
            assert '這是私有的素材包' in said
            assert 'docs/library-overview.md 是公開的文件' in said
            assert '請用 --output 指定 private/ 底下或專案以外的位置' in said
            assert '重新產生' not in said
        assert public.read_bytes() == before
    finally:
        if public.read_bytes() != before:  # 沒擋住的時候，也不要把公開的文件留在被蓋掉的狀態
            public.write_bytes(before)


@pytest.mark.parametrize('place', ['docs/_private-overview.md', 'private/../docs/_private-overview.md'])
def test_cli_overview_of_a_private_pack_stays_out_of_the_repo(
    good: Pack, folder: Path, capsys: pytest.CaptureFixture[str], place: str
) -> None:
    """指定了輸出檔也一樣：在專案裡、又不在 private/ 底下的位置，寫下去就可能被提交。"""
    _write(folder, good)
    output = repo_root() / place
    try:
        assert main(['library', 'overview', '--pack', str(folder), '--output', str(output)]) == 1
        assert '_private-overview.md 在專案裡' in capsys.readouterr().out
        assert not output.exists()
    finally:
        output.unlink(missing_ok=True)


def test_cli_overview_of_a_private_pack_goes_where_it_is_safe(
    good: Pack, folder: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _write(folder, good)
    output = tmp_path / 'overview.md'
    assert main(['library', 'overview', '--pack', str(folder), '--output', str(output)]) == 0
    assert CARD_NAMES['toe-a'] in output.read_text(encoding='utf-8')
    capsys.readouterr()
    # private/ 底下可以。用只檢查的方式問，不真的寫進專案的 private/
    inside = repo_root() / 'private' / 'nowhere' / 'overview.md'
    assert main(['library', 'overview', '--pack', str(folder), '--output', str(inside), '--check']) == 1
    said = capsys.readouterr().out
    assert '這是私有的素材包' not in said
    assert '請執行 shoemaker library overview 重新產生' in said
    assert not inside.exists()


def test_cli_overview_refuses_a_pack_with_problems(
    good: Pack, folder: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    good['catalog'] = '0.1.0'
    _write(folder, good)
    output = tmp_path / 'overview.md'
    assert main(['library', 'overview', '--pack', str(folder), '--output', str(output)]) == 1
    assert '要先修好才能產生總覽' in capsys.readouterr().out
    assert not output.exists()
