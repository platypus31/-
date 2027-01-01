import type { z } from 'zod';
import { zhTW } from 'zod/locales';
import {
  componentsFileSchema,
  legacyAliasesFileSchema,
  manifestSchema,
  materialClassesFileSchema,
  type CatalogManifest,
  type CatalogModule,
  type ComponentType,
  type LegacyAlias,
  type MaterialClass,
  type MaterialGroup,
} from './schema';

/** 目錄的四個檔案，內容是剛讀進來、還沒檢查過的 JSON。 */
export interface CatalogFiles {
  readonly manifest: unknown;
  readonly components: unknown;
  readonly materialClasses: unknown;
  readonly legacyAliases: unknown;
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
  /** 依編號找零件種類，例如 `UP-005`。找不到回傳 `undefined`。 */
  component(code: string): ComponentType | undefined;
  /** 依代號找材料類別，例如 `tpu-film`。找不到回傳 `undefined`。 */
  materialClass(id: string): MaterialClass | undefined;
  /** 零件種類所屬的模組（由編號前綴決定）。 */
  moduleOf(component: ComponentType): CatalogModule;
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
 * 把四個檔案的內容組成目錄。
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
  if (!manifest || !components || !materials || !legacy) throw new CatalogFormatError(issues);

  const byCode = new Map(components.components.map((component) => [component.code, component]));
  const byClassId = new Map(materials.classes.map((materialClass) => [materialClass.id, materialClass]));
  const byPrefix = new Map(components.modules.map((module) => [module.prefix as string, module]));

  return deepFreeze({
    version: manifest.version,
    status: manifest.status,
    vocab: manifest.vocab,
    modules: components.modules,
    components: components.components,
    materialGroups: materials.groups,
    materialClasses: materials.classes,
    legacyAliases: legacy.aliases,
    component: (code: string) => byCode.get(code),
    materialClass: (id: string) => byClassId.get(id),
    moduleOf(component: ComponentType) {
      const module = byPrefix.get(component.code.slice(0, 2));
      if (!module) throw new Error(`目錄裡沒有 ${component.code} 所屬的模組`);
      return module;
    },
  });
}
