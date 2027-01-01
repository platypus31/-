#!/usr/bin/env python3
"""資料檢查：每個元素的配方都要通過 tools/add_elements.py 的檢查，id 與名稱不能重複，名稱與說明不能命中品牌黑名單。"""
import json,os,sys
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)));sys.path.insert(0,os.path.join(ROOT,'tools'))
import add_elements as A
black=[w.strip().lower() for w in open(os.path.join(ROOT,'..','tools','brand_blacklist.txt'),encoding='utf-8') if w.strip()]
els=json.load(open(os.path.join(ROOT,'data','elements.json'),encoding='utf-8'))
bad=[];ids=set();names=set()
for e in els:
    for k in ('id','name','desc','kind','era'):
        if not e.get(k):bad.append(f"{e.get('id')} 缺 {k}")
    if e.get('id') in ids:bad.append(f"id 重複 {e['id']}")
    if e.get('name') in names:bad.append(f"名稱重複 {e['name']}")
    ids.add(e.get('id'));names.add(e.get('name'))
    if e.get('kind') not in A.KINDS:bad.append(f"{e.get('id')} kind 不合法")
    if 'recipe' in e:
        for m in A.check_recipe(e['recipe']):bad.append(f"{e['id']} {e['name']}：{m}")
    low=(e.get('name','')+' '+e.get('desc','')).lower();hit=[w for w in black if w in low]
    if hit:bad.append(f"{e['id']} 品牌名 {hit}")
print(f'元素 {len(els)} 個，問題 {len(bad)} 個')
for b in bad:print('  -',b)
sys.exit(1 if bad else 0)
