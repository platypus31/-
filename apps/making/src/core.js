// 在瀏覽器裡的 Python（Pyodide）上跑製成核心。
//
// 這一支不碰畫面、也不碰網路，只有兩件事：把核心裝進去、請它做一份初稿。網頁的背景執行緒（worker.js）與專案的
// 檢查（tools/core-in-browser.mjs，在 Node 裡）用的是同一支，所以檢查過的就是網頁上跑的。
//
// 影響尺寸的計算全部在 Python（python/shoemaker/pack/draft.py）。這裡只搬運：檔案搬進去，結果搬出來。

/**
 * 這裡用到的 Pyodide 的功能。
 *
 * @typedef {object} Python
 * @property {(names: string[], options: object) => Promise<unknown>} loadPackage
 * @property {(data: Uint8Array, format: string, options: { extractDir: string }) => void} unpackArchive
 * @property {(code: string) => unknown} runPython
 * @property {(name: string) => any} pyimport
 * @property {{ writeFile(path: string, data: Uint8Array): void, mkdirTree(path: string): void,
 *   unlink(path: string): void }} FS
 * @property {{ HEAP8: Int8Array }} _module
 *
 * @typedef {object} Finding 製成時看到的一件事
 * @property {string} code
 * @property {'error' | 'warning'} severity
 * @property {string} at 設計檔裡的位置
 * @property {string} where 給人看的位置
 * @property {string} message
 *
 * @typedef {object} Summary `Draft.summary()` 的內容
 * @property {'made' | 'design' | 'unreadable' | 'last'} status
 * @property {string} message
 * @property {string} notice
 * @property {string[]} problems
 * @property {Finding[]} findings
 * @property {Record<string, number>} files 檔名對位元組數
 *
 * @typedef {(doing: string, step: number, steps: number) => void} Report
 */

/** 核心的程式與資料解開之後放在哪裡 */
export const CORE = '/core';
const INBOX = '/inbox';

/**
 * 把套件與核心裝進去並載入。`wheels` 是套件檔的網址（或路徑），`core` 是核心打包成的 zip。
 *
 * @param {Python} python
 * @param {{ wheels: string[], core: Uint8Array }} parts
 */
export async function installCore(python, { wheels, core }) {
  /** @type {string[]} */
  const failures = [];
  await python.loadPackage(wheels, {
    messageCallback: () => undefined,
    errorCallback: (/** @type {string} */ line) => failures.push(line),
  });
  if (failures.length > 0) throw new Error(`套件裝不起來：${failures.join('；')}`);
  python.unpackArchive(core, 'zip', { extractDir: CORE });
  python.FS.mkdirTree(INBOX);
  python.runPython(`import sys
sys.dont_write_bytecode = True
sys.path.insert(0, '${CORE}/python')
import shoemaker.pack.draft`);
}

/** @param {Python} python @returns {number} Python 現在佔的記憶體（位元組）。只會變大，不會還回去 */
export const memory = (python) => python._module.HEAP8.length;

/**
 * 做一份初稿。設計檔有問題時不丟例外，寫在 `summary` 裡；丟出來的是程式或執行環境的錯。
 *
 * @param {Python} python
 * @param {{ name: string, data: Uint8Array } | { example: string }} design 設計檔的內容，或內建範例的檔名
 * @param {Report} report
 * @returns {{ summary: Summary, files: Map<string, Uint8Array>, archive: Uint8Array | null }}
 */
export function makeDraft(python, design, report) {
  const entrance = python.pyimport('shoemaker.pack.draft');
  const { Path } = python.pyimport('pathlib');
  // 檔名只拿來顯示與寫進清單；斜線會被當成資料夾，換掉
  const name = 'example' in design ? design.example : design.name.replaceAll(/[/\\\0]/g, '_');
  const path = `${'example' in design ? `${CORE}/data/examples` : INBOX}/${name}`;
  if ('data' in design) python.FS.writeFile(path, design.data);
  let draft;
  try {
    draft = entrance.draft.callKwargs(Path(path), { report });
    /** @type {Summary} */
    const summary = JSON.parse(draft.summary());
    /** @type {Map<string, Uint8Array>} */
    const files = draft.files.toJs({ dict_converter: (/** @type {Iterable<any>} */ each) => new Map(each) });
    const folder = name.replace(/(\.shoe)?\.json$/i, '');
    const archive =
      files.size > 0 ? /** @type {Uint8Array} */ (entrance.zipped(draft.files, folder).toJs()) : null;
    return { summary, files, archive };
  } finally {
    draft?.destroy();
    if ('data' in design) python.FS.unlink(path);
  }
}
