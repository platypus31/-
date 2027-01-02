/**
 * 差異：一次修改動到哪些對象，改之前與改之後各是什麼。
 *
 * 操作（`operations.ts`）算出差異，這裡套用它。差異記錄的是整個對象（一個點、一條線、
 * 一個零件）的前後內容，所以反過來就是復原，不用替每個操作另外寫一份反向的程式。
 */
import type { Detail } from './details';
import type { Edge, Group, Part, Point } from './network';
import type { Colorway, Material, Shoe } from './shoe';
import { deepFreeze, sameValue } from './types';

/** 設計檔裡以代號為鍵的區塊，以及各自放的東西。 */
export interface Collections {
  points: Point;
  edges: Edge;
  parts: Part;
  details: Detail;
  groups: Group;
  colorways: Colorway;
  materials: Material;
}
export type CollectionName = keyof Collections;
export const COLLECTIONS = [
  'points',
  'edges',
  'parts',
  'details',
  'groups',
  'colorways',
  'materials',
] as const satisfies readonly CollectionName[];

/** 一個對象的變化。`before` 是 `null` 代表新增，`after` 是 `null` 代表刪除。 */
export type Change = {
  [K in CollectionName]: {
    readonly in: K;
    readonly id: string;
    readonly before: Collections[K] | null;
    readonly after: Collections[K] | null;
  };
}[CollectionName];

export type Patch = readonly Change[];

/** 反過來的差異：套用它就回到修改之前。 */
export function invertPatch(patch: Patch): Patch {
  return patch
    .toReversed()
    .map((change) => ({ ...change, before: change.after, after: change.before }) as Change);
}

/**
 * 套用差異，得到新的文件；原來的文件不變。修訂序號加一。
 *
 * 差異只能套在它算出來的那份文件上：某個對象現在的內容和 `before` 不一樣時丟出錯誤，
 * 因為那代表程式把差異用錯了地方，硬套下去會默默弄壞設計。
 *
 * 變化照順序一個一個套：同一個對象可以在一份差異裡出現好幾次（`batch` 把好幾步接成一份差異），
 * 每一次的 `before` 對的是前面幾次套完之後的內容。反過來的差異順序也反過來，所以同樣套得回去。
 */
export function applyPatch(shoe: Shoe, patch: Patch): Shoe {
  const copies = new Map<CollectionName, Record<string, unknown>>();
  for (const change of patch) {
    let entries = copies.get(change.in);
    if (!entries) {
      entries = { ...shoe[change.in] };
      copies.set(change.in, entries);
    }
    const current = Object.hasOwn(entries, change.id) ? entries[change.id] : null;
    if (!sameValue(current, change.before)) {
      throw new Error(`差異套不上去：${change.in}.${change.id} 現在的內容和差異記錄的不一樣`);
    }
    if (change.after === null) {
      // 這是剛複製出來、還沒凍結的物件，不是原來的文件
      // eslint-disable-next-line @typescript-eslint/no-dynamic-delete
      delete entries[change.id];
    } else {
      entries[change.id] = change.after;
    }
  }
  return deepFreeze({ ...shoe, ...Object.fromEntries(copies), revision: shoe.revision + 1 });
}
