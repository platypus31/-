/**
 * 設計檔寫成文字。
 *
 * 同樣的內容永遠寫出同樣的位元組（`canonical.ts` 決定順序與精度，這裡決定排版），
 * 所以檔案的內容指紋有意義，版本控制裡的差異也只會是真的改過的地方。
 * 排版的規則：最裡面一層的物件與數字清單寫在同一行，所以一個點、一條線各佔一行。
 */
import { canonicalShoe } from './canonical';
import { parseShoe, type Shoe } from './shoe';

function isList(value: unknown): value is readonly unknown[] {
  return Array.isArray(value);
}

function isPrimitive(value: unknown): boolean {
  return value === null || typeof value !== 'object';
}

function isFlatList(value: unknown): boolean {
  return isList(value) && value.every(isPrimitive);
}

function entriesOf(value: unknown): [string, unknown][] {
  return typeof value === 'object' && value !== null ? Object.entries(value) : [];
}

/** 寫在同一行的值：單一的值、只有單一值的清單，以及欄位都是這兩種的物件。 */
function isInline(value: unknown): boolean {
  if (isPrimitive(value) || isFlatList(value)) return true;
  return !isList(value) && entriesOf(value).every(([, child]) => isPrimitive(child) || isFlatList(child));
}

function inline(value: unknown): string {
  if (isPrimitive(value)) return JSON.stringify(value);
  if (isList(value)) return `[${value.map(inline).join(', ')}]`;
  const entries = entriesOf(value);
  if (entries.length === 0) return '{}';
  return `{ ${entries.map(([key, child]) => `${JSON.stringify(key)}: ${inline(child)}`).join(', ')} }`;
}

function write(value: unknown, indent: string): string {
  if (isInline(value)) return inline(value);
  const inner = `${indent}  `;
  if (isList(value)) {
    return `[\n${value.map((child) => `${inner}${write(child, inner)}`).join(',\n')}\n${indent}]`;
  }
  const lines = entriesOf(value).map(
    ([key, child]) => `${inner}${JSON.stringify(key)}: ${write(child, inner)}`,
  );
  return `{\n${lines.join(',\n')}\n${indent}}`;
}

/** 設計檔的標準文字：UTF-8、兩格縮排、結尾一個換行。 */
export function serializeShoe(shoe: Shoe): string {
  return `${write(canonicalShoe(shoe), '')}\n`;
}

/** 讀設計檔的文字。不是合法的 JSON 時丟出 `SyntaxError`；形狀不對時丟出 `FormatError`。 */
export function parseShoeText(source: string): Shoe {
  return parseShoe(JSON.parse(source) as unknown);
}
