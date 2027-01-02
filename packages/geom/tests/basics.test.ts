import { describe, expect, test } from 'vitest';
import {
  add,
  cross,
  distance,
  distanceToSegment,
  dot,
  lerp,
  polylineLength,
  scale,
  seededRandom,
  signedArea,
  subtract,
} from '../src/index';

describe('向量', () => {
  test('加、減、乘、內積、外積', () => {
    expect(add([1, 2], [3, 5])).toEqual([4, 7]);
    expect(subtract([1, 2], [3, 5])).toEqual([-2, -3]);
    expect(scale([1, -2], 3)).toEqual([3, -6]);
    expect(dot([1, 2], [3, 5])).toBe(13);
    expect(cross([1, 0], [0, 1])).toBe(1);
    expect(cross([0, 1], [1, 0])).toBe(-1);
  });

  test('距離與內插', () => {
    expect(distance([0, 0], [3, 4])).toBe(5);
    expect(lerp([0, 0], [10, 20], 0.25)).toEqual([2.5, 5]);
    expect(lerp([0, 0], [10, 20], 0)).toEqual([0, 0]);
    expect(lerp([0, 0], [10, 20], 1)).toEqual([10, 20]);
  });

  test('點到線段的距離：垂足在線段上、超出兩端、線段退化成一點', () => {
    expect(distanceToSegment([5, 3], [0, 0], [10, 0])).toBe(3);
    expect(distanceToSegment([-3, 4], [0, 0], [10, 0])).toBe(5);
    expect(distanceToSegment([13, 4], [0, 0], [10, 0])).toBe(5);
    expect(distanceToSegment([3, 4], [0, 0], [0, 0])).toBe(5);
  });
});

describe('折線', () => {
  test('長度是各段相加；少於兩個點是 0', () => {
    expect(
      polylineLength([
        [0, 0],
        [3, 4],
        [3, 10],
      ]),
    ).toBe(11);
    expect(polylineLength([[1, 1]])).toBe(0);
    expect(polylineLength([])).toBe(0);
  });

  test('有向面積：逆時針是正的，順時針是負的', () => {
    const square = [
      [0, 0],
      [10, 0],
      [10, 10],
      [0, 10],
    ] as const;
    expect(signedArea(square)).toBe(100);
    expect(signedArea([...square].reverse())).toBe(-100);
    expect(signedArea([])).toBe(0);
  });
});

describe('由種子產生的亂數', () => {
  test('同一個種子得到同一串數字', () => {
    const first = seededRandom(42);
    const second = seededRandom(42);
    const values = Array.from({ length: 5 }, () => first());
    expect(Array.from({ length: 5 }, () => second())).toEqual(values);
  });

  test('不同的種子得到不同的數字', () => {
    expect(seededRandom(1)()).not.toBe(seededRandom(2)());
  });

  test('數字在 0（含）與 1（不含）之間，而且不是都擠在一起', () => {
    const random = seededRandom(20270101);
    const values = Array.from({ length: 2000 }, () => random());
    expect(Math.min(...values)).toBeGreaterThanOrEqual(0);
    expect(Math.max(...values)).toBeLessThan(1);
    const mean = values.reduce((sum, value) => sum + value, 0) / values.length;
    expect(Math.abs(mean - 0.5)).toBeLessThan(0.03);
  });

  test('這個算法的輸出是固定的（換算法會讓舊的組合重現不出來）', () => {
    const random = seededRandom(1);
    expect([random(), random(), random()].map((value) => Math.floor(value * 2 ** 32))).toEqual([
      2693262067, 11749833, 2265367787,
    ]);
  });
});
