"""紙版寫成 DXF：1:1，單位公釐。

寫兩個版本：R12 是最舊、最多版房軟體認得的；R2010 有單位欄位與完整的文字編碼。

| 圖層 | 內容 |
|---|---|
| ``CUT`` | 裁斷線：淨版的外形與挖空，每一圈都是封閉的折線 |
| ``CENTER`` | 中線記號：前中線、後中線在這一片上的位置 |
| ``LABEL`` | 片名（英數） |
| ``LABEL_ZH`` | 零件的中文名稱。單獨一層，軟體顯示不出中文時可以關掉 |
| ``CALIBRATION`` | 100 公釐的校正方塊：開檔後先量它，確認比例沒有跑掉 |
| ``NOTE`` | 說明 |
| ``STITCH`` | 要車的：車線與套結的中心線 |
| ``HOLE`` | 要打穿的孔：沖孔、鞋眼、透氣孔，圓的大小就是孔的大小 |
| ``DECO`` | 做在表面的：壓紋線、熱熔膠條、花樣的格線，印刷的網點 |
| ``OVERLAY`` | 壓在上面的那一片的邊線，對位用 |

後面四個是設計線（``shoemaker.pack.marks``）。各自一層，是因為版房的軟體看圖層開關：
出刀模只開 ``CUT`` 與 ``HOLE``，畫車線記號時再開 ``STITCH``。

每一片是一個圖塊，圖塊的名稱就是片名；沿著 x 排成一列，不互相重疊。

**同樣的輸入寫出逐位元組相同的檔。** 函式庫預設會寫進存檔時間與隨機的識別碼，而且有一份清單的順序
每次啟動 Python 都可能不同；這裡都改成固定的，所以檔案的指紋有意義。
"""

import io
import logging
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from typing import Literal

import numpy as np
from ezdxf import units
from ezdxf._options import options
from ezdxf.enums import TextEntityAlignment
from ezdxf.filemanagement import new
from ezdxf.layouts.base import BaseLayout

from shoemaker.errors import CodedError
from shoemaker.mesh import Floats
from shoemaker.pack.patterns import DECIMALS, Piece

__all__ = ['CALIBRATION', 'LAYERS', 'VERSIONS', 'Version', 'write_dxf']

type Version = Literal['R12', 'R2010']

VERSIONS: tuple[Version, ...] = ('R12', 'R2010')

CALIBRATION = 100.0
"""校正方塊的邊長（公釐）。"""

SPACING = 20.0
"""排成一列時片與片之間的距離（公釐）。"""

LAYERS = {
    'CUT': 7,
    'CENTER': 5,
    'LABEL': 3,
    'LABEL_ZH': 4,
    'CALIBRATION': 1,
    'NOTE': 2,
    'STITCH': 6,
    'HOLE': 30,
    'DECO': 8,
    'OVERLAY': 94,
}
"""圖層的名稱與顏色（AutoCAD 的色號）。名稱只用大寫英數，舊軟體才讀得到。"""


def write_dxf(
    pieces: Sequence[Piece],
    version: Version,
    *,
    names: Mapping[str, str] | None = None,
    notes: Sequence[str] = (),
) -> bytes:
    """把幾片紙版寫成一個 DXF 檔的內容。

    ``names`` 是每一片的中文名稱（鍵是 ``Piece.source``）；``notes`` 是印在校正方塊下面的幾行說明。
    """
    repeated = {piece.name for piece in pieces if sum(other.name == piece.name for other in pieces) > 1}
    if repeated:
        raise CodedError('pack-name-repeated', '、'.join(sorted(repeated)), '兩片紙版的片名相同')
    with _reproducible():
        doc = new(version)
        if version != 'R12':  # R12 的檔頭沒有單位與公制這兩個欄位
            doc.units = units.MM
            doc.header['$MEASUREMENT'] = 1
        for layer, color in LAYERS.items():
            doc.layers.add(layer, color=color)
        sheet = doc.modelspace()
        side = CALIBRATION
        square = np.array([[0, 0], [side, 0], [side, side], [0, side]])
        _polyline(sheet, square, 'CALIBRATION', version)
        _text(sheet, '100 mm', (2, side + 3), 4, 'CALIBRATION')
        for row, note in enumerate(notes):
            _text(sheet, note, (0, -12 - 7 * row), 4, 'NOTE')
        x = side + SPACING
        for piece in pieces:
            block = doc.blocks.new(piece.name)
            for ring in (piece.outline, *piece.holes):
                _polyline(block, ring, 'CUT', version)
            for line in piece.center_lines:
                _polyline(block, line, 'CENTER', version, closed=False)
            for mark in piece.marks.lines:
                _polyline(block, mark.path, mark.layer, version, closed=mark.closed)
            for circle in piece.marks.circles:
                block.add_circle(circle.center, circle.radius, dxfattribs={'layer': circle.layer})
            low, high = piece.outline.min(axis=0), piece.outline.max(axis=0)
            # 片名放在外形的下面：放在中間的話，窄的、彎的片會壓到裁斷線
            _text(block, piece.name, (float(low[0]), float(low[1]) - 6), 4, 'LABEL')
            if names and piece.source in names:
                _text(block, names[piece.source], (float(low[0]), float(low[1]) - 12), 4, 'LABEL_ZH')
            sheet.add_blockref(piece.name, (x, 0))
            x += float(np.ceil(high[0])) + SPACING
        if version != 'R12':
            # 寫檔時會照「用到哪些種類的物件」登記類別，那份清單是集合，順序每次啟動都可能不同。
            # 先照字母順序登記一次，登記過的不會再動
            for kind in sorted(doc.entitydb.dxf_types_in_use()):
                doc.classes.add_class(kind)
        stream = io.StringIO(newline='\n')
        doc.write(stream)
        # R12 的編碼放不下中文，會換成 \\U+978B 這種代碼，支援的軟體會換回文字
        return stream.getvalue().encode(doc.output_encoding, errors='dxfreplace')


@contextmanager
def _reproducible() -> Iterator[None]:
    """寫檔的期間用固定的時間與識別碼，寫完還原：這是函式庫全域的設定，不留給別的程式。"""
    before = options.write_fixed_meta_data_for_testing
    log = logging.getLogger('ezdxf')
    level = log.level
    options.write_fixed_meta_data_for_testing = True
    log.setLevel(logging.ERROR)  # 每次寫 R12 都會提醒沒有單位欄位；這是已知的，寫在說明裡了
    try:
        yield
    finally:
        options.write_fixed_meta_data_for_testing = before
        log.setLevel(level)


def _polyline(layout: BaseLayout, points: Floats, layer: str, version: str, *, closed: bool = True) -> None:
    rows = [(round(float(x), DECIMALS), round(float(y), DECIMALS)) for x, y in points]
    if version == 'R12':  # R12 沒有 LWPOLYLINE
        layout.add_polyline2d(rows, close=closed, dxfattribs={'layer': layer})
    else:
        layout.add_lwpolyline(rows, close=closed, dxfattribs={'layer': layer})


def _text(layout: BaseLayout, text: str, at: tuple[float, float], height: float, layer: str) -> None:
    layout.add_text(text, height=height, dxfattribs={'layer': layer}).set_placement(
        at, align=TextEntityAlignment.LEFT
    )
