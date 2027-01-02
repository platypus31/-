# 協作方式

## 準備環境

需要三樣工具：

| 工具 | 版本 | 用來做什麼 |
|---|---|---|
| Node.js | 22.13 以上（版本寫在 `.nvmrc`） | TypeScript 這一邊、舊版網頁、專案工具 |
| Python | 3.13（版本寫在 `.python-version`） | 製成核心。釘在 3.13 是為了和 Blender 5.2 長期支援版內建的 Python 一致 |
| [uv](https://docs.astral.sh/uv/) | 0.11 以上 | 安裝 Python 的相依套件。沒有的話 `pip install uv` |

```bash
npm install     # 安裝 TypeScript 這一邊的套件
uv sync         # 建立 .venv 並安裝 Python 這一邊的套件
```

## 檢查

```bash
npm run check                  # 跑完所有檢查，最後列出哪幾項沒過
npm run check -- new python    # 只跑指定的幾組
npm run check -- --list        # 看每一組有哪些檢查、各自是什麼指令
```

| 組 | 檢查什麼 |
|---|---|
| `new` | 新架構的 TypeScript：排版、程式碼檢查（含依賴方向）、型別、測試、格式定義沒有漂移 |
| `python` | 製成核心：程式碼檢查、排版、型別、核心的匯入規則（不載入 Blender、不引用 `spikes/`）、測試、目錄資料 |
| `browser` | 製成核心在瀏覽器的 Python（Pyodide）裡：用網站要帶的那一包做出範例的成品包，和本機的結果比（門檻 1e-6 公釐），再把核心的測試跑一遍。不需要瀏覽器，約三分鐘；第一次要下載，見下面 |
| `legacy` | 舊版程式沒被弄壞：程式碼檢查、排版、測試、資料檢查，以及還能打包 |
| `site` | 打包要部署的網站（設計師試看頁與製成初稿），確認它完整、自己寫的檔不引用外部網址、第三方檔案的指紋和清單一致、沒有混進舊版的東西，並掃過品牌名 |
| `smoke` | 用瀏覽器實際操作打包好的舊版程式。要指名才跑，要先跑過 `legacy`（它會把舊版打包出來），而且要先安裝：`pip install playwright && python -m playwright install chromium` |

### 第一次要下載的第三方檔案

`browser` 與 `site` 兩組，還有 `npm run build`，都要用到瀏覽器裡的 Python 與它的套件（約 38 MB）。第一次執行時自動下載，放在 `~/.cache/shoemaker/`（換地方用環境變數 `SHOEMAKER_CACHE`），之後就用快取；要先下載好可以執行 `node tools/runtime.mjs --tests`。

- 檔名與指紋寫在 `apps/making/runtime.json`，不管從哪裡拿到、快取放了多久，用之前都重算一次，對不上就不用。
- 先從單檔的網址拿（cdn.jsdelivr.net、files.pythonhosted.org）；連不到就改下載官方的完整套件包（github.com 與 registry.npmjs.org，約 340 MB，取出需要的檔就刪掉）。解開套件包要系統有 `tar` 與 `bzip2`。
- 清單不手改。核心多依賴一個套件、或要換版本時，執行 `uv run python tools/pin_runtime.py` 重新產生，把結果一起提交。忘了的話，`python` 那一組的「網頁要帶的套件和核心的依賴一致」會列出少了哪一個。

### 在自己的電腦上看「製成初稿」

```bash
npm run build                    # 打包。第一次會下載上面說的第三方檔案
node tools/serve-site.mjs        # 印出網址；直接點兩下 index.html 開不起來
```

改了 `apps/making/` 或 `python/shoemaker/` 之後要重新打包才看得到。要從頭到尾自動走一遍，用：

```bash
node tools/try-making.mjs /某個/放截圖的資料夾
```

它用真的瀏覽器開打包好的頁面：擋下並記錄任何離開本機的連線，量時間與記憶體，把每一段截圖，再試設計有錯誤、鞋楦不在網站上、載入失敗三種情況。要機器上另外裝好 Playwright 與 Chromium，專案不依賴它們，所以不在 `npm run check` 與 CI 裡；改到這一頁時請手動跑。

檢查的清單只寫在 `tools/check.mjs`。CI 呼叫的是同一支工具，所以本機通過的，CI 也會通過；要新增檢查就加在那裡。

排版不對時：

```bash
npm run format          # TypeScript、JSON、設定檔
uv run ruff format      # Python
uv run ruff check --fix # Python 程式碼檢查裡可以自動修的
```

## 流程

1. 從 `main` 開一個分支，名稱說明在做什麼。不要直接推到 `main`。
2. 改完先跑 `npm run check`。
3. 發 PR，說明改了什麼、怎麼確認的；畫面有變就附截圖。PR 的範本在 `.github/pull_request_template.md`。
4. 另一位開發者看過再合併。CI 的檢查沒過不要合併。
5. 一個 PR 只做一件事。重構和新功能分開，審查的人才看得出行為有沒有變。
6. 做了會影響後續很多程式的決定時，在 `docs/adr/` 加一頁決策紀錄（格式見 `docs/adr/README.md`）。

第一次接手（人或 AI 助手都一樣）先看 `AGENTS.md`：從哪裡讀起、哪些線不能踩、審查時看什麼。

## 程式怎麼放

完整的說明在 `docs/ARCHITECTURE.md`。最常用到的：

| 要寫的東西 | 放哪裡 |
|---|---|
| 純數學（向量、曲線、查表） | `packages/geom/` |
| 檔案格式、對文件的操作、復原與重做 | `packages/model/` |
| 素材包、元素的插入與組合、換鞋楦 | `packages/library/` |
| 把文件畫成圖形 | `packages/draw/` |
| 畫面、滑鼠與鍵盤、存檔 | `apps/design/` |
| 網頁上的「製成初稿」：在瀏覽器裡跑製成核心 | `apps/making/`（計算的入口是 `python/shoemaker/pack/draft.py`） |
| 指令列：套用操作、產生組合 | `apps/cli/` |
| 影響尺寸的計算（偏移、攤平、面積、用量）、輸出紙版與報告 | `python/shoemaker/` |
| 要用到 Blender 才能做的事 | `blender/shoemaker_blender/` |
| 還不知道行不行、要先試的做法 | `spikes/`（實驗，附一頁結果；正式的程式不引用它） |

### 依賴方向

引用只能由外往內：應用程式可以用所有套件；`draw` 與 `library` 各自用 `model`、`geom`、`catalog`，彼此不引用；`model` 用 `geom`、`catalog`；`geom` 與 `catalog` 不依賴任何內部套件。

這條規則寫成一張表 `tools/layers.js`，程式碼檢查會照表擋下違規的引用。所以：

- **新增套件**或**讓核心套件多引用一個函式庫**之前，先改 `tools/layers.js`。審查的人看那張表的差異，就知道依賴關係變了。
- 套件之間用套件名稱引用（`@shoemaker/geom`），不用相對路徑伸進別的套件。
- 任何程式都不引用 `legacy/`。
- 應用程式（`apps/`）也登記在同一份表，寫明在哪裡執行、可以用哪些外部函式庫。

Python 這一邊有兩條，都寫在 `pyproject.toml` 的 `[tool.importlinter]`，由 `uv run lint-imports` 檢查：

- `python/shoemaker/` 不載入 `bpy` 或其他 Blender 模組。
- `python/shoemaker/` 不引用 `spikes/`。實驗裡的做法要用，就改寫成正式的程式（補上型別、說明與測試），不是引用過來。

核心可以用的函式庫寫在 `pyproject.toml` 的 `dependencies`：`numpy`、`scipy`、`shapely`、`ezdxf` 與 `jsonschema`（原因在決策紀錄 0028）。畫圖用的 `matplotlib` 只有 `spikes/` 能用；核心要再多依賴一個函式庫，先加一頁決策紀錄。

### 核心套件的規矩

`packages/*/src/` 裡的程式是「純資料進、純資料出」。程式碼檢查會擋下：

- 網頁或 Node 的環境（`window`、`document`、`process`、`fetch`、Node 內建模組）。
- 自己取亂數或時間（`Math.random`、`Date.now`、`new Date()`）。需要的話由呼叫端傳進來，同樣的輸入才永遠得到同樣的結果。
- `console`，以及空的 `catch`。錯誤要嘛處理，要嘛往外丟，不准吞掉。

另外兩條靠審查：

- 不修改傳進來的資料。要改就回傳新的。
- 影響尺寸的計算不寫在 TypeScript 這一邊，只由 `python/shoemaker/` 計算。

## 改檔案格式

檔案格式只在 TypeScript 定義一次（`packages/catalog/src/schema.ts`、`packages/model/src/`），Python 用的 JSON Schema 由它產生：

```bash
npm run schema       # 重新產生 schema/
```

把 `schema/` 的變動和定義的變動一起提交；CI 會檢查兩者一致。`schema/` 裡的檔案不要手改。

分工是：**形狀**（有哪些欄位、型別、允許的值）由 Schema 管，兩種語言讀的是同一份；**欄位之間的規則**（編號連號、引用對得上）寫成程式。目錄的規則只實作在 Python。設計檔的規則兩邊都需要，所以兩邊各實作一次，用同一批案例確認結果相同（`docs/adr/0015-diagnostics-in-both-languages-pinned-by-shared-cases.md`）。

### 改設計檔的格式

設計檔已經凍結為第 1 版（`docs/adr/0026-shoe-file-v1.md`）。凍結的意思是外面已經可能有人存了檔，所以**每次變更都要加版本號並附升級**，舊檔才永遠讀得進來。加一個欄位要動這幾個地方：

1. 形狀：`packages/model/src/shoe.ts`、`network.ts` 或 `details.ts`。
2. 標準寫法：`packages/model/src/canonical.ts`（欄位的順序定義在這裡，漏了的話存檔會丟掉這個欄位）。
3. 版本與升級：`packages/model/src/constants.ts` 的 `SHOE_VERSION` 加一，在 `packages/model/src/upgrade.ts` 與 `python/shoemaker/shoe/upgrade.py` 各加同一個步驟。升級只補上新東西，不修理壞掉的檔。
4. 升級的案例：在 `fixtures/shoe/upgrade/` 放成對的檔（`<名稱>.v<舊版本>.shoe.json` 與現在這一版），兩種語言都會測「舊檔讀進來再寫出去，和新檔逐位元組相同」。
5. 範例檔：讓 `fixtures/shoe/valid/toe-cap.shoe.json` 用到新欄位，「讀進來再寫回去一個字都不變」的測試才檢查得到它。
6. `npm run schema`，把 `schema/` 的變動一起提交。
7. 規格：`docs/spec/shoe-file.md`，包括「版本與升級」的版本表。

加一種診斷：

1. `packages/model/src/diagnostics.ts`：清單加一筆（代號、嚴重程度、說明），並實作規則。
2. `python/shoemaker/shoe/check.py`：實作同一條規則，報告的順序要和 TypeScript 一樣。
3. `fixtures/shoe/cases/diagnostics.json`：至少加一個會得到它的案例。預期的結果請自己推，不要把程式的輸出貼上去。
4. `npm run schema`（診斷清單是產生出來的），並更新規格的診斷表。

加一種操作：形狀與實作在 `packages/model/src/operations.ts`；測試放 `packages/model/tests/operations.test.ts`，用裡面的 `done()`，它會順便檢查復原與重做。

案例檔的寫法見 `fixtures/README.md`。

## 改目錄（零件、材料、鞋款）

照 `docs/spec/catalog.md` 最後一節的步驟。檢查與重新產生審核清單：

```bash
uv run shoemaker catalog check
uv run shoemaker catalog review
uv run shoemaker library check data/library/starter   # 起始素材包
uv run shoemaker library overview   # 重新產生 docs/library-overview.md（由目錄與起始素材包產生，不要手改）
```

## 改鞋底套件

格式定義在 `packages/model/src/sole.ts`，規格在 `docs/spec/sole-package.md`；還是草稿（第 0 版），改格式時照「改檔案格式」，把示範套件重新產生：

```bash
uv run python tools/make_demo_sole.py       # 重新產生 data/soles/demo-c-road/（不要手改）
npm run example                             # 指紋變了，引用它的範例設計檔要跟著換
uv run shoemaker sole check data/soles/demo-c-road
```

## 檢查設計檔

```bash
uv run shoemaker shoe check 某個檔.shoe.json
```

形狀不對、或有「錯誤」等級的診斷時以 1 結束；只有警告時以 0 結束。

## 舊版程式

`legacy/` 已經凍結：只修錯誤、維持它能繼續打包，不加功能、不重構。它不再上架（`docs/adr/0025-site-is-the-preview-page-only.md`），要用的人在自己的電腦上打包：`npm run build --workspace @shoemaker/legacy`。說明見 `legacy/README.md`。

## 設計顧問與版師

不需要用 git。看到不對的地方，在 GitHub 的 Issues 開一則回饋，寫下：

- 在哪一雙鞋、哪個畫面或哪一份輸出（五面圖、紙版、零件表）
- 哪裡不對，實際上應該是什麼樣子
- 方便的話附一張截圖或照片

零件目錄的名稱與分類，請直接在 `docs/catalog-review.md` 上標記（印出來寫、或在 Issue 裡引用編號都可以）。

## 素材與私有資料

- 新增通用素材前先讀 `README.md` 的「素材規則」。`tools/brand_scan.py` 會掃過每個檔案，命中 `tools/brand_blacklist.txt` 就失敗。
- 真實鞋楦、供應商資料、參考照片放在 `private/`，這個資料夾不會被 git 收進來。
- 鞋楦與 CAD 的 3D 檔（`.stl`、`.obj`、`.step` 等）預設不會被收進來；只有 `data/lasts/`、`fixtures/`、`spikes/` 底下自己做的示範檔例外。

### 私有資料要公開時：先去識別化

`private/` 只存在各自的電腦或工作環境，不會備份。之後用得到的內容，去識別化之後可以放進專案（專案擁有者的決定，第一批是 `docs/design-sheet-format.md` 與素材庫裡整理自設計稿的卡片）。去識別化是「逐筆由人改寫」，不是用程式把某些字換掉：

| 一定要拿掉 | 換成什麼 |
|---|---|
| 廠商名稱、料號、材料的品名與廠牌 | 通用的材料名稱與目錄的材料類別 |
| 品牌、鞋款、系列的名稱，季節與年份，內部編號，楦頭與大底的代號 | 不寫；需要分類時用目錄的鞋款代號 |
| 色號、公司內部的顏色叫法 | 不寫，或只留通用的顏色名稱 |
| 人名與聯絡方式 | 不寫 |
| 逐張、逐筆對得回原件的內容 | 只留跨件的統計與通用的寫法 |

不能去識別化的東西不進專案：原稿與參考照片（圖上有標誌與別人的產品）、真實鞋楦與鞋底的 3D 檔、供應商的報價與材料表。

提交前：改寫後的檔案跑過 `tools/brand_scan.py`，圖要由人看過（文字掃描擋不住圖形），並在 PR 裡請另一個人再看一次。
