import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, test } from 'vitest';
import {
  HEADING,
  NOTE,
  ordered,
  readFolder,
  readRecord,
  renderList,
  shownStatus,
  withList,
} from '../adr-index.mjs';

const folder = join(dirname(dirname(dirname(fileURLToPath(import.meta.url)))), 'docs', 'adr');
const page = (heading: string, status = '- 狀態：採用') =>
  [heading, '', status, '- 日期：2027-01-02', '', '## 背景', '- 狀態：這一行在小節裡，不算'].join('\n');

describe('決策紀錄的清單（tools/adr-index.mjs）', () => {
  test('從標題與狀態行讀出一頁的表頭', () => {
    expect(readRecord('0007-some-choice.md', page('# 0007 選了甲不選乙'))).toEqual({
      file: '0007-some-choice.md',
      number: '0007',
      title: '選了甲不選乙',
      status: '採用',
    });
  });

  test.each([
    ['檔名不是「流水號-短名.md」', 'notes.md', page('# 0007 標題'), '檔名'],
    ['檔名有大寫', '0007-Some.md', page('# 0007 標題'), '檔名'],
    ['第一行不是標題', '0007-a.md', `\n${page('# 0007 標題')}`, '第一行'],
    ['標題沒有流水號', '0007-a.md', page('# 標題'), '第一行'],
    ['檔名和標題的流水號不一樣', '0007-a.md', page('# 0008 標題'), '0008'],
    ['沒有狀態', '0007-a.md', page('# 0007 標題', '- 日期：2027-01-01'), '狀態'],
    ['狀態不是規定的三種', '0007-a.md', page('# 0007 標題', '- 狀態：完成'), '開頭'],
    ['標題裡有直線', '0007-a.md', page('# 0007 甲 | 乙'), '|'],
  ])('%s會被擋下', (_name, file, text, hint) => {
    expect(() => readRecord(file, text)).toThrow(hint);
  });

  test('表上的狀態：提議與採用的補充只標出來，已取代照原樣', () => {
    expect(shownStatus('採用')).toBe('採用');
    expect(shownStatus('提議')).toBe('提議');
    expect(shownStatus('採用（技術驗證二通過；真實鞋楦等技術驗證八）')).toBe('採用（有補充）');
    expect(shownStatus('採用。其中一條已被別頁取代')).toBe('採用（有補充）');
    expect(shownStatus('已取代（被 [0026](0026-x.md) 取代）')).toBe('已取代（被 [0026](0026-x.md) 取代）');
    expect(() => shownStatus('草稿')).toThrow('開頭');
  });

  test('兩頁同號會被擋下，並說出是哪兩頁', () => {
    const one = readRecord('0007-a.md', page('# 0007 甲'));
    const two = readRecord('0007-b.md', page('# 0007 乙'));
    expect(() => ordered([two, one])).toThrow('0007-a.md、0007-b.md');
  });

  test('照流水號排，中間可以跳號', () => {
    const records = ['0033-c.md', '0001-a.md', '0027-b.md'].map((file) =>
      readRecord(file, page(`# ${file.slice(0, 4)} 標題`)),
    );
    expect(ordered(records).map((record) => record.number)).toEqual(['0001', '0027', '0033']);
  });

  test('清單以前的手寫說明原樣保留，清單整段換掉', () => {
    const readme = `# 決策紀錄\n\n手寫的說明。\n\n${HEADING}\n\n舊的表\n`;
    const result = withList(readme, [readRecord('0001-a.md', page('# 0001 甲', '- 狀態：提議'))]);
    expect(result.startsWith('# 決策紀錄\n\n手寫的說明。\n\n')).toBe(true);
    expect(result).not.toContain('舊的表');
    expect(result).toContain(NOTE);
    expect(result.endsWith('| [0001](0001-a.md) | 甲 | 提議 |\n')).toBe(true);
    expect(() => withList('# 沒有那一節\n', [])).toThrow(HEADING);
  });

  test('再產生一次結果不變', () => {
    const records = [readRecord('0001-a.md', page('# 0001 甲'))];
    const once = withList(`說明\n\n${renderList([])}`, records);
    expect(withList(once, records)).toBe(once);
  });

  test('版本庫裡的清單是最新的，每一頁都讀得出來', () => {
    const readme = readFileSync(join(folder, 'README.md'), 'utf8');
    const records = readFolder(folder);
    expect(records.length).toBeGreaterThan(20);
    expect(withList(readme, records)).toBe(readme);
  });
});
