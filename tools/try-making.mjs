// 用真的瀏覽器把打包好的「製成初稿」從頭走一遍：node tools/try-making.mjs <放截圖與結果的資料夾>
//
// 先 npm run build。擋下並記錄每一個離開本機的連線，量時間與記憶體，把每一段截圖，再試幾種做不出來的情況。
// 有任何對外連線、頁面錯誤、或結果不對，就以 1 結束。
// 「結果對不對」是拿同一份範例用指令列做一次來比（總重量、有立體的零件數、成品包裡的檔），不把數字寫在這裡：
// 範例或核心一改，寫死的數字就過期，而這支不在 npm run check 裡，過期了不會有人發現。
//
// Playwright 與 Chromium 用機器上裝好的（NODE_PATH 找得到 playwright 就行），專案不依賴它們，所以不在
// npm run check 與 CI 裡。下面只宣告用到的功能的型別。
import { mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import { createRequire } from 'node:module';
import { loadavg, tmpdir } from 'node:os';
import { dirname, join, relative, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { brotliCompressSync, constants, gzipSync } from 'node:zlib';
import { readZip } from './zip.mjs';
import { serveSite } from './serve-site.mjs';

/**
 * @typedef {{ url(): string }} Request
 * @typedef {{ continue(): Promise<void>, abort(): Promise<void>, request(): Request }} Route
 * @typedef {object} Locator
 * @property {() => Promise<void>} click
 * @property {() => Promise<string>} innerText
 * @property {(options?: { path?: string }) => Promise<Buffer>} screenshot
 * @property {() => Promise<boolean>} isVisible
 * @property {(options?: { state?: string, timeout?: number }) => Promise<void>} waitFor
 * @property {(file: { name: string, mimeType: string, buffer: Buffer }) => Promise<void>} setInputFiles
 * @property {() => Promise<void>} uncheck
 * @property {() => Promise<number>} count
 * @property {() => Promise<void>} scrollIntoViewIfNeeded
 * @property {() => Locator} first
 *
 * @typedef {object} Page
 * @property {(url: string) => Promise<unknown>} goto
 * @property {(selector: string) => Locator} locator
 * @property {(event: string, listener: (each: any) => void) => void} on
 * @property {(event: string) => Promise<any>} waitForEvent
 * @property {(run: string) => Promise<any>} evaluate
 * @property {(options: { path: string, fullPage?: boolean }) => Promise<unknown>} screenshot
 * @property {(run: string) => Promise<void>} addInitScript
 * @property {(milliseconds: number) => Promise<void>} waitForTimeout
 * @property {() => Promise<void>} close
 *
 * @typedef {object} Context
 * @property {() => Promise<Page>} newPage
 * @property {(pattern: string, handler: (route: Route) => Promise<void>) => Promise<void>} route
 * @property {() => Promise<void>} close
 */

const root = dirname(dirname(fileURLToPath(import.meta.url)));
const out = resolve(process.argv[2] ?? '');
if (process.argv[2] === undefined) {
  console.error('用法：node tools/try-making.mjs <放截圖與結果的資料夾>');
  process.exit(2);
}
mkdirSync(out, { recursive: true });
/** @type {{ chromium: { launchPersistentContext(profile: string, options: object): Promise<Context> } }} */
const { chromium } = createRequire(import.meta.url)('playwright');

const site = await serveSite(join(root, 'dist'));
const LONG = 180_000;

/**
 * 指令列用同一份範例做出來的成品包，頁面要和它一樣。
 *
 * @returns {{ grams: number, solid: number, files: string[] }} 總重量、有立體的零件數、成品包裡的檔（相對路徑，排序過）
 */
function fromCommandLine() {
  const folder = mkdtempSync(join(tmpdir(), 'try-making-cli-'));
  try {
    execFileSync('uv', ['run', 'shoemaker', 'pack', 'data/examples/runner.shoe.json', '--out', folder], {
      cwd: root,
      stdio: 'pipe',
    });
    /** @type {{ grams_known: number, rows: { volume_cm3: number | null }[] }} */
    const bom = JSON.parse(readFileSync(join(folder, 'bom.json'), 'utf8'));
    const files = readdirSync(folder, { recursive: true, withFileTypes: true })
      .filter((each) => each.isFile())
      .map((each) => relative(folder, join(each.parentPath, each.name)).split(sep).join('/'))
      .sort();
    return { grams: bom.grams_known, solid: bom.rows.filter((row) => row.volume_cm3 !== null).length, files };
  } finally {
    rmSync(folder, { recursive: true, force: true });
  }
}
const cli = fromCommandLine();
/** @type {string[]} */
const outside = [];
/** @type {string[]} */
const problems = [];
/** @type {Record<string, unknown>} */
const numbers = { load_average_before: loadavg()[0] };
/** @param {number} since */
const seconds = (since) => Number(((performance.now() - since) / 1000).toFixed(1));
/** @param {boolean} ok @param {string} what */
const expect = (ok, what) => {
  console.log(`  ${ok ? '對' : '不對'}  ${what}`);
  if (!ok) problems.push(what);
};

/** @param {string} profile 同一個使用者資料夾再開一次，就是「第二次來」 */
async function open(profile) {
  const context = await chromium.launchPersistentContext(profile, {
    viewport: { width: 1280, height: 900 },
    deviceScaleFactor: 2,
    args: ['--enable-unsafe-swiftshader'],
    // 機器沒有設語系時，Chromium 會把中文檔名換成「download」；一般人的電腦不會這樣
    env: { ...process.env, LANG: 'C.UTF-8', LC_ALL: 'C.UTF-8' },
  });
  await context.route('**/*', async (route) => {
    const url = route.request().url();
    if (url.startsWith(`${site.origin}/`) || url.startsWith('blob:')) return route.continue();
    outside.push(url);
    return route.abort();
  });
  const page = await context.newPage();
  // 背景執行緒回報的記憶體，頁面本身不顯示；這裡在旁邊聽
  await page.addInitScript(`window.Worker = class extends Worker {
    constructor(...all) { super(...all); this.addEventListener('message', ({ data }) => {
      if (data.memory) window.pythonMemory = data.memory; }); } }`);
  page.on('pageerror', (error) => problems.push(`頁面的錯誤：${String(error)}`));
  page.on('console', (message) => {
    if (message.type() === 'error') problems.push(`主控台的錯誤：${message.text()}`);
  });
  return { context, page };
}
/** @param {Page} page @param {string} name */
const shot = (page, name) => page.screenshot({ path: join(out, `${name}.png`) });
/**
 * 等到頁面上的條件成立。不用 Playwright 的 waitForFunction：它在頁面裡用 eval，會被內容安全政策擋下，
 * 而政策要照正式上架的樣子開著試。
 *
 * @param {Page} page
 * @param {string} condition
 */
async function until(page, condition) {
  for (const since = performance.now(); performance.now() - since < LONG; await page.waitForTimeout(50)) {
    if (await page.evaluate(condition)) return;
  }
  throw new Error(`等不到 ${condition}：${await page.locator('#engine').innerText()}`);
}
const READY = `document.querySelector('#engine-text').textContent.includes('準備好了')`;

const profile = mkdtempSync(join(tmpdir(), 'try-making-'));
// 分頁（不是整個瀏覽器）實際佔的記憶體，每半秒看一次，記最大的。沒有 ps 的系統就沒有這個數字
let tab = 0;
const watch = setInterval(() => {
  try {
    for (const line of execFileSync('ps', ['-eo', 'rss,args'], { encoding: 'utf8' }).split('\n')) {
      if (line.includes('--type=renderer')) tab = Math.max(tab, parseInt(line) * 1024);
    }
  } catch {
    clearInterval(watch);
  }
}, 500);
try {
  console.log('第一次開');
  let { context, page } = await open(profile);
  // 監看畫面有沒有卡住：背景在算的時候，兩次更新之間最長隔多久
  let since = performance.now();
  await page.goto(`${site.origin}/making/index.html`);
  await shot(page, '01-剛開頁');
  await page.locator('#example').click();
  await until(page, READY);
  numbers['first_ready_s'] = seconds(since);
  await page.evaluate(`(() => {
    window.longest = 0; let last = performance.now();
    const tick = () => {
      if (document.querySelector('#job').hidden) return;
      const now = performance.now(); window.longest = Math.max(window.longest, now - last); last = now;
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  })()`);
  await until(page, `document.querySelector('#job-text').textContent.includes('／')`);
  await page.locator('#open').scrollIntoViewIfNeeded();
  await shot(page, '03-計算中');
  await page.locator('#canvas canvas').waitFor({ timeout: LONG });
  numbers['first_done_s'] = seconds(since);
  numbers['longest_frame_gap_ms'] = Math.round(await page.evaluate('window.longest'));
  numbers['python_memory_bytes'] = await page.evaluate('window.pythonMemory');
  await page.waitForTimeout(1500);
  await shot(page, '04-3D');

  expect((await page.locator('#made').innerText()).includes('做好了'), '做出成品包的初稿');
  const weight = await page.locator('#weight').innerText();
  expect(
    weight.includes(` ${String(cli.grams)} 公克`),
    `總重量和指令列的一樣（${String(cli.grams)} 公克；頁面寫「${weight}」）`,
  );
  const listed = await page.locator('#parts input').count();
  expect(
    listed === cli.solid && listed > 0,
    `3D 的零件清單和指令列的零件表一樣多（${String(cli.solid)} 項；頁面 ${String(listed)} 項）`,
  );
  // 拆解圖：拉「拆開」畫面要變，拉回來要和原本一樣（搬多少是檔案裡的，頁面只是停在拉到的地方）
  const drawing = page.locator('#canvas canvas');
  /** @param {number} amount */
  const pull = async (amount) => {
    await page.evaluate(`(() => {
      const input = document.querySelector('#apart');
      input.value = '${String(amount)}';
      input.dispatchEvent(new Event('input', { bubbles: true }));
    })()`);
    await page.waitForTimeout(500);
    return drawing.screenshot();
  };
  expect(await page.locator('#apart').isVisible(), '3D 上有「拆開」可以拉');
  const together = await drawing.screenshot();
  const apart = await pull(100);
  await shot(page, '04a-拆開');
  expect(!apart.equals(together), '拉「拆開」之後，零件真的分開了');
  expect((await pull(0)).equals(together), '拉回來和原本一模一樣');
  await page.locator('[data-view="medial"]').click();
  await page.locator('#parts input[value="parts.part_vamp"]').uncheck();
  await page.waitForTimeout(500);
  await shot(page, '05-3D-內側-藏起一片');
  await page.locator('#findings-title').scrollIntoViewIfNeeded();
  await page.evaluate(`document.querySelector('#findings-title').scrollIntoView()`);
  await shot(page, '06-診斷');
  await page.evaluate(`document.querySelector('#bom-title').scrollIntoView()`);
  await shot(page, '07-零件表');
  await page.evaluate(`document.querySelector('#files-title').scrollIntoView()`);
  await shot(page, '08-下載');

  const [download] = await Promise.all([page.waitForEvent('download'), page.locator('#zip-save').click()]);
  const archive = readFileSync(await download.path());
  numbers['zip_bytes'] = archive.length;
  const names = readZip(archive)
    .map(({ name }) => name.replace(/^runner\//, ''))
    .sort();
  expect(
    names.length > 0 && names.join('\n') === cli.files.join('\n'),
    `下載的整包打得開，裡面的檔和指令列做的一樣（${String(cli.files.length)} 個；頁面 ${String(names.length)} 個）`,
  );
  expect(
    download.suggestedFilename().includes('不可直接打樣'),
    `zip 的檔名寫了不可直接打樣（${String(download.suggestedFilename())}）`,
  );
  const [pdf] = await Promise.all([page.waitForEvent('download'), page.locator('#pdf-save').click()]);
  expect(
    readFileSync(await pdf.path())
      .subarray(0, 5)
      .toString() === '%PDF-',
    '紙版 PDF 下載得到',
  );

  console.log('做不出來的情況');
  const example = JSON.parse(readFileSync(join(root, 'data', 'examples', 'runner.shoe.json'), 'utf8'));
  /** @param {string} name @param {unknown} content */
  const choose = async (name, content) => {
    const buffer = Buffer.from(typeof content === 'string' ? content : JSON.stringify(content));
    await page.locator('#file').setInputFiles({ name, mimeType: 'application/json', buffer });
    await page.locator('#trouble').waitFor({ timeout: LONG });
    await page.evaluate(`document.querySelector('#trouble').scrollIntoView()`);
    return page.locator('#trouble').innerText();
  };
  const layered = structuredClone(example);
  for (const part of Object.values(layered.parts)) part.layer = 1;
  let text = await choose('疊在一起.shoe.json', layered);
  await shot(page, '09-設計有錯誤');
  expect(text.includes('錯誤・零件') && text.includes('重疊'), '設計有錯誤時說得出是哪個零件');
  text = await choose('別的鞋楦.shoe.json', { ...example, last: { ...example.last, id: 'last_elsewhere' } });
  await shot(page, '10-鞋楦不在網站上');
  expect(text.includes('last_elsewhere') && text.includes('示範用的鞋楦'), '鞋楦不在網站上時說明原因');
  text = await choose('<img src=x onerror=alert(1)>.shoe.json', '{"format":');
  expect(text.includes('<img src=x'), '檔名當成文字顯示，不會變成網頁的標記');

  console.log('算過一次之後再算一次');
  since = performance.now();
  await page.locator('#example').click();
  await page.locator('#result').waitFor({ timeout: LONG });
  numbers['recompute_s'] = seconds(since);
  await context.close();

  console.log('第二次開（同一個使用者，檔案在瀏覽器的快取裡）');
  ({ context, page } = await open(profile));
  since = performance.now();
  await page.goto(`${site.origin}/making/index.html`);
  await page.locator('#example').click();
  await page.locator('#canvas canvas').waitFor({ timeout: LONG });
  numbers['second_done_s'] = seconds(since);
  await context.close();

  console.log('載入失敗');
  ({ context, page } = await open(mkdtempSync(join(profile, 'broken-'))));
  // 從本機送太快，載入的畫面一閃就過；先扣住最大的檔，拍完「載入中」再讓它失敗
  /** @type {() => void} */
  let release = () => undefined;
  const held = new Promise((resolve) => {
    release = () => {
      resolve(undefined);
    };
  });
  await context.route('**/scipy-*', async (route) => {
    await held;
    await route.abort();
  });
  const before = problems.length;
  await page.goto(`${site.origin}/making/index.html`);
  await page.locator('#example').click();
  await until(page, `document.querySelector('#engine-bar').value > 0.5`);
  await shot(page, '02-載入中');
  release();
  await page.locator('#retry').waitFor({ timeout: LONG });
  problems.splice(before); // 檔案被擋下的主控台訊息是這裡故意造成的
  await shot(page, '11-載入失敗');
  expect((await page.locator('#engine-text').innerText()).includes('scipy'), '載入失敗時說得出是哪個檔');
  await context.close();

  // ── 大小 ──
  const dist = join(root, 'dist');
  const files = readdirSync(dist, { recursive: true, withFileTypes: true })
    .filter((entry) => entry.isFile())
    .map((entry) => join(entry.parentPath, entry.name));
  const sized = files.map((file) => ({ file, bytes: statSync(file).size }));
  const largest = sized.reduce((a, b) => (b.bytes > a.bytes ? b : a));
  numbers['dist_bytes'] = sized.reduce((sum, { bytes }) => sum + bytes, 0);
  numbers['dist_files'] = sized.length;
  numbers['largest'] = `${largest.file.slice(dist.length + 1)} ${String(largest.bytes)}`;
  const page1 = files.filter((file) => file.startsWith(join(dist, 'making')));
  const data = page1.map((file) => readFileSync(file));
  const quality = { params: { [constants.BROTLI_PARAM_QUALITY]: 11 } };
  const sum = (/** @type {number[]} */ each) => each.reduce((a, b) => a + b, 0);
  numbers['page_bytes'] = sum(data.map((each) => each.length));
  numbers['page_brotli'] = sum(
    data.map((each) => Math.min(each.length, brotliCompressSync(each, quality).length)),
  );
  numbers['page_gzip'] = sum(data.map((each) => Math.min(each.length, gzipSync(each).length)));
  numbers['load_average_after'] = loadavg()[0];
} finally {
  clearInterval(watch);
  numbers['tab_memory_peak_bytes'] = tab;
  site.close();
  rmSync(profile, { recursive: true, force: true });
}
expect(outside.length === 0, `沒有對外連線${outside.length > 0 ? `：${outside.join('、')}` : ''}`);
writeFileSync(join(out, 'numbers.json'), `${JSON.stringify({ ...numbers, outside, problems }, null, 2)}\n`);
console.log(numbers);
for (const problem of problems) console.log(`  - ${problem}`);
process.exit(problems.length > 0 ? 1 : 0);
