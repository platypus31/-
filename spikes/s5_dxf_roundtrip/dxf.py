"""驗證五要交給版房的紙版：把幾個零件逐片攤平，寫成 DXF，再讀回來。

和驗證一（`spikes/common/pattern_files.py`）的差別：那邊只問「檔案寫不寫得出來」，這一份是要讓版師
用版房的 CAD 打開來量的，所以多了車線參考、對位記號、表頭與圖層說明，文字有英數與中文兩份，
換行用 Windows 的 CRLF。

寫出來的是**淨版**：沒有縫份、沒有搭接量、沒有取跳。攤平是在程式算的示範鞋楦上做的，不能拿去打樣。

只有這個檔用到 ezdxf；這裡不載入 Blender。
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import ezdxf
import numpy as np
import shapely
from ezdxf import options, units
from ezdxf.lldxf.encoding import decode_dxf_unicode

from shoemaker.catalog import read_files
from spikes.common.design import LastSpace, Shoe
from spikes.common.flatten import flatten, report
from spikes.common.mesh import Floats, polyline_length
from spikes.common.parts import loop_regions, part_mesh, shoelace

# 不把存檔時間與隨機的識別碼寫進檔頭：同樣的輸入要得到逐位元組相同的檔（驗證一找到的第一步）。
options.write_fixed_meta_data_for_testing = True
# 寫 R12 時函式庫會提醒「這個版本沒有單位欄位」。這是已知的限制（結果頁有寫），不用每次都印。
logging.getLogger('ezdxf').setLevel(logging.ERROR)

VERSIONS = ('R12', 'R2010')  # R12 最舊、認得的軟體最多；R2010 有單位欄位，文字存成 UTF-8
FILES = {version: f'patterns-{version.lower()}.dxf' for version in VERSIONS}
CALIBRATION_MM = 100.0
GAP_MM = 20.0  # 片與片之間的距離
# 座標寫到小數第三位（千分之一公釐）。攤平用到的數學函式庫會依處理器走不同的路徑，
# 算出來的座標差在 1e-10 mm 上下；不捨入的話換一台機器檔案就不一樣（驗證一找到的第二個原因）。
WRITE_DECIMALS = 3
NOTCH_MM = 3.0  # 對位記號：從裁切線往裡面畫的短線有多長
TEXT_HEIGHT = 4.0
ZH_FONT = (
    'mingliu.ttc'  # R2010 的中文用的字型檔名：繁體中文 Windows 內建的明體。開檔的電腦沒有就由軟體自己替換
)
NAME_RULE = re.compile(r'[A-Z0-9$_-]{1,31}')  # R12 的圖層、圖塊名稱只能這樣寫

# 圖層：名稱（兩種版本相同，只用大寫英數與底線）、AutoCAD 的色號、中文說明、英文說明
LAYERS: tuple[tuple[str, int, str, str], ...] = (
    ('CUT', 7, '裁切線（淨版，不含縫份）', 'CUT LINE (NET, NO ALLOWANCE)'),
    ('STITCH', 5, '車線參考', 'STITCH LINE, REFERENCE ONLY'),
    ('NOTCH', 1, '對位記號（前、後中線的位置）', 'CENTRE MARKS'),
    ('TEXT', 3, '文字：編號、零件代號、英文名稱', 'LABELS'),
    ('TEXT_ZH', 4, '文字：中文。顯示成代碼或亂碼時可以整層關掉', 'LABELS IN CHINESE'),
    ('CALIB', 6, '校正方塊 100 x 100 mm', '100 X 100 MM SQUARE'),  # 不用乘號：R12 的檔要全部是 ASCII
    ('TITLE', 2, '表頭與圖層說明', 'NOTES'),
)
LAYER_NAMES = tuple(layer[0] for layer in LAYERS)

WARNING_ZH = '流程示範，示範鞋楦，不可直接打樣。'
UNITS_ZH = '單位 mm，比例 1:1。淨版，不含縫份；右腳，正面朝上。開檔後請先量左下角的 100 mm 校正方塊。'
WARNING_EN = 'PROCESS DEMO ONLY. DEMO LAST. NOT FOR SAMPLING.'
UNITS_EN = (
    'UNITS: MM. SCALE 1:1. NET PATTERN, NO ALLOWANCE. RIGHT FOOT, FACE SIDE UP. '
    'MEASURE THE 100 MM SQUARE FIRST.'
)

# 要攤平的零件（設計檔裡的代號），與車線離裁切線多遠。鞋頭防撞片是熱貼的，沒有車線。
# 距離是這份示範自己定的，只為了讓「車線參考」這一層有東西可以看；之後由設計檔決定。
PARTS: tuple[tuple[str, float | None], ...] = (
    ('part_bumper', None),
    ('part_eyestay', 2.0),
    ('part_counter', 2.0),
    ('part_quarterl', 2.2),
)
CENTER_LINES = ('front-center', 'back-center')


@dataclass(frozen=True)
class Pattern:
    """一片攤平好的紙版。座標是公釐，左下角在原點，捨入到千分之一公釐。"""

    number: str  # 這份檔裡的編號，例如 P01
    part_id: str
    block: str  # 圖塊名稱
    code: str  # 零件目錄的代號，例如 UP-006
    name_zh: str
    name_en: str
    outline: Floats  # 裁切線：封閉、逆時針、不重複第一個點
    stitch: tuple[Floats, ...]  # 車線參考：封閉的折線，可能沒有
    notches: tuple[Floats, ...]  # 對位記號：每個是兩個點
    label_at: tuple[float, float]  # 編號寫在片子裡面的哪裡
    measured: dict[str, float]  # 攤平的品質，與捨入之前的周長

    @property
    def size(self) -> tuple[float, float]:
        return float(self.outline[:, 0].max()), float(self.outline[:, 1].max())

    @property
    def text(self) -> str:
        return f'{self.number} {self.code} {self.name_en}'


def closed_length(ring: Floats) -> float:
    """封閉折線的周長。"""
    return polyline_length(np.vstack([ring, ring[:1]]))


def _rounded(points: Any) -> Floats:
    return np.asarray(
        np.round(np.asarray(points, dtype=float), WRITE_DECIMALS) + 0.0
    )  # 加 0.0 把 -0.0 變成 0.0


def _center_points(space: LastSpace, shoe: Shoe, boundary: list[dict[str, Any]]) -> list[Floats]:
    """零件的邊界跨過前、後中線的地方（在鞋楦上的位置）。

    邊界沿著中線走的那幾段不算：那是零件的邊，不是「中線從這裡穿過去」。
    """
    found = []
    for index, segment in enumerate(boundary):
        previous = shoe['edges'][boundary[index - 1]['edge']]
        edge = shoe['edges'][segment['edge']]
        if previous['on'] in CENTER_LINES or edge['on'] in CENTER_LINES:
            continue
        point = shoe['points'][edge['from'] if segment['dir'] > 0 else edge['to']]
        if point['on'] in CENTER_LINES:
            found.append(space.in_3d(point))
    return found


def flat_patterns(space: LastSpace, shoe: Shoe) -> list[Pattern]:
    """把要交出去的零件逐片攤平。每片單獨攤，互不影響。"""
    english = {row['code']: row['en'] for row in read_files().components['components']}
    patterns = []
    for index, (part_id, inset) in enumerate(PARTS, start=1):
        part = shoe['parts'][part_id]
        mesh = part_mesh(space, loop_regions(space, shoe, part['boundary']))
        ring = mesh.points[mesh.outline]
        far = int(np.argmax(np.linalg.norm(ring - ring[0], axis=1)))
        flat = flatten(mesh.points, mesh.triangles, (mesh.outline[0], mesh.outline[far]), 'arap')
        quality = report(mesh.points, mesh.triangles, flat).summary()

        # 轉到長邊朝 x，左下角移到原點。只有旋轉與平移（行列式是 +1）：不縮放，也不鏡射
        outline = flat[mesh.outline]
        centered = outline - outline.mean(axis=0)
        major = np.linalg.svd(centered, full_matrices=False)[2][0]
        if major[np.argmax(np.abs(major))] < 0:  # 主軸的正負號由函式庫決定，固定成朝正的方向
            major = -major
        turned = centered @ np.array([[major[0], major[1]], [-major[1], major[0]]]).T
        # 零件的網格是正面朝外的，攤平沒有翻面的三角形，所以攤出來是「從鞋的外面看」的樣子、外形逆時針。
        # 不是的話就是哪裡把片子翻了面：鏡射的紙版裁出來是另一隻腳的，直接停下來。
        if quality['flipped'] or shoelace(turned) <= 0:
            raise ValueError(f'{part_id}：攤平的結果翻了面，不能當成正面朝上的紙版')
        placed = turned - turned.min(axis=0)
        cut = _rounded(placed)
        shape = shapely.Polygon(cut)

        notches = []
        for center in _center_points(space, shoe, part['boundary']):
            at = int(np.argmin(np.linalg.norm(ring - center, axis=1)))
            if float(np.linalg.norm(ring[at] - center)) > 0.05:
                raise ValueError(
                    f'{part_id}：在外形上找不到中線的位置（最近的點差 {np.linalg.norm(ring[at] - center):.3f} mm）'
                )
            here = placed[at]
            along = placed[(at + 1) % len(placed)] - placed[at - 1]
            normal = np.array([-along[1], along[0]]) / np.linalg.norm(along)
            if not shape.contains(shapely.Point(here + normal * NOTCH_MM / 2)):
                normal = -normal
            notches.append(_rounded([here, here + normal * NOTCH_MM]))

        stitch: list[Floats] = []
        if inset is not None:
            inner = shape.buffer(-inset, join_style='mitre')
            pieces = inner.geoms if hasattr(inner, 'geoms') else [inner]
            stitch = [
                _rounded(np.array(piece.exterior.coords)[:-1]) for piece in pieces if not piece.is_empty
            ]

        inside = shape.buffer(-8.0) if not shape.buffer(-8.0).is_empty else shape
        anchor = inside.representative_point()
        name_en = english[part['code']].upper()
        patterns.append(
            Pattern(
                number=f'P{index:02d}',
                part_id=part_id,
                block=f'P{index:02d}_{part["code"]}_{name_en.replace(" ", "-")}',
                code=part['code'],
                name_zh=part['name'],
                name_en=name_en,
                outline=cut,
                stitch=tuple(stitch),
                notches=tuple(notches),
                label_at=(round(anchor.x, 1) + 0.0, round(anchor.y, 1) + 0.0),
                measured={
                    'perimeter_on_last_mm': closed_length(ring),
                    'perimeter_flat_mm': closed_length(outline),  # 捨入之前、轉正之前
                    'edge_strain_max': quality['edge_strain_max'],
                    'edge_strain_rms': quality['edge_strain_rms'],
                    'flipped': quality['flipped'],
                    'vertices': float(len(mesh.points)),
                },
            )
        )
    return patterns


# ── 排版：兩種 DXF 與 PDF 用同一份 ────────────────────────────────────────────


@dataclass(frozen=True)
class Note:
    """模型空間裡的一行字。"""

    layer: str
    text: str
    at: tuple[float, float]
    height: float


@dataclass(frozen=True)
class Layout:
    inserts: tuple[tuple[float, float], ...]  # 每一片插入的位置，順序和零件相同
    notes: tuple[Note, ...]
    extent: tuple[float, float, float, float]  # 全部內容的範圍


def block_notes(pattern: Pattern) -> tuple[Note, ...]:
    """圖塊裡的字（圖塊自己的座標）：片子裡面是編號，片子下面是編號、代號、英文名稱，再下面是中文名稱。"""
    return (
        Note('TEXT', pattern.number, pattern.label_at, TEXT_HEIGHT),
        Note('TEXT', pattern.text, (0.0, -8.0), TEXT_HEIGHT),
        Note('TEXT_ZH', pattern.name_zh, (0.0, -15.0), TEXT_HEIGHT),
    )


def text_width(text: str, height: float) -> float:
    """一行字大約多寬：英數算字高的 0.9 倍，中文算 1.1 倍。只用來排版與估範圍，寧可估寬一點。"""
    return sum(height * (0.9 if ord(character) < 128 else 1.1) for character in text)


def block_box(pattern: Pattern) -> tuple[float, float, float, float]:
    """一個圖塊佔的範圍（圖塊自己的座標），含下面的字。"""
    width, height = pattern.size
    reach = max(text_width(note.text, note.height) for note in block_notes(pattern)[1:])
    return (0.0, -16.0, max(width, reach), height)


def layout(patterns: list[Pattern]) -> Layout:
    """校正方塊在左下角（原點），零件往右排成一列，表頭與圖層說明在上面。"""
    inserts = []
    x = CALIBRATION_MM + GAP_MM
    for pattern in patterns:
        inserts.append((x, 0.0))
        x += float(np.ceil(block_box(pattern)[2])) + GAP_MM
    top = max(CALIBRATION_MM, *(pattern.size[1] for pattern in patterns))
    rows: list[tuple[str, str]] = [
        ('TITLE', WARNING_EN),
        ('TEXT_ZH', WARNING_ZH),
        ('TITLE', UNITS_EN),
        ('TEXT_ZH', UNITS_ZH),
    ]
    for name, _, zh, en in LAYERS:
        rows.append(('TITLE', f'LAYER {name} = {en}'))
        rows.append(('TEXT_ZH', f'{name}：{zh}'))
    notes = [Note('CALIB', '100 X 100 MM', (4.0, 4.0), TEXT_HEIGHT)]
    y = float(np.ceil(top)) + 12.0 + (len(rows) - 1) * 8.0
    for layer, text in rows:
        notes.append(Note(layer, text, (0.0, y), 5.0))
        y -= 8.0
    right = max(x - GAP_MM, *(note.at[0] + text_width(note.text, note.height) for note in notes))
    return Layout(tuple(inserts), tuple(notes), (0.0, -16.0, right, notes[1].at[1] + 5.0))


# ── 寫 ───────────────────────────────────────────────────────────────────────


def _closed(space: Any, points: Floats, layer: str, version: str) -> None:
    """一條封閉的折線。R12 沒有 LWPOLYLINE，要用舊式的 POLYLINE。"""
    rows = [(float(x), float(y)) for x, y in points]
    if version == 'R12':
        space.add_polyline2d(rows, close=True, dxfattribs={'layer': layer})
    else:
        space.add_lwpolyline(rows, close=True, dxfattribs={'layer': layer})


def escaped(text: str) -> str:
    """R12 的檔不能直接放中文：每個不是 ASCII 的字寫成 \\U+XXXX（十六進位、四碼、大寫）。

    這是 AutoCAD 訂的寫法，認得的軟體會顯示成中文，不認得的會把代碼照樣顯示出來。
    函式庫自己也會轉，但它轉出來是小寫的十六進位；大寫是文件上的寫法，比較保險，所以這裡先轉好。
    """
    return ''.join(character if ord(character) < 128 else f'\\U+{ord(character):04X}' for character in text)


def _text(space: Any, note: Note, version: str) -> None:
    """一行靠左、對齊基線的字：最單純的寫法，每個軟體都認得。中文在 R2010 用另一個字型樣式。"""
    attributes: dict[str, Any] = {'layer': note.layer, 'insert': note.at}
    if note.layer == 'TEXT_ZH' and version != 'R12':
        attributes['style'] = 'ZH'
    text = escaped(note.text) if version == 'R12' else note.text
    space.add_text(text, height=note.height, dxfattribs=attributes)


def write_dxf(patterns: list[Pattern], path: Path, *, version: str) -> None:
    """寫成 DXF：單位公釐，1:1，每片一個圖塊。換行用 CRLF。"""
    doc = ezdxf.new(version)
    if version != 'R12':  # R12 的檔頭沒有「單位」這個欄位，只能靠校正方塊與表頭的字
        doc.units = units.MM
        doc.header['$MEASUREMENT'] = 1  # 公制
        doc.styles.add('ZH', font=ZH_FONT)
    for name, color, _, _ in LAYERS:
        doc.layers.add(name, color=color)
    space = doc.modelspace()
    plan = layout(patterns)

    side = CALIBRATION_MM
    _closed(space, np.array([[0.0, 0.0], [side, 0.0], [side, side], [0.0, side]]), 'CALIB', version)
    for note in plan.notes:
        _text(space, note, version)
    for pattern, at in zip(patterns, plan.inserts, strict=True):
        block = doc.blocks.new(pattern.block)
        if version != 'R12':
            block.units = units.MM
        _closed(block, pattern.outline, 'CUT', version)
        for ring in pattern.stitch:
            _closed(block, ring, 'STITCH', version)
        for notch in pattern.notches:
            start, end = ((float(x), float(y)) for x, y in notch)
            block.add_line(start, end, dxfattribs={'layer': 'NOTCH'})
        for note in block_notes(pattern):
            _text(block, note, version)
        space.add_blockref(pattern.block, at)

    # 開檔時的畫面範圍用自己排版的數字，不請函式庫去量字的寬度（那要看電腦裝了什麼字型，每台不一樣）
    x0, y0, x1, y1 = plan.extent
    doc.header['$EXTMIN'] = (x0, y0, 0.0)
    doc.header['$EXTMAX'] = (x1, y1, 0.0)
    doc.set_modelspace_vport(height=(y1 - y0) * 1.1, center=((x0 + x1) / 2, (y0 + y1) / 2))
    if version != 'R12':
        # 函式庫在寫檔時會照「檔裡用到哪些種類的物件」登記類別，那份清單是一個集合，順序每次啟動 Python
        # 都可能不同。先照字母順序登記一次；登記過的不會再動，檔頭的順序就固定了（驗證一找到的第一個原因）。
        for kind in sorted(doc.entitydb.dxf_types_in_use()):
            doc.classes.add_class(kind)
    # 換行用 CRLF：版房的 CAD 幾乎都在 Windows 上，那裡的軟體自己寫出來的 DXF 就是 CRLF；
    # 有些舊程式遇到只有 LF 的檔會整份讀成一行。`errors='dxfreplace'` 是函式庫規定的：
    # 檔案的編碼放不下的字（R12 的中文）寫成 \U+XXXX。
    with path.open('wt', encoding=doc.output_encoding, errors='dxfreplace', newline='\r\n') as stream:
        doc.write(stream)


# ── 讀回來 ───────────────────────────────────────────────────────────────────


def _ring(entity: Any) -> tuple[Floats, bool]:
    if entity.dxftype() == 'LWPOLYLINE':
        return np.array([(x, y) for x, y in entity.get_points('xy')], dtype=float), bool(entity.closed)
    return np.array([(p[0], p[1]) for p in entity.points()], dtype=float), bool(entity.is_closed)


def _texts(entities: Any) -> list[dict[str, Any]]:
    # 舊版的檔案不能直接放中文，會寫成 \U+978B 這種代碼；`decoded` 是換回文字之後的樣子
    return [
        {
            'layer': e.dxf.layer,
            'raw': e.dxf.text,
            'decoded': decode_dxf_unicode(e.dxf.text),
            'at': (float(e.dxf.insert[0]), float(e.dxf.insert[1])),
            'height': float(e.dxf.height),
        }
        for e in entities
        if e.dxftype() == 'TEXT'
    ]


def read_dxf(path: Path) -> dict[str, Any]:
    """把 DXF 讀回來：單位、圖層、校正方塊、每個插入的圖塊裡有什麼。另外請函式庫檢查檔案的結構。"""
    doc = ezdxf.readfile(path)
    auditor = doc.audit()
    space = doc.modelspace()
    modern = doc.acad_release != 'R12'  # R12 的檔頭沒有「單位」與「公制或英制」這兩個欄位
    inserts = []
    for insert in space.query('INSERT'):
        block = doc.blocks.get(insert.dxf.name)
        rings: dict[str, list[tuple[Floats, bool]]] = {}
        for entity in block:
            if entity.dxftype() in ('LWPOLYLINE', 'POLYLINE'):
                rings.setdefault(entity.dxf.layer, []).append(_ring(entity))
        inserts.append(
            {
                'block': insert.dxf.name,
                'at': (float(insert.dxf.insert[0]), float(insert.dxf.insert[1])),
                'scale': (float(insert.dxf.xscale), float(insert.dxf.yscale)),
                'rotation': float(insert.dxf.rotation),
                'rings': rings,
                'lines': [
                    (
                        e.dxf.layer,
                        np.array([(e.dxf.start.x, e.dxf.start.y), (e.dxf.end.x, e.dxf.end.y)], dtype=float),
                    )
                    for e in block
                    if e.dxftype() == 'LINE'
                ],
                'texts': _texts(block),
                'layers': sorted({e.dxf.layer for e in block}),
            }
        )
    squares = [
        _ring(e) for e in space if e.dxftype() in ('LWPOLYLINE', 'POLYLINE') and e.dxf.layer == 'CALIB'
    ]
    data = path.read_bytes()
    return {
        'release': doc.acad_release,
        'units': doc.header.get('$INSUNITS') if modern else None,
        'metric': doc.header.get('$MEASUREMENT') == 1 if modern else None,
        'encoding': doc.encoding,
        'layers': sorted(layer.dxf.name for layer in doc.layers if layer.dxf.name not in ('0', 'Defpoints')),
        'block_names': sorted(block.name for block in doc.blocks if not block.name.startswith('*')),
        'audit_errors': len(auditor.errors),
        'inserts': inserts,
        'squares': squares,
        'texts': _texts(space),
        'loose_entities': sorted({e.dxftype() for e in space} - {'INSERT', 'TEXT', 'LWPOLYLINE', 'POLYLINE'}),
        'bytes': len(data),
        'line_ends': {'crlf': data.count(b'\r\n'), 'lf': data.count(b'\n'), 'cr': data.count(b'\r')},
        'ascii_only': all(byte < 128 for byte in data),
    }
