// 匯入流程第一段的第二種來源：很簡單的 JSON，每個形狀只有貝茲路徑與樣式。
//
// 它存在的目的是證明流程的切法是真的：同一張圖換一種格式讀進來，產生的是同一份圖面資料，
// 第二段以後（判讀、對位、貼到楦面、產出）一行都不用改，結果也相同。
// 之後要加可編輯的 PDF、DXF 或描圖的來源，要寫的就是像這樣的一個檔。
//
// 格式（`shoemaker.spike.outline`，只給這項驗證用）：
//   { format, unit: 'pt' | 'mm', artboard: [寬, 高],
//     layers: [ { layer: 名稱, children: [...] } | { shape: 名稱, loops: [ { closed, start: [x, y],
//       curves: [[c1x, c1y, c2x, c2y, x, y], ...] } ], fill, stroke?: { color, width, dash } } ] }
import type { Cubic, Vec2 } from '@shoemaker/geom';
import type { Drawing, Loop, Node, Stroke } from './drawing';
import { at } from './util';

interface OutlineLoop {
  closed: boolean;
  start: [number, number];
  curves: number[][];
}
interface OutlineNode {
  layer?: string;
  children?: OutlineNode[];
  shape?: string;
  loops?: OutlineLoop[];
  fill?: string | null;
  stroke?: { color: string; width: number; dash: number[] };
}
interface OutlineFile {
  format: string;
  unit: string;
  artboard: [number, number];
  layers: OutlineNode[];
}

const UNIT_MM: Readonly<Record<string, number>> = { mm: 1, pt: 25.4 / 72 };

export function readOutline(input: unknown): Drawing {
  const file = input as OutlineFile;
  if (file.format !== 'shoemaker.spike.outline') throw new Error('這不是折線清單的 JSON');
  const unit = UNIT_MM[file.unit];
  if (unit === undefined) throw new Error(`不認得這個單位：${file.unit}`);
  const point = (x: number, y: number): Vec2 => [x * unit, y * unit];

  const node = (entry: OutlineNode): Node => {
    if (entry.layer !== undefined) {
      return { kind: 'layer', name: entry.layer, rawId: null, children: (entry.children ?? []).map(node) };
    }
    const loops: Loop[] = (entry.loops ?? []).map((loop) => {
      let here = point(loop.start[0], loop.start[1]);
      const segments = loop.curves.map((numbers): Cubic => {
        const curve: Cubic = [
          here,
          point(at(numbers, 0), at(numbers, 1)),
          point(at(numbers, 2), at(numbers, 3)),
          point(at(numbers, 4), at(numbers, 5)),
        ];
        here = curve[3];
        return curve;
      });
      return { closed: loop.closed, segments };
    });
    const stroke: Stroke | null = entry.stroke
      ? {
          color: entry.stroke.color,
          width: entry.stroke.width * unit,
          dash: entry.stroke.dash.map((value) => value * unit),
        }
      : null;
    return {
      kind: 'shape',
      name: entry.shape ?? '',
      rawId: null,
      origin: 'outline',
      loops,
      fill: entry.fill ?? null,
      stroke,
    };
  };

  return {
    source: { format: 'outline-json', generator: null, units: `檔案寫明單位是 ${file.unit}` },
    artboard: { width: file.artboard[0] * unit, height: file.artboard[1] * unit },
    layers: file.layers.map(node),
    unhandled: [],
  };
}
