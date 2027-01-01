/** 平面上的點或向量，單位公釐。不可修改。 */
export type Vec2 = readonly [x: number, y: number];

export function add(a: Vec2, b: Vec2): Vec2 {
  return [a[0] + b[0], a[1] + b[1]];
}

export function subtract(a: Vec2, b: Vec2): Vec2 {
  return [a[0] - b[0], a[1] - b[1]];
}

export function scale(a: Vec2, factor: number): Vec2 {
  return [a[0] * factor, a[1] * factor];
}

export function dot(a: Vec2, b: Vec2): number {
  return a[0] * b[0] + a[1] * b[1];
}

/** 平面上的外積（z 分量）。正值代表 b 在 a 的逆時針方向。 */
export function cross(a: Vec2, b: Vec2): number {
  return a[0] * b[1] - a[1] * b[0];
}

export function distance(a: Vec2, b: Vec2): number {
  return Math.hypot(b[0] - a[0], b[1] - a[1]);
}

/** a 與 b 之間的內插：t 是 0 得到 a，1 得到 b。 */
export function lerp(a: Vec2, b: Vec2, t: number): Vec2 {
  return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
}

/** 點到線段的距離。線段退化成一個點時，就是到那個點的距離。 */
export function distanceToSegment(point: Vec2, from: Vec2, to: Vec2): number {
  const along = subtract(to, from);
  const lengthSquared = dot(along, along);
  if (lengthSquared === 0) return distance(point, from);
  const t = Math.min(1, Math.max(0, dot(subtract(point, from), along) / lengthSquared));
  return distance(point, lerp(from, to, t));
}
