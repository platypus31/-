// 決策紀錄的清單：npm run adr 重新產生，npm run adr:check 只檢查是不是最新的（CI 用）
//
// docs/adr/README.md 最後的「清單」那張表由每一頁的標題與「狀態」行產生，不手改。
// 原因：好幾個 PR 同時各加一頁時，手寫的表一定相撞；產生的表撞了不用想怎麼解，重新產生就好。
// 順便檢查手寫時容易出的錯：兩頁同號、檔名的編號和標題的不一樣、漏了狀態。
import { readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

/**
 * @typedef {object} Record 一頁決策紀錄的表頭
 * @property {string} file 檔名
 * @property {string} number 四位的流水號
 * @property {string} title 標題（不含流水號）
 * @property {string} status 狀態那一行冒號後面的字，可能帶著補充說明
 */

export const HEADING = '## 清單';
export const NOTE =
  '<!-- 這張表由 tools/adr-index.mjs 產生：加了一頁或改了某一頁的狀態之後跑 npm run adr，不要手改。 -->';

const FILE = /^(\d{4})-[a-z0-9]+(-[a-z0-9]+)*\.md$/;
const STATUS = /^(提議|採用|已取代)(.*)$/s;

/**
 * 表上顯示的狀態。各頁的狀態行常帶著一段補充（等哪一項驗證、哪一句被哪一頁改寫），
 * 整段放進表裡太長：提議與採用只標出「有補充」，細節看那一頁；已取代要看得到被哪一頁取代，所以照原樣。
 * @param {string} status
 * @returns {string}
 */
export function shownStatus(status) {
  const match = STATUS.exec(status);
  if (!match?.[1]) throw new Error(`狀態要以「提議」「採用」或「已取代」開頭，現在是「${status}」`);
  if (match[1] === '已取代' || !match[2]) return status;
  return `${match[1]}（有補充）`;
}

/**
 * 讀一頁的表頭。讀不出來就丟出說明原因的錯誤。
 * @param {string} file 檔名
 * @param {string} text 內容
 * @returns {Record}
 */
export function readRecord(file, text) {
  const name = FILE.exec(file);
  if (!name?.[1]) throw new Error(`${file}：檔名要是「四位流水號-英文短名.md」`);
  const lines = text.split('\n');
  const heading = /^# (\d{4}) (.+)$/.exec(lines[0] ?? '');
  if (!heading?.[1] || !heading[2]) throw new Error(`${file}：第一行要是「# 流水號 標題」`);
  if (heading[1] !== name[1]) {
    throw new Error(`${file}：檔名的流水號是 ${name[1]}，標題寫的是 ${heading[1]}`);
  }
  // 狀態寫在第一個小節之前；小節裡提到「狀態」的句子不算
  const firstSection = lines.findIndex((line) => line.startsWith('## '));
  const header = firstSection === -1 ? lines : lines.slice(0, firstSection);
  const status = header.map((line) => /^- 狀態：(.+)$/.exec(line)?.[1]?.trim()).find(Boolean);
  if (!status) throw new Error(`${file}：標題下面要有一行「- 狀態：提議／採用／已取代」`);
  if (heading[2].includes('|') || status.includes('|')) throw new Error(`${file}：標題與狀態裡不能有「|」`);
  try {
    shownStatus(status);
  } catch (error) {
    throw new Error(`${file}：${error instanceof Error ? error.message : String(error)}`, { cause: error });
  }
  return { file, number: name[1], title: heading[2].trim(), status };
}

/**
 * 照流水號排好；兩頁同號就丟出錯誤。
 * @param {readonly Record[]} records
 * @returns {Record[]}
 */
export function ordered(records) {
  const sorted = [...records].sort((a, b) => a.file.localeCompare(b.file, 'en'));
  for (const [index, record] of sorted.entries()) {
    const previous = sorted[index - 1];
    if (previous && previous.number === record.number) {
      throw new Error(
        `兩頁用了同一個流水號 ${record.number}：${previous.file}、${record.file}。後合併的那一頁改號`,
      );
    }
  }
  return sorted;
}

/**
 * 清單那一節的內容（從「## 清單」到檔尾）。
 * @param {readonly Record[]} records
 * @returns {string}
 */
export function renderList(records) {
  const rows = ordered(records).map(
    (record) => `| [${record.number}](${record.file}) | ${record.title} | ${shownStatus(record.status)} |`,
  );
  return [HEADING, '', NOTE, '', '| 編號 | 決定 | 狀態 |', '|---|---|---|', ...rows, ''].join('\n');
}

/**
 * 把 README 裡的清單換成新的。清單以前的說明是手寫的，原樣保留。
 * @param {string} readme
 * @param {readonly Record[]} records
 * @returns {string}
 */
export function withList(readme, records) {
  const at = readme.indexOf(`\n${HEADING}\n`);
  if (at === -1) throw new Error(`docs/adr/README.md 裡找不到「${HEADING}」這一節`);
  return `${readme.slice(0, at + 1)}${renderList(records)}`;
}

/**
 * 讀資料夾裡的每一頁。
 * @param {string} folder
 * @returns {Record[]}
 */
export function readFolder(folder) {
  return readdirSync(folder)
    .filter((file) => file !== 'README.md')
    .map((file) => readRecord(file, readFileSync(join(folder, file), 'utf8')));
}

if (process.argv[1] !== undefined && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const folder = join(dirname(dirname(fileURLToPath(import.meta.url))), 'docs', 'adr');
  const readmePath = join(folder, 'README.md');
  try {
    const current = readFileSync(readmePath, 'utf8');
    const wanted = withList(current, readFolder(folder));
    if (process.argv.includes('--check')) {
      if (current !== wanted) {
        console.error('docs/adr/README.md 的清單不是最新的。跑 npm run adr 重新產生，再把結果一起提交。');
        process.exitCode = 1;
      }
    } else if (current !== wanted) {
      writeFileSync(readmePath, wanted);
      console.log('docs/adr/README.md 的清單已更新。');
    } else {
      console.log('docs/adr/README.md 的清單已經是最新的。');
    }
  } catch (error) {
    console.error(error instanceof Error ? error.message : String(error));
    process.exitCode = 1;
  }
}
