"""把新蒐集的元素匯入 data/elements.json（年度流行或經典都用這支）。
用法：python3 tools/add_elements.py <新元素.json> --era 2027 [--dry-run]
新元素.json 為陣列，每筆至少 name/kind/desc，可含 recipe、needs_new_module、sources、_source（來源欄位只存進 research/，不進網頁）。
檢查：kind 合法、recipe 鍵值合法（docs/recipe-vocab.md）、名稱與說明不得含 tools/brand_blacklist.txt 的字、同名不重複匯入。"""
import json,os,re,sys,argparse,datetime
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P=lambda *a:os.path.join(ROOT,*a)
KINDS={'sole','upper','heel','toe','lacing','material','color','silhouette'}
# 與 src/ui/year-shoes.js 的 RV.p 同步（網頁套用時不會再 clamp）
PKEYS={'sh':(14,70),'sf':(12,60),'ts':(0,34),'H':(60,230),'dip':(0,40),'ot':(0,20),'lug':(0,12),'toeH':(28,66),'vampH':(44,100),'hr':(0,24)}
FENUM={'toe':{'cap','wing','bumper','none'},'heel':{'low','high','none'},'heelTab':{'tab','loop','fin'},
 'side':{'stripe','bands','swoop','wave','dwave','bolt','chevron','fan','arc','shard','lattice','window','wing','split','dots','heelwrap','none'},
 'lacing':{'std','speed','dial','zip','none'},'tread':{'flex','chevron','block','waffle','herring','hex'},'mudR':{'full','front','rear'},'last':{'std','round','square','point'},'closure':{'none','derby','oxford'},'sideGrad':{'none','fade','two','dark'},'midGrad':{'none','fade','two','tri'},
 'tpType':{'rings', 'ripple', 'lattice', 'zigzag', 'studs', 'wave', 'none', 'flow'},'tpTypeB':{'rings', 'ripple', 'lattice', 'zigzag', 'studs', 'wave', 'flow', 'same'},'msTex':{'ribs', 'dots', 'lattice', 'zigzag', 'wave', 'none', 'flow'}}  # 參數化紋路：與 src/render/tread-patterns.js 同步
FBOOL={'shield','tab','bridge','midDots','mud','saddle','clip','sock','perf','plate','airWin','cables','pods','swallow','wavePlate','saw','foxing','reflect','pocket','crash','foldTongue','strap','tabi','wideToe','split','cup','facet','rocker','halftone','stripes','brogue','moc','penny','kiltie','monk','dring','boat360','welt','gillie','laceFlat','jute','stack'}
FNUM={'cage':(0,6),'flow':(0,5),'sideLayers':(0,4),'sockH':(8,40),'eyelets':(3,11)}
FNUM.update({'tpPitch': (6, 30), 'tpAmp': (0, 40), 'tpFreq': (0.02, 0.2), 'tpWarp': (0, 1), 'tpAngle': (-45, 45), 'tpSeed': (1, 999), 'tpW': (0.6, 8), 'tpPress': (0, 1), 'tpSplit': (200, 470), 'tpPitchB': (6, 30), 'msPitch': (3, 16), 'msAmp': (0, 10), 'msFreq': (0.03, 0.4), 'msW': (0.3, 4), 'msPress': (0, 1)})  # 參數化紋路的數值範圍：與 src/render/tread-patterns.js 的 TREAD_RANGE 同步
PARTS={'upper','tongue','toe','side','heel','mud','midsole','midsole2','outsole','lining','collar','eyestay','laces','tab','accent','strap','gore','cage','saddle','clip'}
TEX={'knit','mesh','suede','nylon','leather','tpu','eva','rubber','metal','pellet','wool','jute'}
def check_recipe(r):
    errs=[]
    for k,v in (r.get('p') or {}).items():
        if k not in PKEYS or isinstance(v,bool) or not isinstance(v,(int,float)) or not PKEYS[k][0]<=v<=PKEYS[k][1]: errs.append(f'p.{k}={v}')
    for k,v in (r.get('f') or {}).items():
        if k in FENUM: ok=v in FENUM[k]
        elif k in FBOOL: ok=isinstance(v,bool)
        elif k in FNUM: ok=isinstance(v,(int,float)) and not isinstance(v,bool) and FNUM[k][0]<=v<=FNUM[k][1]
        else: ok=False
        if not ok: errs.append(f'f.{k}={v}')
    for part,v in (r.get('tex') or {}).items():
        if part not in PARTS or not (isinstance(v,list) and v and v[0] in TEX): errs.append(f'tex.{part}')
    for part,v in (r.get('colors') or {}).items():
        if part not in PARTS or not re.fullmatch(r'#[0-9A-Fa-f]{6}',str((v or {}).get('hex',''))): errs.append(f'colors.{part}')
    if 'prof' in r:
        o=r['prof'];ok=lambda a:isinstance(a,list) and 5<=len(a)<=81 and all(isinstance(v,(int,float)) and not isinstance(v,bool) and 0<=v<=300 for v in a)
        if not (isinstance(o,dict) and isinstance(o.get('hx'),(int,float)) and 0<=o['hx']<=56 and ok(o.get('st')) and ok(o.get('bt')) and ok(o.get('top')) and all(k not in o or ok(o[k]) for k in ('w','sw'))): errs.append('prof')
    for k in r:
        if k not in ('p','f','tex','colors','prof'): errs.append(f'未知鍵 {k}')
    return errs
def main():
    ap=argparse.ArgumentParser();ap.add_argument('src');ap.add_argument('--era',required=True);ap.add_argument('--dry-run',action='store_true')
    a=ap.parse_args()
    new=json.load(open(a.src,encoding='utf-8'))
    black=[w.strip().lower() for w in open(P('..','tools','brand_blacklist.txt'),encoding='utf-8') if w.strip()]
    els=json.load(open(P('data/elements.json'),encoding='utf-8'))
    names={e['name'] for e in els}
    nums=[int(m.group(1)) for e in els for m in [re.match(r'el(\d+)$',e['id'])] if m]
    nxt=max(nums+[0])+1
    added,skipped,problems=[],[],[]
    for x in new:
        txt=(x.get('name','')+' '+x.get('desc','')).lower()
        hit=[w for w in black if w in txt]
        if hit: problems.append(f"{x.get('name')}：含品牌字 {hit}");continue
        if x.get('kind') not in KINDS: problems.append(f"{x.get('name')}：kind 不合法 {x.get('kind')}");continue
        if x['name'] in names: skipped.append(x['name']);continue
        rec=x.get('recipe')
        if rec:
            e=check_recipe(rec)
            if e: problems.append(f"{x['name']}：recipe 不合法 {e}（整筆略過，修正後重跑）");continue
        item={'id':f'el{nxt:03d}','ids':[f'el{nxt:03d}'],'name':x['name'],'desc':x.get('desc',''),'kind':x['kind'],'era':str(a.era)}
        if rec: item['recipe']=rec
        els.append(item);names.add(x['name']);added.append(item);nxt+=1
    print(f"新增 {len(added)}（其中可套用 {sum(1 for i in added if 'recipe' in i)}）、重複略過 {len(skipped)}、有問題 {len(problems)}")
    for p_ in problems: print('  ⚠',p_)
    if a.dry_run or problems and not added: return 1 if problems else 0
    tmp=P('data/elements.json.tmp')
    with open(tmp,'w',encoding='utf-8') as fh: json.dump(els,fh,ensure_ascii=False,indent=1)
    os.replace(tmp,P('data/elements.json'))
    os.makedirs(P('research'),exist_ok=True)
    stamp=datetime.date.today().isoformat()
    json.dump(new,open(P('research',f'elements_{a.era}_{stamp}.json'),'w',encoding='utf-8'),ensure_ascii=False,indent=1)
    return 1 if problems else 0
if __name__=='__main__': sys.exit(main())
