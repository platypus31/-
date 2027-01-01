# 協作方式

## 開發者

1. 從 `main` 開一個分支，名稱說明在做什麼，例如 `trace-tool`、`fix-heel-view`。不要直接推到 `main`。
2. 第一次先裝好工具：

   ```bash
   npm install
   pip install playwright && python -m playwright install chromium   # 端到端測試用
   ```

3. 改完先在本機跑：

   ```bash
   npm run lint && npm run format:check   # 程式碼檢查與排版（排版不對就跑 npm run format）
   npm test                               # 核心層單元測試
   python3 tests/check_data.py            # 資料檢查
   python3 tools/check_catalog.py         # 零件與材料目錄檢查（改到 data/catalog/ 時，另見 docs/spec/catalog.md）
   npm run build && python3 tools/brand_scan.py
   python3 tests/smoke.py                 # 端到端測試
   ```

4. 發 PR，說明改了什麼、怎麼確認的；畫面有變就附截圖。
5. 另一位開發者看過再合併。GitHub Actions 的檢查沒過不要合併。
6. 一個 PR 只做一件事。重構和新功能分開，審查的人才看得出行為有沒有變。

改到元素配方的欄位時，目前要同時改三個地方：`docs/recipe-vocab.md`、`tools/add_elements.py`、`src/ui/year-shoes.js` 裡的白名單 `RV`（路線圖階段 2 會解決）。

## 程式怎麼放

- 新程式依 `docs/ARCHITECTURE.md` 的四層放：`core/` 不碰網頁元素，`render/` 不碰介面狀態，`library/` 不碰畫面。
- 只 import 比自己內層或同層、而且在 `src/main.js` 裡排在前面的模組。既有程式有一批反方向的 import（寫成 `from '../main.js'`），那是還沒解開的循環相依，新程式不要再增加。
- 要重構既有程式時，先 `python3 tests/snapshot.py save` 存一份輸出，改完 `python3 tests/snapshot.py check` 比對，確認行為沒變。

## 設計顧問

不需要用 git。看到不對的地方，在 GitHub 的 Issues 開一則「設計回饋」，寫下：

- 在哪一雙鞋、哪個畫面（設計稿、3D、爆炸圖）
- 哪裡不對，實際的鞋應該是什麼樣子
- 方便的話附一張截圖或參考照片

## 素材

新增通用素材前先讀 `docs/ARCHITECTURE.md` 的「素材規則」。用 `tools/add_elements.py` 匯入，它會檢查格式和品牌名。公司自己的材料表、廠商資料、logo 不進這個 repo。
