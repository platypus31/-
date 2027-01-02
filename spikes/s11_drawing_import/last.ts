// 鞋楦在每個視圖上的樣子：外框、輪廓、畫面上的點打到楦面的哪裡、那裡有多正對這個視圖。
//
// 楦面查表與視圖投影直接用技術驗證七的 LastSpace 與 SurfaceView，這裡只是把四個視圖包在一起，
// 並補上俯視與後視（驗證七只有兩個側面）。匯入流程的對位與貼到楦面兩段經由這個類別問鞋楦。
import type { Vec2 } from '@shoemaker/geom';
import type { ChartId, DatumLineId } from '@shoemaker/model';
import { DatumLine, type ChartsFile, type SurfaceFile, type Vec3 } from '../s2_last_charts/charts';
import { LastSpace } from '../s7_side_view/space';
import { stretch, SurfaceView, VIEW_AXES } from '../s7_side_view/view';
import type { Segment, ViewTarget } from './register';
import { at, need } from './util';

/** 鞋面看得到的四個視圖。底面只有鞋底，不在這裡。 */
export type UpperView = 'lateral' | 'medial' | 'top' | 'back';
export const SIDES: readonly ChartId[] = ['lateral', 'medial'];
export const FEATHER: Readonly<Record<ChartId, DatumLineId>> = {
  lateral: 'feather-lateral',
  medial: 'feather-medial',
};
export const CENTER_LINES: readonly DatumLineId[] = ['front-center', 'back-center'];

export interface SurfaceHit {
  readonly side: ChartId;
  readonly uv: Vec2;
  /** 這裡畫面上 1 公釐等於地圖上幾公釐 */
  readonly stretch: number;
}

export function distance3(a: Vec3, b: Vec3): number {
  return Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
}

export class LastViews {
  readonly space: LastSpace;
  private readonly surfaces: Readonly<Record<UpperView, Readonly<Partial<Record<ChartId, SurfaceView>>>>>;
  private readonly boxes: Readonly<Record<UpperView, { low: Vec2; high: Vec2 }>>;
  private readonly topLines: Readonly<Record<ChartId, { line: DatumLine; uv: Vec2[] }>>;
  private readonly lengths = new Map<DatumLineId, number>();
  readonly heel: number;

  constructor(surface: SurfaceFile, charts: ChartsFile) {
    this.space = new LastSpace(surface, charts);
    const { lateral, medial } = this.space.charts;
    this.surfaces = {
      lateral: { lateral: this.space.views.lateral },
      medial: { medial: this.space.views.medial },
      top: { lateral: new SurfaceView(lateral, 'top'), medial: new SurfaceView(medial, 'top') },
      back: { lateral: new SurfaceView(lateral, 'back'), medial: new SurfaceView(medial, 'back') },
    };
    const box = (view: UpperView) => {
      const { right, up } = VIEW_AXES[view];
      let [lowX, lowY, highX, highY] = [Infinity, Infinity, -Infinity, -Infinity];
      for (let k = 0; k + 2 < surface.vertices.length; k += 3) {
        const [x, y, z] = [at(surface.vertices, k), at(surface.vertices, k + 1), at(surface.vertices, k + 2)];
        const [u, v] = [x * right[0] + y * right[1] + z * right[2], x * up[0] + y * up[1] + z * up[2]];
        lowX = Math.min(lowX, u);
        lowY = Math.min(lowY, v);
        highX = Math.max(highX, u);
        highY = Math.max(highY, v);
      }
      return { low: [lowX, lowY] as Vec2, high: [highX, highY] as Vec2 };
    };
    this.boxes = { lateral: box('lateral'), medial: box('medial'), top: box('top'), back: box('back') };
    const topLine = (side: ChartId) => {
      const line = new DatumLine(surface, need(charts.lines[`top-${side}`], `統口線 ${side}`));
      return { line, uv: line.onChart(this.space.charts[side]) };
    };
    this.topLines = { lateral: topLine('lateral'), medial: topLine('medial') };
    let heel = Infinity;
    for (let k = 0; k < surface.vertices.length; k += 3) heel = Math.min(heel, at(surface.vertices, k));
    this.heel = heel;
  }

  /** 這個視圖看得到哪幾張地圖。 */
  sides(view: UpperView): ChartId[] {
    return SIDES.filter((side) => this.surfaces[view][side] !== undefined);
  }

  surface(view: UpperView, side: ChartId): SurfaceView {
    return need(this.surfaces[view][side], `${view} 視圖上的 ${side} 地圖`);
  }

  /** 對位要用的：整支鞋楦在這個視圖上的外框，與鞋面那一塊楦面的輪廓。`reach` 是後視圖畫到後跟往前多長。 */
  target(view: UpperView, reach: number): ViewTarget {
    const outline: Segment[] = [];
    for (const side of this.sides(view)) {
      const surface = this.surface(view, side);
      surface.chart.triangles.forEach((triangle, index) => {
        if (!at(surface.facing, index)) return;
        if (view === 'back') {
          const middle = triangle.reduce((sum, vertex) => sum + at(surface.chart.points, vertex)[0], 0) / 3;
          if (middle > this.heel + reach) return;
        }
        const [a, b, c] = triangle.map((vertex) => at(surface.projected, vertex));
        if (a && b && c) outline.push([a, b], [b, c], [c, a]);
      });
    }
    return { view, box: this.boxes[view], outline };
  }

  /** 畫面上的一個點打到楦面的哪裡（兩張地圖都看得到時取前面那一張）。輪廓外面回傳 null。 */
  hit(view: UpperView, point: Vec2): SurfaceHit | null {
    let best: SurfaceHit | null = null;
    let front = -Infinity;
    for (const side of this.sides(view)) {
      const found = this.surface(view, side).hit(point);
      if (found && found.depth > front) {
        front = found.depth;
        best = { side, uv: found.uv, stretch: stretch(found.jacobian) };
      }
    }
    return best;
  }

  /** 地圖上某個位置在這個視圖上有多正對：畫面上 1 公釐等於地圖上幾公釐。背對或側著看是無限大。 */
  stretchAt(view: UpperView, side: ChartId, uv: Vec2): number {
    const surface = this.surfaces[view][side];
    if (!surface) return Infinity;
    const triangle = surface.chart.locate(uv).triangle;
    if (!at(surface.facing, triangle)) return Infinity;
    const jacobian = surface.jacobianOf(triangle);
    return jacobian ? stretch(jacobian) : Infinity;
  }

  /** 地圖上的位置是不是在楦面的範圍裡（邊界外一點點也算：基準線上的點本來就在邊界上）。 */
  within(side: ChartId, uv: Vec2): boolean {
    try {
      return Math.min(...this.space.charts[side].locate(uv).weights) >= -0.25;
    } catch {
      return false;
    }
  }

  /** 地圖上的位置在這個視圖上畫在哪裡。 */
  show(view: UpperView, side: ChartId, uv: Vec2): Vec2 {
    return this.surface(view, side).show(uv);
  }

  /** 這個位置在這個視圖上看不看得到（朝著觀看者，而且前面沒有東西擋住）。 */
  seen(view: UpperView, side: ChartId, uv: Vec2): boolean {
    if (this.stretchAt(view, side, uv) === Infinity) return false;
    const here = this.space.charts[side].to3d(uv);
    const found = this.hit(view, this.surface(view, side).project(here));
    if (!found) return false;
    return distance3(this.space.charts[found.side].to3d(found.uv), here) < 1.5;
  }

  /** 側面圖上落在輪廓外面的點：找這張地圖的邊界上（楦底線、前後中線、統口線）畫面上最近的地方。 */
  nearestEdge(side: ChartId, point: Vec2): Vec2 {
    const view = this.space.views[side];
    let best: Vec2 | null = null;
    let least = Infinity;
    for (const name of [FEATHER[side], ...CENTER_LINES]) {
      const snap = view.nearest(point, name, this.space.lines[name]);
      if (snap.distance < least) {
        least = snap.distance;
        best = need(this.space.locate(name, snap.t, side), '基準線上的位置');
      }
    }
    const top = this.topLines[side];
    const snap = view.nearest(point, 'top', top.line);
    if (snap.distance < least) {
      const [x, y] = top.line.at(snap.t, top.uv);
      best = [x ?? 0, y ?? 0];
    }
    return need(best, '最近的邊界');
  }

  /** 這一側的楦面在自己的側面圖上的邊界：楦底線、前後中線、統口線，各一條折線（畫面上的公釐）。 */
  silhouette(side: ChartId): Vec2[][] {
    const view = this.space.views[side];
    const lines = [
      this.space.lines[FEATHER[side]],
      ...CENTER_LINES.map((name) => this.space.lines[name]),
      this.topLines[side].line,
    ];
    return lines.map((line) => line.points.map((point) => view.project(point)));
  }

  /** 側面圖上的一個點離統口線（鞋口那一圈）多遠（畫面上的公釐）。 */
  topDistance(side: ChartId, point: Vec2): number {
    return this.space.views[side].nearest(point, 'top', this.topLines[side].line).distance;
  }

  /** 楦面上的一個點離某條基準線最近的地方：線上的比例與距離（公釐）。 */
  lineNearest(line: DatumLineId, point: Vec3): { t: number; distance: number } {
    const { points, t } = this.space.lines[line];
    let best = { t: 0, distance: Infinity };
    for (let k = 0; k + 1 < points.length; k++) {
      const [a, b] = [at(points, k), at(points, k + 1)];
      const along: Vec3 = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
      const squared = along[0] ** 2 + along[1] ** 2 + along[2] ** 2;
      const offset: Vec3 = [point[0] - a[0], point[1] - a[1], point[2] - a[2]];
      const dot = offset[0] * along[0] + offset[1] * along[1] + offset[2] * along[2];
      const ratio = squared === 0 ? 0 : Math.min(Math.max(dot / squared, 0), 1);
      const distance = distance3(point, [
        a[0] + ratio * along[0],
        a[1] + ratio * along[1],
        a[2] + ratio * along[2],
      ]);
      if (distance < best.distance) best = { t: at(t, k) + ratio * (at(t, k + 1) - at(t, k)), distance };
    }
    return best;
  }

  /** 基準線在楦面上的長度（公釐）。 */
  lineLength(line: DatumLineId): number {
    const known = this.lengths.get(line);
    if (known !== undefined) return known;
    const points = this.space.lines[line].points;
    let total = 0;
    for (let k = 1; k < points.length; k++) total += distance3(at(points, k - 1), at(points, k));
    this.lengths.set(line, total);
    return total;
  }
}
