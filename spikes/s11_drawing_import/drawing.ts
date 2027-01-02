// 圖面資料：匯入流程第一段（讀檔）交給後面幾段的東西。
//
// 它和來源格式無關：SVG、之後的可編輯 PDF、DXF、或把點陣圖描成向量的來源，都產生同一份資料。
// 後面的判讀、對位、貼到楦面只讀這一份，不知道檔案原本是什麼格式。
//
// 這是驗證用的程式。通過之後整理進正式的套件。
import type { Cubic, Vec2 } from '@shoemaker/geom';

/** 一圈（或一條）路徑：一段一段的三次貝茲頭尾相接。直線是控制桿長度為零的曲線。 */
export interface Loop {
  readonly closed: boolean;
  readonly segments: readonly Cubic[];
}

/** 線條的樣式。寬度與虛線的長度都已經換成公釐。`dash` 是空的代表實線。 */
export interface Stroke {
  readonly color: string;
  readonly width: number;
  readonly dash: readonly number[];
}

/** 一個形狀。座標已經套完位移與旋轉、換成公釐，原點在畫板左上角，y 往下。 */
export interface Shape {
  readonly kind: 'shape';
  /** 給人看的名稱（已經把來源格式的編碼解開） */
  readonly name: string;
  /** 來源檔裡原本的代號，查問題時用 */
  readonly rawId: string | null;
  /** 來源檔裡是哪一種東西（例如 path、circle），只放在報告裡，後面的流程不看它 */
  readonly origin: string;
  readonly loops: readonly Loop[];
  /** 填色，`#rrggbb`；沒有填色是 null */
  readonly fill: string | null;
  readonly stroke: Stroke | null;
}

/** 圖層（或群組）。`children` 由下往上排：排在後面的蓋在前面的上面。 */
export interface Layer {
  readonly kind: 'layer';
  readonly name: string;
  readonly rawId: string | null;
  readonly children: readonly Node[];
}

export type Node = Layer | Shape;

/** 來源檔裡有、但這一段沒有處理的東西。不會默默丟掉，一律列在匯入報告裡。 */
export interface Unhandled {
  /** 種類，例如 text、image、gradient、clip-path */
  readonly kind: string;
  /** 在哪裡：圖層的路徑加上代號 */
  readonly where: string;
  readonly reason: string;
}

export interface Drawing {
  readonly source: {
    /** 來源格式，例如 svg */
    readonly format: string;
    /** 產生這個檔的軟體，讀得出來才有 */
    readonly generator: string | null;
    /** 長度怎麼換成公釐的，給人核對用 */
    readonly units: string;
  };
  /** 畫板的大小（公釐） */
  readonly artboard: { readonly width: number; readonly height: number };
  readonly layers: readonly Node[];
  readonly unhandled: readonly Unhandled[];
}

/** 用四段貝茲畫圓時，控制桿的長度是半徑的幾倍。 */
export const KAPPA = (4 / 3) * (Math.SQRT2 - 1);

export function line(from: Vec2, to: Vec2): Cubic {
  return [from, from, to, to];
}

/** 形狀的總數（含圖層裡面的）。 */
export function countShapes(nodes: readonly Node[]): number {
  let total = 0;
  for (const node of nodes) total += node.kind === 'shape' ? 1 : countShapes(node.children);
  return total;
}
