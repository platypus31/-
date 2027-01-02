// 匯入設定：設計師的畫法慣例，寫成資料，不寫死在程式裡。
//
// 判讀（哪個圖層是哪個視圖、什麼算零件、什麼算車線）、對位的方法與容許的誤差都從這裡來。
// `settings.default.json` 是配合測試圖的預設值；換一位設計師、換一種畫法，換的是這一份資料。
// 設定沒有涵蓋到的東西，判讀那一段會列在報告裡，不會自己猜。
import defaults from './settings.default.json';

export const VIEW_KEYS = ['lateral', 'medial', 'top', 'back', 'bottom'] as const;
export type ViewKey = (typeof VIEW_KEYS)[number];
export const ROLE_KEYS = ['upper', 'sole', 'stitching', 'eyelets', 'template', 'marks'] as const;
export type RoleKey = (typeof ROLE_KEYS)[number];
export type RegistrationMethod = 'marks' | 'points' | 'outline';
export type OutlineStep = 'two-point' | 'scale' | 'affine' | 'contour';
export type Pair = readonly [number, number];

export interface ImportSettings {
  readonly format: string;
  /** 每個視圖的圖層叫什麼（可以列好幾個名稱）。`reach` 只有後視用：畫到後跟往前多長（公釐）。 */
  readonly views: Readonly<Record<ViewKey, { readonly layers: readonly string[]; readonly reach?: number }>>;
  /** 視圖底下每一種子圖層叫什麼。 */
  readonly roles: Readonly<Record<RoleKey, readonly string[]>>;
  readonly parts: {
    /** 比這個面積（平方公釐）小的封閉色塊不當成零件 */
    readonly minArea: number;
    /** 目錄裡查不到的名稱要對到哪個目錄編號 */
    readonly aliases: Readonly<Record<string, string>>;
  };
  readonly stitching: {
    /** 車線圖層裡的實線當成哪一種細節 */
    readonly solid: 'emboss-line' | 'bead';
    /** 同一個零件上，離邊距離差不到這個值（公釐）的算同一道 */
    readonly rowGap: number;
    /** 比這個長度（公釐）短的線不算 */
    readonly minLength: number;
    /** 虛線的「線長 ÷ 間隔」落在這個範圍裡的當成人字車 */
    readonly zigzagDash: Pair;
  };
  readonly eyelets: {
    readonly minRadius: number;
    readonly maxRadius: number;
    /** 長寬比超過這個值的不算圓 */
    readonly maxAspect: number;
    /** 不同視圖上的兩個鞋眼，在楦面上相距不到這個值（公釐）的是同一個 */
    readonly mergeWithin: number;
    /** 鞋眼沿著哪一條邊排：只看離這一排鞋眼不到這個值（公釐）的邊 */
    readonly edgeWithin: number;
  };
  readonly registration: {
    /** 依序試這幾種對位方法，用第一種做得到的 */
    readonly order: readonly RegistrationMethod[];
    readonly marks: {
      readonly names: Readonly<Record<'a' | 'b' | 'c', readonly string[]>>;
      /** 記號離鞋楦在這個視圖上的外框多遠（公釐）：左右、下方、上方 */
      readonly side: number;
      readonly below: number;
      readonly above: number;
    };
    /** 人工給的兩組對應點：圖上的位置（公釐）→ 視圖上的位置（公釐） */
    readonly points: Readonly<
      Partial<Record<ViewKey, { readonly from: readonly [Pair, Pair]; readonly to: readonly [Pair, Pair] }>>
    >;
    readonly outline: {
      /** 照輪廓自動對位要做到哪一步 */
      readonly steps: readonly OutlineStep[];
      /** 圖的外緣和鞋楦的輪廓差不到這個值（公釐），才相信那一段畫的是鞋楦的輪廓 */
      readonly trust: number;
    };
  };
  readonly placement: {
    /** 節點離基準線不到這個值（畫面上的公釐）就掛到線上。照輪廓對位的舊圖用這個值 */
    readonly snap: number;
    /** 有對位記號的圖位置是準的，用這個比較小的值：側面圖上靠近中線的線，離中線零點幾公釐就已經是楦面上好幾公釐 */
    readonly snapExact: number;
    /**
     * 照輪廓對位的舊圖上，內外兩張側面圖都有的同名零件：節點離前後中線不到這個值就掛上去。
     * 兩側都畫的同名零件一定在中線相接，所以可以比一般的門檻寬
     */
    readonly snapShared: number;
    /**
     * 同名的零件在內外兩側各有一段貼著中線，兩段的兩端沿中線差不到這個值（公釐）就當成同一片、在中線上接起來。
     * 這是畫法的約定：中線上有接縫的零件，兩側要取不同的名稱
     */
    readonly join: number;
    /** 每一段貝茲取幾個點去貼楦面 */
    readonly samples: number;
    /** 兩個點相距不到這個值（公釐）就當成同一個點 */
    readonly weld: number;
  };
  /** 沒有內側圖時把外側鏡射過去；名稱照這幾組字替換 */
  readonly mirror: { readonly rename: readonly (readonly [string, string])[] };
  readonly multiView: {
    /** 用不用俯視與後視：判斷零件在中線上蓋住哪一段、補上側面圖畫不出來的零件 */
    readonly enabled: boolean;
    /**
     * 側面圖不準的地方，要不要換成俯視或後視上同名零件最近的線。
     * 驗證十一量到沒有幫助（一個零件附近常常不只一條線，會挑錯），所以預設關掉，留著是為了對照
     */
    readonly replace: boolean;
    /** 畫面 1 公釐等於楦面幾公釐以上算「不準」 */
    readonly stretch: number;
    /** 俯視或後視的線要在這個距離（公釐）之內才拿來用 */
    readonly within: number;
  };
}

export const DEFAULT_SETTINGS = defaults as unknown as ImportSettings;

export type Patch<T> = {
  readonly [K in keyof T]?: T[K] extends readonly unknown[] ? T[K] : T[K] extends object ? Patch<T[K]> : T[K];
};

function merge<T>(base: T, patch: unknown): T {
  if (patch === undefined) return base;
  if (typeof base !== 'object' || base === null || Array.isArray(base)) return patch as T;
  if (typeof patch !== 'object' || patch === null || Array.isArray(patch))
    throw new Error('匯入設定的形狀不對');
  const result: Record<string, unknown> = { ...(base as Record<string, unknown>) };
  for (const [key, value] of Object.entries(patch)) result[key] = merge(result[key], value);
  return result as T;
}

/** 只寫要改的欄位，其餘沿用預設值。清單（圖層名稱那些）是整個換掉，不是接在後面。 */
export function withSettings(
  patch: Patch<ImportSettings>,
  base: ImportSettings = DEFAULT_SETTINGS,
): ImportSettings {
  return merge(base, patch);
}

/** 比對名稱用的寫法：不分大小寫，底線與連續的空白都當成一個空白。 */
export function plainName(name: string): string {
  return name
    .replace(/[_\s]+/g, ' ')
    .trim()
    .toLowerCase();
}

export function nameIn(name: string, candidates: readonly string[]): boolean {
  const plain = plainName(name);
  return candidates.some((candidate) => plainName(candidate) === plain);
}
