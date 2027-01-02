// 匯入流程第三段：對位。一個視圖的圖 + 鞋楦在這個視圖上的樣子 → 「圖上的位置 ↔ 視圖上的位置」。
//
// 對位的方法可以換，輸出都是同一種東西（ViewMapping），後面的流程不知道是用哪一種對出來的：
//  - marks：圖上有範本的三個對位記號，直接解出位置、旋轉、兩個方向的比例；
//  - points：匯入設定裡人工給的兩組對應點，只有平移、旋轉、等比縮放；
//  - outline：什麼都沒有，照鞋面零件合起來的輪廓去對鞋楦的輪廓。分幾步，用哪幾步列在匯入設定裡：
//      two-point  找出兩個特徵點（側面是鞋頭尖與後跟底）做平移、旋轉、等比縮放；
//      scale      讓圖的外緣貼到鞋楦的輪廓上，解出旋轉與長、高各自的比例（離太遠的外緣不算，例如鞋口）；
//      affine     同上，但多允許歪斜。驗證十一量到它在腳背那一段會滑走，留著是為了對照；
//      contour    沿著長度一站一站把圖的下緣、上緣拉到鞋楦的下緣、上緣，前後緣也一樣（輪廓正規化）。
//
// 這一段不知道來源格式，也不碰楦面的三角形：它只需要鞋楦在這個視圖上的外框與輪廓。
import type { Vec2 } from '@shoemaker/geom';
import { loopPoints, type ViewDrawing } from './interpret';
import type { ImportSettings, OutlineStep, ViewKey } from './settings';
import { at, quantile, solve } from './util';

export type Segment = readonly [Vec2, Vec2];

/** 對位需要知道的鞋楦：在這個視圖上的外框，以及鞋面那一塊楦面的輪廓（畫面座標，公釐，y 往上）。 */
export interface ViewTarget {
  readonly view: ViewKey;
  readonly box: { readonly low: Vec2; readonly high: Vec2 };
  /** 楦面上朝著這個視圖的三角形的邊；只拿來算外緣 */
  readonly outline: readonly Segment[];
}

export interface ViewMapping {
  /** 用哪一種方法對出來的 */
  readonly method: string;
  /** 圖上的位置（公釐，y 往下）→ 視圖上的位置（公釐，y 往上） */
  readonly toView: (point: Vec2) => Vec2;
  readonly toDrawing: (point: Vec2) => Vec2;
  /** 圖上 1 公釐大約是視圖上幾公釐 */
  readonly scale: number;
  readonly notes: readonly string[];
}

/** x' = a·x + c·y + e，y' = b·x + d·y + f */
export type Affine = readonly [a: number, b: number, c: number, d: number, e: number, f: number];

export function applyAffine(m: Affine, p: Vec2): Vec2 {
  return [m[0] * p[0] + m[2] * p[1] + m[4], m[1] * p[0] + m[3] * p[1] + m[5]];
}

/** 先做 inner，再做 outer。 */
export function composeAffine(outer: Affine, inner: Affine): Affine {
  const [a, b, c, d, e, f] = outer;
  const [p, q, r, s, t, u] = inner;
  return [a * p + c * q, b * p + d * q, a * r + c * s, b * r + d * s, a * t + c * u + e, b * t + d * u + f];
}

export function invertAffine(m: Affine): Affine {
  const determinant = m[0] * m[3] - m[1] * m[2];
  if (Math.abs(determinant) < 1e-12) throw new Error('對位的結果把圖壓成一條線，沒辦法反過來算');
  const [a, b, c, d] = [m[3] / determinant, -m[1] / determinant, -m[2] / determinant, m[0] / determinant];
  return [a, b, c, d, -(a * m[4] + c * m[5]), -(b * m[4] + d * m[5])];
}

function affineScale(m: Affine): number {
  return Math.sqrt(Math.abs(m[0] * m[3] - m[1] * m[2]));
}

/** 三組對應點解出一個仿射變換。 */
export function affineFromThree(
  from: readonly [Vec2, Vec2, Vec2],
  to: readonly [Vec2, Vec2, Vec2],
): Affine | null {
  const rows = from.map((p) => [p[0], p[1], 1]);
  const xs = solve(
    rows,
    to.map((p) => p[0]),
  );
  const ys = solve(
    rows,
    to.map((p) => p[1]),
  );
  if (!xs || !ys) return null;
  return [at(xs, 0), at(ys, 0), at(xs, 1), at(ys, 1), at(xs, 2), at(ys, 2)];
}

/** 兩組對應點：圖上的 y 往下、視圖的 y 往上，所以先上下翻，再平移、旋轉、等比縮放。 */
export function similarityFromTwo(fromA: Vec2, fromB: Vec2, toA: Vec2, toB: Vec2): Affine | null {
  const [dx, dy] = [fromB[0] - fromA[0], -(fromB[1] - fromA[1])];
  const [ex, ey] = [toB[0] - toA[0], toB[1] - toA[1]];
  const squared = dx * dx + dy * dy;
  if (squared < 1e-12) return null;
  const [mr, mi] = [(ex * dx + ey * dy) / squared, (ey * dx - ex * dy) / squared];
  return [mr, mi, mi, -mr, toA[0] - mr * fromA[0] - mi * fromA[1], toA[1] - mi * fromA[0] + mr * fromA[1]];
}

function affineMapping(method: string, matrix: Affine, notes: readonly string[]): ViewMapping {
  const back = invertAffine(matrix);
  return {
    method,
    toView: (point) => applyAffine(matrix, point),
    toDrawing: (point) => applyAffine(back, point),
    scale: affineScale(matrix),
    notes,
  };
}

// ── 外緣 ──────────────────────────────────────────────────────────────────────

/**
 * 一個形狀的外緣，一站一站記：每個 x 的最低與最高、每個 y 的最左與最右。
 * 沒有東西的站是 NaN。兩個形狀用同一組站，才能一站對一站地比。
 */
export class Envelope {
  readonly low: Vec2;
  readonly step: number;
  readonly bottom: Float64Array;
  readonly top: Float64Array;
  readonly left: Float64Array;
  readonly right: Float64Array;

  constructor(segments: readonly Segment[], low: Vec2, high: Vec2, step: number) {
    this.low = low;
    this.step = step;
    const across = Math.max(2, Math.ceil((high[0] - low[0]) / step) + 1);
    const up = Math.max(2, Math.ceil((high[1] - low[1]) / step) + 1);
    this.bottom = new Float64Array(across).fill(Infinity);
    this.top = new Float64Array(across).fill(-Infinity);
    this.left = new Float64Array(up).fill(Infinity);
    this.right = new Float64Array(up).fill(-Infinity);
    for (const [a, b] of segments) {
      this.sweep(a[0], a[1], b[0], b[1], low[0], this.bottom, this.top);
      this.sweep(a[1], a[0], b[1], b[0], low[1], this.left, this.right);
    }
    for (const values of [this.bottom, this.top, this.left, this.right]) {
      for (let k = 0; k < values.length; k++) if (!Number.isFinite(values[k] ?? NaN)) values[k] = NaN;
    }
  }

  /** 一條線段掃過的每一站，更新那一站的最小與最大。 */
  private sweep(
    u0: number,
    v0: number,
    u1: number,
    v1: number,
    origin: number,
    least: Float64Array,
    most: Float64Array,
  ) {
    const [from, to] = u0 <= u1 ? [u0, u1] : [u1, u0];
    const first = Math.max(0, Math.ceil((from - origin) / this.step - 1e-9));
    const last = Math.min(least.length - 1, Math.floor((to - origin) / this.step + 1e-9));
    for (let k = first; k <= last; k++) {
      const u = origin + k * this.step;
      const ratio = u1 === u0 ? 0 : Math.min(Math.max((u - u0) / (u1 - u0), 0), 1);
      const v = v0 + ratio * (v1 - v0);
      if (v < (least[k] ?? Infinity)) least[k] = v;
      if (v > (most[k] ?? -Infinity)) most[k] = v;
    }
  }

  /** 外緣上的點與那裡的法線方向（單位向量）。 */
  points(): { at: Vec2; normal: Vec2 }[] {
    const found: { at: Vec2; normal: Vec2 }[] = [];
    const walk = (values: Float64Array, vertical: boolean) => {
      for (let k = 0; k < values.length; k++) {
        const value = values[k] ?? NaN;
        const [before, after] = [values[k - 1] ?? NaN, values[k + 1] ?? NaN];
        if (Number.isNaN(value)) continue;
        const slope = Number.isNaN(before) || Number.isNaN(after) ? 0 : (after - before) / (2 * this.step);
        const size = Math.hypot(1, slope);
        const station = (vertical ? this.low[1] : this.low[0]) + k * this.step;
        // 切線是（1, slope）（或反過來），法線和它垂直
        found.push(
          vertical
            ? { at: [value, station], normal: [1 / size, -slope / size] }
            : { at: [station, value], normal: [-slope / size, 1 / size] },
        );
      }
    };
    walk(this.bottom, false);
    walk(this.top, false);
    walk(this.left, true);
    walk(this.right, true);
    return found;
  }
}

function boxOf(segments: readonly Segment[]): { low: Vec2; high: Vec2 } {
  let [lowX, lowY, highX, highY] = [Infinity, Infinity, -Infinity, -Infinity];
  for (const segment of segments) {
    for (const [x, y] of segment) {
      lowX = Math.min(lowX, x);
      lowY = Math.min(lowY, y);
      highX = Math.max(highX, x);
      highY = Math.max(highY, y);
    }
  }
  return { low: [lowX, lowY], high: [highX, highY] };
}

/** 一堆點裡找最近的，用格子加速。 */
class Nearest<T extends { at: Vec2 }> {
  private readonly cells = new Map<string, T[]>();
  private readonly size: number;
  constructor(items: readonly T[], size: number) {
    this.size = size;
    for (const item of items) {
      const key = `${String(Math.floor(item.at[0] / size))}/${String(Math.floor(item.at[1] / size))}`;
      const cell = this.cells.get(key);
      if (cell) cell.push(item);
      else this.cells.set(key, [item]);
    }
  }
  find(point: Vec2, within: number): { item: T; distance: number } | null {
    const [ci, cj] = [Math.floor(point[0] / this.size), Math.floor(point[1] / this.size)];
    const reach = Math.ceil(within / this.size);
    let best: { item: T; distance: number } | null = null;
    for (let ring = 0; ring <= reach; ring++) {
      if (best && best.distance <= (ring - 1) * this.size) break;
      for (let i = ci - ring; i <= ci + ring; i++) {
        for (let j = cj - ring; j <= cj + ring; j++) {
          if (Math.max(Math.abs(i - ci), Math.abs(j - cj)) !== ring) continue;
          for (const item of this.cells.get(`${String(i)}/${String(j)}`) ?? []) {
            const distance = Math.hypot(item.at[0] - point[0], item.at[1] - point[1]);
            if (distance <= within && (!best || distance < best.distance)) best = { item, distance };
          }
        }
      }
    }
    return best;
  }
}

// ── 照輪廓對位 ────────────────────────────────────────────────────────────────

/** 每個視圖用哪兩個方向上最突出的點當特徵點（視圖座標，y 往上）。側面圖是鞋頭尖與後跟底。 */
const ANCHORS: Readonly<Partial<Record<ViewKey, readonly [Vec2, Vec2]>>> = {
  lateral: [
    [1, 0],
    [-1, -1],
  ],
  medial: [
    [-1, 0],
    [1, -1],
  ],
  top: [
    [1, 0],
    [-1, 0],
  ],
  back: [
    [-1, -1],
    [1, -1],
  ],
};

function extreme(points: readonly Vec2[], direction: Vec2): Vec2 {
  let best = at(points, 0);
  let most = -Infinity;
  for (const point of points) {
    const along = point[0] * direction[0] + point[1] * direction[1];
    if (along > most) {
      most = along;
      best = point;
    }
  }
  return best;
}

/**
 * 讓圖的外緣貼到鞋楦的輪廓上（點到線的最近點迭代）。輸入與輸出都在視圖座標。
 *
 * `model` 是允許圖怎麼變形：
 * - `scale`：旋轉、長與高各自的比例、平移（五個數）。設計師照自己的比例畫，差的多半是這幾樣
 * - `affine`：再加上歪斜（六個數）。輪廓只管得住垂直於它的方向，腳背那一段又長又直，
 *   多一個歪斜的自由度，圖就會沿著腳背滑走、高度的比例跟著錯
 */
function fitAffine(
  source: readonly Segment[],
  target: Envelope,
  trust: number,
  model: 'scale' | 'affine',
): { matrix: Affine; used: number; rms: number } {
  const { low, high } = boxOf(source);
  const outer = new Envelope(source, low, high, 1).points();
  const goal = new Nearest(target.points(), 4);
  let matrix: Affine = [1, 0, 0, 1, 0, 0];
  // 五個數的寫法：長的比例、高的比例、角度、平移
  let state: [number, number, number, number, number] = [1, 1, 0, 0, 0];
  const fromState = ([a, b, angle, tx, ty]: typeof state): Affine => [
    a * Math.cos(angle),
    b * Math.sin(angle),
    -a * Math.sin(angle),
    b * Math.cos(angle),
    tx,
    ty,
  ];
  let cutoff = 5 * trust;
  let used = 0;
  let rms = 0;
  for (let pass = 0; pass < 60; pass++) {
    const pairs: { from: Vec2; to: Vec2; normal: Vec2; distance: number }[] = [];
    for (const point of outer) {
      const found = goal.find(applyAffine(matrix, point.at), cutoff);
      if (found)
        pairs.push({
          from: point.at,
          to: found.item.at,
          normal: found.item.normal,
          distance: found.distance,
        });
    }
    if (pairs.length < 12) break;
    // 離得特別遠的不算：那一段多半不是鞋楦的輪廓（鞋口、鞋舌）
    const limit = Math.max(
      2.5 *
        quantile(
          pairs.map((pair) => pair.distance),
          0.5,
        ),
      0.75,
    );
    const kept = pairs.filter((pair) => pair.distance <= limit);
    cutoff = Math.max(Math.min(cutoff, 2 * limit), trust);
    let next: Affine;
    if (model === 'affine') {
      // 每一對的誤差是「到目標那條線的垂直距離」：n · (M·p − q)，對 M 的六個數是線性的
      const normal = Array.from({ length: 6 }, () => new Array<number>(6).fill(0));
      const right = new Array<number>(6).fill(0);
      for (const { from, to, normal: n } of kept) {
        const row = [n[0] * from[0], n[1] * from[0], n[0] * from[1], n[1] * from[1], n[0], n[1]];
        const value = n[0] * to[0] + n[1] * to[1];
        for (let i = 0; i < 6; i++) {
          right[i] = at(right, i) + at(row, i) * value;
          for (let j = 0; j < 6; j++) at(normal, i)[j] = at(at(normal, i), j) + at(row, i) * at(row, j);
        }
      }
      const solved = solve(normal, right);
      if (!solved) break;
      next = [at(solved, 0), at(solved, 1), at(solved, 2), at(solved, 3), at(solved, 4), at(solved, 5)];
    } else {
      // 五個數的不是線性的：每一輪用高斯牛頓法走兩步
      for (let step = 0; step < 2; step++) {
        const [a, b, angle] = state;
        const [cos, sin] = [Math.cos(angle), Math.sin(angle)];
        const normal = Array.from({ length: 5 }, () => new Array<number>(5).fill(0));
        const right = new Array<number>(5).fill(0);
        const now = fromState(state);
        for (const { from, to, normal: n } of kept) {
          const [x, y] = from;
          const moved = applyAffine(now, from);
          const residual = n[0] * (moved[0] - to[0]) + n[1] * (moved[1] - to[1]);
          const row = [
            n[0] * (cos * x - sin * y),
            n[1] * (sin * x + cos * y),
            n[0] * a * (-sin * x - cos * y) + n[1] * b * (cos * x - sin * y),
            n[0],
            n[1],
          ];
          for (let i = 0; i < 5; i++) {
            right[i] = at(right, i) - at(row, i) * residual;
            for (let j = 0; j < 5; j++) at(normal, i)[j] = at(at(normal, i), j) + at(row, i) * at(row, j);
          }
        }
        const solved = solve(normal, right);
        if (!solved) break;
        state = [
          state[0] + at(solved, 0),
          state[1] + at(solved, 1),
          state[2] + at(solved, 2),
          state[3] + at(solved, 3),
          state[4] + at(solved, 4),
        ];
      }
      next = fromState(state);
    }
    const change = Math.max(...next.map((value, index) => Math.abs(value - at(matrix, index))));
    matrix = next;
    used = kept.length;
    rms = Math.sqrt(
      kept.reduce((sum, { from, to, normal: n }) => {
        const moved = applyAffine(matrix, from);
        return sum + (n[0] * (moved[0] - to[0]) + n[1] * (moved[1] - to[1])) ** 2;
      }, 0) / Math.max(kept.length, 1),
    );
    if (change < 1e-6) break;
  }
  return { matrix, used, rms };
}

/** 把缺的站補起來（用最近的有值的站），再取移動平均。 */
function fillAndSmooth(values: Float64Array, window: number): Float64Array {
  const filled = Float64Array.from(values);
  let last = NaN;
  for (let k = 0; k < filled.length; k++) {
    if (Number.isNaN(filled[k] ?? NaN)) filled[k] = last;
    else last = filled[k] ?? NaN;
  }
  last = NaN;
  for (let k = filled.length - 1; k >= 0; k--) {
    if (Number.isNaN(filled[k] ?? NaN)) filled[k] = last;
    else last = filled[k] ?? NaN;
  }
  const smooth = new Float64Array(filled.length);
  for (let k = 0; k < filled.length; k++) {
    let [sum, count] = [0, 0];
    for (let j = Math.max(0, k - window); j <= Math.min(filled.length - 1, k + window); j++) {
      const value = filled[j] ?? NaN;
      if (Number.isNaN(value)) continue;
      sum += value;
      count += 1;
    }
    smooth[k] = count > 0 ? sum / count : 0;
  }
  return smooth;
}

function valueAt(values: Float64Array, origin: number, step: number, coordinate: number): number {
  const position = Math.min(Math.max((coordinate - origin) / step, 0), values.length - 1);
  const index = Math.min(Math.floor(position), values.length - 2);
  const ratio = position - index;
  return (values[index] ?? 0) * (1 - ratio) + (values[index + 1] ?? 0) * ratio;
}

type Warp = (point: Vec2) => Vec2;

/**
 * 輪廓正規化的一次修正：每一站把圖的下緣、上緣各自移到鞋楦的下緣、上緣，中間照高度的比例內插；
 * 前後緣也一樣。圖的外緣和鞋楦差太遠的站（多半是鞋口）不相信，改用對面那一側的修正量。
 * 斜的外緣同時會被上下與前後兩個方向修到，所以各自照斜率分攤，合起來才不會修過頭。
 */
function contourWarp(source: readonly Segment[], target: Envelope, trust: number): Warp {
  const step = target.step;
  const size: Vec2 = [(target.bottom.length - 1) * step, (target.left.length - 1) * step];
  const high: Vec2 = [target.low[0] + size[0], target.low[1] + size[1]];
  const drawn = new Envelope(source, target.low, high, step);
  const shifts = (mine: Float64Array, goal: Float64Array): Float64Array => {
    const out = new Float64Array(mine.length).fill(NaN);
    for (let k = 1; k + 1 < mine.length; k++) {
      const [a, b] = [mine[k] ?? NaN, goal[k] ?? NaN];
      const slope = ((goal[k + 1] ?? NaN) - (goal[k - 1] ?? NaN)) / (2 * step);
      if (Number.isNaN(a) || Number.isNaN(b) || Number.isNaN(slope) || Math.abs(b - a) > trust) continue;
      out[k] = (b - a) / (1 + slope * slope);
    }
    return out;
  };
  const pair = (first: Float64Array, second: Float64Array): [Float64Array, Float64Array] => {
    // 這一側不可信時用對面那一側的（整站一起平移）
    const [a, b] = [Float64Array.from(first), Float64Array.from(second)];
    for (let k = 0; k < a.length; k++) {
      if (Number.isNaN(a[k] ?? NaN)) a[k] = second[k] ?? NaN;
      if (Number.isNaN(b[k] ?? NaN)) b[k] = first[k] ?? NaN;
    }
    const window = Math.round(3 / step);
    return [fillAndSmooth(a, window), fillAndSmooth(b, window)];
  };
  const [down, up] = pair(shifts(drawn.bottom, target.bottom), shifts(drawn.top, target.top));
  const [back, front] = pair(shifts(drawn.left, target.left), shifts(drawn.right, target.right));
  const bottom = fillAndSmooth(target.bottom, 0);
  const top = fillAndSmooth(target.top, 0);
  const left = fillAndSmooth(target.left, 0);
  const right = fillAndSmooth(target.right, 0);
  return ([x, y]) => {
    const [b, t] = [valueAt(bottom, target.low[0], step, x), valueAt(top, target.low[0], step, x)];
    const [l, r] = [valueAt(left, target.low[1], step, y), valueAt(right, target.low[1], step, y)];
    const rise = t - b > 1e-6 ? Math.min(Math.max((y - b) / (t - b), 0), 1) : 0.5;
    const run = r - l > 1e-6 ? Math.min(Math.max((x - l) / (r - l), 0), 1) : 0.5;
    const dy =
      valueAt(down, target.low[0], step, x) * (1 - rise) + valueAt(up, target.low[0], step, x) * rise;
    const dx =
      valueAt(back, target.low[1], step, y) * (1 - run) + valueAt(front, target.low[1], step, y) * run;
    return [x + dx, y + dy];
  };
}

function invertWarp(warp: Warp, target: Vec2): Vec2 {
  // 修正量很小而且平滑：從目標位置往回扣幾次就收斂
  let guess = target;
  for (let pass = 0; pass < 8; pass++) {
    const moved = warp(guess);
    guess = [guess[0] + target[0] - moved[0], guess[1] + target[1] - moved[1]];
  }
  return guess;
}

function outlineMapping(
  drawn: ViewDrawing,
  target: ViewTarget,
  steps: readonly OutlineStep[],
  trust: number,
): ViewMapping | null {
  const anchors = ANCHORS[target.view];
  if (!anchors || drawn.parts.length === 0 || target.outline.length === 0) return null;
  const notes: string[] = [];
  const rings = drawn.parts.map((part) => loopPoints(part.outer, 12));
  const all = rings.flat();
  const flipped = all.map(([x, y]): Vec2 => [x, -y]);
  const goals = target.outline.flat();
  // 第一步：兩個特徵點
  const picked = anchors.map((direction) => extreme(flipped, direction));
  const wanted = anchors.map((direction) => extreme(goals, direction));
  const fromA: Vec2 = [at(picked, 0)[0], -at(picked, 0)[1]];
  const fromB: Vec2 = [at(picked, 1)[0], -at(picked, 1)[1]];
  let matrix = similarityFromTwo(fromA, fromB, at(wanted, 0), at(wanted, 1));
  if (!matrix) return null;
  let method = 'outline:two-point';
  const segmentsIn = (map: (point: Vec2) => Vec2): Segment[] =>
    rings.flatMap((ring) => {
      const moved = ring.map(map);
      return moved.map((point, index): Segment => [point, at(moved, (index + 1) % moved.length)]);
    });
  const { low, high } = boxOf(target.outline);
  const margin = 5 * trust;
  const envelope = new Envelope(
    target.outline,
    [low[0] - margin, low[1] - margin],
    [high[0] + margin, high[1] + margin],
    0.5,
  );
  // 第二步：貼到輪廓上，解出兩個方向各自的比例
  for (const model of ['scale', 'affine'] as const) {
    if (!steps.includes(model)) continue;
    const first = matrix;
    const fitted = fitAffine(
      segmentsIn((point) => applyAffine(first, point)),
      envelope,
      trust,
      model,
    );
    matrix = composeAffine(fitted.matrix, first);
    method = `outline:${model}`;
    notes.push(`外緣有 ${String(fitted.used)} 個點貼在鞋楦的輪廓上，平均離 ${fitted.rms.toFixed(2)} 公釐`);
  }
  const base = matrix;
  const back = invertAffine(base);
  if (!steps.includes('contour')) return affineMapping(method, base, notes);
  // 第三步：輪廓正規化，做兩次（第二次修掉第一次上下與前後互相影響留下來的一點點）
  const warps: Warp[] = [];
  const forward = (point: Vec2): Vec2 => warps.reduce((moved, warp) => warp(moved), applyAffine(base, point));
  for (let pass = 0; pass < 2; pass++) warps.push(contourWarp(segmentsIn(forward), envelope, trust));
  return {
    method: 'outline:contour',
    toView: forward,
    toDrawing: (point) =>
      applyAffine(
        back,
        warps.reduceRight((moved, warp) => invertWarp(warp, moved), point),
      ),
    scale: affineScale(base),
    notes,
  };
}

/** 照匯入設定列的順序試每一種對位方法，回傳第一種做得到的。都做不到回傳 null。 */
export function register(
  drawn: ViewDrawing,
  target: ViewTarget,
  settings: ImportSettings,
): ViewMapping | null {
  const rules = settings.registration;
  for (const method of rules.order) {
    if (method === 'marks') {
      const { a, b, c } = drawn.marks;
      if (!a || !b || !c) continue;
      const { low, high } = target.box;
      const matrix = affineFromThree(
        [a, b, c],
        [
          [low[0] - rules.marks.side, low[1] - rules.marks.below],
          [high[0] + rules.marks.side, low[1] - rules.marks.below],
          [low[0] - rules.marks.side, high[1] + rules.marks.above],
        ],
      );
      if (matrix) return affineMapping('marks', matrix, []);
    } else if (method === 'points') {
      const given = rules.points[target.view];
      if (!given) continue;
      const matrix = similarityFromTwo(given.from[0], given.from[1], given.to[0], given.to[1]);
      if (matrix) return affineMapping('points', matrix, []);
    } else {
      const mapping = outlineMapping(drawn, target, rules.outline.steps, rules.outline.trust);
      if (mapping) return mapping;
    }
  }
  return null;
}
