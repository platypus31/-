// 畫面上的字怎麼寫。都是純函式：資料進、文字出，不碰畫面。
// 數字照核心給的寫，只排版、不重算；沒有的寫「—」，不寫 0。

/**
 * 零件表（bom.json）的一列裡用得到的欄位。
 *
 * @typedef {object} Row
 * @property {'part' | 'inner' | 'sole' | 'lace' | 'detail'} kind
 * @property {string | null} label
 * @property {string} source
 * @property {string} name
 * @property {string | null} material
 * @property {string | null} color
 * @property {number | null} thickness
 * @property {boolean} thickness_assumed
 * @property {number | null} padding
 * @property {number | null} area_cm2
 * @property {number | null} volume_cm3
 * @property {number | null} length_mm
 * @property {number | null} count
 * @property {number | null} grams
 * @property {string} note
 *
 * @typedef {{ grams_known: number, grams_missing: string[], rows: Row[] }} Bom
 */

/** 零件表的分組，照這個順序列 */
export const KINDS = /** @type {const} */ ([
  ['part', '鞋面零件'],
  ['inner', '夾層（成品看不到）'],
  ['sole', '鞋底'],
  ['lace', '鞋帶'],
]);

/** @param {number} bytes */
export const megabytes = (bytes) => `${(bytes / 1e6).toFixed(1)} MB`;

/** @param {number} bytes */
export const size = (bytes) => (bytes < 1e6 ? `${String(Math.ceil(bytes / 1000))} KB` : megabytes(bytes));

/** @param {Row} row */
export const title = (row) => (row.label === null ? row.name : `${row.label} ${row.name}`);

/** @param {number | null} value @param {number} decimals */
export const number = (value, decimals) => (value === null ? '—' : value.toFixed(decimals));

/** @param {Row} row 厚度；暫定的與另外墊了泡棉的要看得出來 */
export function thickness(row) {
  if (row.thickness === null) return '—';
  const notes = [
    ...(row.thickness_assumed ? ['暫定'] : []),
    ...(row.padding === null ? [] : [`另墊泡棉最厚 ${String(row.padding)}`]),
  ];
  return `${String(row.thickness)}${notes.length > 0 ? `（${notes.join('；')}）` : ''}`;
}

/** @param {Row} row 細節量到的數字：車線多長、孔有幾個。沒有量到的（做不出來的、花樣）寫「—」 */
export function measured(row) {
  if (row.length_mm !== null) return `長 ${row.length_mm.toFixed(1)} 公釐`;
  return row.count === null ? '—' : `${String(row.count)} 個`;
}

/** @param {Row} row 在 3D 裡看得到的一項：有體積的零件，以及鞋帶（只有做得出來的才有長度） */
export const inSolid = (row) => row.volume_cm3 !== null || (row.kind === 'lace' && row.length_mm !== null);

/**
 * 3D 檔的一個節點跟著哪一項顯示或隱藏：細節跟著它所在的零件，其他的是自己。
 *
 * @param {Record<string, unknown>} extras
 * @returns {string | null}
 */
export function owner(extras) {
  if (extras['kind'] === 'detail') return `parts.${String(extras['part'])}`;
  return typeof extras['source'] === 'string' ? extras['source'] : null;
}

/** @param {Bom} bom 總重量，以及哪幾樣沒有算進去 */
export function weight(bom) {
  const names = bom.rows.filter((row) => bom.grams_missing.includes(row.source)).map(title);
  const missing = names.length > 0 ? `不含沒有寫密度的「${names.join('、')}」，` : '';
  return `估計約 ${String(bom.grams_known)} 公克（一隻腳）。${missing}車線、鞋眼與鞋帶也還沒有算。`;
}

/** @param {readonly { severity: string }[]} findings */
export function counted(findings) {
  const errors = findings.filter((finding) => finding.severity === 'error').length;
  const warnings = findings.length - errors;
  return [
    ...(errors > 0 ? [`錯誤 ${String(errors)} 個`] : []),
    ...(warnings > 0 ? [`警告 ${String(warnings)} 個`] : []),
  ].join('、');
}

/**
 * 執行環境的錯誤換成看得懂的說明。原本的訊息留在後面，回報問題時用得到。
 *
 * @param {'load' | 'make'} stage
 * @param {string} message
 */
export function failure(stage, message) {
  // Python 的錯誤是一長串追蹤訊息，最後一行才是原因
  const last = message.trim().split('\n').pop() ?? '';
  const why = last.length > 300 ? `${last.slice(0, 300)}…` : last;
  if (/out of memory|MemoryError|allocat|memory access out of bounds/i.test(message)) {
    return `記憶體不夠，算不下去。請關掉其他分頁或程式再試一次（${why}）`;
  }
  return stage === 'load'
    ? `執行環境載入失敗，現在不能算：${why}`
    : `計算的程式出了意外，這不是設計檔的問題：${why}`;
}

/** 成品包的每個檔是什麼。沒有列到的只寫檔名 */
const ABOUT = new Map([
  ['README.txt', '給第一次拿到的人看的說明'],
  ['patterns/net.pdf', '紙版，一片一頁，1:1'],
  ['patterns/net-r2010.dxf', '紙版，DXF'],
  ['patterns/net-r12.dxf', '同一份紙版的舊版 DXF'],
  ['3d/shoe.glb', '組好的鞋，3D 檢視軟體打得開'],
  ['bom.csv', '零件表，用試算表打開'],
  ['bom.json', '零件表，給程式讀的'],
  ['flatten-report.json', '每一片攤平時變形了多少'],
  ['findings.json', '製成時看到的問題與暫定值'],
  ['manifest.json', '用的是哪一份設計、鞋楦、鞋底，以及每個檔的指紋'],
]);

/** @param {string} name @param {number} bytes */
export const fileLine = (name, bytes) => {
  const about = ABOUT.get(name);
  return `${name}（${size(bytes)}）${about === undefined ? '' : `：${about}`}`;
};
