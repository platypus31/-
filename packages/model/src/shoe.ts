/**
 * 設計檔（`.shoe.json`）的形狀：一雙鞋的設計。
 *
 * 這裡是形狀的唯一定義：`schema/shoemaker.shoe.schema.json` 由這個檔產生（`npm run schema`），
 * Python 端讀的是產生出來的檔。欄位的意義見 `docs/spec/shoe-file.md`。
 *
 * 形狀只管欄位、型別與允許的值。引用對不對得上、邊界有沒有封口這類問題不會讓檔案讀不進來，
 * 而是列成診斷（`diagnostics.ts`），畫到一半的設計才存得了檔。
 */
import { pattern, slug, text } from '@shoemaker/catalog';
import { z } from 'zod';
import { canonicalShoe } from './canonical';
import { SHOE_FORMAT, SHOE_VERSION } from './constants';
import { parseWith, rejectNewerVersion } from './errors';
import { colorwayId, edgeId, groupId, lastId, materialId, partId, pointId, shoeId } from './ids';
import { edgeSchema, groupSchema, partSchema, pointSchema } from './network';
import { deepFreeze, type DeepReadonly } from './types';

/** 季別：春夏、秋冬。 */
export const SEASON_HALVES = ['SS', 'AW'] as const;

const hash = pattern(/^sha256:[0-9a-f]{64}$/, '內容指紋要寫成 sha256: 加上 64 個十六進位字元');
const catalogVersion = pattern(/^[0-9]+\.[0-9]+\.[0-9]+$/, '版本要寫成 1.2.3 的形式');
const color = pattern(/^#[0-9a-f]{6}$/, '顏色要寫成 #rrggbb（小寫）');

/** 企劃資訊：這雙鞋是哪一種鞋款、哪一年哪一季。還沒決定的可以不寫。 */
export const briefSchema = z.strictObject({
  category: slug.optional(),
  season: z
    .strictObject({ year: z.int().min(2000).max(2100), half: z.enum(SEASON_HALVES).optional() })
    .optional(),
});

/** 設計檔裡內嵌的材料：實際用到的才放進來，目錄或材料表之後改了不會影響舊檔。 */
export const materialSchema = z.strictObject({
  /** 材料類別（目錄的代號）。 */
  class: slug,
  name: text,
});

/** 某個零件在某個配色方案裡用什麼材料、什麼顏色。 */
export const assignmentSchema = z.strictObject({
  material: materialId.optional(),
  color: color.optional(),
});

export const colorwaySchema = z.strictObject({
  name: text,
  assign: z.record(partId, assignmentSchema),
});

export const shoeFileSchema = z.strictObject({
  format: z.literal(SHOE_FORMAT),
  version: z.literal(SHOE_VERSION),
  id: shoeId,
  /** 修訂序號：每套用一個操作（包含復原與重做）加一，只會變大。 */
  revision: z.int().min(0),
  name: text,
  brief: briefSchema,
  /** 這雙鞋畫在哪一支鞋楦上。 */
  last: z.strictObject({ id: lastId, hash }),
  /** 存檔時用的目錄版本。 */
  catalog: z.strictObject({ version: catalogVersion }),
  points: z.record(pointId, pointSchema),
  edges: z.record(edgeId, edgeSchema),
  parts: z.record(partId, partSchema),
  groups: z.record(groupId, groupSchema),
  colorways: z.record(colorwayId, colorwaySchema),
  materials: z.record(materialId, materialSchema),
});

export type Brief = DeepReadonly<z.output<typeof briefSchema>>;
export type Material = DeepReadonly<z.output<typeof materialSchema>>;
export type Assignment = DeepReadonly<z.output<typeof assignmentSchema>>;
export type Colorway = DeepReadonly<z.output<typeof colorwaySchema>>;
/** 讀好、形狀檢查過的設計檔。不可修改；要改請經過操作（`operations.ts`）。 */
export type Shoe = DeepReadonly<z.output<typeof shoeFileSchema>>;

/**
 * 把讀進來的 JSON 變成設計檔。
 *
 * 形狀不對時丟出 `FormatError`。讀進來的數字會整理成檔案的精度（座標到 0.001 公釐），
 * 所以記憶體裡的內容和存回去的檔案是同一份。
 */
export function parseShoe(input: unknown): Shoe {
  rejectNewerVersion('設計檔', input, SHOE_FORMAT, SHOE_VERSION);
  return deepFreeze(canonicalShoe(parseWith('設計檔', shoeFileSchema, input)));
}
