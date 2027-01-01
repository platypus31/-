"""驗證十：把每一步跑一遍，結果寫到 results.json。

執行：uv sync --locked --group blender --group spikes
      uv run --no-sync python -m spikes.s10_realism.collect            （含算圖，約 6 分鐘）
      uv run --no-sync python -m spikes.s10_realism.collect --no-render （沿用 out/ 裡上次算好的圖）
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from typing import Any

from PIL import Image

from spikes.s10_realism import design, render, sheet
from spikes.s10_realism.assemble import PADDING, STITCH_ROWS, THICKNESS, Shoe3D, load_shoe

HERE = design.HERE
ROOT = design.ROOT
FILES = ('runner.shoe.json', 'runner-b.shoe.json')
REQUIRED_COMPONENTS = 18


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
        'bytes': (HERE / file).stat().st_size,
    }


def main() -> None:
    design.main()
    files = {file: checked(file) for file in FILES}

    started = time.perf_counter()
    solids = Shoe3D(load_shoe(FILES[0])).build()
    build_seconds = time.perf_counter() - started
    kinds: dict[str, int] = {}
    for solid in solids:
        kinds[solid.kind] = kinds.get(solid.kind, 0) + 1
    # 車線算一種零件（目錄裡的 AS-006），鞋帶孔的圈與孔算一種
    components = kinds['part'] + sum(
        1 for kind in ('lace', 'eyelet', 'insole', 'midsole', 'outsole', 'stitch') if kinds.get(kind)
    )
    classes = sorted({solid.material for solid in solids} | {'lining'})

    drawn = {'sheet': sheet.sheet(FILES[0], 'sheet'), 'swap': sheet.swap()}

    if '--no-render' not in sys.argv:
        render.main_all()
    rendered = json.loads((render.OUT / 'render.json').read_text(encoding='utf-8'))
    for entry in rendered.values():
        source = render.OUT / entry['file']
        target = HERE / source.with_suffix('.jpg').name
        Image.open(source).convert('RGB').save(target, quality=88, optimize=True)
        entry['file'] = target.name
        entry['bytes'] = target.stat().st_size

    swap = drawn['swap']
    checks = {
        'design_files_pass_the_checker': all(f['errors'] == 0 and f['warnings'] == 0 for f in files.values()),
        'at_least_18_components': components >= REQUIRED_COMPONENTS,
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
    }
    results = {
        'spike': '十 寫實度',
        'status': '做完，等專案擁有者判定',
        'design_files': files,
        'components': {
            'required': REQUIRED_COMPONENTS,
            'count': components,
            'upper_parts_in_the_file': kinds['part'],
            'not_in_the_file': ['鞋帶', '鞋帶孔', '鞋墊', '中底', '大底', '車線'],
        },
        'geometry': {
            'objects': len(solids),
            'triangles': int(sum(len(solid.triangles) for solid in solids)),
            'build_seconds': round(build_seconds, 1),
        },
        'hard_coded': {
            'material_thickness_mm': THICKNESS,
            'padded_parts': {
                code: {'peak_mm': peak, 'reach_mm': reach} for code, (peak, reach, _) in PADDING.items()
            },
            'stitch_rows_mm_from_edge': {code: list(rows) for code, rows in STITCH_ROWS.items()},
        },
        'material_classes_with_a_look': classes,
        'sheet': drawn['sheet'],
        'swap': swap,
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
