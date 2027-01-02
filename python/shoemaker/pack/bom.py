"""零件表：這雙鞋（一隻腳）由哪些東西做成，各用什麼材料、多大、多重。

一列是一樣東西：鞋面的零件、夾層的硬件、鞋底的每一層、鞋帶、細節。同一份內容寫成兩種檔：
CSV 給試算表打開，JSON 給程式讀。

- **面積**是紙版（淨版）的面積，沒有縫份與損耗；**重量**是體積乘密度的估算（決策紀錄 0024），
  密度沒寫就留空，不用 0 也不用猜的數字。泡棉的重量算在它墊的那一片裡。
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

__all__ = ['Row', 'detail_rows', 'lace_row', 'swatch', 'weigh', 'write_csv', 'write_json']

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
    grams: float | None = None
    """估計的重量（公克）。"""
    note: str = ''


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
"""細節的欄位怎麼寫在說明裡。只列版師要照著做的；位置用的比例在設計檔裡。"""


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


def detail_rows(shoe: Mapping[str, Any], colorway: Mapping[str, Any]) -> list[Row]:
    """每一筆細節一列，照它所在的零件、再照代號排。"""
    names = constants().detail_kinds
    rows = []
    for detail_id, detail in sorted(shoe['details'].items(), key=lambda item: (item[1]['part'], item[0])):
        part = shoe['parts'][detail['part']]
        paint = colorway['details'].get(detail_id, {})
        said = [f'做在 {part.get("name") or detail["part"]}']
        for key, word in DETAIL_WORDS.items():
            if key in detail:
                value = detail[key]
                text = '、'.join(map(_plain, value)) if isinstance(value, list) else _plain(value)
                said.append(f'{word} {text}')
        if 'at' in detail:
            said.append(f'{len(detail["at"])} 個')
        rows.append(
            Row(
                kind='detail',
                label=part.get('label'),
                source=f'details.{detail_id}',
                code=None,
                name=detail.get('name') or names[detail['kind']],
                material=shoe['materials'].get(detail.get('thread'), {}).get('name'),
                color=paint.get('color')
                or (
                    colorway.get('thread', {}).get('color') if detail['kind'] in ('stitch', 'tack') else None
                ),
                swatch=swatch(paint),
                note='；'.join(said),
            )
        )
    return rows


def lace_row(shoe: Mapping[str, Any], colorway: Mapping[str, Any]) -> list[Row]:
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
            note=f'寬 {lace["width"]:g}；長度還沒有算',
        )
    ]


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
