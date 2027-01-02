"""把零件攤平成紙版外形，寫成 DXF，再讀回來檢查。

只有這個檔用到 ezdxf。這裡和 Blender 無關：攤平是自己算的（``flatten.py``），DXF 由 ezdxf 寫。

寫出來的是**淨版的外形**：沒有縫份、沒有搭接量、沒有對位記號、沒有取跳。
它用來確認「檔案寫得出來、讀得回來、尺寸沒有跑掉」，不是可以拿去打樣的紙版。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import ezdxf
import numpy as np
from ezdxf import options, units
from ezdxf.enums import TextEntityAlignment
from ezdxf.lldxf.encoding import decode_dxf_unicode

from spikes.common.design import LastSpace, Shoe
from spikes.common.flatten import flatten
from spikes.common.mesh import Floats
from spikes.common.parts import PartMesh, loop_regions, part_mesh, shoelace

# ezdxf 預設會把存檔時間與一組隨機的識別碼寫進檔頭，同樣的內容每次存出來都不一樣。
# 改成固定值：同樣的輸入就得到逐位元組相同的檔，版本控制與比對才有意義。
options.write_fixed_meta_data_for_testing = True
# 寫 R12 時 ezdxf 會提醒「這個版本沒有單位欄位」。這是已知的限制（結果頁有寫），不用每次都印。
logging.getLogger('ezdxf').setLevel(logging.ERROR)

CALIBRATION_MM = 100.0  # 校正方塊的邊長。版師開檔後先量它，確認比例沒有跑掉
GAP_MM = 20.0  # 排版時片與片之間的距離
# 紙版的座標寫到小數第三位（千分之一公釐）。
# 攤平用到的數學函式庫會依處理器走不同的路徑，算出來的座標差在 1e-10 mm 上下；
# 不捨入的話，換一台機器檔案就有上千行不同，沒辦法比對。千分之一公釐遠小於裁切的精度。
WRITE_DECIMALS = 3
VERSIONS = ('R12', 'R2010')  # R12 是最舊、最多版房軟體認得的；R2010 有單位與完整的文字編碼

# 圖層：名稱只用大寫英數，顏色是 AutoCAD 的色號
LAYERS = {
    'CUT': 7,  # 裁切線：淨版的外形
    'LABEL': 3,  # 零件編號（英數）
    'LABEL_ZH': 4,  # 零件的中文名稱。單獨一層，版房軟體顯示不出中文時可以關掉
    'CALIBRATION': 1,  # 100 mm 校正方塊
    'NOTE': 2,  # 說明文字
}


@dataclass(frozen=True)
class Piece:
    """一片攤平好的零件。"""

    block: str  # 圖塊名稱：大寫英數、連字號、底線，31 個字以內（R12 的限制）
    code: str  # 零件編號，例如 UP-005
    name: str  # 中文名稱
    outline: Floats  # 封閉的外形，公釐；逆時針；不重複第一個點；左下角在原點


def _lay_flat(outline: Floats) -> Floats:
    """把外形轉到長邊朝 x、逆時針，再把左下角移到原點。只有旋轉與平移，不縮放。"""
    centered = outline - outline.mean(axis=0)
    _, _, axes = np.linalg.svd(centered, full_matrices=False)
    major = axes[0]
    turn = np.array([[major[0], major[1]], [-major[1], major[0]]])
    turned = centered @ turn.T
    if shoelace(turned) < 0:
        turned = turned[::-1]
    return np.asarray(np.round(turned - turned.min(axis=0), WRITE_DECIMALS))


def part_pieces(space: LastSpace, shoe: Shoe) -> tuple[list[Piece], dict[str, PartMesh]]:
    """設計檔的每個零件：取出 3D 網格，單獨攤平，得到紙版的外形。照零件編號排序。"""
    pieces: list[Piece] = []
    meshes: dict[str, PartMesh] = {}
    for part_id, part in sorted(shoe['parts'].items(), key=lambda item: (item[1]['code'], item[0])):
        mesh = part_mesh(space, loop_regions(space, shoe, part['boundary']))
        ring = mesh.points[mesh.outline]
        far = int(np.argmax(np.linalg.norm(ring - ring[0], axis=1)))
        flat = flatten(mesh.points, mesh.triangles, (mesh.outline[0], mesh.outline[far]), 'arap')
        block = f'{part["code"]}_{part_id.removeprefix("part_")}'.upper()
        pieces.append(Piece(block, part['code'], part['name'], _lay_flat(flat[mesh.outline])))
        meshes[part_id] = mesh
    return pieces, meshes


def _polyline(layout: Any, points: Floats, layer: str, version: str) -> None:
    """一條封閉的折線。R12 沒有 LWPOLYLINE，要用舊式的 POLYLINE。"""
    rows = [(float(x), float(y)) for x, y in points]
    attributes = {'layer': layer}
    if version == 'R12':
        layout.add_polyline2d(rows, close=True, dxfattribs=attributes)
    else:
        layout.add_lwpolyline(rows, close=True, dxfattribs=attributes)


def write_dxf(pieces: list[Piece], path: Path, *, version: str, note: str) -> None:
    """排成一列寫成 DXF：最左邊是校正方塊，每一片是一個獨立的圖塊。單位公釐，1:1。"""
    doc = ezdxf.new(version)
    if version != 'R12':  # R12 的檔頭沒有「單位」這個欄位
        doc.units = units.MM
        doc.header['$MEASUREMENT'] = 1  # 公制
    for name, color in LAYERS.items():
        doc.layers.add(name, color=color)
    space = doc.modelspace()

    side = CALIBRATION_MM
    _polyline(space, np.array([[0, 0], [side, 0], [side, side], [0, side]]), 'CALIBRATION', version)
    space.add_text('100 mm', height=4, dxfattribs={'layer': 'CALIBRATION'}).set_placement((2, side + 3))
    space.add_text(note, height=4, dxfattribs={'layer': 'NOTE'}).set_placement((0, -12))

    x = side + GAP_MM
    for piece in pieces:
        block = doc.blocks.new(piece.block)
        _polyline(block, piece.outline, 'CUT', version)
        middle = np.round(piece.outline.mean(axis=0), WRITE_DECIMALS)
        block.add_text(piece.code, height=4, dxfattribs={'layer': 'LABEL'}).set_placement(
            (float(middle[0]), float(middle[1])), align=TextEntityAlignment.MIDDLE_CENTER
        )
        block.add_text(piece.name, height=3, dxfattribs={'layer': 'LABEL_ZH'}).set_placement(
            (float(middle[0]), float(middle[1]) - 7), align=TextEntityAlignment.MIDDLE_CENTER
        )
        space.add_blockref(piece.block, (x, 0))
        x += float(np.ceil(piece.outline[:, 0].max())) + GAP_MM
    if version != 'R12':
        # 函式庫在寫檔時會照「檔裡用到哪些種類的物件」登記類別，那份清單是一個集合，
        # 順序每次啟動 Python 都可能不同。先照字母順序登記一次；登記過的不會再動，檔頭的順序就固定了。
        for kind in sorted(doc.entitydb.dxf_types_in_use()):
            doc.classes.add_class(kind)
    doc.saveas(path)


def _points(entity: Any) -> tuple[Floats, bool]:
    if entity.dxftype() == 'LWPOLYLINE':
        return np.array([(x, y) for x, y in entity.get_points('xy')], dtype=float), bool(entity.closed)
    return np.array([(p[0], p[1]) for p in entity.points()], dtype=float), bool(entity.is_closed)


def read_dxf(path: Path) -> dict[str, Any]:
    """把 DXF 讀回來：單位、圖層、每個圖塊的外形與文字、校正方塊。另外請 ezdxf 檢查檔案的結構。"""
    doc = ezdxf.readfile(path)
    auditor = doc.audit()
    space = doc.modelspace()
    blocks: dict[str, Any] = {}
    for insert in space.query('INSERT'):
        block = doc.blocks.get(insert.dxf.name)
        outline, closed = next(_points(e) for e in block if e.dxftype() in ('LWPOLYLINE', 'POLYLINE'))
        blocks[insert.dxf.name] = {
            'outline': outline,
            'closed': closed,
            'texts': {e.dxf.layer: e.dxf.text for e in block.query('TEXT')},
            # 舊版的檔案不能直接放中文，ezdxf 會寫成 \\U+978B 這種代碼；這裡換回文字
            'texts_decoded': {e.dxf.layer: decode_dxf_unicode(e.dxf.text) for e in block.query('TEXT')},
            'layers': sorted({e.dxf.layer for e in block}),
        }
    square, square_closed = next(
        _points(e)
        for e in space
        if e.dxftype() in ('LWPOLYLINE', 'POLYLINE') and e.dxf.layer == 'CALIBRATION'
    )
    modern = doc.acad_release != 'R12'  # R12 的檔頭沒有「單位」與「公制或英制」這兩個欄位
    return {
        'release': doc.acad_release,
        'units': doc.header.get('$INSUNITS') if modern else None,
        'metric': doc.header.get('$MEASUREMENT') == 1 if modern else None,
        'encoding': doc.encoding,
        'layers': sorted(layer.dxf.name for layer in doc.layers if layer.dxf.name in LAYERS),
        'audit_errors': len(auditor.errors),
        'blocks': blocks,
        'calibration': square,
        'calibration_closed': square_closed,
    }
