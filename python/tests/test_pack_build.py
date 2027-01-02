"""從設計檔到成品包：PDF、3D、零件表、清單，以及 ``shoemaker pack`` 指令。

體積與座標之後會隨著做法改進而變，所以這裡不寫死算出來的數字：比的是「檔案裡寫的和零件真正的一樣」、
「兩種輸出互相對得起來」，或有手算答案的形狀。
"""

import csv
import hashlib
import io
import itertools
import json
import math
import os
import re
import subprocess
import sys
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import shapely
from fontTools.cffLib import CFFFontSet
from fontTools.pens.recordingPen import RecordingPen
from fontTools.ttLib import TTFont

from shoemaker.assemble.explode import SOLE_STEP, STEP
from shoemaker.assemble.inner import inner_sheet
from shoemaker.assemble.sheet import cut_sheet, thicken
from shoemaker.catalog import CatalogFiles
from shoemaker.cli import main
from shoemaker.errors import CodedError
from shoemaker.last import content_hash
from shoemaker.last.charts import LastCharts
from shoemaker.last.charts import load as load_last
from shoemaker.mesh import Floats, signed_volume, triangle_areas
from shoemaker.pack.bom import (
    DETAIL_SAID_ANOTHER_WAY,
    DETAIL_UNSAID,
    DETAIL_WORDS,
    Row,
    detail_rows,
    weigh,
    write_csv,
)
from shoemaker.pack.build import FACE_UP, PDF_NOTES, SIDES, STAMPS, build_pack, names_by_side
from shoemaker.pack.exploded import PAPER as FIGURE_PAPER
from shoemaker.pack.exploded import SIDES as FIGURE_SIDES
from shoemaker.pack.exploded import write_exploded
from shoemaker.pack.glb import EXPLODE, Body, write_glb
from shoemaker.pack.lettering import MISSING, Lettering
from shoemaker.pack.patterns import Piece, lay_out, pieces
from shoemaker.pack.pdf import PAPERS, RULER, SMALLEST, paper_for, write_pdf
from shoemaker.paths import catalog_dir, fonts_dir, lasts_dir, repo_root
from shoemaker.shoe import read_shoe
from shoemaker.shoe.regions import part_regions
from shoemaker.shoe.space import LastSpace

RUNNER = repo_root() / 'data' / 'examples' / 'runner.shoe.json'
FONT = fonts_dir() / 'noto-sans-tc' / 'NotoSansTC-Regular.otf'
EMPTY: dict[str, Any] = {'points': {}, 'edges': {}, 'parts': {}, 'inner': {}}
MM = 72 / 25.4


@pytest.fixture(scope='module')
def window(paper_last: LastCharts) -> Piece:
    """50×16、中間挖掉 10×10 的一片。"""
    shape = shapely.box(30, 12, 80, 28).difference(shapely.box(55, 15, 65, 25))
    assert isinstance(shape, shapely.Polygon)
    sheet = cut_sheet(LastSpace(paper_last, EMPTY), {'lateral': shape}, 'x')
    return lay_out(sheet, name='WINDOW', source='parts.x', code=None)


# ── PDF ───────────────────────────────────────────────────────────────────────


def _pdf_objects(data: bytes) -> dict[int, bytes]:
    """照檔案最後那張位置表讀回每個物件。位置寫錯、長度寫錯都會在這裡失敗。"""
    table = int(re.findall(rb'startxref\n(\d+)', data)[-1])
    assert data[table:].startswith(b'xref')
    offsets = [int(offset) for offset in re.findall(rb'(\d{10}) 00000 n ', data[table:])]
    found = {}
    for number, (start, end) in enumerate(itertools.pairwise([*offsets, table]), start=1):
        head, tail = f'{number} 0 obj\n'.encode(), b'\nendobj\n'
        assert data[start:end].startswith(head)
        assert data[start:end].endswith(tail)
        found[number] = data[start + len(head) : end - len(tail)]
    return found


def _stream(content: bytes) -> bytes:
    head, _, rest = content.partition(b' >>\nstream\n')
    length = int(head.rsplit(b'/Length ', 1)[1])
    assert rest[length:] == b'\nendstream'
    return rest[:length]


def _unicode_table(objects: dict[int, bytes]) -> dict[str, str]:
    """PDF 裡「字的編號對文字」的那張表：看檔的軟體複製、搜尋文字時用的就是它。"""
    (content,) = (each for each in objects.values() if b'begincmap' in each)
    rows = []
    for count, block in re.findall(
        r'(\d+) beginbfchar\n(.*?)endbfchar', _stream(content).decode('ascii'), re.DOTALL
    ):
        found = re.findall(r'<([0-9A-F]{4})> <([0-9A-F]+)>\n', block)
        assert int(count) == len(found) <= 100
        rows += found
    return {code: bytes.fromhex(text).decode('utf-16-be') for code, text in rows}


@dataclass(frozen=True)
class _Page:
    paper: tuple[float, float]
    paths: list[Floats]
    """每條折線在紙上的位置（公釐）。"""
    lines: list[tuple[str, float, float, float]]
    """每一行字：文字、左下角的 x 與 y、字的大小（公釐）。"""

    @property
    def texts(self) -> list[str]:
        return [line[0] for line in self.lines]


def _pdf_pages(data: bytes) -> list[_Page]:
    """讀回每一頁：紙的大小、折線、文字。

    照檔案裡的座標變換自己算一次，所以比例寫錯、少換算單位都看得出來。
    """
    objects = _pdf_objects(data)
    letters = _unicode_table(objects)
    pages = []
    for page in (each for each in objects.values() if b'/Type /Page /' in each):
        box = re.search(rb'/MediaBox \[0 0 ([\d.]+) ([\d.]+)\]', page)
        contents = re.search(rb'/Contents (\d+) 0 R', page)
        assert box
        assert contents
        scale, shift, saved = 1.0, np.zeros(2), []
        paths, lines = [], []
        for line in _stream(objects[int(contents[1])]).decode('ascii').splitlines():
            if line.startswith('q '):
                saved.append((scale, shift))
                line = line[2:]
            if line == 'Q':
                scale, shift = saved.pop()
            elif line.endswith(' cm'):
                a, _, _, _, x, y = (float(word) for word in line.split()[:6])
                shift, scale = shift + scale * np.array([x, y]), scale * a
            elif text := re.fullmatch(r'BT /F1 (\S+) Tf (\S+) (\S+) Td <([0-9A-F]+)> Tj ET', line):
                size, x, y = (float(word) for word in text.groups()[:3])
                shown = ''.join(letters[text[4][k : k + 4]] for k in range(0, len(text[4]), 4))
                lines.append((shown, x * scale / MM, y * scale / MM, size * scale / MM))
            elif ' m ' in line:
                numbers = [float(word) for word in line.split() if re.fullmatch(r'-?[\d.]+', word)]
                paths.append((np.array(numbers).reshape(-1, 2) * scale + shift) / MM)
        pages.append(_Page((float(box[1]) / MM, float(box[2]) / MM), paths, lines))
    return pages


def test_pdf_is_true_to_size(window: Piece) -> None:
    (page,) = _pdf_pages(write_pdf([window], title='x', names={'parts.x': '鞋頭片'}).data)
    paper, paths = page.paper, page.paths
    assert paper == pytest.approx(PAPERS[0], abs=1e-3)
    sizes = [tuple(float(value) for value in np.ptp(path, axis=0)) for path in paths]
    assert (RULER, 0) in [(round(w, 4), round(h, 4)) for w, h in sizes]
    assert (0, RULER) in [(round(w, 4), round(h, 4)) for w, h in sizes]
    outline, hole = paths[-2:]
    assert np.ptp(outline, axis=0) == pytest.approx([50, 16], abs=3e-3)
    assert shapely.Polygon(hole).area == pytest.approx(100, abs=0.1)
    assert np.abs(outline - outline.min(axis=0) - window.outline).max() < 1e-4


def test_pdf_paper_grows_with_the_piece(window: Piece) -> None:
    """放不下 A4 的換 A3，再放不下的用剛好的大小；不管哪一種，紙版都整片在紙上。"""
    found = []
    for factor in (1, 7, 12):
        big = replace(window, outline=window.outline * factor, holes=())
        (page,) = _pdf_pages(write_pdf([big], title='x').data)
        found.append(tuple(round(side) for side in page.paper))
        for path in page.paths:
            assert path.min() > 0
            assert (path.max(axis=0) < page.paper).all()
    assert found[:2] == [(297, 210), (420, 297)]
    assert found[2][0] > 600
    assert paper_for(10, 10) == PAPERS[0]


def test_pdf_has_one_page_per_piece_and_names_it(window: Piece) -> None:
    other = replace(window, name='OTHER(1)')
    names = {'parts.x': '鞋頭片', 'parts.y': '後跟片（外側）'}
    pages = _pdf_pages(
        write_pdf(
            [window, replace(other, source='parts.y')], title='shoe_x r3', names=names, notes=['淨版']
        ).data
    )
    assert len(pages) == 2
    assert pages[0].texts[:2] == ['鞋頭片', 'WINDOW']
    assert pages[1].texts[:2] == ['後跟片（外側）', 'OTHER(1)']
    for index, page in enumerate(pages):
        assert f'shoe_x r3   {index + 1} / 2' in page.texts
        assert '淨版' in page.texts


def test_pdf_embeds_the_right_shape_for_every_character(window: Piece) -> None:
    """嵌進去的外形要和原本字型裡的同一個字一樣，而且只有用到的字。

    編號對錯字時，文字複製出來可以是對的、印出來卻是別的字，所以外形要另外比。
    """
    name = '鞋頭片、後跟 A-1'
    objects = _pdf_objects(write_pdf([window], title='x', names={'parts.x': name}).data)
    letters = _unicode_table(objects)
    (outlines,) = (_stream(each) for each in objects.values() if b'/CIDFontType0C' in each)
    embedded = CFFFontSet()
    embedded.decompile(io.BytesIO(outlines), None)
    (font_name,) = embedded.fontNames
    assert sum(f'/BaseFont /{font_name} '.encode() in each for each in objects.values()) == 2
    shapes = embedded[0].CharStrings
    assert set(shapes.keys()) == {'.notdef'} | {f'cid{int(code, 16):05d}' for code in letters}
    assert set(name) <= set(letters.values())
    original = TTFont(FONT)
    glyphs, cmap = original.getGlyphSet(), original.getBestCmap()
    (widths,) = (each for each in objects.values() if b'/DescendantFonts' not in each and b'/W [' in each)
    for code, char in letters.items():
        found, expected = RecordingPen(), RecordingPen()
        shapes[f'cid{int(code, 16):05d}'].draw(found)
        glyphs[cmap[ord(char)]].draw(expected)
        assert found.value == expected.value, char
        assert f'{int(code, 16)} [{glyphs[cmap[ord(char)]].width}]'.encode() in widths


def test_pdf_without_pieces_is_refused() -> None:
    with pytest.raises(CodedError) as error:
        write_pdf([], title='x')
    assert error.value.code == 'pack-empty'


def test_pdf_marks_characters_the_font_does_not_have(window: Piece) -> None:
    """名稱是使用者打的：不能做不出來，也不能少印一個字卻不說。"""
    other = replace(window, source='parts.y')
    names = {'parts.x': '鞋頭👟片\n', 'parts.y': '後跟片'}
    made = write_pdf([window, other], title='x', names=names)
    assert made.missing == {'parts.x': '👟\n'}
    assert _pdf_pages(made.data)[0].texts[0] == f'鞋頭{MISSING}片{MISSING}'
    assert write_pdf([window], title='鞋👟', notes=['鞋']).missing == {'': '👟'}


def test_same_shape_reads_back_as_the_ordinary_character(window: Piece) -> None:
    """部首的「⼈」和一般的「人」是同一個外形，文字只能對到一個：對到一般的那一個。"""
    (page,) = _pdf_pages(write_pdf([window], title='⼈人').data)
    assert '人人   1 / 1' in page.texts


@pytest.mark.parametrize('repeat', [1, 7, 60])
def test_long_names_stay_on_the_page(window: Piece, repeat: int) -> None:
    """長的名稱先縮小，再長就截斷；片名要拿來對照，一定完整，也不能和名稱疊在一起。"""
    name = '很長的名稱' * repeat
    (page,) = _pdf_pages(
        write_pdf([replace(window, name='1-UP-001-' + 'W' * 22)], title='x', names={'parts.x': name}).data
    )
    letters = Lettering()
    (shown, x, _, size), (code, code_x, _, code_size) = page.lines[:2]
    assert code == '1-UP-001-' + 'W' * 22
    assert x + letters.width(shown) * size < code_x
    assert code_x + letters.width(code) * code_size <= page.paper[0] - 10 + 1e-6
    assert size >= SMALLEST - 1e-6
    assert shown == name if repeat < 60 else (shown.endswith('…') and name.startswith(shown[:-1]))


def test_font_covers_the_whole_catalog() -> None:
    """零件與材料目錄裡的每一個字、以及紙版上固定的說明，都印得出來。"""
    texts = [path.read_text('utf-8') for path in sorted(catalog_dir().glob('*.json'))]
    letters = Lettering()
    assert letters.missing(''.join(texts).replace('\n', '')) == ''
    assert letters.missing(''.join(PDF_NOTES) + MISSING + '…') == ''


def test_font_is_the_official_file_with_its_licence() -> None:
    """字型檔不能改；換版本時來源、版本、指紋與授權要一起更新（決策紀錄 0034）。"""
    about = (FONT.parent / 'README.md').read_text('utf-8')
    assert hashlib.sha256(FONT.read_bytes()).hexdigest() in about
    assert 'SIL OPEN FONT LICENSE Version 1.1' in (FONT.parent / 'LICENSE').read_text('utf-8')


def test_font_is_not_read_until_a_pdf_is_written() -> None:
    """之後核心在瀏覽器裡跑，字型要等寫 PDF 才下載：匯入整個製成的程式不能讀到它。"""
    script = (
        'import sys\n'
        'opened = []\n'
        "sys.addaudithook(lambda event, args: opened.append(str(args[0])) if event == 'open' else None)\n"
        'import shoemaker.cli, shoemaker.pack.build\n'
        "assert not [path for path in opened if path.endswith('.otf')]\n"
        'from shoemaker.pack.lettering import Lettering\n'
        'Lettering()\n'
        "assert [path for path in opened if path.endswith('.otf')]\n"
    )
    subprocess.run([sys.executable, '-c', script], check=True)


# ── 3D ────────────────────────────────────────────────────────────────────────


def _glb(data: bytes) -> tuple[dict[str, Any], bytes]:
    assert (data[:4], int.from_bytes(data[4:8], 'little')) == (b'glTF', 2)
    assert int.from_bytes(data[8:12], 'little') == len(data)
    size = int.from_bytes(data[12:16], 'little')
    assert data[16:20] == b'JSON'
    assert size % 4 == 0
    rest = data[20 + size :]
    assert (rest[4:8], int.from_bytes(rest[:4], 'little')) == (b'BIN\0', len(rest) - 8)
    return json.loads(data[20 : 20 + size]), rest[8:]


def _array(document: dict[str, Any], binary: bytes, index: int) -> Any:
    accessor = document['accessors'][index]
    view = document['bufferViews'][accessor['bufferView']]
    kind, width = {5126: '<f4', 5125: '<u4'}[accessor['componentType']], {'VEC3': 3, 'SCALAR': 1}
    shape = (-1, width[accessor['type']])
    values = np.frombuffer(binary[view['byteOffset'] :][: view['byteLength']], kind).reshape(shape)
    assert len(values) == accessor['count']
    return values.astype(np.float64 if kind == '<f4' else np.int64)


def test_glb_reads_back_the_same_solids(paper_last: LastCharts) -> None:
    sheet = cut_sheet(LastSpace(paper_last, EMPTY), {'lateral': shapely.box(12, 12, 38, 28)}, 'x')
    flat = np.zeros(len(sheet.points))
    solid = thicken(sheet, flat, flat + 2, 'x')
    faces = Body('A', 'upper', '#ff8000', {'name': '片'}, solid.points, solid.triangles, solid.faces)
    plain = Body('B', 'outsole', None, {}, solid.points, solid.triangles)
    document, binary = _glb(write_glb([faces, plain, replace(faces, name='C')]))
    nodes = document['nodes']
    groups = {
        nodes[top]['name']: [nodes[child]['name'] for child in nodes[top]['children']]
        for top in nodes[0]['children']
    }
    assert groups == {'upper': ['A', 'C'], 'outsole': ['B']}
    assert nodes[1]['extras'] == {'name': '片'}
    for mesh, smooth in zip(document['meshes'][:2], (True, False), strict=True):
        (primitive,) = mesh['primitives']
        points = _array(document, binary, primitive['attributes']['POSITION'])
        triangles = _array(document, binary, primitive['indices']).reshape(-1, 3)
        # 26×16 的平面長出 2 公釐，法線都是同一個方向
        assert signed_volume(points, triangles) == pytest.approx(26 * 16 * 2, rel=1e-5)
        assert ('NORMAL' in primitive['attributes']) is smooth
        accessor = document['accessors'][primitive['attributes']['POSITION']]
        assert accessor['min'] == pytest.approx(points.min(axis=0).tolist())
        assert accessor['max'] == pytest.approx(points.max(axis=0).tolist())
    orange = document['materials'][0]['pbrMetallicRoughness']['baseColorFactor']
    assert orange == pytest.approx([1, 0.2159, 0, 1], abs=1e-3)


def test_glb_stands_the_right_way_up_in_metres() -> None:
    """格式規定 Y 朝上、單位公尺：原本朝上的 Z 要變成 Y，1 公釐要變成 0.001。"""
    points = np.array([[0.0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]])
    document, _ = _glb(write_glb([Body('A', 'g', None, {}, points, np.array([[0, 1, 2]]))]))
    root = document['nodes'][0]
    x, y, z, w = root['rotation']
    up = np.array([2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y)])
    assert up * root['scale'] == pytest.approx([0, 0.001, 0])


# ── 零件表 ────────────────────────────────────────────────────────────────────


def _pulls(document: dict[str, Any], binary: bytes) -> dict[int, list[float]]:
    """拆解圖的動畫裡，每個節點最後搬到哪裡。順便確認它是格式規定的樣子。"""
    (animation,) = document['animations']
    assert animation['name'] == EXPLODE
    found = {}
    for channel in animation['channels']:
        sampler = animation['samplers'][channel['sampler']]
        assert channel['target']['path'] == 'translation'
        assert sampler['interpolation'] == 'LINEAR'
        clock = document['accessors'][sampler['input']]
        assert (clock['min'], clock['max']) == ([0.0], [1.0])  # 格式規定時間要寫上下限
        assert _array(document, binary, sampler['input']).ravel().tolist() == [0, 1]
        start, end = _array(document, binary, sampler['output']).tolist()
        assert start == [0, 0, 0]
        for accessor in (sampler['input'], sampler['output']):
            # 動畫的資料不是頂點也不是索引，格式規定不能標成給顯示卡的
            assert 'target' not in document['bufferViews'][document['accessors'][accessor]['bufferView']]
        assert channel['target']['node'] not in found
        found[channel['target']['node']] = end
    return found


def test_glb_carries_the_exploded_view_as_an_animation() -> None:
    points = np.array([[0.0, 0, 0], [10, 0, 0], [0, 10, 0]])
    triangle = np.array([[0, 1, 2]])
    still = [Body(name, 'g', None, {}, points, triangle) for name in 'ABC']
    moved = [still[0], replace(still[1], pull=(1.5, -2.0, 3.0)), replace(still[2], pull=(0.0, 0.0, -24.0))]
    document, binary = _glb(write_glb(moved))
    # 節點的編號：0 是整隻鞋，零件從 1 開始。不動的那一個沒有軌道
    assert _pulls(document, binary) == {2: [1.5, -2.0, 3.0], 3: [0.0, 0.0, -24.0]}
    assert [document['nodes'][node]['name'] for node in (2, 3)] == ['B', 'C']
    # 組好的樣子不受影響：節點本身沒有位移，形狀的資料和沒有拆解圖的檔一模一樣
    plain, plain_binary = _glb(write_glb(still))
    assert 'animations' not in plain
    assert document['nodes'] == plain['nodes']
    assert document['meshes'] == plain['meshes']
    assert binary[: len(plain_binary)] == plain_binary


def test_unknown_weight_stays_empty_instead_of_zero() -> None:
    rows = [
        Row('part', '1', 'parts.a', None, 'a', volume_cm3=10.0, grams=2.5),
        Row('part', '2', 'parts.b', None, 'b', volume_cm3=10.0),
        Row('detail', None, 'details.c', None, 'c'),
    ]
    assert weigh(rows) == (2.5, ['parts.b'])
    written = list(csv.reader(io.StringIO(write_csv(rows).decode('utf-8-sig'))))
    column = written[0].index('估計重量(g)')
    assert [row[column] for row in written[1:]] == ['2.5', '', '']


def test_every_detail_field_is_either_described_or_left_out_on_purpose() -> None:
    """細節只列在零件表，說明漏掉一個欄位，版師就看不到它。

    拿形狀定義裡九種細節的每一個欄位來對：要嘛有說法，要嘛明列為不寫。以後加欄位忘了這裡，這個測試會擋下來。
    """
    schema = json.loads((repo_root() / 'schema' / 'shoemaker.shoe.schema.json').read_text('utf-8'))
    kinds = schema['properties']['details']['additionalProperties']['oneOf']
    assert len(kinds) == 9
    fields = {name for kind in kinds for name in kind['properties']}
    said = set(DETAIL_WORDS) | DETAIL_SAID_ANOTHER_WAY
    assert said.isdisjoint(DETAIL_UNSAID)
    assert fields == said | DETAIL_UNSAID


def _detail_note(detail: dict[str, Any], paint: dict[str, Any] | None = None, **colorway: Any) -> Row:
    shoe = {
        'parts': {'part_a': {'name': '鞋眼片', 'label': '6'}},
        'details': {'d_a': {'part': 'part_a', **detail}},
        'materials': {},
    }
    chosen = {'details': {} if paint is None else {'d_a': paint}, **colorway}
    (row,) = detail_rows(shoe, chosen)
    return row


def test_a_tack_is_measured_from_its_line_not_from_an_edge() -> None:
    """套結沿著基準線做，``inset`` 是離線多遠；寫成「離邊」版師會從零件的邊量。"""
    tack = {'kind': 'tack', 'line': 'front-center', 't': 0.4, 'inset': 4, 'length': 7, 'width': 1.7}
    assert _detail_note(tack).note == '做在 鞋眼片；沿著 前中線；離線 4；寬 1.7；長 7'
    stitch = {'kind': 'stitch', 'edges': ['e_a'], 'inset': 1.5}
    assert _detail_note(stitch).note == '做在 鞋眼片；沿著 e_a；離邊 1.5'


def test_a_pattern_says_what_it_keeps_clear_of_and_its_frame() -> None:
    pattern = {
        'kind': 'pattern',
        'motif': 'diamond',
        'pitch': 4.2,
        'angle': 52,
        'margin': 3.8,
        'width': 0.6,
        'clear': {'edges': ['e_a', 'e_b'], 'distance': 11.2},
        'frame': True,
    }
    note = _detail_note(pattern).note
    assert note.endswith('花樣 菱格；離 e_a、e_b 11.2 以內不鋪；外緣加一圈框線')
    assert '框線' not in _detail_note({**pattern, 'frame': False}).note


def test_thread_colour_and_swatch_go_together() -> None:
    """打樣對的是色號。預設的線色連色號一起用；細節自己指定了其中一個，就不拿預設的來補另一個。"""
    stitch = {'kind': 'stitch', 'inset': 1.5}
    thread = {'color': '#112233', 'swatch': {'system': '示範色卡', 'code': 'T-1'}}
    plain = _detail_note(stitch, thread=thread)
    assert (plain.color, plain.swatch) == ('#112233', '示範色卡 T-1')
    own_swatch = _detail_note(stitch, {'swatch': {'system': '示範色卡', 'code': 'R-045'}}, thread=thread)
    assert (own_swatch.color, own_swatch.swatch) == (None, '示範色卡 R-045')
    own_colour = _detail_note(stitch, {'color': '#aabbcc'}, thread=thread)
    assert (own_colour.color, own_colour.swatch) == ('#aabbcc', None)
    # 不是用線的細節不套用線色
    assert _detail_note({'kind': 'bead', 'inset': 2, 'width': 1}, thread=thread).color is None


def test_text_from_the_design_cannot_become_a_formula() -> None:
    data = write_csv([Row('part', None, 'parts.a', None, '=HYPERLINK("x")')])
    assert data.startswith(b'\xef\xbb\xbf')
    (_, row) = csv.reader(io.StringIO(data.decode('utf-8-sig')))
    assert row[2] == '\'=HYPERLINK("x")'


# ── 指令 ──────────────────────────────────────────────────────────────────────


@pytest.fixture(scope='module')
def packed(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """照文件寫的那一個指令做出來的成品包。"""
    out = tmp_path_factory.mktemp('pack') / 'runner'
    assert main(['pack', str(RUNNER), '--out', str(out)]) == 0
    return out


def _files(folder: Path) -> dict[str, bytes]:
    return {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in sorted(folder.rglob('*'))
        if path.is_file()
    }


def test_one_command_makes_the_whole_pack(packed: Path) -> None:
    files = _files(packed)
    assert set(files) == {
        'README.txt',
        'manifest.json',
        'findings.json',
        'flatten-report.json',
        'exploded.pdf',
        'bom.csv',
        'bom.json',
        'patterns/net-r12.dxf',
        'patterns/net-r2010.dxf',
        'patterns/net.pdf',
        '3d/shoe.glb',
    }
    manifest = json.loads(files['manifest.json'])
    shoe = json.loads(RUNNER.read_bytes())
    assert manifest['shoe']['hash'] == content_hash(RUNNER.read_bytes())
    assert (manifest['last'], manifest['sole']) == (shoe['last'], shoe['sole'])
    assert manifest['date'] is None
    listed = {each['path']: (each['hash'], each['bytes']) for each in manifest['outputs']}
    assert listed == {
        name: (content_hash(data), len(data)) for name, data in files.items() if name != 'manifest.json'
    }


def test_every_output_talks_about_the_same_parts(packed: Path) -> None:
    shoe = json.loads(RUNNER.read_bytes())
    rows = json.loads((packed / 'bom.json').read_bytes())['rows']
    solid = {row['source']: row for row in rows if row['volume_cm3'] is not None}
    expected = [f'parts.{part}' for part in shoe['parts']] + [f'inner.{code}' for code in shoe['inner']]
    assert [source for source, row in solid.items() if row['piece']] == sorted(
        expected, key=list(solid).index
    )
    assert [row['label'] for row in rows if row['kind'] == 'part'] == [str(k) for k in range(1, 20)]
    assert sum(row['kind'] == 'detail' for row in rows) == len(shoe['details'])

    document, binary = _glb((packed / '3d' / 'shoe.glb').read_bytes())
    nodes = {node['extras']['source']: node for node in document['nodes'] if 'mesh' in node}
    assert set(nodes) == set(solid)
    for source, row in solid.items():
        (primitive,) = document['meshes'][nodes[source]['mesh']]['primitives']
        points = _array(document, binary, primitive['attributes']['POSITION'])
        triangles = _array(document, binary, primitive['indices']).reshape(-1, 3)
        # 32 位元的座標加上捨入，小的薄片差得比較多
        assert signed_volume(points, triangles) / 1000 == pytest.approx(row['volume_cm3'], rel=2e-3, abs=2e-3)
        assert row['volume_cm3'] > 0

    pieces = [row['piece'] for row in solid.values() if row['piece']]
    pages = _pdf_pages((packed / 'patterns' / 'net.pdf').read_bytes())
    chinese = [row['name'] for row in solid.values() if row['piece']]
    assert [page.texts[:2] for page in pages] == [list(pair) for pair in zip(chinese, pieces, strict=True)]
    for page in pages:
        assert set(PDF_NOTES) <= set(page.texts)
    report = json.loads((packed / 'flatten-report.json').read_bytes())['pieces']
    assert [piece['name'] for piece in report] == pieces
    # 攤平沒有算到穩定的片不會出紙版，所以報告裡每一片都是穩定的
    assert all(piece['settled'] for piece in report)
    assert max(piece['last_move_mm'] for piece in report) < 0.001
    for name in ('net-r12', 'net-r2010'):
        text = (packed / 'patterns' / f'{name}.dxf').read_text('latin-1')
        assert all(f'\n{piece}\n' in text for piece in pieces)


def _last_folder(last_id: str) -> Path:
    (found,) = [
        file.parent
        for file in sorted(lasts_dir().glob('*/last.json'))
        if json.loads(file.read_bytes())['id'] == last_id
    ]
    return found


def test_same_named_parts_are_told_apart_by_side() -> None:
    """同名而且只在一側的才加；跨過中線的、名稱不重複的不動。看的是畫在哪一張地圖，不是代號。"""
    names = {
        'parts.a': '擋泥片',
        'parts.b': '擋泥片',
        'parts.c': '鞋頭片',
        'parts.d': '飾片',
        'parts.e': '飾片',
    }
    sides = {
        'parts.a': ('medial',),
        'parts.b': ('lateral',),
        'parts.c': ('lateral',),
        'parts.d': ('medial', 'lateral'),
        'parts.e': ('lateral',),
    }
    assert names_by_side(names, sides) == {
        'parts.a': '擋泥片（內側）',
        'parts.b': '擋泥片（外側）',
        'parts.e': '飾片（外側）',
    }
    assert names_by_side({'parts.a': '擋泥片', 'parts.b': '擋泥片'}, {}) == {}


def test_exploded_view_pulls_the_shoe_apart_by_layer(packed: Path) -> None:
    rows = {row['source']: row for row in json.loads((packed / 'bom.json').read_bytes())['rows']}
    document, binary = _glb((packed / '3d' / 'shoe.glb').read_bytes())
    pulls = {
        document['nodes'][node]['extras']['source']: pull for node, pull in _pulls(document, binary).items()
    }
    kinds = {source: rows[source]['kind'] for source in pulls}
    solid = {source for source, row in rows.items() if row['volume_cm3'] is not None}
    # 鞋面的零件與鞋底的每一層都拉開；夾層的硬件留在原位，才看得出夾在哪裡
    assert set(pulls) == {source for source in solid if rows[source]['kind'] != 'inner'}
    assert {source for source in solid if rows[source]['kind'] == 'inner'}
    for source, (x, y, z) in pulls.items():
        if kinds[source] == 'sole':
            assert (x, y) == (0, 0)
            assert z < 0
            assert z / SOLE_STEP == round(z / SOLE_STEP)
        else:
            # 沿著一個軸、不往下，距離是整數層
            assert sorted(map(abs, (x, y, z)))[:2] == [0, 0]
            assert z >= 0
            far = max(map(abs, (x, y, z)))
            assert far > 0
            assert far / STEP == round(far / STEP)
    drops = sorted(pull[2] for source, pull in pulls.items() if kinds[source] == 'sole')
    assert drops == [-SOLE_STEP * number for number in range(len(drops), 0, -1)]  # 每一層各在一格
    # 左右成對的零件（名稱分了內外側的）往相反的方向拉一樣遠
    sides: dict[str, dict[str, list[float]]] = {}
    for source, pull in pulls.items():
        name = rows[source]['name']
        for side in SIDES.values():
            if name.endswith(f'（{side}）'):
                sides.setdefault(name.removesuffix(f'（{side}）'), {})[side] = pull
    assert len(sides) >= 4
    for pair in sides.values():
        (ax, ay, az), (bx, by, bz) = pair.values()
        assert (ax, az) == (bx, bz) == (0, 0)
        assert ay == -by != 0
    # 往上疊的那一串：鞋面前片在最底下，鞋舌、鞋舌標、鞋眼片一層比一層高
    heights = [pulls[f'parts.part_{name}'][2] for name in ('vamp', 'tongue', 'label', 'eyestay')]
    assert heights == sorted(heights)
    assert len(set(heights)) == 4


def test_paired_parts_carry_their_side_in_every_output(packed: Path) -> None:
    """範例鞋有四對同名的零件。名稱上的內外側要和零件實際畫在哪一側一致，而且每種輸出都一樣。"""
    shoe = json.loads(RUNNER.read_bytes())
    space = LastSpace(load_last(_last_folder(shoe['last']['id'])), shoe)
    rows = [row for row in json.loads((packed / 'bom.json').read_bytes())['rows'] if row['kind'] == 'part']
    written = {row['source'].removeprefix('parts.'): row['name'] for row in rows}
    paired = {part: name for part, name in written.items() if name != shoe['parts'][part]['name']}
    assert len(paired) == 8
    for part, name in paired.items():
        (chart,) = part_regions(space, part)
        assert name == f'{shoe["parts"][part]["name"]}（{SIDES[chart]}）'
    assert len(set(written.values())) == len(written)
    # 名稱本來就寫了內外側的、跨過中線的，照設計檔原樣
    assert written['part_quarterl'] == '鞋身外側片'
    assert written['part_vamp'] == '鞋面前片'
    pages = _pdf_pages((packed / 'patterns' / 'net.pdf').read_bytes())
    assert set(paired.values()) <= {page.texts[0] for page in pages}
    assert all(name in (packed / 'bom.csv').read_text('utf-8-sig') for name in paired.values())


def test_foam_is_weighed_as_foam(packed: Path) -> None:
    """鞋舌的泡棉很輕：整片照面布的密度算會多出好幾倍，照泡棉的密度算又會少掉面布。"""
    shoe = json.loads(RUNNER.read_bytes())
    rows = {row['source']: row for row in json.loads((packed / 'bom.json').read_bytes())['rows']}
    row = rows['parts.part_tongue']
    foam, cloth = shoe['parts']['part_tongue']['padding']['density'], shoe['materials']['m_knit']['density']
    assert row['volume_cm3'] * foam < row['grams'] < row['volume_cm3'] * cloth / 1.5
    # 面布的體積約是面積乘厚度
    cover = row['area_cm2'] * shoe['materials']['m_knit']['thickness'] / 10
    assert row['grams'] == pytest.approx(cover * cloth + (row['volume_cm3'] - cover) * foam, rel=0.25)


def test_example_weighs_the_inner_parts(packed: Path) -> None:
    """範例的三種夾層都有密度，合計包含它們；密度是示範值，名稱裡看得出來。"""
    shoe = json.loads(RUNNER.read_bytes())
    rows = json.loads((packed / 'bom.json').read_bytes())['rows']
    inner = [row for row in rows if row['kind'] == 'inner']
    assert {row['code'] for row in inner} == {'IN-002', 'UR-001', 'UR-003'}
    for row in inner:
        spec = shoe['inner'][row['code']]
        material = shoe['materials'][spec['material']]
        assert '示範值' in row['material']
        # 兩邊都寫了厚度，製成用的是夾層的；範例裡不能互相打架
        assert row['thickness'] == spec['thickness'] == material['thickness']
        assert row['grams'] == pytest.approx(row['volume_cm3'] * material['density'], abs=0.01)
        assert row['grams'] > 0
    total = sum(row['grams'] for row in rows if row['grams'] is not None)
    text = (packed / 'README.txt').read_text('utf-8-sig')
    assert f'重量估計約 {round(total, 1):g} 公克（一隻腳）' in text
    assert '沒寫密度' not in text


def test_inner_part_without_density_is_left_out_of_the_total_and_said_so(tmp_path: Path) -> None:
    shoe = json.loads(RUNNER.read_bytes())
    del shoe['inner']['IN-002']['material']
    path, out = tmp_path / 'x.shoe.json', tmp_path / 'out'
    path.write_text(json.dumps(shoe), encoding='utf-8')
    assert main(['pack', str(path), '--out', str(out)]) == 0
    findings = json.loads((out / 'findings.json').read_bytes())['findings']
    (unknown,) = (finding for finding in findings if finding['code'] == 'weight-unknown')
    assert 'inner.IN-002' in unknown['message']
    assert 'inner.UR' not in unknown['message']
    assert '不含沒寫密度的 inner.IN-002）' in (out / 'README.txt').read_text('utf-8-sig')


def test_pack_says_what_it_is_not(packed: Path) -> None:
    text = (packed / 'README.txt').read_text('utf-8-sig')
    assert '不可直接打樣' in text
    findings = json.loads((packed / 'findings.json').read_bytes())
    assert {finding['code'] for finding in findings['findings']} == {
        'details-not-made',
        'lace-not-made',
    }
    assert all(finding['code'] in text for finding in findings['findings'])
    assert '成本' not in (packed / 'bom.csv').read_text('utf-8-sig')


def test_pack_says_which_foot_and_which_face_is_up(packed: Path) -> None:
    """紙版離開成品包之後，只剩印在上面的字說得出它是哪一腳、哪一面朝上：裁錯腳或裁反面，整片材料就報廢。"""
    manifest = json.loads((packed / 'manifest.json').read_bytes())
    assert manifest['patterns'] == {'foot': 'right', 'size': 'EU 42', 'face_up': FACE_UP}
    assert FACE_UP == 'away-from-last'
    assert sum('FACE UP' in stamp and 'MIRROR' in stamp for stamp in STAMPS) == 1
    text = (packed / 'README.txt').read_text('utf-8-sig')
    assert '這一包是右腳（EU 42）' in text
    assert '左腳把每一片翻面（鏡射）再用' in text
    pages = _pdf_pages((packed / 'patterns' / 'net.pdf').read_bytes())
    assert len(pages) == 22
    assert sum('朝上的是離開鞋楦的那一面' in note and '鏡射' in note for note in PDF_NOTES) == 1
    for page in pages:
        assert sum('RIGHT FOOT, EU 42' in text for text in page.texts) == 1
        assert all(note in page.texts for note in PDF_NOTES)
    for name in ('net-r12', 'net-r2010'):
        drawing = (packed / 'patterns' / f'{name}.dxf').read_text('latin-1')
        assert 'RIGHT FOOT, EU 42' in drawing
        assert all(stamp in drawing for stamp in STAMPS)


def test_exploded_figure_has_a_page_for_each_side_with_every_number(packed: Path) -> None:
    """拆解圖兩頁（外側、內側）。每一樣有實體的東西，編號在圖上一次、在旁邊的清單一次，名稱在清單裡。"""
    files = _files(packed)
    pages = _pdf_pages(files['exploded.pdf'])
    assert len(pages) == len(FIGURE_SIDES) == 2
    rows = [row for row in json.loads(files['bom.json'])['rows'] if row['kind'] in ('part', 'inner', 'sole')]
    assert len(rows) == 27
    for count, (page, said) in enumerate(zip(pages, FIGURE_SIDES.values(), strict=True), start=1):
        assert page.paper == pytest.approx(FIGURE_PAPER, abs=0.01)
        assert page.texts[0] == f'拆解圖（{said}）　EXPLODED VIEW'
        assert page.texts[1] == f'shoe_runner r1 cw_a - RIGHT FOOT, EU 42   {count} / 2'
        assert 'NOT TO SCALE' in page.texts[2]
        assert '（圖上沒有）' not in ' '.join(page.texts)
        for row in rows:
            callout, third = row['label'] or row['code'], row['piece'] or row['code']
            # 圖上一次、清單的第一欄一次；沒有片名的，第三欄寫的也是目錄編號
            assert page.texts.count(callout) == 2 + (third == callout)
            assert any(text.startswith(row['name']) for text in page.texts)
            assert third in page.texts
        # 字都在紙上
        for _, x, y, _ in page.lines:
            assert 0 < x < FIGURE_PAPER[0]
            assert 0 < y < FIGURE_PAPER[1]
    # 兩頁是兩個方向看過去的，畫出來不一樣
    assert len(pages[0].paths) == len(pages[1].paths) >= 27
    assert not all(
        np.array_equal(one, other) for one, other in zip(pages[0].paths, pages[1].paths, strict=True)
    )
    listed = {entry['path'] for entry in json.loads(files['manifest.json'])['outputs']}
    assert 'exploded.pdf' in listed
    assert 'exploded.pdf' in files['README.txt'].decode('utf-8-sig')


def _built(builtin_catalog: CatalogFiles, **changes: Any) -> dict[str, bytes]:
    shoe = dict(read_shoe(RUNNER))
    last = replace(load_last(repo_root() / 'data' / 'lasts' / 'demo-c'), **changes)
    made = build_pack(shoe, last, builtin_catalog, source=RUNNER.read_bytes(), source_name=RUNNER.name)
    assert made.files
    return dict(made.files)


def test_a_left_last_makes_a_left_pack(
    builtin_catalog: CatalogFiles, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[dict[str, Any]] = []

    def watching(shown: Any, **how: Any) -> Any:
        asked.append(how)
        return write_exploded(shown, **how)

    monkeypatch.setattr('shoemaker.pack.build.write_exploded', watching)
    files = _built(builtin_catalog, foot='left')
    # 拆解圖從這一腳自己的外側看，所以要知道是哪一腳
    assert [how['foot'] for how in asked] == ['left']
    assert 'LEFT FOOT' in _pdf_pages(files['exploded.pdf'])[0].texts[1]
    assert json.loads(files['manifest.json'])['patterns']['foot'] == 'left'
    text = files['README.txt'].decode('utf-8-sig')
    assert '這一包是左腳' in text
    assert '右腳把每一片翻面' in text
    pages = _pdf_pages(files['patterns/net.pdf'])
    for page in pages:
        printed = ' '.join(page.texts)
        assert 'LEFT FOOT, EU 42' in printed
        assert 'RIGHT FOOT' not in printed


def test_a_size_that_cannot_be_printed_stays_off_the_patterns(builtin_catalog: CatalogFiles) -> None:
    """尺碼是鞋楦套件裡的自由文字。PDF 與舊版 DXF 印不出中文：不能因為尺碼寫了全形字，整包就做不出來。"""
    files = _built(builtin_catalog, size='JP 二六')
    pages = _pdf_pages(files['patterns/net.pdf'])
    for page in pages:
        printed = ' '.join(page.texts)
        assert 'RIGHT FOOT' in printed
        assert 'RIGHT FOOT,' not in printed
    assert '這一包是右腳（JP 二六）' in files['README.txt'].decode('utf-8-sig')
    assert json.loads(files['manifest.json'])['patterns']['size'] == 'JP 二六'


def test_every_pattern_shows_the_side_away_from_the_last() -> None:
    """紙版上印的是「朝上的是離開鞋楦的那一面」。鞋面的零件與夾層都要成立，中底板尤其容易想反：
    它在鞋楦的底下，離開鞋楦的那一面朝地，所以紙版朝上的是貼大底的那一面。"""
    shoe = read_shoe(RUNNER)
    space = LastSpace(load_last(repo_root() / 'data' / 'lasts' / 'demo-c'), shoe)
    sheets = {f'parts.{part}': cut_sheet(space, part_regions(space, part), part) for part in shoe['parts']}
    sheets |= {f'inner.{code}': inner_sheet(space, code) for code in shoe['inner']}
    made = {piece.source: piece for piece in pieces(space)}
    assert set(made) == set(sheets)
    assert {'inner.IN-002', 'parts.part_vamp'} <= set(made)
    for source, sheet in sheets.items():
        corners = sheet.points[sheet.triangles]
        facing = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
        # 立體的那一片：三角形的正面朝離開鞋楦的方向
        assert ((facing * sheet.normals[sheet.triangles[:, 0]]).sum(axis=1) > 0).all(), source
        # 紙版上同樣的三角形還是逆時針：攤平與擺正都沒有把它翻面
        flat = made[source].flat
        assert np.array_equal(flat.triangles, sheet.triangles), source
        assert (triangle_areas(flat.positions, flat.triangles) > 0).all(), source
    assert sheets['inner.IN-002'].normals.mean(axis=0)[2] < -0.9


def test_same_input_gives_the_same_bytes_in_another_process(packed: Path, tmp_path: Path) -> None:
    out = tmp_path / 'again'
    subprocess.run(
        [sys.executable, '-m', 'shoemaker', 'pack', str(RUNNER), '--out', str(out)],
        check=True,
        capture_output=True,
        env={**os.environ, 'PYTHONHASHSEED': '12345'},
    )
    assert _files(out) == _files(packed)
    # 比的是嵌了中文字的 PDF：字型的子集也要每次一樣
    pages = _pdf_pages(_files(out)['patterns/net.pdf'])
    assert '針車中底布' in [text for page in pages for text in page.texts]


def _imported(tmp_path: Path, **changes: Any) -> Path:
    """像「匯入設計圖」剛產生的檔：兩片各自封閉、沒有種類、沒有標號、沒有配色、沒有鞋底。"""
    shoe = json.loads(RUNNER.read_bytes())
    for key in ('points', 'edges', 'parts', 'details', 'inner', 'colorways', 'materials', 'groups'):
        shoe[key] = {}
    del shoe['sole'], shoe['lace']
    for name, left in (('a', 60.0), ('b', changes.get('left', 110.0))):
        corners = [(left, 30.0), (left + 40, 30.0), (left + 40, 50.0), (left, 50.0)]
        for k, at in enumerate(corners):
            shoe['points'][f'p_{name}{k}'] = {'on': 'lateral', 'at': list(at)}
            shoe['edges'][f'e_{name}{k}'] = {
                'on': 'lateral',
                'from': f'p_{name}{k}',
                'to': f'p_{name}{(k + 1) % 4}',
                'h1': [0, 0],
                'h2': [0, 0],
            }
        boundary = [{'edge': f'e_{name}{k}', 'dir': 1} for k in range(4)]
        shoe['parts'][f'part_{name}'] = {'layer': 1, 'boundary': boundary}
    path = tmp_path / 'imported.shoe.json'
    path.write_text(json.dumps(shoe), encoding='utf-8')
    return path


def test_name_the_font_cannot_print_is_reported(tmp_path: Path) -> None:
    path, out = _imported(tmp_path), tmp_path / 'out'
    shoe = json.loads(path.read_bytes())
    shoe['parts']['part_a']['name'] = '鞋頭👟片'
    shoe['parts']['part_b']['name'] = '後跟片'
    path.write_text(json.dumps(shoe), encoding='utf-8')
    assert main(['pack', str(path), '--out', str(out)]) == 0
    findings = json.loads((out / 'findings.json').read_bytes())['findings']
    (found,) = (finding for finding in findings if finding['code'] == 'pdf-glyph-missing')
    assert (found['severity'], found['at']) == ('warning', 'parts.part_a')
    assert 'U+1F45F' in found['message']
    assert 'pdf-glyph-missing' in (out / 'README.txt').read_text('utf-8-sig')
    first, second = _pdf_pages((out / 'patterns' / 'net.pdf').read_bytes())
    assert (first.texts[0], second.texts[0]) == (f'鞋頭{MISSING}片', '後跟片')


def test_imported_design_makes_a_pack_with_marked_assumptions(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / 'out'
    assert main(['pack', str(_imported(tmp_path)), '--out', str(out), '--date', '2027-01-02']) == 0
    assert 'part-material-assumed' in capsys.readouterr().out
    assert json.loads((out / 'manifest.json').read_bytes())['date'] == '2027-01-02'
    assert len(json.loads((out / 'findings.json').read_bytes())['assumptions']) == 2
    rows = json.loads((out / 'bom.json').read_bytes())['rows']
    assert [(row['name'], row['thickness_assumed'], row['grams']) for row in rows] == [
        ('part_a', True, None),
        ('part_b', True, None),
    ]
    assert all(math.isfinite(row['area_cm2']) for row in rows)


def test_design_with_errors_leaves_nothing_behind(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / 'out'
    assert main(['pack', str(_imported(tmp_path, left=90.0)), '--out', str(out)]) == 1
    said = capsys.readouterr().out
    assert 'parts.part_b' in said
    assert '［part-overlap-same-layer］' in said
    assert not out.exists()


@pytest.mark.parametrize('already_there', [False, True])
def test_a_pack_that_fails_while_writing_leaves_nothing_behind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], already_there: bool
) -> None:
    """磁碟滿了或沒有權限時，不能留下少幾個檔的成品包：它看起來像完整的。"""
    out = tmp_path / 'out'
    if already_there:
        out.mkdir()
    written: list[Path] = []
    real = Path.write_bytes

    def full_disk(self: Path, data: bytes) -> int:
        if len(written) == 3:
            raise OSError(28, 'No space left on device')
        written.append(self)
        return real(self, data)

    monkeypatch.setattr(Path, 'write_bytes', full_disk)
    assert main(['pack', str(RUNNER), '--out', str(out)]) == 2
    assert 'No space left on device' in capsys.readouterr().err
    assert len(written) == 3
    # 原本不存在的資料夾不留下來；原本就有的空資料夾還是空的
    assert out.exists() == already_there
    assert not any(tmp_path.rglob('*.dxf'))
    assert [path.name for path in tmp_path.iterdir()] == (['out'] if already_there else [])
    # 同一個指令再跑一次不會被「已經有東西了」擋下來
    monkeypatch.setattr(Path, 'write_bytes', real)
    assert main(['pack', str(RUNNER), '--out', str(out)]) == 0
    assert (out / 'manifest.json').is_file()
    assert not (out / '.partial').exists()


def test_pack_does_not_mix_with_an_older_one(packed: Path, capsys: pytest.CaptureFixture[str]) -> None:
    before = _files(packed)
    assert main(['pack', str(RUNNER), '--out', str(packed)]) == 2
    assert '已經有東西了' in capsys.readouterr().err
    assert _files(packed) == before


def test_unknown_last_asks_for_one(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    shoe = json.loads(RUNNER.read_bytes())
    shoe['last']['id'] = 'last_elsewhere'
    path = tmp_path / 'x.shoe.json'
    path.write_text(json.dumps(shoe), encoding='utf-8')
    assert main(['pack', str(path), '--out', str(tmp_path / 'out')]) == 2
    assert '--last' in capsys.readouterr().err
    # 同一支鞋楦、指紋不一樣：說清楚是另一個版本，不說找不到
    shoe['last'] = {'id': 'last_democ', 'hash': 'sha256:' + '0' * 64}
    path.write_text(json.dumps(shoe), encoding='utf-8')
    assert main(['pack', str(path), '--out', str(tmp_path / 'out')]) == 1
    assert '［last-mismatch］' in capsys.readouterr().out
