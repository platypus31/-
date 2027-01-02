// 背景執行緒：載入瀏覽器裡的 Python 與製成核心，照頁面的要求做初稿。畫面不會因為計算而卡住。
//
// 一開始就自己載入，不等頁面開口；頁面可以先送設計檔過來，載好就接著算。
// 送出去的訊息是 Told，收進來的是 Asked。
import { installCore, makeDraft, memory } from './core.js';
import { downloadAll } from './download.js';

/**
 * @typedef {import('./core.js').Summary} Summary
 * @typedef {import('./download.js').SiteFile} SiteFile
 *
 * @typedef {{ name: string, data: Uint8Array } | { example: string }} Asked 設計檔的內容，或內建範例的檔名
 *
 * @typedef {{ type: 'download', loaded: number, total: number }
 *   | { type: 'starting' }
 *   | { type: 'ready', memory: number }
 *   | { type: 'step', doing: string, step: number, steps: number }
 *   | { type: 'draft', summary: Summary, files: Map<string, Uint8Array<ArrayBuffer>>,
 *       archive: Uint8Array<ArrayBuffer> | null, memory: number }
 *   | { type: 'failed', stage: 'load' | 'make', message: string }} Told
 */

const base = new URL('../', import.meta.url).href;
const list = new URL('../files.json', import.meta.url).href;

const TYPES = { wasm: 'application/wasm', json: 'application/json' };

/** @param {Told} message @param {Transferable[]} [transfer] */
function tell(message, transfer = []) {
  globalThis.postMessage(message, { transfer });
}

async function load() {
  const network = globalThis.fetch.bind(globalThis);
  const answer = await network(list, { cache: 'no-cache' });
  if (!answer.ok) throw new Error(`讀不到網站的檔案清單（伺服器回應 ${String(answer.status)}）`);
  /** @type {{ files: SiteFile[] }} */
  const { files } = await answer.json();
  let told = 0;
  const got = await downloadAll(files, {
    base,
    get: network,
    report: (loaded, total) => {
      // 一秒幾十次就夠了；每收到一小塊都送的話，頁面忙著更新數字
      if (loaded !== 0 && loaded !== total && performance.now() - told < 50) return;
      told = performance.now();
      tell({ type: 'download', loaded, total });
    },
  });
  tell({ type: 'starting' });

  // Pyodide 自己會再去抓這些檔。這裡換成從剛下載好、核對過的內容給，其他的一律不給：
  // 從這一行開始，這個執行緒不會再連到任何地方
  globalThis.fetch = (input) => {
    const url = input instanceof Request ? input.url : String(input);
    const data = got.get(url);
    if (!data) return Promise.reject(new Error(`不在網站的清單上，不下載：${url}`));
    const type = TYPES[/** @type {keyof typeof TYPES} */ (url.split('.').pop() ?? '')];
    return Promise.resolve(
      new Response(data, { headers: { 'content-type': type ?? 'application/octet-stream' } }),
    );
  };
  const entrance = files.find((file) => file.path.endsWith('/pyodide.mjs'));
  const core = files.find((file) => file.role === 'core');
  if (!entrance || !core) throw new Error('網站的檔案清單不完整');
  const entry = new URL(entrance.path, base);
  /** @type {{ loadPyodide(options: { indexURL: string }): Promise<import('./core.js').Python> }} */
  const { loadPyodide } = await import(entry.href);
  const python = await loadPyodide({ indexURL: new URL('.', entry).href });
  await installCore(python, {
    wheels: files.filter((file) => file.role === 'wheel').map((file) => new URL(file.path, base).href),
    core: got.get(new URL(core.path, base).href) ?? new Uint8Array(),
  });
  got.clear();
  return python;
}

/** @param {unknown} error */
const said = (error) => (error instanceof Error ? error.message : String(error));

const loading = load();
loading.then(
  (python) => {
    tell({ type: 'ready', memory: memory(python) });
  },
  (/** @type {unknown} */ error) => {
    tell({ type: 'failed', stage: 'load', message: said(error) });
  },
);

globalThis.onmessage = async (/** @type {MessageEvent<Asked>} */ { data: design }) => {
  let python;
  try {
    python = await loading;
  } catch {
    return; // 載入失敗上面已經說過了
  }
  try {
    const { summary, files, archive } = makeDraft(python, design, (doing, step, steps) => {
      tell({ type: 'step', doing, step, steps });
    });
    const contents = /** @type {Map<string, Uint8Array<ArrayBuffer>>} */ (files);
    const packed = /** @type {Uint8Array<ArrayBuffer> | null} */ (archive);
    const buffers = [...contents.values(), ...(packed ? [packed] : [])].map((each) => each.buffer);
    tell({ type: 'draft', summary, files: contents, archive: packed, memory: memory(python) }, buffers);
  } catch (error) {
    tell({ type: 'failed', stage: 'make', message: said(error) });
  }
};
