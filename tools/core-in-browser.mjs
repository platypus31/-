// 在瀏覽器的 Python（Pyodide）裡跑製成核心，確認網頁上算得出來、而且和本機一樣。不需要瀏覽器：Pyodide 在 Node 裡
// 就能跑，記憶體一樣是 32 位元、函式庫一樣是網站帶的那幾個檔。
//
//   node tools/core-in-browser.mjs pack    用網站要帶的那一包做出範例的成品包，和本機的結果比（門檻 1e-6 公釐）
//   node tools/core-in-browser.mjs tests   跑核心的測試，再故意弄壞一次，確認這項檢查真的會紅
//
// 第三方檔案從快取拿，沒有才下載（tools/runtime.mjs）。本機的那一份結果要用 uv 跑。
import { spawnSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { CORE, installCore, makeDraft, memory } from '../apps/making/src/core.js';
import { layFiles, packCore } from './making.mjs';
import { ensureFiles, readManifest, siteRuntimeFiles } from './runtime.mjs';
import { writeZip } from './zip.mjs';

const root = dirname(dirname(fileURLToPath(import.meta.url)));
const PROJECT = '/project';
/** 測試要讀的檔。核心以外還有共用的案例、範例、規格，以及被測試的工具 */
const TEST_PATHS = [
  ...['python', 'schema', 'data', 'fixtures', 'docs', 'tools', 'apps/making/runtime.json'],
  ...['spikes/*/*.json', 'pyproject.toml', 'uv.lock'],
];
/** 弄壞的方法：把個數改回 int64。在 64 位元的機器上完全沒差，在瀏覽器裡 numpy 會拒絕 */
const CHARTS = 'python/shoemaker/last/charts.py';
const RIGHT = '.astype(np.intp)';
const WRONG = '.astype(np.int64)';
const REFUSED = "Cannot cast array data from dtype('int64') to dtype('int32')";

/** @param {number} since */
const seconds = (since) => ((performance.now() - since) / 1000).toFixed(1);
/** @param {number} bytes */
const megabytes = (bytes) => `${(bytes / 1e6).toFixed(0)} MB`;

/**
 * 載入 Python 與核心，和網頁的背景執行緒走同一條路（core.js）。
 *
 * @param {string} folder 放第三方檔案的暫存資料夾
 * @param {{ tests: boolean }} options
 */
async function start(folder, { tests }) {
  const manifest = readManifest();
  const files = tests ? manifest.files : siteRuntimeFiles(manifest);
  const needed = files.filter((file) => file.group !== 'viewer');
  await ensureFiles({ manifest, files: needed });
  layFiles(needed, folder);
  const runtime = needed.find((file) => file.path.endsWith('/pyodide.mjs'));
  if (!runtime) throw new Error('清單裡沒有 pyodide.mjs');
  const home = dirname(join(folder, runtime.path));
  const since = performance.now();
  const { loadPyodide } = await import(pathToFileURL(join(home, 'pyodide.mjs')).href);
  const python = await loadPyodide({ indexURL: `${home}/` });
  const wheels = needed.filter((file) => file.path.endsWith('.whl')).map((file) => join(folder, file.path));
  await installCore(python, { wheels, core: new Uint8Array(packCore(root)) });
  console.log(`載入 Python、套件與核心：${seconds(since)} 秒，記憶體 ${megabytes(memory(python))}`);
  return python;
}

/** @param {string} folder */
async function checkPack(folder) {
  const python = await start(folder, { tests: false });
  const since = performance.now();
  let steps = 0;
  const { summary, files, archive } = makeDraft(python, { example: 'runner.shoe.json' }, () => {
    steps += 1;
  });
  if (summary.status !== 'made' || archive === null) {
    throw new Error(`範例做不出成品包：${summary.message}${summary.problems.join('；')}`);
  }
  console.log(
    `做出範例的成品包：${seconds(since)} 秒、${String(steps)} 步、${String(files.size)} 個檔，` +
      `記憶體 ${megabytes(memory(python))}`,
  );

  const native = join(folder, 'native.json');
  const browser = join(folder, 'browser.json');
  python.FS.writeFile('/core_parity.py', readFileSync(join(root, 'tools', 'core_parity.py')));
  python.runPython(`import runpy
runpy.run_path('/core_parity.py')['main'](['measure', '/browser.json'])`);
  writeFileSync(browser, python.FS.readFile('/browser.json'));
  for (const args of [
    ['measure', native],
    ['compare', native, browser],
  ]) {
    const run = spawnSync('uv', ['run', 'python', 'tools/core_parity.py', ...args], {
      cwd: root,
      stdio: 'inherit',
    });
    if (run.status !== 0) throw new Error(run.error?.message ?? '瀏覽器裡的結果和本機的不一致');
  }
  console.log(`和本機的結果一致。過程中記憶體最多 ${megabytes(memory(python))}`);
}

/** @param {string} folder */
async function checkTests(folder) {
  const python = await start(folder, { tests: true });
  const listed = spawnSync(
    'git',
    ['ls-files', '--cached', '--others', '--exclude-standard', '-z', '--', ...TEST_PATHS],
    { cwd: root, encoding: 'utf8', maxBuffer: 64 * 1024 * 1024 },
  );
  if (listed.status !== 0) throw new Error(`列不出專案的檔：${listed.stderr}`);
  const entries = listed.stdout
    .split('\0')
    .filter((name) => name !== '' && !/\.(?:png|jpg|svg|blend|glb)$/.test(name))
    .map((name) => ({ name, data: readFileSync(join(root, name)) }));
  python.unpackArchive(new Uint8Array(writeZip(entries)), 'zip', { extractDir: PROJECT });
  // 跑的是專案的那一份，不是網站打包的那一份：測試要的資料比網站多
  python.runPython(`import sys
sys.path[:] = ['${PROJECT}/python', '${PROJECT}/tools', *(each for each in sys.path if not each.startswith('${CORE}'))]`);
  const suite = python.pyimport('browser_suite');

  const since = performance.now();
  const result = suite.run(PROJECT);
  const stale = result.stale.toJs();
  const failures = result.failures.toJs();
  console.log(
    `${seconds(since)} 秒，記憶體 ${megabytes(memory(python))}。` +
      `要另開程序、這裡不能跑的有 ${String(result.skipped.length)} 個，原因見 tools/browser_suite.py`,
  );
  if (stale.length > 0) {
    throw new Error(`NEEDS_PROCESS 裡有已經不存在的測試，請拿掉或改名：${stale.join('、')}`);
  }
  if (failures.length > 0) throw new Error(`有 ${String(failures.length)} 個測試在瀏覽器的 Python 裡沒過`);

  const source = readFileSync(join(root, CHARTS), 'utf8');
  if (!source.includes(RIGHT)) throw new Error(`${CHARTS} 裡找不到 ${RIGHT}，請換一個弄壞的地方`);
  python.FS.writeFile(`${PROJECT}/${CHARTS}`, new TextEncoder().encode(source.replaceAll(RIGHT, WRONG)));
  python.setStdout({ batched: () => undefined });
  const broken = suite.run(PROJECT, 'python/tests/test_last_charts.py').failures.toJs();
  if (!broken.some((/** @type {string} */ text) => text.includes(REFUSED))) {
    throw new Error('把索引改回 int64 之後測試照樣通過：這項檢查沒有在守 32 位元');
  }
  console.log(`故意把索引改回 int64：${String(broken.length)} 個測試變紅，檢查有效`);
}

const modes = { pack: checkPack, tests: checkTests };
const mode = process.argv[2] ?? '';
if (!Object.hasOwn(modes, mode)) {
  console.error(`用法：node tools/core-in-browser.mjs ${Object.keys(modes).join('|')}`);
  process.exit(2);
}
const folder = mkdtempSync(join(tmpdir(), 'core-in-browser-'));
try {
  await modes[/** @type {keyof typeof modes} */ (mode)](folder);
} catch (error) {
  // Pyodide 的錯誤會連同它壓縮過的原始碼一起印出來，一行十幾萬字；只印訊息
  console.error(error instanceof Error ? error.message : String(error));
  process.exitCode = 1;
} finally {
  rmSync(folder, { recursive: true, force: true });
}
