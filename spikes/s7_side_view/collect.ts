// 技術驗證七：從頭跑一遍，把結果整理成 results.json。
//
// 執行：uv sync --locked --group spikes && npx tsx spikes/s7_side_view/collect.ts（約一分鐘）
// 步驟：做示範照片 → 量側面圖的覆蓋與精度 → 量描線的準確度 → 打包編輯頁 → 在瀏覽器裡拖節點與描線 → 用 Python 檢查存出來的檔
import { execFileSync } from 'node:child_process';
import { copyFileSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, '..', '..');
const last = join('data', 'lasts', 'demo-a');
const design = join('spikes', 's2_last_charts', 'example.shoe.json');
const local = (name: string) => relative(root, join(here, name));

function run(command: string, args: readonly string[]): string {
  console.error(`> ${command} ${args.join(' ')}`);
  return execFileSync(command, args, { cwd: root, encoding: 'utf8', maxBuffer: 64 * 1024 * 1024 });
}
const script = (name: string, ...args: string[]) => run('npx', ['tsx', local(name), ...args]);
const readJson = (path: string): unknown => JSON.parse(readFileSync(path, 'utf8'));

run('uv', ['run', '--no-sync', 'python', '-m', 'spikes.s7_side_view.photo']);
const measure = JSON.parse(script('measure.ts', last, design)) as unknown;
const trace = JSON.parse(
  script('trace.ts', last, design, local(join('out', 'photos', 'photos.json'))),
) as unknown;
script('build.ts', last);
script('run.ts');
interface Spread {
  median: number;
  p95: number;
  max: number;
}
interface Browser {
  drag: {
    edges: number;
    redraw: string;
    handler_ms: Spread;
    frame_interval_ms: Spread;
    undo_restores_content: boolean;
  }[];
  trace: { photo: string; clicks_per_side: number; edges: number; off_line_mm: { max: number } }[];
  save_and_reopen: { identical_after_reopen: boolean };
  own_photo: { difference_px_max: number };
  page_errors: string[];
}
const browser = readJson(join(here, 'out', 'browser.json')) as Browser;
copyFileSync(join(here, 'out', 'tracing.png'), join(here, 'tracing.png'));

let check: { passed: boolean; output: string };
try {
  const output = run('uv', [
    ...['run', '--no-sync', 'shoemaker', 'shoe', 'check', '--last', last],
    local(join('out', 'traced.shoe.json')),
  ]);
  check = { passed: true, output: output.trim() };
} catch (error) {
  check = { passed: false, output: String((error as { stdout?: unknown }).stdout ?? error).trim() };
}

// 路線圖上的標準
const busy = browser.drag.find((entry) => entry.edges === 200 && entry.redraw === 'patch');
const whole = browser.drag.find((entry) => entry.edges === 200 && entry.redraw === 'full');
const traced = browser.trace.find((entry) => entry.photo === 'ortho' && entry.clicks_per_side === 5);
if (!busy || !whole || !traced) throw new Error('瀏覽器的結果不完整');
const verdict = {
  drag_200_edges_within_16ms: {
    passed: busy.handler_ms.max <= 16 && busy.frame_interval_ms.p95 <= 20,
    handler_ms: busy.handler_ms,
    frame_interval_ms: busy.frame_interval_ms,
    note: '只重畫被拖到的線。整張重畫的話過不了，數字在 whole_redraw',
    whole_redraw: { handler_ms: whole.handler_ms, frame_interval_ms: whole.frame_interval_ms },
  },
  trace_across_the_toe_center_line: {
    passed: traced.edges > 0 && browser.save_and_reopen.identical_after_reopen && check.passed,
    edges: traced.edges,
    off_line_max_mm: traced.off_line_mm.max,
    reopened_identical: browser.save_and_reopen.identical_after_reopen,
    python_check: check,
  },
  own_photo_aligns_with_two_clicks: {
    passed: browser.own_photo.difference_px_max <= 1,
    ...browser.own_photo,
  },
  no_page_errors: { passed: browser.page_errors.length === 0 },
};
const passed = Object.values(verdict).every((entry) => entry.passed);
writeFileSync(
  join(here, 'results.json'),
  JSON.stringify({ spike: 's7_side_view', last, design, passed, verdict, measure, trace, browser }, null, 1) +
    '\n',
);
console.log(passed ? '驗證七：通過' : '驗證七：沒過');
console.log(JSON.stringify(verdict, null, 1));
if (!passed) process.exitCode = 1;
