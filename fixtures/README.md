# fixtures：兩種語言共用的案例

這裡的檔案是 TypeScript 與 Python 之間的契約：兩邊讀同一批檔案，要得到同樣的結果。改這裡的東西等於改兩邊的行為，審查時請特別看。

| 路徑 | 內容 | 誰在用 |
|---|---|---|
| `shoe/valid/*.shoe.json` | 合格的範例設計檔，用標準寫法寫的。讀進來再寫回去一個字都不能變，所以**不經過排版工具** | `packages/model/tests/`、`python/tests/test_shoe_check.py`、`npm run check` 的「範例設計檔」 |
| `shoe/upgrade/<名稱>.v<版本>.shoe.json` | 升級的案例：同一個名稱每個版本各一份。每一個舊版本的檔讀進來、升級、再寫出去，要和最新版本的那一份逐位元組相同。改格式時每一個名稱都要補一份新版本的檔，舊的留著（`CONTRIBUTING.md` 的「改設計檔的格式」） | `packages/model/tests/shoe.test.ts`、`python/tests/test_shoe_upgrade.py` |
| `shoe/cases/diagnostics.json` | 診斷的案例：拿一份範例檔，照 `edit` 改幾個地方，預期得到 `expect` 這份診斷清單（順序也要一樣） | 同上 |
| `shoe/cases/shape.json` | 形狀不合格的案例：兩邊都要拒絕，而且指出的位置都在 `at` 之下 | 同上 |
| `shoe/cases/reading.json` | 換個寫法再讀的案例：在範例檔的文字上照 `replace` 換幾個地方（整數寫成 `5.0`、用 `__proto__` 當鍵、版本比程式新）。`same` 的兩邊都要讀到和原檔一模一樣的內容，`rejected` 的兩邊都要拒絕。改法寫在文字上而不是 JSON 上，因為這些差別一讀進來就看不到了 | 同上 |
| `lasts/fixture/last.json` | 測試用的鞋楦套件，只有中繼資料。範例設計檔綁定它的代號與內容指紋，所以這個檔**一個位元組都不能動** | 同上 |
| `library/valid/*.library.json` | 合格的範例素材包：`minimal` 只有必填的欄位，`full` 是每個欄位都用到的私有包，`full-public` 是 `full` 公開匯出後應該得到的樣子（兩邊的 `toPublic`／`to_public` 都要算出它） | `packages/library/tests/`、`python/tests/test_library_check.py` |
| `library/invalid/shape.json` | 形狀不合格的素材包：拿一份範例包照 `edit` 改，兩邊都要拒絕，而且指出的位置都在 `at` 之下 | 同上 |
| `soles/box/` | 測試用的鞋底套件：一個長方塊，兩種檔（中繼資料與網格）各一個。中繼資料記了網格檔的指紋，改了要一起換 | `packages/model/tests/sole.test.ts`、`python/tests/test_sole.py`、`npm run check` 的「鞋底套件」 |
| `soles/cases/shape.json` | 形狀不合格的鞋底套件：`base` 說改的是哪一個檔，其他和設計檔的案例相同 | 同上 |
| `curves/cubic.json` | 20 條三次貝茲曲線的標準答案：位置、長度、曲線上的取樣點 | `packages/geom/tests/`、`python/tests/test_geom_bezier.py` |
| `curves/make_reference.py` | 產生上面那個檔的腳本 | `npm run check` 的「曲線的標準答案是最新的」 |

## 案例的寫法

`edit` 是一串改法，依序套用。位置用 JSON Pointer 寫（`/points/p_q1/at`）：

```json
{ "set": "/points/p_x", "value": { "on": "lateral", "at": [10, 10] } }
{ "remove": "/parts/part_toecap/code" }
```

診斷的案例還有兩個設定：

- 檔案最上面的 `catalogVersion`：跑案例時把目錄當成這一版。目錄改版時，案例不用跟著改。
- 案例的 `deprecated`：把這幾個零件種類當成已經停用（目錄裡目前沒有停用的條目）。

## 加案例

1. 在 `shoe/cases/` 的檔案加一筆，名稱不能重複。
2. 兩邊各跑一次：`npx vitest run packages/model`、`uv run pytest python/tests/test_shoe_check.py`。
3. 預期的診斷清單請自己推一次，不要直接把程式的輸出貼上去當答案。

加一種新的診斷時，至少要有一個案例會得到它（兩邊都有測試檢查這件事）。

## 改範例檔

範例檔是標準寫法，請用程式寫出來（`serializeShoe`），不要手排。改了 `lasts/fixture/last.json` 的話，兩份範例檔裡的 `last.hash` 要跟著換成新的 SHA-256。

## 曲線的標準答案

`make_reference.py` 只用 Python 標準函式庫，而且刻意用和兩邊的實作不同的算法（位置用伯恩斯坦多項式直接算，長度用高斯積分），所以兩邊照同一個想法寫錯也抓得到。

```bash
uv run python fixtures/curves/make_reference.py          # 重新產生
uv run python fixtures/curves/make_reference.py --check  # 只檢查是不是最新的
```
