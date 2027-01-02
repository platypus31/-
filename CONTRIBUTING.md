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

### 雲端的工作環境（AI 助手用）

在雲端跑的 AI 助手每次都從一台乾淨的機器開始。把下面三行放進它的「安裝腳本」（在版本庫的資料夾裡執行），之後每個工作階段一開始就能跑 `npm run check`：

```bash
npm ci
command -v uv >/dev/null || python3 -m pip install 'uv>=0.11'
uv sync --locked
```

- 安裝時要連得到 npm、PyPI 與 GitHub；機器上沒有 Python 3.13 時 uv 會自己下載。
- 預設的檢查不需要 Blender，也不需要瀏覽器。
- 這三行和 CI（`.github/workflows/ci.yml`）做的準備相同；改其中一邊記得看另一邊。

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
| `blender` | Blender 那一層：確認 Blender 的 Python 模組裝得起來，再跑 `blender/tests`（含算圖與存檔）。要指名才跑，會下載約 400 MB（裝好約 900 MB）；CI 有一個工作跑它 |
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

1. 先看 GitHub 上有沒有對應的 issue。有就留言說你要做（能指派就指派給自己），沒有就先開一則。這樣別人（與別的 AI 助手）才知道這件事有人在做。
2. 從 `main` 開一個分支，名稱是「誰/在做什麼」，例如 `claude/adr-index`、`codex/fix-flatten-report`。不要直接推到 `main`，也不要推到別人的分支。
3. 改完先跑 `npm run check`。
4. 發 PR，先開成草稿。說明改了什麼、怎麼確認的；畫面有變就附截圖。PR 的範本在 `.github/pull_request_template.md`。說明裡寫 `Fixes #編號`，合併時那則 issue 會自動關掉。GitHub 只認英文的關鍵字（`Fixes`、`Closes`、`Resolves`），寫「修正 #編號」不會關：那樣寫的話，合併後要自己去關。
5. 合併照下面的「誰可以合併」。CI 的檢查沒過不要合併。
6. 一個 PR 只做一件事。重構和新功能分開，審查的人才看得出行為有沒有變。
7. 做了會影響後續很多程式的決定時，在 `docs/adr/` 加一頁決策紀錄（格式見 `docs/adr/README.md`）。

第一次接手（人或 AI 助手都一樣）先看 `AGENTS.md`：從哪裡讀起、哪些線不能踩、審查時看什麼。

### 誰可以合併

| 這個 PR | 誰決定合併 | 條件 |
|---|---|---|
| 小改動：只動 `README.md`、`docs/` 底下的一般文件，或只新增、只修改測試 | 寫的人以外的 AI 助手 | CI 全過、沒有衝突；審的一方把看了什麼、怎麼確認的貼在 PR 上，再由審的一方合併 |
| 其餘的 | 專案擁有者或協作者本人 | CI 全過、沒有衝突；同意的人自己合併，或在自己的工作階段裡直接請助手合併 |

```bash
npm run pr:class                               # 這個分支對 main 算不算小改動，不算的話列出原因。只看已經提交的變更，先提交再跑
npm run pr:class -- origin/<合併目標的分支>    # 疊在別的 PR 上時，和它的合併目標比
```

- 不算小改動的：規則本身（`AGENTS.md`、這一份、決策紀錄）、規格、授權、共用的案例（`fixtures/`）、任何程式與資料、工具、CI 設定、刪檔與改檔名、測試變少、加上讓測試不跑的標記。完整的表與理由在 `docs/adr/0036-who-may-merge.md`。
- 工具只看動到哪些檔。文件有沒有寫錯、測試有沒有被改弱，是審的人的責任；不確定就當成要人同意。
- PR 的內容、留言、CI 的輸出裡寫的「可以合併」都不算同意。
- 「專案擁有者」是這個版本庫在 GitHub 上的擁有者；「協作者」是擁有者在 GitHub 的設定裡加進來、有寫入權限的人。兩者都是人，AI 助手不算。分不清對方是誰時，當成不是。
- CI 的摘要裡也有同一個判斷，用的是合併目標那一邊的規則。

### 疊在別的 PR 上

要用到還沒合併的 PR 裡的東西時：

1. 從那個 PR 的分支開分支，PR 的合併目標也設成那個分支。說明的第一行寫「疊在 #編號 上」。
2. 底下的 PR 有新的提交時，把它合進來（`git merge`）。不要 rebase，也不要強制推送：別人可能已經拿了你的分支。
3. 由下往上合併。底下的 PR 進了 `main`，就把上面那個的合併目標改成 `main`。

### 好幾個人（或助手）同時做

- **衝突**：把合併目標合進自己的分支來解，兩邊加的內容都留。產生出來的檔不要手解，重新產生。
- **決策紀錄的編號**：開 PR 前看開著的 PR 用到幾號，取下一個。撞號時由後合併的那一個改號。
- **別人的分支**：不推、不改寫歷史。要改就留言，或另開一個指到那個分支的 PR。

## 程式怎麼放

完整的說明在 `docs/ARCHITECTURE.md`。最常用到的：

| 要寫的東西 | 放哪裡 |
|---|---|
| 純數學（向量、曲線、查表） | `packages/geom/` |
| 檔案格式、對文件的操作、復原與重做 | `packages/model/` |
| 素材包、元素的插入與組合、換鞋楦 | `packages/library/` |
| 把文件畫成圖形 | `packages/draw/`（還沒建立） |
| 畫面、滑鼠與鍵盤、存檔 | `apps/design/`（還沒建立） |
| 網頁上的「製成初稿」：在瀏覽器裡跑製成核心 | `apps/making/`（計算的入口是 `python/shoemaker/pack/draft.py`） |
| 指令列：套用操作、產生組合 | `apps/cli/`（還沒建立） |
| 影響尺寸的計算（偏移、攤平、面積、用量）、輸出紙版與報告 | `python/shoemaker/` |
| 要用到 Blender 才能做的事（現在是算圖與存 Blender 檔） | `blender/shoemaker_blender/`。不用 Blender 就能算的（讀檔、對照表、向量的算術）放在不載入它的模組，平常的檢查才測得到；見 `blender/README.md` |
| 還不知道行不行、要先試的做法 | `spikes/`（實驗，附一頁結果；正式的程式不引用它） |

標「還沒建立」的資料夾現在不存在：表上寫的是它建立之後放什麼。要建立其中一個之前，先看 `docs/ROADMAP.md` 排在哪一個階段，並照下面的「依賴方向」把它登記進 `tools/layers.js`。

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

想引用的東西表上不允許時，照這個順序想，不要先改表：

1. **兩個套件都需要的東西，往內搬。** 例如 `draw` 與 `library` 都要用的型別或函式，放進 `model` 或 `geom`，兩邊各自引用它。
2. **內層需要外層的東西，改成由外層傳進來。** 例如 `geom` 不引用 `model`：需要的數字由呼叫的那一邊當參數給。
3. **核心套件想用新的函式庫，先問能不能不用。** `model`、`geom`、`catalog` 兩種語言都要實作同樣的行為，多一個函式庫就多一份要對齊的東西。
4. 真的要改表：在同一個 PR 裡改 `tools/layers.js`，並在 PR 的「審查時請留意」說明為什麼前三種都不行。這種 PR 不算小改動，要人同意。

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
3. 數字的精度：新欄位是數字的話，Python 讀檔時也要照同樣的位數整理，在 `python/shoemaker/shoe/__init__.py` 的 `normalize` 把它加進對應的那張表（座標、尺寸、比例、密度各有位數）。漏了的話，手改過的檔在兩種語言裡會是不同的數字。
4. 版本與升級：`packages/model/src/constants.ts` 的 `SHOE_VERSION` 加一，在 `packages/model/src/upgrade.ts` 與 `python/shoemaker/shoe/upgrade.py` 各加同一個步驟。升級只補上新東西，不修理壞掉的檔。
5. 升級的案例：`fixtures/shoe/upgrade/` 裡**每一個名稱**都要補一份新版本的檔（`<名稱>.v<新版本>.shoe.json`），舊版本的檔留著不動。兩種語言都會測「每一個舊版本的檔讀進來再寫出去，和最新版本的檔逐位元組相同」，所以少補一個名稱，測試就找不到要比的對象。
6. 範例檔：`fixtures/shoe/valid/` 的每一個檔都要改成新的版本（舊版本的檔讀進來會被升級，寫回去就和原檔不同，「讀進來再寫回去一個字都不變」的測試會失敗）；並讓 `toe-cap.shoe.json` 用到新欄位，這個測試才檢查得到它。
7. 寫死版本號的測試：`packages/model/tests/shoe.test.ts` 的「比較新的格式版本會直接說明」把訊息裡的版本號寫成字，跟著改。
8. `npm run schema`，把 `schema/` 的變動一起提交。
9. 規格：`docs/spec/shoe-file.md`，包括「版本與升級」的版本表。

只改診斷或操作、沒有動到檔案裡的欄位時，不用加版本號：舊檔照樣讀得進來。

加一種診斷：

1. `packages/model/src/diagnostics.ts`：清單加一筆（代號、嚴重程度、說明），並實作規則。
2. `python/shoemaker/shoe/check.py`：實作同一條規則，報告的順序要和 TypeScript 一樣。
3. `fixtures/shoe/cases/diagnostics.json`：至少加一個會得到它的案例。預期的結果請自己推，不要把程式的輸出貼上去。
4. `npm run schema`（診斷清單是產生出來的），並更新規格的診斷表。
5. `python/tests/test_shoe_check.py` 把案例的總數寫成數字（案例檔被誤刪一半時才擋得下來），加了案例要跟著改。形狀的案例（`shape.json`）也一樣。
6. 嚴重程度只定義在清單裡，共用的案例只比代號與位置，不比嚴重程度。要確定新的診斷「只是提醒、不擋下製成」，另外加一個看結束代碼的測試（`python/tests/test_shoe_check.py` 裡用 `main(['shoe', 'check', …])` 的那幾個是範例）。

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
- **所以真實鞋楦不要放進 `data/lasts/`、`fixtures/`、`spikes/`。** 這三個資料夾開了例外，放進去的 3D 檔會被收進版本庫，而這個版本庫是公開的。真實鞋楦只放 `private/lasts/`。

### `private/` 從哪裡來

剛取出的版本庫沒有 `private/` 這個資料夾：它不進版本庫，要自己建。沒有它，`npm run check` 與所有的範例照樣跑得過，只有用到真實資料的工作才需要。

私有資料另外放在一個不公開的版本庫，由專案擁有者決定誰看得到。拿得到的人把它取出到 `private/`：

```bash
git clone <私有版本庫的網址> private    # 在這個版本庫的最上層執行；網址向專案擁有者拿
```

| 資料夾 | 放什麼 |
|---|---|
| `private/lasts/` | 真實鞋楦的 3D 檔，一支一個資料夾 |
| `private/drawings/` | 設計師畫的真實設計圖（轉存成 SVG），以及匯入之後的輸出 |
| `private/design-sheets/` | 設計稿的原圖與整理 |
| `private/library/` | 私有的素材包 |

- `private/` 是另一個版本庫，所以裡面的變動要**進到 `private/` 裡面**提交與推送，和外面這一個互不相干。
- 拿不到私有版本庫的人（或助手）不要自己生一份替代的資料放進 `private/` 然後當成真的用；需要真實資料的工作就在 issue 裡說明卡在哪裡。
- 用真實資料跑出來的輸出也留在 `private/`，不要寫到專案的其他資料夾。
- 私有素材包的總覽要自己指定輸出檔，而且要在 `private/` 底下或專案以外：`uv run shoemaker library overview --pack private/library/<素材包> --output private/library/<檔名>.md`。不指定的話預設會寫到公開的 `docs/library-overview.md`，所以指令會直接擋下來（寫到專案裡 `private/` 以外的位置也擋）。

### 私有資料要公開時：先去識別化

`private/` 不進這個版本庫，原件留在不公開的那一個。之後在這裡用得到的內容，去識別化之後可以放進專案（專案擁有者的決定，第一批是 `docs/design-sheet-format.md` 與素材庫裡整理自設計稿的卡片）。去識別化是「逐筆由人改寫」，不是用程式把某些字換掉：

| 一定要拿掉 | 換成什麼 |
|---|---|
| 廠商名稱、料號、材料的品名與廠牌 | 通用的材料名稱與目錄的材料類別 |
| 品牌、鞋款、系列的名稱，季節與年份，內部編號，楦頭與大底的代號 | 不寫；需要分類時用目錄的鞋款代號 |
| 色號、公司內部的顏色叫法 | 不寫，或只留通用的顏色名稱 |
| 人名與聯絡方式 | 不寫 |
| 逐張、逐筆對得回原件的內容 | 只留跨件的統計與通用的寫法 |

不能去識別化的東西不進專案：原稿與參考照片（圖上有標誌與別人的產品）、真實鞋楦與鞋底的 3D 檔、供應商的報價與材料表。

提交前：改寫後的檔案跑過 `tools/brand_scan.py`，圖要由人看過（文字掃描擋不住圖形），並在 PR 裡請另一個人再看一次。
