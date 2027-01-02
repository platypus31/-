// 技術驗證十二：在背景執行緒（Web Worker）裡載入 Pyodide 與製成核心，計時，跑一份工作。
//
// 頁面送進來一個 { base, packages, wheels, mode }：
//   base      Pyodide 的檔案放在哪個網址底下
//   packages  Pyodide 內建的套件名稱；wheels 是另外放的套件檔的網址
//   project   核心、資料與測試打包成的檔
//   mode      start 只啟動、work 跑 work.py、tests 跑核心的測試

/** @typedef {{ base: string, packages: string[], wheels: string[], project: string, mode: 'start' | 'work' | 'tests' }} Job */

const PROJECT = '/project';

/** @param {Job} job */
async function run(job) {
  /** @type {Record<string, number>} */
  const marks = {};
  let previous = performance.now();
  /** @param {string} name */
  const mark = (name) => {
    const now = performance.now();
    marks[name] = now - previous;
    previous = now;
  };

  const { loadPyodide } = await import(`${job.base}pyodide.mjs`);
  const python = await loadPyodide({ indexURL: job.base });
  mark('runtime_ms');
  await python.loadPackage([...job.packages, ...job.wheels], { messageCallback: () => undefined });
  mark('packages_ms');
  const archive = await (await fetch(job.project)).arrayBuffer();
  python.unpackArchive(archive, 'zip', { extractDir: PROJECT });
  mark('project_ms');
  python.runPython(`
import sys
sys.path[:0] = ['${PROJECT}/python', '${PROJECT}']
import numpy, scipy.sparse.linalg, scipy.spatial, shapely, ezdxf, jsonschema
import shoemaker.flatten, shoemaker.mesh, shoemaker.last.charts
`);
  mark('import_ms');

  let result = null;
  if (job.mode !== 'start') {
    const call =
      job.mode === 'work'
        ? 'from spikes.s12_core_in_browser import work; answer = work.run()'
        : `from spikes.s12_core_in_browser import suite; answer = suite.run('${PROJECT}')`;
    result = JSON.parse(python.runPython(`import json\n${call}\njson.dumps(answer, ensure_ascii=False)`));
    mark('work_ms');
  }
  return { marks, result, heap_bytes: python._module.HEAP8.length, loaded: python.loadedPackages };
}

globalThis.onmessage = async (/** @type {MessageEvent<Job>} */ event) => {
  try {
    globalThis.postMessage({ ok: true, ...(await run(event.data)) });
  } catch (error) {
    globalThis.postMessage({ ok: false, error: String(error) });
  }
};
