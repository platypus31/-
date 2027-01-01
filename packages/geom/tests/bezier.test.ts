import { describe, expect, test } from 'vitest';
import {
  FLATTEN_CHORD,
  distance,
  distanceToSegment,
  flatten,
  length,
  pointAt,
  polylineLength,
  split,
  type Cubic,
  type Vec2,
} from '../src/index';
import { AGREEMENT, REFERENCE_CASES } from './reference';

function distanceToPolyline(point: Vec2, polyline: readonly Vec2[]): number {
  let nearest = Infinity;
  for (let index = 1; index < polyline.length; index += 1) {
    const from = polyline[index - 1];
    const to = polyline[index];
    if (from && to) nearest = Math.min(nearest, distanceToSegment(point, from, to));
  }
  return nearest;
}

describe('和標準答案比對（fixtures/curves/cubic.json）', () => {
  test('標準答案有讀到，而且不只是幾條簡單的線', () => {
    expect(REFERENCE_CASES).toHaveLength(20);
  });

  test.each(REFERENCE_CASES)('位置：$name', ({ curve, points }) => {
    for (const { t, at } of points) {
      expect(distance(pointAt(curve, t), at)).toBeLessThan(1e-9);
    }
  });

  test.each(REFERENCE_CASES)('長度：$name', ({ curve, length: expected }) => {
    expect(Math.abs(length(curve) - expected)).toBeLessThan(AGREEMENT);
  });

  test.each(REFERENCE_CASES)('折線：$name', ({ curve, samples, length: expected }) => {
    const polyline = flatten(curve);
    expect(polyline[0]).toEqual(curve[0]);
    expect(polyline.at(-1)).toEqual(curve[3]);
    // 曲線上每一個取樣點離折線都在容差以內
    for (const sample of samples) {
      expect(distanceToPolyline(sample, polyline)).toBeLessThanOrEqual(FLATTEN_CHORD + 1e-9);
    }
    // 折線是抄近路，不會比曲線長；也不會短太多
    const total = polylineLength(polyline);
    expect(total).toBeLessThanOrEqual(expected + 1e-9);
    expect(expected - total).toBeLessThan(0.5);
  });
});

describe('長度', () => {
  const arc: Cubic = [
    [12.345, 6.789],
    [80.5, 120.25],
    [210.125, 95.5],
    [287.3, 14.2],
  ];

  test('實際的誤差遠小於要求的容差', () => {
    const expected = REFERENCE_CASES.find((entry) => entry.name === '鞋面尺度的弧線')?.length ?? NaN;
    expect(Math.abs(length(arc) - expected)).toBeLessThan(1e-4);
  });

  test('容差放寬，結果變粗但仍在容差以內', () => {
    const fine = length(arc, 1e-6);
    expect(Math.abs(length(arc, 1) - fine)).toBeLessThan(1);
    expect(length(arc, 1)).not.toBe(fine);
  });

  test('退化成一個點的曲線長度是 0，不會切不完', () => {
    const dot: Cubic = [
      [5, 5],
      [5, 5],
      [5, 5],
      [5, 5],
    ];
    expect(length(dot)).toBe(0);
    expect(flatten(dot)).toEqual([
      [5, 5],
      [5, 5],
    ]);
  });
});

describe('切分', () => {
  const curve: Cubic = [
    [0, 0],
    [50, 100],
    [100, -100],
    [150, 0],
  ];

  test.each([0.1, 0.25, 0.5, 0.9])('在 %f 切開：接點在原曲線上，兩段首尾相接', (t) => {
    const [first, second] = split(curve, t);
    expect(first[0]).toEqual(curve[0]);
    expect(second[3]).toEqual(curve[3]);
    expect(first[3]).toEqual(second[0]);
    expect(first[3]).toEqual(pointAt(curve, t));
  });

  test.each([0.1, 0.25, 0.5, 0.9])('在 %f 切開：兩段走的是原來那條曲線', (t) => {
    const [first, second] = split(curve, t);
    for (const u of [0, 0.3, 0.7, 1]) {
      expect(distance(pointAt(first, u), pointAt(curve, t * u))).toBeLessThan(1e-9);
      expect(distance(pointAt(second, u), pointAt(curve, t + (1 - t) * u))).toBeLessThan(1e-9);
    }
  });

  test.each([0.1, 0.25, 0.5, 0.9])('在 %f 切開：兩段的長度加起來等於原來的長度', (t) => {
    const [first, second] = split(curve, t);
    expect(Math.abs(length(first, 1e-7) + length(second, 1e-7) - length(curve, 1e-7))).toBeLessThan(1e-5);
  });

  test('不會改到傳進來的曲線', () => {
    const before = JSON.stringify(curve);
    split(curve, 0.5);
    flatten(curve);
    length(curve);
    expect(JSON.stringify(curve)).toBe(before);
  });
});

describe('折線', () => {
  test('直線只需要兩個點', () => {
    const line: Cubic = [
      [0, 0],
      [10, 0],
      [20, 0],
      [30, 0],
    ];
    expect(flatten(line)).toEqual([
      [0, 0],
      [30, 0],
    ]);
  });

  test('容差越小，點越多', () => {
    const curve = REFERENCE_CASES.find((entry) => entry.name === 'S 形')?.curve;
    if (!curve) throw new Error('找不到 S 形');
    expect(flatten(curve, 0.005).length).toBeGreaterThan(flatten(curve, 0.5).length);
  });

  test('控制點超出兩端的直線（來回走）不會被當成一段直線帶過', () => {
    const backAndForth = REFERENCE_CASES.find((entry) => entry.name === '在同一條直線上來回');
    if (!backAndForth) throw new Error('找不到這條曲線');
    const polyline = flatten(backAndForth.curve);
    expect(polyline.length).toBeGreaterThan(2);
    expect(Math.abs(polylineLength(polyline) - backAndForth.length)).toBeLessThan(0.5);
  });
});
