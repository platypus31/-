# 製鞋匠 Shoe Design Sheet Bench

鞋類設計師用的設計稿產生器，打包後是單一網頁、不需要後端：依用途（Performance／Lifestyle）隨機生成五面圖線稿（LATERAL／MEDIAL／TOP／BOTTOM／HEEL），填材料、Pantone 色號，排紅色編號標註，輸出設計稿 PNG，或可在 Illustrator 編修的 SVG。

## 使用

需要 Node.js 20 以上。

```bash
npm install
npm run dev        # 開發：開啟本機網址，改程式會即時更新
npm run build      # 打包：產生 dist/
open "dist/製鞋匠.html"   # 打包後是單一個網頁檔，可以離線直接開
```

檢查用的指令見 `CONTRIBUTING.md`。資料工具（`tools/*.py`）和端到端測試用 Python 3。

## 部署成網站

純靜態網頁，可以放在任何靜態託管。以 Cloudflare Pages 為例：連結這個 repo，build command 填 `npm run build`，output directory 填 `dist`。

## 結構

| 路徑 | 內容 |
|---|---|
| `index.html` | 頁面結構 |
| `src/main.js` | 進入點，依執行順序載入所有模組 |
| `src/core/` | 核心：顏色換算、固定資料與款式生成、鞋型幾何。不碰網頁元素，可以在 Node 直接執行 |
| `src/render/` | 繪製：五面圖、設計稿版面、3D 預覽與爆炸圖、匯出 |
| `src/library/` | 素材：材料庫、本機儲存、共用元素庫、匯入 |
| `src/ui/` | 介面：各個面板、操作台、對話框、啟動 |
| `src/styles.css` | 樣式 |
| `data/refs.json` | 鞋款樣本（已去識別化，只留類別代號、設計特徵與生成參數） |
| `data/trends.json` | 流行元素（已去識別化） |
| `data/elements.json` | 通用設計元素庫（依部位分組，已去識別化） |
| `data/company.json` | 示範材料庫：通用材料名稱、Pantone TPG 色號、工藝說明（不含廠商與料號） |
| `data/catalog/` | 零件與材料目錄：110 種零件、53 個材料類別、舊版零件代號對照（草稿，待設計顧問確認） |
| `assets/elements/` | 內建元件圖與 `manifest.json`（公開版是空的，自己的元件在網頁上傳即可） |
| `tools/add_elements.py` | 匯入新元素，檢查格式與品牌名 |
| `tools/check_catalog.py` | 零件與材料目錄的檢查 |
| `tools/catalog_review.py` | 由目錄資料產生給設計顧問確認的清單 `docs/catalog-review.md` |
| `tools/brand_scan.py` | 品牌名掃描，命中 `tools/brand_blacklist.txt` 就失敗 |
| `tests/` | 單元測試（`unit/`）、資料檢查、端到端測試、重構用的輸出比對 |
| `docs/` | 架構、路線圖、參數語言（`recipe-vocab.md`）、年度元素更新流程、共用元素庫說明 |

## 素材規則

1. 這個 repo 不放任何可辨識的資料：品牌名、型號、品牌專有技術名、廠商名稱、料號、公司或個人的 logo、含來源的原始研究資料都不進來。
2. 素材依部位分組（鞋型／鞋面／鞋頭／後跟／綁帶／鞋底／材質／配色），隨機生成、混搭、批次生成都依部位抽用。
3. 商標與品牌識別（例如各家 logo、特定側邊條紋）不畫進設計，只用通用做法取代。
4. 自己公司的材料表、logo、元件圖請在網頁裡匯入／上傳，它們只存在你的瀏覽器。

## 文件

- `docs/ARCHITECTURE.md`：現況、目標架構、素材規則
- `docs/ROADMAP.md`：樣本的目標與各階段要做的事
- `docs/shoe-breakdown-dictionary.md`：鞋類大部分解、細部分解與常用材料字典（零件目錄的來源）
- `docs/spec/catalog.md`：零件與材料目錄的格式與編號規則
- `docs/catalog-review.md`：請設計顧問確認的零件目錄清單
- `CONTRIBUTING.md`：開發者與設計顧問的協作方式

## 授權

Copyright (C) 2026 platypus31 與製鞋匠貢獻者

本專案以 GNU Affero General Public License v3.0（AGPL-3.0-only）授權，全文見 `LICENSE`。你可以自由使用、修改與散布；如果把修改後的版本提供給別人使用（包含架成網站讓人連線使用），必須以同樣的授權公開你的原始碼。

## 注意

- 打包後的單一網頁檔約 1 MB（含 3D 函式庫），除了網頁字型以外不需要網路。
- 螢幕上的 Pantone 顏色都是近似值，以實體色票為準。
