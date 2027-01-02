# 給接手的開發者與 AI 助手

這一頁是入口，只說從哪裡讀起與不能踩的線。規則本身寫在 `CONTRIBUTING.md`，兩邊不一樣時以那邊為準。

## 先讀這四份

| 順序 | 檔案 | 讀完會知道 |
|---|---|---|
| 1 | `README.md` | 這個專案是什麼、現在做到哪、資料夾各放什麼 |
| 2 | `docs/ARCHITECTURE.md` | 十二條原則、資料怎麼流、程式怎麼分層 |
| 3 | `docs/ROADMAP.md` | 階段、現在在哪一步、每一步的完成標準、已知的風險 |
| 4 | `CONTRIBUTING.md` | 環境、檢查、流程、程式放哪裡、改格式要動哪些地方 |

要動某一塊之前再讀對應的：格式規格在 `docs/spec/`，決定的來由在 `docs/adr/`（一個決定一頁，先看 `docs/adr/README.md` 的清單）；要重現或追查問題看 `docs/DEBUGGING.md`，看到中文名詞想知道程式裡叫什麼、定義在哪，查 `docs/GLOSSARY.md`。

## 改完一定要做

```bash
npm install && uv sync   # 第一次
npm run check            # 每次。全部通過才發 PR
```

CI 跑的是同一份清單（`tools/check.mjs`）。沒過就修到過，不要跳過、關掉或刪掉檢查與測試；覺得某項檢查本身不對，在 PR 裡說明，另外處理。

## 不能踩的線

1. **不放可辨識的資料。** 品牌名、型號、品牌專有技術名、廠商名、料號、logo 都不進專案，包括程式、文件、測試、提交訊息。規則在 `README.md` 的「素材規則」，`tools/brand_scan.py` 會掃每個檔。
2. **私有資料不進專案。** 真實鞋楦的 3D 檔、供應商資料、參考照片只放 `private/`。
3. **`legacy/` 已凍結。** 只修錯誤，不加功能、不重構，新程式也不引用它。
4. **依賴方向照表。** 新增套件或讓核心套件多引用一個函式庫之前，先改 `tools/layers.js`。`python/shoemaker/` 不載入 Blender 的模組。
5. **產生出來的檔不手改。** `schema/`（`npm run schema`）、`docs/catalog-review.md`（`shoemaker catalog review`）、`docs/library-overview.md`（`shoemaker library overview`）、`fixtures/curves/*.json`、`data/lasts/`（`python -m spikes.make_demo_lasts`）、`data/soles/`（`python tools/make_demo_sole.py`）、`data/examples/*.shoe.json`（`npm run example`）。改來源，再重新產生。
6. **檔案格式只在 TypeScript 定義一次。** 改格式要照 `CONTRIBUTING.md` 的「改檔案格式」把規格、兩種語言的實作、共用的案例一起改。
7. **影響尺寸的計算只寫在 Python。** TypeScript 這一邊只負責畫面與編輯。
8. **設計檔只經由操作層寫入。** 不要另外寫一條直接改文件的路。
9. **`spikes/` 是實驗，不是產品程式。** 正式的程式在 `packages/` 與 `python/shoemaker/` 重寫，不引用 `spikes/`。
10. **授權不要自己改。** 現況與選項在 `docs/LICENSING.md`，要動先問專案的擁有者。

## 怎麼提交

- 一個 PR 只做一件事；重構和新功能分開。
- 做了會影響後續很多程式的決定，加一頁決策紀錄；已經「採用」的決定要改，另寫一頁並把舊的標成「已取代」，不直接改寫。
- 文件與使用者看得到的文字用繁體中文（臺灣用語），說明原因，不只說做了什麼。
- 每條規則都附一個「弄壞就會被擋下」的測試；共用的案例放 `fixtures/`，兩種語言都要過。
- 不確定某個做法是否符合架構時，先查 `docs/adr/`；查不到就在 PR 裡提出，不要自己默默選一個。

## 審查別人的 PR 時看什麼

- `npm run check` 在 CI 是綠的。
- `tools/layers.js` 有沒有變（依賴關係變了）。
- `schema/` 有沒有變（格式變了）：規格、版本、升級的路有沒有一起處理。
- 新的規則有沒有弄壞的案例；`fixtures/` 的案例是不是兩種語言都跑。
- 有沒有帶進可辨識的資料或私有檔案。
- 該寫決策紀錄的地方有沒有寫。
