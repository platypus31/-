import type { z } from 'zod';
import { zhTW } from 'zod/locales';
import {
  categoriesFileSchema,
  componentsFileSchema,
  legacyAliasesFileSchema,
  libraryFileSchema,
  manifestSchema,
  materialClassesFileSchema,
  type CategoriesFile,
  type CatalogManifest,
  type CatalogModule,
  type CategoryGroup,
  type CategoryProfile,
  type CategoryTest,
  type ChecklistGroup,
  type ComponentType,
  type LegacyAlias,
  type LegacyCategory,
  type MaterialClass,
  type MaterialGroup,
  type MaterialNote,
  type ProductGroup,
  type Shelf,
  type ShelfEntry,
  type ShoeCategory,
  type System,
  type SystemEntry,
  type Zone,
  type ZoneEntry,
} from './schema';

/** 目錄的六個檔案，內容是剛讀進來、還沒檢查過的 JSON。 */
export interface CatalogFiles {
  readonly manifest: unknown;
  readonly components: unknown;
  readonly materialClasses: unknown;
  readonly legacyAliases: unknown;
  readonly categories: unknown;
  readonly library: unknown;
}

/** 讀好、形狀檢查過的目錄。內容不可修改。 */
export interface Catalog {
  readonly version: string;
  readonly status: CatalogManifest['status'];
  readonly vocab: CatalogManifest['vocab'];
  readonly modules: readonly CatalogModule[];
  readonly components: readonly ComponentType[];
  readonly materialGroups: readonly MaterialGroup[];
  readonly materialClasses: readonly MaterialClass[];
  readonly legacyAliases: readonly LegacyAlias[];
  readonly legacyCategories: readonly LegacyCategory[];
  /** 鞋款的類型（應用、時尚）與它們的說明。 */
  readonly categoryKinds: CategoriesFile['kinds'];
  /** 鞋款的九個分組。 */
  readonly categoryGroups: readonly CategoryGroup[];
  /** 36 種鞋款，依來源文件的章節順序。 */
  readonly categories: readonly ShoeCategory[];
  /** 差異矩陣的七個面向與四種程度。 */
  readonly dimensions: CategoriesFile['dimensions'];
  readonly levels: CategoriesFile['levels'];
  readonly categoryProfiles: readonly CategoryProfile[];
  readonly materialNotes: readonly MaterialNote[];
  readonly tests: readonly CategoryTest[];
  readonly checklist: readonly ChecklistGroup[];
  readonly productGroups: readonly ProductGroup[];
  /** 部位：鞋子分成哪幾段。 */
  readonly zones: readonly ZoneEntry[];
  /** 庫別：可以重複使用的東西分成哪幾個庫。 */
  readonly shelves: readonly ShelfEntry[];
  /** 結構系統：從工程的角度把零件分成哪幾個系統。 */
  readonly systems: readonly SystemEntry[];
  /** 依編號找零件種類，例如 `UP-005`。找不到回傳 `undefined`。 */
  component(code: string): ComponentType | undefined;
  /** 依代號找材料類別，例如 `tpu-film`。找不到回傳 `undefined`。 */
  materialClass(id: string): MaterialClass | undefined;
  /** 零件種類所屬的模組（由編號前綴決定）。 */
  moduleOf(component: ComponentType): CatalogModule;
  /** 依代號找鞋款，例如 `road-running`。找不到回傳 `undefined`。 */
  category(id: string): ShoeCategory | undefined;
  /** 這種鞋款在差異矩陣裡的那一列。矩陣沒有列到的鞋款回傳 `undefined`。 */
  profileOf(categoryId: string): CategoryProfile | undefined;
  /**
   * 這種鞋款要考慮的測試項目：適用所有鞋款的、點名這種鞋款或它的分組的，
   * 以及依條件判斷的（`scope` 是 `conditional`，條件寫在 `appliesToText`）。
   * 找不到這種鞋款時回傳空清單。
   */
  testsFor(categoryId: string): readonly CategoryTest[];
  /** 放在這個庫的零件種類，照目錄的順序。含已停用的條目；要列給人挑的時候請自己濾掉。 */
  componentsOn(shelf: Shelf): readonly ComponentType[];
  /** 屬於這個結構系統的零件種類，照目錄的順序。含已停用的條目。 */
  componentsIn(system: System): readonly ComponentType[];
  /** 記在這個部位的零件種類，照目錄的順序。含已停用的條目。部位不限的零件只在 `any` 底下。 */
  componentsAt(zone: Zone): readonly ComponentType[];
}

/** 目錄檔案的形狀不對。`issues` 逐條列出哪個檔案的哪個位置有什麼問題。 */
export class CatalogFormatError extends Error {
  override readonly name = 'CatalogFormatError';
  readonly issues: readonly string[];

  constructor(issues: readonly string[]) {
    super(`目錄檔案的格式不對：\n${issues.map((issue) => `  - ${issue}`).join('\n')}`);
    this.issues = issues;
  }
}

/** 沒有自訂說明的問題（缺欄位、多了欄位、值不在清單裡）用繁體中文的預設訊息。 */
const messages = zhTW().localeError;

function parseFile<S extends z.ZodType>(
  name: string,
  schema: S,
  input: unknown,
  issues: string[],
): z.output<S> | undefined {
  const result = schema.safeParse(input, { error: messages });
  if (result.success) return result.data;
  for (const issue of result.error.issues) {
    const where = issue.path.length > 0 ? issue.path.join('.') : '（檔案開頭）';
    issues.push(`${name} ${where}：${issue.message}`);
  }
  return undefined;
}

function deepFreeze<T>(value: T): T {
  if (typeof value === 'object' && value !== null && !Object.isFrozen(value)) {
    Object.freeze(value);
    for (const child of Object.values(value)) deepFreeze(child);
  }
  return value;
}

/**
 * 把六個檔案的內容組成目錄。
 *
 * 只檢查形狀；形狀不對時丟出 `CatalogFormatError`。欄位之間的規則
 * （編號連號、引用對得上等）由 `shoemaker catalog check` 在專案的檢查裡把關，這裡不重做。
 */
export function createCatalog(files: CatalogFiles): Catalog {
  const issues: string[] = [];
  const manifest = parseFile('catalog.json', manifestSchema, files.manifest, issues);
  const components = parseFile('components.json', componentsFileSchema, files.components, issues);
  const materials = parseFile(
    'material-classes.json',
    materialClassesFileSchema,
    files.materialClasses,
    issues,
  );
  const legacy = parseFile('legacy-aliases.json', legacyAliasesFileSchema, files.legacyAliases, issues);
  const shoes = parseFile('categories.json', categoriesFileSchema, files.categories, issues);
  const library = parseFile('library.json', libraryFileSchema, files.library, issues);
  if (!manifest || !components || !materials || !legacy || !shoes || !library) {
    throw new CatalogFormatError(issues);
  }

  const byCode = new Map(components.components.map((component) => [component.code, component]));
  const byClassId = new Map(materials.classes.map((materialClass) => [materialClass.id, materialClass]));
  const byPrefix = new Map(components.modules.map((module) => [module.prefix as string, module]));
  const byCategoryId = new Map(shoes.categories.map((category) => [category.id, category]));
  const profileByCategory = new Map(
    shoes.profiles.flatMap((profile) => profile.categories.map((id) => [id, profile] as const)),
  );

  return deepFreeze({
    version: manifest.version,
    status: manifest.status,
    vocab: manifest.vocab,
    modules: components.modules,
    components: components.components,
    materialGroups: materials.groups,
    materialClasses: materials.classes,
    legacyAliases: legacy.aliases,
    legacyCategories: legacy.categories,
    categoryKinds: shoes.kinds,
    categoryGroups: shoes.groups,
    categories: shoes.categories,
    dimensions: shoes.dimensions,
    levels: shoes.levels,
    categoryProfiles: shoes.profiles,
    materialNotes: shoes.materialNotes,
    tests: shoes.tests,
    checklist: shoes.checklist,
    productGroups: shoes.productGroups,
    zones: library.zones,
    shelves: library.shelves,
    systems: library.systems,
    component: (code: string) => byCode.get(code),
    materialClass: (id: string) => byClassId.get(id),
    moduleOf(component: ComponentType) {
      const module = byPrefix.get(component.code.slice(0, 2));
      if (!module) throw new Error(`目錄裡沒有 ${component.code} 所屬的模組`);
      return module;
    },
    category: (id: string) => byCategoryId.get(id),
    profileOf: (categoryId: string) => profileByCategory.get(categoryId),
    testsFor(categoryId: string) {
      const category = byCategoryId.get(categoryId);
      if (!category) return [];
      return shoes.tests.filter(
        (test) =>
          test.scope !== 'listed' ||
          test.categories.includes(category.id) ||
          test.groups.includes(category.group),
      );
    },
    componentsOn: (shelf: Shelf) => components.components.filter((component) => component.shelf === shelf),
    componentsIn: (system: System) =>
      components.components.filter((component) => component.system === system),
    componentsAt: (zone: Zone) => components.components.filter((component) => component.zone === zone),
  });
}
