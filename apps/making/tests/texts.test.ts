import { describe, expect, test } from 'vitest';
import * as texts from '../src/texts.js';

const row: texts.Row = {
  kind: 'part',
  label: '1',
  source: 'parts.a',
  name: '前片',
  material: null,
  color: null,
  thickness: 1.2,
  thickness_assumed: false,
  padding: null,
  area_cm2: null,
  volume_cm3: 1,
  length_mm: null,
  count: null,
  grams: null,
  note: '',
};

test('沒有的數字寫「—」，不寫 0', () => {
  expect(texts.number(null, 1)).toBe('—');
  expect(texts.number(0, 1)).toBe('0.0');
  expect(texts.thickness({ ...row, thickness: null })).toBe('—');
});

test('暫定的厚度與泡棉看得出來', () => {
  expect(texts.thickness(row)).toBe('1.2');
  expect(texts.thickness({ ...row, thickness_assumed: true, padding: 3.4 })).toBe(
    '1.2（暫定；另墊泡棉最厚 3.4）',
  );
});

test('細節寫出長度或數量，沒有量到的不寫 0', () => {
  expect(texts.measured({ ...row, length_mm: 46.3 })).toBe('長 46.3 公釐');
  expect(texts.measured({ ...row, count: 6 })).toBe('6 個');
  expect(texts.measured(row)).toBe('—');
});

test('3D 的清單有零件與做得出來的鞋帶，沒有細節', () => {
  const flat = { ...row, volume_cm3: null };
  expect(texts.inSolid(row)).toBe(true);
  expect(texts.inSolid({ ...flat, kind: 'lace', length_mm: 480 })).toBe(true);
  expect(texts.inSolid({ ...flat, kind: 'lace' })).toBe(false);
  expect(texts.inSolid({ ...flat, kind: 'detail', length_mm: 46.3 })).toBe(false);
});

test('藏起一個零件時，做在它上面的細節一起藏', () => {
  expect(texts.owner({ source: 'details.d_a', kind: 'detail', part: 'part_a' })).toBe('parts.part_a');
  expect(texts.owner({ source: 'parts.part_a' })).toBe('parts.part_a');
  expect(texts.owner({ source: 'lace', kind: 'lace' })).toBe('lace');
  expect(texts.owner({})).toBeNull();
});

test('總重量說出哪幾樣沒有算進去', () => {
  const bom = { grams_known: 222.5, grams_missing: ['parts.a'], rows: [row] };
  expect(texts.weight(bom)).toContain('222.5 公克（一隻腳）。不含沒有寫密度的「1 前片」');
  expect(texts.weight({ ...bom, grams_missing: [] })).not.toContain('密度');
});

test('錯誤與警告分開數', () => {
  expect(texts.counted([{ severity: 'error' }, { severity: 'warning' }, { severity: 'warning' }])).toBe(
    '錯誤 1 個、警告 2 個',
  );
  expect(texts.counted([])).toBe('');
});

describe('執行環境的錯誤', () => {
  test('記憶體不夠、載入失敗、計算的意外，說法不同', () => {
    expect(texts.failure('load', 'WebAssembly.Memory(): could not allocate memory')).toContain('記憶體不夠');
    expect(texts.failure('load', 'scipy 下載不到')).toMatch(/^執行環境載入失敗.*scipy 下載不到$/);
    expect(texts.failure('make', 'x')).toContain('不是設計檔的問題');
  });

  test('Python 的追蹤訊息只留最後一行', () => {
    expect(texts.failure('make', 'Traceback\n  File "a.py"\nKeyError: 1\n')).toMatch(/：KeyError: 1$/);
  });
});

test('整包裡的每個檔都有說明；不認得的只寫檔名與大小', () => {
  expect(texts.fileLine('patterns/net.pdf', 117_698)).toBe('patterns/net.pdf（118 KB）：紙版，一片一頁，1:1');
  expect(texts.fileLine('new.bin', 5_536_512)).toBe('new.bin（5.5 MB）');
});
