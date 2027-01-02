/**
 * 測試共用：讀 `fixtures/` 裡的範例檔與案例。
 *
 * 案例是兩種語言共用的（Python 端的對應在 `python/tests/test_shoe_check.py`）：
 * 每個案例是「拿一份範例檔，照 `edit` 改幾個地方」，改法用 JSON Pointer 指位置。
 */
import { readFileSync } from 'node:fs';
import { createCatalog, type Catalog } from '@shoemaker/catalog';
import manifest from '../../../data/catalog/catalog.json';
import categories from '../../../data/catalog/categories.json';
import components from '../../../data/catalog/components.json';
import legacyAliases from '../../../data/catalog/legacy-aliases.json';
import library from '../../../data/catalog/library.json';
import materialClasses from '../../../data/catalog/material-classes.json';
import diagnosticCases from '../../../fixtures/shoe/cases/diagnostics.json';
import readingCases from '../../../fixtures/shoe/cases/reading.json';
import shapeCases from '../../../fixtures/shoe/cases/shape.json';
import { parseShoe, type Diagnostic, type Shoe } from '../src/index';

const FIXTURES = new URL('../../../fixtures/', import.meta.url);

export function fixtureText(path: string): string {
  return readFileSync(new URL(path, FIXTURES), 'utf8');
}

export function fixtureBytes(path: string): Buffer {
  return readFileSync(new URL(path, FIXTURES));
}

export function fixtureJson(path: string): unknown {
  return JSON.parse(fixtureText(path));
}

export const VALID = ['minimal', 'toe-cap'] as const;
export type ValidName = (typeof VALID)[number];

export function validPath(name: string): string {
  return `shoe/valid/${name}.shoe.json`;
}

/** 範例設計檔，已經讀好。 */
export function example(name: ValidName = 'toe-cap'): Shoe {
  return parseShoe(fixtureJson(validPath(name)));
}

export type Edit = { readonly set: string; readonly value: unknown } | { readonly remove: string };

function child(node: unknown, key: string): unknown {
  if (Array.isArray(node)) return node[Number(key)];
  if (typeof node === 'object' && node !== null) return (node as Record<string, unknown>)[key];
  throw new Error(`走不到 ${key}：上一層不是物件或清單`);
}

/** 照案例的改法改一份 JSON，回傳新的一份。 */
export function applyEdits(document: unknown, edits: readonly Edit[]): unknown {
  let root = structuredClone(document);
  for (const edit of edits) {
    const pointer = 'set' in edit ? edit.set : edit.remove;
    if (pointer === '') {
      if (!('set' in edit)) throw new Error('不能拿掉整份文件');
      root = structuredClone(edit.value);
      continue;
    }
    const keys = pointer.split('/').slice(1);
    const last = keys.pop();
    if (last === undefined) throw new Error(`位置寫得不對：${pointer}`);
    const parent = keys.reduce(child, root);
    if (Array.isArray(parent)) {
      if ('set' in edit) parent[Number(last)] = structuredClone(edit.value);
      else parent.splice(Number(last), 1);
    } else if (typeof parent === 'object' && parent !== null) {
      const record = parent as Record<string, unknown>;
      if ('set' in edit) record[last] = structuredClone(edit.value);
      else Reflect.deleteProperty(record, last);
    } else {
      throw new Error(`走不到 ${pointer}`);
    }
  }
  return root;
}

export interface DiagnosticCase {
  readonly name: string;
  readonly base: string;
  readonly edit: readonly Edit[];
  readonly deprecated?: readonly string[];
  readonly expect: readonly Diagnostic[];
}

export interface ShapeCase {
  readonly name: string;
  readonly base: string;
  readonly edit: readonly Edit[];
  readonly at: string;
}

export const DIAGNOSTIC_CASES = diagnosticCases.cases as readonly DiagnosticCase[];
export const SHAPE_CASES = shapeCases.cases as readonly ShapeCase[];

/** 換個寫法再讀的案例：`replace` 是一串「找什麼、換成什麼」，找到的每一處都換。 */
export interface ReadingCase {
  readonly name: string;
  readonly base: string;
  readonly replace: readonly (readonly [string, string])[];
  readonly at?: string;
  readonly says?: string;
}

export const READING_SAME = readingCases.same as unknown as readonly ReadingCase[];
export const READING_REJECTED = readingCases.rejected as unknown as readonly ReadingCase[];

/** 照案例把範例檔的文字換掉；有一組找不到就是案例寫錯了。 */
export function rewritten(entry: ReadingCase): string {
  let text = fixtureText(validPath(entry.base));
  for (const [find, put] of entry.replace) {
    if (!text.includes(find)) throw new Error(`案例「${entry.name}」在範例檔裡找不到 ${find}`);
    text = text.replaceAll(find, () => put);
  }
  return text;
}
/** 案例假設的目錄版本：目錄改版時，案例不用跟著改。 */
export const CASE_CATALOG_VERSION = diagnosticCases.catalogVersion;

/** 測試用的目錄：專案內建的資料，版本固定成案例假設的那一版；可以把幾個零件種類當成已經停用。 */
export function catalogFor(deprecated: readonly string[] = []): Catalog {
  return createCatalog({
    manifest: { ...manifest, version: CASE_CATALOG_VERSION },
    components: {
      ...components,
      components: components.components.map((component) =>
        deprecated.includes(component.code) ? { ...component, deprecated: true } : component,
      ),
    },
    materialClasses,
    legacyAliases,
    categories,
    library,
  });
}

export const catalog = catalogFor();
