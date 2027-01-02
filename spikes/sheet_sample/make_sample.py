"""照實際設計稿的形式，用專案自己的示範資料排一張規格稿與一張材料色塊圖。

資料全部來自專案：示範鞋楦 A 與範例設計檔（6 個零件、3 種材料）。版面的形式整理在
docs/design-sheet-format.md；這裡只證明「同一份 3D 資料可以排成這種稿」，不是產品程式。

執行（在專案根目錄）：python -m spikes.sheet_sample.make_sample [輸出資料夾]
不給輸出資料夾就寫在這個資料夾裡。
"""

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import shapely
from matplotlib.patches import Circle, PathPatch, Rectangle
from matplotlib.path import Path as MplPath
from scipy.spatial import cKDTree
from shapely.ops import unary_union

from spikes.common.charts import load
from spikes.common.design import LastSpace
from spikes.common.parts import loop_regions, part_mesh

ROOT = Path.cwd()
LAST = ROOT / 'data' / 'lasts' / 'demo-a'
SHOE = ROOT / 'spikes' / 's2_last_charts' / 'example.shoe.json'
out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent
out.mkdir(parents=True, exist_ok=True)

plt.rcParams['font.family'] = ['WenQuanYi Zen Hei', 'DejaVu Sans']
plt.rcParams['svg.fonttype'] = 'none'
# SVG 裡的物件代號預設帶亂數；固定下來，重跑的結果才會逐位元組相同
plt.rcParams['svg.hashsalt'] = 'shoemaker'
RED = '#d63a2a'
INK = '#222222'

AXES = {
    'lateral': ((1, 0, 0), (0, 0, 1)),
    'medial': ((-1, 0, 0), (0, 0, 1)),
    'top': ((0, 1, 0), (-1, 0, 0)),  # 俯視，鞋頭朝下（和樣本稿一樣）
}


def axes(view):
    right, up = (np.array(v, dtype=float) for v in AXES[view])
    return right, up, np.cross(right, up)


vertices, triangles, charts = load(LAST)
space = LastSpace(charts)
shoe = json.loads(SHOE.read_text(encoding='utf-8'))
last = json.loads((LAST / 'last.json').read_text(encoding='utf-8'))


def raw_normals(points, tris):
    a, b, c = (points[tris[:, i]] for i in range(3))
    normal = np.cross(b - a, c - a)
    return normal / np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-12), (a + b + c) / 3


# 鞋楦是封閉的網格：用體積的正負決定哪一面朝外（用「離中心的方向」判斷，在鞋頭上面會判錯）
_a, _b, _c = (vertices[triangles[:, i]] for i in range(3))
BODY_SIGN = 1.0 if np.einsum('ij,ij->i', _a, np.cross(_b, _c)).sum() > 0 else -1.0
BODY_NORMALS, BODY_CENTERS = raw_normals(vertices, triangles)
BODY_NORMALS = BODY_NORMALS * BODY_SIGN
BODY_TREE = cKDTree(BODY_CENTERS)


def outward_normals(points, tris):
    """每個三角形朝外的法線：方向照最近的那個鞋楦三角形。"""
    normal, centers = raw_normals(points, tris)
    _, nearest = BODY_TREE.query(centers)
    flip = np.einsum('ij,ij->i', normal, BODY_NORMALS[nearest]) < 0
    normal[flip] *= -1
    return normal


def visible_polygon(points, tris, view):
    """這片網格從這個方向看得到的部分，投到畫面上的多邊形。"""
    right, up, toward = axes(view)
    facing = outward_normals(points, tris) @ toward > 0.02
    flat = np.stack([points @ right, points @ up], axis=-1)
    pieces = [shapely.Polygon(flat[t]) for t in tris[facing]]
    pieces = [p.buffer(0.02) for p in pieces if p.area > 1e-6]
    if not pieces:
        return shapely.Polygon()
    shape = unary_union(pieces).buffer(-0.02).buffer(-0.5).buffer(0.5)
    return fill_small_holes(shape).simplify(0.05)


def fill_small_holes(geometry, limit=40.0):
    """輪廓邊緣上的面有時朝向算不準，會在一片裡留下小洞；小於 limit（平方公釐）的洞補起來。"""
    if geometry.geom_type == 'Polygon':
        keep = [ring for ring in geometry.interiors if shapely.Polygon(ring).area >= limit]
        return shapely.Polygon(geometry.exterior, keep)
    if hasattr(geometry, 'geoms'):
        return unary_union([fill_small_holes(g, limit) for g in geometry.geoms if g.geom_type == 'Polygon'])
    return geometry


def patch(geometry, **style):
    """把 shapely 的多邊形（可以有洞、可以好幾塊）變成 matplotlib 的圖形。"""
    codes, points = [], []
    polygons = (
        [geometry]
        if geometry.geom_type == 'Polygon'
        else [g for g in getattr(geometry, 'geoms', []) if g.geom_type == 'Polygon']
    )
    for polygon in polygons:
        for ring in [polygon.exterior, *polygon.interiors]:
            xy = np.asarray(ring.coords)
            if len(xy) < 3:
                continue
            points.extend(xy)
            codes.extend([MplPath.MOVETO] + [MplPath.LINETO] * (len(xy) - 2) + [MplPath.CLOSEPOLY])
    if not points:
        return None
    return PathPatch(MplPath(np.array(points), codes), **style)


# ── 零件的網格與材料
colorway = next(iter(shoe['colorways'].values()))
material_ids = sorted(shoe['materials'])  # 材料清單的順序：1、2、3…
number = {material: index + 1 for index, material in enumerate(material_ids)}
parts = []
for part_id, part in sorted(shoe['parts'].items(), key=lambda item: (item[1]['layer'], item[0])):
    mesh = part_mesh(space, loop_regions(space, shoe, part['boundary']))
    assign = colorway['assign'][part_id]
    parts.append(
        {'id': part_id, 'part': part, 'mesh': mesh, 'material': assign['material'], 'color': assign['color']}
    )

FALSE_COLORS = ['#e0357a', '#c9bfa3', '#8fb8f0', '#d6ee3b', '#6a1fb0', '#2f8f3a', '#1f3fb8']
false_color = {
    material: FALSE_COLORS[index % len(FALSE_COLORS)] for index, material in enumerate(material_ids)
}


def sole_side(view):
    """側面圖上的鞋底外形：示範鞋楦沒有鞋底，這裡用一個簡單的外形代表「範本給的鞋底」。"""
    right, up, _ = axes(view)
    flat = np.stack([vertices @ right, vertices @ up], axis=-1)
    xs = np.linspace(flat[:, 0].min(), flat[:, 0].max(), 240)
    step = xs[1] - xs[0]
    low = np.array([flat[np.abs(flat[:, 0] - x) < step * 2, 1].min() for x in xs])
    # 兩端的輪廓往上翹得很快：先取附近最低的，再平滑，得到鞋底要貼的那條線
    reach = round(9 / step)
    padded = np.pad(low, reach, mode='edge')
    low = np.array([padded[i : i + 2 * reach + 1].min() for i in range(len(xs))])
    kernel = np.hanning(2 * reach + 1)
    low = np.convolve(np.pad(low, reach, mode='edge'), kernel / kernel.sum(), mode='valid')
    along = (xs - xs[0]) / (xs[-1] - xs[0])
    heel = 1 - along if view == 'lateral' else along  # 0 在鞋頭，1 在後跟
    ground = low.min() - 12
    under = np.maximum(ground, low - (13 + 22 * heel))
    top = np.stack([xs, low + 5], axis=-1)
    sole = shapely.Polygon(np.concatenate([top, np.stack([xs, under], axis=-1)[::-1]])).buffer(0)
    sole = sole.buffer(-4).buffer(4)  # 鞋頭與後跟收圓
    band = shapely.Polygon(
        np.concatenate([np.stack([xs, under + 3.2], axis=-1), np.stack([xs, under - 20], axis=-1)[::-1]])
    )
    return sole, sole.intersection(band.buffer(0))


def draw_view(ax, view, origin, scale, *, colors, callouts=True, notes=()):
    """在 ax 上畫一個視圖。origin 是這個視圖的中心要放在紙上的哪裡（公釐），scale 是縮小的比例。"""
    body = visible_polygon(vertices, triangles, view)
    low_x, low_y, high_x, high_y = body.bounds
    middle = np.array([(low_x + high_x) / 2, (low_y + high_y) / 2])

    def place(geometry):
        return shapely.affinity.affine_transform(
            geometry, [scale, 0, 0, scale, origin[0] - middle[0] * scale, origin[1] - middle[1] * scale]
        )

    def add(geometry, **style):
        shape = patch(place(geometry), **style)
        if shape is not None:
            ax.add_patch(shape)

    if view == 'top':
        add(body.buffer(4.5), facecolor='#3a3a3a', edgecolor=INK, linewidth=0.6, zorder=1)
    else:
        midsole, outsole = sole_side(view)
        add(midsole, facecolor='#f1efe9', edgecolor=INK, linewidth=0.7, zorder=1)
        add(outsole, facecolor='#3a3a3a', edgecolor=INK, linewidth=0.5, zorder=1.2)
    # 沒有被零件蓋住的楦面（鞋口）：深色，像看進鞋子裡面
    add(body, facecolor='#2f2f31', edgecolor=INK, linewidth=0.7, zorder=2)

    seen = {}
    for order, item in enumerate(parts):
        shape = visible_polygon(item['mesh'].points, item['mesh'].triangles, view)
        if shape.is_empty:
            continue
        z = 3 + item['part']['layer'] + order * 0.01
        add(shape, facecolor=colors(item), edgecolor=INK, linewidth=0.75, joinstyle='round', zorder=z)
        # 疊在上面的片畫一圈車線（離邊 1.8 公釐的虛線）
        if item['part']['layer'] >= 2:
            inner = shape.buffer(-1.8)
            if not inner.is_empty:
                add(
                    inner,
                    facecolor='none',
                    edgecolor='#00000088',
                    linewidth=0.5,
                    linestyle=(0, (2.2, 1.6)),
                    zorder=z + 0.005,
                )
        seen[item['id']] = (item, place(shape))

    placed = place(body)
    box = placed.bounds
    if callouts:
        # 每種材料在這個視圖上標一次：挑看得到的面積最大的那一片
        best = {}
        for item, shape in seen.values():
            if shape.area < 60:
                continue
            if item['material'] not in best or shape.area > best[item['material']][1].area:
                best[item['material']] = (item, shape)
        used = []
        for material, (_item, shape) in sorted(
            best.items(), key=lambda pair: pair[1][1].representative_point().x
        ):
            anchor = shape.representative_point()
            upward = anchor.y >= (box[1] + box[3]) / 2
            x = anchor.x
            for other in used:  # 兩個編號不要疊在一起
                if abs(other - x) < 10:
                    x = other + 10
            used.append(x)
            y = box[3] + 9 if upward else box[1] - (16 if view != 'top' else 9)
            ax.plot([anchor.x, x], [anchor.y, y], color=RED, linewidth=0.6, zorder=20)
            ax.add_patch(Circle((x, y), 3.1, facecolor=RED, edgecolor='none', zorder=21))
            ax.text(
                x,
                y - 0.15,
                str(number[material]),
                color='white',
                fontsize=7.5,
                ha='center',
                va='center',
                zorder=22,
                fontweight='bold',
            )
    for part_id, text, offset in notes:
        if part_id not in seen:
            continue
        anchor = seen[part_id][1].representative_point()
        x, y = anchor.x + offset[0], anchor.y + offset[1]
        ax.plot([anchor.x, x], [anchor.y, y], color=RED, linewidth=0.6, zorder=20)
        ax.text(
            x + (1.5 if offset[0] >= 0 else -1.5),
            y,
            text,
            color='#555555',
            fontsize=7,
            ha='left' if offset[0] >= 0 else 'right',
            va='center',
            zorder=22,
        )
    return box


def header(ax, cells, x0, y0, width, row=9.0):
    """表頭：兩列四欄，最右邊留一格放標誌。"""
    logo = 34.0
    column = (width - logo) / 4
    ax.add_patch(
        Rectangle((x0, y0), width, row * 2, facecolor='white', edgecolor=INK, linewidth=1.0, zorder=30)
    )
    ax.plot([x0, x0 + width - logo], [y0 + row, y0 + row], color=INK, linewidth=0.6, zorder=31)
    for k in range(1, 5):
        ax.plot([x0 + column * k, x0 + column * k], [y0, y0 + row * 2], color=INK, linewidth=0.6, zorder=31)
    for index, (label, value) in enumerate(cells):
        r, c = divmod(index, 4)
        ax.text(
            x0 + column * c + 6,
            y0 + row * (1.5 - r),
            f'{label}：{value}' if label else '',
            fontsize=9.5,
            va='center',
            color=INK,
            zorder=32,
        )
    ax.text(
        x0 + width - logo / 2,
        y0 + row,
        '（標誌）',
        fontsize=8,
        color='#999999',
        ha='center',
        va='center',
        zorder=32,
    )


def sheet():
    fig = plt.figure(figsize=(420 / 25.4, 297 / 25.4), dpi=150)
    ax = fig.add_axes((0, 0, 1, 1))
    ax.set_xlim(0, 420)
    ax.set_ylim(0, 297)
    ax.set_aspect('equal')
    ax.axis('off')
    fig.patch.set_facecolor('white')
    return fig, ax


season = shoe['brief'].get('season', {})
cells = [
    ('季節', f'{season.get("half", "")}{str(season.get("year", ""))[2:]}'),
    ('編號', '（示範）'),
    ('楦頭', last['name'].split('（')[0]),
    ('大底', '（範本外形）'),
    ('樣品尺寸', f'#{last["size"]["value"]}'),
    ('單位', '—'),
    ('設計師', '—'),
    ('', ''),
]

# ── 第一張：規格稿
fig, ax = sheet()
header(ax, cells, 14, 270, 392)
real = lambda item: item['color']  # noqa: E731
notes_lateral = [
    ('part_overlay', '側邊飾片：熱切無車縫（示範）', (30, 36)),
    ('part_toecap', '鞋頭片：邊距 1.8 mm 單針（示範）', (-6, 34)),
]
draw_view(ax, 'lateral', (132, 192), 0.62, colors=real, notes=notes_lateral)
ax.text(208, 146, 'LATERAL', fontsize=10, color='#444444', fontstyle='italic', fontweight='bold')
draw_view(ax, 'medial', (150, 82), 0.62, colors=real)
ax.text(46, 38, 'MEDIAL', fontsize=10, color='#444444', fontstyle='italic', fontweight='bold')
draw_view(ax, 'top', (345, 100), 0.5, colors=real)
ax.text(345, 14, 'TOP VIEW', fontsize=10, color='#444444', fontweight='bold', ha='center')

# 材料清單（右上）
y = 256
for material in material_ids:
    spec = shoe['materials'][material]
    colors_used = sorted({item['color'] for item in parts if item['material'] == material})
    ax.add_patch(Circle((292, y), 3.4, facecolor=RED, edgecolor='none'))
    ax.text(
        292,
        y - 0.15,
        str(number[material]),
        color='white',
        fontsize=8.5,
        ha='center',
        va='center',
        fontweight='bold',
    )
    ax.text(
        299,
        y,
        f'{spec["name"]} / {spec["class"]} / {"、".join(colors_used)}',
        fontsize=9,
        va='center',
        color='#444444',
    )
    y -= 11
# 色票
x = 292
for color in sorted({item['color'] for item in parts}):
    ax.add_patch(Rectangle((x, y - 26), 22, 22, facecolor=color, edgecolor='#cccccc', linewidth=0.5))
    ax.add_patch(Rectangle((x, y - 33), 22, 7, facecolor='white', edgecolor='#cccccc', linewidth=0.5))
    ax.text(x + 1.5, y - 29.5, color, fontsize=6, va='center', color='#666666')
    x += 27
ax.text(
    14,
    262,
    '示範：線與零件來自專案的範例設計檔，畫在示範鞋楦上；鞋底是示意的外形。',
    fontsize=8,
    color='#999999',
    va='center',
)
fig.savefig(out / 'sample-spec-sheet.png', dpi=150)
fig.savefig(out / 'sample-spec-sheet.svg', metadata={'Date': None})
plt.close(fig)

# ── 第二張：材料色塊圖
fig, ax = sheet()
false = lambda item: false_color[item['material']]  # noqa: E731
draw_view(ax, 'lateral', (245, 125), 1.0, colors=false, callouts=False)
ax.text(372, 40, 'LATERAL', fontsize=14, color='#555555')
y = 262
for material in material_ids:
    spec = shoe['materials'][material]
    ax.add_patch(
        Rectangle((40, y - 3.5), 38, 7, facecolor=false_color[material], edgecolor=INK, linewidth=0.6)
    )
    ax.text(86, y, f'{spec["name"]} / {spec["class"]}', fontsize=11, va='center', color='#444444')
    y -= 14
ax.text(
    40, y - 4, '示範：每種材料一個容易分辨的顏色，不是實際的顏色。', fontsize=8, color='#999999', va='center'
)
fig.savefig(out / 'sample-color-block.png', dpi=150)
fig.savefig(out / 'sample-color-block.svg', metadata={'Date': None})
plt.close(fig)
print('寫了', sorted(p.name for p in out.glob('sample-*')))
