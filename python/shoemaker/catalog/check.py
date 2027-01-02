"""目錄檢查：形狀對不對、欄位之間的規則有沒有守住。

形狀（有哪些欄位、型別、允許的值）依 ``schema/`` 裡的定義檢查。這裡另外檢查形狀管不到的事：
編號連號、引用對得上、三個分類說得通、名稱不重複、鞋款分類的各張表彼此一致，
以及每個零件的部位、庫別、結構系統彼此說得通。
規則的說明見 ``docs/spec/catalog.md``。

目錄的規則只實作在這裡一個地方。
"""

from collections.abc import Hashable, Iterable, Mapping
from typing import Any

from shoemaker.catalog import CatalogFiles
from shoemaker.formats import shape_problems

# 以下數字是刻意寫死的：目錄有增減時要一起改，審查的人才看得出變動是有意的。
# 字典九張零件表共 114 列，其中四組重複各併成一筆，所以是 110 筆加 4 個別名。
EXPECTED_COMPONENTS = {
    'UP': 16,
    'UR': 10,
    'TC': 10,
    'LN': 9,
    'IN': 12,
    'MD': 16,
    'OS': 12,
    'AS': 11,
    'AC': 14,
}
EXPECTED_ALIASES = 4
EXPECTED_MATERIAL_CLASSES = 53
EXPECTED_LEGACY_ALIASES = 49
# 鞋款分類：來源文件第 3 到 11 章各有幾種鞋款，以及各張表的列數。
EXPECTED_CATEGORIES = {
    'everyday': 5,
    'running': 4,
    'training': 3,
    'court': 5,
    'field': 3,
    'outdoor': 5,
    'water': 2,
    'work': 4,
    'formal-special': 5,
}
EXPECTED_PROFILES = 23
EXPECTED_MATERIAL_NOTES = 14
EXPECTED_TESTS = 14
EXPECTED_CHECKLIST = {'definition': 4, 'structure': 5, 'materials-process': 4, 'testing': 5}
EXPECTED_PRODUCT_GROUPS = 12
EXPECTED_LEGACY_CATEGORIES = 7
# 部位、庫別、結構系統三張分類表各有幾個值。
EXPECTED_LIBRARY = {'zones': 8, 'shelves': 12, 'systems': 9}

# 零件的分類欄位對到 library.json 的哪一張表。
LIBRARY_FIELDS = {'zone': 'zones', 'shelf': 'shelves', 'system': 'systems'}
# 字典的模組已經決定庫別的地方：中底模組的零件只會在中底庫或底板與支撐件庫，其餘三個模組各對一個庫。
MODULE_SHELVES = {
    'E': ('insole',),
    'F': ('midsole', 'plate'),
    'G': ('outsole',),
    'H': ('technique',),
}
# 以部位命名的結構系統：歸進去的零件，部位就要是那一段。
SYSTEM_ZONES = {'toe': 'toe', 'heel': 'heel'}
# 這四個庫收的是鞋楦、整雙鞋的範本、材料與配色，不是零件；零件種類不會放在這裡。
SHELVES_WITHOUT_COMPONENTS = ('last', 'template', 'material', 'colorway')

COUNT_HINT = '（有意增減的話請同時改 python/shoemaker/catalog/check.py 開頭的數字）'

type Entry = Mapping[str, Any]


def _duplicates[T: Hashable](values: Iterable[T]) -> list[T]:
    seen: set[T] = set()
    twice: list[T] = []
    for value in values:
        if value in seen and value not in twice:
            twice.append(value)
        seen.add(value)
    return twice


def _check_vocab(problems: list[str], manifest: Entry) -> None:
    """三個分類的詞彙：形狀保證每個值都合法，這裡確認每個值剛好出現一次。"""
    for field, entries in manifest['vocab'].items():
        ids = [entry['id'] for entry in entries]
        problems.extend(f'catalog.json：vocab.{field} 的 {dup} 重複' for dup in _duplicates(ids))


def _vocab_ids(manifest: Entry, field: str) -> list[str]:
    return [entry['id'] for entry in manifest['vocab'][field]]


def _check_components(
    problems: list[str], manifest: Entry, data: Entry, material_ids: set[str]
) -> dict[str, Entry]:
    prefixes = [module['prefix'] for module in data['modules']]
    module_prefix = {module['id']: module['prefix'] for module in data['modules']}
    components: list[Entry] = data['components']

    by_code: dict[str, Entry] = {}
    for component in components:
        code = component['code']
        if code in by_code:
            problems.append(f'{code} {component["zh"]}：編號重複')
        by_code[code] = component

    # 編號：每個前綴從 001 連號，不跳號（停用的條目留在檔裡，所以不會有缺口），筆數是確切數字。
    for prefix in prefixes:
        numbers = sorted(int(code[3:]) for code in by_code if code.startswith(prefix))
        if numbers != list(range(1, len(numbers) + 1)):
            problems.append(f'{prefix}：編號要從 001 連號，現在是 {numbers}')
        expected = EXPECTED_COMPONENTS[prefix]
        if len(numbers) != expected:
            problems.append(f'{prefix}：應有 {expected} 筆，現在 {len(numbers)} 筆{COUNT_HINT}')
    order = [(prefixes.index(component['code'][:2]), component['code']) for component in components]
    if order != sorted(order):
        problems.append('components.json：請依模組順序、再依編號排列')

    for key, label in (('zh', '中文名稱'), ('en', '英文名稱')):
        problems.extend(f'{label}重複：{dup}' for dup in _duplicates(c[key] for c in by_code.values()))

    # 分類的詞彙要涵蓋用到的每一個值，清單上才有中文名稱可以顯示。
    for field in ('role', 'geometry', 'visibility'):
        known = _vocab_ids(manifest, field)
        for component in by_code.values():
            if component[field] not in known:
                where = f'{component["code"]} {component["zh"]}'
                problems.append(f'{where}：{field} 的值 {component[field]!r} 不在 catalog.json 的 vocab 裡')

    for code, component in by_code.items():
        where = f'{code} {component["zh"]}'
        role, geometry, visibility = component['role'], component['geometry'], component['visibility']
        hosts: list[str] | None = component.get('host')

        # 三個分類欄位之間要說得通。
        if role == 'part':
            if geometry == 'none':
                problems.append(f'{where}：零件一定有外形，geometry 不能是 none')
            if visibility == 'none':
                problems.append(f'{where}：零件一定有位置，visibility 不能是 none')
            if hosts is not None:
                problems.append(f'{where}：零件不掛在別的零件下；host 只給特徵與表面處理用')
            if not component['commonMaterials']:
                problems.append(f'{where}：零件至少要對到一個材料類別')
        elif geometry != 'none':
            problems.append(f'{where}：只有零件有自己的外形，geometry 應為 none')
        if role in ('feature', 'treatment') and not hosts:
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
            elif target['role'] != 'part':
                problems.append(f'{where}：host {host} 不是零件')
            elif target.get('deprecated'):
                problems.append(f'{where}：host {host} 已停用')
        problems.extend(f'{where}：host 重複 {dup}' for dup in _duplicates(hosts or []))

        # 細分：parent 是「這一筆是哪一筆的細分」，兩者角色要相同，不能繞圈。
        if 'parent' in component:
            parent = by_code.get(component['parent'])
            if parent is None:
                problems.append(f'{where}：parent 指到不存在的編號 {component["parent"]}')
            elif parent['role'] != role:
                problems.append(f'{where}：parent {component["parent"]} 的角色不同')
            elif parent.get('deprecated'):
                problems.append(f'{where}：parent {component["parent"]} 已停用')
            seen = {code}
            cursor: Entry | None = component
            while cursor is not None and 'parent' in cursor:
                if cursor['parent'] in seen:
                    problems.append(f'{where}：parent 繞成一圈')
                    break
                seen.add(cursor['parent'])
                cursor = by_code.get(cursor['parent'])

        materials: list[str] = component['commonMaterials']
        problems.extend(
            f'{where}：材料類別 {material} 不在 material-classes.json 裡'
            for material in materials
            if material not in material_ids
        )
        problems.extend(f'{where}：材料類別重複 {dup}' for dup in _duplicates(materials))

        for alias in component.get('aliases', []):
            if module_prefix[alias['module']] == code[:2]:
                problems.append(f'{where}：別名記的是字典另一個模組的那一列，不會和自己同模組')
            for key in ('zh', 'en'):
                clash = [o for o in by_code.values() if o is not component and o[key] == alias[key]]
                if clash:
                    problems.append(f'{where}：別名 {alias[key]} 和 {clash[0]["code"]} 的名稱相同')

        # 停用：編號不刪、不重用，只標記並指向取代者（沒有取代者寫 null）。
        if component.get('deprecated'):
            if 'replacedBy' not in component:
                problems.append(f'{where}：停用的條目要寫 replacedBy（沒有取代者寫 null）')
            elif component['replacedBy'] is not None:
                target = by_code.get(component['replacedBy'])
                if target is None or target is component or target.get('deprecated'):
                    problems.append(f'{where}：replacedBy 要指到另一筆仍在使用的編號')
        elif 'replacedBy' in component:
            problems.append(f'{where}：replacedBy 只在停用（deprecated 為 true）時寫')

    aliases = sum(len(component.get('aliases', [])) for component in by_code.values())
    if aliases != EXPECTED_ALIASES:
        problems.append(f'別名應有 {EXPECTED_ALIASES} 個，現在 {aliases} 個{COUNT_HINT}')
    return by_code


def _check_library(problems: list[str], data: Entry) -> dict[str, list[str]]:
    """部位、庫別、結構系統三張表：形狀保證每個值都合法，這裡確認每個值剛好出現一次、名稱不重複。"""
    known: dict[str, list[str]] = {}
    for table, expected in EXPECTED_LIBRARY.items():
        entries: list[Entry] = data[table]
        known[table] = [entry['id'] for entry in entries]
        problems.extend(f'library.json：{table} 的 {dup} 重複' for dup in _duplicates(known[table]))
        for key, label in (('zh', '中文名稱'), ('en', '英文名稱')):
            problems.extend(
                f'library.json：{table} 的{label}重複：{dup}' for dup in _duplicates(e[key] for e in entries)
            )
        if len(entries) != expected:
            problems.append(f'library.json：{table} 應有 {expected} 個，現在 {len(entries)} 個{COUNT_HINT}')
    return known


def _check_classification(problems: list[str], data: Entry, known: Mapping[str, list[str]]) -> None:
    """每個零件的部位、庫別、結構系統：值要在分類表裡，而且和模組、和彼此說得通。"""
    module_of = {module['prefix']: module for module in data['modules']}
    for component in data['components']:
        where = f'{component["code"]} {component["zh"]}'
        zone, shelf, system = component['zone'], component['shelf'], component['system']

        # 分類表要涵蓋用到的每一個值，清單與總覽上才有中文名稱可以顯示。
        for field, table in LIBRARY_FIELDS.items():
            if component[field] not in known[table]:
                problems.append(f'{where}：{field} 的值 {component[field]!r} 不在 library.json 的 {table} 裡')

        module = module_of[component['code'][:2]]
        allowed = MODULE_SHELVES.get(module['id'])
        if allowed is not None and shelf not in allowed:
            problems.append(
                f'{where}：{module["short"]}模組（{module["id"]}）的零件，shelf 應為 {" 或 ".join(allowed)}，現在是 {shelf}'
            )
        if shelf in SHELVES_WITHOUT_COMPONENTS:
            problems.append(f'{where}：{shelf} 庫收的不是零件，零件種類不能放在這裡')
        if system in SYSTEM_ZONES and zone != SYSTEM_ZONES[system]:
            problems.append(
                f'{where}：system 是 {system} 時，zone 應為 {SYSTEM_ZONES[system]}，現在是 {zone}'
            )


def _check_material_classes(problems: list[str], data: Entry) -> set[str]:
    group_ids = [group['id'] for group in data['groups']]
    problems.extend(f'材料分組重複：{dup}' for dup in _duplicates(group_ids))

    classes: list[Entry] = data['classes']
    problems.extend(
        f'材料類別 {material["id"]}：分組 {material["group"]} 不存在'
        for material in classes
        if material['group'] not in group_ids
    )
    for key, label in (('id', '代號'), ('zh', '中文名稱'), ('en', '英文名稱')):
        problems.extend(f'材料類別的{label}重複：{dup}' for dup in _duplicates(m[key] for m in classes))
    if len(classes) != EXPECTED_MATERIAL_CLASSES:
        problems.append(f'材料類別應有 {EXPECTED_MATERIAL_CLASSES} 個，現在 {len(classes)} 個{COUNT_HINT}')
    return {material['id'] for material in classes}


def _check_count(
    problems: list[str], label: str, actual: Mapping[str, int], expected: Mapping[str, int]
) -> None:
    """比對各組的筆數；多出來或少掉的組也要報。"""
    for key in sorted({*actual, *expected}):
        if key not in expected:
            problems.append(f'{label} {key}：不在預期的清單裡{COUNT_HINT}')
        elif actual.get(key, 0) != expected[key]:
            problems.append(
                f'{label} {key}：應有 {expected[key]} 筆，現在 {actual.get(key, 0)} 筆{COUNT_HINT}'
            )


def _check_category_vocab(problems: list[str], data: Entry) -> None:
    """類型、面向、程度三張小表：形狀保證每個值都合法，這裡確認每個值剛好出現一次。"""
    for field in ('kinds', 'dimensions', 'levels'):
        ids = [entry['id'] for entry in data[field]]
        problems.extend(f'categories.json：{field} 的 {dup} 重複' for dup in _duplicates(ids))


def _check_categories(
    problems: list[str], data: Entry, by_code: Mapping[str, Entry], material_ids: set[str]
) -> dict[str, Entry]:
    groups: list[Entry] = data['groups']
    categories: list[Entry] = data['categories']
    kinds = {entry['id'] for entry in data['kinds']}
    chapter_of = {group['id']: group['chapter'] for group in groups}

    for key, label in (('id', '代號'), ('zh', '名稱'), ('chapter', '章')):
        problems.extend(f'鞋款分組的{label}重複：{dup}' for dup in _duplicates(g[key] for g in groups))
    for key, label in (('id', '代號'), ('zh', '中文名稱'), ('en', '英文名稱'), ('section', '章節')):
        problems.extend(f'鞋款的{label}重複：{dup}' for dup in _duplicates(c[key] for c in categories))

    counts: dict[str, int] = {}
    for category in categories:
        counts[category['group']] = counts.get(category['group'], 0) + 1
    _check_count(problems, '鞋款分組', {g['id']: counts.get(g['id'], 0) for g in groups}, EXPECTED_CATEGORIES)

    order = [tuple(int(n) for n in category['section'].split('.')) for category in categories]
    if order != sorted(order):
        problems.append('categories.json：鞋款請依章節順序排列')

    for category in categories:
        where = f'鞋款 {category["id"]} {category["zh"]}'
        if category['group'] not in chapter_of:
            problems.append(f'{where}：分組 {category["group"]} 不存在')
        elif category['section'].split('.')[0] != chapter_of[category['group']]:
            problems.append(
                f'{where}：章節 {category["section"]} 不在分組 {category["group"]} 的第 {chapter_of[category["group"]]} 章'
            )
        if category['kind'] not in kinds:
            problems.append(f'{where}：類型 {category["kind"]!r} 不在 kinds 裡')

        # 零件用語：每個用語都要出自原文那一行；對到的編號要存在；相符程度和有沒有編號要一致。
        text = category.get('componentsText', '')
        terms: list[Entry] = category['components']
        if terms and not text:
            problems.append(f'{where}：有零件用語卻沒有 componentsText')
        problems.extend(f'{where}：零件用語重複 {dup}' for dup in _duplicates(t['term'] for t in terms))
        for term in terms:
            what = f'{where}：零件用語「{term["term"]}」'
            if text and term['term'] not in text:
                problems.append(f'{what}不在 componentsText 裡')
            if (not term['codes']) != (term['match'] in ('none', 'descriptive')):
                problems.append(f'{what}的 match 是 none 或 descriptive 時不寫編號，其他情況要有編號')
            if term['match'] == 'none' and 'note' not in term:
                problems.append(f'{what}找不到對應時請用 note 說明它是什麼')
            for code in term['codes']:
                target = by_code.get(code)
                if target is None:
                    problems.append(f'{what}對到不存在的編號 {code}')
                elif target.get('deprecated'):
                    problems.append(f'{what}對到已停用的編號 {code}')
            problems.extend(f'{what}的編號重複 {dup}' for dup in _duplicates(term['codes']))

        materials: list[Entry] = category['materials']
        problems.extend(f'{where}：材料用語重複 {dup}' for dup in _duplicates(m['term'] for m in materials))
        for material in materials:
            what = f'{where}：材料用語「{material["term"]}」'
            if material['term'] not in category['materialsText']:
                problems.append(f'{what}不在 materialsText 裡')
            problems.extend(
                f'{what}對到的材料類別 {class_id} 不在 material-classes.json 裡'
                for class_id in material['classes']
                if class_id not in material_ids
            )
            problems.extend(f'{what}的材料類別重複 {dup}' for dup in _duplicates(material['classes']))
    return {category['id']: category for category in categories}


def _check_profiles(problems: list[str], data: Entry, by_id: Mapping[str, Entry]) -> None:
    profiles: list[Entry] = data['profiles']
    dimensions = {entry['id'] for entry in data['dimensions']}
    levels = {entry['id'] for entry in data['levels']}
    problems.extend(f'差異矩陣的列重複：{dup}' for dup in _duplicates(p['label'] for p in profiles))
    listed = [category for profile in profiles for category in profile['categories']]
    problems.extend(f'差異矩陣：鞋款 {dup} 出現在不只一列' for dup in _duplicates(listed))
    for profile in profiles:
        where = f'差異矩陣「{profile["label"]}」'
        problems.extend(f'{where}：鞋款 {c} 不存在' for c in profile['categories'] if c not in by_id)
        for dimension, level in profile['levels'].items():
            if dimension not in dimensions:
                problems.append(f'{where}：面向 {dimension} 不在 dimensions 裡')
            if level not in levels:
                problems.append(f'{where}：程度 {level!r} 不在 levels 裡')
    if len(profiles) != EXPECTED_PROFILES:
        problems.append(f'差異矩陣應有 {EXPECTED_PROFILES} 列，現在 {len(profiles)} 列{COUNT_HINT}')


def _check_material_notes(problems: list[str], data: Entry, material_ids: set[str]) -> None:
    notes: list[Entry] = data['materialNotes']
    problems.extend(f'材料速查的材料重複：{dup}' for dup in _duplicates(n['term'] for n in notes))
    for note in notes:
        where = f'材料速查「{note["term"]}」'
        problems.extend(
            f'{where}：材料類別 {class_id} 不在 material-classes.json 裡'
            for class_id in note['classes']
            if class_id not in material_ids
        )
        problems.extend(f'{where}：材料類別重複 {dup}' for dup in _duplicates(note['classes']))
    if len(notes) != EXPECTED_MATERIAL_NOTES:
        problems.append(f'材料速查應有 {EXPECTED_MATERIAL_NOTES} 列，現在 {len(notes)} 列{COUNT_HINT}')


def _check_tests(problems: list[str], data: Entry, by_id: Mapping[str, Entry]) -> None:
    tests: list[Entry] = data['tests']
    group_ids = {group['id'] for group in data['groups']}
    for key, label in (('id', '代號'), ('zh', '名稱')):
        problems.extend(f'測試項目的{label}重複：{dup}' for dup in _duplicates(t[key] for t in tests))
    for test in tests:
        where = f'測試項目 {test["id"]} {test["zh"]}'
        groups: list[str] = test['groups']
        categories: list[str] = test['categories']
        if test['scope'] == 'listed':
            if not groups and not categories:
                problems.append(f'{where}：scope 是 listed 時至少要列一個分組或鞋款')
        elif groups or categories:
            problems.append(f'{where}：scope 是 {test["scope"]} 時不列分組與鞋款')
        problems.extend(f'{where}：分組 {g} 不存在' for g in groups if g not in group_ids)
        problems.extend(f'{where}：鞋款 {c} 不存在' for c in categories if c not in by_id)
        problems.extend(f'{where}：分組重複 {dup}' for dup in _duplicates(groups))
        problems.extend(f'{where}：鞋款重複 {dup}' for dup in _duplicates(categories))
        problems.extend(
            f'{where}：鞋款 {c} 已經包含在分組 {by_id[c]["group"]} 裡，不用再列'
            for c in categories
            if c in by_id and by_id[c]['group'] in groups
        )
    if len(tests) != EXPECTED_TESTS:
        problems.append(f'測試項目應有 {EXPECTED_TESTS} 個，現在 {len(tests)} 個{COUNT_HINT}')


def _check_checklist(problems: list[str], data: Entry) -> None:
    checklist: list[Entry] = data['checklist']
    problems.extend(f'檢查清單的分組重複：{dup}' for dup in _duplicates(g['id'] for g in checklist))
    items = [item['id'] for group in checklist for item in group['items']]
    problems.extend(f'檢查清單的項目代號重複：{dup}' for dup in _duplicates(items))
    _check_count(problems, '檢查清單', {g['id']: len(g['items']) for g in checklist}, EXPECTED_CHECKLIST)


def _check_product_groups(problems: list[str], data: Entry, by_id: Mapping[str, Entry]) -> None:
    groups: list[Entry] = data['productGroups']
    for key, label in (('id', '代號'), ('en', '名稱')):
        problems.extend(f'產品群的{label}重複：{dup}' for dup in _duplicates(g[key] for g in groups))
    owner: dict[str, str] = {}
    for group in groups:
        where = f'產品群 {group["id"]}'
        problems.extend(
            f'{where}：成員重複 {dup}' for dup in _duplicates(m['term'] for m in group['members'])
        )
        for member in group['members']:
            if member['term'] not in group['membersText']:
                problems.append(f'{where}：成員「{member["term"]}」不在 membersText 裡')
            for category in member['categories']:
                if category not in by_id:
                    problems.append(f'{where}：成員「{member["term"]}」對到不存在的鞋款 {category}')
                elif owner.setdefault(category, group['id']) != group['id']:
                    problems.append(f'鞋款 {category} 同時在產品群 {owner[category]} 與 {group["id"]} 裡')
    if len(groups) != EXPECTED_PRODUCT_GROUPS:
        problems.append(f'產品群應有 {EXPECTED_PRODUCT_GROUPS} 個，現在 {len(groups)} 個{COUNT_HINT}')


def _check_legacy_categories(problems: list[str], data: Entry, by_id: Mapping[str, Entry]) -> None:
    legacy: list[Entry] = data['categories']
    for entry in legacy:
        where = f'舊類別 {entry["legacy"]}'
        if (entry['match'] == 'none') != (entry['category'] is None):
            problems.append(f'{where}：match 是 none 時 category 要是 null，其他情況要有鞋款代號')
        if entry['category'] is not None and entry['category'] not in by_id:
            problems.append(f'{where}：對到不存在的鞋款 {entry["category"]}')
        if entry['match'] == 'none' and 'note' not in entry:
            problems.append(f'{where}：沒有對應的鞋款時請用 note 說明')
    problems.extend(f'舊類別重複：{dup}' for dup in _duplicates(entry['legacy'] for entry in legacy))
    if len(legacy) != EXPECTED_LEGACY_CATEGORIES:
        problems.append(f'舊類別應有 {EXPECTED_LEGACY_CATEGORIES} 個，現在 {len(legacy)} 個{COUNT_HINT}')


def _check_legacy_aliases(problems: list[str], data: Entry, by_code: Mapping[str, Entry]) -> None:
    aliases: list[Entry] = data['aliases']
    for alias in aliases:
        where = f'舊代號 {alias["legacy"]}'
        if (alias['match'] == 'none') != (alias['code'] is None):
            problems.append(f'{where}：match 是 none 時 code 要是 null，其他情況要有編號')
        if alias['code'] is not None:
            target = by_code.get(alias['code'])
            if target is None:
                problems.append(f'{where}：對到不存在的編號 {alias["code"]}')
            elif target.get('deprecated'):
                problems.append(f'{where}：對到已停用的編號 {alias["code"]}')
        if alias['match'] == 'none' and 'note' not in alias:
            problems.append(f'{where}：沒有對應條目時請用 note 說明')
    problems.extend(f'舊代號重複：{dup}' for dup in _duplicates(alias['legacy'] for alias in aliases))
    if len(aliases) != EXPECTED_LEGACY_ALIASES:
        problems.append(f'舊代號應有 {EXPECTED_LEGACY_ALIASES} 個，現在 {len(aliases)} 個{COUNT_HINT}')


def check(files: CatalogFiles) -> list[str]:
    """檢查目錄，回傳問題清單；沒有問題回傳空清單。

    形狀有問題時只回報形狀的問題：後面的規則都假設形狀是對的。
    """
    problems = [
        *shape_problems('catalog.json', 'shoemaker.catalog', files.manifest),
        *shape_problems('components.json', 'shoemaker.catalog.components', files.components),
        *shape_problems(
            'material-classes.json', 'shoemaker.catalog.material-classes', files.material_classes
        ),
        *shape_problems('legacy-aliases.json', 'shoemaker.catalog.legacy-aliases', files.legacy_aliases),
        *shape_problems('categories.json', 'shoemaker.catalog.categories', files.categories),
        *shape_problems('library.json', 'shoemaker.catalog.library', files.library),
    ]
    if problems:
        return problems

    _check_vocab(problems, files.manifest)
    material_ids = _check_material_classes(problems, files.material_classes)
    by_code = _check_components(problems, files.manifest, files.components, material_ids)
    _check_classification(problems, files.components, _check_library(problems, files.library))
    _check_legacy_aliases(problems, files.legacy_aliases, by_code)

    _check_category_vocab(problems, files.categories)
    by_id = _check_categories(problems, files.categories, by_code, material_ids)
    _check_profiles(problems, files.categories, by_id)
    _check_material_notes(problems, files.categories, material_ids)
    _check_tests(problems, files.categories, by_id)
    _check_checklist(problems, files.categories)
    _check_product_groups(problems, files.categories, by_id)
    _check_legacy_categories(problems, files.legacy_aliases, by_id)
    return problems


def summary(files: CatalogFiles) -> str:
    """一行摘要：版本、狀態與各類筆數。"""
    return (
        f'目錄 {files.manifest.get("version")}（{files.manifest.get("status")}）：'
        f'零件 {len(files.components.get("components", []))} 筆、'
        f'材料類別 {len(files.material_classes.get("classes", []))} 個、'
        f'舊代號 {len(files.legacy_aliases.get("aliases", []))} 個、'
        f'鞋款 {len(files.categories.get("categories", []))} 種'
    )
