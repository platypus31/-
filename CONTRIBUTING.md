# 協作方式

## 開發者

1. 從 `main` 開一個分支，名稱說明在做什麼，例如 `trace-tool`、`fix-heel-view`。不要直接推到 `main`。
2. 改完先在本機跑：

   ```bash
   python3 tests/check_data.py
   python3 tools/build.py && python3 tools/brand_scan.py
   python3 tests/smoke.py        # 需要 pip install playwright && python -m playwright install chromium
   ```

3. 發 PR，說明改了什麼、怎麼確認的；畫面有變就附截圖。
4. 另一位開發者看過再合併。GitHub Actions 的檢查沒過不要合併。
5. 一個 PR 只做一件事。重構和新功能分開，審查的人才看得出行為有沒有變。

改到元素配方的欄位時，目前要同時改三個地方：`docs/recipe-vocab.md`、`tools/add_elements.py`、`src/app.html` 裡的白名單（路線圖階段 2 會解決）。

## 設計顧問

不需要用 git。看到不對的地方，在 GitHub 的 Issues 開一則「設計回饋」，寫下：

- 在哪一雙鞋、哪個畫面（設計稿、3D、爆炸圖）
- 哪裡不對，實際的鞋應該是什麼樣子
- 方便的話附一張截圖或參考照片

## 素材

新增通用素材前先讀 `docs/ARCHITECTURE.md` 的「素材規則」。用 `tools/add_elements.py` 匯入，它會檢查格式和品牌名。公司自己的材料表、廠商資料、logo 不進這個 repo。
