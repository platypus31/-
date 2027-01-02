"""驗證五的兩份 PDF：和 DXF 同樣內容的 1:1 紙版，以及給版師的說明與檢查單。

紙版的 PDF 畫的就是寫進 DXF 的那一份資料（`dxf.Pattern`），不另外算一次。
檢查單的勾選欄照路線圖上驗證五的通過標準一條一條列；不設姓名、電話、電子郵件的欄位。
"""

from __future__ import annotations

from spikes.common.print_pages import GREY, INK, MARGIN, Canvas, Flow, Page, text_width, tiles
from spikes.s5_dxf_roundtrip.dxf import (
    CALIBRATION_MM,
    FILES,
    LAYERS,
    UNITS_EN,
    UNITS_ZH,
    WARNING_EN,
    WARNING_ZH,
    Pattern,
    block_notes,
    closed_length,
)

PDF = 'patterns-a4.pdf'
CHECKLIST = 'checklist.pdf'
PDF_TITLE = '紙版 1:1（流程示範，不可直接打樣）'
CHECKLIST_TITLE = '版房檔案往返測試：說明與檢查單（技術驗證五）'
# 圖層在 PDF 上怎麼畫：顏色、線寬（公釐）、虛線。DXF 裡只分圖層與顏色，線型都是實線
STYLES: dict[str, tuple[str, float, tuple[float, ...] | None]] = {
    'CUT': (INK, 0.35, None),
    'STITCH': ('#1f6fa8', 0.2, (2.0, 1.0)),
    'NOTCH': ('#c8442b', 0.35, None),
    'CALIB': ('#7a3fa0', 0.3, None),
}
SQUARE_AT = (36.0, 84.0)  # 校正方塊的左下角在第 1 頁的哪裡（公釐）
ABOUT = '紙版是在程式算的示範鞋楦上攤平的淨版，不含縫份，只供流程示範，不可直接打樣。'


def square_sides() -> list[tuple[float, float, float, float]]:
    """校正方塊的四條邊（第 1 頁上的座標）。一條一條分開畫，讀回 PDF 時每條邊各量一次。"""
    x, y = SQUARE_AT
    side = CALIBRATION_MM
    corners = [(x, y), (x + side, y), (x + side, y + side), (x, y + side)]
    return [(*corners[index], *corners[(index + 1) % 4]) for index in range(4)]


def _cover(patterns: list[Pattern], total: int) -> Page:
    """第 1 頁：警語、校正方塊、圖層的圖例、零件清單。"""
    page = Page('A4')
    page.header(PDF_TITLE, f'第 1／{total} 頁')
    page.calibration(
        [
            '這一頁的方塊與兩把尺都是實際大小。方塊是給版房量的：四邊都應該是 100.0 mm，誤差 0.5 mm 以內。',
            ABOUT,
        ]
    )
    color, width, _ = STYLES['CALIB']
    for x0, y0, x1, y1 in square_sides():
        page.canvas.line([(x0, y0), (x1, y1)], width=width, color=color)
    x, y = SQUARE_AT
    page.canvas.text(x + 4.0, y + 4.0, '校正方塊 100 × 100 mm', size=9)
    page.canvas.text(x + 4.0, y + CALIBRATION_MM - 8.0, '橫、直兩邊各量一次', size=8, color=GREY)

    left = x + CALIBRATION_MM + 12.0
    flow = Flow(page, left, page.height - MARGIN - 11.0, page.width - MARGIN - left, size=8.6)
    flow.text(WARNING_ZH + UNITS_ZH, size=10.0)
    flow.text(f'{WARNING_EN} {UNITS_EN}', size=7.6, color=GREY)
    flow.heading('圖層（DXF 裡的名稱，兩種版本相同）')
    for name, _, zh, _ in LAYERS:
        flow.space(4.6)
        if name in STYLES:
            color, width, dash = STYLES[name]
            page.canvas.line(
                [(left, flow.y + 1.0), (left + 9.0, flow.y + 1.0)], width=width, color=color, dash=dash
            )
        else:
            page.canvas.text(left + 4.5, flow.y, '字', size=8.6, color=GREY, ha='center')
        page.canvas.text(left + 12.0, flow.y, name, size=8.6)
        page.canvas.text(left + 30.0, flow.y, zh, size=8.6)
    flow.heading('零件（每片是一個獨立的圖塊）')
    columns = (0.0, 10.0, 26.0, 50.0, 96.0)
    flow.space(4.6)
    for offset, text in zip(
        columns, ('編號', '代號', '名稱', '圖塊名稱', '寬 × 高，周長（mm）'), strict=True
    ):
        page.canvas.text(left + offset, flow.y, text, size=7.6, color=GREY)
    for pattern in patterns:
        flow.space(4.6)
        width, height = pattern.size
        row = (
            pattern.number,
            pattern.code,
            pattern.name_zh,
            pattern.block,
            f'{width:.1f} × {height:.1f}，{closed_length(pattern.outline):.1f}',
        )
        for offset, text in zip(columns, row, strict=True):
            page.canvas.text(left + offset, flow.y, text, size=7.8 if offset == 50.0 else 8.6)
    flow.finish(MARGIN + 19.0)
    return page


def draw_pattern(canvas: Canvas, pattern: Pattern) -> None:
    """一片紙版：裁切線、車線參考、對位記號、文字。位置和 DXF 的圖塊一樣。"""
    color, width, dash = STYLES['CUT']
    canvas.line(pattern.outline, width=width, color=color, dash=dash, closed=True)
    color, width, dash = STYLES['STITCH']
    for ring in pattern.stitch:
        canvas.line(ring, width=width, color=color, dash=dash, closed=True, z=2.5)
    color, width, dash = STYLES['NOTCH']
    for notch in pattern.notches:
        canvas.line(notch, width=width, color=color, z=3.5)
    for note in block_notes(pattern):
        canvas.text(note.at[0], note.at[1], note.text, size=note.height * 2.0)  # 字高 4 mm 大約是 8 點的字


def pattern_pages(patterns: list[Pattern]) -> tuple[list[Page], list[dict[str, object]]]:
    """整份紙版的 PDF：第 1 頁是說明與校正方塊，之後每片一頁（放不下會切成左右幾頁）。"""
    area = Page('A4').area
    plans = []
    for pattern in patterns:
        width, height = pattern.size
        reach = max(
            width, *(note.at[0] + text_width(note.text, note.height * 2.0) for note in block_notes(pattern))
        )
        plans.append((pattern, tiles((-6.0, -20.0, reach + 6.0, height + 6.0), area)))
    total = 1 + sum(len(parts) for _, parts in plans)
    pages = [_cover(patterns, total)]
    placed: list[dict[str, object]] = []
    for pattern, parts in plans:
        for tile in parts:
            page = Page('A4')
            part = '' if tile.count == 1 else f'　第 {tile.index + 1}／{tile.count} 張（由左到右接起來）'
            page.header(
                f'{pattern.number}　{pattern.name_zh}　{pattern.code}　1:1{part}',
                f'第 {len(pages) + 1}／{total} 頁',
            )
            page.calibration(
                [
                    '黑線是裁切線（淨版），藍色虛線是車線參考，紅色短線是前、後中線的對位記號。' + ABOUT,
                ]
            )
            canvas = page.place(tile)
            draw_pattern(canvas, pattern)
            page.seam(canvas, tile)
            placed.append({'piece': pattern.number, 'page': len(pages) + 1, 'sheets': tile.count})
            pages.append(page)
    return pages, placed


def checklist_page(pdf_pages: int) -> tuple[Page, float]:
    """給版師的說明與檢查單，以及排完之後離頁面下緣還有多少公釐。"""
    page = Page('A4', portrait=True)
    left = MARGIN + 4.0
    flow = Flow(page, left, page.height - MARGIN - 2.0, page.width - 2 * left, size=9.4)
    flow.title(CHECKLIST_TITLE, size=13.0)
    flow.text(
        '我們的製鞋設計工具之後會把紙版輸出成 DXF 與 PDF 交給版房。想請您用平常的 CAD 打開這幾個檔、量幾個地方，'
        '告訴我們讀不讀得進去、比例對不對、看不看得懂。大約 30 分鐘。'
    )
    flow.text(
        '請注意：' + ABOUT,
    )

    flow.heading('您會拿到的檔')
    flow.item('－', f'{FILES["R2010"]}：請先試這個。較新的格式，檔裡註明單位是 mm。', indent=4.0)
    flow.item(
        '－',
        f'{FILES["R12"]}：上面那個讀不進來再試這個。最舊、最通用的格式；檔裡沒有「單位」的欄位，'
        '中文在有些軟體會顯示成 \\U+978B 這樣的代碼（可以把 TEXT_ZH 圖層關掉，英數的文字都在 TEXT 圖層）。',
        indent=4.0,
    )
    flow.item(
        '－', f'{PDF}：同樣內容的 1:1 列印檔，A4，{pdf_pages} 頁。第 1 頁有校正方塊與圖層說明。', indent=4.0
    )
    flow.text(
        '圖層：'
        + '；'.join(f'{name} {zh.split("（")[0].split("：")[-1].split("。")[0]}' for name, _, zh, _ in LAYERS)
        + '。',
        size=8.0,
        color=GREY,
    )

    flow.heading('請您做的事')
    steps = (
        f'用平常的 CAD 開 {FILES["R2010"]}。匯入時不要改比例；軟體問單位就選 mm。',
        '量左下角的校正方塊：橫邊與直邊各量一次。',
        '點任何一片零件，看它是不是自己一塊（整片可以一起搬，不會連到別片，也不是散開的線段）。',
        '看圖層清單與圖上的文字：分得出裁切線、車線參考、對位記號嗎？編號與名稱讀得出來嗎？',
        f'把 {PDF} 的第 1 頁印出來（選「實際大小」），用尺量校正方塊的橫邊與直邊。',
        f'第 1 步讀不進來的話，改用 {FILES["R12"]} 重做第 1 到 4 步，並在備註寫明。',
    )
    for number, step in enumerate(steps, start=1):
        flow.item(f'{number}.', step)

    flow.heading('檢查單')
    flow.choices([FILES['R2010'], FILES['R12']], lead='這張單子填的是哪個檔：', indent=0.0)
    flow.space(1.2)
    flow.item('1.', 'DXF 開得起來，不用手動縮放（通過標準）')
    flow.choices(['是', '要手動縮放', '讀不進來'], remark='備註（倍率、錯誤訊息）')
    flow.space(1.4)
    flow.item('2.', '100 mm 校正方塊量到 100 mm（通過標準）')
    flow.fields([('橫邊', 16.0, 'mm'), ('直邊', 16.0, 'mm'), ('備註', 60.0, '')])
    flow.space(1.4)
    flow.item('3.', '每片是獨立圖塊（通過標準）')
    flow.choices(['是，四片各自一塊', '散成線段', '全部連成一塊'], remark='備註')
    flow.space(1.4)
    flow.item('4.', '圖層看得懂（通過標準）')
    flow.choices(['看得懂', '名稱看得到，但分不出用途', '圖層不見了或被合併'], remark='備註')
    flow.space(1.4)
    flow.item('5.', '文字看得懂（通過標準）')
    flow.choices(['正常', '位置或大小跑掉', '沒顯示'], lead='英數的文字：')
    flow.choices(['正常', '顯示成代碼', '亂碼', '沒顯示'], lead='中文：', remark='備註')
    flow.space(1.4)
    flow.item('6.', 'PDF 印出後，方塊實量誤差在 0.5 mm 內（通過標準）')
    flow.fields([('橫邊', 16.0, 'mm'), ('直邊', 16.0, 'mm'), ('用什麼印的', 56.0, '')])
    flow.space(1.2)
    flow.item('7.', '順便請教（不算在通過標準裡）')
    flow.blank('平常用的 CAD 與版本')
    flow.blank('輸出設備（切割機、繪圖機、印表機）')
    flow.choices(['DXF（舊格式 R12）', 'DXF（較新的格式）', 'PDF', '其他'], lead='想收哪種檔：', remark='')
    flow.blank('對 DXF 有沒有指定的規格、圖層名稱或顏色')
    flow.blank('檔裡還想看到什麼（縫份、取跳、刀口、布紋方向……）')
    flow.blank('')
    flow.space(1.6)
    flow.fields([('填寫日期', 12.0, '年'), ('', 8.0, '月'), ('', 8.0, '日')])
    flow.space(0.8)
    flow.text('這張檢查單不用寫姓名與聯絡方式。', size=8.0, color=GREY)
    return page, flow.finish(MARGIN)
