/**
 * 產生 schema/ 裡的 JSON Schema。
 *
 * 檔案格式只在 TypeScript 定義一次（各套件的 schema.ts），Python 端讀這裡產生的檔案，
 * 兩邊才不會各寫一份、越改越不一樣。schema/ 裡的檔案要提交進專案，但不要手改。
 *
 * 用法：npm run schema          重新產生
 *       npm run schema:check    只檢查 schema/ 是不是最新的（CI 用）
 */
import { existsSync, mkdirSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { catalogJsonSchemas } from '@shoemaker/catalog/json-schema';

const root = dirname(dirname(fileURLToPath(import.meta.url)));
const outputDir = join(root, 'schema');
const suffix = '.schema.json';

/** 每一組格式與它的定義所在，之後新增格式（設計檔、鞋楦套件）時加在這裡。 */
const sources: readonly {
  readonly definedIn: string;
  readonly schemas: Record<string, Record<string, unknown>>;
}[] = [{ definedIn: 'packages/catalog/src/schema.ts', schemas: catalogJsonSchemas() }];

function render(format: string, definedIn: string, schema: Record<string, unknown>): string {
  const { $schema, ...rest } = schema;
  const document = {
    $schema,
    $comment: `由 tools/generate-schema.ts 產生，請勿手改。定義在 ${definedIn}。`,
    title: format,
    ...rest,
  };
  return `${JSON.stringify(document, null, 2)}\n`;
}

const expected = new Map<string, string>();
for (const { definedIn, schemas } of sources) {
  for (const [format, schema] of Object.entries(schemas)) {
    const fileName = `${format}${suffix}`;
    if (expected.has(fileName)) throw new Error(`格式名稱重複：${format}`);
    expected.set(fileName, render(format, definedIn, schema));
  }
}

const existing = existsSync(outputDir) ? readdirSync(outputDir).filter((name) => name.endsWith(suffix)) : [];
const stale = existing.filter((name) => !expected.has(name));
const changed = [...expected].filter(
  ([name, content]) =>
    !existsSync(join(outputDir, name)) || readFileSync(join(outputDir, name), 'utf8') !== content,
);

if (process.argv.includes('--check')) {
  if (changed.length === 0 && stale.length === 0) {
    console.log(`schema/ 是最新的（${String(expected.size)} 個檔案）`);
  } else {
    for (const [name] of changed) console.error(`schema/${name} 和定義不一致`);
    for (const name of stale) console.error(`schema/${name} 已經沒有對應的定義`);
    console.error('請執行 npm run schema 重新產生，並把結果一起提交。');
    process.exitCode = 1;
  }
} else {
  mkdirSync(outputDir, { recursive: true });
  for (const [name, content] of changed) writeFileSync(join(outputDir, name), content);
  for (const name of stale) rmSync(join(outputDir, name));
  console.log(
    `schema/：${String(expected.size)} 個檔案，更新 ${String(changed.length)} 個，移除 ${String(stale.length)} 個`,
  );
}
