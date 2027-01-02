// 「製成初稿」這一頁：選設計檔、顯示進度與結果。計算在背景執行緒（worker.js），3D 在 viewer.js。
//
// 使用者給的文字（零件名稱、檔名）一律用 textContent 放上去，不當成網頁的標記。
import * as texts from './texts.js';
import { openViewer } from './viewer.js';

/** @typedef {import('./worker.js').Told} Told */
/** @typedef {import('./worker.js').Asked} Asked */

/**
 * @template {HTMLElement} T
 * @param {string} id
 * @param {new () => T} type
 * @returns {T}
 */
function byId(id, type) {
  const found = document.getElementById(id);
  if (!(found instanceof type)) throw new Error(`頁面上沒有 #${id}`);
  return found;
}
const element = (/** @type {string} */ id) => byId(id, HTMLElement);

/**
 * @param {string} tag
 * @param {{ text?: string, className?: string }} [options]
 * @param {(Node | string)[]} [children]
 */
function make(tag, { text, className } = {}, children = []) {
  const made = document.createElement(tag);
  if (className !== undefined) made.className = className;
  if (text !== undefined) made.textContent = text;
  made.append(...children);
  return made;
}

// ── 狀態列 ──────────────────────────────────────────────────────────────────

/**
 * @param {'engine' | 'job'} which
 * @param {string} text
 * @param {{ done?: number | null, problem?: boolean }} [options] `done` 是 0 到 1；null 是不知道還要多久；不給就沒有進度條
 */
function status(which, text, { done, problem = false } = {}) {
  const line = element(`${which}-text`);
  line.textContent = text;
  line.classList.remove('fallback');
  const box = element(which);
  box.hidden = false;
  box.classList.toggle('is-problem', problem);
  const bar = byId(`${which}-bar`, HTMLProgressElement);
  bar.hidden = done === undefined;
  if (typeof done === 'number') bar.value = done;
  else bar.removeAttribute('value');
}

// ── 背景執行緒 ──────────────────────────────────────────────────────────────

/** @type {Worker | null} */
let worker = null;
let ready = false;
/** 正在算或等著算的設計檔 @type {{ asked: Asked, name: string, since: number } | null} */
let job = null;

function start() {
  ready = false;
  worker?.terminate();
  element('retry').hidden = true;
  if (typeof WebAssembly !== 'object' || typeof Worker !== 'function') {
    status('engine', '這個瀏覽器太舊，跑不了計算的程式。請換成新版的瀏覽器再開這一頁。', { problem: true });
    return;
  }
  status('engine', '準備執行環境…', { done: null });
  const started = new Worker(new URL('./worker.js', import.meta.url), { type: 'module' });
  worker = started;
  started.onmessage = (/** @type {MessageEvent<Told>} */ { data }) => {
    hear(data);
  };
  // 背景執行緒的程式本身載不起來（例如瀏覽器不支援）時，只會在這裡知道
  started.onerror = (event) => {
    hear({ type: 'failed', stage: 'load', message: event.message || '背景執行緒跑不起來' });
  };
  if (job) started.postMessage(job.asked);
}

/** @param {Told} told */
function hear(told) {
  switch (told.type) {
    case 'download':
      status(
        'engine',
        `下載執行環境：${texts.megabytes(told.loaded)}／${texts.megabytes(told.total)}。第一次比較久，之後瀏覽器會留著。`,
        { done: told.loaded / told.total },
      );
      return;
    case 'starting':
      status('engine', '下載好了，正在啟動計算的程式（約十秒）。這時候就可以先選設計檔。', { done: null });
      return;
    case 'ready':
      ready = true;
      status('engine', '計算的程式準備好了。');
      if (job) status('job', `開始算 ${job.name}…`, { done: null });
      return;
    case 'step':
      if (!job) return;
      status(
        'job',
        told.steps > 0
          ? `${job.name}：${told.doing}（${String(told.step)}／${String(told.steps)}）`
          : `${job.name}：${told.doing}…`,
        { done: told.steps > 0 ? told.step / told.steps : null },
      );
      return;
    case 'draft':
      finish(told);
      return;
    case 'failed':
      fail(told.stage, told.message);
  }
}

/** @param {'load' | 'make'} stage @param {string} message */
function fail(stage, message) {
  worker?.terminate();
  worker = null;
  ready = false;
  status('engine', texts.failure(stage, message), { problem: true });
  element('retry').hidden = false;
  element('job').hidden = true;
  busy(false);
  // 載入失敗時留著選好的檔，按「再試一次」就接著算；算到一半壞掉的不自動重來，免得一直壞在同一份
  if (stage === 'make') job = null;
}

// ── 選設計檔 ────────────────────────────────────────────────────────────────

/** @param {boolean} on */
function busy(on) {
  element('open').classList.toggle('is-busy', on);
  byId('example', HTMLButtonElement).disabled = on;
  byId('file', HTMLInputElement).disabled = on;
}

/** @param {Asked} asked @param {string} name */
function ask(asked, name) {
  if (job && worker) return;
  job = { asked, name, since: performance.now() };
  busy(true);
  element('result').hidden = true;
  element('trouble').hidden = true;
  status('job', ready ? `開始算 ${name}…` : `${name} 已經選好，執行環境載好就開始算。`, { done: null });
  if (worker) worker.postMessage(asked);
  else start();
}

/** 設計檔再大也就幾百 KB；選錯檔（影片、壓縮檔）時不要整個讀進記憶體 */
const LARGEST = 20e6;

/** @param {File} file */
async function askFile(file) {
  if (file.size > LARGEST) {
    trouble(
      `${file.name} 有 ${texts.megabytes(file.size)}，不像設計檔`,
      '設計檔的檔名結尾是 .shoe.json，通常只有幾十 KB。請確認選的是不是它。',
      [],
    );
    return;
  }
  ask({ name: file.name, data: new Uint8Array(await file.arrayBuffer()) }, file.name);
}

// ── 結果 ────────────────────────────────────────────────────────────────────

/** @typedef {import('./core.js').Finding} Finding */

/** @param {Finding} finding */
function findingItem(finding) {
  const severity = finding.severity === 'error' ? '錯誤' : '警告';
  return make('li', { className: finding.severity }, [
    make('span', { className: 'kind', text: `${severity}・${finding.where}` }),
    `：${finding.message} `,
    make('code', { text: finding.code }),
  ]);
}

/** @param {string} heading @param {string} hint @param {Node[]} items */
function trouble(heading, hint, items) {
  element('result').hidden = true;
  element('job').hidden = true;
  element('trouble-title').textContent = heading;
  element('trouble-hint').textContent = hint;
  element('trouble-list').replaceChildren(...items);
  element('trouble').hidden = false;
  element('trouble').scrollIntoView();
  element('trouble').focus({ preventScroll: true });
}

/** @type {string[]} */
let links = [];
/** @param {Uint8Array<ArrayBuffer>} data @param {string} type */
function link(data, type) {
  const url = URL.createObjectURL(new Blob([data], { type }));
  links.push(url);
  return url;
}

/** @type {import('./viewer.js').Viewer | null} */
let viewer = null;

/** @param {Extract<Told, { type: 'draft' }>} told */
function finish({ summary, files, archive }) {
  const done = job;
  job = null;
  busy(false);
  if (!done) return;
  const glb = files.get('3d/shoe.glb');
  const pdf = files.get('patterns/net.pdf');
  const bom = files.get('bom.json');
  if (summary.status !== 'made' || !glb || !pdf || !bom || !archive) {
    const broken = summary.status === 'design';
    trouble(
      summary.message,
      broken
        ? '下面每一項都寫了在哪個零件或哪條線上。錯誤改好之後再選一次檔案；警告不會擋，可以之後再看。'
        : '沒有做出成品包。',
      [
        ...summary.problems.map((text) => make('li', { className: 'error', text })),
        ...[...summary.findings]
          .sort((a, b) => a.severity.localeCompare(b.severity))
          .map((finding) => findingItem(finding)),
      ],
    );
    return;
  }
  element('job').hidden = true;
  for (const url of links.splice(0)) URL.revokeObjectURL(url);

  /** @type {texts.Bom} */
  const table = JSON.parse(new TextDecoder().decode(bom));
  const took = ((performance.now() - done.since) / 1000).toFixed(0);
  element('made').textContent =
    `${done.name} 的成品包初稿做好了，花了 ${took} 秒（含等待執行環境）。檔案在這一頁關掉之後就不在了，要留的請下載。`;
  element('result').hidden = false;
  showFindings(summary.findings);
  showBom(table);
  showFiles(done.name, { files, archive, pdf });
  void showSolid(glb, table);
  element('solid-title').scrollIntoView();
  element('solid-title').focus({ preventScroll: true });
}

/** @param {readonly Finding[]} findings */
function showFindings(findings) {
  element('findings-note').textContent =
    findings.length > 0
      ? `製成的時候看到${texts.counted(findings)}，不影響做出來，但看初稿時要知道。`
      : '沒有看到問題。';
  element('findings').replaceChildren(...findings.map((finding) => findingItem(finding)));
}

/** @param {string | null} color */
function chip(color) {
  const made = make('span', { className: 'chip' });
  if (color !== null) made.style.backgroundColor = color;
  return made;
}

/** @param {texts.Bom} bom */
function showBom(bom) {
  element('weight').textContent = texts.weight(bom);
  const head = ['名稱', '材料', '厚度（公釐）', '面積（平方公分）', '重量（公克）'];
  const body = make('tbody');
  for (const [kind, name] of texts.KINDS) {
    const rows = bom.rows.filter((row) => row.kind === kind);
    if (rows.length === 0) continue;
    const group = make('th', { text: name });
    group.setAttribute('colspan', String(head.length));
    group.setAttribute('scope', 'rowgroup');
    body.append(make('tr', { className: 'group' }, [group]));
    for (const row of rows) {
      const heading = make('th', {}, [chip(row.color), ` ${texts.title(row)}`]);
      heading.setAttribute('scope', 'row');
      body.append(
        make('tr', {}, [
          heading,
          make('td', { text: row.material ?? '—' }),
          make('td', { className: 'number', text: texts.thickness(row) }),
          make('td', { className: 'number', text: texts.number(row.area_cm2, 1) }),
          make('td', { className: 'number', text: texts.number(row.grams, 1) }),
        ]),
      );
    }
  }
  const table = element('bom');
  table.querySelector('thead')?.remove();
  table.querySelector('tbody')?.remove();
  table.append(heading(head, 2), body);

  const details = bom.rows.filter((row) => row.kind === 'detail');
  const box = element('details-title');
  box.textContent = `細節 ${String(details.length)} 筆（車線、沖孔、印刷等，還沒有做成 3D）`;
  box.parentElement?.toggleAttribute('hidden', details.length === 0);
  element('details').replaceChildren(
    heading(['名稱', '說明'], 2),
    make(
      'tbody',
      {},
      details.map((row) =>
        make('tr', {}, [make('td', { text: texts.title(row) }), make('td', { text: row.note })]),
      ),
    ),
  );
}

/** @param {string[]} names @param {number} numbersFrom 從第幾欄開始是數字 */
function heading(names, numbersFrom) {
  return make('thead', {}, [
    make(
      'tr',
      {},
      names.map((text, index) => {
        const cell = make('th', { text, className: index >= numbersFrom ? 'number' : '' });
        cell.setAttribute('scope', 'col');
        return cell;
      }),
    ),
  ]);
}

/**
 * @param {string} name
 * @param {{ files: Map<string, Uint8Array<ArrayBuffer>>, archive: Uint8Array<ArrayBuffer>,
 *   pdf: Uint8Array<ArrayBuffer> }} made
 */
function showFiles(name, { files, archive, pdf }) {
  const stem = name.replace(/(\.shoe)?\.json$/i, '');
  const opened = link(pdf, 'application/pdf');
  byId('pdf-open', HTMLAnchorElement).href = opened;
  const save = byId('pdf-save', HTMLAnchorElement);
  save.href = opened;
  save.download = `${stem}-紙版初稿-不可直接打樣.pdf`;
  const whole = byId('zip-save', HTMLAnchorElement);
  whole.href = link(archive, 'application/zip');
  whole.download = `${stem}-成品包初稿-不可直接打樣.zip`;
  whole.textContent = `下載整包（zip，${texts.size(archive.length)}）`;
  element('files').replaceChildren(
    ...[...files].sort().map(([path, data]) => make('li', { text: texts.fileLine(path, data.length) })),
  );
}

/** @param {Uint8Array<ArrayBuffer>} glb @param {texts.Bom} bom */
async function showSolid(glb, bom) {
  viewer?.dispose();
  viewer = null;
  const box = element('canvas');
  box.querySelector('.no-3d')?.remove();
  element('apart-box').hidden = true;
  const list = element('parts');
  list.replaceChildren();
  const solid = bom.rows.filter((row) => row.volume_cm3 !== null);
  for (const [kind, name] of texts.KINDS) {
    const rows = solid.filter((row) => row.kind === kind);
    if (rows.length === 0) continue;
    list.append(make('h4', { text: name }));
    for (const row of rows) {
      const input = document.createElement('input');
      input.type = 'checkbox';
      input.checked = true;
      input.value = row.source;
      list.append(make('label', {}, [input, chip(row.color), texts.title(row)]));
    }
  }
  try {
    viewer = await openViewer(box, glb);
    // 換了一份設計，從組好的樣子開始看
    byId('apart', HTMLInputElement).value = '0';
    element('apart-box').hidden = !viewer.explodes;
  } catch (error) {
    // 3D 畫不出來不影響其他結果：紙版、零件表照樣可以看，3D 檔也在整包裡
    const why = error instanceof Error ? error.message : String(error);
    const text = `這台裝置畫不出 3D（${why}）。其他結果不受影響，3D 檔在整包裡，可以用別的軟體打開。`;
    box.prepend(make('p', { className: 'no-3d', text }));
  }
}

// ── 接上畫面 ────────────────────────────────────────────────────────────────

element('example').addEventListener('click', () => {
  ask({ example: 'runner.shoe.json' }, 'runner.shoe.json');
});
byId('file', HTMLInputElement).addEventListener('change', (event) => {
  const input = /** @type {HTMLInputElement} */ (event.currentTarget);
  const file = input.files?.[0];
  if (file) void askFile(file);
  input.value = ''; // 改好同一個檔再選一次，也要算
});
element('retry').addEventListener('click', () => {
  if (job) {
    busy(true);
    status('job', `${job.name} 已經選好，執行環境載好就開始算。`, { done: null });
  }
  start();
});
for (const type of ['dragover', 'dragleave', 'drop']) {
  document.addEventListener(type, (event) => {
    if (!(event instanceof DragEvent)) return;
    event.preventDefault(); // 不然瀏覽器會離開這一頁、直接打開那個檔
    document.body.classList.toggle('is-dropping', type === 'dragover');
    const file = type === 'drop' ? event.dataTransfer?.files[0] : undefined;
    if (file && !job) void askFile(file);
  });
}
element('parts').addEventListener('change', (event) => {
  if (event.target instanceof HTMLInputElement) viewer?.show(event.target.value, event.target.checked);
});
/** @param {boolean} shown */
function showEvery(shown) {
  for (const input of element('parts').querySelectorAll('input')) {
    input.checked = shown;
    viewer?.show(input.value, shown);
  }
}
element('show-all').addEventListener('click', () => {
  showEvery(true);
});
element('hide-all').addEventListener('click', () => {
  showEvery(false);
});
for (const button of document.querySelectorAll('button[data-view]')) {
  button.addEventListener('click', () => viewer?.look(button.getAttribute('data-view') ?? ''));
}
byId('apart', HTMLInputElement).addEventListener('input', (event) => {
  const input = /** @type {HTMLInputElement} */ (event.currentTarget);
  viewer?.explode(Number(input.value) / 100);
});
for (const button of document.querySelectorAll('button[data-zoom]')) {
  button.addEventListener('click', () => viewer?.zoom(button.getAttribute('data-zoom') === 'in'));
}

start();
