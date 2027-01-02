import { createHash } from 'node:crypto';
import { readdirSync } from 'node:fs';
import { describe, expect, test } from 'vitest';
import {
  DETAIL_KINDS,
  FormatError,
  SHOE_UPGRADES,
  SHOE_VERSION,
  canonicalShoe,
  parseLast,
  parseShoe,
  parseShoeText,
  roundAngle,
  serializeShoe,
  upgradeShoe,
} from '../src/index';
import { modelJsonSchemas } from '../src/json-schema';
import {
  READING_REJECTED,
  READING_SAME,
  SHAPE_CASES,
  VALID,
  applyEdits,
  example,
  fixtureBytes,
  fixtureJson,
  fixtureText,
  rewritten,
  validPath,
} from './fixtures';

/** 把每一層物件的欄位順序倒過來（清單的順序有意義，不動）。 */
function reverseKeys(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(reverseKeys);
  if (typeof value !== 'object' || value === null) return value;
  return Object.fromEntries(
    Object.entries(value)
      .toReversed()
      .map(([key, child]) => [key, reverseKeys(child)]),
  );
}

interface SchemaNode {
  readonly properties?: Readonly<Record<string, SchemaNode>>;
  readonly required?: readonly string[];
  readonly additionalProperties?: SchemaNode | boolean;
  readonly items?: SchemaNode;
  readonly prefixItems?: readonly SchemaNode[];
  readonly oneOf?: readonly SchemaNode[];
  readonly anyOf?: readonly SchemaNode[];
  readonly const?: unknown;
  readonly enum?: readonly unknown[];
  readonly type?: string;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

/** 多選一的某個選項靠哪些欄位的值認出來（`on`、`kind`），以及這個值是不是屬於它。 */
function belongsTo(option: SchemaNode, value: unknown): boolean {
  if (!isRecord(value)) return false;
  return Object.entries(option.properties ?? {}).every(([key, rule]) => {
    const allowed = rule.const !== undefined ? [rule.const] : rule.enum;
    return !allowed || !option.required?.includes(key) || allowed.includes(value[key]);
  });
}

function tagOf(option: SchemaNode): string {
  return Object.values(option.properties ?? {})
    .flatMap((rule) => (rule.const !== undefined ? [rule.const] : (rule.enum ?? [])))
    .join('|');
}

/** 形狀定義裡有、但這些值裡一次都沒出現過的欄位與選項。`values` 是文件裡落在這個位置的所有值。 */
function unusedFields(schema: SchemaNode, values: readonly unknown[], path: string): string[] {
  const options = schema.oneOf ?? schema.anyOf;
  if (options) {
    return options.flatMap((option) => {
      const matching = values.filter((value) => belongsTo(option, value));
      const where = `${path}<${tagOf(option)}>`;
      return matching.length === 0 ? [where] : unusedFields(option, matching, where);
    });
  }
  const missing: string[] = [];
  const records = values.filter(isRecord);
  for (const [key, child] of Object.entries(schema.properties ?? {})) {
    const present = records.filter((record) => Object.hasOwn(record, key)).map((record) => record[key]);
    if (present.length === 0) missing.push(`${path}.${key}`);
    else missing.push(...unusedFields(child, present, `${path}.${key}`));
  }
  if (typeof schema.additionalProperties === 'object') {
    const children = records.flatMap((record) => Object.values(record));
    if (children.length === 0) missing.push(`${path}.*`);
    else missing.push(...unusedFields(schema.additionalProperties, children, `${path}.*`));
  }
  const lists = values.filter((value): value is unknown[] => Array.isArray(value));
  if (schema.items) missing.push(...unusedFields(schema.items, lists.flat(), `${path}[]`));
  (schema.prefixItems ?? []).forEach((item, index) => {
    const members = lists.map((list) => list[index]);
    missing.push(...unusedFields(item, members, `${path}[${String(index)}]`));
  });
  return missing;
}

/** 形狀定義裡規定是整數的欄位（版本、修訂序號、疊合順序、方向、排數、年度）：它們沒有小數的精度可言。 */
function isIntegerAt(schema: SchemaNode, value: unknown): boolean {
  return schema.type === 'integer' || schema.const === value || (schema.enum?.includes(value) ?? false);
}

/**
 * 把文件裡每一個有小數精度的數字都加上一個比檔案精度還小的量；整數的欄位不動。
 * 照形狀定義一層一層走，所以格式加了新的數字欄位，這裡不用改就會涵蓋到。
 */
function nudge(schema: SchemaNode, value: unknown, count: { changed: number }): unknown {
  const options = schema.oneOf ?? schema.anyOf;
  if (options) {
    const option = options.find((candidate) => belongsTo(candidate, value));
    return option ? nudge(option, value, count) : value;
  }
  if (typeof value === 'number') {
    if (isIntegerAt(schema, value)) return value;
    count.changed += 1;
    // 比例最多到 1、角度最多到 180，往下調才不會超出範圍
    return value >= 1 ? value - 4e-8 : value + 4e-8;
  }
  if (Array.isArray(value)) {
    return value.map((child: unknown, index) => {
      const item = schema.prefixItems?.[index] ?? schema.items;
      return item ? nudge(item, child, count) : child;
    });
  }
  if (!isRecord(value)) return value;
  return Object.fromEntries(
    Object.entries(value).map(([key, child]) => {
      const rule =
        schema.properties?.[key] ??
        (typeof schema.additionalProperties === 'object' ? schema.additionalProperties : undefined);
      return [key, rule ? nudge(rule, child, count) : child];
    }),
  );
}

const SHOE_SCHEMA = modelJsonSchemas()['shoemaker.shoe'] as SchemaNode;

function issuesOf(run: () => unknown): readonly string[] {
  try {
    run();
  } catch (error) {
    if (error instanceof FormatError) return error.issues;
    throw error;
  }
  throw new Error('預期會被拒絕，但是讀進來了');
}

describe('範例設計檔', () => {
  test.each(VALID)('%s 讀得進來，寫回去一個字都不變', (name) => {
    const source = fixtureText(validPath(name));
    expect(serializeShoe(parseShoeText(source))).toBe(source);
  });

  test.each(VALID)('%s 綁定的鞋楦指紋就是測試用鞋楦那個檔的指紋', (name) => {
    const shoe = parseShoe(fixtureJson(validPath(name)));
    const last = parseLast(fixtureJson('lasts/fixture/last.json'));
    const digest = createHash('sha256').update(fixtureBytes('lasts/fixture/last.json')).digest('hex');
    expect(shoe.last).toEqual({ id: last.id, hash: `sha256:${digest}` });
  });

  test('範例用到每一種欄位', () => {
    // 標準寫法逐欄列出，漏了欄位的話，「寫回去一個字都不變」要靠這份範例才抓得到
    const shoe = example();
    const points = Object.values(shoe.points);
    const edges = Object.values(shoe.edges);
    const parts = Object.values(shoe.parts);
    expect(points.some((point) => 'at' in point)).toBe(true);
    expect(points.some((point) => 't' in point)).toBe(true);
    expect(edges.some((edge) => 'h1' in edge && edge.group !== undefined)).toBe(true);
    expect(edges.some((edge) => !('h1' in edge))).toBe(true);
    expect(edges.some((edge) => edge.role !== undefined)).toBe(true);
    expect(parts.some((part) => part.holes && part.name !== undefined && part.group !== undefined)).toBe(
      true,
    );
    expect(parts.every((part) => part.code !== undefined && part.label !== undefined)).toBe(true);
    expect(shoe.brief).toEqual({ category: 'road-running', season: { year: 2027, half: 'SS' } });
    const assignments = Object.values(shoe.colorways).flatMap((colorway) => Object.values(colorway.assign));
    expect(assignments.some((entry) => entry.material !== undefined && entry.color !== undefined)).toBe(true);
    expect(Object.keys(shoe.groups)).toHaveLength(2);
    expect(Object.keys(shoe.materials)).toHaveLength(7);
  });

  test('範例用到形狀定義裡的每一個欄位、每一種點、線與細節', () => {
    // 照產生出來的形狀定義逐欄對：格式加了欄位而範例沒有跟著用到，這裡就會列出是哪一欄
    expect(unusedFields(SHOE_SCHEMA, [fixtureJson(validPath('toe-cap'))], 'shoe')).toEqual([]);
    const kinds = new Set(Object.values(example().details).map((detail) => detail.kind));
    expect([...kinds].sort()).toEqual(Object.keys(DETAIL_KINDS).sort());
  });

  test('這個檢查抓得到沒用到的欄位：空白設計什麼都沒畫', () => {
    const unused = unusedFields(SHOE_SCHEMA, [fixtureJson(validPath('minimal'))], 'shoe');
    expect(unused).toContain('shoe.sole');
    expect(unused).toContain('shoe.points.*');
    expect(unused).toContain('shoe.brief.category');
  });
});

describe('讀設計檔', () => {
  test('讀進來的文件不能修改', () => {
    const shoe = example();
    expect(Object.isFrozen(shoe)).toBe(true);
    expect(Object.isFrozen(shoe.points)).toBe(true);
    expect(Object.isFrozen(shoe.parts.part_overlay?.holes?.[0]?.[0])).toBe(true);
    expect(() => {
      (shoe as { name: string }).name = '改掉';
    }).toThrow(TypeError);
  });

  test('數字整理成檔案的精度：座標到 0.001 公釐，比例到百萬分之一', () => {
    const shoe = parseShoe(
      applyEdits(fixtureJson(validPath('toe-cap')), [
        { set: '/points/p_q1/at', value: [120.00049, 22.4996] },
        { set: '/points/p_vamp/t', value: 0.32000049 },
        { set: '/edges/e_q1/h1', value: [-0.0004, 0.0005] },
      ]),
    );
    expect(shoe.points.p_q1).toEqual({ on: 'lateral', at: [120, 22.5] });
    expect(shoe.points.p_vamp).toEqual({ on: 'front-center', t: 0.32 });
    const handle = shoe.edges.e_q1;
    expect(handle && 'h1' in handle ? handle.h1 : null).toEqual([0, 0.001]);
    // -0.0004 四捨五入是 -0，檔案裡要寫成 0
    expect(serializeShoe(shoe)).toContain('"h1": [0, 0.001]');
  });

  test('每一個有小數的數字都整理成檔案的精度：多出來的零頭存檔後不見', () => {
    const source = fixtureText(validPath('toe-cap'));
    const count = { changed: 0 };
    const nudged = nudge(SHOE_SCHEMA, JSON.parse(source), count);
    // 範例裡每一種數字欄位都有，所以這裡改到的數字很多；整數的欄位（版本、疊合順序、方向、排數）沒有動
    expect(count.changed).toBeGreaterThan(120);
    expect(JSON.stringify(nudged)).not.toBe(JSON.stringify(JSON.parse(source)));
    expect(serializeShoe(parseShoe(nudged))).toBe(source);
  });

  test('新欄位的精度：尺寸與密度到小數第 3 位，比例到第 6 位', () => {
    const shoe = parseShoe(
      applyEdits(fixtureJson(validPath('toe-cap')), [
        { set: '/points/p_s1/inset/by', value: 9.00049 },
        { set: '/parts/part_collar/padding', value: { thickness: 6.0005, reach: 7.9996, density: 0.04549 } },
        { set: '/details/d_eyes/at', value: [0.9000004, 0.1000006] },
        { set: '/details/d_perf/from', value: 0.0800004 },
        { set: '/details/d_punch/radii', value: [1.0004, 0.5, 0.4996] },
        {
          set: '/details/d_print/box',
          value: [
            [150.0004, 15],
            [215, 49.9996],
          ],
        },
        { set: '/materials/m_eva/density', value: 0.2204 },
        { set: '/inner/UR-003/height', value: 45.0004 },
        { set: '/lace/width', value: 5.9996 },
      ]),
    );
    expect(shoe.points.p_s1).toEqual({ on: 'front-center', t: 0.34, inset: { by: 9, toward: 'lateral' } });
    expect(shoe.parts.part_collar?.padding).toEqual({ thickness: 6.001, reach: 8, density: 0.045 });
    // 清單照原來的順序，不排序
    expect(shoe.details.d_eyes).toMatchObject({ at: [0.9, 0.100001] });
    expect(shoe.details.d_perf).toMatchObject({ from: 0.08 });
    expect(shoe.details.d_punch).toMatchObject({ radii: [1, 0.5, 0.5] });
    expect(shoe.details.d_print).toMatchObject({
      box: [
        [150, 15],
        [215, 50],
      ],
    });
    expect(shoe.materials.m_eva?.density).toBe(0.22);
    expect(shoe.inner['UR-003']?.height).toBe(45);
    expect(shoe.lace?.width).toBe(6);
  });

  test('角度四捨五入之後剛好是 -180 的寫成 180，存檔再讀才讀得進來', () => {
    expect(roundAngle(-179.9996)).toBe(180);
    expect(roundAngle(-179.9994)).toBe(-179.999);
    expect(roundAngle(179.9996)).toBe(180);
    expect(roundAngle(-0.0004)).toBe(0);
    const shoe = parseShoe(
      applyEdits(fixtureJson(validPath('toe-cap')), [{ set: '/details/d_grid/angle', value: -179.9996 }]),
    );
    expect(shoe.details.d_grid).toMatchObject({ angle: 180 });
    expect(serializeShoe(parseShoeText(serializeShoe(shoe)))).toBe(serializeShoe(shoe));
  });

  test('欄位與代號的順序不影響結果', () => {
    const reversed = reverseKeys(fixtureJson(validPath('toe-cap')));
    expect(serializeShoe(parseShoe(reversed))).toBe(fixtureText(validPath('toe-cap')));
  });

  test('標準寫法再整理一次還是一樣', () => {
    const shoe = example();
    expect(canonicalShoe(shoe)).toEqual(shoe);
    expect(serializeShoe(parseShoeText(serializeShoe(shoe)))).toBe(serializeShoe(shoe));
  });

  test('不是 JSON 的文字丟出語法錯誤', () => {
    expect(() => parseShoeText('{ "format": ')).toThrow(SyntaxError);
  });

  test('比較新的格式版本會直接說明，不列出一堆不認得的欄位', () => {
    const newer = applyEdits(fixtureJson(validPath('toe-cap')), [
      { set: '/version', value: 3 },
      { set: '/lining', value: {} },
    ]);
    expect(issuesOf(() => parseShoe(newer))).toEqual([
      'version：這個檔案是第 3 版的格式，這個程式只讀得懂到第 1 版。請更新程式。',
    ]);
  });

  test('問題寫成「位置：說明」，說明是中文', () => {
    const broken = applyEdits(fixtureJson(validPath('toe-cap')), [
      { set: '/parts/part_toecap/code', value: 'UP-5' },
      { set: '/lining', value: {} },
    ]);
    expect(issuesOf(() => parseShoe(broken))).toEqual([
      'parts.part_toecap.code：編號要寫成 UP-001 的形式',
      '（檔案開頭）：無法識別的鍵值："lining"',
    ]);
  });
});

describe('升級舊版本的設計檔（兩種語言共用的案例）', () => {
  // fixtures/shoe/upgrade/ 裡同一個名稱有好幾個版本的檔：舊版本讀進來再寫出去，要和現在這一版的檔一模一樣
  const files = readdirSync(new URL('../../../fixtures/shoe/upgrade/', import.meta.url)).sort();
  const pairs = files.flatMap((file) => {
    const match = /^(?<name>[a-z0-9-]+)\.v(?<version>[0-9]+)\.shoe\.json$/.exec(file);
    if (!match?.groups) throw new Error(`檔名要寫成「名稱.v版本.shoe.json」：${file}`);
    const { name = '', version = '' } = match.groups;
    return Number(version) === SHOE_VERSION ? [] : [{ name, from: Number(version), file }];
  });
  const current = (name: string) => `shoe/upgrade/${name}.v${String(SHOE_VERSION)}.shoe.json`;

  test('至少有兩組案例，而且每個舊版本都有案例', () => {
    expect(new Set(pairs.map((pair) => pair.name)).size).toBeGreaterThanOrEqual(2);
    const covered = new Set(pairs.map((pair) => pair.from));
    expect(Object.keys(SHOE_UPGRADES).filter((version) => !covered.has(Number(version)))).toEqual([]);
  });

  test('每一個舊版本都有升級的步驟，一路接到現在這一版', () => {
    expect(Object.keys(SHOE_UPGRADES).map(Number)).toEqual(
      Array.from({ length: SHOE_VERSION }, (_unused, index) => index),
    );
  });

  test.each(pairs)('$name：第 $from 版讀進來，寫出去和現在這一版的檔逐位元組相同', ({ name, file }) => {
    const upgraded = parseShoeText(fixtureText(`shoe/upgrade/${file}`));
    expect(upgraded.version).toBe(SHOE_VERSION);
    expect(serializeShoe(upgraded)).toBe(fixtureText(current(name)));
  });

  test.each([...new Set(pairs.map((pair) => pair.name))])('%s：現在這一版的檔再讀一次不變', (name) => {
    const source = fixtureText(current(name));
    expect(serializeShoe(parseShoeText(source))).toBe(source);
    expect(upgradeShoe(JSON.parse(source))).toEqual(JSON.parse(source));
  });

  test('升級前的檔案本身不會被改到', () => {
    const before = fixtureJson('shoe/upgrade/toe-cap.v0.shoe.json');
    const copy = structuredClone(before);
    upgradeShoe(before);
    expect(before).toEqual(copy);
  });

  test('第 0 版的檔補上空的細節、夾層，以及每個配色方案的細節與鞋底顏色', () => {
    const shoe = parseShoe(fixtureJson('shoe/upgrade/toe-cap.v0.shoe.json'));
    expect(shoe.details).toEqual({});
    expect(shoe.inner).toEqual({});
    expect(shoe.sole).toBeUndefined();
    expect(shoe.lace).toBeUndefined();
    for (const colorway of Object.values(shoe.colorways)) {
      expect(colorway).toMatchObject({ details: {}, sole: {} });
    }
  });

  test('不是設計檔、版本看不出來或找不到升級步驟的，原樣交給形狀檢查', () => {
    for (const input of [null, [], 'x', { format: 'shoemaker.last', version: 0 }]) {
      expect(upgradeShoe(input)).toBe(input);
    }
    const base = fixtureJson('shoe/upgrade/minimal.v0.shoe.json') as Record<string, unknown>;
    for (const version of [-1, 0.5, '0', null, SHOE_VERSION + 1]) {
      const file = { ...base, version };
      expect(upgradeShoe(file)).toBe(file);
    }
    expect(issuesOf(() => parseShoe({ ...base, version: -1 }))[0]).toMatch(/^version：/);
  });

  test('升級之後形狀還是不對的舊檔，照樣說明哪裡不對', () => {
    const broken = applyEdits(fixtureJson('shoe/upgrade/toe-cap.v0.shoe.json'), [
      { set: '/parts/part_toecap/layer', value: -1 },
    ]);
    expect(issuesOf(() => parseShoe(broken))).toEqual([
      'parts.part_toecap.layer：數值過小：預期 number 應為 >=0',
    ]);
  });
});

describe('形狀不合格的設計檔（兩種語言共用的案例）', () => {
  test('案例的名稱不重複', () => {
    expect(new Set(SHAPE_CASES.map((entry) => entry.name)).size).toBe(SHAPE_CASES.length);
  });

  test.each(SHAPE_CASES)('$name', ({ base, edit, at }) => {
    const issues = issuesOf(() => parseShoe(applyEdits(fixtureJson(validPath(base)), edit)));
    expect(issues.length).toBeGreaterThan(0);
    for (const issue of issues) {
      const where = issue.slice(0, issue.indexOf('：'));
      expect(at === '' || where === at || where.startsWith(`${at}.`), issue).toBe(true);
    }
  });
});

describe('換個寫法再讀（兩種語言共用的案例）', () => {
  test('案例的名稱不重複', () => {
    const names = [...READING_SAME, ...READING_REJECTED].map((entry) => entry.name);
    expect(new Set(names).size).toBe(names.length);
  });

  test.each(READING_SAME)('讀到的內容一樣：$name', (entry) => {
    const text = rewritten(entry);
    expect(text).not.toBe(fixtureText(validPath(entry.base)));
    expect(serializeShoe(parseShoeText(text))).toBe(fixtureText(validPath(entry.base)));
  });

  test.each(READING_REJECTED)('拒絕：$name', (entry) => {
    const issues = issuesOf(() => parseShoeText(rewritten(entry)));
    expect(issues.length).toBeGreaterThan(0);
    const at = entry.at ?? '';
    for (const issue of issues) {
      const where = issue.slice(0, issue.indexOf('：'));
      expect(at === '' || where === at || where.startsWith(`${at}.`), issue).toBe(true);
    }
    if (entry.says !== undefined) expect(issues.join('\n')).toContain(entry.says);
  });

  test('用 __proto__ 當鍵的那一筆不會被默默丟掉', () => {
    // 形狀檢查遇到這個鍵會直接跳過；沒有先擋下來的話，這個檔讀得進來，只是少了一個點
    const text = fixtureText(validPath('toe-cap')).replace(
      '  "points": {',
      '  "points": {\n    "__proto__": { "on": "lateral", "at": [1, 1] },',
    );
    expect(Object.hasOwn((JSON.parse(text) as { points: object }).points, '__proto__')).toBe(true);
    expect(issuesOf(() => parseShoeText(text))).toEqual([
      'points：不能用 "__proto__" 當鍵（這個名稱在程式裡有特殊意義）',
    ]);
  });
});

describe('鞋楦套件的中繼資料', () => {
  const source = () => fixtureJson('lasts/fixture/last.json');

  test('測試用鞋楦讀得進來', () => {
    const last = parseLast(source());
    expect(last).toMatchObject({ id: 'last_fixture', foot: 'right', files: [] });
    expect(last.origin.kind).toBe('demo');
    expect(Object.isFrozen(last.size)).toBe(true);
  });

  test.each([
    ['不認得的來源', [{ set: '/origin/kind', value: 'purchased' }], 'origin.kind'],
    ['不認得的腳別', [{ set: '/foot', value: 'both' }], 'foot'],
    ['不認得的尺碼系統', [{ set: '/size/system', value: 'CN' }], 'size.system'],
    ['代號用了設計檔的前綴', [{ set: '/id', value: 'shoe_x' }], 'id'],
    [
      '資料檔的路徑往上層走',
      [{ set: '/files', value: [{ path: '../x.obj', hash: `sha256:${'0'.repeat(64)}` }] }],
      'files.0.path',
    ],
    [
      '資料檔的路徑是絕對路徑',
      [{ set: '/files', value: [{ path: '/x.obj', hash: `sha256:${'0'.repeat(64)}` }] }],
      'files.0.path',
    ],
    [
      '資料檔的指紋格式不對',
      [{ set: '/files', value: [{ path: 'mesh.obj', hash: 'md5:0' }] }],
      'files.0.hash',
    ],
    ['多了不認得的欄位', [{ set: '/mesh', value: 'mesh.obj' }], '（檔案開頭）'],
  ] as const)('%s', (_name, edit, at) => {
    const issues = issuesOf(() => parseLast(applyEdits(source(), edit)));
    expect(issues.map((issue) => issue.slice(0, issue.indexOf('：')))).toEqual([at]);
  });

  test('資料檔的路徑可以有子資料夾', () => {
    const edited = applyEdits(source(), [
      { set: '/files', value: [{ path: 'maps/medial.v1.json', hash: `sha256:${'a'.repeat(64)}` }] },
    ]);
    expect(parseLast(edited).files).toHaveLength(1);
  });
});
