# 製鞋匠 Shoe Design Sheet Bench

給鞋類設計師與版師用的工具，把「畫出一雙鞋」到「交給樣品室打樣」之間的工作分成兩段：

| 段 | 在哪裡做 | 給誰 | 產出 |
|---|---|---|---|
| 設計 | 網頁 | 設計師 | 五面圖、爆炸圖（向量，可以逐節點微調）、設計檔 |
| 製成 | Python 運算核心；Blender 負責 3D 與算圖 | 版師、樣品室 | 成品包：逐零件的 3D、1:1 紙版（DXF／PDF）、tech pack、零件表 |

兩段之間用一個檔案格式（設計檔）接起來。

使用的流程是六步，前五步在設計段，第六步在製成段：

1. **選鞋款**：應用類型或時尚類型，再依用途選（慢跑、羽球、網球……）。
2. **拆解流行元素**：把想致敬的部位描下來，放進素材庫。
3. **組合**：在基本架構上加入元素與自己的構想，試不同的排列組合。
4. **依材料微調**：依合作廠商現有的材料調整。
5. **向量圖修正**：設計師在五面圖與爆炸圖上做最後修正。
6. **交給版師**：逐零件的 3D 與拆解圖、紙版、零件表。

整體設計見 `docs/ARCHITECTURE.md`，進度與順序見 `docs/ROADMAP.md`。

## 現況

專案正在重寫。原本的單頁雛形凍結在 `legacy/`，在自己的電腦上照常可以使用，但不再上架；新架構從地基開始蓋。

| 部分 | 狀態 |
|---|---|
| 舊版網頁（`legacy/`） | 可以在自己的電腦上用。已凍結，不再加功能，也不上架 |
| 設計師試看頁（`spikes/preview/`） | 上架的網站的首頁：把技術驗證十的設計稿、算圖與拆解圖排成一頁，附一份回饋問卷。暫時的，設計工作區做好之後拿掉 |
| 製成初稿（`apps/making/`） | 網站的 `/making/`：開一份設計檔，在瀏覽器裡用同一份製成核心算出成品包的初稿，看 3D、零件表與要注意的事，下載紙版。設計檔不離開自己的電腦。流程示範，不可直接打樣 |
| 零件與材料目錄（`data/catalog/`） | 草稿，等設計顧問確認名稱與分類 |
| 工具鏈、依賴方向的檢查、格式定義的產生 | 完成 |
| 鞋款分類（`data/catalog/categories.json`） | 草稿，36 種鞋款已整理，等設計顧問確認類型的分法與對不到的零件 |
| 設計檔的格式、核心骨架（線網、診斷、操作、復原與重做） | 已凍結為第 1 版（決策紀錄 0026）：規格、兩種語言的實作、升級與共用案例都有。凍結的意思是之後每次變更都要加版本號並附升級，做法在 `CONTRIBUTING.md` 的「改設計檔的格式」 |
| 鞋楦套件的格式 | 草稿：中繼資料已定；網格、地圖、通用座標的存法在示範鞋楦上試過一版，等真實鞋楦才凍結 |
| 示範鞋楦（`data/lasts/`） | 三支（兩支平底鞋型、一支慢跑鞋型），程式算出來的外形，只供示範，不能拿來打樣 |
| 技術驗證（`spikes/`） | 十一項裡五項通過、一項附條件通過。通過的：無畫面 Blender、楦面地圖與通用座標、攤平的誤差報告、在側面圖上編輯（附條件，條件列在路線圖的技術驗證結果）、寫實度（做了四輪，擁有者判定對產出滿意）。附條件通過的：向量設計圖匯入（畫在範本上的圖可以直接匯入；還沒有拿真實的設計圖試過）。剩下五項：厚度疊合排在階段 2；另外四項等真實鞋楦、設計顧問與版師 |
| 製成核心（第 6 步，`shoemaker pack`） | 一個指令從範例設計檔做出成品包：DXF、1:1 PDF、3D、零件表、報告。紙版是淨版，細節與鞋帶還沒有做成 3D，還沒有版師看過 |
| 其他五步的工具（設計工作區、素材庫） | 還沒開始 |

在新的設計工作區完成之前，部署出去的網站是設計師試看頁與製成初稿，不是舊版（`docs/adr/0025-site-is-the-preview-page-only.md`）。

## 做成品包

需要 Python 3.13 與 [uv](https://docs.astral.sh/uv/)。在專案的資料夾裡：

```bash
uv sync                                                          # 第一次才要
uv run shoemaker pack data/examples/runner.shoe.json --out out/runner
```

約 10 秒之後，`out/runner/` 裡就是一雙公路慢跑鞋的成品包。先看裡面的 `README.txt`：每個檔是什麼、列印前要量哪裡、有哪些東西還沒做。**只供流程示範，不能拿去打樣**：鞋楦與鞋底都是程式算出來的，紙版沒有縫份與結幫的加量。

換成自己的設計檔、別的配色方案或自己的鞋楦與鞋底，見 `uv run shoemaker pack --help`；成品包的內容見 `docs/spec/pack.md`。

## 使用舊版

需要 Node.js 22.13 以上。

```bash
npm install
npm run dev:legacy                             # 開發：開啟本機網址，改程式會即時更新
npm run build --workspace @shoemaker/legacy    # 打包：產生 legacy/dist/
open "legacy/dist/製鞋匠.html"                 # 打包後是單一個網頁檔，可以離線直接開
```

舊版不再上架，所以根目錄的 `npm run build` 不會打包它，要像上面這樣指名。舊版的說明在 `legacy/README.md`；那一頁凍結了，裡面寫「`npm run build` 組出要部署的 `dist/`」與「部署出去的網站仍然是這一版」是舊的說法，以這裡為準。

## 部署成網站

上架的網站有設計師試看頁（首頁）與製成初稿（`/making/`）。它是純靜態網頁，可以放在任何靜態託管：連結這個 repo，build command 填 `npm run build`，output directory 填 `dist`。Node.js 的版本寫在 `.nvmrc`。

```bash
npm run build               # 產生 dist/，首頁是試看頁。第一次會下載約 37 MB 的第三方檔案
node tools/serve-site.mjs   # 在自己的電腦上看，網址會印出來
```

放上 Cloudflare Pages 的步驟、分支要怎麼設、誰看得到、怎麼把設計師的回饋收回來，見 `docs/DEPLOY.md`。

## 開發

需要 Node.js 22.13 以上、Python 3.13 與 [uv](https://docs.astral.sh/uv/)。

```bash
npm install        # TypeScript 這一邊
uv sync            # Python 這一邊
npm run check      # 跑完所有檢查
```

開發流程、程式該放哪裡、怎麼改檔案格式與目錄，見 `CONTRIBUTING.md`。

## 結構

| 路徑 | 內容 |
|---|---|
| `packages/` | 新架構的 TypeScript 核心套件。不碰網頁元素，可以在 Node 直接執行與測試 |
| `packages/catalog/` | 目錄（零件、材料、鞋款，以及部位、庫別、結構系統三種分類）的格式、讀取與查詢 |
| `packages/library/` | 素材包的格式（草稿）：每一筆素材共用的卡片表頭、篩選、公開的複本 |
| `packages/geom/` | 純數學：向量、三次貝茲曲線、折線 |
| `packages/model/` | 設計檔與鞋楦套件的格式、診斷、操作、復原與重做 |
| `python/shoemaker/` | 製成核心（Python）。不載入 Blender |
| `schema/` | 檔案格式的 JSON Schema、兩種語言共用的固定值與診斷清單，由 TypeScript 的定義自動產生，給 Python 用。不要手改 |
| `fixtures/` | 兩種語言共用的案例：範例設計檔、診斷與形狀的案例、曲線的標準答案 |
| `data/catalog/` | 目錄：110 種零件、53 個材料類別、36 種鞋款、舊版代號對照，以及部位、庫別、結構系統的分類表 |
| `data/library/` | 素材包。`starter/` 是起始素材包：示範鞋楦，加上從舊版搬過來的素材，以及整理自設計稿、已去識別化的元素與材料種類（後兩批還只有文字說明） |
| `data/examples/` | 範例設計檔：一雙公路慢跑鞋，由技術驗證十的設計合成 |
| `data/soles/` | 示範鞋底套件，配慢跑鞋型的示範鞋楦；程式算出來的通用外形，不能拿去開模 |
| `data/lasts/` | 三支示範鞋楦的套件 |
| `spikes/` | 技術驗證的實驗程式，每一項附一頁結果。不是產品程式。`spikes/preview/` 是設計師試看頁 |
| `tools/` | 專案工具：一鍵檢查、產生 Schema、依賴方向的規則、品牌名掃描、組出並檢查要上架的網站 |
| `docs/` | 架構、路線圖、格式規格（`spec/`）、決策紀錄（`adr/`）、字典原文 |
| `AGENTS.md` | 給接手的開發者與 AI 助手的入口：從哪裡讀起、不能踩的線 |
| `blender/` | 要 Blender 才做得到的事：吃成品包，吐出算圖與 Blender 檔（`docs/spec/render.md`） |
| `legacy/` | 舊版程式，整個搬進來凍結。不上架 |

之後會陸續加上：`apps/design/`（設計工作區）、`apps/cli/`（指令列工具）、`packages/draw/`。每個資料夾負責什麼見 `docs/ARCHITECTURE.md`。

## 素材規則

1. 這個 repo 不放任何可辨識的資料：品牌名、型號、品牌專有技術名、廠商名稱、料號、公司或個人的 logo、含來源的原始研究資料都不進來。`tools/brand_scan.py` 會掃過每一個檔案。
2. 商標與品牌識別（例如各家 logo、特定側邊條紋）不畫進設計，只用通用做法取代。
3. 真實鞋楦的 3D 檔、供應商資料、參考照片屬於私有資料，放在 `private/`（不會被 git 收進來），不進 repo。私有資料裡之後用得到的內容，去識別化之後可以公開，做法在 `CONTRIBUTING.md` 的「私有資料要公開時」。
4. 自己公司的材料表、logo、元件圖在工具裡匯入或上傳，它們只存在你自己的電腦。

## 文件

| 文件 | 內容 |
|---|---|
| `docs/ARCHITECTURE.md` | 兩段式架構、不能違反的原則、資料模型、程式結構 |
| `docs/ROADMAP.md` | 目標、各階段要做的事與完成標準、技術驗證、舊功能的去留 |
| `docs/adr/` | 決策紀錄：每個重要決定為什麼這樣選 |
| `docs/DEBUGGING.md` | 怎麼找問題：重現、只跑一個測試、看產出、診斷代號、已知的坑 |
| `docs/GLOSSARY.md` | 名詞對照：中文名詞在程式裡叫什麼、定義在哪個檔 |
| `docs/spec/` | 檔案格式的規格：目錄（`catalog.md`）、設計檔（`shoe-file.md`，第 1 版）、鞋楦套件（`last-package.md`，草稿）、鞋底套件（`sole-package.md`，草稿）、成品包（`pack.md`，草稿）、素材包（`library.md`，草稿） |
| `docs/shoe-breakdown-dictionary.md` | 鞋類大部分解、細部分解與常用材料字典（零件與材料目錄的來源） |
| `docs/shoe-categories.md` | 市面常見鞋款分類、結構差異與工程注意事項（鞋款分類的來源） |
| `docs/design-sheet-format.md` | 設計稿的形式：一張打樣用的設計稿長什麼樣、寫些什麼（整理自實際的稿，已去識別化） |
| `docs/catalog-review.md` | 請設計顧問確認的清單：零件、材料與鞋款分類 |
| `docs/library-overview.md` | 素材庫總覽：各結構系統與各庫有哪些零件種類與素材、還缺什麼。由資料自動產生 |
| `docs/DEPLOY.md` | 把網站放上 Cloudflare Pages：建置設定、分支、誰看得到、怎麼收回饋 |
| `docs/LICENSING.md` | 授權的現況與還沒決定的事 |
| `docs/onboarding-check.md` | 接手測試：怎麼確認一個沒有背景的人或助手只靠版本庫接得了手，以及測過的紀錄 |
| `CONTRIBUTING.md` | 開發者、設計顧問與版師的協作方式 |

## 授權

Copyright (C) 2026 platypus31 與製鞋匠貢獻者

本專案以 GNU Affero General Public License v3.0（AGPL-3.0-only）授權，全文見 `LICENSE`。你可以自由使用、修改與散布；如果把修改後的版本提供給別人使用（包含架成網站讓人連線使用），必須以同樣的授權公開你的原始碼。

例外是 `data/fonts/` 裡的第三方字型，它有自己的授權（SIL Open Font License 1.1），放在字型旁邊；見 `docs/LICENSING.md`。

## 注意

- 螢幕上的 Pantone 顏色都是近似值，以實體色票為準。
- 在取得真實鞋楦並由版師對楦驗證之前，製成段的紙版只是流程示範，不能直接拿去打樣。
