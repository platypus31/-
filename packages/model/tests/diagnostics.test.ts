import { describe, expect, test } from 'vitest';
import {
  DIAGNOSTICS,
  describeDiagnostic,
  diagnose,
  hasErrors,
  parseShoe,
  type DiagnosticCode,
} from '../src/index';
import {
  CASE_CATALOG_VERSION,
  DIAGNOSTIC_CASES,
  VALID,
  applyEdits,
  catalog,
  catalogFor,
  example,
  fixtureJson,
  validPath,
} from './fixtures';

describe('診斷（兩種語言共用的案例）', () => {
  test('案例的名稱不重複', () => {
    expect(new Set(DIAGNOSTIC_CASES.map((entry) => entry.name)).size).toBe(DIAGNOSTIC_CASES.length);
  });

  test.each(DIAGNOSTIC_CASES)('$name', ({ base, edit, deprecated, expect: expected }) => {
    const shoe = parseShoe(applyEdits(fixtureJson(validPath(base)), edit));
    expect(diagnose(shoe, { catalog: catalogFor(deprecated) })).toEqual(expected);
  });

  test('每一個診斷代號都有案例', () => {
    const covered = new Set(DIAGNOSTIC_CASES.flatMap((entry) => entry.expect.map((found) => found.code)));
    const missing = Object.keys(DIAGNOSTICS).filter((code) => !covered.has(code as DiagnosticCode));
    expect(missing).toEqual([]);
  });

  test('案例裡的代號都在清單裡', () => {
    const codes = DIAGNOSTIC_CASES.flatMap((entry) => entry.expect.map((found) => found.code));
    expect(codes.filter((code) => !Object.hasOwn(DIAGNOSTICS, code))).toEqual([]);
  });
});

describe('範例檔與專案現在的目錄', () => {
  test.each(VALID)('%s 存檔時的目錄版本就是案例假設的那一版', (name) => {
    expect(example(name).catalog.version).toBe(CASE_CATALOG_VERSION);
  });
});

describe('診斷的嚴重程度與說明', () => {
  test('只有警告時不算有錯', () => {
    const shoe = parseShoe(
      applyEdits(fixtureJson(validPath('toe-cap')), [{ set: '/groups/g_x', value: { name: '空的' } }]),
    );
    const found = diagnose(shoe, { catalog });
    expect(found).toEqual([{ code: 'group-empty', at: 'groups.g_x' }]);
    expect(hasErrors(found)).toBe(false);
  });

  test('有一個錯誤就算有錯', () => {
    expect(
      hasErrors([
        { code: 'group-empty', at: 'groups.g_x' },
        { code: 'edge-self-loop', at: 'edges.e_a' },
      ]),
    ).toBe(true);
    expect(hasErrors([])).toBe(false);
  });

  test('說成一句話', () => {
    expect(describeDiagnostic({ code: 'edge-endpoint-missing', at: 'edges.e_a9', about: 'p_zz' })).toBe(
      'edges.e_a9：線的端點不存在（p_zz）',
    );
    expect(describeDiagnostic({ code: 'edge-self-loop', at: 'edges.e_a9' })).toBe(
      'edges.e_a9：線的起點和終點是同一個點',
    );
  });

  test('每個診斷都有說明，嚴重程度是錯誤或警告', () => {
    for (const entry of Object.values(DIAGNOSTICS)) {
      expect(entry.zh.length).toBeGreaterThan(0);
      expect(['error', 'warning']).toContain(entry.severity);
    }
  });
});
