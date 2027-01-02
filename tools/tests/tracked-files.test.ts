import { execFileSync } from 'node:child_process';
import { dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { expect, test } from 'vitest';

const root = dirname(dirname(dirname(fileURLToPath(import.meta.url))));

/** 已經收進專案的，加上還沒收但也沒被忽略的：也就是 `git add -A` 之後會在專案裡的檔案。 */
function files(): string[] {
  const output = execFileSync('git', ['ls-files', '--cached', '--others', '--exclude-standard', '-z'], {
    cwd: root,
    encoding: 'utf8',
    maxBuffer: 64 * 1024 * 1024,
  });
  return output.split('\0').filter((name) => name !== '');
}

// .gitignore 裡「!資料夾/**」這種放行的規則，會把那個資料夾裡被忽略的暫存檔一起放回來。
// 這裡直接看結果：不管規則怎麼寫，這些東西都不該進專案。
const UNWANTED: readonly (readonly [pattern: RegExp, what: string])[] = [
  [/(^|\/)__pycache__\//, 'Python 的暫存檔'],
  [/\.py[cod]$/, 'Python 的暫存檔'],
  [/(^|\/)node_modules\//, '安裝的套件'],
  [/(^|\/)\.venv\//, 'Python 的虛擬環境'],
  [/(^|\/)\.DS_Store$/, 'macOS 的資料夾設定檔'],
  [/(^|\/)(private|research)\//, '私有資料'],
];

function unwanted(names: readonly string[]): string[] {
  return names.flatMap((name) => {
    const hit = UNWANTED.find(([pattern]) => pattern.test(name));
    return hit ? [`${name}（${hit[1]}）`] : [];
  });
}

test('暫存檔、安裝的套件與私有資料不會被收進專案', () => {
  expect(unwanted(files())).toEqual([]);
});

test('這項檢查認得出不該進專案的檔名，也不會誤判', () => {
  expect(
    unwanted([
      'spikes/common/__pycache__/mesh.cpython-313.pyc',
      'fixtures/curves/make_reference.pyc',
      'legacy/node_modules/vite/index.js',
      '.venv/bin/python',
      'docs/.DS_Store',
      'private/lasts/real.stl',
      'research/notes.md',
    ]),
  ).toHaveLength(7);
  expect(
    unwanted([
      'spikes/common/mesh.py',
      'data/lasts/demo-a/surface.json',
      'docs/research-synthesis.md',
      'packages/model/src/private.ts',
    ]),
  ).toEqual([]);
});
