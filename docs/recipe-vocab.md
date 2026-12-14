# 製鞋匠「模組參數語言」（recipe）

每個元素可以附一個 recipe，工具會把它套到目前這雙鞋。只能用下列鍵與值；表達不了就填 needs_new_module 說明需要什麼新模組。

## p（比例數值）
sh 後跟鞋底厚度(14-70)｜sf 前掌鞋底厚度(12-60)｜ts 鞋頭翹度(0-34)｜H 鞋口高度(60-230；低筒約 70-110、中筒 130-170、靴 170-230)｜dip 鞋口弧度(0-40)｜ot 大底厚度(0-20)｜lug 大底齒深(0-12)｜toeH 鞋頭高度(28-66)｜vampH 鞋背高度(44-100)｜hr 搖椅後跟(0-24)

## f（造型開關與樣式）
toe: cap|wing|bumper|none ｜ heel: low|high|none ｜ heelTab: tab|loop|fin
side: stripe|bands|swoop|wave|dwave|bolt|chevron|fan|arc|shard|lattice|window|wing|split|dots|heelwrap|none
lacing: std|speed|dial|zip|none ｜ tread: flex|chevron|block|waffle|herring|hex ｜ mudR: full|front|rear
last（楦頭形狀）: std|round|square|point ｜ closure（鞋耳結構）: none|derby|oxford
sideGrad: none|fade|two|dark ｜ midGrad（中底漸層）: none|fade|two|tri（後跟淺色→中段點綴色→前掌深色）
布林：gillie(吉利式無鞋眼), laceFlat(扁平鞋帶), jute(繩編大底), stack(層疊皮革後跟), brogue(雕花沖孔), moc(莫卡辛縫線), penny(便士帶), kiltie(流蘇鞋舌), monk(孟克扣帶), dring(D 環鞋眼), boat360(360° 環繞綁帶), welt(沿條車線), crash(分段後跟大底), mud, saddle, clip, sock, perf, plate, airWin, cables, pods, swallow, wavePlate, saw, foxing, reflect, pocket, crash, foldTongue, strap, tabi, wideToe, split(雙色中底), cup(杯底車線), facet(大底幾何紋), rocker, halftone, stripes(點綴織帶), bridge(中底鏤空橋接，足弓段上下兩層分開), midDots(中底網點), tab(後跟提帶), shield(前掌防石墊，只在爆炸圖出現), plate(推進板，爆炸圖會拆成獨立一片)
數值：cage(支撐條數 0-6), flow(面板線 0-5), sideLayers(0-4), sockH(8-40), eyelets(3-11)

## prof（描出來的外側輪廓，選用）
格式 {"hx":鞋底往後跟外伸出的長度(0-56),"st":[…],"bt":[…],"top":[…]}，三個陣列都是「離地高度」（側視圖單位，鞋面長度＝500），由後往前等距取樣、各 5–81 個數值：
st 鞋底上緣、bt 鞋底下緣（這兩條從鞋底最後端量到鞋尖）、top 鞋面上緣（從鞋面後緣量到鞋尖）。
另外可以加 w（鞋面半寬）和 sw（鞋底半寬）兩個陣列，同樣由鞋底最後端量到鞋尖、單位相同；有給的話 3D 的寬度照它，不用俯視圖推。
有 prof 時，外側輪廓照這三條線畫，p 裡的 sh／sf／ts／H／dip／hr 只影響後跟圖；在「細調」可以關掉改回數值鞋型。

## tex（部位材質）
格式 {"部位":["紋理","材料名稱"]}
部位：upper, tongue, toe, side, heel, mud, midsole, midsole2（雙色中底的上層）, outsole, lining, collar, eyestay, laces, tab, accent, strap, gore, cage, saddle, clip
紋理：knit, mesh, suede, nylon, leather, tpu, eva, rubber, metal, pellet, wool, jute

## colors（部位顏色）
格式 {"部位":{"code":"Pantone 色號或空字串","cname":"色名","hex":"#RRGGBB"}}
只能用：官方可查證的 Pantone 色號＋色值，或中性色（白 #F2F1EC、黑 #232323、灰 #8B8D8F、米白 #E6DFD0、生膠 #B8864B）。不可自己估色值。

## 範例
{"p":{"sh":18,"sf":16,"ts":4},"f":{"toe":"cap","side":"none"},"tex":{"toe":["suede","反毛皮 T 字鞋頭"],"outsole":["rubber","生膠"]},"colors":{"outsole":{"code":"","cname":"生膠","hex":"#B8864B"}}}

## 元素資料格式（data/elements.json 每筆）
{"id":"elNNN","name":"通用名稱","kind":"sole|upper|heel|toe|lacing|material|color|silhouette","desc":"說明","era":"classic｜brand｜西元年（如 2026）","recipe":{…}或省略}

## 參數化紋路（大底與中底側牆）

定義在 `src/render/tread-patterns.js`，範圍要和 `tools/add_elements.py` 的 `FENUM`／`FNUM` 同步。

大底（畫在 BOTTOM 圖）：

- `tpType`: none|zigzag|wave|flow|rings|ripple|lattice|studs（none 表示用上面的基本 `tread`）
- `tpPitch` 6–30 線距 ｜ `tpAmp` 0–40 起伏幅度 ｜ `tpFreq` 0.02–0.2 起伏頻率 ｜ `tpWarp` 0–1 變形強度
- `tpAngle` -45–45 方向 ｜ `tpSeed` 1–999 變形種子 ｜ `tpW` 0.6–8 線條粗細 ｜ `tpPress` 0–1 著地點加粗
- 分區：`tpTypeB`: same|（同上各類型）後跟區紋路 ｜ `tpSplit` 200–470 分界位置 ｜ `tpPitchB` 6–30 後跟區線距

中底側牆（畫在側面圖）：

- `msTex`: none|ribs|wave|zigzag|lattice|flow|dots
- `msPitch` 3–16 ｜ `msAmp` 0–10 ｜ `msFreq` 0.03–0.4 ｜ `msW` 0.3–4 線條粗細 ｜ `msPress` 0–1 後跟加粗
