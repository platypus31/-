/**
 * 目錄四個檔案的形狀。
 *
 * 這裡是形狀的唯一定義：`schema/` 裡給 Python 用的 JSON Schema 由這個檔產生
 * （`npm run schema`），不要手改那些檔。欄位的意義見 `docs/spec/catalog.md`。
 *
 * 這裡只管形狀（有哪些欄位、型別、允許的值）。欄位之間的規則
 * （編號連號、引用對得上、三個分類說得通）由 `shoemaker catalog check` 檢查。
 */
import { z } from 'zod';

/** 角色：這個條目是不是零件。 */
export const ROLES = ['part', 'feature', 'treatment', 'edge-allowance', 'consumable'] as const;
/** 形狀：決定會不會出紙版、在 3D 裡怎麼建。 */
export const GEOMETRIES = ['panel', 'strip', 'molded', 'standard-item', 'none'] as const;
/** 位置：外露、夾層或內裡。 */
export const VISIBILITIES = ['exposed', 'sandwiched', 'lining', 'none'] as const;
/** 字典的九個模組與編號前綴，順序固定。 */
export const MODULES = [
  { id: 'A', prefix: 'UP' },
  { id: 'B', prefix: 'UR' },
  { id: 'C', prefix: 'TC' },
  { id: 'D', prefix: 'LN' },
  { id: 'E', prefix: 'IN' },
  { id: 'F', prefix: 'MD' },
  { id: 'G', prefix: 'OS' },
  { id: 'H', prefix: 'AS' },
  { id: 'I', prefix: 'AC' },
] as const;

const MODULE_IDS = ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I'] as const;

/**
 * 有格式要求的字串。說明文字同時寫進 JSON Schema（`errorMessage`），
 * Python 端檢查出同一個問題時，顯示的是同一句話。
 *
 * 樣式只用明確的字元集合，不用 \d、\s 這類簡寫：
 * 同一個樣式要在 JavaScript 與 Python 兩邊判斷出一樣的結果。
 */
function pattern(expression: RegExp, message: string) {
  return z.string().regex(expression, message).meta({ errorMessage: message });
}

const text = pattern(/[^ \t\r\n\u3000]/, '不能是空白');
const componentCode = pattern(/^(UP|UR|TC|LN|IN|MD|OS|AS|AC)-[0-9]{3}$/, '編號要寫成 UP-001 的形式');
const materialClassId = pattern(/^[a-z][a-z0-9]*(-[a-z0-9]+)*$/, '代號要用小寫英數與連字號');
const sectionNumber = pattern(/^[0-9]+\.[0-9]+$/, '章節要寫成 11.1 的形式');

function vocabulary<const T extends readonly [string, ...string[]]>(ids: T) {
  return z.array(z.strictObject({ id: z.enum(ids), zh: text, desc: text }));
}

function moduleEntry<const I extends string, const P extends string>(id: I, prefix: P) {
  return z.strictObject({
    id: z.literal(id),
    prefix: z.literal(prefix),
    zh: text,
    short: text,
    en: text,
    scope: text,
  });
}

export const manifestSchema = z.strictObject({
  format: z.literal('shoemaker.catalog'),
  version: pattern(/^[0-9]+\.[0-9]+\.[0-9]+$/, '版本要寫成 1.2.3 的形式'),
  status: z.enum(['draft', 'released']),
  source: text,
  note: text.optional(),
  vocab: z.strictObject({
    role: vocabulary(ROLES),
    geometry: vocabulary(GEOMETRIES),
    visibility: vocabulary(VISIBILITIES),
  }),
});

/** 九個模組是固定的：順序、代號與前綴都寫在形狀裡，資料只補上名稱與範圍。 */
export const modulesSchema = z.tuple([
  moduleEntry('A', 'UP'),
  moduleEntry('B', 'UR'),
  moduleEntry('C', 'TC'),
  moduleEntry('D', 'LN'),
  moduleEntry('E', 'IN'),
  moduleEntry('F', 'MD'),
  moduleEntry('G', 'OS'),
  moduleEntry('H', 'AS'),
  moduleEntry('I', 'AC'),
]);

export const componentAliasSchema = z.strictObject({
  zh: text,
  en: text,
  module: z.enum(MODULE_IDS),
  function: text,
  commonMaterialsText: text,
});

export const componentSchema = z.strictObject({
  code: componentCode,
  zh: text,
  en: text,
  function: text,
  role: z.enum(ROLES),
  geometry: z.enum(GEOMETRIES),
  visibility: z.enum(VISIBILITIES),
  parent: componentCode.optional(),
  host: z.array(componentCode).min(1).optional(),
  commonMaterials: z.array(materialClassId),
  commonMaterialsText: text,
  aliases: z.array(componentAliasSchema).min(1).optional(),
  safety: z.literal(true).optional(),
  review: text.optional(),
  deprecated: z.literal(true).optional(),
  replacedBy: componentCode.nullable().optional(),
});

export const componentsFileSchema = z.strictObject({
  format: z.literal('shoemaker.catalog.components'),
  modules: modulesSchema,
  components: z.array(componentSchema),
});

export const materialGroupSchema = z.strictObject({
  id: materialClassId,
  zh: text,
  en: text,
  section: sectionNumber.optional(),
});

export const materialClassSchema = z.strictObject({
  id: materialClassId,
  group: materialClassId,
  zh: text,
  en: text,
  abbr: text.optional(),
  sections: z.array(sectionNumber),
  uses: text,
  notes: text.optional(),
});

export const materialClassesFileSchema = z.strictObject({
  format: z.literal('shoemaker.catalog.material-classes'),
  groups: z.array(materialGroupSchema),
  classes: z.array(materialClassSchema),
});

export const legacyAliasSchema = z.strictObject({
  legacy: pattern(/^[a-z][a-z0-9]*$/, '舊代號是小寫英數'),
  zh: text,
  en: text,
  code: componentCode.nullable(),
  match: z.enum(['exact', 'close', 'none']),
  note: text.optional(),
});

export const legacyAliasesFileSchema = z.strictObject({
  format: z.literal('shoemaker.catalog.legacy-aliases'),
  aliases: z.array(legacyAliasSchema),
});

/** 每個檔案的形狀，以檔案裡的 `format` 欄位為名。`schema/<format>.schema.json` 由此產生。 */
export const fileSchemas = {
  'shoemaker.catalog': manifestSchema,
  'shoemaker.catalog.components': componentsFileSchema,
  'shoemaker.catalog.material-classes': materialClassesFileSchema,
  'shoemaker.catalog.legacy-aliases': legacyAliasesFileSchema,
} as const;

export type Role = (typeof ROLES)[number];
export type Geometry = (typeof GEOMETRIES)[number];
export type Visibility = (typeof VISIBILITIES)[number];
export type CatalogManifest = z.infer<typeof manifestSchema>;
export type CatalogModule = z.infer<typeof modulesSchema>[number];
export type ComponentAlias = z.infer<typeof componentAliasSchema>;
export type ComponentType = z.infer<typeof componentSchema>;
export type MaterialGroup = z.infer<typeof materialGroupSchema>;
export type MaterialClass = z.infer<typeof materialClassSchema>;
export type LegacyAlias = z.infer<typeof legacyAliasSchema>;
