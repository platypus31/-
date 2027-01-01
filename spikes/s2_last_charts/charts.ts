// 楦面地圖的查表，TypeScript 端。算法和 Python 端（spikes/common/charts.py）一樣：
// 用格子找出點落在哪個三角形，再用重心座標內插。兩邊算同一條線要得到同樣的結果（技術驗證二）。
//
// 這是驗證用的程式。通過之後整理進核心套件。
import { cross, subtract, type Vec2 } from '@shoemaker/geom';

export type Vec3 = readonly [x: number, y: number, z: number];

/** 鞋楦套件裡的 surface.json */
export interface SurfaceFile {
  readonly vertices: readonly number[];
  readonly triangles: readonly number[];
}

/** 鞋楦套件裡的 charts.json */
export interface ChartsFile {
  readonly charts: Readonly<
    Record<
      string,
      {
        readonly vertices: readonly number[];
        readonly triangles: readonly number[];
        readonly uv: readonly number[];
        readonly shared: readonly number[];
      }
    >
  >;
  readonly lines: Readonly<
    Record<string, { readonly vertices: readonly number[]; readonly t: readonly number[] }>
  >;
  readonly landmarks: Readonly<Record<string, number>>;
}

export interface Located {
  readonly triangle: number;
  readonly weights: readonly [number, number, number];
}

function at<T>(values: readonly T[], index: number): T {
  const value = values[index];
  if (value === undefined) throw new RangeError(`索引超出範圍：${String(index)}`);
  return value;
}

/** 在平面上的一組三角形裡找「這個點在哪一個三角形、重心座標是多少」。 */
export class Locator {
  private readonly low: Vec2;
  private readonly step: Vec2;
  private readonly buckets = new Map<number, number[]>();
  private readonly positions: readonly Vec2[];
  private readonly triangles: readonly (readonly [number, number, number])[];
  private readonly cells: number;

  constructor(
    positions: readonly Vec2[],
    triangles: readonly (readonly [number, number, number])[],
    cells = 64,
  ) {
    this.positions = positions;
    this.triangles = triangles;
    this.cells = cells;
    let [lowX, lowY, highX, highY] = [Infinity, Infinity, -Infinity, -Infinity];
    for (const [x, y] of positions) {
      lowX = Math.min(lowX, x);
      lowY = Math.min(lowY, y);
      highX = Math.max(highX, x);
      highY = Math.max(highY, y);
    }
    this.low = [lowX, lowY];
    this.step = [Math.max(highX - lowX, 1e-12) / cells, Math.max(highY - lowY, 1e-12) / cells];
    triangles.forEach((triangle, index) => {
      const corners = triangle.map((vertex) => at(positions, vertex));
      const xs = corners.map((corner) => corner[0]);
      const ys = corners.map((corner) => corner[1]);
      const first = this.cell([Math.min(...xs), Math.min(...ys)], false);
      const last = this.cell([Math.max(...xs), Math.max(...ys)], false);
      for (let i = Math.max(first[0], 0); i <= Math.min(last[0], cells - 1); i++) {
        for (let j = Math.max(first[1], 0); j <= Math.min(last[1], cells - 1); j++) {
          const key = i * cells + j;
          const bucket = this.buckets.get(key);
          if (bucket) bucket.push(index);
          else this.buckets.set(key, [index]);
        }
      }
    });
  }

  private cell(point: Vec2, clamp: boolean): readonly [number, number] {
    const i = Math.floor((point[0] - this.low[0]) / this.step[0]);
    const j = Math.floor((point[1] - this.low[1]) / this.step[1]);
    if (!clamp) return [i, j];
    const top = this.cells - 1;
    return [Math.min(Math.max(i, 0), top), Math.min(Math.max(j, 0), top)];
  }

  barycentric(triangle: number, point: Vec2): readonly [number, number, number] {
    const [ia, ib, ic] = at(this.triangles, triangle);
    const a = at(this.positions, ia);
    const v0 = subtract(at(this.positions, ib), a);
    const v1 = subtract(at(this.positions, ic), a);
    const v2 = subtract(point, a);
    const denominator = cross(v0, v1);
    const w1 = cross(v2, v1) / denominator;
    const w2 = cross(v0, v2) / denominator;
    return [1 - w1 - w2, w1, w2];
  }

  /** 點在邊界外一點點也算：選「最不在外面」的那個三角形；一樣的話選編號小的。 */
  locate(point: Vec2): Located {
    const [ci, cj] = this.cell(point, true);
    let best = -1;
    let bestWeights: readonly [number, number, number] = [0, 0, 0];
    let bestInside = -Infinity;
    for (const reach of [0, 1, 2]) {
      for (let i = ci - reach; i <= ci + reach; i++) {
        for (let j = cj - reach; j <= cj + reach; j++) {
          if (Math.max(Math.abs(i - ci), Math.abs(j - cj)) !== reach) continue;
          for (const triangle of this.buckets.get(i * this.cells + j) ?? []) {
            if (i < 0 || j < 0 || i >= this.cells || j >= this.cells) continue;
            const weights = this.barycentric(triangle, point);
            const inside = Math.min(...weights);
            if (inside > bestInside || (inside === bestInside && triangle < best)) {
              best = triangle;
              bestWeights = weights;
              bestInside = inside;
            }
          }
        }
      }
      if (bestInside >= -1e-9) break;
    }
    if (best < 0) throw new RangeError(`地圖上找不到這個點附近的三角形：${point.join(', ')}`);
    return { triangle: best, weights: bestWeights };
  }
}

function pairs(flat: readonly number[]): Vec2[] {
  const result: Vec2[] = [];
  for (let i = 0; i < flat.length; i += 2) result.push([at(flat, i), at(flat, i + 1)]);
  return result;
}

function triples(flat: readonly number[]): [number, number, number][] {
  const result: [number, number, number][] = [];
  for (let i = 0; i < flat.length; i += 3) result.push([at(flat, i), at(flat, i + 1), at(flat, i + 2)]);
  return result;
}

/** 地圖上的折線換到 3D 之前，先加密到相鄰兩點不超過這個距離（公釐）。和 Python 端同一個值。 */
export const LIFT_SPACING = 0.5;

/**
 * 把折線加密到相鄰兩點不超過 `spacing`。原本的點都留著。
 * 地圖上的一段直線換到楦面上是彎的，不加密的話連起來會切過楦面。
 */
export function refine(points: readonly Vec2[], spacing = LIFT_SPACING): Vec2[] {
  const result = points.slice(0, 1);
  for (let i = 1; i < points.length; i++) {
    const start = at(points, i - 1);
    const end = at(points, i);
    const count = Math.max(1, Math.ceil(Math.hypot(end[0] - start[0], end[1] - start[1]) / spacing));
    for (let k = 1; k < count; k++) {
      const step = k / count;
      result.push([start[0] + (end[0] - start[0]) * step, start[1] + (end[1] - start[1]) * step]);
    }
    result.push(end);
  }
  return result;
}

/** 一張地圖：地圖上的位置 ↔ 3D ↔ 通用座標。 */
export class Chart {
  readonly uv: readonly Vec2[];
  readonly shared: readonly Vec2[];
  readonly points: readonly Vec3[];
  readonly triangles: readonly (readonly [number, number, number])[];
  /** 整支鞋楦網格的頂點編號 → 這張地圖的頂點編號 */
  readonly local = new Map<number, number>();
  private readonly byUv: Locator;
  private readonly byShared: Locator;

  constructor(surface: SurfaceFile, file: ChartsFile['charts'][string]) {
    const all = triples(surface.vertices);
    this.uv = pairs(file.uv);
    this.shared = pairs(file.shared);
    this.points = file.vertices.map((vertex) => at(all, vertex));
    this.triangles = triples(file.triangles);
    file.vertices.forEach((vertex, index) => this.local.set(vertex, index));
    this.byUv = new Locator(this.uv, this.triangles);
    this.byShared = new Locator(this.shared, this.triangles);
  }

  private mix(values: readonly (readonly number[])[], where: Located): number[] {
    const corners = at(this.triangles, where.triangle).map((vertex) => at(values, vertex));
    return at(corners, 0).map(
      (_, k) =>
        where.weights[0] * at(at(corners, 0), k) +
        where.weights[1] * at(at(corners, 1), k) +
        where.weights[2] * at(at(corners, 2), k),
    );
  }

  locate(uv: Vec2): Located {
    return this.byUv.locate(uv);
  }

  to3d(uv: Vec2): Vec3 {
    const [x, y, z] = this.mix(this.points, this.byUv.locate(uv));
    return [x ?? 0, y ?? 0, z ?? 0];
  }

  toShared(uv: Vec2): Vec2 {
    const [u, v] = this.mix(this.shared, this.byUv.locate(uv));
    return [u ?? 0, v ?? 0];
  }

  fromShared(shared: Vec2): Vec2 {
    const [x, y] = this.mix(this.uv, this.byShared.locate(shared));
    return [x ?? 0, y ?? 0];
  }
}

/** 一條基準線：每個頂點的比例 t 與 3D 位置。 */
export class DatumLine {
  readonly t: readonly number[];
  readonly vertices: readonly number[];
  readonly points: readonly Vec3[];

  constructor(surface: SurfaceFile, file: ChartsFile['lines'][string]) {
    const all = triples(surface.vertices);
    this.t = file.t;
    this.vertices = file.vertices;
    this.points = file.vertices.map((vertex) => at(all, vertex));
  }

  /** 比例 t 的位置。`values` 是線上每個頂點的某種座標。 */
  at(t: number, values: readonly (readonly number[])[]): number[] {
    const last = this.t.length - 1;
    if (t <= at(this.t, 0)) return [...at(values, 0)];
    if (t >= at(this.t, last)) return [...at(values, last)];
    let low = 0;
    let high = last;
    while (high - low > 1) {
      const middle = (low + high) >> 1;
      if (at(this.t, middle) <= t) low = middle;
      else high = middle;
    }
    const from = at(this.t, low);
    const ratio = (t - from) / (at(this.t, high) - from);
    const a = at(values, low);
    const b = at(values, high);
    return a.map((value, k) => value + ratio * (at(b, k) - value));
  }

  /** 這條線的頂點在某張地圖上的位置。 */
  onChart(chart: Chart): Vec2[] {
    return this.vertices.map((vertex) => {
      const index = chart.local.get(vertex);
      if (index === undefined) throw new RangeError('這條基準線不在這張地圖的邊界上');
      return at(chart.uv, index);
    });
  }
}
