# 舊版程式（已凍結）

這裡是重寫之前的單頁雛形：依用途隨機生成五面圖線稿，填材料與 Pantone 色號，排編號標註，輸出設計稿 PNG 或可在 Illustrator 編修的 SVG，另有 3D 預覽與爆炸圖。

它被整個搬進這個資料夾保存，**不再加功能**。新功能做在新架構（專案根目錄的 `apps/`、`packages/`、`python/`）。這一版已經不再上架（`docs/adr/0025-site-is-the-preview-page-only.md`），要用的人在自己的電腦上打包。

## 可以改什麼

- 可以：修會讓它出錯的程式錯誤；維持它能繼續打包與部署（例如相依套件的安全性更新）。
- 不可以：加功能、重構、把新架構的程式引用進來。新架構也不引用這裡的程式（程式碼檢查會擋）。

需要參考舊版的做法時直接讀這裡的程式；要沿用的邏輯在新架構重寫並補上測試，不搬檔案。

## 指令

都從專案根目錄執行：

```bash
npm run dev:legacy                                # 開發
npm run build --workspace @shoemaker/legacy       # 打包成單一網頁（根目錄的 npm run build 打包的是試看頁，不是這一版）
npm run check -- legacy                           # 程式碼檢查、排版、單元測試、資料檢查
python3 legacy/tests/smoke.py                     # 端到端測試（要先打包，並安裝 Python 的 playwright）
```

## 內容

| 路徑 | 內容 |
|---|---|
| `index.html`、`src/` | 網頁本體。`src/core/` 核心、`src/render/` 繪製、`src/library/` 素材、`src/ui/` 介面 |
| `data/` | 鞋款樣本、流行元素、設計元素庫、示範材料庫（都已去識別化） |
| `assets/elements/` | 內建元件圖（公開版是空的） |
| `tests/` | 單元測試、資料檢查、端到端測試、重構用的輸出比對 |
| `tools/` | 匯入新元素、推送共用元素庫 |
| `docs/` | 舊版的架構、路線圖、參數語言、年度元素更新流程、共用元素庫說明 |

舊版 49 個零件代號對到新目錄的哪一筆，記在 `data/catalog/legacy-aliases.json`。舊功能在新架構裡的去留見 `docs/ROADMAP.md`。
