"""向量設計稿：外側、內側、上方、底面四個視圖，車線、布料的紋理、編號標註與材料清單。

圖上每一塊都是從組好的 3D（assemble.py）投影出來的，和算圖是同一雙鞋；沒有一條線是另外手畫的。
輸出 SVG（文字是文字、線是線，可以在向量軟體裡接著改）與 PNG。

執行：uv run --group spikes python -m spikes.s10_realism.sheet
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import shapely
from matplotlib.axes import Axes
from matplotlib.patches import Circle, PathPatch, Rectangle
from matplotlib.path import Path as MplPath

from spikes.common.mesh import Floats
from spikes.s10_realism import colors
from spikes.s10_realism.assemble import (
    SYSTEMS,
    Shoe3D,
    Solid,
    catalog_entry,
    load_shoe,
    polygons,
    system_of,
    weight,
)

HERE = Path(__file__).parent
ROOT = HERE.parent.parent
INK = '#1d1f23'
POINTS_PER_MM = 72 / 25.4

VIEWS: dict[
    str, tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]
] = {
    # 視圖：畫面的右、畫面的上、朝向看的人
    'lateral': ((1, 0, 0), (0, 0, 1), (0, -1, 0)),
    'medial': ((-1, 0, 0), (0, 0, 1), (0, 1, 0)),
    'top': ((1, 0, 0), (0, 1, 0), (0, 0, 1)),
    'bottom': ((1, 0, 0), (0, -1, 0), (0, 0, -1)),
}
VIEW_NAMES = {'lateral': '外側', 'medial': '內側', 'top': '上方', 'bottom': '底面'}
HATCH = {  # 材料類別 → 圖上的紋理
    'mesh': '.....',
    'knit': '||||||',
    'webbing': '//////',
    'lace': '//////',
    'rubber-compound': 'xxxxx',
    'nylon': '+++++',
    'lining': '-----',
}
EXTRAS = {  # 不在設計檔裡的東西：材料清單要寫的字（零件、材料、做法）。編號接在設計檔的零件後面
    'laces': ('AC-001 鞋帶', '聚酯扁帶 5 mm', '穿 6 對孔，打結'),
    'eyelet_rings': ('AC-003 鞋帶孔', '沖孔，TPU 圈', '每側 6 個'),
    'insole': ('IN-001 可拆式鞋墊', '針織布面，開孔 PU 泡棉', '可取出'),
    'midsole_upper': ('MD-002 中底上層', 'EVA 泡棉（軟）', '模製，側牆包覆'),
    'midsole_lower': ('MD-003 中底下層', 'EVA 泡棉（硬）', '模製，側牆直溝'),
    'shank': ('MD-009 中足抗扭片', 'TPU 射出', '嵌在中底底面'),
    'outsole': ('OS-001 大底底片', '橡膠底片 1.2 mm', '貼合，只在橡膠塊底下'),
    'outsole_tread': ('OS-005 大底橡膠塊', '橡膠，模製流線紋', '前掌到中足外側、後跟內側'),
    'outsole_wear': ('OS-007 大底耐磨區', '耐磨橡膠，模製流線紋', '後跟外側著地區、鞋頭'),
    'heel_stiffener': ('UR-003 後跟硬襯', '熱塑片 1.0 mm', '夾在中間，圖上看不到'),
    'toe_puff': ('UR-001 鞋頭硬襯', '熱塑片 0.6 mm', '夾在中間，圖上看不到'),
    'strobel': ('IN-002 針車中底布', '不織布 1.0 mm', '車在鞋面底緣'),
}
CLASS_NAMES = {'tpu-film': '熱貼', 'reflective': '熱貼'}
PATTERN_NAMES = {
    'arc': '弧紋',
    'herringbone': '人字紋',
    'chevron': ' V 形紋',
    'bars': '橫條紋',
    'wave': '波浪紋',
    'blocks': '方塊紋',
    'flow': '流線紋',
}


def darker(color: str, keep: float) -> tuple[float, float, float]:
    r, g, b = matplotlib.colors.to_rgb(color)
    return (r * keep, g * keep, b * keep)


def lighter(color: str, mix: float) -> tuple[float, float, float]:
    r, g, b = matplotlib.colors.to_rgb(color)
    return (r + (1 - r) * mix, g + (1 - g) * mix, b + (1 - b) * mix)


def patch(geometry: Any, **style: Any) -> PathPatch | None:
    codes: list[int] = []
    points: list[Any] = []
    for polygon in polygons(geometry):
        for ring in [polygon.exterior, *polygon.interiors]:
            xy = np.asarray(ring.coords)
            if len(xy) < 3:
                continue
            points.extend(xy)
            codes.extend([MplPath.MOVETO] + [MplPath.LINETO] * (len(xy) - 2) + [MplPath.CLOSEPOLY])
    if not points:
        return None
    return PathPatch(MplPath(np.array(points), codes), **style)


class View:
    """一個視圖：把 3D 的東西投到紙上。紙上的單位是公釐。"""

    def __init__(self, name: str, origin: tuple[float, float], scale: float, solids: list[Solid]) -> None:
        self.name = name
        self.right, self.up, self.toward = (np.array(axis, dtype=float) for axis in VIEWS[name])
        self.scale = scale
        every = np.vstack([solid.points for solid in solids])
        flat = np.stack([every @ self.right, every @ self.up], axis=1)
        self.shift = np.array(origin) - (flat.min(axis=0) + flat.max(axis=0)) / 2 * scale
        self.size = (flat.max(axis=0) - flat.min(axis=0)) * scale
        self.origin = np.array(origin)
        self.shapes: dict[str, Any] = {}

    def on_paper(self, points: Floats) -> Floats:
        return np.stack([points @ self.right, points @ self.up], axis=-1) * self.scale + self.shift

    def facing(self, normals: Floats) -> np.ndarray:
        return np.asarray(normals @ self.toward > 0.03)

    def outline(self, solid: Solid) -> Any:
        """這一件從這個方向看得到的範圍。零件只看外面那一層。"""
        triangles = solid.triangles if solid.faces is None else solid.triangles[solid.faces == 0]
        a, b, c = (solid.points[triangles[:, i]] for i in range(3))
        flat = self.on_paper(solid.points[triangles[self.facing(np.cross(b - a, c - a))]])
        pieces = shapely.polygons(flat)
        pieces = pieces[shapely.area(pieces) > 1e-7]
        if not len(pieces):
            return shapely.Polygon()
        grow = 0.03
        shape = shapely.union_all(shapely.buffer(pieces, grow)).buffer(-grow)
        whole = solid.kind in ('part', 'midsole', 'insole') or solid.name in ('outsole', 'shank')
        if whole:  # 輪廓邊緣上的面朝向算不準，會留下鋸齒與小洞。紋路、打孔、印刷是一顆一顆的，不能補
            reach = 0.25 if solid.kind == 'part' else 1.1  # 鞋底的頭尾兩端是圓的，鋸齒比較大
            shape = shape.buffer(reach).buffer(-2 * reach).buffer(reach)
            shape = shapely.union_all(
                [
                    shapely.Polygon(p.exterior, [r for r in p.interiors if shapely.Polygon(r).area > 6])
                    for p in polygons(shape)
                ]
            )
        return shape.simplify(0.06)

    def order(self, solids: list[Solid]) -> list[Solid]:
        """先畫的在下面。側面圖上鞋底的側牆包住鞋面，所以鞋底最後畫；上方圖則是鞋底在最下面。"""
        drawn = [s for s in solids if s.kind not in ('stitch', 'trim', 'emboss') and not s.hidden]
        if self.name == 'top':
            return sorted(drawn, key=lambda s: s.layer)
        if self.name == 'bottom':  # 從底下看：只有鞋底，離地最近的最後畫
            return sorted((s for s in drawn if s.layer <= -1.0), key=lambda s: -s.layer)
        upper = sorted((s for s in drawn if s.layer > 0), key=lambda s: s.layer)
        sole = sorted((s for s in drawn if s.layer < 0 and s.kind != 'insole'), key=lambda s: s.layer)
        return upper + sole

    def draw(self, ax: Axes, shoe3d: Shoe3D, solids: list[Solid]) -> None:
        below: list[tuple[Solid, Any]] = []
        for solid in self.order(solids):
            shape = self.outline(solid)
            if shape.is_empty:
                continue
            below.append((solid, shape))
        # 每一件真正露出來的部分：扣掉後面畫的（疊在上面的）
        for index, (solid, shape) in enumerate(below):
            covered = shapely.union_all([later for _, later in below[index + 1 :]])
            self.shapes[solid.name] = shape.difference(covered) if not covered.is_empty else shape
        for solid, shape in below:
            line = 0.55 if solid.kind in ('midsole', 'outsole') else 0.4
            rubber = solid.kind == 'tread' or solid.name.startswith('outsole_')
            if solid.kind in ('eyelet', 'perforation') or rubber:
                line = 0.25 if solid.kind != 'tread' else 0.0
            if solid.kind == 'print':
                line = 0.0
            # 底面圖上，紋路的凸塊畫得比橡膠塊亮一點，溝（露出來的橡膠塊）就看得出來
            shade = lighter(solid.color, 0.24) if solid.kind == 'tread' else solid.color
            fill = patch(shape, facecolor=shade, edgecolor='none', zorder=2)
            if fill is None:
                continue
            ax.add_patch(fill)
            hatch = HATCH.get(solid.material)
            if hatch and not rubber:
                plt.rcParams['hatch.linewidth'] = 0.35
                texture = patch(
                    shape,
                    facecolor='none',
                    edgecolor=darker(solid.color, 0.8),
                    hatch=hatch,
                    linewidth=0,
                    zorder=2,
                )
                if texture is not None:
                    ax.add_patch(texture)
            ink = '#9aa1a8' if rubber and self.name == 'bottom' else INK
            edge = patch(shape, facecolor='none', edgecolor=ink, linewidth=line, joinstyle='round', zorder=2)
            if edge is not None and line:
                ax.add_patch(edge)
            if solid.kind == 'part':
                self.stitching(ax, shoe3d, solid)
        self.tacks(ax, shoe3d)

    def stitching(self, ax: Axes, shoe3d: Shoe3D, solid: Solid) -> None:
        """零件上沿著邊走的線：車線是虛線，人字車是細實線，熱熔膠條是有顏色的粗線，壓紋是比底色深一點的細線。"""
        thread = shoe3d.thread
        dash = (
            0,
            (
                thread['length'] * self.scale * POINTS_PER_MM / 0.45,
                thread['gap'] * self.scale * POINTS_PER_MM / 0.45,
            ),
        )
        dark = matplotlib.colors.to_rgb(solid.color)[0] < 0.5
        color: Any = '#f2f0e8' if dark else '#6c737b'
        for path, normal, style, row in shoe3d.stitch_paths(solid.name):
            width, line, ink = 0.45, dash, color
            if style == 'zigzag':
                width, line = 0.3, '-'
            elif style == 'bead':
                width, line = row.get('width', 1.2) * self.scale * POINTS_PER_MM, '-'
                ink = row.get('color', solid.color)
            elif style == 'emboss':
                width, line = 0.55, '-'
                ink = lighter(solid.color, 0.22) if dark else darker(solid.color, 0.8)
            self.line(ax, path, normal, color=ink, linewidth=width, linestyle=line)
        pressed = lighter(solid.color, 0.22) if dark else darker(solid.color, 0.82)
        for path, normal, _spec in shoe3d.pattern_paths(solid.name):
            self.line(ax, path, normal, color=pressed, linewidth=0.45, linestyle='-')

    def tacks(self, ax: Axes, shoe3d: Shoe3D) -> None:
        """套結：一小段來回密車的線，用對比色。被上面的零件蓋住的不畫。"""
        spec = shoe3d.extras.get('tacks')
        for part_id, path, normal in getattr(shoe3d, 'tack_paths', []):
            shown = self.shapes.get(part_id)
            middle = self.on_paper(path[len(path) // 2 : len(path) // 2 + 1])[0]
            if shown is None or not shown.buffer(0.3).contains(shapely.Point(middle)):
                continue
            self.line(ax, path, normal, color=spec['color'], linewidth=0.5, linestyle='-')

    def line(self, ax: Axes, path: Floats, normal: Floats, **style: Any) -> None:
        """畫一條貼在表面上的線，只畫朝向看的人的那幾段。"""
        seen = self.facing(normal)
        flat = self.on_paper(path)
        start = 0
        for index in range(1, len(flat) + 1):
            if index == len(flat) or not seen[index] or not seen[index - 1]:
                if index - start > 3 and seen[start]:
                    ax.plot(*flat[start:index].T, zorder=3, solid_capstyle='round', **style)
                start = index


def callouts(ax: Axes, view: View, items: list[tuple[str, str]], *, above: set[str]) -> None:
    """編號的圓圈排在視圖的上下兩排，用細線指到零件上。"""
    rows: dict[bool, list[tuple[float, float, str]]] = {True: [], False: []}
    for name, number in items:
        shape = view.shapes.get(name)
        if shape is None or shape.is_empty or shape.area < 1.5:
            continue
        biggest = max(polygons(shape), key=lambda p: p.area)
        spot = shapely.maximum_inscribed_circle(biggest).coords[0]
        rows[name in above].append((spot[0], spot[1], number))
    for top, row in rows.items():
        row.sort()
        y = view.origin[1] + (view.size[1] / 2 + 11) * (1 if top else -1)
        xs = [x for x, _, _ in row]
        for index in range(1, len(xs)):  # 由左到右推開，圓圈不重疊
            xs[index] = max(xs[index], xs[index - 1] + 9.5)
        if xs:
            slide = min(0.0, view.origin[0] + view.size[0] / 2 + 6 - xs[-1])
            xs = [x + slide for x in xs]
        for (spot_x, spot_y, number), x in zip(row, xs, strict=True):
            ax.plot([x, spot_x], [y, spot_y], color=INK, linewidth=0.3, zorder=5)
            ax.add_patch(Circle((spot_x, spot_y), 0.55, color=INK, zorder=5))
            ax.add_patch(Circle((x, y), 3.6, facecolor='white', edgecolor=INK, linewidth=0.5, zorder=6))
            ax.text(x, y - 0.15, number, ha='center', va='center', fontsize=7.2, color=INK, zorder=7)


THICK = {  # 不是片狀材料的東西，拆解紀錄上寫的厚度（公釐）從設定檔的哪裡來
    'heel_stiffener': ('inner', 'heel_stiffener', 'thickness'),
    'toe_puff': ('inner', 'toe_puff', 'thickness'),
    'strobel': ('inner', 'strobel', 'thickness'),
    'shank': ('inner', 'shank', 'thickness'),
    'outsole_tread': ('sole', 'lug'),
    'outsole_wear': ('sole', 'lug'),
    'laces': ('lace', 'thick'),
}


ATTACHED = {'laces': ('lace_tips',), 'outsole_tread': ('tread_blocks',), 'outsole_wear': ('wear_blocks',)}


def extra_numbers(shoe: dict[str, Any]) -> dict[str, str]:
    """不在設計檔裡的東西的編號：接在設計檔裡最大的零件編號後面。最後一個（'thread'）是車縫線。"""
    first = max(int(part['label']) for part in shoe['parts'].values()) + 1
    return {name: str(first + index) for index, name in enumerate([*EXTRAS, 'thread'])}


def how_made(part_id: str, part: dict[str, Any], extras: dict[str, Any]) -> str:
    """材料清單上「做法」那一格：怎麼固定，加上這一片上面的裝飾做法。"""
    rows = extras['stitching']['rows'].get(part_id, [])
    sewn = [row for row in rows if row.get('style', 'straight') in ('straight', 'zigzag')]
    said = []
    if sewn:
        word = '人字車' if sewn[0].get('style') == 'zigzag' else '車縫'
        said.append(f'{word}，離邊 ' + '、'.join(f'{row["inset"]:g}' for row in sewn))
    else:
        said.append(extras['joining'].get(part_id, '底層' if part['layer'] == 1 else '車縫'))
    embossed = sum(1 for row in rows if row.get('style') == 'emboss')
    if embossed:
        said.append(f'壓紋 {embossed} 道')
    for row in rows:
        if row.get('style') == 'bead':
            said.append(f'上緣熱熔膠條 {row.get("width", 1.2):g}')
    if any(spec['part'] == part_id and 'edge' in spec for spec in extras['perforations']):
        said.append('雕花沖孔')
    if any(spec['part'] == part_id for spec in extras.get('patterns', [])):
        said.append('菱格壓紋')
    return '；'.join(said)


def bill(shoe: dict[str, Any], shoe3d: Shoe3D, solids: list[Solid]) -> list[dict[str, Any]]:
    """一雙鞋的零件清單：編號、代號、材料、厚度、做法、估計的重量（體積乘密度，只是估算）。

    設計稿的材料清單、拆解圖與拆解紀錄都從這一份來，三個地方不會對不起來。
    """
    colorway = shoe['colorways'][shoe3d.colorway]['assign']
    by_name = {solid.name: solid for solid in solids}
    extras = shoe3d.extras
    numbers = extra_numbers(shoe)
    rows: list[dict[str, Any]] = []
    for part_id, part in sorted(shoe['parts'].items(), key=lambda item: int(item[1]['label'])):
        chosen = colorway[part_id]
        material = shoe['materials'][chosen['material']]
        how = how_made(part_id, part, extras)
        padded = extras['padding'].get(part_id)
        rows.append(
            {
                'number': part['label'],
                'solid': part_id,
                'code': part['code'],
                'name': part['name'],
                'material': material['name'],
                'material_class': material['class'],
                'color': chosen['color'],
                'thickness': extras['materials'][chosen['material']]['thickness'],
                'padding': padded['peak'] if padded else None,
                'how': how,
                'layer': part['layer'],
                'group': part.get('group'),
                'grams': weight(by_name[part_id]),
                'hidden': False,
            }
        )
    for name, (label, material_name, how) in EXTRAS.items():
        solid = by_name[name]
        code, _, plain = label.partition(' ')
        thick: Any = extras
        for key in THICK.get(name, ()):
            thick = thick[key]
        rows.append(
            {
                'number': numbers[name],
                'solid': name,
                'code': code,
                'name': plain,
                'material': material_name,
                'material_class': solid.material,
                'color': solid.color,
                'thickness': thick if name in THICK else None,
                'padding': None,
                'how': how,
                'layer': solid.layer,
                'group': None,
                'grams': weight(solid) + sum(weight(by_name[extra]) for extra in ATTACHED.get(name, ())),
                'hidden': solid.hidden,
            }
        )
    thread = shoe3d.thread
    rows.append(
        {
            'number': numbers['thread'],
            'solid': None,
            'code': 'AS-006',
            'name': '車縫線',
            'material': thread['name'],
            'material_class': 'thread',
            'color': '#f2f0e8',
            'thickness': None,
            'padding': None,
            'how': f'針距 {thread["length"]:g}；受力處打套結',
            'layer': None,
            'group': None,
            'grams': sum(weight(solid) for solid in solids if solid.kind == 'stitch'),
            'hidden': False,
        }
    )
    swatches = colors.read_swatches(HERE / extras['colors']['card'])
    for row in rows:
        row['system'] = system_of(row['code'])
        # 色號：色卡上最接近的一格。色差太大就不寫色號，只留色值，免得印出一個其實不像的色號
        found = colors.nearest(row['color'], swatches)
        row['color_ref'] = found if found['delta_e'] <= extras['colors']['tolerance'] else None
        row['zone'] = catalog_entry(row['code']).get('zone')
    return rows


def fitted(text: str, size: float, room: float, least: float = 4.5) -> float:
    """一段字要放進 room 公釐寬的格子，該用多大的字。放得下就用原來的大小，放不下就等比例縮小。

    寬度是估的：中文字算一個字寬，英數與半形符號算 0.56 個。
    """
    ems = sum(1.0 if ord(char) > 0x2E7F else 0.56 for char in text)
    wide = ems * size / 72 * 25.4
    return size if wide <= room else max(least, size * room / wide)


def parts_table(ax: Axes, rows: list[dict[str, Any]], x: float, y: float, width: float) -> None:
    """材料清單。最後一欄是估計的重量。"""
    columns = [
        (0.0, '編號'),
        (9.0, '零件'),
        (49.0, '材料'),
        (93.0, '顏色'),
        (113.0, '做法（mm）'),
        (148.0, '估重 g'),
    ]
    pitch = 5.25
    ax.add_patch(Rectangle((x, y - pitch + 1.2), width, pitch, facecolor=INK, edgecolor='none'))
    for offset, title in columns:
        ax.text(x + offset + 1.5, y - 1.5, title, fontsize=6.0, color='white', va='center')
    for index, row in enumerate(rows):
        row_y = y - (index + 1) * pitch - 1.5
        if index % 2:
            ax.add_patch(
                Rectangle((x, row_y - pitch / 2), width, pitch, facecolor='#f1f1ee', edgecolor='none')
            )
        ax.text(x + 4.5, row_y, row['number'], fontsize=6.0, color=INK, va='center', ha='center')
        ax.text(x + 10.5, row_y, f'{row["code"]} {row["name"]}', fontsize=5.8, color=INK, va='center')
        ax.text(x + 50.5, row_y, row['material'], fontsize=5.8, color=INK, va='center')
        ax.add_patch(
            Rectangle((x + 94.5, row_y - 1.6), 4.6, 3.2, facecolor=row['color'], edgecolor=INK, linewidth=0.3)
        )
        ref = row.get('color_ref')
        ax.text(
            x + 100.4,
            row_y,
            ref['code'] if ref else row['color'],
            fontsize=4.8,
            color=INK,
            va='center',
            family='DejaVu Sans Mono',
        )
        # 做法寫得長的（車線加三種裝飾）縮小字級，不能蓋到右邊的重量
        how_size = fitted(row['how'], 5.6, width - 114.5 - 9.5)
        ax.text(x + 114.5, row_y, row['how'], fontsize=how_size, color=INK, va='center')
        ax.text(
            x + width - 2.0, row_y, f'{row["grams"]:.1f}', fontsize=5.8, color=INK, va='center', ha='right'
        )
    ax.add_patch(
        Rectangle(
            (x, y - (len(rows) + 1) * pitch + 1.2),
            width,
            (len(rows) + 1) * pitch,
            facecolor='none',
            edgecolor=INK,
            linewidth=0.5,
        )
    )


def page(width: float, height: float) -> tuple[Any, Axes]:
    plt.rcParams['font.family'] = ['WenQuanYi Zen Hei', 'DejaVu Sans']
    plt.rcParams['svg.fonttype'] = 'none'
    plt.rcParams['svg.hashsalt'] = 'shoemaker'  # 同樣的輸入產生同樣的 SVG
    figure = plt.figure(figsize=(width / 25.4, height / 25.4))
    ax = figure.add_axes((0, 0, 1, 1))
    ax.set_xlim(0, width)
    ax.set_ylim(0, height)
    ax.set_aspect('equal')
    ax.axis('off')
    return figure, ax


def save(figure: Any, stem: str, *, vector: bool = True) -> None:
    if vector:
        figure.savefig(HERE / f'{stem}.svg', metadata={'Date': None, 'Creator': 'shoemaker spike 10'})
    figure.savefig(HERE / f'{stem}.png', dpi=150)
    plt.close(figure)


def sheet(shoe_file: str, stem: str, colorway: str | None = None, *, vector: bool = True) -> dict[str, Any]:
    shoe = load_shoe(shoe_file)
    shoe3d = Shoe3D(shoe, colorway=colorway)
    solids = shoe3d.build()
    seen = [solid for solid in solids if not solid.hidden]
    figure, ax = page(420, 297)
    ax.add_patch(Rectangle((6, 6), 408, 285, facecolor='none', edgecolor=INK, linewidth=0.8))
    ax.text(12, 281, shoe['name'], fontsize=13, color=INK, va='center')
    brief = shoe['brief']
    ax.text(
        12,
        273.5,
        f'鞋款：公路慢跑鞋　季別：{brief["season"]["year"]} {brief["season"]["half"]}　鞋楦：{shoe["last"]["id"]}　'
        f'配色：{shoe["colorways"][shoe3d.colorway]["name"]}　設計檔第 {shoe["revision"]} 版　單位 mm',
        fontsize=7.2,
        color=INK,
        va='center',
    )
    ax.plot([6, 414], [268, 268], color=INK, linewidth=0.5)
    numbers = {part_id: part['label'] for part_id, part in shoe['parts'].items()}
    numbers.update(extra_numbers(shoe))
    views = {
        'lateral': View('lateral', (126, 194), 0.70, seen),
        'medial': View('medial', (70, 80), 0.40, seen),
        'top': View('top', (196, 80), 0.40, seen),
        'bottom': View('bottom', (330, 44), 0.40, [s for s in seen if s.layer <= -1.0]),
    }
    above = {
        'lateral': {
            'part_tongue',
            'part_label',
            'part_eyestay',
            'part_collar',
            'part_tab',
            'laces',
            'eyelet_rings',
            'part_quarterl',
        },
        'medial': {'part_quarterm', 'part_sidem'},
        'top': {'insole'},
        'bottom': {'outsole', 'outsole_tread', 'outsole_wear', 'shank', 'midsole_lower'},
    }
    medial_only = ('part_quarterm', 'part_reflectm', 'part_sidem', 'part_mudm')
    bottom_only = ('outsole', 'outsole_tread', 'outsole_wear', 'shank')
    shown = {
        'lateral': [n for n in numbers if n not in (*medial_only, *bottom_only, 'insole')],
        'medial': list(medial_only),
        'top': ['insole'],
        'bottom': [*bottom_only, 'midsole_lower'],
    }
    for name, view in views.items():
        view.draw(ax, shoe3d, seen)
        callouts(ax, view, [(n, numbers[n]) for n in shown[name]], above=above[name])
        ax.text(
            view.origin[0] - view.size[0] / 2,
            view.origin[1] + view.size[1] / 2 + 19,
            f'{VIEW_NAMES[name]}　1:{1 / view.scale:.2f}'.replace('.00', '').replace('.50', '.5'),
            fontsize=8,
            color=INK,
        )
    listed = bill(shoe, shoe3d, solids)
    rows, grams = len(listed), sum(row['grams'] for row in listed)
    parts_table(ax, listed, 254, 263, 156)
    holes = sum(len(s.triangles) // 10 for s in solids if s.name.startswith('perf_'))
    brogue = sum(len(s.triangles) // 10 for s in solids if s.name.startswith('brogue_'))
    rows_of = shoe3d.extras['stitching']['rows']
    coded = sum(1 for row in listed if row['color_ref'])
    card = next((row['color_ref']['system'] for row in listed if row['color_ref']), '色卡')
    embossed = sum(1 for row in rows_of.get('part_counter', []) if row.get('style') == 'emboss')
    dots = sum(len(s.triangles) // 10 for s in solids if s.kind == 'print')
    notes = [
        f'估計重量 {grams:.0f} g（單隻，體積乘密度；不含內裡、膠與補強襯，只是估算）。',
        f'車線：圖上的虛線，每一針 {shoe3d.thread["length"]:g} mm、間隔 {shoe3d.thread["gap"]:g} mm；細實線是人字車。'
        f'打孔：鞋面前片 {holes} 個，直徑 1.9 mm。印刷：鞋身漸層網點 {dots} 點。',
        f'裝飾做法：前掌側飾片前緣雕花沖孔 {brogue} 個（一大兩小），裡面再車一道飾線，片面壓菱格；後跟外覆片壓紋 {embossed} 道；'
        '擋泥片上緣一條熱熔膠條；鞋舌口與拉環的上下兩端打對比色的套結。',
        f'大底：{len(shoe3d.tread_zones)} 塊橡膠（'
        + '、'.join(zone['name'] for zone in shoe3d.tread_zones)
        + '），只放在會磨到的地方，其餘露出中底。'
        + f'紋路是一整片連續的流線，{shoe3d.tread_flow["grooves"]} 條溝跨過每一塊橡膠、都通到鞋底的邊；'
        + f'稜線是圓肩的（半徑 {shoe3d.extras["sole"]["tread"]["shoulder"]:g} mm），'
        + f'紋深 {shoe3d.extras["sole"]["tread"]["depth"]:g} mm。',
        f'色號：顏色欄是「{card}」上的色號（共 {coded} 列對得到）。這是自己編的示範色卡，不是任何一家的色票；'
        '換成自己的色卡見 colors.py。螢幕上的顏色是近似值，以實體色票為準。',
        '示範用，不可直接打樣：鞋楦是程式產生的示範鞋楦；鞋底的外形、厚度、車線、鞋眼與鞋帶來自設計檔旁邊的設定檔，'
        '設計檔的格式還放不進去。',
    ]
    for index, note in enumerate(notes):
        ax.text(12, 33.3 - index * 4.6, note, fontsize=6.0, color=INK)
    save(figure, stem, vector=vector)
    return {
        'file': f'{stem}.svg' if vector else f'{stem}.png',
        'views': list(views),
        'rows': rows,
        'estimated_grams': round(grams, 1),
        'perforations': holes,
        'print_dots': dots,
        'tread_blocks': shoe3d.tread_count,
        'tread_zones': len(shoe3d.tread_zones),
        'svg_bytes': (HERE / f'{stem}.svg').stat().st_size if vector else None,
        'png_bytes': (HERE / f'{stem}.png').stat().st_size,
    }


def picture_page(
    source: Path, width: float, height: float, box: tuple[float, float, float]
) -> tuple[Any, Axes, float]:
    """一頁紙，上面放一張算好的圖。box 是圖的左下角與寬度（公釐），回傳圖的高度。"""
    from PIL import Image

    figure, ax = page(width, height)
    image = np.asarray(Image.open(source).convert('RGB'))
    tall = box[2] * image.shape[0] / image.shape[1]
    ax.imshow(
        image, extent=(box[0], box[0] + box[2], box[1], box[1] + tall), zorder=1, interpolation='lanczos'
    )
    ax.set_xlim(0, width)
    ax.set_ylim(0, height)
    return figure, ax, tall


def save_picture(figure: Any, stem: str) -> None:
    """有算圖的頁存成 JPEG（檔案小很多）。"""
    from PIL import Image

    temporary = HERE / 'out' / f'{stem}.png'
    figure.savefig(temporary, dpi=170)
    plt.close(figure)
    Image.open(temporary).convert('RGB').save(HERE / f'{stem}.jpg', quality=88, optimize=True)


def board(rendered: dict[str, Any]) -> dict[str, Any]:
    """材料與車線的樣片板：算好的圖加上每一格的名字與參數。"""
    wide = 250.0
    figure, ax, tall = picture_page(HERE / 'out' / rendered['file'], 262, 236, (6.0, 6.0, wide))
    ax.add_patch(Rectangle((6, 6), wide, tall, facecolor='none', edgecolor=INK, linewidth=0.6, zorder=3))
    ax.text(6, 6 + tall + 9.5, '驗證十：基本材料與車線的樣片', fontsize=12, color=INK, va='center')
    ax.text(
        6,
        6 + tall + 3.5,
        '每一格 46 mm 見方。上面三排是材料類別各自的質感參數，最下面一排是車線的樣式。參數是照感覺調的，還沒對過實物。',
        fontsize=6.6,
        color=INK,
        va='center',
    )
    for index, tile in enumerate(rendered['tiles']):
        x, y = rendered['anchors'][str(index)]
        look = tile.get('look') or {}
        words = [f'粗糙 {look["roughness"]:g}'] if look else []
        words += [
            f'{name} {look[key]:g}'
            for key, name in (('sheen', '絨毛'), ('coat', '亮面'), ('metallic', '金屬'))
            if key in look
        ]
        if 'pattern' in look:
            words.append(f'紋理 {look["pattern"][1]:g} mm')
        at = (6 + x * wide, 6 + y * tall)
        ax.text(*at, tile['name'], fontsize=7.4, color=INK, ha='center', va='top', zorder=4)
        ax.text(
            at[0],
            at[1] - 4.4,
            '　'.join(words),
            fontsize=5.2,
            color='#3c4148',
            ha='center',
            va='top',
            zorder=4,
        )
    save_picture(figure, 'materials')
    return {
        'file': 'materials.jpg',
        'tiles': len(rendered['tiles']),
        'bytes': (HERE / 'materials.jpg').stat().st_size,
    }


SIDE_HIDDEN = ('part_quarterm', 'part_reflectm', 'part_sidem', 'part_mudm')  # 內側的，從外側拍被擋住


def teardown(shoe_file: str, rendered: dict[str, Any]) -> dict[str, Any]:
    """拆解圖與拆解紀錄：拆開的算圖標上編號，旁邊照結構系統列出每一件的材料、厚度、做法與估計的重量。

    這裡拆的是自己的設計檔，所以每個數字都標成「估計」。拆真的鞋的時候，同一份紀錄改填量到的數字。
    """
    shoe = load_shoe(shoe_file)
    shoe3d = Shoe3D(shoe)
    solids = shoe3d.build()
    listed = bill(shoe, shoe3d, solids)
    wide, left, bottom = 236.0, 8.0, 40.0
    figure, ax, tall = picture_page(HERE / 'out' / rendered['file'], 420, 262, (left, bottom, wide))
    ax.add_patch(Rectangle((6, 6), 408, 250, facecolor='none', edgecolor=INK, linewidth=0.8, zorder=3))
    ax.text(12, 249.5, f'拆解圖：{shoe["name"]}', fontsize=12, color=INK, va='center', zorder=4)
    # 編號：圖上每一件的位置連到兩側的圓圈
    sides: dict[bool, list[tuple[float, float, str]]] = {True: [], False: []}
    unmarked = []  # 編號要從這一次的清單取，不能寫死：多一個零件，後面的編號全部會往後移
    for row in listed:
        spot = rendered['anchors'].get(row['solid'] or '')
        if row['solid'] in SIDE_HIDDEN:
            unmarked.append(row['number'])
            continue
        if spot is None:
            continue
        at = (left + spot[0] * wide, bottom + spot[1] * tall)
        sides[spot[0] < 0.5].append((at[1], at[0], row['number']))
    for on_left, found in sides.items():
        found.sort(reverse=True)
        ys = [y for y, _, _ in found]
        for index in range(1, len(ys)):  # 由上往下推開，圓圈不重疊
            ys[index] = min(ys[index], ys[index - 1] - 8.2)
        slide = max(0.0, bottom + 6.0 - ys[-1]) if ys else 0.0
        x = left + 7.0 if on_left else left + wide - 7.0
        for (spot_y, spot_x, number), y in zip(found, ys, strict=True):
            y += slide
            ax.plot([x, spot_x], [y, spot_y], color=INK, linewidth=0.35, zorder=5)
            ax.add_patch(Circle((spot_x, spot_y), 0.7, color=INK, zorder=5))
            ax.add_patch(Circle((x, y), 3.5, facecolor='white', edgecolor=INK, linewidth=0.5, zorder=6))
            ax.text(x, y - 0.15, number, ha='center', va='center', fontsize=7.0, color=INK, zorder=7)
    # 表：照結構系統分組
    x, y, width, pitch = 250.0, 243.0, 162.0, 4.62
    columns = [
        (0.0, '編號'),
        (8.0, '零件'),
        (50.0, '材料'),
        (96.0, '厚 mm'),
        (110.0, '做法'),
        (150.0, '估重 g'),
    ]
    ax.add_patch(Rectangle((x, y - pitch + 1.2), width, pitch, facecolor=INK, edgecolor='none', zorder=3))
    for offset, title in columns:
        ax.text(x + offset + 1.5, y - 1.2, title, fontsize=5.8, color='white', va='center', zorder=4)
    line = 1
    totals: dict[str, float] = {}
    for system, title in SYSTEMS.items():
        members = [row for row in listed if row['system'] == system]
        if not members:
            continue
        totals[system] = sum(row['grams'] for row in members)
        row_y = y - line * pitch - 1.2
        ax.add_patch(
            Rectangle((x, row_y - pitch / 2), width, pitch, facecolor='#dcdfe2', edgecolor='none', zorder=3)
        )
        ax.text(x + 1.5, row_y, f'{title}　{len(members)} 件', fontsize=6.0, color=INK, va='center', zorder=4)
        ax.text(
            x + width - 2,
            row_y,
            f'{totals[system]:.1f}',
            fontsize=6.0,
            color=INK,
            va='center',
            ha='right',
            zorder=4,
        )
        line += 1
        for row in members:
            row_y = y - line * pitch - 1.2
            thick = '—' if row['thickness'] is None else f'{row["thickness"]:g}'
            if row['padding']:
                thick += f' + 泡棉 {row["padding"]:g}'
            name = f'{row["code"]} {row["name"]}' + ('（夾層）' if row['hidden'] else '')
            ax.text(
                x + 4.0, row_y, row['number'], fontsize=5.6, color=INK, va='center', ha='center', zorder=4
            )
            ax.text(x + 9.5, row_y, name, fontsize=5.5, color=INK, va='center', zorder=4)
            ax.text(x + 51.5, row_y, row['material'], fontsize=5.5, color=INK, va='center', zorder=4)
            ax.text(x + 97.5, row_y, thick, fontsize=5.3, color=INK, va='center', zorder=4)
            ax.text(x + 111.5, row_y, row['how'], fontsize=5.3, color=INK, va='center', zorder=4)
            ax.text(
                x + width - 2,
                row_y,
                f'{row["grams"]:.1f}',
                fontsize=5.5,
                color=INK,
                va='center',
                ha='right',
                zorder=4,
            )
            line += 1
    ax.add_patch(
        Rectangle(
            (x, y - line * pitch + 1.2),
            width,
            line * pitch,
            facecolor='none',
            edgecolor=INK,
            linewidth=0.5,
            zorder=4,
        )
    )
    grams = sum(row['grams'] for row in listed)
    sandwiched = [row['number'] for row in listed if row['hidden']]
    notes = [
        f'估計重量合計 {grams:.0f} g（單隻）。每個數字都是「估計」：厚度來自設定，重量是體積乘密度，沒有一個是量出來的。',
        '拆真的鞋的時候用同一份紀錄：每一件改填量到的厚度與秤到的重量，並註明是量的、估的還是猜的；照片與來源只留在私有資料夾。',
        f'內側的鞋身片、擋泥片、支撐片、反光片（{"、".join(unmarked)}）被擋住，圖上沒有標。'
        f'夾層的 {len(sandwiched)} 件（{"、".join(sandwiched)}）只在拆開後看得到。',
    ]
    for index, note in enumerate(notes):
        ax.text(12, 30.0 - index * 5.2, note, fontsize=6.2, color=INK, zorder=4)
    save_picture(figure, 'teardown')
    record = {
        'format': 'shoemaker.teardown',
        'version': 0,
        'note': '驗證十的草稿：拆解紀錄的格式還沒定。這一份拆的是自己的設計檔，數字都是估計。',
        'id': 'td_runnera',
        'subject': {
            'name': shoe['name'],
            'category': shoe['brief']['category'],
            'size': {'system': 'EU', 'value': '42'},
            'source': 'own-design',
            'design': {'id': shoe['id'], 'revision': shoe['revision']},
        },
        'components': [
            {
                'number': row['number'],
                'type': row['code'],
                'name': row['name'],
                'system': row['system'],
                'zone': row['zone'],
                'layer': row['layer'],
                'sandwiched': row['hidden'],
                'material': {
                    'class': row['material_class'],
                    'name': row['material'],
                    'color': row['color'],
                    'color_ref': None
                    if row['color_ref'] is None
                    else {key: row['color_ref'][key] for key in ('system', 'code', 'name')},
                },
                'thickness': None
                if row['thickness'] is None
                else {'value': row['thickness'], 'unit': 'mm', 'basis': 'estimated'},
                'padding': None
                if row['padding'] is None
                else {'value': row['padding'], 'unit': 'mm', 'basis': 'estimated'},
                'weight': {'value': round(row['grams'], 2), 'unit': 'g', 'basis': 'estimated'},
                'joining': row['how'],
                'element': row['group'],
                'evidence': [],
            }
            for row in listed
        ],
        'totals': {
            'weight': {'value': round(grams, 1), 'unit': 'g', 'basis': 'estimated'},
            'by_system': {system: round(value, 1) for system, value in totals.items()},
        },
    }
    (HERE / 'teardown.json').write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + '\n', encoding='utf-8'
    )
    return {
        'file': 'teardown.jpg',
        'record': 'teardown.json',
        'components': len(listed),
        'numbered_on_the_picture': sum(len(found) for found in sides.values()),
        'systems': {SYSTEMS[system]: round(value, 1) for system, value in totals.items()},
        'estimated_grams': round(grams, 1),
        'bytes': (HERE / 'teardown.jpg').stat().st_size,
    }


def swap() -> dict[str, Any]:
    """換元素：同一雙鞋，側邊的元素從甲換成乙，其他的線一條都不動。"""
    first, second = load_shoe('runner.shoe.json'), load_shoe('runner-b.shoe.json')
    figure, ax = page(420, 150)
    for index, (shoe, title) in enumerate(
        ((first, '側邊元素甲：中足支撐片'), (second, '側邊元素乙：側向支撐片'))
    ):
        shoe3d = Shoe3D(shoe)
        solids = [solid for solid in shoe3d.build() if not solid.hidden]
        view = View('lateral', (108 + index * 204, 70), 0.62, solids)
        view.draw(ax, shoe3d, solids)
        ax.text(108 + index * 204 - view.size[0] / 2, 122, title, fontsize=9, color=INK)
    save(figure, 'swap', vector=False)

    def same(kind: str) -> tuple[int, int]:
        keys = [k for k in first[kind] if not first[kind][k].get('group')]
        return sum(first[kind][k] == second[kind].get(k) for k in keys), len(keys)

    grouped = {edge['from'] for edge in first['edges'].values() if edge.get('group')} | {
        edge['to'] for edge in first['edges'].values() if edge.get('group')
    }
    kept_points = [k for k in first['points'] if k not in grouped]
    return {
        'edges_outside_the_element_unchanged': list(same('edges')),
        'parts_outside_the_element_unchanged': list(same('parts')),
        'points_outside_the_element_unchanged': [
            sum(first['points'][k] == second['points'].get(k) for k in kept_points),
            len(kept_points),
        ],
        'element_parts': {
            'a': sorted(k for k, v in first['parts'].items() if v.get('group')),
            'b': sorted(k for k, v in second['parts'].items() if v.get('group')),
        },
    }


def main() -> None:
    (HERE / 'out').mkdir(exist_ok=True)
    results = {'sheet': sheet('runner.shoe.json', 'sheet'), 'swap': swap()}
    (HERE / 'out' / 'sheet.json').write_text(
        json.dumps(results, ensure_ascii=False, indent=2) + '\n', encoding='utf-8'
    )
    print(json.dumps(results, ensure_ascii=False))


if __name__ == '__main__':
    main()
