"""製成前的診斷：這份設計做不做得出成品包，以及哪些數字是替它補的。

製成的每一步碰到不能用的輸入都會丟帶代號的錯誤，但一次只丟第一個。匯入的設計圖常常同時有好幾處問題，
改一個、跑一次、再看到下一個太慢，所以動手之前先在這裡看過一遍，把每一處都列出來。

**三種結果**：

- 擋下（``error``）：算下去會得到錯的東西。列出來，不出成品包。
- 補值（``Assumption``）：缺的是一個數字，用暫定值算得下去。暫定值一定跟著一條警告，也寫進成品包的清單，
  拿到的人才不會把它當成設計師的決定。
- 提醒（``warning``）：成品包少了什麼、哪裡要再確認，不影響其他部分。

這裡不修改設計，也不修幾何：把線吸到基準線上、替零件補搭接，是匯入那一步的事。
為什麼這份清單只在 Python、不和設計檔的診斷放在一起，見決策紀錄 0030。

製成前自己的代號（其他的代號來自設計檔的診斷，或底層的幾何程式，意思寫在各自的說明裡）：

| 代號 | 等級 | 意思 |
|---|---|---|
| ``no-parts`` | 錯誤 | 設計檔裡沒有任何零件 |
| ``last-mismatch`` | 錯誤 | 設計綁定的不是這支鞋楦 |
| ``colorway-missing`` | 錯誤 | 沒有指名的那個配色方案 |
| ``part-overlap-same-layer`` | 錯誤 | 兩片在同一層又互相重疊，不知道誰在上面 |
| ``pattern-wraps-around`` | 錯誤 | 零件繞了鞋子一整圈，攤不平 |
| ``sole-unbound`` | 警告 | 設計沒有引用鞋底，用的是指令指定的那一個 |
| ``sole-missing`` | 警告 | 沒有鞋底可以用，成品包裡沒有鞋底 |
| ``colorway-sole-layer-unknown`` | 警告 | 配色方案寫了鞋底套件裡沒有的一層 |
| ``colorway-none`` | 警告 | 設計檔沒有任何配色方案，材料全部是暫定的 |
| ``part-material-assumed`` | 警告 | 零件沒有指定材料，厚度用暫定值 |
| ``part-thickness-assumed`` | 警告 | 材料沒有寫厚度，用暫定值 |
| ``inner-unsupported`` | 警告 | 還不會算這一種夾層的硬件，成品包裡沒有它 |
| ``details-not-made`` | 警告 | 車線、沖孔這些細節還不會做成 3D 與紙版上的線 |
| ``lace-not-made`` | 警告 | 鞋帶還不會做成 3D |
"""

from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

import shapely

from shoemaker.assemble.inner import inner_sheet, supported
from shoemaker.catalog import CatalogFiles
from shoemaker.errors import CodedError
from shoemaker.last.charts import LastCharts
from shoemaker.shared import constants, diagnostic_kinds
from shoemaker.shoe.check import describe, diagnose
from shoemaker.shoe.regions import Region, part_edges, part_regions, wraps_around
from shoemaker.shoe.space import LastSpace
from shoemaker.sole.package import SoleLayer, SolePackage, place

__all__ = [
    'ASSUMED_THICKNESS',
    'DEFAULT_THICKNESS',
    'SLIVER',
    'Assumption',
    'Finding',
    'Preflight',
    'preflight',
]

type Shoe = dict[str, Any]

SLIVER = 0.1
"""同一層的兩片重疊的寬度在這以內不算（公釐）。

匯入的設計圖裡，相鄰兩片常常各自描了一次同一條邊，兩條線差在百分之幾公釐。那不是疊在一起，
兩片互相穿過去的量也比材料的厚度公差還小；當成錯誤的話，幾乎每一份匯入的檔都會被擋下。
"""

DEFAULT_THICKNESS = 1.0
"""材料類別不在下面那張表、或根本沒有指定材料時，暫定的厚度（公釐）。"""

ASSUMED_THICKNESS: Mapping[str, float] = {
    'mesh': 1.2,
    'knit': 1.4,
    'synthetic-leather': 1.2,
    'leather': 1.3,
    'microfiber': 1.0,
    'nylon': 0.5,
    'tpu-film': 0.5,
    'webbing': 1.1,
    'reflective': 0.3,
}
"""材料有類別、但沒有寫厚度時暫定多厚（公釐）。是技術驗證十那雙鞋用的數字，沒有版師確認過。"""


@dataclass(frozen=True, slots=True)
class Finding:
    """製成前看到的一件事。"""

    code: str
    severity: str
    """``error`` 或 ``warning``，和設計檔的診斷用同一組詞。"""
    at: str
    """在哪個對象上（例如 ``parts.part_vamp``）。整份檔案的問題是空字串。"""
    message: str


@dataclass(frozen=True, slots=True)
class Assumption:
    """設計檔沒有寫、替它補上的一個值。"""

    at: str
    field: str
    value: float
    reason: str


@dataclass(slots=True)
class Preflight:
    """看完的結果。``ok`` 是 ``False`` 時不要往下算：後面幾個欄位可能不完整。"""

    findings: list[Finding] = field(default_factory=list)
    assumptions: list[Assumption] = field(default_factory=list)
    colorway: str | None = None
    """用哪一個配色方案。設計檔一個都沒有時是 ``None``。"""
    thickness: dict[str, float] = field(default_factory=dict)
    """每個零件的材料多厚（公釐），缺的已經補上暫定值。"""
    inner: list[str] = field(default_factory=list)
    """會做進成品包的夾層硬件。"""
    sole: tuple[SoleLayer, ...] = ()
    """鞋底的每一層，已經確認配得上；沒有鞋底時是空的。"""

    @property
    def ok(self) -> bool:
        return not any(finding.severity == 'error' for finding in self.findings)

    def error(self, code: str, at: str, message: str) -> None:
        self.findings.append(Finding(code, 'error', at, message))

    def warn(self, code: str, at: str, message: str) -> None:
        self.findings.append(Finding(code, 'warning', at, message))

    def caught(self, error: CodedError) -> None:
        """底層丟出來的錯誤，原樣記成一筆。"""
        self.error(error.code, error.at, error.message)

    def attempt[Result](self, step: Callable[[], Result]) -> Result | None:
        """做一步；丟出帶代號的錯誤就記下來，回傳 ``None``，讓後面的繼續檢查。"""
        try:
            return step()
        except CodedError as error:
            self.caught(error)
            return None


def preflight(
    shoe: Shoe,
    last: LastCharts,
    catalog: CatalogFiles,
    *,
    sole: SolePackage | None = None,
    colorway: str | None = None,
) -> Preflight:
    """看這份設計放在這支鞋楦上能不能往下算。``shoe`` 要先檢查過形狀（``shoemaker.shoe.parse_shoe``）。

    ``colorway`` 不給就用代號排在最前面的那一個。不會因為設計的內容有問題而丟例外。
    """
    result = Preflight()
    kinds = diagnostic_kinds()
    for diagnostic in diagnose(shoe, catalog):
        result.findings.append(
            Finding(
                diagnostic.code,
                kinds[diagnostic.code].severity,
                diagnostic.at,
                describe(diagnostic).removeprefix(f'{diagnostic.at}：'),
            )
        )
    bound = shoe['last']
    if (bound['id'], bound['hash']) != (last.last_id, last.fingerprint):
        which = '同一支鞋楦的另一個版本（指紋不一樣）' if bound['id'] == last.last_id else last.last_id
        result.error('last-mismatch', 'last', f'設計綁定的是 {bound["id"]}，給的是{which}')
    if not shoe['parts']:
        result.error('no-parts', '', '設計檔裡沒有任何零件')
    _choose_colorway(result, shoe, colorway)
    if not result.ok:
        return result  # 引用對不上、鞋楦不對的時候，幾何的結果沒有意義，只會多出一串跟著錯的訊息

    _thickness(result, shoe)
    space = result.attempt(lambda: LastSpace(last, shoe))
    if space is not None:
        _geometry(result, space)
        _inner(result, space)
    _sole(result, shoe, last, sole)
    _not_made(result, shoe)
    return result


def _choose_colorway(result: Preflight, shoe: Shoe, wanted: str | None) -> None:
    colorways = shoe['colorways']
    if wanted is not None:
        if wanted in colorways:
            result.colorway = wanted
        else:
            known = '、'.join(sorted(colorways)) or '一個都沒有'
            result.error('colorway-missing', f'colorways.{wanted}', f'沒有這個配色方案（有的是：{known}）')
    elif colorways:
        result.colorway = min(colorways)
    else:
        result.warn('colorway-none', 'colorways', '沒有任何配色方案；每一片的材料都是暫定的')


def _thickness(result: Preflight, shoe: Shoe) -> None:
    assign = {} if result.colorway is None else shoe['colorways'][result.colorway]['assign']
    for part_id in shoe['parts']:
        at = f'parts.{part_id}'
        chosen = assign.get(part_id, {}).get('material')
        if chosen is None:
            thickness, code, reason = DEFAULT_THICKNESS, 'part-material-assumed', '沒有指定材料'
        else:
            material = shoe['materials'][chosen]  # 材料不存在的，設計檔的診斷已經擋下
            if 'thickness' in material:
                result.thickness[part_id] = float(material['thickness'])
                continue
            thickness = ASSUMED_THICKNESS.get(material['class'], DEFAULT_THICKNESS)
            code, reason = 'part-thickness-assumed', f'材料 {chosen} 沒有寫厚度'
        result.thickness[part_id] = thickness
        result.assumptions.append(Assumption(at, 'thickness', thickness, reason))
        result.warn(code, at, f'{reason}，厚度暫定 {thickness:g} 公釐')


def _geometry(result: Preflight, space: LastSpace) -> None:
    """每個零件圍不圍得出範圍、有沒有超出鞋楦、同一層有沒有疊到。"""
    parts: Mapping[str, Mapping[str, Any]] = space.shoe['parts']
    loops = [loop for part in parts.values() for loop in (part['boundary'], *part.get('holes', []))]
    used = {f'edges.{segment["edge"]}' for loop in loops for segment in loop}
    for off in result.attempt(space.off_chart) or []:
        if off.at in used:  # 沒有零件用到的線（輔助線、貼合線）不會進成品包，超出去沒有關係
            x, y = off.where
            result.error(
                'outside-chart',
                off.at,
                f'有一段超出 {off.chart} 的地圖，最遠 {off.distance:.2f} 公釐，在（{x:.1f}, {y:.1f}）附近',
            )
    regions: dict[str, dict[str, Region]] = {}
    for part_id in parts:

        def measure(part_id: str = part_id) -> dict[str, Region]:
            part_edges(space, part_id)
            return part_regions(space, part_id)

        found = result.attempt(measure)
        if found is None:
            continue
        regions[part_id] = found
        if wraps_around(space, part_id):
            result.error(
                'pattern-wraps-around',
                f'parts.{part_id}',
                '這一片繞了鞋子一整圈，攤不平；要先切開（通常在後中線），拆成接起來的片',
            )
    _overlaps(result, parts, regions)


def _overlaps(
    result: Preflight, parts: Mapping[str, Mapping[str, Any]], regions: Mapping[str, Mapping[str, Region]]
) -> None:
    """同一層互相重疊的零件。共用一條邊、或只差一絲的不算。"""
    ids = list(regions)
    for index, one in enumerate(ids):
        for other in ids[index + 1 :]:
            if parts[one]['layer'] != parts[other]['layer']:
                continue
            area, where = 0.0, ''
            for chart in constants().charts:
                if chart not in regions[one] or chart not in regions[other]:
                    continue
                shared = regions[one][chart].intersection(regions[other][chart])
                core = shared.buffer(-SLIVER / 2)
                if core.is_empty:
                    continue
                area += shared.area
                point: shapely.Point = core.representative_point()
                where = where or f'{chart} 的（{point.x:.1f}, {point.y:.1f}）附近'
            if area > 0:
                result.error(
                    'part-overlap-same-layer',
                    f'parts.{other}',
                    f'和 {one} 都在第 {parts[one]["layer"]} 層，卻重疊了 {area:.1f} 平方公釐'
                    f'（{where}）；把在上面的那一片的層次調高',
                )


def _inner(result: Preflight, space: LastSpace) -> None:
    for code in sorted(space.shoe['inner']):
        if not supported(code):
            result.warn('inner-unsupported', f'inner.{code}', '還不會算這一種硬件，成品包裡沒有它')
        elif result.attempt(lambda code=code: inner_sheet(space, code)) is not None:  # type: ignore[misc]
            result.inner.append(code)


def _sole(result: Preflight, shoe: Shoe, last: LastCharts, sole: SolePackage | None) -> None:
    bound = shoe.get('sole')
    if sole is None:
        why = '設計沒有引用鞋底套件' if bound is None else f'設計引用的是 {bound["id"]}，但沒有給套件'
        result.warn('sole-missing', 'sole', f'{why}；成品包裡沒有鞋底')
        return
    if bound is None:
        result.warn('sole-unbound', 'sole', f'設計還沒有決定用哪一個鞋底，這次放的是 {sole.sole_id}')
    result.sole = result.attempt(lambda: place(sole, last, bound)) or ()
    if result.colorway is not None:
        known = {layer.id for layer in sole.layers}
        for layer_id in sorted(set(shoe['colorways'][result.colorway]['sole']) - known):
            result.warn(
                'colorway-sole-layer-unknown',
                f'colorways.{result.colorway}',
                f'鞋底套件 {sole.sole_id} 沒有 {layer_id} 這一層',
            )


def _not_made(result: Preflight, shoe: Shoe) -> None:
    """成品包現在還做不出來的東西。不說的話，拿到的人會以為設計本來就沒有。"""
    counts = Counter(detail['kind'] for detail in shoe['details'].values())
    if counts:
        names = constants().detail_kinds
        listed = '、'.join(f'{names[kind]} {counts[kind]} 筆' for kind in names if kind in counts)
        result.warn(
            'details-not-made', 'details', f'細節還不會做成 3D 與紙版上的線，只列在零件表（{listed}）'
        )
    if 'lace' in shoe:
        result.warn('lace-not-made', 'lace', '鞋帶還不會做成 3D，只列在零件表')
