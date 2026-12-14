// 標示、表頭、視圖面板
import { $, $$ } from './dom.js';
import { esc, uid } from '../core/util.js';
import { lib } from '../library/libraries.js';
import { VIEWS, autoMarkers, matNo } from '../render/sheet-layout.js';
import { S, persist } from '../library/storage.js';
import { addMode, renderMarkers, renderSheet, renderStatus, setAdd } from './sheet.js';
// 下面這些來自執行順序較後面的模組（循環相依），只能在函式裡使用
import { toast } from '../main.js';

/* marks pane */
export function renderMarksPane() {
  const sel = $('#k-sel'),
    keep = sel.value;
  sel.innerHTML =
    S.mats.map((m, i) => `<option value="${m.id}">${i + 1}．${esc(m.name || '未命名')}</option>`).join('') +
    '<option value="__text">文字標註</option>';
  if ([...sel.options].some((o) => o.value === keep)) sel.value = keep;
  $('#k-text').hidden = sel.value !== '__text';
  $('#k-details').innerHTML = lib.details.length
    ? lib.details
        .map((d, i) => `<button data-kd="${i}" title="${esc(d.desc || '')}">${esc(d.name)}</button>`)
        .join('')
    : '';
  $('#k-list').innerHTML =
    S.markers
      .map((m, i) => {
        const n = m.kind === 'mat' ? matNo(S, m.mat) : 0;
        if (m.kind === 'mat' && !n) return '';
        const mat = S.mats.find((x) => x.id === m.mat);
        return `<div class="kitem"><span>${m.kind === 'mat' ? `<b>${n}</b>　${esc(mat ? mat.name : '')}` : `文字：${esc(m.text)}`}</span><button class="btn small ghost" data-kdel="${i}">刪除</button></div>`;
      })
      .join('') || '<p class="muted">目前沒有標註。</p>';
}
$('#k-details').addEventListener('click', (e) => {
  const b = e.target.closest('[data-kd]');
  if (!b) return;
  const d = lib.details[+b.dataset.kd];
  $('#k-sel').value = '__text';
  $('#k-text').hidden = false;
  $('#k-text').value = d.name;
  setAdd(true);
  toast('點設計稿要標註的位置');
});
$('#k-sel').addEventListener('change', () => {
  $('#k-text').hidden = $('#k-sel').value !== '__text';
});
$('#k-add').addEventListener('click', () => setAdd(!addMode));
$('#k-auto').addEventListener('click', () => {
  if (!S.views.lat.show || S.views.lat.img) {
    toast('自動排列只用在自動草圖的 LATERAL 面');
    return;
  }
  S.markers = [...S.markers.filter((m) => m.kind === 'text'), ...autoMarkers(S)];
  renderMarkers();
  renderMarksPane();
  persist();
  toast('已重新排列編號標註');
});
$('#k-list').addEventListener('click', (e) => {
  const b = e.target.closest('[data-kdel]');
  if (!b) return;
  S.markers.splice(+b.dataset.kdel, 1);
  renderMarkers();
  renderMarksPane();
  persist();
});
/* header pane */
export function renderHeadPane() {
  $$('[data-pane="head"] [data-h]').forEach((el) => {
    if (document.activeElement !== el) el.value = S.header[el.dataset.h] || '';
  });
}
$('[data-pane="head"]').addEventListener('input', (e) => {
  const el = e.target.closest('[data-h]');
  if (!el) return;
  S.header[el.dataset.h] = el.value;
  renderSheet();
  renderStatus();
  persist();
});
$('#f-logo').addEventListener('change', async (e) => {
  const f = e.target.files[0];
  e.target.value = '';
  if (!f) return;
  try {
    const d = await readImage(f, 600, true);
    const id = 'img' + uid();
    S.imgs[id] = d;
    S.header.logo = id;
    gcImgs();
    renderSheet();
    persist();
    toast('已放上 Logo');
  } catch (err) {
    toast('這個檔案讀不了，請換 PNG 或 JPG');
  }
});
$('#b-logo-x').addEventListener('click', () => {
  S.header.logo = '';
  gcImgs();
  renderSheet();
  persist();
});
/* views pane */
export function renderViewsPane() {
  const nref = (S.refImgs || []).length;
  $('#vlist').innerHTML =
    `<div class="vrow"><span class="vn">參考圖</span><span class="muted">${nref}／5 張，排在設計稿左上角</span><span class="row" style="gap:6px"><label class="btn small filebtn">加入參考圖<input type="file" accept="image/*" multiple data-refimg="1"></label>${nref ? '<button class="btn small ghost" data-refx="1">清除</button>' : ''}</span></div>` +
    Object.keys(VIEWS)
      .map((k) => {
        const V = S.views[k];
        return `<div class="vrow"><span class="vn">${VIEWS[k].n}</span><label class="row" style="gap:6px;font-size:14px"><input type="checkbox" data-vshow="${k}" ${V.show ? 'checked' : ''}> 顯示</label><span class="row" style="gap:6px"><label class="btn small filebtn">${V.img ? '換圖片' : '上傳圖片'}<input type="file" accept="image/*" data-vimg="${k}"></label>${V.img ? `<button class="btn small ghost" data-vx="${k}">改回草圖</button>` : ''}</span></div>`;
      })
      .join('');
}
$('#vlist').addEventListener('change', async (e) => {
  const c = e.target.closest('[data-vshow]');
  if (c) {
    S.views[c.dataset.vshow].show = c.checked;
    renderSheet();
    persist();
    return;
  }
  const ri = e.target.closest('[data-refimg]');
  if (ri) {
    const files = [...ri.files].slice(0, 5);
    ri.value = '';
    S.refImgs = S.refImgs || [];
    for (const f of files) {
      if (S.refImgs.length >= 5) break;
      try {
        const d = await readImage(f, 700, false);
        const id = 'img' + uid();
        S.imgs[id] = d;
        S.refImgs.push(id);
      } catch (err) {}
    }
    renderSheet();
    renderViewsPane();
    persist();
    toast('已加入參考圖');
    return;
  }
  const fi = e.target.closest('[data-vimg]');
  if (fi) {
    const f = fi.files[0];
    const k = fi.dataset.vimg;
    fi.value = '';
    if (!f) return;
    try {
      const d = await readImage(f, 1800, false);
      const id = 'img' + uid();
      S.imgs[id] = d;
      S.views[k].img = id;
      S.views[k].block = false;
      S.views[k].show = true;
      gcImgs();
      renderSheet();
      renderViewsPane();
      persist();
      toast(`${VIEWS[k].n} 已換成上傳的圖`);
    } catch (err) {
      toast('這個檔案讀不了，請換 PNG 或 JPG');
    }
  }
});
$('#vlist').addEventListener('click', (e) => {
  if (e.target.closest('[data-refx]')) {
    S.refImgs = [];
    gcImgs();
    renderSheet();
    renderViewsPane();
    persist();
    return;
  }
  const b = e.target.closest('[data-vx]');
  if (!b) return;
  S.views[b.dataset.vx].img = '';
  S.views[b.dataset.vx].block = false;
  gcImgs();
  renderSheet();
  renderViewsPane();
  persist();
});
export function gcImgs() {
  const used = new Set(
    [
      S.header.logo,
      ...S.mats.map((m) => m.sw),
      S.bench && S.bench.orig,
      S.bench && S.bench.line,
      ...Object.values(S.views).map((v) => v.img),
      ...(S.refImgs || []),
      ...(S.placed || []).map((q) => q.img),
    ].filter(Boolean),
  );
  for (const k of Object.keys(S.imgs)) if (!used.has(k)) delete S.imgs[k];
}
export function readImage(file, max, keepPng) {
  return new Promise((res, rej) => {
    const fr = new FileReader();
    fr.onerror = () => rej(fr.error);
    fr.onload = () => {
      const im = new Image();
      im.onerror = rej;
      im.onload = () => {
        const k = Math.min(1, max / Math.max(im.width, im.height)),
          w = Math.max(1, Math.round(im.width * k)),
          h = Math.max(1, Math.round(im.height * k)),
          c = document.createElement('canvas');
        c.width = w;
        c.height = h;
        const g = c.getContext('2d');
        const png = keepPng || /png|gif|webp/.test(file.type);
        if (!png) {
          g.fillStyle = '#fff';
          g.fillRect(0, 0, w, h);
        }
        g.drawImage(im, 0, 0, w, h);
        res(c.toDataURL(png ? 'image/png' : 'image/jpeg', 0.88));
      };
      im.src = fr.result;
    };
    fr.readAsDataURL(file);
  });
}
