// 匯入流程第一段，SVG 這一種來源：SVG 文字 → 圖面資料（drawing.ts）。
//
// 只有這個檔知道 SVG。它做四件事：讀 XML、把每一種形狀換成三次貝茲、套完位移旋轉並換成公釐、
// 把來源軟體編過碼的圖層名稱解回來。讀不懂或刻意不處理的東西列進 `unhandled`，不默默丟掉。
//
// 不用任何函式庫，也不碰檔案系統與網路：輸入是一個字串，輸出是純資料。
// 防呆：大小有上限；不解析 DOCTYPE 裡宣告的實體、不讀外部的 DTD 與連結。
//
// 這是驗證用的程式。通過之後整理進正式的套件。
import type { Cubic, Vec2 } from '@shoemaker/geom';
import {
  KAPPA,
  line,
  type Drawing,
  type Layer,
  type Loop,
  type Node,
  type Stroke,
  type Unhandled,
} from './drawing';
import { at } from './util';

export interface SvgOptions {
  /** 檔案沒有寫實體單位時，一英寸是幾個單位。向量繪圖軟體轉存的是 72（一個單位是一點）。 */
  readonly unitsPerInch?: number;
  /** 檔案大小的上限（字元數）。 */
  readonly maxLength?: number;
}

const MAX_LENGTH = 20_000_000;
const MAX_ELEMENTS = 200_000;
const MAX_DEPTH = 64;
const MAX_SEGMENTS = 2_000_000;
const MAX_NOTES = 200;

// ── XML ─────────────────────────────────────────────────────────────────────

interface XmlElement {
  readonly tag: string;
  readonly attributes: ReadonlyMap<string, string>;
  readonly children: (XmlElement | string)[];
}

const PREDEFINED: Readonly<Record<string, string>> = { lt: '<', gt: '>', amp: '&', quot: '"', apos: "'" };

/** 只認 XML 內建的五個實體與數字寫法。檔案自己宣告的實體不展開（展開是常見的攻擊手法），原樣留著。 */
function decodeEntities(text: string): string {
  return text.replace(/&(#x[0-9a-fA-F]+|#[0-9]+|[a-zA-Z_][\w.-]*);/g, (whole, name: string) => {
    if (name.startsWith('#x')) return String.fromCodePoint(Number.parseInt(name.slice(2), 16));
    if (name.startsWith('#')) return String.fromCodePoint(Number.parseInt(name.slice(1), 10));
    return PREDEFINED[name] ?? whole;
  });
}

function localName(name: string): string {
  const colon = name.indexOf(':');
  return colon < 0 ? name : name.slice(colon + 1);
}

function parseXml(text: string): { root: XmlElement; comments: string[] } {
  const comments: string[] = [];
  const stack: XmlElement[] = [];
  let root: XmlElement | null = null;
  let count = 0;
  let i = 0;
  const fail = (what: string): never => {
    throw new Error(`SVG 讀不懂：${what}（第 ${String(i)} 個字元附近）`);
  };
  const until = (mark: string, from: number): number => {
    const end = text.indexOf(mark, from);
    return end < 0 ? fail(`找不到 ${mark}`) : end;
  };
  while (i < text.length) {
    if (text.startsWith('<!--', i)) {
      const end = until('-->', i + 4);
      comments.push(text.slice(i + 4, end));
      i = end + 3;
    } else if (text.startsWith('<![CDATA[', i)) {
      const end = until(']]>', i + 9);
      stack.at(-1)?.children.push(text.slice(i + 9, end));
      i = end + 3;
    } else if (text.startsWith('<?', i)) {
      i = until('?>', i + 2) + 2;
    } else if (text.startsWith('<!', i)) {
      // DOCTYPE：整段跳過，包含方括號裡的實體宣告。不讀外部的 DTD
      let depth = 0;
      let j = i + 2;
      for (; j < text.length; j++) {
        const char = text[j];
        if (char === '[') depth += 1;
        else if (char === ']') depth -= 1;
        else if (char === '>' && depth <= 0) break;
      }
      i = j + 1;
    } else if (text.startsWith('</', i)) {
      i = until('>', i + 2) + 1;
      if (stack.pop() === undefined) fail('多了一個結束標籤');
    } else if (text[i] === '<') {
      const name = /[^\s/>]+/y;
      name.lastIndex = i + 1;
      const tag = name.exec(text)?.[0] ?? fail('標籤沒有名稱');
      i = name.lastIndex;
      const attributes = new Map<string, string>();
      let closed = false;
      for (;;) {
        while (/\s/.test(text[i] ?? '')) i += 1;
        if (text[i] === '>') {
          i += 1;
          break;
        }
        if (text.startsWith('/>', i)) {
          i += 2;
          closed = true;
          break;
        }
        if (i >= text.length) fail('標籤沒有結束');
        const key = /[^\s=/>]+/y;
        key.lastIndex = i;
        const attribute = key.exec(text)?.[0] ?? fail('屬性沒有名稱');
        i = key.lastIndex;
        while (/\s/.test(text[i] ?? 'x')) i += 1;
        if (text[i] !== '=') fail(`屬性 ${attribute} 沒有值`);
        i += 1;
        while (/\s/.test(text[i] ?? 'x')) i += 1;
        const quote = text[i];
        if (quote !== '"' && quote !== "'") fail(`屬性 ${attribute} 的值沒有引號`);
        const end = until(quote ?? '"', i + 1);
        attributes.set(attribute, decodeEntities(text.slice(i + 1, end)));
        i = end + 1;
      }
      count += 1;
      if (count > MAX_ELEMENTS) fail('元素太多');
      if (stack.length >= MAX_DEPTH) fail('巢狀太深');
      const element: XmlElement = { tag: localName(tag), attributes, children: [] };
      const parent = stack.at(-1);
      if (parent) parent.children.push(element);
      else root ??= element;
      if (!closed) stack.push(element);
    } else {
      const end = text.indexOf('<', i);
      const piece = text.slice(i, end < 0 ? text.length : end);
      if (piece.trim() !== '') stack.at(-1)?.children.push(decodeEntities(piece));
      i = end < 0 ? text.length : end;
    }
  }
  if (!root) return fail('沒有任何元素');
  return { root, comments };
}

// ── 位移與旋轉 ────────────────────────────────────────────────────────────────

/** x' = a·x + c·y + e，y' = b·x + d·y + f */
type Matrix = readonly [a: number, b: number, c: number, d: number, e: number, f: number];
const IDENTITY: Matrix = [1, 0, 0, 1, 0, 0];

/** 先做 `inner`，再做 `outer`。 */
function compose(outer: Matrix, inner: Matrix): Matrix {
  const [a, b, c, d, e, f] = outer;
  const [p, q, r, s, t, u] = inner;
  return [a * p + c * q, b * p + d * q, a * r + c * s, b * r + d * s, a * t + c * u + e, b * t + d * u + f];
}

function applyMatrix(matrix: Matrix, point: Vec2): Vec2 {
  return [
    matrix[0] * point[0] + matrix[2] * point[1] + matrix[4],
    matrix[1] * point[0] + matrix[3] * point[1] + matrix[5],
  ];
}

function numbers(text: string): number[] {
  return (text.match(/[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?/g) ?? []).map(Number);
}

export function parseTransform(text: string): Matrix | null {
  let matrix: Matrix = IDENTITY;
  const pattern = /([a-zA-Z]+)\s*\(([^)]*)\)/g;
  for (let match = pattern.exec(text); match; match = pattern.exec(text)) {
    const values = numbers(match[2] ?? '');
    const v = (index: number, fallback = 0) => values[index] ?? fallback;
    let step: Matrix;
    switch (match[1]) {
      case 'matrix':
        if (values.length !== 6) return null;
        step = [v(0), v(1), v(2), v(3), v(4), v(5)];
        break;
      case 'translate':
        step = [1, 0, 0, 1, v(0), v(1)];
        break;
      case 'scale':
        step = [v(0, 1), 0, 0, v(1, v(0, 1)), 0, 0];
        break;
      case 'rotate': {
        const angle = (v(0) * Math.PI) / 180;
        const turn: Matrix = [Math.cos(angle), Math.sin(angle), -Math.sin(angle), Math.cos(angle), 0, 0];
        step =
          values.length >= 3
            ? compose([1, 0, 0, 1, v(1), v(2)], compose(turn, [1, 0, 0, 1, -v(1), -v(2)]))
            : turn;
        break;
      }
      case 'skewX':
        step = [1, 0, Math.tan((v(0) * Math.PI) / 180), 1, 0, 0];
        break;
      case 'skewY':
        step = [1, Math.tan((v(0) * Math.PI) / 180), 0, 1, 0, 0];
        break;
      default:
        return null;
    }
    matrix = compose(matrix, step);
  }
  return matrix;
}

// ── 路徑 ──────────────────────────────────────────────────────────────────────

/** 橢圓弧換成三次貝茲（每段不超過四分之一圈）。算法是 SVG 規格附錄的端點寫法換成圓心寫法。 */
function arcToCubics(
  from: Vec2,
  radiusX: number,
  radiusY: number,
  turnDegrees: number,
  largeArc: boolean,
  sweep: boolean,
  to: Vec2,
): Cubic[] {
  let rx = Math.abs(radiusX);
  let ry = Math.abs(radiusY);
  if (rx === 0 || ry === 0 || (from[0] === to[0] && from[1] === to[1])) return [line(from, to)];
  const phi = (turnDegrees * Math.PI) / 180;
  const [cos, sin] = [Math.cos(phi), Math.sin(phi)];
  const dx = (from[0] - to[0]) / 2;
  const dy = (from[1] - to[1]) / 2;
  const x1 = cos * dx + sin * dy;
  const y1 = -sin * dx + cos * dy;
  const lambda = (x1 * x1) / (rx * rx) + (y1 * y1) / (ry * ry);
  if (lambda > 1) {
    rx *= Math.sqrt(lambda);
    ry *= Math.sqrt(lambda);
  }
  const top = rx * rx * ry * ry - rx * rx * y1 * y1 - ry * ry * x1 * x1;
  const bottom = rx * rx * y1 * y1 + ry * ry * x1 * x1;
  const factor = (largeArc !== sweep ? 1 : -1) * Math.sqrt(Math.max(0, top / bottom));
  const cx1 = (factor * rx * y1) / ry;
  const cy1 = (-factor * ry * x1) / rx;
  const cx = cos * cx1 - sin * cy1 + (from[0] + to[0]) / 2;
  const cy = sin * cx1 + cos * cy1 + (from[1] + to[1]) / 2;
  const start = Math.atan2((y1 - cy1) / ry, (x1 - cx1) / rx);
  let span = Math.atan2((-y1 - cy1) / ry, (-x1 - cx1) / rx) - start;
  if (!sweep && span > 0) span -= 2 * Math.PI;
  else if (sweep && span < 0) span += 2 * Math.PI;
  const pieces = Math.max(1, Math.ceil(Math.abs(span) / (Math.PI / 2) - 1e-9));
  const step = span / pieces;
  const handle = (4 / 3) * Math.tan(step / 4);
  const point = (angle: number): Vec2 => [
    cx + rx * Math.cos(angle) * cos - ry * Math.sin(angle) * sin,
    cy + rx * Math.cos(angle) * sin + ry * Math.sin(angle) * cos,
  ];
  const slope = (angle: number): Vec2 => [
    -rx * Math.sin(angle) * cos - ry * Math.cos(angle) * sin,
    -rx * Math.sin(angle) * sin + ry * Math.cos(angle) * cos,
  ];
  const cubics: Cubic[] = [];
  for (let k = 0; k < pieces; k++) {
    const [a0, a1] = [start + k * step, start + (k + 1) * step];
    const [p, q] = [k === 0 ? from : point(a0), k === pieces - 1 ? to : point(a1)];
    const [dp, dq] = [slope(a0), slope(a1)];
    cubics.push([
      p,
      [p[0] + handle * dp[0], p[1] + handle * dp[1]],
      [q[0] - handle * dq[0], q[1] - handle * dq[1]],
      q,
    ]);
  }
  return cubics;
}

/** 路徑的 `d`：絕對與相對的 M L H V C S Q T A Z，全部換成三次貝茲。 */
export function parsePath(data: string): Loop[] {
  const loops: Loop[] = [];
  let segments: Cubic[] = [];
  let start: Vec2 = [0, 0];
  let here: Vec2 = [0, 0];
  let open = false;
  /** 上一段的第二個控制點（S 要用）與二次曲線的控制點（T 要用） */
  let lastCubic: Vec2 | null = null;
  let lastQuad: Vec2 | null = null;
  let position = 0;
  let total = 0;

  const skip = () => {
    while (position < data.length && /[\s,]/.test(data[position] ?? '')) position += 1;
  };
  const number = (): number => {
    skip();
    const pattern = /[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?/y;
    pattern.lastIndex = position;
    const found = pattern.exec(data);
    if (!found) throw new Error(`路徑讀不懂：第 ${String(position)} 個字元應該是數字`);
    position = pattern.lastIndex;
    return Number(found[0]);
  };
  const flag = (): boolean => {
    skip();
    const char = data[position];
    if (char !== '0' && char !== '1')
      throw new Error(`路徑讀不懂：第 ${String(position)} 個字元應該是 0 或 1`);
    position += 1;
    return char === '1';
  };
  const finish = (closed: boolean) => {
    if (open && segments.length > 0) loops.push({ closed, segments });
    segments = [];
    open = false;
  };
  const push = (curve: Cubic) => {
    total += 1;
    if (total > MAX_SEGMENTS) throw new Error('路徑太長');
    segments.push(curve);
    here = curve[3];
  };

  let command = '';
  for (;;) {
    skip();
    if (position >= data.length) break;
    const char = data[position] ?? '';
    if (/[a-zA-Z]/.test(char)) {
      command = char;
      position += 1;
    } else if (command === '' || command.toUpperCase() === 'Z') {
      throw new Error(`路徑讀不懂：第 ${String(position)} 個字元應該是指令`);
    } else if (command === 'M') command = 'L';
    else if (command === 'm') command = 'l';
    const relative = command === command.toLowerCase();
    const point = (): Vec2 => {
      const [x, y] = [number(), number()];
      return relative ? [here[0] + x, here[1] + y] : [x, y];
    };
    switch (command.toUpperCase()) {
      case 'M': {
        finish(false);
        here = point();
        start = here;
        open = true;
        lastCubic = lastQuad = null;
        break;
      }
      case 'Z': {
        if (open) {
          if (Math.hypot(here[0] - start[0], here[1] - start[1]) > 1e-9) push(line(here, start));
          finish(true);
        }
        here = start;
        open = true; // Z 之後不寫 M 直接接著畫，起點是剛才那一圈的起點
        lastCubic = lastQuad = null;
        break;
      }
      case 'L': {
        push(line(here, point()));
        lastCubic = lastQuad = null;
        break;
      }
      case 'H': {
        const x = number();
        push(line(here, [relative ? here[0] + x : x, here[1]]));
        lastCubic = lastQuad = null;
        break;
      }
      case 'V': {
        const y = number();
        push(line(here, [here[0], relative ? here[1] + y : y]));
        lastCubic = lastQuad = null;
        break;
      }
      case 'C': {
        const [c1, c2, end] = [point(), point(), point()];
        push([here, c1, c2, end]);
        lastCubic = c2;
        lastQuad = null;
        break;
      }
      case 'S': {
        const c1: Vec2 = lastCubic ? [2 * here[0] - lastCubic[0], 2 * here[1] - lastCubic[1]] : here;
        const [c2, end] = [point(), point()];
        push([here, c1, c2, end]);
        lastCubic = c2;
        lastQuad = null;
        break;
      }
      case 'Q':
      case 'T': {
        const from = here;
        const control: Vec2 =
          command.toUpperCase() === 'Q'
            ? point()
            : lastQuad
              ? [2 * here[0] - lastQuad[0], 2 * here[1] - lastQuad[1]]
              : here;
        const end = point();
        push([
          from,
          [from[0] + (2 / 3) * (control[0] - from[0]), from[1] + (2 / 3) * (control[1] - from[1])],
          [end[0] + (2 / 3) * (control[0] - end[0]), end[1] + (2 / 3) * (control[1] - end[1])],
          end,
        ]);
        lastQuad = control;
        lastCubic = null;
        break;
      }
      case 'A': {
        const [rx, ry, turn] = [number(), number(), number()];
        const [large, sweep] = [flag(), flag()];
        for (const curve of arcToCubics(here, rx, ry, turn, large, sweep, point())) push(curve);
        lastCubic = lastQuad = null;
        break;
      }
      default:
        throw new Error(`路徑讀不懂：沒有 ${command} 這個指令`);
    }
  }
  finish(false);
  return loops;
}

/** 橢圓：四段貝茲，從最右邊開始、往 y 增加的方向走。 */
function ellipse(cx: number, cy: number, rx: number, ry: number): Loop {
  const unit: readonly (readonly [Vec2, Vec2, Vec2, Vec2])[] = [
    [
      [1, 0],
      [1, KAPPA],
      [KAPPA, 1],
      [0, 1],
    ],
    [
      [0, 1],
      [-KAPPA, 1],
      [-1, KAPPA],
      [-1, 0],
    ],
    [
      [-1, 0],
      [-1, -KAPPA],
      [-KAPPA, -1],
      [0, -1],
    ],
    [
      [0, -1],
      [KAPPA, -1],
      [1, -KAPPA],
      [1, 0],
    ],
  ];
  const place = (point: Vec2): Vec2 => [cx + point[0] * rx, cy + point[1] * ry];
  return { closed: true, segments: unit.map(([a, b, c, d]) => [place(a), place(b), place(c), place(d)]) };
}

function polygon(points: readonly Vec2[], closed: boolean): Loop[] {
  if (points.length < 2) return [];
  const segments: Cubic[] = [];
  for (let k = 0; k + 1 < points.length; k++) segments.push(line(at(points, k), at(points, k + 1)));
  if (closed) segments.push(line(at(points, points.length - 1), at(points, 0)));
  return [{ closed, segments }];
}

// ── 樣式 ──────────────────────────────────────────────────────────────────────

const PAINTED = ['fill', 'stroke', 'stroke-width', 'stroke-dasharray', 'display', 'visibility'] as const;
type Paint = Readonly<Partial<Record<(typeof PAINTED)[number], string>>>;

const NAMED_COLORS: Readonly<Record<string, string>> = {
  black: '#000000',
  white: '#ffffff',
  red: '#ff0000',
  green: '#008000',
  blue: '#0000ff',
  yellow: '#ffff00',
  gray: '#808080',
  grey: '#808080',
};

/** 顏色整理成 `#rrggbb`。`none` 回傳 null；讀不懂的回傳 undefined。 */
export function parseColor(text: string): string | null | undefined {
  const value = text.trim().toLowerCase();
  if (value === 'none' || value === 'transparent') return null;
  if (/^#[0-9a-f]{6}$/.test(value)) return value;
  if (/^#[0-9a-f]{3}$/.test(value)) return `#${Array.from(value.slice(1), (c) => c + c).join('')}`;
  const rgb = /^rgb\(\s*([\d.]+%?)\s*[, ]\s*([\d.]+%?)\s*[, ]\s*([\d.]+%?)\s*\)$/.exec(value);
  if (rgb) {
    const channel = (part: string | undefined) => {
      const raw = part ?? '0';
      const amount = raw.endsWith('%') ? (Number(raw.slice(0, -1)) * 255) / 100 : Number(raw);
      return Math.round(Math.min(255, Math.max(0, amount)))
        .toString(16)
        .padStart(2, '0');
    };
    return `#${channel(rgb[1])}${channel(rgb[2])}${channel(rgb[3])}`;
  }
  return NAMED_COLORS[value];
}

function declarations(text: string): Map<string, string> {
  const found = new Map<string, string>();
  for (const piece of text.split(';')) {
    const colon = piece.indexOf(':');
    if (colon > 0) found.set(piece.slice(0, colon).trim().toLowerCase(), piece.slice(colon + 1).trim());
  }
  return found;
}

/** `<style>` 裡的規則。只認「.類別 { … }」這一種寫法（向量繪圖軟體轉存的就是這種）。 */
function parseCss(text: string, unhandled: (selector: string) => void): Map<string, Map<string, string>> {
  const rules = new Map<string, Map<string, string>>();
  const body = text.replace(/\/\*[\s\S]*?\*\//g, '');
  const pattern = /([^{}]+)\{([^}]*)\}/g;
  for (let match = pattern.exec(body); match; match = pattern.exec(body)) {
    const found = declarations(match[2] ?? '');
    for (const selector of (match[1] ?? '').split(',').map((part) => part.trim())) {
      if (!/^\.[\w-]+$/.test(selector)) {
        unhandled(selector);
        continue;
      }
      const name = selector.slice(1);
      const merged = rules.get(name) ?? new Map<string, string>();
      for (const [key, value] of found) merged.set(key, value);
      rules.set(name, merged);
    }
  }
  return rules;
}

const UNIT_INCHES: Readonly<Record<string, number>> = {
  in: 1,
  mm: 1 / 25.4,
  cm: 1 / 2.54,
  pt: 1 / 72,
  pc: 1 / 6,
};

/** 長度：數字加上可有可無的單位。回傳數字與單位。 */
function parseLength(text: string | undefined): { value: number; unit: string } | null {
  const match = /^\s*([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)\s*([a-z%]*)\s*$/i.exec(text ?? '');
  return match ? { value: Number(match[1]), unit: (match[2] ?? '').toLowerCase() } : null;
}

// ── 名稱 ──────────────────────────────────────────────────────────────────────

/**
 * 把轉存時編過碼的代號解回給人看的名稱。兩種常見的寫法都認：
 *  - 另外附 `data-name` 的：直接用它；
 *  - 只有 id 的：`_x十六進位_` 是一個字元，其餘的底線是空白；
 *    同名的東西後面會被加上 `_1_` 或 `-2` 這種序號，去掉序號之後的代號在檔案裡找得到才當成序號。
 */
export function decodeName(
  id: string | undefined,
  dataName: string | undefined,
  known: ReadonlySet<string>,
): string {
  if (dataName !== undefined) return dataName.trim();
  if (id === undefined) return '';
  let base = id;
  const numbered = /^(.+)_(\d+)_$/.exec(id) ?? /^(.+)-(\d+)$/.exec(id);
  if (numbered?.[1] !== undefined && known.has(numbered[1])) base = numbered[1];
  return base
    .replace(/_x([0-9A-Fa-f]{2,6})_|_/g, (_whole, hex: string | undefined) =>
      hex === undefined ? ' ' : String.fromCodePoint(Number.parseInt(hex, 16)),
    )
    .trim();
}

// ── SVG → 圖面資料 ────────────────────────────────────────────────────────────

const IGNORED = new Set(['title', 'desc', 'metadata', 'defs', 'style', 'script']);
const DEFINITIONS = new Set([
  ...['linearGradient', 'radialGradient', 'pattern', 'clipPath', 'mask', 'symbol', 'marker', 'filter'],
]);
const SHAPES = new Set(['path', 'rect', 'circle', 'ellipse', 'line', 'polyline', 'polygon']);
const REASONS: Readonly<Record<string, string>> = {
  text: '文字不匯入。要當成形狀請先轉成外框',
  image: '內嵌或連結的影像不匯入，也不讀外部連結',
  use: '符號（重複使用的圖形）不展開。請先展開成一般的路徑',
  foreignObject: '不是 SVG 的內容',
  svg: '巢狀的 SVG 不處理',
};

export function readSvg(text: string, options: SvgOptions = {}): Drawing {
  if (text.length > (options.maxLength ?? MAX_LENGTH)) throw new Error('SVG 檔太大');
  const { root, comments } = parseXml(text);
  if (root.tag !== 'svg') throw new Error('這不是 SVG 檔：最外層不是 <svg>');
  const unhandled: Unhandled[] = [];
  const note = (kind: string, where: string, reason: string) => {
    if (unhandled.length < MAX_NOTES) unhandled.push({ kind, where, reason });
  };

  // 先掃一遍：所有的代號（解名稱要用）與 <style>
  const known = new Set<string>();
  let css = '';
  const scan = (element: XmlElement) => {
    const id = element.attributes.get('id');
    if (id !== undefined) known.add(id);
    if (element.tag === 'style')
      css += element.children.filter((child) => typeof child === 'string').join('\n');
    for (const child of element.children) if (typeof child !== 'string') scan(child);
  };
  scan(root);
  const rules = parseCss(css, (selector) => {
    note('css', `<style> ${selector}`, '樣式表只認「.類別」這一種選擇器');
  });

  // 單位：畫板多大、一個單位是幾公釐
  const view = numbers(root.attributes.get('viewBox') ?? '');
  const width = parseLength(root.attributes.get('width'));
  const height = parseLength(root.attributes.get('height'));
  const perInch = options.unitsPerInch ?? 72;
  let unit = 25.4 / perInch;
  let units = `檔案沒有寫實體單位：照一英寸 ${String(perInch)} 個單位換算`;
  const boxWidth = view.length === 4 ? at(view, 2) : (width?.value ?? 0);
  const boxHeight = view.length === 4 ? at(view, 3) : (height?.value ?? 0);
  const physical = width ? UNIT_INCHES[width.unit] : undefined;
  if (width && physical !== undefined && boxWidth > 0) {
    unit = (width.value * physical * 25.4) / boxWidth;
    units = `照 width（${String(width.value)}${width.unit}）與 viewBox 的寬換算`;
  }
  if (root.attributes.has('preserveAspectRatio')) {
    note('viewBox', '<svg>', 'preserveAspectRatio 不處理：假設寬與高用同一個比例');
  }
  const origin: Matrix = [
    unit,
    0,
    0,
    unit,
    -(view.length === 4 ? at(view, 0) : 0) * unit,
    -(view.length === 4 ? at(view, 1) : 0) * unit,
  ];

  const paintOf = (element: XmlElement, inherited: Paint): Paint => {
    const paint: Record<string, string> = { ...inherited };
    for (const key of PAINTED) {
      const value = element.attributes.get(key);
      if (value !== undefined) paint[key] = value;
    }
    for (const name of (element.attributes.get('class') ?? '').split(/\s+/)) {
      for (const [key, value] of rules.get(name) ?? []) paint[key] = value;
    }
    for (const [key, value] of declarations(element.attributes.get('style') ?? '')) paint[key] = value;
    return paint;
  };

  const shapeLoops = (element: XmlElement, where: string): Loop[] => {
    const value = (name: string) => parseLength(element.attributes.get(name))?.value ?? 0;
    switch (element.tag) {
      case 'path':
        return parsePath(element.attributes.get('d') ?? '');
      case 'circle':
        return [ellipse(value('cx'), value('cy'), value('r'), value('r'))];
      case 'ellipse':
        return [ellipse(value('cx'), value('cy'), value('rx'), value('ry'))];
      case 'line':
        return [{ closed: false, segments: [line([value('x1'), value('y1')], [value('x2'), value('y2')])] }];
      case 'rect': {
        const [x, y, w, h] = [value('x'), value('y'), value('width'), value('height')];
        if (element.attributes.has('rx') || element.attributes.has('ry')) {
          const rx = Math.min(value('rx') || value('ry'), w / 2);
          const ry = Math.min(value('ry') || value('rx'), h / 2);
          return parsePath(
            `M${String(x + rx)},${String(y)}H${String(x + w - rx)}A${String(rx)},${String(ry)} 0 0 1 ${String(x + w)},${String(y + ry)}` +
              `V${String(y + h - ry)}A${String(rx)},${String(ry)} 0 0 1 ${String(x + w - rx)},${String(y + h)}` +
              `H${String(x + rx)}A${String(rx)},${String(ry)} 0 0 1 ${String(x)},${String(y + h - ry)}` +
              `V${String(y + ry)}A${String(rx)},${String(ry)} 0 0 1 ${String(x + rx)},${String(y)}Z`,
          );
        }
        return polygon(
          [
            [x, y],
            [x + w, y],
            [x + w, y + h],
            [x, y + h],
          ],
          true,
        );
      }
      case 'polyline':
      case 'polygon': {
        const flat = numbers(element.attributes.get('points') ?? '');
        const points: Vec2[] = [];
        for (let k = 0; k + 1 < flat.length; k += 2) points.push([at(flat, k), at(flat, k + 1)]);
        return polygon(points, element.tag === 'polygon');
      }
      default:
        note('element', where, `不認得 <${element.tag}>`);
        return [];
    }
  };

  const walk = (element: XmlElement, matrix: Matrix, inherited: Paint, path: string): Node | null => {
    const id = element.attributes.get('id');
    const name = decodeName(id, element.attributes.get('data-name'), known);
    const where = `${path}/${name !== '' ? name : (id ?? `<${element.tag}>`)}`;
    if (IGNORED.has(element.tag) || DEFINITIONS.has(element.tag)) return null;
    const reason = REASONS[element.tag];
    if (reason !== undefined) {
      const snippet =
        element.tag === 'text'
          ? `「${element.children
              .filter((c) => typeof c === 'string')
              .join('')
              .slice(0, 20)}」`
          : '';
      note(element.tag === 'use' ? 'symbol' : element.tag, where + snippet, reason);
      return null;
    }
    const paint = paintOf(element, inherited);
    if (paint.display === 'none' || paint.visibility === 'hidden') {
      note('hidden', where, '隱藏的圖層或物件不匯入');
      return null;
    }
    for (const key of ['clip-path', 'mask', 'filter']) {
      const styled = declarations(element.attributes.get('style') ?? '').get(key);
      if (element.attributes.has(key) || styled !== undefined) {
        note(key, where, '遮色片、剪裁與濾鏡不處理：形狀照沒有被遮住的樣子讀進來');
      }
    }
    const transform = element.attributes.get('transform');
    let local = matrix;
    if (transform !== undefined) {
      const parsed = parseTransform(transform);
      if (parsed) local = compose(matrix, parsed);
      else note('transform', where, `讀不懂這個 transform：${transform.slice(0, 40)}`);
    }
    if (element.tag === 'g' || element.tag === 'switch' || element.tag === 'a') {
      const children: Node[] = [];
      for (const child of element.children) {
        if (typeof child === 'string') continue;
        const node = walk(child, local, paint, where);
        if (node) children.push(node);
      }
      return { kind: 'layer', name, rawId: id ?? null, children } satisfies Layer;
    }
    if (!SHAPES.has(element.tag)) {
      note('element', where, `不認得 <${element.tag}>`);
      return null;
    }
    const size = Math.sqrt(Math.abs(local[0] * local[3] - local[1] * local[2]));
    const loops = shapeLoops(element, where).map((loop) => ({
      closed: loop.closed,
      segments: loop.segments.map(([a, b, c, d]): Cubic => [
        applyMatrix(local, a),
        applyMatrix(local, b),
        applyMatrix(local, c),
        applyMatrix(local, d),
      ]),
    }));
    // 填色：SVG 沒寫就是黑色
    let fill: string | null = '#000000';
    const rawFill = paint.fill;
    if (rawFill !== undefined) {
      if (rawFill.trim().startsWith('url(')) {
        note('gradient', where, '漸層與圖樣填色不處理：這個形狀當成沒有填色');
        fill = null;
      } else {
        const parsed = parseColor(rawFill);
        if (parsed === undefined) note('color', where, `讀不懂這個顏色：${rawFill}`);
        fill = parsed ?? null;
      }
    }
    let stroke: Stroke | null = null;
    const rawStroke = paint.stroke;
    if (rawStroke !== undefined) {
      const color = rawStroke.trim().startsWith('url(') ? undefined : parseColor(rawStroke);
      if (color === undefined) note('color', where, `讀不懂這個線條顏色：${rawStroke}`);
      else if (color !== null) {
        const thickness = parseLength(paint['stroke-width']);
        const dashText = paint['stroke-dasharray'] ?? 'none';
        const dash = dashText.trim() === 'none' ? [] : numbers(dashText).map((value) => value * size);
        stroke = {
          color,
          width: (thickness?.value ?? 1) * size,
          dash: dash.some((value) => value > 0) ? dash : [],
        };
      }
    }
    return { kind: 'shape', name, rawId: id ?? null, origin: element.tag, loops, fill, stroke };
  };

  const layers: Node[] = [];
  for (const child of root.children) {
    if (typeof child === 'string') continue;
    const node = walk(child, origin, paintOf(root, {}), '');
    if (node) layers.push(node);
  }
  const generator =
    comments.map((comment) => /Generator:\s*(.+?)\s*$/.exec(comment.trim())?.[1]).find(Boolean) ?? null;
  return {
    source: { format: 'svg', generator, units },
    artboard: { width: boxWidth * unit, height: boxHeight * unit },
    layers,
    unhandled,
  };
}
