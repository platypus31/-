import { z } from 'zod';
import { LIBRARY_FORMAT, libraryPackSchema } from './schema';

/**
 * 素材包的 JSON Schema，以格式名稱為鍵。
 * `tools/generate-schema.ts` 用它產生 `schema/` 裡的檔案，給 Python 端檢查形狀。
 */
export function libraryJsonSchemas(): Record<string, Record<string, unknown>> {
  return {
    [LIBRARY_FORMAT]: z.toJSONSchema(libraryPackSchema, { target: 'draft-2020-12' }),
  };
}
