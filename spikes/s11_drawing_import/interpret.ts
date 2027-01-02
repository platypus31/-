// 匯入流程第二段：判讀。圖面資料 + 匯入設定 → 每個視圖畫了哪些零件、車線、鞋眼、對位記號。
//
// 這一段只看「畫法的慣例」：哪個圖層是哪個視圖、封閉的色塊是零件、沿邊的線是車線、小圓是鞋眼、
// 名稱對到目錄的哪個零件種類。慣例全部從匯入設定來；設定沒有涵蓋到的東西列進 `notes`，不猜。
// 它不知道來源是什麼格式，也不知道鞋楦長什麼樣子。
import type { Cubic, Vec2 } from '@shoemaker/geom';
import type { Drawing, Layer, Loop, Node, Shape } from './drawing';
import {
  nameIn,
  plainName,
  ROLE_KEYS,
  VIEW_KEYS,
  type ImportSettings,
  type RoleKey,
  type ViewKey,
} from './settings';
import { at, sampleCubic } from './util';

/** 報告裡的一條說明：什麼東西、在哪裡、為什麼沒有匯入（或怎麼處理的）。 */
export interface Note {
  readonly kind: string;
  readonly where: string;
  readonly reason: string;
}

export interface DrawnPart {
  /** 圖上寫的名稱 */
  readonly name: string;
  /** 對到的目錄編號；對不上是 null */
  readonly code: string | null;
  readonly fill: string | null;
  readonly outer: Loop;
  readonly holes: readonly Loop[];
  readonly where: string;
}

export interface DrawnLine {
  readonly segments: readonly Cubic[];
  /** 虛線的樣式（公釐）；空的是實線 */
  readonly dash: readonly number[];
  readonly width: number;
  readonly color: string;
  readonly where: string;
}

export interface DrawnEyelet {
  readonly center: Vec2;
  readonly radius: number;
  readonly color: string | null;
  readonly where: string;
}

export type MarkName = 'a' | 'b' | 'c';

export interface ViewDrawing {
  readonly view: ViewKey;
  /** 這個視圖的圖層在圖上叫什麼 */
  readonly layer: string;
  /** 由下往上 */
  readonly parts: readonly DrawnPart[];
  readonly lines: readonly DrawnLine[];
  readonly eyelets: readonly DrawnEyelet[];
  readonly marks: Readonly<Partial<Record<MarkName, Vec2>>>;
}

export interface Interpretation {
  readonly views: readonly ViewDrawing[];
  readonly notes: readonly Note[];
}

/** 名稱 → 目錄編號。對不上（或同名的不只一個）回傳 null。 */
export type Resolve = (name: string) => string | null;

export interface CatalogEntry {
  readonly code: string;
  readonly zh: string;
  readonly en: string;
  readonly role: string;
}

/** 用目錄的中英文名稱與設定裡的別名做出查名稱的函式。只認「零件」，特徵、加工那些條目不算。 */
export function catalogResolver(components: readonly CatalogEntry[], settings: ImportSettings): Resolve {
  const byName = new Map<string, Set<string>>();
  const known = new Set<string>();
  for (const entry of components) {
    if (entry.role !== 'part') continue;
    known.add(entry.code);
    for (const name of [entry.zh, entry.en]) {
      const plain = plainName(name);
      const codes = byName.get(plain) ?? new Set<string>();
      codes.add(entry.code);
      byName.set(plain, codes);
    }
  }
  const aliases = new Map(
    Object.entries(settings.parts.aliases).map(([name, code]) => [plainName(name), code]),
  );
  return (name) => {
    const plain = plainName(name);
    const alias = aliases.get(plain);
    if (alias !== undefined) return known.has(alias) ? alias : null;
    const codes = byName.get(plain);
    return codes?.size === 1 ? at([...codes], 0) : null;
  };
}

/** 一圈路徑取樣成折線（不重複起點）。 */
export function loopPoints(loop: Loop, per = 8): Vec2[] {
  const points: Vec2[] = [];
  loop.segments.forEach((segment, index) => {
    const samples = sampleCubic(segment, per);
    points.push(...(index === 0 ? samples : samples.slice(1)));
  });
  if (loop.closed && points.length > 1) points.pop();
  return points;
}

/** 多邊形的有向面積（最後一點接回第一點）。 */
export function ringArea(points: readonly Vec2[]): number {
  let doubled = 0;
  for (let k = 0; k < points.length; k++) {
    const [a, b] = [at(points, k), at(points, (k + 1) % points.length)];
    doubled += a[0] * b[1] - a[1] * b[0];
  }
  return doubled / 2;
}

function box(points: readonly Vec2[]): { low: Vec2; high: Vec2 } {
  let [lowX, lowY, highX, highY] = [Infinity, Infinity, -Infinity, -Infinity];
  for (const [x, y] of points) {
    lowX = Math.min(lowX, x);
    lowY = Math.min(lowY, y);
    highX = Math.max(highX, x);
    highY = Math.max(highY, y);
  }
  return { low: [lowX, lowY], high: [highX, highY] };
}

function shapesIn(
  nodes: readonly Node[],
  path: string,
  group = '',
): { shape: Shape; where: string; group: string }[] {
  const found: { shape: Shape; where: string; group: string }[] = [];
  for (const node of nodes) {
    if (node.kind === 'shape')
      found.push({ shape: node, where: `${path}/${node.name || `<${node.origin}>`}`, group });
    else found.push(...shapesIn(node.children, `${path}/${node.name}`, node.name || group));
  }
  return found;
}

function roleOf(layer: Layer, settings: ImportSettings): RoleKey | null {
  return ROLE_KEYS.find((role) => nameIn(layer.name, settings.roles[role])) ?? null;
}

export function interpret(drawing: Drawing, settings: ImportSettings, resolve: Resolve): Interpretation {
  const notes: Note[] = [];
  const note = (kind: string, where: string, reason: string) => notes.push({ kind, where, reason });
  const views = new Map<ViewKey, ViewDrawing>();

  const readView = (view: ViewKey, layer: Layer, path: string) => {
    const parts: DrawnPart[] = [];
    const lines: DrawnLine[] = [];
    const eyelets: DrawnEyelet[] = [];
    const marks: Partial<Record<MarkName, Vec2>> = {};
    const here = `${path}/${layer.name}`;
    if (view === 'bottom') {
      note('view-skipped', here, '底面圖這一版不匯入：鞋底的外形之後由鞋底套件處理');
      views.set(view, { view, layer: layer.name, parts, lines, eyelets, marks });
      return;
    }
    for (const child of layer.children) {
      if (child.kind === 'shape') {
        note(
          'no-role',
          `${here}/${child.name || `<${child.origin}>`}`,
          '直接放在視圖圖層底下、沒有分到子圖層的形狀：設定沒有說它是什麼',
        );
        continue;
      }
      const role = roleOf(child, settings);
      const inside = `${here}/${child.name}`;
      if (role === null) {
        note('layer-unknown', inside, '設定裡沒有這個子圖層的名稱，裡面的東西沒有匯入');
        continue;
      }
      const shapes = shapesIn(child.children, inside);
      if (role === 'sole') {
        note('sole-skipped', inside, `鞋底的色塊這一版不匯入（${String(shapes.length)} 個形狀）`);
      } else if (role === 'template') {
        for (const sub of child.children) {
          if (sub.kind !== 'layer' || !nameIn(sub.name, settings.roles.marks)) continue;
          for (const mark of sub.children) {
            if (mark.kind !== 'layer') continue;
            const which = (['a', 'b', 'c'] as const).find((key) =>
              nameIn(mark.name, settings.registration.marks.names[key]),
            );
            if (which === undefined) continue;
            const points = shapesIn(mark.children, '').flatMap(({ shape }) =>
              shape.loops.flatMap((loop) => loopPoints(loop)),
            );
            if (points.length === 0) continue;
            const { low, high } = box(points);
            marks[which] = [(low[0] + high[0]) / 2, (low[1] + high[1]) / 2];
          }
        }
      } else if (role === 'upper') {
        for (const { shape, where, group } of shapes) {
          const closed = shape.loops.filter((loop) => loop.closed && loop.segments.length > 0);
          if (closed.length === 0 || closed.length !== shape.loops.length) {
            note('not-a-part', where, '鞋面圖層裡沒有封口的路徑：不當成零件');
            continue;
          }
          if (shape.fill === null) {
            note('not-a-part', where, '鞋面圖層裡沒有填色的路徑：不當成零件');
            continue;
          }
          const sized = closed
            .map((loop) => ({ loop, area: Math.abs(ringArea(loopPoints(loop))) }))
            .sort((a, b) => b.area - a.area);
          const outer = at(sized, 0);
          if (outer.area < settings.parts.minArea) {
            note('not-a-part', where, `色塊太小（${outer.area.toFixed(1)} 平方公釐）：不當成零件`);
            continue;
          }
          const name = shape.name || group;
          if (name === '') note('part-unnamed', where, '這個色塊沒有名稱：零件種類留白');
          const code = name === '' ? null : resolve(name);
          if (name !== '' && code === null)
            note('name-unmatched', where, `「${name}」在目錄與設定的別名裡都找不到：零件種類留白`);
          parts.push({
            name,
            code,
            fill: shape.fill,
            outer: outer.loop,
            holes: sized.slice(1).map((entry) => entry.loop),
            where,
          });
        }
      } else if (role === 'stitching') {
        for (const { shape, where } of shapes) {
          if (shape.stroke === null) {
            note('not-a-line', where, '車線圖層裡沒有線條的形狀：沒有匯入');
            continue;
          }
          for (const loop of shape.loops) {
            if (loop.segments.length === 0) continue;
            lines.push({
              segments: loop.segments,
              dash: shape.stroke.dash,
              width: shape.stroke.width,
              color: shape.stroke.color,
              where,
            });
          }
        }
      } else if (role === 'eyelets') {
        for (const { shape, where } of shapes) {
          const loop = shape.loops.length === 1 ? at(shape.loops, 0) : null;
          const points = loop?.closed ? loopPoints(loop) : [];
          if (points.length < 3) {
            note('not-an-eyelet', where, '鞋眼圖層裡不是一個封閉的圓：沒有匯入');
            continue;
          }
          const { low, high } = box(points);
          const [halfX, halfY] = [(high[0] - low[0]) / 2, (high[1] - low[1]) / 2];
          const radius = Math.sqrt(Math.abs(ringArea(points)) / Math.PI);
          const aspect = Math.max(halfX, halfY) / Math.max(Math.min(halfX, halfY), 1e-9);
          const round = Math.abs(ringArea(points)) / (Math.PI * halfX * halfY);
          const limits = settings.eyelets;
          if (
            aspect > limits.maxAspect ||
            round < 0.85 ||
            radius < limits.minRadius ||
            radius > limits.maxRadius
          ) {
            note(
              'not-an-eyelet',
              where,
              `不像鞋眼（半徑 ${radius.toFixed(2)} 公釐、長寬比 ${aspect.toFixed(2)}）：沒有匯入`,
            );
            continue;
          }
          eyelets.push({
            center: [(low[0] + high[0]) / 2, (low[1] + high[1]) / 2],
            radius,
            color: shape.fill,
            where,
          });
        }
      }
    }
    views.set(view, { view, layer: layer.name, parts, lines, eyelets, marks });
  };

  const search = (nodes: readonly Node[], path: string) => {
    let loose = 0;
    for (const node of nodes) {
      if (node.kind === 'shape') {
        loose += 1;
        continue;
      }
      const view = VIEW_KEYS.find((key) => nameIn(node.name, settings.views[key].layers));
      if (view === undefined) {
        // 不是視圖的圖層：可能只是包在外面的一層，往裡面找
        const before = views.size;
        search(node.children, `${path}/${node.name}`);
        if (views.size === before)
          note('layer-unknown', `${path}/${node.name}`, '設定裡沒有這個圖層的名稱，裡面的東西沒有匯入');
      } else if (views.has(view)) {
        note('view-repeated', `${path}/${node.name}`, '這個視圖的圖層不只一個：只用第一個');
      } else {
        readView(view, node, path);
      }
    }
    if (loose > 0) note('no-view', path || '/', `${String(loose)} 個形狀不在任何視圖的圖層裡：沒有匯入`);
  };
  search(drawing.layers, '');
  if (views.size === 0)
    note('no-view', '/', '找不到任何視圖的圖層：請確認圖層名稱，或在匯入設定裡加上這張圖用的名稱');

  return { views: VIEW_KEYS.flatMap((key) => views.get(key) ?? []), notes };
}
