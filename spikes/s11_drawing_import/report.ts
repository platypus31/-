// 匯入流程第五段（後半）：匯入報告。給人看的：哪些認出來、哪些沒有、哪裡不準，以及一張疊圖。
//
// 疊圖把原圖（淡色的色塊）和匯入之後的設計（從楦面畫回每個視圖的線）疊在一起：
// 藍線貼在色塊的邊上就是對的；橘色的粗線是「這個視圖上不準的地方」（畫面 1 公釐等於楦面 3 公釐以上）。
import type { Vec2 } from '@shoemaker/geom';
import type { ChartId } from '@shoemaker/model';
import type { Loop } from './drawing';
import type { Note } from './interpret';
import { distance3, SIDES, type LastViews, type UpperView } from './last';
import type { ImportResult } from './pipeline';
import { isCenter, Placer, type PlacedPart } from './place';
import { edgeSamples, partEdges, type Sample } from './sample';
import { at, round } from './util';

export interface Zone {
  readonly part: string;
  /** 在哪一側。貼著前後中線的線兩側都算，這裡記外側 */
  readonly side: ChartId;
  /** 這一段在楦面上多長（公釐） */
  readonly length: number;
  /** 貼著中線的那一段（側面圖上完全看不出位置），或是一般的曲線 */
  readonly kind: 'center-line' | 'curve';
  /** 楦面上的取樣點，量測用來核對「不準的地方都標到了」 */
  readonly points: readonly (readonly [number, number, number])[];
}

export interface ImportReport {
  readonly source: { readonly format: string; readonly generator: string | null; readonly units: string };
  readonly views: readonly {
    view: string;
    layer: string;
    method: string;
    notes: readonly string[];
    parts: number;
    lines: number;
    eyelets: number;
  }[];
  readonly recognised: readonly {
    name: string;
    code: string | null;
    layer: number;
    color: string | null;
    sides: readonly ChartId[];
    /** 怎麼來的：drawn 照圖貼、joined 內外兩側接起來、mirrored 有一側是鏡射的、other-view 由俯視或後視貼 */
    how: string;
  }[];
  readonly details: { stitchRows: number; eyelets: number; written: number };
  /** 沒處理、沒認出來、或另外處理的東西，照種類排 */
  readonly notes: readonly Note[];
  readonly unfaithful: { readonly share: number; readonly length: number; readonly zones: readonly Zone[] };
  readonly counts: ImportResult['emitted']['counts'];
  readonly operations: readonly { op: string; steps: number }[];
  readonly diagnostics: Readonly<Record<string, number>>;
  readonly rejections: number;
  readonly timings: ImportResult['timings'];
}

/** 連續符合條件的幾段。`least` 是一段最少要有幾個（畫線至少要兩個點）。 */
function runs<T>(items: readonly T[], keep: (item: T) => boolean, least = 1): T[][] {
  const found: T[][] = [];
  let current: T[] = [];
  for (const item of items) {
    if (keep(item)) current.push(item);
    else {
      if (current.length >= least) found.push(current);
      current = [];
    }
  }
  if (current.length >= least) found.push(current);
  return found;
}

function howOf(part: PlacedPart): string {
  if (part.pieces.some((piece) => piece.view === 'top' || piece.view === 'back')) return 'other-view';
  if (part.pieces.some((piece) => piece.mirrored))
    return new Set(part.pieces.map((piece) => piece.side)).size > 1 ? 'joined+mirrored' : 'mirrored';
  return new Set(part.pieces.map((piece) => piece.side)).size > 1 ? 'joined' : 'drawn';
}

export function report(result: ImportResult, last: LastViews): ImportReport {
  const limit = result.settings.multiView.stretch;
  const shoe = result.emitted.shoe;
  const zones: Zone[] = [];
  let total = 0;
  let flagged = 0;
  const lengthOf = (list: readonly Sample[]) =>
    list.slice(1).reduce((sum, point, index) => sum + distance3(at(list, index).xyz, point.xyz), 0);
  // 看的是寫進設計檔的線（擬合之後的），不是擬合之前的取樣：使用者拿到的是前者
  for (const [part, id] of result.emitted.partIds) {
    for (const edge of partEdges(shoe, id)) {
      const { samples, side } = edgeSamples(last, shoe, edge);
      total += lengthOf(samples);
      for (const run of runs(samples, (sample) => sample.stretch > limit)) {
        const length = lengthOf(run);
        flagged += length;
        zones.push({
          part: part.name,
          side: side ?? 'lateral',
          length: round(length),
          kind: side === null ? 'center-line' : 'curve',
          points: run.map((sample) => [
            round(sample.xyz[0], 5),
            round(sample.xyz[1], 5),
            round(sample.xyz[2], 5),
          ]),
        });
      }
    }
  }
  const diagnostics: Record<string, number> = {};
  for (const entry of result.diagnostics) diagnostics[entry.code] = (diagnostics[entry.code] ?? 0) + 1;
  return {
    source: result.drawing.source,
    views: result.interpretation.views.map((drawn) => {
      const mapping = result.views.find((view) => view.drawn === drawn)?.mapping;
      return {
        view: drawn.view,
        layer: drawn.layer,
        method: mapping?.method ?? 'none',
        notes: mapping?.notes ?? [],
        parts: drawn.parts.length,
        lines: drawn.lines.length,
        eyelets: drawn.eyelets.length,
      };
    }),
    recognised: result.placement.parts.map((part) => ({
      name: part.name,
      code: part.code,
      layer: part.layer,
      color: part.fill,
      sides: SIDES.filter((side) => [part.outer, ...part.holes].flat().some((edge) => edge.side === side)),
      how: howOf(part),
    })),
    details: {
      stitchRows: result.placement.rows.length,
      eyelets: result.placement.eyelets.length,
      written: result.emitted.counts.details,
    },
    notes: result.notes,
    unfaithful: { share: round(total > 0 ? flagged / total : 0), length: round(flagged), zones },
    counts: result.emitted.counts,
    operations: result.emitted.operations.map((operation) => ({
      op: operation.op,
      steps: operation.op === 'batch' ? operation.ops.length : 1,
    })),
    diagnostics,
    rejections: result.emitted.rejections.length,
    timings: result.timings,
  };
}

// ── 疊圖 ──────────────────────────────────────────────────────────────────────

function n(value: number): string {
  return String(Math.round(value * 100) / 100);
}

function pathOf(loops: readonly Loop[]): string {
  return loops
    .map((loop) => {
      const first = loop.segments[0];
      if (!first) return '';
      const body = loop.segments.map(
        (segment) =>
          `C${segment
            .slice(1)
            .map((point) => `${n(point[0])},${n(point[1])}`)
            .join(' ')}`,
      );
      return `M${n(first[0][0])},${n(first[0][1])}${body.join('')}${loop.closed ? 'Z' : ''}`;
    })
    .join('');
}

function polyline(points: readonly Vec2[], style: string): string {
  return points.length < 2
    ? ''
    : `<polyline points="${points.map((point) => `${n(point[0])},${n(point[1])}`).join(' ')}" ${style}/>`;
}

export interface OverlayOptions {
  /** 只畫這個範圍（圖上的公釐）；不給就是整張畫板 */
  readonly crop?: { readonly x: number; readonly y: number; readonly width: number; readonly height: number };
  readonly title?: string;
}

/** 原圖與匯入結果的疊圖（SVG 文字）。單位是圖上的公釐。 */
export function overlay(result: ImportResult, last: LastViews, options: OverlayOptions = {}): string {
  const placer = new Placer(last, result.settings);
  const limit = result.settings.multiView.stretch;
  const board = result.drawing.artboard;
  const box = options.crop ?? { x: 0, y: 0, width: board.width, height: board.height };
  const out: string[] = [
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${n(box.x)} ${n(box.y)} ${n(box.width)} ${n(box.height)}" width="${n(box.width)}mm" height="${n(box.height)}mm">`,
    `<rect x="${n(box.x)}" y="${n(box.y)}" width="${n(box.width)}" height="${n(box.height)}" fill="#ffffff"/>`,
  ];
  const fine = 'fill="none" stroke-linejoin="round" stroke-linecap="round"';
  for (const { drawn, mapping } of result.views) {
    const view = drawn.view as UpperView;
    out.push(`<g id="${view}">`);
    // 原圖：淡色的色塊與灰色的邊
    for (const part of drawn.parts) {
      out.push(
        `<path d="${pathOf([part.outer, ...part.holes])}" fill="${part.fill ?? '#cccccc'}" fill-opacity="0.3" fill-rule="evenodd" stroke="#8a8f96" stroke-width="0.25"/>`,
      );
    }
    for (const line of drawn.lines) {
      out.push(
        `<path d="${pathOf([{ closed: false, segments: line.segments }])}" fill="none" stroke="#8a8f96" stroke-width="0.25"/>`,
      );
    }
    // 對位的結果：鞋楦的輪廓（楦底線、中線、統口線）畫在圖上。圖的外緣貼著它，就是對得準
    if (view === 'lateral' || view === 'medial') {
      for (const line of last.silhouette(view)) {
        out.push(
          polyline(
            line.map((point) => mapping.toDrawing(point)),
            `${fine} stroke="#1a7f37" stroke-width="0.3" stroke-dasharray="1.6 1.2"`,
          ),
        );
      }
    }
    // 匯入的結果：從楦面畫回這個視圖
    const show = (side: ChartId, uv: Vec2): Vec2 => mapping.toDrawing(last.show(view, side, uv));
    const side = view === 'top' || view === 'back';
    // 後視圖只畫到後跟往前一段，再往前的地方（前掌比後跟寬，從後面也看得到）不畫回來
    const reach = result.settings.views.back.reach ?? Infinity;
    const shown = (chart: ChartId, uv: Vec2): boolean =>
      !side ||
      (last.seen(view, chart, uv) &&
        (view !== 'back' || last.space.charts[chart].to3d(uv)[0] <= last.heel + reach));
    for (const part of result.placement.parts) {
      for (const edge of [part.outer, ...part.holes].flat()) {
        if (!last.sides(view).includes(edge.side)) continue;
        const points = placer.edgeUv(edge).map((uv) => ({
          at: show(edge.side, uv),
          seen: shown(edge.side, uv),
          off: isCenter(edge) ? !side : last.stretchAt(view, edge.side, uv) > limit,
        }));
        for (const run of runs(points, (point) => point.seen && point.off, 2)) {
          out.push(
            polyline(
              run.map((point) => point.at),
              `${fine} stroke="#f28c28" stroke-width="1.3" stroke-opacity="0.75"`,
            ),
          );
        }
        for (const run of runs(points, (point) => point.seen, 2)) {
          out.push(
            polyline(
              run.map((point) => point.at),
              `${fine} stroke="#0b5fff" stroke-width="0.4"`,
            ),
          );
        }
        if (!side && edge.kind === 'curve') {
          const start = at(points, 0).at;
          out.push(`<circle cx="${n(start[0])}" cy="${n(start[1])}" r="0.55" fill="#10233f"/>`);
        }
      }
    }
    for (const row of result.placement.rows) {
      for (const run of row.runs) {
        if (view !== run.side) continue;
        out.push(
          polyline(
            run.uv.map((uv) => show(run.side, uv)),
            `${fine} stroke="#c2185b" stroke-width="0.3"`,
          ),
        );
      }
    }
    for (const eyelet of result.placement.eyelets) {
      if (!last.sides(view).includes(eyelet.side) || !shown(eyelet.side, eyelet.uv)) continue;
      const center = show(eyelet.side, eyelet.uv);
      out.push(
        `<circle cx="${n(center[0])}" cy="${n(center[1])}" r="${n(eyelet.radius / mapping.scale)}" fill="none" stroke="#c2185b" stroke-width="0.35"/>`,
      );
    }
    out.push('</g>');
  }
  const x = box.x + 6;
  const y = box.y + box.height - 33;
  const text = (dy: number, label: string) =>
    `<text x="${n(x + 12)}" y="${n(y + dy + 1.4)}" font-size="4.2" font-family="sans-serif" fill="#30363d">${label}</text>`;
  out.push(
    options.title
      ? `<text x="${n(x)}" y="${n(y - 6)}" font-size="5.2" font-family="sans-serif" fill="#10233f">${options.title}</text>`
      : '',
    `<rect x="${n(x)}" y="${n(y - 2)}" width="9" height="4" fill="#9aa1a8" fill-opacity="0.3" stroke="#8a8f96" stroke-width="0.25"/>`,
    text(0, '原圖的色塊與線'),
    `<line x1="${n(x)}" y1="${n(y + 7)}" x2="${n(x + 9)}" y2="${n(y + 7)}" stroke="#0b5fff" stroke-width="0.5"/>`,
    text(7, '匯入之後的零件邊界（從楦面畫回來）；圓點是節點'),
    `<line x1="${n(x)}" y1="${n(y + 14)}" x2="${n(x + 9)}" y2="${n(y + 14)}" stroke="#f28c28" stroke-width="1.3" stroke-opacity="0.75"/>`,
    text(14, '這個視圖上不準的地方（畫面 1 公釐等於楦面 3 公釐以上）'),
    `<line x1="${n(x)}" y1="${n(y + 21)}" x2="${n(x + 9)}" y2="${n(y + 21)}" stroke="#c2185b" stroke-width="0.4"/>`,
    text(21, '認出來的車線與鞋眼'),
    `<line x1="${n(x)}" y1="${n(y + 28)}" x2="${n(x + 9)}" y2="${n(y + 28)}" stroke="#1a7f37" stroke-width="0.4" stroke-dasharray="1.6 1.2"/>`,
    text(28, '對位之後鞋楦的輪廓（楦底線、中線、統口線）'),
    '</svg>',
  );
  return out.filter((line) => line !== '').join('\n');
}
