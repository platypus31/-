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
 * 操作只拒絕「做不下去」的情況（引用的對象不存在、代號重複）。做得下去但內容說不通的
 * （零件沒封口、點放錯地圖）照樣會做，由診斷清單告訴使用者。
 */
import { add, split, subtract, type Cubic, type Vec2 } from '@shoemaker/geom';
import { z } from 'zod';
import {
  canonicalAssignment,
  canonicalEdge,
  canonicalMaterial,
  canonicalPart,
  canonicalPoint,
  roundCoordinate,
  roundRatio,
} from './canonical';
import { OPERATION_FORMAT, type ChartId, type DatumLineId } from './constants';
import { parseWith } from './errors';
import { colorwayId, edgeId, materialId, partId, pointId } from './ids';
import {
  edgeSchema,
  isChartPoint,
  isCurveEdge,
  isOnChart,
  lineParameter,
  partLoops,
  partSchema,
  pointSchema,
  type Edge,
  type Loop,
  type Part,
  type Point,
} from './network';
import { applyPatch, type Change, type CollectionName, type Patch } from './patch';
import { assignmentSchema, materialSchema, type Assignment, type Shoe } from './shoe';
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
 * 指定某個零件在某個配色方案裡的材料與顏色。沒寫的欄位不動，寫 `null` 是清掉。
 * 材料第一次用到時，要一併提供它的規格（`spec`），規格會內嵌到設計檔裡。
 */
const assign = z.strictObject({
  ...header,
  op: z.literal('assign'),
  colorway: colorwayId,
  part: partId,
  material: materialId.nullable().optional(),
  color: assignmentSchema.shape.color.unwrap().nullable().optional(),
  spec: materialSchema.optional(),
});

export const operationSchema = z.discriminatedUnion('op', [
  addEdge,
  movePoint,
  splitEdge,
  createPart,
  assign,
]);
export type Operation = DeepReadonly<z.output<typeof operationSchema>>;
export type OperationName = Operation['op'];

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
  'group-missing': '找不到這個群組',
  'colorway-missing': '找不到這個配色方案',
  'material-missing': '設計檔裡還沒有這個材料，要一併提供它的規格',
  'material-conflict': '設計檔裡已經有同一個代號、內容不同的材料',
  'cannot-locate': '不知道這個點在地圖上的位置（基準線上的點要有鞋楦套件才算得出來）',
  'no-change': '內容沒有改變',
} as const satisfies Record<string, string>;
export type RejectionCode = keyof typeof REJECTIONS;

export interface Rejection {
  readonly code: RejectionCode;
  /** 牽涉到的代號。 */
  readonly about: string;
}

/** 基準線上某個比例的位置，換成某張地圖上的座標。由鞋楦套件提供；沒有鞋楦時不給。 */
export type Locator = (line: DatumLineId, t: number, chart: ChartId) => Vec2 | null;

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
  const found = isOnChart(point, chart) ? context.locate?.(point.on, point.t, chart) : null;
  return found ?? reject('cannot-locate', id);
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
  const next = canonicalAssignment({
    ...(material !== undefined && { material }),
    ...(color !== undefined && { color }),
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

function plan(shoe: Shoe, operation: Operation, context: OperationContext): Patch {
  switch (operation.op) {
    case 'add-edge':
      return planAddEdge(shoe, operation);
    case 'move-point':
      return planMovePoint(shoe, operation);
    case 'split-edge':
      return planSplitEdge(shoe, operation, context);
    case 'create-part':
      return planCreatePart(shoe, operation);
    case 'assign':
      return planAssign(shoe, operation);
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

/** 把被拒絕的原因說成一句話。 */
export function describeRejection(rejection: Rejection): string {
  return `${REJECTIONS[rejection.code]}（${rejection.about}）`;
}
