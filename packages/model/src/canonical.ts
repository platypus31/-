/**
 * 標準寫法：同樣的內容只有一種寫法。
 *
 * 欄位順序固定、代號照字元順序排、數字整理成檔案的精度。讀檔與每個操作都會經過這裡，
 * 所以記憶體裡的文件永遠是標準寫法，存檔再讀回來一個字都不會變。
 *
 * 每個函式都逐欄寫出來，是刻意的：欄位的順序就定義在這裡。格式加了欄位時這裡要跟著加，
 * `tests/serialize.test.ts` 用一份每個欄位都有的檔案確認沒有漏。
 */
import { COORDINATE_DECIMALS, RATIO_DECIMALS } from './constants';
import {
  isChartPoint,
  isCurveEdge,
  type Edge,
  type Group,
  type Loop,
  type Part,
  type Point,
} from './network';
import type { Assignment, Brief, Colorway, Material, Shoe } from './shoe';
import { sortedKeys } from './types';

/** 四捨五入到小數第幾位；-0 寫成 0。 */
export function roundTo(value: number, decimals: number): number {
  const factor = 10 ** decimals;
  const rounded = Math.round(value * factor) / factor;
  return rounded === 0 ? 0 : rounded;
}

export function roundCoordinate(value: number): number {
  return roundTo(value, COORDINATE_DECIMALS);
}

export function roundRatio(value: number): number {
  return roundTo(value, RATIO_DECIMALS);
}

function vector(value: readonly [number, number]): [number, number] {
  return [roundCoordinate(value[0]), roundCoordinate(value[1])];
}

/**
 * 把有值的欄位依序放進一個新物件；沒有值（undefined）的略過。
 * 型別上每一個欄位都要列出來（`-?`），連可以省略的也是：格式多一個欄位而這裡忘了加，編譯就不會過，
 * 不會等到存檔時才發現那個欄位被悄悄丟掉。
 */
function fields<T extends object>(entries: { [K in keyof T]-?: T[K] | undefined }): T {
  const out: Record<string, unknown> = {};
  for (const [key, value] of Object.entries(entries)) {
    if (value !== undefined) out[key] = value;
  }
  return out as T;
}

function sortedRecord<T, U>(record: Readonly<Record<string, T>>, each: (value: T) => U): Record<string, U> {
  const out: Record<string, U> = {};
  for (const key of sortedKeys(record)) {
    const value = record[key];
    if (value !== undefined) out[key] = each(value);
  }
  return out;
}

export function canonicalPoint(point: Point): Point {
  return isChartPoint(point)
    ? { on: point.on, at: vector(point.at) }
    : { on: point.on, t: roundRatio(point.t) };
}

export function canonicalEdge(edge: Edge): Edge {
  return isCurveEdge(edge)
    ? fields<Edge>({
        on: edge.on,
        from: edge.from,
        to: edge.to,
        h1: vector(edge.h1),
        h2: vector(edge.h2),
        role: edge.role,
        group: edge.group,
      })
    : fields<Edge>({ on: edge.on, from: edge.from, to: edge.to, role: edge.role, group: edge.group });
}

function canonicalLoop(loop: Loop): Loop {
  return loop.map((segment) => ({ edge: segment.edge, dir: segment.dir }));
}

export function canonicalPart(part: Part): Part {
  return fields<Part>({
    code: part.code,
    name: part.name,
    label: part.label,
    layer: part.layer,
    group: part.group,
    boundary: canonicalLoop(part.boundary),
    holes: part.holes?.map(canonicalLoop),
  });
}

export function canonicalGroup(group: Group): Group {
  return { name: group.name };
}

export function canonicalMaterial(material: Material): Material {
  return { class: material.class, name: material.name };
}

export function canonicalAssignment(assignment: Assignment): Assignment {
  return fields<Assignment>({ material: assignment.material, color: assignment.color });
}

export function canonicalColorway(colorway: Colorway): Colorway {
  return { name: colorway.name, assign: sortedRecord(colorway.assign, canonicalAssignment) };
}

function canonicalBrief(brief: Brief): Brief {
  return fields<Brief>({
    category: brief.category,
    season:
      brief.season &&
      fields<NonNullable<Brief['season']>>({ year: brief.season.year, half: brief.season.half }),
  });
}

export function canonicalShoe(shoe: Shoe): Shoe {
  return {
    format: shoe.format,
    version: shoe.version,
    id: shoe.id,
    revision: shoe.revision,
    name: shoe.name,
    brief: canonicalBrief(shoe.brief),
    last: { id: shoe.last.id, hash: shoe.last.hash },
    catalog: { version: shoe.catalog.version },
    points: sortedRecord(shoe.points, canonicalPoint),
    edges: sortedRecord(shoe.edges, canonicalEdge),
    parts: sortedRecord(shoe.parts, canonicalPart),
    groups: sortedRecord(shoe.groups, canonicalGroup),
    colorways: sortedRecord(shoe.colorways, canonicalColorway),
    materials: sortedRecord(shoe.materials, canonicalMaterial),
  };
}
