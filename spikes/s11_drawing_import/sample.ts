// 設計檔裡的線在楦面上的取樣。匯入報告（標出不準的地方）與量測用的是同一份，兩邊才對得起來。
import { flatten } from '@shoemaker/geom';
import { isCurveEdge, lineParameter, partLoops, type ChartId, type Edge, type Shoe } from '@shoemaker/model';
import { refine, type Vec3 } from '../s2_last_charts/charts';
import { CENTER_LINES, type LastViews } from './last';
import { need } from './util';

export interface Sample {
  readonly xyz: Vec3;
  /** 這個位置在自己那一側的側面圖上，畫面 1 公釐等於楦面幾公釐。貼著前後中線的線是無限大 */
  readonly stretch: number;
}

/** 設計檔裡的一條線在楦面上的取樣點（大約每 1 公釐一個），附上那裡在自己的側面圖上有多正對。 */
export function edgeSamples(
  last: LastViews,
  shoe: Shoe,
  edge: Edge,
): { samples: Sample[]; side: ChartId | null } {
  const { space } = last;
  if (isCurveEdge(edge)) {
    const side = edge.on;
    const uv = refine(flatten(space.cubic(shoe, edge)), 1);
    return {
      side,
      samples: uv.map((point) => ({
        xyz: space.charts[side].to3d(point),
        stretch: last.stretchAt(side, side, point),
      })),
    };
  }
  const from = need(lineParameter(need(shoe.points[edge.from], '點'), edge.on), '比例');
  const to = need(lineParameter(need(shoe.points[edge.to], '點'), edge.on), '比例');
  const count = Math.max(1, Math.ceil(Math.abs(to - from) * last.lineLength(edge.on)));
  const center = CENTER_LINES.includes(edge.on);
  const side: ChartId | null = center ? null : edge.on === 'feather-lateral' ? 'lateral' : 'medial';
  const samples: Sample[] = [];
  for (let k = 0; k <= count; k++) {
    const t = from + ((to - from) * k) / count;
    const stretch = side
      ? last.stretchAt(side, side, need(space.locate(edge.on, t, side), '位置'))
      : Infinity;
    samples.push({ xyz: space.lineSpace(edge.on, t), stretch });
  }
  return { side, samples };
}

/** 一個零件的每一條邊（外圈與挖空的）。 */
export function partEdges(shoe: Shoe, id: string): Edge[] {
  return partLoops(need(shoe.parts[id], '零件'))
    .flat()
    .map((segment) => need(shoe.edges[segment.edge], '線'));
}
