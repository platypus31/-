"""給設計顧問確認的審核清單（``docs/catalog-review.md``）。

清單的內容全部來自目錄資料；要改清單，請改資料後重新產生，不要直接改清單。
"""

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from shoemaker.catalog import CatalogFiles

MATCH = {'exact': '相同', 'close': '相近', 'none': '沒有對應'}
STATUS = {'draft': '草稿', 'released': '已發布'}
SCOPE = {'all': '所有鞋款', 'conditional': '依條件判斷'}
DASH = '—'

type Entry = Mapping[str, Any]


def _table(header: Sequence[str], rows: Iterable[Sequence[object]]) -> list[str]:
    lines = ['| ' + ' | '.join(header) + ' |', '|' + '|'.join(['---'] * len(header)) + '|']
    lines.extend('| ' + ' | '.join(str(cell).replace('|', '／') for cell in row) + ' |' for row in rows)
    return lines


def _some(names: Sequence[str], limit: int = 4) -> str:
    """列出前幾個名稱；太多就寫「等 N 種」。"""
    return '、'.join(names[:limit]) + (f' 等 {len(names)} 種' if len(names) > limit else '')


def _term_usage(categories: Sequence[Entry], field: str) -> dict[str, tuple[Entry, list[str]]]:
    """每個用語第一次出現的那一筆，以及用到它的鞋款名稱（依出現順序）。"""
    usage: dict[str, tuple[Entry, list[str]]] = {}
    for category in categories:
        for term in category[field]:
            usage.setdefault(term['term'], (term, []))[1].append(category['zh'])
    return usage


def _categories_section(
    files: CatalogFiles, by_code: Mapping[str, Entry], classes: Mapping[str, Entry]
) -> list[str]:
    """審核清單裡「鞋款分類」那一節。"""
    data = files.categories
    categories: list[Entry] = data['categories']
    groups = {g['id']: g for g in data['groups']}
    kinds = {k['id']: k for k in data['kinds']}
    by_id = {c['id']: c for c in categories}
    symbol = {entry['id']: entry['symbol'] for entry in data['levels']}

    def shoes(ids: Iterable[str]) -> str:
        return '、'.join(by_id[i]['zh'] for i in ids) or DASH

    out = [
        '',
        f'## 鞋款分類（{len(categories)} 種）',
        '',
        f'來源是〈市面常見鞋款分類、結構差異與工程注意事項〉v1.0（`{data["source"]}`）。'
        '每種鞋款的需求、結構差異、注意事項照原文收錄；下面列的是整理時加上去、需要確認的部分。',
        '',
        '請確認：',
        '',
        '1. 每種鞋款歸在應用類型還是時尚類型。',
        '2. 文件提到、零件目錄裡找不到的零件，要不要補。',
        '3. 文件的用語對到零件目錄與材料類別的結果對不對。',
        '4. 測試項目適用哪些鞋款。',
    ]

    # ── 類型
    per_kind = {k: sum(1 for c in categories if c['kind'] == k) for k in kinds}
    out += [
        '',
        '### 1. 類型的分法',
        '',
        '「類型」是選鞋款時的第一層。來源文件沒有這個欄位，是整理時依用途判斷的。',
        '',
        *(f'- **{k["zh"]}**（{per_kind[k["id"]]} 種）：{k["desc"]}' for k in data['kinds']),
        '',
    ]
    out += _table(
        ('章節', '鞋款', '英文', '分組', '類型', '想請你確認的事'),
        [
            (
                c['section'],
                c['zh'],
                c['en'],
                groups[c['group']]['zh'],
                kinds[c['kind']]['zh'],
                c.get('review', ''),
            )
            for c in categories
        ],
    )

    # ── 零件用語
    usage = _term_usage(categories, 'components')
    by_match: dict[str, list[tuple[Entry, list[str]]]] = {}
    for term, users in usage.values():
        by_match.setdefault(term['match'], []).append((term, users))
    total = sum(len(c['components']) for c in categories)
    missing, close, descriptive = (by_match.get(k, []) for k in ('none', 'close', 'descriptive'))
    out += [
        '',
        f'### 2. 零件目錄裡找不到的零件（{len(missing)} 個）',
        '',
        f'文件各鞋款的「零件」那一行共有 {total} 處用語（{len(usage)} 種）。'
        f'其中 {len(by_match.get("exact", []))} 種直接對到零件目錄，{len(close)} 種只找到相近的，'
        f'{len(descriptive)} 種是描述或設計特徵，{len(missing)} 種找不到。',
        '',
        '下列是找不到的。要不要補進零件目錄？',
        '',
    ]
    out += _table(
        ('文件的用語', '出現在', '說明'),
        [(t['term'], _some(users), t.get('note', '')) for t, users in missing],
    )
    out += ['', f'### 3. 只找到相近零件的用語（{len(close)} 個）', '']
    out += _table(
        ('文件的用語', '出現在', '先對到', '說明'),
        [
            (
                t['term'],
                _some(users),
                '、'.join(f'{code} {by_code[code]["zh"]}' for code in t['codes']),
                t.get('note', ''),
            )
            for t, users in close
        ],
    )
    out += [
        '',
        f'### 4. 不對應單一零件的用語（{len(descriptive)} 個）',
        '',
        '下列用語是對整個鞋面或鞋底的描述、設計特徵或性能要求，不會補進零件目錄。其中如果有應該算零件的，請指出。',
        '',
    ]
    out += _table(('文件的用語', '出現在'), [(t['term'], _some(users)) for t, users in descriptive])

    # ── 材料用語
    material_usage = _term_usage(categories, 'materials')
    unmatched = [(t, users) for t, users in material_usage.values() if not t['classes']]
    noted = [(t, users) for t, users in material_usage.values() if t['classes'] and 'note' in t]
    out += [
        '',
        f'### 5. 對不到材料類別的用語（{len(unmatched)} 個）',
        '',
        f'文件各鞋款的「材料」那一行共有 {sum(len(c["materials"]) for c in categories)} 處用語'
        f'（{len(material_usage)} 種），其中 {len(unmatched)} 種對不到材料類別。要不要補類別？',
        '',
    ]
    out += _table(
        ('文件的用語', '出現在', '說明'),
        [(t['term'], _some(users), t.get('note', '')) for t, users in unmatched],
    )
    out += ['', '另外有幾個用語，對到類別時做了判斷：', '']
    out += _table(
        ('文件的用語', '對到的材料類別', '說明'),
        [(t['term'], '、'.join(classes[x]['zh'] for x in t['classes']), t['note']) for t, _ in noted],
    )

    # ── 差異矩陣
    profiles: list[Entry] = data['profiles']
    covered = {category for profile in profiles for category in profile['categories']}
    out += [
        '',
        f'### 6. 差異矩陣（{len(profiles)} 列）',
        '',
        '符號：' + '；'.join(f'{entry["symbol"]} {entry["zh"]}' for entry in data['levels']) + '。',
        '',
    ]
    out += _table(
        ('原文的列', '對到的鞋款', *(d['zh'] for d in data['dimensions'])),
        [
            (p['label'], shoes(p['categories']), *(symbol[p['levels'][d['id']]] for d in data['dimensions']))
            for p in profiles
        ],
    )
    uncovered = [c['zh'] for c in categories if c['id'] not in covered]
    out += [
        '',
        f'矩陣沒有列到的鞋款（{len(uncovered)} 種）：{"、".join(uncovered)}。這些鞋款在工具裡不顯示面向。',
    ]

    # ── 測試項目
    tests: list[Entry] = data['tests']

    def applies(test: Entry) -> str:
        if test['scope'] != 'listed':
            return SCOPE[test['scope']]
        parts = [f'{groups[g]["zh"]}（第 {groups[g]["chapter"]} 章）' for g in test['groups']]
        return '、'.join([*parts, *(by_id[c]['zh'] for c in test['categories'])])

    out += [
        '',
        f'### 7. 測試項目適用哪些鞋款（{len(tests)} 項）',
        '',
        '原文寫得比較籠統（例如「球鞋」「戶外鞋」），整理時對到分組或個別鞋款。設計稿與 tech pack 會依這張表列出該鞋款的驗證重點。',
        '',
    ]
    out += _table(
        ('測試項目', '原文', '整理成', '說明'),
        [(t['zh'], t['appliesToText'], applies(t), t.get('review', '')) for t in tests],
    )

    # ── 產品群
    product_groups: list[Entry] = data['productGroups']
    grouped = {c for g in product_groups for m in g['members'] for c in m['categories']}
    orphan_terms = [m['term'] for g in product_groups for m in g['members'] if not m['categories']]
    ungrouped = [c['zh'] for c in categories if c['id'] not in grouped]
    out += ['', f'### 8. 產品群（{len(product_groups)} 個）', '']
    out += _table(
        ('產品群', '原文', '對到的鞋款'),
        [
            (
                g['en'],
                g['membersText'],
                shoes(dict.fromkeys(c for m in g['members'] for c in m['categories'])),
            )
            for g in product_groups
        ],
    )
    out += [
        '',
        f'產品群裡提到、但文件沒有單獨一節的名稱：{"、".join(orphan_terms) or DASH}。'
        f'文件有一節、但沒有列進任何產品群的鞋款：{"、".join(ungrouped) or DASH}。',
    ]

    # ── 安全
    safety = [c for c in categories if c.get('safety')]
    out += [
        '',
        f'### 9. 牽涉安全標準的鞋款（{len(safety)} 種）',
        '',
        '、'.join(c['zh'] for c in safety)
        + '。用到這些鞋款的輸出會加註「不代表符合任何安全標準」；實際規格要依目標市場的法規與認證。',
    ]

    # ── 舊版類別
    legacy: list[Entry] = files.legacy_aliases['categories']
    out += ['', f'### 10. 舊版的類別對照（{len(legacy)} 個）', '']
    out += _table(
        ('舊代號', '舊版名稱', '對到', '相符程度', '說明'),
        [
            (
                f'`{a["legacy"]}`',
                a['zh'],
                by_id[a['category']]['zh'] if a['category'] else DASH,
                MATCH[a['match']],
                a.get('note', ''),
            )
            for a in legacy
        ],
    )
    return out


def build(files: CatalogFiles) -> str:
    """產生審核清單的全文。目錄要先通過檢查（``shoemaker.catalog.check.check``）。"""
    manifest = files.manifest
    modules: list[Entry] = files.components['modules']
    components: list[Entry] = files.components['components']
    material_groups: list[Entry] = files.material_classes['groups']
    material_classes: list[Entry] = files.material_classes['classes']
    legacy: list[Entry] = files.legacy_aliases['aliases']

    by_code = {c['code']: c for c in components}
    by_letter = {m['id']: m for m in modules}
    classes = {m['id']: m for m in material_classes}
    label = {field: {e['id']: e['zh'] for e in entries} for field, entries in manifest['vocab'].items()}
    zone, shelf, system = (
        {e['id']: e['zh'] for e in files.library[table]} for table in ('zones', 'shelves', 'systems')
    )

    def name(code: str) -> str:
        return f'{code} {by_code[code]["zh"]}'

    def classification(c: Entry) -> str:
        parts = [label['role'][c['role']]]
        if c['geometry'] != 'none':
            parts.append(label['geometry'][c['geometry']])
        if c['visibility'] != 'none':
            parts.append(label['visibility'][c['visibility']])
        return '、'.join(parts)

    def cell(c: Entry, field: str) -> str:
        return DASH if c[field] == 'none' else label[field][c[field]]

    out = [
        '# 零件目錄審核清單',
        '',
        '> 這份清單由 `shoemaker catalog review` 依 `data/catalog/` 的資料產生。'
        '請不要直接修改這個檔案；要改內容，請改資料後重新產生。',
        '',
        f'目錄版本 {manifest["version"]}，狀態：{STATUS[manifest["status"]]}。'
        '零件與材料的來源是〈鞋類大部分解、細部分解與常用材料字典〉v1.0（`docs/shoe-breakdown-dictionary.md`）；'
        '鞋款分類的來源是另一份文件，見文末「鞋款分類」一節。'
        '設計顧問確認之前，這些編號不會印到任何輸出。',
        '',
        '## 請確認什麼',
        '',
        '1. 每個零件的中文與英文名稱，是不是廠內慣用的叫法。',
        '2. 每個零件的三個分類對不對（意思見下表）。',
        '3. 「需要特別確認的問題」裡的每一題。',
        '4. 每個零件的部位、庫別、結構系統對不對（意思見第九題，各筆的值在逐模組清單）。',
        '5. 文末「鞋款分類」一節列的問題。',
        '',
        '分類是用來決定程式怎麼處理一個條目：會不會出紙版、在 3D 裡長什麼樣、要不要列進零件表。',
        '這裡填的是一般情況；個別鞋款可以有不同做法。',
        '',
    ]
    vocab_rows = [
        (title, entry['zh'], entry['desc'])
        for field, title in (('role', '角色'), ('geometry', '形狀'), ('visibility', '位置'))
        for entry in manifest['vocab'][field]
    ]
    out += _table(('分類', '值', '意思'), vocab_rows)

    # ── 需要特別確認的問題
    out += ['', '## 需要特別確認的問題', '']

    merged = [(c, a) for c in components for a in c.get('aliases', [])]
    rows_total = len(components) + len(merged)
    out += [
        f'### 一、字典裡出現兩次的零件（{len(merged)} 組）',
        '',
        f'字典的九張零件表共 {rows_total} 列，其中 {len(merged)} 個零件在兩個模組各出現一次。'
        f'目錄把每一組併成一筆，另一處的名稱記成別名，所以是 {len(components)} 筆。請確認各自併到哪一個模組。',
        '',
    ]
    out += _table(
        ('保留的編號', '名稱', '併入的另一處', '說明'),
        [
            (
                c['code'],
                f'{c["zh"]}（{c["en"]}）',
                f'{by_letter[a["module"]]["id"]}. {by_letter[a["module"]]["zh"]}：{a["zh"]}（{a["en"]}）',
                c.get('review', ''),
            )
            for c, a in merged
        ],
    )

    pinned = [code for code in ('LN-001', 'IN-001', 'AS-001') if code in by_code]
    out += [
        '',
        '### 二、編號的順序',
        '',
        '編號照字典各章表格的順序排。字典 13.1 舉例的編號照用，所以有三個模組的第一號不是表格的第一列：'
        + '、'.join(f'{code} 是{by_code[code]["zh"]}' for code in pinned)
        + '。',
        '',
        '編號發布之後不會再改，也不會重用；淘汰的零件只標成停用。如果順序或歸屬需要調整，請在確認時一併提出。',
    ]

    merged_codes = {c['code'] for c, _ in merged}
    unsure = [c for c in components if 'review' in c and c['code'] not in merged_codes]
    out += [
        '',
        f'### 三、分類拿不準的條目（{len(unsure)} 筆）',
        '',
        '下列條目在字典裡的描述有兩種讀法，先選了其中一種。',
        '',
    ]
    out += _table(
        ('編號', '名稱', '目前的分類', '想請你確認的事'),
        [(c['code'], f'{c["zh"]}（{c["en"]}）', classification(c), c['review']) for c in unsure],
    )

    not_parts = [c for c in components if c['role'] != 'part']
    out += [
        '',
        f'### 四、不算零件的條目（{len(not_parts)} 筆）',
        '',
        '字典有些條目不是成品裡獨立的一件。它們不出紙版，在 3D 裡也不會各自成形。',
        '',
    ]
    out += _table(
        ('編號', '名稱', '角色', '掛在哪個零件上'),
        [
            (
                c['code'],
                f'{c["zh"]}（{c["en"]}）',
                label['role'][c['role']],
                '、'.join(name(h) for h in c.get('host', [])) or DASH,
            )
            for c in not_parts
        ],
    )

    children = [c for c in components if 'parent' in c]
    out += [
        '',
        f'### 五、細分關係（{len(children)} 筆）',
        '',
        '下列條目記成另一筆的細分，例如內側片與外側片都是鞋身側片。',
        '',
    ]
    out += _table(
        ('編號', '名稱', '是哪一筆的細分'), [(c['code'], c['zh'], name(c['parent'])) for c in children]
    )

    missing = [a for a in legacy if a['match'] == 'none']
    close = [a for a in legacy if a['match'] == 'close']
    out += [
        '',
        f'### 六、舊版有、字典沒有的零件（{len(missing)} 個）',
        '',
        f'舊版程式的零件目錄有 {len(legacy)} 個零件，其中 {len(missing)} 個在字典裡找不到對應，'
        f'另有 {len(close)} 個只找到相近的（全部的對照在文末）。要不要補進目錄？',
        '',
    ]
    out += _table(('舊版名稱', '英文', '說明'), [(a['zh'], a['en'], a.get('note', '')) for a in missing])

    added = [m for m in material_classes if not m['sections']]
    added_groups = [g for g in material_groups if 'section' not in g]
    out += [
        '',
        f'### 七、為了對上零件表而補的材料類別（{len(added)} 個）',
        '',
        '字典的材料表沒有下列類別，但零件表的「常用材料」常用到，所以補上。',
        '',
    ]
    added_rows = []
    for m in added:
        users = [c['zh'] for c in components if m['id'] in c['commonMaterials']]
        shown = '、'.join(users[:4]) + (f' 等 {len(users)} 筆' if len(users) > 4 else '')
        added_rows.append((m['zh'], m['en'], shown))
    out += _table(('類別', '英文', '用到的零件'), added_rows)
    for g in added_groups:
        members = '、'.join(m['zh'] for m in material_classes if m['group'] == g['id'])
        out += [
            '',
            f'另外，字典第 11 章的材料總表沒有皮革類，所以加了一個分組「{g["zh"]}」，放第 2.1 節的{members}。',
        ]

    safety = [c for c in components if c.get('safety')]
    out += [
        '',
        f'### 八、牽涉安全標準的零件（{len(safety)} 筆）',
        '',
        '下列零件屬於工作鞋或安全鞋的防護功能。用到它們的輸出會加註「不代表符合任何安全標準」；'
        '實際規格要依目標市場的法規與認證。',
        '',
    ]
    out += _table(('編號', '名稱'), [(c['code'], f'{c["zh"]}（{c["en"]}）') for c in safety])

    doubtful = [c for c in components if 'libraryReview' in c]
    out += [
        '',
        f'### 九、部位、庫別與結構系統拿不準的條目（{len(doubtful)} 筆）',
        '',
        '每個零件另外記了三件事，素材庫用它們來分類、篩選：',
        '',
        '- **部位**：在鞋子的哪一段。' + '、'.join(e['zh'] for e in files.library['zones']) + '。',
        '- **庫別**：可以重複使用的東西放在哪一個庫。'
        + '、'.join(e['zh'] for e in files.library['shelves'])
        + '。其中鞋楦庫、範本庫、材料庫、配色庫收的不是零件，所以沒有零件種類放在那裡。',
        '- **結構系統**：從工程的角度看，它屬於鞋子的哪一個系統。'
        + '、'.join(e['zh'] for e in files.library['systems'])
        + '。',
        '',
        f'{len(components)} 筆裡大多數照字典的模組就能決定；下列 {len(doubtful)} 筆有兩種說得通的放法，先選了其中一種。'
        '全部的分法可以看 `docs/library-overview.md`。',
        '',
    ]
    out += _table(
        ('編號', '名稱', '部位', '庫別', '結構系統', '想請你確認的事'),
        [
            (
                c['code'],
                f'{c["zh"]}（{c["en"]}）',
                zone[c['zone']],
                shelf[c['shelf']],
                system[c['system']],
                c['libraryReview'],
            )
            for c in doubtful
        ],
    )

    # ── 逐模組清單
    out += [
        '',
        '## 逐模組清單',
        '',
        '編號後面有「＊」的，在上面的問題裡有一題。'
        '「對到的材料類別」是把字典的常用材料對到材料類別的結果；'
        '字典寫得比較籠統、對不到類別的（例如「複合材料」「塗層材料」），只留在原文那一欄。',
    ]
    for m in modules:
        rows = [c for c in components if c['code'].startswith(m['prefix'])]
        out += [
            '',
            f'### {m["id"]}. {m["zh"]}（{m["prefix"]}，{len(rows)} 筆）',
            '',
            f'範圍：{m["scope"]}。',
            '',
        ]
        out += _table(
            (
                '編號',
                '中文名稱',
                '英文名稱',
                '角色',
                '形狀',
                '位置',
                '部位',
                '庫別',
                '結構系統',
                '常用材料（字典原文）',
                '對到的材料類別',
            ),
            [
                (
                    c['code'] + ('＊' if 'review' in c or 'libraryReview' in c else ''),
                    c['zh'],
                    c['en'],
                    label['role'][c['role']],
                    cell(c, 'geometry'),
                    cell(c, 'visibility'),
                    zone[c['zone']],
                    shelf[c['shelf']],
                    system[c['system']],
                    c['commonMaterialsText'],
                    '、'.join(classes[x]['zh'] for x in c['commonMaterials']) or DASH,
                )
                for c in rows
            ],
        )

    # ── 材料類別
    used = {x for c in components for x in c['commonMaterials']}
    unused = [m['zh'] for m in material_classes if m['id'] not in used]
    out += [
        '',
        f'## 材料類別（{len(material_classes)} 個）',
        '',
        '這一層只分類別。厚度、幅寬、計價單位這些規格屬於下一層的「材料規格」，'
        '會請設計顧問提供代表值，不由開發者自己填。',
        '',
    ]
    groups = {g['id']: g['zh'] for g in material_groups}
    out += _table(
        ('分組', '類別', '英文', '縮寫', '常見應用', '字典章節'),
        [
            (
                groups[m['group']],
                m['zh'],
                m['en'],
                m.get('abbr', DASH),
                m['uses'],
                '、'.join(m['sections']) or '（補）',
            )
            for m in material_classes
        ],
    )
    out += ['', f'字典材料表有列、但零件表的常用材料沒有提到的類別：{"、".join(unused)}。']

    # ── 舊版零件代號對照
    out += [
        '',
        f'## 舊版零件代號對照（{len(legacy)} 個）',
        '',
        '舊版程式搬到 `legacy/` 之後不再更新，這張表只用來對照。',
        '',
    ]
    out += _table(
        ('舊代號', '舊版名稱', '對到', '相符程度', '說明'),
        [
            (
                f'`{a["legacy"]}`',
                f'{a["zh"]}（{a["en"]}）',
                name(a['code']) if a['code'] else DASH,
                MATCH[a['match']],
                a.get('note', ''),
            )
            for a in legacy
        ],
    )
    out += _categories_section(files, by_code, classes)
    return '\n'.join(out) + '\n'
