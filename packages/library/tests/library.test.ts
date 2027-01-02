// 素材包的形狀、篩選與公開的複本。規則（代號存不存在、內容指紋對不對）的測試在 Python 端。
import { SHELVES, ZONES } from '@shoemaker/catalog';
import { FormatError } from '@shoemaker/model';
import { describe, expect, test } from 'vitest';
import {
  LIBRARY_FORMAT,
  MEASURES,
  SIGNED_MEASURES,
  itemsAt,
  itemsFor,
  itemsOfTier,
  itemsOfYear,
  itemsOn,
  parseLibraryPack,
  selectItems,
  toPublic,
  type LibraryItem,
} from '../src/index';
import { libraryJsonSchemas } from '../src/json-schema';
import { SHAPE_CASES, VALID, applyEdits, repoJson, validJson } from './fixtures';

function issuesOf(run: () => unknown): readonly string[] {
  try {
    run();
  } catch (error) {
    if (error instanceof FormatError) return error.issues;
    throw error;
  }
  return [];
}

interface MeasuredSchema {
  readonly properties: Readonly<Record<string, { readonly properties: { readonly value: unknown } }>>;
  readonly additionalProperties: unknown;
}

/** 產生出來的 JSON Schema 裡，素材的 `measured` 那一段。 */
function measuredSchema(schema: unknown): MeasuredSchema {
  const root = schema as { properties: { items: { items: { properties: { measured: MeasuredSchema } } } } };
  return root.properties.items.items.properties.measured;
}

function ids(items: readonly LibraryItem[]): readonly string[] {
  return items.map((item) => item.id);
}

const full = parseLibraryPack(validJson('full'));

describe('合格的素材包', () => {
  test.each(VALID)('範例 %s 讀得進來，讀出來的內容和檔案一樣', (name) => {
    const source = validJson(name);
    const pack = parseLibraryPack(source);
    expect(pack).toEqual(source);
    expect(pack.format).toBe(LIBRARY_FORMAT);
  });

  test('讀進來的素材包不能改', () => {
    expect(Object.isFrozen(full)).toBe(true);
    expect(Object.isFrozen(full.items)).toBe(true);
    expect(Object.isFrozen(full.items[0]?.payload)).toBe(true);
    expect(Object.isFrozen(full.items[0]?.measured?.length)).toBe(true);
  });

  test('起始素材包符合格式', () => {
    const pack = parseLibraryPack(repoJson('data/library/starter/library.json'));
    expect(pack.id).toBe('starter');
    expect(pack.visibility).toBe('public');
    expect(pack.items.length).toBeGreaterThan(0);
    // 公開的包不帶私有區塊；這條規則的檢查在 Python，這裡只確認專案自己的資料
    expect(pack.items.filter((item) => item.private !== undefined)).toEqual([]);
  });

  test('範例用到了每一個選填的欄位', () => {
    const used = new Set(full.items.flatMap((item) => Object.keys(item)));
    for (const field of ['summary', 'style', 'size', 'process', 'measured', 'legacy', 'private']) {
      expect(used.has(field), field).toBe(true);
    }
    expect(full.excluded).toHaveLength(1);
  });
});

describe('形狀不合格的素材包（兩種語言共用的案例）', () => {
  test('案例的名稱不重複', () => {
    expect(new Set(SHAPE_CASES.map((entry) => entry.name)).size).toBe(SHAPE_CASES.length);
    expect(SHAPE_CASES.length).toBeGreaterThan(60);
  });

  test.each(SHAPE_CASES)('$name', ({ base, edit, at }) => {
    const issues = issuesOf(() => parseLibraryPack(applyEdits(validJson(base), edit)));
    expect(issues.length).toBeGreaterThan(0);
    for (const issue of issues) {
      const where = issue.slice(0, issue.indexOf('：'));
      expect(at === '' || where === at || where.startsWith(`${at}.`), issue).toBe(true);
    }
  });

  test('版本比程式認得的新時，直接說要更新程式', () => {
    const issues = issuesOf(() =>
      parseLibraryPack(applyEdits(validJson('minimal'), [{ set: '/version', value: 3 }])),
    );
    expect(issues).toEqual(['version：這個檔案是第 3 版的格式，這個程式只讀得懂到第 0 版。請更新程式。']);
  });

  test('用 __proto__ 當鍵的量測值不會被默默丟掉', () => {
    // 形狀檢查遇到這個鍵會直接跳過；沒有先擋下來的話，這個包讀得進來，只是少了一筆量測值
    const text = JSON.stringify(validJson('full')).replace(
      '"measured":{',
      '"measured":{"__proto__":{"value":1,"unit":"mm","basis":"measured"},',
    );
    expect(text).toContain('__proto__');
    const issues = issuesOf(() => parseLibraryPack(JSON.parse(text)));
    expect(issues).toHaveLength(1);
    expect(issues[0]).toMatch(/^items\.\d+\.measured：不能用 "__proto__" 當鍵/);
  });

  test('問題寫成「位置：說明」，說明是中文', () => {
    const issues = issuesOf(() =>
      parseLibraryPack(applyEdits(validJson('full'), [{ set: '/items/2/style/years/0', value: '26' }])),
    );
    expect(issues).toEqual(['items.2.style.years.0：年份要寫成四位數字，例如 2026']);
  });
});

describe('量到的數字', () => {
  const measuredAs = (measure: string, value: number): unknown =>
    applyEdits(validJson('full'), [
      { set: `/items/1/measured/${measure}`, value: { value, unit: '單位', basis: 'measured' } },
    ]);

  test('清單裡每一項都有規則：大小要大於零，只有前後落差可以是零或負的', () => {
    expect([...SIGNED_MEASURES]).toEqual(['drop']);
    for (const measure of MEASURES) {
      const signed = (SIGNED_MEASURES as readonly string[]).includes(measure);
      for (const value of [0, -0.5]) {
        const issues = issuesOf(() => parseLibraryPack(measuredAs(measure, value)));
        const what = `${measure} 是 ${String(value)}`;
        if (signed) expect(issues, what).toEqual([]);
        else {
          expect(issues.length, what).toBe(1);
          expect(issues[0]?.startsWith(`items.1.measured.${measure}.value：`), what).toBe(true);
        }
      }
      expect(
        issuesOf(() => parseLibraryPack(measuredAs(measure, 0.001))),
        measure,
      ).toEqual([]);
    }
  });
});

describe('找素材', () => {
  // 範例裡的四筆：鞋楦（整隻、路跑）、鞋頭片（鞋頭、經典、牛津與休閒）、
  // 中底（整隻、流行 2026 與 2027、不限鞋款）、概念鞋型（整隻、前衛 2027、不限鞋款）
  const all = ['last-fixture', 'wing-toe-cap', 'rocker-midsole', 'split-sole-concept'];

  test('依庫別', () => {
    expect(ids(itemsOn(full, 'upper'))).toEqual(['wing-toe-cap']);
    expect(ids(itemsOn(full, 'last'))).toEqual(['last-fixture']);
    expect(itemsOn(full, 'outsole')).toEqual([]);
  });

  test('依部位：要完全相同，「整隻」不算在「鞋頭」裡', () => {
    expect(ids(itemsAt(full, 'toe'))).toEqual(['wing-toe-cap']);
    expect(ids(itemsAt(full, 'whole'))).toEqual(['last-fixture', 'rocker-midsole', 'split-sole-concept']);
    expect(itemsAt(full, 'any')).toEqual([]);
  });

  test('依鞋款：沒寫適合哪些鞋款的素材不限鞋款，也算符合', () => {
    expect(ids(itemsFor(full, 'casual'))).toEqual(['wing-toe-cap', 'rocker-midsole', 'split-sole-concept']);
    expect(ids(itemsFor(full, 'road-running'))).toEqual([
      'last-fixture',
      'rocker-midsole',
      'split-sole-concept',
    ]);
    expect(ids(itemsFor(full, 'hiking'))).toEqual(['rocker-midsole', 'split-sole-concept']);
  });

  test('依風格的層級：沒有寫風格的不算', () => {
    expect(ids(itemsOfTier(full, 'classic'))).toEqual(['wing-toe-cap']);
    expect(ids(itemsOfTier(full, 'trend'))).toEqual(['rocker-midsole']);
    expect(ids(itemsOfTier(full, 'avant'))).toEqual(['split-sole-concept']);
  });

  test('依年份', () => {
    expect(ids(itemsOfYear(full, '2026'))).toEqual(['rocker-midsole']);
    expect(ids(itemsOfYear(full, '2027'))).toEqual(['rocker-midsole', 'split-sole-concept']);
    expect(itemsOfYear(full, '2025')).toEqual([]);
  });

  test('好幾個條件要全部符合；沒有條件就是全部', () => {
    expect(ids(selectItems(full, {}))).toEqual(all);
    expect(ids(selectItems(full, { zone: 'whole', year: '2027' }))).toEqual([
      'rocker-midsole',
      'split-sole-concept',
    ]);
    expect(ids(selectItems(full, { zone: 'whole', year: '2027', shelf: 'template' }))).toEqual([
      'split-sole-concept',
    ]);
    expect(selectItems(full, { shelf: 'upper', tier: 'trend' })).toEqual([]);
    expect(ids(selectItems(full, { category: 'oxford-derby', tier: 'classic' }))).toEqual(['wing-toe-cap']);
  });

  test('每一個庫別與部位都可以拿來找', () => {
    const found = SHELVES.flatMap((shelf) => ids(itemsOn(full, shelf)));
    expect(found.toSorted()).toEqual(all.toSorted());
    expect(ZONES.flatMap((zone) => ids(itemsAt(full, zone))).toSorted()).toEqual(all.toSorted());
  });
});

describe('公開的複本', () => {
  test('拿掉每一筆的 private 區塊，整包標成公開（和 Python 端共用同一份答案）', () => {
    expect(full.visibility).toBe('private');
    expect(toPublic(full)).toEqual(validJson('full-public'));
  });

  test('原本的包不會被改到', () => {
    toPublic(full);
    expect(full.visibility).toBe('private');
    expect(full.items[0]?.private?.code).toBe('TEST-0001');
    expect(full).toEqual(validJson('full'));
  });

  test('做出來的複本也不能改，而且再做一次結果一樣', () => {
    const once = toPublic(full);
    expect(Object.isFrozen(once)).toBe(true);
    expect(Object.isFrozen(once.items[0])).toBe(true);
    expect(toPublic(once)).toEqual(once);
  });

  test('其他欄位一個都不少：內容、量測、舊版代號都留著', () => {
    const copy = toPublic(full);
    expect(copy.items.map((item) => Object.keys(item).filter((key) => key !== 'private'))).toEqual(
      full.items.map((item) => Object.keys(item).filter((key) => key !== 'private')),
    );
    expect(copy.excluded).toEqual(full.excluded);
  });
});

describe('給 Python 端用的 JSON Schema', () => {
  test('以格式名稱為鍵，量測項目只收清單裡的', () => {
    const schemas = libraryJsonSchemas();
    expect(Object.keys(schemas)).toEqual([LIBRARY_FORMAT]);
    const measured = measuredSchema(schemas[LIBRARY_FORMAT]);
    expect(Object.keys(measured.properties)).toEqual([...MEASURES]);
    expect(measured.additionalProperties).toBe(false);
  });

  test('量出來的大小在 Schema 裡也要大於零，只有前後落差不限', () => {
    const { properties } = measuredSchema(libraryJsonSchemas()[LIBRARY_FORMAT]);
    for (const measure of MEASURES) {
      const value = properties[measure]?.properties.value;
      const signed = (SIGNED_MEASURES as readonly string[]).includes(measure);
      expect(value, measure).toEqual(signed ? { type: 'number' } : { type: 'number', exclusiveMinimum: 0 });
    }
  });
});
