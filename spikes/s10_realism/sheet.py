"""向量設計稿：外側、內側、上方三個視圖，車線、布料的紋理、編號標註與材料清單。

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
from spikes.s10_realism.assemble import STITCH_ROWS, Shoe3D, Solid, load_shoe, polygons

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
}
VIEW_NAMES = {'lateral': '外側', 'medial': '內側', 'top': '上方'}
HATCH = {  # 材料類別 → 圖上的紋理
    'mesh': '.....',
    'knit': '||||||',
    'webbing': '//////',
    'lace': '//////',
    'rubber-compound': 'xxxxx',
    'lining': '-----',
}
EXTRAS = {  # 不在設計檔裡的東西，圖上的編號與材料清單要寫的字
    'laces': ('15', 'AC-001 鞋帶', '聚酯扁帶 5 mm', '穿 6 對孔'),
    'eyelet_rings': ('16', 'AC-003 鞋帶孔', '沖孔，TPU 圈', '每側 6 個'),
    'insole': ('17', 'IN-001 鞋墊', '針織布面，開孔 PU 泡棉', '可取出'),
    'midsole': ('18', 'MD-001 中底主體', 'EVA 泡棉', '模製，側牆包覆'),
    'outsole': ('19', 'OS-001 大底主體', '橡膠複合材料', '貼合'),
}
CLASS_NAMES = {'tpu-film': '熱貼', 'reflective': '熱貼'}


def darker(color: str, keep: float) -> tuple[float, float, float]:
    r, g, b = matplotlib.colors.to_rgb(color)
    return (r * keep, g * keep, b * keep)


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
        if solid.kind in (
            'part',
            'midsole',
            'outsole',
            'insole',
        ):  # 輪廓邊緣上的面朝向算不準，會留下鋸齒與小洞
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
        drawn = [s for s in solids if s.kind not in ('stitch',)]
        if self.name == 'top':
            return sorted(drawn, key=lambda s: s.layer)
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
            if solid.kind == 'eyelet':
                line = 0.25
            fill = patch(shape, facecolor=solid.color, edgecolor='none', zorder=2)
            if fill is None:
                continue
            ax.add_patch(fill)
            hatch = HATCH.get(solid.material)
            if hatch:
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
            edge = patch(shape, facecolor='none', edgecolor=INK, linewidth=line, joinstyle='round', zorder=2)
            if edge is not None:
                ax.add_patch(edge)
            if solid.kind == 'part':
                self.stitching(ax, shoe3d, solid)
        if self.name != 'top':
            self.sole_lines(ax, solids)

    def stitching(self, ax: Axes, shoe3d: Shoe3D, solid: Solid) -> None:
        dash = (0, (2.6 * self.scale * POINTS_PER_MM / 0.45, 0.8 * self.scale * POINTS_PER_MM / 0.45))
        color = '#f2f0e8' if matplotlib.colors.to_rgb(solid.color)[0] < 0.5 else '#6c737b'
        for path, normal in shoe3d.stitch_paths(solid.name):
            seen = self.facing(normal)
            flat = self.on_paper(path)
            start = 0
            for index in range(1, len(flat) + 1):
                if index == len(flat) or not seen[index] or not seen[index - 1]:
                    if index - start > 3 and seen[start]:
                        ax.plot(*flat[start:index].T, color=color, linewidth=0.45, linestyle=dash, zorder=3)
                    start = index

    def sole_lines(self, ax: Axes, solids: list[Solid]) -> None:
        """側牆上那道溝：中底的第 4 圈就是溝底。"""
        midsole = next(s for s in solids if s.kind == 'midsole')
        count = len(midsole.points) // 8
        groove = midsole.points[4 * count : 5 * count]
        normal_side = groove[:, 1] * self.toward[1] > 0
        flat = self.on_paper(groove[normal_side])
        flat = flat[np.argsort(flat[:, 0])][3:-3]
        ax.plot(*flat.T, color=darker('#f6f5f1', 0.62), linewidth=0.5, zorder=3)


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


def parts_table(ax: Axes, shoe: dict[str, Any], x: float, y: float, width: float) -> int:
    colorway = next(iter(shoe['colorways'].values()))['assign']
    rows = []
    for part_id, part in sorted(shoe['parts'].items(), key=lambda item: int(item[1]['label'])):
        chosen = colorway[part_id]
        material = shoe['materials'][chosen['material']]
        if part['code'] in STITCH_ROWS:
            how = '車縫，離邊 ' + '、'.join(f'{row:g}' for row in STITCH_ROWS[part['code']])
        else:
            how = CLASS_NAMES.get(material['class'], '底層' if part['layer'] == 1 else '車縫')
        rows.append((part['label'], f'{part["code"]} {part["name"]}', material['name'], chosen['color'], how))
    extras_colors = {
        'laces': '#f4f2ec',
        'eyelet_rings': '#3a3d42',
        'insole': '#3b4048',
        'midsole': '#f6f5f1',
        'outsole': '#2a2c30',
    }
    for name, (number, label, material, how) in EXTRAS.items():
        rows.append((number, label, material, extras_colors[name], how))
    rows.append(('20', 'AS-006 車縫線', '聚酯縫線', '#f2f0e8', '針距 2.6 mm'))
    columns = [(0.0, '編號'), (9.0, '零件'), (50.0, '材料'), (96.0, '顏色'), (118.0, '做法（mm）')]
    pitch = 6.6
    ax.add_patch(Rectangle((x, y - pitch + 1.6), width, pitch, facecolor=INK, edgecolor='none'))
    for offset, title in columns:
        ax.text(x + offset + 1.5, y - 1.9, title, fontsize=6.6, color='white', va='center')
    for index, (number, label, material, color, how) in enumerate(rows):
        row_y = y - (index + 1) * pitch - 1.9
        if index % 2:
            ax.add_patch(
                Rectangle((x, row_y - pitch / 2), width, pitch, facecolor='#f1f1ee', edgecolor='none')
            )
        ax.text(x + 4.5, row_y, number, fontsize=6.6, color=INK, va='center', ha='center')
        ax.text(x + 10.5, row_y, label, fontsize=6.4, color=INK, va='center')
        ax.text(x + 51.5, row_y, material, fontsize=6.4, color=INK, va='center')
        ax.add_patch(
            Rectangle((x + 97.5, row_y - 1.9), 5.2, 3.8, facecolor=color, edgecolor=INK, linewidth=0.3)
        )
        ax.text(x + 104.2, row_y, color, fontsize=5.2, color=INK, va='center', family='DejaVu Sans Mono')
        ax.text(x + 119.5, row_y, how, fontsize=6.2, color=INK, va='center')
    ax.add_patch(
        Rectangle(
            (x, y - (len(rows) + 1) * pitch + 1.6),
            width,
            (len(rows) + 1) * pitch,
            facecolor='none',
            edgecolor=INK,
            linewidth=0.5,
        )
    )
    return len(rows)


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


def sheet(shoe_file: str, stem: str) -> dict[str, Any]:
    shoe = load_shoe(shoe_file)
    shoe3d = Shoe3D(shoe)
    solids = shoe3d.build()
    figure, ax = page(420, 297)
    ax.add_patch(Rectangle((6, 6), 408, 285, facecolor='none', edgecolor=INK, linewidth=0.8))
    ax.text(12, 281, shoe['name'], fontsize=13, color=INK, va='center')
    brief = shoe['brief']
    ax.text(
        12,
        273.5,
        f'鞋款：公路慢跑鞋　季別：{brief["season"]["year"]} {brief["season"]["half"]}　鞋楦：{shoe["last"]["id"]}　設計檔第 {shoe["revision"]} 版　單位 mm',
        fontsize=7.2,
        color=INK,
        va='center',
    )
    ax.plot([6, 414], [268, 268], color=INK, linewidth=0.5)
    numbers = {part_id: part['label'] for part_id, part in shoe['parts'].items()}
    numbers.update({name: number for name, (number, *_rest) in EXTRAS.items()})
    views = {
        'lateral': View('lateral', (137, 201), 0.80, solids),
        'medial': View('medial', (88, 76), 0.50, solids),
        'top': View('top', (262, 66), 0.50, solids),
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
        'medial': {'part_quarterm'},
        'top': {'insole'},
    }
    shown = {
        'lateral': [
            n for n in numbers if n not in ('part_quarterm', 'part_reflectm', 'part_sidem', 'insole')
        ],
        'medial': ['part_quarterm', 'part_reflectm', 'part_sidem'],
        'top': ['insole'],
    }
    for name, view in views.items():
        view.draw(ax, shoe3d, solids)
        callouts(ax, view, [(n, numbers[n]) for n in shown[name]], above=above[name])
        ax.text(
            view.origin[0] - view.size[0] / 2,
            view.origin[1] + view.size[1] / 2 + (17 if name == 'lateral' else 14),
            f'{VIEW_NAMES[name]}　1:{1 / view.scale:.2f}'.replace('.00', '').replace('1:1.25', '4:5'),
            fontsize=8,
            color=INK,
        )
    # 內側與上方的位置：內側在左下，上方在它右邊
    rows = parts_table(ax, shoe, 268, 262, 142)
    ax.text(
        268,
        262 - (rows + 1) * 6.6 - 3.5,
        '車線：圖上的虛線。每一針 2.6 mm，間隔 0.8 mm。',
        fontsize=6.2,
        color=INK,
    )
    ax.text(
        12,
        10.5,
        '示範用，不可直接打樣：鞋楦是程式產生的示範鞋楦。鞋底的外形、各層厚度、車線、鞋眼與鞋帶是寫在程式裡的設定，設計檔還放不進去。',
        fontsize=6.4,
        color=INK,
    )
    save(figure, stem)
    return {
        'file': f'{stem}.svg',
        'views': list(views),
        'rows': rows,
        'svg_bytes': (HERE / f'{stem}.svg').stat().st_size,
        'png_bytes': (HERE / f'{stem}.png').stat().st_size,
    }


def swap() -> dict[str, Any]:
    """換元素：同一雙鞋，側邊的元素從甲換成乙，其他的線一條都不動。"""
    first, second = load_shoe('runner.shoe.json'), load_shoe('runner-b.shoe.json')
    figure, ax = page(420, 150)
    for index, (shoe, title) in enumerate(
        ((first, '側邊元素甲：中足支撐片'), (second, '側邊元素乙：擋泥片'))
    ):
        shoe3d = Shoe3D(shoe)
        solids = shoe3d.build()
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
