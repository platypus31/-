// 技術驗證二的 TypeScript 端：讀鞋楦套件與設計檔，算出每條線在地圖上與 3D 的折線，印成 JSON。
// Python 端（run.py）算同樣的東西，逐點比對，確認兩種語言得到同一條線。
//
// 執行：npx tsx spikes/s2_last_charts/lift.ts <鞋楦套件的資料夾> <設計檔>
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { flatten, type Cubic, type Vec2 } from '@shoemaker/geom';
import {
  isCurveEdge,
  lineParameter,
  LINE_CHARTS,
  parseShoe,
  type DatumLineId,
  type Point,
} from '@shoemaker/model';
import { Chart, DatumLine, refine, type ChartsFile, type SurfaceFile, type Vec3 } from './charts';

const [folder, shoePath] = process.argv.slice(2);
if (folder === undefined || shoePath === undefined) {
  throw new Error('用法：lift.ts <鞋楦套件的資料夾> <設計檔>');
}

function readJson(path: string): unknown {
  return JSON.parse(readFileSync(path, 'utf8'));
}

const surface = readJson(join(folder, 'surface.json')) as SurfaceFile;
const file = readJson(join(folder, 'charts.json')) as ChartsFile;
const shoe = parseShoe(readJson(shoePath));

const charts = new Map(Object.entries(file.charts).map(([side, chart]) => [side, new Chart(surface, chart)]));
const lines = new Map(Object.entries(file.lines).map(([name, line]) => [name, new DatumLine(surface, line)]));

function need<T>(value: T | undefined, what: string): T {
  if (value === undefined) throw new Error(`找不到${what}`);
  return value;
}

/** 一個點在某張地圖上的位置。掛在基準線上的點落在地圖的邊界上。 */
function onChart(point: Point, side: string): Vec2 {
  if ('at' in point) return point.at;
  const chart = need(charts.get(side), `地圖 ${side}`);
  for (const [name, sides] of Object.entries(LINE_CHARTS) as [DatumLineId, readonly string[]][]) {
    const t = lineParameter(point, name);
    if (t !== null && sides.includes(side)) {
      const line = need(lines.get(name), `基準線 ${name}`);
      const [x, y] = line.at(t, line.onChart(chart));
      return [x ?? 0, y ?? 0];
    }
  }
  throw new Error(`基準線 ${point.on} 不在 ${side} 的地圖邊界上`);
}

const result: Record<string, { map: Vec2[]; space: Vec3[] }> = {};
for (const [id, edge] of Object.entries(shoe.edges)) {
  const from = need(shoe.points[edge.from], `點 ${edge.from}`);
  const to = need(shoe.points[edge.to], `點 ${edge.to}`);
  if (isCurveEdge(edge)) {
    const chart = need(charts.get(edge.on), `地圖 ${edge.on}`);
    const start = onChart(from, edge.on);
    const end = onChart(to, edge.on);
    const curve: Cubic = [
      start,
      [start[0] + edge.h1[0], start[1] + edge.h1[1]],
      [end[0] + edge.h2[0], end[1] + edge.h2[1]],
      end,
    ];
    const map = flatten(curve);
    result[id] = { map, space: refine(map).map((point) => chart.to3d(point)) };
    continue;
  }
  // 沿著基準線走的線：兩端的比例之間，線上每個頂點都取
  const line = need(lines.get(edge.on), `基準線 ${edge.on}`);
  // 中線在兩張地圖的邊界上都有；地圖上的位置固定回報外側那一張的
  const side = LINE_CHARTS[edge.on].includes('lateral') ? 'lateral' : 'medial';
  const onMap = line.onChart(need(charts.get(side), `地圖 ${side}`));
  const start = need(lineParameter(from, edge.on) ?? undefined, '起點的比例');
  const end = need(lineParameter(to, edge.on) ?? undefined, '終點的比例');
  const [low, high] = [Math.min(start, end), Math.max(start, end)];
  const ts = [low, ...line.t.filter((t) => t > low && t < high), high];
  if (start > end) ts.reverse();
  result[id] = {
    map: ts.map((t) => {
      const [x, y] = line.at(t, onMap);
      return [x ?? 0, y ?? 0];
    }),
    space: ts.map((t) => {
      const [x, y, z] = line.at(t, line.points);
      return [x ?? 0, y ?? 0, z ?? 0];
    }),
  };
}
process.stdout.write(JSON.stringify(result));
