// 技術驗證十一：把四張測試圖各匯入一次、量、比較各種做法，寫出 results.json 與結果頁要用的疊圖。
//
//   uv run --no-sync python -m spikes.s11_drawing_import.make   # 先產生測試圖與標準答案（out/）
//   npx tsx spikes/s11_drawing_import/collect.ts
//
// 結果檔不手寫：數字要改，改程式或測試圖再重跑。
import { execFileSync } from 'node:child_process';
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import type { Cubic, Vec2 } from '@shoemaker/geom';
import type { Drawing, Node } from './drawing';
import { context, DRAWINGS, HERE, OUT, readJson, readLast, readTruthShoe, ROOT } from './load';
import {
  measure,
  type ClassName,
  type Language,
  type Measured,
  type Spread,
  type TruthFile,
} from './measure';
import { readOutline } from './outline';
import { importDrawing, type ImportResult } from './pipeline';
import { overlay, report, type ImportReport } from './report';
import { edgeSamples, partEdges } from './sample';
import { DEFAULT_SETTINGS, withSettings, type ImportSettings, type OutlineStep } from './settings';
import { decodeName, parseColor, parsePath, parseTransform, readSvg } from './svg';
import { at, need, quantile, round } from './util';

const truth = readJson(join(OUT, 'truth.json')) as TruthFile;
const truthShoe = readTruthShoe();
const last = readLast();

interface Variant {
  readonly key: string;
  readonly label: string;
  readonly file: string;
  readonly language: Language;
  readonly anyEdge?: boolean;
}

const VARIANTS: readonly Variant[] = [
  { key: 'on-template', label: '甲 畫在範本上', file: 'on-template.svg', language: 'zh' },
  { key: 'free-scale', label: '乙 自由比例的舊圖', file: 'free-scale.svg', language: 'en' },
  { key: 'three-views', label: '丙 三面圖', file: 'three-views.svg', language: 'zh' },
  {
    key: 'visible-only',
    label: '丁 只畫看得到的部分',
    file: 'visible-only.svg',
    language: 'zh',
    anyEdge: true,
  },
];

interface Run {
  readonly result: ImportResult;
  readonly measured: Measured;
  readonly report: ImportReport;
  readonly readMs: number;
}

function run(
  variant: Variant,
  settings: ImportSettings = DEFAULT_SETTINGS,
  change?: (drawing: Drawing) => Drawing,
): Run {
  const text = readFileSync(join(DRAWINGS, variant.file), 'utf8');
  const started = performance.now();
  const read = readSvg(text);
  const readMs = performance.now() - started;
  const result = importDrawing(change ? change(read) : read, context(settings));
  const measured = measure(result, truthShoe, truth, last, {
    language: variant.language,
    ...(variant.anyEdge ? { anyEdge: true } : {}),
  });
  return { result, measured, report: report(result, last), readMs };
}

function counts(items: readonly { kind: string }[]): Record<string, number> {
  const found: Record<string, number> = {};
  for (const item of items) found[item.kind] = (found[item.kind] ?? 0) + 1;
  return found;
}

/** 量測結果裡寫進結果檔的部分（不含那一大串點）。 */
function numbers(measured: Measured) {
  const { zones, facingByPart, ...rest } = measured;
  const worst = Object.entries(facingByPart)
    .sort((a, b) => b[1].p95 - a[1].p95)
    .slice(0, 3)
    .map(([part, spread]) => ({ part, ...spread }));
  return { ...rest, worst_parts_facing: worst, unfaithful_share: zones.share };
}

function brief(measured: Measured) {
  return {
    facing: measured.error.facing,
    oblique: measured.error.oblique,
    unfaithful: measured.error.unfaithful,
    parts_imported: measured.parts.imported,
    parts_matched: measured.parts.matched,
    crossing_closed: measured.parts.crossingClosed,
    stitch_rows_matched: measured.stitching.matched,
    eyelets: measured.eyelets.imported,
    eyelet_offset_p95: measured.eyelets.offset.p95,
  };
}

const ZONE_CELL = 2;

/** 匯入報告標出來的不準區段占到的格子（每格 2 公釐，連旁邊一圈）。 */
function zoneCells(entry: Run): Set<string> {
  const cells = new Set<string>();
  for (const zone of entry.report.unfaithful.zones) {
    for (const point of zone.points) {
      const base = point.map((value) => Math.floor(value / ZONE_CELL));
      for (let i = -1; i <= 1; i++) {
        for (let j = -1; j <= 1; j++) {
          for (let k = -1; k <= 1; k++)
            cells.add(`${String(at(base, 0) + i)}/${String(at(base, 1) + j)}/${String(at(base, 2) + k)}`);
        }
      }
    }
  }
  return cells;
}

/** 匯入的線上每一個「超過 3 倍」的取樣點，是不是都在匯入報告標的區段裡。 */
function zoneCoverage(entry: Run): { flagged: number; covered: number; share: number } {
  const cells = zoneCells(entry);
  const points = entry.measured.zones.points;
  const covered = points.filter((point) =>
    cells.has(point.map((value) => String(Math.floor(value / ZONE_CELL))).join('/')),
  ).length;
  return { flagged: points.length, covered, share: round(points.length > 0 ? covered / points.length : 1) };
}

/** 原來的設計裡真的不準的位置（超過 3 倍），匯入報告標到幾成。報告的區段算到 2 到 4 公釐之內。 */
function truthCoverage(entry: Run): { flagged: number; covered: number; share: number } {
  const cells = zoneCells(entry);
  let flagged = 0;
  let covered = 0;
  for (const id of Object.keys(truthShoe.parts)) {
    for (const edge of partEdges(truthShoe, id)) {
      for (const sample of edgeSamples(last, truthShoe, edge).samples) {
        if (sample.stretch <= entry.result.settings.multiView.stretch) continue;
        flagged++;
        if (cells.has(sample.xyz.map((value) => String(Math.floor(value / ZONE_CELL))).join('/'))) covered++;
      }
    }
  }
  return { flagged, covered, share: round(flagged > 0 ? covered / flagged : 1) };
}

/**
 * 對位之後，圖上每個節點離它該在的位置多遠（視圖上的公釐），一個視圖一組。
 * 標準答案是甲：同一個節點（同一個視圖的第幾個零件的第幾個節點）用範本記號對出來的位置。
 */
function viewErrors(entry: Run, exact: Run): Record<string, Spread | null> {
  const found: Record<string, Spread | null> = {};
  for (const { drawn, mapping } of entry.result.views) {
    const other = exact.result.views.find((view) => view.drawn.view === drawn.view);
    if (other?.drawn.parts.length !== drawn.parts.length) {
      found[drawn.view] = null;
      continue;
    }
    const distances: number[] = [];
    drawn.parts.forEach((part, index) => {
      const same = at(other.drawn.parts, index);
      if (same.outer.segments.length !== part.outer.segments.length) return;
      part.outer.segments.forEach((segment, k) => {
        const here = mapping.toView(segment[0]);
        const there = other.mapping.toView(at(same.outer.segments, k)[0]);
        distances.push(Math.hypot(here[0] - there[0], here[1] - there[1]));
      });
    });
    found[drawn.view] = spread(distances);
  }
  return found;
}

function spread(values: readonly number[]): Spread {
  return {
    count: values.length,
    median: round(quantile(values, 0.5)),
    p95: round(quantile(values, 0.95)),
    max: round(Math.max(0, ...values)),
  };
}

/** 模擬手畫的精度：每個控制點對到一個格子上。用來看「側面圖不準的地方換成俯視圖的位置」有沒有用。 */
function roughen(drawing: Drawing, grid: number): Drawing {
  const snap = (point: Vec2): Vec2 => [
    Math.round(point[0] / grid) * grid,
    Math.round(point[1] / grid) * grid,
  ];
  const walk = (node: Node): Node =>
    node.kind === 'layer'
      ? { ...node, children: node.children.map(walk) }
      : {
          ...node,
          loops: node.loops.map((loop) => ({
            ...loop,
            segments: loop.segments.map((segment): Cubic => [
              snap(segment[0]),
              snap(segment[1]),
              snap(segment[2]),
              snap(segment[3]),
            ]),
          })),
        };
  return { ...drawing, layers: drawing.layers.map(walk) };
}

function check(
  name: string,
  passed: boolean,
  detail = '',
): { name: string; passed: boolean; detail: string } {
  return { name, passed, detail };
}

/** 讀 SVG 的小測試：路徑指令、變形、樣式的寫法、圖層名稱的解碼、防呆。 */
function svgChecks() {
  const found: ReturnType<typeof check>[] = [];
  const close = (a: number, b: number) => Math.abs(a - b) < 1e-6;
  const relative = at(parsePath('m10,10 l10,0 0,10 h-10 z'), 0);
  const absolute = at(parsePath('M10,10 L20,10 L20,20 H10 Z'), 0);
  found.push(
    check(
      '相對與絕對的指令畫出同一個形狀',
      relative.segments.length === absolute.segments.length &&
        relative.segments.every((segment, index) =>
          segment.every((point, k) => close(point[0], at(at(absolute.segments, index), k)[0])),
        ),
    ),
  );
  const smooth = at(parsePath('M0,0 C10,0 20,10 20,20 S30,40 40,40'), 0);
  found.push(
    check(
      'S 指令的第一個控制點是上一段的鏡射',
      close(at(smooth.segments, 1)[1][0], 20) && close(at(smooth.segments, 1)[1][1], 30),
    ),
  );
  const quadratic = at(parsePath('M0,0 Q10,10 20,0 T40,0'), 0);
  found.push(
    check(
      'Q 與 T 換成三次貝茲',
      quadratic.segments.length === 2 && close(at(quadratic.segments, 1)[3][0], 40),
    ),
  );
  const arc = at(parsePath('M10,0 A10,10 0 0 1 -10,0 A10,10 0 0 1 10,0 Z'), 0);
  const radii = arc.segments.map((segment) => Math.hypot(segment[3][0], segment[3][1]));
  found.push(
    check('圓弧換成三次貝茲，端點都在圓上', arc.closed && radii.every((radius) => close(radius, 10))),
  );
  const compact = at(parsePath('M1.5.5-2,3e1L.5-.5'), 0);
  found.push(
    check(
      '數字黏在一起的寫法（1.5.5-2,3e1）',
      close(compact.segments[0]?.[0][1] ?? NaN, 0.5) &&
        close(compact.segments[0]?.[3][0] ?? NaN, -2) &&
        close(compact.segments[0]?.[3][1] ?? NaN, 30) &&
        close(compact.segments[1]?.[3][1] ?? NaN, -0.5),
    ),
  );
  const matrix = parseTransform('translate(10 20) rotate(90) scale(2)');
  found.push(
    check(
      '變形依序套用（先寫的在外層）',
      matrix !== null && close(matrix[4], 10) && close(matrix[5], 20) && close(matrix[1], 2),
    ),
  );
  found.push(
    check(
      '顏色的三種寫法',
      parseColor('#fa0') === '#ffaa00' &&
        parseColor('rgb(255, 170, 0)') === '#ffaa00' &&
        parseColor('none') === null,
    ),
  );
  const known = new Set(['Upper_x5F_parts', 'Upper_x5F_parts_1_', '鞋面', '鞋面-2']);
  found.push(
    check(
      '圖層名稱的解碼（兩種轉存方式）',
      decodeName('Upper_x5F_parts_1_', undefined, known) === 'Upper_parts' &&
        decodeName('Lateral_x20_view', undefined, known) === 'Lateral view' &&
        decodeName('Heel_Overlay', undefined, known) === 'Heel Overlay' &&
        decodeName('鞋面-2', undefined, known) === '鞋面' &&
        decodeName('a', '鞋口／鞋領', known) === '鞋口／鞋領',
    ),
  );
  const styles = readSvg(
    '<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100"><style>.a{fill:#112233;stroke:#445566;stroke-width:2}</style>' +
      '<g id="L"><rect class="a" width="10" height="10"/><rect style="fill:#112233;stroke:#445566;stroke-width:2" width="10" height="10"/>' +
      '<rect fill="#112233" stroke="#445566" stroke-width="2" width="10" height="10"/></g></svg>',
  );
  const layer = styles.layers[0];
  const shapes = layer?.kind === 'layer' ? layer.children.filter((child) => child.kind === 'shape') : [];
  found.push(
    check(
      '樣式的三種寫法（class、style、屬性）讀出來一樣',
      shapes.length === 3 &&
        shapes.every(
          (shape) =>
            shape.fill === '#112233' &&
            shape.stroke?.color === '#445566' &&
            close(shape.stroke.width, (2 * 25.4) / 72),
        ),
    ),
  );
  const units = readSvg(
    '<svg xmlns="http://www.w3.org/2000/svg" width="210mm" height="100mm" viewBox="0 0 2100 1000"><rect width="1000" height="10"/></svg>',
  );
  const wide = units.layers[0];
  const span =
    wide?.kind === 'shape'
      ? Math.max(...wide.loops.flatMap((loop) => loop.segments.map((segment) => segment[3][0])))
      : NaN;
  found.push(
    check('寬高有單位、另有 viewBox 時照比例換成公釐', close(units.artboard.width, 210) && close(span, 100)),
  );
  const hostile = readSvg(
    '<?xml version="1.0"?><!DOCTYPE svg [<!ENTITY x SYSTEM "file:///etc/hostname"><!ENTITY big "aaaaaaaaaa">]>' +
      '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="10" height="10">' +
      '<image xlink:href="http://example.invalid/a.png" width="5" height="5"/><use xlink:href="other.svg#a"/><text>&x;&big;</text></svg>',
  );
  const kinds = new Set(hostile.unhandled.map((item) => item.kind));
  found.push(
    check(
      '外部實體、外部連結、內嵌影像不解析，列在「沒處理的東西」',
      hostile.layers.length === 0 && kinds.has('image') && kinds.has('symbol') && kinds.has('text'),
    ),
  );
  let refused = false;
  try {
    readSvg('<svg xmlns="http://www.w3.org/2000/svg">' + ' '.repeat(2000) + '</svg>', { maxLength: 1000 });
  } catch {
    refused = true;
  }
  found.push(check('超過大小上限的檔不讀', refused));
  return found;
}

function stageCounts(drawing: Drawing): { shapes: number; points: number } {
  let [shapes, points] = [0, 0];
  const walk = (node: Node) => {
    if (node.kind === 'layer') node.children.forEach(walk);
    else {
      shapes += 1;
      points += node.loops.reduce((sum, loop) => sum + loop.segments.length * 4, 0);
    }
  };
  drawing.layers.forEach(walk);
  return { shapes, points };
}

// ── 跑 ────────────────────────────────────────────────────────────────────────

const runs = new Map<string, Run>();
for (const variant of VARIANTS) {
  // 時間量三次取中間那一次（第一次包含載入鞋楦）
  const times: number[] = [];
  let entry = run(variant);
  for (let pass = 0; pass < 3; pass++) {
    const started = performance.now();
    entry = run(variant);
    times.push(performance.now() - started);
  }
  runs.set(variant.key, entry);
  console.log(
    `${variant.label}：${quantile(times, 0.5).toFixed(0)} 毫秒，零件 ${String(entry.measured.parts.imported)} 個`,
  );
  (entry as { totalMs?: number }).totalMs = quantile(times, 0.5);
}
const get = (key: string) => need(runs.get(key), key);
const totalMs = (key: string) => (get(key) as { totalMs?: number }).totalMs ?? NaN;

// 對位方法的比較（乙）
const free = need(VARIANTS[1], '乙');
const template = need(VARIANTS[0], '甲');
const STEP_SETS: readonly (readonly OutlineStep[])[] = [
  ['two-point'],
  ['two-point', 'affine'],
  ['two-point', 'scale'],
  ['two-point', 'affine', 'contour'],
  ['two-point', 'scale', 'contour'],
];
const registration: Record<string, unknown>[] = STEP_SETS.map((steps) => ({
  method: `outline: ${steps.join(' + ')}`,
  drawing: free.file,
  ...(() => {
    const entry = run(free, withSettings({ registration: { outline: { steps } } }));
    return { ...brief(entry.measured), view_error_mm: viewErrors(entry, get('on-template')) };
  })(),
}));
// 人工給兩組對應點：拿甲的圖，用記號解出來的對應挑兩個點當成「人工點的」
{
  const exact = get('on-template').result;
  const points: Record<string, { from: [Vec2, Vec2]; to: [Vec2, Vec2] }> = {};
  for (const { drawn, mapping } of exact.views) {
    const box = last.target(drawn.view as 'lateral', 120).box;
    points[drawn.view] = {
      from: [mapping.toDrawing(box.low), mapping.toDrawing(box.high)],
      to: [box.low, box.high],
    };
  }
  registration.unshift(
    { method: 'marks（範本的對位記號）', drawing: template.file, ...brief(get('on-template').measured) },
    {
      method: 'points（設定裡給兩組對應點）',
      drawing: template.file,
      ...brief(run(template, withSettings({ registration: { order: ['points'], points } })).measured),
    },
    {
      method: 'outline: two-point + scale + contour（把甲當成沒有記號的圖）',
      drawing: template.file,
      ...brief(run(template, withSettings({ registration: { order: ['outline'] } })).measured),
    },
  );
}
console.log('對位方法比完了');

// 彎曲的幅度 × 相信輪廓的距離
const sweep: Record<string, unknown>[] = [];
for (const [bend, file] of [
  [0, 'free-scale-bend0.svg'],
  [1, 'free-scale-bend1.svg'],
  [2, 'free-scale.svg'],
  [4, 'free-scale-bend4.svg'],
] as const) {
  for (const trust of [3, 8, 12]) {
    const entry = run({ ...free, file }, withSettings({ registration: { outline: { trust } } }));
    sweep.push({
      bend_mm: bend,
      trust_mm: trust,
      ...brief(entry.measured),
      has_errors: entry.result.hasErrors,
      view_error_mm: viewErrors(entry, get('on-template')),
    });
  }
}
console.log('彎曲幅度掃完了');

// 多個視圖
const single = withSettings({ multiView: { enabled: false } });
const swapping = withSettings({ multiView: { replace: true } });
const rough = (drawing: Drawing) => roughen(drawing, 0.5);
/** 每個控制點對到幾公釐的格子上（0 是原樣），模擬畫得沒那麼準的圖。各個視圖各自偏各自的。 */
const GRIDS = [0, 0.25, 0.5, 1];
const MODES = [
  ['side_only', single],
  ['with_top_and_back', DEFAULT_SETTINGS],
  ['with_replacement', swapping],
] as const;
const precision: Record<string, unknown>[] = [];
for (const grid of GRIDS) {
  for (const [mode, settings] of MODES) {
    const entry = run(template, settings, grid > 0 ? (drawing) => roughen(drawing, grid) : undefined);
    precision.push({
      grid_mm: grid,
      mode,
      ...brief(entry.measured),
      inset_worst_mm: entry.measured.stitching.insetWorst,
    });
  }
}
const views = {
  how_to_read: {
    side_only: '只用兩張側面圖',
    with_top_and_back:
      '預設：俯視與後視用來判斷零件在中線上蓋住哪一段、修正貼著中線那一段的兩端、補上側面圖畫不出來的零件',
    with_replacement: '再加上：側面圖不準的地方（超過 3 倍）換成俯視或後視上同名零件最近的線',
    grid_mm: '每個控制點對到幾公釐的格子上（0 是原樣），模擬畫得沒那麼準、各個視圖不完全一致的圖',
  },
  on_template_by_drawing_precision: precision,
  free_scale: {
    side_only: brief(run(free, single).measured),
    with_top_and_back: brief(get('free-scale').measured),
  },
  stats: Object.fromEntries(
    VARIANTS.map((variant) => [variant.key, get(variant.key).result.placement.stats]),
  ),
};
// 「離基準線多近算在線上」對畫在範本上的圖的影響
const snapping: Record<string, unknown>[] = [];
for (const precise of [true, false]) {
  for (const snapExact of [0.15, 0.3, 0.5]) {
    const entry = run(template, withSettings({ placement: { snapExact } }), precise ? undefined : rough);
    snapping.push({
      drawing: precise ? '原樣' : '控制點對到 0.5 公釐的格子',
      snap_exact_mm: snapExact,
      ...brief(entry.measured),
      inset_worst_mm: entry.measured.stitching.insetWorst,
    });
  }
}
console.log('多個視圖比完了');

// 第二種來源：同一張圖存成貝茲清單的 JSON，從第二段開始走同一條路
const second = (() => {
  const fromSvg = get('on-template').result;
  const drawing = readOutline(readJson(join(DRAWINGS, 'on-template.outline.json')));
  const fromJson = importDrawing(drawing, context());
  const [a, b] = [fromSvg.emitted.shoe, fromJson.emitted.shoe];
  let far = 0;
  for (const [id, point] of Object.entries(a.points)) {
    const other = b.points[id];
    if (other?.on !== point.on) {
      far = Infinity;
      continue;
    }
    if ('at' in point && 'at' in other)
      far = Math.max(far, Math.hypot(point.at[0] - other.at[0], point.at[1] - other.at[1]));
    else if ('t' in point && 't' in other) far = Math.max(far, Math.abs(point.t - other.t) * 300);
  }
  const shape = (shoe: typeof a) =>
    JSON.stringify({
      edges: Object.entries(shoe.edges).map(([id, edge]) => [id, edge.on, edge.from, edge.to]),
      parts: Object.entries(shoe.parts).map(([id, part]) => [
        id,
        part.code,
        part.name,
        part.layer,
        part.boundary,
      ]),
      details: Object.entries(shoe.details).map(([id, detail]) => [id, detail.kind, detail.part]),
      colors: shoe.colorways,
    });
  return {
    source: { svg: fromSvg.drawing.source, json: drawing.source },
    stage1: { svg: stageCounts(fromSvg.drawing), json: stageCounts(drawing) },
    same_structure: shape(a) === shape(b),
    point_difference_max_mm: round(far),
    json: brief(measure(fromJson, truthShoe, truth, last, { language: 'zh' })),
    code_changed_after_stage_1: false,
  };
})();

// 名稱對不上的時候：把設定裡的別名拿掉
const noAlias = run(template, { ...DEFAULT_SETTINGS, parts: { ...DEFAULT_SETTINGS.parts, aliases: {} } });

// 疊圖與匯入報告（out/ 不進版本庫；結果頁用的圖由 shots.ts 轉成 PNG）
const folder = join(OUT, 'import');
mkdirSync(folder, { recursive: true });
for (const variant of VARIANTS) {
  const entry = get(variant.key);
  writeFileSync(
    join(folder, `${variant.key}.overlay.svg`),
    overlay(entry.result, last, { title: variant.label }),
  );
  writeFileSync(
    join(folder, `${variant.key}.shoe.json`),
    `${JSON.stringify(entry.result.emitted.shoe, null, 1)}\n`,
  );
  const { unfaithful, ...rest } = entry.report;
  const zones = unfaithful.zones.map((zone) => ({
    part: zone.part,
    side: zone.side,
    kind: zone.kind,
    length: zone.length,
  }));
  writeFileSync(
    join(folder, `${variant.key}.report.json`),
    `${JSON.stringify({ ...rest, unfaithful: { ...unfaithful, zones } }, null, 1)}\n`,
  );
}

// 另一種語言也檢查一次：Python 那一邊讀得進去，而且對著鞋楦檢查沒有錯誤
const python = Object.fromEntries(
  VARIANTS.map((variant) => {
    const file = join('spikes', 's11_drawing_import', 'out', 'import', `${variant.key}.shoe.json`);
    try {
      const output = execFileSync(
        'uv',
        ['run', '--no-sync', 'shoemaker', 'shoe', 'check', '--last', 'data/lasts/demo-c', file],
        {
          cwd: ROOT,
          encoding: 'utf8',
          stdio: ['ignore', 'pipe', 'ignore'],
        },
      );
      return [variant.key, { passed: true, output: output.trim() }];
    } catch (error) {
      return [
        variant.key,
        { passed: false, output: String((error as { stdout?: unknown }).stdout ?? error).trim() },
      ];
    }
  }),
);
console.log('Python 那一邊檢查完了');

// ── 判定 ──────────────────────────────────────────────────────────────────────

type Verdict = 'pass' | 'fail' | 'conditional';
interface Criterion {
  readonly what: string;
  readonly standard: string;
  readonly verdict: Verdict;
  readonly numbers: Record<string, unknown>;
  readonly note: string;
}
const a = get('on-template');
const b = get('free-scale');
const c = get('three-views');
const d = get('visible-only');
const partsOk = (entry: Run) => {
  const parts = entry.measured.parts;
  return (
    parts.imported === parts.expected &&
    parts.matched === parts.expected &&
    parts.codes === parts.expected &&
    parts.colors === parts.expected &&
    parts.orderKept === parts.orderPairs &&
    parts.crossingClosed === parts.crossing &&
    !entry.result.hasErrors
  );
};
const detailsOk = (entry: Run) => {
  const { stitching, eyelets } = entry.measured;
  return (
    stitching.matched === stitching.expected &&
    stitching.imported === stitching.expected &&
    stitching.insetWorst <= 0.3 &&
    eyelets.imported === eyelets.expected
  );
};
const detailNumbers = (entry: Run) => ({
  stitch_rows: `${String(entry.measured.stitching.matched)}/${String(entry.measured.stitching.expected)}（匯入 ${String(entry.measured.stitching.imported)} 道）`,
  inset_worst_mm: entry.measured.stitching.insetWorst,
  eyelets: `${String(entry.measured.eyelets.imported)}/${String(entry.measured.eyelets.expected)}`,
  eyelet_offset_mm: entry.measured.eyelets.offset,
  eyelet_row_drift_mm: entry.measured.eyelets.drift,
  details_written: entry.report.details.written,
});
const partNumbers = (entry: Run) => ({
  ...entry.measured.parts,
  has_errors: entry.result.hasErrors,
  diagnostics: entry.report.diagnostics,
});
const coverage = Object.fromEntries(VARIANTS.map((variant) => [variant.key, zoneCoverage(get(variant.key))]));
const areas = d.measured.areas.map((area) => ({
  ...area,
  lost_share: round(area.whole > 0 ? 1 - area.imported / area.whole : 0),
}));
const lostParts = new Set(areas.filter((area) => area.lost_share > 0.02).map((area) => area.part));
const whole = areas.reduce((sum, area) => sum + area.whole, 0);
const kept = areas.reduce((sum, area) => sum + area.imported, 0);
const slowest = Math.max(...VARIANTS.map((variant) => totalMs(variant.key)));
const bendAt = (bend: number, trust: number) =>
  sweep.find((entry) => entry.bend_mm === bend && entry.trust_mm === trust) as { facing: Spread } | undefined;

const criteria: Record<string, Criterion> = {
  on_template_position: {
    what: '甲（範本上的圖）',
    standard: '正對視圖的區域，線離原位不超過 0.5 mm',
    verdict: a.measured.error.facing.max <= 0.5 && a.measured.missing.facing.max <= 0.5 ? 'pass' : 'fail',
    numbers: { imported_to_original: a.measured.error, original_to_imported: a.measured.missing },
    note: '兩個方向都量：匯入的線到原來的線、原來的線到匯入的線（後者量得出少了一段）',
  },
  free_scale_position: {
    what: '乙（自動對位的舊圖）',
    standard: '正對視圖的區域，中位數不超過 2 mm、九成五不超過 5 mm',
    verdict:
      b.measured.error.facing.median <= 2 && b.measured.error.facing.p95 <= 5
        ? (bendAt(4, 8)?.facing.p95 ?? 0) <= 5 && (bendAt(2, 3)?.facing.p95 ?? 0) <= 5
          ? 'pass'
          : 'conditional'
        : 'fail',
    numbers: {
      imported_to_original: b.measured.error,
      by_side: b.measured.facingBySide,
      node_error_in_view_mm: viewErrors(b, a),
      sweep,
    },
    note: '照原標準的數字在 imported_to_original（線到線的距離）。條件有三個：圖只差比例、旋轉與 2 公釐以內的平滑彎曲；「相信輪廓的距離」用 8 公釐（照這張測試圖調出來的），彎到 4 公釐或用原來的 3 公釐就過不了，數字在 sweep；線到線的距離量不到「沿著線滑動」，節點本身在視圖上偏多少另外列在 node_error_in_view_mm，那個數字的中位數在外側圖超過 2 公釐',
  },
  parts: {
    what: '零件',
    standard: '數量、名稱、疊合順序、顏色全部還原；跨中線的零件封口；設計檔沒有「錯誤」等級的診斷',
    verdict: partsOk(a) && partsOk(c) ? (partsOk(b) ? 'pass' : 'conditional') : 'fail',
    numbers: {
      on_template: partNumbers(a),
      free_scale: partNumbers(b),
      three_views: partNumbers(c),
      visible_only: partNumbers(d),
    },
    note: '丁（只畫看得到的）不在這一項裡：下層零件被切成好幾塊，數量本來就還原不了，見 visible_only_area',
  },
  details: {
    what: '細節',
    standard: '車線的道數與離邊距離（差 0.3 mm 內）、鞋眼的個數還原',
    verdict: detailsOk(a) ? (detailsOk(b) && detailsOk(c) ? 'pass' : 'conditional') : 'fail',
    numbers: {
      on_template: detailNumbers(a),
      free_scale: detailNumbers(b),
      three_views: detailNumbers(c),
      visible_only: detailNumbers(d),
    },
    note: '甲全部還原。乙的道數與離邊距離會差（線跟著圖一起變形）；丙鏡射過去的那一側離邊距離剛好在 0.3 mm 邊上',
  },
  unfaithful_zones: {
    what: '不準的地方',
    standard: '報告標出所有超過 3 倍的區域',
    verdict: Object.values(coverage).every((entry) => entry.share >= 0.999) ? 'pass' : 'fail',
    numbers: {
      coverage,
      original_coverage: Object.fromEntries(
        VARIANTS.map((variant) => [variant.key, truthCoverage(get(variant.key))]),
      ),
      share_of_line_length: Object.fromEntries(
        VARIANTS.map((variant) => [variant.key, get(variant.key).report.unfaithful.share]),
      ),
    },
    note: 'coverage：匯入的線上每一個超過 3 倍的取樣點都在報告標的區段裡（報告與量測用同一個取樣函式，這一項查的是沒有漏標）。original_coverage：原來的設計裡真的超過 3 倍的位置，報告標到幾成（算到 2 到 4 公釐之內）；乙少的是位置對偏的，丁少的是被蓋住、圖上沒畫的線',
  },
  three_views: {
    what: '丙（三面圖）',
    standard: '內側鏡射之後零件封口；列出和甲的差距',
    verdict:
      c.measured.parts.crossingClosed === c.measured.parts.crossing && !c.result.hasErrors ? 'pass' : 'fail',
    numbers: {
      crossing_closed: `${String(c.measured.parts.crossingClosed)}/${String(c.measured.parts.crossing)}`,
      mirrored_pieces: c.result.placement.stats.mirrored,
      medial_vs_original: {
        three_views: c.measured.facingBySide.medial,
        on_template: a.measured.facingBySide.medial,
      },
      lateral_vs_original: {
        three_views: c.measured.facingBySide.lateral,
        on_template: a.measured.facingBySide.lateral,
      },
      original_to_imported: c.measured.missing,
      worst_parts: numbers(c.measured).worst_parts_facing,
    },
    note: '內側的差距不是匯入的誤差，是這雙鞋內外本來就不對稱的量',
  },
  visible_only_area: {
    what: '丁（只畫看得到的）',
    standard: '如實量出下層零件少了多少面積',
    verdict: 'conditional',
    numbers: {
      area_whole_mm2: round(whole, 5),
      area_imported_mm2: round(kept, 5),
      lost_share: round(1 - kept / whole),
      parts_with_loss: lostParts.size,
      parts_imported: d.measured.parts.imported,
      parts_expected: d.measured.parts.expected,
      by_part: areas,
      position: d.measured.error,
    },
    note: '量得出來，位置也準；但少掉的面積補不回來，這種畫法只夠看 3D 外觀，出不了紙版',
  },
  time: {
    what: '時間',
    standard: '一張圖匯入不超過 10 秒',
    verdict: slowest <= 10000 ? 'pass' : 'fail',
    numbers: {
      total_ms: Object.fromEntries(VARIANTS.map((variant) => [variant.key, round(totalMs(variant.key))])),
      read_ms: Object.fromEntries(VARIANTS.map((variant) => [variant.key, round(get(variant.key).readMs)])),
      stages_ms: Object.fromEntries(
        VARIANTS.map((variant) => [
          variant.key,
          Object.fromEntries(
            Object.entries(get(variant.key).result.timings).map(([stage, ms]) => [stage, round(ms)]),
          ),
        ]),
      ),
    },
    note: '讀檔到產出設計檔與報告，不含第一次載入鞋楦（約 1 秒，一支鞋楦只載一次）',
  },
};

const classes: readonly ClassName[] = ['facing', 'oblique', 'unfaithful'];
const results = {
  spike: 's11_drawing_import',
  design: 'spikes/s10_realism/runner.shoe.json',
  last: 'data/lasts/demo-c',
  settings: 'spikes/s11_drawing_import/settings.default.json',
  classes: {
    facing: '畫面 1 mm 對楦面不超過 1.5 mm',
    oblique: '1.5 到 3 mm',
    unfaithful: '超過 3 mm（含貼著中線的線）',
  },
  passed: Object.values(criteria).every((entry) => entry.verdict !== 'fail'),
  verdict: criteria,
  variants: Object.fromEntries(
    VARIANTS.map((variant) => {
      const entry = get(variant.key);
      return [
        variant.key,
        {
          label: variant.label,
          file: `out/drawings/${variant.file}`,
          source: entry.report.source,
          views: entry.report.views,
          measure: numbers(entry.measured),
          samples: Object.fromEntries(classes.map((name) => [name, entry.measured.error[name].count])),
          recognised: entry.report.recognised.length,
          counts: entry.report.counts,
          operations: entry.report.operations,
          rejections: entry.report.rejections,
          diagnostics: entry.report.diagnostics,
          notes: counts(entry.report.notes),
          unfaithful: {
            share: entry.report.unfaithful.share,
            length_mm: entry.report.unfaithful.length,
            zones: entry.report.unfaithful.zones.length,
          },
          fit_error_mm: {
            median: round(quantile(entry.result.emitted.fitErrors, 0.5)),
            p95: round(quantile(entry.result.emitted.fitErrors, 0.95)),
            max: round(Math.max(...entry.result.emitted.fitErrors)),
          },
        },
      ];
    }),
  ),
  registration,
  bend_and_trust: sweep,
  multi_view: views,
  snap_to_datum_lines: snapping,
  second_source: second,
  python_check: python,
  names: {
    with_alias: {
      codes: a.measured.parts.codes,
      unmatched: a.report.notes.filter((note) => note.kind === 'name-unmatched').map((note) => note.where),
    },
    without_alias: {
      codes: noAlias.measured.parts.codes,
      unmatched: noAlias.report.notes
        .filter((note) => note.kind === 'name-unmatched')
        .map((note) => note.where),
    },
  },
  svg_reader: {
    checks: svgChecks(),
    unhandled: Object.fromEntries(
      VARIANTS.map((variant) => [variant.key, counts(get(variant.key).result.drawing.unhandled)]),
    ),
  },
};
writeFileSync(join(HERE, 'results.json'), `${JSON.stringify(results, null, 1)}\n`);

for (const [key, entry] of Object.entries(criteria)) console.log(`${entry.verdict.padEnd(11)} ${key}`);
const failed = results.svg_reader.checks.filter((entry) => !entry.passed);
if (failed.length > 0) {
  console.error(`讀 SVG 的小測試沒過：${failed.map((entry) => entry.name).join('、')}`);
  process.exit(1);
}
if (!second.same_structure) {
  console.error('第二種來源走出來的設計檔和 SVG 的不一樣');
  process.exit(1);
}
