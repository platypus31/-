#!/usr/bin/env python3
"""重構用的輸出比對：把亂數和時間固定住，走一遍主要畫面，記下每一步的網頁內容和匯出的 3D 檔。
重構前存一份，重構後再跑一次比對，內容完全相同才算沒有改到行為。

  python3 tests/snapshot.py save   [資料夾]     # 存基準（預設 .snapshot/）
  python3 tests/snapshot.py check  [資料夾]     # 和基準比對

先跑 npm run build。three.js 預設從 CDN 載入；沒有網路時設環境變數 THREE_JS 指到本機的 three.min.js（r128）。
輸出內容和瀏覽器版本、字型有關，基準只適合在同一台機器上前後比對，不放進 repo。"""
import asyncio,hashlib,json,os,sys,tempfile
from playwright.async_api import async_playwright
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE='file://'+(os.environ.get('PAGE') or os.path.join(ROOT,'dist','製鞋匠.html'))
THREE=open(os.environ['THREE_JS'],'rb').read() if os.environ.get('THREE_JS') else None
MODE=sys.argv[1] if len(sys.argv)>1 else 'check'
DIR=sys.argv[2] if len(sys.argv)>2 else os.path.join(ROOT,'.snapshot')
INIT="""(()=>{let a=20270101;Math.random=()=>{a|=0;a=a+0x6D2B79F5|0;let t=Math.imul(a^a>>>15,1|a);t=t+Math.imul(t^t>>>7,61|t)^t;return((t^t>>>14)>>>0)/4294967296};
let n=0;const T0=1800000000000,D=Date;class F extends D{constructor(...x){if(x.length)super(...x);else super(T0)}static now(){return T0+(n++)}};window.Date=F;})()"""
BODY="(()=>{const c=document.body.cloneNode(true);c.querySelectorAll('canvas,script').forEach(e=>e.remove());c.querySelectorAll('#v3-lab span').forEach(e=>e.removeAttribute('style'));return c.innerHTML.trim()})()"   # 3D 標籤的螢幕座標跟動畫時間有關，不比
shots={}
async def new_page(ctx,errs):
    pg=await ctx.new_page();pg.on('pageerror',lambda e:errs.append(str(e)));await pg.add_init_script(INIT)
    async def route(r):
        u=r.request.url
        if THREE and 'three.min.js' in u:await r.fulfill(body=THREE,content_type='application/javascript',headers={'Access-Control-Allow-Origin':'*'})
        elif u.startswith('http') and (THREE or 'three.min.js' not in u):await r.abort()
        else:await r.continue_()
    await pg.route('**/*',route);return pg
async def main():
    async with async_playwright() as p:
        b=await p.chromium.launch(args=['--use-gl=swiftshader','--enable-unsafe-swiftshader','--ignore-gpu-blocklist'])
        ctx=await b.new_context(viewport={'width':1400,'height':950},accept_downloads=True);errs=[]
        pg=await new_page(ctx,errs);await pg.goto(PAGE);await pg.wait_for_timeout(800)
        shots['00-開啟']=await pg.evaluate(BODY)
        n=await pg.evaluate("document.querySelectorAll('#cat-perf button,#cat-life button').length")
        for i in range(n):
            await pg.evaluate(f"document.querySelectorAll('#cat-perf button,#cat-life button')[{i}].click()");await pg.wait_for_timeout(250)
            shots[f'1{i}-類別']=await pg.evaluate("document.querySelector('#sheet').innerHTML")
        tabs=await pg.evaluate("Array.from(document.querySelectorAll('[data-tab]')).map(e=>e.dataset.tab).filter((v,i,a)=>a.indexOf(v)===i)")
        for t in tabs:
            await pg.evaluate(f"(document.querySelector('button[data-tab={t}]')||document.querySelector('[data-tab={t}]')).click()");await pg.wait_for_timeout(250)
            shots[f'2-分頁-{t}']=await pg.evaluate(BODY)
        shots['3-儲存內容']=await pg.evaluate("JSON.stringify(Object.keys(localStorage).sort().map(k=>[k,localStorage.getItem(k)]))")
        await pg.close()
        pg=await new_page(ctx,errs);await pg.goto(PAGE);await pg.wait_for_timeout(600)
        keys=await pg.evaluate("Array.from(document.querySelectorAll('[data-q27]')).map(b=>b.dataset.q27)");await pg.close()
        for k in keys:
            pg=await new_page(ctx,errs);await pg.goto(PAGE+'#'+k);await pg.wait_for_timeout(6000)
            shots[f'4-{k}-頁面']=await pg.evaluate(BODY)
            async with pg.expect_download(timeout=30000) as d:await pg.click('[data-v3=gltf]')
            path=os.path.join(tempfile.mkdtemp(),k+'.gltf');await (await d.value).save_as(path);g=json.load(open(path,encoding='utf-8'))
            for nd in g.get('nodes',[]):nd.pop('translation',None)   # 零件位移跟爆炸圖動畫的時間有關，不比
            shots[f'4-{k}-3D檔']=json.dumps(g,ensure_ascii=False)
            await pg.close()
        await b.close()
        if errs:print('頁面錯誤：',errs[:3]);sys.exit(1)
asyncio.run(main())
os.makedirs(DIR,exist_ok=True)
if MODE=='save':
    for k,v in shots.items():open(os.path.join(DIR,k+'.txt'),'w',encoding='utf-8').write(v)
    print(f'已存 {len(shots)} 份基準到 {DIR}')
else:
    bad=[]
    for k,v in shots.items():
        f=os.path.join(DIR,k+'.txt')
        if not os.path.exists(f):bad.append(k+'（沒有基準）')
        elif open(f,encoding='utf-8').read()!=v:bad.append(k);open(os.path.join(DIR,k+'.new.txt'),'w',encoding='utf-8').write(v)
    print(f'比對 {len(shots)} 份：'+('全部相同' if not bad else f'{len(bad)} 份不同 → '+'、'.join(bad)))
    sys.exit(1 if bad else 0)
