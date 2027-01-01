import { cross, distance, type Vec2 } from './vec';

/** 折線的長度：各點依序連起來的總長。 */
export function polylineLength(points: readonly Vec2[]): number {
  let total = 0;
  for (let index = 1; index < points.length; index += 1) {
    const from = points[index - 1];
    const to = points[index];
    if (from && to) total += distance(from, to);
  }
  return total;
}

/**
 * 封閉多邊形的有向面積（最後一點接回第一點）。
 * 逆時針是正值，順時針是負值；在 y 軸朝上的座標系裡看。
 */
export function signedArea(points: readonly Vec2[]): number {
  let doubled = 0;
  for (let index = 0; index < points.length; index += 1) {
    const from = points[index];
    const to = points[(index + 1) % points.length];
    if (from && to) doubled += cross(from, to);
  }
  return doubled / 2;
}
