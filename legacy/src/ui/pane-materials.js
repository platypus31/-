// 材料面板
import { $ } from './dom.js';
import { esc, uid } from '../core/util.js';
import { isHex } from '../core/color.js';
import { SH, swOk } from '../render/swatches.js';
import { partName, partsOf } from '../core/data.js';
import { TEXN, findPantone, guessTex, lib, saveLib } from '../library/libraries.js';
import { imgURL, matLine } from '../render/sheet-layout.js';
import { S, persist } from '../library/storage.js';
import { renderSheet } from './sheet.js';
import { matKey, shPushMat, shWrite } from '../library/shared.js';
// 下面這些來自執行順序較後面的模組（循環相依），只能在函式裡使用
import { toast } from '../main.js';

/* materials pane */
export let curMatId = null;
export function numLabel(i) {
  return String(i + 1);
}
export function renderMatsPane() {
  const parts = partsOf(S.style);
  $('#mlist').innerHTML =
    S.mats
      .map(
        (m, i) =>
          `<div class="mrow" data-id="${m.id}"><span class="num">${numLabel(i)}</span><button class="cchip" data-act="color" style="background:${isHex(m.hex) ? m.hex : '#ddd'}${swOk(S, m) ? ` url('${imgURL(S, m.sw)}') center/cover` : ''}" aria-label="調整第 ${i + 1} 個材料的顏色"></button><div class="mfields"><input data-f="name" value="${esc(m.name)}" placeholder="材料，例 反毛皮" aria-label="材料"><input data-f="vendor" value="${esc(m.vendor)}" placeholder="廠商" aria-label="廠商"><input data-f="code" value="${esc(m.code || '')}" placeholder="色號，例 18-1027 TPG" aria-label="Pantone 色號"><select data-f="tex" aria-label="材質紋理">${Object.entries(
            TEXN,
          )
            .map(
              ([k, v]) =>
                `<option value="${k}"${(m.tex || guessTex(m.name)) === k ? ' selected' : ''}>紋理：${v}</option>`,
            )
            .join(
              '',
            )}</select></div><div class="mact"><button class="btn small ghost" data-act="up" aria-label="上移">上移</button><button class="btn small ghost" data-act="down" aria-label="下移">下移</button><label class="btn small ghost filebtn">${swOk(S, m) ? '換材質照片' : '材質照片'}<input type="file" accept="image/*" data-sw="${m.id}"></label>${swOk(S, m) ? '<button class="btn small ghost" data-act="swdel">移除照片</button>' : ''}<button class="btn small ghost" data-act="tolib">存進材質庫</button><button class="btn small ghost" data-act="del">刪除</button></div></div>`,
      )
      .join('') || '<p class="muted">還沒有材料。</p>';
  const opts = S.mats
    .map((m, i) => `<option value="${m.id}">${i + 1}．${esc(m.name || '未命名')}</option>`)
    .join('');
  $('#assign').innerHTML = parts
    .map(
      (p) =>
        `<tr><td>${partName(S.style, p)}</td><td><select data-part="${p}" aria-label="${partName(S.style, p)}用的材料"><option value="">（未指定）</option>${opts}</select></td></tr>`,
    )
    .join('');
  parts.forEach((p) => {
    const el = $(`#assign select[data-part="${p}"]`);
    if (el) el.value = S.assign[p] || '';
  });
  const shm = [...SH.mats.values()].sort((a, b) => b.ts - a.ts),
    shk = new Set(shm.map((m) => matKey(m)));
  $('#m-fromlib').innerHTML =
    `<option value="">從材質庫加入…</option>` +
    shm
      .map((m) => `<option value="sh:${m.id}">【共用】${m.sw ? '📷 ' : ''}${esc(matLine(m))}</option>`)
      .join('') +
    lib.mats
      .map((m, i) => (shk.has(matKey(m)) ? '' : `<option value="${i}">${esc(matLine(m))}</option>`))
      .join('');
  $('#mlib').innerHTML =
    (shm.length
      ? `<p class="muted" style="margin:4px 0">共用材質庫（${shm.length}）</p>` +
        shm
          .map(
            (m) =>
              `<div class="kitem"><span style="display:flex;align-items:center;gap:6px"><i style="display:inline-block;width:22px;height:22px;border-radius:4px;background:${m.hex}${m.sw ? ` url('${m.sw}') center/cover` : ''};box-shadow:inset 0 0 0 1px rgba(0,0,0,.15)"></i>${esc(matLine(m))} <span class="tbadge">共用</span></span>${SH.write === false ? '' : `<button class="btn small ghost" data-shmdel="${m.id}">移除</button>`}</div>`,
          )
          .join('') +
        '<p class="muted" style="margin:8px 0 4px">這台裝置的材質庫</p>'
      : '') +
    (lib.mats.length
      ? lib.mats
          .map(
            (m, i) =>
              `<div class="kitem"><span><i class="dot" style="display:inline-block;width:12px;height:12px;border-radius:3px;background:${isHex(m.hex) ? m.hex : '#ddd'};margin-right:6px"></i>${esc(matLine(m))}</span><button class="btn small ghost" data-libdel="${i}">移除</button></div>`,
          )
          .join('')
      : '<p class="muted">還沒有存材料。把常用的「材料／廠商／色號」按「存進材質庫」，之後每張稿都能直接加入。</p>');
}
$('#mlist').addEventListener('change', (e) => {
  const sl = e.target.closest('select[data-f="tex"]');
  if (!sl) return;
  const m = S.mats.find((x) => x.id === sl.closest('.mrow').dataset.id);
  if (m) {
    m.tex = sl.value;
    renderSheet();
    persist();
  }
});
$('#mlist').addEventListener('input', (e) => {
  if (e.target.tagName === 'SELECT') return;
  const inp = e.target.closest('[data-f]');
  if (!inp) return;
  const m = S.mats.find((x) => x.id === inp.closest('.mrow').dataset.id);
  if (!m) return;
  m[inp.dataset.f] = inp.value;
  if (inp.dataset.f === 'code') {
    const hit = findPantone(inp.value);
    if (hit) {
      m.hex = hit.hex;
      m.cname = hit.name;
      inp.closest('.mrow').querySelector('.cchip').style.background = hit.hex;
    }
  }
  renderSheet();
  persist();
});
$('#mlist').addEventListener('click', (e) => {
  const b = e.target.closest('[data-act]');
  if (!b) return;
  const id = b.closest('.mrow').dataset.id,
    i = S.mats.findIndex((x) => x.id === id),
    m = S.mats[i];
  const a = b.dataset.act;
  if (a === 'color') {
    curMatId = id;
    $('#ptabs [data-tab="color"]').click();
    return;
  }
  if (a === 'up' && i > 0) {
    S.mats.splice(i, 1);
    S.mats.splice(i - 1, 0, m);
  }
  if (a === 'down' && i < S.mats.length - 1) {
    S.mats.splice(i, 1);
    S.mats.splice(i + 1, 0, m);
  }
  if (a === 'tolib') {
    const ix = lib.mats.findIndex((x) => x.name === m.name && x.vendor === m.vendor && x.code === m.code);
    const e2 = { name: m.name, vendor: m.vendor, code: m.code, cname: m.cname, hex: m.hex, tex: m.tex };
    if (ix >= 0) lib.mats[ix] = e2;
    else lib.mats.unshift(e2);
    saveLib();
    toast('已存進廠商材質庫');
    if (SH.db && SH.write !== false)
      shPushMat(m, swOk(S, m) ? S.imgs[m.sw] : undefined).then((ok) => {
        if (ok === 'nophoto') toast('照片太大沒有上傳，只同步了材料資料');
        else if (ok) toast('已同步到共用材質庫');
      });
  }
  if (a === 'del') {
    if (b.dataset.armed) {
      S.mats.splice(i, 1);
      for (const p in S.assign) if (S.assign[p] === id) delete S.assign[p];
      S.markers = S.markers.filter((k) => !(k.kind === 'mat' && k.mat === id));
      toast('已刪除材料');
    } else {
      b.dataset.armed = '1';
      b.textContent = '確定刪除？';
      b.classList.add('danger');
      setTimeout(() => {
        if (b.isConnected) {
          delete b.dataset.armed;
          b.textContent = '刪除';
          b.classList.remove('danger');
        }
      }, 3000);
      return;
    }
  }
  renderMatsPane();
  renderSheet();
  persist();
});
$('#assign').addEventListener('change', (e) => {
  const s = e.target.closest('select[data-part]');
  if (!s) return;
  if (s.value) S.assign[s.dataset.part] = s.value;
  else delete S.assign[s.dataset.part];
  renderSheet();
  persist();
});
$('#m-add').addEventListener('click', () => {
  const m = { id: uid(), name: '', vendor: '', code: '', cname: '', hex: '#CCCCCC', tex: 'leather' };
  S.mats.push(m);
  renderMatsPane();
  renderSheet();
  persist();
  const r = $(`#mlist .mrow[data-id="${m.id}"] input`);
  if (r) r.focus();
});
$('#m-fromlib').addEventListener('change', (e) => {
  const v = e.target.value;
  if (v === '') return;
  if (v.startsWith('sh:')) {
    const x = SH.mats.get(v.slice(3));
    if (x) {
      const m = {
        id: uid(),
        name: x.name,
        vendor: x.vendor,
        code: x.code,
        cname: x.cname,
        hex: x.hex,
        tex: x.tex,
      };
      if (x.sw) {
        const iid = 'img' + uid();
        S.imgs[iid] = x.sw;
        m.sw = iid;
      }
      S.mats.push(m);
      renderMatsPane();
      renderSheet();
      persist();
      toast(x.sw ? '已加入（含材質照片），記得在下方指定用在哪個部位' : '已加入，記得在下方指定用在哪個部位');
    }
    e.target.value = '';
    return;
  }
  const x = lib.mats[+v];
  if (x) {
    S.mats.push({
      id: uid(),
      name: x.name,
      vendor: x.vendor,
      code: x.code,
      cname: x.cname,
      hex: x.hex,
      tex: x.tex || guessTex(x.name),
    });
    renderMatsPane();
    renderSheet();
    persist();
    toast('已加入，記得在下方指定用在哪個部位');
  }
  e.target.value = '';
});
$('#mlib').addEventListener('click', async (e) => {
  const sd = e.target.closest('[data-shmdel]');
  if (sd) {
    if (!sd.dataset.armed) {
      sd.dataset.armed = '1';
      sd.textContent = '確定移除？';
      sd.classList.add('danger');
      setTimeout(() => {
        if (sd.isConnected && !sd.disabled) {
          delete sd.dataset.armed;
          sd.textContent = '移除';
          sd.classList.remove('danger');
        }
      }, 3000);
      return;
    }
    sd.disabled = true;
    if (await shWrite(() => SH.db.collection('mats').doc(sd.dataset.shmdel).delete()))
      toast('已從共用材質庫移除');
    else renderMatsPane();
    return;
  }
  const b = e.target.closest('[data-libdel]');
  if (!b) return;
  lib.mats.splice(+b.dataset.libdel, 1);
  saveLib();
  renderMatsPane();
});

export function set_curMatId(v) {
  return (curMatId = v);
}
