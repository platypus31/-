"""公開素材包的卡片寫法：名稱與說明裡可以機械判斷的格式規則。

規則的內容與來由見 ``docs/spec/library.md`` 的「卡片的寫法」。這裡只看字面：
標點、空格、長度、不該出現在名稱裡的字。一張卡片是不是在講某一雙特定的鞋、
是不是行銷話術，程式判斷不了，那一部分是審稿的原則，不在這裡。

每個函式回傳問題的清單（沒有問題是空的）。訊息說出違反哪一條、怎麼改；
是哪一張卡片由呼叫的一方（``shoemaker.library.check``）加在前面。
"""

import re

# 說明的長度。規格建議大約 20 到 80 個字；檢查留一點餘裕，只擋明顯太短或太長的。
SUMMARY_MIN = 12
SUMMARY_MAX = 100
SUMMARY_SENTENCES = 2

_CJK = '\u3400-\u4dbf\u4e00-\u9fff'
_JOINERS = '+＋/／*＊×、&＆'
_HALF_WIDTH = '()[],;:!?'
_FULL_WIDTH = str.maketrans(_HALF_WIDTH, '（）［］，；：！？')
# 標誌與商標的字眼。名稱裡出現，表示這張卡片講的是識別標誌，或是照某一家的樣本寫的。
_MARK = re.compile('logo|標誌|商標|識別|品牌', re.IGNORECASE)
_SIZE = re.compile(r'\d+(?:\.\d+)?\s*(?:mm|cm|公釐|公分|毫米|厘米|英吋|吋|度)', re.IGNORECASE)
_YEAR = re.compile(r'(?<![0-9A-Za-z])(?:19|20)\d\d(?![0-9A-Za-z])|年度')
# 連著兩個以上的小寫字母就是英文單字；大寫的縮寫（TPU、EVA、ePTFE）不算。
_ENGLISH = re.compile(r'[A-Za-z]*[a-z]{2,}[A-Za-z]*')
_UNSPACED = re.compile(f'[{_CJK}][A-Za-z0-9]|[A-Za-z0-9][{_CJK}]')
_UNIT_UNSPACED = re.compile(r'\d(?:mm|cm|kg|g)(?![A-Za-z])', re.IGNORECASE)


def _quoted(found: list[str]) -> str:
    return ''.join(f'「{text}」' for text in dict.fromkeys(found))


def _spacing(label: str, text: str) -> list[str]:
    found = _UNSPACED.findall(text)
    if not found:
        return []
    fixed = ' '.join(found[0])
    return [f'{label}的中文與英數之間要留一個半形空格（「{found[0]}」要寫成「{fixed}」）']


def name_problems(name: str, *, about_a_mark: bool = False) -> list[str]:
    """名稱的問題。``about_a_mark`` 是 ``excluded`` 的名稱：它本來就在說明不收的是哪一個標誌，所以不擋標誌的字眼。"""
    problems: list[str] = []
    joiners = [char for char in name if char in _JOINERS]
    if joiners:
        problems.append(
            f'名稱裡有{_quoted(joiners)}。一張卡片只寫一件事：本來就成對的兩件事用「與」連接，'
            '否則只留主要的那一件，另一件寫進說明'
        )
    half_width = [char for char in name if char in _HALF_WIDTH]
    if half_width:
        problems.append(
            f'名稱裡有半形的標點{_quoted(half_width)}，請改用全形的{_quoted([c.translate(_FULL_WIDTH) for c in half_width])}'
        )
    rest = name
    if not about_a_mark:
        marks = _MARK.findall(name)
        if marks:
            problems.append(
                f'名稱裡有{_quoted(marks)}。公開的素材包不收標誌與商標；'
                '如果這張卡片講的是做法，請寫成通用的說法（例如「圖案」「小標籤」）'
            )
        rest = _MARK.sub(' ', rest)
    sizes = _SIZE.findall(name)
    if sizes:
        problems.append(f'名稱裡有尺寸或規格{_quoted(sizes)}。名稱只寫它是什麼，數字寫進說明或 measured')
    rest = _SIZE.sub(' ', rest)
    years = _YEAR.findall(name)
    if years:
        problems.append(f'名稱裡有{_quoted(years)}。名稱不寫年份；流行的年份寫在 style.years')
    english = _ENGLISH.findall(rest)
    if english:
        problems.append(
            f'名稱裡有英文{_quoted(english)}。名稱只寫中文，英文名稱寫在 name.en；'
            '必要的縮寫用大寫（例如 TPU、EVA）'
        )
    # 上面已經指出來的字（標誌、尺寸）不再多報一次空格的問題：把那個字拿掉，這一條自然就過了
    problems.extend(_spacing('名稱', rest))
    return problems


def summary_problems(summary: str) -> list[str]:
    """說明的問題。"""
    problems: list[str] = []
    if not summary.endswith('。'):
        problems.append('說明要以句號「。」結尾')
    half_width = [char for char in summary if char in _HALF_WIDTH]
    if half_width:
        problems.append(
            f'說明裡有半形的標點{_quoted(half_width)}，請改用全形的{_quoted([c.translate(_FULL_WIDTH) for c in half_width])}'
        )
    length = len(summary)
    if not SUMMARY_MIN <= length <= SUMMARY_MAX:
        problems.append(
            f'說明有 {length} 個字，{"太短" if length < SUMMARY_MIN else "太長"}了'
            f'（要在 {SUMMARY_MIN} 到 {SUMMARY_MAX} 個字之間）。第一句寫是什麼、怎麼做，第二句寫為了什麼'
        )
    sentences = summary.count('。')
    if sentences > SUMMARY_SENTENCES:
        problems.append(f'說明有 {sentences} 句，請收成一到兩句：第一句寫是什麼、怎麼做，第二句寫為了什麼')
    problems.extend(_spacing('說明', summary))
    units = _UNIT_UNSPACED.findall(summary)
    if units:
        fixed = f'{units[0][0]} {units[0][1:]}'
        problems.append(f'說明裡的數字與單位之間要空一格（「{units[0]}」要寫成「{fixed}」）')
    return problems
