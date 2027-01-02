/**
 * 鞋楦套件的中繼資料（`last.json`）的形狀。
 *
 * 這一版是草稿，只定了「這是哪一支鞋楦」這一層。網格、楦面地圖、通用座標、基準線、
 * 量測值怎麼存，要等技術驗證二做完才定；到時候會列在 `files` 裡，各有自己的內容指紋。
 * 說明見 `docs/spec/last-package.md`。
 */
import { pattern, text } from '@shoemaker/catalog';
import { z } from 'zod';
import { LAST_FORMAT, LAST_VERSION } from './constants';
import { parseWith, rejectNewerVersion } from './errors';
import { lastId } from './ids';
import { deepFreeze, type DeepReadonly } from './types';

/** 鞋楦的來源。示範鞋楦是專案自己建模的，只供示範；掃描與 CAD 的是真實鞋楦，屬於私有資料。 */
export const LAST_ORIGINS = ['demo', 'scan', 'cad'] as const;
export const FEET = ['left', 'right'] as const;
export const SIZE_SYSTEMS = ['EU', 'UK', 'US', 'JP', 'MONDO'] as const;

export const fileHash = pattern(/^sha256:[0-9a-f]{64}$/, '內容指紋要寫成 sha256: 加上 64 個十六進位字元');
export const relativePath = pattern(
  /^[0-9a-z][0-9a-z._-]*(\/[0-9a-z][0-9a-z._-]*)*$/,
  '路徑要是套件資料夾裡的相對路徑，只用小寫英數、句點、底線與連字號',
);

export const lastFileSchema = z.strictObject({
  format: z.literal(LAST_FORMAT),
  version: z.literal(LAST_VERSION),
  id: lastId,
  name: text,
  origin: z.strictObject({ kind: z.enum(LAST_ORIGINS), note: text }),
  foot: z.enum(FEET),
  size: z.strictObject({ system: z.enum(SIZE_SYSTEMS), value: text }),
  /** 套件裡的資料檔。這個檔本身的內容指紋就是整個套件的指紋，因為它記了每個資料檔的指紋。 */
  files: z.array(z.strictObject({ path: relativePath, hash: fileHash })),
});

export type LastFile = DeepReadonly<z.output<typeof lastFileSchema>>;

/** 把讀進來的 JSON 變成鞋楦套件的中繼資料；形狀不對時丟出 `FormatError`。 */
export function parseLast(input: unknown): LastFile {
  rejectNewerVersion('鞋楦套件', input, LAST_FORMAT, LAST_VERSION);
  return deepFreeze(parseWith('鞋楦套件', lastFileSchema, input));
}
