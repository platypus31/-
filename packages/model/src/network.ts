/**
 * 線網：點、線、零件、群組。
 *
 * 設計檔的鞋面是一張線網；之後素材包裡的元素也是同一種結構（只是座標換成通用座標），
 * 所以形狀只定義在這裡。欄位的意義見 `docs/spec/shoe-file.md`。
 */
import { componentCode, text } from '@shoemaker/catalog';
import { z } from 'zod';
import {
  CHARTS,
  COORDINATE_LIMIT,
  DATUM_LINES,
  DENSITY_DECIMALS,
  DENSITY_LIMIT,
  JOINS,
  JUNCTIONS,
  LAYER_LIMIT,
  LENGTH_LIMIT,
  LINE_CHARTS,
  MEASURE_DECIMALS,
  type ChartId,
  type DatumLineId,
} from './constants';
import { edgeId, groupId, pointId } from './ids';
import type { DeepReadonly } from './types';

const coordinate = z.number().min(-COORDINATE_LIMIT).max(COORDINATE_LIMIT);
/** 平面上的位置或位移，單位公釐。 */
export const vectorSchema = z.tuple([coordinate, coordinate]);
/** 基準線上的比例，0 到 1。 */
export const ratioSchema = z.number().min(0).max(1);
/**
 * 正的尺寸（公釐）：厚度、寬度、間距、孔徑。
 * 下限是檔案存得下來的最小值（0.001）：比它小的數字四捨五入之後是 0，存檔再讀就讀不進來了。
 */
export const lengthSchema = z
  .number()
  .min(1 / 10 ** MEASURE_DECIMALS)
  .max(LENGTH_LIMIT);
/** 可以是 0 的距離（公釐）：離邊多遠。 */
export const distanceSchema = z.number().min(0).max(LENGTH_LIMIT);
/** 密度，g/cm³。下限同樣是檔案存得下來的最小值。 */
export const densitySchema = z
  .number()
  .min(1 / 10 ** DENSITY_DECIMALS)
  .max(DENSITY_LIMIT);

/**
 * 從基準線往地圖裡面偏：在 `toward` 那張地圖上，從基準線上的點沿著垂直於基準線的方向往裡走 `by` 公釐。
 * 鞋楦左右不對稱，兩張地圖上中線的位置不一樣；「離中線固定距離」的點（鞋舌開口、套結、鞋眼）
 * 用絕對座標記的話，換一支鞋楦兩側就不對稱了，所以另外有這種記法。
 */
export const insetSchema = z.strictObject({ by: lengthSchema, toward: z.enum(CHARTS) });

/**
 * 點。`on` 說明它在哪裡：
 * 在地圖上的點記錄座標 `at`；掛在基準線上的點記錄在線上的比例 `t`，換鞋楦時仍然在線上；
 * 掛在基準線上再加 `inset` 的點在線旁邊固定的距離，位置在 `inset.toward` 那張地圖上。
 */
export const pointSchema = z.discriminatedUnion('on', [
  z.strictObject({ on: z.enum(CHARTS), at: vectorSchema }),
  z.strictObject({ on: z.enum(DATUM_LINES), t: ratioSchema, inset: insetSchema.optional() }),
]);

/** 線的特殊用途。沒有寫的是一般的線（零件的邊界或設計線）。 */
export const EDGE_ROLES = ['bite-line'] as const;

/**
 * 線。`on` 說明它在哪裡：
 * 在地圖上的線是三次貝茲曲線，`h1`、`h2` 是兩個控制點相對於起點、終點的位移；
 * 沿著基準線走的線沒有自己的外形，跟著鞋楦的那條線。
 */
export const edgeSchema = z.discriminatedUnion('on', [
  z.strictObject({
    on: z.enum(CHARTS),
    from: pointId,
    to: pointId,
    h1: vectorSchema,
    h2: vectorSchema,
    role: z.enum(EDGE_ROLES).optional(),
    group: groupId.optional(),
  }),
  z.strictObject({
    on: z.enum(DATUM_LINES),
    from: pointId,
    to: pointId,
    role: z.enum(EDGE_ROLES).optional(),
    group: groupId.optional(),
  }),
]);

/** 邊界的一段：哪一條線，順著走（1）還是倒著走（-1）。 */
export const segmentSchema = z.strictObject({ edge: edgeId, dir: z.literal([1, -1]) });
/** 一圈邊界：各段依序首尾相接，最後一段接回第一段。 */
export const loopSchema = z.array(segmentSchema).min(1);

/**
 * 泡棉：這一片底下墊的泡棉（鞋舌、鞋領）。`thickness` 是最厚的地方；
 * 從零件的邊往裡 `reach` 公釐之內由薄變厚，邊緣才收得下去。
 */
export const paddingSchema = z.strictObject({
  thickness: lengthSchema,
  reach: lengthSchema,
  density: densitySchema.optional(),
});

export const partSchema = z.strictObject({
  /** 零件種類（目錄編號）。還沒決定可以先不寫。 */
  code: componentCode.optional(),
  /** 自己取的名稱；不寫就用目錄的名稱。 */
  name: text.optional(),
  /** 圖面上給人看的標號。 */
  label: text.optional(),
  /** 疊合順序：數字大的在上面。 */
  layer: z.int().min(0).max(LAYER_LIMIT),
  group: groupId.optional(),
  /** 做法：怎麼固定在底下那一層上。 */
  join: z.enum(JOINS).optional(),
  padding: paddingSchema.optional(),
  boundary: loopSchema,
  /** 挖空的部分，每一圈各自封閉。 */
  holes: z.array(loopSchema).min(1).optional(),
});

export const groupSchema = z.strictObject({ name: text });

export type Vector = DeepReadonly<z.output<typeof vectorSchema>>;
export type Point = DeepReadonly<z.output<typeof pointSchema>>;
export type ChartPoint = Extract<Point, { on: ChartId }>;
export type DatumPoint = Extract<Point, { on: DatumLineId }>;
export type Inset = DeepReadonly<z.output<typeof insetSchema>>;
export type Padding = DeepReadonly<z.output<typeof paddingSchema>>;
export type Edge = DeepReadonly<z.output<typeof edgeSchema>>;
export type CurveEdge = Extract<Edge, { on: ChartId }>;
export type DatumEdge = Extract<Edge, { on: DatumLineId }>;
export type EdgeRole = (typeof EDGE_ROLES)[number];
export type Segment = DeepReadonly<z.output<typeof segmentSchema>>;
export type Loop = readonly Segment[];
export type Part = DeepReadonly<z.output<typeof partSchema>>;
export type Group = DeepReadonly<z.output<typeof groupSchema>>;

export function isChart(on: ChartId | DatumLineId): on is ChartId {
  return (CHARTS as readonly string[]).includes(on);
}

export function isChartPoint(point: Point): point is ChartPoint {
  return isChart(point.on);
}

export function isCurveEdge(edge: Edge): edge is CurveEdge {
  return isChart(edge.on);
}

/**
 * 這個點在某條基準線上的比例；不在那條線上回傳 `null`。
 * 鞋頭點與後跟點同時在中線與兩條楦底線上。
 */
export function lineParameter(point: Point, line: DatumLineId): number | null {
  // 往裡偏的點在線的旁邊，不在線上
  if (isChartPoint(point) || point.inset) return null;
  if (point.on === line) return point.t;
  for (const junction of JUNCTIONS) {
    if (point.on !== junction.canonical.on || point.t !== junction.canonical.t) continue;
    const same = junction.also.find((entry) => entry.on === line);
    if (same) return same.t;
  }
  return null;
}

/**
 * 這個點能不能當某張地圖上的線的端點：在那張地圖上，或掛在那張地圖邊界的基準線上。
 * 往裡偏的點只在它偏過去的那張地圖上。
 */
export function isOnChart(point: Point, chart: ChartId): boolean {
  if (isChartPoint(point)) return point.on === chart;
  if (point.inset) return point.inset.toward === chart && LINE_CHARTS[point.on].includes(chart);
  return LINE_CHARTS[point.on].includes(chart);
}

/** 一段邊界的起點與終點（點的代號）。 */
export function segmentEnds(segment: Segment, edge: Edge): readonly [start: string, end: string] {
  return segment.dir === 1 ? [edge.from, edge.to] : [edge.to, edge.from];
}

/** 零件的每一圈邊界：外圈在前，挖空的在後。 */
export function partLoops(part: Part): readonly Loop[] {
  return [part.boundary, ...(part.holes ?? [])];
}
