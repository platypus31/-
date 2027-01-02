// 技術驗證七：在真的瀏覽器裡拖節點、描線，量速度與準確度。
//
// 執行：npx tsx spikes/s7_side_view/run.ts（先跑 photo.py 與 build.ts）
// 產出：out/browser.json、out/traced.shoe.json、out/page.png、out/tracing.png
// 用的是這台機器上裝好的 Playwright 與 Chromium。專案本身不依賴它們，所以這一步不在 CI 裡，
// 下面只宣告這裡用到的那幾個功能的型別。
/// <reference lib="dom" />
import { mkdirSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import type { ChartId, DatumLineId, Point } from '@shoemaker/model';
import type {} from './page';

interface Page {
  goto(url: string): Promise<unknown>;
  reload(): Promise<unknown>;
  /** 在頁面裡執行一個函式。參數的型別由函式自己標。 */
  evaluate<T>(run: (argument: never) => T | Promise<T>, argument?: unknown): Promise<T>;
  waitForFunction(run: () => boolean): Promise<unknown>;
  setInputFiles(selector: string, path: string): Promise<void>;
  screenshot(options: { path: string }): Promise<unknown>;
  on(event: 'pageerror', listener: (error: Error) => void): void;
  mouse: {
    move(x: number, y: number, options?: { steps: number }): Promise<void>;
    down(): Promise<void>;
    up(): Promise<void>;
    click(x: number, y: number): Promise<void>;
  };
  keyboard: { press(key: string): Promise<void> };
}
interface Browser {
  newPage(options: { viewport: { width: number; height: number } }): Promise<Page>;
  close(): Promise<void>;
}
const { chromium } = createRequire(import.meta.url)('playwright') as {
  chromium: { launch(): Promise<Browser> };
};

const here = dirname(fileURLToPath(import.meta.url));
const out = join(here, 'out');
mkdirSync(out, { recursive: true });

const round = (value: number, digits = 3) => Number(value.toPrecision(digits));
function summary(values: readonly number[]) {
  const sorted = [...values].sort((a, b) => a - b);
  const at = (ratio: number) => sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * ratio))] ?? NaN;
  return { count: sorted.length, median: round(at(0.5)), p95: round(at(0.95)), max: round(at(1)) };
}
const gaps = (times: readonly number[]) => times.slice(1).map((time, index) => time - (times[index] ?? time));
const frame = (page: Page) =>
  page.evaluate(
    () =>
      new Promise<void>((resolve) => {
        requestAnimationFrame(() => {
          resolve();
        });
      }),
  );
/** 不看修訂序號的內容：復原之後內容回到從前，序號照規則還是往上加。 */
const content = (page: Page) =>
  page.evaluate(() => JSON.stringify({ ...JSON.parse(window.__spike.text()), revision: 0 }));

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1500, height: 820 } });
const errors: string[] = [];
page.on('pageerror', (error) => errors.push(String(error)));
const started = performance.now();
await page.goto(pathToFileURL(join(out, 'index.html')).href);
await page.waitForFunction(() => window.__spike.ready);
const results: Record<string, unknown> = {
  page_ready_ms: Math.round(performance.now() - started),
  user_agent: await page.evaluate(() => navigator.userAgent),
};

// ── 一、拖一個節點要多久
// 每移一步等一個畫面，量到的畫面間隔就包含「這一步算完、畫完」花的時間。
async function drag(edges: number, mode: 'patch' | 'full', steps = 150) {
  const counts = await page.evaluate((target: number) => window.__spike.reset('busy', target), edges);
  await page.evaluate((redraw: 'patch' | 'full') => {
    window.__spike.setRedraw(redraw);
    window.__spike.setTool('move');
  }, mode);
  const before = await content(page);
  const node = await page.evaluate(() => window.__spike.pickNode('lateral'));
  const [x, y] = node.client;
  await page.mouse.move(x, y);
  await page.mouse.down();
  await frame(page);
  await page.evaluate(() => {
    window.__spike.clearTimings();
  });
  for (let k = 1; k <= steps; k++) {
    const angle = (k / steps) * Math.PI * 4;
    await page.mouse.move(x + 14 * Math.sin(angle), y + 9 * Math.sin(angle * 0.5));
    await frame(page);
  }
  const timings = await page.evaluate(() => window.__spike.timings());
  await page.mouse.up();
  const after = await page.evaluate(() => window.__spike.counts());
  const changed = (await content(page)) !== before;
  // 一次拖曳只記一步；復原之後內容和拖之前一樣
  await page.evaluate(() => {
    window.__spike.undo();
  });
  const intervals = gaps(timings.frames);
  return {
    edges: counts.edges,
    points: counts.points,
    redraw: mode,
    lines_at_node: node.incident,
    handler_ms: summary(timings.handler),
    frame_interval_ms: summary(intervals),
    frames_over_20ms: intervals.filter((value) => value > 20).length,
    moved: changed,
    history_steps_added: after.undoable,
    undo_restores_content: (await content(page)) === before,
  };
}
const drags = [];
for (const edges of [28, 200, 800]) {
  for (const mode of ['patch', 'full'] as const) drags.push(await drag(edges, mode));
}
results.drag = drags;

// ── 二、掛在基準線上的點只沿著線滑；拖到輪廓外面不會跑出楦面
{
  await page.evaluate(() => {
    window.__spike.reset('example');
    window.__spike.setRedraw('patch');
    window.__spike.setTool('move');
  });
  const before = await page.evaluate(() => window.__spike.points());
  const found = Object.entries(before).find(([, point]) => point.on === 'feather-lateral');
  if (!found) throw new Error('範例設計裡沒有掛在外側底邊線上的點');
  const [id, start] = found as [string, Extract<Point, { t: number }>];
  const [x, y] = await page.evaluate(
    (at: { line: DatumLineId; t: number }) => window.__spike.lineClient('lateral', at.line, at.t),
    { line: start.on, t: start.t },
  );
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x + 30, y - 40, { steps: 8 }); // 故意往楦面裡面斜著拖
  await page.mouse.up();
  const moved = (await page.evaluate(() => window.__spike.points()))[id];
  results.constrained_drag = {
    point: id,
    before: start,
    after: moved,
    stays_on_line: moved?.on === start.on && 't' in moved && moved.t !== start.t,
  };

  const free = await page.evaluate(() => window.__spike.pickNode('lateral'));
  await page.mouse.move(free.client[0], free.client[1]);
  await page.mouse.down();
  await page.mouse.move(free.client[0], 5, { steps: 12 }); // 一路拖到視圖最上面（輪廓外面）
  await page.mouse.up();
  const ended = (await page.evaluate(() => window.__spike.points()))[free.id];
  results.drag_off_surface = {
    point: free.id,
    after: ended,
    still_on_surface: ended !== undefined && 'at' in ended,
  };
}

// ── 三、精度提示：游標靠近鞋頭中線時要提醒換視圖
{
  await page.evaluate(() => window.__spike.reset('example'));
  const [x, y] = await page.evaluate(() => window.__spike.lineClient('lateral', 'front-center', 0.4));
  const away = await page.evaluate(() => window.__spike.lineClient('lateral', 'feather-lateral', 0.45));
  await page.mouse.move(x, y + 3);
  const near = await page.evaluate(() => window.__spike.status());
  await page.mouse.move(away[0], away[1] - 40);
  const far = await page.evaluate(() => window.__spike.status());
  results.precision_hint = {
    near_center_line: near,
    mid_side: far,
    warns_only_near_the_line: near.includes('換一個視圖') && !far.includes('換一個視圖'),
  };
}

// ── 四、墊照片描一條跨過鞋頭中線的線
// 外側：從底邊描到鞋頭中線。內側：接著從中線描到底邊（中線上那一點已經點過，不重點）。
interface Request {
  side: ChartId;
  photo: string;
  edge: string;
  clicks: number;
}
async function traceOver(kind: 'ortho' | '1500', clicks: number) {
  await page.evaluate((name: string) => {
    window.__spike.reset('blank');
    window.__spike.setPhoto('lateral', `lateral-${name}`);
    window.__spike.setPhoto('medial', `medial-${name}`);
    window.__spike.setTool('pen');
  }, kind);
  await frame(page);
  const where = (request: Request) =>
    page.evaluate((r: Request) => window.__spike.traceClicks(r.side, r.photo, r.edge, r.clicks), request);
  const lateral = await where({ side: 'lateral', photo: `lateral-${kind}`, edge: 'e_capl', clicks });
  const medial = await where({ side: 'medial', photo: `medial-${kind}`, edge: 'e_capm', clicks });
  for (const [x, y] of [...lateral, ...medial.slice(1)]) await page.mouse.click(x, y);
  if (kind === 'ortho' && clicks === 5) await page.screenshot({ path: join(out, 'tracing.png') });
  await page.keyboard.press('Enter');
  const counts = await page.evaluate(() => window.__spike.counts());
  const off = await page.evaluate(() => window.__spike.compare(['e_capl', 'e_capm']));
  const points = await page.evaluate(() => window.__spike.points());
  return {
    photo: kind,
    clicks_per_side: clicks,
    status: await page.evaluate(() => window.__spike.status()),
    edges: counts.edges,
    points: counts.points,
    undo_steps: counts.undoable,
    snapped_points: Object.values(points).filter((point) => 't' in point),
    off_line_mm: { mean: round(off.mean), p90: round(off.p90), max: round(off.max) },
    uncovered_mm: round(off.uncovered),
  };
}
const traces = [];
for (const kind of ['1500', 'ortho'] as const) {
  for (const clicks of [3, 5]) traces.push(await traceOver(kind, clicks));
}
results.trace = traces;

// ── 五、存檔，重新載入頁面，再開：內容一個字都不差，線還在原來的地方
const saved = await page.evaluate(() => window.__spike.text());
writeFileSync(join(out, 'traced.shoe.json'), saved);
await page.screenshot({ path: join(out, 'page.png') });
await page.reload();
await page.waitForFunction(() => window.__spike.ready);
const reopened = await page.evaluate((text: string) => {
  window.__spike.load(text);
  return window.__spike.text();
}, saved);
results.save_and_reopen = {
  bytes: saved.length,
  identical_after_reopen: reopened === saved,
  off_line_after_reopen_mm: round(
    (await page.evaluate(() => window.__spike.compare(['e_capl', 'e_capm']))).max,
  ),
};

// ── 六、墊自己選的照片：選檔，在照片上點鞋頭尖與後跟底。對好之後要和用記錄好的對位點直接放的一樣
{
  await page.evaluate(() => window.__spike.reset('blank'));
  await page.setInputFiles('#photo-lateral', join(out, 'photos', 'lateral-ortho.png'));
  await page.waitForFunction(() => window.__spike.status().startsWith('對位'));
  const anchors = await page.evaluate(() => window.__spike.photoAnchors('lateral-ortho'));
  for (const pixel of [anchors.toe, anchors.heel]) {
    const [x, y] = await page.evaluate(
      (at: [number, number]) => window.__spike.photoToClient('lateral', at),
      pixel,
    );
    await page.mouse.click(x, y);
  }
  const line = () => page.evaluate(() => window.__spike.traceClicks('lateral', 'lateral-ortho', 'e_capl', 9));
  const byHand = await line();
  await page.evaluate(() => {
    window.__spike.setPhoto('lateral', 'lateral-ortho');
  });
  const direct = await line();
  results.own_photo = {
    status: await page.evaluate(() => window.__spike.status()),
    difference_px_max: round(
      Math.max(
        ...byHand.map(([x, y], index) =>
          Math.hypot(x - (direct[index]?.[0] ?? NaN), y - (direct[index]?.[1] ?? NaN)),
        ),
      ),
    ),
    screen_px_per_mm: round(
      await page.evaluate(() => {
        const [a, b] = [
          window.__spike.toClient('lateral', [0, 0]),
          window.__spike.toClient('lateral', [100, 0]),
        ];
        return Math.hypot(b[0] - a[0], b[1] - a[1]) / 100;
      }),
    ),
  };
}

// ── 七、描完的線可以復原：現在是一條邊一步
{
  await page.evaluate(() => {
    window.__spike.reset('blank');
    window.__spike.setTool('pen');
  });
  const a = await page.evaluate(() => window.__spike.lineClient('lateral', 'feather-lateral', 0.5));
  const b = await page.evaluate(() => window.__spike.lineClient('lateral', 'front-center', 0.5));
  await page.mouse.click(a[0], a[1]);
  await page.mouse.click((a[0] + b[0]) / 2, (a[1] + b[1]) / 2);
  await page.mouse.click(b[0], b[1]);
  await page.keyboard.press('Enter');
  const made = await page.evaluate(() => window.__spike.counts());
  await page.keyboard.press('Control+z');
  await page.keyboard.press('Control+z');
  results.pen_undo = { made, after_two_undos: await page.evaluate(() => window.__spike.counts()) };
}

results.page_errors = errors;
writeFileSync(join(out, 'browser.json'), JSON.stringify(results, null, 1) + '\n');
await browser.close();
console.log(JSON.stringify(results, null, 1));
