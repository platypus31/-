// 幾個到處用到的小工具。
import type { Cubic, Vec2 } from '@shoemaker/geom';

export function need<T>(value: T | undefined | null, what: string): T {
  if (value === undefined || value === null) throw new Error(`找不到${what}`);
  return value;
}

export function at<T>(values: readonly T[], index: number): T {
  const value = values[index];
  if (value === undefined) throw new RangeError(`索引超出範圍：${String(index)}`);
  return value;
}

export function round(value: number, digits = 3): number {
  return Number.isFinite(value) ? Number(value.toPrecision(digits)) : value;
}

/** 一串數字的分位數（0 到 1）。空的回傳 NaN。 */
export function quantile(values: readonly number[], fraction: number): number {
  if (values.length === 0) return NaN;
  const sorted = [...values].sort((a, b) => a - b);
  return at(sorted, Math.min(sorted.length - 1, Math.max(0, Math.ceil(fraction * sorted.length) - 1)));
}

/** 三次貝茲在 t 的位置。 */
export function cubicAt(curve: Cubic, t: number): Vec2 {
  const s = 1 - t;
  const [a, b, c, d] = [s * s * s, 3 * s * s * t, 3 * s * t * t, t * t * t];
  return [
    a * curve[0][0] + b * curve[1][0] + c * curve[2][0] + d * curve[3][0],
    a * curve[0][1] + b * curve[1][1] + c * curve[2][1] + d * curve[3][1],
  ];
}

/** 曲線上等參數間隔的 `count + 1` 個點（含兩端）。 */
export function sampleCubic(curve: Cubic, count: number): Vec2[] {
  const points: Vec2[] = [];
  for (let k = 0; k <= count; k++) points.push(cubicAt(curve, k / count));
  return points;
}

/** 解一組線性方程式（高斯消去，選主元）。解不出來回傳 null。 */
export function solve(matrix: readonly (readonly number[])[], right: readonly number[]): number[] | null {
  const size = right.length;
  const rows = matrix.map((row, index) => [...row, at(right, index)]);
  for (let column = 0; column < size; column++) {
    let pivot = column;
    for (let row = column + 1; row < size; row++) {
      if (Math.abs(at(at(rows, row), column)) > Math.abs(at(at(rows, pivot), column))) pivot = row;
    }
    if (Math.abs(at(at(rows, pivot), column)) < 1e-12) return null;
    [rows[column], rows[pivot]] = [at(rows, pivot), at(rows, column)];
    const lead = at(rows, column);
    for (let row = 0; row < size; row++) {
      if (row === column) continue;
      const target = at(rows, row);
      const factor = at(target, column) / at(lead, column);
      if (factor === 0) continue;
      for (let k = column; k <= size; k++) target[k] = at(target, k) - factor * at(lead, k);
    }
  }
  return rows.map((row, index) => at(row, size) / at(row, index));
}

/**
 * 用一段三次貝茲貼合一串點，兩端固定。回傳曲線與最大的偏差。
 * 先照弦長給每個點一個參數，解出兩個控制點；再讓每個點在曲線上找更近的位置，重複幾次。
 */
export function fitCubic(points: readonly Vec2[]): { curve: Cubic; error: number } {
  const start = at(points, 0);
  const end = at(points, points.length - 1);
  const straight: Cubic = [start, start, end, end];
  if (points.length <= 2) return { curve: straight, error: 0 };
  const chord = [0];
  for (let k = 1; k < points.length; k++) {
    const [a, b] = [at(points, k - 1), at(points, k)];
    chord.push(at(chord, k - 1) + Math.hypot(b[0] - a[0], b[1] - a[1]));
  }
  const total = at(chord, chord.length - 1);
  if (total <= 1e-12) return { curve: straight, error: 0 };
  let t = chord.map((value) => value / total);
  let curve: Cubic = [
    start,
    [start[0] + (end[0] - start[0]) / 3, start[1] + (end[1] - start[1]) / 3],
    [end[0] - (end[0] - start[0]) / 3, end[1] - (end[1] - start[1]) / 3],
    end,
  ];
  for (let pass = 0; pass < 6; pass++) {
    let [a11, a12, a22, x1x, x1y, x2x, x2y] = [0, 0, 0, 0, 0, 0, 0];
    points.forEach((point, index) => {
      const u = at(t, index);
      const s = 1 - u;
      const [b0, b1, b2, b3] = [s * s * s, 3 * s * s * u, 3 * s * u * u, u * u * u];
      const restX = point[0] - b0 * start[0] - b3 * end[0];
      const restY = point[1] - b0 * start[1] - b3 * end[1];
      a11 += b1 * b1;
      a12 += b1 * b2;
      a22 += b2 * b2;
      x1x += b1 * restX;
      x1y += b1 * restY;
      x2x += b2 * restX;
      x2y += b2 * restY;
    });
    const determinant = a11 * a22 - a12 * a12;
    if (Math.abs(determinant) < 1e-14) break;
    curve = [
      start,
      [(a22 * x1x - a12 * x2x) / determinant, (a22 * x1y - a12 * x2y) / determinant],
      [(a11 * x2x - a12 * x1x) / determinant, (a11 * x2y - a12 * x1y) / determinant],
      end,
    ];
    // 每個點在曲線上找更近的位置（牛頓法走一步），參數保持由小到大
    const [p0, p1, p2, p3] = curve;
    let previous = 0;
    t = t.map((u, index) => {
      if (index === 0) return 0;
      if (index === points.length - 1) return 1;
      const s = 1 - u;
      const here = cubicAt(curve, u);
      const point = at(points, index);
      const d1: Vec2 = [
        3 * (s * s * (p1[0] - p0[0]) + 2 * s * u * (p2[0] - p1[0]) + u * u * (p3[0] - p2[0])),
        3 * (s * s * (p1[1] - p0[1]) + 2 * s * u * (p2[1] - p1[1]) + u * u * (p3[1] - p2[1])),
      ];
      const d2: Vec2 = [
        6 * (s * (p2[0] - 2 * p1[0] + p0[0]) + u * (p3[0] - 2 * p2[0] + p1[0])),
        6 * (s * (p2[1] - 2 * p1[1] + p0[1]) + u * (p3[1] - 2 * p2[1] + p1[1])),
      ];
      const off: Vec2 = [here[0] - point[0], here[1] - point[1]];
      const slope = d1[0] * d1[0] + d1[1] * d1[1] + off[0] * d2[0] + off[1] * d2[1];
      const step = Math.abs(slope) > 1e-12 ? (off[0] * d1[0] + off[1] * d1[1]) / slope : 0;
      previous = Math.max(previous, Math.min(Math.max(u - step, 0), 1));
      return previous;
    });
  }
  let error = 0;
  points.forEach((point, index) => {
    const here = cubicAt(curve, at(t, index));
    error = Math.max(error, Math.hypot(here[0] - point[0], here[1] - point[1]));
  });
  return { curve, error };
}
