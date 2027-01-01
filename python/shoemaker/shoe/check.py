"""設計檔的診斷：形狀沒問題、但內容說不通的地方。

TypeScript 端有同一套規則（``packages/model/src/diagnostics.ts``）。兩邊用
``fixtures/shoe/cases/`` 的同一批案例確認同一個檔案得到同一份清單，連順序都一樣。
代號、嚴重程度與說明不寫在這裡，讀的是 ``schema/shoemaker.diagnostics.json``。
改這裡的規則時兩邊要一起改，並補上案例。

這裡的函式都假設文件的形狀已經檢查過（``shoemaker.shoe.shoe_shape_problems``）。
"""

from dataclasses import dataclass
from typing import Any

from shoemaker.catalog import CatalogFiles
from shoemaker.shared import constants, diagnostic_kinds

__all__ = ['Diagnostic', 'describe', 'diagnose', 'has_errors']

type Shoe = dict[str, Any]
type Point = dict[str, Any]
type Loop = list[dict[str, Any]]


@dataclass(frozen=True, slots=True)
class Diagnostic:
    """一個診斷：什麼問題、在哪個對象上（例如 ``edges.e_a9``）、牽涉到哪個代號或值。"""

    code: str
    at: str
    about: str | None = None


def _is_chart_point(point: Point) -> bool:
    return 'at' in point


def _coincide(a: Point, b: Point) -> bool:
    if a['on'] != b['on']:
        return False
    shared = constants()
    if _is_chart_point(a) and _is_chart_point(b):
        # 比距離的平方，只用減法、乘法、加法，和 TypeScript 端逐位元相同（原因見那一邊的 coincide）
        dx = a['at'][0] - b['at'][0]
        dy = a['at'][1] - b['at'][1]
        return bool(dx * dx + dy * dy <= shared.point_coincidence * shared.point_coincidence)
    if not _is_chart_point(a) and not _is_chart_point(b):
        return bool(abs(a['t'] - b['t']) <= shared.ratio_coincidence)
    return False


def line_parameter(point: Point, line: str) -> float | None:
    """這個點在某條基準線上的比例；不在那條線上回傳 ``None``。

    鞋頭點與後跟點同時在中線與兩條楦底線上。
    """
    if _is_chart_point(point):
        return None
    if point['on'] == line:
        return float(point['t'])
    return constants().junctions.get((point['on'], point['t']), {}).get(line)


def is_on_chart(point: Point, chart: str) -> bool:
    """這個點能不能當某張地圖上的線的端點：在那張地圖上，或掛在那張地圖邊界的基準線上。"""
    if _is_chart_point(point):
        return bool(point['on'] == chart)
    return chart in constants().line_charts[point['on']]


def _segment_ends(segment: dict[str, Any], edge: dict[str, Any]) -> tuple[str, str]:
    return (edge['from'], edge['to']) if segment['dir'] == 1 else (edge['to'], edge['from'])


def diagnose(shoe: Shoe, catalog: CatalogFiles) -> list[Diagnostic]:
    """檢查一份設計檔，回傳診斷清單；沒有問題回傳空清單。

    順序固定：依區塊（點、線、零件、群組、配色方案、材料、企劃資訊、目錄）、代號、規則的先後。
    ``catalog`` 用來查零件種類、材料類別與鞋款。
    """
    found: list[Diagnostic] = []

    def report(code: str, at: str, about: str | None = None) -> None:
        found.append(Diagnostic(code, at, about))

    points: dict[str, Point] = shoe['points']
    edges: dict[str, dict[str, Any]] = shoe['edges']
    parts: dict[str, dict[str, Any]] = shoe['parts']
    groups: dict[str, Any] = shoe['groups']
    materials: dict[str, dict[str, Any]] = shoe['materials']
    charts = constants().charts

    # ── 點
    used_points = {edge[end] for edge in edges.values() for end in ('from', 'to')}
    point_ids = sorted(points)
    for index, point_id in enumerate(point_ids):
        point = points[point_id]
        at = f'points.{point_id}'
        if point_id not in used_points:
            report('point-unused', at)
        if point['on'] in ('feather-medial', 'feather-lateral') and point['t'] in (0, 1):
            report('point-at-line-end', at)
        twin = next((other for other in point_ids[:index] if _coincide(points[other], point)), None)
        if twin is not None:
            report('point-duplicate', at, twin)

    # ── 線
    for edge_id in sorted(edges):
        edge = edges[edge_id]
        at = f'edges.{edge_id}'
        ends = [edge['from']] if edge['from'] == edge['to'] else [edge['from'], edge['to']]
        for end in ends:
            if end not in points:
                report('edge-endpoint-missing', at, end)
        if edge['from'] == edge['to']:
            report('edge-self-loop', at)
        for end in ends:
            if end not in points:
                continue
            if edge['on'] in charts:
                if not is_on_chart(points[end], edge['on']):
                    report('edge-endpoint-off-chart', at, end)
            elif line_parameter(points[end], edge['on']) is None:
                report('edge-endpoint-off-line', at, end)
        if 'group' in edge and edge['group'] not in groups:
            report('edge-group-missing', at, edge['group'])

    # ── 零件
    components = {entry['code']: entry for entry in catalog.components['components']}

    def check_loop(loop: Loop, at: str) -> None:
        missing = [segment['edge'] for segment in loop if segment['edge'] not in edges]
        for edge_id in missing:
            report('part-edge-missing', at, edge_id)
        if missing:
            return
        for index, segment in enumerate(loop):
            following = loop[(index + 1) % len(loop)]
            end = _segment_ends(segment, edges[segment['edge']])[1]
            start = _segment_ends(following, edges[following['edge']])[0]
            if end != start:
                report('part-boundary-open', at, segment['edge'])
                return

    for part_id in sorted(parts):
        part = parts[part_id]
        at = f'parts.{part_id}'
        code = part.get('code')
        if code is None:
            report('part-code-missing', at)
        elif code not in components:
            report('part-code-unknown', at, code)
        else:
            if components[code].get('deprecated'):
                report('part-code-deprecated', at, code)
            if components[code]['role'] != 'part':
                report('part-code-not-a-part', at, code)
        for loop in [part['boundary'], *part.get('holes', [])]:
            check_loop(loop, at)
        if 'group' in part and part['group'] not in groups:
            report('part-group-missing', at, part['group'])

    # ── 群組
    used_groups = {member['group'] for member in [*edges.values(), *parts.values()] if 'group' in member}
    for group_id in sorted(groups):
        if group_id not in used_groups:
            report('group-empty', f'groups.{group_id}')

    # ── 配色方案
    for colorway_id in sorted(shoe['colorways']):
        at = f'colorways.{colorway_id}'
        assign: dict[str, dict[str, Any]] = shoe['colorways'][colorway_id]['assign']
        for part_id in sorted(assign):
            if part_id not in parts:
                report('colorway-part-missing', at, part_id)
            material = assign[part_id].get('material')
            if material is not None and material not in materials:
                report('colorway-material-missing', at, material)

    # ── 材料
    classes = {entry['id'] for entry in catalog.material_classes['classes']}
    for material_id in sorted(materials):
        if materials[material_id]['class'] not in classes:
            report('material-class-unknown', f'materials.{material_id}', materials[material_id]['class'])

    # ── 企劃資訊與目錄
    category = shoe['brief'].get('category')
    if category is not None and category not in {entry['id'] for entry in catalog.categories['categories']}:
        report('brief-category-unknown', 'brief', category)
    if shoe['catalog']['version'] != catalog.manifest['version']:
        report('catalog-version-differs', 'catalog', shoe['catalog']['version'])
    return found


def has_errors(diagnostics: list[Diagnostic]) -> bool:
    """有沒有製成核心算不下去的問題。"""
    kinds = diagnostic_kinds()
    return any(kinds[diagnostic.code].severity == 'error' for diagnostic in diagnostics)


def describe(diagnostic: Diagnostic) -> str:
    """把一個診斷說成一句話，例如「edges.e_a9：線的端點不存在（p_zz）」。"""
    about = '' if diagnostic.about is None else f'（{diagnostic.about}）'
    return f'{diagnostic.at}：{diagnostic_kinds()[diagnostic.code].zh}{about}'
