/**
 * 設計檔（`.shoe.json`）的形狀：一雙鞋的設計。
 *
 * 這裡是形狀的唯一定義：`schema/shoemaker.shoe.schema.json` 由這個檔產生（`npm run schema`），
 * Python 端讀的是產生出來的檔。欄位的意義見 `docs/spec/shoe-file.md`。
 *
 * 形狀只管欄位、型別與允許的值。引用對不對得上、邊界有沒有封口這類問題不會讓檔案讀不進來，
 * 而是列成診斷（`diagnostics.ts`），畫到一半的設計才存得了檔。
 */
import { componentCode, pattern, slug, text } from '@shoemaker/catalog';
import { z } from 'zod';
import { canonicalShoe } from './canonical';
import { SHOE_FORMAT, SHOE_VERSION } from './constants';
import { detailSchema } from './details';
import { parseWith, rejectNewerVersion } from './errors';
import {
  colorwayId,
  detailId,
  edgeId,
  groupId,
  lastId,
  materialId,
  partId,
  pointId,
  shoeId,
  soleId,
} from './ids';
import { densitySchema, edgeSchema, groupSchema, lengthSchema, partSchema, pointSchema } from './network';
import { deepFreeze, type DeepReadonly } from './types';
import { upgradeShoe } from './upgrade';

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
  /** 厚度（公釐）。線材是直徑。 */
  thickness: lengthSchema.optional(),
  /** 密度（g/cm³），估重量用。 */
  density: densitySchema.optional(),
});

/**
 * 色卡上的色號：哪一套色彩系統、哪一個號碼。色卡的對照表不在設計檔裡，也不在專案裡
 * （多半有授權限制）；設計檔只記「指定的是哪一號」，旁邊的 `color` 是螢幕上用的近似色。
 */
export const swatchSchema = z.strictObject({ system: text, code: text });

/** 顏色：近似色值與（有指定的話）色號。 */
const paint = { color: color.optional(), swatch: swatchSchema.optional() };
export const paintSchema = z.strictObject(paint);

/** 某個零件（或鞋底的某一層）在某個配色方案裡用什麼材料、什麼顏色。 */
export const assignmentSchema = z.strictObject({ material: materialId.optional(), ...paint });

/**
 * 配色方案：同一個外形的一種外觀。`assign` 管零件；`details` 管細節（車線、膠條、印刷、鞋眼的顏色）；
 * `sole` 管鞋底套件裡的每一層（鍵是套件裡那一層的代號）；`thread` 是沒有另外指定的車線用的顏色。
 */
export const colorwaySchema = z.strictObject({
  name: text,
  assign: z.record(partId, assignmentSchema),
  details: z.record(detailId, paintSchema),
  sole: z.record(slug, assignmentSchema),
  thread: paintSchema.optional(),
  lace: paintSchema.optional(),
  laceTip: paintSchema.optional(),
});

/**
 * 夾層的硬件：後跟硬襯、鞋頭硬襯、中底布這些夾在面布與內裡之間、外形由鞋面推出來的零件。
 * 設計檔只記「有哪幾種、多厚、延伸多遠」，外形由製成核心算（`docs/adr/0022-sole-and-inner-parts-as-packages.md`）。
 * `reach` 是沿著楦底線延伸的長度，`height` 是從楦底線往上的高度。
 */
export const innerSchema = z.strictObject({
  thickness: lengthSchema,
  reach: lengthSchema.optional(),
  height: lengthSchema.optional(),
  material: materialId.optional(),
});

/** 鞋帶：寬、厚，以及要不要打蝴蝶結。穿過設計檔裡所有的鞋眼。 */
export const laceSchema = z.strictObject({
  width: lengthSchema,
  thickness: lengthSchema,
  bow: z.boolean().optional(),
  material: materialId.optional(),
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
  /** 用哪一個鞋底套件。還沒決定可以不寫。 */
  sole: z.strictObject({ id: soleId, hash }).optional(),
  /** 存檔時用的目錄版本。 */
  catalog: z.strictObject({ version: catalogVersion }),
  points: z.record(pointId, pointSchema),
  edges: z.record(edgeId, edgeSchema),
  parts: z.record(partId, partSchema),
  details: z.record(detailId, detailSchema),
  groups: z.record(groupId, groupSchema),
  /** 夾層的硬件，鍵是零件種類（目錄編號），每種最多一筆。 */
  inner: z.record(componentCode, innerSchema),
  lace: laceSchema.optional(),
  colorways: z.record(colorwayId, colorwaySchema),
  materials: z.record(materialId, materialSchema),
});

export type Brief = DeepReadonly<z.output<typeof briefSchema>>;
export type Material = DeepReadonly<z.output<typeof materialSchema>>;
export type Swatch = DeepReadonly<z.output<typeof swatchSchema>>;
export type Paint = DeepReadonly<z.output<typeof paintSchema>>;
export type Inner = DeepReadonly<z.output<typeof innerSchema>>;
export type Lace = DeepReadonly<z.output<typeof laceSchema>>;
export type Assignment = DeepReadonly<z.output<typeof assignmentSchema>>;
export type Colorway = DeepReadonly<z.output<typeof colorwaySchema>>;
/** 讀好、形狀檢查過的設計檔。不可修改；要改請經過操作（`operations.ts`）。 */
export type Shoe = DeepReadonly<z.output<typeof shoeFileSchema>>;

/**
 * 把讀進來的 JSON 變成設計檔。
 *
 * 舊版本的檔案先升級到現在的版本（`upgrade.ts`），再檢查形狀；形狀不對時丟出 `FormatError`。
 * 讀進來的數字會整理成檔案的精度（座標到 0.001 公釐），所以記憶體裡的內容和存回去的檔案是同一份。
 */
export function parseShoe(input: unknown): Shoe {
  rejectNewerVersion('設計檔', input, SHOE_FORMAT, SHOE_VERSION);
  return deepFreeze(canonicalShoe(parseWith('設計檔', shoeFileSchema, upgradeShoe(input))));
}
