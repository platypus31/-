/**
 * 讀素材包、依條件找素材、做出公開的複本。
 *
 * 這裡都是純資料進、純資料出：不讀檔、不算內容指紋。規則的檢查（代號存不存在、
 * 指紋對不對）在 Python 端，見 `docs/spec/library.md`。
 */
import type { Shelf, Zone } from '@shoemaker/catalog';
import { FormatError, rejectReservedKeys, type DeepReadonly } from '@shoemaker/model';
import type { z } from 'zod';
import { zhTW } from 'zod/locales';
import {
  LIBRARY_FORMAT,
  LIBRARY_VERSION,
  libraryPackSchema,
  type libraryItemSchema,
  type StyleTier,
} from './schema';

export type LibraryPack = DeepReadonly<z.output<typeof libraryPackSchema>>;
export type LibraryItem = DeepReadonly<z.output<typeof libraryItemSchema>>;

const WHAT = '素材包';
/** 沒有自訂說明的問題（缺欄位、多了欄位、值不在清單裡）用繁體中文的預設訊息。 */
const messages = zhTW().localeError;

function deepFreeze<T>(value: T): T {
  if (typeof value === 'object' && value !== null && !Object.isFrozen(value)) {
    Object.freeze(value);
    for (const child of Object.values(value)) deepFreeze(child);
  }
  return value;
}

/**
 * 把讀進來的 JSON 變成素材包；形狀不對時丟出 `FormatError`，每個問題寫成「位置：說明」。
 * 版本比這個程式認得的新時直接說明，不讓它變成一堆「不認得的欄位」。
 */
export function parseLibraryPack(input: unknown): LibraryPack {
  if (typeof input === 'object' && input !== null) {
    const { format, version } = input as { format?: unknown; version?: unknown };
    if (format === LIBRARY_FORMAT && typeof version === 'number' && version > LIBRARY_VERSION) {
      throw new FormatError(WHAT, [
        `version：這個檔案是第 ${String(version)} 版的格式，這個程式只讀得懂到第 ${String(LIBRARY_VERSION)} 版。請更新程式。`,
      ]);
    }
  }
  rejectReservedKeys(WHAT, input);
  const result = libraryPackSchema.safeParse(input, { error: messages });
  if (result.success) return deepFreeze(result.data);
  throw new FormatError(
    WHAT,
    result.error.issues.map((issue) => {
      const where = issue.path.length > 0 ? issue.path.join('.') : '（檔案開頭）';
      return `${where}：${issue.message}`;
    }),
  );
}

/** 找素材的條件。沒寫的條件不篩；寫了好幾個就要全部符合。 */
export interface ItemFilter {
  readonly shelf?: Shelf;
  /** 部位要完全相同：找「鞋頭」不會找到部位是「不限」或「整隻」的素材。 */
  readonly zone?: Zone;
  /** 鞋款的代號。沒有寫適合哪些鞋款的素材（`categories` 是空的）不限鞋款，所以也算符合。 */
  readonly category?: string;
  readonly tier?: StyleTier;
  /** 四位數的年份，例如 `'2026'`。 */
  readonly year?: string;
}

function matches(item: LibraryItem, filter: ItemFilter): boolean {
  if (filter.shelf !== undefined && item.shelf !== filter.shelf) return false;
  if (filter.zone !== undefined && item.zone !== filter.zone) return false;
  if (
    filter.category !== undefined &&
    item.categories.length > 0 &&
    !item.categories.includes(filter.category)
  ) {
    return false;
  }
  if (filter.tier !== undefined && item.style?.tier !== filter.tier) return false;
  if (filter.year !== undefined && !(item.style?.years.includes(filter.year) ?? false)) return false;
  return true;
}

/** 符合條件的素材，照包裡的順序。 */
export function selectItems(pack: LibraryPack, filter: ItemFilter): readonly LibraryItem[] {
  return pack.items.filter((item) => matches(item, filter));
}

/** 某一個庫的素材。 */
export function itemsOn(pack: LibraryPack, shelf: Shelf): readonly LibraryItem[] {
  return selectItems(pack, { shelf });
}

/** 某一個部位的素材（部位完全相同的）。 */
export function itemsAt(pack: LibraryPack, zone: Zone): readonly LibraryItem[] {
  return selectItems(pack, { zone });
}

/** 適合某種鞋款的素材；不限鞋款的也算。 */
export function itemsFor(pack: LibraryPack, category: string): readonly LibraryItem[] {
  return selectItems(pack, { category });
}

/** 某個風格層級的素材。沒有寫風格的不算。 */
export function itemsOfTier(pack: LibraryPack, tier: StyleTier): readonly LibraryItem[] {
  return selectItems(pack, { tier });
}

/** 標了某一年的素材。 */
export function itemsOfYear(pack: LibraryPack, year: string): readonly LibraryItem[] {
  return selectItems(pack, { year });
}

/**
 * 公開的複本：每一筆的 `private` 區塊整塊拿掉，整包標成公開。原本的包不會被改到。
 *
 * 只處理表頭。`payload` 指到的內容能不能公開，要由匯出的人自己確認。
 */
export function toPublic(pack: LibraryPack): LibraryPack {
  return deepFreeze({
    ...pack,
    visibility: 'public' as const,
    items: pack.items.map(
      (item) => Object.fromEntries(Object.entries(item).filter(([key]) => key !== 'private')) as LibraryItem,
    ),
  });
}
