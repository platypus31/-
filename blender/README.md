# `blender/`：要 Blender 才做得到的事

專案裡只有這個資料夾載入 Blender 的 Python 模組（`bpy`）。製成核心（`python/shoemaker/`）不載入它，`npm run check` 裡有一項在擋。

現在這裡只有一件事：**吃成品包，吐出 Blender 檔與幾張固定角度的算圖。** 怎麼用、輸出是什麼、材質怎麼決定、還沒有什麼，都在 `docs/spec/render.md`。

```bash
uv sync --locked --group blender
uv run --no-sync shoemaker pack data/examples/runner.shoe.json --out out/runner
uv run --no-sync python -m shoemaker_blender out/runner --out out/runner-render
```

| 檔案 | 做什麼 | 載入 Blender |
|---|---|---|
| `shoemaker_blender/pack.py` | 讀成品包：哪一雙鞋、哪一腳、每個零件是什麼材料；確認檔案和清單記的指紋一樣 | 否 |
| `shoemaker_blender/looks.py` | 材料類別 → 質感（一組算圖的參數） | 否 |
| `shoemaker_blender/views.py` | 鏡位，以及相機要擺在哪裡才拍得到整隻鞋 | 否 |
| `shoemaker_blender/scene.py` | 把 3D 檔放進 Blender、套材質、打光、擺相機、算圖、存檔 | **是** |
| `shoemaker_blender/cli.py` | 指令列 | 用到時才載入 |
| `run_in_blender.py` | 用 Blender 自己執行時的入口 | — |
| `tests/` | 測試。`test_scene.py` 要 Blender，平常的環境會跳過 | |

前三個不載入 Blender，是為了讓大部分的規則（成品包不能用時怎麼說、每個材料類別都有質感、整隻鞋拍得進去）在平常的檢查裡就測得到。

## 測試

```bash
uv run pytest -q blender/tests     # 平常的環境：要 Blender 的那一個檔會跳過
npm run check -- blender           # 裝上 Blender 的模組，全部都跑（CI 有一個工作跑這個）
```

`npm run check`（不指名）不會跑 `blender` 這一組，而且它的 Python 那一組會把 Blender 的模組移除；之後要再用，重新 `uv sync --locked --group blender`。

## 授權

這個資料夾的授權**還沒有決定**，選項在 `docs/LICENSING.md` 的「還沒決定的事」第一項。決定之前沿用專案現行的授權。
