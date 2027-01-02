# 鞋類大部分解、細部分解與常用材料字典

> **收錄說明**：這是專案零件目錄的來源文件（v1.0），內容照原文收錄，只做兩種調整：表格與標題改成 GitHub 可以顯示的格式；五處商品名改成通用名稱（依本專案的素材規則）。整理成資料的版本在 `data/catalog/`，欄位說明見 `docs/spec/catalog.md`，請設計顧問確認的清單見 `docs/catalog-review.md`。

版本：1.0\
用途：鞋款設計、鞋類工程、打樣溝通、供應鏈管理與 BOM（Bill of Materials）建置

> 本文件以一般運動鞋／休閒鞋為主要參考架構，並兼顧跑鞋、訓練鞋、登山鞋及部分工作鞋的常見結構。不同鞋型、品牌與工法會有零件合併、拆分或命名差異；表內材料為常見選項，不代表每個零件都適用所有材料。

---

## 1. 鞋類整體大部分解總覽

| 主模組 | 英文 | 主要範圍 |
|---|---|---|
| A. 鞋面外部結構 | Upper – Exterior | 鞋面主體、裁片、外覆片、鞋帶系統及外部裝飾 |
| B. 鞋面補強與支撐 | Upper Reinforcement & Support | 鞋頭補強、後跟硬襯、側向支撐及局部補強 |
| C. 鞋舌與鞋口系統 | Tongue & Collar | 鞋舌、鞋口泡棉、鞋領包邊及後跟拉環 |
| D. 鞋內裡系統 | Lining System | 鞋身內裡、鞋舌內裡、後跟內裡及防磨材料 |
| E. 鞋內底系統 | Insole / Footbed System | Strobel、鞋墊、鞋墊泡棉、足弓及後跟墊片 |
| F. 中底系統 | Midsole System | 緩震發泡材料、支撐片、穩定結構及中底外觀件 |
| G. 大底系統 | Outsole System | 接地橡膠、耐磨區、止滑紋路及分區底片 |
| H. 鞋面－鞋底接合與製程 | Lasting & Assembly | 沿條、黏著劑、接合層、車縫線及製程補強材料 |
| I. 功能與附屬零件 | Functional & Accessories | 防水膜、反光件、金屬／塑膠配件、標籤及裝飾件 |

### 1.1 典型鞋款的結構關係（由上而下）

1. 鞋帶與鞋帶孔／鞋帶環
2. 鞋舌與鞋口泡棉
3. 鞋面裁片及外覆補強
4. 鞋面內裡與局部補強襯
5. 鞋內底（Strobel Board 或其他鞋面底部結構）
6. 可拆式鞋墊（Sockliner）
7. 中底（Midsole）
8. 大底（Outsole）

**注意：** 鞋墊（Sockliner／Insole）、Strobel Board、Lasting Board 是不同概念。Strobel Board 通常是鞋面底部的縫合底布；Lasting Board 是傳統繃幫結構中用於定型及支撐的底板；Sockliner 則通常是使用者腳底直接接觸、可拆或不可拆的鞋墊。

---

## 2. A. 鞋面外部結構（Upper – Exterior）

鞋面負責包覆足部、提供貼合與透氣，並承載鞋款主要外觀。現代運動鞋可能採用單層網布、一體編織或多片裁縫結構。

| 細部分解 | 英文名稱 | 位置／功能 | 常用材料 |
|---|---|---|---|
| 鞋面前片 | Vamp | 覆蓋前腳掌與腳背前段 | 工程網布、針織布、經編布、合成皮、天然皮革 |
| 鞋身側片 | Quarter Panel | 鞋身中後段側面包覆 | 網布、針織布、合成皮、TPU 膜片、熱熔膜 |
| 鞋身內側片 | Medial Quarter | 足部內側鞋身裁片 | 網布、合成皮、熱熔膜、TPU 薄片 |
| 鞋身外側片 | Lateral Quarter | 足部外側鞋身裁片 | 網布、合成皮、TPU 薄片、熱熔膜 |
| 鞋頭外覆片 | Toe Overlay / Toe Cap | 鞋頭外部覆片，提供耐磨或造型 | TPU、合成皮、橡膠、熱熔膜、皮革 |
| 鞋頭防撞片 | Toe Bumper | 鞋頭前端耐磨與防撞 | 橡膠、TPU、耐磨合成材料 |
| 擋泥片 | Mudguard | 鞋面下緣或鞋頭周圍防污、耐磨 | TPU、合成皮、橡膠、塗層織物 |
| 側邊外覆片 | Side Overlay | 側面局部補強與造型 | TPU、熱熔膜、合成皮、皮革 |
| 鞋眼片 | Eyestay | 鞋帶孔所在區域，承受鞋帶拉力 | TPU、合成皮、皮革、織帶、補強網布 |
| 鞋眼片補強 | Eyestay Reinforcement | 防止鞋眼區域變形或撕裂 | 熱熔膜、TPU 薄片、非織布、織帶 |
| 後跟外覆片 | Heel Overlay | 後跟外部包覆及造型 | TPU、合成皮、皮革、熱熔膜 |
| 後跟中線片 | Backstay | 後跟中央外部補強／裝飾 | TPU、合成皮、皮革、織帶 |
| 鞋身裝飾片 | Decorative Overlay | 品牌線條、視覺分區或局部覆片 | TPU、合成皮、反光膜、熱轉印膜 |
| 鞋面透氣網布 | Mesh Panel | 提供透氣及輕量化 | 聚酯網布、尼龍網布、工程網布 |
| 一體式編織鞋面 | Knitted Upper | 以編織結構形成鞋面 | 聚酯紗、尼龍紗、彈性紗、再生紗 |
| 鞋面包邊 | Binding | 裁片邊緣包覆，減少散邊與摩擦 | 聚酯織帶、尼龍織帶、彈性帶 |
| 鞋面縫線 | Upper Stitching | 連接鞋面裁片 | 聚酯縫線、尼龍縫線、高強力縫線 |

### 2.1 鞋面常見材料說明

| 材料 | 英文／縮寫 | 特性與常見用途 |
|---|---|---|
| 聚酯纖維 | Polyester / PET | 強度、尺寸穩定性及耐候性佳；常用網布、針織布、鞋帶與內裡 |
| 尼龍 | Nylon / PA | 耐磨、強度佳；常用網布、織帶、鞋帶及補強布 |
| 彈性纖維 | Elastane / Spandex | 提供伸縮與貼合；常混紡於針織鞋面及鞋口 |
| TPU | Thermoplastic Polyurethane | 可熱壓、射出或貼合；常用外覆片、鞋眼片、補強片及裝飾件 |
| 合成皮 | Synthetic Leather | 表面可做不同紋理與塗層；常用鞋頭、側片、後跟及鞋眼片 |
| 天然皮革 | Leather | 具有柔軟度、耐用性及自然外觀；常見於休閒鞋、皮鞋及部分戶外鞋 |
| 熱熔膜 | Hot-melt Film | 透過熱壓貼合裁片，減少車縫及增加局部支撐；常見 TPU、PU 系 |
| 非織布 | Nonwoven Fabric | 可作為貼合襯材、補強層或內部結構材料 |
| 反光材料 | Reflective Film / Fabric | 提升低光環境可視性；常用鞋身標誌、鞋跟及側片 |

---

## 3. B. 鞋面補強與支撐（Upper Reinforcement & Support）

此模組與鞋面外觀覆片不同，主要任務是維持鞋型、保護足部、分散拉力及提供穩定性。部分補強件會藏在鞋面與內裡之間。

| 細部分解 | 英文名稱 | 位置／功能 | 常用材料 |
|---|---|---|---|
| 鞋頭硬襯 | Toe Puff | 位於鞋頭內部，維持鞋頭形狀 | 熱塑性片材、非織布補強襯、樹脂浸漬材料 |
| 鞋頭軟襯 | Soft Toe Puff | 柔性鞋頭定型與輕度支撐 | 非織布、泡棉複合材料、熱熔襯 |
| 後跟硬襯 | Heel Counter | 位於後跟內部，維持後跟形狀與穩定 | TPU、熱塑性樹脂、纖維複合片、硬質合成材料 |
| 後跟補強片 | Heel Reinforcement | 後跟局部支撐或分散受力 | TPU、熱熔膜、非織布、合成皮 |
| 側向支撐片 | Side Support | 增加鞋身側向穩定與包覆 | TPU、尼龍片、熱塑性片材、複合材料 |
| 中足支撐片 | Midfoot Support | 鞋身中段支撐及鞋帶拉力傳遞 | TPU、尼龍、熱熔膜、織帶 |
| 鞋眼區補強襯 | Eyestay Stiffener | 支撐鞋帶孔區域 | TPU 薄片、非織布、熱熔膜 |
| 鞋帶拉力織帶 | Lace Support Webbing | 將鞋帶拉力分散至鞋身 | 尼龍織帶、聚酯織帶、高強力織帶 |
| 鞋身內部補強布 | Internal Reinforcement Fabric | 加強局部裁片或縫線區 | 尼龍布、聚酯布、非織布、熱熔襯 |
| 防撕裂補強層 | Tear-resistant Layer | 降低鞋面撕裂風險 | Ripstop Nylon、UHMWPE 混紡布、補強網布 |

**命名提醒：**

- Toe Cap 常指鞋頭外部覆片；Toe Puff 通常指鞋頭內部定型硬襯，兩者不宜混為一談。
- Heel Overlay 是後跟外部覆片；Heel Counter 是後跟內部硬質支撐件。
- Backstay 多指後跟中央外部裁片或補強片，依鞋廠版型定義可能略有差異。

---

## 4. C. 鞋舌與鞋口系統（Tongue & Collar）

| 細部分解 | 英文名稱 | 位置／功能 | 常用材料 |
|---|---|---|---|
| 鞋舌主體 | Tongue | 覆蓋腳背，隔開鞋帶壓力 | 網布、針織布、尼龍布、聚酯布 |
| 鞋舌面布 | Tongue Face Fabric | 鞋舌外側表面 | 網布、針織布、合成皮、聚酯布 |
| 鞋舌內裡 | Tongue Lining | 鞋舌內側接觸腳背 | 聚酯布、尼龍布、吸濕排汗布 |
| 鞋舌泡棉 | Tongue Foam | 緩衝鞋帶壓力 | PU Foam、PE Foam、EVA Foam |
| 鞋舌固定片 | Tongue Gusset | 連接鞋舌與鞋身，減少鞋舌偏移 | 鞋面網布、彈性布、針織布 |
| 鞋舌標 | Tongue Label | 品牌、尺寸或產品資訊 | 聚酯織標、尼龍標、TPU 標、印刷標 |
| 鞋口／鞋領 | Collar | 鞋口周圍包覆腳踝 | 網布、針織布、合成皮、內裡布 |
| 鞋領泡棉 | Collar Foam | 增加腳踝周圍舒適度與包覆 | PU Foam、PE Foam、EVA Foam |
| 鞋口滾邊 | Collar Binding | 包覆鞋口裁片邊緣 | 聚酯織帶、尼龍織帶、彈性帶 |
| 後跟拉環 | Heel Pull Tab | 方便穿脫 | 尼龍織帶、聚酯織帶、TPU、合成皮 |
| 鞋口彈性片 | Collar Elastic | 改善穿脫與貼合 | 彈性布、橡筋、彈性針織布 |

---

## 5. D. 鞋內裡系統（Lining System）

| 細部分解 | 英文名稱 | 位置／功能 | 常用材料 |
|---|---|---|---|
| 鞋身內裡 | Quarter Lining | 鞋身內側襯裡 | 聚酯布、尼龍布、網布、超纖 |
| 鞋頭內裡 | Vamp Lining | 鞋頭及前掌內側襯裡 | 網布、聚酯布、尼龍布 |
| 後跟內裡 | Heel Lining | 後跟接觸區，兼顧耐磨與舒適 | 耐磨聚酯布、超纖、麂皮布、尼龍布 |
| 鞋舌內裡 | Tongue Lining | 鞋舌內側 | 聚酯布、尼龍布、吸濕排汗布 |
| 鞋眼區內襯 | Eyestay Lining | 鞋眼片內側補強及隔離 | 非織布、網布、聚酯布 |
| 鞋內防磨布 | Anti-abrasion Lining | 容易摩擦區域的耐磨襯裡 | 高密度聚酯布、尼龍布、超纖 |
| 吸濕排汗內裡 | Moisture-wicking Lining | 幫助汗液擴散與乾燥 | 親水處理聚酯布、尼龍布、功能性針織布 |
| 防水透濕膜 | Waterproof-breathable Membrane | 阻隔液態水並允許水蒸氣通過 | ePTFE、PU 膜、親水性 PU 膜 |
| 內裡貼合層 | Lining Lamination Layer | 將內裡與泡棉或膜材貼合 | PU 膠、熱熔膠膜、薄型泡棉 |

---

## 6. E. 鞋內底系統（Insole / Footbed System）

| 細部分解 | 英文名稱 | 位置／功能 | 常用材料 |
|---|---|---|---|
| 針車中底布 | Strobel Board | 鞋面底部布片，通常與鞋面底緣車縫 | 聚酯布、尼龍布、無紡布、複合布 |
| 定型中底板 | Lasting Board | 繃幫鞋款的底部定型及支撐板 | 纖維板、非織布板、熱塑性片材、皮革纖維板 |
| 可拆式鞋墊 | Removable Sockliner | 腳底直接接觸的可拆鞋墊 | PU Foam、EVA、PU／布複合、開孔 PU 泡棉 |
| 鞋墊面布 | Sockliner Top Cloth | 鞋墊最上層接觸足底的布面 | 聚酯布、尼龍布、網布、吸濕排汗布 |
| 鞋墊泡棉 | Sockliner Foam | 鞋墊緩衝層 | PU Foam、EVA Foam、PU 開孔泡棉 |
| 鞋墊底布 | Sockliner Bottom Fabric | 鞋墊底面覆布或貼合層 | 聚酯布、非織布、網布 |
| 鞋墊支撐片 | Sockliner Support | 鞋墊局部支撐或定型 | TPU、纖維板、尼龍片 |
| 足弓墊 | Arch Pad | 足弓區域填充或支撐 | PU Foam、EVA、TPU、硬質支撐片 |
| 後跟墊 | Heel Pad | 後跟局部緩衝 | PU Foam、EVA、微孔聚氨酯 |
| 前掌墊 | Forefoot Pad | 前掌局部緩衝 | PU Foam、EVA、微孔聚氨酯 |
| 防滑底層 | Anti-slip Bottom Layer | 降低鞋墊在鞋內滑動 | 防滑印刷層、矽膠點膠、摩擦係數較高的布料 |
| 抗菌／除臭處理層 | Antimicrobial / Odor-control Treatment | 降低異味或微生物滋生 | 依供應商配方的功能性整理劑；需確認法規及耐久性 |

---

## 7. F. 中底系統（Midsole System）

中底主要負責緩震、回彈、支撐、穩定及步態過渡。材料名稱與發泡製程應分開記錄；例如 EVA 是材料類別，超臨界發泡是製程／發泡技術描述。

| 細部分解 | 英文名稱 | 位置／功能 | 常用材料 |
|---|---|---|---|
| 中底主體 | Midsole Core | 中底主要緩震體 | EVA、PEBA、TPU Foam、超臨界發泡材料、PU |
| 中底上層 | Top Midsole Layer | 靠近鞋墊或足底的緩震層 | EVA、PEBA、PU Foam、TPU Foam |
| 中底下層 | Bottom Midsole Layer | 靠近大底的支撐或緩震層 | EVA、超臨界 EVA、TPU Foam、PU |
| 前掌中底 | Forefoot Midsole | 前掌緩震與推進 | EVA、PEBA、TPU Foam、PU |
| 後跟中底 | Heel Midsole | 後跟落地緩震 | EVA、PU、TPU Foam、PEBA |
| 中底側牆 | Midsole Sidewall | 中底外側包覆、穩定與造型 | EVA、TPU、PU、橡膠複合材料 |
| 後跟楔形塊 | Heel Wedge | 後跟高度、緩震或幾何調整 | EVA、PU、TPU Foam |
| 中底穩定塊 | Stability Wedge / Medial Post | 局部支撐或穩定設計 | 高密度 EVA、TPU、硬質發泡材料 |
| 中足抗扭片 | Torsion Shank / Torsion Plate | 限制中足過度扭轉 | TPU、尼龍、PA、複合材料 |
| 碳纖維板 | Carbon-fiber Plate | 提高縱向剛性及推進效率 | 碳纖維複合材料 |
| 尼龍板 | Nylon Plate | 提供一定剛性與推進／穩定效果 | PA6、PA66 或其他尼龍複合材料 |
| 玻纖板 | Fiberglass Plate | 提供板材剛性 | 玻璃纖維複合材料 |
| 足弓支撐件 | Arch Support | 中足支撐 | TPU、尼龍、PA、複合材料 |
| 緩震膠／凝膠件 | Cushioning Insert | 局部緩震或回彈調整 | PU Gel、矽膠、TPE、特殊聚合物 |
| 中底裝飾片 | Midsole Decoration | 品牌或視覺裝飾 | TPU、TPR、油墨、塗層膜 |
| 中底包覆膜 | Midsole Film / Skin | 表面保護、外觀或局部結構 | TPU 膜、PU 膜、塗層材料 |

### 7.1 中底常見材料比較

| 材料 | 英文／縮寫 | 常見特性 | 常見應用／注意事項 |
|---|---|---|---|
| 乙烯－醋酸乙烯酯 | EVA | 輕量、易加工、成本選擇廣 | 常見跑鞋、休閒鞋中底；配方與密度差異大 |
| 聚氨酯 | PU | 可調整軟硬度，耐疲勞表現依配方而異 | 常見舒適鞋、工作鞋及部分中底 |
| 熱塑性聚氨酯發泡 | TPU Foam / E-TPU | 彈性與回彈特性佳，耐用性依配方而異 | 跑鞋及休閒鞋；重量與成本需評估 |
| 聚醚嵌段醯胺 | PEBA | 可做出輕量、高回彈發泡材料 | 高性能跑鞋常見；成本較高 |
| 超臨界發泡 EVA | Supercritical EVA | 可調整泡孔結構與密度 | 是發泡製程描述，實際性能取決於配方與製程 |
| 超臨界發泡 TPU | Supercritical TPU | 可形成輕量彈性泡棉 | 中底或局部緩震件 |
| TPEE | Thermoplastic Polyester Elastomer | 彈性、耐疲勞及機械性能可調 | 特定高性能發泡或支撐應用 |
| 橡膠發泡 | Rubber Foam | 可提供彈性及耐用性 | 特定鞋底結構，需考量重量 |

---

## 8. G. 大底系統（Outsole System）

| 細部分解 | 英文名稱 | 位置／功能 | 常用材料 |
|---|---|---|---|
| 大底主體 | Outsole | 與地面接觸，提供抓地及耐磨 | 橡膠、耐磨橡膠、TPR、TPU |
| 前掌大底 | Forefoot Outsole | 前掌接地、抓地及耐磨 | 橡膠、碳素橡膠、耐磨橡膠 |
| 後跟大底 | Heel Outsole | 後跟接地與耐磨 | 橡膠、耐磨橡膠、TPU |
| 分區橡膠塊 | Rubber Pods | 不同區域配置不同抓地或耐磨材料 | 天然橡膠、合成橡膠、混煉橡膠 |
| 大底止滑齒／紋路 | Outsole Lugs / Tread | 提供抓地及排泥能力 | 橡膠、耐磨橡膠 |
| 大底彎曲溝槽 | Flex Grooves | 協助前掌彎曲 | 模具幾何結構，通常不另加材料 |
| 大底耐磨區 | High-abrasion Rubber Zone | 高磨耗區域加強耐磨 | 碳素橡膠、耐磨合成橡膠 |
| 大底透明區 | Translucent Outsole | 外觀或特定性能設計 | 透明橡膠、透明 TPU／TPR |
| 大底穩定片 | Outsole Stabilizer | 局部穩定或保護 | TPU、硬質橡膠、尼龍 |
| 登山鞋齒塊 | Hiking Lugs | 越野、泥地或岩地抓地 | 高抓地橡膠配方 |
| 大底包邊 | Foxing / Sidewall Rubber | 鞋底側邊包覆或保護 | 橡膠、TPR、TPU |
| 防穿刺層 | Puncture-resistant Layer | 降低尖銳物穿透風險 | 芳綸纖維、複合纖維板、金屬片（依鞋種與標準） |

### 8.1 大底常見材料

| 材料 | 英文／縮寫 | 特性與常見用途 |
|---|---|---|
| 天然橡膠 | Natural Rubber / NR | 彈性及抓地表現佳，配方、耐磨及耐候性需平衡 |
| 丁苯橡膠 | Styrene-butadiene Rubber / SBR | 常用於橡膠配方，耐磨與成本可調 |
| 丁腈橡膠 | Nitrile Rubber / NBR | 耐油性較佳，常見於特定工作鞋用途 |
| 順丁橡膠 | Butadiene Rubber / BR | 常與其他橡膠混煉，以調整彈性、耐磨等性能 |
| 碳素橡膠 | Carbon Rubber | 常用於高耐磨區，實際配方依供應商而異 |
| 熱塑性橡膠 | TPR | 可射出加工，常用休閒鞋及部分鞋底 |
| 熱塑性聚氨酯 | TPU | 耐磨、強度及尺寸穩定性可調，常用支撐件或大底局部 |
| 聚氯乙烯 | PVC | 成本及加工性具優勢，但重量、低溫柔軟性及環境考量需評估 |

---

## 9. H. 鞋面－鞋底接合與製程（Lasting & Assembly）

這一類不一定全部是「成品中可拆解的零件」，但對工廠 BOM、製程 BOM 及品質追溯非常重要。建議將「成品零件」與「製程耗材」分開管理。

| 細部分解 | 英文名稱 | 功能／用途 | 常用材料 |
|---|---|---|---|
| 繃幫沿條／鞋面底緣 | Lasting Margin | 鞋面繃幫後與鞋底接合的預留邊 | 鞋面基布、補強布及相關複合材料 |
| 鞋底黏著劑 | Adhesive / Cement | 黏合鞋面、中底及大底 | PU 膠、水性 PU 膠、橡膠膠、熱熔膠 |
| 底材處理劑 | Primer | 改善特定材料表面接著性 | PU／橡膠／TPU 專用處理劑，依材料配套 |
| 清潔／活化處理劑 | Cleaner / Activator | 清潔或活化接著表面 | 依材料及膠系統指定的處理劑 |
| 接合補強帶 | Reinforcement Tape | 補強鞋面接縫或局部接合 | 尼龍帶、聚酯帶、熱熔補強帶 |
| 車縫線 | Sewing Thread | 鞋面裁片、內裡及配件縫合 | 聚酯線、尼龍線、高強力線 |
| 鞋底填充材料 | Sole Filler | 填補結構空間或調整貼合 | EVA、PU、軟木、纖維板或專用填充料 |
| 沿條 | Welt | 特定鞋型中連接鞋面與鞋底的結構 | 橡膠、皮革、TPU、合成材料 |
| 熱熔膠膜 | Hot-melt Adhesive Film | 貼合鞋面裁片或補強件 | TPU、PA、PES 系熱熔膜 |
| 鞋面定型襯 | Stiffener / Backing | 裁片定型或增加局部硬挺度 | 非織布、熱塑性片材、樹脂處理布 |
| 防水封條 | Seam-sealing Tape | 封閉縫線孔或接縫以提升防水性 | PU 膜、TPU 膜及多層複合封條 |

---

## 10. I. 功能與附屬零件（Functional & Accessories）

| 細部分解 | 英文名稱 | 功能／用途 | 常用材料 |
|---|---|---|---|
| 鞋帶 | Shoelace | 鞋面閉合及包覆調整 | 聚酯、尼龍、棉、反光紗混紡 |
| 鞋帶頭 | Aglet | 防止鞋帶末端散開，方便穿孔 | 醋酸纖維素、塑膠、TPU、金屬 |
| 鞋帶孔 | Eyelet | 鞋帶穿孔及導引 | 金屬、TPU、塑膠、強化縫線孔 |
| 鞋帶環 | Lace Loop | 導引及固定鞋帶 | 尼龍織帶、聚酯織帶、TPU |
| 鞋帶扣／快速扣 | Lace Lock / Toggle | 快速調整鞋帶鬆緊 | POM、尼龍、金屬、TPU |
| 鞋帶裝飾片 | Lace Dubrae | 鞋帶交叉處裝飾或固定 | TPU、金屬、塑膠 |
| 後跟拉環 | Heel Pull Tab | 輔助穿鞋 | 尼龍、聚酯、TPU |
| 品牌標誌 | Logo / Branding | 品牌識別 | TPU、矽膠、刺繡線、印刷油墨、金屬 |
| 尺寸標 | Size Label | 尺寸及規格識別 | 聚酯織標、尼龍標、印刷標 |
| 產地／洗標 | Care / Origin Label | 產地、材料及保養資訊 | 聚酯織標、尼龍標、印刷標 |
| 反光片 | Reflective Element | 增加低光可視性 | 反光膜、反光布、玻璃微珠材料 |
| 防水膜 | Waterproof Membrane | 阻隔液態水 | ePTFE、PU、親水性膜材 |
| 防水拉鍊／配件 | Waterproof Zipper / Hardware | 特定鞋款開口防水 | 尼龍拉鍊、PU 膜、塑膠或金屬配件 |
| 金屬配件 | Metal Hardware | 鞋帶鉤、扣件或裝飾 | 鋁合金、不鏽鋼、鋅合金 |
| 防踢／護趾配件 | Protective Toe Component | 特定工作鞋或安全鞋保護腳趾 | 鋼、鋁合金、複合材料 |
| 防靜電／導電件 | ESD / Conductive Component | 特定工作鞋靜電控制 | 導電纖維、導電橡膠、導電複合材料 |

---

## 11. 鞋類常見材料總表（Material Master）

以下材料總表可作為材料主檔的起始分類。採購與工程建檔時，應再補上供應商牌號、硬度、密度、厚度、顏色、測試規格及環保／法規資料。

### 11.1 纖維與織物

| 材料 | 英文 | 常見應用 |
|---|---|---|
| 聚酯纖維 | Polyester / PET | 網布、針織鞋面、內裡、鞋帶、織帶 |
| 尼龍 | Nylon / PA | 耐磨網布、鞋帶、織帶、補強布 |
| 棉 | Cotton | 休閒鞋布面、鞋帶、部分內裡 |
| 彈性纖維 | Elastane / Spandex | 彈性鞋面、鞋口、內裡混紡 |
| 芳綸 | Aramid | 防穿刺、耐切割或高強度補強 |
| 超高分子量聚乙烯 | UHMWPE | 高強度、耐磨或防撕裂織物 |
| 非織布 | Nonwoven | 鞋頭襯、後跟襯、貼合補強、底板 |
| 微纖維布 | Microfiber Fabric | 鞋面、內裡、鞋墊面布 |
| 網布 | Mesh | 鞋面透氣區、鞋舌、內裡 |

### 11.2 熱塑性塑膠與彈性體

| 材料 | 英文／縮寫 | 常見應用 |
|---|---|---|
| 熱塑性聚氨酯 | TPU | 外覆片、支撐片、鞋眼片、裝飾件、部分大底 |
| 聚氨酯 | PU | 中底、鞋墊泡棉、塗層、黏著劑系統 |
| 聚醯胺／尼龍 | PA | 支撐板、鞋帶扣、補強件 |
| 聚甲醛 | POM | 鞋帶扣、扣件、機械配件 |
| 熱塑性橡膠 | TPR | 大底、包邊、裝飾及局部止滑件 |
| 聚乙烯 | PE | 泡棉、包裝及部分襯材 |
| 聚丙烯 | PP | 部分支撐片、板材及配件 |
| 聚氯乙烯 | PVC | 特定鞋底、塗層及配件 |
| TPE | Thermoplastic Elastomer | 彈性配件、緩衝及支撐件 |
| TPEE | Thermoplastic Polyester Elastomer | 彈性支撐件及特定發泡材料 |

### 11.3 泡棉與緩震材料

| 材料 | 英文 | 常見應用 |
|---|---|---|
| EVA 泡棉 | EVA Foam | 中底、鞋墊、局部緩衝 |
| PU 泡棉 | PU Foam | 鞋墊、鞋舌泡棉、鞋領泡棉、中底 |
| PE 泡棉 | PE Foam | 鞋舌、鞋領、局部緩衝 |
| 開孔 PU 泡棉 | Open-cell PU Foam | 透氣鞋墊、舒適墊層 |
| 微孔 PU | Microcellular PU | 鞋墊及局部緩震 |
| TPU 發泡 | Expanded TPU | 中底及緩震零件 |
| PEBA 發泡 | Expanded PEBA | 高回彈、輕量性能中底 |
| TPEE 發泡 | Expanded TPEE | 特定性能中底 |
| 矽膠 | Silicone | 局部緩衝、防滑點及配件 |

### 11.4 橡膠與鞋底材料

| 材料 | 英文／縮寫 | 常見應用 |
|---|---|---|
| 天然橡膠 | NR | 大底、抓地區 |
| 丁苯橡膠 | SBR | 大底混煉配方 |
| 順丁橡膠 | BR | 大底混煉配方 |
| 丁腈橡膠 | NBR | 耐油工作鞋大底 |
| 三元乙丙橡膠 | EPDM | 特定耐候橡膠配件；鞋底應用依配方 |
| 碳素橡膠 | Carbon Rubber | 高耐磨大底區域 |
| 橡膠複合材料 | Rubber Compound | 依抓地、耐磨、耐油等需求調整的大底配方 |

### 11.5 板材、複合材料與特殊材料

| 材料 | 英文 | 常見應用 |
|---|---|---|
| 碳纖維複合材料 | Carbon Fiber Composite | 推進板、抗扭板 |
| 玻璃纖維複合材料 | Fiberglass Composite | 支撐板、結構板 |
| 纖維板 | Fiberboard | Lasting Board、鞋內結構板 |
| 皮革纖維板 | Leather Fiberboard | 傳統鞋內底板 |
| 軟木 | Cork | 鞋墊、足床及填充 |
| ePTFE | Expanded PTFE | 防水透濕膜 |
| PU 膜 | PU Membrane | 防水透濕或貼合膜 |
| TPU 膜 | TPU Film | 鞋面補強、貼合及防水結構 |
| 金屬 | Metal | 鞋眼、鞋鉤、扣件及安全鞋護趾件 |

---

## 12. 常見鞋款的零件選配差異

| 零件／結構 | 跑鞋 | 籃球鞋 | 登山鞋 | 休閒鞋 | 安全鞋 |
|---|---|---|---|---|---|
| 工程網布／針織鞋面 | 常見 | 常見 | 視鞋款 | 常見 | 視鞋款 |
| TPU 側向支撐 | 視需求 | 常見 | 常見 | 視需求 | 視需求 |
| 鞋頭硬襯 | 常見程度依鞋型 | 視需求 | 常見 | 視需求 | 常見 |
| 後跟硬襯 | 常見 | 常見 | 常見 | 常見 | 常見 |
| 防水透濕膜 | 部分 | 少見 | 常見於防水款 | 部分 | 部分 |
| 碳纖維／尼龍推進板 | 部分性能款 | 部分 | 少見 | 少見 | 少見 |
| 中足抗扭片 | 部分 | 常見 | 常見 | 視需求 | 視需求 |
| 高抓地橡膠大底 | 視用途 | 常見 | 常見 | 視需求 | 視需求 |
| 深齒塊 Outsole Lugs | 越野款 | 少見 | 常見 | 少見 | 部分 |
| 防穿刺層 | 少見 | 少見 | 部分 | 少見 | 常見於特定安全等級 |
| 防護趾頭 | 少見 | 少見 | 部分 | 少見 | 安全鞋常見 |

---

## 13. 建議的 BOM 欄位設計

若要把本字典轉成實際鞋款 BOM，建議每個零件至少有以下欄位：

| 欄位 | 英文欄位名 | 說明／範例 |
|---|---|---|
| 零件編號 | Component ID | UP-001、MD-003、OS-001 |
| 大分類 | Assembly | Upper、Midsole、Outsole |
| 細分類 | Sub-assembly | Vamp、Heel Counter、Sockliner |
| 中文名稱 | Chinese Name | 鞋面前片 |
| 英文名稱 | English Name | Vamp |
| 功能描述 | Function | 覆蓋前腳掌及腳背前段 |
| 材料名稱 | Material | Polyester Engineered Mesh |
| 材料規格 | Material Specification | 紗支、密度、硬度、厚度等 |
| 製程 | Process | 編織、裁切、車縫、熱壓、射出、發泡 |
| 顏色 | Color | Pantone／供應商色號 |
| 用量 | Consumption | 每雙用量或面積／重量 |
| 單位 | UOM | pair、pcs、m²、g |
| 供應商 | Supplier | 供應商名稱／代碼 |
| 適用鞋款 | Model Applicability | 跑鞋、登山鞋等 |
| 必要性 | Mandatory / Optional | 必要、選配 |
| 備註 | Remarks | 版型、貼合或測試注意事項 |

### 13.1 建議零件編碼邏輯

| 前綴 | 模組 | 編碼範例 |
|---|---|---|
| UP | 鞋面外部 | UP-001 Vamp |
| UR | 鞋面補強 | UR-001 Toe Puff |
| TC | 鞋舌與鞋口 | TC-001 Tongue |
| LN | 內裡 | LN-001 Heel Lining |
| IN | 鞋內底 | IN-001 Sockliner |
| MD | 中底 | MD-001 Midsole Core |
| OS | 大底 | OS-001 Outsole |
| AS | 接合與製程 | AS-001 Adhesive |
| AC | 附屬配件 | AC-001 Shoelace |

---

## 14. 建檔與工程使用注意事項

1. **零件名稱與材料名稱分開。** 例如 Midsole 是零件；EVA 是材料；Supercritical Foaming 是製程／發泡技術。
2. **外覆件與內部補強件分開。** Toe Overlay 不等於 Toe Puff；Heel Overlay 不等於 Heel Counter。
3. **區分鞋墊與鞋內底結構。** Sockliner、Strobel Board、Lasting Board 不可直接視為同一零件。
4. **依鞋型決定是否納入。** Carbon Plate、防水膜、Shank、Puncture-resistant Layer 等都不是每雙鞋的標準配置。
5. **材料名稱不足以作為採購規格。** 例如 EVA 還需要密度、硬度、發泡倍率、回彈、壓縮永久變形等規格。
6. **性能須以測試確認。** 抓地、耐磨、耐屈折、剝離強度、防水、透濕及抗撕裂等性能不可只由材料名稱推定。
7. **安全鞋需依適用法規與測試標準建檔。** 護趾、防穿刺、抗靜電、耐油等規格應以目標市場及認證要求為準。
8. **供應商名稱及商品商標不等於材料通用名稱。** 例如特定品牌泡棉或膜材，應另外記錄商品名、供應商及技術資料。

---

## 15. 建議後續擴充方向

若要把本文件發展成鞋廠可直接使用的工程資料庫，下一階段可增加：

- 每個零件的 2D 裁片圖、3D 位置與爆炸圖索引。
- 零件之間的組裝關係與製程順序。
- 材料規格表：厚度、克重、密度、硬度、顏色、測試方法。
- 每雙鞋的用量、損耗率、單價及供應商。
- 不同鞋種的標準 BOM 範本。
- 品質檢驗項目與允收標準。
- 材料環保資訊，例如再生含量、化學品符合性及目標市場法規要求。

**文件定位：** 本文件是鞋類零件與材料的通用分類字典，適合做為開發初稿；實際量產 BOM、材料規格及製程條件仍須依鞋款設計、供應商技術資料與測試結果確認。
