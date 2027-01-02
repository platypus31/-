import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { afterEach, describe, expect, test } from 'vitest';
import { CORE_FOLDERS, packCore } from '../making.mjs';
import { readZip, writeZip } from '../zip.mjs';

const root = dirname(dirname(dirname(fileURLToPath(import.meta.url))));
const made: string[] = [];
afterEach(() => {
  for (const dir of made.splice(0)) rmSync(dir, { recursive: true, force: true });
});

describe('zip 檔', () => {
  const entries = [
    { name: 'b/中文.txt', data: Buffer.from('內容'.repeat(500)) },
    { name: 'a.txt', data: Buffer.from('') },
  ];

  test('寫出去再讀回來一樣，而且和給的順序無關', () => {
    const archive = writeZip(entries);
    const back = readZip(archive);
    expect(back.map(({ name }) => name)).toEqual(['a.txt', 'b/中文.txt']);
    expect(Buffer.from(back[1]?.data ?? []).toString()).toBe('內容'.repeat(500));
    expect(writeZip([...entries].reverse())).toEqual(archive);
  });

  test('壞掉的檔讀不進來', () => {
    expect(() => readZip(Buffer.from('不是 zip'))).toThrow(/不是 zip 檔/);
    const archive = writeZip([{ name: 'a', data: Buffer.from('內容') }]);
    archive.writeUInt32LE(0, archive.indexOf(Buffer.from([0x50, 0x4b, 0x01, 0x02])) + 16);
    expect(() => readZip(archive)).toThrow(/a 壞了/);
  });
});

describe('帶進瀏覽器的核心', () => {
  test('有程式、格式定義、目錄、示範的鞋楦與鞋底、範例', () => {
    const names = readZip(packCore(root)).map(({ name }) => name);
    for (const name of [
      'python/shoemaker/pack/draft.py',
      'schema/shoemaker.shoe.schema.json',
      'data/catalog/catalog.json',
      'data/lasts/demo-c/last.json',
      'data/soles/demo-c-road/sole.json',
      'data/examples/runner.shoe.json',
    ]) {
      expect(names).toContain(name);
    }
    expect(names.filter((name) => !CORE_FOLDERS.some((folder) => name.startsWith(`${folder}/`)))).toEqual([]);
  });

  test('不帶暫存檔；核心以外的資料夾也不帶', () => {
    const copy = mkdtempSync(join(tmpdir(), 'making-test-'));
    made.push(copy);
    for (const folder of [...CORE_FOLDERS, 'python/shoemaker/__pycache__', 'private']) {
      mkdirSync(join(copy, folder), { recursive: true });
      writeFileSync(join(copy, folder, 'a.txt'), '');
    }
    writeFileSync(join(copy, 'schema', 'old.pyc'), '');
    expect(readZip(packCore(copy)).map(({ name }) => name)).toEqual(
      CORE_FOLDERS.map((folder) => `${folder}/a.txt`).sort(),
    );
  });
});
