"""驗證四「畫布接受度」的材料包：印給設計顧問的楦面地圖、側面圖、示範頁，與說明和回覆單。

    uv sync --locked --group spikes
    uv run --no-sync python -m spikes.s4_canvas_kit.make

這一項要真人做：顧問在印出來的地圖上用筆畫線，再說能不能接受。這支程式只把要交出去的東西備好，
並檢查檔案本身沒有問題（紙張大小、校正尺的長度、分頁有沒有漏、重跑會不會變）。結果寫到 `results.json`。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from shoemaker.last import package_problems
from spikes.common import print_pages as pp
from spikes.common.kit import ROOT, git_round_trip, read_shoe, rerun, sha256, versions
from spikes.s4_canvas_kit import pages as drawing
from spikes.s4_canvas_kit.reply import TITLE as REPLY_TITLE
from spikes.s4_canvas_kit.reply import reply_page

HERE = Path(__file__).parent
PAPERS = ('A3', 'A4')
CANVAS = {paper: f'canvas-{paper.lower()}.pdf' for paper in PAPERS}
REPLY = 'reply-sheet.pdf'
FILES = (*CANVAS.values(), REPLY)
LENGTH_LIMIT = 0.001  # 寫進 PDF 的校正尺、紙張大小，和該有的數字最多差這麼多（公釐）


def _round(value: float) -> float:
    return round(float(value), 4)


def _canvas(paper: str, last: drawing.Last, shoe: dict[str, Any], out: Path) -> dict[str, Any]:
    """一種紙張的那一份：四張 1:1 的圖加示範頁。寫檔、讀回來檢查。"""
    total = drawing.page_count(paper, last)
    sheets, placed = drawing.one_to_one_pages(paper, last, total)
    demo, demo_facts = drawing.demo_page(paper, last, shoe, total, total)
    sheets = [*sheets, demo]
    path = out / CANVAS[paper]
    pp.save_pdf(path, sheets, title=f'楦面地圖與側面圖 1:1（{paper}）')

    facts = pp.read_pdf(path)
    width, height = pp.PAPERS[paper]
    sizes_ok = len(facts) == len(sheets) and all(
        abs(fact.width - width) < LENGTH_LIMIT and abs(fact.height - height) < LENGTH_LIMIT for fact in facts
    )
    rulers = [
        length for sheet, fact in zip(sheets, facts, strict=True) for length in pp.ruler_lengths(sheet, fact)
    ]
    rulers_ok = len(rulers) == 2 * len(sheets) and all(
        length is not None and abs(length - pp.RULER_MM) < LENGTH_LIMIT for length in rulers
    )

    # 分頁：每張圖的每一段都在可以印的範圍裡、接起來沒有漏、相鄰兩頁重疊的寬度對、對位記號兩頁都印得到
    tiling = []
    for title in dict.fromkeys(item.title for item in placed):
        parts = [item for item in placed if item.title == title]
        extent, area = parts[0].extent, parts[0].area
        windows = [item.tile.window for item in parts]
        on_page = [item.tile.on_page() for item in parts]
        inside = all(
            box[0] >= area[0] - 1e-6
            and box[1] >= area[1] - 1e-6
            and box[2] <= area[2] + 1e-6
            and box[3] <= area[3] + 1e-6
            for box in on_page
        )
        covered = (
            abs(windows[0][0] - extent[0]) < 1e-6
            and abs(windows[-1][2] - extent[2]) < 1e-6
            and all(window[1] <= extent[1] + 1e-6 and window[3] >= extent[3] - 1e-6 for window in windows)
        )
        overlaps = [windows[index][2] - windows[index + 1][0] for index in range(len(windows) - 1)]
        seams = [seam for item in parts for seam in item.tile.seams]
        marks = all(
            sum(window[0] + 4.0 <= seam <= window[2] - 4.0 for window in windows) == 2 for seam in set(seams)
        )
        tiling.append(
            {
                'drawing': title,
                'width_mm': _round(extent[2] - extent[0]),
                'height_mm': _round(extent[3] - extent[1]),
                'sheets': len(parts),
                'overlap_mm': [_round(value) for value in overlaps],
                'inside_printable_area': inside,
                'covers_whole_drawing': covered,
                'marks_on_both_sheets': marks,
                'pass': inside
                and covered
                and marks
                and all(abs(value - pp.OVERLAP) < 1e-6 for value in overlaps),
            }
        )

    parts_shown = demo_facts['parts_shown']
    demo_ok = (
        all(len(names) == len(drawing.HIGHLIGHT) for names in parts_shown.values())
        and len(parts_shown) == 4
        and demo_facts['text_bottom'] >= demo_facts['area_bottom']
    )
    return {
        'file': CANVAS[paper],
        'paper': paper,
        'pages': len(facts),
        'bytes': path.stat().st_size,
        'sha256': sha256(path),
        'page_size_mm': [_round(facts[0].width), _round(facts[0].height)],
        'page_size_pass': sizes_ok,
        'rulers': {
            'count': len(rulers),
            'shortest_mm': None if None in rulers else round(min(rulers), 6),  # type: ignore[type-var]
            'longest_mm': None if None in rulers else round(max(rulers), 6),  # type: ignore[type-var]
            'pass': rulers_ok,
        },
        'drawings': tiling,
        'demo_page': {
            'scale': demo_facts['scale'],
            'parts_highlighted': list(next(iter(parts_shown.values()))),
            'pass': demo_ok,
        },
        'pass': sizes_ok and rulers_ok and demo_ok and all(item['pass'] for item in tiling),
    }


def build(out: Path) -> dict[str, Any]:
    """產生三個 PDF 到 `out`，回傳讀回來檢查的結果。"""
    out.mkdir(parents=True, exist_ok=True)
    with pp.settings():
        last_problems = package_problems(drawing.LAST)
        if last_problems:
            raise ValueError('示範鞋楦的套件有問題：' + '；'.join(last_problems))
        last = drawing.load_last()
        shoe = read_shoe(drawing.SHOE, drawing.LAST)  # 形狀不對、綁的不是這支鞋楦，這裡就會停
        canvases = [_canvas(paper, last, shoe, out) for paper in PAPERS]

        page, room = reply_page(*(item['pages'] for item in canvases))
        path = out / REPLY
        pp.save_pdf(path, [page], title=REPLY_TITLE)
    facts = pp.read_pdf(path)
    width, height = pp.PAPERS['A4']
    reply_ok = (
        len(facts) == 1
        and abs(facts[0].width - height) < LENGTH_LIMIT  # 直放，寬和高對調
        and abs(facts[0].height - width) < LENGTH_LIMIT
        and room >= 0
    )
    charts = last.charts.charts
    return {
        'inputs': {
            'last': drawing.LAST.relative_to(ROOT).as_posix(),
            'shoe': drawing.SHOE.relative_to(ROOT).as_posix(),
            'shoe_checks': '形狀檢查通過，綁定的是這支鞋楦',
            'chart_size_mm': {
                side: [_round(value) for value in charts[side].uv.max(axis=0) - charts[side].uv.min(axis=0)]
                for side in drawing.SIDES
            },
        },
        'canvas': canvases,
        'reply_sheet': {
            'file': REPLY,
            'pages': len(facts),
            'bytes': path.stat().st_size,
            'sha256': sha256(path),
            'page_size_mm': [_round(facts[0].width), _round(facts[0].height)],
            'room_left_mm': _round(room),
            'pass': reply_ok,
        },
        'fonts': {'file': pp.FONT.name, 'missing_glyphs': 0},  # 缺字會在畫的時候丟例外，走到這裡就是沒有
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        '--out', type=Path, help='只把 PDF 寫到這個資料夾，不寫 results.json、不再重跑（自我檢查用）'
    )
    arguments = parser.parse_args()
    if arguments.out is not None:
        build(arguments.out)
        return

    results = build(HERE)
    results['versions'] = versions('matplotlib', 'numpy', 'shapely')
    results['rerun'] = rerun('spikes.s4_canvas_kit.make', FILES, HERE)
    results['git_round_trip'] = {name: git_round_trip(HERE / name) for name in FILES}
    checks = {
        '紙張大小與頁數': all(item['page_size_pass'] for item in results['canvas'])
        and results['reply_sheet']['pass'],
        '每一頁兩把校正尺都是 100.000 mm': all(item['rulers']['pass'] for item in results['canvas']),
        '分頁沒有漏、對位記號兩頁都有': all(
            d['pass'] for item in results['canvas'] for d in item['drawings']
        ),
        '示範頁三片都畫出來、說明沒有超出頁面': all(item['demo_page']['pass'] for item in results['canvas']),
        '換程序重跑，三個 PDF 逐位元組相同': results['rerun']['pass'],
        '存進 git 再取出來，位元組不變': all(item['pass'] for item in results['git_round_trip'].values()),
    }
    results['checks'] = checks
    results['pass'] = all(checks.values())
    (HERE / 'results.json').write_text(
        json.dumps(results, ensure_ascii=False, indent=2) + '\n', encoding='utf-8'
    )

    for item in results['canvas']:
        print(f'{item["file"]}：{item["pages"]} 頁，{item["bytes"] / 1024:.0f} KB')
        for row in item['drawings']:
            print(
                f'    {row["drawing"]}：{row["width_mm"]:.0f} × {row["height_mm"]:.0f} mm，{row["sheets"]} 頁'
            )
        print(f'    示範頁縮成 {item["demo_page"]["scale"]:.0%}')
    reply = results['reply_sheet']
    print(f'{reply["file"]}：{reply["pages"]} 頁，{reply["bytes"] / 1024:.0f} KB')
    for name, passed in checks.items():
        print(f'  {"通過" if passed else "沒過"}  {name}')
    print('\n材料備好了' if results['pass'] else '\n自我檢查沒過，先不要交出去')
    sys.exit(0 if results['pass'] else 1)


if __name__ == '__main__':
    main()
