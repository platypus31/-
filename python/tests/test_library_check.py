"""素材包：形狀、規則、公開的複本、匯出、總覽與指令列。

每一條規則都有一個「把資料弄壞，檢查就抓得到」的案例（``CASES``）。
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
from shoemaker.paths import repo_root, starter_pack_dir

FIXTURES = repo_root() / 'fixtures'
VALID = ['minimal', 'full', 'full-public']
SHAPE_CASES: list[dict[str, Any]] = json.loads(
    (FIXTURES / 'library' / 'invalid' / 'shape.json').read_text(encoding='utf-8')
)['cases']
TREAD = '測試用的大底紋路（不是真的形狀檔）\n'.encode()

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
            'name': {'zh': f'測試素材 {card_id}'},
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
        '素材 toe-a 測試素材 toe-a：types 的 UP-999 不在零件目錄裡',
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
        'toe-a 測試素材 toe-a：types 重複 UP-005',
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
        'tread-a 測試素材 tread-a：status 是 idea（只有文字）時 payload 要是 null',
    ),
    (
        '草稿沒有內容',
        _set('toe-a', status='draft'),
        'toe-a 測試素材 toe-a：status 是 idea（只有文字）時 payload 要是 null，其他狀態一定要有 payload',
    ),
    (
        '確認過的素材沒有內容',
        _set('tread-a', payload=None),
        'tread-a 測試素材 tread-a：status 是 idea',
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
        'last-a 測試素材 last-a：內容和卡片記的指紋不一樣',
    ),
    (
        '單獨的檔案的指紋和卡片記的不一樣',
        _payload('tread-a', hash='sha256:' + 'f' * 64),
        f'tread-a 測試素材 tread-a：內容和卡片記的指紋不一樣（內容改過，或卡片沒有跟著更新）。現在的指紋是 {content_hash(TREAD)}',
    ),
    (
        '鞋楦庫的內容不是鞋楦套件的格式',
        _payload('last-a', format='text/plain'),
        'last 庫的內容格式要是 shoemaker.last，現在是 text/plain',
    ),
    (
        '鞋楦套件放在別的庫',
        _payload('tread-a', format='shoemaker.last'),
        'tread-a 測試素材 tread-a：內容是鞋楦套件（shoemaker.last），只能放在 last 庫',
    ),
    (
        '公開的素材包有私有區塊',
        lambda pack: pack.update(visibility='public'),
        'last-a 測試素材 last-a：公開的素材包不能有 private 區塊',
    ),
    (
        '同一張卡片的舊版代號重複',
        _set('toe-a', legacy={'ids': ['old-1', 'old-1']}),
        'toe-a 測試素材 toe-a：legacy.ids 重複 old-1',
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
        '素材 toe-a 測試素材 toe-a：materials 的 unobtainium 不在目錄的材料類別裡'
    ]


def test_a_private_pack_may_carry_private_blocks(
    good: Pack, folder: Path, builtin_catalog: CatalogFiles
) -> None:
    assert good['visibility'] == 'private'
    assert 'private' in _item(good, 'last-a')
    assert check(good, folder, builtin_catalog) == []


def test_a_last_package_with_problems_is_reported(
    good: Pack, folder: Path, builtin_catalog: CatalogFiles
) -> None:
    """套件的資料夾裡多了清單沒列的檔：卡片的指紋還是對的，但套件自己不完整。"""
    (folder / 'lasts' / 'fixture' / 'extra.obj').write_text('v 0 0 0\n', encoding='utf-8')
    assert check(good, folder, builtin_catalog) == [
        '素材 last-a 測試素材 last-a：鞋楦套件 fixture 有問題：extra.obj：資料夾裡有，清單裡沒有列'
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
    assert '素材 tread-a 測試素材 tread-a：內容和卡片記的指紋不一樣' in problems[0]


def test_deprecated_part_types_are_reported(
    good: Pack, folder: Path, broken_catalog: Callable[[str, Mutation], CatalogFiles]
) -> None:
    def retire(data: dict[str, Any]) -> None:
        next(c for c in data['components'] if c['code'] == 'UP-005')['deprecated'] = True

    problems = check(good, folder, broken_catalog('components.json', retire))
    assert problems == ['素材 toe-a 測試素材 toe-a：types 的 UP-005 鞋頭外覆片 已停用']


@pytest.mark.parametrize(
    ('table', 'entry_id', 'expected'),
    [
        ('shelves', 'upper', "素材 toe-a 測試素材 toe-a：shelf 的值 'upper' 不在目錄的 shelves 裡"),
        ('zones', 'toe', "素材 toe-a 測試素材 toe-a：zone 的值 'toe' 不在目錄的 zones 裡"),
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
    assert '  - 素材 toe-a 測試素材 toe-a：types 的 UP-999 不在零件目錄裡' in out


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
    assert '注意：有 1 筆素材的來源是量測或供應商（測試素材 last-a）' in out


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


def test_cli_overview_refuses_a_pack_with_problems(
    good: Pack, folder: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    good['catalog'] = '0.1.0'
    _write(folder, good)
    output = tmp_path / 'overview.md'
    assert main(['library', 'overview', '--pack', str(folder), '--output', str(output)]) == 1
    assert '要先修好才能產生總覽' in capsys.readouterr().out
    assert not output.exists()
