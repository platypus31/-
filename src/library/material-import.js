// 材質照片與匯入材料表
import { $ } from '../ui/dom.js';
import { esc, uid } from '../core/util.js';
import { isHex } from '../core/color.js';
import { SH } from '../render/swatches.js';
import { findPantone, guessTex, lib, saveLib } from './libraries.js';
import { matLine } from '../render/sheet-layout.js';
import { S, persist } from './storage.js';
import { renderSheet } from '../ui/sheet.js';
import { matDocId, shPushMat } from './shared.js';
import { renderMatsPane } from '../ui/pane-materials.js';
import { gcImgs, readImage } from '../ui/panes-misc.js';
// 下面這些來自執行順序較後面的模組（循環相依），只能在函式裡使用
import { closeModal, openModal, toast } from '../main.js';

/* ---------- 材質照片、匯入材質表 ---------- */
$('#mlist').addEventListener('change', async (e) => {
  const inp = e.target.closest('input[data-sw]');
  if (!inp) return;
  const f = inp.files[0];
  inp.value = '';
  const m = S.mats.find((x) => x.id === inp.dataset.sw);
  if (!f || !m) return;
  try {
    const d = await readImage(f, 320, false);
    const id = 'img' + uid();
    S.imgs[id] = d;
    m.sw = id;
    gcImgs();
    renderMatsPane();
    renderSheet();
    persist();
    toast(`「${m.name || '材料'}」已套用材質照片`);
    if (SH.db && SH.write !== false && String(m.name || '').trim())
      shPushMat(m, d).then((ok) => {
        if (ok === 'nophoto') toast('照片太大沒有上傳，只同步了材料資料');
        else if (ok) toast('材質照片已分享到共用材質庫');
      });
  } catch (err) {
    toast('這個檔案讀不了，請換 PNG 或 JPG');
  }
});
$('#mlist').addEventListener('click', (e) => {
  const b = e.target.closest('[data-act="swdel"]');
  if (!b) return;
  const m = S.mats.find((x) => x.id === b.closest('.mrow').dataset.id);
  if (!m) return;
  delete m.sw;
  gcImgs();
  renderMatsPane();
  renderSheet();
  persist();
});
export function parseTable(t) {
  t = String(t || '').replace(/\r\n?/g, '\n');
  const first = t.split('\n').find((l) => l.trim()) || '';
  const dl = first.includes('\t')
    ? '\t'
    : (first.match(/;/g) || []).length > (first.match(/,/g) || []).length
      ? ';'
      : ',';
  const rows = [];
  let row = [],
    cur = '',
    q = false;
  for (let i = 0; i < t.length; i++) {
    const ch = t[i];
    if (q) {
      if (ch === '"') {
        if (t[i + 1] === '"') {
          cur += '"';
          i++;
        } else q = false;
      } else cur += ch;
      continue;
    }
    if (ch === '"' && cur === '') {
      q = true;
      continue;
    }
    if (ch === dl) {
      row.push(cur);
      cur = '';
      continue;
    }
    if (ch === '\n') {
      row.push(cur);
      rows.push(row);
      row = [];
      cur = '';
      continue;
    }
    cur += ch;
  }
  if (cur !== '' || row.length) {
    row.push(cur);
    rows.push(row);
  }
  return rows.map((r) => r.map((c) => c.trim())).filter((r) => r.some(Boolean));
}
export function rowsToMats(rows, forceHead) {
  if (!rows.length) return [];
  const H = rows[0].map((c) => c.toLowerCase()),
    find = (re) => H.findIndex((c) => c.length <= 24 && !/\d{2}-\d{3,4}|#[0-9a-f]{6}/i.test(c) && re.test(c)); // 像色號／色碼的格子不算標題
  let ix = {
    name: find(/材料|材質|品名|名稱|material|item/),
    vendor: find(/廠商|供應商|vendor|supplier/),
    code: find(/色號|pantone|tpg|tcx|code/),
    cname: find(/顏色|色名|^colou?r$|colou?r name/),
    hex: find(/hex|色碼|rgb/),
  };
  const auto = ix.name >= 0 || Object.values(ix).filter((v) => v >= 0).length >= 2,
    hasHead = forceHead === undefined ? auto : !!forceHead;
  if (!hasHead || !auto) ix = { name: 0, vendor: 1, code: 2, cname: 3, hex: -1 };
  const out = [];
  for (const r of rows.slice(hasHead ? 1 : 0, 301)) {
    const g = (k) => (ix[k] >= 0 ? String(r[ix[k]] || '').slice(0, 80) : '');
    const name = g('name');
    if (!name) continue;
    let hex = g('hex');
    if (hex && !hex.startsWith('#')) hex = '#' + hex;
    let cname = g('cname');
    const code = g('code');
    if (!isHex(hex)) {
      const hit = code ? findPantone(code) : null;
      if (hit) {
        hex = hit.hex;
        cname = cname || hit.name;
      } else hex = '';
    }
    out.push({
      name,
      vendor: g('vendor'),
      code,
      cname,
      hex: isHex(hex) ? hex.toUpperCase() : '#CCCCCC',
      tex: guessTex(name),
      matched: isHex(hex),
    });
  }
  out.hasHead = hasHead;
  out.head = hasHead ? rows[0].join('／') : '';
  return out;
}
$('#m-import').addEventListener('click', () => {
  openModal(
    '匯入材質表',
    `<p class="muted">在 Excel／Google 試算表選取表格範圍 → 複製 → 貼在下面；或選 CSV 檔。第一列可以是標題（材料、廠商、色號、顏色、HEX），沒有標題就依序當作「材料／廠商／色號／顏色」。色號查得到 Pantone 會自動帶顏色。Excel 檔（.xlsx）請直接複製貼上，或另存成 CSV。</p>
    <textarea id="mi-text" rows="8" style="width:100%" placeholder="材料&#9;廠商&#9;色號&#10;反毛皮&#9;某某皮革&#9;18-1027 TPG"></textarea>
    <div class="row" style="margin:6px 0"><label class="btn small filebtn">選擇 CSV 檔<input type="file" id="mi-file" accept=".csv,.tsv,.txt,text/csv"></label></div>
    <label class="row" style="gap:6px;font-size:13px"><input type="checkbox" id="mi-head"> 第一列是標題（自動判斷，不對可以改）</label>
    <div id="mi-prev" class="muted"></div>
    <div class="row" style="gap:8px;margin-top:8px"><button class="btn primary" id="mi-sheet" disabled>加入這張設計稿</button><button class="btn" id="mi-lib" disabled>存進廠商材質庫</button></div>`,
  );
  let parsed = [],
    headSet;
  const prev = () => {
    parsed = rowsToMats(parseTable($('#mi-text').value), headSet);
    $('#mi-head').checked = !!parsed.hasHead;
    const n = parsed.length,
      hit = parsed.filter((x) => x.matched).length;
    $('#mi-prev').innerHTML = n
      ? `${parsed.hasHead ? `第 1 列當作標題略過：「${esc(parsed.head)}」。` : '沒有標題列，每一列都是材料。'}讀到 ${n} 筆（${hit} 筆有顏色）：<table style="width:100%;font-size:12px;margin-top:4px">${parsed
          .slice(0, 8)
          .map(
            (x) =>
              `<tr><td><i style="display:inline-block;width:12px;height:12px;border-radius:3px;background:${x.hex}"></i> ${esc(x.name)}</td><td>${esc(x.vendor)}</td><td>${esc(x.code)}</td><td>${esc(x.cname)}</td></tr>`,
          )
          .join('')}</table>${n > 8 ? `<p>…還有 ${n - 8} 筆</p>` : ''}`
      : '還沒有讀到資料。';
    $('#mi-sheet').disabled = $('#mi-lib').disabled = !n;
  };
  $('#mi-text').oninput = () => {
    headSet = undefined;
    prev();
  };
  $('#mi-head').onchange = (e) => {
    headSet = e.target.checked;
    prev();
  };
  $('#mi-file').onchange = (e) => {
    const f = e.target.files[0];
    e.target.value = '';
    if (!f) return;
    if (/\.xlsx?$/i.test(f.name)) {
      toast('Excel 檔請直接複製表格貼上，或另存成 CSV');
      return;
    }
    const fr = new FileReader();
    fr.onload = () => {
      const buf = new Uint8Array(fr.result);
      let t;
      try {
        t = new TextDecoder('utf-8', { fatal: true }).decode(buf);
      } catch (err) {
        try {
          t = new TextDecoder('big5').decode(buf);
        } catch (e2) {
          t = '';
        }
      }
      $('#mi-text').value = t.replace(/^\uFEFF/, '');
      headSet = undefined;
      prev();
    };
    fr.readAsArrayBuffer(f);
  }; // Windows Excel 存的 CSV 多半是 Big5
  $('#mi-sheet').onclick = () => {
    for (const x of parsed)
      S.mats.push({
        id: uid(),
        name: x.name,
        vendor: x.vendor,
        code: x.code,
        cname: x.cname,
        hex: x.hex,
        tex: x.tex,
      });
    closeModal();
    renderMatsPane();
    renderSheet();
    persist();
    toast(`已加入 ${parsed.length} 個材料，記得指定用在哪個部位`);
  };
  $('#mi-lib').onclick = () => {
    let n = 0;
    for (const x of parsed) {
      const m = { name: x.name, vendor: x.vendor, code: x.code, cname: x.cname, hex: x.hex, tex: x.tex };
      if (!lib.mats.some((y) => matLine(y) === matLine(m))) {
        lib.mats.push(m);
        n++;
      }
    }
    saveLib();
    closeModal();
    renderMatsPane();
    toast(`已存進廠商材質庫 ${n} 筆（重複的略過）`);
    if (SH.db && SH.write !== false)
      (async () => {
        let k = 0;
        for (const x of parsed) if (!SH.mats.has(matDocId(x)) && (await shPushMat(x, ''))) k++;
        if (k) toast(`已同步 ${k} 筆到共用材質庫`);
      })();
  };
});
