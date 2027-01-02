"""零件表：這雙鞋（一隻腳）由哪些東西做成，各用什麼材料、多大、多重。

一列是一樣東西：鞋面的零件、夾層的硬件、鞋底的每一層、鞋帶、細節。同一份內容寫成兩種檔：
CSV 給試算表打開，JSON 給程式讀。

- **面積**是紙版（淨版）的面積，沒有縫份與損耗；**重量**是體積乘密度的估算（決策紀錄 0024），
  密度沒寫就留空，不用 0 也不用猜的數字。泡棉的重量算在它墊的那一片裡。
- **長度**是設計線的長度（車線、壓紋線、膠條），和紙版上量到的只差攤平的變形；鞋帶是穿好的部分。**數量**是做出來的孔、鞋眼、網點、套結。
  都由 3D 那一步量好給進來（``Measure``），這裡不算。長度是線走多遠，不是要用多少線。
- 材料沒有寫厚度、用了暫定值的，那一列標明「暫定」。
- **沒有成本**：幅寬、計價單位、損耗率都還沒有欄位，擁有者決定先不做（``docs/ROADMAP.md``）。
"""

import csv
import io
import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Any

from shoemaker.shared import constants

__all__ = ['Measure', 'Row', 'detail_rows', 'lace_row', 'swatch', 'weigh', 'write_csv', 'write_json']

KINDS = {'part': '鞋面零件', 'inner': '夾層', 'sole': '鞋底', 'lace': '鞋帶', 'detail': '細節'}


@dataclass(frozen=True, slots=True)
class Row:
    """零件表的一列。沒有的欄位是 ``None``。"""

    kind: str
    """哪一類：``KINDS`` 的鍵。"""
    label: str | None
    """圖面上的標號。"""
    source: str
    """設計檔裡的哪一個對象。"""
    code: str | None
    """目錄編號。"""
    name: str
    piece: str | None = None
    """紙版的片名；不是片的東西沒有。"""
    layer: int | None = None
    material: str | None = None
    material_class: str | None = None
    color: str | None = None
    swatch: str | None = None
    thickness: float | None = None
    thickness_assumed: bool = False
    padding: float | None = None
    """底下墊的泡棉最厚多厚。"""
    join: str | None = None
    area_cm2: float | None = None
    volume_cm3: float | None = None
    length_mm: float | None = None
    """車線、壓紋線、膠條、鞋帶多長（公釐）。"""
    count: int | None = None
    """孔、鞋眼、網點、套結做了幾個。"""
    grams: float | None = None
    """估計的重量（公克）。"""
    note: str = ''


@dataclass(frozen=True, slots=True)
class Measure:
    """一筆細節量到的數字。沒有的是 ``None``。"""

    length: float | None = None
    count: int | None = None


HEADINGS = {
    'kind': '類別',
    'label': '標號',
    'name': '名稱',
    'code': '目錄編號',
    'piece': '紙版片名',
    'material': '材料',
    'material_class': '材料類別',
    'color': '近似色',
    'swatch': '色號',
    'thickness': '厚度(mm)',
    'thickness_assumed': '厚度暫定',
    'padding': '泡棉(mm)',
    'layer': '層次',
    'join': '做法',
    'area_cm2': '淨版面積(cm²)',
    'volume_cm3': '體積(cm³)',
    'length_mm': '長度(mm)',
    'count': '數量',
    'grams': '估計重量(g)',
    'note': '說明',
    'source': '設計檔裡的代號',
}

DETAIL_WORDS = {
    'edges': '沿著',
    'line': '沿著',
    'on': '在',
    'style': '樣式',
    'inset': '離邊',
    'insets': '離線',
    'margin': '離邊',
    'pitch': '間距',
    'step': '孔距',
    'width': '寬',
    'length': '長',
    'radius': '半徑',
    'radii': '半徑',
    'dots': '半徑',
    'angle': '角度',
    'count': '排數',
    'motif': '花樣',
    'direction': '方向',
}
"""細節的欄位怎麼寫在說明裡。只列版師要照著做的；位置用的比例在設計檔裡。

``inset`` 是例外：沿著零件的邊做的細節量的是「離邊」，沿著基準線做的（套結）量的是「離線」，
見 ``detail_rows``。
"""

DETAIL_SAID_ANOTHER_WAY = frozenset({'at', 'clear', 'frame'})
"""說法不是「名稱加數字」的欄位：鞋眼的 ``at`` 寫成幾個、花樣的 ``clear`` 與 ``frame`` 各寫成一句。"""

DETAIL_UNSAID = frozenset({'kind', 'part', 'name', 'group', 'thread', 'from', 'to', 't', 'box'})
"""刻意不寫進說明的欄位：種類、名稱、所在零件、用線在零件表各有自己的一格；
位置用的比例與印刷的框（``from``、``to``、``t``、``box``）要對著鞋楦才有意義，留在設計檔裡。

細節「只列在零件表」的期間，這裡漏寫一個欄位，成品包裡就沒有別的地方看得到它。
所以每個欄位都要在這三張表的其中一張（``python/tests/test_pack_build.py`` 會對形狀定義檢查）。
"""


WORDS = {
    'straight': '直線車縫',
    'zigzag': '人字車',
    'diamond': '菱格',
    'halftone': '網點',
    'across': '垂直',
    'along': '順著',
    'lateral': '外側',
    'medial': '內側',
    'front-center': '前中線',
    'back-center': '後中線',
    'feather-lateral': '外側楦底線',
    'feather-medial': '內側楦底線',
}
"""細節裡用代號寫的選項，換成給人看的說法。"""


def detail_rows(
    shoe: Mapping[str, Any], colorway: Mapping[str, Any], measures: Mapping[str, Measure] | None = None
) -> list[Row]:
    """每一筆細節一列，照它所在的零件、再照代號排。做不出來的細節沒有量到的數字，那兩格留空。"""
    measures = measures or {}
    names = constants().detail_kinds
    rows = []
    for detail_id, detail in sorted(shoe['details'].items(), key=lambda item: (item[1]['part'], item[0])):
        part = shoe['parts'][detail['part']]
        paint = colorway['details'].get(detail_id, {})
        if not paint.get('color') and not paint.get('swatch') and detail['kind'] in ('stitch', 'tack'):
            # 沒有另外指定的車線與套結用配色方案的線色。近似色與色號是一組：
            # 細節自己寫了其中一個就不再補另一個，不然同一列的兩格說的會是兩種線
            paint = colorway.get('thread', {})
        said = [f'做在 {part.get("name") or detail["part"]}']
        for key, word in DETAIL_WORDS.items():
            if key in detail:
                value = detail[key]
                text = '、'.join(map(_plain, value)) if isinstance(value, list) else _plain(value)
                # 沿著基準線做的細節（套結），inset 是離那條線多遠，不是離零件的邊
                said.append(f'{"離線" if key == "inset" and "line" in detail else word} {text}')
        if 'at' in detail:
            said.append(f'{len(detail["at"])} 個')
        if 'clear' in detail:
            clear = detail['clear']
            said.append(f'離 {"、".join(clear["edges"])} {_plain(clear["distance"])} 以內不鋪')
        if detail.get('frame'):
            said.append('外緣加一圈框線')
        rows.append(
            Row(
                kind='detail',
                label=part.get('label'),
                source=f'details.{detail_id}',
                code=None,
                name=detail.get('name') or names[detail['kind']],
                material=shoe['materials'].get(detail.get('thread'), {}).get('name'),
                color=paint.get('color'),
                swatch=swatch(paint),
                length_mm=_tenth(measures.get(detail_id, Measure()).length),
                count=measures.get(detail_id, Measure()).count,
                note='；'.join(said),
            )
        )
    return rows


def lace_row(shoe: Mapping[str, Any], colorway: Mapping[str, Any], length: float | None = None) -> list[Row]:
    """鞋帶那一列。``length`` 是穿好的部分多長；鞋帶做不出來時是 ``None``。"""
    lace = shoe.get('lace')
    if lace is None:
        return []
    material = shoe['materials'].get(lace.get('material'), {})
    paint = colorway.get('lace', {})
    return [
        Row(
            kind='lace',
            label=None,
            source='lace',
            code='AC-001',
            name='鞋帶',
            material=material.get('name'),
            material_class=material.get('class'),
            color=paint.get('color'),
            swatch=swatch(paint),
            thickness=lace['thickness'],
            length_mm=_tenth(length),
            note=f'寬 {lace["width"]:g}；'
            + (
                '長度算不出來'
                if length is None
                else '長度是穿好的部分，不含打結、兩端留的長度、鞋眼片底下的一段與鞋帶頭'
            ),
        )
    ]


def _tenth(length: float | None) -> float | None:
    return None if length is None else round(length, 1)


def swatch(paint: Mapping[str, Any]) -> str | None:
    """色號寫成一格：色彩系統加號碼。"""
    found = paint.get('swatch')
    return f'{found["system"]} {found["code"]}' if found else None


def _plain(value: object) -> str:
    return f'{value:g}' if isinstance(value, int | float) else WORDS.get(str(value), str(value))


def weigh(rows: Sequence[Row]) -> tuple[float, list[str]]:
    """估得出來的重量加起來（公克），以及哪些東西估不出來。只看有體積的，細節與鞋帶不算在內。"""
    solid = [row for row in rows if row.volume_cm3 is not None]
    return (
        round(sum(row.grams or 0 for row in solid), 1),
        [row.source for row in solid if row.grams is None],
    )


def write_json(rows: Sequence[Row]) -> bytes:
    known, missing = weigh(rows)
    document = {
        'format': 'shoemaker.bom',
        'version': 0,
        'about': '一隻腳的零件表。grams 是估算；面積是淨版，沒有縫份與損耗。',
        'grams_known': known,
        'grams_missing': missing,
        'rows': [asdict(row) for row in rows],
    }
    return (json.dumps(document, ensure_ascii=False, indent=2) + '\n').encode()


def write_csv(rows: Sequence[Row]) -> bytes:
    """給試算表用。開頭有編碼的記號，Excel 才不會把中文讀成亂碼。"""
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(HEADINGS.values())
    for row in rows:
        values = asdict(row) | {'kind': KINDS[row.kind]}
        writer.writerow([_cell(values[key]) for key in HEADINGS])
    return stream.getvalue().encode('utf-8-sig')


def _cell(value: object) -> str:
    if value is None or value is False:
        return ''
    if value is True:
        return '是'
    if isinstance(value, str) and value[:1] in ('=', '+', '-', '@', '\t', '\r'):
        # 名稱是別人寫的文字；這幾個字開頭的格子會被試算表當成公式執行
        return f"'{value}"
    return _plain(value)
