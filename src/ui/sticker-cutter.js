// 元件圖裁切
import { $, $$ } from './dom.js';
import { cl, esc, f1, uid } from '../core/util.js';
import { SH } from '../render/swatches.js';
import { geo } from '../core/geometry.js';
import { VIEWS, renderPlaced, selPl, set_selPl } from '../render/sheet-layout.js';
import { S, persist, stk } from '../library/storage.js';
import { renderSheet } from './sheet.js';
// 下面這些來自執行順序較後面的模組（循環相依），只能在函式裡使用
import { gcImgs, renderSyncBar, shPushStk, shWrite, toast, updStkPend } from '../main.js';

/* sticker cutter */
export let cut = null,
  cutMode = 'box',
  cutBox = null,
  cutKeep = [],
  cutDrop = [],
  boxDrag = null;
export function loadCut(url) {
  const im = new Image();
  im.onload = () => {
    const k = Math.min(1, 1600 / Math.max(im.width, im.height)),
      w = Math.round(im.width * k),
      h = Math.round(im.height * k),
      c = document.createElement('canvas');
    c.width = w;
    c.height = h;
    const g = c.getContext('2d');
    g.drawImage(im, 0, 0, w, h);
    cut = { w, h, data: g.getImageData(0, 0, w, h), src: c };
    cutBox = null;
    cutKeep = [];
    cutDrop = [];
    setCutMode('box');
    drawCut();
  };
  im.src = url;
}
export function drawCut() {
  const cv = $('#cut-cv');
  if (!cut) {
    cv.style.display = 'none';
    $('#cut-prev-box').style.display = 'none';
    return;
  }
  cv.style.display = 'block';
  cv.width = Math.min(900, cut.w);
  cv.height = Math.round((cv.width * cut.h) / cut.w);
  const g = cv.getContext('2d'),
    k = cv.width / cut.w;
  g.drawImage(cut.src, 0, 0, cv.width, cv.height);
  if (cutBox) {
    const b = normBox(cutBox);
    g.fillStyle = 'rgba(0,0,0,.35)';
    g.fillRect(0, 0, cv.width, b.y0 * k);
    g.fillRect(0, b.y1 * k, cv.width, cv.height - b.y1 * k);
    g.fillRect(0, b.y0 * k, b.x0 * k, (b.y1 - b.y0) * k);
    g.fillRect(b.x1 * k, b.y0 * k, cv.width - b.x1 * k, (b.y1 - b.y0) * k);
    g.strokeStyle = '#2446D8';
    g.lineWidth = 2;
    g.setLineDash([6, 4]);
    g.strokeRect(b.x0 * k, b.y0 * k, (b.x1 - b.x0) * k, (b.y1 - b.y0) * k);
    g.setLineDash([]);
  }
  const chips = (arr, lab) =>
    arr.length
      ? `${lab}：${arr.map((c) => `<span style="display:inline-block;width:14px;height:14px;border-radius:3px;background:rgb(${c.join(',')});vertical-align:-2px;box-shadow:inset 0 0 0 1px rgba(0,0,0,.25)"></span>`).join(' ')}`
      : '';
  $('#cut-hint').innerHTML =
    cutMode === 'box'
      ? '在圖上拖曳框出要剪的範圍（不框就用整張）。'
      : (cutMode === 'keep'
          ? '點圖上要留下的顏色，可以點多個（例如繩子的黑和黃）。'
          : '點圖上要去掉的顏色，可以點多個（例如背景或鞋面）。') +
        '<br>' +
        [chips(cutKeep, '保留'), chips(cutDrop, '去掉')].filter(Boolean).join('　');
  renderCutPreview();
}
export function normBox(b) {
  return {
    x0: Math.max(0, Math.min(b.x0, b.x1)),
    y0: Math.max(0, Math.min(b.y0, b.y1)),
    x1: Math.min(cut.w, Math.max(b.x0, b.x1)),
    y1: Math.min(cut.h, Math.max(b.y0, b.y1)),
  };
}
export function cutCanvas() {
  if (!cut) return null;
  const b = cutBox ? normBox(cutBox) : { x0: 0, y0: 0, x1: cut.w, y1: cut.h };
  const w = Math.round(b.x1 - b.x0),
    h = Math.round(b.y1 - b.y0);
  if (!(w >= 4 && h >= 4)) return null;
  const tol = +$('#cut-tol').value,
    src = cut.data.data,
    out = new ImageData(w, h),
    o = out.data;
  let mx0 = w,
    my0 = h,
    mx1 = -1,
    my1 = -1;
  const dmin = (r, g, bb, arr) => {
    let m = 1e9;
    for (const c of arr) {
      const d = Math.sqrt((r - c[0]) ** 2 + (g - c[1]) ** 2 + (bb - c[2]) ** 2);
      if (d < m) m = d;
    }
    return m;
  };
  for (let y = 0; y < h; y++)
    for (let x = 0; x < w; x++) {
      const si = ((y + Math.round(b.y0)) * cut.w + (x + Math.round(b.x0))) * 4,
        r = src[si],
        g = src[si + 1],
        bb = src[si + 2];
      let a = 1;
      if (cutKeep.length) {
        const d = dmin(r, g, bb, cutKeep);
        a = d < tol ? 1 : d < tol * 1.5 ? 1 - (d - tol) / (tol * 0.5) : 0;
      }
      if (cutDrop.length && a > 0) {
        const d = dmin(r, g, bb, cutDrop);
        a *= d < tol ? 0 : d < tol * 1.5 ? (d - tol) / (tol * 0.5) : 1;
      }
      const oi = (y * w + x) * 4;
      o[oi] = r;
      o[oi + 1] = g;
      o[oi + 2] = bb;
      o[oi + 3] = Math.round(a * 255);
      if (a > 0.1) {
        if (x < mx0) mx0 = x;
        if (y < my0) my0 = y;
        if (x > mx1) mx1 = x;
        if (y > my1) my1 = y;
      }
    }
  if (mx1 < 0) return null;
  const full = document.createElement('canvas');
  full.width = w;
  full.height = h;
  full.getContext('2d').putImageData(out, 0, 0);
  const pw = mx1 - mx0 + 5,
    ph = my1 - my0 + 5,
    c = document.createElement('canvas');
  c.width = pw;
  c.height = ph;
  c.getContext('2d').drawImage(full, mx0 - 2, my0 - 2, pw, ph, 0, 0, pw, ph);
  return c;
}
export let cutT = 0;
export function renderCutPreview() {
  clearTimeout(cutT);
  cutT = setTimeout(() => {
    const c = cutCanvas(),
      pv = $('#cut-prev');
    if (!c) {
      $('#cut-prev-box').style.display = 'none';
      return;
    }
    $('#cut-prev-box').style.display = 'block';
    pv.width = c.width;
    pv.height = c.height;
    pv.getContext('2d').drawImage(c, 0, 0);
  }, 60);
}
export function setCutMode(m) {
  cutMode = m;
  $$('#cut-mode [data-cm]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.cm === m)));
  if (cut) drawCut();
}
export function cutPos(e) {
  const cv = $('#cut-cv'),
    r = cv.getBoundingClientRect();
  if (!r.width || !r.height) return [0, 0];
  return [
    cl(((e.clientX - r.left) / r.width) * cut.w, 0, cut.w - 1),
    cl(((e.clientY - r.top) / r.height) * cut.h, 0, cut.h - 1),
  ];
}
$('#cut-mode').addEventListener('click', (e) => {
  const b = e.target.closest('[data-cm]');
  if (b) setCutMode(b.dataset.cm);
});
$('#f-cut').addEventListener('change', (e) => {
  const f = e.target.files[0];
  e.target.value = '';
  if (!f) return;
  const fr = new FileReader();
  fr.onload = () => loadCut(fr.result);
  fr.readAsDataURL(f);
});
$('#cut-from').addEventListener('change', (e) => {
  const id = e.target.value;
  if (id && S.imgs[id]) loadCut(S.imgs[id]);
  e.target.value = '';
});
$('#cut-cv').addEventListener('pointerdown', (e) => {
  if (!cut) return;
  const [x, y] = cutPos(e);
  if (cutMode === 'box') {
    boxDrag = true;
    cutBox = { x0: x, y0: y, x1: x, y1: y };
    try {
      e.target.setPointerCapture(e.pointerId);
    } catch (err) {}
    return;
  }
  const i = (Math.floor(y) * cut.w + Math.floor(x)) * 4,
    d = cut.data.data,
    c = [d[i], d[i + 1], d[i + 2]];
  (cutMode === 'keep' ? cutKeep : cutDrop).push(c);
  drawCut();
});
$('#cut-cv').addEventListener('pointermove', (e) => {
  if (!boxDrag || !cut) return;
  const [x, y] = cutPos(e);
  cutBox.x1 = x;
  cutBox.y1 = y;
  drawCut();
});
$('#cut-cv').addEventListener('pointerup', () => {
  if (boxDrag) {
    boxDrag = false;
    const b = normBox(cutBox);
    if (b.x1 - b.x0 < 6 || b.y1 - b.y0 < 6) cutBox = null;
    drawCut();
  }
});
$('#cut-tol').addEventListener('input', renderCutPreview);
$('#cut-reset').addEventListener('click', () => {
  cutBox = null;
  cutKeep = [];
  cutDrop = [];
  setCutMode('box');
});
$('#cut-save').addEventListener('click', async () => {
  const c = cutCanvas();
  if (!c) {
    toast('沒有可存的內容，請先選圖並框選');
    return;
  }
  const name = $('#cut-name').value.trim() || '未命名元件';
  const o = {
    id: 'stk' + Date.now().toString(36) + uid(),
    name,
    url: c.toDataURL('image/png'),
    w: c.width,
    h: c.height,
    slot: $('#cut-slot').value || 'side',
    ts: Date.now(),
  };
  try {
    await stk.put(o);
  } catch (err) {
    toast('存不進這個瀏覽器');
    return;
  }
  $('#cut-name').value = '';
  renderStickers();
  toast(`已存成元件：${name}`);
  if (SH.db && SH.write !== false)
    shPushStk(o).then(() => {
      updStkPend();
      renderStickers();
    });
  else updStkPend();
});
export async function renderStickers() {
  renderSyncBar();
  const list = (await stk.all().catch(() => [])).sort((a, b) => b.ts - a.ts);
  $('#stk-list').innerHTML = list.length
    ? list
        .map(
          (x) =>
            `<div class="pcard" style="cursor:default"><i style="height:64px;background:repeating-conic-gradient(#eee 0% 25%,#fff 0% 50%) 50%/12px 12px url('${x.url}') center/contain no-repeat;background-blend-mode:normal"></i><span style="font-family:var(--ui)">${esc(x.name)}${x.shared ? ' <span class="tbadge">共用</span>' : ''}</span><select data-stk-slot="${x.id}" style="margin:0 6px 4px;font-size:12px">${Object.entries(
              SLOTN,
            )
              .map(
                ([k, v]) =>
                  `<option value="${k}"${(x.slot || 'free') === k ? ' selected' : ''}>${v}</option>`,
              )
              .join(
                '',
              )}</select><div class="row" style="padding:0 6px 6px;gap:4px"><button class="btn small" data-stk-add="${x.id}">貼上</button><button class="btn small ghost" data-stk-del="${x.id}">刪除</button></div></div>`,
        )
        .join('')
    : '<p class="muted">還沒有元件。</p>';
  window.__stks = list;
}
$('#stk-list').addEventListener('change', async (e) => {
  const sl = e.target.closest('[data-stk-slot]');
  if (!sl) return;
  const x = (window.__stks || []).find((z) => z.id === sl.dataset.stkSlot);
  if (x) {
    x.slot = sl.value;
    await stk.put(x);
    toast(`已改成「${SLOTN[x.slot]}」`);
    if (x.shared) shWrite(() => SH.db.collection('stk').doc(x.id).update({ slot: x.slot }));
  }
});
$('#stk-list').addEventListener('click', async (e) => {
  const a = e.target.closest('[data-stk-add]'),
    d = e.target.closest('[data-stk-del]');
  const list = window.__stks || [];
  if (a) {
    const x = list.find((z) => z.id === a.dataset.stkAdd);
    if (!x) return;
    const id = 'img' + uid();
    S.imgs[id] = x.orig || x.url;
    const w = Math.min(260, x.w),
      h = (w * x.h) / x.w;
    S.placed.push({ id: uid(), img: id, name: x.name, x: 950, y: 360, w, h, rot: 0, flip: false });
    set_selPl(S.placed.length - 1);
    renderSheet();
    renderPlCtl();
    persist();
    toast('已貼到設計稿，直接在稿上拖曳移動');
  }
  if (d) {
    if (!d.dataset.armed) {
      d.dataset.armed = '1';
      d.textContent = '確定刪除？';
      d.classList.add('danger');
      return;
    }
    const x = list.find((z) => z.id === d.dataset.stkDel);
    if (x && x.shared) {
      if (!SH.db || SH.write === false || SH.state !== 'on') {
        toast('這個元件在共用元素庫裡，需要可編輯權限並連線後才能刪除');
        renderStickers();
        return;
      }
      d.disabled = true;
      if (!(await shWrite(() => SH.db.collection('stk').doc(x.id).delete()))) {
        renderStickers();
        return;
      }
    }
    await stk.del(d.dataset.stkDel);
    updStkPend();
    renderStickers();
  }
});
export function renderPlCtl() {
  const q = S.placed[selPl];
  if (!q) {
    $('#pl-ctl').innerHTML = S.placed.length ? '<p class="muted">點設計稿上貼好的元件可以調整。</p>' : '';
    return;
  }
  $('#pl-ctl').innerHTML =
    `<div class="tgrp"><h3>調整：${esc(q.name || '元件')}</h3><label class="trow"><span>大小</span><input type="range" id="pl-w" min="20" max="1000" step="1" value="${f1(q.w)}"><span class="mono">${Math.round(q.w)}</span></label><label class="trow"><span>旋轉</span><input type="range" id="pl-r" min="-180" max="180" step="1" value="${q.rot || 0}"><span class="mono">${q.rot || 0}°</span></label><div class="row"><button class="btn small" id="pl-flip">水平翻轉</button><button class="btn small" id="pl-dup">複製一個</button><button class="btn small ghost" id="pl-del">移除</button></div></div>`;
  $('#pl-w').oninput = (e) => {
    const r = q.h / q.w;
    q.w = +e.target.value;
    q.h = q.w * r;
    e.target.nextElementSibling.textContent = Math.round(q.w);
    renderPlaced();
    persist();
  };
  $('#pl-r').oninput = (e) => {
    q.rot = +e.target.value;
    e.target.nextElementSibling.textContent = q.rot + '°';
    renderPlaced();
    persist();
  };
  $('#pl-flip').onclick = () => {
    q.flip = !q.flip;
    renderPlaced();
    persist();
  };
  $('#pl-dup').onclick = () => {
    const c = Object.assign({}, q, { id: uid(), x: q.x + 30, y: q.y + 30 });
    S.placed.push(c);
    set_selPl(S.placed.length - 1);
    renderPlaced();
    renderPlCtl();
    persist();
  };
  $('#pl-del').onclick = () => {
    S.placed.splice(selPl, 1);
    set_selPl(-1);
    gcImgs();
    renderSheet();
    renderPlCtl();
    persist();
  };
}
export const SLOTN = {
  side: '側飾',
  toe: '鞋頭',
  heel: '後跟',
  lace: '鞋帶',
  accent: '點綴',
  logo: 'logo',
  free: '不分類',
};
export function slotAnchor(st, slot) {
  const g = geo(st),
    p = st.p,
    mid = Math.floor(g.eye.length / 2);
  switch (slot) {
    case 'toe':
      return [505, g.ST(505) - p.toeH * 0.45, 100];
    case 'heel':
      return [98, (g.yTop + g.ST(98)) / 2 + 10, 110];
    case 'lace':
      return [g.eye[mid][0], g.eye[mid][1] - 4, 180];
    case 'accent':
      return [210, (g.TL(210) + g.ST(210)) / 2, 70];
    case 'logo':
      return [150, g.TL(150) * 0.4 + g.ST(150) * 0.6, 70];
    default:
      return [300, (g.TL(300) + g.ST(300)) / 2, 230];
  }
}
export function fileToDataURL(f) {
  return new Promise((res, rej) => {
    const fr = new FileReader();
    fr.onload = () => res(fr.result);
    fr.onerror = () => rej(fr.error);
    fr.readAsDataURL(f);
  });
}
export function imgSize(url) {
  return new Promise((res) => {
    const im = new Image();
    im.onload = () => res([im.naturalWidth || 300, im.naturalHeight || 150]);
    im.onerror = () => res([300, 150]);
    im.src = url;
  });
}
$('#f-elem').addEventListener('change', async (e) => {
  const files = [...e.target.files];
  e.target.value = '';
  let n = 0;
  const added = [];
  for (const f of files) {
    try {
      const url = await fileToDataURL(f);
      const [w, h] = await imgSize(url);
      const o = {
        id: 'stk' + Date.now().toString(36) + uid(),
        name: f.name.replace(/\.[^.]+$/, ''),
        url,
        w,
        h,
        slot: $('#cut-slot').value || 'side',
        ts: Date.now(),
      };
      await stk.put(o);
      added.push(o);
      n++;
    } catch (err) {}
  }
  renderStickers();
  toast(`已加入 ${n} 個元件`);
  if (SH.db && SH.write !== false) {
    for (const o of added) await shPushStk(o);
    renderStickers();
  }
  updStkPend();
});
export function renderPartsPane() {
  const opts = [
    ['', '或從這張設計稿已上傳的圖選…'],
    ...Object.keys(VIEWS)
      .filter((k) => S.views[k].img)
      .map((k) => [S.views[k].img, VIEWS[k].n + ' 的圖']),
    ...(S.refImgs || []).map((id, i) => [id, '參考圖 ' + (i + 1)]),
  ];
  $('#cut-from').innerHTML = opts.map((o) => `<option value="${o[0]}">${esc(o[1])}</option>`).join('');
  $('#cut-slot').innerHTML = Object.entries(SLOTN)
    .map(([k, v]) => `<option value="${k}">分類：${v}</option>`)
    .join('');
  drawCut();
  renderStickers();
  renderPlCtl();
}
