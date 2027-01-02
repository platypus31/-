"""拆解圖：把拆開的鞋畫成一頁標了編號的圖（``exploded.pdf``），旁邊附對照的清單。

3D 檔裡已經有拆開的動畫（``shoemaker.assemble.explode``），但要有 3D 軟體才看得到。版師拿在手上、
印出來討論的是一張圖：每一樣東西照疊合的順序拉開，標上編號，編號在零件表裡找得到。

**這是示意圖，不是尺寸。** 畫法：

- **兩頁：從外側看、從內側看**，都偏鞋頭、偏上方（``AZIMUTH``、``ELEVATION``）。只看一側的話，另一側的
  零件大半被擋住。平行投影，沒有透視：平行的邊畫出來還是平行，兩片一樣大的零件畫出來也一樣大。
- **拉開的方向**和 3D 檔裡的一樣，**距離放大 ``SPREAD`` 倍**：3D 可以轉著看，一張圖不行，要拉得更開
  兩層之間才看得到空隙。
- **每一樣東西畫它的外輪廓**，塗上配色的淡色，離眼睛遠的先畫、近的蓋在上面。誰先誰後看整個實體
  平均離眼睛多遠；繞過鞋頭或後跟的大片和它旁邊的零件，個別地方的前後可能和實物不同。
- **編號放在沒有被別的東西擋住的地方**，而且盡量離邊遠、不和別的編號疊在一起。整個被擋住的，
  編號仍然畫在它的位置上，清單裡註明。

**編號和零件表是同一套**（``callouts``）：用設計檔的標號；沒有標號、或和別的零件重複的，用目錄編號；
還是重複的用片名。三種在 ``bom.csv`` 裡各有一欄（「標號」「目錄編號」「紙版片名」）。

輪廓怎麼算（``silhouette``）：朝向眼睛的三角形合起來的範圍。不把幾萬個三角形一個一個合起來（範例鞋
要十幾秒），只拿「只屬於一個朝前三角形」的邊（輪廓一定在這些邊上）圍出一格一格，再看每一格裡面
是不是真的有三角形蓋著。
"""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import shapely
from shapely.geometry.base import BaseGeometry

from shoemaker.mesh import Floats, Ints
from shoemaker.pack.bom import HEADINGS, Row
from shoemaker.pack.lettering import Lettering
from shoemaker.pack.pdf import POINTS_PER_MM, Pdf, _fitted, _number, _text, bind_pages

__all__ = [
    'AZIMUTH',
    'ELEVATION',
    'PAPER',
    'SIDES',
    'SPREAD',
    'Drawing',
    'Mark',
    'Shown',
    'callouts',
    'lay_out',
    'silhouette',
    'view',
    'write_exploded',
]

SIDES = {'lateral': '從外側看', 'medial': '從內側看'}
"""畫哪幾頁：從鞋楦的哪一側看（楦面地圖的名稱），與印在標題上的字。"""

AZIMUTH = 35.0
"""看的方向從正側面往鞋頭轉多少度。"""

ELEVATION = 30.0
"""看的方向從水平往上抬多少度。抬起來，往內外側拉開的零件在圖上才會上下分開。"""

SPREAD = 3.0
"""圖上拉開的距離是 3D 檔裡的幾倍。"""

PAPER = (297.0, 210.0)
"""A4 橫放（公釐）。示意圖不是 1:1，縮到放得進去。"""

FIGURE = (12.0, 12.0, 172.0, 180.0)
"""圖畫在紙上的哪一塊：左、下、右、上（公釐）。"""

LIST = (180.0, 287.0, 180.0, 12.0)
"""清單：左、右、第一列的高度、最低到哪裡（公釐）。"""

COLUMNS = (0.0, 16.0, 60.0)
"""清單三欄（編號、名稱、片名或目錄編號）各從清單左邊往右多遠開始（公釐）。"""

ROW, SMALLEST_ROW = 4.2, 2.4
"""清單每一列多高（公釐）；列數多到放不下時縮小，最小到多少。"""

LETTER = 2.6
"""編號與清單的字多大（公釐）。"""

BUBBLE = 2.3
"""編號的圈半徑（公釐）。字比圈寬的（目錄編號）把圈拉長。"""

TINT = 0.5
"""塗的顏色是配色往白色靠多少：0 是原色，1 是白色。淡一點，輪廓線與編號才清楚。"""

NO_COLOR = '#c8c8c8'

SMOOTH = 0.02
"""輪廓上比這個還小的起伏（公釐，紙上）拿掉：肉眼看不出來，檔案小很多。"""

FACING = 1e-9
"""投影之後面積比這個小的三角形（平方公釐）當成側著對眼睛，不算朝前。"""

GRID = 40000
"""找編號的位置時最多試幾個點。"""


@dataclass(frozen=True, slots=True, eq=False)
class Shown:
    """要畫在圖上的一樣東西。"""

    source: str
    """設計檔裡的哪一個對象，和零件表的 ``source`` 相同。"""
    callout: str
    """圖上的編號。"""
    name: str
    piece: str
    """片名；沒有片名的（鞋底的每一層）是目錄編號。"""
    color: str | None
    points: Floats
    triangles: Ints
    pull: tuple[float, float, float] | None = None
    """拆開時搬多遠（``shoemaker.assemble.explode``）；不動的是 ``None``。"""


@dataclass(frozen=True, slots=True, eq=False)
class Mark:
    """畫好的一樣東西：輪廓與編號的位置，都是紙上的公釐。"""

    source: str
    callout: str
    outline: BaseGeometry
    at: tuple[float, float]
    """編號的圈的中心。"""
    hidden: bool
    """整個被別的東西擋住，圖上看不到它的輪廓。"""
    color: str | None


@dataclass(frozen=True, slots=True, eq=False)
class Drawing:
    marks: tuple[Mark, ...]
    """照畫的先後：離眼睛遠的在前面。"""
    scale: float
    """紙上的 1 公釐是實際的幾公釐。"""


def callouts(rows: Sequence[Row]) -> dict[str, str]:
    """每一列在圖上用什麼編號（鍵是 ``Row.source``）。

    依序試標號、目錄編號、片名：這一欄有寫、和別列的同一欄不重複、也沒有被別列拿去當編號的，就用它。
    都不行的用 ``source``（它一定不重複）。這樣圖上的每個編號在零件表裡都只對到一列。
    """
    chosen: dict[str, str] = {}
    for field in ('label', 'code', 'piece'):
        values = [getattr(row, field) for row in rows]
        for row in rows:
            value = getattr(row, field)
            if row.source in chosen or not value or values.count(value) > 1:
                continue
            if value not in chosen.values():
                chosen[row.source] = value
    return {row.source: chosen.get(row.source, row.source) for row in rows}


def view(foot: str, side: str = 'lateral') -> tuple[Floats, Floats, Floats]:
    """看的方向：紙上的右、紙上的上、從鞋指向眼睛，三個互相垂直的單位向量（鞋楦的座標）。

    鞋楦的座標是 X 往鞋頭、Z 往上、Y 往左。右腳的外側是 -Y，左腳的是 +Y；``side`` 是眼睛在哪一側。
    """
    sign = (-1.0 if foot == 'right' else 1.0) * (1.0 if side == 'lateral' else -1.0)
    turn, lift = np.radians(AZIMUTH), np.radians(ELEVATION)
    toward = np.array([np.sin(turn) * np.cos(lift), sign * np.cos(turn) * np.cos(lift), np.sin(lift)])
    right = np.cross([0.0, 0.0, 1.0], toward)
    right /= np.linalg.norm(right)
    return right, np.cross(toward, right), toward


def silhouette(flat: Floats, triangles: Ints) -> BaseGeometry:
    """一個實體投影之後的外輪廓（多邊形，可能有洞、可能好幾塊）。``flat`` 是每個頂點投影後的位置。

    只看正面朝向眼睛的三角形（投影後逆時針的）。封閉的實體，朝向眼睛的那一半和背向的那一半蓋住的範圍
    相同，看一半就夠；沒有封閉的一片面，只有正面朝向眼睛時畫得出來。成品包裡的實體都是封閉的。
    """
    corners = flat[triangles]
    ahead, behind = corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]
    front = triangles[ahead[:, 0] * behind[:, 1] - ahead[:, 1] * behind[:, 0] > 2 * FACING]
    if not len(front):
        return shapely.Polygon()
    edges = np.sort(np.concatenate([front[:, [0, 1]], front[:, [1, 2]], front[:, [2, 0]]]), axis=1)
    unique, count = np.unique(edges, axis=0, return_counts=True)
    rim = shapely.linestrings(flat[unique[count == 1]])
    cells = shapely.get_parts(shapely.polygonize([shapely.union_all(rim)]))
    if not len(cells):
        return shapely.Polygon()
    faces = np.asarray(shapely.polygons(flat[front]))
    covered = shapely.STRtree(faces).query(shapely.point_on_surface(cells), predicate='intersects')
    return shapely.union_all(cells[np.unique(covered[0])])


def lay_out(shown: Sequence[Shown], foot: str, side: str = 'lateral') -> Drawing:
    """把每一樣東西搬到拆開的位置、投影、縮到圖框裡，排好前後，找好編號的位置。"""
    right, up, toward = view(foot, side)
    found = []
    for each in shown:
        moved = each.points + (np.asarray(each.pull) * SPREAD if each.pull is not None else 0.0)
        flat = np.round(np.stack([moved @ right, moved @ up], axis=1), 3)
        shape = silhouette(flat, each.triangles)
        if not shape.is_empty:
            found.append((float((moved @ toward).mean()), each.source, each, shape))
    if not found:
        return Drawing((), 1.0)
    found.sort(key=lambda item: item[:2])
    left, bottom, far_right, top = FIGURE
    x0, y0, x1, y1 = shapely.total_bounds([item[3] for item in found])
    scale = max((x1 - x0) / (far_right - left), (y1 - y0) / (top - bottom), 1e-9)
    move = (
        (left + far_right) / 2 - (x0 + x1) / 2 / scale,
        (bottom + top) / 2 - (y0 + y1) / 2 / scale,
    )
    shapes = [_on_paper(item[3], scale, move) for item in found]

    # 每一樣東西沒有被後面畫的擋住的部分
    seen: list[BaseGeometry] = []
    cover: BaseGeometry = shapely.Polygon()
    for shape in reversed(shapes):
        seen.append(shapely.difference(shape, cover))
        cover = shapely.union(cover, shape)
    seen.reverse()

    # 看得到的地方越小，能放編號的位置越少，先放
    spots: dict[int, tuple[float, float]] = {}
    order = sorted(range(len(found)), key=lambda index: (seen[index].area, found[index][1]))
    for index in order:
        area = seen[index] if not seen[index].is_empty else shapes[index]
        spots[index] = _spot(area, list(spots.values()))
    marks = tuple(
        Mark(each.source, each.callout, shapes[index], spots[index], seen[index].is_empty, each.color)
        for index, (_, _, each, _) in enumerate(found)
    )
    return Drawing(marks, float(scale))


def _on_paper(shape: BaseGeometry, scale: float, move: tuple[float, float]) -> BaseGeometry:
    placed = shapely.transform(shape, lambda points: points / scale + move)
    return shapely.set_precision(shapely.simplify(placed, SMOOTH), 0.001)


def _spot(area: BaseGeometry, taken: Sequence[tuple[float, float]]) -> tuple[float, float]:
    """在 ``area`` 裡放編號的位置：離邊界遠、離已經放好的編號也遠。兩個都顧，取比較差的那個最好的點。"""
    x0, y0, x1, y1 = area.bounds
    step = max(min(x1 - x0, y1 - y0) / 24, float(np.sqrt((x1 - x0) * (y1 - y0) / GRID)), 1e-3)
    across, along = np.meshgrid(np.arange(x0 + step / 2, x1, step), np.arange(y0 + step / 2, y1, step))
    across, along = across.ravel(), along.ravel()
    inside = shapely.contains_xy(area, across, along)
    if not inside.any():
        point = area.representative_point()
        return float(point.x), float(point.y)
    across, along = across[inside], along[inside]
    room = shapely.distance(shapely.boundary(area), shapely.points(across, along))
    for x, y in taken:
        room = np.minimum(room, np.hypot(across - x, along - y) - 2 * BUBBLE)
    best = int(np.argmax(np.round(room, 6)))
    return round(float(across[best]), 3), round(float(along[best]), 3)


def write_exploded(shown: Sequence[Shown], *, title: str, foot: str) -> Pdf:
    """畫成 PDF，``SIDES`` 的每一側一頁。``title`` 是印在標題下面的那一行（哪一份設計、哪一腳）。"""
    letters = Lettering()
    notes = (
        '示意圖，不是尺寸：零件照疊合的順序拉開，拉開的距離不代表尺寸。{ratio}　NOT TO SCALE',
        f'編號對照零件表（bom.csv）的「{HEADINGS["label"]}」；沒有標號的是「{HEADINGS["code"]}」。',
    )
    texts = {'': ''.join(('拆解圖　EXPLODED VIEW', *SIDES.values(), title, *notes))}
    texts |= {each.source: each.name for each in shown}
    missing = {source: lost for source, text in texts.items() if (lost := letters.missing(text))}
    pages = []
    for count, (side, said) in enumerate(SIDES.items(), start=1):
        drawing = lay_out(shown, foot, side)
        ratio = f'約 1:{drawing.scale:.1f}' if drawing.marks else ''
        heading = [
            (f'拆解圖（{said}）　EXPLODED VIEW', 5.0),
            (f'{title}   {count} / {len(SIDES)}', 3.0),
            (notes[0].format(ratio=ratio), 2.6),
            (notes[1], 2.6),
        ]
        lines = [f'{POINTS_PER_MM:.10f} 0 0 {POINTS_PER_MM:.10f} 0 0 cm', '1 j 1 J']
        room = PAPER[0] - 2 * FIGURE[0]
        for (text, size), height in zip(heading, (198.0, 192.5, 188.3, 184.8), strict=True):
            fitted, size = _fitted(letters, text, room, size)
            lines.append(_text(letters, fitted, FIGURE[0], height, size))
        lines.append('0.18 w 0.15 G')
        for mark in drawing.marks:
            lines.append(f'{_paint(mark.color)} rg')
            lines.append(_filled(mark.outline))
        lines.append('1 g 0 G 0.15 w')
        for mark in drawing.marks:
            lines += _callout(letters, mark.callout, mark.at)
        lines += _list(letters, shown, {mark.source: mark for mark in drawing.marks})
        pages.append((PAPER, '\n'.join(lines).encode('ascii')))
    return Pdf(bind_pages(letters, pages), missing)


def _paint(color: str | None) -> str:
    """配色往白色靠 ``TINT`` 之後的顏色，寫成 PDF 的三個 0 到 1 的數字。"""
    color = color or NO_COLOR
    levels = [int(color[index : index + 2], 16) / 255 for index in (1, 3, 5)]
    return ' '.join(_number(round(level + (1 - level) * TINT, 3)) for level in levels)


def _filled(shape: BaseGeometry) -> str:
    """多邊形的每一圈接成一條路徑，塗滿再描邊。洞用奇偶規則挖掉。"""
    rings = []
    for polygon in shapely.get_parts(shape):
        if polygon.geom_type != 'Polygon':
            continue
        for ring in (polygon.exterior, *polygon.interiors):
            rows = [f'{_number(x)} {_number(y)}' for x, y in np.asarray(ring.coords)[:-1].tolist()]
            rings.append(f'{rows[0]} m ' + ' '.join(f'{row} l' for row in rows[1:]) + ' h')
    return ' '.join(rings) + ' B*' if rings else 'n'


def _callout(letters: Lettering, text: str, at: tuple[float, float]) -> list[str]:
    """編號：白底的圈，字在中間。字比圈寬就把圈拉長。"""
    x, y = at
    wide = letters.width(text) * LETTER
    half = max(BUBBLE, wide / 2 + 0.8)
    return [
        _pill(x, y, half, BUBBLE),
        '0 g',
        _text(letters, text, x - wide / 2, round(y - LETTER * 0.36, 3), LETTER),
        '1 g',
    ]


def _pill(x: float, y: float, half: float, radius: float) -> str:
    """兩頭是半圓的長條；``half`` 等於 ``radius`` 時是圓。塗滿再描邊。"""
    k = radius * 0.5522847498
    left, right = x - half + radius, x + half - radius
    steps = [
        f'{_number(left)} {_number(y - radius)} m',
        f'{_number(right)} {_number(y - radius)} l',
        _curve(right + k, y - radius, right + radius, y - k, right + radius, y),
        _curve(right + radius, y + k, right + k, y + radius, right, y + radius),
        f'{_number(left)} {_number(y + radius)} l',
        _curve(left - k, y + radius, left - radius, y + k, left - radius, y),
        _curve(left - radius, y - k, left - k, y - radius, left, y - radius),
    ]
    return ' '.join(steps) + ' b'


def _curve(*numbers: float) -> str:
    return ' '.join(_number(number) for number in numbers) + ' c'


def _list(letters: Lettering, shown: Sequence[Shown], marks: dict[str, Mark]) -> list[str]:
    """右邊的對照清單：編號、名稱、片名。數字的編號照大小排前面，其餘照字母。"""
    left, right, top, bottom = LIST
    rows = sorted(shown, key=lambda each: _in_order(each.callout))
    pitch = max(min(ROW, (top - bottom) / (len(rows) + 1)), SMALLEST_ROW)
    size = round(LETTER * pitch / ROW, 2)
    starts = [left + column for column in COLUMNS]
    widths = [after - start - 1.5 for start, after in zip(starts, [*starts[1:], right + 1.5], strict=True)]
    lines = ['0 g']

    def row(height: float, cells: Sequence[str]) -> None:
        for start, width, cell in zip(starts, widths, cells, strict=True):
            fitted, fit = _fitted(letters, cell, width, size)
            lines.append(_text(letters, fitted, start, round(height, 3), min(fit, size)))

    row(top, ('編號', HEADINGS['name'], f'{HEADINGS["piece"]}／{HEADINGS["code"]}'))
    under = _number(top - pitch * 0.35)
    lines += ['0.12 w', f'{_number(left)} {under} m {_number(right)} {under} l S']
    for index, each in enumerate(rows):
        height = top - pitch * (index + 1)
        if height < bottom:
            row(height, ('…', f'其餘 {len(rows) - index} 樣見零件表', ''))
            break
        mark = marks.get(each.source)
        note = '（圖上沒有）' if mark is None else '（圖上被擋住）' if mark.hidden else ''
        row(height, (each.callout, each.name + note, each.piece))
    return lines


def _in_order(callout: str) -> tuple[int, int, str]:
    if callout.isascii() and callout.isdigit():
        return 0, int(callout), ''
    return 1, 0, callout
