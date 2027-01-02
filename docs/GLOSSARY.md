# 名詞對照

文件用中文、程式用英文。這張表把兩邊對起來：看到一個中文名詞，查它在程式裡叫什麼、從哪個檔讀起。

- 「程式裡的名稱」是實際的識別字：類別、函式、常數，或檔案裡的欄位名（欄位名前面寫出它在哪個區塊，例如 `parts.layer`）。同一個概念兩種語言都有時，TypeScript 在前、Python 在後，「定義在哪個檔」照同樣的順序。
- 設計檔在 Python 裡是一般的字典，沒有另外的類別，欄位名就是檔案裡的欄位名。
- 每個欄位完整的定義在 `docs/spec/`；這裡只有一句話。目錄編號（例如 `UP-005`）的中文名稱在 `data/catalog/components.json`。

## 檔案與套件

| 中文名詞 | 程式裡的名稱 | 定義在哪個檔 | 一句話說明 |
|---|---|---|---|
| 設計檔 | `shoeFileSchema`、`Shoe`；`read_shoe` | `packages/model/src/shoe.ts`；`python/shoemaker/shoe/__init__.py` | 一雙鞋的設計，副檔名 `.shoe.json`，是設計的唯一來源 |
| 鞋楦套件 | `lastFileSchema`；`LastCharts` | `packages/model/src/last.ts`；`python/shoemaker/last/charts.py` | 一支鞋楦的中繼資料加上旁邊的網格與地圖 |
| 鞋底套件 | `soleFileSchema`；`SolePackage`、`SoleLayer` | `packages/model/src/sole.ts`；`python/shoemaker/sole/package.py` | 一個鞋底，每一層一個封閉的網格；設計檔只引用它 |
| 素材包（零件庫） | `libraryPackSchema`；`read_pack` | `packages/library/src/schema.ts`；`python/shoemaker/library/__init__.py` | 一包可以重複使用的卡片 |
| 目錄 | `createCatalog`、`Catalog`；`CatalogFiles` | `packages/catalog/src/catalog.ts`；`python/shoemaker/catalog/__init__.py` | 零件、材料、鞋款的分類資料，不含任何一雙鞋的設計 |
| 指紋 | `hash`；`content_hash`、`fingerprint` | `packages/model/src/shoe.ts`；`python/shoemaker/last/__init__.py` | 檔案內容的 SHA-256；套件的指紋是它的中繼資料檔的指紋 |
| 修訂序號 | `revision` | `packages/model/src/shoe.ts` | 每做一個操作加一，復原與重做也加一，只會變大 |
| 標準寫法 | `canonicalShoe`、`serializeShoe`；`normalize` | `packages/model/src/canonical.ts`、`packages/model/src/serialize.ts`；`python/shoemaker/shoe/__init__.py` | 同樣的內容只有一種寫法；Python 只讀不寫，所以只整理數字的精度 |
| 升級 | `upgradeShoe`；`upgrade_shoe` | `packages/model/src/upgrade.ts`；`python/shoemaker/shoe/upgrade.py` | 舊版本的設計檔讀進來時，一步一步變成現在的版本 |

## 鞋楦與位置

| 中文名詞 | 程式裡的名稱 | 定義在哪個檔 | 一句話說明 |
|---|---|---|---|
| 楦面地圖 | `CHARTS`、`ChartId`；`Chart`、`ChartLookup` | `packages/model/src/constants.ts`；`python/shoemaker/last/charts.py` | 鞋楦內側（`medial`）、外側（`lateral`）各一張攤平的圖，單位公釐；線的座標存在這上面 |
| 通用座標 | `Chart.shared`、`to_shared_many`、`from_shared_many` | `python/shoemaker/last/charts.py` | 每支鞋楦都對到同一個外框的座標，用來把線搬到別支鞋楦 |
| 基準線 | `DATUM_LINES`、`DatumLineId`；`DatumLine` | `packages/model/src/constants.ts`；`python/shoemaker/last/charts.py` | 地圖的四條邊界；掛在上面的點記比例 `t`（0 到 1） |
| 中線 | `front-center`、`back-center` | `packages/model/src/constants.ts` | 前中線與後中線，兩張地圖在這裡接起來 |
| 楦底線 | `feather-medial`、`feather-lateral` | `packages/model/src/constants.ts` | 鞋面與楦底交界的折角，內外側各一條 |
| 統口 | `top-front`、`top-back` | `spikes/common/demo_last.py` | 鞋楦最上面的開口（楦頂面的邊）。程式沒有替整圈取名，只有前後兩個基準點，也就是兩條中線 `t = 1` 的那一端 |
| 基準點 | `JUNCTIONS`；`LastCharts.landmarks` | `packages/model/src/constants.ts`；`python/shoemaker/last/charts.py` | 鞋頭點、後跟點等有名稱的位置；鞋頭點與後跟點一律寫成中線的 `t = 0` |
| 往裡偏的點 | `insetSchema`；`LastSpace.beside` | `packages/model/src/network.ts`；`python/shoemaker/shoe/space.py` | 掛在基準線上，再往地圖裡面走固定公釐的點 |
| 設計放到鞋楦上 | `LastSpace` | `python/shoemaker/shoe/space.py` | 一份設計檔加一支鞋楦，問得到每個點、每條線的位置 |
| 貼合線 | `EDGE_ROLES`、`bite-line` | `packages/model/src/network.ts` | 鞋面與鞋底側牆交界的線，是線的一種特殊用途（`edges.role`） |

## 設計的內容

| 中文名詞 | 程式裡的名稱 | 定義在哪個檔 | 一句話說明 |
|---|---|---|---|
| 線網（點與線） | `pointSchema`、`edgeSchema`；`points`、`edges` | `packages/model/src/network.ts`；`packages/model/src/shoe.ts` | 點與線各有代號，相鄰的零件共用同一條線 |
| 控制桿 | `edges.h1`、`edges.h2` | `packages/model/src/network.ts` | 曲線的兩個控制點，記的是相對於起點、終點的位移 |
| 零件 | `partSchema`、`Part`；`parts` | `packages/model/src/network.ts` | 鞋面的一片，邊界是一串「哪條線、哪個方向」 |
| 零件的區域 | `part_regions`、`part_edges`、`Region` | `python/shoemaker/shoe/regions.py` | 零件在每張地圖上蓋住的多邊形；真正的邊另外算，不含沿中線補上的那一段 |
| 疊合順序（層次） | `parts.layer`；`Assembly` | `packages/model/src/network.ts`；`python/shoemaker/assemble/stack.py` | 數字大的在上面；同一層不能重疊 |
| 做法 | `JOINS`；`parts.join` | `packages/model/src/constants.ts`；`packages/model/src/network.ts` | 這一片怎麼固定在底下那一層：車縫、熱貼、膠貼、高週波 |
| 泡棉 | `paddingSchema`、`parts.padding`；`Assembly.padding` | `packages/model/src/network.ts`；`python/shoemaker/assemble/stack.py` | 這一片底下墊的泡棉，邊緣薄、裡面厚 |
| 群組 | `groupSchema`；`groups` | `packages/model/src/network.ts`；`packages/model/src/shoe.ts` | 一起替換、一起移動的線與零件 |
| 細節 | `detailSchema`、`DETAIL_KINDS`；`detail_rows` | `packages/model/src/details.ts`；`python/shoemaker/pack/bom.py` | 做在零件上的東西，九種；成品包的紙版、3D 與零件表都有 |
| 細節的位置 | `detail_marks`、`design_marks`；`DetailMarks` | `python/shoemaker/shoe/details.py` | 細節在楦面地圖上是哪些線、孔、網點與套結；紙版與 3D 用同一份 |
| 細節的 3D | `trim`；`Trim`；`detail-not-in-3d` | `python/shoemaker/assemble/trim.py` | 一筆細節在 3D 裡的網格，加上長度與數量。哪些是真的形狀、哪些是示意，見 `docs/spec/pack.md` 的「3D 裡的細節」 |
| 真的洞 | `Assembly.openings`、`HOLE_ROOM`；`detail-hole-not-cut` | `python/shoemaker/assemble/stack.py` | 在零件的網格上切出來的孔。離邊或離另一個孔太近的不切，改貼圓片 |
| 設計線 | `Marks`、`MarkLine`、`MarkCircle`；`Marker`；`MARK_LAYERS` | `python/shoemaker/pack/patterns.py`；`python/shoemaker/pack/marks.py` | 畫在紙版外形裡面的線與圓：車線（`STITCH`）、孔（`HOLE`）、表面的做工（`DECO`）、上片的邊線（`OVERLAY`）。規則在 `docs/spec/pack.md` |
| 上片的邊線（對位線） | `OVERLAY`；`Marker._overlays` | `python/shoemaker/pack/marks.py` | 壓在上面的那一片的邊，畫在緊貼在它底下的那一片紙版上，貼合時對位用 |
| 內縮線 | `LineMark`（`role` 是 `inset`） | `python/shoemaker/shoe/details.py` | 零件裡離邊剛好某個距離的那些點連成的線，車線、沖孔都走在上面 |
| 車線 | `stitch`、`STITCH_STYLES` | `packages/model/src/details.ts` | 細節的一種：離邊多遠、針距、樣式 |
| 鞋眼 | `eyelets` | `packages/model/src/details.ts` | 細節的一種：沿著開口的邊排一排孔 |
| 鞋帶 | `laceSchema`、`lace`；`Lace`；`lace_row` | `packages/model/src/shoe.ts`；`python/shoemaker/assemble/lace.py`；`python/shoemaker/pack/bom.py` | 寬、厚、要不要打蝴蝶結；整雙鞋一筆。製成核心用固定的穿法做成 3D，算出穿好的長度 |
| 夾層的硬件 | `innerSchema`、`inner`；`inner_part` | `packages/model/src/shoe.ts`；`python/shoemaker/assemble/inner.py` | 夾在面布與內裡之間的零件，外形由鞋楦與幾個尺寸推出來 |
| 硬襯 | `Stiffener`、`STIFFENERS` | `python/shoemaker/assemble/inner.py` | 後跟硬襯 `UR-003` 與鞋頭硬襯 `UR-001` |
| 中底布 | `INSOLE_BOARD`、`last_bottom` | `python/shoemaker/assemble/inner.py` | `IN-002`，就是鞋楦的底面 |
| 配色方案 | `colorwaySchema`、`colorways` | `packages/model/src/shoe.ts` | 同一個外形的一種外觀：每個零件、細節、鞋底層用什麼材料與顏色 |
| 材料 | `materialSchema`、`materials` | `packages/model/src/shoe.ts` | 內嵌在設計檔裡、實際用到的材料，有厚度與密度 |
| 色號 | `swatchSchema`、`swatch` | `packages/model/src/shoe.ts` | 色卡上的系統與號碼；旁邊的 `color` 只是螢幕近似色 |
| 操作 | `operationSchema`、`apply` | `packages/model/src/operations.ts` | 修改設計檔的唯一入口；一筆資料，套用後得到新文件 |
| 復原與重做 | `History`、`undo`、`redo`；`Patch` | `packages/model/src/history.ts`；`packages/model/src/patch.ts` | 用操作算出的差異反過來套 |
| 診斷 | `DIAGNOSTICS`、`diagnose`；`diagnose` | `packages/model/src/diagnostics.ts`；`python/shoemaker/shoe/check.py` | 形狀沒錯、但內容說不通的地方，列成有代號的清單 |

## 目錄與零件庫

| 中文名詞 | 程式裡的名稱 | 定義在哪個檔 | 一句話說明 |
|---|---|---|---|
| 零件種類 | `componentSchema`、`ComponentType` | `packages/catalog/src/schema.ts` | 目錄裡的一種零件，編號像 `UP-005`；設計檔的 `parts.code` 指向它 |
| 材料類別 | `materialClassSchema`、`MaterialClass` | `packages/catalog/src/schema.ts` | 網布、合成皮這一級的分類，不是某一款材料 |
| 鞋款 | `categorySchema`、`ShoeCategory` | `packages/catalog/src/schema.ts` | 公路慢跑鞋這一級的分類；設計檔的 `brief.category` 指向它 |
| 部位 | `ZONES` | `packages/catalog/src/schema.ts` | 在鞋子的哪一段 |
| 結構系統 | `SYSTEMS` | `packages/catalog/src/schema.ts` | 在鞋子上負責什麼；3D 檔照它分組 |
| 貨架（庫別） | `SHELVES`、`Shelf` | `packages/catalog/src/schema.ts` | 卡片放在哪一個庫，十二個；規格裡寫「庫別」，和「貨架」是同一件事 |
| 素材卡 | `libraryItemSchema`、`LibraryItem` | `packages/library/src/schema.ts`、`packages/library/src/pack.ts` | 一筆素材的共用表頭；可以只有文字、還沒有外形 |

## 製成與成品包

| 中文名詞 | 程式裡的名稱 | 定義在哪個檔 | 一句話說明 |
|---|---|---|---|
| 一片網格、實體 | `Sheet`、`Solid` | `python/shoemaker/assemble/sheet.py` | 貼著鞋楦、還沒有厚度的一片；長出厚度之後的封閉實體 |
| 攤平 | `flatten`、`Flattened` | `python/shoemaker/flatten.py` | 把彎的一片變成平面；和曲線換成折線的 `flatten` 同名，不是同一件事 |
| 變形 | `distortion`、`DistortionSummary` | `python/shoemaker/flatten.py` | 攤平之後每條邊、每個三角形變了多少 |
| 片（紙版） | `Piece`、`part_piece`、`inner_piece` | `python/shoemaker/pack/patterns.py` | 攤平、擺正好的一片：外形、挖空、中線、變形，以及攤平的網格（`FlatMesh`，把地圖上的點與線換到紙版上用） |
| 哪一腳、哪一面朝上 | `LastCharts.foot`、`LastCharts.size`；`FACE_UP`、`STAMPS` | `python/shoemaker/last/charts.py`；`python/shoemaker/pack/build.py` | 紙版是鞋楦那一腳的，朝上的是離開鞋楦的那一面；另一腳要鏡射（`docs/spec/pack.md`） |
| 淨版 | `NOTICE`；`patterns/net.pdf` | `python/shoemaker/pack/build.py` | 沒有縫份、搭接與結幫加量的紙版。程式裡沒有獨立的型別，現在所有的 `Piece` 都是淨版 |
| 成品包 | `Pack`、`build_pack` | `python/shoemaker/pack/build.py` | 交給版師的整個資料夾 |
| 零件表 | `Row`、`write_csv`、`write_json` | `python/shoemaker/pack/bom.py` | 一列一樣東西：材料、厚度、面積、估計重量 |
| 製成前的診斷 | `preflight`、`Preflight`、`Finding` | `python/shoemaker/pack/preflight.py` | 動手之前把做不下去的地方一次列齊 |
| 暫定值 | `Assumption`、`ASSUMED_THICKNESS` | `python/shoemaker/pack/preflight.py` | 設計沒寫厚度時補的數字，一定跟著一條警告 |
| 有代號的錯誤 | `CodedError` | `python/shoemaker/errors.py` | 算不下去時丟的例外：代號、位置、說明 |
