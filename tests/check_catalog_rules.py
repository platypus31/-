#!/usr/bin/env python3
"""目錄檢查的自我測試：把目錄資料逐一弄壞，確認 tools/check_catalog.py 每一條規則都會報錯。

用法：python3 tests/check_catalog_rules.py
每個案例複製一份 data/catalog/ 到暫存資料夾、改壞一個地方、跑檢查，
再確認問題清單裡有預期的那一句。沒改過的目錄則必須完全沒有問題。
"""

import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))

import check_catalog  # noqa: E402  （要先把 tools/ 加進搜尋路徑）

SOURCE = os.path.join(ROOT, 'data', 'catalog')


def component(data, code):
    return next(c for c in data['components'] if c['code'] == code)


def material(data, class_id):
    return next(m for m in data['classes'] if m['id'] == class_id)


def retire(data, code, replaced_by=None):
    component(data, code).update(deprecated=True, replacedBy=replaced_by)


def retire_pair(data):
    retire(data, 'MD-012', 'MD-011')
    retire(data, 'MD-011')


# （說明, 檔案, 怎麼弄壞, 問題清單裡應該出現的字）
CASES = [
    # ── 零件目錄：編號
    ('刪掉一筆零件', 'components.json', lambda d: d['components'].pop(5), 'UP：編號要從 001 連號'),
    ('筆數不對', 'components.json', lambda d: d['components'].pop(15), 'UP：應有 16 筆，現在 15 筆'),
    ('編號重複', 'components.json', lambda d: component(d, 'UP-002').update(code='UP-001'), '編號重複'),
    ('編號格式錯', 'components.json', lambda d: component(d, 'UP-002').update(code='UP-2'), '編號要寫成 UP-001 的形式'),
    ('順序亂掉', 'components.json', lambda d: d['components'].reverse(), '請依模組順序、再依編號排列'),
    # ── 零件目錄：欄位
    ('缺欄位', 'components.json', lambda d: component(d, 'UP-002').pop('function'), '缺欄位 function'),
    ('不認得的欄位', 'components.json', lambda d: component(d, 'UP-002').update(colour='red'), '不認得的欄位 colour'),
    ('英文名稱空白', 'components.json', lambda d: component(d, 'UP-002').update(en=' '), 'en 是空的'),
    ('中文名稱重複', 'components.json', lambda d: component(d, 'UP-002').update(zh='鞋面前片'), '中文名稱重複：鞋面前片'),
    ('英文名稱重複', 'components.json', lambda d: component(d, 'UP-002').update(en='Vamp'), '英文名稱重複：Vamp'),
    ('safety 寫 false', 'components.json', lambda d: component(d, 'UP-001').update(safety=False), 'safety 只在需要時寫 true'),
    ('review 空白', 'components.json', lambda d: component(d, 'UP-001').update(review=''), 'review 是空的'),
    # ── 零件目錄：三個分類
    ('角色不在詞彙裡', 'components.json', lambda d: component(d, 'UP-001').update(role='thing'), "role 的值 'thing' 不在"),
    ('零件沒有外形', 'components.json', lambda d: component(d, 'UP-001').update(geometry='none'), '零件一定有外形'),
    ('零件沒有位置', 'components.json', lambda d: component(d, 'UP-001').update(visibility='none'), '零件一定有位置'),
    ('耗材有外形', 'components.json', lambda d: component(d, 'AS-001').update(geometry='panel'), '只有零件有自己的外形'),
    ('耗材有位置', 'components.json', lambda d: component(d, 'AS-001').update(visibility='exposed'), '耗材與邊的加量沒有位置'),
    ('耗材掛在零件上', 'components.json', lambda d: component(d, 'AS-001').update(host=['OS-001']), '耗材與邊的加量不用 host'),
    # ── 零件目錄：掛在哪個零件上
    ('特徵沒有 host', 'components.json', lambda d: component(d, 'OS-006').pop('host'), '特徵與表面處理要用 host'),
    ('host 不存在', 'components.json', lambda d: component(d, 'OS-006').update(host=['OS-099']), 'host 指到不存在的編號 OS-099'),
    ('host 不是零件', 'components.json', lambda d: component(d, 'OS-006').update(host=['OS-005']), 'host OS-005 不是零件'),
    ('host 重複', 'components.json', lambda d: component(d, 'OS-006').update(host=['OS-001', 'OS-001']), 'host 重複 OS-001'),
    ('零件有 host', 'components.json', lambda d: component(d, 'UP-001').update(host=['UP-002']), '零件不掛在別的零件下'),
    # ── 零件目錄：細分關係
    ('parent 不存在', 'components.json', lambda d: component(d, 'UP-003').update(parent='UP-099'), 'parent 指到不存在的編號 UP-099'),
    ('parent 角色不同', 'components.json', lambda d: component(d, 'UP-003').update(parent='AS-001'), 'parent AS-001 的角色不同'),
    ('parent 繞圈', 'components.json', lambda d: component(d, 'UP-002').update(parent='UP-003'), 'parent 繞成一圈'),
    ('parent 指到自己', 'components.json', lambda d: component(d, 'UP-002').update(parent='UP-002'), 'parent 繞成一圈'),
    # ── 零件目錄：常用材料
    ('材料類別不存在', 'components.json', lambda d: component(d, 'UP-001')['commonMaterials'].append('unobtainium'), '材料類別 unobtainium 不在'),
    ('材料類別重複', 'components.json', lambda d: component(d, 'UP-001')['commonMaterials'].append('mesh'), '材料類別重複 mesh'),
    ('零件沒有材料', 'components.json', lambda d: component(d, 'UP-001').update(commonMaterials=[]), '零件至少要對到一個材料類別'),
    ('材料不是清單', 'components.json', lambda d: component(d, 'AS-001').update(commonMaterials='pu'), 'commonMaterials 要是清單'),
    # ── 零件目錄：別名
    ('別名少一個', 'components.json', lambda d: component(d, 'TC-009').pop('aliases'), '別名應有 4 個，現在 3 個'),
    ('別名和別筆同名', 'components.json', lambda d: component(d, 'TC-009')['aliases'][0].update(zh='鞋帶'), '別名 鞋帶 和 AC-001 的名稱相同'),
    ('別名同模組', 'components.json', lambda d: component(d, 'TC-009')['aliases'][0].update(module='C'), '不會和自己同模組'),
    ('別名模組不存在', 'components.json', lambda d: component(d, 'TC-009')['aliases'][0].update(module='Z'), '別名的 module 要是 A 到 I'),
    # ── 零件目錄：停用
    ('停用沒寫取代者', 'components.json', lambda d: component(d, 'MD-012').update(deprecated=True), '停用的條目要寫 replacedBy'),
    ('取代者也停用', 'components.json', retire_pair, 'replacedBy 要指到另一筆仍在使用的編號'),
    ('沒停用卻有取代者', 'components.json', lambda d: component(d, 'MD-012').update(replacedBy='MD-011'), 'deprecated 只在停用時寫 true'),
    ('細分指到停用的條目', 'components.json', lambda d: retire(d, 'UP-002'), 'parent UP-002 已停用'),
    ('特徵掛在停用的零件上', 'components.json', lambda d: retire(d, 'OS-001'), 'host OS-001 已停用'),
    # ── 零件目錄：模組
    ('模組少一個', 'components.json', lambda d: d['modules'].pop(), 'modules 應該依序是 A 到 I 九個模組'),
    ('模組前綴錯', 'components.json', lambda d: d['modules'][0].update(prefix='XX'), '模組 A：前綴應為 UP'),
    ('檔案格式名稱錯', 'components.json', lambda d: d.update(format='x'), 'format 應為 shoemaker.catalog.components'),
    # ── 材料類別
    ('材料代號格式錯', 'material-classes.json', lambda d: material(d, 'pp').update(id='Poly Propylene'), '代號（id）要用小寫英數與連字號'),
    ('材料分組不存在', 'material-classes.json', lambda d: material(d, 'pp').update(group='magic'), '分組 magic 不存在'),
    ('材料類別少一個', 'material-classes.json', lambda d: d['classes'].remove(material(d, 'pp')), '材料類別應有 53 個，現在 52 個'),
    ('拿掉有零件在用的材料', 'material-classes.json', lambda d: d['classes'].remove(material(d, 'mesh')), '材料類別 mesh 不在'),
    ('材料中文名稱重複', 'material-classes.json', lambda d: material(d, 'pp').update(zh='聚乙烯'), '材料類別的中文名稱重複：聚乙烯'),
    ('材料代號重複', 'material-classes.json', lambda d: material(d, 'pp').update(id='pe'), '材料類別的代號重複：pe'),
    ('章節格式錯', 'material-classes.json', lambda d: material(d, 'pp').update(sections=['第十一章']), 'sections 要是字典章節的清單'),
    ('材料分組重複', 'material-classes.json', lambda d: d['groups'].append(dict(d['groups'][0])), '材料分組重複：textile'),
    # ── 舊代號對照
    ('舊代號少一個', 'legacy-aliases.json', lambda d: d['aliases'].pop(), '舊代號應有 49 個，現在 48 個'),
    ('舊代號重複', 'legacy-aliases.json', lambda d: d['aliases'][1].update(legacy='vamp'), '舊代號重複：vamp'),
    ('舊代號對到不存在的編號', 'legacy-aliases.json', lambda d: d['aliases'][0].update(code='UP-099'), '對到不存在的編號 UP-099'),
    ('沒有對應卻有編號', 'legacy-aliases.json', lambda d: d['aliases'][0].update(match='none'), 'match 是 none 時 code 要是 null'),
    ('相符程度不合法', 'legacy-aliases.json', lambda d: d['aliases'][0].update(match='sorta'), 'match 只能是 exact、close 或 none'),
    ('沒有對應卻沒說明', 'legacy-aliases.json', lambda d: d['aliases'][5].pop('note'), '沒有對應條目時請用 note 說明'),
    # ── 總表
    ('版本格式錯', 'catalog.json', lambda d: d.update(version='v1'), 'version 要寫成 1.2.3 的形式'),
    ('狀態不合法', 'catalog.json', lambda d: d.update(status='final'), 'status 只能是 draft 或 released'),
    ('詞彙少一個值', 'catalog.json', lambda d: d['vocab']['geometry'].pop(1), "geometry 的值 'strip' 不在"),
    ('詞彙重複', 'catalog.json', lambda d: d['vocab']['role'].append(dict(d['vocab']['role'][0])), 'vocab.role 的 part 重複'),
]


def problems_after(file_name, mutate):
    folder = tempfile.mkdtemp(prefix='catalog-')
    try:
        for name in os.listdir(SOURCE):
            shutil.copy(os.path.join(SOURCE, name), folder)
        path = os.path.join(folder, file_name)
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
        mutate(data)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False)
        return check_catalog.check(folder)[1]
    finally:
        shutil.rmtree(folder)


def main():
    failures = []
    baseline = check_catalog.check(SOURCE)[1]
    if baseline:
        failures.append(f'沒改過的目錄不應該有問題，卻有 {len(baseline)} 個：{baseline[0]}')
    for title, file_name, mutate, expected in CASES:
        problems = problems_after(file_name, mutate)
        if not any(expected in p for p in problems):
            got = problems[0] if problems else '沒有報任何問題'
            failures.append(f'{title}：應該出現「{expected}」，實際是「{got}」')
    print(f'目錄檢查的自我測試：{len(CASES)} 個案例，沒通過 {len(failures)} 個')
    for failure in failures:
        print('  -', failure)
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
