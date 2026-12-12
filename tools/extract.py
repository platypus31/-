"""把單一網頁拆成 src/app.html（程式樣板）＋ data/*.json ＋ assets/elements/*.png。
用法：python3 tools/extract.py <網頁檔>"""
import json,sys,base64,os,re
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
src=open(sys.argv[1],encoding='utf-8').read()
CONSTS={'REFS':'data/refs.json','TRENDS':'data/trends.json','BRANDS':'data/elements.json','COMPANY':'data/company.json','BUILTIN_STK':None}
dec=json.JSONDecoder()
for sub in ('src','data','assets/elements'):
    os.makedirs(os.path.join(ROOT,sub),exist_ok=True)
for name,path in CONSTS.items():
    m=re.search(rf"const\s+{name}\s*=\s*",src)
    if not m: raise SystemExit(f"找不到 const {name}")
    i=m.end()
    obj,end=dec.raw_decode(src,i)
    src=src[:i]+f"/*@{name}*/null"+src[end:]
    if name=='BUILTIN_STK':
        man=[]
        for it in obj['items']:
            hdr,b64=it['url'].split(',',1)
            mime=(re.match(r'data:([^;]+)',hdr) or [None,'image/png'])[1]
            ext={'image/png':'png','image/jpeg':'jpg','image/webp':'webp','image/svg+xml':'svg','image/gif':'gif'}.get(mime,'bin')
            safe=re.sub(r'[^A-Za-z0-9_-]','_',str(it['id']))
            fn=safe+'.'+ext
            open(os.path.join(ROOT,'assets/elements',fn),'wb').write(base64.b64decode(b64))
            man.append({k:it[k] for k in ('id','name','slot','w','h')}|{'file':fn,'mime':mime})
        json.dump({'ver':obj['ver'],'items':man},open(os.path.join(ROOT,'assets/elements/manifest.json'),'w',encoding='utf-8'),ensure_ascii=False,indent=1)
    else:
        json.dump(obj,open(os.path.join(ROOT,path),'w',encoding='utf-8'),ensure_ascii=False,indent=1)
open(os.path.join(ROOT,'src/app.html'),'w',encoding='utf-8').write(src)
print('extracted')
