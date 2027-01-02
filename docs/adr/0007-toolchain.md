# 0007 工具鏈：npm workspaces、TypeScript 6.0、uv、Python 3.13

- 狀態：採用
- 日期：2027-01-01

## 背景

新架構有兩種語言、好幾個套件，再加上凍結的舊版。需要決定套件怎麼組織、用哪些版本，以及檢查怎麼跑。

## 決定

**TypeScript 這一邊**

- 用 npm 內建的 workspaces，成員是 `packages/*`、`apps/*` 與 `legacy`。不另外引入建置系統。
- 內部套件直接匯出 TypeScript 原始碼，沒有各自的編譯步驟；應用程式打包時一起處理。
- TypeScript 釘在 6.0.x。7.x 是用另一種語言重寫的新編譯器，程式碼檢查工具（typescript-eslint）目前只支援到 6.0。等它支援之後再升。
- 型別檢查開到最嚴，另外打開「陣列取值可能是 undefined」「選填欄位不能塞 undefined」這幾項。
- 核心套件的編譯設定不含網頁的型別，用到 `document` 之類的東西直接編譯不過。
- 程式碼檢查用 ESLint 加 typescript-eslint 需要型別資訊的嚴格規則；排版用 Prettier；測試用 vitest。

**Python 這一邊**

- 版本釘在 3.13。Blender 5.2 長期支援版內建的 Python 是 3.13，它的 Python 模組只能裝在同一個小版本上。
- 用 uv 管理環境與鎖定檔（`uv.lock` 提交進專案）。
- 程式碼檢查與排版用 ruff，型別檢查用 mypy 嚴格模式，測試用 pytest，依賴規則用 import-linter。

**檢查**

- 檢查的清單只寫在 `tools/check.mjs`。本機用 `npm run check` 跑，CI 呼叫同一支工具，所以不會一邊加了另一邊忘記。
- CI 拆成三個獨立的工作（新架構的 TypeScript、製成核心、舊版與網站），互不等待。
- Node 與 Python 的版本各寫在一個檔案（`.nvmrc`、`.python-version`），CI 與託管平台都讀它。

## 放棄的做法

- **pnpm、Turborepo、Nx**：套件數量少，用不到它們的快取與排程；少一個工具就少一件要學、要維護的事。
- **TypeScript 7**：編譯快很多，但程式碼檢查還接不上。
- **每個套件先編譯成 JavaScript 再互相引用**：要維護編譯順序，開發時改了一個套件要等它重編。
- **pip 加 requirements.txt**：沒有可靠的鎖定檔，也不管 Python 版本。
- **Python 3.12**：舊的 CI 用這個版本，但 Blender 5.2 的模組裝不起來。

## 後果

- 需要的工具是 Node 22.13 以上、Python 3.13 與 uv。
- 升級 TypeScript 大版本、Blender 長期支援版（連帶 Python 版本）是要規劃的事，不是順手升級。
- 舊版的套件版本在搬家時沒有變動（只有三個檢查工具用的套件升了修補版，修掉已知的弱點）。
