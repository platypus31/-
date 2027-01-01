#!/usr/bin/env python3
"""目錄檢查：data/catalog/ 的零件目錄、材料類別與舊代號對照是否完整、彼此對得上。

用法：python3 tools/check_catalog.py [目錄資料夾]
不給資料夾就檢查 data/catalog/。有問題會逐條列出並以 1 結束。欄位與規則的說明見 docs/spec/catalog.md。
"""

import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATALOG = os.path.join(ROOT, 'data', 'catalog')

# 九個模組與編號前綴（字典 13.1）。
MODULES = {'A': 'UP', 'B': 'UR', 'C': 'TC', 'D': 'LN', 'E': 'IN', 'F': 'MD', 'G': 'OS', 'H': 'AS', 'I': 'AC'}

# 以下數字是刻意寫死的：目錄有增減時要一起改，才看得出變動是有意的。
# 字典九張零件表共 114 列，其中四組重複各併成一筆，所以是 110 筆加 4 個別名。
EXPECTED_COMPONENTS = {'UP': 16, 'UR': 10, 'TC': 10, 'LN': 9, 'IN': 12, 'MD': 16, 'OS': 12, 'AS': 11, 'AC': 14}
EXPECTED_ALIASES = 4
EXPECTED_MATERIAL_CLASSES = 53
EXPECTED_LEGACY_ALIASES = 49

COMPONENT_REQUIRED = (
    'code', 'zh', 'en', 'function', 'role', 'geometry', 'visibility', 'commonMaterials', 'commonMaterialsText',
)
COMPONENT_OPTIONAL = ('parent', 'host', 'aliases', 'safety', 'review', 'deprecated', 'replacedBy')
ALIAS_KEYS = ('zh', 'en', 'module', 'function', 'commonMaterialsText')
MODULE_KEYS = ('id', 'prefix', 'zh', 'short', 'en', 'scope')
GROUP_REQUIRED = ('id', 'zh', 'en')
CLASS_REQUIRED = ('id', 'group', 'zh', 'en', 'sections', 'uses')
CLASS_OPTIONAL = ('abbr', 'notes')
LEGACY_REQUIRED = ('legacy', 'zh', 'en', 'code', 'match')
LEGACY_MATCH = ('exact', 'close', 'none')

CODE = re.compile(r'^(UP|UR|TC|LN|IN|MD|OS|AS|AC)-(\d{3})$')
KEBAB = re.compile(r'^[a-z][a-z0-9]*(-[a-z0-9]+)*$')
SEMVER = re.compile(r'^\d+\.\d+\.\d+$')
SECTION = re.compile(r'^\d+\.\d+$')


def load(folder, name):
    with open(os.path.join(folder, name), encoding='utf-8') as f:
        return json.load(f)


def text(value):
    """非空白的字串。"""
    return isinstance(value, str) and value.strip() != ''


def check_keys(problems, where, obj, required, optional=()):
    for key in required:
        if key not in obj:
            problems.append(f'{where}：缺欄位 {key}')
    for key in obj:
        if key not in required and key not in optional:
            problems.append(f'{where}：不認得的欄位 {key}')


def duplicates(values):
    seen, twice = set(), []
    for v in values:
        if v in seen and v not in twice:
            twice.append(v)
        seen.add(v)
    return twice


def check_manifest(problems, manifest):
    if manifest.get('format') != 'shoemaker.catalog':
        problems.append('catalog.json：format 應為 shoemaker.catalog')
    if not SEMVER.match(str(manifest.get('version', ''))):
        problems.append('catalog.json：version 要寫成 1.2.3 的形式')
    if manifest.get('status') not in ('draft', 'released'):
        problems.append('catalog.json：status 只能是 draft 或 released')
    vocab = manifest.get('vocab', {})
    for field in ('role', 'geometry', 'visibility'):
        entries = vocab.get(field)
        if not isinstance(entries, list) or not entries:
            problems.append(f'catalog.json：vocab.{field} 不能是空的')
            continue
        for entry in entries:
            check_keys(problems, f'catalog.json vocab.{field}', entry, ('id', 'zh', 'desc'))
        for dup in duplicates([e.get('id') for e in entries]):
            problems.append(f'catalog.json：vocab.{field} 的 {dup} 重複')
    return {field: [e.get('id') for e in vocab.get(field, [])] for field in ('role', 'geometry', 'visibility')}


def check_modules(problems, modules):
    if [m.get('id') for m in modules] != list(MODULES):
        problems.append('components.json：modules 應該依序是 A 到 I 九個模組')
    for m in modules:
        where = f"模組 {m.get('id')}"
        check_keys(problems, where, m, MODULE_KEYS)
        if MODULES.get(m.get('id')) != m.get('prefix'):
            problems.append(f"{where}：前綴應為 {MODULES.get(m.get('id'))}")
        for key in ('zh', 'short', 'en', 'scope'):
            if key in m and not text(m[key]):
                problems.append(f'{where}：{key} 是空的')


def check_components(problems, components, vocab, material_ids):
    by_code = {}
    for c in components:
        code = c.get('code')
        where = f"{code} {c.get('zh', '')}".strip()
        check_keys(problems, where, c, COMPONENT_REQUIRED, COMPONENT_OPTIONAL)
        if not isinstance(code, str) or not CODE.match(code):
            problems.append(f'{where}：編號要寫成 UP-001 的形式')
            continue
        if code in by_code:
            problems.append(f'{where}：編號重複')
        by_code[code] = c
        for key in ('zh', 'en', 'function', 'commonMaterialsText'):
            if key in c and not text(c[key]):
                problems.append(f'{where}：{key} 是空的')
        for field in ('role', 'geometry', 'visibility'):
            if c.get(field) not in vocab[field]:
                problems.append(f'{where}：{field} 的值 {c.get(field)!r} 不在 catalog.json 的 vocab 裡')
        if 'safety' in c and c['safety'] is not True:
            problems.append(f'{where}：safety 只在需要時寫 true，不需要就不要寫')
        if 'review' in c and not text(c['review']):
            problems.append(f'{where}：review 是空的')

    # 編號：每個前綴從 001 連號，不跳號（停用的條目留在檔裡，所以不會有缺口），筆數是確切數字。
    for prefix, expected in EXPECTED_COMPONENTS.items():
        numbers = sorted(int(CODE.match(code).group(2)) for code in by_code if code.startswith(prefix))
        if numbers != list(range(1, len(numbers) + 1)):
            problems.append(f'{prefix}：編號要從 001 連號，現在是 {numbers}')
        if len(numbers) != expected:
            problems.append(f'{prefix}：應有 {expected} 筆，現在 {len(numbers)} 筆（有意增減的話請同時改 tools/check_catalog.py）')
    order = [(list(MODULES.values()).index(code[:2]), code) for code in by_code]
    if order != sorted(order):
        problems.append('components.json：請依模組順序、再依編號排列')

    for key, label in (('zh', '中文名稱'), ('en', '英文名稱')):
        for dup in duplicates([c.get(key) for c in by_code.values()]):
            problems.append(f'{label}重複：{dup}')

    for code, c in by_code.items():
        where = f"{code} {c.get('zh', '')}"
        role, geometry, visibility = c.get('role'), c.get('geometry'), c.get('visibility')
        hosts = c.get('host')

        # 三個分類欄位之間要說得通。
        if role == 'part':
            if geometry == 'none':
                problems.append(f'{where}：零件一定有外形，geometry 不能是 none')
            if visibility == 'none':
                problems.append(f'{where}：零件一定有位置，visibility 不能是 none')
            if hosts is not None:
                problems.append(f'{where}：零件不掛在別的零件下；host 只給特徵與表面處理用')
            if not c.get('commonMaterials'):
                problems.append(f'{where}：零件至少要對到一個材料類別')
        else:
            if geometry != 'none':
                problems.append(f'{where}：只有零件有自己的外形，geometry 應為 none')
        if role in ('feature', 'treatment'):
            if not isinstance(hosts, list) or not hosts:
                problems.append(f'{where}：特徵與表面處理要用 host 寫明掛在哪些零件上')
        if role in ('edge-allowance', 'consumable'):
            if visibility != 'none':
                problems.append(f'{where}：耗材與邊的加量沒有位置，visibility 應為 none')
            if hosts is not None:
                problems.append(f'{where}：耗材與邊的加量不用 host')

        for host in hosts or []:
            target = by_code.get(host)
            if target is None:
                problems.append(f'{where}：host 指到不存在的編號 {host}')
            elif target.get('role') != 'part':
                problems.append(f'{where}：host {host} 不是零件')
            elif target.get('deprecated'):
                problems.append(f'{where}：host {host} 已停用')
        for dup in duplicates(hosts or []):
            problems.append(f'{where}：host 重複 {dup}')

        # 上下位：parent 是「這一筆是哪一筆的細分」，兩者角色要相同，不能繞圈。
        if 'parent' in c:
            parent = by_code.get(c['parent'])
            if parent is None:
                problems.append(f"{where}：parent 指到不存在的編號 {c['parent']}")
            elif parent.get('role') != role:
                problems.append(f"{where}：parent {c['parent']} 的角色不同")
            elif parent.get('deprecated'):
                problems.append(f"{where}：parent {c['parent']} 已停用")
            seen, cursor = {code}, c
            while cursor is not None and 'parent' in cursor:
                if cursor['parent'] in seen:
                    problems.append(f'{where}：parent 繞成一圈')
                    break
                seen.add(cursor['parent'])
                cursor = by_code.get(cursor['parent'])

        materials = c.get('commonMaterials')
        if not isinstance(materials, list):
            problems.append(f'{where}：commonMaterials 要是清單')
        else:
            for material in materials:
                if material not in material_ids:
                    problems.append(f'{where}：材料類別 {material} 不在 material-classes.json 裡')
            for dup in duplicates(materials):
                problems.append(f'{where}：材料類別重複 {dup}')

        for alias in c.get('aliases', []):
            check_keys(problems, f'{where} 的別名', alias, ALIAS_KEYS)
            if alias.get('module') not in MODULES:
                problems.append(f'{where}：別名的 module 要是 A 到 I')
            elif MODULES[alias['module']] == code[:2]:
                problems.append(f'{where}：別名記的是字典另一個模組的那一列，不會和自己同模組')
            for key in ('zh', 'en'):
                if not text(alias.get(key)):
                    problems.append(f'{where}：別名的 {key} 是空的')
                clash = [o for o in by_code.values() if o is not c and o.get(key) == alias.get(key)]
                if clash:
                    problems.append(f"{where}：別名 {alias.get(key)} 和 {clash[0]['code']} 的名稱相同")

        # 停用：編號不刪、不重用，只標記並指向取代者（沒有取代者寫 null）。
        if c.get('deprecated') is True:
            if 'replacedBy' not in c:
                problems.append(f'{where}：停用的條目要寫 replacedBy（沒有取代者寫 null）')
            elif c['replacedBy'] is not None:
                target = by_code.get(c['replacedBy'])
                if target is None or target is c or target.get('deprecated'):
                    problems.append(f'{where}：replacedBy 要指到另一筆仍在使用的編號')
        elif 'deprecated' in c or 'replacedBy' in c:
            problems.append(f'{where}：deprecated 只在停用時寫 true，並搭配 replacedBy')

    aliases = sum(len(c.get('aliases', [])) for c in by_code.values())
    if aliases != EXPECTED_ALIASES:
        problems.append(f'別名應有 {EXPECTED_ALIASES} 個，現在 {aliases} 個（有意增減的話請同時改 tools/check_catalog.py）')
    return by_code


def check_material_classes(problems, data):
    groups = data.get('groups', [])
    for g in groups:
        check_keys(problems, f"材料分組 {g.get('id')}", g, GROUP_REQUIRED, ('section',))
    group_ids = [g.get('id') for g in groups]
    for dup in duplicates(group_ids):
        problems.append(f'材料分組重複：{dup}')

    classes = data.get('classes', [])
    for m in classes:
        where = f"材料類別 {m.get('id')}"
        check_keys(problems, where, m, CLASS_REQUIRED, CLASS_OPTIONAL)
        if not isinstance(m.get('id'), str) or not KEBAB.match(m['id']):
            problems.append(f'{where}：代號（id）要用小寫英數與連字號')
        if m.get('group') not in group_ids:
            problems.append(f"{where}：分組 {m.get('group')} 不存在")
        for key in ('zh', 'en', 'uses'):
            if key in m and not text(m[key]):
                problems.append(f'{where}：{key} 是空的')
        sections = m.get('sections')
        if not isinstance(sections, list) or any(not isinstance(s, str) or not SECTION.match(s) for s in sections):
            problems.append(f'{where}：sections 要是字典章節的清單（例如 ["11.1"]），不是字典材料表的類別寫空清單')
    for key, label in (('id', '代號'), ('zh', '中文名稱'), ('en', '英文名稱')):
        for dup in duplicates([m.get(key) for m in classes]):
            problems.append(f'材料類別的{label}重複：{dup}')
    if len(classes) != EXPECTED_MATERIAL_CLASSES:
        problems.append(
            f'材料類別應有 {EXPECTED_MATERIAL_CLASSES} 個，現在 {len(classes)} 個（有意增減的話請同時改 tools/check_catalog.py）'
        )
    return {m.get('id') for m in classes}


def check_legacy_aliases(problems, data, by_code):
    aliases = data.get('aliases', [])
    for a in aliases:
        where = f"舊代號 {a.get('legacy')}"
        check_keys(problems, where, a, LEGACY_REQUIRED, ('note',))
        if a.get('match') not in LEGACY_MATCH:
            problems.append(f'{where}：match 只能是 exact、close 或 none')
        if (a.get('match') == 'none') != (a.get('code') is None):
            problems.append(f'{where}：match 是 none 時 code 要是 null，其他情況要有編號')
        if a.get('code') is not None:
            target = by_code.get(a['code'])
            if target is None:
                problems.append(f"{where}：對到不存在的編號 {a['code']}")
            elif target.get('deprecated'):
                problems.append(f"{where}：對到已停用的編號 {a['code']}")
        if a.get('match') == 'none' and not text(a.get('note')):
            problems.append(f'{where}：沒有對應條目時請用 note 說明')
    for dup in duplicates([a.get('legacy') for a in aliases]):
        problems.append(f'舊代號重複：{dup}')
    if len(aliases) != EXPECTED_LEGACY_ALIASES:
        problems.append(f'舊代號應有 {EXPECTED_LEGACY_ALIASES} 個，現在 {len(aliases)} 個')


def check(folder=CATALOG):
    """檢查一個目錄資料夾，回傳（摘要, 問題清單）。"""
    problems = []
    manifest = load(folder, 'catalog.json')
    components = load(folder, 'components.json')
    materials = load(folder, 'material-classes.json')
    legacy = load(folder, 'legacy-aliases.json')

    vocab = check_manifest(problems, manifest)
    for data, fmt in ((components, 'components'), (materials, 'material-classes'), (legacy, 'legacy-aliases')):
        if data.get('format') != f'shoemaker.catalog.{fmt}':
            problems.append(f'{fmt}.json：format 應為 shoemaker.catalog.{fmt}')
    check_modules(problems, components.get('modules', []))
    material_ids = check_material_classes(problems, materials)
    by_code = check_components(problems, components.get('components', []), vocab, material_ids)
    check_legacy_aliases(problems, legacy, by_code)

    summary = (
        f"目錄 {manifest.get('version')}（{manifest.get('status')}）："
        f"零件 {len(by_code)} 筆、材料類別 {len(material_ids)} 個、"
        f"舊代號 {len(legacy.get('aliases', []))} 個"
    )
    return summary, problems


def main(argv):
    summary, problems = check(argv[1] if len(argv) > 1 else CATALOG)
    print(f'{summary}，問題 {len(problems)} 個')
    for problem in problems:
        print('  -', problem)
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
