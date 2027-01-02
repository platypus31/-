"""要印出來交給人的紙本：1:1 的頁面、校正尺、分頁與對位記號、可以勾選的表單。

技術驗證四（給設計顧問）與驗證五（給版師）的材料包共用這個檔。做法：

- 每一頁是一張和紙一樣大的圖，座標就是公釐、原點在左下角。PDF 的頁面和圖一樣大，所以印「實際大小」就是 1:1。
- 每一頁左下角有橫、直各一把 100 mm 的校正尺。印表機縮放或進紙方向不準，量尺就知道。
- 一頁放不下的圖切成左右幾頁，相鄰兩頁重疊一小段，接合線上有對位記號。
- 同樣的輸入要得到逐位元組相同的 PDF：不寫建立時間，字型內嵌成文字。
- 字型沒有的字不能用：繪圖的函式庫遇到缺字會偷偷換成別的字型，印出來是方框。這裡每一段字都先查過，缺字就丟例外。

另外有一個很小的 PDF 讀取器，只認得這裡寫出來的檔：讀回每一頁的大小與每一條兩個點的直線，
用來確認寫進檔裡的校正尺真的是 100 mm。
"""

from __future__ import annotations

import math
import re
import warnings
import zlib
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import matplotlib
import numpy as np
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.collections import LineCollection
from matplotlib.figure import Figure
from matplotlib.font_manager import FontProperties, get_font
from matplotlib.ft2font import LoadFlags
from matplotlib.lines import Line2D
from matplotlib.patches import Circle, Polygon
from matplotlib.path import Path as MplPath
from matplotlib.transforms import Affine2D

from spikes.common.mesh import Floats

FONT = Path('/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc')  # 文泉驛正黑；換字型的話 PDF 就不會逐位元組相同
POINTS_PER_MM = 72 / 25.4
PAPERS = {'A4': (297.0, 210.0), 'A3': (420.0, 297.0)}  # 橫放的寬、高（公釐）
MARGIN = 10.0  # 一般印表機四邊印不到的範圍，留 10 mm 不放東西
LEFT_STRIP = 17.0  # 左邊留給直的校正尺
FOOT = 19.0  # 下面留給橫的校正尺與提醒
HEAD = 9.0  # 上面留給標題
RULER_MM = 100.0
OVERLAP = 15.0  # 分頁時相鄰兩頁重疊的寬度
INK = '#1d1f23'
GREY = '#6b6f76'
PALE = '#b9bcc2'

Box = tuple[float, float, float, float]  # x0、y0、x1、y1

REMINDER = '列印時選「實際大小」（100%），不要縮放。印好先量左下角兩把尺：橫的、直的都應該是 100 mm。'


def require_font() -> None:
    if not FONT.is_file():
        raise FileNotFoundError(
            f'找不到字型 {FONT}。這些 PDF 用文泉驛正黑排版，請先安裝（Debian／Ubuntu 是 fonts-wqy-zenhei）。'
        )


def missing_glyphs(text: str) -> str:
    """這段字裡，字型沒有的字。"""
    font = get_font(str(FONT))
    return ''.join(sorted({c for c in text if not c.isspace() and font.get_char_index(ord(c)) == 0}))


def checked(text: str) -> str:
    missing = missing_glyphs(text)
    if missing:
        raise ValueError(f'字型沒有這些字：{missing}（出現在「{text}」）。請換一個寫法，不然印出來是方框。')
    return text


def text_width(text: str, size: float) -> float:
    """一行字排出來有多寬（公釐）。`size` 是字的大小（點）。"""
    font = get_font(str(FONT))
    font.set_size(size, 72)
    font.set_text(text, 0.0, flags=LoadFlags.NO_HINTING)
    width, _ = font.get_width_height()
    return float(width) / 64 / POINTS_PER_MM


_NOT_AT_START = set('，。、；：！？）」』》〉％')
_NOT_AT_END = set('（「『《〈')


def _tokens(text: str) -> list[str]:
    """可以斷行的最小單位：一個中文字，或一串連在一起的英數。"""
    return re.findall(r'[A-Za-z0-9_.:/\\+\-×%]+|\s+|.', text)


def wrap(text: str, size: float, width: float) -> list[str]:
    """把一段字折成幾行，每行不超過 `width` 公釐。標點不放在行首，開頭的括號不放在行尾。"""
    lines: list[str] = []
    line = ''
    tokens = _tokens(text)
    for index, token in enumerate(tokens):
        candidate = line + token
        following = tokens[index + 1] if index + 1 < len(tokens) else ''
        keep = token in _NOT_AT_START or (line and line[-1] in _NOT_AT_END)
        if line and not keep and text_width(candidate.rstrip(), size) > width:
            lines.append(line.rstrip())
            line = token.lstrip()
            continue
        # 這個字放得下，但下一個是不能放行首的標點：兩個一起算，放不下就一起換行
        if (
            line
            and following in _NOT_AT_START
            and token not in _NOT_AT_START
            and text_width(candidate + following, size) > width
        ):
            lines.append(line.rstrip())
            line = token.lstrip()
            continue
        line = candidate
    if line.strip():
        lines.append(line.rstrip())
    return lines


class Canvas:
    """頁面上的一塊畫布：圖上的座標（公釐）平移、縮放後落在頁面上，超出窗口的部分裁掉。

    線寬與字的大小是印在紙上的大小，不跟著縮放。
    """

    def __init__(
        self,
        page: Page,
        *,
        origin: tuple[float, float] = (0.0, 0.0),
        scale: float = 1.0,
        window: Box | None = None,
    ) -> None:
        self.page = page
        self.scale = scale
        self.origin = origin
        self.window = window  # 頁面上的範圍
        self.transform = Affine2D().scale(scale).translate(*origin) + page.ax.transData
        self._clip: MplPath | None = None
        if window is not None:
            x0, y0, x1, y1 = window
            self._clip = MplPath([(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)], closed=True)

    def _add(self, artist: Any, *, attach: bool = True) -> None:
        """把一個圖形放上頁面並裁到窗口裡。

        順序不能反：放上頁面的那一步會把裁切範圍重設成整頁，所以要放上去之後才設。
        """
        if attach:
            self.page.ax.add_artist(artist)
        if self._clip is not None:
            artist.set_clip_path(self._clip, self.page.ax.transData)
            artist.set_clip_on(True)
        else:
            artist.set_clip_on(False)

    @staticmethod
    def _dashes(dash: Sequence[float] | None, width: float) -> Any:
        """虛線的一段一段有多長（公釐）。繪圖的函式庫會把它乘上線寬，這裡先除回來。"""
        if dash is None:
            return 'solid'
        points = width * POINTS_PER_MM
        return (0, tuple(length * POINTS_PER_MM / points for length in dash))

    def line(
        self,
        points: Any,
        *,
        width: float = 0.25,
        color: str = INK,
        dash: Sequence[float] | None = None,
        closed: bool = False,
        z: float = 3,
    ) -> None:
        rows = np.asarray(points, dtype=float)
        if closed:
            rows = np.vstack([rows, rows[:1]])
        artist = Line2D(
            rows[:, 0],
            rows[:, 1],
            color=color,
            linewidth=width * POINTS_PER_MM,
            linestyle=self._dashes(dash, width),
            solid_capstyle='butt',
            dash_capstyle='butt',
            solid_joinstyle='round',
            transform=self.transform,
            zorder=z,
        )
        self._add(artist)

    def segments(
        self,
        pieces: Sequence[Any],
        *,
        width: float = 0.12,
        color: str = PALE,
        dash: Sequence[float] | None = None,
        z: float = 1,
    ) -> None:
        """很多條線一次畫（格線、刻度）。"""
        if len(pieces) == 0:
            return
        artist = LineCollection(
            [np.asarray(piece, dtype=float) for piece in pieces],
            colors=color,
            linewidths=width * POINTS_PER_MM,
            linestyles=self._dashes(dash, width),
            capstyle='butt',
            transform=self.transform,
            zorder=z,
        )
        self._add(artist)

    def fill(self, points: Any, *, color: str, alpha: float = 1.0, z: float = 0.5) -> None:
        artist = Polygon(
            np.asarray(points, dtype=float),
            closed=True,
            facecolor=color,
            edgecolor='none',
            alpha=alpha,
            transform=self.transform,
            zorder=z,
        )
        self._add(artist)

    def dot(
        self,
        x: float,
        y: float,
        *,
        radius: float = 0.8,
        color: str = INK,
        filled: bool = False,
        width: float = 0.25,
        z: float = 4,
    ) -> None:
        """一個小圓。半徑是印在紙上的公釐。"""
        artist = Circle(
            (x, y),
            radius / self.scale,
            facecolor=color if filled else 'white',
            edgecolor=color,
            linewidth=width * POINTS_PER_MM,
            transform=self.transform,
            zorder=z,
        )
        self._add(artist)

    def text(
        self,
        x: float,
        y: float,
        text: str,
        *,
        size: float = 8.0,
        color: str = INK,
        ha: str = 'left',
        va: str = 'baseline',
        rotation: float = 0.0,
        backing: bool = False,
        z: float = 6,
    ) -> None:
        """一行字。`backing` 在字的後面墊一塊白底，蓋掉從字底下穿過去的格線。"""
        artist = self.page.ax.text(
            x,
            y,
            checked(text),
            fontproperties=FontProperties(fname=str(FONT), size=size),
            color=color,
            ha=ha,
            va=va,
            rotation=rotation,
            rotation_mode='anchor',
            transform=self.transform,
            zorder=z,
            bbox={'facecolor': 'white', 'edgecolor': 'none', 'pad': 0.6} if backing else None,
        )
        self._add(artist, attach=False)
        if backing:
            self._add(artist.get_bbox_patch(), attach=False)

    def label(
        self,
        at: Any,
        away: Any,
        text: str,
        *,
        distance: float = 3.0,
        size: float = 7.0,
        color: str = INK,
        backing: bool = False,
    ) -> None:
        """把字放在一個點的旁邊：往 `away` 的方向移 `distance`（印在紙上的公釐），對齊方式照方向挑。"""
        direction = np.asarray(away, dtype=float)
        direction = direction / max(float(np.linalg.norm(direction)), 1e-12)
        x, y = np.asarray(at, dtype=float) + direction * distance / self.scale
        ha = 'left' if direction[0] > 0.35 else 'right' if direction[0] < -0.35 else 'center'
        va = 'bottom' if direction[1] > 0.35 else 'top' if direction[1] < -0.35 else 'center'
        self.text(float(x), float(y), text, size=size, color=color, ha=ha, va=va, backing=backing)

    def visible(self) -> Box | None:
        """窗口在圖上的範圍；沒有窗口（不裁切）回傳 None。"""
        if self.window is None:
            return None
        x0, y0, x1, y1 = self.window
        dx, dy = self.origin
        return (
            (x0 - dx) / self.scale,
            (y0 - dy) / self.scale,
            (x1 - dx) / self.scale,
            (y1 - dy) / self.scale,
        )


@dataclass(frozen=True)
class Tile:
    """分頁之後的一頁：這一頁印圖上的哪一段、放在頁面的哪裡。"""

    index: int
    count: int
    window: Box  # 圖上的範圍
    origin: tuple[float, float]  # 圖的原點落在頁面上的位置
    seams: tuple[float, ...]  # 這一頁上的接合線（圖上的 x）

    def on_page(self) -> Box:
        x0, y0, x1, y1 = self.window
        return (x0 + self.origin[0], y0 + self.origin[1], x1 + self.origin[0], y1 + self.origin[1])


def tiles(extent: Box, area: Box, overlap: float = OVERLAP) -> list[Tile]:
    """把一張 1:1 的圖切成左右幾頁，每頁印同樣寬的一段，相鄰兩段重疊 `overlap`。

    只切左右：這裡的圖都是橫的長條，高度一頁放得下。放不下就是版面要重排，直接報錯。
    """
    x0, y0, x1, y1 = extent
    width, height = x1 - x0, y1 - y0
    room_x, room_y = area[2] - area[0], area[3] - area[1]
    if height > room_y:
        raise ValueError(f'這張圖高 {height:.0f} mm，一頁只放得下 {room_y:.0f} mm')
    count = 1 if width <= room_x else math.ceil((width - overlap) / (room_x - overlap))
    span = (width + (count - 1) * overlap) / count
    result = []
    for index in range(count):
        left = x0 + index * (span - overlap)
        window = (left, y0, left + span, y1)
        origin = (area[0] + (room_x - span) / 2 - left, area[1] + (room_y - height) / 2 - y0)
        seams = tuple(
            x0 + other * (span - overlap) + overlap / 2 for other in (index, index + 1) if 0 < other < count
        )
        result.append(Tile(index, count, window, origin, seams))
    return result


class Page:
    """一頁。座標是公釐，原點在左下角。"""

    def __init__(self, paper: str, *, portrait: bool = False) -> None:
        width, height = PAPERS[paper]
        if portrait:
            width, height = height, width
        self.paper = paper
        self.width = width
        self.height = height
        self.figure = Figure(figsize=(width / 25.4, height / 25.4))
        self.ax = self.figure.add_axes((0.0, 0.0, 1.0, 1.0))
        self.ax.set_xlim(0.0, width)
        self.ax.set_ylim(0.0, height)
        self.ax.axis('off')
        self.canvas = Canvas(self)
        self.rulers: list[tuple[float, float, float, float]] = []  # 這一頁畫了哪幾把校正尺（公釐）
        self.marks: list[tuple[float, float]] = []  # 對位記號在頁面上的位置

    @property
    def area(self) -> Box:
        """可以放圖的範圍：扣掉四邊、標題、校正尺。"""
        return (MARGIN + LEFT_STRIP, MARGIN + FOOT, self.width - MARGIN, self.height - MARGIN - HEAD)

    def place(self, tile: Tile) -> Canvas:
        """照分頁的結果放一塊 1:1 的畫布。"""
        return Canvas(self, origin=tile.origin, window=tile.on_page())

    def header(self, title: str, right: str = '') -> None:
        y = self.height - MARGIN - 4.6
        self.canvas.text(MARGIN, y, title, size=11)
        if right:
            self.canvas.text(self.width - MARGIN, y, right, size=8, color=GREY, ha='right')
        self.canvas.line(
            [(MARGIN, self.height - MARGIN - 7.2), (self.width - MARGIN, self.height - MARGIN - 7.2)],
            width=0.2,
            color=GREY,
        )

    def calibration(self, notes: Sequence[str] = ()) -> None:
        """左下角橫、直各一把 100 mm 的校正尺，旁邊是「印實際大小」的提醒與這一頁的說明。"""
        x, y = MARGIN + 8.0, MARGIN + 8.0
        for vertical in (False, True):
            end = (x, y + RULER_MM) if vertical else (x + RULER_MM, y)
            self.canvas.line([(x, y), end], width=0.25)
            self.rulers.append((x, y, *end))
            ticks = []
            for step in range(0, 101, 5):
                length = 3.4 if step % 50 == 0 else 2.2 if step % 10 == 0 else 1.2
                ticks.append(
                    [(x, y + step), (x + length, y + step)]
                    if vertical
                    else [(x + step, y), (x + step, y + length)]
                )
            self.canvas.segments(ticks, width=0.2, color=INK, z=3)
            # 數字寫在尺的外側（刻度朝裡面），兩把尺在角落的 0 才不會疊在一起
            for step, text in ((0, '0'), (50, '50'), (100, '100 mm')):
                if vertical:
                    self.canvas.text(x - 1.2, y + step, text, size=6, rotation=90, ha='center', va='bottom')
                else:
                    self.canvas.text(x + step, y - 1.2, text, size=6, ha='center', va='top')
        left = x + RULER_MM + 10.0
        room = self.width - MARGIN - left
        lines: list[str] = []
        for note in (REMINDER, *notes):
            lines += wrap(note, 7.5, room)
        if len(lines) > 4:
            raise ValueError(f'頁尾的說明太長，排了 {len(lines)} 行（最多 4 行）')
        for row, line in enumerate(lines):
            self.canvas.text(left, MARGIN + 14.4 - row * 3.9, line, size=7.5, color=INK if row == 0 else GREY)

    def seam(self, canvas: Canvas, tile: Tile) -> None:
        """接合線與對位記號：相鄰兩頁把這條線與上下兩個記號疊在一起。"""
        _, y0, _, y1 = tile.window
        for x in tile.seams:
            canvas.line([(x, y0), (x, y1)], width=0.15, color=GREY, dash=(4.0, 1.5, 0.6, 1.5), z=7)
            canvas.text(
                x + 1.2, (y0 + y1) / 2, '接合線', size=6, color=GREY, rotation=90, ha='center', va='top'
            )
            for y in (y0 + 5.0, y1 - 5.0):
                canvas.dot(x, y, radius=2.4, color=INK, width=0.2, z=7)
                canvas.segments(
                    [[(x - 4.0, y), (x + 4.0, y)], [(x, y - 4.0), (x, y + 4.0)]], width=0.2, color=INK, z=8
                )
                self.marks.append((x + tile.origin[0], y + tile.origin[1]))


@contextmanager
def settings() -> Iterator[None]:
    """畫圖與存檔都要在這裡面做：字型內嵌成文字、線不簡化、缺字當成錯誤。"""
    require_font()
    options = {
        'pdf.fonttype': 42,  # 內嵌成 TrueType，PDF 裡的字是可以選取的文字
        'pdf.compression': 6,
        'path.simplify': False,  # 1:1 的圖，一個點都不要省
        'lines.scale_dashes': True,
    }
    with matplotlib.rc_context(options), warnings.catch_warnings():
        # 第二道防線：萬一有字沒經過 checked()，繪圖的函式庫發出缺字的警告時就停下來
        warnings.filterwarnings('error', message='.*[Gg]lyph.*missing.*')
        yield


def save_pdf(path: Path, pages: Sequence[Page], *, title: str) -> None:
    """存成 PDF。不寫建立時間，同樣的內容每次存出來逐位元組相同。"""
    metadata = {
        'Title': title,
        'Creator': 'shoemaker spikes',
        'Producer': 'matplotlib',
        'CreationDate': None,
        'ModDate': None,
    }
    with PdfPages(path, metadata=metadata) as pdf:
        for page in pages:
            pdf.savefig(page.figure)


# ── 讀回來檢查 ────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class PageFacts:
    width: float  # 公釐
    height: float
    lines: Floats  # 每一條兩個點的直線：x0、y0、x1、y1（公釐）


_PAGE = re.compile(
    rb'/Type /Page\b[^>]*?/MediaBox \[ 0 0 ([\d.]+) ([\d.]+) \][^>]*?/Contents (\d+) 0 R', re.DOTALL
)
_TWO_POINTS = re.compile(rb'(-?[\d.]+) (-?[\d.]+) m\n(-?[\d.]+) (-?[\d.]+) l\n\nS')


def read_pdf(path: Path) -> list[PageFacts]:
    """讀回這裡寫出來的 PDF：每一頁的大小，以及每一條兩個點的直線。

    不是通用的 PDF 讀取器，只認得 `save_pdf` 寫出來的樣子。PDF 的長度單位是 1/72 英吋，這裡換成公釐。
    """
    data = path.read_bytes()
    facts = []
    for match in _PAGE.finditer(data):
        width, height, contents = float(match[1]), float(match[2]), int(match[3])
        start = data.index(b'stream\n', data.index(b'\n%d 0 obj' % contents)) + len(b'stream\n')
        drawing = zlib.decompress(data[start : data.index(b'\nendstream', start)])
        lines = np.array([[float(v) for v in found] for found in _TWO_POINTS.findall(drawing)], dtype=float)
        facts.append(
            PageFacts(width / POINTS_PER_MM, height / POINTS_PER_MM, lines.reshape(-1, 4) / POINTS_PER_MM)
        )
    return facts


def ruler_lengths(page: Page, facts: PageFacts) -> list[float | None]:
    """這一頁的每把校正尺，在寫出來的 PDF 裡實際有多長（公釐）；找不到那條線回傳 None。"""
    found: list[float | None] = []
    for ruler in page.rulers:
        expected = np.array(ruler)
        near = np.abs(facts.lines - expected).max(axis=1) < 1e-3 if len(facts.lines) else np.array([])
        if near.any():
            x0, y0, x1, y1 = facts.lines[int(np.flatnonzero(near)[0])]
            found.append(float(np.hypot(x1 - x0, y1 - y0)))
        else:
            found.append(None)
    return found


# ── 表單 ──────────────────────────────────────────────────────────────────────


class Flow:
    """從上往下排字的游標：標題、段落、條列、勾選欄、填寫用的橫線。"""

    def __init__(self, page: Page, left: float, top: float, width: float, *, size: float = 9.0) -> None:
        self.page = page
        self.canvas = page.canvas
        self.left = left
        self.width = width
        self.y = top
        self.size = size

    def _step(self, size: float) -> float:
        return size / POINTS_PER_MM * 1.42

    def space(self, amount: float) -> None:
        self.y -= amount

    def title(self, text: str, size: float = 14.0) -> None:
        self.y -= size / POINTS_PER_MM
        self.canvas.text(self.left, self.y, text, size=size)
        self.y -= 2.0
        self.canvas.line([(self.left, self.y), (self.left + self.width, self.y)], width=0.4)
        self.y -= 1.6

    def heading(self, text: str, size: float = 10.5) -> None:
        self.y -= 3.4 + size / POINTS_PER_MM
        self.canvas.text(self.left, self.y, text, size=size)
        self.y -= 1.3
        self.canvas.line([(self.left, self.y), (self.left + self.width, self.y)], width=0.15, color=GREY)
        self.y -= 1.2

    def text(self, text: str, *, size: float | None = None, indent: float = 0.0, color: str = INK) -> None:
        size = size or self.size
        for line in wrap(text, size, self.width - indent):
            self.y -= self._step(size)
            self.canvas.text(self.left + indent, self.y, line, size=size, color=color)

    def item(self, marker: str, text: str, *, size: float | None = None, indent: float = 5.0) -> None:
        """條列的一項：記號在左邊，字折行後對齊在記號右邊。"""
        size = size or self.size
        for row, line in enumerate(wrap(text, size, self.width - indent)):
            self.y -= self._step(size)
            if row == 0:
                self.canvas.text(self.left, self.y, marker, size=size)
            self.canvas.text(self.left + indent, self.y, line, size=size)

    def box(self, x: float, y: float, size: float) -> float:
        """一個可以打勾的方框，回傳它的寬度（公釐）。"""
        side = size / POINTS_PER_MM * 0.95
        self.canvas.line(
            [(x, y - 0.3), (x + side, y - 0.3), (x + side, y - 0.3 + side), (x, y - 0.3 + side)],
            width=0.25,
            closed=True,
        )
        return side

    def choices(
        self,
        options: Sequence[str],
        *,
        indent: float = 5.0,
        size: float | None = None,
        lead: str = '',
        remark: str | None = None,
    ) -> None:
        """一排勾選的方框。排不下就換行；`lead` 是寫在最前面的字，`remark` 是接在最後面、讓人寫字的橫線的標題。"""
        size = size or self.size
        self.y -= self._step(size) + 0.6
        x = self.left + indent
        right = self.left + self.width
        if lead:
            self.canvas.text(x, self.y, lead, size=size)
            x += text_width(lead, size) + 2.0
        for option in options:
            needed = size / POINTS_PER_MM * 0.95 + 1.2 + text_width(option, size) + 4.0
            if x + needed > right and x > self.left + indent:
                self.y -= self._step(size) + 0.6
                x = self.left + indent
            side = self.box(x, self.y, size)
            self.canvas.text(x + side + 1.2, self.y, option, size=size)
            x += needed
        if remark is not None:
            label = text_width(remark, size)
            if x + label + 25.0 > right:
                self.y -= self._step(size) + 1.4
                x = self.left + indent
            self.canvas.text(x, self.y, remark, size=size)
            self.canvas.line([(x + label + 1.0, self.y - 0.6), (right, self.y - 0.6)], width=0.15, color=GREY)

    def blank(
        self, label: str = '', *, indent: float = 5.0, rows: int = 1, size: float | None = None
    ) -> None:
        """讓人寫字的橫線。第一條接在 `label` 後面，其餘的是整行。"""
        size = size or self.size
        right = self.left + self.width
        for row in range(rows):
            self.y -= self._step(size) + (1.4 if row or not label else 0.6)
            x = self.left + indent
            if row == 0 and label:
                self.canvas.text(x, self.y, label, size=size)
                x += text_width(label, size) + 1.0
            self.canvas.line([(x, self.y - 0.6), (right, self.y - 0.6)], width=0.15, color=GREY)

    def fields(
        self, parts: Sequence[tuple[str, float, str]], *, indent: float = 5.0, size: float | None = None
    ) -> None:
        """一行裡有幾格要填。每一格是（前面的字、橫線的長度、後面的字）；長度 0 就是只有字。"""
        size = size or self.size
        self.y -= self._step(size) + 0.6
        x = self.left + indent
        for before, blank, after in parts:
            self.canvas.text(x, self.y, before, size=size)
            x += text_width(before, size) + (1.0 if before else 0.0)
            if blank:
                self.canvas.line([(x, self.y - 0.6), (x + blank, self.y - 0.6)], width=0.15, color=GREY)
                x += blank + 1.0
            if after:
                self.canvas.text(x, self.y, after, size=size)
                x += text_width(after, size)
            x += 4.0
        if x - 4.0 > self.left + self.width + 0.1:
            raise ValueError(f'這一行排不下：超出 {x - 4.0 - self.left - self.width:.1f} mm')

    def finish(self, bottom: float) -> float:
        """排完了。內容超出頁面下緣就丟例外：這些表單說好是一頁。回傳離下緣還有多少公釐。"""
        if self.y < bottom:
            raise ValueError(f'內容超出一頁：多了 {bottom - self.y:.1f} mm')
        return self.y - bottom
