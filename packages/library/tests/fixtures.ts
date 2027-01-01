/**
 * 測試共用：讀 `fixtures/library/` 裡的範例素材包與案例。
 *
 * 案例是兩種語言共用的（Python 端的對應在 `python/tests/test_library_check.py`）：
 * 每個案例是「拿一份範例檔，照 `edit` 改幾個地方」，改法用 JSON Pointer 指位置，
 * 寫法和 `fixtures/shoe/cases/` 的一樣。
 */
import { readFileSync } from 'node:fs';
import shapeCases from '../../../fixtures/library/invalid/shape.json';

const ROOT = new URL('../../../', import.meta.url);

/** 讀專案裡的一個 JSON 檔；路徑從專案根目錄算起。 */
export function repoJson(path: string): unknown {
  return JSON.parse(readFileSync(new URL(path, ROOT), 'utf8'));
}

export const VALID = ['minimal', 'full', 'full-public'] as const;
export type ValidName = (typeof VALID)[number];

/** 範例素材包，還沒有讀成素材包（是原始的 JSON）。 */
export function validJson(name: string): unknown {
  return repoJson(`fixtures/library/valid/${name}.library.json`);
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

export interface ShapeCase {
  readonly name: string;
  readonly base: string;
  readonly edit: readonly Edit[];
  readonly at: string;
}

export const SHAPE_CASES = shapeCases.cases as readonly ShapeCase[];
