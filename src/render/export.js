// 匯出與檔案
import { $ } from '../ui/dom.js';
import { clone, esc, uid } from '../core/util.js';
import { isHex } from '../core/color.js';
import { set_AIFLAT } from './swatches.js';
import { CATS } from '../core/data.js';
import { guessTex, lib, saveLib } from '../library/libraries.js';
import { sideSVG } from './views.js';
import { buildSheet, colorFn, matLine } from './sheet-layout.js';
import { S, idb, lsSet, newSheet, normalize, persist, set_S } from '../library/storage.js';
import { renderPane } from '../ui/pane-style.js';
import { TRECIPE } from '../ui/trends.js';
import { BRANDS } from '../ui/brand-elements.js';
import { cleanUserEl, cleanYearShoe } from '../ui/year-shoes.js';
import { set_curMatId } from '../ui/pane-materials.js';
// 下面這些來自執行順序較後面的模組（循環相依），只能在函式裡使用
import { closeModal, openModal, renderAll, toast } from '../main.js';

/* ---------- export / files ---------- */
export const dlP =
  window.claude && typeof window.claude.use === 'function'
    ? window.claude.use('downloads').catch(() => null)
    : Promise.resolve(null);
export async function saveFile(filename, data) {
  const dl = await Promise.race([dlP, new Promise((r) => setTimeout(() => r(null), 1500))]);
  if (dl) {
    try {
      await dl.save({ filename, data });
      toast('已存檔');
      return true;
    } catch (e) {
      if (e && e.code === 'declined') {
        toast('已取消存檔');
        return true;
      }
    }
  }
  let top = false;
  try {
    top = window.top === window;
  } catch (e) {}
  if (top) {
    const blob = data instanceof Blob ? data : new Blob([data], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
    return true;
  }
  return false;
}
export function fileBase() {
  const h = S.header;
  return (
    [h.code, h.season]
      .map((x) => String(x || '').trim())
      .filter(Boolean)
      .join('_') || 'design-sheet'
  ).replace(/[\\/:*?"<>|\s]+/g, '-');
}
$('#b-png').addEventListener('click', async (e) => {
  const btn = e.currentTarget;
  btn.disabled = true;
  try {
    const img = new Image();
    img.src =
      'data:image/svg+xml;charset=utf-8,' +
      encodeURIComponent(buildSheet(S, { embed: true, w: 2800, h: 1980 }));
    await img.decode();
    const c = document.createElement('canvas');
    c.width = 2800;
    c.height = 1980;
    const g = c.getContext('2d');
    g.fillStyle = '#fff';
    g.fillRect(0, 0, 2800, 1980);
    g.drawImage(img, 0, 0, 2800, 1980);
    const blob = await new Promise((r) => c.toBlob(r, 'image/png'));
    const ok = await saveFile(fileBase() + '.png', blob);
    if (!ok)
      openModal(
        '輸出 PNG',
        `<p class="muted">手機請長按圖片、電腦請按右鍵，選「儲存圖片」。</p><img class="outimg" src="${c.toDataURL('image/png')}" alt="設計稿">`,
      );
  } catch (err) {
    toast('這個瀏覽器沒辦法產生圖片，請改用截圖');
  } finally {
    btn.disabled = false;
  }
});
$('#b-svg').addEventListener('click', async () => {
  const svg = '<?xml version="1.0" encoding="UTF-8"?>\n' + buildSheet(S, { embed: true, w: 1400, h: 990 });
  const ok = await saveFile(fileBase() + '.svg', new Blob([svg], { type: 'image/svg+xml' }));
  if (!ok)
    openModal(
      '輸出 SVG',
      `<p class="muted">這個畫面不能直接下載。請全選下面的文字，貼到文字編輯器存成 .svg 檔，再用 Illustrator 開啟。</p><textarea rows="12" readonly>${esc(svg)}</textarea>`,
    );
});
$('#b-svg-ai').addEventListener('click', async () => {
  let svg;
  set_AIFLAT(true);
  try {
    svg = '<?xml version="1.0" encoding="UTF-8"?>\n' + buildSheet(S, { embed: true, w: 1400, h: 990 });
  } finally {
    set_AIFLAT(false);
  }
  const ok = await saveFile(fileBase() + '_Illustrator.svg', new Blob([svg], { type: 'image/svg+xml' }));
  if (!ok)
    openModal(
      '輸出 SVG（Illustrator 填材質用）',
      `<p class="muted">這個畫面不能直接下載。請全選下面的文字，貼到文字編輯器存成 .svg 檔，再用 Illustrator 開啟。</p><textarea rows="12" readonly>${esc(svg)}</textarea>`,
    );
});
$('#b-backup').addEventListener('click', async () => {
  const sheets = await idb.all().catch(() => [S]);
  const data = JSON.stringify({
    kind: 'shoe-sheet-bench',
    version: 1,
    exported: new Date().toISOString(),
    sheets: sheets.length ? sheets : [S],
    lib,
  });
  const ok = await saveFile(`鞋款設計稿備份-${new Date().toISOString().slice(0, 10)}.json`, data);
  if (!ok)
    openModal(
      '備份專案檔',
      `<p class="muted">這個畫面不能直接下載，請全選下面的文字，貼到記事本存成 .json 檔。</p><textarea rows="12" readonly>${esc(data)}</textarea>`,
    );
});
$('#f-import').addEventListener('change', async (e) => {
  const f = e.target.files[0];
  e.target.value = '';
  if (!f) return;
  try {
    const d = JSON.parse(await f.text());
    if (d.kind !== 'shoe-sheet-bench') throw 0;
    let n = 0;
    for (const raw of d.sheets || []) {
      const s = normalize(raw);
      if (!s) continue;
      s.id = 's' + Date.now().toString(36) + uid();
      await idb.put(s);
      n++;
    }
    let np = 0,
      nm = 0,
      nd = 0;
    if (d.lib) {
      for (const x of d.lib.pantone || [])
        if (x && x.code && isHex(x.hex) && !lib.pantone.some((y) => y.code === x.code && y.sfx === x.sfx)) {
          lib.pantone.push({ code: x.code, sfx: x.sfx || '', name: x.name || '', hex: x.hex.toUpperCase() });
          np++;
        }
      for (const x of d.lib.mats || [])
        if (x && x.name && !lib.mats.some((y) => matLine(y) === matLine(x))) {
          lib.mats.push({
            name: x.name,
            vendor: x.vendor || '',
            code: x.code || '',
            cname: x.cname || '',
            hex: isHex(x.hex) ? x.hex : '#CCCCCC',
            tex: x.tex || guessTex(x.name),
          });
          nm++;
        }
    }
    for (const x of d.details || [])
      if (x && x.name && !lib.details.some((y) => y.name === x.name)) {
        lib.details.push({ name: x.name, desc: x.desc || '' });
        nd++;
      }
    if (d.lib) {
      for (const x0 of Array.isArray(d.lib.userEls) ? d.lib.userEls : []) {
        const x = cleanUserEl(x0);
        if (x && !lib.userEls.some((y) => y.id === x.id) && !BRANDS.some((b) => b.id === x.id)) {
          lib.userEls.push(x);
          BRANDS.push(x);
          if (x.recipe) TRECIPE[x.id] = x.recipe;
        }
      }
      for (const y0 of Array.isArray(d.lib.yearShoes) ? d.lib.yearShoes : []) {
        const y = cleanYearShoe(y0);
        if (
          !y ||
          lib.yearShoes.some(
            (z) => z.uid === y.uid || (y.els.length && y.els.every((id) => z.els.includes(id))),
          )
        )
          continue;
        let c = y.code,
          k = 2;
        while (lib.yearShoes.some((z) => z.code === c)) c = `${y.code}-${k++}`;
        y.code = c;
        lib.yearShoes.push(y);
      }
    }
    saveLib();
    toast(`已匯入：設計稿 ${n} 張、材料 ${nm} 筆、色號 ${np} 個、工藝 ${nd} 項`);
    if (n) showList();
    else renderPane();
  } catch (err) {
    toast('這不是製鞋匠的備份檔');
  }
});
$('#b-new').addEventListener('click', () => {
  set_S(newSheet(S ? S.style.cat : 'trail'));
  set_curMatId(S.mats[0].id);
  renderAll();
  persist();
  toast('已開新設計稿');
});
export async function showList() {
  const all = (await idb.all().catch(() => []))
    .map(normalize)
    .filter(Boolean)
    .sort((a, b) => b.updated - a.updated);
  openModal(
    '我的設計稿',
    all.length
      ? `<div class="slist">${all
          .map((s) => {
            const C = CATS[s.style.cat];
            return `<div class="sitem${s.id === S.id ? ' cur' : ''}" data-sid="${s.id}"><div class="th"><svg viewBox="0 -40 600 350">${sideSVG(s.style, colorFn(s), 'L' + s.id.slice(-5), true)}</svg></div><div class="b"><strong>${esc(s.header.code || '未編號')}</strong><span>${esc(s.header.season || '')} · ${C.g} ${esc(C.n)}</span><span class="muted">${new Date(s.updated).toLocaleString('zh-TW', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' })}</span></div><div class="a"><button class="btn small" data-sa="open">開啟</button><button class="btn small ghost" data-sa="dup">複製</button><button class="btn small ghost" data-sa="del">刪除</button></div></div>`;
          })
          .join('')}</div>`
      : '<p class="muted">還沒有存過的設計稿。</p>',
  );
  $('#m-body').onclick = async (ev) => {
    const b = ev.target.closest('[data-sa]');
    if (!b) return;
    const id = b.closest('[data-sid]').dataset.sid,
      s = all.find((x) => x.id === id);
    if (!s) return;
    if (b.dataset.sa === 'open') {
      set_S(s);
      set_curMatId(S.mats[0] && S.mats[0].id);
      lsSet('shoe-sheet-cur', S.id);
      closeModal();
      renderAll();
      toast(`已開啟 ${S.header.code || '設計稿'}`);
    }
    if (b.dataset.sa === 'dup') {
      const c = clone(s);
      c.id = 's' + Date.now().toString(36) + uid();
      c.updated = Date.now();
      c.header.code = (c.header.code || '') + '-複製';
      await idb.put(c);
      showList();
    }
    if (b.dataset.sa === 'del') {
      if (!b.dataset.armed) {
        b.dataset.armed = '1';
        b.textContent = '確定刪除？';
        b.classList.add('danger');
        return;
      }
      await idb.del(id);
      if (id === S.id) {
        set_S(newSheet(S.style.cat));
        persist();
        renderAll();
      }
      showList();
    }
  };
}
$('#b-list').addEventListener('click', showList);
