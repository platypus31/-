/**
 * 素材包（`library.json`）的形狀。
 *
 * 素材包是一包可以重複使用的東西：鞋楦、整雙鞋的範本、鞋面的元素、硬件、中底、底板、大底、
 * 鞋墊、配件、材料、配色、做法。不管是哪一種，每一筆都用同一種「卡片表頭」描述自己，
 * 所以可以放在同一個清單裡找、用同樣的條件篩選。每一種東西自己的內容（鞋楦的網格、
 * 大底的形狀……）不在表頭裡，表頭只用 `payload` 指過去。
 *
 * 這一版是草稿（第 0 版）：欄位還可能改，改了不附升級程式。
 * 欄位的意義與規則見 `docs/spec/library.md`。形狀管不到的規則（代號存不存在、
 * 內容指紋對不對、公開的包裡有沒有私有欄位）只實作在 Python（`python/shoemaker/library/`）。
 */
import { SHELVES, ZONES, componentCode, pattern, slug, text } from '@shoemaker/catalog';
import { z } from 'zod';

export const LIBRARY_FORMAT = 'shoemaker.library';
/** 格式版本。0 是草稿。 */
export const LIBRARY_VERSION = 0;

/** 整包公開或私有。私有的包可以帶來源、廠商、料號這些不公開的欄位。 */
export const PACK_VISIBILITIES = ['public', 'private'] as const;
/** 風格的層級：經典款、當季流行、前衛實驗。 */
export const STYLE_TIERS = ['classic', 'trend', 'avant'] as const;
/** 尺碼系統。 */
export const SIZE_SYSTEMS = ['EU', 'US', 'UK', 'JP', 'Mondopoint'] as const;
export const SIDES = ['left', 'right'] as const;
/** 可以記錄的量測項目。清單是固定的，同一種量才會用同一個名字。 */
export const MEASURES = [
  'weight',
  'thickness',
  'hardness',
  'density',
  'stack-heel',
  'stack-forefoot',
  'drop',
  'length',
  'width',
  'girth',
] as const;
/**
 * 可以是零或負數的量測項目。只有前後落差：前掌比後跟高的鞋，落差是負的。
 * 其餘的都是量出來的大小（重量、厚度、硬度、密度、長寬圍、前後掌的厚度），要大於零。
 */
export const SIGNED_MEASURES = ['drop'] as const satisfies readonly (typeof MEASURES)[number][];
/** 數字是怎麼來的：實際量的、估的，還是規格上寫的。 */
export const MEASURE_BASES = ['measured', 'estimated', 'nominal'] as const;
/** 做到哪裡：`idea` 只有文字、還沒有形狀；`draft` 有內容但還沒確認；`reviewed` 確認過。 */
export const ITEM_STATUSES = ['idea', 'draft', 'reviewed'] as const;
/** 這筆素材是怎麼來的。 */
export const ORIGINS = ['original', 'redrawn', 'generated', 'measured', 'supplier', 'legacy'] as const;

const year = pattern(/^[0-9]{4}$/, '年份要寫成四位數字，例如 2026');
const catalogVersion = pattern(/^[0-9]+\.[0-9]+\.[0-9]+$/, '版本要寫成 1.2.3 的形式');
const fileHash = pattern(/^sha256:[0-9a-f]{64}$/, '內容指紋要寫成 sha256: 加上 64 個十六進位字元');
/** 相對於素材包資料夾的路徑。開頭可以用 `../` 往上走；走到哪裡為止由檢查決定。 */
const relativePath = pattern(
  /^(\.\.\/)*[0-9a-z][0-9a-z._-]*(\/[0-9a-z][0-9a-z._-]*)*$/,
  '路徑要是相對於素材包資料夾的路徑，只用小寫英數、句點、底線與連字號，往上一層寫 ../',
);

const nameSchema = z.strictObject({ zh: text, en: text.optional() });

function measurement(value: z.ZodNumber) {
  return z.strictObject({ value, unit: text, basis: z.enum(MEASURE_BASES) });
}
/**
 * 量出來的大小要大於零。負的厚度或重量沒有意義，放進來的話會一路算到重量與 3D 去，
 * 所以在讀檔的時候就擋，不等到用的時候。
 */
const sizeSchema = measurement(z.number().positive()).optional();
/** `SIGNED_MEASURES` 裡的項目：可以是零或負的。 */
const signedSchema = measurement(z.number()).optional();
/** 每一個量測項目各自的規則。少列或多列一個項目，型別檢查會擋。 */
const measuredSchema = z.strictObject({
  weight: sizeSchema,
  thickness: sizeSchema,
  hardness: sizeSchema,
  density: sizeSchema,
  'stack-heel': sizeSchema,
  'stack-forefoot': sizeSchema,
  drop: signedSchema,
  length: sizeSchema,
  width: sizeSchema,
  girth: sizeSchema,
} satisfies Record<(typeof MEASURES)[number], z.ZodType>);

/** 卡片表頭：每一筆素材都有的欄位。 */
export const libraryItemSchema = z.strictObject({
  /** 代號，在這一包裡不能重複。 */
  id: slug,
  /** 放在哪一個庫。 */
  shelf: z.enum(SHELVES),
  name: nameSchema,
  summary: text.optional(),
  /** 這筆素材是目錄裡的哪幾種零件；說不上來就留空。 */
  types: z.array(componentCode),
  /** 在鞋子的哪一段。 */
  zone: z.enum(ZONES),
  /** 適合哪些鞋款；空的表示不限。 */
  categories: z.array(slug),
  style: z.strictObject({ tier: z.enum(STYLE_TIERS), years: z.array(year) }).optional(),
  size: z
    .strictObject({
      system: z.enum(SIZE_SYSTEMS),
      value: z.number().positive(),
      width: text.optional(),
      side: z.enum(SIDES).optional(),
    })
    .optional(),
  /** 材料類別；沒有就留空。 */
  materials: z.array(slug),
  process: text.optional(),
  measured: measuredSchema.optional(),
  /** 這筆素材自己的版本，從 1 開始；內容改了就加一。 */
  version: z.int().min(1),
  status: z.enum(ITEM_STATUSES),
  /** 內容放在哪裡、是什麼格式、內容指紋是多少。只有文字、還沒有內容的寫 null。 */
  payload: z.strictObject({ format: text, path: relativePath, hash: fileHash }).nullable(),
  origin: z.enum(ORIGINS),
  /** 從舊版搬過來的素材：舊版的代號。 */
  legacy: z.strictObject({ ids: z.array(text).min(1) }).optional(),
  /** 不公開的欄位，只有私有的包可以寫；公開匯出時整塊拿掉。 */
  private: z
    .strictObject({
      source: text.optional(),
      vendor: text.optional(),
      code: text.optional(),
      note: text.optional(),
    })
    .optional(),
  tags: z.array(text),
});

export const libraryPackSchema = z.strictObject({
  format: z.literal(LIBRARY_FORMAT),
  version: z.literal(LIBRARY_VERSION),
  id: slug,
  name: nameSchema,
  visibility: z.enum(PACK_VISIBILITIES),
  /** 寫這一包時用的目錄版本：庫別、部位、零件編號、鞋款與材料類別都是照那一版寫的。 */
  catalog: catalogVersion,
  items: z.array(libraryItemSchema),
  /** 從舊版搬資料時刻意不收的條目，以及原因。留在包裡，才看得到、也會被檢查。 */
  excluded: z.array(z.strictObject({ legacy: text, name: text, reason: text })).optional(),
});

export type PackVisibility = (typeof PACK_VISIBILITIES)[number];
export type StyleTier = (typeof STYLE_TIERS)[number];
export type SizeSystem = (typeof SIZE_SYSTEMS)[number];
export type Measure = (typeof MEASURES)[number];
export type ItemStatus = (typeof ITEM_STATUSES)[number];
export type Origin = (typeof ORIGINS)[number];
