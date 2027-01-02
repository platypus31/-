import reference from '../../../fixtures/curves/cubic.json';
import type { Cubic, Vec2 } from '../src/index';

/** `fixtures/curves/cubic.json` 的一條曲線與它的標準答案。 */
export interface ReferenceCase {
  readonly name: string;
  readonly curve: Cubic;
  readonly length: number;
  readonly points: readonly { readonly t: number; readonly at: Vec2 }[];
  /** 曲線上等間隔取的點，用來檢查折線離曲線有多遠。 */
  readonly samples: readonly Vec2[];
}

function vec(value: readonly number[]): Vec2 {
  const [x, y] = value;
  if (x === undefined || y === undefined || value.length !== 2) throw new Error('標準答案的點要是兩個數字');
  return [x, y];
}

function cubic(value: readonly (readonly number[])[]): Cubic {
  const [p0, p1, p2, p3] = value.map(vec);
  if (!p0 || !p1 || !p2 || !p3 || value.length !== 4) throw new Error('標準答案的曲線要有四個控制點');
  return [p0, p1, p2, p3];
}

export const REFERENCE_CASES: readonly ReferenceCase[] = reference.cases.map((entry) => ({
  name: entry.name,
  curve: cubic(entry.curve),
  length: entry.length,
  points: entry.points.map((point) => ({ t: point.t, at: vec(point.at) })),
  samples: entry.samples.map(vec),
}));

/** 兩種語言和標準答案之間容許的差距（公釐）。見架構原則 10。 */
export const AGREEMENT = 0.01;
