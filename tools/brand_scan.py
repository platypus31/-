"""發佈前的品牌名掃描：掃 dist/artifact.html 的文字內容（剔除圖片 base64），命中黑名單就 exit 1。
用法：python3 tools/brand_scan.py [檔案]"""
import os,re,sys
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
src=sys.argv[1] if len(sys.argv)>1 else os.path.join(ROOT,'dist','artifact.html')
s=open(src,encoding='utf-8').read()
s=re.sub(r'data:[a-z]+/[a-z0-9.+-]+;base64,[A-Za-z0-9+/=]+','',s).lower()
hits={}
for w in open(os.path.join(ROOT,'tools','brand_blacklist.txt'),encoding='utf-8'):
    w=w.strip().lower()
    if not w: continue
    pat=r'(?<![a-z])'+re.escape(w)+r'(?![a-z])' if re.fullmatch(r'[a-z0-9 .\-]+',w) else re.escape(w)
    n=len(re.findall(pat,s))
    if n: hits[w]=n
print('品牌名命中：',hits or '0')
sys.exit(1 if hits else 0)
