// 技術驗證十二：起一個只送檔案的本機伺服器，用無畫面的 Chromium 跑製成核心。
//
// 由 collect.py 呼叫：npx tsx spikes/s12_core_in_browser/browser.ts <工作資料夾> <Pyodide 資料夾的名稱>
// 工作資料夾裡要有：Pyodide 的完整套件包（已解開）、project.zip、wheels.json 與它列的套件檔。
// 產出：<工作資料夾>/browser-<名稱>.json
// Playwright 與 Chromium 用機器上裝好的；專案本身不依賴它們，所以不在 CI 裡，下面只宣告用到的功能的型別。
import { existsSync, mkdtempSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { createRequire } from 'node:module';
import { dirname, extname, join, normalize } from 'node:path';
import { fileURLToPath } from 'node:url';
import { brotliCompressSync, constants, gzipSync } from 'node:zlib';

interface Page {
  goto(url: string): Promise<unknown>;
  evaluate<T>(expression: string): Promise<T>;
  on(event: 'pageerror', listener: (error: Error) => void): void;
}
interface Context {
  newPage(): Promise<Page>;
  close(): Promise<void>;
}
interface Browser {
  newContext(): Promise<Context>;
  version(): string;
  close(): Promise<void>;
}
const { chromium } = createRequire(import.meta.url)('playwright') as {
  chromium: {
    launch(): Promise<Browser>;
    launchPersistentContext(profile: string): Promise<Context>;
  };
};
interface Run {
  marks: Record<string, number>;
  result: unknown;
  heap_bytes: number;
  loaded: Record<string, string>;
  total_ms: number;
  longest_frame_ms: number;
}

const STARTS = 5;
const here = dirname(fileURLToPath(import.meta.url));
const [folder = '', name = ''] = process.argv.slice(2);
if (folder === '' || name === '') throw new Error('用法：browser.ts <工作資料夾> <Pyodide 資料夾的名稱>');
const wheels = JSON.parse(readFileSync(join(folder, 'wheels.json'), 'utf8')) as Record<
  'core' | 'tests',
  string[]
>;

// ── 伺服器：只送檔案，記下送了哪些 ──────────────────────────────────────────
const TYPES: Record<string, string> = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript',
  '.mjs': 'text/javascript',
  '.json': 'application/json',
  '.wasm': 'application/wasm',
};
let sent = new Set<string>();
const server = createServer((request, response) => {
  const path = normalize(decodeURIComponent(new URL(request.url ?? '/', 'http://localhost').pathname));
  const own = { '/': 'page.html', '/worker.js': 'worker.js' }[path];
  const file = own ? join(here, own) : join(folder, path);
  if (!existsSync(file) || !statSync(file).isFile()) {
    response.writeHead(404).end();
    return;
  }
  if (!own) sent.add(file);
  response.writeHead(200, {
    'content-type': TYPES[extname(file)] ?? 'application/octet-stream',
    'cache-control': 'public, max-age=31536000, immutable',
  });
  response.end(readFileSync(file));
});
await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
const address = server.address();
if (address === null || typeof address === 'string') throw new Error('伺服器沒有起來');
const origin = `http://127.0.0.1:${String(address.port)}`;

// ── 瀏覽器 ──────────────────────────────────────────────────────────────────
const browser = await chromium.launch();
const errors: string[] = [];
// 這幾個是核心的依賴；fonttools、pyparsing、typing-extensions 是 ezdxf 要的，ezdxf 本身 Pyodide 沒有收
const packages = ['numpy', 'scipy', 'shapely', 'jsonschema', 'fonttools', 'pyparsing', 'typing-extensions'];

async function open(context: Context): Promise<Page> {
  const page = await context.newPage();
  page.on('pageerror', (error) => errors.push(String(error)));
  await page.goto(`${origin}/`);
  return page;
}
function job(page: Page, mode: 'start' | 'work' | 'tests', project = 'project.zip'): Promise<Run> {
  const files = mode === 'tests' ? [...wheels.core, ...wheels.tests] : wheels.core;
  const request = {
    base: `${origin}/${name}/`,
    packages,
    wheels: files.map((file) => `${origin}/${file}`),
    project: `${origin}/${project}`,
    mode,
  };
  return page.evaluate<Run>(`window.runJob(${JSON.stringify(request)})`);
}

const starts: { first: Run[]; again: Run[] } = { first: [], again: [] };
const downloadedAgain = new Set<string>();
let files: string[] = [];
for (let round = 0; round < STARTS; round += 1) {
  // 每一輪都是全新的使用者資料夾：第一次什麼都沒有，第二次同一個使用者再開一次。
  // 要用真的資料夾，不能用 newContext()：那等於無痕視窗，快取只在記憶體裡，大的檔留不住，會再下載一次
  const profile = mkdtempSync(join(folder, 'profile-'));
  const context = await chromium.launchPersistentContext(profile);
  sent = new Set();
  starts.first.push(await job(await open(context), 'start'));
  files = [...sent];
  sent = new Set();
  starts.again.push(await job(await open(context), 'start'));
  for (const file of sent) downloadedAgain.add(file.slice(folder.length + 1));
  await context.close();
  rmSync(profile, { recursive: true });
}
console.error(`${name}：啟動量完，開始跑工作`);
const context = await browser.newContext();
const work = await job(await open(context), 'work');
console.error(`${name}：工作跑完，開始跑測試`);
const tests = await job(await open(context), 'tests');
const untouched = await job(await open(context), 'tests', 'project-as-is.zip');

// ── 下載量：第一次開啟實際要過的檔 ──────────────────────────────────────────
const sizes = files.map((file) => {
  const data = readFileSync(file);
  const brotli = brotliCompressSync(data, {
    params: { [constants.BROTLI_PARAM_QUALITY]: 11, [constants.BROTLI_PARAM_SIZE_HINT]: data.length },
  }).length;
  return {
    file: file.slice(folder.length + 1),
    bytes: data.length,
    gzip: Math.min(data.length, gzipSync(data, { level: 9 }).length),
    brotli: Math.min(data.length, brotli),
  };
});

const timing = ({ marks, total_ms, heap_bytes, longest_frame_ms }: Run) => ({
  ...marks,
  total_ms,
  heap_bytes,
  longest_frame_ms,
});
writeFileSync(
  join(folder, `browser-${name}.json`),
  JSON.stringify({
    chromium: browser.version(),
    loaded: work.loaded,
    first: starts.first.map(timing),
    again: starts.again.map(timing),
    work: { ...timing(work), result: work.result },
    tests: { ...timing(tests), result: tests.result },
    tests_as_is: { ...timing(untouched), result: untouched.result },
    sizes,
    downloaded_again: [...downloadedAgain],
    errors,
  }),
);
await browser.close();
server.close();
