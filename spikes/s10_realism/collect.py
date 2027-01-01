"""驗證十：把每一步跑一遍，結果寫到 results.json。

執行：uv sync --locked --group blender --group spikes
      uv run --no-sync python -m spikes.s10_realism.collect            （含算圖，約 10 分鐘）
      uv run --no-sync python -m spikes.s10_realism.collect --no-render （沿用 out/ 裡上次算好的圖）
"""

from __future__ import annotations

import io
import json
import re
import subprocess
import sys
import time
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.spatial import cKDTree

from spikes.s10_realism import design, render, sheet
from spikes.s10_realism.assemble import Shoe3D, Solid, load_shoe

HERE = design.HERE
ROOT = design.ROOT
FILES = ('runner.shoe.json', 'runner-b.shoe.json')
REQUIRED_COMPONENTS = 18
FIRST_ROUND = '63ebade'  # 第一輪的圖在這個提交裡，拿來做前後對照
FONT = '/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc'


def checked(file: str) -> dict[str, Any]:
    """用正式的檢查指令檢查設計檔：它和人畫的檔走同一條路。"""
    done = subprocess.run(
        ['shoemaker', 'shoe', 'check', '--last', str(design.LAST), str(HERE / file)],
        capture_output=True,
        text=True,
        check=False,
    )
    found = re.search(r'錯誤 (\d+) 個、警告 (\d+) 個', done.stdout)
    shoe = load_shoe(file)
    return {
        'errors': int(found.group(1)) if found else None,
        'warnings': int(found.group(2)) if found else None,
        'points': len(shoe['points']),
        'edges': len(shoe['edges']),
        'parts': len(shoe['parts']),
        'materials': len(shoe['materials']),
        'colorways': len(shoe['colorways']),
        'bytes': (HERE / file).stat().st_size,
    }


def heights(shoe3d: Shoe3D, points: Any) -> tuple[Any, Any]:
    """每個點離楦面多高，以及它正下方楦面上的位置。"""
    _, nearest = shoe3d.tree.query(points)
    normal = shoe3d.normals[nearest]
    high = np.einsum('ij,ij->i', points - shoe3d.vertices[nearest], normal)
    return high, points - normal * high[:, None]


def laces_over_the_tongue(shoe3d: Shoe3D, solids: list[Solid]) -> dict[str, Any]:
    """鞋帶經過鞋舌上方的地方，是不是都比鞋舌的表面高。第一輪的鞋帶埋在鞋舌裡，這一項就是為它加的。"""
    by_name = {solid.name: solid for solid in solids}
    tongue = by_name['part_tongue']
    assert tongue.faces is not None
    outer = tongue.points[np.unique(tongue.triangles[tongue.faces == 0])]
    top, foot = heights(shoe3d, outer)
    lace_high, lace_foot = heights(shoe3d, by_name['laces'].points)
    distance, nearest = cKDTree(foot).query(lace_foot)
    over = distance < 2.0  # 正下方 2 mm 以內有鞋舌
    clearance = lace_high[over] - top[nearest[over]]
    return {
        'lace_points_over_the_tongue': int(over.sum()),
        'share_above_the_tongue': round(float((clearance > -0.15).mean()), 4),
        'lowest_clearance_mm': round(float(clearance.min()), 2),
        'typical_clearance_mm': round(float(np.median(clearance)), 2),
    }


def compare() -> dict[str, Any] | None:
    """第一輪與第二輪的整鞋圖並排，看得出改了什麼。"""
    done = subprocess.run(
        ['git', 'show', f'{FIRST_ROUND}:spikes/s10_realism/render-hero.jpg'],
        capture_output=True,
        check=False,
        cwd=ROOT,
    )
    if done.returncode != 0:
        return None
    before = Image.open(io.BytesIO(done.stdout)).convert('RGB')
    after = Image.open(HERE / 'render-hero.jpg').convert('RGB')
    wide, tall, band = 1100, int(1100 * before.height / before.width), 64
    canvas = Image.new('RGB', (wide * 2 + 12, tall + band), '#ffffff')
    font = ImageFont.truetype(FONT, 30)
    draw = ImageDraw.Draw(canvas)
    for index, (image, title) in enumerate(
        (
            (before, '第一輪：平底鞋型的示範鞋楦、鞋帶埋在鞋舌裡、鞋底沒有紋路'),
            (after, '第二輪：慢跑鞋型的示範鞋楦、側面的裝飾、分層的鞋底與鞋紋'),
        )
    ):
        left = index * (wide + 12)
        canvas.paste(image.resize((wide, tall), Image.Resampling.LANCZOS), (left, band))
        draw.text((left + 14, 14), title, fill='#1d1f23', font=font)
    canvas.save(HERE / 'round1-vs-round2.jpg', quality=86, optimize=True)
    return {'file': 'round1-vs-round2.jpg', 'bytes': (HERE / 'round1-vs-round2.jpg').stat().st_size}


def main() -> None:
    design.main()
    files = {file: checked(file) for file in FILES}

    started = time.perf_counter()
    shoe = load_shoe(FILES[0])
    shoe3d = Shoe3D(shoe)
    solids = shoe3d.build()
    build_seconds = time.perf_counter() - started
    kinds: dict[str, int] = {}
    for solid in solids:
        kinds[solid.kind] = kinds.get(solid.kind, 0) + 1
    listed = sheet.bill(shoe, shoe3d, solids)
    second = Shoe3D(shoe, colorway='cw_b').build()
    classes = sorted({solid.material for solid in [*solids, *second]} | {'lining'})
    grams = sum(row['grams'] for row in listed)
    laces = laces_over_the_tongue(shoe3d, solids)
    collar = next(solid for solid in solids if solid.name == 'part_collar')

    drawn: dict[str, Any] = {
        'sheet': sheet.sheet(FILES[0], 'sheet'),
        'sheet_second_colorway': sheet.sheet(FILES[0], 'sheet-cw', colorway='cw_b', vector=False),
        'swap': sheet.swap(),
    }

    if '--no-render' not in sys.argv:
        render.main_all()
    rendered = json.loads((render.OUT / 'render.json').read_text(encoding='utf-8'))
    exported = rendered.pop('export')
    swatches = rendered.pop('materials')
    drawn['materials'] = sheet.board(swatches)
    drawn['teardown'] = sheet.teardown(FILES[0], rendered['apart'])
    for entry in rendered.values():
        source = render.OUT / entry['file']
        target = HERE / source.with_suffix('.jpg').name
        Image.open(source).convert('RGB').save(target, quality=88, optimize=True)
        entry['file'] = target.name
        entry['bytes'] = target.stat().st_size
        entry.pop('anchors', None)
    drawn['compare'] = compare()

    swap = drawn['swap']
    checks = {
        'design_files_pass_the_checker': all(f['errors'] == 0 and f['warnings'] == 0 for f in files.values()),
        'at_least_18_components': len(listed) >= REQUIRED_COMPONENTS,
        'every_part_has_thickness': all(solid.faces is not None for solid in solids if solid.kind == 'part'),
        'every_material_class_has_its_own_look': all(name in render.PBR for name in classes),
        'swap_leaves_everything_else_untouched': all(
            swap[key][0] == swap[key][1]
            for key in (
                'edges_outside_the_element_unchanged',
                'parts_outside_the_element_unchanged',
                'points_outside_the_element_unchanged',
            )
        ),
        'laces_sit_above_the_tongue': laces['share_above_the_tongue'] >= 0.99,
        'outsole_has_a_tread': shoe3d.tread_count >= 150,
        'side_has_decoration': drawn['sheet']['perforations'] >= 30 and drawn['sheet']['print_dots'] >= 100,
        'estimated_weight_is_plausible': 180.0 <= grams <= 330.0,
        'blender_file_has_every_piece': exported['objects'] == len(solids) and exported['blend_bytes'] > 0,
    }
    results = {
        'spike': '十 寫實度',
        'round': 2,
        'status': '第二輪做完。專案擁有者對第一輪的判定：設計稿的格式與成品作為第一版可以，精彩與完整的程度不夠',
        'design_files': files,
        'last': {
            'id': shoe['last']['id'],
            'note': '慢跑鞋型的示範鞋楦（程式產生）：後跟墊高、鞋頭翹度、腳背較高。仍然不是真實鞋楦',
            'collar_top_mm': round(float(collar.points[:, 2].max()), 1),
        },
        'components': {
            'required': REQUIRED_COMPONENTS,
            'count': len(listed),
            'upper_parts_in_the_file': kinds['part'],
            'sandwiched': [row['name'] for row in listed if row['hidden']],
            'by_system': drawn['teardown']['systems'],
        },
        'geometry': {
            'objects': len(solids),
            'triangles': int(sum(len(solid.triangles) for solid in solids)),
            'build_seconds': round(build_seconds, 1),
            'tread_blocks': shoe3d.tread_count,
            'estimated_grams': round(grams, 1),
        },
        'laces': laces,
        'settings_beside_the_file': {
            'file': 'runner.extras.json',
            'sections': [key for key in shoe3d.extras if key != 'note'],
            'bytes': (HERE / 'runner.extras.json').stat().st_size,
        },
        'material_classes_with_a_look': classes,
        'sheet': drawn['sheet'],
        'sheet_second_colorway': drawn['sheet_second_colorway'],
        'swap': swap,
        'materials_board': drawn['materials'],
        'teardown': drawn['teardown'],
        'compare': drawn['compare'],
        'blender': exported,
        'renders': rendered,
        'checks': checks,
    }
    (HERE / 'results.json').write_text(
        json.dumps(results, ensure_ascii=False, indent=2) + '\n', encoding='utf-8'
    )
    print('各項自我檢查：' + '、'.join(f'{name} {"過" if ok else "沒過"}' for name, ok in checks.items()))
    if not all(checks.values()):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
