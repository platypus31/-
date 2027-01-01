// 把鞋楦套件與設計檔放在一起：每個點、每條線在地圖上與側面圖上的位置。
// 瀏覽器的頁面與 Node 的量測共用這一份。
//
// 這是驗證用的程式。通過之後整理進核心套件。
import { flatten, seededRandom, type Cubic, type Vec2 } from '@shoemaker/geom';
import {
  apply,
  isCurveEdge,
  lineParameter,
  LINE_CHARTS,
  newId,
  type ChartId,
  type DatumLineId,
  type Edge,
  type Locator,
  type Operation,
  type Point,
  type Shoe,
} from '@shoemaker/model';
import {
  Chart,
  DatumLine,
  refine,
  type ChartsFile,
  type SurfaceFile,
  type Vec3,
} from '../s2_last_charts/charts';
import { SurfaceView } from './view';

/** 可以直接在上面編輯的視圖：兩個側面，各對一張地圖。 */
export type SideName = ChartId;

function need<T>(value: T | undefined | null, what: string): T {
  if (value === undefined || value === null) throw new Error(`找不到${what}`);
  return value;
}

export class LastSpace {
  readonly charts: Readonly<Record<ChartId, Chart>>;
  readonly lines: Readonly<Record<DatumLineId, DatumLine>>;
  readonly views: Readonly<Record<SideName, SurfaceView>>;
  /** 每條基準線的頂點在每張相鄰地圖上的位置 */
  private readonly lineOnChart = new Map<string, Vec2[]>();

  constructor(surface: SurfaceFile, file: ChartsFile) {
    const chart = (side: ChartId) => new Chart(surface, need(file.charts[side], `地圖 ${side}`));
    const line = (name: DatumLineId) => new DatumLine(surface, need(file.lines[name], `基準線 ${name}`));
    this.charts = { medial: chart('medial'), lateral: chart('lateral') };
    this.lines = {
      'front-center': line('front-center'),
      'back-center': line('back-center'),
      'feather-medial': line('feather-medial'),
      'feather-lateral': line('feather-lateral'),
    };
    this.views = {
      lateral: new SurfaceView(this.charts.lateral, 'lateral'),
      medial: new SurfaceView(this.charts.medial, 'medial'),
    };
    for (const [name, sides] of Object.entries(LINE_CHARTS) as [DatumLineId, readonly ChartId[]][]) {
      for (const side of sides) {
        this.lineOnChart.set(`${name}/${side}`, this.lines[name].onChart(this.charts[side]));
      }
    }
  }

  /** 基準線上某個比例在某張地圖上的位置。給操作層用的那個函式也是它。 */
  readonly locate: Locator = (line, t, chart) => {
    const positions = this.lineOnChart.get(`${line}/${chart}`);
    if (!positions) return null;
    const [x, y] = this.lines[line].at(t, positions);
    return [x ?? 0, y ?? 0];
  };

  /** 基準線上某個比例在 3D 的位置。 */
  lineSpace(line: DatumLineId, t: number): Vec3 {
    const [x, y, z] = this.lines[line].at(t, this.lines[line].points);
    return [x ?? 0, y ?? 0, z ?? 0];
  }

  /** 一個點在某張地圖上的位置。掛在基準線上的點落在地圖的邊界上；不在這張地圖上的回傳 null。 */
  onChart(point: Point, side: ChartId): Vec2 | null {
    if ('at' in point) return point.on === side ? point.at : null;
    return LINE_CHARTS[point.on].includes(side) ? this.locate(point.on, point.t, side) : null;
  }

  /** 一個點在 3D 的位置。 */
  inSpace(point: Point): Vec3 {
    if ('at' in point) return this.charts[point.on].to3d(point.at);
    return this.lineSpace(point.on, point.t);
  }

  /** 一個點在某個側面圖上的位置；這個視圖看不到它的話回傳 null。 */
  inView(point: Point, view: SideName): Vec2 | null {
    if ('at' in point) return point.on === view ? this.views[view].project(this.inSpace(point)) : null;
    return LINE_CHARTS[point.on].includes(view) ? this.views[view].project(this.inSpace(point)) : null;
  }

  /** 一條曲線的四個控制點（地圖座標）。 */
  cubic(shoe: Shoe, edge: Extract<Edge, { h1: unknown }>): Cubic {
    const start = need(this.onChart(need(shoe.points[edge.from], `點 ${edge.from}`), edge.on), '起點的位置');
    const end = need(this.onChart(need(shoe.points[edge.to], `點 ${edge.to}`), edge.on), '終點的位置');
    return [
      start,
      [start[0] + edge.h1[0], start[1] + edge.h1[1]],
      [end[0] + edge.h2[0], end[1] + edge.h2[1]],
      end,
    ];
  }

  /** 一條線在 3D 的折線。曲線先在地圖上取樣、加密，再換到 3D。 */
  edgeSpace(shoe: Shoe, edge: Edge): Vec3[] {
    if (isCurveEdge(edge)) {
      const chart = this.charts[edge.on];
      return refine(flatten(this.cubic(shoe, edge))).map((point) => chart.to3d(point));
    }
    const line = this.lines[edge.on];
    const start = need(lineParameter(need(shoe.points[edge.from], `點 ${edge.from}`), edge.on), '起點的比例');
    const end = need(lineParameter(need(shoe.points[edge.to], `點 ${edge.to}`), edge.on), '終點的比例');
    const [low, high] = [Math.min(start, end), Math.max(start, end)];
    const ts = [low, ...line.t.filter((t) => t > low && t < high), high];
    if (start > end) ts.reverse();
    return ts.map((t) => this.lineSpace(edge.on, t));
  }

  /** 一條線在某個側面圖上的折線；這個視圖看不到它的話回傳 null。 */
  edgeView(shoe: Shoe, edge: Edge, view: SideName): Vec2[] | null {
    const visible = isCurveEdge(edge) ? edge.on === view : LINE_CHARTS[edge.on].includes(view);
    if (!visible) return null;
    const side = this.views[view];
    return this.edgeSpace(shoe, edge).map((point) => side.project(point));
  }
}

/**
 * 做一份線很多的文件來量速度：在原來的設計上，兩個半面各加一排排的小四邊形，直到線的數目到 `target`。
 * 每一條線都經由操作層加進去。同一個種子得到同一份文件。
 */
export function makeBusy(space: LastSpace, base: Shoe, target: number, seed = 7): Shoe {
  const random = seededRandom(seed);
  let shoe = base;
  const run = (operation: Operation) => {
    const outcome = apply(shoe, operation, { locate: space.locate });
    if (!outcome.ok) throw new Error(`加線被拒絕：${JSON.stringify(outcome.rejections)}`);
    shoe = outcome.shoe;
  };
  const sides: ChartId[] = ['lateral', 'medial'];
  let attempt = 0;
  while (Object.keys(shoe.edges).length + 4 <= target) {
    attempt += 1;
    if (attempt > 5000) throw new Error('放不下這麼多線');
    const side = need(sides[attempt % 2], '半面');
    const view = space.views[side];
    // 在側面圖的範圍裡隨機挑一個位置，四個角都要打得到楦面
    const cx = view.low[0] + (0.08 + 0.84 * random()) * (view.high[0] - view.low[0]);
    const cy = view.low[1] + (0.1 + 0.8 * random()) * (view.high[1] - view.low[1]);
    const w = 5 + 6 * random();
    const h = 3 + 4 * random();
    const corners = [
      [cx - w, cy - h],
      [cx + w, cy - h],
      [cx + w, cy + h],
      [cx - w, cy + h],
    ].map((corner) => view.hit([corner[0] ?? 0, corner[1] ?? 0]));
    if (corners.some((corner) => corner === null)) continue;
    const uv = corners.map((corner) => need(corner, '角').uv);
    const taken = (id: string) => Object.hasOwn(shoe.points, id) || Object.hasOwn(shoe.edges, id);
    const points = uv.map(() => newId('point', random, taken));
    const edges = uv.map(() => newId('edge', random, taken));
    if (new Set([...points, ...edges]).size !== 8) continue;
    for (let k = 0; k < 4; k++) {
      const from = need(uv[k], '角');
      const to = need(uv[(k + 1) % 4], '角');
      const third: [number, number] = [(to[0] - from[0]) / 3, (to[1] - from[1]) / 3];
      // 稍微鼓出去一點，才是曲線
      const bulge: [number, number] = [-third[1] * 0.4, third[0] * 0.4];
      const newPoints: Record<string, Point> = {};
      if (k === 0) newPoints[need(points[0], '點')] = { on: side, at: [from[0], from[1]] };
      if (k < 3) newPoints[need(points[k + 1], '點')] = { on: side, at: [to[0], to[1]] };
      run({
        op: 'add-edge',
        id: need(edges[k], '線'),
        edge: {
          on: side,
          from: need(points[k], '點'),
          to: need(points[(k + 1) % 4], '點'),
          h1: [third[0] + bulge[0], third[1] + bulge[1]],
          h2: [-third[0] + bulge[0], -third[1] + bulge[1]],
        },
        points: newPoints,
      });
    }
  }
  return shoe;
}
