// 技術驗證七不需要瀏覽器的那一半：側面圖上點得到多少楦面、精度差多少、每一步要算多久。
//
// 執行：npx tsx spikes/s7_side_view/measure.ts <鞋楦套件的資料夾> <設計檔>
// 結果以 JSON 印在標準輸出。
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import type { Vec2 } from '@shoemaker/geom';
import { apply, isCurveEdge, parseShoe, type DatumLineId, type Shoe } from '@shoemaker/model';
import type { ChartsFile, SurfaceFile } from '../s2_last_charts/charts';
import { LastSpace, makeBusy, type SideName } from './space';
import { stretch, SurfaceView, type ViewName } from './view';

const [folder, shoePath] = process.argv.slice(2);
if (folder === undefined || shoePath === undefined) {
  throw new Error('用法：measure.ts <鞋楦套件的資料夾> <設計檔>');
}
function readJson(path: string): unknown {
  return JSON.parse(readFileSync(path, 'utf8'));
}
const space = new LastSpace(
  readJson(join(folder, 'surface.json')) as SurfaceFile,
  readJson(join(folder, 'charts.json')) as ChartsFile,
);
const shoe = parseShoe(readJson(shoePath));
const round = (value: number, digits = 3) => Number(value.toPrecision(digits));

function percentile(sorted: readonly number[], fraction: number): number {
  return sorted[Math.min(sorted.length - 1, Math.floor(fraction * sorted.length))] ?? NaN;
}

/** 依面積加權的分位數：`fraction` 的面積，數值不超過回傳值。 */
function weighted(items: readonly { area: number; value: number }[], fraction: number): number {
  const sorted = [...items].sort((a, b) => a.value - b.value);
  const total = sorted.reduce((sum, item) => sum + item.area, 0);
  let seen = 0;
  for (const item of sorted) {
    seen += item.area;
    if (seen >= fraction * total) return item.value;
  }
  return sorted.at(-1)?.value ?? NaN;
}

// ── 一、側面圖上點得到多少楦面，精度差多少
const STRETCH_LIMITS = [1.5, 2, 3, 5, 10];
type Coverage = ReturnType<SurfaceView['coverage']>;

/** 同一個半面從幾個方向看：每個三角形取「點得到、而且放大最少」的那個方向。 */
function best(side: SideName, names: readonly ViewName[]): Coverage {
  const all = names.map((name) =>
    name === side ? space.views[side].coverage(3) : new SurfaceView(space.charts[side], name).coverage(3),
  );
  return (all[0] ?? []).map((first, index) => {
    let winner = first;
    for (const items of all) {
      const item = items[index];
      if (item?.reachable && (!winner.reachable || item.stretch < winner.stretch)) winner = item;
    }
    return winner;
  });
}

function coverage(side: SideName, names: readonly ViewName[]) {
  const items = best(side, names);
  const total = items.reduce((sum, item) => sum + item.area, 0);
  const reachable = items.filter((item) => item.reachable);
  const reachableArea = reachable.reduce((sum, item) => sum + item.area, 0);
  const values = reachable.map((item) => ({ area: item.area, value: item.stretch }));
  return {
    half_area_mm2: round(total, 5),
    reachable_share: round(reachableArea / total, 4),
    stretch_median: round(weighted(values, 0.5)),
    stretch_p90: round(weighted(values, 0.9)),
    stretch_p99: round(weighted(values, 0.99)),
    // 整個半面裡，「點得到、而且放大不超過幾倍」的面積比例
    share_within: Object.fromEntries(
      STRETCH_LIMITS.map((limit) => [
        `x${String(limit)}`,
        round(
          reachable.filter((item) => item.stretch <= limit).reduce((sum, item) => sum + item.area, 0) / total,
          4,
        ),
      ]),
    ),
  };
}

// ── 二、離每條基準線多遠，放大多少（沿著基準線往半面裡面走幾公釐）
function nearLines(name: SideName) {
  const view = space.views[name];
  const chart = space.charts[name];
  const lines: DatumLineId[] = [
    'front-center',
    'back-center',
    name === 'lateral' ? 'feather-lateral' : 'feather-medial',
  ];
  const result: Record<string, unknown> = {};
  for (const line of lines) {
    const rows = [];
    for (const t of [0.05, 0.15, 0.25, 0.35, 0.5, 0.65, 0.8, 0.95]) {
      const here = space.locate(line, t, name);
      const ahead = space.locate(line, Math.min(t + 0.01, 1), name);
      const behind = space.locate(line, Math.max(t - 0.01, 0), name);
      if (!here || !ahead || !behind) continue;
      // 往半面裡面的方向：基準線在地圖上的切線轉 90 度，兩邊各試一次，選落在地圖裡面的那一邊
      const tangent: Vec2 = [ahead[0] - behind[0], ahead[1] - behind[1]];
      const length = Math.hypot(tangent[0], tangent[1]);
      const normal: Vec2 = [-tangent[1] / length, tangent[0] / length];
      const inside = (sign: number, distance: number): Vec2 => [
        here[0] + sign * normal[0] * distance,
        here[1] + sign * normal[1] * distance,
      ];
      const sign =
        Math.min(...chart.locate(inside(1, 3)).weights) >= Math.min(...chart.locate(inside(-1, 3)).weights)
          ? 1
          : -1;
      const row: Record<string, number | string> = { t };
      for (const distance of [1, 3, 6, 12]) {
        const jacobian = view.jacobianAt(inside(sign, distance));
        row[`${String(distance)}mm`] = jacobian ? round(stretch(jacobian)) : '側著看';
      }
      rows.push(row);
    }
    result[line] = rows;
  }
  return result;
}

// ── 三、地圖 → 畫面 → 地圖 走一圈
function roundTrip(name: SideName) {
  const view = space.views[name];
  const items = view.coverage(1);
  let worst = 0;
  let count = 0;
  view.chart.triangles.forEach(([ia, ib, ic], index) => {
    if (!items[index]?.reachable) return;
    const [a, b, c] = [view.chart.uv[ia], view.chart.uv[ib], view.chart.uv[ic]];
    if (!a || !b || !c) return;
    const uv: Vec2 = [(a[0] + b[0] + c[0]) / 3, (a[1] + b[1] + c[1]) / 3];
    const back = view.hit(view.show(uv));
    if (!back) return;
    worst = Math.max(worst, Math.hypot(back.uv[0] - uv[0], back.uv[1] - uv[1]));
    count += 1;
  });
  return { points: count, worst_mm: round(worst) };
}

// ── 四、每一步要算多久（Node；瀏覽器裡的數字由頁面量）
function timeIt(repeat: number, work: (index: number) => void) {
  const samples: number[] = [];
  for (let index = 0; index < repeat; index++) {
    const start = performance.now();
    work(index);
    samples.push(performance.now() - start);
  }
  samples.sort((a, b) => a - b);
  return {
    median_ms: round(percentile(samples, 0.5)),
    p95_ms: round(percentile(samples, 0.95)),
    max_ms: round(samples.at(-1) ?? NaN),
  };
}

function cost(busy: Shoe) {
  const edges = Object.values(busy.edges);
  const curves = edges.filter(isCurveEdge);
  const movable = Object.entries(busy.points).filter(([, point]) => 'at' in point);
  const touching = new Map<string, number>();
  for (const edge of edges) {
    touching.set(edge.from, (touching.get(edge.from) ?? 0) + 1);
    touching.set(edge.to, (touching.get(edge.to) ?? 0) + 1);
  }
  const views: SideName[] = ['lateral', 'medial'];
  const lengths = curves.map((edge) => space.edgeSpace(busy, edge).length);
  return {
    edges: edges.length,
    curves: curves.length,
    points: Object.keys(busy.points).length,
    points_per_curve_median: percentile(
      lengths.toSorted((a, b) => a - b),
      0.5,
    ),
    edges_at_a_point_max: Math.max(...touching.values()),
    // 滑鼠動一下要做的三件事
    hit: timeIt(2000, (index) => {
      const view = space.views.lateral;
      view.hit([
        view.low[0] + (((index * 37) % 1000) / 1000) * (view.high[0] - view.low[0]),
        view.low[1] + (((index * 61) % 1000) / 1000) * (view.high[1] - view.low[1]),
      ]);
    }),
    move_point_operation: timeIt(500, (index) => {
      const [id, point] = movable[index % movable.length] ?? [];
      if (id === undefined || point === undefined || !('at' in point)) return;
      apply(
        busy,
        { op: 'move-point', id, to: { on: point.on, at: [point.at[0] + 0.5, point.at[1] + 0.25] } },
        { locate: space.locate },
      );
    }),
    redraw_one_edge: timeIt(500, (index) => {
      const edge = curves[index % curves.length];
      if (edge) space.edgeView(busy, edge, edge.on);
    }),
    redraw_every_edge: timeIt(30, () => {
      for (const view of views) for (const edge of edges) space.edgeView(busy, edge, view);
    }),
  };
}

const busy = makeBusy(space, shoe, 200);
process.stdout.write(
  JSON.stringify(
    {
      // 只用側面圖；加上俯視圖；五個方向都用（另一個半面會不會擋住沒有算進去）
      coverage: Object.fromEntries(
        (['lateral', 'medial'] as const).map((side) => [
          side,
          {
            side_only: coverage(side, [side]),
            with_top: coverage(side, [side, 'top']),
            with_top_front_back: coverage(side, [side, 'top', 'front', 'back']),
          },
        ]),
      ),
      near_lines: { lateral: nearLines('lateral'), medial: nearLines('medial') },
      round_trip: { lateral: roundTrip('lateral'), medial: roundTrip('medial') },
      cost: cost(busy),
    },
    null,
    1,
  ),
);
