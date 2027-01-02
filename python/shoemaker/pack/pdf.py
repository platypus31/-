"""紙版寫成 1:1 的 PDF：一片一頁，照實際大小印出來就能用。

紙張挑放得下的最小一種（A4、A3 橫放），都放不下的用剛好的大小，給繪圖機印。每一頁的左邊與下面各有一條
100 公釐的尺：印表機的「縮放以符合頁面」常常預設是開的，橫的直的又可能縮得不一樣，所以兩條都要量。

**每一頁印中文名稱與片名**：中文名稱給人看，片名（英數）用來對照零件表、DXF 與 3D。用到的字嵌在檔案裡
（``lettering``，決策紀錄 0034），所以在沒有裝中文字型的電腦與印表機上也印得出來。字型沒有的字印成「〓」，
並且在結果裡列出來。

**設計線和 DXF 的四個圖層是同一批**（``shoemaker.pack.marks``），PDF 沒有圖層，用畫法分：

| 畫法 | 是什麼 |
|---|---|
| 黑色短虛線 | 要車的：車線、套結 |
| 黑色圓圈 | 要打穿的孔，圓的大小就是孔的大小 |
| 灰色細線與灰點 | 做在表面的：壓紋線、熱熔膠條、花樣的格線，印刷的網點 |
| 灰色長虛線 | 壓在上面的那一片的邊線，對位用 |

有設計線的那一頁，尺的旁邊印一行圖例。

自己寫檔，不用函式庫：要的只有折線、圓、虛線與幾行字，而且內容要逐位元組可以重現（沒有時間、沒有隨機的識別碼）。
也不壓縮，不同版本的壓縮函式庫壓出來的位元組可能不同。
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np

from shoemaker.errors import CodedError
from shoemaker.mesh import Floats
from shoemaker.pack.lettering import Lettering
from shoemaker.pack.marks import DECO, HOLE, OVERLAY, STITCH
from shoemaker.pack.patterns import DECIMALS, Marks, Piece

__all__ = ['LEGEND', 'PAPERS', 'RULER', 'STYLES', 'Pdf', 'paper_for', 'write_pdf']

PAPERS = ((297.0, 210.0), (420.0, 297.0))
"""挑得到的紙張（公釐，寬 × 高）：A4 與 A3 橫放。紙版的長邊已經擺成橫的。"""

RULER = 100.0
"""每一頁上兩條尺的長度（公釐）。"""

LEFT, BOTTOM = 26.0, 26.0
"""紙版的左下角離紙邊多遠（公釐）：左邊與下面要放尺。"""
RIGHT, TOP = 10.0, 30.0
"""右邊與上面留多少：多數印表機印不到最外面幾公釐；上面要放片名與說明。"""

POINTS_PER_MM = 72 / 25.4

SMALLEST = 2.5
"""名稱太長時字可以縮到多小（公釐）。再小就看不清楚，改成截斷，最後放「…」。"""

FIRST_PAGE = 8
"""第一頁是幾號物件：前面是 1 目錄、2 頁面清單、3 到 7 字型。"""

STYLES = {
    OVERLAY: '0.5 G 0.5 g 0.18 w [3 1.2] 0 d',
    DECO: '0.6 G 0.6 g 0.1 w [] 0 d',
    STITCH: '0 G 0 g 0.18 w [1.2 0.8] 0 d',
    HOLE: '0 G 0 g 0.18 w [] 0 d',
}
"""每一種設計線的畫法（顏色、線寬、虛線），照畫的先後：孔最後畫，才不會被別的線蓋住。"""

LEGEND = '短虛線：車線　圓圈：要打的孔　灰線與灰點：壓紋、膠條、印刷　灰色長虛線：上面那一片的邊（對位）'
"""有設計線的那一頁印在尺旁邊的圖例。"""

ROUND = 0.5522847498
"""用四段曲線畫一個圓時，控制點離端點多遠（半徑的倍數）。"""


@dataclass(frozen=True, slots=True)
class Pdf:
    """寫好的 PDF。"""

    data: bytes
    missing: dict[str, str]
    """字型沒有、印成「〓」的字：哪一片（``Piece.source``，共用的說明是空字串）對哪些字。"""


def paper_for(width: float, height: float) -> tuple[float, float]:
    """放得下這麼大一片的紙張（公釐）。"""
    need = (width + LEFT + RIGHT, max(height, RULER) + BOTTOM + TOP)
    for paper in PAPERS:
        if need[0] <= paper[0] and need[1] <= paper[1]:
            return paper
    return float(np.ceil(need[0])), float(np.ceil(need[1]))


def write_pdf(
    pieces: Sequence[Piece],
    *,
    title: str,
    names: Mapping[str, str] | None = None,
    notes: Sequence[str] = (),
) -> Pdf:
    """把幾片紙版寫成一個 PDF 檔的內容。

    ``title`` 印在每一頁上面，``notes`` 是它下面的幾行說明；``names`` 是每一片的中文名稱（鍵是 ``Piece.source``）。
    """
    if not pieces:
        raise CodedError('pack-empty', 'patterns', '沒有任何一片紙版')
    letters = Lettering()
    texts = {'': ''.join((title, *notes))}
    texts |= {piece.source: names[piece.source] for piece in pieces if names and piece.source in names}
    missing = {source: lost for source, text in texts.items() if (lost := letters.missing(text))}
    pages = [
        _page(letters, piece, texts.get(piece.source, ''), title, notes, f'{index + 1} / {len(pieces)}')
        for index, piece in enumerate(pieces)
    ]
    # 每一頁兩個物件：頁面、內容
    kids = ' '.join(f'{FIRST_PAGE + 2 * index} 0 R' for index in range(len(pages)))
    objects = [
        b'<< /Type /Catalog /Pages 2 0 R /ViewerPreferences << /PrintScaling /None >> >>',
        f'<< /Type /Pages /Count {len(pages)} /Kids [{kids}] >>'.encode('ascii'),
        *letters.objects(3),
    ]
    for index, ((width, height), content) in enumerate(pages):
        box = f'[0 0 {width * POINTS_PER_MM:.4f} {height * POINTS_PER_MM:.4f}]'
        objects.append(
            f'<< /Type /Page /Parent 2 0 R /MediaBox {box} /Resources << /Font << /F1 3 0 R >> >> '
            f'/Contents {FIRST_PAGE + 1 + 2 * index} 0 R >>'.encode('ascii')
        )
        objects.append(f'<< /Length {len(content)} >>\nstream\n'.encode('ascii') + content + b'\nendstream')
    return Pdf(_file(objects), missing)


def _file(objects: Sequence[bytes]) -> bytes:
    """把物件依序寫出來，最後附上每個物件在第幾個位元組的表。"""
    data = bytearray(b'%PDF-1.6\n%\xe2\xe3\xcf\xd3\n')  # 第二行是慣例：讓傳檔的程式知道這是二進位檔
    offsets = []
    for number, content in enumerate(objects, start=1):
        offsets.append(len(data))
        data += f'{number} 0 obj\n'.encode('ascii') + content + b'\nendobj\n'
    table = len(data)
    rows = ''.join(f'{offset:010d} 00000 n \n' for offset in offsets)
    data += f'xref\n0 {len(objects) + 1}\n0000000000 65535 f \n{rows}'.encode('ascii')
    data += f'trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{table}\n%%EOF\n'.encode(
        'ascii'
    )
    return bytes(data)


def _page(
    letters: Lettering, piece: Piece, name: str, title: str, notes: Sequence[str], count: str
) -> tuple[tuple[float, float], bytes]:
    width, height = (float(value) for value in piece.outline.max(axis=0))
    paper = paper_for(width, height)
    top, room = paper[1], paper[0] - LEFT - RIGHT
    lines = [f'{POINTS_PER_MM:.10f} 0 0 {POINTS_PER_MM:.10f} 0 0 cm', '1 j 1 J']
    # 片名要拿來對照，一定完整印出來；中文名稱是使用者打的，可能很長，用剩下的寬度
    across = LEFT
    if name:
        code_width = letters.width(piece.name) * 5
        shown, size = _fitted(letters, name, room - code_width - 5, 5)
        lines.append(_text(letters, shown, LEFT, top - 12, size))
        across += letters.width(shown) * size + 5
    lines.append(_text(letters, piece.name, across, top - 12, 5))
    for row, (text, size) in enumerate([(f'{title}   {count}', 3.0), *((note, 2.6) for note in notes)]):
        shown, size = _fitted(letters, text, room, size)
        lines.append(_text(letters, shown, LEFT, top - (17 if row == 0 else 17.5 + 3.5 * row), size))
    lines += _rulers(letters)
    if piece.marks:
        lines.append(_text(letters, LEGEND, LEFT + RULER + 4, 6, 2.6))
    lines.append(f'q 1 0 0 1 {LEFT:g} {BOTTOM:g} cm')
    lines.append('0.25 w')
    lines += [_path(ring, closed=True) for ring in (piece.outline, *piece.holes)]
    if piece.center_lines:
        lines.append('0.18 w [4 1.5 0.5 1.5] 0 d')  # 長短相間是中線的慣例畫法
        lines += [_path(line, closed=False) for line in piece.center_lines]
    lines += _marks(piece.marks)
    lines.append('Q')
    return paper, '\n'.join(lines).encode('ascii')


def _marks(marks: Marks) -> list[str]:
    """設計線，一種一種畫。網點是實心的，其他的圓只畫線。"""
    found = []
    for layer, style in STYLES.items():
        drawn = [_path(line.path, closed=line.closed) for line in marks.lines if line.layer == layer]
        drawn += [
            _circle(circle.center, circle.radius, filled=layer == DECO)
            for circle in marks.circles
            if circle.layer == layer
        ]
        if drawn:
            found += [style, *drawn]
    return found


def _circle(center: tuple[float, float], radius: float, *, filled: bool) -> str:
    x, y = center
    r, k = radius, radius * ROUND
    curves = (
        (x + r, y + k, x + k, y + r, x, y + r),
        (x - k, y + r, x - r, y + k, x - r, y),
        (x - r, y - k, x - k, y - r, x, y - r),
        (x + k, y - r, x + r, y - k, x + r, y),
    )
    drawn = ' '.join(' '.join(_number(value) for value in curve) + ' c' for curve in curves)
    return f'{_number(x + r)} {_number(y)} m {drawn} {"f" if filled else "s"}'


def _rulers(letters: Lettering) -> list[str]:
    """兩條 100 公釐的尺，每 10 公釐一格。"""
    found = ['0.2 w']
    for across in (True, False):
        for step in range(11):
            at, size = RULER * step / 10, 4.0 if step in (0, 5, 10) else 2.0
            ends = [[at, 0], [at, size]]
            found.append(_path(_on_ruler(ends, across), closed=False))
        found.append(_path(_on_ruler([[0, 0], [RULER, 0]], across), closed=False))
    found.append(
        _text(
            letters,
            '兩條尺都要量，都是 100 公釐才能用　100 mm - MEASURE BOTH RULERS',
            LEFT + RULER + 4,
            10,
            2.6,
        )
    )
    return found


def _on_ruler(points: list[list[float]], across: bool) -> Floats:
    along = np.array(points, dtype=np.float64)
    return along + np.array([LEFT, 10]) if across else along[:, ::-1] + np.array([10, BOTTOM])


def _path(points: Floats, *, closed: bool) -> str:
    rows = [f'{_number(x)} {_number(y)}' for x, y in points.tolist()]
    return f'{rows[0]} m ' + ' '.join(f'{row} l' for row in rows[1:]) + (' s' if closed else ' S')


def _number(value: float) -> str:
    text = f'{value:.{DECIMALS}f}'.rstrip('0').rstrip('.')
    return '0' if text in ('-0', '') else text


def _fitted(letters: Lettering, text: str, room: float, size: float) -> tuple[str, float]:
    """放得進 ``room`` 公釐的寫法：先縮小字，縮到 ``SMALLEST`` 還放不下就截斷。"""
    wide = letters.width(text)
    if wide * size <= room:
        return text, size
    if wide * SMALLEST <= room:
        return text, float(np.floor(room / wide * 100) / 100)
    while text and letters.width(text + '…') * SMALLEST > room:
        text = text[:-1]
    return text + '…', SMALLEST


def _text(letters: Lettering, text: str, x: float, y: float, size: float) -> str:
    return f'BT /F1 {size:g} Tf {x:.3f} {y:g} Td {letters.shown(text)} Tj ET'
