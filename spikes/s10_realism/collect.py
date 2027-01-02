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
import tempfile
import time
from pathlib import Path
from typing import Any

import numpy as np
import shapely
from PIL import Image, ImageDraw, ImageFont
from scipy.spatial import cKDTree

from spikes.s10_realism import colors, design, render, sheet
from spikes.s10_realism.assemble import Shoe3D, Solid, load_shoe

HERE = design.HERE
ROOT = design.ROOT
FILES = ('runner.shoe.json', 'runner-b.shoe.json')
REQUIRED_COMPONENTS = 18
EARLIER_ROUNDS = (  # 前幾輪的圖在這幾個提交裡，拿來做前後對照
    ('63ebade', '第一輪：平底鞋型的鞋楦、鞋帶埋在鞋舌裡、鞋底沒有紋路'),
    ('434fd4c', '第二輪：慢跑鞋型的鞋楦、分層的鞋底、一顆一顆的鞋紋'),
    ('33ddb1e', '第三輪：側飾片與五種裝飾做法；鞋底分區刻紋'),
)
THIS_ROUND = '第四輪：側飾片改成有框的絎縫格；鞋底改成有機外形與流線紋'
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


def on_mesh(flat: np.ndarray, heights: np.ndarray, samples: np.ndarray) -> np.ndarray:
    """一片網格（地圖上的三角形，每個頂點一個高度）在幾個位置的高度：三角形裡面用線性內插。找不到三角形的是 nan。"""
    found = np.full(len(samples), np.nan)
    _, near = cKDTree(flat.mean(axis=1)).query(samples, k=min(24, len(flat)))
    near = near.reshape(len(samples), -1)
    for column in range(near.shape[1]):
        triangle = flat[near[:, column]]
        a, b, c = triangle[:, 0], triangle[:, 1], triangle[:, 2]
        ab, ac, ap = b - a, c - a, samples - a
        area = ab[:, 0] * ac[:, 1] - ac[:, 0] * ab[:, 1]
        with np.errstate(divide='ignore', invalid='ignore'):
            u = (ap[:, 0] * ac[:, 1] - ac[:, 0] * ap[:, 1]) / area
            v = (ab[:, 0] * ap[:, 1] - ap[:, 0] * ab[:, 1]) / area
        hit = np.isnan(found) & (u >= -1e-7) & (v >= -1e-7) & (u + v <= 1 + 1e-7)
        height = heights[near[:, column]]
        found[hit] = (height[:, 0] * (1 - u - v) + height[:, 1] * u + height[:, 2] * v)[hit]
    return found


def layers_in_order(shoe3d: Shoe3D) -> dict[str, Any]:
    """疊在上面的零件，是不是到處都比底下那片高。量的是真正的網格，不是算高度的公式。

    第二輪的配色 B 有一條多出來的深色線：擋泥片比支撐片厚，它的邊從支撐片底下穿出來。這一項就是為它加的。
    一開始只拿公式在格點上比，結果兩種錯都沒抓到：三角形一頭墊高、一頭沒墊高，底下那片的邊從斜面穿出來；
    跨過中線的零件沿著中線那一排頂點沒有墊高。所以改成在兩片各自的三角形上內插之後再比，
    位置取兩片重疊的範圍（每 0.5 mm 一格）加上底下那片的邊（每 0.25 mm 一點）。
    """
    parts = shoe3d.shoe['parts']
    surface: dict[tuple[str, str], tuple[np.ndarray, np.ndarray]] = {}

    def mesh(part_id: str, side: str) -> tuple[np.ndarray, np.ndarray]:
        if (part_id, side) not in surface:
            flat = shoe3d.part_flat(part_id, side)
            heights = shoe3d.top_height(part_id, side, flat.reshape(-1, 2)).reshape(-1, 3)
            surface[part_id, side] = (flat, heights)
        return surface[part_id, side]

    pairs, samples_total, below, worst, where = 0, 0, 0, float('inf'), ''
    for upper, above in parts.items():
        for lower, under in parts.items():
            if under['layer'] >= above['layer']:
                continue
            for side in shoe3d.shapes[upper]:
                if side not in shoe3d.shapes[lower]:
                    continue
                both = shoe3d.shapes[upper][side].intersection(shoe3d.shapes[lower][side])
                if both.area < 4.0:
                    continue
                x0, y0, x1, y1 = both.bounds
                grid = np.array([(x, y) for x in np.arange(x0, x1, 0.5) for y in np.arange(y0, y1, 0.5)])
                grid = grid[shapely.contains(both, shapely.points(grid))]
                rim = shoe3d.outline[lower][side].intersection(shoe3d.shapes[upper][side])
                along = [rim.interpolate(step).coords[0] for step in np.arange(0.0, rim.length, 0.25)]
                spots = np.vstack([grid.reshape(-1, 2), np.array(along).reshape(-1, 2)])
                if not len(spots):
                    continue
                gap = on_mesh(*mesh(upper, side), spots) - on_mesh(*mesh(lower, side), spots)
                gap = gap[~np.isnan(gap)]
                if not len(gap):
                    continue
                pairs += 1
                samples_total += len(gap)
                below += int((gap < 0).sum())
                if float(gap.min()) < worst:
                    worst = float(gap.min())
                    where = f'{parts[upper]["name"]}在{parts[lower]["name"]}上面（{side}）'
    return {
        'overlapping_pairs': pairs,
        'samples': samples_total,
        'samples_below': below,
        'lowest_gap_mm': round(worst, 2),
        'lowest_gap_at': where,
    }


def lowest(solid: Solid, origin: tuple[float, float], shape: tuple[int, int], cell: float) -> np.ndarray:
    """從正下方往上看，一個實體在每一格最低的高度。看不到它的那一格是無限大。"""
    found = np.full(shape, np.inf)
    for a, b, c in solid.points[solid.triangles]:
        low = np.maximum(np.floor((np.minimum(np.minimum(a, b), c)[:2] - origin) / cell).astype(int), 0)
        high = (
            np.minimum(np.ceil((np.maximum(np.maximum(a, b), c)[:2] - origin) / cell).astype(int), shape) - 1
        )
        if (high < low).any():
            continue
        columns, rows = np.meshgrid(
            np.arange(low[0], high[0] + 1), np.arange(low[1], high[1] + 1), indexing='ij'
        )
        x, y = origin[0] + (columns + 0.5) * cell, origin[1] + (rows + 0.5) * cell
        ab, ac = b[:2] - a[:2], c[:2] - a[:2]
        area = ab[0] * ac[1] - ac[0] * ab[1]
        if abs(area) < 1e-12:
            continue
        u = ((x - a[0]) * ac[1] - ac[0] * (y - a[1])) / area
        v = (ab[0] * (y - a[1]) - (x - a[0]) * ab[1]) / area
        hit = (u >= 0) & (v >= 0) & (u + v <= 1)
        height = a[2] + u * (b[2] - a[2]) + v * (c[2] - a[2])
        block = found[low[0] : high[0] + 1, low[1] : high[1] + 1]
        block[hit] = np.minimum(block[hit], height[hit])
    return found


MOLDED = ('outsole_tread', 'tread_blocks', 'outsole_wear', 'wear_blocks', 'shank')


def unshared_edges(solid: Solid) -> int:
    """有幾條邊不是剛好兩個三角形共用。0 才是封閉的一塊。

    一件東西是好幾塊併起來的（每道稜線一塊），所以照位置把點併起來再數。
    """
    _, same = np.unique(np.round(solid.points, 4), axis=0, return_inverse=True)
    corners = same[solid.triangles]
    edges = np.sort(np.concatenate([corners[:, [0, 1]], corners[:, [1, 2]], corners[:, [2, 0]]]), axis=1)
    _, shared = np.unique(edges, axis=0, return_counts=True)
    return int((shared != 2).sum())


def sole_from_below(solids: list[Solid]) -> dict[str, Any]:
    """從底下看鞋底：大底的底片蓋住的地方，最先看到的不可以是中底。

    第三輪的底面圖上有兩個白點，是中底下層從底片露出來。原因是底片的三角形前後拉得太長，
    在前掌翹起來的地方比彎的底面高了一公釐多。這一項把鞋底切成 0.25 mm 的格子，一格一格比。
    """
    by_name = {solid.name: solid for solid in solids}
    every = np.vstack([by_name[name].points for name in ('midsole_lower', 'outsole')])
    cell = 0.25
    origin = (float(every[:, 0].min()) - 1.0, float(every[:, 1].min()) - 1.0)
    shape = (
        int((every[:, 0].max() - origin[0] + 1.0) / cell) + 1,
        int((every[:, 1].max() - origin[1] + 1.0) / cell) + 1,
    )
    sheet = lowest(by_name['outsole'], origin, shape, cell)
    covered = np.isfinite(sheet)
    showing = 0
    for name in ('midsole_upper', 'midsole_lower'):
        showing += int((covered & (lowest(by_name[name], origin, shape, cell) < sheet)).sum())
    return {
        'cells_under_the_outsole_sheet': int(covered.sum()),
        'cell_mm': cell,
        'midsole_showing_mm2': round(showing * cell * cell, 2),
    }


def decoration(shoe3d: Shoe3D, solids: list[Solid]) -> dict[str, Any]:
    """側面與鞋面上的裝飾各有多少，依做法分。"""
    rows = shoe3d.extras['stitching']['rows']
    return {
        'vamp_perforations': sum(len(s.triangles) // 10 for s in solids if s.name.startswith('perf_')),
        'brogue_holes': sum(len(s.triangles) // 10 for s in solids if s.name.startswith('brogue_')),
        'print_dots': sum(len(s.triangles) // 10 for s in solids if s.kind == 'print'),
        'embossed_lines': sum(1 for part in rows.values() for row in part if row.get('style') == 'emboss'),
        'embossed_pattern_lines': sum(len(shoe3d.pattern_paths(part_id)) for part_id in shoe3d.shoe['parts']),
        'hot_melt_beads': sum(1 for s in solids if s.name.startswith('bead_')),
        'bar_tacks': shoe3d.tack_places,
        'overlay_parts': sorted(
            f'{part["label"]} {part["name"]}' for part in shoe3d.shoe['parts'].values() if part['layer'] >= 2
        ),
    }


def broken_card_is_rejected() -> bool:
    """色卡寫錯（色值少了 #、色號重複）要被擋下來，不能悄悄略過那幾行。"""
    with tempfile.TemporaryDirectory() as folder:
        card = Path(folder) / 'broken.csv'
        card.write_text(
            'system,code,name,hex\n示範色卡,X-1,橘,e4572e\n示範色卡,X-2,白,#ffffff\n', encoding='utf-8'
        )
        try:
            colors.read_swatches(card)
        except ValueError:
            pass
        else:
            return False
        card.write_text(
            'system,code,name,hex\n示範色卡,X-1,橘,#e4572e\n示範色卡,X-1,白,#ffffff\n', encoding='utf-8'
        )
        try:
            colors.read_swatches(card)
        except ValueError:
            return True
        return False


def compare() -> dict[str, Any] | None:
    """前幾輪與這一輪的整鞋圖排成兩列，看得出改了什麼。"""
    pictures = []
    for commit, title in EARLIER_ROUNDS:
        done = subprocess.run(
            ['git', 'show', f'{commit}:spikes/s10_realism/render-hero.jpg'],
            capture_output=True,
            check=False,
            cwd=ROOT,
        )
        if done.returncode != 0:
            return None
        pictures.append((Image.open(io.BytesIO(done.stdout)).convert('RGB'), title))
    pictures.append((Image.open(HERE / 'render-hero.jpg').convert('RGB'), THIS_ROUND))
    first = pictures[0][0]
    wide, tall, band, across = 900, int(900 * first.height / first.width), 56, 2
    down = -(-len(pictures) // across)
    canvas = Image.new('RGB', (wide * across + 12 * (across - 1), (tall + band) * down), '#ffffff')
    font = ImageFont.truetype(FONT, 24)
    draw = ImageDraw.Draw(canvas)
    for index, (image, title) in enumerate(pictures):
        left, top = (index % across) * (wide + 12), (index // across) * (tall + band)
        canvas.paste(image.resize((wide, tall), Image.Resampling.LANCZOS), (left, top + band))
        draw.text((left + 12, top + 14), title, fill='#1d1f23', font=font)
    canvas.save(HERE / 'rounds.jpg', quality=86, optimize=True)
    return {'file': 'rounds.jpg', 'bytes': (HERE / 'rounds.jpg').stat().st_size}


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
    second_shoe = Shoe3D(shoe, colorway='cw_b')
    second = second_shoe.build()
    listed_second = sheet.bill(shoe, second_shoe, second)
    stacked = [layers_in_order(shoe3d), layers_in_order(second_shoe)]
    below = sole_from_below(solids)
    unshared = {solid.name: unshared_edges(solid) for solid in solids if solid.name in MOLDED}
    trims = decoration(shoe3d, solids)
    swatches = colors.read_swatches(HERE / shoe3d.extras['colors']['card'])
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
    tiles = rendered.pop('materials')
    drawn['materials'] = sheet.board(tiles)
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
        # 大底：至少四塊橡膠、每塊至少五道稜線；紋路是一整片流線，線不互相交叉、每一條溝的兩端都走出鞋底，
        # 稜線裡沒有封閉的凹洞（水排得出去）
        'outsole_tread_flows_and_drains': len(shoe3d.tread_zones) >= 4
        and all(len(zone['blocks']) >= 5 and zone['closed_pockets'] == 0 for zone in shoe3d.tread_zones)
        and shoe3d.tread_flow['least_slope'] > 0
        and shoe3d.tread_flow['grooves_ending_inside'] == 0,
        # 圓弧邊的橡膠塊、稜線與抗扭片：每一塊都是封閉的（每一條邊剛好兩個三角形共用），重量才算得準
        'molded_rubber_is_watertight': all(count == 0 for count in unshared.values()),
        # 疊在上面的零件到處都比底下那片高（兩個配色都算，因為材料的厚度不一樣）
        'overlays_clear_what_is_under_them': all(found['lowest_gap_mm'] > 0 for found in stacked),
        'midsole_stays_behind_the_outsole': below['midsole_showing_mm2'] == 0.0,
        # 側面的裝飾：打孔、印刷之外，雕花、壓紋、菱格、膠條、套結每一種做法都真的做出來了
        'side_has_decoration': trims['vamp_perforations'] >= 30
        and trims['print_dots'] >= 100
        and trims['brogue_holes'] >= 20
        and trims['embossed_lines'] >= 4
        and trims['embossed_pattern_lines'] >= 10
        and trims['hot_melt_beads'] >= 2
        and trims['bar_tacks'] >= 3,
        # 兩個配色的每一列材料都對得到色號；寫錯的色卡會被擋下來
        'every_color_has_a_code': all(row['color_ref'] for row in [*listed, *listed_second]),
        'broken_swatch_card_is_rejected': broken_card_is_rejected(),
        'estimated_weight_is_plausible': 180.0 <= grams <= 330.0,
        'blender_file_has_every_piece': exported['objects'] == len(solids) and exported['blend_bytes'] > 0,
    }
    results = {
        'spike': '十 寫實度',
        'round': 3,
        'status': '第三輪做完。專案擁有者對第二輪的意見：側飾紋與花樣再多一點；鞋底不要一顆一顆的圓粒，'
        '要照區塊連續分布、圖案照美感調；顏色要能用色卡的色號',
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
            'tread_flow': shoe3d.tread_flow,
            'molded_edges_not_shared_by_two_triangles': unshared,
            'tread_zones': [
                {
                    'id': zone['id'],
                    'name': zone['name'],
                    'pattern': zone['pattern'],
                    'compound': zone['compound'],
                    'pods': len(zone['pods']),
                    'blocks': len(zone['blocks']),
                    'rubber_mm2': round(sum(pod.area for pod in zone['pods'])),
                }
                for zone in shoe3d.tread_zones
            ],
            'sole_outline_mm2': round(shoe3d.sole_outline.area),
            'estimated_grams': round(grams, 1),
        },
        'laces': laces,
        'layers': {'cw_a': stacked[0], 'cw_b': stacked[1]},
        'sole_from_below': below,
        'decoration': trims,
        'colors': {
            'card': shoe3d.extras['colors']['card'],
            'system': swatches[0]['system'],
            'swatches': len(swatches),
            'tolerance_delta_e': shoe3d.extras['colors']['tolerance'],
            'note': '示範色卡是自己編的，不是任何一家的色票。各家色票的對照表有授權，不進版本庫；'
            '自己的色卡存成同樣格式的 CSV 放在 private/，用 colors.py 對',
            'matched': {
                colorway: [
                    {key: row[key] for key in ('color', 'system', 'code', 'name', 'delta_e')} for row in rows
                ]
                for colorway, rows in colors.match(shoe, swatches).items()
            },
        },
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
