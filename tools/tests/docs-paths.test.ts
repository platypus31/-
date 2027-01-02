import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, test } from 'vitest';

// 給接手的人看的文件會寫很多路徑，搬檔案時很容易忘了改。過期的路徑比沒寫更糟：讀的人（或 AI 助手）
// 會照著找，找不到就自己猜。所以這裡確認文件裡寫的路徑真的存在。
//
// 怎樣算路徑：反引號裡的文字（行內的與程式碼區塊）用空白與標點切開之後，開頭是版本庫最上層的資料夾
// （TOP_FOLDERS）加斜線的那些。所以 `uv run pytest python/tests/test_cli.py` 裡的路徑也會檢查到，
// 而成品包裡的檔名（`patterns/net.pdf`）、執行時才有的輸出（`out/runner`）、識別字、指令都不算。
// 最外層的單一檔案（`README.md`）和成品包裡的檔名分不出來，也不算。

const root = dirname(dirname(dirname(fileURLToPath(import.meta.url))));
const read = (name: string) => readFileSync(join(root, name), 'utf8');

/** 版本庫最上層的資料夾，加上規劃好、還沒建立的 `apps`、`blender`。`private/` 不進版本控制，不列。 */
const TOP_FOLDERS = [
  ...['.github', 'apps', 'blender', 'data', 'docs', 'fixtures'],
  ...['legacy', 'packages', 'python', 'schema', 'spikes', 'tools'],
];

/** 版本庫裡的檔案，以及它們所在的每一層資料夾（結尾有斜線）。不看被忽略的檔，才不會只有自己的電腦上過得了。 */
const tracked = (() => {
  const output = execFileSync('git', ['ls-files', '--cached', '--others', '--exclude-standard', '-z'], {
    cwd: root,
    encoding: 'utf8',
    maxBuffer: 64 * 1024 * 1024,
  });
  const found = new Set<string>();
  for (const name of output.split('\0').filter((entry) => entry !== '')) {
    found.add(name);
    for (let at = name.indexOf('/'); at >= 0; at = name.indexOf('/', at + 1))
      found.add(name.slice(0, at + 1));
  }
  return found;
})();

const exists = (path: string) => tracked.has(path) || tracked.has(`${path}/`);

/** 一段 Markdown 裡用反引號寫的版本庫路徑，照出現的順序，不重複。 */
function pathsIn(markdown: string): string[] {
  const code: string[] = [];
  const prose = markdown.replace(/^```.*\n([\s\S]*?)^```/gm, (_, block: string) => {
    code.push(block);
    return '';
  });
  for (const [, span = ''] of prose.matchAll(/`([^`\n]+)`/g)) code.push(span);
  const words = code.flatMap((text) => text.split(/[\s'"`()[\]{},;，；、。（）]+/));
  return [
    ...new Set(
      words
        .map((word) => word.replace(/::.*$/, '')) // pytest 的寫法：檔案::測試
        .filter((word) => TOP_FOLDERS.some((folder) => word.startsWith(`${folder}/`))),
    ),
  ];
}

const missingIn = (markdown: string) => pathsIn(markdown).filter((path) => !exists(path));

/** 文件裡的一節：從這個標題到下一個同級或更高級的標題。 */
function section(markdown: string, heading: string): string {
  const level = /^#+/.exec(heading)?.[0].length ?? 0;
  const start = markdown.indexOf(`\n${heading}\n`);
  expect(start, `找不到「${heading}」這一節`).toBeGreaterThanOrEqual(0);
  const body = markdown.slice(start + heading.length + 2);
  const end = body.search(new RegExp(`^#{1,${String(level)}} `, 'm'));
  return end < 0 ? body : body.slice(0, end);
}

/** 「程式結構」那張表和版本庫對不上的地方。每一列是「`路徑` | 說明 | 現況…或尚未建立」。 */
function structureProblems(markdown: string): { rows: number; problems: string[] } {
  const problems: string[] = [];
  let rows = 0;
  for (const line of markdown.split('\n')) {
    const cells = line.split('|').map((cell) => cell.trim());
    const path = /^`([^`]+)`$/.exec(cells[1] ?? '')?.[1];
    if (path === undefined) continue;
    rows += 1;
    const state = cells[3] ?? '';
    if (state.startsWith('現況')) {
      if (!exists(path)) problems.push(`${path} 標成「現況」，但版本庫裡沒有`);
    } else if (state.startsWith('尚未建立')) {
      if (exists(path)) problems.push(`${path} 標成「尚未建立」，但已經有了`);
    } else {
      problems.push(`${path} 的狀態要以「現況」或「尚未建立」開頭，寫的是「${state}」`);
    }
  }
  return { rows, problems };
}

test.each(['docs/GLOSSARY.md', 'docs/DEBUGGING.md'])('%s 裡寫的路徑都存在', (name) => {
  const markdown = read(name);
  // 一個路徑都沒抓到代表抓法壞了，不是文件沒問題
  expect(pathsIn(markdown).length).toBeGreaterThan(20);
  expect(missingIn(markdown)).toEqual([]);
});

describe('docs/ARCHITECTURE.md 的「程式結構」', () => {
  const architecture = read('docs/ARCHITECTURE.md');

  test('標「現況」的路徑存在，標「尚未建立」的不存在', () => {
    const table = section(architecture, '## 程式結構').split('\n### ')[0] ?? '';
    const { rows, problems } = structureProblems(table);
    expect(rows).toBeGreaterThan(20);
    expect(problems).toEqual([]);
  });

  test('「製成的資料怎麼流」寫的路徑都存在', () => {
    const flow = section(architecture, '### 製成的資料怎麼流');
    expect(pathsIn(flow).length).toBeGreaterThan(10);
    expect(missingIn(flow)).toEqual([]);
  });
});

describe('這項檢查自己', () => {
  test('版本庫最上層的資料夾都在清單裡，新增的資料夾才不會漏掉', () => {
    const folders = [...tracked].filter((name) => /^[^/]+\/$/.test(name)).map((name) => name.slice(0, -1));
    expect(folders.filter((name) => !TOP_FOLDERS.includes(name))).toEqual([]);
  });

  test('認得出路徑，不把別的東西當成路徑', () => {
    const markdown = [
      '看 `tools/check.mjs` 與 `docs/spec/`，不看 docs/沒有反引號.md。',
      '成品包的 `patterns/net.pdf`、輸出的 `out/runner`、欄位 `parts.layer`、`README.md` 都不算。',
      '```bash',
      "uv run pytest python/tests/test_cli.py::test_help  # Path('data/lasts/demo-c')",
      '```',
    ].join('\n');
    expect(pathsIn(markdown).sort()).toEqual([
      'data/lasts/demo-c',
      'docs/spec/',
      'python/tests/test_cli.py',
      'tools/check.mjs',
    ]);
  });

  test('路徑寫錯、檔案搬走時擋得下來', () => {
    expect(missingIn('`tools/check.mjs`、`tools/chekc.mjs`、`docs/spec/nothing.md`')).toEqual([
      'tools/chekc.mjs',
      'docs/spec/nothing.md',
    ]);
    // 檔案後面多了斜線，是把它當成資料夾
    expect(missingIn('`tools/check.mjs/`')).toEqual(['tools/check.mjs/']);
  });

  test('狀態寫錯時擋得下來', () => {
    const table = [
      '| `tools/` | 說明 | 現況（一部分） |',
      '| `tools/gone/` | 說明 | 現況 |',
      '| `docs/` | 說明 | 尚未建立 |',
      '| `docs/future/` | 說明 | 尚未建立 |',
      '| `spikes/` | 說明 | 進行中 |',
    ].join('\n');
    const { rows, problems } = structureProblems(table);
    expect(rows).toBe(5);
    expect(problems.map((problem) => problem.split(' ')[0])).toEqual(['tools/gone/', 'docs/', 'spikes/']);
  });
});
