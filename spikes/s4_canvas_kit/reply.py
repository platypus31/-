"""驗證四給設計顧問的說明與回覆單：一頁 A4，直的。

勾選欄照路線圖上驗證四的通過標準一條一條列：圖是不是 1:1 印出來、三條分界線在地圖上畫不畫得出來、
能不能接受這個做法、不接受的話想怎麼畫。其餘的問題是順便問的，不算在通過標準裡。

不設姓名、電話、電子郵件的欄位：回覆單會跟著畫好的圖一起被拍照、轉寄，上面不需要有個人資料。
"""

from __future__ import annotations

from spikes.common.print_pages import GREY, MARGIN, Flow, Page

TITLE = '畫布接受度測試：說明與回覆單（技術驗證四）'
LINES = ('鞋頭片', '鞋眼片', '後跟片')


def reply_page(pages_a3: int, pages_a4: int) -> tuple[Page, float]:
    """回覆單的那一頁，以及排完之後離頁面下緣還有多少公釐。"""
    page = Page('A4', portrait=True)
    left = MARGIN + 4.0
    flow = Flow(page, left, page.height - MARGIN - 2.0, page.width - 2 * left, size=9.6)
    flow.title(TITLE, size=13.0)
    flow.text(
        '我們的製鞋設計工具打算讓設計師「先在楦面地圖上畫線，側面圖當預覽」。'
        '楦面地圖是把鞋楦的外側、內側兩個半面各攤成一張平面的圖：在上面畫的線有確定的位置，程式才算得出每一片的形狀。'
        '想請您用紙筆試一次，告訴我們這樣畫順不順。大約半天，不用電腦。'
    )

    flow.heading('您會拿到的圖')
    flow.text(
        f'canvas-a3.pdf（A3，{pages_a3} 頁）或 canvas-a4.pdf（A4，{pages_a4} 頁，每張圖分左右兩頁，'
        '照接合線與對位記號用膠帶接起來），兩份內容相同，挑印得出來的那一份：'
        '外側、內側楦面地圖各一張，外側、內側側面圖各一張，都是 1:1；最後一頁是縮小的示範。'
    )

    flow.heading('請您做的事')
    steps = (
        '印出來。列印設定選「實際大小」（100%），不要選「符合紙張大小」。'
        '印好先量任何一頁左下角的兩把校正尺，量到的數字填在下面第 1 題。',
        '看示範頁：一雙現成的設計畫在地圖上、也畫在側面圖上，看兩種圖怎麼對應。',
        '在兩張楦面地圖上，用筆畫出您自己設計的三條分界線：鞋頭片、鞋眼片、後跟片。'
        '線畫到前中線或後中線，就到另一張地圖，從同一個刻度數字接著畫。',
        '在兩張側面圖上，對著淡格線把同樣三條線再畫一次，看它在鞋上是不是您要的樣子。'
        '（紙本做不出即時預覽，這一步代替它。）',
        '填下面的回覆單，連同四張畫好的圖交回（拍照或掃描都可以）。',
    )
    for number, step in enumerate(steps, start=1):
        flow.item(f'{number}.', step)

    flow.heading('回覆單')
    flow.item('1.', '圖是不是 1:1 印出來的（通過標準）')
    flow.fields([('橫的校正尺量到', 16.0, 'mm'), ('直的校正尺量到', 16.0, 'mm')])
    flow.choices(['兩把都在 99.5 到 100.5 mm 之間'], remark='備註')
    flow.space(1.6)
    flow.item('2.', '在楦面地圖上畫得出這三條分界線嗎（通過標準）')
    for name in LINES:
        flow.choices(['畫得出來', '畫得出來但不順', '畫不出來'], lead=f'{name}：', remark='備註')
    flow.space(1.6)
    flow.item('3.', '「先在楦面地圖上畫線，側面圖當預覽」這個做法，您能接受嗎（通過標準）')
    flow.choices(['可以接受', '有條件接受（條件請寫在備註）', '不能接受'])
    flow.blank('備註')
    flow.blank('')
    flow.space(1.6)
    flow.item(
        '4.',
        '如果不接受，程式會改成以側面圖直接編輯為主（檔案格式不變）。您比較想在哪一種圖上畫？',
    )
    flow.choices(['楦面地圖', '側面圖', '俯視圖', '都要，看零件'], remark='備註')
    flow.space(1.6)
    flow.item('5.', '其他想請教的（不算在通過標準裡）')
    flow.choices(['看得懂', '要想一下', '看不懂'], lead='線跨過中線、換另一張地圖接著畫：', indent=5.0)
    flow.choices(['有', '普通', '沒有'], lead='側面圖上的淡格線，對判斷線的位置有幫助嗎：', indent=5.0)
    flow.fields([('畫完三條線大約花了', 14.0, '分鐘')])
    flow.blank('最不順的是哪裡（例如鞋頭附近、跨中線、看不出比例）')
    flow.blank('')
    flow.blank('還缺哪些您習慣用的基準線或基準點')
    flow.blank('')
    flow.blank('其他意見')
    flow.blank('')
    flow.space(2.0)
    flow.fields([('填寫日期', 12.0, '年'), ('', 8.0, '月'), ('', 8.0, '日')])
    flow.space(1.6)
    flow.text(
        '這張回覆單不用寫姓名與聯絡方式。圖上的鞋楦是程式算出來的示範外形，不是真實的鞋楦，請不要用來打樣。',
        size=8.0,
        color=GREY,
    )
    return page, flow.finish(MARGIN)
