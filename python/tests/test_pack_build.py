"""從設計檔到成品包：PDF、3D、零件表、清單，以及 ``shoemaker pack`` 指令。

體積與座標之後會隨著做法改進而變，所以這裡不寫死算出來的數字：比的是「檔案裡寫的和零件真正的一樣」、
「兩種輸出互相對得起來」，或有手算答案的形狀。
"""

import csv
import io
import json
import math
import os
import re
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import shapely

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
from shoemaker.pack.build import FACE_UP, STAMPS, build_pack
from shoemaker.pack.glb import Body, write_glb
from shoemaker.pack.patterns import Piece, lay_out, pieces
from shoemaker.pack.pdf import PAPERS, RULER, paper_for, write_pdf
from shoemaker.paths import repo_root
from shoemaker.shoe import read_shoe
from shoemaker.shoe.regions import part_regions
from shoemaker.shoe.space import LastSpace

RUNNER = repo_root() / 'data' / 'examples' / 'runner.shoe.json'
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


def _pdf_pages(data: bytes) -> list[tuple[tuple[float, float], list[Floats], str]]:
    """讀回每一頁：紙的大小（公釐）、每條折線在紙上的位置（公釐）、原始的內容。

    照檔案裡的座標變換自己算一次，所以比例寫錯、少換算單位都看得出來。
    """
    table = int(re.findall(rb'startxref\n(\d+)', data)[0])
    assert data[table:].startswith(b'xref')
    for number, offset in enumerate(re.findall(rb'(\d{10}) 00000 n ', data), start=1):
        assert data[int(offset) :].startswith(f'{number} 0 obj'.encode())
    boxes = re.findall(rb'/MediaBox \[0 0 ([\d.]+) ([\d.]+)\]', data)
    streams = re.findall(rb'/Length (\d+) >>\nstream\n(.*?)\nendstream', data, re.DOTALL)
    pages = []
    for (width, height), (length, content) in zip(boxes, streams, strict=True):
        assert int(length) == len(content)
        scale, shift, saved = 1.0, np.zeros(2), []
        paths = []
        for line in content.decode('ascii').splitlines():
            if line.startswith('q '):
                saved.append((scale, shift))
                line = line[2:]
            if line == 'Q':
                scale, shift = saved.pop()
            elif line.endswith(' cm'):
                a, _, _, _, x, y = (float(word) for word in line.split()[:6])
                shift, scale = shift + scale * np.array([x, y]), scale * a
            elif ' m ' in line:
                numbers = [float(word) for word in line.split() if re.fullmatch(r'-?[\d.]+', word)]
                paths.append((np.array(numbers).reshape(-1, 2) * scale + shift) / MM)
        pages.append(((float(width) / MM, float(height) / MM), paths, content.decode('ascii')))
    return pages


def test_pdf_is_true_to_size(window: Piece) -> None:
    ((paper, paths, _),) = _pdf_pages(write_pdf([window], title='x'))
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
        ((paper, paths, _),) = _pdf_pages(write_pdf([big], title='x'))
        found.append(tuple(round(side) for side in paper))
        for path in paths:
            assert path.min() > 0
            assert (path.max(axis=0) < paper).all()
    assert found[:2] == [(297, 210), (420, 297)]
    assert found[2][0] > 600
    assert paper_for(10, 10) == PAPERS[0]


def test_pdf_has_one_page_per_piece_and_names_it(window: Piece) -> None:
    other = replace(window, name='OTHER(1)')
    pages = _pdf_pages(write_pdf([window, other], title='shoe_x r3', notes=['NET']))
    assert len(pages) == 2
    assert '(WINDOW) Tj' in pages[0][2]
    assert r'(OTHER\(1\)) Tj' in pages[1][2]
    for index, (_, _, content) in enumerate(pages):
        assert f'(shoe_x r3   {index + 1} / 2) Tj' in content
        assert '(NET) Tj' in content


def test_pdf_refuses_text_it_cannot_print(window: Piece) -> None:
    """內建的字型沒有中文，寫進去會是一排問號；不如擋下。"""
    with pytest.raises(CodedError) as error:
        write_pdf([window], title='鞋頭片')
    assert error.value.code == 'pdf-text-not-ascii'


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
    assert [f'({name}) Tj' in page[2] for name, page in zip(pieces, pages, strict=True)] == [True] * 22
    report = json.loads((packed / 'flatten-report.json').read_bytes())['pieces']
    assert [piece['name'] for piece in report] == pieces
    # 攤平沒有算到穩定的片不會出紙版，所以報告裡每一片都是穩定的
    assert all(piece['settled'] for piece in report)
    assert max(piece['last_move_mm'] for piece in report) < 0.001
    for name in ('net-r12', 'net-r2010'):
        text = (packed / 'patterns' / f'{name}.dxf').read_text('latin-1')
        assert all(f'\n{piece}\n' in text for piece in pieces)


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
    for _, _, page in pages:
        assert 'RIGHT FOOT, EU 42' in page
        assert all(f'({stamp}) Tj' in page for stamp in STAMPS)
    for name in ('net-r12', 'net-r2010'):
        drawing = (packed / 'patterns' / f'{name}.dxf').read_text('latin-1')
        assert 'RIGHT FOOT, EU 42' in drawing
        assert all(stamp in drawing for stamp in STAMPS)


def _built(builtin_catalog: CatalogFiles, **changes: Any) -> dict[str, bytes]:
    shoe = dict(read_shoe(RUNNER))
    last = replace(load_last(repo_root() / 'data' / 'lasts' / 'demo-c'), **changes)
    made = build_pack(shoe, last, builtin_catalog, source=RUNNER.read_bytes(), source_name=RUNNER.name)
    assert made.files
    return dict(made.files)


def test_a_left_last_makes_a_left_pack(builtin_catalog: CatalogFiles) -> None:
    files = _built(builtin_catalog, foot='left')
    assert json.loads(files['manifest.json'])['patterns']['foot'] == 'left'
    text = files['README.txt'].decode('utf-8-sig')
    assert '這一包是左腳' in text
    assert '右腳把每一片翻面' in text
    pages = _pdf_pages(files['patterns/net.pdf'])
    assert all('LEFT FOOT, EU 42' in page and 'RIGHT FOOT' not in page for _, _, page in pages)


def test_a_size_that_cannot_be_printed_stays_off_the_patterns(builtin_catalog: CatalogFiles) -> None:
    """尺碼是鞋楦套件裡的自由文字。PDF 與舊版 DXF 印不出中文：不能因為尺碼寫了全形字，整包就做不出來。"""
    files = _built(builtin_catalog, size='JP 二六')
    pages = _pdf_pages(files['patterns/net.pdf'])
    assert all('RIGHT FOOT' in page and 'RIGHT FOOT,' not in page for _, _, page in pages)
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
