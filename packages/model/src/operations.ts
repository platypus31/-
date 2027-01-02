/**
 * 操作：修改設計檔的唯一入口。
 *
 * 每個操作是一筆資料（做什麼、參數是什麼），`apply` 把它套在一份文件上，得到新的文件與差異；
 * 原來的文件不變。網頁把滑鼠動作翻成操作，指令列工具與自動產生的組合直接送操作進來，
 * 走的是同一條路，所以程式產出的設計檔和人畫的一樣可以開啟接著改。
 *
 * 新對象的代號由呼叫端先產生好（`ids.ts` 的 `newId`）寫在操作裡，所以同一筆操作
 * 套在同一份文件上永遠得到同樣的結果。
 *
 * 操作只拒絕「做不下去」的情況（引用的對象不存在、代號重複、要刪的東西還有人在用）。
 * 做得下去但內容說不通的（零件沒封口、點放錯地圖）照樣會做，由診斷清單告訴使用者。
 *
 * 細節、夾層的硬件、鞋帶與鞋底的引用目前還沒有「寫入」的操作（等編輯器那一步一起做）；
 * 這裡已經有的是刪除（`remove` 可以刪細節）與連帶的整理。
 */
import { text } from '@shoemaker/catalog';
import { add, split, subtract, type Cubic, type Vec2 } from '@shoemaker/geom';
import { z } from 'zod';
import {
  canonicalAssignment,
  canonicalDetail,
  canonicalEdge,
  canonicalMaterial,
  canonicalPart,
  canonicalPoint,
  roundCoordinate,
  roundRatio,
} from './canonical';
import { OPERATION_FORMAT, type ChartId, type DatumLineId } from './constants';
import { detailEdges, type Detail } from './details';
import { parseWith } from './errors';
import { colorwayId, detailId, edgeId, groupId, materialId, partId, pointId } from './ids';
import {
  edgeSchema,
  isChartPoint,
  isCurveEdge,
  isOnChart,
  lineParameter,
  partLoops,
  partSchema,
  pointSchema,
  vectorSchema,
  type Edge,
  type Loop,
  type Part,
  type Point,
} from './network';
import { COLLECTIONS, applyPatch, type Change, type CollectionName, type Patch } from './patch';
import { assignmentSchema, materialSchema, swatchSchema, type Assignment, type Shoe } from './shoe';
import { sameValue, sortedKeys, type DeepReadonly } from './types';

const header = { format: z.literal(OPERATION_FORMAT).optional() };

/** 加一條線。端點可以是已經有的點，也可以一併新增（寫在 `points`）。 */
const addEdge = z.strictObject({
  ...header,
  op: z.literal('add-edge'),
  id: edgeId,
  edge: edgeSchema,
  points: z.record(pointId, pointSchema).optional(),
});

/** 移動一個點。可以換位置，也可以從地圖上改掛到基準線上（或反過來）。 */
const movePoint = z.strictObject({ ...header, op: z.literal('move-point'), id: pointId, to: pointSchema });

/**
 * 改一條曲線的控制桿。`h1`、`h2` 是控制點相對於起點、終點的位移；沒寫的那一支不動。
 * 沿著基準線走的線沒有控制桿，外形跟著鞋楦。
 */
const setHandles = z.strictObject({
  ...header,
  op: z.literal('set-handles'),
  id: edgeId,
  h1: vectorSchema.optional(),
  h2: vectorSchema.optional(),
});

/**
 * 把一條線切成兩段。原來的線留下前半段，後半段是新的線，接點是新的點；
 * 用到這條線的零件邊界會一起改，兩段都留在原來的群組。
 */
const splitEdge = z.strictObject({
  ...header,
  op: z.literal('split-edge'),
  id: edgeId,
  t: z.number().gt(0).lt(1),
  point: pointId,
  edge: edgeId,
});

/** 建立一個零件。 */
const createPart = z.strictObject({ ...header, op: z.literal('create-part'), id: partId, part: partSchema });

/**
 * 指定某個零件在某個配色方案裡的材料、顏色與色號。沒寫的欄位不動，寫 `null` 是清掉。
 * 材料第一次用到時，要一併提供它的規格（`spec`），規格會內嵌到設計檔裡。
 */
const assign = z.strictObject({
  ...header,
  op: z.literal('assign'),
  colorway: colorwayId,
  part: partId,
  material: materialId.nullable().optional(),
  color: assignmentSchema.shape.color.unwrap().nullable().optional(),
  swatch: swatchSchema.nullable().optional(),
  spec: materialSchema.optional(),
});

/**
 * 刪掉列出的點、線、零件、細節、群組（各是代號的清單）。
 *
 * 刪完之後還有留下來的對象引用被刪的，就整個拒絕：要一起刪的要一起列出來，操作不替使用者決定
 * 連帶刪掉什麼。唯一的例外是配色方案裡指到被刪零件與細節的項目，會一起清掉（它們沒有別的用途，
 * 留著只會變成診斷裡的錯誤）。沒人用的點不會自動刪，由診斷提醒。
 */
const remove = z.strictObject({
  ...header,
  op: z.literal('remove'),
  points: z.array(pointId).min(1).optional(),
  edges: z.array(edgeId).min(1).optional(),
  parts: z.array(partId).min(1).optional(),
  details: z.array(detailId).min(1).optional(),
  groups: z.array(groupId).min(1).optional(),
});

/** 可以放進 `batch` 的操作：`batch` 以外的每一種。 */
const STEPS = [addEdge, movePoint, setHandles, splitEdge, createPart, assign, remove] as const;

/** 一個 `batch` 最多包幾個操作。匯入一張設計圖大約是幾百個。 */
export const BATCH_LIMIT = 1000;

/**
 * 把好幾個操作包成一步：依序套用，全部成功才算成功，其中一個被拒絕就整個不做。
 * 在歷程裡是一步（復原一次全部回去），修訂序號只加一。`name` 是給人看的名稱（例如「匯入設計圖」）。
 */
const batch = z.strictObject({
  ...header,
  op: z.literal('batch'),
  name: text.optional(),
  ops: z.array(z.discriminatedUnion('op', STEPS)).min(1).max(BATCH_LIMIT),
});

export const operationSchema = z.discriminatedUnion('op', [...STEPS, batch]);
export type Operation = DeepReadonly<z.output<typeof operationSchema>>;
export type OperationName = Operation['op'];
/** 可以放進 `batch` 的操作：`batch` 以外的每一種。 */
export type SingleOperation = Exclude<Operation, { op: 'batch' }>;

/** 把讀進來的 JSON 變成操作；形狀不對時丟出 `FormatError`。 */
export function parseOperation(input: unknown): Operation {
  return parseWith('操作', operationSchema, input);
}

/** 操作被拒絕的原因。 */
export const REJECTIONS = {
  'id-in-use': '這個代號已經有人用了',
  'point-missing': '找不到這個點',
  'edge-missing': '找不到這條線',
  'part-missing': '找不到這個零件',
  'detail-missing': '找不到這個細節',
  'group-missing': '找不到這個群組',
  'colorway-missing': '找不到這個配色方案',
  'material-missing': '設計檔裡還沒有這個材料，要一併提供它的規格',
  'material-conflict': '設計檔裡已經有同一個代號、內容不同的材料',
  'cannot-locate': '不知道這個點在地圖上的位置（基準線上的點要有鞋楦套件才算得出來）',
  'not-a-curve': '這條線沿著基準線走，沒有控制桿可以改',
  'still-used': '留下來的這個對象還在用要刪掉的東西，請一起刪掉或先改掉',
  'no-change': '內容沒有改變',
} as const satisfies Record<string, string>;
export type RejectionCode = keyof typeof REJECTIONS;

export interface Rejection {
  readonly code: RejectionCode;
  /** 牽涉到的代號。 */
  readonly about: string;
  /** 在 `batch` 裡被拒絕時，是第幾個操作（從 0 算起）。 */
  readonly step?: number;
}

/**
 * 基準線上某個比例的位置，換成某張地圖上的座標。由鞋楦套件提供；沒有鞋楦時不給。
 * `inset` 是往裡偏的點離基準線的距離（公釐）：有給的時候，回傳的是在那張地圖上偏過去之後的位置；
 * 答不出來（包括不會算往裡偏）就回傳 `null`，不要回傳線上的位置。
 */
export type Locator = (line: DatumLineId, t: number, chart: ChartId, inset?: number) => Vec2 | null;

export interface OperationContext {
  readonly locate?: Locator;
}

export type Outcome =
  | { readonly ok: true; readonly shoe: Shoe; readonly patch: Patch }
  | { readonly ok: false; readonly rejections: readonly Rejection[] };

class Rejected extends Error {
  readonly rejections: readonly Rejection[];
  constructor(rejections: readonly Rejection[]) {
    super('操作被拒絕');
    this.rejections = rejections;
  }
}

function reject(code: RejectionCode, about: string): never {
  throw new Rejected([{ code, about }]);
}

function has(shoe: Shoe, collection: CollectionName, id: string): boolean {
  return Object.hasOwn(shoe[collection], id);
}

function requireUnused(shoe: Shoe, collection: CollectionName, id: string): void {
  if (has(shoe, collection, id)) reject('id-in-use', id);
}

function requireGroup(shoe: Shoe, group: string | undefined): void {
  if (group !== undefined && !has(shoe, 'groups', group)) reject('group-missing', group);
}

function planAddEdge(shoe: Shoe, operation: Extract<Operation, { op: 'add-edge' }>): Patch {
  requireUnused(shoe, 'edges', operation.id);
  const newPoints = operation.points ?? {};
  for (const id of sortedKeys(newPoints)) requireUnused(shoe, 'points', id);
  for (const end of [operation.edge.from, operation.edge.to]) {
    if (!has(shoe, 'points', end) && !Object.hasOwn(newPoints, end)) reject('point-missing', end);
  }
  requireGroup(shoe, operation.edge.group);
  const changes: Change[] = [];
  for (const id of sortedKeys(newPoints)) {
    const point = newPoints[id];
    if (point) changes.push({ in: 'points', id, before: null, after: canonicalPoint(point) });
  }
  changes.push({ in: 'edges', id: operation.id, before: null, after: canonicalEdge(operation.edge) });
  return changes;
}

function planMovePoint(shoe: Shoe, operation: Extract<Operation, { op: 'move-point' }>): Patch {
  const before = shoe.points[operation.id];
  if (!before) reject('point-missing', operation.id);
  const after = canonicalPoint(operation.to);
  if (sameValue(before, after)) reject('no-change', operation.id);
  return [{ in: 'points', id: operation.id, before, after }];
}

function locate(shoe: Shoe, id: string, chart: ChartId, context: OperationContext): Vec2 {
  const point = shoe.points[id];
  if (!point) reject('point-missing', id);
  if (isChartPoint(point)) return point.on === chart ? point.at : reject('cannot-locate', id);
  if (!isOnChart(point, chart)) reject('cannot-locate', id);
  const found = point.inset
    ? context.locate?.(point.on, point.t, chart, point.inset.by)
    : context.locate?.(point.on, point.t, chart);
  return found ?? reject('cannot-locate', id);
}

function planSetHandles(shoe: Shoe, operation: Extract<Operation, { op: 'set-handles' }>): Patch {
  const before = shoe.edges[operation.id];
  if (!before) reject('edge-missing', operation.id);
  if (!isCurveEdge(before)) reject('not-a-curve', operation.id);
  const after = canonicalEdge({
    ...before,
    h1: operation.h1 ?? before.h1,
    h2: operation.h2 ?? before.h2,
  });
  if (sameValue(before, after)) reject('no-change', operation.id);
  return [{ in: 'edges', id: operation.id, before, after }];
}

function offset(control: Vec2, anchor: Vec2): [number, number] {
  const [x, y] = subtract(control, anchor);
  return [roundCoordinate(x), roundCoordinate(y)];
}

/** 把一圈邊界裡的某條線換成兩段：順著走是「前半、後半」，倒著走是「後半、前半」。 */
function splitInLoop(loop: Loop, edge: string, second: string): Loop {
  return loop.flatMap((segment) => {
    if (segment.edge !== edge) return [segment];
    const halves = [
      { edge, dir: segment.dir },
      { edge: second, dir: segment.dir },
    ];
    return segment.dir === 1 ? halves : halves.toReversed();
  });
}

/**
 * 細節提到的某條線切成兩段之後，把後半段補在它後面：
 * 沿著這條線走的車線、要讓開這條線的花樣，切完之後涵蓋的範圍和切之前一樣。
 */
function splitInDetail(detail: Detail, edge: string, second: string): Detail {
  const both = (edges: readonly string[]) => edges.flatMap((id) => (id === edge ? [id, second] : [id]));
  switch (detail.kind) {
    case 'stitch':
    case 'emboss-line':
    case 'bead':
    case 'punch-row':
      return detail.edges ? { ...detail, edges: both(detail.edges) } : detail;
    case 'eyelets':
      return { ...detail, edges: both(detail.edges) };
    case 'pattern':
      return detail.clear
        ? { ...detail, clear: { ...detail.clear, edges: both(detail.clear.edges) } }
        : detail;
    case 'perforation':
    case 'print':
    case 'tack':
      return detail;
  }
}

function planSplitEdge(
  shoe: Shoe,
  operation: Extract<Operation, { op: 'split-edge' }>,
  context: OperationContext,
): Patch {
  const edge = shoe.edges[operation.id];
  if (!edge) reject('edge-missing', operation.id);
  requireUnused(shoe, 'points', operation.point);
  requireUnused(shoe, 'edges', operation.edge);

  let middle: Point;
  let first: Edge;
  let second: Edge;
  if (isCurveEdge(edge)) {
    const start = locate(shoe, edge.from, edge.on, context);
    const end = locate(shoe, edge.to, edge.on, context);
    const curve: Cubic = [start, add(start, edge.h1), add(end, edge.h2), end];
    const [head, tail] = split(curve, operation.t);
    middle = canonicalPoint({ on: edge.on, at: head[3] });
    // 控制點相對於「存進檔案的接點」算，所以接點四捨五入之後曲線還是同一條
    const joint = isChartPoint(middle) ? middle.at : head[3];
    first = { ...edge, to: operation.point, h1: offset(head[1], start), h2: offset(head[2], joint) };
    second = { ...edge, from: operation.point, h1: offset(tail[1], joint), h2: offset(tail[2], end) };
  } else {
    const from = shoe.points[edge.from];
    const to = shoe.points[edge.to];
    if (!from) reject('point-missing', edge.from);
    if (!to) reject('point-missing', edge.to);
    const start = lineParameter(from, edge.on) ?? reject('cannot-locate', edge.from);
    const end = lineParameter(to, edge.on) ?? reject('cannot-locate', edge.to);
    middle = { on: edge.on, t: roundRatio(start + (end - start) * operation.t) };
    first = { ...edge, to: operation.point };
    second = { ...edge, from: operation.point };
  }

  const changes: Change[] = [
    { in: 'points', id: operation.point, before: null, after: middle },
    { in: 'edges', id: operation.id, before: edge, after: canonicalEdge(first) },
    { in: 'edges', id: operation.edge, before: null, after: canonicalEdge(second) },
  ];
  for (const id of sortedKeys(shoe.parts)) {
    const part = shoe.parts[id];
    if (!part || !partLoops(part).some((loop) => loop.some((segment) => segment.edge === operation.id))) {
      continue;
    }
    const after: Part = {
      ...part,
      boundary: splitInLoop(part.boundary, operation.id, operation.edge),
      ...(part.holes && { holes: part.holes.map((loop) => splitInLoop(loop, operation.id, operation.edge)) }),
    };
    changes.push({ in: 'parts', id, before: part, after: canonicalPart(after) });
  }
  for (const id of sortedKeys(shoe.details)) {
    const detail = shoe.details[id];
    if (!detail || !detailEdges(detail).includes(operation.id)) continue;
    const after = canonicalDetail(splitInDetail(detail, operation.id, operation.edge));
    changes.push({ in: 'details', id, before: detail, after });
  }
  return changes;
}

function planCreatePart(shoe: Shoe, operation: Extract<Operation, { op: 'create-part' }>): Patch {
  requireUnused(shoe, 'parts', operation.id);
  for (const loop of partLoops(operation.part)) {
    for (const segment of loop) {
      if (!has(shoe, 'edges', segment.edge)) reject('edge-missing', segment.edge);
    }
  }
  requireGroup(shoe, operation.part.group);
  return [{ in: 'parts', id: operation.id, before: null, after: canonicalPart(operation.part) }];
}

function planAssign(shoe: Shoe, operation: Extract<Operation, { op: 'assign' }>): Patch {
  const colorway = shoe.colorways[operation.colorway];
  if (!colorway) reject('colorway-missing', operation.colorway);
  if (!has(shoe, 'parts', operation.part)) reject('part-missing', operation.part);

  const changes: Change[] = [];
  if (typeof operation.material === 'string') {
    const embedded = shoe.materials[operation.material];
    const spec = operation.spec && canonicalMaterial(operation.spec);
    if (!embedded && !spec) reject('material-missing', operation.material);
    if (embedded && spec && !sameValue(embedded, spec)) reject('material-conflict', operation.material);
    if (!embedded && spec)
      changes.push({ in: 'materials', id: operation.material, before: null, after: spec });
  }

  const current: Assignment = colorway.assign[operation.part] ?? {};
  const pick = <T>(requested: T | null | undefined, existing: T | undefined) =>
    requested === undefined ? existing : (requested ?? undefined);
  const material = pick(operation.material, current.material);
  const color = pick(operation.color, current.color);
  const swatch = pick(operation.swatch, current.swatch);
  const next = canonicalAssignment({
    ...(material !== undefined && { material }),
    ...(color !== undefined && { color }),
    ...(swatch !== undefined && { swatch }),
  });

  if (!sameValue(current, next)) {
    const others = Object.fromEntries(
      Object.entries(colorway.assign).filter(([part]) => part !== operation.part),
    );
    const assign = Object.keys(next).length === 0 ? others : { ...others, [operation.part]: next };
    changes.push({
      in: 'colorways',
      id: operation.colorway,
      before: colorway,
      after: { ...colorway, assign },
    });
  }
  if (changes.length === 0) reject('no-change', operation.part);
  return changes;
}

/** `remove` 刪得掉的區塊、操作裡對應的欄位，以及對象不存在時的拒絕代號。順序就是回報的順序。 */
const REMOVABLE = [
  ['points', 'point-missing'],
  ['edges', 'edge-missing'],
  ['parts', 'part-missing'],
  ['details', 'detail-missing'],
  ['groups', 'group-missing'],
] as const;

function without<T>(record: Readonly<Record<string, T>>, gone: ReadonlySet<string>): Record<string, T> {
  return Object.fromEntries(Object.entries(record).filter(([id]) => !gone.has(id)));
}

function planRemove(shoe: Shoe, operation: Extract<Operation, { op: 'remove' }>): Patch {
  const gone = {
    points: new Set(operation.points),
    edges: new Set(operation.edges),
    parts: new Set(operation.parts),
    details: new Set(operation.details),
    groups: new Set(operation.groups),
  };
  const listed = (collection: keyof typeof gone) => [...gone[collection]].sort();

  const missing: Rejection[] = [];
  for (const [collection, code] of REMOVABLE) {
    for (const id of listed(collection)) {
      if (!has(shoe, collection, id)) missing.push({ code, about: id });
    }
  }
  if (missing.length > 0) throw new Rejected(missing);
  if (REMOVABLE.every(([collection]) => gone[collection].size === 0)) reject('no-change', operation.op);

  // 留下來的對象還引用被刪的：一個一個列出來，使用者才知道要一起刪掉哪些
  const inGoneGroup = (member: { readonly group?: string | undefined }) =>
    member.group !== undefined && gone.groups.has(member.group);
  const users: string[] = [];
  for (const id of sortedKeys(shoe.edges)) {
    const edge = shoe.edges[id];
    if (!edge || gone.edges.has(id)) continue;
    if (gone.points.has(edge.from) || gone.points.has(edge.to) || inGoneGroup(edge)) users.push(id);
  }
  for (const id of sortedKeys(shoe.parts)) {
    const part = shoe.parts[id];
    if (!part || gone.parts.has(id)) continue;
    const usesEdge = partLoops(part).some((loop) => loop.some((segment) => gone.edges.has(segment.edge)));
    if (usesEdge || inGoneGroup(part)) users.push(id);
  }
  for (const id of sortedKeys(shoe.details)) {
    const detail = shoe.details[id];
    if (!detail || gone.details.has(id)) continue;
    const usesEdge = detailEdges(detail).some((edge) => gone.edges.has(edge));
    if (gone.parts.has(detail.part) || usesEdge || inGoneGroup(detail)) users.push(id);
  }
  if (users.length > 0) throw new Rejected(users.map((about) => ({ code: 'still-used', about })));

  // 先拿掉引用別人的（配色方案、細節、零件），再拿掉被引用的（線、點、群組）：
  // 照這個順序一個一個套，或反過來一個一個復原，中間都不會出現指到不存在對象的引用
  const changes: Change[] = [];
  for (const id of sortedKeys(shoe.colorways)) {
    const colorway = shoe.colorways[id];
    if (!colorway) continue;
    const assign = without(colorway.assign, gone.parts);
    const details = without(colorway.details, gone.details);
    if (
      Object.keys(assign).length !== Object.keys(colorway.assign).length ||
      Object.keys(details).length !== Object.keys(colorway.details).length
    ) {
      changes.push({ in: 'colorways', id, before: colorway, after: { ...colorway, assign, details } });
    }
  }
  for (const collection of ['details', 'parts', 'edges', 'points', 'groups'] as const) {
    for (const id of listed(collection)) {
      const before = shoe[collection][id];
      if (before) changes.push({ in: collection, id, before, after: null } as Change);
    }
  }
  return changes;
}

function planBatch(
  shoe: Shoe,
  operation: Extract<Operation, { op: 'batch' }>,
  context: OperationContext,
): Patch {
  // 每一步套在前面幾步做完的文件上；差異依序接起來，最後一次套在原來的文件上，所以修訂序號只加一
  let current = shoe;
  const changes: Change[] = [];
  operation.ops.forEach((step, index) => {
    try {
      const patch = plan(current, step, context);
      current = applyPatch(current, patch);
      changes.push(...patch);
    } catch (error) {
      if (!(error instanceof Rejected)) throw error;
      throw new Rejected(error.rejections.map((rejection) => ({ ...rejection, step: index })));
    }
  });
  // 每一步都有改到東西，但合起來可能剛好改回原樣（移過去又移回來）：和單一操作一樣，沒變就不算一步
  if (COLLECTIONS.every((name) => sameValue(current[name], shoe[name]))) reject('no-change', operation.op);
  return changes;
}

function plan(shoe: Shoe, operation: Operation, context: OperationContext): Patch {
  switch (operation.op) {
    case 'add-edge':
      return planAddEdge(shoe, operation);
    case 'move-point':
      return planMovePoint(shoe, operation);
    case 'set-handles':
      return planSetHandles(shoe, operation);
    case 'split-edge':
      return planSplitEdge(shoe, operation, context);
    case 'create-part':
      return planCreatePart(shoe, operation);
    case 'assign':
      return planAssign(shoe, operation);
    case 'remove':
      return planRemove(shoe, operation);
    case 'batch':
      return planBatch(shoe, operation, context);
  }
}

/**
 * 把一個操作套在文件上。做得到就回傳新的文件與差異（修訂序號加一）；
 * 做不到就回傳被拒絕的原因，文件不變。
 */
export function apply(shoe: Shoe, operation: Operation, context: OperationContext = {}): Outcome {
  // 操作層是設計檔唯一的寫入口，所以每一筆操作進來都再照格式檢查一次，就算呼叫的程式說它檢查過了。
  // 形狀不對是程式的錯（丟出 `FormatError`），不是使用者改一改就能通過的「被拒絕」。
  const checked = parseOperation(operation);
  try {
    const patch = plan(shoe, checked, context);
    return { ok: true, shoe: applyPatch(shoe, patch), patch };
  } catch (error) {
    if (error instanceof Rejected) return { ok: false, rejections: error.rejections };
    throw error;
  }
}

/** 把被拒絕的原因說成一句話。在 `batch` 裡被拒絕的，前面加上是第幾個操作。 */
export function describeRejection(rejection: Rejection): string {
  const step = rejection.step === undefined ? '' : `第 ${String(rejection.step + 1)} 個操作：`;
  return `${step}${REJECTIONS[rejection.code]}（${rejection.about}）`;
}
