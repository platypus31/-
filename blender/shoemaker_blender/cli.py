"""指令列：``python -m shoemaker_blender <成品包的資料夾> --out <輸出的資料夾>``。"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from shoemaker_blender.pack import PackError, read_pack
from shoemaker_blender.views import LENS, VIEWS

__all__ = ['DEFAULT_SAMPLES', 'DEFAULT_SIZE', 'main']

# 預設是「看得清楚、等得起」：4 核心、沒有顯示卡的機器上五張圖大約四分鐘。
# 要給客戶看的再自己加大（例如 --size 2400x1500 --samples 128，時間大約是十倍）
DEFAULT_SIZE = (1280, 800)
DEFAULT_SAMPLES = 32
ABOUT = '示意的算圖：材質是照材料類別套的常見樣子，不是量出來的；形狀與顏色來自成品包的 3D 檔。'


def main(argv: list[str] | None = None) -> int:
    """回傳結束代碼：0 做完了；1 成品包有問題；2 沒辦法執行（沒有 Blender 的模組、參數寫錯）。"""
    parser = argparse.ArgumentParser(
        prog='shoemaker_blender', description='把成品包做成 Blender 檔與幾個固定角度的算圖。'
    )
    parser.add_argument('pack', type=Path, help='成品包的資料夾（shoemaker pack 的 --out）')
    parser.add_argument('--out', type=Path, required=True, help='輸出的資料夾')
    names = ','.join(view.name for view in VIEWS)
    parser.add_argument('--views', default=names, help=f'要算哪幾個鏡位，用逗號分開（預設全部：{names}）')
    parser.add_argument('--size', default='x'.join(map(str, DEFAULT_SIZE)), help='圖的寬x高（像素）')
    parser.add_argument(
        '--samples', type=int, default=DEFAULT_SAMPLES, help='每個像素取樣幾次；越多越乾淨、越慢'
    )
    parser.add_argument('--no-render', action='store_true', help='只存 Blender 檔，不算圖')
    try:
        args = parser.parse_args(argv)
    except SystemExit as stopped:
        return 0 if stopped.code == 0 else 2
    try:
        width, height = (int(word) for word in args.size.lower().split('x'))
        if min(width, height, args.samples) < 1:
            raise ValueError
    except ValueError:
        print(
            f'--size 要寫成「寬x高」（例如 1600x1000），--samples 至少 1；現在是 {args.size}、{args.samples}',
            file=sys.stderr,
        )
        return 2
    known = {view.name: view for view in VIEWS}
    asked = [name for name in args.views.split(',') if name]
    if unknown := [name for name in asked if name not in known]:
        print(f'沒有這些鏡位：{"、".join(unknown)}。有的是 {names}', file=sys.stderr)
        return 2

    try:
        pack = read_pack(args.pack)
    except PackError as problem:
        print(f'{args.pack}：{problem}（{problem.code}）', file=sys.stderr)
        return 1
    try:
        from shoemaker_blender import scene
    except ImportError as error:
        print(
            f'沒辦法執行：載入不了 Blender 的模組（{error}）。\n'
            '在專案的環境裡先安裝：uv sync --group blender；'
            '或是用 Blender 自己執行：blender --background --python blender/run_in_blender.py -- <成品包> --out <資料夾>',
            file=sys.stderr,
        )
        return 2

    try:
        objects = scene.load(pack)
    except PackError as problem:
        print(f'{args.pack}：{problem}（{problem.code}）', file=sys.stderr)
        return 1
    parts, notes = scene.dress(objects, pack)
    points = scene.bounds(objects)
    scene.stage(points)
    made = scene.cameras(points, pack.foot, width / height)
    scene.settings((width, height), args.samples)
    args.out.mkdir(parents=True, exist_ok=True)
    shots: list[dict[str, Any]] = []
    if not args.no_render:
        for name in asked:
            seconds = scene.render(made[name], args.out / 'renders' / f'{name}.png')
            shots.append(
                {
                    'name': name,
                    'zh': known[name].zh,
                    'file': f'renders/{name}.png',
                    'seconds': round(seconds, 1),
                }
            )
            print(f'{name}（{known[name].zh}）：{seconds:.1f} 秒')
    scene.save(args.out / 'shoe.blend', made[VIEWS[0].name])
    report = {
        'format': 'shoemaker.render',
        'version': 0,
        'about': ABOUT,
        'pack': {
            'shoe': pack.shoe,
            'revision': pack.revision,
            'colorway': pack.colorway,
            'foot': pack.foot,
            'size': pack.size,
            'glb': pack.glb_hash,
        },
        'blender': scene.version(),
        'engine': 'CYCLES',
        'device': 'CPU',
        'samples': args.samples,
        'size': [width, height],
        'lens_mm': LENS,
        'views': shots,
        'parts': parts,
        'notes': notes,
    }
    (args.out / 'render.json').write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8'
    )
    print(f'{args.pack.name}：Blender 檔與 {len(shots)} 張圖在 {args.out}')
    for note in notes:
        print(f'注意：{note}')
    return 0
