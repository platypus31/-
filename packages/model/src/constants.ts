/**
 * 設計檔與鞋楦套件共用的固定值。
 *
 * 這些是格式規格的一部分（`docs/spec/shoe-file.md`、`docs/spec/last-package.md`）。
 * Python 端讀的是由這裡產生的 `schema/shoemaker.constants.json`，不另外寫一份。
 */

/**
 * 格式版本。設計檔已經凍結為第 1 版（`docs/adr/0026-shoe-file-v1.md`）：之後每次變更都加版本號，
 * 並在 `upgrade.ts` 附升級函式與升級前後的案例。第 0 版是凍結之前的草稿，讀檔時會自動升級。
 * 鞋楦套件還是草稿（第 0 版），要等真實鞋楦匯入的驗證才凍結。
 */
export const SHOE_FORMAT = 'shoemaker.shoe';
export const SHOE_VERSION = 1;
export const LAST_FORMAT = 'shoemaker.last';
export const LAST_VERSION = 0;
/** 鞋底套件也是草稿：第一份不是程式算出來的鞋底放進來用過之後才凍結。 */
export const SOLE_FORMAT = 'shoemaker.sole';
export const SOLE_MESH_FORMAT = 'shoemaker.sole-mesh';
export const SOLE_VERSION = 0;
export const OPERATION_FORMAT = 'shoemaker.operation';

/** 楦面地圖：內側、外側各一張，單位公釐。 */
export const CHARTS = ['medial', 'lateral'] as const;
export type ChartId = (typeof CHARTS)[number];

/**
 * 基準線：地圖的邊界。點可以掛在基準線上（記錄在線上的比例 t），線可以沿著基準線走。
 * t 是 0 與 1 的位置見鞋楦套件的規格。
 */
export const DATUM_LINES = ['front-center', 'back-center', 'feather-medial', 'feather-lateral'] as const;
export type DatumLineId = (typeof DATUM_LINES)[number];

/** 每條基準線是哪幾張地圖的邊界。中線兩張都算，所以跨中線的線可以在中線上的點相接。 */
export const LINE_CHARTS: Readonly<Record<DatumLineId, readonly ChartId[]>> = {
  'front-center': ['medial', 'lateral'],
  'back-center': ['medial', 'lateral'],
  'feather-medial': ['medial'],
  'feather-lateral': ['lateral'],
};

/**
 * 基準線交會的地方。鞋頭點與後跟點各在三條線上，檔案裡一律寫成中線上的 t = 0
 * （`canonical`），不寫成楦底線的端點，同一個位置才不會有兩種寫法。
 */
export const JUNCTIONS = [
  {
    id: 'toe',
    canonical: { on: 'front-center', t: 0 },
    also: [
      { on: 'feather-medial', t: 0 },
      { on: 'feather-lateral', t: 0 },
    ],
  },
  {
    id: 'heel',
    canonical: { on: 'back-center', t: 0 },
    also: [
      { on: 'feather-medial', t: 1 },
      { on: 'feather-lateral', t: 1 },
    ],
  },
] as const satisfies readonly {
  id: string;
  canonical: { on: DatumLineId; t: number };
  also: readonly { on: DatumLineId; t: number }[];
}[];

/** 座標（公釐）存到小數第幾位。 */
export const COORDINATE_DECIMALS = 3;
/** 基準線上的比例存到小數第幾位。 */
export const RATIO_DECIMALS = 6;
/** 同一條基準線上兩個比例相差不超過這個值，就當成同一個位置。 */
export const RATIO_COINCIDENCE = 1e-6;
/** 座標的絕對值上限（公釐）。超過多半是單位弄錯。 */
export const COORDINATE_LIMIT = 10000;
/** 疊合順序的上限。 */
export const LAYER_LIMIT = 999;
/** 厚度、離邊距離、間距、孔徑這類尺寸（公釐）的上限。超過多半是單位弄錯。 */
export const LENGTH_LIMIT = 1000;
/** 尺寸與角度存到小數第幾位（和座標相同）。 */
export const MEASURE_DECIMALS = 3;
/** 密度（g/cm³）的上限與存到小數第幾位。 */
export const DENSITY_LIMIT = 25;
export const DENSITY_DECIMALS = 3;

/**
 * 做法：這一片怎麼固定在底下那一層上。沒有寫的是還沒決定。
 * 車線、壓紋這些看得到的工藝是細節（`details.ts`），不在這裡。
 */
export const JOINS = ['stitched', 'bonded', 'cemented', 'welded'] as const;
export type Join = (typeof JOINS)[number];
export const JOIN_NAMES: Readonly<Record<Join, string>> = {
  stitched: '車縫',
  bonded: '熱貼（熱熔膠膜貼合，不車線）',
  cemented: '膠貼',
  welded: '高週波熔接',
};
