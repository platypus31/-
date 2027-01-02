/**
 * 程式碼檢查規則：引用只能順著依賴方向走。
 *
 * - `packages/<名稱>/src/`：只能引用自己套件裡的檔案、tools/layers.js 允許的內部套件與外部函式庫。
 *   不能引用 Node 內建模組（核心要能在瀏覽器執行）。
 * - `packages/<名稱>/tests/`：另外可以用 Node 內建模組、測試工具，以及 data/、fixtures/ 的檔案。
 * - `apps/<名稱>/`：可以引用任何內部套件，但不能用相對路徑伸進別的資料夾；程式（src/）只能引用表上列的
 *   外部函式庫，在瀏覽器執行的也不能引用 Node 內建模組。
 * - 任何地方都不能引用 legacy/。
 */
import { builtinModules } from 'node:module';
import path from 'node:path';
import { APPS, LAYERS, SCOPE } from './layers.js';

const ROOT = path.dirname(import.meta.dirname);
const BUILTINS = new Set(builtinModules);

/** @param {string} file */
function locate(file) {
  const parts = path.relative(ROOT, file).split(path.sep);
  const [top, name, area] = parts;
  if (name === undefined || parts.length < 3) return null;
  if (top === 'packages')
    return {
      kind: /** @type {const} */ ('package'),
      name,
      area: area ?? '',
      dir: path.join(ROOT, top, name),
    };
  if (top === 'apps')
    return { kind: /** @type {const} */ ('app'), name, area: area ?? '', dir: path.join(ROOT, top, name) };
  return null;
}

/** @param {string} parent @param {string} child */
function inside(parent, child) {
  const relative = path.relative(parent, child);
  return relative === '' || (!relative.startsWith('..') && !path.isAbsolute(relative));
}

/** 套件名稱：`zod/v4` 是 `zod`，`@scope/name/sub` 是 `@scope/name`。 @param {string} specifier */
function packageName(specifier) {
  const parts = specifier.split('/');
  return specifier.startsWith('@') ? parts.slice(0, 2).join('/') : (parts[0] ?? specifier);
}

/**
 * 檢查一個引用，回傳問題的說明；沒有問題回傳 null。
 * @param {string} file 引用所在的檔案（絕對路徑）
 * @param {string} specifier 引用的字串
 * @returns {string | null}
 */
export function checkImport(file, specifier) {
  const unit = locate(file);
  if (unit === null) return null;

  const layer = unit.kind === 'package' ? LAYERS[unit.name] : undefined;
  if (unit.kind === 'package' && layer === undefined) {
    return `套件 ${unit.name} 還沒有登記。請先在 tools/layers.js 寫明它可以引用什麼。`;
  }
  const app = unit.kind === 'app' ? APPS[unit.name] : undefined;
  if (unit.kind === 'app' && app === undefined) {
    return `應用程式 ${unit.name} 還沒有登記。請先在 tools/layers.js 寫明它可以引用什麼。`;
  }
  const inSource = unit.kind === 'package' && unit.area === 'src';
  const inApp = app !== undefined && unit.area === 'src';

  if (specifier.startsWith('.')) {
    const target = path.resolve(path.dirname(file), specifier);
    if (inside(unit.dir, target)) return null;
    if (inside(path.join(ROOT, 'legacy'), target)) return '不能引用 legacy/ 裡的舊程式。';
    const dataDirs = [...(layer?.data ?? []), ...(inSource ? [] : ['data', 'fixtures'])];
    if (dataDirs.some((dir) => inside(path.join(ROOT, dir), target))) return null;
    const where = unit.kind === 'package' ? `套件 ${unit.name}` : `應用程式 ${unit.name}`;
    return `不能用相對路徑引用${where} 以外的檔案。要用別的套件請寫套件名稱，例如 ${SCOPE}geom。`;
  }

  if (specifier.startsWith(SCOPE)) {
    const other = packageName(specifier).slice(SCOPE.length);
    if (other === 'legacy') return '不能引用 legacy/ 裡的舊程式。';
    if (unit.kind === 'app') return null;
    if (other === unit.name) return inSource ? '引用自己套件裡的檔案請用相對路徑。' : null;
    if (layer?.uses.includes(other)) return null;
    const allowed = layer?.uses.length ? layer.uses.map((name) => SCOPE + name).join('、') : '沒有';
    return `依賴方向不對：${unit.name} 不能引用 ${other}（可以引用的內部套件：${allowed}）。`;
  }

  if (specifier.startsWith('node:') || BUILTINS.has(packageName(specifier))) {
    if (inApp && app.runs === 'browser') return `應用程式 ${unit.name} 在瀏覽器執行，不能用 Node 內建模組。`;
    return inSource ? '核心套件的程式不能用 Node 內建模組，它要能在瀏覽器執行。' : null;
  }

  const library = packageName(specifier);
  if (inApp && !app.libs.includes(library)) {
    const listed = app.libs.length ? app.libs.join('、') : '沒有';
    return `應用程式 ${unit.name} 不能引用 ${library}（可以引用的外部函式庫：${listed}）。要新增請先改 tools/layers.js。`;
  }
  if (!inSource) return null;
  if (layer?.libs.includes(library)) return null;
  const allowed = layer?.libs.length ? layer.libs.join('、') : '沒有';
  return `核心套件 ${unit.name} 不能引用 ${library}（可以引用的外部函式庫：${allowed}）。要新增請先改 tools/layers.js。`;
}

/** @type {import('eslint').Rule.RuleModule} */
const imports = {
  meta: {
    type: 'problem',
    docs: { description: '引用只能順著 tools/layers.js 定義的依賴方向' },
    schema: [],
    messages: { wrong: '{{reason}}' },
  },
  create(context) {
    /** @param {import('estree').Node | null | undefined} source */
    function check(source) {
      if (source?.type !== 'Literal' || typeof source.value !== 'string') return;
      const reason = checkImport(context.filename, source.value);
      if (reason !== null) context.report({ node: source, messageId: 'wrong', data: { reason } });
    }
    return {
      ImportDeclaration: (node) => check(node.source),
      ExportNamedDeclaration: (node) => check(node.source),
      ExportAllDeclaration: (node) => check(node.source),
      ImportExpression: (node) => check(node.source),
    };
  },
};

export default { meta: { name: 'layers' }, rules: { imports } };
