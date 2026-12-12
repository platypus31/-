"""把 src/app.html ＋ data ＋ assets 組回網頁。
輸出：dist/artifact.html（上傳 claude.ai Artifact 用）、dist/鞋款打樣台.html（離線直接開）"""
import json,base64,os,re
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P=lambda *a:os.path.join(ROOT,*a)
js=lambda o:json.dumps(o,ensure_ascii=False,separators=(',',':')).replace('</','<\\/')
s=open(P('src/app.html'),encoding='utf-8').read()
for name,path in {'REFS':'data/refs.json','TRENDS':'data/trends.json','BRANDS':'data/elements.json','COMPANY':'data/company.json'}.items():
    s=s.replace(f"/*@{name}*/null",js(json.load(open(P(path),encoding='utf-8'))),1)
man=json.load(open(P('assets/elements/manifest.json'),encoding='utf-8'))
items=[{k:m[k] for k in ('id','name','slot','w','h')}|{'url':'data:'+m.get('mime','image/png')+';base64,'+base64.b64encode(open(P('assets/elements',os.path.basename(m['file'])),'rb').read()).decode()} for m in man['items']]
# 保持與原網頁相同的欄位順序
items=[{'id':i['id'],'name':i['name'],'slot':i['slot'],'w':i['w'],'h':i['h'],'url':i['url']} for i in items]
s=s.replace("/*@BUILTIN_STK*/null",js({'ver':man['ver'],'items':items}),1)
left=re.findall(r'/\*@[A-Za-z_]+\*/null',s)
if left: raise SystemExit(f"未替換的佔位符：{left}")
os.makedirs(P('dist'),exist_ok=True)
open(P('dist/artifact.html'),'w',encoding='utf-8').write(s)
if '</style>' not in s: raise SystemExit('src/app.html 缺少 </style>，無法產生離線版')
head,body=s.split('</style>',1)
off='<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">\n'+head+'</style>\n</head><body>'+body+'</body></html>\n'
open(P('dist/鞋款打樣台.html'),'w',encoding='utf-8').write(off)
print('built', round(len(s)/1024),'KB')
