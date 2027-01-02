"""紙版寫成 1:1 的 PDF：一片一頁，照實際大小印出來就能用。

紙張挑放得下的最小一種（A4、A3 橫放），都放不下的用剛好的大小，給繪圖機印。每一頁的左邊與下面各有一條
100 公釐的尺：印表機的「縮放以符合頁面」常常預設是開的，橫的直的又可能縮得不一樣，所以兩條都要量。

**只印英數。** PDF 要印中文得把字型放進檔案裡，也就是把字型檔收進專案，那是授權的決定。片名、目錄編號、
數字用每一種 PDF 軟體都內建的字型就夠；中文名稱在零件表裡，用片名對得起來。

自己寫檔，不用函式庫：要的只有折線、虛線與幾行字，而且內容要逐位元組可以重現（沒有時間、沒有隨機的識別碼）。
也不壓縮，不同版本的壓縮函式庫壓出來的位元組可能不同。
"""

from collections.abc import Sequence

import numpy as np

from shoemaker.errors import CodedError
from shoemaker.mesh import Floats
from shoemaker.pack.patterns import DECIMALS, Piece

__all__ = ['PAPERS', 'RULER', 'paper_for', 'write_pdf']

PAPERS = ((297.0, 210.0), (420.0, 297.0))
"""挑得到的紙張（公釐，寬 × 高）：A4 與 A3 橫放。紙版的長邊已經擺成橫的。"""

RULER = 100.0
"""每一頁上兩條尺的長度（公釐）。"""

LEFT, BOTTOM = 26.0, 26.0
"""紙版的左下角離紙邊多遠（公釐）：左邊與下面要放尺。"""
RIGHT, TOP = 10.0, 30.0
"""右邊與上面留多少：多數印表機印不到最外面幾公釐；上面要放片名與說明。"""

POINTS_PER_MM = 72 / 25.4
FONT = 'Helvetica'


def paper_for(width: float, height: float) -> tuple[float, float]:
    """放得下這麼大一片的紙張（公釐）。"""
    need = (width + LEFT + RIGHT, max(height, RULER) + BOTTOM + TOP)
    for paper in PAPERS:
        if need[0] <= paper[0] and need[1] <= paper[1]:
            return paper
    return float(np.ceil(need[0])), float(np.ceil(need[1]))


def write_pdf(pieces: Sequence[Piece], *, title: str, notes: Sequence[str] = ()) -> bytes:
    """把幾片紙版寫成一個 PDF 檔的內容。``title`` 印在每一頁上面，``notes`` 是它下面的幾行說明。"""
    if not pieces:
        raise CodedError('pack-empty', 'patterns', '沒有任何一片紙版')
    pages = [_page(piece, title, notes, f'{index + 1} / {len(pieces)}') for index, piece in enumerate(pieces)]
    # 物件的編號：1 目錄、2 頁面清單、3 字型，之後每一頁兩個（頁面、內容）
    kids = ' '.join(f'{4 + 2 * index} 0 R' for index in range(len(pages)))
    objects = [
        b'<< /Type /Catalog /Pages 2 0 R /ViewerPreferences << /PrintScaling /None >> >>',
        f'<< /Type /Pages /Count {len(pages)} /Kids [{kids}] >>'.encode('ascii'),
        f'<< /Type /Font /Subtype /Type1 /BaseFont /{FONT} /Encoding /WinAnsiEncoding >>'.encode('ascii'),
    ]
    for index, ((width, height), content) in enumerate(pages):
        box = f'[0 0 {width * POINTS_PER_MM:.4f} {height * POINTS_PER_MM:.4f}]'
        objects.append(
            f'<< /Type /Page /Parent 2 0 R /MediaBox {box} /Resources << /Font << /F1 3 0 R >> >> '
            f'/Contents {5 + 2 * index} 0 R >>'.encode('ascii')
        )
        objects.append(f'<< /Length {len(content)} >>\nstream\n'.encode('ascii') + content + b'\nendstream')
    return _file(objects)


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


def _page(piece: Piece, title: str, notes: Sequence[str], count: str) -> tuple[tuple[float, float], bytes]:
    width, height = (float(value) for value in piece.outline.max(axis=0))
    paper = paper_for(width, height)
    top = paper[1]
    lines = [f'{POINTS_PER_MM:.10f} 0 0 {POINTS_PER_MM:.10f} 0 0 cm', '1 j 1 J']
    lines += [_text(piece.name, LEFT, top - 12, 5), _text(f'{title}   {count}', LEFT, top - 17, 3)]
    lines += [_text(note, LEFT, top - 21 - 3.5 * row, 2.6) for row, note in enumerate(notes)]
    lines += _rulers()
    lines.append(f'q 1 0 0 1 {LEFT:g} {BOTTOM:g} cm')
    lines.append('0.25 w')
    lines += [_path(ring, closed=True) for ring in (piece.outline, *piece.holes)]
    if piece.center_lines:
        lines.append('0.18 w [4 1.5 0.5 1.5] 0 d')  # 長短相間是中線的慣例畫法
        lines += [_path(line, closed=False) for line in piece.center_lines]
    lines.append('Q')
    return paper, '\n'.join(lines).encode('ascii')


def _rulers() -> list[str]:
    """兩條 100 公釐的尺，每 10 公釐一格。"""
    found = ['0.2 w']
    for across in (True, False):
        for step in range(11):
            at, size = RULER * step / 10, 4.0 if step in (0, 5, 10) else 2.0
            ends = [[at, 0], [at, size]]
            found.append(_path(_on_ruler(ends, across), closed=False))
        found.append(_path(_on_ruler([[0, 0], [RULER, 0]], across), closed=False))
    found.append(_text('100 mm - MEASURE BOTH RULERS BEFORE USE', LEFT + RULER + 4, 10, 2.6))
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


def _text(text: str, x: float, y: float, size: float) -> str:
    """一行字。只收英數：內建的字型沒有中文，寫進去會變成一排問號，不如直接擋下。"""
    if not text.isascii() or not text.isprintable():
        raise CodedError('pdf-text-not-ascii', 'patterns', f'PDF 上只能印英數，收到「{text}」')
    escaped = text.replace('\\', r'\\').replace('(', r'\(').replace(')', r'\)')
    return f'BT /F1 {size:g} Tf {x:g} {y:g} Td ({escaped}) Tj ET'
