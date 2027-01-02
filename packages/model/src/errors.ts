import type { z } from 'zod';
import { zhTW } from 'zod/locales';

/** 檔案的形狀不對（缺欄位、型別不對、值不在清單裡），沒辦法讀。 */
export class FormatError extends Error {
  override readonly name = 'FormatError';
  readonly issues: readonly string[];

  constructor(what: string, issues: readonly string[]) {
    super(`${what}的格式不對：\n${issues.map((issue) => `  - ${issue}`).join('\n')}`);
    this.issues = issues;
  }
}

/** 沒有自訂說明的問題（缺欄位、多了欄位、值不在清單裡）用繁體中文的預設訊息。 */
const messages = zhTW().localeError;

/** 依形狀檢查一份資料；不合就丟出 `FormatError`，每個問題寫成「位置：說明」。 */
export function parseWith<S extends z.ZodType>(what: string, schema: S, input: unknown): z.output<S> {
  const result = schema.safeParse(input, { error: messages });
  if (result.success) return result.data;
  throw new FormatError(
    what,
    result.error.issues.map((issue) => {
      const where = issue.path.length > 0 ? issue.path.join('.') : '（檔案開頭）';
      return `${where}：${issue.message}`;
    }),
  );
}

/**
 * 檔案的版本比這個程式認得的新時，直接說明，不讓它變成一堆「不認得的欄位」。
 * 版本看不出來的交給形狀檢查處理。
 */
export function rejectNewerVersion(what: string, input: unknown, format: string, supported: number): void {
  if (typeof input !== 'object' || input === null) return;
  const { format: actualFormat, version } = input as { format?: unknown; version?: unknown };
  if (actualFormat !== format || typeof version !== 'number' || version <= supported) return;
  throw new FormatError(what, [
    `version：這個檔案是第 ${String(version)} 版的格式，這個程式只讀得懂到第 ${String(supported)} 版。請更新程式。`,
  ]);
}
