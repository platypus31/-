import { z } from 'zod';
import { fileSchemas } from './schema';

/**
 * 目錄五個檔案的 JSON Schema，以檔案的 `format` 欄位為鍵。
 * `tools/generate-schema.ts` 用它產生 `schema/` 裡的檔案，給 Python 端檢查形狀。
 */
export function catalogJsonSchemas(): Record<string, Record<string, unknown>> {
  return Object.fromEntries(
    Object.entries(fileSchemas).map(([format, schema]) => [
      format,
      z.toJSONSchema(schema, { target: 'draft-2020-12' }) as Record<string, unknown>,
    ]),
  );
}
