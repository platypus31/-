import { createHash } from 'node:crypto';
import { describe, expect, test } from 'vitest';
import { FormatError, canonicalShoe, parseLast, parseShoe, parseShoeText, serializeShoe } from '../src/index';
import {
  SHAPE_CASES,
  VALID,
  applyEdits,
  example,
  fixtureBytes,
  fixtureJson,
  fixtureText,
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
    expect(Object.keys(shoe.groups)).toHaveLength(1);
    expect(Object.keys(shoe.materials)).toHaveLength(3);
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
      { set: '/sole', value: {} },
    ]);
    expect(issuesOf(() => parseShoe(newer))).toEqual([
      'version：這個檔案是第 3 版的格式，這個程式只讀得懂到第 0 版。請更新程式。',
    ]);
  });

  test('問題寫成「位置：說明」，說明是中文', () => {
    const broken = applyEdits(fixtureJson(validPath('toe-cap')), [
      { set: '/parts/part_toecap/code', value: 'UP-5' },
      { set: '/sole', value: {} },
    ]);
    expect(issuesOf(() => parseShoe(broken))).toEqual([
      'parts.part_toecap.code：編號要寫成 UP-001 的形式',
      '（檔案開頭）：無法識別的鍵值："sole"',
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
