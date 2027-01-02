/**
 * 目錄六個檔案的形狀。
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

/** 部位：這個東西在鞋子的哪一段。`whole` 是整隻，`any` 是位置由設計決定或沒有意義。 */
export const ZONES = ['toe', 'forefoot', 'midfoot', 'heel', 'instep', 'collar', 'whole', 'any'] as const;
/** 庫別：可以重複使用的東西放在哪一個庫。之後每個庫的內容各有自己的格式。 */
export const SHELVES = [
  'last',
  'template',
  'upper',
  'hard-part',
  'midsole',
  'plate',
  'outsole',
  'insole',
  'accessory',
  'material',
  'colorway',
  'technique',
] as const;
/** 結構系統：從工程的角度看，這個東西屬於鞋子的哪一個系統。 */
export const SYSTEMS = [
  'upper',
  'toe',
  'heel',
  'midfoot-support',
  'insole',
  'midsole',
  'outsole',
  'accessory',
  'joining',
] as const;

/** 鞋款的類型：使用者選鞋款時的第一層。 */
export const CATEGORY_KINDS = ['application', 'fashion'] as const;
/** 鞋款差異矩陣的七個面向，順序固定。 */
export const DIMENSIONS = [
  'cushioning',
  'lateral-stability',
  'torsion-support',
  'traction',
  'abrasion',
  'weather',
  'protection',
] as const;
/** 某個面向對某種鞋款有多重要。 */
export const LEVELS = ['primary', 'optional', 'minor', 'by-subtype'] as const;
/** 來源文件的用語和目錄條目相符的程度。`descriptive` 是描述或設計特徵，本來就不對應單一零件。 */
export const TERM_MATCHES = ['exact', 'close', 'none', 'descriptive'] as const;
/** 測試項目適用的範圍：所有鞋款、列出的分組與鞋款，或依原文寫的條件判斷。 */
export const TEST_SCOPES = ['all', 'listed', 'conditional'] as const;

/**
 * 有格式要求的字串。說明文字同時寫進 JSON Schema（`errorMessage`），
 * Python 端檢查出同一個問題時，顯示的是同一句話。
 *
 * 樣式只用明確的字元集合，不用 \d、\s 這類簡寫：
 * 同一個樣式要在 JavaScript 與 Python 兩邊判斷出一樣的結果。
 */
export function pattern(expression: RegExp, message: string) {
  return z.string().regex(expression, message).meta({ errorMessage: message });
}

/** 不能是空白的文字。 */
export const text = pattern(/[^ \t\r\n\u3000]/, '不能是空白');
/** 零件種類的編號，例如 `UP-005`。 */
export const componentCode = pattern(/^(UP|UR|TC|LN|IN|MD|OS|AS|AC)-[0-9]{3}$/, '編號要寫成 UP-001 的形式');
/** 小寫英數與連字號的代號：材料類別、鞋款、分組都用這個樣式。 */
export const slug = pattern(/^[a-z][a-z0-9]*(-[a-z0-9]+)*$/, '代號要用小寫英數與連字號');
const materialClassId = slug;
const sectionNumber = pattern(/^[0-9]+\.[0-9]+$/, '章節要寫成 11.1 的形式');
const chapterNumber = pattern(/^[0-9]+$/, '章要寫成數字');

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
  zone: z.enum(ZONES),
  shelf: z.enum(SHELVES),
  system: z.enum(SYSTEMS),
  parent: componentCode.optional(),
  host: z.array(componentCode).min(1).optional(),
  commonMaterials: z.array(materialClassId),
  commonMaterialsText: text,
  aliases: z.array(componentAliasSchema).min(1).optional(),
  safety: z.literal(true).optional(),
  review: text.optional(),
  /** 部位、庫別、結構系統三個欄位還沒確認的問題。 */
  libraryReview: text.optional(),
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

export const legacyCategorySchema = z.strictObject({
  legacy: pattern(/^[a-z][a-z0-9]*$/, '舊代號是小寫英數'),
  zh: text,
  category: slug.nullable(),
  match: z.enum(['exact', 'close', 'none']),
  note: text.optional(),
});

export const legacyAliasesFileSchema = z.strictObject({
  format: z.literal('shoemaker.catalog.legacy-aliases'),
  aliases: z.array(legacyAliasSchema),
  categories: z.array(legacyCategorySchema),
});

// ── 鞋款分類（categories.json）

const level = z.enum(LEVELS);

export const categoryGroupSchema = z.strictObject({
  id: slug,
  zh: text,
  chapter: chapterNumber,
});

/** 來源文件「零件」那一行裡的一個用語，對到零件目錄的哪幾筆。 */
export const componentTermSchema = z.strictObject({
  term: text,
  codes: z.array(componentCode),
  match: z.enum(TERM_MATCHES),
  note: text.optional(),
});

/** 來源文件「材料」那一行裡的一個用語，對到哪幾個材料類別。 */
export const materialTermSchema = z.strictObject({
  term: text,
  classes: z.array(materialClassId),
  note: text.optional(),
});

export const categorySchema = z.strictObject({
  id: slug,
  section: sectionNumber,
  group: slug,
  kind: z.enum(CATEGORY_KINDS),
  zh: text,
  en: text,
  needs: text.optional(),
  structure: text.optional(),
  componentsText: text.optional(),
  components: z.array(componentTermSchema),
  materialsText: text,
  materials: z.array(materialTermSchema),
  cautions: text,
  variants: z.strictObject({ label: text, text }).optional(),
  safety: z.literal(true).optional(),
  review: text.optional(),
});

/** 差異矩陣的一列。七個面向都要填，所以寫成固定的欄位。 */
export const categoryProfileSchema = z.strictObject({
  label: text,
  categories: z.array(slug).min(1),
  levels: z.strictObject({
    cushioning: level,
    'lateral-stability': level,
    'torsion-support': level,
    traction: level,
    abrasion: level,
    weather: level,
    protection: level,
  }),
});

export const materialNoteSchema = z.strictObject({
  term: text,
  classes: z.array(materialClassId),
  uses: text,
  advantages: text,
  cautions: text,
});

export const categoryTestSchema = z.strictObject({
  id: slug,
  zh: text,
  appliesToText: text,
  purpose: text,
  scope: z.enum(TEST_SCOPES),
  groups: z.array(slug),
  categories: z.array(slug),
  review: text.optional(),
});

export const checklistGroupSchema = z.strictObject({
  id: slug,
  zh: text,
  items: z.array(z.strictObject({ id: slug, zh: text })).min(1),
});

export const productGroupSchema = z.strictObject({
  id: slug,
  en: text,
  membersText: text,
  members: z.array(z.strictObject({ term: text, categories: z.array(slug) })).min(1),
});

export const categoriesFileSchema = z.strictObject({
  format: z.literal('shoemaker.catalog.categories'),
  source: text,
  kinds: vocabulary(CATEGORY_KINDS),
  dimensions: z.array(z.strictObject({ id: z.enum(DIMENSIONS), zh: text })),
  levels: z.array(z.strictObject({ id: z.enum(LEVELS), symbol: text, zh: text })),
  groups: z.array(categoryGroupSchema),
  categories: z.array(categorySchema),
  profiles: z.array(categoryProfileSchema),
  materialNotes: z.array(materialNoteSchema),
  tests: z.array(categoryTestSchema),
  checklist: z.array(checklistGroupSchema),
  productGroups: z.array(productGroupSchema),
});

// ── 部位、庫別與結構系統（library.json）

/** 一張分類表：每個值的名稱與範圍。值的清單寫在形狀裡，資料只補上名稱與說明。 */
function classification<const T extends readonly [string, ...string[]]>(ids: T) {
  return z.array(z.strictObject({ id: z.enum(ids), zh: text, en: text, scope: text }));
}

export const libraryFileSchema = z.strictObject({
  format: z.literal('shoemaker.catalog.library'),
  zones: classification(ZONES),
  shelves: classification(SHELVES),
  systems: classification(SYSTEMS),
});

/** 每個檔案的形狀，以檔案裡的 `format` 欄位為名。`schema/<format>.schema.json` 由此產生。 */
export const fileSchemas = {
  'shoemaker.catalog': manifestSchema,
  'shoemaker.catalog.components': componentsFileSchema,
  'shoemaker.catalog.material-classes': materialClassesFileSchema,
  'shoemaker.catalog.legacy-aliases': legacyAliasesFileSchema,
  'shoemaker.catalog.categories': categoriesFileSchema,
  'shoemaker.catalog.library': libraryFileSchema,
} as const;

export type Role = (typeof ROLES)[number];
export type Geometry = (typeof GEOMETRIES)[number];
export type Visibility = (typeof VISIBILITIES)[number];
export type Zone = (typeof ZONES)[number];
export type Shelf = (typeof SHELVES)[number];
export type System = (typeof SYSTEMS)[number];
export type LibraryFile = z.infer<typeof libraryFileSchema>;
export type ZoneEntry = LibraryFile['zones'][number];
export type ShelfEntry = LibraryFile['shelves'][number];
export type SystemEntry = LibraryFile['systems'][number];
export type CatalogManifest = z.infer<typeof manifestSchema>;
export type CatalogModule = z.infer<typeof modulesSchema>[number];
export type ComponentAlias = z.infer<typeof componentAliasSchema>;
export type ComponentType = z.infer<typeof componentSchema>;
export type MaterialGroup = z.infer<typeof materialGroupSchema>;
export type MaterialClass = z.infer<typeof materialClassSchema>;
export type LegacyAlias = z.infer<typeof legacyAliasSchema>;
export type LegacyCategory = z.infer<typeof legacyCategorySchema>;
export type CategoryKind = (typeof CATEGORY_KINDS)[number];
export type Dimension = (typeof DIMENSIONS)[number];
export type Level = (typeof LEVELS)[number];
export type CategoriesFile = z.infer<typeof categoriesFileSchema>;
export type CategoryGroup = z.infer<typeof categoryGroupSchema>;
export type ShoeCategory = z.infer<typeof categorySchema>;
export type CategoryProfile = z.infer<typeof categoryProfileSchema>;
export type MaterialNote = z.infer<typeof materialNoteSchema>;
export type CategoryTest = z.infer<typeof categoryTestSchema>;
export type ChecklistGroup = z.infer<typeof checklistGroupSchema>;
export type ProductGroup = z.infer<typeof productGroupSchema>;
