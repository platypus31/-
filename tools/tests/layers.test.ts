import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { Linter } from 'eslint';
import tseslint from 'typescript-eslint';
import { describe, expect, test } from 'vitest';
import layers, { checkImport } from '../eslint-plugin-layers.js';
import { APPS, LAYERS, SCOPE } from '../layers.js';

const root = dirname(dirname(dirname(fileURLToPath(import.meta.url))));
const at = (...parts: string[]) => join(root, ...parts);

describe('依賴方向的表（tools/layers.js）', () => {
  test('uses 只列有登記的套件，而且不會繞圈', () => {
    const visiting = new Set<string>();
    const done = new Set<string>();
    function visit(name: string, trail: readonly string[]) {
      const layer = LAYERS[name];
      expect(layer, `${trail.join(' → ')} 引用了沒登記的套件 ${name}`).toBeDefined();
      if (!layer || done.has(name)) return;
      expect(visiting.has(name), `依賴繞成一圈：${[...trail, name].join(' → ')}`).toBe(false);
      visiting.add(name);
      for (const used of layer.uses) visit(used, [...trail, name]);
      visiting.delete(name);
      done.add(name);
    }
    for (const name of Object.keys(LAYERS)) visit(name, []);
  });

  test('packages/ 底下的每個套件都有登記，宣告的依賴不超出表上允許的', () => {
    const names = readdirSync(at('packages'), { withFileTypes: true })
      .filter((entry) => entry.isDirectory())
      .map((entry) => entry.name);
    expect(names.length).toBeGreaterThan(0);
    for (const name of names) {
      const layer = LAYERS[name];
      expect(layer, `packages/${name} 沒有登記在 tools/layers.js`).toBeDefined();
      if (!layer) continue;
      const manifest = JSON.parse(readFileSync(at('packages', name, 'package.json'), 'utf8')) as {
        name: string;
        dependencies?: Record<string, string>;
      };
      expect(manifest.name).toBe(SCOPE + name);
      const allowed = [...layer.uses.map((used) => SCOPE + used), ...layer.libs];
      expect(Object.keys(manifest.dependencies ?? {}).sort()).toEqual(allowed.sort());
    }
  });

  test('apps/ 底下的每個應用程式都有登記', () => {
    const names = readdirSync(at('apps'), { withFileTypes: true }).filter((entry) => entry.isDirectory());
    expect(names.length).toBeGreaterThan(0);
    for (const { name } of names) expect(Object.keys(APPS), `apps/${name} 沒有登記`).toContain(name);
  });

  test('可以用相對路徑引用的資料夾都存在', () => {
    for (const [name, layer] of Object.entries(LAYERS)) {
      for (const dir of layer.data ?? []) expect(existsSync(at(dir)), `${name} 的資料夾 ${dir}`).toBe(true);
    }
  });
});

describe('引用規則', () => {
  const ok = (file: string, specifier: string) => {
    expect(checkImport(at(file), specifier), `${file} 引用 ${specifier}`).toBeNull();
  };
  const bad = (file: string, specifier: string, reason: string) => {
    expect(checkImport(at(file), specifier) ?? '（沒有擋下）', `${file} 引用 ${specifier}`).toContain(reason);
  };

  test('套件可以引用自己的檔案', () => {
    ok('packages/model/src/ops/add-edge.ts', '../document');
    ok('packages/model/src/index.ts', './schema');
  });

  test('只能順著依賴方向引用內部套件', () => {
    ok('packages/model/src/index.ts', '@shoemaker/geom');
    ok('packages/model/src/index.ts', '@shoemaker/catalog/builtin');
    ok('packages/draw/src/index.ts', '@shoemaker/model');
    bad('packages/geom/src/index.ts', '@shoemaker/model', '依賴方向不對：geom 不能引用 model');
    bad('packages/model/src/index.ts', '@shoemaker/draw', '依賴方向不對：model 不能引用 draw');
    bad('packages/catalog/src/index.ts', '@shoemaker/geom', '依賴方向不對：catalog 不能引用 geom');
    bad('packages/draw/src/index.ts', '@shoemaker/design', '依賴方向不對：draw 不能引用 design');
  });

  test('不能用相對路徑伸進別的套件', () => {
    bad('packages/model/src/index.ts', '../../geom/src/bezier', '不能用相對路徑引用套件 model 以外的檔案');
    bad(
      'packages/model/src/index.ts',
      '../../../apps/design/src/state',
      '不能用相對路徑引用套件 model 以外的檔案',
    );
    bad(
      'packages/model/tests/model.test.ts',
      '../../geom/src/bezier',
      '不能用相對路徑引用套件 model 以外的檔案',
    );
  });

  test('核心套件不能引用畫面相關或沒列在表上的函式庫', () => {
    ok('packages/model/src/schema.ts', 'zod');
    ok('packages/model/src/schema.ts', 'zod/v4');
    bad('packages/model/src/index.ts', 'react', '核心套件 model 不能引用 react');
    bad('packages/draw/src/index.ts', 'react-dom/client', '核心套件 draw 不能引用 react-dom');
    bad('packages/draw/src/index.ts', 'paper', '核心套件 draw 不能引用 paper');
    bad('packages/geom/src/index.ts', 'zod', '核心套件 geom 不能引用 zod');
    bad('packages/geom/src/index.ts', '@scope/lib/sub', '核心套件 geom 不能引用 @scope/lib');
  });

  test('核心套件的程式不能用 Node 內建模組，測試可以', () => {
    bad('packages/geom/src/index.ts', 'node:fs', '不能用 Node 內建模組');
    bad('packages/geom/src/index.ts', 'path', '不能用 Node 內建模組');
    ok('packages/geom/tests/bezier.test.ts', 'node:fs');
    ok('packages/geom/tests/bezier.test.ts', 'vitest');
  });

  test('只有登記過的套件可以用相對路徑讀專案資料；測試可以讀 data/ 與 fixtures/', () => {
    ok('packages/catalog/src/builtin.ts', '../../../data/catalog/components.json');
    bad(
      'packages/model/src/index.ts',
      '../../../data/catalog/components.json',
      '不能用相對路徑引用套件 model 以外的檔案',
    );
    bad(
      'packages/catalog/src/builtin.ts',
      '../../../data/lasts/demo.json',
      '不能用相對路徑引用套件 catalog 以外的檔案',
    );
    ok('packages/model/tests/model.test.ts', '../../../fixtures/valid/minimal.shoe.json');
    ok('packages/model/tests/model.test.ts', '../../../data/catalog/components.json');
  });

  test('測試可以用套件名稱引用自己與允許的套件', () => {
    ok('packages/model/tests/model.test.ts', '@shoemaker/model');
    ok('packages/model/tests/model.test.ts', '@shoemaker/geom');
    bad('packages/model/tests/model.test.ts', '@shoemaker/draw', '依賴方向不對');
    bad('packages/model/src/index.ts', '@shoemaker/model', '引用自己套件裡的檔案請用相對路徑');
  });

  test('任何地方都不能引用舊程式', () => {
    bad('packages/model/src/index.ts', '../../../legacy/src/core/geometry.js', '不能引用 legacy/');
    bad('apps/design/src/main.tsx', '../../../legacy/src/core/geometry.js', '不能引用 legacy/');
    bad('apps/design/src/main.tsx', '@shoemaker/legacy', '不能引用 legacy/');
  });

  test('應用程式可以引用任何內部套件，但不能用相對路徑伸出去', () => {
    ok('apps/design/src/main.tsx', '@shoemaker/draw');
    ok('apps/design/src/main.tsx', 'react');
    ok('apps/design/src/canvas/view.tsx', '../state');
    bad(
      'apps/design/src/main.tsx',
      '../../../packages/geom/src/bezier',
      '不能用相對路徑引用應用程式 design 以外的檔案',
    );
  });

  test('應用程式只能引用登記過的函式庫；在瀏覽器執行的不能用 Node 內建模組，測試可以', () => {
    ok('apps/making/src/viewer.js', 'three/addons/loaders/GLTFLoader.js');
    ok('apps/making/tests/texts.test.ts', 'node:fs');
    ok('apps/making/tests/texts.test.ts', 'vitest');
    ok('apps/cli/src/main.ts', 'node:fs');
    bad('apps/making/src/page.js', 'react', '應用程式 making 不能引用 react');
    bad('apps/making/src/worker.js', 'node:fs', '不能用 Node 內建模組');
    bad('apps/mystery/src/main.ts', './x', '應用程式 mystery 還沒有登記');
  });

  test('沒登記的套件，任何引用都會被擋下', () => {
    bad('packages/mystery/src/index.ts', './x', '套件 mystery 還沒有登記');
  });

  test('專案工具與設定檔不受限制', () => {
    ok('tools/generate-schema.ts', '@shoemaker/catalog/json-schema');
    ok('eslint.config.js', './tools/eslint-plugin-layers.js');
  });
});

describe('規則接在程式碼檢查上', () => {
  const linter = new Linter({ configType: 'flat' });
  function lint(file: string, code: string) {
    return linter
      .verify(
        code,
        [
          {
            files: ['**/*.ts', '**/*.tsx'],
            languageOptions: { parser: tseslint.parser },
            plugins: { layers },
            rules: { 'layers/imports': 'error' },
          },
        ],
        { filename: at(file) },
      )
      .map((message) => message.message);
  }

  test('四種引用寫法都會檢查', () => {
    const file = 'packages/geom/src/index.ts';
    expect(lint(file, "import { z } from 'zod';")).toHaveLength(1);
    expect(lint(file, "import type { Doc } from '@shoemaker/model';")).toHaveLength(1);
    expect(lint(file, "export { parse } from '@shoemaker/model';")).toHaveLength(1);
    expect(lint(file, "export * from '@shoemaker/model';")).toHaveLength(1);
    expect(lint(file, "export const load = () => import('node:fs');")).toHaveLength(1);
  });

  test('合規的程式沒有訊息', () => {
    expect(
      lint('packages/model/src/index.ts', "import { lerp } from '@shoemaker/geom';\nexport { lerp };"),
    ).toEqual([]);
    expect(lint('packages/geom/src/index.ts', 'export const one = 1;\nexport { one as uno };')).toEqual([]);
  });
});
