// 讀檔的部分集中在這裡：鞋楦套件、目錄、原來的設計檔、空白的設計檔。
// 匯入流程本身（pipeline.ts 與它用到的每一段）不碰檔案系統，要用的東西都由這裡讀好交進去。
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { builtinCatalog } from '@shoemaker/catalog/builtin';
import { parseShoe, type Shoe } from '@shoemaker/model';
import type { ChartsFile, SurfaceFile } from '../s2_last_charts/charts';
import type { Drawing } from './drawing';
import { blankShoe } from './emit';
import { catalogResolver } from './interpret';
import { LastViews } from './last';
import { readOutline } from './outline';
import type { ImportContext } from './pipeline';
import { DEFAULT_SETTINGS, type ImportSettings } from './settings';
import { readSvg } from './svg';

export const HERE = dirname(fileURLToPath(import.meta.url));
export const ROOT = join(HERE, '..', '..');
export const OUT = join(HERE, 'out');
export const DRAWINGS = join(OUT, 'drawings');

export function readJson(path: string): unknown {
  return JSON.parse(readFileSync(path, 'utf8')) as unknown;
}

/** 測試圖的來源：驗證十的慢跑鞋設計檔。讀檔一律經由 parseShoe（舊版本由它升級）。 */
export function readTruthShoe(): Shoe {
  return parseShoe(readJson(join(ROOT, 'spikes', 's10_realism', 'runner.shoe.json')));
}

let cached: LastViews | null = null;
export function readLast(): LastViews {
  cached ??= new LastViews(
    readJson(join(ROOT, 'data', 'lasts', 'demo-c', 'surface.json')) as SurfaceFile,
    readJson(join(ROOT, 'data', 'lasts', 'demo-c', 'charts.json')) as ChartsFile,
  );
  return cached;
}

export function context(settings: ImportSettings = DEFAULT_SETTINGS): ImportContext {
  const truth = readTruthShoe();
  const colorway = 'cw_a';
  return {
    last: readLast(),
    settings,
    resolve: catalogResolver(builtinCatalog.components, settings),
    catalog: builtinCatalog,
    base: blankShoe(
      readJson(join(ROOT, 'fixtures', 'shoe', 'valid', 'minimal.shoe.json')),
      truth.last,
      colorway,
      '匯入的設計圖',
    ),
    colorway,
    seed: 11,
  };
}

/** 照副檔名選讀檔的程式。要加新的來源格式，就是在這裡多一行。 */
export function readDrawing(path: string): Drawing {
  const text = readFileSync(path, 'utf8');
  if (path.endsWith('.svg')) return readSvg(text);
  if (path.endsWith('.outline.json')) return readOutline(JSON.parse(text) as unknown);
  throw new Error(`不認得這種檔案：${path}`);
}
