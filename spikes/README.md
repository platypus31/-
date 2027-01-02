# 技術驗證

做法的結果事先不知道時，先在這裡做一個小實驗，確定可行再蓋正式的程式。每一項的問題與通過標準列在 `docs/ROADMAP.md` 的「技術驗證」，結果寫成一頁 README 與一頁決策紀錄（`docs/adr/`）。

**這裡不是產品程式。** 實驗的程式求的是把問題問清楚，不求完整：沒有進型別檢查的嚴格模式，不處理所有邊界情況，也不保證介面穩定。正式版在 `packages/` 與 `python/shoemaker/` 重寫，可以參考這裡的算法，不能直接引用這裡的程式。

## 清單

| 資料夾 | 問題 | 狀態 |
|---|---|---|
| `s1_headless_blender/` | 驗證一：Blender 的 Python 模組在沒有螢幕、沒有顯示卡的機器上能不能算圖、寫 DXF？ | 通過 |
| `s2_last_charts/` | 驗證二：線存在楦面地圖上行不行？能不能從一支鞋楦搬到另一支？ | 通過 |
| `s3_flatten_check/` | 驗證三：攤平的誤差報告本身算得對不對？ | 通過 |
| `s4_canvas_kit/` | 驗證四：設計顧問能不能接受先在楦面地圖上畫線、側面圖當即時預覽？ | 材料備好，等設計顧問做。這裡是要交給顧問的東西：1:1 的地圖與側面圖、示範頁、說明與回覆單 |
| `s5_dxf_roundtrip/` | 驗證五：版房實際用的 CAD 讀得進我們的 DXF 嗎？比例對不對？ | 材料備好，等版師做。這裡是要交給版師的東西：R12 與 R2010 的 DXF、同樣內容的 1:1 PDF、說明與檢查單 |
| `s7_side_view/` | 驗證七：能不能直接在側面圖上拖節點、墊照片描線？畫面跟不跟得上？ | 通過 |
| `s10_realism/` | 驗證十：新架構畫得出一雙像真的鞋嗎？格式表達得了一雙完整的鞋嗎？ | 通過。做了四輪，擁有者看過第四輪的圖，判定對產出滿意 |
| `s11_drawing_import/` | 驗證十一：設計師的向量設計圖（轉存成 SVG）能不能直接匯入成設計檔？沒有範本的舊圖能不能自動對位？ | 附條件通過。畫在範本上的圖可以直接匯入；舊圖的自動對位只在變形不大時過，要等真實的設計圖重做，先照退路規劃（墊在底下重描） |
| `s12_core_in_browser/` | 驗證十二：製成核心能不能直接在瀏覽器裡跑？代價多少？ | 做得到；核心要改的三行已經改好，擁有者已採用（決策紀錄 0029） |

## 試看頁（`preview/`）

`preview/` 不是一項技術驗證，是把驗證十的產出排成一頁給設計師看的**設計師試看頁**：向量設計稿、第二套配色、整鞋算圖、拆解圖、材料樣片、換元素的對照，每一區附幾題回饋問卷。它是現在唯一上架的東西（`docs/adr/0025-site-is-the-preview-page-only.md`），怎麼上架與怎麼收回饋見 `docs/DEPLOY.md`。

放在這裡的原因：它展示的是實驗的產出，用的圖直接取自 `s10_realism/`（不另存一份，重算之後不會對不上）；它也是暫時的，正式的設計工作區做好之後就拿掉，不該放進 `apps/` 或 `packages/`。

| 檔案 | 內容 |
|---|---|
| `preview/index.html` | 頁面與問卷的題目。每一題的 `data-question` 是回饋檔裡的代號，改題目文字時不要改它 |
| `preview/preview.css` | 樣式。只用系統字型 |
| `preview/preview.js` | 放大與拖曳；問卷的答案存在瀏覽器裡，可以複製成文字或下載成檔案。不送出任何資料 |

規矩（打包時與 `npm run check` 都會檢查，寫在 `tools/site.mjs`）：純靜態、不加框架、不引用任何外部網址、頁面上不出現任何人的姓名或聯絡方式；要放進網站的檔列在 `tools/site.mjs` 的清單裡，沒列的不會上架，列了但沒被頁面用到的會被擋下。

```
npm run build && open dist/index.html
```

之後拿掉試看頁時要動的地方：刪掉 `preview/`；`tools/site.mjs` 的清單換成新的網站內容（「不上架舊版」的檢查要留著）；`tools/tests/site.test.ts` 跟著改；`eslint.config.js` 裡給 `spikes/preview` 的那一段拿掉；`docs/DEPLOY.md`、根目錄 `README.md` 與這一節一起更新。

## 和正式模組的對照（`parity/`）

`parity/` 也不是一項技術驗證。階段 1a 把 `common/` 的做法改寫成正式的製成核心（`python/shoemaker/`）；改寫時換了幾個做法，所以要有指令在三支示範鞋楦與三份示範設計檔上把兩邊各跑一次，確認該一樣的結果真的一樣：

```
uv run --group spikes python -m spikes.parity.geometry
uv run --group spikes python -m spikes.parity.shoe
uv run --group spikes python -m spikes.parity.assemble
```

| 比什麼 | 正式的模組 | 實驗程式 |
|---|---|---|
| 合併頂點、邊界、帶號體積、封閉檢查 | `shoemaker.mesh` | `common/mesh.py` |
| 攤平的座標與誤差報告 | `shoemaker.flatten` | `common/flatten.py` |
| 讀鞋楦套件、地圖換成 3D 與通用座標 | `shoemaker.last.charts` | `common/charts.py` |
| 設計檔的點、線放到地圖與 3D | `shoemaker.shoe.space` | `common/design.py` |
| 零件在地圖上的區域與真正的邊 | `shoemaker.shoe.regions` | `common/parts.py`、`s10_realism/assemble.py` |
| 鞋面的零件疊起來、長出厚度 | `shoemaker.assemble` | `s10_realism/assemble.py` |

門檻是 1e-6 公釐（比值是相對 1e-6，個數要完全一樣），超過就以失敗結束。刻意不一樣的地方另外列在表裡、不算失敗：落在地圖外面的點（正式的回報距離、不往外延伸）、剛好落在三角形邊上的點（正式的一律選編號最小的三角形）；攤平停下來的條件（讓實驗程式多走到真的不動再比）；零件的網格（正式的整雙一起切，疊起來才不會穿過去，所以比的是同一個位置上的高度）；楦底線與統口邊上的法線（實驗程式倒了約五十度，是它的錯；碰到楦底線的零件體積因此差到一成，差多少列在對照表的最後一欄）（原因寫在 `parity/assemble.py` 開頭）。

放在這裡的原因：只有 `spikes/` 可以同時引用兩邊（正式的程式不引用 `spikes/`，由 `lint-imports` 擋著）。`common/` 與各項驗證的程式是已經發表的結果的依據，這些指令只讀它們、不改它們。之後還有模組從實驗改寫過去時，對照加在這個資料夾。

## 設計稿的樣本（`sheet_sample/`）

`sheet_sample/` 也不是技術驗證：它用示範鞋楦 A 與範例設計檔，照實際設計稿的形式（`docs/design-sheet-format.md`）排出一張規格稿與一張材料色塊圖，證明同一份 3D 資料排得成這種稿。成品包裡正式的設計稿在階段 1a、階段 2 做。

重新產生：`uv run --group spikes python -m spikes.sheet_sample.make_sample`（重跑的結果逐位元組相同）。

## 怎麼跑

需要的函式庫放在另一組依賴裡，平常的安裝不會裝：

```
uv run --group spikes python -m spikes.s3_flatten_check.run
uv run --group spikes python -m spikes.s2_last_charts.run
uv run --group blender --group spikes python -m spikes.s1_headless_blender.run
```

驗證一另外要 `blender` 這一組（Blender 的 Python 模組，384 MiB）。

驗證七有一半在瀏覽器裡跑，要這台機器上另外裝好 Playwright 與 Chromium（專案本身不依賴它們，所以不在 CI 裡）：

```
uv sync --locked --group spikes && npx tsx spikes/s7_side_view/collect.ts
```

跑完之後 `spikes/s7_side_view/out/index.html` 是一個可以直接用瀏覽器開的編輯頁。

驗證十要 `blender` 與 `spikes` 兩組，算七張圖加一張樣片約 15 分鐘，不在 CI 裡：

```
uv sync --locked --group blender --group spikes
uv run --no-sync python -m spikes.s10_realism.collect
```

驗證四、五的材料包（要交給設計顧問與版師的檔）各約 1 分鐘。驗證四只要 `spikes` 這一組；驗證五另外要 `blender` 那一組裡的 DXF 函式庫：

```
uv sync --locked --group blender --group spikes
uv run --no-sync python -m spikes.s4_canvas_kit.make
uv run --no-sync python -m spikes.s5_dxf_roundtrip.make
```

這兩項要真人做，程式只把材料備好、檢查檔案本身沒有問題；跑完顯示的「通過」是自我檢查，不是驗證的結果。

驗證十二也在瀏覽器裡跑，另外要把 Pyodide 的套件包（兩個版本共約 750 MB）下載到版本庫之外，所以不在 CI 裡。下載的指令見 `s12_core_in_browser/README.md`：

```
uv run python -m spikes.s12_core_in_browser.collect 工作資料夾
```

它是一份量測：門檻沒過會寫進結果，但跑得完就以 0 結束。

每一項跑完會重寫自己資料夾裡的 `results.json` 與圖，有任何一項沒過就以 1 結束（驗證十二例外，見上）。`npm run check` 之後這一組函式庫會被移除，再跑上面的指令會自動裝回來。

## 共用的程式（`common/`）

| 檔案 | 內容 |
|---|---|
| `demo_last.py` | 用參數算出一支示範鞋楦的網格、基準線與基準點 |
| `mesh.py` | 網格的基本工具：合併頂點、面積、體積、邊界、是否封閉 |
| `flatten.py` | 兩種攤平演算法與誤差報告 |
| `charts.py` | 楦面地圖與通用座標：怎麼算、怎麼存、怎麼查 |
| `design.py` | 把設計檔的點與線放到鞋楦上；跨中線的方向；搬到另一支鞋楦 |
| `parts.py` | 零件在地圖上的範圍、面積、3D 網格 |
| `plot.py` | 畫圖用的投影與明暗 |
| `pattern_files.py` | 逐零件攤平成紙版的外形；寫 DXF、讀回來檢查 |
| `print_pages.py` | 要印出來交給人的紙本：1:1 的頁面、100 mm 校正尺、分頁與對位記號、可以勾選的表單；存成逐位元組可以重現的 PDF，並讀回來量校正尺。字型沒有的字當成錯誤 |
| `kit.py` | 材料包共用的檢查：經由正式的讀取函式讀設計檔、換程序重跑比對位元組、存進 git 再取出來比對位元組 |

## 示範鞋楦

`python -m spikes.make_demo_lasts` 把三支示範鞋楦寫到 `data/lasts/`；加上 `--check` 只比對、不寫檔。

三支都是程式用參數算出來的外形：不是掃描，不參照任何商業鞋楦，也沒有經過版師確認。它們只用來驗證流程，**用它們做出來的紙版不能拿去打樣**。同一台機器上重新產生的結果逐位元組相同；不同機器的浮點數運算可能差在最後一位，所以這項比對沒有放進 CI。

改了產生的程式之後，套件的指紋會變，綁在舊指紋上的設計檔（`s2_last_charts/example.shoe.json`）要跟著重新產生。
