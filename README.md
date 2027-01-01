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

專案正在重寫。原本的單頁雛形凍結在 `legacy/`，照常可以使用與部署；新架構從地基開始蓋。

| 部分 | 狀態 |
|---|---|
| 舊版網頁（`legacy/`） | 可以用。已凍結，不再加功能 |
| 零件與材料目錄（`data/catalog/`） | 草稿，等設計顧問確認名稱與分類 |
| 工具鏈、依賴方向的檢查、格式定義的產生 | 完成 |
| 鞋款分類（`data/catalog/categories.json`） | 草稿，36 種鞋款已整理，等設計顧問確認類型的分法與對不到的零件 |
| 設計檔的格式、核心骨架（線網、診斷、操作、復原與重做） | 草稿第 0 版：規格、兩種語言的實作與共用案例都有了；技術驗證通過後才凍結 |
| 鞋楦套件的格式 | 草稿：只定了中繼資料。網格與地圖怎麼存等技術驗證 |
| 技術驗證（示範鞋楦、楦面地圖、攤平、在側面圖上編輯） | 下一步 |
| 六步流程的工具（設計工作區、素材庫、製成核心） | 還沒開始 |

在新的設計工作區完成之前，部署出去的網站就是舊版。

## 使用舊版

需要 Node.js 22.13 以上。

```bash
npm install
npm run dev:legacy         # 開發：開啟本機網址，改程式會即時更新
npm run build              # 打包：產生 dist/
open "dist/製鞋匠.html"    # 打包後是單一個網頁檔，可以離線直接開
```

舊版的說明在 `legacy/README.md`。

## 部署成網站

純靜態網頁，可以放在任何靜態託管：連結這個 repo，build command 填 `npm run build`，output directory 填 `dist`。Node.js 的版本寫在 `.nvmrc`。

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
| `packages/catalog/` | 目錄（零件、材料、鞋款）的格式、讀取與查詢 |
| `packages/geom/` | 純數學：向量、三次貝茲曲線、折線 |
| `packages/model/` | 設計檔與鞋楦套件的格式、診斷、操作、復原與重做 |
| `python/shoemaker/` | 製成核心（Python）。不載入 Blender |
| `schema/` | 檔案格式的 JSON Schema、兩種語言共用的固定值與診斷清單，由 TypeScript 的定義自動產生，給 Python 用。不要手改 |
| `fixtures/` | 兩種語言共用的案例：範例設計檔、診斷與形狀的案例、曲線的標準答案 |
| `data/catalog/` | 目錄：110 種零件、53 個材料類別、36 種鞋款、舊版代號對照 |
| `tools/` | 專案工具：一鍵檢查、產生 Schema、依賴方向的規則、品牌名掃描 |
| `docs/` | 架構、路線圖、格式規格（`spec/`）、決策紀錄（`adr/`）、字典原文 |
| `legacy/` | 舊版程式，整個搬進來凍結 |

之後會陸續加上：`apps/design/`（設計工作區）、`apps/cli/`（指令列工具）、`packages/library/`（素材庫）、`packages/draw/`、`blender/`、`data/lasts/`、`spikes/`。每個資料夾負責什麼見 `docs/ARCHITECTURE.md`。

## 素材規則

1. 這個 repo 不放任何可辨識的資料：品牌名、型號、品牌專有技術名、廠商名稱、料號、公司或個人的 logo、含來源的原始研究資料都不進來。`tools/brand_scan.py` 會掃過每一個檔案。
2. 商標與品牌識別（例如各家 logo、特定側邊條紋）不畫進設計，只用通用做法取代。
3. 真實鞋楦的 3D 檔、供應商資料、參考照片屬於私有資料，放在 `private/`（不會被 git 收進來），不進 repo。
4. 自己公司的材料表、logo、元件圖在工具裡匯入或上傳，它們只存在你自己的電腦。

## 文件

| 文件 | 內容 |
|---|---|
| `docs/ARCHITECTURE.md` | 兩段式架構、不能違反的原則、資料模型、程式結構 |
| `docs/ROADMAP.md` | 目標、各階段要做的事與完成標準、技術驗證、舊功能的去留 |
| `docs/adr/` | 決策紀錄：每個重要決定為什麼這樣選 |
| `docs/spec/` | 檔案格式的規格：目錄（`catalog.md`）、設計檔（`shoe-file.md`，草稿）、鞋楦套件（`last-package.md`，草稿） |
| `docs/shoe-breakdown-dictionary.md` | 鞋類大部分解、細部分解與常用材料字典（零件與材料目錄的來源） |
| `docs/shoe-categories.md` | 市面常見鞋款分類、結構差異與工程注意事項（鞋款分類的來源） |
| `docs/catalog-review.md` | 請設計顧問確認的清單：零件、材料與鞋款分類 |
| `docs/LICENSING.md` | 授權的現況與還沒決定的事 |
| `CONTRIBUTING.md` | 開發者、設計顧問與版師的協作方式 |

## 授權

Copyright (C) 2026 platypus31 與製鞋匠貢獻者

本專案以 GNU Affero General Public License v3.0（AGPL-3.0-only）授權，全文見 `LICENSE`。你可以自由使用、修改與散布；如果把修改後的版本提供給別人使用（包含架成網站讓人連線使用），必須以同樣的授權公開你的原始碼。

## 注意

- 螢幕上的 Pantone 顏色都是近似值，以實體色票為準。
- 在取得真實鞋楦並由版師對楦驗證之前，製成段的紙版只是流程示範，不能直接拿去打樣。
