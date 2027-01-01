"""發佈前的品牌名掃描：掃打包後的網頁和 repo 裡的原始碼、資料、文件（剔除圖片 base64），命中黑名單就 exit 1。
用法：python3 tools/brand_scan.py           # 掃 dist/artifact.html（要先 npm run build）＋原始檔
      python3 tools/brand_scan.py 檔案      # 只掃指定的檔案"""
import glob,os,re,sys
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if len(sys.argv)>1: files=[sys.argv[1]]
else:
    files=[os.path.join(ROOT,'dist','artifact.html'),os.path.join(ROOT,'index.html')]
    for pat in ('src/**/*','data/**/*.json','assets/**/*.json','docs/**/*.md','*.md','tests/**/*.py','tests/**/*.js','tools/*.py','.github/**/*'):
        files+=[f for f in glob.glob(os.path.join(ROOT,pat),recursive=True) if os.path.isfile(f)]
words=[w.strip().lower() for w in open(os.path.join(ROOT,'tools','brand_blacklist.txt'),encoding='utf-8') if w.strip()]
hits={}
for f in files:
    s=open(f,encoding='utf-8').read()
    s=re.sub(r'data:[a-z]+/[a-z0-9.+-]+;base64,[A-Za-z0-9+/=]+','',s).lower()
    for w in words:
        pat=r'(?<![a-z])'+re.escape(w)+r'(?![a-z])' if re.fullmatch(r'[a-z0-9 .\-]+',w) else re.escape(w)
        n=len(re.findall(pat,s))
        if n: hits.setdefault(os.path.relpath(f,ROOT),{})[w]=n
print(f'掃了 {len(files)} 個檔案，品牌名命中：',hits or '0')
sys.exit(1 if hits else 0)
