/**
 * 診斷：形狀沒問題、但內容說不通的地方。
 *
 * 診斷不會讓檔案讀不進來或存不了檔（畫到一半的設計本來就有沒封口的零件），
 * 它是一份有代號的清單，網頁顯示給使用者看，製成核心據此拒絕算不下去的檔案。
 *
 * 兩種語言各實作一次（這裡，以及 `python/shoemaker/shoe/check.py`），
 * 用 `fixtures/shoe/cases/` 的同一批案例確認同一個檔案得到同一份清單，連順序都一樣。
 * 代號、嚴重程度與說明只寫在這裡，Python 端讀的是產生出來的 `schema/shoemaker.diagnostics.json`。
 * 改這裡的規則時兩邊要一起改，並補上案例。
 */
import type { Catalog } from '@shoemaker/catalog';
import { POINT_COINCIDENCE } from '@shoemaker/geom';
import { RATIO_COINCIDENCE } from './constants';
import {
  isChartPoint,
  isCurveEdge,
  isOnChart,
  lineParameter,
  partLoops,
  segmentEnds,
  type Loop,
  type Point,
} from './network';
import type { Shoe } from './shoe';
import { sortedKeys } from './types';

export const SEVERITIES = ['error', 'warning'] as const;
export type Severity = (typeof SEVERITIES)[number];

/**
 * 所有的診斷。`error` 是製成核心算不下去的問題；`warning` 是值得看一眼、但不擋輸出的。
 * 順序就是同一個對象上有好幾個問題時的先後。
 */
export const DIAGNOSTICS = {
  'point-unused': { severity: 'warning', zh: '沒有任何線用到這個點' },
  'point-at-line-end': {
    severity: 'error',
    zh: '楦底線的兩端是鞋頭點與後跟點，請寫成前中線或後中線上的 t = 0',
  },
  'point-duplicate': { severity: 'warning', zh: '和另一個點在同一個位置' },
  'edge-endpoint-missing': { severity: 'error', zh: '線的端點不存在' },
  'edge-self-loop': { severity: 'error', zh: '線的起點和終點是同一個點' },
  'edge-endpoint-off-chart': { severity: 'error', zh: '線的端點不在這條線所在的地圖上' },
  'edge-endpoint-off-line': { severity: 'error', zh: '線的端點不在這條線沿著走的基準線上' },
  'edge-group-missing': { severity: 'error', zh: '線所屬的群組不存在' },
  'part-code-missing': { severity: 'warning', zh: '還沒有指定零件種類' },
  'part-code-unknown': { severity: 'error', zh: '目錄裡沒有這個零件種類' },
  'part-code-deprecated': { severity: 'warning', zh: '這個零件種類已經停用' },
  'part-code-not-a-part': { severity: 'error', zh: '這個目錄條目不是零件（是特徵、表面處理、加量或耗材）' },
  'part-edge-missing': { severity: 'error', zh: '零件的邊界用到不存在的線' },
  'part-boundary-open': { severity: 'error', zh: '零件的邊界沒有封口：這條線的終點接不上下一條線的起點' },
  'part-group-missing': { severity: 'error', zh: '零件所屬的群組不存在' },
  'group-empty': { severity: 'warning', zh: '這個群組裡沒有任何線或零件' },
  'colorway-part-missing': { severity: 'error', zh: '配色方案提到不存在的零件' },
  'colorway-material-missing': { severity: 'error', zh: '配色方案用到設計檔裡沒有的材料' },
  'material-class-unknown': { severity: 'error', zh: '目錄裡沒有這個材料類別' },
  'brief-category-unknown': { severity: 'error', zh: '目錄裡沒有這種鞋款' },
  'catalog-version-differs': { severity: 'warning', zh: '存檔時用的目錄版本和現在的不同' },
} as const satisfies Record<string, { severity: Severity; zh: string }>;

export type DiagnosticCode = keyof typeof DIAGNOSTICS;

/** 一個診斷：什麼問題、在哪個對象上（例如 `edges.e_a9`）、牽涉到哪個代號或值。 */
export interface Diagnostic {
  readonly code: DiagnosticCode;
  readonly at: string;
  readonly about?: string;
}

export interface DiagnoseContext {
  /** 用來查零件種類、材料類別與鞋款。 */
  readonly catalog: Catalog;
}

function coincide(a: Point, b: Point): boolean {
  if (a.on !== b.on) return false;
  if (isChartPoint(a) && isChartPoint(b)) {
    // 比距離的平方，只用減法、乘法、加法：這三種運算在兩種語言的結果逐位元相同。
    // 開根號的函式（這裡的 Math.hypot、Python 的 math.dist）各有各的算法，剛好在門檻上時可能差一個最小單位，
    // 兩邊就會一邊說重複、一邊說沒有。
    const dx = a.at[0] - b.at[0];
    const dy = a.at[1] - b.at[1];
    return dx * dx + dy * dy <= POINT_COINCIDENCE * POINT_COINCIDENCE;
  }
  if (!isChartPoint(a) && !isChartPoint(b)) return Math.abs(a.t - b.t) <= RATIO_COINCIDENCE;
  return false;
}

/** 檢查一份設計檔，回傳診斷清單；沒有問題回傳空清單。順序固定：依區塊、代號、規則的先後。 */
export function diagnose(shoe: Shoe, context: DiagnoseContext): Diagnostic[] {
  const { catalog } = context;
  const found: Diagnostic[] = [];
  const report = (code: DiagnosticCode, at: string, about?: string) => {
    found.push(about === undefined ? { code, at } : { code, at, about });
  };

  const pointIds = sortedKeys(shoe.points);
  const edgeIds = sortedKeys(shoe.edges);
  const partIds = sortedKeys(shoe.parts);

  // ── 點
  const usedPoints = new Set<string>();
  for (const edge of Object.values(shoe.edges)) usedPoints.add(edge.from).add(edge.to);
  pointIds.forEach((id, index) => {
    const point = shoe.points[id];
    if (!point) return;
    const at = `points.${id}`;
    if (!usedPoints.has(id)) report('point-unused', at);
    const onFeather = point.on === 'feather-medial' || point.on === 'feather-lateral';
    if (onFeather && (point.t === 0 || point.t === 1)) report('point-at-line-end', at);
    const twin = pointIds.slice(0, index).find((other) => {
      const earlier = shoe.points[other];
      return earlier !== undefined && coincide(earlier, point);
    });
    if (twin !== undefined) report('point-duplicate', at, twin);
  });

  // ── 線
  for (const id of edgeIds) {
    const edge = shoe.edges[id];
    if (!edge) continue;
    const at = `edges.${id}`;
    const ends = edge.from === edge.to ? [edge.from] : [edge.from, edge.to];
    for (const end of ends) {
      if (!Object.hasOwn(shoe.points, end)) report('edge-endpoint-missing', at, end);
    }
    if (edge.from === edge.to) report('edge-self-loop', at);
    for (const end of ends) {
      const point = shoe.points[end];
      if (!point) continue;
      if (isCurveEdge(edge)) {
        if (!isOnChart(point, edge.on)) report('edge-endpoint-off-chart', at, end);
      } else if (lineParameter(point, edge.on) === null) {
        report('edge-endpoint-off-line', at, end);
      }
    }
    if (edge.group !== undefined && !Object.hasOwn(shoe.groups, edge.group)) {
      report('edge-group-missing', at, edge.group);
    }
  }

  // ── 零件
  const checkLoop = (loop: Loop, at: string) => {
    let complete = true;
    for (const segment of loop) {
      if (!Object.hasOwn(shoe.edges, segment.edge)) {
        report('part-edge-missing', at, segment.edge);
        complete = false;
      }
    }
    if (!complete) return;
    for (let index = 0; index < loop.length; index += 1) {
      const segment = loop[index];
      const next = loop[(index + 1) % loop.length];
      const edge = segment && shoe.edges[segment.edge];
      const nextEdge = next && shoe.edges[next.edge];
      if (!segment || !next || !edge || !nextEdge) continue;
      if (segmentEnds(segment, edge)[1] !== segmentEnds(next, nextEdge)[0]) {
        report('part-boundary-open', at, segment.edge);
        return;
      }
    }
  };
  for (const id of partIds) {
    const part = shoe.parts[id];
    if (!part) continue;
    const at = `parts.${id}`;
    if (part.code === undefined) {
      report('part-code-missing', at);
    } else {
      const component = catalog.component(part.code);
      if (!component) {
        report('part-code-unknown', at, part.code);
      } else {
        if (component.deprecated) report('part-code-deprecated', at, part.code);
        if (component.role !== 'part') report('part-code-not-a-part', at, part.code);
      }
    }
    for (const loop of partLoops(part)) checkLoop(loop, at);
    if (part.group !== undefined && !Object.hasOwn(shoe.groups, part.group)) {
      report('part-group-missing', at, part.group);
    }
  }

  // ── 群組
  const usedGroups = new Set<string>();
  for (const member of [...Object.values(shoe.edges), ...Object.values(shoe.parts)]) {
    if (member.group !== undefined) usedGroups.add(member.group);
  }
  for (const id of sortedKeys(shoe.groups)) {
    if (!usedGroups.has(id)) report('group-empty', `groups.${id}`);
  }

  // ── 配色方案
  for (const id of sortedKeys(shoe.colorways)) {
    const colorway = shoe.colorways[id];
    if (!colorway) continue;
    const at = `colorways.${id}`;
    for (const part of sortedKeys(colorway.assign)) {
      if (!Object.hasOwn(shoe.parts, part)) report('colorway-part-missing', at, part);
      const material = colorway.assign[part]?.material;
      if (material !== undefined && !Object.hasOwn(shoe.materials, material)) {
        report('colorway-material-missing', at, material);
      }
    }
  }

  // ── 材料
  for (const id of sortedKeys(shoe.materials)) {
    const material = shoe.materials[id];
    if (material && !catalog.materialClass(material.class)) {
      report('material-class-unknown', `materials.${id}`, material.class);
    }
  }

  // ── 企劃資訊與目錄
  if (shoe.brief.category !== undefined && !catalog.category(shoe.brief.category)) {
    report('brief-category-unknown', 'brief', shoe.brief.category);
  }
  if (shoe.catalog.version !== catalog.version) {
    report('catalog-version-differs', 'catalog', shoe.catalog.version);
  }
  return found;
}

/** 有沒有製成核心算不下去的問題。 */
export function hasErrors(diagnostics: readonly Diagnostic[]): boolean {
  return diagnostics.some((diagnostic) => DIAGNOSTICS[diagnostic.code].severity === 'error');
}

/** 把一個診斷說成一句話，例如「edges.e_a9：線的端點不存在（p_zz）」。 */
export function describeDiagnostic(diagnostic: Diagnostic): string {
  const about = diagnostic.about === undefined ? '' : `（${diagnostic.about}）`;
  return `${diagnostic.at}：${DIAGNOSTICS[diagnostic.code].zh}${about}`;
}
