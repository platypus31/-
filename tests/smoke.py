#!/usr/bin/env python3
"""端到端冒煙測試：用無頭瀏覽器打開 dist/製鞋匠.html，確認七個類別能生成、參考鞋型能叫出 3D 爆炸圖、3D 檔能匯出。
先跑 npm run build。three.js 預設從 CDN 載入；沒有網路時設環境變數 THREE_JS 指到本機的 three.min.js（r128）。"""
import asyncio,json,os,sys,base64,tempfile
from playwright.async_api import async_playwright
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE='file://'+os.path.join(ROOT,'dist','製鞋匠.html')
THREE=open(os.environ['THREE_JS'],'rb').read() if os.environ.get('THREE_JS') else None
fails=[]
def check(ok,msg):
    print(('  ok   ' if ok else '  FAIL ')+msg)
    if not ok:fails.append(msg)
async def new_page(ctx,errs):
    pg=await ctx.new_page();pg.on('pageerror',lambda e:errs.append(str(e)))
    async def route(r):
        u=r.request.url
        if THREE and 'three.min.js' in u:await r.fulfill(body=THREE,content_type='application/javascript',headers={'Access-Control-Allow-Origin':'*'})
        elif u.startswith('http') and (THREE or 'three.min.js' not in u):await r.abort()   # 字型等外部資源不影響測試
        else:await r.continue_()
    await pg.route('**/*',route);return pg
async def main():
    async with async_playwright() as p:
        b=await p.chromium.launch(args=['--use-gl=swiftshader','--enable-unsafe-swiftshader','--ignore-gpu-blocklist'])
        ctx=await b.new_context(viewport={'width':1400,'height':950},accept_downloads=True);errs=[]
        print('1. 七個類別都能生成')
        pg=await new_page(ctx,errs);await pg.goto(PAGE);await pg.wait_for_timeout(600)
        n=await pg.evaluate("document.querySelectorAll('#cat-perf button,#cat-life button').length");check(n==7,f'類別按鈕 {n} 個')
        for i in range(n):
            await pg.evaluate(f"document.querySelectorAll('#cat-perf button,#cat-life button')[{i}].click()");await pg.wait_for_timeout(200)
            name=await pg.evaluate(f"document.querySelectorAll('#cat-perf button,#cat-life button')[{i}].textContent")
            paths=await pg.evaluate("document.querySelectorAll('#sheet svg path').length");check(paths>80,f'{name}：設計稿有 {paths} 條路徑')
        print('2. 隨機生成的鞋能開 3D 爆炸圖')
        await pg.click('#b-3d');await pg.wait_for_selector('#v3-lab span',state='attached',timeout=60000);await pg.wait_for_timeout(800)   # 等 3D 建好，不用固定秒數（慢的機器會來不及）
        check((await pg.evaluate("document.querySelector('#v3-msg').textContent"))=='','3D 預覽沒有錯誤訊息')
        await pg.click('[data-v3=ex]');await pg.wait_for_function("Array.from(document.querySelectorAll('#v3-lab span')).some(e=>!e.hidden)",timeout=30000);await pg.wait_for_timeout(1200)
        labs=await pg.evaluate("Array.from(document.querySelectorAll('#v3-lab span')).filter(e=>!e.hidden).length");check(labs>=8,f'爆炸圖零件標籤 {labs} 個')
        await pg.click('[data-v3=pat]');await pg.wait_for_selector('.v3-pat svg',timeout=30000)
        np=await pg.evaluate("document.querySelectorAll('.v3-pat svg path').length");bad=await pg.evaluate("/NaN|undefined|Infinity/.test(document.querySelector('.v3-pat').innerHTML)")
        check(np>=8 and not bad,f'紙版向量圖有 {np} 個零件外形')
        await pg.close()
        print('3. 參考鞋型能一鍵叫出，並匯出 3D 檔')
        pg=await new_page(ctx,errs);await pg.goto(PAGE);await pg.wait_for_timeout(600)
        keys=await pg.evaluate("Array.from(document.querySelectorAll('[data-q27]')).map(b=>b.dataset.q27)");check(len(keys)>=1,f'參考鞋型按鈕 {len(keys)} 個')
        await pg.close()
        for k in keys:
            pg=await new_page(ctx,errs);await pg.goto(PAGE+'#'+k);await pg.wait_for_function("Array.from(document.querySelectorAll('#v3-lab span')).some(e=>!e.hidden)",timeout=60000);await pg.wait_for_timeout(2000)
            labs=await pg.evaluate("Array.from(document.querySelectorAll('#v3-lab span')).filter(e=>!e.hidden).length");check(labs>=10,f'{k}：爆炸圖零件標籤 {labs} 個')
            try:
                async with pg.expect_download(timeout=30000) as d:await pg.click('[data-v3=gltf]')
                path=os.path.join(tempfile.mkdtemp(),k+'.gltf');await (await d.value).save_as(path);g=json.load(open(path,encoding='utf-8'))
                ok=len(base64.b64decode(g['buffers'][0]['uri'].split(',')[1]))==g['buffers'][0]['byteLength'];check(ok and len(g['meshes'])>=10,f"{k}：glTF 有 {len(g['meshes'])} 個零件")
            except Exception as e:check(False,f'{k}：匯出 3D 檔失敗（{type(e).__name__}）')
            await pg.close()
        check(not errs,f'頁面沒有 JavaScript 錯誤{"" if not errs else "："+"; ".join(errs[:3])}')
        await b.close()
    print(f'\n結果：{"全部通過" if not fails else str(len(fails))+" 項失敗"}');sys.exit(1 if fails else 0)
asyncio.run(main())
