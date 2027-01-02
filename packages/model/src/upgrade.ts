/**
 * 升級：把舊版本的設計檔變成現在的版本。
 *
 * 格式凍結之後（第 1 版起），每次變更都在這裡加一個函式，把上一版的檔案變成這一版，
 * 並在 `fixtures/shoe/upgrade/` 放升級前後的案例，兩種語言都要過
 * （Python 端是 `python/shoemaker/shoe/upgrade.py`，兩邊是同一套步驟）。
 * 讀檔時自動升級；寫檔只寫現在的版本。
 *
 * 升級函式收到的是還沒檢查過形狀的 JSON，所以只動它認得的地方，其餘原樣留著，
 * 形狀對不對交給後面的檢查。
 */
import { SHOE_FORMAT, SHOE_VERSION } from './constants';

type Json = Record<string, unknown>;

function isObject(value: unknown): value is Json {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

/**
 * 第 0 版（凍結之前的草稿）到第 1 版：多了細節、夾層的硬件，配色方案多了細節與鞋底的顏色。
 * 舊檔沒有這些內容，所以補上空的區塊；原來的欄位都不變。
 */
function fromDraft(file: Json): Json {
  const colorways = isObject(file.colorways)
    ? Object.fromEntries(
        Object.entries(file.colorways).map(([id, colorway]) => [
          id,
          isObject(colorway) ? { details: {}, sole: {}, ...colorway } : colorway,
        ]),
      )
    : file.colorways;
  return { details: {}, inner: {}, ...file, colorways, version: 1 };
}

/** 每個舊版本怎麼升到下一版。鍵是升級前的版本。 */
export const SHOE_UPGRADES: Readonly<Record<number, (file: Json) => Json>> = {
  0: fromDraft,
};

/**
 * 把讀進來的 JSON 升級到現在的版本。不是設計檔、版本看不出來或已經是現在的版本時原樣回傳
 * （讓形狀檢查去說哪裡不對）。
 */
export function upgradeShoe(input: unknown): unknown {
  if (!isObject(input) || input.format !== SHOE_FORMAT) return input;
  let file = input;
  for (;;) {
    const { version } = file;
    if (typeof version !== 'number' || !Number.isInteger(version) || version >= SHOE_VERSION) return file;
    const step = SHOE_UPGRADES[version];
    if (!step) return file;
    file = step(file);
  }
}
