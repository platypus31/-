// 「製成初稿」那一頁要用的東西怎麼準備：製成核心打包成一個檔、第三方檔案從快取放到網站裡。
// 網站的打包（tools/site.mjs）與「在瀏覽器的 Python 裡跑核心」的檢查（tools/core-in-browser.mjs）用同一份，
// 所以檢查過的那一包就是上架的那一包。只用 Node 內建的模組。
import { createHash } from 'node:crypto';
import { copyFileSync, existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, relative, sep } from 'node:path';
import { cachedPath, sha256, siteRuntimeFiles } from './runtime.mjs';
import { writeZip } from './zip.mjs';

/** 核心要帶進瀏覽器的資料夾。多帶一個之前先想：使用者要多下載多少 */
export const CORE_FOLDERS = [
  'python/shoemaker',
  'schema',
  'data/catalog',
  'data/lasts',
  'data/soles',
  'data/examples',
  'data/fonts',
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

// ── 放進網站 ────────────────────────────────────────────────────────────────

/** 這一頁在網站裡的資料夾，以及裡面放第三方檔案的地方 */
export const PAGE = 'making';
export const VENDOR = `${PAGE}/vendor/`;

/** 第三方檔案的資料夾名稱帶版本、核心的檔名帶指紋，內容變了網址就變，所以可以一直留著 */
const FOREVER = 'public, max-age=31536000, immutable';

/**
 * 背景執行緒要下載哪些檔（files.json 的內容）。3D 檢視的函式庫由頁面用 import 載入，授權全文要看的人
 * 才打開，都不在裡面。
 *
 * @param {readonly import('./runtime.mjs').RuntimeFile[]} vendor
 * @param {{ path: string, data: Uint8Array }} core
 * @returns {{ files: import('../apps/making/src/download.js').SiteFile[] }}
 */
function downloadList(vendor, core) {
  /** @param {import('./runtime.mjs').RuntimeFile} file */
  const role = (file) => {
    if (file.group === 'package') return 'wheel';
    return file.path.endsWith('.mjs') ? 'module' : 'runtime';
  };
  return {
    files: [
      ...vendor
        .filter((file) => file.group === 'runtime' || file.group === 'package')
        .map((file) => ({
          path: `vendor/${file.path}`,
          bytes: file.bytes,
          sha256: file.sha256,
          role: /** @type {'wheel' | 'module' | 'runtime'} */ (role(file)),
        })),
      { path: core.path, bytes: core.data.length, sha256: sha256(core.data), role: 'core' },
    ],
  };
}

/**
 * 這一頁的回應標頭。瀏覽器照它擋下任何對外連線，不只靠我們的檢查：就算哪天程式寫錯了也連不出去。
 * 頁面裡只有一段行內的程式（importmap），用它的指紋放行；`wasm-unsafe-eval` 是執行 WebAssembly 要的。
 *
 * @param {string} page index.html 的內容
 */
export function pageHeaders(page) {
  const inline = /<script type="importmap">([\s\S]*?)<\/script>/.exec(page)?.[1];
  if (inline === undefined) throw new Error(`${PAGE}/index.html 裡沒有 importmap`);
  const hash = createHash('sha256').update(inline).digest('base64');
  const policy = [
    "default-src 'none'",
    `script-src 'self' 'wasm-unsafe-eval' 'sha256-${hash}'`,
    "worker-src 'self'",
    "connect-src 'self'",
    "style-src 'self'",
    "img-src 'self' blob:",
    "base-uri 'none'",
    "form-action 'none'",
    "frame-ancestors 'none'",
  ];
  return [
    `/${PAGE}/*`,
    `  Content-Security-Policy: ${policy.join('; ')}`,
    '  X-Content-Type-Options: nosniff',
    '  Referrer-Policy: no-referrer',
    `/${VENDOR}*`,
    `  Cache-Control: ${FOREVER}`,
    `/${PAGE}/core-*`,
    `  Cache-Control: ${FOREVER}`,
    '',
  ].join('\n');
}

/**
 * 把「製成初稿」放進網站。第三方檔案要先在快取裡（tools/runtime.mjs 的 ensureFiles）。
 *
 * @param {string} root 專案的根目錄
 * @param {string} target 網站的資料夾
 * @param {{ manifest: import('./runtime.mjs').RuntimeManifest, cache?: string | undefined }} runtime
 */
export function assembleMaking(root, target, { manifest, cache }) {
  const page = join(target, PAGE);
  const app = join(root, 'apps', 'making');
  mkdirSync(join(page, 'src'), { recursive: true });
  for (const name of ['index.html', 'making.css']) copyFileSync(join(app, name), join(page, name));
  for (const name of readdirSync(join(app, 'src'))) {
    copyFileSync(join(app, 'src', name), join(page, 'src', name));
  }
  const vendor = siteRuntimeFiles(manifest);
  layFiles(vendor, join(target, VENDOR), cache);
  const data = packCore(root);
  const core = { path: `core-${sha256(data).slice(0, 12)}.zip`, data };
  writeFileSync(join(page, core.path), data);
  writeFileSync(join(page, 'files.json'), `${JSON.stringify(downloadList(vendor, core), null, 2)}\n`);
  writeFileSync(join(target, '_headers'), pageHeaders(readFileSync(join(app, 'index.html'), 'utf8')));
}
