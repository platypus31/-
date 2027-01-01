/**
 * 專案內建的目錄（`data/catalog/`）。
 *
 * 和 `index.ts` 分開，是為了讓只需要型別或 `createCatalog` 的程式不必連資料一起打包。
 */
import manifest from '../../../data/catalog/catalog.json';
import categories from '../../../data/catalog/categories.json';
import components from '../../../data/catalog/components.json';
import legacyAliases from '../../../data/catalog/legacy-aliases.json';
import library from '../../../data/catalog/library.json';
import materialClasses from '../../../data/catalog/material-classes.json';
import { createCatalog } from './catalog';

export const builtinCatalog = createCatalog({
  manifest,
  components,
  materialClasses,
  legacyAliases,
  categories,
  library,
});
