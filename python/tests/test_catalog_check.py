"""目錄檢查：把目錄資料逐一弄壞，確認每一條規則都會報錯。

每個案例複製一份內建目錄、改壞一個地方、跑檢查，再確認問題清單裡有預期的那一句。
沒改過的目錄則必須完全沒有問題。
"""

from collections.abc import Callable
from typing import Any

import pytest

from shoemaker.catalog import CatalogFiles
from shoemaker.catalog.check import check, summary

type Data = dict[str, Any]
type Mutation = Callable[[Data], object]


def component(data: Data, code: str) -> Data:
    found: Data = next(c for c in data['components'] if c['code'] == code)
    return found


def material(data: Data, class_id: str) -> Data:
    found: Data = next(m for m in data['classes'] if m['id'] == class_id)
    return found


def retire(data: Data, code: str, replaced_by: str | None = None) -> None:
    component(data, code).update(deprecated=True, replacedBy=replaced_by)


def retire_pair(data: Data) -> None:
    retire(data, 'MD-012', 'MD-011')
    retire(data, 'MD-011')


C, M, L, G = 'components.json', 'material-classes.json', 'legacy-aliases.json', 'catalog.json'

# （說明, 檔案, 怎麼弄壞, 問題清單裡應該出現的字）。一個案例一行，當成表格看。
# fmt: off
CASES: list[tuple[str, str, Mutation, str]] = [
    # ── 零件目錄：編號
    ('刪掉一筆零件', C, lambda d: d['components'].pop(5), 'UP：編號要從 001 連號'),
    ('筆數不對', C, lambda d: d['components'].pop(15), 'UP：應有 16 筆，現在 15 筆'),
    ('編號重複', C, lambda d: component(d, 'UP-002').update(code='UP-001'), '編號重複'),
    ('編號格式錯', C, lambda d: component(d, 'UP-002').update(code='UP-2'), 'components.1.code：編號要寫成 UP-001 的形式'),
    ('編號的前綴不存在', C, lambda d: component(d, 'UP-002').update(code='XX-002'), '編號要寫成 UP-001 的形式'),
    ('編號後面多一個換行', C, lambda d: component(d, 'UP-002').update(code='UP-002\n'), 'components.1.code：編號要寫成 UP-001 的形式'),
    ('順序亂掉', C, lambda d: d['components'].reverse(), '請依模組順序、再依編號排列'),
    # ── 零件目錄：欄位
    ('缺欄位', C, lambda d: component(d, 'UP-002').pop('function'), 'components.1：缺欄位 function'),
    ('不認得的欄位', C, lambda d: component(d, 'UP-002').update(colour='red'), 'components.1：不認得的欄位 colour'),
    ('英文名稱空白', C, lambda d: component(d, 'UP-002').update(en=' '), 'components.1.en：不能是空白'),
    ('名稱不是字串', C, lambda d: component(d, 'UP-002').update(zh=7), 'components.1.zh：型別應為字串'),
    ('中文名稱重複', C, lambda d: component(d, 'UP-002').update(zh='鞋面前片'), '中文名稱重複：鞋面前片'),
    ('英文名稱重複', C, lambda d: component(d, 'UP-002').update(en='Vamp'), '英文名稱重複：Vamp'),
    ('safety 寫 false', C, lambda d: component(d, 'UP-001').update(safety=False), 'safety：應為 true，現在是 false'),
    ('review 空白', C, lambda d: component(d, 'UP-001').update(review=''), 'components.0.review：不能是空白'),
    # ── 零件目錄：三個分類
    ('角色不在清單裡', C, lambda d: component(d, 'UP-001').update(role='thing'), 'role：值 "thing" 不在允許的值裡'),
    ('零件沒有外形', C, lambda d: component(d, 'UP-001').update(geometry='none'), '零件一定有外形'),
    ('零件沒有位置', C, lambda d: component(d, 'UP-001').update(visibility='none'), '零件一定有位置'),
    ('耗材有外形', C, lambda d: component(d, 'AS-001').update(geometry='panel'), '只有零件有自己的外形'),
    ('耗材有位置', C, lambda d: component(d, 'AS-001').update(visibility='exposed'), '耗材與邊的加量沒有位置'),
    ('耗材掛在零件上', C, lambda d: component(d, 'AS-001').update(host=['OS-001']), '耗材與邊的加量不用 host'),
    # ── 零件目錄：掛在哪個零件上
    ('特徵沒有 host', C, lambda d: component(d, 'OS-006').pop('host'), '特徵與表面處理要用 host'),
    ('host 是空清單', C, lambda d: component(d, 'OS-006').update(host=[]), 'host：至少要有 1 項，現在 0 項'),
    ('host 不存在', C, lambda d: component(d, 'OS-006').update(host=['OS-099']), 'host 指到不存在的編號 OS-099'),
    ('host 不是零件', C, lambda d: component(d, 'OS-006').update(host=['OS-005']), 'host OS-005 不是零件'),
    ('host 重複', C, lambda d: component(d, 'OS-006').update(host=['OS-001', 'OS-001']), 'host 重複 OS-001'),
    ('零件有 host', C, lambda d: component(d, 'UP-001').update(host=['UP-002']), '零件不掛在別的零件下'),
    # ── 零件目錄：細分關係
    ('parent 不存在', C, lambda d: component(d, 'UP-003').update(parent='UP-099'), 'parent 指到不存在的編號 UP-099'),
    ('parent 角色不同', C, lambda d: component(d, 'UP-003').update(parent='AS-001'), 'parent AS-001 的角色不同'),
    ('parent 繞圈', C, lambda d: component(d, 'UP-002').update(parent='UP-003'), 'parent 繞成一圈'),
    ('parent 指到自己', C, lambda d: component(d, 'UP-002').update(parent='UP-002'), 'parent 繞成一圈'),
    # ── 零件目錄：常用材料
    ('材料類別不存在', C, lambda d: component(d, 'UP-001')['commonMaterials'].append('unobtainium'), '材料類別 unobtainium 不在'),
    ('材料類別重複', C, lambda d: component(d, 'UP-001')['commonMaterials'].append('mesh'), '材料類別重複 mesh'),
    ('零件沒有材料', C, lambda d: component(d, 'UP-001').update(commonMaterials=[]), '零件至少要對到一個材料類別'),
    ('材料不是清單', C, lambda d: component(d, 'AS-001').update(commonMaterials='pu'), 'commonMaterials：型別應為清單'),
    # ── 零件目錄：別名
    ('別名少一個', C, lambda d: component(d, 'TC-009').pop('aliases'), '別名應有 4 個，現在 3 個'),
    ('別名和別筆同名', C, lambda d: component(d, 'TC-009')['aliases'][0].update(zh='鞋帶'), '別名 鞋帶 和 AC-001 的名稱相同'),
    ('別名同模組', C, lambda d: component(d, 'TC-009')['aliases'][0].update(module='C'), '不會和自己同模組'),
    ('別名模組不存在', C, lambda d: component(d, 'TC-009')['aliases'][0].update(module='Z'), 'aliases.0.module：值 "Z" 不在允許的值裡'),
    ('別名缺欄位', C, lambda d: component(d, 'TC-009')['aliases'][0].pop('function'), 'aliases.0：缺欄位 function'),
    # ── 零件目錄：停用
    ('停用沒寫取代者', C, lambda d: component(d, 'MD-012').update(deprecated=True), '停用的條目要寫 replacedBy'),
    ('取代者也停用', C, retire_pair, 'replacedBy 要指到另一筆仍在使用的編號'),
    ('取代者是自己', C, lambda d: retire(d, 'MD-012', 'MD-012'), 'replacedBy 要指到另一筆仍在使用的編號'),
    ('沒停用卻有取代者', C, lambda d: component(d, 'MD-012').update(replacedBy='MD-011'), 'replacedBy 只在停用'),
    ('deprecated 寫 false', C, lambda d: component(d, 'MD-012').update(deprecated=False), 'deprecated：應為 true，現在是 false'),
    ('細分指到停用的條目', C, lambda d: retire(d, 'UP-002'), 'parent UP-002 已停用'),
    ('特徵掛在停用的零件上', C, lambda d: retire(d, 'OS-001'), 'host OS-001 已停用'),
    # ── 零件目錄：模組
    ('模組少一個', C, lambda d: d['modules'].pop(), 'modules：至少要有 9 項，現在 8 項'),
    ('模組多一個', C, lambda d: d['modules'].append(dict(d['modules'][0])), 'modules：最多 9 項，現在 10 項'),
    ('模組前綴錯', C, lambda d: d['modules'][0].update(prefix='XX'), 'modules.0.prefix：應為 "UP"，現在是 "XX"'),
    ('模組順序錯', C, lambda d: d['modules'].reverse(), 'modules.0.id：應為 "A"，現在是 "I"'),
    ('檔案格式名稱錯', C, lambda d: d.update(format='x'), 'format：應為 "shoemaker.catalog.components"'),
    # ── 材料類別
    ('材料代號格式錯', M, lambda d: material(d, 'pp').update(id='Poly Propylene'), '.id：代號要用小寫英數與連字號'),
    ('材料分組不存在', M, lambda d: material(d, 'pp').update(group='magic'), '分組 magic 不存在'),
    ('材料類別少一個', M, lambda d: d['classes'].remove(material(d, 'pp')), '材料類別應有 53 個，現在 52 個'),
    ('拿掉有零件在用的材料', M, lambda d: d['classes'].remove(material(d, 'mesh')), '材料類別 mesh 不在'),
    ('材料中文名稱重複', M, lambda d: material(d, 'pp').update(zh='聚乙烯'), '材料類別的中文名稱重複：聚乙烯'),
    ('材料代號重複', M, lambda d: material(d, 'pp').update(id='pe'), '材料類別的代號重複：pe'),
    ('章節格式錯', M, lambda d: material(d, 'pp').update(sections=['第十一章']), 'sections.0：章節要寫成 11.1 的形式'),
    ('章節不是清單', M, lambda d: material(d, 'pp').update(sections='11.2'), 'sections：型別應為清單'),
    ('材料分組重複', M, lambda d: d['groups'].append(dict(d['groups'][0])), '材料分組重複：textile'),
    # ── 舊代號對照
    ('舊代號少一個', L, lambda d: d['aliases'].pop(), '舊代號應有 49 個，現在 48 個'),
    ('舊代號重複', L, lambda d: d['aliases'][1].update(legacy='vamp'), '舊代號重複：vamp'),
    ('舊代號對到不存在的編號', L, lambda d: d['aliases'][0].update(code='UP-099'), '對到不存在的編號 UP-099'),
    ('舊代號對到的編號格式錯', L, lambda d: d['aliases'][0].update(code='vamp'), 'aliases.0.code：編號要寫成 UP-001 的形式'),
    ('舊代號對到的編號不是字串', L, lambda d: d['aliases'][0].update(code=1), 'aliases.0.code：型別應為字串或空值（null）'),
    ('沒有對應卻有編號', L, lambda d: d['aliases'][0].update(match='none'), 'match 是 none 時 code 要是 null'),
    ('有對應卻沒有編號', L, lambda d: d['aliases'][0].update(code=None), 'match 是 none 時 code 要是 null'),
    ('相符程度不合法', L, lambda d: d['aliases'][0].update(match='sorta'), 'match：值 "sorta" 不在允許的值裡（exact、close、none）'),
    ('沒有對應卻沒說明', L, lambda d: d['aliases'][5].pop('note'), '沒有對應條目時請用 note 說明'),
    # ── 總表
    ('版本格式錯', G, lambda d: d.update(version='v1'), 'catalog.json version：版本要寫成 1.2.3 的形式'),
    ('狀態不合法', G, lambda d: d.update(status='final'), 'status：值 "final" 不在允許的值裡（draft、released）'),
    ('詞彙少一個值', G, lambda d: d['vocab']['geometry'].pop(1), "geometry 的值 'strip' 不在"),
    ('詞彙有清單以外的值', G, lambda d: d['vocab']['role'][0].update(id='widget'), 'vocab.role.0.id：值 "widget" 不在允許的值裡'),
    ('詞彙重複', G, lambda d: d['vocab']['role'].append(dict(d['vocab']['role'][0])), 'vocab.role 的 part 重複'),
    ('最外層不認得的欄位', G, lambda d: d.update(extra=1), 'catalog.json （檔案開頭）：不認得的欄位 extra'),
]
# fmt: on


def test_builtin_catalog_has_no_problems(builtin_catalog: CatalogFiles) -> None:
    assert check(builtin_catalog) == []


def test_summary_reports_counts(builtin_catalog: CatalogFiles) -> None:
    assert summary(builtin_catalog) == '目錄 0.1.0（draft）：零件 110 筆、材料類別 53 個、舊代號 49 個'


def test_case_titles_are_unique() -> None:
    titles = [title for title, *_ in CASES]
    assert len(titles) == len(set(titles))


@pytest.mark.parametrize(
    ('file_name', 'mutate', 'expected'), [case[1:] for case in CASES], ids=[case[0] for case in CASES]
)
def test_broken_catalog_is_reported(
    broken_catalog: Callable[[str, Mutation], CatalogFiles], file_name: str, mutate: Mutation, expected: str
) -> None:
    problems = check(broken_catalog(file_name, mutate))
    assert any(expected in problem for problem in problems), problems or '沒有報任何問題'


def test_shape_problems_stop_the_rule_checks(broken_catalog: Callable[[str, Mutation], CatalogFiles]) -> None:
    """形狀不對時只報形狀的問題；後面的規則假設形狀是對的，硬跑只會冒出一堆連帶的訊息。"""
    problems = check(broken_catalog(C, lambda d: component(d, 'UP-002').pop('role')))
    assert problems == ['components.json components.1：缺欄位 role']


def test_problems_come_in_reading_order(broken_catalog: Callable[[str, Mutation], CatalogFiles]) -> None:
    def mutate(data: Data) -> None:
        data['components'][10]['en'] = ''
        data['components'][2]['en'] = ''

    problems = check(broken_catalog(C, mutate))
    assert problems == [
        'components.json components.2.en：不能是空白',
        'components.json components.10.en：不能是空白',
    ]
