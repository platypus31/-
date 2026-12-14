// 設計稿畫面
import { $ } from './dom.js';
import { cl, esc, uid } from '../core/util.js';
import { CATS } from '../core/data.js';
import { buildSheet, markersSVG, renderPlaced, set_selPl } from '../render/sheet-layout.js';
import { S, persist, savedAt } from '../library/storage.js';
// 下面這些來自執行順序較後面的模組（循環相依），只能在函式裡使用
import { renderMarksPane, renderPlCtl, tab, toast } from '../main.js';

/* ---------- UI: sheet ---------- */
export const sheetEl = $('#sheet');
export function renderSheet() {
  sheetEl.innerHTML = buildSheet(S, { interactive: true });
}
export function renderMarkers() {
  const l = sheetEl.querySelector('#mkLayer');
  if (l) l.innerHTML = markersSVG(S, true);
  else renderSheet();
}
export function renderStatus() {
  const C = CATS[S.style.cat];
  $('#status').innerHTML =
    `<b>${esc(S.header.code || '未編號')}</b> · ${C.g} ${esc(C.n)} · ${savedAt ? '已自動存在這台裝置 ' + savedAt.toLocaleTimeString('zh-TW', { hour: '2-digit', minute: '2-digit' }) : '自動儲存'}`;
}
export function toSheet(svg, e) {
  const p = svg.createSVGPoint();
  p.x = e.clientX;
  p.y = e.clientY;
  return p.matrixTransform(svg.getScreenCTM().inverse());
}
export let drag = null,
  addMode = false;
sheetEl.addEventListener('pointerdown', (e) => {
  const svg = sheetEl.querySelector('svg');
  if (!svg) return;
  const P = toSheet(svg, e);
  const h = e.target.closest('[data-h]'),
    g = e.target.closest('[data-mk]');
  const plg = e.target.closest('[data-pl]');
  if (plg && !addMode && !(h && g)) {
    const i = +plg.dataset.pl,
      q = S.placed[i];
    set_selPl(i);
    drag = { pl: i, dx: q.x - P.x, dy: q.y - P.y };
    try {
      svg.setPointerCapture(e.pointerId);
    } catch (err) {}
    e.preventDefault();
    renderPlaced();
    if (tab === 'parts') renderPlCtl();
    return;
  }
  if (h && g) {
    const i = +g.dataset.mk,
      m = S.markers[i];
    drag = {
      i,
      h: h.dataset.h,
      dx: (h.dataset.h === 'lb' ? m.lx : m.x) - P.x,
      dy: (h.dataset.h === 'lb' ? m.ly : m.y) - P.y,
    };
    try {
      svg.setPointerCapture(e.pointerId);
    } catch (err) {}
    e.preventDefault();
    return;
  }
  if (addMode) {
    const v = $('#k-sel').value,
      x = cl(P.x, 10, 1390),
      y = cl(P.y, 10, 980);
    if (v === '__text') {
      const t = $('#k-text').value.trim();
      if (!t) {
        toast('先在「標註」輸入要寫的文字');
        return;
      }
      S.markers.push({
        id: uid(),
        kind: 'text',
        text: t,
        x,
        y,
        lx: cl(x - 110, 20, 1380),
        ly: cl(y - 50, 20, 975),
      });
    } else
      S.markers.push({ id: uid(), kind: 'mat', mat: v, x, y, lx: x, ly: y - 80 < 125 ? y + 70 : y - 80 });
    setAdd(false);
    renderMarkers();
    renderMarksPane();
    persist();
    toast('已新增標註，可以拖曳調整位置');
  }
});
sheetEl.addEventListener('pointermove', (e) => {
  if (!drag) return;
  const svg = sheetEl.querySelector('svg'),
    P = toSheet(svg, e);
  if (drag.pl != null) {
    const q = S.placed[drag.pl];
    if (q) {
      q.x = cl(P.x + drag.dx, 0, 1400);
      q.y = cl(P.y + drag.dy, 0, 990);
      renderPlaced();
    }
    return;
  }
  const m = S.markers[drag.i];
  if (!m) return;
  if (drag.h === 'lb') {
    m.lx = cl(P.x + drag.dx, 12, 1388);
    m.ly = cl(P.y + drag.dy, 12, 978);
  } else {
    m.x = cl(P.x + drag.dx, 4, 1396);
    m.y = cl(P.y + drag.dy, 4, 986);
  }
  renderMarkers();
});
export const endDrag = () => {
  if (drag) {
    drag = null;
    persist();
  }
};
sheetEl.addEventListener('pointerup', endDrag);
sheetEl.addEventListener('pointercancel', endDrag);
export function setAdd(on) {
  addMode = on;
  sheetEl.classList.toggle('adding', on);
  const b = $('#k-add');
  b.classList.toggle('on', on);
  b.textContent = on ? '點一下設計稿要指的位置…（再按取消）' : '點設計稿放置';
}
