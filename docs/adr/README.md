# 決策紀錄

這裡記下會影響後續很多程式的決定：當時的狀況是什麼、選了什麼、放棄了什麼、後果是什麼。目的是讓之後的人（包括幾個月後的自己）不必重新推一次，也不會在不知道原因的情況下把它改掉。

## 什麼時候寫

- 選了一種做法，而且之後要換會很貴（檔案格式、資料放在哪個座標系、套件的分工）。
- 放棄了一個看起來很自然的做法，而且有人之後很可能會再提出來。
- 技術驗證（`spikes/`）有了結果。

一般的實作細節不用寫，寫在程式的註解或 PR 說明裡就好。

## 格式

一個決定一頁，檔名是「四位流水號-英文短名.md」。內容固定這幾段：

```markdown
# 流水號 標題

- 狀態：提議／採用／已取代（被哪一頁取代）
- 日期：YYYY-MM-DD

## 背景
當時的狀況與要解決的問題。

## 決定
選了什麼。

## 放棄的做法
考慮過但沒選的，以及為什麼。

## 後果
因此變得容易的事、變得困難的事、之後要注意的事。
```

狀態的意思：

- **提議**：方向已定，但還要等驗證或確認。內容可能改。
- **採用**：已經照這個做。要改的話另寫一頁，並把這一頁標成「已取代」，不直接改寫舊的。

狀態後面可以加一段補充（例如還在等哪一項驗證），但要以這三個詞其中之一開頭。

流水號取目前最大的下一號；動手前先看開著的 PR 用到幾號。兩個 PR 撞號時，後合併的那一個改號，`npm run adr:check` 會擋下同號的兩頁。

清單裡的編號中間有缺是正常的：那幾號被還沒合併的 PR 先用掉了，合併之後才會出現在這裡。不要把缺的號碼拿來用，也不要因為找不到某一號就以為它被刪掉了。

下面的清單由 `tools/adr-index.mjs` 從每一頁的標題與狀態行產生。**加了一頁、改了標題或狀態之後跑 `npm run adr`，不要手改清單**；和別的 PR 在清單上衝突時也一樣，隨便選一邊再重新產生。

## 清單

<!-- 這張表由 tools/adr-index.mjs 產生：加了一頁或改了某一頁的狀態之後跑 npm run adr，不要手改。 -->

| 編號 | 決定 | 狀態 |
|---|---|---|
| [0001](0001-design-and-making.md) | 分成設計與製成兩段，用設計檔接起來 | 採用（有補充） |
| [0002](0002-lines-on-the-last-surface.md) | 鞋面的線存在楦面地圖上 | 採用（有補充） |
| [0003](0003-immutable-document-and-operations.md) | 文件不可變，修改都是具名的操作 | 採用（有補充） |
| [0004](0004-formats-defined-once.md) | 檔案格式在 TypeScript 定義一次，產生 JSON Schema 給 Python | 採用 |
| [0005](0005-svg-canvas-without-drawing-library.md) | 畫布用 React 直接畫 SVG，不引入繪圖函式庫 | 採用 |
| [0006](0006-freeze-legacy.md) | 現有程式凍結在 legacy/，不逐步改造 | 採用（有補充） |
| [0007](0007-toolchain.md) | 工具鏈：npm workspaces、TypeScript 6.0、uv、Python 3.13 | 採用 |
| [0008](0008-catalog-classification-and-codes.md) | 零件目錄用三個獨立的分類與永不重用的編號 | 採用（有補充） |
| [0009](0009-dependency-direction-as-a-table.md) | 依賴方向寫成一張表，由檢查工具強制 | 採用 |
| [0010](0010-six-step-flow-thin-slice-first.md) | 流程是六步；第一個完整版本每一步只做最薄的一層 | 採用 |
| [0011](0011-elements-in-shared-coordinates-combined-by-overlay.md) | 元素存在通用座標上，組合用疊加 | 採用（有補充） |
| [0012](0012-operations-as-data.md) | 操作是資料；設計檔只經由操作層寫入 | 採用 |
| [0013](0013-libraries-are-files-public-and-private.md) | 素材與材料是檔案，分公開與私有 | 採用 |
| [0014](0014-network-written-in-place-with-relative-handles.md) | 線網的寫法：每個點與線說自己在哪裡，控制點記位移 | 採用（有補充） |
| [0015](0015-diagnostics-in-both-languages-pinned-by-shared-cases.md) | 設計檔的診斷在兩種語言各實作一次，用共用的案例釘住 | 採用 |
| [0016](0016-last-charts-and-shared-coordinates.md) | 楦面地圖與通用座標怎麼算（技術驗證二的結果） | 採用（有補充） |
| [0017](0017-flattening-as-rigid-as-possible.md) | 攤平用「盡量剛性」，誤差照這份報告算（技術驗證三的結果） | 採用 |
| [0018](0018-blender-as-a-module-headless-cycles-only.md) | Blender 當成 Python 模組用；無畫面只用 Cycles；尺寸不經過 Blender（技術驗證一的結果） | 採用 |
| [0019](0019-edit-on-views-through-the-chart.md) | 在視圖上編輯：視圖是地圖的另一種畫法，五個視圖都能編輯，畫面照差異更新（技術驗證七的結果） | 採用 |
| [0020](0020-sheet-and-render-from-one-assembled-model.md) | 設計稿與算圖來自同一份組好的 3D；製鞋的資訊進設計檔（技術驗證十的結果） | 採用 |
| [0021](0021-library-cards-and-shelves.md) | 零件庫是一種卡片、十二個貨架；零件目錄加上部位、貨架、結構系統 | 採用 |
| [0022](0022-sole-and-inner-parts-as-packages.md) | 鞋底是套件、夾層的硬件是衍生零件，設計檔只引用 | 採用 |
| [0023](0023-teardown-record.md) | 拆解紀錄：一雙鞋拆成零件的清單，和設計檔用同一套編號 | 採用 |
| [0024](0024-structure-rules-and-weight-estimates.md) | 結構規則只提醒、重量只估算，不做力學模擬 | 採用 |
| [0025](0025-site-is-the-preview-page-only.md) | 上架的網站只有設計師試看頁，舊版程式不上架 | 採用 |
| [0026](0026-shoe-file-v1.md) | 設計檔凍結為第 1 版：製鞋的資訊進設計檔，之後的變更都走升級 | 採用 |
| [0027](0027-saving-in-the-browser.md) | 瀏覽器裡的存檔：檔案是正本，自動存檔只用來救回 | 採用 |
| [0028](0028-core-numeric-dependencies.md) | 製成核心依賴數值與幾何函式庫；正式程式不引用技術驗證 | 採用 |
| [0029](0029-where-the-making-core-runs.md) | 製成核心在瀏覽器裡跑；Blender 算圖維持另外執行（技術驗證十二的結果） | 採用 |
| [0030](0030-preflight-before-making.md) | 製成前的診斷：一次列齊、缺的厚度補暫定值，只在 Python | 採用 |
| [0031](0031-sole-package-draft.md) | 鞋底套件的草稿：座標就是鞋楦的座標，網格用文字存，只放用得到的欄位 | 採用 |
| [0032](0032-pack-contents-and-reproducible-bytes.md) | 成品包的內容；PDF 與 3D 檔自己寫，同樣的輸入得到逐位元組相同的檔 | 採用 |
| [0033](0033-drawing-import-scope.md) | 設計圖匯入的範圍：畫在範本上的圖自動匯入，沒有範本的舊圖墊在底下重描 | 採用 |
| [0034](0034-chinese-font-in-pattern-pdf.md) | 紙版 PDF 印中文：專案收一個開放授權的字型，輸出時只嵌用到的字 | 採用 |
| [0035](0035-making-page-in-the-browser.md) | 「製成初稿」頁面：放哪裡、執行環境怎麼取得與核對、網站檢查怎麼對待第三方檔案 | 採用 |
| [0036](0036-who-may-merge.md) | 誰可以合併：小改動由另一個助手審過就合併，其餘的要人同意 | 採用 |
