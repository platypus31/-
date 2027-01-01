#!/usr/bin/env python3
"""由 data/catalog/ 產生給設計顧問確認的審核清單 docs/catalog-review.md。

用法：python3 tools/catalog_review.py           # 重新產生
      python3 tools/catalog_review.py --check   # 只檢查檔案是不是最新的，不是就以 1 結束

清單的內容全部來自目錄資料；要改清單，請改資料後重新產生，不要直接改清單。
"""

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATALOG = os.path.join(ROOT, 'data', 'catalog')
OUTPUT = os.path.join(ROOT, 'docs', 'catalog-review.md')

MATCH = {'exact': '相同', 'close': '相近', 'none': '沒有對應'}
DASH = '—'


def load(name):
    with open(os.path.join(CATALOG, name), encoding='utf-8') as f:
        return json.load(f)


def table(header, rows):
    lines = ['| ' + ' | '.join(header) + ' |', '|' + '|'.join(['---'] * len(header)) + '|']
    for row in rows:
        lines.append('| ' + ' | '.join(str(cell).replace('|', '／') for cell in row) + ' |')
    return lines


def build():
    manifest = load('catalog.json')
    data = load('components.json')
    materials = load('material-classes.json')
    legacy = load('legacy-aliases.json')['aliases']

    modules = data['modules']
    components = data['components']
    by_code = {c['code']: c for c in components}
    by_prefix = {m['prefix']: m for m in modules}
    by_letter = {m['id']: m for m in modules}
    classes = {m['id']: m for m in materials['classes']}
    label = {field: {e['id']: e['zh'] for e in entries} for field, entries in manifest['vocab'].items()}

    def name(code):
        return f"{code} {by_code[code]['zh']}"

    def classification(c):
        parts = [label['role'][c['role']]]
        if c['geometry'] != 'none':
            parts.append(label['geometry'][c['geometry']])
        if c['visibility'] != 'none':
            parts.append(label['visibility'][c['visibility']])
        return '、'.join(parts)

    def cell(c, field):
        return DASH if c[field] == 'none' else label[field][c[field]]

    status = {'draft': '草稿', 'released': '已發布'}[manifest['status']]
    out = [
        '# 零件目錄審核清單',
        '',
        '> 這份清單由 `tools/catalog_review.py` 依 `data/catalog/` 的資料產生。'
        '請不要直接修改這個檔案；要改內容，請改資料後重新產生。',
        '',
        f"目錄版本 {manifest['version']}，狀態：{status}。"
        '來源是〈鞋類大部分解、細部分解與常用材料字典〉v1.0（`docs/shoe-breakdown-dictionary.md`）。'
        '設計顧問確認之前，這些編號不會印到任何輸出。',
        '',
        '## 請確認什麼',
        '',
        '1. 每個零件的中文與英文名稱，是不是廠內慣用的叫法。',
        '2. 每個零件的三個分類對不對（意思見下表）。',
        '3. 「需要特別確認的問題」裡的每一題。',
        '',
        '分類是用來決定程式怎麼處理一個條目：會不會出紙版、在 3D 裡長什麼樣、要不要列進零件表。',
        '這裡填的是一般情況；個別鞋款可以有不同做法。',
        '',
    ]
    vocab_rows = []
    for field, title in (('role', '角色'), ('geometry', '形狀'), ('visibility', '位置')):
        for entry in manifest['vocab'][field]:
            vocab_rows.append((title, entry['zh'], entry['desc']))
    out += table(('分類', '值', '意思'), vocab_rows)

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
    out += table(
        ('保留的編號', '名稱', '併入的另一處', '說明'),
        [
            (
                c['code'],
                f"{c['zh']}（{c['en']}）",
                f"{by_letter[a['module']]['id']}. {by_letter[a['module']]['zh']}：{a['zh']}（{a['en']}）",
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
        + '、'.join(f"{code} 是{by_code[code]['zh']}" for code in pinned)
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
    out += table(
        ('編號', '名稱', '目前的分類', '想請你確認的事'),
        [(c['code'], f"{c['zh']}（{c['en']}）", classification(c), c['review']) for c in unsure],
    )

    not_parts = [c for c in components if c['role'] != 'part']
    out += [
        '',
        f'### 四、不算零件的條目（{len(not_parts)} 筆）',
        '',
        '字典有些條目不是成品裡獨立的一件。它們不出紙版，在 3D 裡也不會各自成形。',
        '',
    ]
    out += table(
        ('編號', '名稱', '角色', '掛在哪個零件上'),
        [
            (c['code'], f"{c['zh']}（{c['en']}）", label['role'][c['role']], '、'.join(name(h) for h in c.get('host', [])) or DASH)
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
    out += table(('編號', '名稱', '是哪一筆的細分'), [(c['code'], c['zh'], name(c['parent'])) for c in children])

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
    out += table(('舊版名稱', '英文', '說明'), [(a['zh'], a['en'], a.get('note', '')) for a in missing])

    added = [m for m in materials['classes'] if not m['sections']]
    added_groups = [g for g in materials['groups'] if 'section' not in g]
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
    out += table(('類別', '英文', '用到的零件'), added_rows)
    for g in added_groups:
        members = '、'.join(m['zh'] for m in materials['classes'] if m['group'] == g['id'])
        out += ['', f"另外，字典第 11 章的材料總表沒有皮革類，所以加了一個分組「{g['zh']}」，放第 2.1 節的{members}。"]

    safety = [c for c in components if c.get('safety')]
    out += [
        '',
        f'### 八、牽涉安全標準的零件（{len(safety)} 筆）',
        '',
        '下列零件屬於工作鞋或安全鞋的防護功能。用到它們的輸出會加註「不代表符合任何安全標準」；'
        '實際規格要依目標市場的法規與認證。',
        '',
    ]
    out += table(('編號', '名稱'), [(c['code'], f"{c['zh']}（{c['en']}）") for c in safety])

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
        out += ['', f"### {m['id']}. {m['zh']}（{m['prefix']}，{len(rows)} 筆）", '', f"範圍：{m['scope']}。", '']
        out += table(
            ('編號', '中文名稱', '英文名稱', '角色', '形狀', '位置', '常用材料（字典原文）', '對到的材料類別'),
            [
                (
                    c['code'] + ('＊' if 'review' in c else ''),
                    c['zh'],
                    c['en'],
                    label['role'][c['role']],
                    cell(c, 'geometry'),
                    cell(c, 'visibility'),
                    c['commonMaterialsText'],
                    '、'.join(classes[x]['zh'] for x in c['commonMaterials']) or DASH,
                )
                for c in rows
            ],
        )

    # ── 材料類別
    used = {x for c in components for x in c['commonMaterials']}
    unused = [m['zh'] for m in materials['classes'] if m['id'] not in used]
    out += [
        '',
        f"## 材料類別（{len(materials['classes'])} 個）",
        '',
        '這一層只分類別。厚度、幅寬、計價單位這些規格屬於下一層的「材料規格」，'
        '會請設計顧問提供代表值，不由開發者自己填。',
        '',
    ]
    groups = {g['id']: g['zh'] for g in materials['groups']}
    out += table(
        ('分組', '類別', '英文', '縮寫', '常見應用', '字典章節'),
        [
            (groups[m['group']], m['zh'], m['en'], m.get('abbr', DASH), m['uses'], '、'.join(m['sections']) or '（補）')
            for m in materials['classes']
        ],
    )
    out += ['', f"字典材料表有列、但零件表的常用材料沒有提到的類別：{'、'.join(unused)}。"]

    # ── 舊版零件代號對照
    out += [
        '',
        f'## 舊版零件代號對照（{len(legacy)} 個）',
        '',
        '舊版程式搬到 `legacy/` 之後不再更新，這張表只用來對照。',
        '',
    ]
    out += table(
        ('舊代號', '舊版名稱', '對到', '相符程度', '說明'),
        [
            (f"`{a['legacy']}`", f"{a['zh']}（{a['en']}）", name(a['code']) if a['code'] else DASH, MATCH[a['match']], a.get('note', ''))
            for a in legacy
        ],
    )
    assert set(by_prefix) == {c['code'][:2] for c in components}
    return '\n'.join(out) + '\n'


def main(argv):
    text = build()
    if '--check' in argv:
        current = open(OUTPUT, encoding='utf-8').read() if os.path.exists(OUTPUT) else ''
        if current != text:
            print('docs/catalog-review.md 和目錄資料不一致，請執行 python3 tools/catalog_review.py 重新產生')
            return 1
        print('docs/catalog-review.md 是最新的')
        return 0
    with open(OUTPUT, 'w', encoding='utf-8') as f:
        f.write(text)
    print(f'已產生 docs/catalog-review.md（{len(text.splitlines())} 行）')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
