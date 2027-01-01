// 視圖（側面、俯視、前、後）與楦面地圖之間的換算。
//
// 每個視圖都是正投影：站在某個方向平平地看過去。畫面上的一個點對應一條視線，
// 視線打到楦面的第一個點就是它在楦面上的位置，再查那個三角形就得到地圖上的座標。
// 反過來很簡單：地圖 → 3D → 丟掉深度。
//
// 這是驗證用的程式。通過之後整理進核心套件。
import { cross, subtract, type Vec2 } from '@shoemaker/geom';
import type { Chart, DatumLine, Vec3 } from '../s2_last_charts/charts';

export type ViewName = 'lateral' | 'medial' | 'top' | 'front' | 'back';

/** 每個視圖：畫面的右方向與上方向。看的方向是右 × 上，指向觀看者。和 spikes/common/plot.py 同一份。 */
export const VIEW_AXES: Readonly<Record<ViewName, { readonly right: Vec3; readonly up: Vec3 }>> = {
  lateral: { right: [1, 0, 0], up: [0, 0, 1] }, // 站在外側看（右腳的外側在 −Y），鞋頭朝右
  medial: { right: [-1, 0, 0], up: [0, 0, 1] }, // 站在內側看，鞋頭朝左
  top: { right: [1, 0, 0], up: [0, 1, 0] }, // 從上面往下看
  front: { right: [0, 1, 0], up: [0, 0, 1] }, // 站在鞋頭前面往後跟看
  back: { right: [0, -1, 0], up: [0, 0, 1] },
};

function dot3(a: Vec3, b: Vec3): number {
  return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}

function cross3(a: Vec3, b: Vec3): Vec3 {
  return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
}

function minus3(a: Vec3, b: Vec3): Vec3 {
  return [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
}

/** 一個 2×2 的矩陣，寫成兩列。 */
export type Matrix = readonly [readonly [number, number], readonly [number, number]];

export interface Hit {
  /** 地圖上的座標（公釐） */
  readonly uv: Vec2;
  /** 離觀看者多近（數字大的在前面）。同一個畫面上有兩個半面時，用它決定誰在前面 */
  readonly depth: number;
  /** 打到的三角形 */
  readonly triangle: number;
  /** 畫面上移動 1 公釐，地圖上移動多少：地圖上的位移 = jacobian × 畫面上的位移 */
  readonly jacobian: Matrix;
}

export interface Snap {
  readonly line: string;
  readonly t: number;
  /** 吸附到的位置（畫面座標，公釐） */
  readonly at: Vec2;
  /** 離游標多遠（畫面上的公釐） */
  readonly distance: number;
}

function at<T>(values: readonly T[], index: number): T {
  const value = values[index];
  if (value === undefined) throw new RangeError(`索引超出範圍：${String(index)}`);
  return value;
}

export function transform(matrix: Matrix, vector: Vec2): Vec2 {
  return [
    matrix[0][0] * vector[0] + matrix[0][1] * vector[1],
    matrix[1][0] * vector[0] + matrix[1][1] * vector[1],
  ];
}

export function inverse(matrix: Matrix): Matrix | null {
  const determinant = matrix[0][0] * matrix[1][1] - matrix[0][1] * matrix[1][0];
  if (Math.abs(determinant) < 1e-12) return null;
  return [
    [matrix[1][1] / determinant, -matrix[0][1] / determinant],
    [-matrix[1][0] / determinant, matrix[0][0] / determinant],
  ];
}

/** 矩陣把單位長度最多放大幾倍（最大的奇異值）。 */
export function stretch(matrix: Matrix): number {
  const [[a, b], [c, d]] = matrix;
  const sum = a * a + b * b + c * c + d * d;
  const determinant = a * d - b * c;
  return Math.sqrt((sum + Math.sqrt(Math.max(sum * sum - 4 * determinant * determinant, 0))) / 2);
}

const CELLS = 96;
/** 三角形在畫面上的面積小於原本的這個比例，就當成「幾乎是側著看」，不拿來換算。 */
const EDGE_ON = 1e-6;

/** 一張地圖（一個半面）從某個方向看過去的樣子。 */
export class SurfaceView {
  readonly name: ViewName;
  readonly chart: Chart;
  /** 地圖上每個頂點在畫面上的位置（公釐） */
  readonly projected: readonly Vec2[];
  /** 每個三角形是不是正面朝著觀看者 */
  readonly facing: readonly boolean[];
  /** 畫面的範圍 */
  readonly low: Vec2;
  readonly high: Vec2;
  private readonly depth: readonly number[];
  private readonly right: Vec3;
  private readonly up: Vec3;
  /** 指向觀看者的方向 */
  readonly forward: Vec3;
  private readonly step: Vec2;
  private readonly buckets = new Map<number, number[]>();

  constructor(chart: Chart, name: ViewName) {
    this.chart = chart;
    this.name = name;
    this.right = VIEW_AXES[name].right;
    this.up = VIEW_AXES[name].up;
    this.forward = cross3(this.right, this.up);
    this.projected = chart.points.map((point) => this.project(point));
    this.depth = chart.points.map((point) => dot3(point, this.forward));

    // 哪些三角形正面朝著觀看者：看它朝外的法線。地圖上的三角形一律逆時針，
    // 換到 3D 之後法線是一律朝外還是一律朝內，整張地圖是同一個答案（內側那張是鏡像的），
    // 用「法線是不是背對這個半面的中心」的多數決定。
    const center: [number, number, number] = [0, 0, 0];
    for (const point of chart.points)
      for (let k = 0; k < 3; k++) center[k] = (center[k] ?? 0) + (point[k] ?? 0) / chart.points.length;
    const normals = chart.triangles.map(([ia, ib, ic]) => {
      const a = at(chart.points, ia);
      return cross3(minus3(at(chart.points, ib), a), minus3(at(chart.points, ic), a));
    });
    let outward = 0;
    chart.triangles.forEach(([ia], index) => {
      outward += dot3(at(normals, index), minus3(at(chart.points, ia), center));
    });
    const sign = outward >= 0 ? 1 : -1;
    this.facing = normals.map((normal) => sign * dot3(normal, this.forward) > 0);

    let [lowX, lowY, highX, highY] = [Infinity, Infinity, -Infinity, -Infinity];
    for (const [x, y] of this.projected) {
      lowX = Math.min(lowX, x);
      lowY = Math.min(lowY, y);
      highX = Math.max(highX, x);
      highY = Math.max(highY, y);
    }
    this.low = [lowX, lowY];
    this.high = [highX, highY];
    this.step = [(highX - lowX) / CELLS, (highY - lowY) / CELLS];
    chart.triangles.forEach((triangle, index) => {
      if (!at(this.facing, index)) return;
      const corners = triangle.map((vertex) => at(this.projected, vertex));
      const first = this.cell([Math.min(...corners.map((c) => c[0])), Math.min(...corners.map((c) => c[1]))]);
      const last = this.cell([Math.max(...corners.map((c) => c[0])), Math.max(...corners.map((c) => c[1]))]);
      for (let i = first[0]; i <= last[0]; i++) {
        for (let j = first[1]; j <= last[1]; j++) {
          const key = i * CELLS + j;
          const bucket = this.buckets.get(key);
          if (bucket) bucket.push(index);
          else this.buckets.set(key, [index]);
        }
      }
    });
  }

  /** 3D 的點在畫面上的位置（公釐）。外側視圖鞋頭朝右，內側視圖鞋頭朝左，和實際看到的一樣。 */
  project(point: Vec3): Vec2 {
    return [dot3(point, this.right), dot3(point, this.up)];
  }

  private cell(point: Vec2): readonly [number, number] {
    const clamp = (value: number) => Math.min(Math.max(value, 0), CELLS - 1);
    return [
      clamp(Math.floor((point[0] - this.low[0]) / this.step[0])),
      clamp(Math.floor((point[1] - this.low[1]) / this.step[1])),
    ];
  }

  /** 三角形在地圖上的面積（兩倍）。 */
  private chartArea(triangle: number): number {
    const [ia, ib, ic] = at(this.chart.triangles, triangle);
    const a = at(this.chart.uv, ia);
    return cross(subtract(at(this.chart.uv, ib), a), subtract(at(this.chart.uv, ic), a));
  }

  /**
   * 某個三角形上，畫面上的位移換成地圖上的位移要乘的矩陣。
   * 這個三角形上「畫面座標 → 地圖座標」是一個仿射變換：uv = ua + [e0 e1] · [v0 v1]⁻¹ · (p − a)。
   * 幾乎是側著看的三角形回傳 null。
   */
  jacobianOf(triangle: number): Matrix | null {
    const [ia, ib, ic] = at(this.chart.triangles, triangle);
    const a = at(this.projected, ia);
    const v0 = subtract(at(this.projected, ib), a);
    const v1 = subtract(at(this.projected, ic), a);
    const denominator = cross(v0, v1);
    if (Math.abs(denominator) <= EDGE_ON * Math.abs(this.chartArea(triangle))) return null;
    const ua = at(this.chart.uv, ia);
    const e0 = subtract(at(this.chart.uv, ib), ua);
    const e1 = subtract(at(this.chart.uv, ic), ua);
    const back: Matrix = [
      [v1[1] / denominator, -v1[0] / denominator],
      [-v0[1] / denominator, v0[0] / denominator],
    ];
    return [
      [e0[0] * back[0][0] + e1[0] * back[1][0], e0[0] * back[0][1] + e1[0] * back[1][1]],
      [e0[1] * back[0][0] + e1[1] * back[1][0], e0[1] * back[0][1] + e1[1] * back[1][1]],
    ];
  }

  /** 地圖上某個位置的換算矩陣（用它所在的三角形）。 */
  jacobianAt(uv: Vec2): Matrix | null {
    return this.jacobianOf(this.chart.locate(uv).triangle);
  }

  /** 畫面上的一個點打到楦面的哪裡。沒有打到（在輪廓外面）回傳 null。 */
  hit(point: Vec2): Hit | null {
    const [i, j] = this.cell(point);
    let best: Hit | null = null;
    let bestDepth = -Infinity;
    for (const triangle of this.buckets.get(i * CELLS + j) ?? []) {
      const [ia, ib, ic] = at(this.chart.triangles, triangle);
      const a = at(this.projected, ia);
      const v0 = subtract(at(this.projected, ib), a);
      const v1 = subtract(at(this.projected, ic), a);
      const v2 = subtract(point, a);
      const denominator = cross(v0, v1);
      const w1 = cross(v2, v1) / denominator;
      const w2 = cross(v0, v2) / denominator;
      const w0 = 1 - w1 - w2;
      if (!(Math.min(w0, w1, w2) >= -1e-9)) continue;
      const depth = w0 * at(this.depth, ia) + w1 * at(this.depth, ib) + w2 * at(this.depth, ic);
      if (depth <= bestDepth) continue;
      const jacobian = this.jacobianOf(triangle);
      if (!jacobian) continue;
      bestDepth = depth;
      const ua = at(this.chart.uv, ia);
      const ub = at(this.chart.uv, ib);
      const uc = at(this.chart.uv, ic);
      best = {
        uv: [w0 * ua[0] + w1 * ub[0] + w2 * uc[0], w0 * ua[1] + w1 * ub[1] + w2 * uc[1]],
        depth,
        triangle,
        jacobian,
      };
    }
    return best;
  }

  /** 地圖上的座標在畫面上的位置。 */
  show(uv: Vec2): Vec2 {
    return this.project(this.chart.to3d(uv));
  }

  /** 畫面上的一個點離某條基準線最近的地方。 */
  nearest(point: Vec2, name: string, line: DatumLine): Snap {
    let best: Snap = { line: name, t: 0, at: this.project(at(line.points, 0)), distance: Infinity };
    for (let k = 0; k + 1 < line.points.length; k++) {
      const a = this.project(at(line.points, k));
      const b = this.project(at(line.points, k + 1));
      const along = subtract(b, a);
      const squared = along[0] * along[0] + along[1] * along[1];
      const offset = subtract(point, a);
      const ratio =
        squared === 0 ? 0 : Math.min(Math.max((offset[0] * along[0] + offset[1] * along[1]) / squared, 0), 1);
      const closest: Vec2 = [a[0] + ratio * along[0], a[1] + ratio * along[1]];
      const distance = Math.hypot(point[0] - closest[0], point[1] - closest[1]);
      if (distance < best.distance) {
        const t = at(line.t, k) + ratio * (at(line.t, k + 1) - at(line.t, k));
        best = { line: name, t, at: closest, distance };
      }
    }
    return best;
  }

  /**
   * 這個半面有多少是在自己的側面圖上點得到的，以及點得到的地方「畫面上 1 公釐等於楦面上幾公釐」。
   * 回傳每個三角形一筆：面積（地圖上，平方公釐）、是否點得到、放大倍率。
   */
  coverage(samples = 1): { area: number; reachable: boolean; stretch: number }[] {
    return this.chart.triangles.map(([ia, ib, ic], index) => {
      const area = Math.abs(this.chartArea(index)) / 2;
      const jacobian = at(this.facing, index) ? this.jacobianOf(index) : null;
      if (!jacobian) return { area, reachable: false, stretch: Infinity };
      // 正面朝著觀看者還不夠，前面可能有別的部位擋住：拿重心去打一次，看打到的是不是自己
      const a = at(this.projected, ia);
      const b = at(this.projected, ib);
      const c = at(this.projected, ic);
      let seen = 0;
      for (let k = 0; k < samples; k++) {
        const w =
          samples === 1
            ? [1 / 3, 1 / 3, 1 / 3]
            : [
                [0.6, 0.2, 0.2],
                [0.2, 0.6, 0.2],
                [0.2, 0.2, 0.6],
              ][k % 3];
        const [w0, w1, w2] = w as [number, number, number];
        const found = this.hit([w0 * a[0] + w1 * b[0] + w2 * c[0], w0 * a[1] + w1 * b[1] + w2 * c[1]]);
        if (found?.triangle === index) seen += 1;
      }
      return { area, reachable: seen > 0, stretch: stretch(jacobian) };
    });
  }
}
