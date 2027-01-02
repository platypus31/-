import { FLATTEN_CHORD, LENGTH_TOLERANCE, MAX_SUBDIVISION_DEPTH, POINT_COINCIDENCE } from '@shoemaker/geom';
import { z } from 'zod';
import {
  CHARTS,
  COORDINATE_DECIMALS,
  COORDINATE_LIMIT,
  DATUM_LINES,
  DENSITY_DECIMALS,
  DENSITY_LIMIT,
  JOINS,
  JOIN_NAMES,
  JUNCTIONS,
  LAST_FORMAT,
  LAST_VERSION,
  LAYER_LIMIT,
  LENGTH_LIMIT,
  LINE_CHARTS,
  MEASURE_DECIMALS,
  OPERATION_FORMAT,
  RATIO_COINCIDENCE,
  RATIO_DECIMALS,
  SHOE_FORMAT,
  SHOE_VERSION,
  SOLE_FORMAT,
  SOLE_MESH_FORMAT,
  SOLE_VERSION,
} from './constants';
import { DETAIL_KINDS } from './details';
import { DIAGNOSTICS } from './diagnostics';
import { lastFileSchema } from './last';
import { BATCH_LIMIT, operationSchema } from './operations';
import { shoeFileSchema } from './shoe';
import { soleFileSchema, soleMeshSchema } from './sole';

/**
 * 設計檔、鞋楦套件、鞋底套件與操作的 JSON Schema，以格式名稱為鍵。
 * `tools/generate-schema.ts` 用它產生 `schema/` 裡的檔案，給 Python 端檢查形狀。
 */
export function modelJsonSchemas(): Record<string, Record<string, unknown>> {
  const schemas = {
    [SHOE_FORMAT]: shoeFileSchema,
    [LAST_FORMAT]: lastFileSchema,
    [SOLE_FORMAT]: soleFileSchema,
    [SOLE_MESH_FORMAT]: soleMeshSchema,
    [OPERATION_FORMAT]: operationSchema,
  };
  return Object.fromEntries(
    Object.entries(schemas).map(([format, schema]) => [
      format,
      z.toJSONSchema(schema, { target: 'draft-2020-12' }) as Record<string, unknown>,
    ]),
  );
}

/**
 * 兩種語言共用的固定值與診斷清單，以檔名為鍵。
 * 它們只定義在 TypeScript；Python 端讀產生出來的檔，不另外寫一份。
 */
export function modelSharedDocuments(): Record<string, Record<string, unknown>> {
  return {
    'shoemaker.constants': {
      about: '設計檔與鞋楦套件共用的固定值。長度的單位是公釐。',
      versions: { shoe: SHOE_VERSION, last: LAST_VERSION, sole: SOLE_VERSION },
      charts: [...CHARTS],
      datumLines: DATUM_LINES.map((id) => ({ id, charts: [...LINE_CHARTS[id]] })),
      junctions: JUNCTIONS,
      tolerance: {
        pointCoincidence: POINT_COINCIDENCE,
        ratioCoincidence: RATIO_COINCIDENCE,
        flattenChord: FLATTEN_CHORD,
        length: LENGTH_TOLERANCE,
        maxSubdivisionDepth: MAX_SUBDIVISION_DEPTH,
      },
      decimals: {
        coordinate: COORDINATE_DECIMALS,
        ratio: RATIO_DECIMALS,
        measure: MEASURE_DECIMALS,
        density: DENSITY_DECIMALS,
      },
      limits: {
        coordinate: COORDINATE_LIMIT,
        layer: LAYER_LIMIT,
        length: LENGTH_LIMIT,
        density: DENSITY_LIMIT,
        batch: BATCH_LIMIT,
      },
      joins: JOINS.map((id) => ({ id, zh: JOIN_NAMES[id] })),
      detailKinds: Object.entries(DETAIL_KINDS).map(([id, zh]) => ({ id, zh })),
    },
    'shoemaker.diagnostics': {
      about: '設計檔的診斷：代號、嚴重程度與說明。順序就是同一個對象上有好幾個問題時的先後。',
      diagnostics: Object.entries(DIAGNOSTICS).map(([code, entry]) => ({ code, ...entry })),
    },
  };
}
