"""從一份設計檔做出成品包：``shoemaker pack``。

先看做不做得出來（``preflight``），再組裝、攤平，最後寫成檔案。每個檔的內容都在記憶體裡準備好才一次寫出去，
所以不會留下做到一半的成品包。成品包裡有什麼，見 ``docs/spec/pack.md``。

**同樣的輸入得到逐位元組相同的檔**（同一台機器、同一組函式庫版本）：沒有寫檔的時間，日期由呼叫端給；
順序都照代號排，不靠字典或集合剛好的順序。換一台機器，座標可能差在捨入的最後一位。
"""

import json
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, replace
from typing import Any

import numpy as np

from shoemaker import __version__
from shoemaker.assemble.inner import inner_part
from shoemaker.assemble.lace import Lace, lace
from shoemaker.assemble.sheet import Solid, thicken
from shoemaker.assemble.stack import Assembly
from shoemaker.assemble.trim import Trim, trim
from shoemaker.catalog import CatalogFiles
from shoemaker.errors import CodedError
from shoemaker.last import content_hash
from shoemaker.last.charts import LastCharts
from shoemaker.mesh import Floats, Ints, vertex_normals
from shoemaker.pack.bom import Measure, Row, detail_rows, lace_row, swatch, weigh, write_csv, write_json
from shoemaker.pack.dxf import VERSIONS, write_dxf
from shoemaker.pack.glb import DEFAULT_COLOR, Body, write_glb
from shoemaker.pack.lettering import MISSING
from shoemaker.pack.marks import Marker
from shoemaker.pack.patterns import Piece, inner_piece, part_piece
from shoemaker.pack.pdf import write_pdf
from shoemaker.pack.preflight import Preflight, preflight
from shoemaker.shared import constants
from shoemaker.shoe.details import DetailMarks, HoleMark, design_marks, detail_marks
from shoemaker.shoe.regions import part_regions
from shoemaker.shoe.space import LastSpace
from shoemaker.sole.package import SoleLayer, SolePackage

__all__ = ['MANIFEST', 'NOTICE', 'SIDES', 'Pack', 'Report', 'build_pack', 'names_by_side']

type Report = Callable[[str, int, int], None]
"""做到哪裡了：現在在做什麼、第幾步、一共幾步。算一份要十幾秒的地方（網頁）用它讓人知道還在動。"""

MANIFEST = 'manifest.json'
NOTICE = '流程示範，不可直接打樣：紙版是淨版，沒有縫份、搭接量與結幫的加量，也沒有扣掉底下各片的厚度。'
STAMPS = (
    'NET PATTERN - NO SEAM, LAP OR LASTING ALLOWANCE',
    'WORKFLOW DEMO - NOT FOR SAMPLING OR PRODUCTION',
    'FACE UP = SIDE AWAY FROM THE LAST - MIRROR EVERY PIECE FOR THE OTHER FOOT',
)
"""印在 DXF 上的說明，只用英數：舊的版房軟體不一定有中文字型。"""
PDF_NOTES = (
    '淨版：沒有縫份、搭接量與結幫的加量，也沒有扣掉底下各片的厚度　NET PATTERN - NO ALLOWANCES',
    '流程示範，不可直接打樣或裁切　WORKFLOW DEMO - NOT FOR SAMPLING OR PRODUCTION',
    '朝上的是離開鞋楦的那一面；另一腳把每一片翻面（鏡射）　FACE UP = AWAY FROM THE LAST - MIRROR FOR THE OTHER FOOT',
)
"""印在 PDF 每一頁上的說明。英文留一句短的：紙版可能轉給看不懂中文的工廠。"""

HOLE_COLOR = '#16181a'
"""沒有切成真的洞的孔，貼上去的圓片用這個顏色。"""
PRESSED = 0.72
"""壓紋的細帶是零件的顏色暗到幾成：壓下去的地方照不到光。"""

FACE_UP = 'away-from-last'
"""紙版朝上的是哪一面：離開鞋楦的那一面。鞋面的零件是鞋子的外面，中底板是貼大底的那一面。
攤平只旋轉與平移、不鏡射（``pack/patterns.py``），所以每一片都一樣。"""
FEET = {'left': ('LEFT', '左腳', '右腳'), 'right': ('RIGHT', '右腳', '左腳')}
"""哪一腳的說法：印在紙版上的英文、這一腳與另一腳的中文。"""


@dataclass(frozen=True, slots=True)
class Pack:
    """做出來的成品包。"""

    checked: Preflight
    """製成前與製成中看到的事，以及補上的暫定值。"""
    files: dict[str, bytes]
    """相對路徑對內容。有「錯誤」時是空的。"""


@dataclass(frozen=True, slots=True)
class _Made:
    """做好的一樣東西，各種輸出都從這裡拿。"""

    row: Row
    body: Body
    piece: Piece | None = None


def build_pack(
    shoe: dict[str, Any],
    last: LastCharts,
    catalog: CatalogFiles,
    *,
    source: bytes,
    source_name: str,
    sole: SolePackage | None = None,
    colorway: str | None = None,
    date: str | None = None,
    report: Report = lambda _doing, _step, _steps: None,
) -> Pack:
    """做出成品包的每一個檔。``shoe`` 是讀好的設計檔，``source`` 是它原本的位元組（算指紋用）。

    設計有問題時不丟例外：``Pack.checked`` 有每一項，``Pack.files`` 是空的。
    ``report`` 在每一步開始之前叫一次，不影響結果。
    """
    report('檢查設計', 0, 0)
    checked = preflight(shoe, last, catalog, sole=sole, colorway=colorway)
    if not checked.ok:
        return Pack(checked, {})

    def work() -> tuple[_Workshop, list[_Made]]:
        shop = _Workshop(shoe, last, catalog, checked)
        return shop, shop.everything(report)

    done = checked.attempt(work)
    if done is None or not checked.ok:
        return Pack(checked, {})
    shop, made = done
    rows = [item.row for item in made]
    known, unknown = weigh(rows)
    if unknown:
        checked.warn('weight-unknown', '', f'沒有密度，估不出重量：{"、".join(unknown)}')
    chosen = _colorway(shoe, checked)
    laced = lace_row(shoe, chosen, shop.lace.length if shop.lace else None)
    detailed = detail_rows(shoe, chosen, shop.measures())
    rows += laced + detailed
    bodies = [item.body for item in made] + shop.trimmings(detailed, laced)
    pieces = [item.piece for item in made if item.piece is not None]
    title = f'{shoe["id"]} r{shoe["revision"]} {checked.colorway or ""}'.rstrip()
    title += f' - {_foot_stamp(last)}'
    names = {item.row.source: item.row.name for item in made}

    def write() -> dict[str, bytes]:
        files = {
            f'patterns/net-{version.lower()}.dxf': write_dxf(
                pieces, version, names=names, notes=[title, *STAMPS]
            )
            for version in VERSIONS
        }
        pdf = write_pdf(pieces, title=title, names=names, notes=PDF_NOTES)
        files['patterns/net.pdf'] = pdf.data
        for source, lost in pdf.missing.items():
            listed = '、'.join(f'「{char}」（U+{ord(char):04X}）' for char in lost)
            checked.warn(
                'pdf-glyph-missing',
                source,
                f'字型裡沒有這些字：{listed}，紙版 PDF 上印成「{MISSING}」；零件表與其他檔不受影響',
            )
        files['3d/shoe.glb'] = write_glb(bodies)
        files['bom.csv'] = write_csv(rows)
        files['bom.json'] = write_json(rows)
        files['flatten-report.json'] = _json(_flatten_report(pieces))
        return files

    report('寫出紙版、3D 與零件表', 0, 0)
    files = checked.attempt(write)
    if files is None:
        return Pack(checked, {})
    files['findings.json'] = _json(
        {
            'format': 'shoemaker.findings',
            'version': 0,
            'findings': [asdict(finding) for finding in checked.findings],
            'assumptions': [asdict(assumption) for assumption in checked.assumptions],
        }
    )
    files['README.txt'] = _readme(shoe, last, checked, len(pieces), known, unknown)
    files[MANIFEST] = _json(
        {
            'format': 'shoemaker.pack',
            'version': 0,
            'notice': NOTICE,
            'shoe': {
                'file': source_name,
                'id': shoe['id'],
                'name': shoe['name'],
                'revision': shoe['revision'],
                'hash': content_hash(source),
            },
            'colorway': checked.colorway,
            'last': {'id': last.last_id, 'hash': last.fingerprint},
            'patterns': {'foot': last.foot, 'size': last.size, 'face_up': FACE_UP},
            'sole': {'id': sole.sole_id, 'hash': sole.fingerprint} if sole is not None else None,
            'catalog': catalog.manifest['version'],
            'program': __version__,
            'date': date,
            'assumptions': len(checked.assumptions),
            'outputs': [
                {'path': path, 'hash': content_hash(data), 'bytes': len(data)}
                for path, data in sorted(files.items())
            ],
        }
    )
    return Pack(checked, files)


SIDES = {'lateral': '外側', 'medial': '內側'}
"""只在鞋楦一側的零件，名稱後面加的字。鍵是楦面地圖的名稱。"""


def names_by_side(names: Mapping[str, str], sides: Mapping[str, tuple[str, ...]]) -> dict[str, str]:
    """同名的零件分內外側：名稱相同、而且只在鞋楦一側的，名稱後面加上（外側）或（內側）。

    左右成對的零件（擋泥片、反光片）在設計檔裡常常同名，紙版上只看名稱分不出是哪一側。
    哪一側看的是零件實際畫在哪一張楦面地圖上（``sides``），不看代號怎麼取。
    跨過中線的、名稱本來就不重複的不加。回傳只有改過的那幾個。
    """
    shared = {name for name in names.values() if list(names.values()).count(name) > 1}
    return {
        source: f'{name}（{SIDES[on[0]]}）'
        for source, name in names.items()
        if name in shared and len(on := sides.get(source, ())) == 1 and on[0] in SIDES
    }


def _colorway(shoe: Mapping[str, Any], checked: Preflight) -> Mapping[str, Any]:
    empty: Mapping[str, Any] = {'assign': {}, 'details': {}, 'sole': {}}
    return empty if checked.colorway is None else shoe['colorways'][checked.colorway]


class _Workshop:
    """把設計的每一樣東西做出來。一樣做不出來就記一筆錯誤，其他的繼續做，一次看得到全部的問題。"""

    def __init__(
        self, shoe: dict[str, Any], last: LastCharts, catalog: CatalogFiles, checked: Preflight
    ) -> None:
        self.shoe = shoe
        self.checked = checked
        self.space = LastSpace(last, shoe)
        self.colorway = _colorway(shoe, checked)
        self.assumed = {assumption.at for assumption in checked.assumptions}
        self.components = {entry['code']: entry for entry in catalog.components['components']}
        self.details: dict[str, DetailMarks] = {}
        self.trims: dict[str, Trim] = {}
        self.lace: Lace | None = None

    def everything(self, report: Report) -> list[_Made]:
        if self.shoe['details']:
            report('算車線與孔的位置', 0, 0)
            self.details = self._details()
        holes: dict[str, list[HoleMark]] = {}
        for marks in self.details.values():
            holes.setdefault(marks.part, []).extend(marks.holes)
        self.assembly = Assembly(self.space, self.checked.thickness, holes)
        self.marker = Marker(self.space, self.details, self.assembly.regions)
        steps: list[tuple[str, Callable[[], _Made]]] = []
        for part_id in sorted(self.shoe['parts'], key=self._order):
            name = self.shoe['parts'][part_id].get('name') or part_id
            steps.append((name, lambda part_id=part_id: self._part(part_id)))  # type: ignore[misc]
        for code in self.checked.inner:
            steps.append((self.components[code]['zh'], lambda code=code: self._inner(code)))  # type: ignore[misc]
        for layer in self.checked.sole:
            steps.append((layer.name, lambda layer=layer: self._sole(layer)))  # type: ignore[misc]
        made = []
        for index, (name, step) in enumerate(steps, start=1):
            report(f'做零件：{name}', index, len(steps))
            one = self.checked.attempt(step)
            if one is not None:
                made.append(one)
        if self.checked.ok and (self.details or 'lace' in self.shoe):
            report('做細節與鞋帶的 3D', 0, 0)
            self._trim()
            self._lace()
        return self._named_by_side(made)

    def _trim(self) -> None:
        """每一筆細節的 3D。做不出來的記一則警告：少的是表面的裝飾，不擋紙版與零件。"""
        for detail_id, marks in self.details.items():
            at = f'details.{detail_id}'
            try:
                made = trim(self.assembly, marks, self.shoe['details'][detail_id])
            except CodedError as error:
                self.checked.warn(
                    'detail-not-in-3d',
                    at,
                    f'這一筆細節做不成 3D，只畫在紙版上：{error.message}［{error.code}］',
                )
                continue
            self.trims[detail_id] = made
            if made.uncut:
                shown = '只有外面那一圈環' if marks.kind == 'eyelets' else '貼一個深色的圓片示意'
                self.checked.warn(
                    'detail-hole-not-cut',
                    at,
                    f'有 {made.uncut} 個孔離零件的邊、中線或別的孔太近，3D 沒有切成真的洞，{shown}；紙版照畫',
                )

    def _lace(self) -> None:
        spec = self.shoe.get('lace')
        if spec is None:
            return
        try:
            self.lace = lace(self.assembly, self.details, float(spec['width']), float(spec['thickness']))
        except CodedError as error:
            self.checked.warn(
                'lace-not-made',
                'lace',
                f'鞋帶做不出來，3D 裡沒有它，長度也沒有算：{error.message}［{error.code}］',
            )
            return
        if spec.get('bow'):
            self.checked.warn(
                'lace-bow-not-made', 'lace', '設計要打蝴蝶結，3D 只做了穿好的鞋帶；長度也不含打結與兩端'
            )

    def measures(self) -> dict[str, Measure]:
        """每一筆細節量到的數字，給零件表用。"""
        return {detail_id: Measure(made.length, made.count) for detail_id, made in self.trims.items()}

    def trimmings(self, detailed: list[Row], laced: list[Row]) -> list[Body]:
        """細節與鞋帶放進 3D 檔的樣子：一筆細節一個，照零件表的順序。孔全部是真的洞的那一筆沒有東西要放。"""
        found = []
        for row in detailed:
            detail_id = row.source.removeprefix('details.')
            made = self.trims.get(detail_id)
            if made is None or not len(made.triangles):
                continue
            detail = self.shoe['details'][detail_id]
            extras = _extras(row) | {'kind': 'detail', 'detail': detail['kind'], 'part': detail['part']}
            system = self._system(self.shoe['parts'][detail['part']].get('code'))
            color = self._trim_color(row, detail)
            found.append(Body(f'detail_{detail_id}', system, color, extras, *_smooth(made)))
        if self.lace is not None:
            (row,) = laced
            extras = _extras(row) | {'kind': 'lace'}
            found.append(Body('lace', self._system(row.code), row.color, extras, *_smooth(self.lace)))
        return found

    def _trim_color(self, row: Row, detail: Mapping[str, Any]) -> str | None:
        """細節的顏色：配色方案寫的；沒寫的話，孔是黑的，壓紋是零件的顏色暗一點，其他跟著零件。"""
        if row.color is not None:
            return row.color
        kind = detail['kind']
        if kind in ('punch-row', 'perforation'):
            return HOLE_COLOR
        if kind in ('stitch', 'tack', 'eyelets'):
            return None
        under = self.colorway['assign'].get(detail['part'], {}).get('color') or DEFAULT_COLOR
        return _darker(under) if kind in ('emboss-line', 'pattern') else under

    def _details(self) -> dict[str, DetailMarks]:
        """每一筆細節在楦面地圖上的位置。算不出來的、放不下的、切到邊的都記一則警告，其餘的照做。

        一筆細節算不出來不擋整個成品包：零件的外形不受它影響，少的是紙版與 3D 上的那幾條線、零件表的長度與數量，
        而且警告會說是哪一筆。
        """
        try:
            found = design_marks(self.space)
        except CodedError:
            # 整批一起算比較快（同一個零件的區域只算一次）；有算不出來的，才一筆一筆找是哪一筆
            found = {}
            for detail_id in self.shoe['details']:
                try:
                    found[detail_id] = detail_marks(self.space, detail_id)
                except CodedError as error:
                    self.checked.warn(
                        'detail-not-drawn',
                        f'details.{detail_id}',
                        f'這一筆細節算不出位置，紙版與 3D 上都沒有它：{error.message}［{error.code}］',
                    )
        for detail_id, made in found.items():
            at = f'details.{detail_id}'
            outside = sum(each.reason == 'outside-part' for each in made.dropped)
            if outside:
                what = '套結' if made.kind == 'tack' else '孔'
                self.checked.warn(
                    'detail-dropped', at, f'有 {outside} 個{what}的中心在零件外面，沒有做，紙版與 3D 上都沒有'
                )
            if any(each.reason == 'no-room' for each in made.dropped):
                self.checked.warn(
                    'detail-dropped',
                    at,
                    '零件裡放不下（離邊的距離比零件還寬，或範圍是空的），沒有做，紙版與 3D 上都沒有',
                )
            over = sum(hole.over_edge for hole in made.holes) + sum(tack.over_edge for tack in made.tacks)
            if over:
                what = '套結有一截超出零件' if made.kind == 'tack' else '孔的邊緣切到零件的邊'
                self.checked.warn(
                    'detail-over-edge', at, f'有 {over} 個{what}，照設計畫了，請確認是不是刻意的'
                )
        return found

    def _named_by_side(self, made: list[_Made]) -> list[_Made]:
        """同名的零件分內外側，各種輸出拿到的都是改好的名稱。"""
        parts = {item.row.source: item.row.name for item in made if item.row.kind == 'part'}
        sides = {
            source: tuple(part_regions(self.space, source.removeprefix('parts.')))
            for source, name in parts.items()
            if list(parts.values()).count(name) > 1
        }
        names = names_by_side(parts, sides)
        return [
            replace(item, row=replace(item.row, name=names[item.row.source]))
            if item.row.source in names
            else item
            for item in made
        ]

    def _order(self, part_id: str) -> tuple[int, int, str, str]:
        """照標號排：數字的照大小，其他的排在後面，沒有標號的最後。"""
        label = self.shoe['parts'][part_id].get('label', '')
        if label.isascii() and label.isdigit():
            return 0, int(label), '', part_id
        return (1 if label else 2), 0, label, part_id

    def _material(self, material_id: str | None) -> Mapping[str, Any]:
        found: Mapping[str, Any] = self.shoe['materials'].get(material_id, {})
        return found

    def _system(self, code: str | None) -> str:
        """結構系統。還沒有指定種類的零件放在鞋面：設計檔裡只畫得出鞋面的零件。"""
        entry = self.components.get(code or '')
        return entry['system'] if entry else 'upper'

    def _part(self, part_id: str) -> _Made:
        part = self.shoe['parts'][part_id]
        at, code = f'parts.{part_id}', part.get('code')
        chosen = self.colorway['assign'].get(part_id, {})
        material = self._material(chosen.get('material'))
        solid, piece = self._solid(part_id), part_piece(self.space, part_id)
        marks = self.marker.marks(piece, part_id)
        piece = replace(piece, marks=marks)
        pad = part.get('padding')
        foam = solid.volume() - self._cover(part_id) if pad else 0.0
        entry = self.components.get(code or '')
        row = Row(
            kind='part',
            label=part.get('label'),
            source=at,
            code=code,
            name=part.get('name') or (entry['zh'] if entry else part_id),
            piece=piece.name,
            layer=part['layer'],
            material=material.get('name'),
            material_class=material.get('class'),
            color=chosen.get('color'),
            swatch=swatch(chosen),
            thickness=self.checked.thickness[part_id],
            thickness_assumed=at in self.assumed,
            padding=pad['thickness'] if pad else None,
            join=constants().joins.get(part.get('join', '')),
            area_cm2=round(piece.flat_area / 100, 2),
            volume_cm3=round(solid.volume() / 1000, 3),
            grams=_grams(
                (solid.volume() - foam, material.get('density')), (foam, pad.get('density') if pad else 0)
            ),
        )
        return _Made(row, self._body(row, piece.name, solid), piece)

    def _solid(self, part_id: str) -> Solid:
        """一個零件的實體。打了孔之後接不起來的話改做沒有孔的：少的是洞，不該整包都做不出來。"""
        try:
            return self.assembly.part(part_id)
        except CodedError:
            if not self.assembly.openings.pop(part_id, ()):
                raise
            return self.assembly.part(part_id)

    def _cover(self, part_id: str) -> float:
        """有泡棉的零件，光是外面那層布的體積。剩下的就是泡棉。"""
        sheet = self.assembly.sheet(part_id)
        low = sheet.evaluate(
            lambda chart, uv: (
                self.assembly.under(part_id, chart, uv) + self.assembly.padding(part_id, chart, uv)
            )
        )
        return thicken(sheet, low, low + self.checked.thickness[part_id], f'parts.{part_id}').volume()

    def _inner(self, code: str) -> _Made:
        spec = self.shoe['inner'][code]
        material = self._material(spec.get('material'))
        solid, piece = inner_part(self.space, code), inner_piece(self.space, code)
        row = Row(
            kind='inner',
            label=None,
            source=f'inner.{code}',
            code=code,
            name=self.components[code]['zh'],
            piece=piece.name,
            material=material.get('name'),
            material_class=material.get('class'),
            thickness=spec['thickness'],
            area_cm2=round(piece.flat_area / 100, 2),
            volume_cm3=round(solid.volume() / 1000, 3),
            grams=_grams((solid.volume(), material.get('density'))),
            note='成品看不到，夾在中間',
        )
        return _Made(row, self._body(row, piece.name, solid), piece)

    def _sole(self, layer: SoleLayer) -> _Made:
        chosen = self.colorway['sole'].get(layer.id, {})
        material = self._material(chosen.get('material'))
        # 配色方案換了材料，就不能再用套件原本那種材料的密度
        density = material.get('density') if material else layer.density
        row = Row(
            kind='sole',
            label=None,
            source=f'sole.{layer.id}',
            code=layer.code,
            name=layer.name,
            material=material.get('name'),
            material_class=material.get('class', layer.material_class),
            color=chosen.get('color'),
            swatch=swatch(chosen),
            volume_cm3=round(layer.volume() / 1000, 3),
            grams=_grams((layer.volume(), density)),
            note='開模成型，沒有紙版',
        )
        name = f'{layer.code}-{layer.id}'.upper()
        return _Made(
            row, Body(name, self._system(layer.code), row.color, _extras(row), layer.points, layer.triangles)
        )

    def _body(self, row: Row, name: str, solid: Solid) -> Body:
        return Body(
            name,
            self._system(row.code),
            row.color,
            _extras(row),
            solid.points,
            solid.triangles,
            solid.faces,
        )


def _extras(row: Row) -> dict[str, Any]:
    return {'source': row.source, 'code': row.code, 'label': row.label, 'name': row.name}


def _smooth(made: Trim | Lace) -> tuple[Floats, Ints, Ints | None]:
    """頂點、三角形與分面。整塊是同一面，斷面只有幾個角的線看起來才是圓的。

    有的頂點算不出法線（三角形壓扁了）時不分面，檢視軟體會畫成平的：看起來差一點，但檔案是好的。
    """
    try:
        vertex_normals(made.points, made.triangles)
    except CodedError:
        return made.points, made.triangles, None
    return made.points, made.triangles, np.zeros(len(made.triangles), dtype=np.int64)


def _darker(color: str) -> str:
    return '#' + ''.join(f'{round(int(color[k : k + 2], 16) * PRESSED):02x}' for k in (1, 3, 5))


def _grams(*volumes: tuple[float, float | None]) -> float | None:
    """幾塊（體積 mm³，密度 g/cm³）合起來多重；有一塊的密度不知道就是 ``None``。"""
    total = 0.0
    for volume, density in volumes:
        if density is None:
            return None
        total += volume / 1000 * density
    return round(total, 2)


def _flatten_report(pieces: list[Piece]) -> dict[str, Any]:
    return {
        'format': 'shoemaker.flatten-report',
        'version': 0,
        'about': '每一片攤平之後變形多少。比值都是攤平後除以原本，1 是沒有變；edge_strain 的 0.01 是 1%。'
        '變形只報告，不擋。settled 是攤平有沒有算到座標不再移動；沒有的那一片不會出紙版，'
        '所以這裡都是 true。last_move_mm 是最後一輪移動最多的點走了多遠。',
        'pieces': [
            {
                'name': piece.name,
                'source': piece.source,
                'surface_area_cm2': round(piece.surface_area / 100, 3),
                'flat_area_cm2': round(piece.flat_area / 100, 3),
                'settled': piece.converged,
                'last_move_mm': round(piece.moved, 6),
                **{
                    key: round(value, 5) if isinstance(value, float) else value
                    for key, value in asdict(piece.distortion).items()
                },
            }
            for piece in pieces
        ],
    }


def _json(document: Mapping[str, Any]) -> bytes:
    return (json.dumps(document, ensure_ascii=False, indent=2) + '\n').encode()


def _foot_stamp(last: LastCharts) -> str:
    """印在每一頁紙版與 DXF 上的那一句：哪一腳、什麼尺碼。紙版離開這一包之後，只剩它說得出這是哪一腳的。

    尺碼是鞋楦套件裡的自由文字；印不出來的（不是英數）就只印哪一腳，尺碼仍然寫在 README 與 manifest。
    """
    stamp = f'{FEET[last.foot][0]} FOOT'
    return f'{stamp}, {last.size}' if last.size.isascii() and last.size.isprintable() else stamp


def _readme(
    shoe: Mapping[str, Any],
    last: LastCharts,
    checked: Preflight,
    pieces: int,
    known: float,
    unknown: list[str],
) -> bytes:
    """放在成品包最外面的說明，給第一次拿到的人看。"""
    _, this_foot, other_foot = FEET[last.foot]
    weight = f'估計約 {known:g} 公克（一隻腳'
    weight += f'；不含沒寫密度的 {"、".join(unknown)}）' if unknown else '）'
    lines = [
        f'{shoe["name"]}（修訂 {shoe["revision"]}，配色 {checked.colorway or "未定"}）',
        '',
        f'※ {NOTICE}',
        '',
        f'這一包是{this_foot}（{last.size}）。紙版朝上的是離開鞋楦的那一面：鞋面的零件是鞋子的外面，'
        f'中底板是貼大底的那一面。{other_foot}把每一片翻面（鏡射）再用。',
        '',
        'patterns/net.pdf          紙版，一片一頁，1:1，印有中文名稱與片名。列印時選「實際大小」，量一下頁面上兩條尺是不是 100 公釐',
        'patterns/net-r2010.dxf    紙版，DXF。先量 CALIBRATION 圖層的方塊是不是 100 公釐',
        'patterns/net-r12.dxf      同一份紙版的舊版 DXF，上面那個打不開時用',
        'bom.csv                   零件表，用試算表打開',
        '3d/shoe.glb               組好的鞋，用 3D 檢視軟體打開，每個零件可以分開看',
        'flatten-report.json       每一片攤平時變形了多少',
        'findings.json             做的時候看到的問題與補上的暫定值',
        'bom.json、manifest.json   給程式讀的',
        '',
        f'紙版 {pieces} 片。重量{weight}，不含車線、鞋眼、膠條與鞋帶。',
        '車線、孔、壓紋、膠條、印刷、套結與鞋帶 3D 裡都有，孔是真的洞；壓紋與花樣是貼在表面的深色細帶，沒有真的壓下去。',
        '零件表的長度是線走多遠，不是要用多少線；鞋帶的長度是穿好的部分，不含打結與兩端。',
        'DXF 的圖層：CUT 裁斷線、CENTER 中線、LABEL 片名、LABEL_ZH 中文名稱、CALIBRATION 校正方塊、NOTE 說明；',
        '            STITCH 車線與套結、HOLE 要打的孔、DECO 壓紋、膠條、花樣與印刷、OVERLAY 上面那一片的邊線（對位用）。',
    ]
    if checked.findings:
        lines += ['', '要注意的事：']
        for finding in checked.findings:
            lines.append(f'- {finding.at + "：" if finding.at else ""}{finding.message}［{finding.code}］')
    return ('\r\n'.join(lines) + '\r\n').encode('utf-8-sig')
