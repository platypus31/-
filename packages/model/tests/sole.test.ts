/**
 * 鞋底套件的形狀。形狀不合格的案例是兩種語言共用的（`fixtures/soles/cases/shape.json`，
 * Python 端在 `python/tests/test_sole.py`）。
 */
import { createHash } from 'node:crypto';
import { describe, expect, test } from 'vitest';
import shapeCases from '../../../fixtures/soles/cases/shape.json';
import { FormatError, parseSole, parseSoleMesh } from '../src/index';
import { applyEdits, fixtureBytes, fixtureJson } from './fixtures';

const BOX = 'soles/box';

describe('鞋底套件', () => {
  test('測試用鞋底讀得進來，每個檔的指紋都對', () => {
    const sole = parseSole(fixtureJson(`${BOX}/sole.json`));
    expect(sole).toMatchObject({ id: 'sole_box', layers: { midsole: { code: 'MD-001' } } });
    expect(Object.isFrozen(sole.layers)).toBe(true);
    for (const { path, hash } of sole.files) {
      const digest = createHash('sha256')
        .update(fixtureBytes(`${BOX}/${path}`))
        .digest('hex');
      expect(hash).toBe(`sha256:${digest}`);
      expect(parseSoleMesh(fixtureJson(`${BOX}/${path}`)).triangles).toHaveLength(12);
    }
  });

  test.each(shapeCases.cases)('$name', ({ base, edit, at }) => {
    const parse = base === 'sole.json' ? parseSole : parseSoleMesh;
    let issues: readonly string[] = [];
    try {
      parse(applyEdits(fixtureJson(`${BOX}/${base}`), edit));
    } catch (error) {
      if (!(error instanceof FormatError)) throw error;
      issues = error.issues;
    }
    expect(issues.length).toBeGreaterThan(0);
    for (const issue of issues) {
      const where = issue.slice(0, issue.indexOf('：'));
      expect(at === '' || where === at || where.startsWith(`${at}.`), issue).toBe(true);
    }
  });
});
