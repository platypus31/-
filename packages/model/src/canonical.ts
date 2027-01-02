/**
 * 標準寫法：同樣的內容只有一種寫法。
 *
 * 欄位順序固定、代號照字元順序排、數字整理成檔案的精度。讀檔與每個操作都會經過這裡，
 * 所以記憶體裡的文件永遠是標準寫法，存檔再讀回來一個字都不會變。
 *
 * 每個函式都逐欄寫出來，是刻意的：欄位的順序就定義在這裡。格式加了欄位時這裡要跟著加，
 * `tests/shoe.test.ts` 用一份每個欄位都有的檔案（`fixtures/shoe/valid/toe-cap.shoe.json`）確認沒有漏。
 *
 * 精度：座標、尺寸、距離、角度到小數第 3 位；比例到第 6 位；密度到第 3 位。
 * 清單（邊界、`edges`、`radii`、`insets`、`at`）的順序有意義，照原來的順序寫。
 */
import { COORDINATE_DECIMALS, DENSITY_DECIMALS, MEASURE_DECIMALS, RATIO_DECIMALS } from './constants';
import type { Detail, DetailKind } from './details';
import {
  isChartPoint,
  isCurveEdge,
  type Edge,
  type Group,
  type Inset,
  type Loop,
  type Padding,
  type Part,
  type Point,
} from './network';
import type { Assignment, Brief, Colorway, Inner, Lace, Material, Paint, Shoe, Swatch } from './shoe';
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

/** 尺寸與距離（公釐）：厚度、寬度、間距、孔徑、離邊多遠。 */
export function roundMeasure(value: number): number {
  return roundTo(value, MEASURE_DECIMALS);
}

export function roundDensity(value: number): number {
  return roundTo(value, DENSITY_DECIMALS);
}

/**
 * 角度（度）。範圍是 -180（不含）到 180，四捨五入之後剛好是 -180 的寫成 180：
 * 兩個是同一個方向，不這樣做的話，-179.9996 存檔之後會變成讀不進來的 -180。
 */
export function roundAngle(value: number): number {
  const rounded = roundTo(value, MEASURE_DECIMALS);
  return rounded <= -180 ? 180 : rounded;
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

function canonicalInset(inset: Inset): Inset {
  return { by: roundMeasure(inset.by), toward: inset.toward };
}

export function canonicalPoint(point: Point): Point {
  return isChartPoint(point)
    ? { on: point.on, at: vector(point.at) }
    : fields<Point>({
        on: point.on,
        t: roundRatio(point.t),
        inset: point.inset && canonicalInset(point.inset),
      });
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

function canonicalPadding(padding: Padding): Padding {
  return fields<Padding>({
    thickness: roundMeasure(padding.thickness),
    reach: roundMeasure(padding.reach),
    density: padding.density === undefined ? undefined : roundDensity(padding.density),
  });
}

export function canonicalPart(part: Part): Part {
  return fields<Part>({
    code: part.code,
    name: part.name,
    label: part.label,
    layer: part.layer,
    group: part.group,
    join: part.join,
    padding: part.padding && canonicalPadding(part.padding),
    boundary: canonicalLoop(part.boundary),
    holes: part.holes?.map(canonicalLoop),
  });
}

type DetailOf<K extends DetailKind> = Extract<Detail, { kind: K }>;

function measures(values: readonly number[]): number[] {
  return values.map(roundMeasure);
}

function optionalMeasure(value: number | undefined): number | undefined {
  return value === undefined ? undefined : roundMeasure(value);
}

export function canonicalDetail(detail: Detail): Detail {
  switch (detail.kind) {
    case 'stitch':
      return fields<DetailOf<'stitch'>>({
        kind: detail.kind,
        part: detail.part,
        name: detail.name,
        group: detail.group,
        edges: detail.edges && [...detail.edges],
        inset: roundMeasure(detail.inset),
        style: detail.style,
        pitch: optionalMeasure(detail.pitch),
        thread: detail.thread,
      });
    case 'emboss-line':
      return fields<DetailOf<'emboss-line'>>({
        kind: detail.kind,
        part: detail.part,
        name: detail.name,
        group: detail.group,
        edges: detail.edges && [...detail.edges],
        inset: roundMeasure(detail.inset),
        width: roundMeasure(detail.width),
      });
    case 'bead':
      return fields<DetailOf<'bead'>>({
        kind: detail.kind,
        part: detail.part,
        name: detail.name,
        group: detail.group,
        edges: detail.edges && [...detail.edges],
        inset: roundMeasure(detail.inset),
        width: roundMeasure(detail.width),
      });
    case 'punch-row':
      return fields<DetailOf<'punch-row'>>({
        kind: detail.kind,
        part: detail.part,
        name: detail.name,
        group: detail.group,
        edges: detail.edges && [...detail.edges],
        inset: roundMeasure(detail.inset),
        step: roundMeasure(detail.step),
        radii: measures(detail.radii),
      });
    case 'eyelets':
      return fields<DetailOf<'eyelets'>>({
        kind: detail.kind,
        part: detail.part,
        name: detail.name,
        group: detail.group,
        edges: [...detail.edges],
        inset: roundMeasure(detail.inset),
        at: detail.at.map(roundRatio),
        radius: roundMeasure(detail.radius),
      });
    case 'perforation':
      return fields<DetailOf<'perforation'>>({
        kind: detail.kind,
        part: detail.part,
        name: detail.name,
        group: detail.group,
        line: detail.line,
        from: roundRatio(detail.from),
        to: roundRatio(detail.to),
        count: detail.count,
        insets: measures(detail.insets),
        radius: roundMeasure(detail.radius),
      });
    case 'pattern':
      return fields<DetailOf<'pattern'>>({
        kind: detail.kind,
        part: detail.part,
        name: detail.name,
        group: detail.group,
        motif: detail.motif,
        pitch: roundMeasure(detail.pitch),
        angle: roundAngle(detail.angle),
        margin: roundMeasure(detail.margin),
        clear: detail.clear && {
          edges: [...detail.clear.edges],
          distance: roundMeasure(detail.clear.distance),
        },
        frame: detail.frame,
        width: roundMeasure(detail.width),
      });
    case 'print':
      return fields<DetailOf<'print'>>({
        kind: detail.kind,
        part: detail.part,
        name: detail.name,
        group: detail.group,
        on: detail.on,
        motif: detail.motif,
        box: [vector(detail.box[0]), vector(detail.box[1])],
        pitch: roundMeasure(detail.pitch),
        dots: [roundMeasure(detail.dots[0]), roundMeasure(detail.dots[1])],
        margin: roundMeasure(detail.margin),
      });
    case 'tack':
      return fields<DetailOf<'tack'>>({
        kind: detail.kind,
        part: detail.part,
        name: detail.name,
        group: detail.group,
        line: detail.line,
        t: roundRatio(detail.t),
        inset: roundMeasure(detail.inset),
        length: roundMeasure(detail.length),
        width: roundMeasure(detail.width),
        direction: detail.direction,
      });
  }
}

export function canonicalGroup(group: Group): Group {
  return { name: group.name };
}

export function canonicalMaterial(material: Material): Material {
  return fields<Material>({
    class: material.class,
    name: material.name,
    thickness: optionalMeasure(material.thickness),
    density: material.density === undefined ? undefined : roundDensity(material.density),
  });
}

export function canonicalSwatch(swatch: Swatch): Swatch {
  return { system: swatch.system, code: swatch.code };
}

export function canonicalPaint(paint: Paint): Paint {
  return fields<Paint>({ color: paint.color, swatch: paint.swatch && canonicalSwatch(paint.swatch) });
}

export function canonicalAssignment(assignment: Assignment): Assignment {
  return fields<Assignment>({
    material: assignment.material,
    color: assignment.color,
    swatch: assignment.swatch && canonicalSwatch(assignment.swatch),
  });
}

export function canonicalColorway(colorway: Colorway): Colorway {
  return fields<Colorway>({
    name: colorway.name,
    assign: sortedRecord(colorway.assign, canonicalAssignment),
    details: sortedRecord(colorway.details, canonicalPaint),
    sole: sortedRecord(colorway.sole, canonicalAssignment),
    thread: colorway.thread && canonicalPaint(colorway.thread),
    lace: colorway.lace && canonicalPaint(colorway.lace),
    laceTip: colorway.laceTip && canonicalPaint(colorway.laceTip),
  });
}

function canonicalInner(inner: Inner): Inner {
  return fields<Inner>({
    thickness: roundMeasure(inner.thickness),
    reach: optionalMeasure(inner.reach),
    height: optionalMeasure(inner.height),
    material: inner.material,
  });
}

function canonicalLace(lace: Lace): Lace {
  return fields<Lace>({
    width: roundMeasure(lace.width),
    thickness: roundMeasure(lace.thickness),
    bow: lace.bow,
    material: lace.material,
  });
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
  return fields<Shoe>({
    format: shoe.format,
    version: shoe.version,
    id: shoe.id,
    revision: shoe.revision,
    name: shoe.name,
    brief: canonicalBrief(shoe.brief),
    last: { id: shoe.last.id, hash: shoe.last.hash },
    sole: shoe.sole && { id: shoe.sole.id, hash: shoe.sole.hash },
    catalog: { version: shoe.catalog.version },
    points: sortedRecord(shoe.points, canonicalPoint),
    edges: sortedRecord(shoe.edges, canonicalEdge),
    parts: sortedRecord(shoe.parts, canonicalPart),
    details: sortedRecord(shoe.details, canonicalDetail),
    groups: sortedRecord(shoe.groups, canonicalGroup),
    inner: sortedRecord(shoe.inner, canonicalInner),
    lace: shoe.lace && canonicalLace(shoe.lace),
    colorways: sortedRecord(shoe.colorways, canonicalColorway),
    materials: sortedRecord(shoe.materials, canonicalMaterial),
  });
}
