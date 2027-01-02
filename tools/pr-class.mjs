// 判斷一個 PR 算不算「小改動」：npm run pr:class [-- <合併目標，預設 origin/main>]
//
// 規則在 docs/adr/0036-who-may-merge.md。小改動（只動一般文件，或只加、只改測試）在 CI 全過、
// 由寫的人以外的助手審過之後可以合併；其餘的要人同意。
//
// 這支工具只回答「動到的檔案在不在範圍內」，以及幾種看得出來的情況（刪檔、測試變少、加了跳過的標記）。
// 它說「小改動」只是必要條件：文件有沒有寫錯、測試有沒有被改弱，仍然要審的人看。
//
// 只用 Node 內建的模組，而且用執行時所在的資料夾找版本庫：CI 會把合併目標那一邊的這個檔
// 複製到別處來執行，PR 自己改規則不算數。
import { spawnSync } from 'node:child_process';
import { appendFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

/**
 * @typedef {object} Change 一個檔的變更
 * @property {string} path 變更之後的路徑
 * @property {'A' | 'M' | 'D' | 'R'} status 新增、修改、刪除、改名
 * @property {string} [from] 改名之前的路徑
 * @property {readonly string[]} [added] 加進來的每一行（只有測試檔需要）
 * @property {readonly string[]} [removed] 拿掉的每一行（只有測試檔需要）
 */

/**
 * @typedef {object} Verdict
 * @property {boolean} small 算不算小改動
 * @property {string[]} reasons 不算的原因，一項一句；算的話是空的
 * @property {number} docs 動到幾個一般文件
 * @property {number} tests 動到幾個測試檔
 */

export const RULE = 'docs/adr/0036-who-may-merge.md';

/** 不算一般文件的文件：各有各的把關方式。前面的先比對。 */
const NOT_PLAIN = /** @type {const} */ ([
  ['docs/spec/', '格式規格'],
  ['docs/adr/', '決策紀錄'],
  ['docs/LICENSING.md', '授權'],
  ['docs/catalog-review.md', '產生出來的檔（改來源再重新產生）'],
  ['docs/library-overview.md', '產生出來的檔（改來源再重新產生）'],
]);

/** 測試放在這些資料夾底下。 */
const TESTS = /^(python\/tests|tools\/tests|(packages|apps)\/[^/]+\/tests)\//;

/** 其餘的檔屬於哪一類，寫在原因裡給人看。前面的先比對；都不是就算「其他檔案」。 */
const AREAS = /** @type {const} */ ([
  ['AGENTS.md', '規則本身'],
  ['CONTRIBUTING.md', '規則本身'],
  ['LICENSE', '授權'],
  ['docs/', '文件以外的東西放在 docs/'],
  ['fixtures/', '共用的案例（等於行為的定義）'],
  ['schema/', '格式定義'],
  ['.github/', 'CI 與範本'],
  ['tools/', '專案工具'],
  ['data/', '資料'],
  ['legacy/', '舊版程式（已凍結）'],
  ['spikes/', '實驗程式與它的結果'],
  ['python/', '程式'],
  ['packages/', '程式'],
  ['apps/', '程式'],
  ['blender/', '程式'],
]);

/** 會讓測試不跑，或只跑一部分的寫法。 */
const SKIPS =
  /\.(skip|only|todo|skipIf|runIf|fails)\b|\bx(it|test|describe)\s*\(|pytest\.(mark\.)?(skip|skipif|xfail)\b|pytest\.importorskip|unittest\.skip/;

/** 一個測試（或一組測試）開頭的那一行。 */
const DEFINES = /^\s*((async\s+)?def\s+test_|class\s+Test|(test|it|describe)\b)/;

/**
 * 這個檔算哪一種。
 * @param {string} path
 * @returns {{ kind: 'doc' | 'test' } | { kind: 'other', area: string }}
 */
export function kindOf(path) {
  for (const [prefix, area] of NOT_PLAIN) if (path.startsWith(prefix)) return { kind: 'other', area };
  if (path === 'README.md' || (path.startsWith('docs/') && path.endsWith('.md'))) return { kind: 'doc' };
  if (TESTS.test(path)) {
    // conftest.py 可以讓整批測試不被收進來，不當成一般的測試檔
    return path.endsWith('/conftest.py') ? { kind: 'other', area: '測試的設定' } : { kind: 'test' };
  }
  for (const [prefix, area] of AREAS) if (path.startsWith(prefix)) return { kind: 'other', area };
  return { kind: 'other', area: '其他檔案' };
}

/**
 * 這些變更算不算小改動。
 * @param {readonly Change[]} changes
 * @returns {Verdict}
 */
export function classify(changes) {
  /** @type {string[]} */
  const reasons = [];
  let docs = 0;
  let tests = 0;
  if (changes.length === 0) reasons.push('沒有已經提交的變更');
  for (const change of changes) {
    if (change.status === 'D') {
      reasons.push(`刪掉了 ${change.path}`);
      continue;
    }
    if (change.status === 'R') {
      reasons.push(`改了檔名：${change.from ?? '？'} → ${change.path}`);
      continue;
    }
    const kind = kindOf(change.path);
    if (kind.kind === 'other') {
      reasons.push(`動到${kind.area}：${change.path}`);
      continue;
    }
    if (kind.kind === 'doc') {
      docs += 1;
      continue;
    }
    tests += 1;
    const added = change.added ?? [];
    const removed = change.removed ?? [];
    if (added.some((line) => SKIPS.test(line))) reasons.push(`加了讓測試不跑的標記：${change.path}`);
    const fewer =
      removed.filter((line) => DEFINES.test(line)).length - added.filter((line) => DEFINES.test(line)).length;
    if (fewer > 0) reasons.push(`測試變少了（少 ${String(fewer)} 個）：${change.path}`);
  }
  return { small: reasons.length === 0, reasons, docs, tests };
}

/**
 * 讀 git diff --name-status 的輸出。
 * @param {string} text
 * @returns {Change[]}
 */
export function parseNameStatus(text) {
  /** @type {Change[]} */
  const changes = [];
  for (const line of text.split('\n')) {
    if (line === '') continue;
    const [code = '', first = '', second] = line.split('\t');
    const letter = code.charAt(0);
    if (letter === 'R' && second !== undefined) changes.push({ path: second, status: 'R', from: first });
    else if (letter === 'A' || letter === 'D') changes.push({ path: first, status: letter });
    // 複製（C）與型別改變（T）少見，當成修改；落在哪一類由路徑決定
    else changes.push({ path: second ?? first, status: 'M' });
  }
  return changes;
}

/**
 * 把判斷寫成給人看的幾行字。
 * @param {Verdict} verdict
 * @returns {string}
 */
export function report(verdict) {
  if (verdict.small) {
    return [
      `**小改動**：只動到一般文件 ${String(verdict.docs)} 個、測試 ${String(verdict.tests)} 個。`,
      '',
      `CI 全過、沒有衝突，並由寫的人以外的助手審過、把看了什麼貼在 PR 上，就可以合併（${RULE}）。`,
      '這裡只看了動到哪些檔；內容對不對仍然要審。',
    ].join('\n');
  }
  const shown = verdict.reasons.slice(0, 20).map((reason) => `- ${reason}`);
  const more = verdict.reasons.length - shown.length;
  return [
    `**要人同意才能合併**（${RULE}）：`,
    '',
    ...shown,
    ...(more > 0 ? [`- ……還有 ${String(more)} 項`] : []),
  ].join('\n');
}

/**
 * @param {readonly string[]} args
 * @returns {string}
 */
function git(args) {
  const run = spawnSync('git', ['-c', 'core.quotePath=false', ...args], {
    encoding: 'utf8',
    maxBuffer: 256 * 1024 * 1024,
  });
  if (run.status !== 0) throw new Error(`git ${args.join(' ')} 失敗：${run.stderr.trim()}`);
  return run.stdout;
}

/**
 * 從合併目標分出去之後，這個分支改了什麼。
 * @param {string} base
 * @returns {Change[]}
 */
export function changesSince(base) {
  const range = `${base}...HEAD`;
  return parseNameStatus(git(['diff', '--name-status', '-M', range])).map((change) => {
    if (change.status === 'D' || kindOf(change.path).kind !== 'test') return change;
    const lines = git([
      'diff',
      '-U0',
      '-M',
      range,
      '--',
      ...(change.from ? [change.from] : []),
      change.path,
    ]).split('\n');
    const body = (/** @type {string} */ mark) =>
      lines
        .filter((line) => line.startsWith(mark) && !line.startsWith(mark.repeat(3)))
        .map((line) => line.slice(1));
    return { ...change, added: body('+'), removed: body('-') };
  });
}

if (process.argv[1] !== undefined && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const args = process.argv.slice(2);
  const strict = args.includes('--require-small');
  const base = args.find((arg) => !arg.startsWith('--')) ?? 'origin/main';
  try {
    const verdict = classify(changesSince(base));
    const text = report(verdict);
    console.log(text);
    const summary = process.env.GITHUB_STEP_SUMMARY;
    if (summary) appendFileSync(summary, `${text}\n`);
    process.exit(strict && !verdict.small ? 1 : 0);
  } catch (error) {
    console.error(error instanceof Error ? error.message : String(error));
    console.error('用法：node tools/pr-class.mjs [合併目標，預設 origin/main] [--require-small]');
    process.exit(2);
  }
}
