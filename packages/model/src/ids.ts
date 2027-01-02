/**
 * 內部代號。
 *
 * 每個點、每段線、每個零件有一個代號，隨機產生，不重用。代號只用來在檔案裡互相引用；
 * 「這是哪一種零件」是目錄編號（`UP-005`），圖面上給人看的標號是零件的 `label`。
 * 前綴說明它是什麼，引用寫錯種類時形狀檢查就擋得下來。
 */
import { pattern } from '@shoemaker/catalog';

export const ID_PREFIXES = {
  shoe: 'shoe',
  last: 'last',
  sole: 'sole',
  point: 'p',
  edge: 'e',
  part: 'part',
  detail: 'd',
  group: 'g',
  colorway: 'cw',
  material: 'm',
} as const;
export type IdKind = keyof typeof ID_PREFIXES;

const KIND_NAMES: Readonly<Record<IdKind, string>> = {
  shoe: '設計檔',
  last: '鞋楦',
  sole: '鞋底',
  point: '點',
  edge: '線',
  part: '零件',
  detail: '細節',
  group: '群組',
  colorway: '配色方案',
  material: '材料',
};

function idShape(kind: IdKind) {
  const prefix = ID_PREFIXES[kind];
  return pattern(
    new RegExp(`^${prefix}_[0-9a-z]{1,16}$`),
    `${KIND_NAMES[kind]}的代號要寫成 ${prefix}_ 加上小寫英數，最多 16 個字`,
  );
}

export const shoeId = idShape('shoe');
export const lastId = idShape('last');
export const soleId = idShape('sole');
export const pointId = idShape('point');
export const edgeId = idShape('edge');
export const partId = idShape('part');
export const detailId = idShape('detail');
export const groupId = idShape('group');
export const colorwayId = idShape('colorway');
export const materialId = idShape('material');

/** 產生代號用的字元：小寫英數，去掉容易看錯的 i、l、o、u。 */
const ALPHABET = '0123456789abcdefghjkmnpqrstvwxyz';
const RANDOM_LENGTH = 8;
const ATTEMPTS = 100;

/**
 * 產生一個沒用過的代號。
 *
 * 亂數由呼叫端提供（核心套件不自己取亂數）：網頁給真正的亂數，測試與自動產生的組合
 * 給由種子產生的亂數，結果才能重現。`taken` 回答某個代號是不是已經有人用了。
 */
export function newId(kind: IdKind, random: () => number, taken: (id: string) => boolean): string {
  for (let attempt = 0; attempt < ATTEMPTS; attempt += 1) {
    let tail = '';
    for (let index = 0; index < RANDOM_LENGTH; index += 1) {
      tail += ALPHABET.charAt(Math.min(ALPHABET.length - 1, Math.floor(random() * ALPHABET.length)));
    }
    const id = `${ID_PREFIXES[kind]}_${tail}`;
    if (!taken(id)) return id;
  }
  throw new Error(`試了 ${String(ATTEMPTS)} 次都產生不出沒用過的代號，亂數的來源可能有問題`);
}
