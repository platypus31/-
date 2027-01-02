// 描線與比對用的小工具：兩點對位、沿著折線取點、通過幾個點的平滑曲線、兩條線差多遠。
// 瀏覽器的頁面與 Node 的量測共用。
import type { Cubic, Vec2 } from '@shoemaker/geom';
import type { Vec3 } from '../s2_last_charts/charts';

function must<T>(value: T | undefined | null, what: string): T {
  if (value === undefined || value === null) throw new Error(`找不到${what}`);
  return value;
}

/** 兩點對位：照片上的兩個點對到畫面上的兩個點，只有平移、旋轉、等比縮放。照片的 y 往下，畫面的 y 往上。 */
export function align(fromA: Vec2, fromB: Vec2, toA: Vec2, toB: Vec2): (pixel: Vec2) => Vec2 {
  const flip = (p: Vec2): Vec2 => [p[0], -p[1]];
  const [a, b] = [flip(fromA), flip(fromB)];
  const [dx, dy] = [b[0] - a[0], b[1] - a[1]];
  const [ex, ey] = [toB[0] - toA[0], toB[1] - toA[1]];
  const squared = dx * dx + dy * dy;
  // 複數相除：(e) / (d)
  const [mr, mi] = [(ex * dx + ey * dy) / squared, (ey * dx - ex * dy) / squared];
  return (pixel) => {
    const [x, y] = [pixel[0] - a[0], -pixel[1] - a[1]];
    return [toA[0] + mr * x - mi * y, toA[1] + mi * x + mr * y];
  };
}

function distance3(a: Vec3, b: Vec3): number {
  return Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
}

/** 一個點到一條折線的距離。 */
export function toPolyline(point: Vec3, line: readonly Vec3[]): number {
  let best = Infinity;
  for (let k = 0; k + 1 < line.length; k++) {
    const a = must(line[k], '點');
    const b = must(line[k + 1], '點');
    const along: Vec3 = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
    const squared = along[0] ** 2 + along[1] ** 2 + along[2] ** 2;
    const offset: Vec3 = [point[0] - a[0], point[1] - a[1], point[2] - a[2]];
    const ratio =
      squared === 0
        ? 0
        : Math.min(
            Math.max((offset[0] * along[0] + offset[1] * along[1] + offset[2] * along[2]) / squared, 0),
            1,
          );
    best = Math.min(
      best,
      distance3(point, [a[0] + ratio * along[0], a[1] + ratio * along[1], a[2] + ratio * along[2]]),
    );
  }
  return best;
}

/** 沿著折線等距取 `count` 個點（含兩端）。 */
export function sampleAlong(line: readonly Vec2[], count: number): Vec2[] {
  const lengths = [0];
  for (let k = 1; k < line.length; k++) {
    const [a, b] = [must(line[k - 1], '點'), must(line[k], '點')];
    lengths.push(must(lengths[k - 1], '長度') + Math.hypot(b[0] - a[0], b[1] - a[1]));
  }
  const total = must(lengths.at(-1), '長度');
  const out: Vec2[] = [];
  let k = 1;
  for (let i = 0; i < count; i++) {
    const target = (total * i) / (count - 1);
    while (k < line.length - 1 && must(lengths[k], '長度') < target) k++;
    const [a, b] = [must(line[k - 1], '點'), must(line[k], '點')];
    const span = must(lengths[k], '長度') - must(lengths[k - 1], '長度');
    const ratio = span === 0 ? 0 : (target - must(lengths[k - 1], '長度')) / span;
    out.push([a[0] + ratio * (b[0] - a[0]), a[1] + ratio * (b[1] - a[1])]);
  }
  return out;
}

/** 通過每個點的平滑曲線（Catmull-Rom），換成一段一段的三次貝茲。 */
export function throughPoints(points: readonly Vec2[]): Cubic[] {
  const out: Cubic[] = [];
  for (let k = 0; k + 1 < points.length; k++) {
    const p1 = must(points[k], '點');
    const p2 = must(points[k + 1], '點');
    const p0 = points[k - 1] ?? p1;
    const p3 = points[k + 2] ?? p2;
    out.push([
      p1,
      [p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6],
      [p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6],
      p2,
    ]);
  }
  return out;
}

/** 描出來的線和原本的線差多遠（公釐）：描的線上每一點離原線多遠，以及原線有沒有哪一段沒被描到。 */
export function deviation(traced: readonly Vec3[], truth: readonly Vec3[]) {
  const off = traced.map((point) => toPolyline(point, truth)).sort((a, b) => a - b);
  const uncovered = truth.map((point) => toPolyline(point, traced)).sort((a, b) => a - b);
  const mean = off.reduce((sum, value) => sum + value, 0) / off.length;
  return {
    mean,
    p90: must(off[Math.floor(off.length * 0.9)], '分位數'),
    max: must(off.at(-1), '最大值'),
    uncovered: must(uncovered.at(-1), '最大值'),
  };
}
