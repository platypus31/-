import { expect, test } from 'vitest';
import { headerRules } from '../serve-site.mjs';

test('回應標頭：符合的每一段都加，結尾的 * 代表後面都算', () => {
  const rules = headerRules('/a/*\n  X-One: 1\n  X-Url: a: b\n/a/b/*\n  X-Two: 2\n');
  expect(rules('/a/b/c.js')).toEqual({ 'X-One': '1', 'X-Url': 'a: b', 'X-Two': '2' });
  expect(rules('/a/c.js')).toEqual({ 'X-One': '1', 'X-Url': 'a: b' });
  expect(rules('/')).toEqual({});
});
