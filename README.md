# 製鞋匠 Shoe Design Sheet Bench

鞋類設計師用的設計稿產生器，單一網頁、不需要後端：依用途（Performance／Lifestyle）隨機生成五面圖線稿（LATERAL／MEDIAL／TOP／BOTTOM／HEEL），填材料、Pantone 色號，排紅色編號標註，輸出設計稿 PNG，或可在 Illustrator 編修的 SVG。

## 使用

```bash
python3 tools/build.py      # 產生 dist/
open "dist/製鞋匠.html"  # 離線直接開
```

只需要 Python 3，沒有其他相依套件（`tools/db_push.py` 處理圖片時才需要 Pillow）。

## 部署成網站

純靜態網頁，可以放在任何靜態託管。以 Cloudflare Pages 為例：連結這個 repo，build command 填 `python3 tools/build.py`，output directory 填 `dist`。

## 結構

| 路徑 | 內容 |
|---|---|
| `src/app.html` | 程式本體（HTML＋CSS＋JS），資料位置用 `/*@NAME*/null` 佔位 |
| `data/refs.json` | 鞋款樣本（已去識別化，只留類別代號、設計特徵與生成參數） |
| `data/trends.json` | 流行元素（已去識別化） |
| `data/elements.json` | 通用設計元素庫（依部位分組，已去識別化） |
| `data/company.json` | 示範材料庫：通用材料名稱、Pantone TPG 色號、工藝說明（不含廠商與料號） |
| `assets/elements/` | 內建元件圖與 `manifest.json`（公開版是空的，自己的元件在網頁上傳即可） |
| `tools/build.py` | 組合成 `dist/artifact.html` 與 `dist/製鞋匠.html`（離線版） |
| `tools/extract.py` | 反向：把單一網頁拆回 src＋data＋assets |
| `tools/brand_scan.py` | 品牌名掃描，命中 `tools/brand_blacklist.txt` 就失敗 |
| `docs/` | 參數語言（`recipe-vocab.md`）、年度元素更新流程、共用元素庫說明 |

## 素材規則

1. 這個 repo 不放任何可辨識的資料：品牌名、型號、品牌專有技術名、廠商名稱、料號、公司或個人的 logo、含來源的原始研究資料都不進來。
2. 素材依部位分組（鞋型／鞋面／鞋頭／後跟／綁帶／鞋底／材質／配色），隨機生成、混搭、批次生成都依部位抽用。
3. 商標與品牌識別（例如各家 logo、特定側邊條紋）不畫進設計，只用通用做法取代。
4. 自己公司的材料表、logo、元件圖請在網頁裡匯入／上傳，它們只存在你的瀏覽器。

## 貢獻

歡迎發 PR。送出前請先跑：

```bash
python3 tools/build.py && python3 tools/brand_scan.py   # 必須顯示「品牌名命中： 0」
```

並手動確認：七個類別都能生成、PNG／SVG 能輸出。

## 授權

Copyright (C) 2026 platypus31 與製鞋匠貢獻者

本專案以 GNU Affero General Public License v3.0（AGPL-3.0-only）授權，全文見 `LICENSE`。你可以自由使用、修改與散布；如果把修改後的版本提供給別人使用（包含架成網站讓人連線使用），必須以同樣的授權公開你的原始碼。

## 注意

- `tools/build.py` 以第一個 `</style>` 切分離線版的 head／body；`src/app.html` 目前只有一個 `<style>` 區塊，若之後加第二個需調整。
- 螢幕上的 Pantone 顏色都是近似值，以實體色票為準。
