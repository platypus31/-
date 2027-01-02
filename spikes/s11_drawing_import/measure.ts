// 量：匯入回來的設計檔和原來的設計檔在楦面上差多少。
//
// 量測掛在「貼到楦面」之後：它只看匯入產生的設計檔與貼到楦面的結果，不知道圖是從哪一種格式讀進來的，
// 所以之後換來源格式、換畫法慣例，這個檔不用改。
import { isCurveEdge, type ChartId, type Shoe } from '@shoemaker/model';
import type { Vec3 } from '../s2_last_charts/charts';
import { distance3, SIDES, type LastViews } from './last';
import type { ImportResult } from './pipeline';
import { Placer, type PlacedPart } from './place';
import { edgeSamples, partEdges, type Sample } from './sample';
import { plainName } from './settings';
import { at, need, quantile, round } from './util';

/** make.py 寫出來的標準答案（out/truth.json）。 */
export interface TruthFile {
  readonly order: readonly string[];
  readonly parts: Readonly<
    Record<
      string,
      { code: string; name: { zh: string; en: string }; layer: number; color: string; sides: ChartId[] }
    >
  >;
  readonly stitch_rows: Readonly<
    Record<string, { inset: number; style: string; sides: Partial<Record<ChartId, number>> }[]>
  >;
  readonly eyelets: readonly { side: ChartId; uv: [number, number]; xyz: [number, number, number] }[];
  readonly eyelet_radius: number;
  readonly areas_mm2: Readonly<Record<string, Partial<Record<ChartId, { whole: number; visible: number }>>>>;
}

export const CLASSES = ['facing', 'oblique', 'unfaithful'] as const;
export type ClassName = (typeof CLASSES)[number];

export interface Spread {
  readonly count: number;
  readonly median: number;
  readonly p95: number;
  readonly max: number;
}

function spread(values: readonly number[]): Spread {
  return {
    count: values.length,
    median: round(quantile(values, 0.5)),
    p95: round(quantile(values, 0.95)),
    max: round(values.length > 0 ? Math.max(...values) : NaN),
  };
}

/** 畫面 1 公釐等於楦面幾公釐：不超過 1.5 是正對，1.5 到 3 是斜的，超過 3 是不準。 */
export function classOf(stretch: number): ClassName {
  return stretch <= 1.5 ? 'facing' : stretch <= 3 ? 'oblique' : 'unfaithful';
}

/** 一堆 3D 折線，問「這個點離它們最近多遠」。用格子加速。 */
class Lines3 {
  private readonly cells = new Map<string, [Vec3, Vec3][]>();
  private readonly size = 4;

  add(line: readonly Vec3[]) {
    for (let k = 0; k + 1 < line.length; k++) {
      const [a, b] = [at(line, k), at(line, k + 1)];
      const key = this.key([(a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2]);
      const cell = this.cells.get(key);
      if (cell) cell.push([a, b]);
      else this.cells.set(key, [[a, b]]);
    }
  }

  private key(point: Vec3): string {
    return point.map((value) => String(Math.floor(value / this.size))).join('/');
  }

  get empty(): boolean {
    return this.cells.size === 0;
  }

  distance(point: Vec3, within = 60): number {
    const base = point.map((value) => Math.floor(value / this.size));
    let best = Infinity;
    for (let ring = 0; ring <= Math.ceil(within / this.size); ring++) {
      if (best <= (ring - 1) * this.size) break;
      for (let i = -ring; i <= ring; i++) {
        for (let j = -ring; j <= ring; j++) {
          for (let k = -ring; k <= ring; k++) {
            if (Math.max(Math.abs(i), Math.abs(j), Math.abs(k)) !== ring) continue;
            const cell = this.cells.get(
              `${String(at(base, 0) + i)}/${String(at(base, 1) + j)}/${String(at(base, 2) + k)}`,
            );
            for (const [a, b] of cell ?? []) {
              const along: Vec3 = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
              const squared = along[0] ** 2 + along[1] ** 2 + along[2] ** 2;
              const dot =
                (point[0] - a[0]) * along[0] + (point[1] - a[1]) * along[1] + (point[2] - a[2]) * along[2];
              const ratio = squared === 0 ? 0 : Math.min(Math.max(dot / squared, 0), 1);
              best = Math.min(
                best,
                distance3(point, [a[0] + ratio * along[0], a[1] + ratio * along[1], a[2] + ratio * along[2]]),
              );
            }
          }
        }
      }
    }
    return best;
  }
}

function sidesOf(shoe: Shoe, id: string): ChartId[] {
  const found = new Set<ChartId>();
  for (const edge of partEdges(shoe, id)) {
    if (isCurveEdge(edge)) found.add(edge.on);
    else if (edge.on === 'feather-lateral') found.add('lateral');
    else if (edge.on === 'feather-medial') found.add('medial');
  }
  return SIDES.filter((side) => found.has(side));
}

export interface Measured {
  /** 匯入的線上每個點，離原來同一個零件的邊多遠（公釐），照正對的程度分三級 */
  readonly error: Readonly<Record<ClassName, Spread>>;
  /** 反過來：原來的線上每個點，離匯入的同一個零件的邊多遠。量得出「少了一段」 */
  readonly missing: Readonly<Record<ClassName, Spread>>;
  /** 每一側各自的誤差（正對的那一級） */
  readonly facingBySide: Readonly<Record<ChartId, Spread>>;
  /** 每個零件各自的誤差（正對的那一級），找得出是哪幾個零件拉高了數字 */
  readonly facingByPart: Readonly<Record<string, Spread>>;
  readonly parts: {
    readonly expected: number;
    readonly imported: number;
    /** 原來的零件裡，匯入之後剛好有一個對得上（名稱與所在的半面都相同）的有幾個 */
    readonly matched: number;
    readonly codes: number;
    readonly colors: number;
    /** 在同一個半面上、原來有上下之分的每一對零件，匯入之後上下還對的比例 */
    readonly orderPairs: number;
    readonly orderKept: number;
    /** 跨中線的零件：匯入之後兩側都有、邊界封口的有幾個（分母是原來跨中線的零件數） */
    readonly crossing: number;
    readonly crossingClosed: number;
    readonly unmatched: readonly string[];
    readonly extra: readonly string[];
  };
  readonly stitching: {
    readonly expected: number;
    readonly imported: number;
    readonly matched: number;
    /** 對得上的每一道，離邊的距離最多差多少（公釐） */
    readonly insetWorst: number;
    readonly unmatched: readonly string[];
    readonly extra: readonly string[];
  };
  readonly eyelets: {
    readonly expected: number;
    readonly imported: number;
    /** 每個鞋眼離原來最近的鞋眼多遠（公釐） */
    readonly offset: Spread;
    /** 寫成「沿邊的比例、離邊多遠」再算回去，和圖上的位置最多差多少 */
    readonly drift: number;
  };
  /** 每個零件在每個半面上的面積（平方公釐）：匯入的、原來整片的、原來看得到的 */
  readonly areas: readonly {
    part: string;
    side: ChartId;
    imported: number;
    whole: number;
    visible: number;
  }[];
  readonly zones: {
    /** 匯入的線裡，落在不準的地方（超過 3 倍）的比例 */
    readonly share: number;
    /** 那些位置（楦面上的點）。用來核對匯入報告有沒有都標到；不寫進結果檔 */
    readonly points: readonly Vec3[];
  };
}

export type Language = 'zh' | 'en';

export interface MeasureOptions {
  readonly language: Language;
  /** 丁（只畫看得到的）：下層零件的邊有一部分是上層零件的邊，所以和「任何一個零件的邊」比 */
  readonly anyEdge?: boolean;
}

export function measure(
  result: ImportResult,
  truthShoe: Shoe,
  truth: TruthFile,
  last: LastViews,
  options: MeasureOptions,
): Measured {
  const shoe = result.emitted.shoe;
  const placer = new Placer(last, result.settings);
  // 原來的零件：每個零件的邊、全部零件的邊
  const everything = new Lines3();
  const truthLines = new Map<string, Lines3>();
  const truthSamples = new Map<string, Sample[]>();
  for (const id of truth.order) {
    const lines = new Lines3();
    const samples: Sample[] = [];
    for (const edge of partEdges(truthShoe, id)) {
      const found = edgeSamples(last, truthShoe, edge);
      const line = found.samples.map((sample) => sample.xyz);
      lines.add(line);
      everything.add(line);
      samples.push(...found.samples);
    }
    truthLines.set(id, lines);
    truthSamples.set(id, samples);
  }
  const keyOf = (name: string, sides: readonly ChartId[]) => `${plainName(name)}|${sides.join('+')}`;
  const truthByKey = new Map<string, string>();
  for (const id of truth.order) {
    const part = need(truth.parts[id], '零件');
    truthByKey.set(
      keyOf(
        part.name[options.language],
        SIDES.filter((side) => part.sides.includes(side)),
      ),
      id,
    );
  }

  // 匯入的零件對到原來的哪一個
  const importedOf = new Map<string, string[]>();
  const truthOf = new Map<string, string>();
  const extra: string[] = [];
  const partOfId = new Map<string, PlacedPart>();
  for (const [placed, id] of result.emitted.partIds) partOfId.set(id, placed);
  for (const id of Object.keys(shoe.parts)) {
    const part = need(shoe.parts[id], '零件');
    const match = truthByKey.get(keyOf(part.name ?? '', sidesOf(shoe, id)));
    if (match === undefined) {
      extra.push(`${part.name ?? '（沒有名稱）'}（${sidesOf(shoe, id).join('+')}）`);
      continue;
    }
    truthOf.set(id, match);
    importedOf.set(match, [...(importedOf.get(match) ?? []), id]);
  }

  // 距離：匯入 → 原來，原來 → 匯入
  const error: Record<ClassName, number[]> = { facing: [], oblique: [], unfaithful: [] };
  const missing: Record<ClassName, number[]> = { facing: [], oblique: [], unfaithful: [] };
  const bySide: Record<ChartId, number[]> = { lateral: [], medial: [] };
  const byPart = new Map<string, number[]>();
  const importedLines = new Map<string, Lines3>();
  const flagged: Vec3[] = [];
  let total = 0;
  for (const id of Object.keys(shoe.parts)) {
    const match = truthOf.get(id);
    const target = options.anyEdge
      ? everything
      : match === undefined
        ? null
        : need(truthLines.get(match), '線');
    const lines = match === undefined ? null : (importedLines.get(match) ?? new Lines3());
    if (match !== undefined && lines) importedLines.set(match, lines);
    for (const edge of partEdges(shoe, id)) {
      const found = edgeSamples(last, shoe, edge);
      lines?.add(found.samples.map((sample) => sample.xyz));
      for (const sample of found.samples) {
        total += 1;
        if (sample.stretch > 3) flagged.push(sample.xyz);
        if (!target) continue;
        const distance = target.distance(sample.xyz);
        error[classOf(sample.stretch)].push(distance);
        if (found.side && classOf(sample.stretch) === 'facing') bySide[found.side].push(distance);
        if (match !== undefined && classOf(sample.stretch) === 'facing')
          byPart.set(match, [...(byPart.get(match) ?? []), distance]);
      }
    }
  }
  if (!options.anyEdge) {
    for (const id of truth.order) {
      const lines = importedLines.get(id);
      if (!lines || lines.empty) continue;
      for (const sample of need(truthSamples.get(id), '取樣'))
        missing[classOf(sample.stretch)].push(lines.distance(sample.xyz));
    }
  }

  // 零件：數量、名稱、種類、顏色、上下、封口
  const colors = need(shoe.colorways[Object.keys(shoe.colorways)[0] ?? ''], '配色方案').assign;
  const one = truth.order.filter((id) => importedOf.get(id)?.length === 1);
  const importedId = (id: string) => at(need(importedOf.get(id), '零件'), 0);
  const codes = one.filter(
    (id) => need(shoe.parts[importedId(id)], '零件').code === need(truth.parts[id], '零件').code,
  ).length;
  const colored = one.filter(
    (id) => colors[importedId(id)]?.color === need(truth.parts[id], '零件').color,
  ).length;
  let orderPairs = 0;
  let orderKept = 0;
  for (const a of one) {
    for (const b of one) {
      const [pa, pb] = [need(truth.parts[a], '零件'), need(truth.parts[b], '零件')];
      if (pa.layer >= pb.layer || !pa.sides.some((side) => pb.sides.includes(side))) continue;
      orderPairs += 1;
      if (need(shoe.parts[importedId(a)], '零件').layer < need(shoe.parts[importedId(b)], '零件').layer)
        orderKept += 1;
    }
  }
  const open = new Set(
    result.diagnostics.filter((entry) => entry.code === 'part-boundary-open').map((entry) => entry.at),
  );
  const crossing = truth.order.filter((id) => need(truth.parts[id], '零件').sides.length === 2);
  const crossingClosed = crossing.filter(
    (id) => importedOf.get(id)?.length === 1 && !open.has(`parts.${importedId(id)}`),
  ).length;

  // 車線：每個零件上有幾道、離邊多遠
  const wanted = truth.order.flatMap((id) =>
    (truth.stitch_rows[id] ?? [])
      .filter((row) => Object.values(row.sides).some((runs) => runs > 0))
      .map((row) => ({ id, inset: row.inset, dashed: row.style === 'straight' || row.style === 'zigzag' })),
  );
  const got = result.placement.rows.map((row) => ({
    id: truthOf.get(result.emitted.partIds.get(row.part) ?? '') ?? `？${row.part.name}`,
    inset: row.inset,
    dashed: row.kind === 'stitch',
    used: false,
  }));
  let insetWorst = 0;
  const rowsUnmatched: string[] = [];
  let rowsMatched = 0;
  for (const row of wanted) {
    const candidates = got.filter(
      (entry) => !entry.used && entry.id === row.id && entry.dashed === row.dashed,
    );
    const nearest = candidates.sort(
      (a, b) => Math.abs(a.inset - row.inset) - Math.abs(b.inset - row.inset),
    )[0];
    if (!nearest || Math.abs(nearest.inset - row.inset) > 1.2) {
      rowsUnmatched.push(`${row.id} 離邊 ${String(row.inset)}`);
      continue;
    }
    nearest.used = true;
    rowsMatched += 1;
    insetWorst = Math.max(insetWorst, Math.abs(nearest.inset - row.inset));
  }

  // 鞋眼
  const offsets = result.placement.eyelets.map((eyelet) =>
    Math.min(
      ...truth.eyelets
        .filter((entry) => entry.side === eyelet.side)
        .map((entry) => distance3(entry.xyz, eyelet.xyz)),
    ),
  );

  // 面積
  const areas: { part: string; side: ChartId; imported: number; whole: number; visible: number }[] = [];
  for (const id of truth.order) {
    for (const side of SIDES) {
      const known = truth.areas_mm2[id]?.[side];
      if (!known) continue;
      const pieces = (importedOf.get(id) ?? []).flatMap((imported) => partOfId.get(imported)?.pieces ?? []);
      const imported = pieces
        .filter((piece) => piece.side === side)
        .reduce((sum, piece) => sum + placer.area(piece), 0);
      areas.push({
        part: id,
        side,
        imported: round(imported, 5),
        whole: round(known.whole, 5),
        visible: round(known.visible, 5),
      });
    }
  }

  const spreads = (values: Record<ClassName, number[]>): Record<ClassName, Spread> => ({
    facing: spread(values.facing),
    oblique: spread(values.oblique),
    unfaithful: spread(values.unfaithful),
  });
  return {
    error: spreads(error),
    missing: spreads(missing),
    facingBySide: { lateral: spread(bySide.lateral), medial: spread(bySide.medial) },
    facingByPart: Object.fromEntries([...byPart.entries()].map(([id, values]) => [id, spread(values)])),
    parts: {
      expected: truth.order.length,
      imported: Object.keys(shoe.parts).length,
      matched: one.length,
      codes,
      colors: colored,
      orderPairs,
      orderKept,
      crossing: crossing.length,
      crossingClosed,
      unmatched: truth.order.filter((id) => !importedOf.has(id)),
      extra,
    },
    stitching: {
      expected: wanted.length,
      imported: got.length,
      matched: rowsMatched,
      insetWorst: round(insetWorst),
      unmatched: rowsUnmatched,
      extra: got.filter((entry) => !entry.used).map((entry) => `${entry.id} 離邊 ${entry.inset.toFixed(2)}`),
    },
    eyelets: {
      expected: truth.eyelets.length,
      imported: result.placement.eyelets.length,
      offset: spread(offsets),
      drift: round(Math.max(0, ...result.placement.eyeletRows.map((row) => row.drift))),
    },
    areas,
    zones: { share: round(total > 0 ? flagged.length / total : 0), points: flagged },
  };
}
