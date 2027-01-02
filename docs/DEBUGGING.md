# 怎麼找問題

這一頁說明拿到一則「結果不對」的回報時，怎麼重現、怎麼縮小範圍、去哪個檔改。規矩（分支、PR、不能踩的線）在 `CONTRIBUTING.md` 與 `AGENTS.md`；每一步由哪個函式做，見 `docs/ARCHITECTURE.md` 的「製成的資料怎麼流」；中文名詞在程式裡叫什麼，見 `docs/GLOSSARY.md`。

指令都在版本庫的最外層執行，先做過 `npm install` 與 `uv sync`。

## 先重現

先確認是哪一種檔出問題，用對應的檢查；都通過再做成品包。

```bash
uv run shoemaker shoe check data/examples/runner.shoe.json                        # 設計檔：形狀與診斷
uv run shoemaker shoe check --last data/lasts/demo-c data/examples/runner.shoe.json   # 再加上：綁定的是不是這支鞋楦
uv run shoemaker last check data/lasts/demo-c                                     # 鞋楦套件
uv run shoemaker sole check data/soles/demo-c-road                                # 鞋底套件
uv run shoemaker library check data/library/starter                               # 素材包；目錄用 uv run shoemaker catalog check
uv run shoemaker pack data/examples/runner.shoe.json --out out/runner             # 成品包
```

把範例檔換成回報的那一份。`out/` 不會進版本控制；`--out` 的資料夾要是空的或還不存在，重跑時換一個名字。鞋楦、鞋底不在 `data/` 裡的，用 `--last`、`--sole` 指定資料夾。真實的鞋楦與設計是私有資料，只放 `private/`，回報與測試裡都不要貼出來。

結束代碼先告訴你卡在哪一段：

| 代碼 | 意思 | 往哪裡找 |
|---|---|---|
| 0 | 做完了，可能有警告 | 結果不對的話看下面「看產出」 |
| 1 | 檢查出問題；`pack` 是設計有「錯誤」，一個檔都不寫 | 訊息最後方括號裡的代號，查下面的代號表 |
| 2 | 沒辦法執行：參數不對、檔案讀不到、鞋楦或鞋底套件讀不進來；`pack` 遇到形狀不對的設計檔也是 2（`shoe check` 是 1） | 訊息「沒辦法執行：」後面那一句，由 `python/shoemaker/cli.py` 的 `main` 印出 |

兩個容易誤會的地方：

- **`shoe check` 通過，不代表 `pack` 做得出來。** 前者只看檔案裡的引用，不算幾何；零件超出鞋楦、同一層的兩片重疊，要到製成前的診斷才看得到。
- **`last check` 通過，不代表鞋楦讀得進來。** 它只比對指紋，不看網格與地圖的內容；內容在 `python/shoemaker/last/charts.py` 的 `load` 才檢查。

## 縮小到一個零件

訊息會說是哪一個對象（例如 `parts.part_strip`）。下面這段把一個零件單獨走過每一步，看是從哪一步開始不對。改 `part` 與檔名就能用。`part_thickness` 遇到沒寫厚度的材料會丟錯誤；暫定值是 `pack` 的製成前診斷補的，不在這裡。

```bash
uv run python - <<'EOF'
from pathlib import Path
from shoemaker.assemble.stack import Assembly, part_thickness
from shoemaker.last.charts import load
from shoemaker.mesh import closed_problems
from shoemaker.pack.patterns import part_piece
from shoemaker.shoe import read_shoe
from shoemaker.shoe.regions import part_regions
from shoemaker.shoe.space import LastSpace
shoe = read_shoe(Path('data/examples/runner.shoe.json'))
space = LastSpace(load(Path('data/lasts/demo-c')), shoe)
part = 'part_strip'
print('區域（平方公釐）', {chart: region.area for chart, region in part_regions(space, part).items()})
solid = Assembly(space, part_thickness(shoe, 'cw_a')).part(part)
print('體積', solid.volume(), '破洞', closed_problems(solid.triangles))
piece = part_piece(space, part)
print('紙版', piece.name, piece.outline.max(axis=0), piece.distortion)
EOF
```

## 只跑一個測試、一組檢查

```bash
uv run pytest python/tests/test_pack_preflight.py -k overlap        # Python：名稱含 overlap 的
uv run pytest python/tests/test_shoe_check.py -k 封口               # 共用案例的名稱是中文，也能挑
npx vitest run packages/model/tests/diagnostics.test.ts -t 封口     # TypeScript：一個檔、名稱含這幾個字
npm run check -- --list                                             # 有哪幾組、各跑什麼指令
npm run check -- python                                             # 只跑 Python 那一組
```

測試檔多半照模組命名：`python/shoemaker/pack/build.py` 的測試是 `python/tests/test_pack_build.py`。`-k` 與 `-t` 沒有對到任何測試時不會有測試失敗，所以要看最後一行真的跑了幾個。

## 看產出

成品包裡有什麼、每個數字的意思，見 `docs/spec/pack.md`。找問題時照這個順序看：

1. `README.txt`：最後的「要注意的事」列出所有警告。
2. `findings.json`：同一份清單給程式讀的版本。`findings` 每一筆有代號（`code`）、等級（`severity`）、在哪裡（`at`）、說明（`message`）；`assumptions` 是替設計補的暫定值，**厚度怪怪的先看這裡**。
3. `flatten-report.json`：每一片的變形。`flipped` 應該是 0；`edge_strain_max` 的 0.01 是 1%。包住鞋頭的大片到兩成上下是已知的，不是程式錯誤。
4. `bom.csv`：一列一樣東西，最後一欄是它在設計檔裡的代號。「估計重量」空白代表沒有密度，不是 0；「厚度暫定」是「是」代表用了暫定值。
5. `manifest.json`：用的是哪一份設計、鞋楦、鞋底、目錄、程式版本，以及每個檔的指紋。回報附上這個檔，就知道兩邊跑的是不是同一份輸入。

同一台機器上，同樣的輸入會做出逐位元組相同的檔。所以改程式前後各做一份再比對，差在哪幾個檔就是影響範圍：

```bash
uv run shoemaker pack data/examples/runner.shoe.json --out out/before
uv run shoemaker pack data/examples/runner.shoe.json --out out/after      # 改完程式再跑這一行
diff -rq out/before out/after
```

**PDF** 轉成圖來看，一片一頁：`pdftoppm -r 60 -png -f 1 -l 2 out/runner/patterns/net.pdf out/page` 把第 1 到 2 頁存成 `out/page-01.png` 這樣的檔。`pdftoppm` 是 Poppler 的工具，不在專案的相依套件裡，要自己安裝。

**DXF** 用專案已經裝好的函式庫讀回來，看圖層、片名、每一行字的位置對不對：

```bash
uv run python - <<'EOF'
import ezdxf
doc = ezdxf.readfile('out/runner/patterns/net-r2010.dxf')
print('單位（4 是公釐）', doc.units, '圖層', {item.dxf.layer for block in doc.blocks for item in block})
print('片名', [insert.dxf.name for insert in doc.modelspace().query('INSERT')])
for insert in list(doc.modelspace().query('INSERT'))[:3]:  # 前三片：每一行字在哪個圖層、寫什麼、放在哪裡
    for text in doc.blocks.get(insert.dxf.name).query('TEXT'):
        where = tuple(round(value, 2) for value in text.dxf.insert)[:2]
        print(insert.dxf.name, text.dxf.layer, repr(text.dxf.text), where, '字高', text.dxf.height)
EOF
```

字的位置是那一行的基線左端，單位公釐，相對於那一片自己的原點；字從基線往上長。兩行字的位置一樣，就是疊在一起了。專案預設的套件裡沒有繪圖函式庫，所以這裡沒有把 DXF 畫成圖的指令：要看排起來的樣子請用 CAD 或檢視軟體開，沒有的話至少照上面把數字印出來比。

**3D** 用任何支援 glTF 的檢視軟體打開 `3d/shoe.glb`，每個零件是獨立的物件。只想確認有哪些零件、對到設計檔的哪裡，不用開軟體：

```bash
uv run python - <<'EOF'
import json
from pathlib import Path
data = Path('out/runner/3d/shoe.glb').read_bytes()
for node in json.loads(data[20 : 20 + int.from_bytes(data[12:16], 'little')])['nodes']:
    print(node['name'], node.get('extras', ''))
EOF
```

`shoe.glb` 裡一片的外面、裡面、側邊各用自己的頂點（法線才是利的），所以拿它檢查「有沒有破洞」會看到假的裂縫；要查封閉，用上面「縮小到一個零件」的 `closed_problems`。

## 診斷代號在哪裡定義

**設計檔的診斷**（引用對不上、邊界沒封口……）定義在 `packages/model/src/diagnostics.ts`，產生成 `schema/shoemaker.diagnostics.json`；Python 的規則在 `python/shoemaker/shoe/check.py`，意思列在 `docs/spec/shoe-file.md` 的「診斷」。`pack` 會先跑這一份，有錯誤就停在那裡，不往下算幾何。

**成品包自己的代號**，由 `python/shoemaker/pack/` 發出。「擋下」是不出成品包，「提醒」是照做：

| 代號 | 哪個檔發出 | 擋下還是提醒 | 意思 |
|---|---|---|---|
| `no-parts`、`last-mismatch`、`colorway-missing` | `python/shoemaker/pack/preflight.py` | 擋下 | 沒有任何零件；綁定的不是這支鞋楦；沒有指名的配色方案 |
| `outside-chart`、`part-overlap-same-layer` | 同上 | 擋下 | 零件用到的線超出楦面地圖；同一層的兩片互相重疊 |
| `pattern-wraps-around` | 同上，以及 `python/shoemaker/pack/patterns.py` | 擋下 | 零件繞鞋子一整圈，攤不平 |
| `sole-unbound`、`sole-missing` | `python/shoemaker/pack/preflight.py` | 提醒 | 設計沒有引用鞋底；沒有鞋底可以用 |
| `colorway-none`、`colorway-sole-layer-unknown` | 同上 | 提醒 | 沒有任何配色方案；配色方案寫了鞋底套件沒有的一層 |
| `part-material-assumed`、`part-thickness-assumed` | 同上 | 提醒 | 沒有材料、材料沒寫厚度，用了暫定值 |
| `inner-unsupported` | 同上 | 提醒 | 還不會算這種夾層的硬件，成品包裡沒有它 |
| `detail-not-drawn` | `python/shoemaker/pack/build.py` | 提醒 | 一筆細節算不出位置，紙版與 3D 上都沒有它。訊息最後的方括號是原因的代號（定義在 `python/shoemaker/shoe/details.py` 開頭的表），用 `detail_marks(space, '細節的代號')` 單獨重現 |
| `detail-dropped`、`detail-over-edge` | 同上 | 提醒 | 孔或套結落在零件外面、零件裡放不下，沒有做；孔切到零件的邊、套結超出零件，照畫。數字來自 `DetailMarks.dropped` 與每個孔的 `over_edge` |
| `detail-not-in-3d` | 同上 | 提醒 | 位置算得出來，但做不成 3D。用 `python/shoemaker/assemble/trim.py` 的 `trim(assembly, marks, detail)` 單獨重現 |
| `detail-hole-not-cut` | 同上 | 提醒 | 孔離邊、中線或別的孔不到 `HOLE_ROOM`，沒有切成真的洞；或打了孔的零件接不起來，整片改做沒有孔的（那時訊息裡的數量是那一筆全部的孔）。規則在 `python/shoemaker/assemble/stack.py` 的 `_openings` |
| `lace-not-made` | 同上 | 提醒 | 鞋帶做不出來。訊息最後的方括號是原因：`lace-eyelets` 兩側的鞋眼不一樣多（常常是有一個被 `detail-dropped` 拿掉了）、`lace-off-last` 兩個鞋眼之間找不到鞋面；定義在 `python/shoemaker/assemble/lace.py` |
| `lace-bow-not-made` | 同上 | 提醒 | 設計要打蝴蝶結，還不會做。不是設計有錯 |
| `weight-unknown` | `python/shoemaker/pack/build.py` | 提醒 | 沒有密度，估不出重量 |
| `pattern-unsettled` | `python/shoemaker/pack/patterns.py` | 擋下 | 攤平走完最多的輪數還沒穩定。先用上面「縮小到一個零件」找出是哪一片，再看那一片的網格有沒有極細長的三角形（訊息裡會寫最後一輪還移動多少）。不要調大輪數或放寬停止的門檻讓它過：沒穩定的座標寫成紙版，尺寸是錯的 |
| `pack-name-repeated` | `python/shoemaker/pack/dxf.py` | 擋下 | 兩片的片名相同 |
| `pack-empty`、`pdf-text-not-ascii` | `python/shoemaker/pack/pdf.py` | 擋下 | 沒有任何紙版；PDF 上出現英數以外的字 |

**底層的代號**由各模組用 `CodedError` 丟出，全部是擋下。意思多半列在那個檔開頭的說明，看開頭的字就知道去哪裡找：

| 開頭 | 哪個檔 |
|---|---|
| `part-…` | `python/shoemaker/shoe/regions.py`；`part-thickness-missing` 在 `python/shoemaker/assemble/stack.py` |
| `detail-…` | `python/shoemaker/shoe/details.py` |
| `point-…`、`edge-…`、`line-…` | `python/shoemaker/shoe/space.py` |
| `sheet-…`；`inner-…`、`last-bottom-missing` | `python/shoemaker/assemble/sheet.py`；`python/shoemaker/assemble/inner.py` |
| `flatten-…`；`mesh-…` | `python/shoemaker/flatten.py`；`python/shoemaker/mesh.py` |
| `sole-…` | `python/shoemaker/sole/package.py`。`sole-package-invalid` 在讀套件時就丟，以 2 結束 |
| `last-…`、`chart-…` | `python/shoemaker/last/charts.py`。讀鞋楦時丟的以 2 結束 |

表裡沒有的代號，直接搜尋：`git grep -n "'sheet-broken'" -- python`。

## 和實驗程式對照

製成核心是從 `spikes/` 的實驗改寫來的。`spikes/parity/` 把兩邊用同一批示範資料各跑一次，比對該一樣的結果。改了網格、攤平、地圖、零件區域或疊合之後跑它：沒過代表行為和當初驗證過的不同，要嘛是改錯了，要嘛是刻意改變，後者要寫在對照程式開頭的說明裡。

```bash
uv sync --locked --group spikes
uv run --no-sync python -m spikes.parity.geometry    # 網格、攤平、楦面地圖
uv run --no-sync python -m spikes.parity.shoe        # 設計檔放到鞋楦上、零件的區域
uv run --no-sync python -m spikes.parity.assemble    # 疊合與厚度
```

最後一行說有沒有超過門檻；有就以 1 結束。這幾項不在 `npm run check` 裡，CI 只在相關的檔有變時跑（`.github/workflows/spikes.yml`）。

## 量時間

```bash
time uv run shoemaker pack data/examples/runner.shoe.json --out out/timing
uv run pytest --durations=10                       # 最慢的十個測試
uv run python -m cProfile -s cumtime -m shoemaker pack data/examples/runner.shoe.json --out out/profile | head -60
```

量的時候機器要閒：同時有別的檢查在跑，數字會大幅變動。先看 `uptime` 的負載，改之前與改之後在同一台機器各量幾次再比。`cProfile` 本身會拖慢程式，只用來看時間花在哪個函式。

## 已知的坑

- **完整檢查會移除選用的套件組。** `npm run check` 的 Python 那一組先跑 `uv sync --locked`，把環境還原成只有預設的套件，所以之後跑 `spikes/` 會說找不到 `matplotlib`。先 `uv sync --locked --group spikes`，再用 `uv run --no-sync` 執行（`--no-sync` 是不讓 uv 再動環境）。
- **產生出來的檔不能手改。** 手改的會被檢查擋下，或下次產生時被蓋掉。改來源，再重新產生：

| 檔案 | 怎麼重新產生 |
|---|---|
| `schema/` | `npm run schema` |
| `data/examples/runner.shoe.json` | `npm run example` |
| `docs/catalog-review.md` | `uv run shoemaker catalog review` |
| `docs/library-overview.md` | `uv run shoemaker library overview` |
| `fixtures/curves/cubic.json` | `uv run python fixtures/curves/make_reference.py` |
| `data/soles/demo-c-road/` | `uv run python tools/make_demo_sole.py` |
| `data/lasts/` | `uv run --no-sync python -m spikes.make_demo_lasts`（先裝 `spikes` 那一組） |

- **指紋是一串連動的。** 鞋底套件記了鞋楦的指紋，設計檔記了鞋楦與鞋底的指紋。重新產生鞋楦之後，引用它的鞋底與設計檔都要跟著換，不然會看到 `last-mismatch`、`sole-mismatch`。
- **`legacy/` 已經凍結。** 它是舊版網頁，只修錯誤；新程式不引用它。
- **文件（`*.md`）不經過排版工具。** `npm run format` 不會動它們，也不會檢查（`.prettierignore`），表格與換行要自己顧。文件裡寫的路徑由 `tools/tests/docs-paths.test.ts` 檢查，搬檔案時文件要一起改。

## 修錯的順序

1. 重現，並縮小到最小的輸入。
2. **先寫一個會失敗的測試**，跑一次確認它真的因為這個錯誤而失敗。放在對應模組的測試檔；零件類的小案例可以用 `python/tests/conftest.py` 的 `paper_last`（每個位置都手算得出來的假鞋楦）。
3. 兩種語言都有實作的規則（設計檔的形狀、診斷、升級、曲線），案例放 `fixtures/`，兩邊都跑；寫法見 `fixtures/README.md`。預期的結果自己推，不要貼程式的輸出。
4. 修到測試通過。影響尺寸的計算只改 Python。
5. 改到幾何的，再做一次成品包和改之前比對，並跑上面的對照。
6. `npm run check` 全部通過才提交。
