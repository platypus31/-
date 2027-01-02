// 技術驗證七：墊一張照片描線，線會落在楦面的哪裡。
//
// 「照片」是 photo.py 用示範鞋楦自己做的，每條線在照片上的位置是算得出來的，所以描完可以對答案。
// 描線的人做三件事：在照片上點兩個對位點（鞋頭尖、後跟底），沿著照片上的線點幾下，線的兩端吸到基準線上。
// 這裡把這三件事照做一遍，再和原本那條線在楦面上的位置比。
//
// 執行：npx tsx spikes/s7_side_view/trace.ts <鞋楦套件的資料夾> <設計檔> <photos.json>
// 結果以 JSON 印在標準輸出。
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { flatten, type Vec2 } from '@shoemaker/geom';
import { parseShoe, type ChartId, type DatumLineId } from '@shoemaker/model';
import { refine, type ChartsFile, type SurfaceFile, type Vec3 } from '../s2_last_charts/charts';
import { align, deviation, sampleAlong, throughPoints } from './compare';
import { LastSpace } from './space';
import { SurfaceView, type ViewName } from './view';

const [folder, shoePath, photosPath] = process.argv.slice(2);
if (folder === undefined || shoePath === undefined || photosPath === undefined) {
  throw new Error('用法：trace.ts <鞋楦套件的資料夾> <設計檔> <photos.json>');
}
function readJson(path: string): unknown {
  return JSON.parse(readFileSync(path, 'utf8'));
}
interface Photo {
  view: ViewName;
  camera_distance_mm: number | null;
  anchors: { toe: [number, number]; heel: [number, number] };
  lines: Record<string, [number, number][]>;
}
const surface = readJson(join(folder, 'surface.json')) as SurfaceFile;
const space = new LastSpace(surface, readJson(join(folder, 'charts.json')) as ChartsFile);
const shoe = parseShoe(readJson(shoePath));
const photos = (readJson(photosPath) as { photos: Record<string, Photo> }).photos;
const round = (value: number, digits = 3) => Number(value.toPrecision(digits));

function need<T>(value: T | undefined | null, what: string): T {
  if (value === undefined || value === null) throw new Error(`找不到${what}`);
  return value;
}

// 鏡頭對著鞋楦外框的中心（photo.py 也是）
const box = { low: [Infinity, Infinity, Infinity], high: [-Infinity, -Infinity, -Infinity] };
for (let i = 0; i < surface.vertices.length; i += 3) {
  for (let k = 0; k < 3; k++) {
    const value = need(surface.vertices[i + k], '頂點');
    box.low[k] = Math.min(need(box.low[k], '外框'), value);
    box.high[k] = Math.max(need(box.high[k], '外框'), value);
  }
}
const mid = (k: number) => (need(box.low[k], '外框') + need(box.high[k], '外框')) / 2;
const center: Vec3 = [mid(0), mid(1), mid(2)];

/** 這個視圖上看得到的半面。俯視兩個半面都看得到。 */
function surfacesOf(view: ViewName): { side: ChartId; view: SurfaceView }[] {
  if (view === 'lateral' || view === 'medial') return [{ side: view, view: space.views[view] }];
  return (['lateral', 'medial'] as const).map((side) => ({
    side,
    view: new SurfaceView(space.charts[side], view),
  }));
}

const SNAP_MM = 4; // 離基準線這麼近就吸上去（畫面上的公釐）
const LINES: DatumLineId[] = ['front-center', 'back-center', 'feather-medial', 'feather-lateral'];

interface Placed {
  side: ChartId;
  uv: Vec2;
  /** 吸到基準線上的話：哪一條、比例多少 */
  snap?: { line: DatumLineId; t: number };
}

/** 一個 3D 的點離「通過鞋楦中心、垂直於視線」那個平面多遠（朝鏡頭為正）。 */
function depthOf(view: SurfaceView, point: Vec3): number {
  const f = view.forward;
  return (point[0] - center[0]) * f[0] + (point[1] - center[1]) * f[1] + (point[2] - center[2]) * f[2];
}

/** 有透視時，深度 `depth` 的地方在照片上放大幾倍。 */
function magnify(distance: number | null, depth: number): number {
  return distance === null ? 1 : distance / (distance - depth);
}

function nearestLine(
  surfaces: ReturnType<typeof surfacesOf>,
  at: Vec2,
): (Placed & { distance: number }) | null {
  let best: (Placed & { distance: number }) | null = null;
  for (const surfaceView of surfaces) {
    for (const name of LINES) {
      if (!space.locate(name, 0, surfaceView.side)) continue; // 這條線不在這個半面上
      const near = surfaceView.view.nearest(at, name, space.lines[name]);
      if (!best || near.distance < best.distance) {
        const uv = need(space.locate(name, near.t, surfaceView.side), '線上的位置');
        best = { side: surfaceView.side, uv, snap: { line: name, t: near.t }, distance: near.distance };
      }
    }
  }
  return best;
}

/**
 * 照片上的一個點落在楦面的哪裡。`onPhoto` 是照片平面上相對於鏡頭中心的位置（公釐）。
 * `distance` 有給的話把透視算回去：離鏡頭近的地方在照片上比較大，要先縮回來再找。
 * 深度要打到楦面才知道，所以來回算幾次。`snap` 是要不要吸到基準線（線的兩端才吸）。
 */
function place(
  surfaces: ReturnType<typeof surfacesOf>,
  onPhoto: Vec2,
  distance: number | null,
  snap: boolean,
): Placed | null {
  const first = need(surfaces[0], '視圖').view;
  const axis = first.project(center);
  let depth = 0;
  let found: Placed | null = null;
  let line: (Placed & { distance: number }) | null = null;
  for (let pass = 0; pass < (distance === null ? 1 : 5); pass++) {
    const scale = 1 / magnify(distance, depth);
    const at: Vec2 = [axis[0] + onPhoto[0] * scale, axis[1] + onPhoto[1] * scale];
    let best: { side: ChartId; uv: Vec2; depth: number } | null = null;
    for (const surfaceView of surfaces) {
      const hit = surfaceView.view.hit(at);
      if (hit && (!best || hit.depth > best.depth))
        best = { side: surfaceView.side, uv: hit.uv, depth: hit.depth };
    }
    line = snap ? nearestLine(surfaces, at) : null;
    if (line?.snap && line.distance <= SNAP_MM) {
      // 端點吸在線上：深度用線上那個點的
      depth = depthOf(first, space.lineSpace(line.snap.line, line.snap.t));
    } else if (best) {
      found = { side: best.side, uv: best.uv };
      depth =
        best.depth -
        (center[0] * first.forward[0] + center[1] * first.forward[1] + center[2] * first.forward[2]);
    } else if (line?.snap) {
      // 沒打到楦面（在輪廓外面一點點）：先用最近那條線的深度再試
      depth = depthOf(first, space.lineSpace(line.snap.line, line.snap.t));
    } else {
      return found;
    }
  }
  if (line?.snap && line.distance <= SNAP_MM) return { side: line.side, uv: line.uv, snap: line.snap };
  return found;
}

/** 描一條線：照片上的折線、點幾下、要不要把透視算回去。回傳描出來的線在 3D 的位置。 */
function trace(photo: Photo, edges: readonly string[], clicks: number, correct: boolean) {
  const surfaces = surfacesOf(photo.view);
  const first = need(surfaces[0], '視圖').view;
  const distance = correct ? photo.camera_distance_mm : null;
  const axis = first.project(center);
  // 對位點在照片平面上應該在哪裡（相對於鏡頭中心）。要把透視算回去的話，對位點自己的深度也要算進去
  const onPhotoPlane = (point: Vec3): Vec2 => {
    const flat = first.project(point);
    const scale = magnify(distance, depthOf(first, point));
    return [(flat[0] - axis[0]) * scale, (flat[1] - axis[1]) * scale];
  };
  const toPhotoPlane = align(
    photo.anchors.toe,
    photo.anchors.heel,
    onPhotoPlane(space.lineSpace('front-center', 0)),
    onPhotoPlane(space.lineSpace('back-center', 0)),
  );
  // 照片上要描的那條線：幾條邊頭尾相接。每條邊點 `clicks` 下，邊的兩端（含跨中線的那一點）吸到基準線。
  const placed: Placed[] = [];
  let missed = 0;
  let previous: Vec2 | undefined;
  edges.forEach((id, order) => {
    const line = need(photo.lines[id], `照片上的線 ${id}`);
    const head = need(line[0], '點');
    const tail = need(line.at(-1), '點');
    const reversed =
      previous !== undefined &&
      Math.hypot(head[0] - previous[0], head[1] - previous[1]) >
        Math.hypot(tail[0] - previous[0], tail[1] - previous[1]);
    const pixels = reversed ? [...line].reverse() : line;
    previous = need(pixels.at(-1), '點');
    sampleAlong(pixels, clicks).forEach((pixel, index) => {
      if (order > 0 && index === 0) return; // 和上一條邊共用的那一點已經點過了
      const spot = place(surfaces, toPhotoPlane(pixel), distance, index === 0 || index === clicks - 1);
      if (spot) placed.push(spot);
      else missed += 1;
    });
  });

  // 每個半面各自一段：同一個半面上連續的點用平滑曲線串起來
  const traced: Vec3[] = [];
  let run: Placed[] = [];
  const flush = () => {
    if (run.length >= 2) {
      const chart = space.charts[need(run[0], '點').side];
      for (const cubic of throughPoints(run.map((spot) => spot.uv))) {
        for (const point of refine(flatten(cubic))) traced.push(chart.to3d(point));
      }
    }
    run = [];
  };
  for (const spot of placed) {
    const current = run[0]?.side;
    if (current !== undefined && current !== spot.side) {
      // 換到另一個半面：上一點如果吸在兩個半面共用的線上，它也是新這一段的起點
      const last = need(run.at(-1), '點');
      flush();
      const shared = last.snap ? space.locate(last.snap.line, last.snap.t, spot.side) : null;
      if (shared && last.snap) run.push({ side: spot.side, uv: shared, snap: last.snap });
    } else if (current !== undefined && spot.snap && run.length > 0) {
      // 這一點吸在線上，但被歸到另一個半面：換成這一段所在半面上的位置
      const here = space.locate(spot.snap.line, spot.snap.t, current);
      if (here && spot.side !== current) {
        run.push({ side: current, uv: here, snap: spot.snap });
        continue;
      }
    }
    run.push(spot);
  }
  flush();

  const truth = edges.flatMap((id) => space.edgeSpace(shoe, need(shoe.edges[id], `線 ${id}`)));
  const result = deviation(traced, truth);
  return {
    clicks,
    missed,
    snapped: placed
      .filter((spot) => spot.snap)
      .map((spot) => ({ line: spot.snap?.line, t: round(spot.snap?.t ?? NaN, 4) })),
    off_line_mm: { mean: round(result.mean), p90: round(result.p90), max: round(result.max) },
    uncovered_mm: { max: round(result.uncovered) },
  };
}

// 要描的線：鞋頭片後緣那條跨過鞋頭中線的線。外側視圖看得到外側那一半，內側視圖看得到內側那一半，俯視兩半都看得到。
const TARGET: Record<string, string[]> = {
  lateral: ['e_capl'],
  medial: ['e_capm'],
  top: ['e_capl', 'e_capm'],
};
const truthEnds = {
  e_capl: [shoe.points[need(shoe.edges.e_capl, '線').from], shoe.points[need(shoe.edges.e_capl, '線').to]],
  e_capm: [shoe.points[need(shoe.edges.e_capm, '線').from], shoe.points[need(shoe.edges.e_capm, '線').to]],
};

const results: Record<string, unknown> = {};
for (const [name, photo] of Object.entries(photos)) {
  const edges = need(TARGET[photo.view], '要描的線');
  results[name] = {
    view: photo.view,
    camera_distance_mm: photo.camera_distance_mm,
    edges,
    as_is: [3, 5, 9].map((clicks) => trace(photo, edges, clicks, false)),
    ...(photo.camera_distance_mm === null
      ? {}
      : { perspective_undone: [5].map((clicks) => trace(photo, edges, clicks, true)) }),
  };
}
console.log(JSON.stringify({ snap_mm: SNAP_MM, truth_ends: truthEnds, photos: results }, null, 1));
