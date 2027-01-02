/// <reference lib="dom" />
// 技術驗證七的編輯頁：兩個側面圖，直接在上面拖節點、用鋼筆描線、墊一張照片。
//
// 所有修改都經過操作層：拖曳的過程是「從按下時的文件套一次移動」的預覽，放開才記一步。
// 這是驗證用的頁面，介面只做到能量速度、能描一條線。通過之後在 apps/ 重寫。
import { seededRandom, type Vec2 } from '@shoemaker/geom';
import {
  apply,
  describeRejection,
  LINE_CHARTS,
  newId,
  parseShoe,
  parseShoeText,
  perform,
  redo,
  roundCoordinate,
  roundRatio,
  serializeShoe,
  startHistory,
  undo,
  type ChartId,
  type DatumLineId,
  type History,
  type Operation,
  type Point,
  type Shoe,
} from '@shoemaker/model';
import type { ChartsFile, SurfaceFile, Vec3 } from '../s2_last_charts/charts';
import { align, deviation, sampleAlong, throughPoints } from './compare';
import { LastSpace, makeBusy } from './space';
import { stretch, VIEW_AXES } from './view';

interface PhotoData {
  url: string;
  width: number;
  height: number;
  anchors: { toe: [number, number]; heel: [number, number] };
  lines: Record<string, [number, number][]>;
}
interface PageData {
  surface: SurfaceFile;
  charts: ChartsFile;
  shoe: unknown;
  photos: Record<string, PhotoData>;
}
declare global {
  interface Window {
    __DATA: PageData;
    __spike: ReturnType<typeof makeApi>;
  }
}

const SIDES: readonly ChartId[] = ['lateral', 'medial'];
const LINES: readonly DatumLineId[] = ['front-center', 'back-center', 'feather-medial', 'feather-lateral'];
const MARGIN = 14; // 視圖四周留白（公釐）
const SNAP_POINT = 2.5; // 離既有的點這麼近就接上去（畫面上的公釐）
const SNAP_LINE = 3; // 離基準線這麼近就吸上去
const SHADE_SCALE = 4; // 楦面明暗圖每公釐幾個像素
const SVG = 'http://www.w3.org/2000/svg';

function need<T>(value: T | undefined | null, what: string): T {
  if (value === undefined || value === null) throw new Error(`找不到${what}`);
  return value;
}
function el<K extends keyof SVGElementTagNameMap>(name: K, attributes: Record<string, string | number> = {}) {
  const node = document.createElementNS(SVG, name);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, String(value));
  return node;
}

const data = window.__DATA;
const space = new LastSpace(data.surface, data.charts);
const example = parseShoe(data.shoe);
const context = { locate: space.locate };

let history: History = startHistory(example);
/** 拖曳中的暫時結果；沒有在拖就是 null */
let preview: Shoe | null = null;
let tool: 'move' | 'pen' = 'move';
let redrawMode: 'patch' | 'full' = 'patch';
let random = seededRandom(20270101);
const handlerTimes: number[] = [];
const frameTimes: number[] = [];
const current = () => preview ?? history.shoe;

const status = need(document.getElementById('status'), '狀態列');
function say(text: string, warn = false) {
  status.textContent = text;
  status.className = warn ? 'warn' : '';
}

// ── 每個側面圖一層
interface Layer {
  side: ChartId;
  svg: SVGSVGElement;
  flipped: SVGGElement;
  photo: SVGGElement;
  edges: SVGGElement;
  nodes: SVGGElement;
  pen: SVGPathElement;
  edgeNodes: Map<string, SVGPathElement>;
  pointNodes: Map<string, SVGCircleElement>;
  /** 照片上的像素換成這個視圖的位置；沒有照片就是 null */
  photoToView: ((pixel: Vec2) => Vec2) | null;
}

/** 楦面的明暗圖，畫在畫布上再變成一張圖。只是讓人看得出立體感，和編輯無關。 */
function shade(side: ChartId): string {
  const view = space.views[side];
  const chart = space.charts[side];
  const axes = VIEW_AXES[side];
  const width = Math.ceil((view.high[0] - view.low[0]) * SHADE_SCALE);
  const height = Math.ceil((view.high[1] - view.low[1]) * SHADE_SCALE);
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  const pen = need(canvas.getContext('2d'), '畫布');
  const light = [-0.35, 0.5, 0.79];
  chart.triangles.forEach((triangle, index) => {
    if (!view.facing[index]) return;
    const [a, b, c] = triangle.map((vertex) => need(chart.points[vertex], '頂點')) as [Vec3, Vec3, Vec3];
    const u: Vec3 = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
    const v: Vec3 = [c[0] - a[0], c[1] - a[1], c[2] - a[2]];
    let n: Vec3 = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]];
    const length = Math.hypot(n[0], n[1], n[2]) || 1;
    n = [n[0] / length, n[1] / length, n[2] / length];
    const dot = (w: Vec3) => n[0] * w[0] + n[1] * w[1] + n[2] * w[2];
    let inView = [dot(axes.right), dot(axes.up), dot(view.forward)];
    if ((inView[2] ?? 0) < 0) inView = inView.map((value) => -value);
    const lit = Math.max(
      0,
      (inView[0] ?? 0) * need(light[0], '光') +
        (inView[1] ?? 0) * need(light[1], '光') +
        (inView[2] ?? 0) * need(light[2], '光'),
    );
    const gray = Math.round(255 * (0.62 + 0.36 * lit));
    const color = `rgb(${[gray, Math.round(gray * 0.985), Math.round(gray * 0.96)].join(',')})`;
    pen.fillStyle = color;
    pen.strokeStyle = color;
    pen.beginPath();
    triangle.forEach((vertex, k) => {
      const [x, y] = need(view.projected[vertex], '頂點');
      const px = (x - view.low[0]) * SHADE_SCALE;
      const py = (view.high[1] - y) * SHADE_SCALE;
      if (k === 0) pen.moveTo(px, py);
      else pen.lineTo(px, py);
    });
    pen.closePath();
    pen.fill();
    pen.stroke();
  });
  return canvas.toDataURL('image/png');
}

function pathOf(points: readonly Vec2[]): string {
  return 'M' + points.map(([x, y]) => `${x.toFixed(2)} ${y.toFixed(2)}`).join('L');
}

function buildLayer(side: ChartId): Layer {
  const view = space.views[side];
  const svg = need(document.getElementById(side), `視圖 ${side}`) as unknown as SVGSVGElement;
  const [lowX, lowY] = view.low;
  const [highX, highY] = view.high;
  svg.setAttribute(
    'viewBox',
    [lowX - MARGIN, -(highY + MARGIN), highX - lowX + 2 * MARGIN, highY - lowY + 2 * MARGIN].join(' '),
  );
  svg.append(
    el('image', { href: shade(side), x: lowX, y: -highY, width: highX - lowX, height: highY - lowY }),
  );
  const photo = el('g', { class: 'photo' });
  const flipped = el('g', { transform: 'scale(1,-1)' });
  const datum = el('g', { class: 'datum' });
  for (const name of LINES) {
    if (!LINE_CHARTS[name].includes(side)) continue;
    datum.append(el('path', { d: pathOf(space.lines[name].points.map((point) => view.project(point))) }));
  }
  const edges = el('g', { class: 'edges' });
  const pen = el('path', { class: 'pen', d: '' });
  const nodes = el('g', { class: 'nodes' });
  flipped.append(datum, edges, pen, nodes);
  svg.append(photo, flipped);
  return {
    side,
    svg,
    flipped,
    photo,
    edges,
    nodes,
    pen,
    edgeNodes: new Map(),
    pointNodes: new Map(),
    photoToView: null,
  };
}

const layers: Record<ChartId, Layer> = { lateral: buildLayer('lateral'), medial: buildLayer('medial') };

function toView(layer: Layer, client: { clientX: number; clientY: number }): Vec2 {
  const matrix = need(layer.flipped.getScreenCTM(), '座標轉換');
  const point = new DOMPoint(client.clientX, client.clientY).matrixTransform(matrix.inverse());
  return [point.x, point.y];
}
function toClient(layer: Layer, at: Vec2): Vec2 {
  const matrix = need(layer.flipped.getScreenCTM(), '座標轉換');
  const point = new DOMPoint(at[0], at[1]).matrixTransform(matrix);
  return [point.x, point.y];
}

// ── 畫線與點
function edgePath(shoe: Shoe, id: string, side: ChartId): string | null {
  const edge = shoe.edges[id];
  if (!edge) return null;
  const line = space.edgeView(shoe, edge, side);
  return line ? pathOf(line) : null;
}

/** 整個重建：文件換了一份（開檔、復原、放開滑鼠之後）才用。 */
function renderAll() {
  const shoe = current();
  for (const side of SIDES) {
    const layer = layers[side];
    layer.edges.replaceChildren();
    layer.nodes.replaceChildren();
    layer.edgeNodes.clear();
    layer.pointNodes.clear();
    for (const id of Object.keys(shoe.edges)) {
      const d = edgePath(shoe, id, side);
      if (d === null) continue;
      const node = el('path', { d, 'data-edge': id });
      layer.edges.append(node);
      layer.edgeNodes.set(id, node);
    }
    for (const [id, point] of Object.entries(shoe.points)) {
      const at = space.inView(point, side);
      if (!at) continue;
      const node = el('circle', {
        cx: at[0],
        cy: at[1],
        r: 1.5,
        'data-point': id,
        class: 'at' in point ? 'free' : 'on-line',
      });
      layer.nodes.append(node);
      layer.pointNodes.set(id, node);
    }
  }
  const counts = need(document.getElementById('counts'), '計數');
  const size = (record: object) => String(Object.keys(record).length);
  counts.textContent = `${size(shoe.points)} 個點、${size(shoe.edges)} 條線，第 ${String(shoe.revision)} 版`;
}

/** 只更新指定的線與點在畫面上的位置。 */
function redraw(shoe: Shoe, edgeIds: Iterable<string>, pointIds: Iterable<string>) {
  for (const side of SIDES) {
    const layer = layers[side];
    for (const id of edgeIds) {
      const node = layer.edgeNodes.get(id);
      if (!node) continue;
      const d = edgePath(shoe, id, side);
      if (d !== null) node.setAttribute('d', d);
    }
    for (const id of pointIds) {
      const node = layer.pointNodes.get(id);
      const point = shoe.points[id];
      const at = point ? space.inView(point, side) : null;
      if (!node || !at) continue;
      node.setAttribute('cx', String(at[0]));
      node.setAttribute('cy', String(at[1]));
    }
  }
}

function incident(shoe: Shoe, pointId: string): string[] {
  return Object.entries(shoe.edges)
    .filter(([, edge]) => edge.from === pointId || edge.to === pointId)
    .map(([id]) => id);
}

// ── 拖節點
let drag: { id: string; side: ChartId; base: Shoe; last: Operation | null; frame: number } | null = null;

function moveTo(layer: Layer, at: Vec2) {
  if (!drag) return;
  const view = space.views[layer.side];
  const point = need(drag.base.points[drag.id], '點');
  let to: Point;
  if ('at' in point) {
    const hit = view.hit(at);
    if (!hit) return; // 拖到輪廓外面：停在上一個位置
    to = { on: layer.side, at: [roundCoordinate(hit.uv[0]), roundCoordinate(hit.uv[1])] };
    tellPrecision(stretch(hit.jacobian));
  } else {
    // 掛在基準線上的點只沿著那條線滑
    const near = view.nearest(at, point.on, space.lines[point.on]);
    to = { on: point.on, t: roundRatio(near.t) };
  }
  const operation: Operation = { op: 'move-point', id: drag.id, to };
  const outcome = apply(drag.base, operation, context);
  if (!outcome.ok) return; // 被拒絕（例如疊到另一個點上）：停在上一個位置
  drag.last = operation;
  preview = outcome.shoe;
  if (redrawMode === 'patch') redraw(preview, incident(preview, drag.id), [drag.id]);
  else redraw(preview, Object.keys(preview.edges), Object.keys(preview.points));
}

function tellPrecision(factor: number) {
  const text = `這個位置：畫面上移 1 mm，楦面上移 ${factor.toFixed(1)} mm`;
  if (factor > 3) say(`${text}。這裡的楦面幾乎側對著你，建議換一個視圖來調`, true);
  else say(text);
}

function endDrag() {
  if (!drag) return;
  cancelAnimationFrame(drag.frame);
  if (drag.last) {
    const done = perform(history, drag.last, context);
    if (done.ok) history = done.history;
  }
  preview = null;
  drag = null;
  renderAll();
}

// ── 鋼筆：點幾下，按 Enter 串成一條平滑的線
interface Click {
  side: ChartId;
  uv: Vec2;
  snap: { line: DatumLineId; t: number } | null;
  existing: string | null;
}
let penClicks: Click[] = [];

function drawPen() {
  for (const side of SIDES) {
    const view = space.views[side];
    const points = penClicks.filter((click) => click.side === side).map((click) => view.show(click.uv));
    layers[side].pen.setAttribute('d', points.length > 0 ? pathOf(points) + 'M0 0' : '');
  }
  say(
    penClicks.length === 0
      ? '鋼筆：在楦面上點幾下。靠近基準線或既有的點會吸上去。按 Enter 完成，Esc 取消'
      : `鋼筆：已經點了 ${String(penClicks.length)} 下。要跨到另一個半面，先點在中線上，再到另一個視圖繼續`,
  );
}

function penClick(layer: Layer, at: Vec2) {
  const side = layer.side;
  const view = space.views[side];
  const shoe = current();
  for (const [id, point] of Object.entries(shoe.points)) {
    const where = space.inView(point, side);
    if (!where || Math.hypot(where[0] - at[0], where[1] - at[1]) > SNAP_POINT) continue;
    const uv = need(space.onChart(point, side), '點的位置');
    penClicks.push({ side, uv, existing: id, snap: 'at' in point ? null : { line: point.on, t: point.t } });
    drawPen();
    return;
  }
  let best: { line: DatumLineId; t: number; distance: number } | null = null;
  for (const name of LINES) {
    if (!LINE_CHARTS[name].includes(side)) continue;
    const near = view.nearest(at, name, space.lines[name]);
    if (near.distance <= SNAP_LINE && (!best || near.distance < best.distance)) {
      best = { line: name, t: roundRatio(near.t), distance: near.distance };
    }
  }
  if (best) {
    const uv = need(space.locate(best.line, best.t, side), '線上的位置');
    penClicks.push({ side, uv, existing: null, snap: { line: best.line, t: best.t } });
    drawPen();
    return;
  }
  const hit = view.hit(at);
  if (!hit) {
    say('這裡沒有楦面', true);
    return;
  }
  penClicks.push({ side, uv: hit.uv, existing: null, snap: null });
  drawPen();
}

/** 把點過的位置變成線：同一個半面上連續的點串成一段平滑曲線，每兩下之間是一條邊。 */
function finishPen(): { ok: boolean; edges: string[]; message: string } {
  const clicks = penClicks;
  penClicks = [];
  drawPen();
  // 換到另一個半面時，上一點要吸在兩個半面共用的線上，它同時是下一段的起點
  const runs: Click[][] = [];
  let run: Click[] = [];
  for (const click of clicks) {
    const last = run.at(-1);
    if (last && last.side !== click.side) {
      runs.push(run);
      const shared = last.snap ? space.locate(last.snap.line, last.snap.t, click.side) : null;
      run = shared ? [{ ...last, side: click.side, uv: shared }] : [];
    }
    run.push(click);
  }
  runs.push(run);

  let next = history;
  const made: string[] = [];
  const known = new Map<string, string>(); // 這次新加的點：位置的代號 → 點的代號
  const taken = (id: string) =>
    Object.hasOwn(next.shoe.points, id) || Object.hasOwn(next.shoe.edges, id) || made.includes(id);
  const keyOf = (click: Click) =>
    click.snap
      ? `${click.snap.line}@${String(click.snap.t)}`
      : `${click.side}@${click.uv[0].toFixed(6)},${click.uv[1].toFixed(6)}`;
  for (const part of runs) {
    if (part.length < 2) continue;
    const side = need(part[0], '點').side;
    const cubics = throughPoints(part.map((click) => click.uv));
    for (let k = 0; k + 1 < part.length; k++) {
      const points: Record<string, Point> = {};
      const idOf = (click: Click): string => {
        if (click.existing) return click.existing;
        const key = keyOf(click);
        const seen = known.get(key);
        if (seen) return seen;
        const id = newId(
          'point',
          random,
          (candidate) => taken(candidate) || Object.hasOwn(points, candidate),
        );
        known.set(key, id);
        points[id] = click.snap
          ? { on: click.snap.line, t: click.snap.t }
          : { on: click.side, at: [roundCoordinate(click.uv[0]), roundCoordinate(click.uv[1])] };
        return id;
      };
      const [p1, c1, c2, p2] = need(cubics[k], '曲線');
      const from = idOf(need(part[k], '點'));
      const to = idOf(need(part[k + 1], '點'));
      const id = newId('edge', random, taken);
      const operation: Operation = {
        op: 'add-edge',
        id,
        edge: {
          on: side,
          from,
          to,
          h1: [roundCoordinate(c1[0] - p1[0]), roundCoordinate(c1[1] - p1[1])],
          h2: [roundCoordinate(c2[0] - p2[0]), roundCoordinate(c2[1] - p2[1])],
        },
        ...(Object.keys(points).length > 0 ? { points } : {}),
      };
      const done = perform(next, operation, context);
      if (!done.ok) {
        const message = `這條線加不進去：${done.rejections.map(describeRejection).join('；')}`;
        say(message, true);
        return { ok: false, edges: [], message };
      }
      next = done.history;
      made.push(id);
    }
  }
  history = next;
  renderAll();
  const message = made.length > 0 ? `加了 ${String(made.length)} 條邊` : '至少要點兩下';
  say(message, made.length === 0);
  return { ok: made.length > 0, edges: made, message };
}

// ── 照片
function setPhoto(
  side: ChartId,
  photo: { url: string; width: number; height: number },
  toe: Vec2,
  heel: Vec2,
) {
  const layer = layers[side];
  const view = space.views[side];
  const map = align(
    toe,
    heel,
    view.project(space.lineSpace('front-center', 0)),
    view.project(space.lineSpace('back-center', 0)),
  );
  placePhoto(layer, photo, map);
}

function placePhoto(
  layer: Layer,
  photo: { url: string; width: number; height: number },
  map: (pixel: Vec2) => Vec2,
) {
  const origin = map([0, 0]);
  const right = map([1, 0]);
  const down = map([0, 1]);
  // 這一層沒有上下翻面，所以 y 要反過來
  const matrix = [
    right[0] - origin[0],
    -(right[1] - origin[1]),
    down[0] - origin[0],
    -(down[1] - origin[1]),
    origin[0],
    -origin[1],
  ];
  layer.photo.replaceChildren(
    el('image', {
      href: photo.url,
      width: photo.width,
      height: photo.height,
      transform: `matrix(${matrix.join(' ')})`,
      opacity: 0.6,
    }),
  );
  layer.photoToView = map;
}

/** 自己選的照片：先大略放進視圖，再請使用者在照片上點鞋頭尖與後跟底。 */
let aligning: { side: ChartId; photo: { url: string; width: number; height: number }; picks: Vec2[] } | null =
  null;

function startAligning(side: ChartId, photo: { url: string; width: number; height: number }) {
  const view = space.views[side];
  const scale = (view.high[0] - view.low[0]) / photo.width;
  const top = (view.high[1] + view.low[1]) / 2 + (photo.height * scale) / 2;
  placePhoto(layers[side], photo, ([x, y]) => [view.low[0] + x * scale, top - y * scale]);
  aligning = { side, photo, picks: [] };
  say('對位：在照片上點鞋頭尖，再點後跟底');
}

function alignClick(layer: Layer, at: Vec2) {
  if (aligning?.side !== layer.side) return;
  const view = space.views[layer.side];
  const scale = (view.high[0] - view.low[0]) / aligning.photo.width;
  const top = (view.high[1] + view.low[1]) / 2 + (aligning.photo.height * scale) / 2;
  aligning.picks.push([(at[0] - view.low[0]) / scale, (top - at[1]) / scale]);
  if (aligning.picks.length < 2) {
    say('對位：再點後跟底');
    return;
  }
  setPhoto(aligning.side, aligning.photo, need(aligning.picks[0], '點'), need(aligning.picks[1], '點'));
  aligning = null;
  say('照片對好了。照片有透視時，離對位點越遠、越靠近鏡頭的地方會偏幾公釐');
}

// ── 事件
for (const side of SIDES) {
  const layer = layers[side];
  layer.svg.addEventListener('pointerdown', (event) => {
    const at = toView(layer, event);
    if (aligning) {
      alignClick(layer, at);
      return;
    }
    if (tool === 'pen') {
      penClick(layer, at);
      return;
    }
    const id = (event.target as Element).getAttribute('data-point');
    if (!id) return;
    const point = need(history.shoe.points[id], '點');
    if ('at' in point && point.on !== side) return;
    const tick = () => {
      frameTimes.push(performance.now());
      if (drag) drag.frame = requestAnimationFrame(tick);
    };
    drag = { id, side, base: history.shoe, last: null, frame: requestAnimationFrame(tick) };
    layer.svg.setPointerCapture(event.pointerId);
    event.preventDefault();
  });
  layer.svg.addEventListener('pointermove', (event) => {
    if (!drag) {
      if (tool !== 'move' || aligning) return;
      const hit = space.views[side].hit(toView(layer, event));
      if (hit) tellPrecision(stretch(hit.jacobian));
      return;
    }
    if (drag.side !== side) return;
    const started = performance.now();
    moveTo(layer, toView(layer, event));
    handlerTimes.push(performance.now() - started);
  });
  layer.svg.addEventListener('pointerup', endDrag);
  layer.svg.addEventListener('pointercancel', endDrag);
}

function setTool(name: 'move' | 'pen') {
  tool = name;
  penClicks = [];
  document.body.dataset.tool = name;
  if (name === 'pen') drawPen();
  else say('移動：拖一個節點。掛在基準線上的點（空心）只沿著那條線滑');
}

function step(direction: 'undo' | 'redo') {
  const next = direction === 'undo' ? undo(history) : redo(history);
  if (!next) {
    say(direction === 'undo' ? '沒有可以復原的' : '沒有可以重做的', true);
    return;
  }
  history = next;
  renderAll();
}

function load(shoe: Shoe) {
  history = startHistory(shoe);
  preview = null;
  penClicks = [];
  renderAll();
}

function blank(): Shoe {
  return parseShoe({
    ...(data.shoe as Record<string, unknown>),
    revision: 0,
    points: {},
    edges: {},
    parts: {},
    groups: {},
    colorways: {},
    materials: {},
  });
}

function on(id: string, handler: () => void) {
  need(document.getElementById(id), `按鈕 ${id}`).addEventListener('click', handler);
}
on('tool-move', () => {
  setTool('move');
});
on('tool-pen', () => {
  setTool('pen');
});
on('pen-finish', () => finishPen());
on('undo', () => {
  step('undo');
});
on('redo', () => {
  step('redo');
});
on('new-blank', () => {
  load(blank());
});
on('new-example', () => {
  load(example);
});
on('save', () => {
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([serializeShoe(history.shoe)], { type: 'application/json' }));
  link.download = 'design.shoe.json';
  link.click();
});
need(document.getElementById('open'), '開檔').addEventListener('change', (event) => {
  const file = (event.target as HTMLInputElement).files?.[0];
  if (!file) return;
  void file.text().then((text) => {
    try {
      load(parseShoeText(text));
      say('開好了');
    } catch (error) {
      say(`這個檔開不了：${error instanceof Error ? error.message : String(error)}`, true);
    }
  });
});
for (const side of SIDES) {
  need(document.getElementById(`photo-${side}`), '照片').addEventListener('change', (event) => {
    const file = (event.target as HTMLInputElement).files?.[0];
    if (!file) return;
    const url = URL.createObjectURL(file);
    const image = new Image();
    image.onload = () => {
      startAligning(side, { url, width: image.naturalWidth, height: image.naturalHeight });
    };
    image.src = url;
  });
  on(`demo-photo-${side}`, () => {
    const photo = need(data.photos[`${side}-1500`], '示範照片');
    setPhoto(side, photo, photo.anchors.toe, photo.anchors.heel);
    say('放了一張示範照片（示範鞋楦自己做的圖，鏡頭距離 1.5 公尺）');
  });
}
document.addEventListener('keydown', (event) => {
  if (event.key === 'Enter' && tool === 'pen') finishPen();
  if (event.key === 'Escape') {
    penClicks = [];
    aligning = null;
    drawPen();
  }
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'z') {
    step(event.shiftKey ? 'redo' : 'undo');
    event.preventDefault();
  }
});

// ── 給自動測試用的入口
function makeApi() {
  return {
    ready: true,
    reset(kind: 'example' | 'blank' | 'busy', target = 200) {
      random = seededRandom(20270101);
      load(kind === 'example' ? example : kind === 'blank' ? blank() : makeBusy(space, example, target));
      return this.counts();
    },
    counts() {
      const shoe = history.shoe;
      return {
        points: Object.keys(shoe.points).length,
        edges: Object.keys(shoe.edges).length,
        revision: shoe.revision,
        undoable: history.past.length,
      };
    },
    setTool,
    setRedraw(mode: 'patch' | 'full') {
      redrawMode = mode;
    },
    finishPen,
    undo: () => {
      step('undo');
    },
    redo: () => {
      step('redo');
    },
    /** 挑一個適合拿來拖的點：在這個半面上、連著最多條線、離視圖中心最近。 */
    pickNode(side: ChartId) {
      const shoe = history.shoe;
      const view = space.views[side];
      const middle: Vec2 = [(view.low[0] + view.high[0]) / 2, (view.low[1] + view.high[1]) / 2];
      let best: { id: string; incident: number; distance: number; at: Vec2 } | null = null;
      for (const [id, point] of Object.entries(shoe.points)) {
        if (!('at' in point) || point.on !== side) continue;
        const at = need(space.inView(point, side), '點的位置');
        const count = incident(shoe, id).length;
        const distance = Math.hypot(at[0] - middle[0], at[1] - middle[1]);
        if (!best || count > best.incident || (count === best.incident && distance < best.distance)) {
          best = { id, incident: count, distance, at };
        }
      }
      const found = need(best, '可以拖的點');
      return { id: found.id, incident: found.incident, client: toClient(layers[side], found.at) };
    },
    toClient: (side: ChartId, at: Vec2) => toClient(layers[side], at),
    /** 把內建的照片墊到視圖底下，用它記錄的兩個對位點對好。 */
    setPhoto(side: ChartId, name: string) {
      const photo = need(data.photos[name], `照片 ${name}`);
      setPhoto(side, photo, photo.anchors.toe, photo.anchors.heel);
    },
    photoAnchors: (name: string) => need(data.photos[name], `照片 ${name}`).anchors,
    /** 照片上的一個像素現在在螢幕的哪裡。 */
    photoToClient(side: ChartId, pixel: Vec2) {
      const layer = layers[side];
      return toClient(layer, need(layer.photoToView, '照片')(pixel));
    },
    /** 沿著照片上的一條線等距取幾個點，回傳它們在螢幕上的位置。自動測試照著這些位置點。 */
    traceClicks(side: ChartId, name: string, edge: string, count: number) {
      const layer = layers[side];
      const line = need(need(data.photos[name], '照片').lines[edge], '線');
      const map = need(layer.photoToView, '照片');
      return sampleAlong(line, count).map((pixel) => toClient(layer, map(pixel)));
    },
    /** 基準線上的一個位置在螢幕的哪裡。 */
    lineClient: (side: ChartId, line: DatumLineId, t: number) =>
      toClient(layers[side], space.views[side].project(space.lineSpace(line, t))),
    timings: () => ({ handler: [...handlerTimes], frames: [...frameTimes] }),
    clearTimings() {
      handlerTimes.length = 0;
      frameTimes.length = 0;
    },
    text: () => serializeShoe(history.shoe),
    load(text: string) {
      load(parseShoeText(text));
      return this.counts();
    },
    /** 現在文件裡所有的線，和範例設計裡指定的幾條線差多遠。 */
    compare(truthIds: string[]) {
      const shoe = history.shoe;
      const traced = Object.values(shoe.edges).flatMap((edge) => space.edgeSpace(shoe, edge));
      const truth = truthIds.flatMap((id) => space.edgeSpace(example, need(example.edges[id], `線 ${id}`)));
      return deviation(traced, truth);
    },
    points: () => history.shoe.points,
    status: () => status.textContent,
  };
}
window.__spike = makeApi();
setTool('move');
renderAll();
