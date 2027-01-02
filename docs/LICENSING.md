# 授權

## 現況

整個專案以 **AGPL-3.0-only** 授權，全文在 `LICENSE`。`package.json` 與 `pyproject.toml` 標的也是這個授權。

下面幾件事還沒有決定。這份文件只列出選項與各自的後果，**專案自己的授權目前什麼都沒有改**；改授權要由專案擁有者決定。

## 專案裡的第三方字型

`data/fonts/noto-sans-tc/` 是 Noto Sans TC 字型，紙版 PDF 印中文用的。它不是本專案的作品，**不適用 AGPL**，以 SIL Open Font License 1.1 授權；授權全文、著作權聲明、來源、版本與檔案指紋都在那個資料夾。

- 這份授權允許字型隨軟體一起散布，條件是附上著作權聲明與授權全文，而且不能把字型單獨拿來賣。所以那個資料夾要整個一起帶走，不要只拿字型檔。
- 字型檔是官方的原檔，沒有改過。要改字型本身的人，改過的版本也要用同一份授權。
- 產出的 PDF 裡嵌了用到的字。這份授權寫明，用字型做出來的文件不受它約束。

選這個字型的原因見 `docs/adr/0034-chinese-font-in-pattern-pdf.md`。

## 網站帶的第三方程式

「製成初稿」頁面（`/making/`）會把下面這些程式一起放上網站，都是官方的原檔、沒有修改，各自的授權不變。**它們不在版本庫裡**，打包時才取得；版本、來源與指紋在 `apps/making/runtime.json`，取得與核對的方式見決策紀錄 0035。

| 程式 | 授權 | 授權全文在網站的哪裡 |
|---|---|---|
| Pyodide | MPL-2.0 | `making/vendor/licenses/` |
| Python（編譯在 Pyodide 裡） | PSF-2.0 | 同上 |
| numpy | BSD-3-Clause，另含 0BSD、MIT、Zlib、CC0-1.0 的部分 | 套件檔裡 |
| scipy | BSD-3-Clause | 套件檔裡 |
| OpenBLAS（scipy 帶的） | BSD-3-Clause | `making/vendor/licenses/` |
| shapely | BSD-3-Clause | 套件檔裡 |
| GEOS（shapely 帶的） | LGPL-2.1 | `making/vendor/licenses/` |
| ezdxf、fonttools、pyparsing、jsonschema、jsonschema-specifications、referencing、rpds-py、attrs | MIT | 各自的套件檔裡 |
| typing-extensions | PSF-2.0 | 套件檔裡 |
| three.js | MIT | `making/vendor/three-<版本>/LICENSE` |

- MPL-2.0 與 LGPL-2.1 都要求告訴拿到的人原始碼在哪裡；頁面最下面寫了。GEOS 是獨立的動態函式庫檔，可以換成別的版本。
- Pyodide 與 Python 的標準函式庫裡還編譯了其他小的函式庫（例如壓縮與資料庫用的），**沒有逐一盤點**。

## 還沒決定的事

### 一、`blender/` 資料夾的授權

`blender/shoemaker_blender/` 會載入 Blender 的 Python 模組。Blender 以 GPL 授權，載入它的外掛必須用和 GPL 相容的授權。

| 選項 | 後果 |
|---|---|
| 維持 AGPL-3.0-only（和專案其他部分相同） | 不用另外標示。AGPL-3.0 可以和 GPL-3.0 的程式結合使用。能不能上架 Blender 官方的擴充平台，沒有查到明文 |
| `blender/` 另標為 GPL-3.0-or-later | Blender 外掛的慣例，上架官方擴充平台沒有疑慮。專案裡會有兩種授權，要在資料夾裡放一份說明 |

版師不操作 Blender、外掛也不打算上架的話，兩個選項在實務上沒有差別。現在這個資料夾還不存在，所以可以等到要建立它的時候再決定。

### 二、格式定義與通用目錄資料的授權

`schema/`（檔案格式的定義）與 `data/catalog/`（零件與材料目錄）如果也是 AGPL，別人寫程式讀寫設計檔、或引用這份目錄時，會擔心自己的程式被要求公開。

| 選項 | 後果 |
|---|---|
| 維持 AGPL-3.0-only | 最單純。但對「想讓別的工具也能讀寫這個格式」不利 |
| `schema/` 另用寬鬆的授權（例如 Apache-2.0 或 CC0），`data/catalog/` 與字典用 CC BY 4.0 | 別人可以放心讀寫檔案、引用目錄；程式本身仍是 AGPL |

### 三、產出物不受 AGPL 約束的聲明

用這個工具做出來的設計稿、紙版、零件表是使用者自己的作品，本來就不是 AGPL 的衍生作品。但使用者常常不確定，所以可以在 `README.md` 加一句明確的聲明：

> 用本工具產出的設計稿、紙版、零件表與其他檔案屬於使用者，不受本專案的授權約束。

這只是澄清，不改變授權。

### 四、字典的來源

`docs/shoe-breakdown-dictionary.md` 假設是專案擁有者自己整理、可以公開的。如果其中有來自第三方的內容，需要確認能不能以專案的授權散布。

## 不會變的事

- 真實鞋楦、供應商資料、參考照片不進專案，和授權無關。
- 專案不內建 Pantone 的色號對照表。顏色欄位只存「色彩系統名稱、使用者輸入的代碼、近似色值」。
