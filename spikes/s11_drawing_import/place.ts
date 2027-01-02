// 匯入流程第四段：貼到楦面。每個視圖判讀出來的東西 + 對位的結果 + 鞋楦 → 楦面上的零件、車線、鞋眼。
//
// 這一段只吃前三段交過來的資料，不知道來源是什麼格式。做的事：
//  - 側面圖的每個零件：節點靠近基準線就掛到線上；整段貼著基準線的變成「沿著基準線走的線」；
//    其餘的取樣、打到楦面、換成地圖座標（落在輪廓外的找最近的楦面邊界）。
//  - 側面圖不準的地方（畫面 1 公釐等於楦面 3 公釐以上），有俯視或後視就改用那個視圖上同名零件最近的線。
//  - 同名的零件在內外兩側都有、而且都有一段貼著同一條中線，就在中線上接成同一個點，零件封口。
//  - 沒有內側圖（或沒有外側圖）時，用通用座標把另一側鏡射過去。
//  - 圖層的上下變成疊合順序；車線找出屬於哪個零件、離邊多遠；鞋眼換成楦面上的位置。
// 曲線在這裡只留地圖上的取樣點；擬合成三次貝茲是下一段（emit.ts）的事，因為接合之後端點才定下來。
import type { Vec2 } from '@shoemaker/geom';
import { lineParameter, type ChartId, type DatumLineId, type Point } from '@shoemaker/model';
import type { Vec3 } from '../s2_last_charts/charts';
import type { Loop } from './drawing';
import { loopPoints, ringArea, type DrawnLine, type Note, type Resolve, type ViewDrawing } from './interpret';
import { CENTER_LINES, distance3, FEATHER, SIDES, type LastViews, type UpperView } from './last';
import type { ViewMapping } from './register';
import { plainName, type ImportSettings } from './settings';
import { at, need, quantile, sampleCubic } from './util';

/** 節點。接合時會把兩個節點改成同一個位置，所以包一層、內容可以換。 */
export interface PlacedNode {
  point: Point;
}

export interface CurveEdge {
  readonly kind: 'curve';
  readonly side: ChartId;
  from: PlacedNode;
  to: PlacedNode;
  /** 地圖上的取樣點，含兩端 */
  samples: Vec2[];
}

export interface LineEdge {
  readonly kind: 'line';
  readonly line: DatumLineId;
  readonly side: ChartId;
  from: PlacedNode;
  to: PlacedNode;
}

export type PlacedEdge = CurveEdge | LineEdge;

/** 一個視圖上的一個色塊貼到楦面之後的樣子（還沒和另一側接起來）。 */
export interface PlacedPiece {
  readonly view: UpperView;
  readonly side: ChartId;
  readonly name: string;
  readonly code: string | null;
  readonly fill: string | null;
  /** 在那個視圖上由下往上排第幾 */
  readonly order: number;
  outer: PlacedEdge[];
  readonly holes: PlacedEdge[][];
  readonly mirrored: boolean;
  readonly where: string;
}

export interface PlacedPart {
  readonly name: string;
  readonly code: string | null;
  readonly fill: string | null;
  readonly outer: PlacedEdge[];
  readonly holes: PlacedEdge[][];
  readonly pieces: PlacedPiece[];
  /** 疊合順序，數字大的在上面 */
  layer: number;
}

export interface StitchRow {
  readonly part: PlacedPart;
  /** 虛線是車線，實線照設定當成壓紋線或膠條 */
  readonly kind: 'stitch' | 'emboss-line' | 'bead';
  readonly style: 'straight' | 'zigzag';
  readonly inset: number;
  /** 這一道沿著零件的哪幾條邊 */
  readonly edges: PlacedEdge[];
  readonly runs: { readonly side: ChartId; readonly uv: Vec2[] }[];
  readonly color: string;
  readonly width: number;
  readonly dash: readonly number[];
}

export interface PlacedEyelet {
  readonly side: ChartId;
  readonly uv: Vec2;
  readonly xyz: Vec3;
  readonly radius: number;
  readonly color: string | null;
  /** 哪幾個視圖上都畫了它 */
  readonly views: UpperView[];
  readonly stretch: number;
}

export interface EyeletRow {
  readonly part: PlacedPart;
  readonly side: ChartId;
  readonly edges: PlacedEdge[];
  readonly inset: number;
  readonly at: number[];
  readonly radius: number;
  readonly color: string | null;
  /** 照「沿邊的比例、離邊多遠」算回去的位置，和圖上的位置最多差多少（楦面上的公釐） */
  readonly drift: number;
}

export interface Placement {
  readonly parts: PlacedPart[];
  readonly pieces: PlacedPiece[];
  readonly rows: StitchRow[];
  readonly eyelets: PlacedEyelet[];
  readonly eyeletRows: EyeletRow[];
  readonly notes: Note[];
  readonly stats: {
    /** 側面圖上取了幾個點、其中幾個在不準的地方、幾個改用了俯視或後視的線 */
    samples: number;
    unfaithful: number;
    replaced: number;
    /** 內外兩側接起來的零件數，以及用鏡射補出來的色塊數 */
    joined: number;
    mirrored: number;
  };
}

export interface RegisteredView {
  readonly drawn: ViewDrawing;
  readonly mapping: ViewMapping;
}

const TOE: Point = { on: 'front-center', t: 0 };
const HEEL: Point = { on: 'back-center', t: 0 };

function isUpperView(view: string): view is UpperView {
  return view === 'lateral' || view === 'medial' || view === 'top' || view === 'back';
}

function distance2(a: Vec2, b: Vec2): number {
  return Math.hypot(a[0] - b[0], a[1] - b[1]);
}

function polylineLength(points: readonly Vec2[]): number {
  let total = 0;
  for (let k = 1; k < points.length; k++) total += distance2(at(points, k - 1), at(points, k));
  return total;
}

/** 點到折線的距離，以及最近的位置在折線上的弧長。 */
function toPolyline(
  point: Vec2,
  line: readonly Vec2[],
): { distance: number; along: number; at: Vec2; index: number } {
  let best = { distance: Infinity, along: 0, at: at(line, 0), index: 0 };
  let walked = 0;
  for (let k = 0; k + 1 < line.length; k++) {
    const [a, b] = [at(line, k), at(line, k + 1)];
    const [dx, dy] = [b[0] - a[0], b[1] - a[1]];
    const squared = dx * dx + dy * dy;
    const ratio =
      squared === 0
        ? 0
        : Math.min(Math.max(((point[0] - a[0]) * dx + (point[1] - a[1]) * dy) / squared, 0), 1);
    const closest: Vec2 = [a[0] + ratio * dx, a[1] + ratio * dy];
    const distance = distance2(point, closest);
    const length = Math.sqrt(squared);
    if (distance < best.distance) best = { distance, along: walked + ratio * length, at: closest, index: k };
    walked += length;
  }
  return best;
}

function inside(point: Vec2, ring: readonly Vec2[]): boolean {
  let within = false;
  for (let k = 0, j = ring.length - 1; k < ring.length; j = k++) {
    const [a, b] = [at(ring, k), at(ring, j)];
    if (
      a[1] > point[1] !== b[1] > point[1] &&
      point[0] < ((b[0] - a[0]) * (point[1] - a[1])) / (b[1] - a[1]) + a[0]
    ) {
      within = !within;
    }
  }
  return within;
}

export function isCenter(edge: PlacedEdge): edge is LineEdge {
  return edge.kind === 'line' && CENTER_LINES.includes(edge.line);
}

/** 這一段的工具：鞋楦、設定，以及把節點與線換成地圖座標的幾個函式。 */
export class Placer {
  readonly last: LastViews;
  readonly settings: ImportSettings;

  constructor(last: LastViews, settings: ImportSettings) {
    this.last = last;
    this.settings = settings;
  }

  /** 節點在某張地圖上的位置。 */
  nodeUv(node: PlacedNode, side: ChartId): Vec2 {
    return need(this.last.space.onChart(node.point, side), '節點在地圖上的位置');
  }

  /** 一條線在地圖上的折線（含兩端）。沿著基準線走的線每隔約 1 公釐取一點。 */
  edgeUv(edge: PlacedEdge): Vec2[] {
    if (edge.kind === 'curve') {
      return [
        this.nodeUv(edge.from, edge.side),
        ...edge.samples.slice(1, -1),
        this.nodeUv(edge.to, edge.side),
      ];
    }
    const from = need(lineParameter(edge.from.point, edge.line), '起點在基準線上的比例');
    const to = need(lineParameter(edge.to.point, edge.line), '終點在基準線上的比例');
    const count = Math.max(1, Math.ceil(Math.abs(to - from) * this.last.lineLength(edge.line)));
    const points: Vec2[] = [];
    for (let k = 0; k <= count; k++) {
      points.push(
        need(
          this.last.space.locate(edge.line, from + ((to - from) * k) / count, edge.side),
          '基準線上的位置',
        ),
      );
    }
    return points;
  }

  private readonly rings = new Map<readonly PlacedEdge[], Map<ChartId, Vec2[]>>();

  /** 一圈線在某張地圖上圍出來的多邊形（只取那張地圖上的線）。算過的會記住，所以要等接合做完再問。 */
  ring(edges: readonly PlacedEdge[], side: ChartId): Vec2[] {
    const known = this.rings.get(edges) ?? new Map<ChartId, Vec2[]>();
    this.rings.set(edges, known);
    let ring = known.get(side);
    if (!ring) {
      ring = edges.filter((edge) => edge.side === side).flatMap((edge) => this.edgeUv(edge).slice(0, -1));
      known.set(side, ring);
    }
    return ring;
  }

  /** 一個色塊在自己那張地圖上的面積（扣掉挖空的）。 */
  area(piece: PlacedPiece): number {
    const outer = Math.abs(ringArea(this.ring(piece.outer, piece.side)));
    return (
      outer - piece.holes.reduce((sum, hole) => sum + Math.abs(ringArea(this.ring(hole, piece.side))), 0)
    );
  }

  contains(piece: PlacedPiece, uv: Vec2): boolean {
    if (!inside(uv, this.ring(piece.outer, piece.side))) return false;
    return !piece.holes.some((hole) => inside(uv, this.ring(hole, piece.side)));
  }
}

/** 零件在一條中線上蓋住的一段（線上的比例） */
interface Cover {
  readonly line: DatumLineId;
  readonly from: number;
  readonly to: number;
}

interface AltSample {
  readonly side: ChartId;
  readonly uv: Vec2;
  readonly xyz: Vec3;
  readonly stretch: number;
}

function reverseEdges(edges: readonly PlacedEdge[]): PlacedEdge[] {
  return [...edges].reverse().map((edge): PlacedEdge => {
    if (edge.kind === 'line') return { ...edge, from: edge.to, to: edge.from };
    return { ...edge, from: edge.to, to: edge.from, samples: [...edge.samples].reverse() };
  });
}

function replaceNode(edges: readonly PlacedEdge[], old: PlacedNode, next: PlacedNode) {
  for (const edge of edges) {
    if (edge.from === old) edge.from = next;
    if (edge.to === old) edge.to = next;
  }
}

export function place(
  views: readonly RegisteredView[],
  last: LastViews,
  settings: ImportSettings,
  resolve: Resolve,
): Placement {
  const placer = new Placer(last, settings);
  const { space } = last;
  const notes: Note[] = [];
  const note = (kind: string, where: string, reason: string) => notes.push({ kind, where, reason });
  const stats = { samples: 0, unfaithful: 0, replaced: 0, joined: 0, mirrored: 0 };
  const count = settings.placement.samples;
  const limit = settings.multiView.stretch;

  // ── 俯視與後視：同名零件的線，給側面圖不準的地方用 ──
  const alternatives = new Map<string, AltSample[]>();
  /**
   * 俯視與後視上，同名零件蓋住前後中線的哪幾段。側面圖上靠近中線的地方幾乎是側著看，
   * 看不出一條線是「在中線上」還是「離中線一兩公分」；俯視與後視正對著中線，看得出來
   */
  const coverage = new Map<string, Cover[]>();
  const across = (a: AltSample, b: AltSample): { line: DatumLineId; t: number } | null => {
    const middle: Vec3 = [(a.xyz[0] + b.xyz[0]) / 2, (a.xyz[1] + b.xyz[1]) / 2, (a.xyz[2] + b.xyz[2]) / 2];
    const found = CENTER_LINES.map((line) => ({ line, ...last.lineNearest(line, middle) })).sort(
      (x, y) => x.distance - y.distance,
    )[0];
    return found && found.distance <= Math.max(3, distance3(a.xyz, b.xyz))
      ? { line: found.line, t: found.t }
      : null;
  };
  const surfaceLoop = (view: UpperView, loop: Loop, mapping: ViewMapping): (AltSample | null)[] =>
    loopPoints(loop, count).map((point) => {
      const hit = last.hit(view, mapping.toView(point));
      return hit ? { ...hit, xyz: space.charts[hit.side].to3d(hit.uv) } : null;
    });
  if (settings.multiView.enabled) {
    for (const { drawn, mapping } of views) {
      if (drawn.view !== 'top' && drawn.view !== 'back') continue;
      const view = drawn.view;
      // 這個視圖上看得到的中線，每公釐一個位置，換成圖上的座標
      const reach = view === 'back' ? (settings.views.back.reach ?? Infinity) : Infinity;
      const seenAt = (line: DatumLineId, t: number): Vec2 | null => {
        if (space.lineSpace(line, t)[0] > last.heel + reach) return null;
        for (const side of last.sides(view)) {
          const uv = space.locate(line, t, side);
          if (uv && last.seen(view, side, uv)) return mapping.toDrawing(last.show(view, side, uv));
        }
        return null;
      };
      const visible = CENTER_LINES.map((line) => {
        const steps = Math.max(2, Math.ceil(last.lineLength(line)));
        return { line, steps, at: Array.from({ length: steps + 1 }, (_, k) => seenAt(line, k / steps)) };
      });
      for (const part of drawn.parts) {
        if (part.name === '') continue;
        const key = plainName(part.name);
        const found = alternatives.get(key) ?? [];
        for (const loop of [part.outer, ...part.holes]) {
          for (const sample of surfaceLoop(view, loop, mapping))
            if (sample && sample.stretch <= limit) found.push(sample);
        }
        alternatives.set(key, found);
        const ring = loopPoints(part.outer, count);
        const holes = part.holes.map((hole) => loopPoints(hole, count));
        const covers = (point: Vec2 | null): boolean =>
          point !== null && inside(point, ring) && !holes.some((hole) => inside(point, hole));
        const cover = coverage.get(key) ?? [];
        for (const { line, steps, at: points } of visible) {
          const inShape = points.map(covers);
          // 兩種狀態交界的地方再細分，找出零件的邊跨過中線的確切位置
          const edge = (inner: number, outer: number): number => {
            let [a, b] = [inner / steps, outer / steps];
            if (at(points, outer) === null) return a;
            for (let pass = 0; pass < 8; pass++) {
              const middle = (a + b) / 2;
              if (covers(seenAt(line, middle))) a = middle;
              else b = middle;
            }
            return (a + b) / 2;
          };
          for (let k = 0; k <= steps; k++) {
            if (!at(inShape, k) || (k > 0 && at(inShape, k - 1))) continue;
            let end = k;
            while (end < steps && at(inShape, end + 1)) end += 1;
            if (end === k) continue;
            // 蓋到看得到的範圍的盡頭（鞋頭尖往下彎、從上面看不到的那幾公釐）：當成一路蓋到線的起點或終點
            const before = points.slice(0, k).every((point) => point === null);
            const after = points.slice(end + 1).every((point) => point === null);
            cover.push({ line, from: before ? 0 : edge(k, k - 1), to: after ? 1 : edge(end, end + 1) });
          }
        }
        coverage.set(key, cover);
      }
    }
  }
  const better = (name: string, side: ChartId, uv: Vec2, stretch: number): Vec2 | null => {
    const candidates = alternatives.get(plainName(name));
    if (!candidates) return null;
    const here = space.charts[side].to3d(uv);
    let best: AltSample | null = null;
    let least = settings.multiView.within;
    for (const candidate of candidates) {
      if (candidate.side !== side || candidate.stretch * 1.5 > stretch) continue;
      const distance = distance3(candidate.xyz, here);
      if (distance < least) {
        least = distance;
        best = candidate;
      }
    }
    return best ? best.uv : null;
  };

  // ── 側面圖：一圈路徑 → 一圈線 ──
  /** 內外兩張側面圖上都有的零件名稱 */
  const shared = new Set<string>();
  const inViews = new Map<string, Set<string>>();
  const snapNode = (
    side: ChartId,
    point: Vec2,
    snap: number,
    lines: readonly DatumLineId[],
  ): Point | null => {
    const view = space.views[side];
    if (distance2(point, view.project(space.lineSpace('front-center', 0))) <= snap) return TOE;
    if (distance2(point, view.project(space.lineSpace('back-center', 0))) <= snap) return HEEL;
    // 落在鞋楦輪廓外面的節點一定是要貼在輪廓上的：輪廓就是楦底線、中線與統口線，
    // 所以不管離多遠都掛到最近的那一條上（最近的是統口線就不掛，統口線不能掛點）
    const outside = last.hit(side, point) === null;
    let best: Point | null = null;
    let least = outside ? Infinity : snap;
    for (const name of outside ? [FEATHER[side], ...CENTER_LINES] : lines) {
      const found = view.nearest(point, name, space.lines[name]);
      if (found.distance <= least) {
        least = found.distance;
        best = { on: name, t: Math.min(Math.max(found.t, 0), 1) };
      }
    }
    if (outside && best) {
      const top = last.topDistance(side, point);
      if (top < least) return null;
      const toe = distance2(point, view.project(space.lineSpace('front-center', 0)));
      const heel = distance2(point, view.project(space.lineSpace('back-center', 0)));
      if (Math.min(toe, heel) <= least + snap) return toe < heel ? TOE : HEEL;
    }
    return best;
  };
  const onSurface = (side: ChartId, point: Vec2): { uv: Vec2; stretch: number } => {
    const hit = last.hit(side, point);
    return hit
      ? { uv: hit.uv, stretch: hit.stretch }
      : { uv: last.nearestEdge(side, point), stretch: Infinity };
  };
  /**
   * 照輪廓對位的舊圖：一圈路徑裡哪幾段是「貼著中線」的。俯視或後視說這個零件蓋住中線的某一段，
   * 側面圖上朝著輪廓的那一段邊界就是它（輪廓上每個位置到這一圈最近的地方），不看它離輪廓多近
   */
  const centerSegments = (
    sampled: readonly (readonly Vec2[])[],
    side: ChartId,
    cover: readonly Cover[],
  ): (Cover | null)[] => {
    const view = space.views[side];
    const flat = sampled.flatMap((points, index) => points.map((point) => ({ index, point })));
    const out: (Cover | null)[] = sampled.map(() => null);
    const far = 2 * settings.placement.snapShared;
    for (const interval of cover) {
      const line = space.lines[interval.line];
      const pad = settings.placement.snapShared / last.lineLength(interval.line);
      const votes = sampled.map(() => 0);
      for (const { index, point } of flat) {
        const found = view.nearest(point, interval.line, line);
        if (found.t < interval.from - pad || found.t > interval.to + pad) continue;
        if (found.distance > far && last.hit(side, point) !== null) continue;
        const foot = view.project(space.lineSpace(interval.line, Math.min(Math.max(found.t, 0), 1)));
        let least = Infinity;
        for (const other of flat) least = Math.min(least, distance2(other.point, foot));
        if (found.distance <= least + 0.3) votes[index] = at(votes, index) + 1;
      }
      votes.forEach((number, index) => {
        if (number >= 0.6 * at(sampled, index).length) out[index] = interval;
      });
    }
    return out;
  };

  const placeLoop = (loop: Loop, mapping: ViewMapping, side: ChartId, name: string): PlacedEdge[] => {
    const view = space.views[side];
    // 有對位記號的圖位置是準的，掛到基準線的門檻可以很小；照輪廓對的舊圖要放寬
    const exact = mapping.method === 'marks';
    const swap = exact && settings.multiView.replace;
    const snap = exact ? settings.placement.snapExact : settings.placement.snap;
    const key = plainName(name);
    const cover = coverage.get(key) ?? [];
    const segments = loop.segments.filter(
      (segment) =>
        distance2(segment[0], segment[1]) +
          distance2(segment[1], segment[2]) +
          distance2(segment[2], segment[3]) >
        1e-6,
    );
    const sampled = segments.map((segment) =>
      sampleCubic(segment, count).map((point) => mapping.toView(point)),
    );
    // 舊圖上兩張側面圖都有、俯視或後視上也有的零件：中線那一段由俯視或後視決定，不用「離輪廓多近」猜
    const guided = !exact && shared.has(key) && coverage.has(key);
    const central = guided ? centerSegments(sampled, side, cover) : sampled.map(() => null);
    const free = guided ? [FEATHER[side]] : [FEATHER[side], ...CENTER_LINES];
    const nodes: PlacedNode[] = sampled.map((points, index) => {
      const start = at(points, 0);
      const interval = at(central, index) ?? at(central, (index + central.length - 1) % central.length);
      if (interval) {
        // 沿著中線的位置側面圖看得準（那是輪廓的方向），所以用側面圖自己的；俯視只決定「這一段在不在中線上」
        const found = view.nearest(start, interval.line, space.lines[interval.line]);
        return { point: { on: interval.line, t: Math.min(Math.max(found.t, 0), 1) } };
      }
      const snapped = snapNode(side, start, snap, free);
      if (snapped) return { point: snapped };
      const found = onSurface(side, start);
      stats.samples += 1;
      if (found.stretch > limit) {
        stats.unfaithful += 1;
        const moved = swap ? better(name, side, found.uv, found.stretch) : null;
        if (moved) {
          stats.replaced += 1;
          return { point: { on: side, at: moved } };
        }
      }
      return { point: { on: side, at: found.uv } };
    });
    const edges: PlacedEdge[] = [];
    sampled.forEach((points, index) => {
      const from = at(nodes, index);
      const to = at(nodes, (index + 1) % nodes.length);
      // 兩端都掛在同一條基準線上，中間也都貼著它：這一段就是沿著基準線走
      const interval = at(central, index);
      for (const line of interval ? [interval.line] : [FEATHER[side], ...CENTER_LINES]) {
        const [ta, tb] = [lineParameter(from.point, line), lineParameter(to.point, line)];
        if (ta === null || tb === null) continue;
        const hugging =
          interval !== null ||
          points
            .slice(1, -1)
            .every(
              (point) =>
                view.nearest(point, line, space.lines[line]).distance <= 1.5 * snap ||
                last.hit(side, point) === null,
            );
        if (!hugging) continue;
        if (Math.abs(ta - tb) * last.lineLength(line) > 1e-3)
          edges.push({ kind: 'line', line, side, from, to });
        else if (index + 1 < nodes.length) nodes[index + 1] = from;
        else replaceNode(edges, to, from);
        return;
      }
      const samples = points.map((point, k): Vec2 => {
        if (k === 0) return placer.nodeUv(from, side);
        if (k === points.length - 1) return placer.nodeUv(to, side);
        const found = onSurface(side, point);
        stats.samples += 1;
        if (found.stretch <= limit) return found.uv;
        stats.unfaithful += 1;
        // 換成俯視或後視上的位置：設定裡打開、而且是對位準的圖才做。舊圖每個視圖各自對位、各有幾公釐的誤差，混著用線會折來折去
        const moved = swap ? better(name, side, found.uv, found.stretch) : null;
        if (moved) stats.replaced += 1;
        return moved ?? found.uv;
      });
      edges.push({ kind: 'curve', side, from, to, samples });
    });
    // 連續幾段沿著同一條基準線的併成一段
    const merged: PlacedEdge[] = [];
    for (const edge of edges) {
      const before = merged.at(-1);
      if (
        edge.kind === 'line' &&
        before?.kind === 'line' &&
        before.line === edge.line &&
        before.to === edge.from
      ) {
        merged[merged.length - 1] = { ...before, to: edge.to };
      } else merged.push(edge);
    }
    const [first, final] = [merged[0], merged.at(-1)];
    if (merged.length > 1 && first?.kind === 'line' && final?.kind === 'line' && first.line === final.line) {
      merged[0] = { ...first, from: final.from };
      merged.pop();
    }
    // 貼著中線那一段的兩端：側面圖上看不出它在中線的哪裡（那裡幾乎是側著看），
    // 俯視或後視上同名零件蓋住這條中線的那一段有頭有尾，用它的頭尾
    const taken = new Set<string>();
    for (const edge of merged) {
      if (!isCenter(edge)) continue;
      const ends = cover
        .filter((entry) => entry.line === edge.line)
        .flatMap((entry) => [entry.from, entry.to]);
      for (const node of [edge.from, edge.to]) {
        const t = lineParameter(node.point, edge.line);
        // 鞋頭點與後跟點（比例 0）同時也是楦底線的端點，不動它
        if (t === null || t === 0 || 'at' in node.point || node.point.on !== edge.line) continue;
        let best: number | null = null;
        let least = exact ? settings.multiView.within : settings.placement.snapShared;
        for (const candidate of ends) {
          const distance = Math.abs(candidate - t) * last.lineLength(edge.line);
          if (!taken.has(`${edge.line}/${String(candidate)}`) && distance < least) {
            least = distance;
            best = candidate;
          }
        }
        if (best === null) continue;
        taken.add(`${edge.line}/${String(best)}`);
        if (best !== t) stats.replaced += 1;
        node.point = { on: edge.line, t: best };
      }
    }
    return merged.filter((edge) => edge.from !== edge.to || edge.kind === 'curve');
  };

  /**
   * 俯視或後視上的一圈路徑直接貼到楦面：兩張地圖都看得到，走到另一張地圖時在中線上加一個節點。
   * 只給側面圖畫不出來的零件用（例如貼著後中線的窄片，在側面圖上只剩一條線）。
   */
  const placeAcross = (view: UpperView, loop: Loop, mapping: ViewMapping): PlacedEdge[] | null => {
    const edges: PlacedEdge[] = [];
    let first: PlacedNode | null = null;
    let from: PlacedNode | null = null;
    let current: AltSample[] = [];
    const close = (to: PlacedNode) => {
      const start = at(current, 0);
      if (from && current.length >= 2)
        edges.push({
          kind: 'curve',
          side: start.side,
          from,
          to,
          samples: current.map((sample) => sample.uv),
        });
      from = to;
    };
    for (const segment of loop.segments) {
      const samples = sampleCubic(segment, count).map((point) => {
        const hit = last.hit(view, mapping.toView(point));
        return hit ? { ...hit, xyz: space.charts[hit.side].to3d(hit.uv) } : null;
      });
      if (samples.some((sample) => sample === null)) return null;
      const hits = samples as AltSample[];
      const start = at(hits, 0);
      if (!from) {
        from = { point: { on: start.side, at: start.uv } };
        first = from;
      }
      current = [start];
      for (let k = 1; k < hits.length; k++) {
        const [before, sample] = [at(hits, k - 1), at(hits, k)];
        if (sample.side !== before.side) {
          const where = across(before, sample);
          if (!where) return null;
          const node: PlacedNode = { point: { on: where.line, t: where.t } };
          current.push({
            ...before,
            uv: need(space.locate(where.line, where.t, before.side), '中線上的位置'),
          });
          close(node);
          current = [{ ...sample, uv: need(space.locate(where.line, where.t, sample.side), '中線上的位置') }];
        }
        current.push(sample);
      }
      const end = at(hits, hits.length - 1);
      close({ point: { on: end.side, at: end.uv } });
    }
    const final = edges.at(-1);
    if (!first || !final || edges.length < 2) return null;
    final.to = first;
    return edges;
  };

  let pieces: PlacedPiece[] = [];
  for (const { drawn } of views) {
    if (drawn.view !== 'lateral' && drawn.view !== 'medial') continue;
    for (const part of drawn.parts) {
      if (part.name === '') continue;
      const key = plainName(part.name);
      inViews.set(key, new Set([...(inViews.get(key) ?? []), drawn.view]));
    }
  }
  for (const [key, found] of inViews) if (found.size > 1) shared.add(key);
  for (const { drawn, mapping } of views) {
    if (drawn.view !== 'lateral' && drawn.view !== 'medial') continue;
    const side: ChartId = drawn.view;
    drawn.parts.forEach((part, order) => {
      const outer = placeLoop(part.outer, mapping, side, part.name);
      if (outer.length < 2) {
        note('part-dropped', part.where, '貼到楦面之後剩不到兩段線：沒有匯入');
        return;
      }
      const holes = part.holes
        .map((hole) => placeLoop(hole, mapping, side, part.name))
        .filter((hole) => hole.length >= 2);
      pieces.push({
        view: side,
        side,
        name: part.name,
        code: part.code,
        fill: part.fill,
        order,
        outer,
        holes,
        mirrored: false,
        where: part.where,
      });
    });
  }

  // ── 少一側：用通用座標鏡射 ──
  const drawnSides = new Set(pieces.map((piece) => piece.side));
  const mirrorUv = (from: ChartId, to: ChartId, uv: Vec2): Vec2 =>
    space.charts[to].fromShared(space.charts[from].toShared(uv));
  let mirrorTo: ChartId | null = null;
  if (drawnSides.size === 1) {
    const from = at([...drawnSides], 0);
    const to: ChartId = from === 'lateral' ? 'medial' : 'lateral';
    mirrorTo = to;
    const rename = (name: string): string => {
      for (const [first, second] of settings.mirror.rename) {
        const [find, put] = from === 'lateral' ? [first, second] : [second, first];
        if (name.includes(find)) return name.replace(find, put);
      }
      return name;
    };
    const mirrorEdges = (edges: readonly PlacedEdge[]): PlacedEdge[] => {
      const twins = new Map<PlacedNode, PlacedNode>();
      const twin = (node: PlacedNode): PlacedNode => {
        const known = twins.get(node);
        if (known) return known;
        const point = node.point;
        const made: PlacedNode =
          'at' in point
            ? { point: { on: to, at: mirrorUv(from, to, point.at) } }
            : { point: point.on === FEATHER[from] ? { on: FEATHER[to], t: point.t } : point };
        twins.set(node, made);
        return made;
      };
      return edges.map((edge): PlacedEdge => {
        if (edge.kind === 'line') {
          return {
            kind: 'line',
            line: edge.line === FEATHER[from] ? FEATHER[to] : edge.line,
            side: to,
            from: twin(edge.from),
            to: twin(edge.to),
          };
        }
        return {
          kind: 'curve',
          side: to,
          from: twin(edge.from),
          to: twin(edge.to),
          samples: edge.samples.map((uv) => mirrorUv(from, to, uv)),
        };
      });
    };
    const copies = pieces.map((piece): PlacedPiece => {
      const name = rename(piece.name);
      return {
        ...piece,
        view: to,
        side: to,
        name,
        code: name === piece.name ? piece.code : resolve(name),
        outer: mirrorEdges(piece.outer),
        holes: piece.holes.map(mirrorEdges),
        mirrored: true,
      };
    });
    stats.mirrored = copies.length;
    note(
      'mirrored',
      `/${from}`,
      `沒有${to === 'medial' ? '內側' : '外側'}圖：把另一側的 ${String(copies.length)} 個色塊鏡射過去`,
    );
    pieces = [...pieces, ...copies];
  }

  // ── 內外兩側在中線上接起來 ──
  interface Working {
    name: string;
    code: string | null;
    fill: string | null;
    outer: PlacedEdge[];
    holes: PlacedEdge[][];
    pieces: PlacedPiece[];
  }
  const working: Working[] = pieces.map((piece) => ({
    name: piece.name,
    code: piece.code,
    fill: piece.fill,
    outer: [...piece.outer],
    holes: [...piece.holes],
    pieces: [piece],
  }));
  const reach = settings.placement.join;
  const span = (edge: LineEdge): [number, number] => {
    const [ta, tb] = [
      lineParameter(edge.from.point, edge.line) ?? 0,
      lineParameter(edge.to.point, edge.line) ?? 0,
    ];
    return [Math.min(ta, tb), Math.max(ta, tb)];
  };
  const gap = (a: PlacedNode, b: PlacedNode, line: DatumLineId): number => {
    const [ta, tb] = [lineParameter(a.point, line), lineParameter(b.point, line)];
    return ta === null || tb === null ? Infinity : Math.abs(ta - tb) * last.lineLength(line);
  };
  const unify = (a: PlacedNode, b: PlacedNode, line: DatumLineId, edges: PlacedEdge[]): void => {
    const [ta, tb] = [need(lineParameter(a.point, line), '比例'), need(lineParameter(b.point, line), '比例')];
    // 鞋頭點與後跟點有固定的寫法，碰到就用它；其餘取兩邊的平均
    const point: Point =
      'at' in a.point || 'at' in b.point
        ? a.point
        : ta === 0
          ? a.point
          : tb === 0
            ? b.point
            : { on: line, t: (ta + tb) / 2 };
    a.point = point;
    replaceNode(edges, b, a);
  };
  const tryJoin = (): boolean => {
    for (const first of working) {
      for (const second of working) {
        if (first === second || first.name === '' || plainName(first.name) !== plainName(second.name))
          continue;
        for (let i = 0; i < first.outer.length; i++) {
          const a = at(first.outer, i);
          if (!isCenter(a)) continue;
          for (let j = 0; j < second.outer.length; j++) {
            const b = at(second.outer, j);
            if (!isCenter(b) || b.line !== a.line || b.side === a.side) continue;
            const opposite = Math.max(gap(a.from, b.to, a.line), gap(a.to, b.from, a.line));
            const same = Math.max(gap(a.from, b.from, a.line), gap(a.to, b.to, a.line));
            // 兩端都對得上，或是兩段大半重疊（一側多吸了一個節點到中線上的時候，兩段會一長一短）
            const [sa, sb] = [span(a), span(b)];
            const overlap = Math.min(sa[1], sb[1]) - Math.max(sa[0], sb[0]);
            const shorter = Math.min(sa[1] - sa[0], sb[1] - sb[0]);
            if (Math.min(opposite, same) > reach && !(shorter > 0 && overlap >= 0.5 * shorter)) continue;
            // 兩圈各拿掉貼著中線的那一段，剩下的兩串頭尾相接
            const head = [...first.outer.slice(i + 1), ...first.outer.slice(0, i)];
            let tail = [...second.outer.slice(j + 1), ...second.outer.slice(0, j)];
            let [meetStart, meetEnd] = [b.to, b.from];
            if (same < opposite) {
              tail = reverseEdges(tail);
              [meetStart, meetEnd] = [b.from, b.to];
            }
            const joined = [...head, ...tail];
            // head 從 a.to 走到 a.from；tail 要從 a.from 走回 a.to
            unify(a.from, meetStart, a.line, joined);
            unify(a.to, meetEnd, a.line, joined);
            first.outer = joined;
            first.holes = [...first.holes, ...second.holes];
            first.pieces = [...first.pieces, ...second.pieces];
            first.code ??= second.code;
            working.splice(working.indexOf(second), 1);
            stats.joined += 1;
            return true;
          }
        }
      }
    }
    return false;
  };
  while (tryJoin());

  // ── 側面圖上沒有的零件：從俯視或後視直接貼 ──
  const sequences: PlacedPiece[][] = SIDES.map((side) =>
    pieces.filter((piece) => piece.side === side).sort((a, b) => a.order - b.order),
  );
  for (const { drawn, mapping } of views) {
    if (drawn.view !== 'top' && drawn.view !== 'back') continue;
    const view = drawn.view;
    const sequence: PlacedPiece[] = [];
    drawn.parts.forEach((part, order) => {
      const known = working.filter(
        (item) => item.name !== '' && plainName(item.name) === plainName(part.name),
      );
      if (known.length > 0) {
        // 已經由側面圖貼好了；同名的不只一個（內外各一片）時，看這一塊大半落在哪一側
        const votes = new Map<ChartId, number>();
        for (const sample of surfaceLoop(view, part.outer, mapping))
          if (sample) votes.set(sample.side, (votes.get(sample.side) ?? 0) + 1);
        const side = [...votes.entries()].sort((a, b) => b[1] - a[1])[0]?.[0];
        const match =
          known.flatMap((item) => item.pieces).find((piece) => piece.side === side) ??
          at(at(known, 0).pieces, 0);
        sequence.push(match);
        return;
      }
      if (part.name === '' || !settings.multiView.enabled) return;
      const outer = placeAcross(view, part.outer, mapping);
      if (!outer) {
        note('part-dropped', part.where, '側面圖上沒有這個零件，這個視圖上的又有一部分打不到楦面：沒有匯入');
        return;
      }
      const made = [...new Set(outer.map((edge) => edge.side))].map((side): PlacedPiece => ({
        view,
        side,
        name: part.name,
        code: part.code,
        fill: part.fill,
        order,
        outer,
        holes: [],
        mirrored: false,
        where: part.where,
      }));
      pieces.push(...made);
      working.push({ name: part.name, code: part.code, fill: part.fill, outer, holes: [], pieces: made });
      sequence.push(at(made, 0));
      note(
        'placed-from-view',
        part.where,
        `「${part.name}」在側面圖上畫不出來（貼著中線），改用這個視圖上的外形`,
      );
    });
    sequences.push(sequence);
  }
  for (const item of working) {
    const leftover = item.outer.filter(isCenter);
    const crossing = new Set(item.pieces.map((piece) => piece.side)).size > 1;
    if (leftover.length > 0 && !crossing) {
      note(
        'not-joined',
        at(item.pieces, 0).where,
        `「${item.name}」有一段貼著中線，但另一側沒有同名、位置對得上的零件：中線那一段當成零件的邊`,
      );
    }
  }

  // ── 疊合順序：每個視圖的上下關係都要保住 ──
  const above = new Map<Working, Set<Working>>();
  const owner = new Map<PlacedPiece, Working>();
  for (const item of working) for (const piece of item.pieces) owner.set(piece, item);
  for (const ordered of sequences) {
    for (let k = 1; k < ordered.length; k++) {
      const [lower, upper] = [
        need(owner.get(at(ordered, k - 1)), '零件'),
        need(owner.get(at(ordered, k)), '零件'),
      ];
      if (lower === upper) continue;
      const set = above.get(lower) ?? new Set<Working>();
      set.add(upper);
      above.set(lower, set);
    }
  }
  // 同樣可以先放的零件裡，先放在圖上排得比較下面的
  const place0 = new Map<Working, number>();
  sequences.forEach((ordered) => {
    ordered.forEach((piece, index) => {
      const item = need(owner.get(piece), '零件');
      place0.set(item, Math.min(place0.get(item) ?? Infinity, index / Math.max(ordered.length - 1, 1)));
    });
  });
  const rank = (item: Working): number => place0.get(item) ?? 0;
  const remaining = new Set(working);
  const sorted: Working[] = [];
  while (remaining.size > 0) {
    const free = [...remaining].filter(
      (item) => ![...remaining].some((other) => other !== item && above.get(other)?.has(item)),
    );
    const pool = free.length > 0 ? free : [...remaining];
    if (free.length === 0) note('order-conflict', '/', '兩個視圖上零件的上下順序互相矛盾：照外側圖的順序');
    const next = at(
      pool.sort((a, b) => rank(a) - rank(b) || working.indexOf(a) - working.indexOf(b)),
      0,
    );
    sorted.push(next);
    remaining.delete(next);
  }
  const parts: PlacedPart[] = sorted.map((item, index) => ({ ...item, layer: index + 1 }));
  const partOf = new Map<PlacedPiece, PlacedPart>();
  for (const part of parts) for (const piece of part.pieces) partOf.set(piece, part);

  // ── 車線：屬於哪個零件、離邊多遠、沿著哪幾條邊 ──
  const topmost = (side: ChartId, uv: Vec2): PlacedPiece | null => {
    let best: PlacedPiece | null = null;
    for (const piece of pieces) {
      if (piece.side !== side || !placer.contains(piece, uv)) continue;
      if (!best || need(partOf.get(piece), '零件').layer > need(partOf.get(best), '零件').layer) best = piece;
    }
    return best;
  };
  /** 零件真正的邊（接起來的中線那一段不算）在某張地圖上的折線，一條邊一條。 */
  const trueEdges = (part: PlacedPart, side: ChartId): { edge: PlacedEdge; uv: Vec2[] }[] =>
    [part.outer, ...part.holes]
      .flat()
      .filter((edge) => edge.side === side && !isCenter(edge))
      .map((edge) => ({ edge, uv: placer.edgeUv(edge) }));
  interface Run {
    part: PlacedPart;
    side: ChartId;
    uv: Vec2[];
    inset: number;
    line: DrawnLine;
  }
  const runs: Run[] = [];
  const addRun = (side: ChartId, uv: Vec2[], line: DrawnLine) => {
    if (uv.length < 2) return;
    const votes = new Map<PlacedPiece, number>();
    for (const point of uv) {
      const piece = topmost(side, point);
      if (piece) votes.set(piece, (votes.get(piece) ?? 0) + 1);
    }
    const winner = [...votes.entries()].sort((a, b) => b[1] - a[1])[0];
    if (!winner || winner[1] < uv.length / 2) {
      note('line-unowned', line.where, '這條線大半不在任何零件上：沒有匯入');
      return;
    }
    const part = need(partOf.get(winner[0]), '零件');
    const borders = trueEdges(part, side);
    if (borders.length === 0) return;
    const distances = uv.map((point) =>
      Math.min(...borders.map((border) => toPolyline(point, border.uv).distance)),
    );
    runs.push({ part, side, uv, inset: quantile(distances, 0.5), line });
  };
  for (const { drawn, mapping } of views) {
    if (!isUpperView(drawn.view)) continue;
    const view = drawn.view;
    for (const line of drawn.lines) {
      const bySide = new Map<ChartId, Vec2[]>();
      let length = 0;
      for (const segment of line.segments) {
        const points = sampleCubic(segment, count).map((point) => mapping.toView(point));
        length += polylineLength(points);
        for (const point of points) {
          const hit = last.hit(view, point);
          if (!hit) continue;
          const list = bySide.get(hit.side) ?? [];
          list.push(hit.uv);
          bySide.set(hit.side, list);
        }
      }
      if (length < settings.stitching.minLength) {
        note('line-short', line.where, `這條線只有 ${length.toFixed(1)} 公釐：沒有匯入`);
        continue;
      }
      for (const [side, uv] of bySide) {
        addRun(side, uv, line);
        if (mirrorTo && side !== mirrorTo)
          addRun(
            mirrorTo,
            uv.map((point) => mirrorUv(side, mirrorTo, point)),
            line,
          );
      }
    }
  }
  const rows: StitchRow[] = [];
  const groups = new Map<string, Run[]>();
  for (const run of runs) {
    const key = `${String(parts.indexOf(run.part))}/${run.line.dash.length > 0 ? 'dash' : 'solid'}`;
    const list = groups.get(key) ?? [];
    list.push(run);
    groups.set(key, list);
  }
  for (const list of groups.values()) {
    list.sort((a, b) => a.inset - b.inset);
    let current: Run[] = [];
    const flush = () => {
      if (current.length === 0) return;
      const first = at(current, 0);
      const inset = quantile(
        current.flatMap((run) => run.uv.map(() => run.inset)),
        0.5,
      );
      const reachTo = inset + Math.max(0.75, settings.stitching.rowGap);
      // 這一道沿著哪幾條邊：邊上有一半以上的地方旁邊有這一道線。都不到一半（很短的一道）就取蓋到最多的那一條
      const edges: PlacedEdge[] = [];
      let most: { edge: PlacedEdge; share: number } | null = null;
      for (const side of SIDES) {
        const points = current.filter((run) => run.side === side).flatMap((run) => run.uv);
        if (points.length === 0) continue;
        for (const border of trueEdges(first.part, side)) {
          const covered = border.uv.filter((corner) =>
            points.some((point) => distance2(point, corner) <= reachTo),
          ).length;
          const share = covered / border.uv.length;
          if (share >= 0.5) edges.push(border.edge);
          if (share > (most?.share ?? 0)) most = { edge: border.edge, share };
        }
      }
      if (edges.length === 0 && most) edges.push(most.edge);
      const dash = first.line.dash;
      const ratio = dash.length >= 2 ? at(dash, 0) / Math.max(at(dash, 1), 1e-9) : 0;
      const [low, high] = settings.stitching.zigzagDash;
      rows.push({
        part: first.part,
        kind: dash.length > 0 ? 'stitch' : settings.stitching.solid,
        style: dash.length > 0 && ratio >= low && ratio <= high ? 'zigzag' : 'straight',
        inset,
        edges,
        runs: current.map((run) => ({ side: run.side, uv: run.uv })),
        color: first.line.color,
        width: first.line.width,
        dash,
      });
      current = [];
    };
    for (const run of list) {
      const before = current.at(-1);
      if (before && run.inset - before.inset > settings.stitching.rowGap) flush();
      current.push(run);
    }
    flush();
  }

  // ── 鞋眼：每個視圖上的小圓換成楦面上的位置，不同視圖上的同一個合併 ──
  const seen: PlacedEyelet[] = [];
  for (const { drawn, mapping } of views) {
    if (!isUpperView(drawn.view)) continue;
    for (const eyelet of drawn.eyelets) {
      const hit = last.hit(drawn.view, mapping.toView(eyelet.center));
      if (!hit) {
        note('eyelet-off', eyelet.where, '這個鞋眼落在鞋楦的輪廓外面：沒有匯入');
        continue;
      }
      seen.push({
        side: hit.side,
        uv: hit.uv,
        xyz: space.charts[hit.side].to3d(hit.uv),
        radius: eyelet.radius * mapping.scale,
        color: eyelet.color,
        views: [drawn.view],
        stretch: hit.stretch,
      });
    }
  }
  // 側面圖看得到自己那半面的每一個鞋眼，所以以它為準；俯視與後視上的只拿來核對，
  // 那一側沒有側面圖（或側面圖上沒畫鞋眼）才用它們的位置
  const own = (eyelet: PlacedEyelet) => eyelet.views[0] === eyelet.side;
  seen.sort((a, b) => Number(own(b)) - Number(own(a)) || a.stretch - b.stretch);
  const eyelets: PlacedEyelet[] = [];
  const decided = new Set(seen.filter(own).map((eyelet) => eyelet.side));
  const unmatched = new Map<string, number>();
  for (const eyelet of seen) {
    const same = eyelets.find(
      (kept) => kept.side === eyelet.side && distance3(kept.xyz, eyelet.xyz) <= settings.eyelets.mergeWithin,
    );
    if (same) same.views.push(...eyelet.views);
    else if (own(eyelet) || !decided.has(eyelet.side)) eyelets.push(eyelet);
    else unmatched.set(at(eyelet.views, 0), (unmatched.get(at(eyelet.views, 0)) ?? 0) + 1);
  }
  for (const [view, number] of unmatched) {
    note(
      'eyelet-view-mismatch',
      `/${view}`,
      `這個視圖上有 ${String(number)} 個鞋眼和側面圖上的位置差了 ${String(settings.eyelets.mergeWithin)} 公釐以上：以側面圖為準，這幾個沒有另外匯入`,
    );
  }
  if (mirrorTo) {
    const to = mirrorTo;
    const from: ChartId = to === 'medial' ? 'lateral' : 'medial';
    // 另一側完全沒有鞋眼（俯視圖也沒畫）才鏡射；有的話照圖上畫的
    if (!eyelets.some((eyelet) => eyelet.side === to)) {
      for (const eyelet of eyelets.filter((entry) => entry.side === from)) {
        const uv = mirrorUv(from, to, eyelet.uv);
        eyelets.push({ ...eyelet, side: to, uv, xyz: space.charts[to].to3d(uv), views: [] });
      }
    }
  }
  const eyeletRows: EyeletRow[] = [];
  const holders = new Map<string, { part: PlacedPart; side: ChartId; items: PlacedEyelet[] }>();
  const loose: PlacedEyelet[] = [];
  for (const eyelet of eyelets) {
    const piece = topmost(eyelet.side, eyelet.uv);
    if (!piece) {
      loose.push(eyelet);
      continue;
    }
    const part = need(partOf.get(piece), '零件');
    const key = `${String(parts.indexOf(part))}/${eyelet.side}`;
    const holder = holders.get(key) ?? { part, side: eyelet.side, items: [] };
    holder.items.push(eyelet);
    holders.set(key, holder);
  }
  // 剛好落在零件外面一點的鞋眼（舊圖對位之後差幾公釐）：歸給同一側鞋眼最多的那個零件
  for (const eyelet of loose) {
    const holder = [...holders.values()]
      .filter((entry) => entry.side === eyelet.side)
      .sort((a, b) => b.items.length - a.items.length)[0];
    const near = holder
      ? Math.min(
          ...trueEdges(holder.part, eyelet.side).map((border) => toPolyline(eyelet.uv, border.uv).distance),
        )
      : Infinity;
    if (holder && near <= settings.eyelets.edgeWithin) {
      holder.items.push(eyelet);
      note(
        'eyelet-outside',
        `/${eyelet.side}`,
        `這個鞋眼落在零件外面 ${near.toFixed(1)} 公釐：歸給同一排的「${holder.part.name}」`,
      );
    } else
      note('eyelet-unowned', `/${eyelet.side}`, '這個鞋眼不在任何零件上：位置有記下來，但沒有寫進設計檔');
  }
  for (const { part, side, items } of holders.values()) {
    const borders = trueEdges(part, side).filter((border) => border.edge.kind === 'curve');
    if (borders.length === 0) continue;
    // 鞋眼排成一排，兩邊各有一串邊（開口那一側與外緣那一側）。兩串都試：把位置記成
    // 「沿著這一串的比例、離它多遠」再算回去，留下算回去最接近圖上位置的那一串
    const row = [...items].sort((a, b) => a.uv[0] - b.uv[0] || a.uv[1] - b.uv[1]).map((eyelet) => eyelet.uv);
    const piece = at(
      part.pieces.filter((entry) => entry.side === side),
      0,
    );
    const beside = (uv: Vec2): number => {
      if (row.length < 2) return 1;
      const found = toPolyline(uv, row);
      const [a, b] = [at(row, found.index), at(row, found.index + 1)];
      return (b[0] - a[0]) * (uv[1] - a[1]) - (b[1] - a[1]) * (uv[0] - a[0]) >= 0 ? 1 : -1;
    };
    let best: EyeletRow | null = null;
    for (const which of [1, -1]) {
      const chain = borders.filter((border) => {
        const close = border.uv.filter(
          (corner) =>
            beside(corner) === which &&
            (row.length < 2 ? distance2(corner, at(row, 0)) : toPolyline(corner, row).distance) <=
              settings.eyelets.edgeWithin,
        );
        return close.length >= border.uv.length * 0.6;
      });
      if (chain.length === 0) continue;
      const path = chain.flatMap((border, index) => (index === 0 ? border.uv : border.uv.slice(1)));
      const total = polylineLength(path);
      const located = items.map((eyelet) => ({ eyelet, ...toPolyline(eyelet.uv, path) }));
      const inset = quantile(
        located.map((entry) => entry.distance),
        0.5,
      );
      let drift = 0;
      for (const entry of located) {
        const [a, b] = [at(path, entry.index), at(path, entry.index + 1)];
        const size = Math.max(distance2(a, b), 1e-9);
        const normal: Vec2 = [-(b[1] - a[1]) / size, (b[0] - a[0]) / size];
        const toward = placer.contains(piece, [entry.at[0] + normal[0] * 0.2, entry.at[1] + normal[1] * 0.2])
          ? 1
          : -1;
        const back: Vec2 = [
          entry.at[0] + toward * normal[0] * inset,
          entry.at[1] + toward * normal[1] * inset,
        ];
        drift = Math.max(drift, distance3(space.charts[side].to3d(back), entry.eyelet.xyz));
      }
      if (best && best.drift <= drift) continue;
      located.sort((a, b) => a.along - b.along);
      best = {
        part,
        side,
        edges: chain.map((border) => border.edge),
        inset,
        at: located.map((entry) => Math.min(Math.max(entry.along / Math.max(total, 1e-9), 0), 1)),
        radius: quantile(
          items.map((eyelet) => eyelet.radius),
          0.5,
        ),
        color: at(items, 0).color,
        drift,
      };
    }
    if (best) eyeletRows.push(best);
    else
      note(
        'eyelets-unplaced',
        `/${part.name}`,
        '找不到這一排鞋眼沿著零件的哪幾條邊：位置有記下來，但沒有寫進設計檔',
      );
  }

  return { parts, pieces, rows, eyelets, eyeletRows, notes, stats };
}
