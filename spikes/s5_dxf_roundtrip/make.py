"""驗證五「版房檔案往返」的材料包：給版師的 DXF（R12 與 R2010）、同樣內容的 1:1 PDF、說明與檢查單。

    uv sync --locked --group spikes --group blender
    uv run --no-sync python -m spikes.s5_dxf_roundtrip.make

（`blender` 那一組是為了裡面的 ezdxf；這支程式不載入 Blender。）

這一項要真人做：版師用版房的 CAD 開檔、量校正方塊、看圖層與文字。這支程式只把要交出去的檔備好，
並把自己寫的檔讀回來檢查一次。結果寫到 `results.json`。
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

import numpy as np

from shoemaker.last import package_problems
from spikes.common import print_pages as pp
from spikes.common.charts import load
from spikes.common.design import LastSpace
from spikes.common.kit import ROOT, git_round_trip, read_shoe, rerun, sha256, versions
from spikes.s5_dxf_roundtrip import dxf, sheet

HERE = Path(__file__).parent
LAST = ROOT / 'data' / 'lasts' / 'demo-c'
SHOE = ROOT / 'spikes' / 's10_realism' / 'runner.shoe.json'
FILES = (*dxf.FILES.values(), sheet.PDF, sheet.CHECKLIST)
PERIMETER_LIMIT_MM = 0.01  # 讀回來的周長和攤平結果最多差這麼多
LENGTH_LIMIT_MM = 0.001  # 校正方塊、校正尺、紙張大小和該有的數字最多差這麼多


def _box(ring: Any) -> tuple[float, float, float, float]:
    ring = np.asarray(ring, dtype=float)
    return (
        float(ring[:, 0].min()),
        float(ring[:, 1].min()),
        float(ring[:, 0].max()),
        float(ring[:, 1].max()),
    )


def _apart(a: tuple[float, ...], b: tuple[float, ...]) -> bool:
    return a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]


def check_dxf(path: Path, version: str, patterns: list[dxf.Pattern]) -> dict[str, Any]:
    """把一個寫好的 DXF 讀回來，和手上的紙版比。"""
    read = dxf.read_dxf(path)
    modern = version != 'R12'

    # 校正方塊：恰好一個、封閉、四個角、每邊 100.000 mm、每個角 90 度
    squares = read['squares']
    sides: list[float] = []
    square_ok = len(squares) == 1 and squares[0][1] and len(squares[0][0]) == 4
    if square_ok:
        ring = squares[0][0]
        edges = np.roll(ring, -1, axis=0) - ring
        sides = [float(length) for length in np.linalg.norm(edges, axis=1)]
        right_angles = all(abs(float(edges[i] @ edges[(i + 1) % 4])) < 1e-9 for i in range(4))
        square_ok = right_angles and all(abs(side - dxf.CALIBRATION_MM) < LENGTH_LIMIT_MM for side in sides)

    # 每片：一個插入對一個圖塊，沒有縮放、沒有旋轉；圖塊裡恰好一條封閉的裁切線
    inserts = read['inserts']
    pieces = []
    boxes = [(0.0, 0.0, dxf.CALIBRATION_MM, dxf.CALIBRATION_MM)]
    for pattern, insert in zip(patterns, inserts, strict=False):
        cuts = insert['rings'].get('CUT', [])
        own_block = (
            insert['block'] == pattern.block and insert['scale'] == (1.0, 1.0) and insert['rotation'] == 0.0
        )
        one_cut = len(cuts) == 1 and cuts[0][1]
        ring = cuts[0][0] if cuts else np.zeros((0, 2))
        perimeter = dxf.closed_length(ring) if one_cut else float('nan')
        same_points = (
            one_cut
            and ring.shape == pattern.outline.shape
            and bool(np.abs(ring - pattern.outline).max() < 1e-9)
        )
        stitches = insert['rings'].get('STITCH', [])
        notches = [line for layer, line in insert['lines'] if layer == 'NOTCH']
        decoded = {(text['layer'], text['decoded']) for text in insert['texts']}
        texts_ok = {('TEXT', pattern.number), ('TEXT', pattern.text), ('TEXT_ZH', pattern.name_zh)} <= decoded
        difference = abs(perimeter - pattern.measured['perimeter_flat_mm'])
        x, y = insert['at']
        x0, y0, x1, y1 = dxf.block_box(pattern)
        boxes.append((x + x0, y + y0, x + x1, y + y1))
        pieces.append(
            {
                'number': pattern.number,
                'block': insert['block'],
                'own_block': own_block,
                'cut_lines': len(cuts),
                'cut_closed': bool(one_cut),
                'cut_points': len(ring),
                'points_same_as_written': bool(same_points),
                'stitch_lines': len(stitches),
                'notches': len(notches),
                'perimeter_read_mm': round(perimeter, 4),
                'perimeter_flattened_mm': round(pattern.measured['perimeter_flat_mm'], 4),
                'perimeter_difference_mm': round(difference, 4),
                'texts_pass': texts_ok,
                'layers': insert['layers'],
                'pass': bool(
                    own_block
                    and one_cut
                    and same_points
                    and texts_ok
                    and difference <= PERIMETER_LIMIT_MM
                    and len(stitches) == len(pattern.stitch)
                    and len(notches) == len(pattern.notches)
                    and set(insert['layers']) <= set(dxf.LAYER_NAMES)
                ),
            }
        )
    blocks_ok = (
        len(inserts) == len(patterns)
        and len({insert['block'] for insert in inserts}) == len(patterns)
        and read['block_names'] == sorted(pattern.block for pattern in patterns)
        and read['loose_entities'] == []
        and all(piece['pass'] for piece in pieces)
    )
    apart = all(_apart(boxes[a], boxes[b]) for a in range(len(boxes)) for b in range(a + 1, len(boxes)))

    names = [*read['layers'], *read['block_names']]
    layers_ok = read['layers'] == sorted(dxf.LAYER_NAMES) and all(
        dxf.NAME_RULE.fullmatch(name) for name in names
    )

    header = {(text['layer'], text['decoded']) for text in read['texts']}
    wanted = {
        ('TITLE', dxf.WARNING_EN),
        ('TITLE', dxf.UNITS_EN),
        ('TEXT_ZH', dxf.WARNING_ZH),
        ('TEXT_ZH', dxf.UNITS_ZH),
        *(('TEXT_ZH', f'{name}：{zh}') for name, _, zh, _ in dxf.LAYERS),
    }
    header_ok = wanted <= header

    units_ok = (read['units'] == 4 and read['metric'] is True) if modern else read['units'] is None
    ends = read['line_ends']
    crlf_ok = ends['crlf'] > 0 and ends['crlf'] == ends['lf'] == ends['cr']
    ascii_ok = read['ascii_only'] if not modern else True

    # 同一個程序裡再寫一次，位元組要一樣
    with tempfile.TemporaryDirectory() as folder:
        again = Path(folder) / path.name
        dxf.write_dxf(patterns, again, version=version)
        same_twice = again.read_bytes() == path.read_bytes()

    checks = {
        'units': units_ok,
        'calibration_square': bool(square_ok),
        'separate_blocks': bool(blocks_ok),
        'nothing_overlaps': apart,
        'layers': bool(layers_ok),
        'header_texts': header_ok,
        'crlf_line_ends': crlf_ok,
        'ascii_only': bool(ascii_ok),
        'audit': read['audit_errors'] == 0,
        'same_bytes_written_twice': same_twice,
    }
    return {
        'file': path.name,
        'version': version,
        'bytes': read['bytes'],
        'sha256': sha256(path),
        'units': 'mm（$INSUNITS = 4，公制）' if modern else '這個版本的檔頭沒有單位欄位',
        'encoding': 'UTF-8' if modern else 'ASCII（中文寫成 \\U+XXXX）',
        'calibration_sides_mm': [round(side, 6) for side in sides],
        'layers': read['layers'],
        'line_ends': ends,
        'pieces': pieces,
        'largest_perimeter_difference_mm': max(piece['perimeter_difference_mm'] for piece in pieces),
        'checks': checks,
        'pass': all(checks.values()),
    }


def check_pdf(path: Path, pages: list[pp.Page]) -> dict[str, Any]:
    """紙版的 PDF：頁數與紙張大小、每頁的校正尺、第 1 頁的校正方塊。"""
    facts = pp.read_pdf(path)
    width, height = pp.PAPERS['A4']
    sizes_ok = len(facts) == len(pages) and all(
        abs(fact.width - width) < LENGTH_LIMIT_MM and abs(fact.height - height) < LENGTH_LIMIT_MM
        for fact in facts
    )
    rulers = [
        length for page, fact in zip(pages, facts, strict=True) for length in pp.ruler_lengths(page, fact)
    ]
    rulers_ok = len(rulers) == 2 * len(pages) and all(
        length is not None and abs(length - pp.RULER_MM) < LENGTH_LIMIT_MM for length in rulers
    )
    sides = []
    for expected in sheet.square_sides():
        near = np.abs(facts[0].lines - np.array(expected)).max(axis=1) < LENGTH_LIMIT_MM
        if near.any():
            x0, y0, x1, y1 = facts[0].lines[int(np.flatnonzero(near)[0])]
            sides.append(float(np.hypot(x1 - x0, y1 - y0)))
    square_ok = len(sides) == 4 and all(abs(side - dxf.CALIBRATION_MM) < LENGTH_LIMIT_MM for side in sides)
    return {
        'file': path.name,
        'pages': len(facts),
        'bytes': path.stat().st_size,
        'sha256': sha256(path),
        'page_size_mm': [round(facts[0].width, 4), round(facts[0].height, 4)],
        'rulers_mm': {
            'count': len(rulers),
            'shortest': None if None in rulers else round(min(rulers), 6),  # type: ignore[type-var]
            'longest': None if None in rulers else round(max(rulers), 6),  # type: ignore[type-var]
        },
        'calibration_sides_mm': [round(side, 6) for side in sides],
        'checks': {'page_size': sizes_ok, 'rulers': rulers_ok, 'calibration_square': square_ok},
        'pass': sizes_ok and rulers_ok and square_ok,
    }


def build(out: Path) -> dict[str, Any]:
    """產生兩個 DXF 與兩個 PDF 到 `out`，回傳讀回來檢查的結果。"""
    out.mkdir(parents=True, exist_ok=True)
    last_problems = package_problems(LAST)
    if last_problems:
        raise ValueError('示範鞋楦的套件有問題：' + '；'.join(last_problems))
    _, _, charts = load(LAST)
    shoe = read_shoe(SHOE, LAST)  # 形狀不對、綁的不是這支鞋楦，這裡就會停
    patterns = dxf.flat_patterns(LastSpace(charts), shoe)

    files = []
    for version in dxf.VERSIONS:
        path = out / dxf.FILES[version]
        dxf.write_dxf(patterns, path, version=version)
        files.append(check_dxf(path, version, patterns))

    with pp.settings():
        pages, _ = sheet.pattern_pages(patterns)
        pp.save_pdf(out / sheet.PDF, pages, title=sheet.PDF_TITLE)
        page, room = sheet.checklist_page(len(pages))
        pp.save_pdf(out / sheet.CHECKLIST, [page], title=sheet.CHECKLIST_TITLE)
    checklist = pp.read_pdf(out / sheet.CHECKLIST)
    width, height = pp.PAPERS['A4']
    checklist_ok = (
        len(checklist) == 1
        and abs(checklist[0].width - height) < LENGTH_LIMIT_MM  # 直放，寬和高對調
        and abs(checklist[0].height - width) < LENGTH_LIMIT_MM
        and room >= 0
    )
    return {
        'inputs': {
            'last': LAST.relative_to(ROOT).as_posix(),
            'shoe': SHOE.relative_to(ROOT).as_posix(),
            'shoe_checks': '形狀檢查通過，綁定的是這支鞋楦',
        },
        'pieces': [
            {
                'number': pattern.number,
                'part': pattern.part_id,
                'code': pattern.code,
                'name': pattern.name_zh,
                'block': pattern.block,
                'width_mm': round(pattern.size[0], 3),
                'height_mm': round(pattern.size[1], 3),
                'mesh_vertices': int(pattern.measured['vertices']),
                'perimeter_on_last_mm': round(pattern.measured['perimeter_on_last_mm'], 3),
                'perimeter_flattened_mm': round(pattern.measured['perimeter_flat_mm'], 3),
                'perimeter_change': round(
                    pattern.measured['perimeter_flat_mm'] / pattern.measured['perimeter_on_last_mm'] - 1, 4
                ),
                'edge_strain_max': round(pattern.measured['edge_strain_max'], 4),
                'edge_strain_rms': round(pattern.measured['edge_strain_rms'], 4),
                'flipped_triangles': int(pattern.measured['flipped']),
                'stitch_lines': len(pattern.stitch),
                'notches': len(pattern.notches),
            }
            for pattern in patterns
        ],
        'dxf': files,
        'pdf': check_pdf(out / sheet.PDF, pages),
        'checklist': {
            'file': sheet.CHECKLIST,
            'pages': len(checklist),
            'bytes': (out / sheet.CHECKLIST).stat().st_size,
            'sha256': sha256(out / sheet.CHECKLIST),
            'room_left_mm': round(room, 3),
            'pass': checklist_ok,
        },
        'fonts': {'file': pp.FONT.name, 'missing_glyphs': 0},  # 缺字會在畫的時候丟例外，走到這裡就是沒有
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        '--out', type=Path, help='只把檔寫到這個資料夾，不寫 results.json、不再重跑（自我檢查用）'
    )
    arguments = parser.parse_args()
    if arguments.out is not None:
        build(arguments.out)
        return

    results = build(HERE)
    results['versions'] = versions('ezdxf', 'matplotlib', 'numpy', 'scipy', 'shapely')
    results['rerun'] = rerun('spikes.s5_dxf_roundtrip.make', FILES, HERE)
    results['git_round_trip'] = {name: git_round_trip(HERE / name) for name in FILES}
    checks = {
        '單位（R2010 是公釐；R12 的檔頭沒有這個欄位）': all(
            item['checks']['units'] for item in results['dxf']
        ),
        '校正方塊四邊都是 100.000 mm（兩個 DXF 與 PDF）': all(
            item['checks']['calibration_square'] for item in (*results['dxf'], results['pdf'])
        ),
        '每片是獨立圖塊，互不重疊': all(
            item['checks']['separate_blocks'] and item['checks']['nothing_overlaps']
            for item in results['dxf']
        ),
        '圖層齊全，名稱符合 R12 的規則': all(item['checks']['layers'] for item in results['dxf']),
        f'每片讀回來的周長和攤平結果相差不超過 {PERIMETER_LIMIT_MM} mm': all(
            item['largest_perimeter_difference_mm'] <= PERIMETER_LIMIT_MM for item in results['dxf']
        ),
        '表頭、圖層說明、零件的文字都讀得回來': all(
            item['checks']['header_texts'] and all(piece['texts_pass'] for piece in item['pieces'])
            for item in results['dxf']
        ),
        '換行都是 CRLF；R12 的檔全部是 ASCII；結構檢查沒有錯誤': all(
            item['checks']['crlf_line_ends'] and item['checks']['ascii_only'] and item['checks']['audit']
            for item in results['dxf']
        ),
        'PDF 的紙張大小與校正尺；檢查單是一頁': results['pdf']['pass'] and results['checklist']['pass'],
        '同一個程序寫兩次、換程序重跑，四個檔都逐位元組相同': results['rerun']['pass']
        and all(item['checks']['same_bytes_written_twice'] for item in results['dxf']),
        '存進 git 再取出來，位元組不變（DXF 的 CRLF 沒有被換掉）': all(
            item['pass'] for item in results['git_round_trip'].values()
        ),
    }
    results['checks'] = checks
    results['pass'] = all(checks.values())
    (HERE / 'results.json').write_text(
        json.dumps(results, ensure_ascii=False, indent=2) + '\n', encoding='utf-8'
    )

    for piece in results['pieces']:
        print(
            f'{piece["number"]} {piece["name"]}：{piece["width_mm"]:.1f} × {piece["height_mm"]:.1f} mm，'
            f'周長 {piece["perimeter_flattened_mm"]:.2f} mm（楦面上 {piece["perimeter_on_last_mm"]:.2f}，'
            f'{piece["perimeter_change"]:+.1%}），邊長變形最多 {piece["edge_strain_max"]:.1%}'
        )
    for item in results['dxf']:
        print(
            f'{item["file"]}：{item["bytes"] / 1024:.0f} KB，方塊 {item["calibration_sides_mm"]}，'
            f'周長最多差 {item["largest_perimeter_difference_mm"]:.4f} mm'
        )
    print(f'{results["pdf"]["file"]}：{results["pdf"]["pages"]} 頁，{results["pdf"]["bytes"] / 1024:.0f} KB')
    print(
        f'{results["checklist"]["file"]}：{results["checklist"]["pages"]} 頁，{results["checklist"]["bytes"] / 1024:.0f} KB'
    )
    for name, passed in checks.items():
        print(f'  {"通過" if passed else "沒過"}  {name}')
    print('\n材料備好了' if results['pass'] else '\n自我檢查沒過，先不要交出去')
    sys.exit(0 if results['pass'] else 1)


if __name__ == '__main__':
    main()
