// 匯入流程第五段（前半）：把貼到楦面的結果變成操作，套在一份空白的設計檔上。
//
// 線網（點、線、零件）與配色一律經由操作層寫入，整張圖包成一個 `batch`：在歷程裡是一步，復原一次全部回去。
// 代號用固定的種子產生，同一張圖匯入兩次得到同一份文件。
//
// 車線與鞋眼是細節（`details`）。細節目前還沒有「寫入」的操作（等階段 1b），
// 所以這裡直接把細節組成物件放進文件，再整份過一次 `parseShoe`；之後有了操作，這一小段要改成送操作。
import { seededRandom, type Cubic, type Vec2 } from '@shoemaker/geom';
import {
  apply,
  BATCH_LIMIT,
  lineParameter,
  newId,
  parseShoe,
  type ChartId,
  type Detail,
  type Locator,
  type Operation,
  type Point,
  type Rejection,
  type Shoe,
  type SingleOperation,
} from '@shoemaker/model';
import type { Note } from './interpret';
import type { PlacedEdge, PlacedNode, PlacedPart, Placement, Placer } from './place';
import { fitCubic, need, sampleCubic } from './util';

export interface EmitOptions {
  /** 代號的亂數種子 */
  readonly seed: number;
  /** 顏色寫進哪個配色方案（要已經在空白的設計檔裡） */
  readonly colorway: string;
  readonly locate: Locator;
}

export interface Emitted {
  readonly shoe: Shoe;
  /** 送出去的操作（通常是一個 batch；超過上限時分成幾個） */
  readonly operations: readonly Operation[];
  readonly rejections: readonly Rejection[];
  /** 每個零件的代號 */
  readonly partIds: ReadonlyMap<PlacedPart, string>;
  /** 每條曲線擬合成一段三次貝茲之後，離取樣點最遠多少（地圖上的公釐） */
  readonly fitErrors: readonly number[];
  readonly counts: { points: number; edges: number; shared: number; parts: number; details: number };
  readonly notes: readonly Note[];
}

type Writable<T> = { -readonly [K in keyof T]: T[K] };

export function emit(placement: Placement, base: Shoe, placer: Placer, options: EmitOptions): Emitted {
  const random = seededRandom(options.seed);
  const used = new Set<string>([
    ...Object.keys(base.points),
    ...Object.keys(base.edges),
    ...Object.keys(base.parts),
    ...Object.keys(base.details),
  ]);
  const fresh = (kind: 'point' | 'edge' | 'part' | 'detail'): string => {
    const id = newId(kind, random, (candidate) => used.has(candidate));
    used.add(id);
    return id;
  };
  const weld = placer.settings.placement.weld;
  const notes: Note[] = [];
  const ops: SingleOperation[] = [];
  const fitErrors: number[] = [];
  let pulled = 0;

  // 點：同一個位置（差不到 weld）只留一個，相鄰零件共用的節點才會是同一個點
  const points = new Map<string, Point>();
  const pending = new Map<string, Point>();
  const idOf = new Map<PlacedNode, string>();
  const near = (a: Point, b: Point): boolean => {
    if ('at' in a && 'at' in b)
      return a.on === b.on && Math.hypot(a.at[0] - b.at[0], a.at[1] - b.at[1]) <= weld;
    if ('at' in a || 'at' in b) return false;
    const shared = lineParameter(b, a.on);
    return shared !== null && Math.abs(shared - a.t) * placer.last.lineLength(a.on) <= weld;
  };
  const pointId = (node: PlacedNode, avoid?: string): string => {
    const known = idOf.get(node);
    if (known !== undefined && known !== avoid) return known;
    let id: string | undefined;
    for (const [candidate, point] of points) {
      if (candidate !== avoid && near(point, node.point)) {
        id = candidate;
        break;
      }
    }
    if (id === undefined) {
      id = fresh('point');
      points.set(id, node.point);
      pending.set(id, node.point);
    }
    idOf.set(node, id);
    return id;
  };
  const uvOf = (id: string, side: ChartId): Vec2 =>
    need(placer.last.space.onChart(need(points.get(id), '點'), side), '點在地圖上的位置');

  // 線：兩端相同、外形也幾乎相同的線只留一條（相鄰零件共用的邊）
  interface Made {
    id: string;
    from: string;
    to: string;
    on: string;
    curve: Cubic | null;
  }
  const made: Made[] = [];
  const byEnds = new Map<string, Made[]>();
  let shared = 0;
  const close = (a: Vec2, b: Vec2): boolean => Math.hypot(a[0] - b[0], a[1] - b[1]) <= 4 * weld;
  const segment = (edge: PlacedEdge): { edge: string; dir: 1 | -1 } | null => {
    const from = pointId(edge.from);
    let to = pointId(edge.to);
    if (from === to) {
      if (edge.kind === 'line') return null;
      to = pointId(edge.to, from);
    }
    const on = edge.kind === 'line' ? edge.line : edge.side;
    let curve: Cubic | null = null;
    if (edge.kind === 'curve') {
      const fitted = fitCubic([uvOf(from, edge.side), ...edge.samples.slice(1, -1), uvOf(to, edge.side)]);
      curve = fitted.curve;
      fitErrors.push(fitted.error);
      // 擬合出來的曲線不能跑到楦面的範圍外（貼著邊界、取樣點又擠在一起的時候把手會甩出去）：
      // 跑出去就把兩支把手往端點收，收到整條線回到範圍裡為止
      const [start, first, second, end] = fitted.curve;
      let keep = 1;
      while (keep > 0.01 && !sampleCubic(curve, 12).every((point) => placer.last.within(edge.side, point))) {
        keep /= 2;
        curve = [
          start,
          [start[0] + (first[0] - start[0]) * keep, start[1] + (first[1] - start[1]) * keep],
          [end[0] + (second[0] - end[0]) * keep, end[1] + (second[1] - end[1]) * keep],
          end,
        ];
      }
      if (keep < 1) pulled += 1;
    }
    const key = [from, to].sort().join('|');
    for (const other of byEnds.get(key) ?? []) {
      if (other.on !== on) continue;
      const forward = other.from === from;
      if (!curve || !other.curve) {
        if (!curve && !other.curve) {
          shared += 1;
          return { edge: other.id, dir: forward ? 1 : -1 };
        }
        continue;
      }
      const same = forward
        ? close(curve[1], other.curve[1]) && close(curve[2], other.curve[2])
        : close(curve[1], other.curve[2]) && close(curve[2], other.curve[1]);
      if (same) {
        shared += 1;
        return { edge: other.id, dir: forward ? 1 : -1 };
      }
    }
    const id = fresh('edge');
    const entry: Made = { id, from, to, on, curve };
    made.push(entry);
    byEnds.set(key, [...(byEnds.get(key) ?? []), entry]);
    const extra: Record<string, Point> = {};
    for (const end of [from, to]) {
      const point = pending.get(end);
      if (point) {
        extra[end] = point;
        pending.delete(end);
      }
    }
    const body =
      edge.kind === 'line'
        ? { on: edge.line, from, to }
        : {
            on: edge.side,
            from,
            to,
            h1: [
              need(curve, '曲線')[1][0] - need(curve, '曲線')[0][0],
              need(curve, '曲線')[1][1] - need(curve, '曲線')[0][1],
            ] as [number, number],
            h2: [
              need(curve, '曲線')[2][0] - need(curve, '曲線')[3][0],
              need(curve, '曲線')[2][1] - need(curve, '曲線')[3][1],
            ] as [number, number],
          };
    ops.push(
      Object.keys(extra).length > 0
        ? { op: 'add-edge', id, edge: body, points: extra }
        : { op: 'add-edge', id, edge: body },
    );
    return { edge: id, dir: 1 };
  };

  const partIds = new Map<PlacedPart, string>();
  const edgeIds = new Map<PlacedEdge, string>();
  for (const part of placement.parts) {
    const loop = (edges: readonly PlacedEdge[]) =>
      edges.flatMap((edge) => {
        const found = segment(edge);
        if (found) edgeIds.set(edge, found.edge);
        return found ? [found] : [];
      });
    const boundary = loop(part.outer);
    const holes = part.holes.map(loop).filter((hole) => hole.length > 0);
    if (boundary.length === 0) continue;
    const id = fresh('part');
    partIds.set(part, id);
    ops.push({
      op: 'create-part',
      id,
      part: {
        ...(part.code === null ? {} : { code: part.code }),
        ...(part.name === '' ? {} : { name: part.name }),
        layer: part.layer,
        boundary,
        ...(holes.length > 0 ? { holes } : {}),
      },
    });
    if (part.fill !== null)
      ops.push({ op: 'assign', colorway: options.colorway, part: id, color: part.fill });
  }

  // 套用：包成 batch。一個 batch 有上限，超過就分成幾個（那樣在歷程裡會是幾步）
  let shoe = base;
  const operations: Operation[] = [];
  const rejections: Rejection[] = [];
  for (let start = 0; start < ops.length; start += BATCH_LIMIT) {
    const operation: Operation = {
      op: 'batch',
      name: '匯入設計圖',
      ops: ops.slice(start, start + BATCH_LIMIT),
    };
    operations.push(operation);
    const outcome = apply(shoe, operation, { locate: options.locate });
    if (outcome.ok) shoe = outcome.shoe;
    else rejections.push(...outcome.rejections);
  }
  if (operations.length > 1) {
    notes.push({
      kind: 'batch-split',
      where: '/',
      reason: `操作有 ${String(ops.length)} 個，超過一個 batch 的上限，分成 ${String(operations.length)} 個`,
    });
  }

  // 細節：直接組成物件放進文件（還沒有寫細節的操作）
  const details: Record<string, Detail> = {};
  const paints: Record<string, { color: string }> = {};
  const round = (value: number) => Math.round(value * 1000) / 1000;
  const edgesOf = (edges: readonly PlacedEdge[]): string[] => [
    ...new Set(edges.flatMap((edge) => edgeIds.get(edge) ?? [])),
  ];
  if (rejections.length === 0) {
    for (const row of placement.rows) {
      const part = partIds.get(row.part);
      const edges = edgesOf(row.edges);
      if (part === undefined || edges.length === 0) {
        notes.push({
          kind: 'detail-skipped',
          where: `/${row.part.name}`,
          reason: '這一道線找不到它沿著零件的哪條邊：沒有寫進設計檔',
        });
        continue;
      }
      const id = fresh('detail');
      const inset = round(row.inset);
      details[id] =
        row.kind === 'stitch'
          ? { kind: 'stitch', part, edges, inset, style: row.style }
          : { kind: row.kind, part, edges, inset, width: Math.max(round(row.width), 0.001) };
      paints[id] = { color: row.color };
    }
    for (const row of placement.eyeletRows) {
      const part = partIds.get(row.part);
      const edges = edgesOf(row.edges);
      if (part === undefined || edges.length === 0) continue;
      const id = fresh('detail');
      details[id] = {
        kind: 'eyelets',
        part,
        edges,
        inset: round(row.inset),
        at: row.at.map((value) => Math.round(value * 1e6) / 1e6),
        radius: Math.max(round(row.radius), 0.001),
      };
      if (row.color !== null) paints[id] = { color: row.color };
    }
    if (Object.keys(details).length > 0) {
      const plain = JSON.parse(JSON.stringify(shoe)) as Writable<Shoe> & {
        colorways: Record<string, { details: Record<string, unknown> }>;
      };
      plain.details = { ...plain.details, ...details };
      const colorway = plain.colorways[options.colorway];
      if (colorway) colorway.details = { ...colorway.details, ...paints };
      shoe = parseShoe(plain);
    }
  }

  if (pulled > 0) {
    notes.push({
      kind: 'curve-pulled-in',
      where: '/',
      reason: `有 ${String(pulled)} 條線擬合之後跑到楦面的範圍外，把手已經往回收`,
    });
  }
  return {
    shoe,
    operations,
    rejections,
    partIds,
    fitErrors,
    counts: {
      points: points.size,
      edges: made.length,
      shared,
      parts: partIds.size,
      details: Object.keys(details).length,
    },
    notes,
  };
}

/** 做一份空白的設計檔來收匯入的結果：綁到鞋楦、有一個空的配色方案（建立配色方案還沒有操作）。 */
export function blankShoe(
  template: unknown,
  last: { id: string; hash: string },
  colorway: string,
  name: string,
): Shoe {
  const start = template as Record<string, unknown>;
  return parseShoe({
    ...start,
    id: 'shoe_imported',
    name,
    last,
    colorways: { [colorway]: { name: '圖上的顏色', assign: {}, details: {}, sole: {} } },
  });
}
