// 取得網頁要帶的第三方檔案（瀏覽器裡的 Python、它的套件、3D 檢視的函式庫），核對指紋，放在快取資料夾。
//
//   node tools/runtime.mjs            取得網站要的檔，已經有的不再下載
//   node tools/runtime.mjs --tests    另外取得在 Pyodide 裡跑測試要的套件
//
// 要哪些檔、各是什麼指紋，只寫在 apps/making/runtime.json（由 tools/pin_runtime.py 產生）。這裡不認版本，只認指紋：
// 不管從哪裡拿到、快取裡放了多久，用之前都重算一次，對不上就不用。
//
// 取得的順序：快取 → 單檔的網址 → 完整的套件包。後面兩種是同一個檔的兩個來源，有些環境只連得到其中一個。
// 只用 Node 內建的模組與系統的 tar：託管服務打包時不一定裝了專案的套件。
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { createReadStream, createWriteStream, existsSync, mkdirSync, mkdtempSync } from 'node:fs';
import { readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import { homedir } from 'node:os';
import { basename, dirname, join } from 'node:path';
import { Readable } from 'node:stream';
import { pipeline } from 'node:stream/promises';
import { fileURLToPath, pathToFileURL } from 'node:url';

/**
 * @typedef {object} RuntimeFile
 * @property {string} path 在網站的第三方資料夾裡放哪裡
 * @property {'runtime' | 'package' | 'viewer' | 'notice' | 'test'} group `notice` 是授權全文；`test` 只在檢查時用，不放進網站
 * @property {string} name
 * @property {string} version
 * @property {number} bytes
 * @property {string} sha256
 * @property {string} [url] 單檔的網址
 * @property {string} [archive] 在哪一個套件包裡
 * @property {string} [member] 在套件包裡的路徑
 *
 * @typedef {object} RuntimeManifest
 * @property {string} about
 * @property {Record<string, { url: string, bytes: number, sha256: string }>} archives
 * @property {RuntimeFile[]} files
 */

const root = dirname(dirname(fileURLToPath(import.meta.url)));
export const MANIFEST_FILE = join(root, 'apps', 'making', 'runtime.json');

/** @returns {RuntimeManifest} */
export function readManifest() {
  return JSON.parse(readFileSync(MANIFEST_FILE, 'utf8'));
}

/** 快取放在使用者的快取資料夾，不在版本庫裡。換地方用環境變數 SHOEMAKER_CACHE */
export function cacheDir() {
  const base = process.env['XDG_CACHE_HOME'] ?? join(homedir(), '.cache');
  return process.env['SHOEMAKER_CACHE'] ?? join(base, 'shoemaker');
}

/**
 * 一個檔在快取裡的位置。資料夾的名稱就是指紋，所以換版本時新舊並存，不會互相蓋掉。
 *
 * @param {RuntimeFile} file
 * @param {string} [cache]
 */
export function cachedPath(file, cache = cacheDir()) {
  return join(cache, 'runtime', file.sha256, basename(file.path));
}

/** @param {Uint8Array} data */
export const sha256 = (data) => createHash('sha256').update(data).digest('hex');

/** @param {string} path */
async function fileSha256(path) {
  const hash = createHash('sha256');
  await pipeline(createReadStream(path), hash);
  return hash.digest('hex');
}

/** @param {RuntimeFile} file @param {string} cache */
function inCache(file, cache) {
  const path = cachedPath(file, cache);
  return existsSync(path) && sha256(readFileSync(path)) === file.sha256;
}

/** @param {RuntimeFile} file @param {Uint8Array} data @param {string} cache @param {string} from */
function keep(file, data, cache, from) {
  const got = sha256(data);
  if (got !== file.sha256) {
    throw new Error(`${file.path} 的指紋不對（從 ${from}）：清單寫 ${file.sha256}，拿到的是 ${got}`);
  }
  const path = cachedPath(file, cache);
  mkdirSync(dirname(path), { recursive: true });
  // 先寫到旁邊再換過去：寫到一半被中斷時，快取裡不會留下半個檔
  const partial = `${path}.${String(process.pid)}.tmp`;
  writeFileSync(partial, data);
  renameSync(partial, path);
}

/** @param {unknown} error 連線失敗時真正的原因在 cause 裡 */
function reason(error) {
  if (!(error instanceof Error)) return String(error);
  const { cause } = error;
  return cause instanceof Error ? `${error.message}（${cause.message}）` : error.message;
}

/** @param {string} url */
async function open(url) {
  const response = await fetch(url, { signal: AbortSignal.timeout(10 * 60_000) });
  if (!response.ok || !response.body) throw new Error(`伺服器回應 ${String(response.status)}`);
  return response;
}

/**
 * 下載一個套件包，核對指紋，取出其中幾個檔，然後刪掉套件包。
 *
 * @param {{ url: string, bytes: number, sha256: string }} archive
 * @param {RuntimeFile[]} files
 * @param {string} cache
 * @param {(line: string) => void} say
 */
async function fromArchive(archive, files, cache, say) {
  mkdirSync(cache, { recursive: true });
  const folder = mkdtempSync(join(cache, 'unpack-'));
  try {
    say(
      `下載套件包 ${archive.url}（${(archive.bytes / 1e6).toFixed(0)} MB），取出 ${String(files.length)} 個檔`,
    );
    const packed = join(folder, basename(archive.url));
    const { body } = await open(archive.url);
    await pipeline(
      Readable.fromWeb(/** @type {import('node:stream/web').ReadableStream} */ (body)),
      createWriteStream(packed),
    );
    const got = await fileSha256(packed);
    if (got !== archive.sha256) {
      throw new Error(`${archive.url} 的指紋不對：清單寫 ${archive.sha256}，拿到的是 ${got}`);
    }
    const members = files.map((file) => file.member ?? '');
    // 在資料夾裡用相對路徑解：Windows 的磁碟機代號有冒號，tar 會當成遠端的主機
    const run = spawnSync('tar', ['-xf', basename(packed), ...members], { cwd: folder, encoding: 'utf8' });
    if (run.status !== 0) {
      throw new Error(`解不開 ${basename(packed)}（要有 tar 與 bzip2）：${run.error?.message ?? run.stderr}`);
    }
    for (const file of files) {
      keep(file, readFileSync(join(folder, file.member ?? '')), cache, archive.url);
    }
  } finally {
    rmSync(folder, { recursive: true, force: true });
  }
}

/**
 * 讓這些檔都在快取裡，而且指紋都對。有任何一個拿不到就丟例外，說明每個來源各是什麼原因。
 *
 * @param {object} options
 * @param {RuntimeManifest} options.manifest
 * @param {RuntimeFile[]} options.files
 * @param {string} [options.cache]
 * @param {(line: string) => void} [options.say]
 */
export async function ensureFiles({ manifest, files, cache = cacheDir(), say = console.log }) {
  const missing = files.filter((file) => !inCache(file, cache));
  if (missing.length === 0) return;
  say(`第三方檔案缺 ${String(missing.length)} 個，開始下載（放在 ${join(cache, 'runtime')}）`);

  /** @type {Map<RuntimeFile, string>} */
  const failures = new Map();
  await Promise.all(
    missing.map(async (file) => {
      if (file.url === undefined) return;
      try {
        const data = new Uint8Array(await (await open(file.url)).arrayBuffer());
        keep(file, data, cache, file.url);
      } catch (error) {
        failures.set(file, `${file.url}：${reason(error)}`);
      }
    }),
  );
  if (failures.size > 0) {
    say(`有 ${String(failures.size)} 個檔從單檔的網址拿不到：${Array.from(failures.values())[0] ?? ''}`);
  }

  /** @type {Map<string, RuntimeFile[]>} */
  const packs = new Map();
  for (const file of missing.filter((each) => !inCache(each, cache))) {
    if (file.archive === undefined) {
      throw new Error(`拿不到 ${file.path}：${failures.get(file) ?? '清單沒有寫它的來源'}`);
    }
    packs.set(file.archive, [...(packs.get(file.archive) ?? []), file]);
  }
  for (const [name, wanted] of packs) {
    const archive = manifest.archives[name];
    if (!archive) throw new Error(`清單裡沒有 ${name} 這個套件包`);
    try {
      await fromArchive(archive, wanted, cache, say);
    } catch (error) {
      const first = wanted.map((file) => failures.get(file)).find((each) => each !== undefined);
      const before = first === undefined ? '' : `；之前試過 ${first}`;
      throw new Error(`拿不到 ${wanted.map((file) => file.path).join('、')}：${reason(error)}${before}`, {
        cause: error,
      });
    }
  }
}

/** @param {RuntimeManifest} manifest @returns {RuntimeFile[]} 要放進網站的檔 */
export const siteRuntimeFiles = (manifest) => manifest.files.filter((file) => file.group !== 'test');

if (process.argv[1] !== undefined && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const manifest = readManifest();
  const files = process.argv.includes('--tests') ? manifest.files : siteRuntimeFiles(manifest);
  await ensureFiles({ manifest, files });
  const bytes = files.reduce((sum, file) => sum + file.bytes, 0);
  console.log(
    `第三方檔案 ${String(files.length)} 個都在、指紋都對（${(bytes / 1e6).toFixed(1)} MB）：${cacheDir()}`,
  );
}
