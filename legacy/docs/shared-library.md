# 共用元素庫（選用）

預設情況下，使用者自己加的元素、元件圖、材質都只存在該瀏覽器（localStorage），換電腦用「備份專案檔／匯入」帶過去。

如果把 `dist/artifact.html` 發佈成帶有資料庫功能的 claude.ai Artifact，網頁會改用共用庫，讓同一組人看到同一份元素。這個 repo 不附任何已發佈的網址，要用請自己發佈一份。

## 共用庫的資料表

| collection | 內容 |
|---|---|
| `els` | 元素（id 以 `u` 開頭） |
| `yearShoes` | 年度鞋款（id＝uid） |
| `stk` | 元件圖（id 以 `stk` 開頭；圖片以 data URL 存在文件內，≤240k 字元） |
| `mats` | 材質庫（id＝`mat`+FNV-1a(JSON [名稱,廠商,色號])，同一材料一筆；材質照片 `sw` 為 data URL ≤240k 字元） |

## 不重新發佈網頁、直接加元素或元件圖

1. `python3 tools/db_push.py elements <新元素.json> --era 2027 --dry-run`（或 `stickers <圖...> --slot side`）先試跑，0 問題再去掉 `--dry-run`。
2. 產出 `research/db/<collection>/<id>.json` 與 `research/db/batch_*.json`（`research/` 已列在 `.gitignore`，不會進 repo）。
3. 把 batch 檔內容寫進你自己發佈的那份網頁的資料庫。

同一張圖／同年份同名稱會得到同一個 id，重跑等於更新既有那筆。
