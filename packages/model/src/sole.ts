/**
 * 鞋底套件的形狀：中繼資料（`sole.json`）與每一層的網格檔。
 *
 * 鞋底是開模成型的實體，不是片，所以設計檔不畫鞋底，只用代號與指紋引用一個套件
 * （`docs/adr/0022-sole-and-inner-parts-as-packages.md`）。這一版是草稿（第 0 版），
 * 欄位的意義與還沒放的東西見 `docs/spec/sole-package.md`。
 *
 * 形狀只管欄位與型別。清單裡的檔在不在、指紋對不對、網格有沒有破洞、三角形的編號有沒有超出範圍，
 * 由製成核心檢查（`python/shoemaker/sole/`）。
 */
import { componentCode, slug, text } from '@shoemaker/catalog';
import { z } from 'zod';
import { COORDINATE_LIMIT, SOLE_FORMAT, SOLE_MESH_FORMAT, SOLE_VERSION } from './constants';
import { parseWith, rejectNewerVersion } from './errors';
import { lastId, soleId } from './ids';
import { LAST_ORIGINS, fileHash, relativePath } from './last';
import { densitySchema, lengthSchema } from './network';
import { deepFreeze, type DeepReadonly } from './types';

/** 鞋底的一層：一個實體，一個網格檔。 */
export const soleLayerSchema = z.strictObject({
  /** 零件種類（目錄編號）。 */
  code: componentCode,
  name: text,
  /** 材料類別（目錄的代號）。配色方案可以替這一層指定別的材料。 */
  class: slug,
  /** 密度（g/cm³），估重量用。 */
  density: densitySchema.optional(),
  /** 網格檔在套件裡的路徑，要列在 `files` 裡。 */
  file: relativePath,
});

export const soleFileSchema = z.strictObject({
  format: z.literal(SOLE_FORMAT),
  version: z.literal(SOLE_VERSION),
  id: soleId,
  name: text,
  /** 來源的分類和鞋楦相同：示範的只供示範；掃描與 CAD 的多半是私有資料。 */
  origin: z.strictObject({ kind: z.enum(LAST_ORIGINS), note: text }),
  /**
   * 配哪一支鞋楦：網格的座標就是那支鞋楦的座標，不用再擺位置。
   * `tolerance` 是楦底線上任何一處到鞋底表面最遠可以多遠（公釐）。
   */
  fits: z.strictObject({ last: z.strictObject({ id: lastId, hash: fileHash }), tolerance: lengthSchema }),
  /** 鍵是層的代號；設計檔的配色方案用它指定這一層的材料與顏色。 */
  layers: z.record(slug, soleLayerSchema),
  files: z.array(z.strictObject({ path: relativePath, hash: fileHash })),
});

const coordinate = z.number().min(-COORDINATE_LIMIT).max(COORDINATE_LIMIT);
const corner = z.int().min(0);

/** 一個封閉的網格。座標的單位是公釐；三角形從外面看是逆時針，寫的是頂點的編號（從 0 數）。 */
export const soleMeshSchema = z.strictObject({
  format: z.literal(SOLE_MESH_FORMAT),
  version: z.literal(SOLE_VERSION),
  points: z.array(z.tuple([coordinate, coordinate, coordinate])).min(4),
  triangles: z.array(z.tuple([corner, corner, corner])).min(4),
});

export type SoleFile = DeepReadonly<z.output<typeof soleFileSchema>>;
export type SoleMesh = DeepReadonly<z.output<typeof soleMeshSchema>>;

/** 把讀進來的 JSON 變成鞋底套件的中繼資料；形狀不對時丟出 `FormatError`。 */
export function parseSole(input: unknown): SoleFile {
  rejectNewerVersion('鞋底套件', input, SOLE_FORMAT, SOLE_VERSION);
  return deepFreeze(parseWith('鞋底套件', soleFileSchema, input));
}

/** 把讀進來的 JSON 變成鞋底某一層的網格；形狀不對時丟出 `FormatError`。 */
export function parseSoleMesh(input: unknown): SoleMesh {
  rejectNewerVersion('鞋底的網格', input, SOLE_MESH_FORMAT, SOLE_VERSION);
  return deepFreeze(parseWith('鞋底的網格', soleMeshSchema, input));
}
