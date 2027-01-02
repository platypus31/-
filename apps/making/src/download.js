// 下載執行環境的檔案：邊下載邊回報進度，下載完核對指紋。不碰畫面，網路由呼叫的人給，所以測得到。

/**
 * @typedef {object} SiteFile files.json 裡的一個檔
 * @property {string} path 相對於這一頁的位置
 * @property {number} bytes
 * @property {string} sha256
 * @property {'runtime' | 'wheel' | 'core' | 'module'} role `module` 由瀏覽器自己用 import 載入，不在這裡下載
 *
 * @typedef {(url: string) => Promise<Response>} Get
 */

/** 同時下載幾個。大的檔只有兩三個，再多也不會比較快 */
const AT_ONCE = 4;

/** 下載不完整或被改過。訊息是給人看的 */
export class DownloadError extends Error {}

/** @param {Uint8Array<ArrayBuffer>} data */
async function sha256(data) {
  const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', data));
  return Array.from(digest, (byte) => byte.toString(16).padStart(2, '0')).join('');
}

/**
 * @param {SiteFile} file
 * @param {string} url
 * @param {Get} get
 * @param {(bytes: number) => void} arrived
 * @returns {Promise<Uint8Array<ArrayBuffer>>}
 */
async function downloadOne(file, url, get, arrived) {
  const name = file.path.split('/').pop() ?? file.path;
  /** @type {Response} */
  let response;
  const data = new Uint8Array(file.bytes);
  let filled = 0;
  try {
    response = await get(url);
    if (!response.ok || !response.body) {
      throw new DownloadError(`${name} 下載不到（伺服器回應 ${String(response.status)}）`);
    }
    // 算的是解開壓縮之後的大小，和清單寫的一致；伺服器的 Content-Length 是壓縮後的，不能拿來當總數
    const reader = response.body.getReader();
    for (let part = await reader.read(); !part.done; part = await reader.read()) {
      if (filled + part.value.length > data.length) throw new DownloadError(`${name} 和網站的清單對不上`);
      data.set(part.value, filled);
      filled += part.value.length;
      arrived(part.value.length);
    }
  } catch (error) {
    if (error instanceof DownloadError) throw error;
    throw new DownloadError(`${name} 下載到一半中斷了，請確認網路`, { cause: error });
  }
  // 只有 https 與本機的網址才有這個功能；沒有的時候至少大小要對
  const right =
    filled === data.length && (!globalThis.isSecureContext || (await sha256(data)) === file.sha256);
  if (!right) throw new DownloadError(`${name} 和網站的清單對不上；網站可能剛更新，重新整理這一頁再試`);
  return data;
}

/**
 * 下載全部的檔，回傳「網址 → 內容」。有一個失敗就整個失敗，不留下一半。
 *
 * @param {readonly SiteFile[]} files
 * @param {object} options
 * @param {string} options.base 這一頁的網址
 * @param {Get} options.get
 * @param {(loaded: number, total: number) => void} options.report
 * @returns {Promise<Map<string, Uint8Array<ArrayBuffer>>>}
 */
export async function downloadAll(files, { base, get, report }) {
  const wanted = files.filter((file) => file.role !== 'module').sort((a, b) => b.bytes - a.bytes);
  const total = wanted.reduce((sum, file) => sum + file.bytes, 0);
  /** @type {Map<string, Uint8Array<ArrayBuffer>>} */
  const done = new Map();
  let loaded = 0;
  report(0, total);
  const waiting = [...wanted];
  const work = async () => {
    for (let file = waiting.shift(); file !== undefined; file = waiting.shift()) {
      const url = new URL(file.path, base).href;
      const data = await downloadOne(file, url, get, (bytes) => {
        loaded += bytes;
        report(loaded, total);
      });
      done.set(url, data);
    }
  };
  await Promise.all(Array.from({ length: AT_ONCE }, work));
  return done;
}
