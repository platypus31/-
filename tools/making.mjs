// 「製成初稿」那一頁要用的東西怎麼準備：製成核心打包成一個檔、第三方檔案從快取放到網站裡。
// 網站的打包（tools/site.mjs）與「在瀏覽器的 Python 裡跑核心」的檢查（tools/core-in-browser.mjs）用同一份，
// 所以檢查過的那一包就是上架的那一包。只用 Node 內建的模組。
import { copyFileSync, existsSync, mkdirSync, readdirSync, readFileSync } from 'node:fs';
import { dirname, join, relative, sep } from 'node:path';
import { cachedPath, sha256 } from './runtime.mjs';
import { writeZip } from './zip.mjs';

/** 核心要帶進瀏覽器的資料夾。多帶一個之前先想：使用者要多下載多少 */
export const CORE_FOLDERS = [
  'python/shoemaker',
  'schema',
  'data/catalog',
  'data/lasts',
  'data/soles',
  'data/examples',
];

const TEMPORARY = /(?:^|\/)(?:__pycache__|\.DS_Store)(?:\/|$)|\.py[cod]$/;

/**
 * 一個資料夾裡的每一個檔，路徑寫成相對於專案根目錄、用 / 分隔。
 *
 * @param {string} root
 * @param {string} folder
 */
export function folderEntries(root, folder) {
  const dir = join(root, folder);
  if (!existsSync(dir)) throw new Error(`找不到 ${folder}/`);
  return readdirSync(dir, { recursive: true, withFileTypes: true })
    .filter((entry) => entry.isFile())
    .map((entry) => relative(root, join(entry.parentPath, entry.name)).split(sep).join('/'))
    .filter((name) => !TEMPORARY.test(name))
    .sort()
    .map((name) => ({ name, data: readFileSync(join(root, name)) }));
}

/** 製成核心與它要讀的資料，打包成一個 zip。 @param {string} root */
export function packCore(root) {
  return writeZip(CORE_FOLDERS.flatMap((folder) => folderEntries(root, folder)));
}

/**
 * 把快取裡的第三方檔案放到 target。複製之前再核對一次指紋：放上網站的一定是清單上的那一份。
 *
 * @param {readonly import('./runtime.mjs').RuntimeFile[]} files
 * @param {string} target
 * @param {string} [cache]
 */
export function layFiles(files, target, cache) {
  for (const file of files) {
    const from = cachedPath(file, cache);
    if (!existsSync(from)) throw new Error(`快取裡沒有 ${file.path}，請先執行 node tools/runtime.mjs`);
    if (sha256(readFileSync(from)) !== file.sha256) throw new Error(`快取裡的 ${file.path} 指紋不對`);
    const to = join(target, file.path);
    mkdirSync(dirname(to), { recursive: true });
    copyFileSync(from, to);
  }
}
