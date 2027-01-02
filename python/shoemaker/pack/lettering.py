"""PDF 上的字：從專案裡的中文字型取出這一份用到的字，寫成 PDF 的字型物件。

字型是 ``data/fonts/noto-sans-tc/``（開放授權，決策紀錄 0034），有兩萬多個字、5.4 MB。一份紙版只用得到一百多個字，
所以只把那些字的外形放進 PDF。**字型檔在建立 ``Lettering`` 時才讀**，匯入這個模組不會讀：之後核心在瀏覽器裡跑，
要寫 PDF 時才需要下載它。

字在頁面上寫的是它在字型裡的編號（CID），不是文字本身，所以另外附一張「編號對文字」的表（``ToUnicode``），
從 PDF 複製或搜尋才會得到原來的字。

字型沒有的字印成 ``MISSING``，並且記在 ``missing`` 的結果裡讓呼叫端說出來：名稱是使用者打的，
不能因為一個表情符號就做不出紙版，也不能少印一個字卻不講。
"""

import hashlib
import unicodedata
from collections.abc import Mapping

from fontTools.subset import Options, Subsetter
from fontTools.ttLib import TTFont

from shoemaker.paths import fonts_dir

__all__ = ['MISSING', 'Lettering']

MISSING = '〓'
"""字型沒有的字印成這個。這是排版業的老習慣：缺字的地方先放一個「〓」。"""

OUTLINES = 'CFF '
"""字型裡放外形的那張表。"""

KEPT = frozenset({OUTLINES, 'cmap', 'head', 'hhea', 'hmtx', 'maxp', 'OS/2', 'name', 'post'})
"""取出子集時要讀的表。其餘的（直排、字距、異體字的替換）用不到，先拿掉，不然會花時間整理它們。"""


class Lettering:
    """一份 PDF 用的字。先用 ``shown`` 把每一行字登記進來，最後用 ``objects`` 取出字型物件。"""

    def __init__(self) -> None:
        path = fonts_dir() / 'noto-sans-tc' / 'NotoSansTC-Regular.otf'
        self._font = TTFont(path, lazy=True)
        self._glyphs: Mapping[int, str] = self._font.getBestCmap()
        self._advances = self._font['hmtx'].metrics
        self._em: int = self._font['head'].unitsPerEm
        self._used: dict[int, set[str]] = {}

    def missing(self, text: str) -> str:
        """這段字裡字型沒有的字，照出現的順序，不重複。"""
        return ''.join(dict.fromkeys(char for char in text if ord(char) not in self._glyphs))

    def width(self, text: str) -> float:
        """字的大小是 1 的時候，這一行有多長。"""
        return sum(float(self._advances[self._glyph(char)][0]) for char in text) / self._em

    def shown(self, text: str) -> str:
        """這一行字在頁面內容裡的寫法（十六進位的編號），並且記下用到了哪些字。"""
        codes = []
        for char in text:
            cid = _cid(self._glyph(char))
            self._used.setdefault(cid, set()).add(char if ord(char) in self._glyphs else MISSING)
            codes.append(f'{cid:04X}')
        return f'<{"".join(codes)}>'

    def objects(self, first: int) -> list[bytes]:
        """字型的五個 PDF 物件，編號從 ``first`` 開始；頁面引用的是第一個。"""
        cids = sorted(self._used)
        # 慣例：只放部分字的字型，名稱前面要有六個大寫字母。用內容算出來，同樣的字就得到同樣的名稱
        digest = hashlib.sha256(repr(cids).encode('ascii')).digest()
        name = ''.join(chr(ord('A') + byte % 26) for byte in digest[:6]) + '+' + self._name()
        head, metrics = self._font['head'], self._font['OS/2']
        box = [round(edge * 1000 / self._em) for edge in (head.xMin, head.yMin, head.xMax, head.yMax)]
        heights = [
            round(value * 1000 / self._em)
            for value in (metrics.sTypoAscender, metrics.sTypoDescender, metrics.sCapHeight)
        ]
        widths = ' '.join(f'{cid} [{round(self.width(min(self._used[cid])) * 1000)}]' for cid in cids)
        outlines = self._outlines(name)
        return [
            f'<< /Type /Font /Subtype /Type0 /BaseFont /{name} /Encoding /Identity-H '
            f'/DescendantFonts [{first + 1} 0 R] /ToUnicode {first + 4} 0 R >>'.encode('ascii'),
            f'<< /Type /Font /Subtype /CIDFontType0 /BaseFont /{name} '
            f'/CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> '
            f'/FontDescriptor {first + 2} 0 R /DW 1000 /W [{widths}] >>'.encode('ascii'),
            f'<< /Type /FontDescriptor /FontName /{name} /Flags 4 /FontBBox [{" ".join(map(str, box))}] '
            f'/ItalicAngle 0 /Ascent {heights[0]} /Descent {heights[1]} /CapHeight {heights[2]} /StemV 80 '
            f'/FontFile3 {first + 3} 0 R >>'.encode('ascii'),
            _stream(outlines, '/Subtype /CIDFontType0C '),
            _stream(self._to_unicode(cids)),
        ]

    def _glyph(self, char: str) -> str:
        return self._glyphs.get(ord(char)) or self._glyphs[ord(MISSING)]

    def _name(self) -> str:
        found: str = self._font[OUTLINES].cff.fontNames[0]
        return found

    def _outlines(self, name: str) -> bytes:
        """只留用到的字，取出放外形的那張表。這一步會改動記憶體裡的字型，所以放在最後做。"""
        for table in set(self._font.keys()) - KEPT - {'GlyphOrder'}:
            del self._font[table]
        # 不要給螢幕用的微調；共用的筆畫展開來寫，字少的時候比較小
        options = Options(hinting=False, desubroutinize=True, notdef_outline=True)
        subsetter = Subsetter(options)
        subsetter.populate(unicodes=sorted(ord(char) for chars in self._used.values() for char in chars))
        subsetter.subset(self._font)
        table = self._font[OUTLINES]
        table.cff.fontNames = [name]
        data: bytes = table.compile(self._font)
        return data

    def _to_unicode(self, cids: list[int]) -> bytes:
        rows = [
            f'<{cid:04X}> <{_plainest(self._used[cid]).encode("utf-16-be").hex().upper()}>' for cid in cids
        ]
        # 格式規定一段最多一百列
        blocks = [rows[start : start + 100] for start in range(0, len(rows), 100)]
        lines = [
            '/CIDInit /ProcSet findresource begin',
            '12 dict begin',
            'begincmap',
            '/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def',
            '/CMapName /Adobe-Identity-UCS def',
            '/CMapType 2 def',
            '1 begincodespacerange',
            '<0000> <FFFF>',
            'endcodespacerange',
        ]
        for block in blocks:
            lines += [f'{len(block)} beginbfchar', *block, 'endbfchar']
        lines += ['endcmap', 'CMapName currentdict /CMap defineresource pop', 'end', 'end']
        return '\n'.join(lines).encode('ascii')


def _cid(glyph: str) -> int:
    """這個字型裡每個字的名稱是「cid」加五位數的編號。

    編號不是它排在第幾個：這個檔本身就是從更大的字型取出來的，中間有跳號。用錯的話會印成別的字。
    """
    return int(glyph.removeprefix('cid'))


def _plainest(chars: set[str]) -> str:
    """幾個字共用同一個外形時（例如部首「⼈」與一般的「人」），文字對照表寫一般的那一個。"""
    return min(chars, key=lambda char: (unicodedata.normalize('NFKC', char) != char, char))


def _stream(data: bytes, extra: str = '') -> bytes:
    return f'<< {extra}/Length {len(data)} >>\nstream\n'.encode('ascii') + data + b'\nendstream'
