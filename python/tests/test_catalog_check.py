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


def category(data: Data, category_id: str) -> Data:
    found: Data = next(c for c in data['categories'] if c['id'] == category_id)
    return found


def term(data: Data, category_id: str, field: str, name: str) -> Data:
    """某種鞋款的一個零件用語（field 是 components）或材料用語（field 是 materials）。"""
    found: Data = next(t for t in category(data, category_id)[field] if t['term'] == name)
    return found


def shoe_test(data: Data, test_id: str) -> Data:
    found: Data = next(t for t in data['tests'] if t['id'] == test_id)
    return found


def drop(data: Data, table: str, entry_id: str) -> None:
    """從 library.json 的一張分類表拿掉一個值。"""
    data[table].remove(next(entry for entry in data[table] if entry['id'] == entry_id))


def retire(data: Data, code: str, replaced_by: str | None = None) -> None:
    component(data, code).update(deprecated=True, replacedBy=replaced_by)


def retire_pair(data: Data) -> None:
    retire(data, 'MD-012', 'MD-011')
    retire(data, 'MD-011')


C, M, L, G = 'components.json', 'material-classes.json', 'legacy-aliases.json', 'catalog.json'
K, B = 'categories.json', 'library.json'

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
    # ── 鞋款分類：三張小表
    ('類型重複', K, lambda d: d['kinds'].append(dict(d['kinds'][0])), 'kinds 的 application 重複'),
    ('類型有清單以外的值', K, lambda d: d['kinds'][0].update(id='sport'), 'kinds.0.id：值 "sport" 不在允許的值裡'),
    ('類型少一個值', K, lambda d: d['kinds'].pop(), "類型 'fashion' 不在 kinds 裡"),
    ('面向重複', K, lambda d: d['dimensions'].append(dict(d['dimensions'][0])), 'dimensions 的 cushioning 重複'),
    ('面向少一個值', K, lambda d: d['dimensions'].pop(), '面向 protection 不在 dimensions 裡'),
    ('程度少一個值', K, lambda d: d['levels'].pop(0), "程度 'primary' 不在 levels 裡"),
    # ── 鞋款分類：分組與鞋款
    ('分組代號重複', K, lambda d: d['groups'][1].update(id='everyday'), '鞋款分組的代號重複：everyday'),
    ('分組的章重複', K, lambda d: d['groups'][1].update(chapter='3'), '鞋款分組的章重複：3'),
    ('分組的章不是數字', K, lambda d: d['groups'][0].update(chapter='三'), 'groups.0.chapter：章要寫成數字'),
    ('刪掉一種鞋款', K, lambda d: d['categories'].remove(category(d, 'recovery')), '鞋款分組 running：應有 4 筆，現在 3 筆'),
    ('多一個沒有鞋款的分組', K, lambda d: d['groups'].append({'id': 'space', 'zh': '太空鞋', 'chapter': '99'}), '鞋款分組 space：不在預期的清單裡'),
    ('鞋款代號重複', K, lambda d: category(d, 'racing').update(id='road-running'), '鞋款的代號重複：road-running'),
    ('鞋款代號格式錯', K, lambda d: category(d, 'racing').update(id='Racing Shoes'), '.id：代號要用小寫英數與連字號'),
    ('鞋款中文名稱重複', K, lambda d: category(d, 'racing').update(zh='公路慢跑鞋'), '鞋款的中文名稱重複：公路慢跑鞋'),
    ('鞋款英文名稱重複', K, lambda d: category(d, 'racing').update(en='Road Running'), '鞋款的英文名稱重複：Road Running'),
    ('鞋款章節重複', K, lambda d: category(d, 'racing').update(section='4.1'), '鞋款的章節重複：4.1'),
    ('鞋款章節格式錯', K, lambda d: category(d, 'racing').update(section='第四章'), '.section：章節要寫成 11.1 的形式'),
    ('鞋款順序亂掉', K, lambda d: d['categories'].reverse(), '鞋款請依章節順序排列'),
    ('鞋款的分組不存在', K, lambda d: category(d, 'racing').update(group='speed'), '分組 speed 不存在'),
    ('鞋款的章節不在分組那一章', K, lambda d: category(d, 'racing').update(group='court'), '章節 4.2 不在分組 court 的第 6 章'),
    ('鞋款的類型不合法', K, lambda d: category(d, 'racing').update(kind='sport'), '.kind：值 "sport" 不在允許的值裡（application、fashion）'),
    ('鞋款缺注意事項', K, lambda d: category(d, 'racing').pop('cautions'), '缺欄位 cautions'),
    ('鞋款的需求空白', K, lambda d: category(d, 'racing').update(needs=' '), '.needs：不能是空白'),
    ('鞋款 safety 寫 false', K, lambda d: category(d, 'safety').update(safety=False), 'safety：應為 true，現在是 false'),
    # ── 鞋款分類：零件用語
    ('零件用語不在原文裡', K, lambda d: term(d, 'road-running', 'components', 'Heel Counter').update(term='Heel Cup'), '零件用語「Heel Cup」不在 componentsText 裡'),
    ('零件用語重複', K, lambda d: category(d, 'road-running')['components'].append(dict(term(d, 'road-running', 'components', 'Heel Counter'))), '零件用語重複 Heel Counter'),
    ('零件用語對到不存在的編號', K, lambda d: term(d, 'road-running', 'components', 'Heel Counter').update(codes=['UR-099']), '對到不存在的編號 UR-099'),
    ('零件用語對到的編號格式錯', K, lambda d: term(d, 'road-running', 'components', 'Heel Counter').update(codes=['heel']), 'codes.0：編號要寫成 UP-001 的形式'),
    ('零件用語的編號重複', K, lambda d: term(d, 'road-running', 'components', 'Heel Counter').update(codes=['UR-003', 'UR-003']), '的編號重複 UR-003'),
    ('相符卻沒有編號', K, lambda d: term(d, 'road-running', 'components', 'Heel Counter').update(codes=[]), 'match 是 none 或 descriptive 時不寫編號'),
    ('找不到卻有編號', K, lambda d: term(d, 'trail-running', 'components', 'Rock Plate').update(codes=['MD-011']), 'match 是 none 或 descriptive 時不寫編號'),
    ('找不到卻沒說明', K, lambda d: term(d, 'trail-running', 'components', 'Rock Plate').pop('note'), '找不到對應時請用 note 說明它是什麼'),
    ('相符程度不在清單裡', K, lambda d: term(d, 'road-running', 'components', 'Heel Counter').update(match='maybe'), 'match：值 "maybe" 不在允許的值裡（exact、close、none、descriptive）'),
    ('沒有原文卻有零件用語', K, lambda d: category(d, 'road-running').pop('componentsText'), '有零件用語卻沒有 componentsText'),
    # ── 鞋款分類：材料用語
    ('材料用語不在原文裡', K, lambda d: term(d, 'road-running', 'materials', 'EVA').update(term='ETPU'), '材料用語「ETPU」不在 materialsText 裡'),
    ('材料用語重複', K, lambda d: category(d, 'road-running')['materials'].append(dict(term(d, 'road-running', 'materials', 'EVA'))), '材料用語重複 EVA'),
    ('材料用語對到不存在的類別', K, lambda d: term(d, 'road-running', 'materials', 'EVA').update(classes=['unobtainium']), '對到的材料類別 unobtainium 不在'),
    ('材料用語的類別重複', K, lambda d: term(d, 'road-running', 'materials', 'EVA').update(classes=['eva-foam', 'eva-foam']), '的材料類別重複 eva-foam'),
    ('拿掉有鞋款在用的材料類別', M, lambda d: d['classes'].remove(material(d, 'peba-foam')), '對到的材料類別 peba-foam 不在'),
    ('鞋款用到的零件停用了', C, lambda d: retire(d, 'MD-010'), '對到已停用的編號 MD-010'),
    # ── 鞋款分類：差異矩陣
    ('矩陣少一列', K, lambda d: d['profiles'].pop(), '差異矩陣應有 23 列，現在 22 列'),
    ('矩陣的列重複', K, lambda d: d['profiles'][1].update(label='休閒鞋'), '差異矩陣的列重複：休閒鞋'),
    ('矩陣的鞋款不存在', K, lambda d: d['profiles'][0].update(categories=['flying']), '差異矩陣「休閒鞋」：鞋款 flying 不存在'),
    ('鞋款出現在兩列', K, lambda d: d['profiles'][1].update(categories=['casual']), '鞋款 casual 出現在不只一列'),
    ('矩陣的列沒有鞋款', K, lambda d: d['profiles'][0].update(categories=[]), 'categories：至少要有 1 項，現在 0 項'),
    ('矩陣少一個面向', K, lambda d: d['profiles'][0]['levels'].pop('weather'), 'profiles.0.levels：缺欄位 weather'),
    ('矩陣多一個面向', K, lambda d: d['profiles'][0]['levels'].update(style='primary'), 'profiles.0.levels：不認得的欄位 style'),
    ('矩陣的程度不合法', K, lambda d: d['profiles'][0]['levels'].update(weather='high'), 'levels.weather：值 "high" 不在允許的值裡'),
    # ── 鞋款分類：材料速查
    ('材料速查少一列', K, lambda d: d['materialNotes'].pop(), '材料速查應有 14 列，現在 13 列'),
    ('材料速查重複', K, lambda d: d['materialNotes'][1].update(term='EVA'), '材料速查的材料重複：EVA'),
    ('材料速查的類別不存在', K, lambda d: d['materialNotes'][0].update(classes=['unobtainium']), '材料速查「EVA」：材料類別 unobtainium 不在'),
    ('材料速查的類別重複', K, lambda d: d['materialNotes'][0].update(classes=['eva-foam', 'eva-foam']), '材料速查「EVA」：材料類別重複 eva-foam'),
    # ── 鞋款分類：測試項目
    ('測試項目少一個', K, lambda d: d['tests'].pop(), '測試項目應有 14 個，現在 13 個'),
    ('測試項目代號重複', K, lambda d: d['tests'][1].update(id='outsole-abrasion'), '測試項目的代號重複：outsole-abrasion'),
    ('測試項目名稱重複', K, lambda d: d['tests'][1].update(zh='大底耐磨'), '測試項目的名稱重複：大底耐磨'),
    ('點名卻沒有列任何對象', K, lambda d: shoe_test(d, 'cold-flex').update(groups=[]), 'scope 是 listed 時至少要列一個分組或鞋款'),
    ('全部適用卻又列了分組', K, lambda d: shoe_test(d, 'outsole-abrasion').update(groups=['work']), 'scope 是 all 時不列分組與鞋款'),
    ('依條件判斷卻又列了鞋款', K, lambda d: shoe_test(d, 'bond-peel').update(categories=['casual']), 'scope 是 conditional 時不列分組與鞋款'),
    ('測試的分組不存在', K, lambda d: shoe_test(d, 'cold-flex').update(groups=['arctic']), '分組 arctic 不存在'),
    ('測試的鞋款不存在', K, lambda d: shoe_test(d, 'electrical-resistance').update(categories=['flying']), '鞋款 flying 不存在'),
    ('測試的分組重複', K, lambda d: shoe_test(d, 'cold-flex').update(groups=['outdoor', 'outdoor']), '分組重複 outdoor'),
    ('測試的鞋款重複', K, lambda d: shoe_test(d, 'electrical-resistance').update(categories=['esd', 'esd']), '鞋款重複 esd'),
    ('鞋款已經在列出的分組裡', K, lambda d: shoe_test(d, 'cold-flex').update(categories=['snow-boot']), '鞋款 snow-boot 已經包含在分組 outdoor 裡'),
    ('測試範圍不合法', K, lambda d: shoe_test(d, 'cold-flex').update(scope='some'), 'scope：值 "some" 不在允許的值裡（all、listed、conditional）'),
    # ── 鞋款分類：檢查清單
    ('檢查清單少一項', K, lambda d: d['checklist'][0]['items'].pop(), '檢查清單 definition：應有 4 筆，現在 3 筆'),
    ('檢查清單少一組', K, lambda d: d['checklist'].pop(), '檢查清單 testing：應有 5 筆，現在 0 筆'),
    ('檢查清單多一組', K, lambda d: d['checklist'].append({'id': 'launch', 'zh': '上市', 'items': [{'id': 'price', 'zh': '定價'}]}), '檢查清單 launch：不在預期的清單裡'),
    ('檢查清單分組重複', K, lambda d: d['checklist'][1].update(id='definition'), '檢查清單的分組重複：definition'),
    ('檢查清單項目代號重複', K, lambda d: d['checklist'][1]['items'][0].update(id='scenario-user'), '檢查清單的項目代號重複：scenario-user'),
    ('檢查清單的分組沒有項目', K, lambda d: d['checklist'][0].update(items=[]), 'items：至少要有 1 項，現在 0 項'),
    # ── 鞋款分類：產品群
    ('產品群少一個', K, lambda d: d['productGroups'].pop(5), '產品群應有 12 個，現在 11 個'),
    ('產品群代號重複', K, lambda d: d['productGroups'][1].update(id='lifestyle'), '產品群的代號重複：lifestyle'),
    ('產品群成員不在原文裡', K, lambda d: d['productGroups'][0]['members'][0].update(term='涼鞋'), '成員「涼鞋」不在 membersText 裡'),
    ('產品群成員重複', K, lambda d: d['productGroups'][0]['members'].append(dict(d['productGroups'][0]['members'][0])), '產品群 lifestyle：成員重複 休閒鞋'),
    ('產品群成員對到不存在的鞋款', K, lambda d: d['productGroups'][0]['members'][0].update(categories=['flying']), '對到不存在的鞋款 flying'),
    ('鞋款同時在兩個產品群', K, lambda d: d['productGroups'][1]['members'][0].update(categories=['casual']), '鞋款 casual 同時在產品群 lifestyle 與 walking 裡'),
    # ── 舊版的七個類別
    ('舊類別少一個', L, lambda d: d['categories'].pop(), '舊類別應有 7 個，現在 6 個'),
    ('舊類別重複', L, lambda d: d['categories'][1].update(legacy='run'), '舊類別重複：run'),
    ('舊類別對到不存在的鞋款', L, lambda d: d['categories'][0].update(category='jogging'), '舊類別 run：對到不存在的鞋款 jogging'),
    ('舊類別沒有對應卻有代號', L, lambda d: d['categories'][0].update(match='none'), 'match 是 none 時 category 要是 null'),
    ('舊類別有對應卻沒有代號', L, lambda d: d['categories'][0].update(category=None), 'match 是 none 時 category 要是 null'),
    ('舊類別沒有對應卻沒說明', L, lambda d: d['categories'][6].pop('note'), '沒有對應的鞋款時請用 note 說明'),
    ('刪掉有舊類別對到的鞋款', K, lambda d: d['categories'].remove(category(d, 'casual')), '舊類別 retro：對到不存在的鞋款 casual'),
    # ── 部位、庫別、結構系統：三張分類表
    ('部位少一個', B, lambda d: drop(d, 'zones', 'collar'), 'library.json：zones 應有 8 個，現在 7 個'),
    ('庫別少一個', B, lambda d: drop(d, 'shelves', 'colorway'), 'library.json：shelves 應有 12 個，現在 11 個'),
    ('結構系統少一個', B, lambda d: drop(d, 'systems', 'joining'), 'library.json：systems 應有 9 個，現在 8 個'),
    ('部位重複', B, lambda d: d['zones'][1].update(id='toe'), 'library.json：zones 的 toe 重複'),
    ('庫別重複', B, lambda d: d['shelves'][1].update(id='last'), 'library.json：shelves 的 last 重複'),
    ('結構系統重複', B, lambda d: d['systems'][1].update(id='upper'), 'library.json：systems 的 upper 重複'),
    ('部位不在清單裡', B, lambda d: d['zones'][0].update(id='ankle'), 'zones.0.id：值 "ankle" 不在允許的值裡'),
    ('庫別的中文名稱重複', B, lambda d: d['shelves'][1].update(zh='鞋楦庫'), 'library.json：shelves 的中文名稱重複：鞋楦庫'),
    ('結構系統的英文名稱重複', B, lambda d: d['systems'][1].update(en='Upper system'), 'library.json：systems 的英文名稱重複：Upper system'),
    ('分類表的範圍說明空白', B, lambda d: d['systems'][0].update(scope=' '), 'systems.0.scope：不能是空白'),
    ('分類表多一個欄位', B, lambda d: d['zones'][0].update(color='red'), 'zones.0：不認得的欄位 color'),
    # ── 部位、庫別、結構系統：零件上的三個欄位
    ('零件沒寫部位', C, lambda d: component(d, 'UP-002').pop('zone'), 'components.1：缺欄位 zone'),
    ('零件沒寫庫別', C, lambda d: component(d, 'UP-002').pop('shelf'), 'components.1：缺欄位 shelf'),
    ('零件沒寫結構系統', C, lambda d: component(d, 'UP-002').pop('system'), 'components.1：缺欄位 system'),
    ('零件的部位不在清單裡', C, lambda d: component(d, 'UP-001').update(zone='ankle'), 'zone：值 "ankle" 不在允許的值裡'),
    ('零件的庫別不在清單裡', C, lambda d: component(d, 'UP-001').update(shelf='garage'), 'shelf：值 "garage" 不在允許的值裡'),
    ('零件的結構系統不在清單裡', C, lambda d: component(d, 'UP-001').update(system='lighting'), 'system：值 "lighting" 不在允許的值裡'),
    ('零件用到的部位被拿掉', B, lambda d: drop(d, 'zones', 'collar'), "TC-006 鞋口／鞋領：zone 的值 'collar' 不在 library.json 的 zones 裡"),
    ('零件用到的庫別被拿掉', B, lambda d: drop(d, 'shelves', 'plate'), "MD-009 中足抗扭片：shelf 的值 'plate' 不在 library.json 的 shelves 裡"),
    ('零件用到的結構系統被拿掉', B, lambda d: drop(d, 'systems', 'joining'), "AS-001 鞋底黏著劑：system 的值 'joining' 不在 library.json 的 systems 裡"),
    ('分類的疑問空白', C, lambda d: component(d, 'UP-002').update(libraryReview=''), 'components.1.libraryReview：不能是空白'),
    # ── 部位、庫別、結構系統：彼此要說得通
    ('鞋內底模組的零件放錯庫', C, lambda d: component(d, 'IN-001').update(shelf='midsole'), 'IN-001 可拆式鞋墊：鞋內底模組（E）的零件，shelf 應為 insole，現在是 midsole'),
    ('中底模組的零件放錯庫', C, lambda d: component(d, 'MD-001').update(shelf='outsole'), 'MD-001 中底主體：中底模組（F）的零件，shelf 應為 midsole 或 plate，現在是 outsole'),
    ('大底模組的零件放錯庫', C, lambda d: component(d, 'OS-012').update(shelf='plate'), 'OS-012 防穿刺層：大底模組（G）的零件，shelf 應為 outsole，現在是 plate'),
    ('接合與製程模組的零件放錯庫', C, lambda d: component(d, 'AS-010').update(shelf='hard-part'), 'AS-010 鞋面定型襯：接合與製程模組（H）的零件，shelf 應為 technique，現在是 hard-part'),
    ('鞋頭系統的零件不在鞋頭', C, lambda d: component(d, 'UR-001').update(zone='forefoot'), 'UR-001 鞋頭硬襯：system 是 toe 時，zone 應為 toe，現在是 forefoot'),
    ('後跟系統的零件不在後跟', C, lambda d: component(d, 'UR-003').update(zone='any'), 'UR-003 後跟硬襯：system 是 heel 時，zone 應為 heel，現在是 any'),
    ('零件放進鞋楦庫', C, lambda d: component(d, 'UP-001').update(shelf='last'), 'UP-001 鞋面前片：last 庫收的不是零件'),
    ('零件放進範本庫', C, lambda d: component(d, 'UP-015').update(shelf='template'), 'UP-015 一體式編織鞋面：template 庫收的不是零件'),
    ('零件放進材料庫', C, lambda d: component(d, 'UP-014').update(shelf='material'), 'UP-014 鞋面透氣網布：material 庫收的不是零件'),
    ('零件放進配色庫', C, lambda d: component(d, 'UP-013').update(shelf='colorway'), 'UP-013 鞋身裝飾片：colorway 庫收的不是零件'),
]
# fmt: on


def test_builtin_catalog_has_no_problems(builtin_catalog: CatalogFiles) -> None:
    assert check(builtin_catalog) == []


def test_summary_reports_counts(builtin_catalog: CatalogFiles) -> None:
    assert (
        summary(builtin_catalog)
        == '目錄 0.3.0（draft）：零件 110 筆、材料類別 53 個、舊代號 49 個、鞋款 36 種'
    )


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
