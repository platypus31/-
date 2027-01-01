"""把新元素／元件圖整理成「團隊版共用元素庫」的寫入檔（不用重新發佈網頁，團隊版即時出現）。
用法：
  python3 tools/db_push.py elements <新元素.json> --era 2027 [--dry-run]
  python3 tools/db_push.py stickers <圖1.png> [圖2.png ...] --slot side [--name 名稱] [--dry-run]
產出：research/db/<collection>/<doc_id>.json（每份是一筆文件，也是後台素材庫的備份）＋ research/db/batch_<時間>_<n>.json（每份 ≤50 筆寫入）。
再用 ArtifactData 的 batch，把 batch 檔內容當 writes 送到團隊版網址。
檢查：元素沿用 add_elements.py 的 kind／recipe 白名單與品牌黑名單；元件圖名稱掃黑名單、圖片縮到 240k 字元內。"""
import argparse,base64,datetime,hashlib,io,json,os,sys,time
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0,os.path.join(ROOT,'tools'))
import add_elements as A
OUT=os.path.join(ROOT,'research','db')
SLOTS={'side','toe','heel','lace','accent','logo','free'}
LIMIT=240000

def black():
    return [w.strip().lower() for w in open(os.path.join(ROOT,'..','tools','brand_blacklist.txt'),encoding='utf-8') if w.strip()]

def write_json(path,obj):
    os.makedirs(os.path.dirname(path),exist_ok=True)
    tmp=path+'.tmp'
    with open(tmp,'w',encoding='utf-8') as fh: json.dump(obj,fh,ensure_ascii=False,indent=1)
    os.replace(tmp,path)

def fit_image(raw):
    from PIL import Image
    im=Image.open(io.BytesIO(raw)); im.load()
    has_alpha=im.mode in ('RGBA','LA') or (im.mode=='P' and 'transparency' in im.info)
    im=im.convert('RGBA' if has_alpha else 'RGB')
    k=min(1.0,900/max(im.size))
    for _ in range(10):
        w,h=max(1,round(im.width*k)),max(1,round(im.height*k))
        buf=io.BytesIO(); t=im.resize((w,h),getattr(Image,"Resampling",Image).LANCZOS)
        if has_alpha: t.save(buf,'PNG',optimize=True); mime='image/png'
        else: t.save(buf,'JPEG',quality=85,optimize=True); mime='image/jpeg'
        url=f'data:{mime};base64,'+base64.b64encode(buf.getvalue()).decode()
        if len(url)<=LIMIT: return url,w,h
        k*=.75
    raise ValueError('圖太大，縮到很小仍超過上限')

def main():
    ap=argparse.ArgumentParser();ap.add_argument('kind',choices=['elements','stickers']);ap.add_argument('src',nargs='+')
    ap.add_argument('--era');ap.add_argument('--slot',default='free');ap.add_argument('--name');ap.add_argument('--dry-run',action='store_true')
    a=ap.parse_args(); bl=black(); docs=[]; problems=[]
    if a.kind=='elements':
        if not a.era: raise SystemExit('elements 需要 --era（年份或 classic）')
        for src in a.src:
            try: items=json.load(open(src,encoding='utf-8'))
            except Exception as e: problems.append(f'{src}：讀取失敗 {e}'); continue
            if not isinstance(items,list): problems.append(f'{src}：最外層要是陣列'); continue
            for x in items:
                if not isinstance(x,dict): problems.append(f'{src}：有一筆不是物件'); continue
                name=str(x.get('name','')).strip(); txt=(name+' '+str(x.get('desc',''))).lower()
                hit=[w for w in bl if w in txt]
                if hit: problems.append(f'{name}：含品牌字 {hit}'); continue
                if x.get('kind') not in A.KINDS: problems.append(f'{name}：kind 不合法 {x.get("kind")}'); continue
                rec=x.get('recipe')
                if rec:
                    e=A.check_recipe(rec)
                    if e: problems.append(f'{name}：recipe 不合法 {e}（整筆略過）'); continue
                if not name or len(name)>60: problems.append(f'{name!r}：名稱空白或超過 60 字'); continue
                did='ub'+hashlib.sha1(f'{a.era}|{name}'.encode()).hexdigest()[:10]
                docs.append(('els',did,{'name':name,'desc':str(x.get('desc',''))[:400],'kind':x['kind'],'era':str(a.era),'shoe':'','recipe':rec or None,'ts':int(time.time()*1000)}))
    else:
        if a.slot not in SLOTS: raise SystemExit(f'--slot 只能是 {sorted(SLOTS)}')
        for src in a.src:
            name=(a.name if a.name and len(a.src)==1 else os.path.splitext(os.path.basename(src))[0])[:60]
            hit=[w for w in bl if w in name.lower()]
            if hit: problems.append(f'{name}：名稱含品牌字 {hit}'); continue
            try: raw=open(src,'rb').read(); url,w,h=fit_image(raw)
            except Exception as e: problems.append(f'{name}：{e}'); continue
            did='stkb'+hashlib.sha1(raw).hexdigest()[:10]
            docs.append(('stk',did,{'name':name,'slot':a.slot,'w':w,'h':h,'url':url,'ts':int(time.time()*1000)}))
    # 同一張圖（元件）或同年份同名稱（元素）用同一個 id：重跑＝更新既有那筆，這裡明確提示
    for col,did,body in docs:
        f=os.path.join(OUT,col,did+'.json')
        if os.path.exists(f):
            old=json.load(open(f,encoding='utf-8'));diff=[k for k in body if k!='ts' and old.get(k)!=body[k]]
            print(f'  ↻ 更新既有一筆 {col}/{did}（{body["name"]}）'+(f'，變更欄位：{diff}' if diff else '，內容相同'))
    print(f'可寫入 {len(docs)} 筆、有問題 {len(problems)} 筆')
    for p in problems: print('  ⚠',p)
    if a.dry_run or not docs: return 1 if problems else 0
    stamp=datetime.datetime.now().strftime('%Y%m%d-%H%M%S'); writes=[]
    for col,did,body in docs:
        f=os.path.join(OUT,col,did+'.json'); write_json(f,body)
        writes.append({'op':'set','collection':col,'doc_id':did,'file_path':os.path.abspath(f)})
    for i in range(0,len(writes),50):
        n=i//50+1;bf=os.path.join(OUT,f'batch_{stamp}_{a.kind}_{n}.json')
        while os.path.exists(bf): n+=1;bf=os.path.join(OUT,f'batch_{stamp}_{a.kind}_{n}.json')  # 同一秒重跑不覆蓋
        write_json(bf,writes[i:i+50]); print('batch：',os.path.relpath(bf,ROOT))
    return 1 if problems else 0

if __name__=='__main__': sys.exit(main())
