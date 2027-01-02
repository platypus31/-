/**
 * 三次貝茲曲線。
 *
 * 專案裡的曲線只有這一種（`docs/spec/shoe-file.md`）。Python 端有同一套算法
 * （`python/shoemaker/geom/bezier.py`），兩邊用 `fixtures/curves/` 的同一批標準答案檢查；
 * 改這裡的算法時兩邊要一起改。
 */
import { FLATTEN_CHORD, LENGTH_TOLERANCE, MAX_SUBDIVISION_DEPTH } from './tolerance';
import { distance, distanceToSegment, lerp, type Vec2 } from './vec';

/** 三次貝茲曲線的四個控制點：起點、兩個控制點、終點。 */
export type Cubic = readonly [p0: Vec2, p1: Vec2, p2: Vec2, p3: Vec2];

/** 在 t 把曲線切成兩段（de Casteljau）。t 在 0 與 1 之間。 */
export function split(curve: Cubic, t: number): readonly [Cubic, Cubic] {
  const [p0, p1, p2, p3] = curve;
  const a = lerp(p0, p1, t);
  const b = lerp(p1, p2, t);
  const c = lerp(p2, p3, t);
  const ab = lerp(a, b, t);
  const bc = lerp(b, c, t);
  const middle = lerp(ab, bc, t);
  return [
    [p0, a, ab, middle],
    [middle, bc, c, p3],
  ];
}

/** 曲線在 t 的位置。t 是 0 得到起點，1 得到終點。 */
export function pointAt(curve: Cubic, t: number): Vec2 {
  return split(curve, t)[0][3];
}

function chordLength(curve: Cubic): number {
  return distance(curve[0], curve[3]);
}

function polygonLength(curve: Cubic): number {
  return distance(curve[0], curve[1]) + distance(curve[1], curve[2]) + distance(curve[2], curve[3]);
}

function lengthOf(curve: Cubic, tolerance: number, depth: number): number {
  const chord = chordLength(curve);
  const polygon = polygonLength(curve);
  // 曲線的長度一定在弦長與控制多邊形長度之間；兩者夠接近時取平均
  if (depth >= MAX_SUBDIVISION_DEPTH || polygon - chord <= tolerance) return (chord + polygon) / 2;
  const [first, second] = split(curve, 0.5);
  return lengthOf(first, tolerance / 2, depth + 1) + lengthOf(second, tolerance / 2, depth + 1);
}

/** 曲線的長度，誤差不超過 `tolerance`。做法是對半切到每一小段都夠直為止。 */
export function length(curve: Cubic, tolerance: number = LENGTH_TOLERANCE): number {
  return lengthOf(curve, tolerance, 0);
}

function flattenInto(curve: Cubic, tolerance: number, depth: number, points: Vec2[]): void {
  const [p0, p1, p2, p3] = curve;
  const flat = distanceToSegment(p1, p0, p3) <= tolerance && distanceToSegment(p2, p0, p3) <= tolerance;
  if (depth >= MAX_SUBDIVISION_DEPTH || flat) {
    points.push(p3);
    return;
  }
  const [first, second] = split(curve, 0.5);
  flattenInto(first, tolerance, depth + 1, points);
  flattenInto(second, tolerance, depth + 1, points);
}

/**
 * 把曲線換成折線：回傳的點依序連起來，離曲線最遠不超過 `tolerance`。
 * 第一個點是起點，最後一個點是終點。
 */
export function flatten(curve: Cubic, tolerance: number = FLATTEN_CHORD): Vec2[] {
  const points: Vec2[] = [curve[0]];
  flattenInto(curve, tolerance, 0, points);
  return points;
}
