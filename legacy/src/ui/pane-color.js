// 配色面板
import { $ } from './dom.js';
import { esc } from '../core/util.js';
import { dE, hsv2rgb, hx, isHex, rgb2hsv, toHex } from '../core/color.js';
import { findPantone, fullCode, lib, pantoneAll, parseCode, saveLib } from '../library/libraries.js';
import { S, persist } from '../library/storage.js';
import { renderSheet } from './sheet.js';
import { curMatId, set_curMatId } from './pane-materials.js';
// 下面這些來自執行順序較後面的模組（循環相依），只能在函式裡使用
import { toast } from '../main.js';

/* color pane */
export let wheelDots = [],
  wheelDrag = false;
export const curMat = () => S.mats.find((m) => m.id === curMatId) || S.mats[0];
export function renderColorPane() {
  const m = curMat();
  $('#c-mat').innerHTML = S.mats
    .map((x, i) => `<option value="${x.id}">${i + 1}．${esc(x.name || '未命名')}</option>`)
    .join('');
  if (!m) {
    $('#c-near').textContent = '先到「材料」新增材料。';
    return;
  }
  set_curMatId(m.id);
  $('#c-mat').value = m.id;
  $('#c-val').value = Math.round(rgb2hsv(...hx(isHex(m.hex) ? m.hex : '#CCCCCC'))[2] * 100);
  syncColorFields();
  renderPLib();
}
export function syncColorFields() {
  const m = curMat();
  if (!m) return;
  const h = isHex(m.hex) ? m.hex : '#CCCCCC';
  $('#c-prev').style.background = h;
  if (document.activeElement !== $('#c-hex')) $('#c-hex').value = h.toUpperCase();
  if (document.activeElement !== $('#c-code')) $('#c-code').value = m.code || '';
  if (document.activeElement !== $('#c-name')) $('#c-name').value = m.cname || '';
  let best = null,
    bd = 1e9;
  for (const x of pantoneAll()) {
    const d = dE(h, x.hex);
    if (d < bd) {
      bd = d;
      best = x;
    }
  }
  $('#c-near').innerHTML = best
    ? `最接近的色號庫顏色：<b>${esc(fullCode(best))} ${esc(best.name)}</b>（色差 ΔE ${bd.toFixed(1)}）<button class="btn small" id="c-use" style="margin-left:6px">套用這個色號</button>`
    : '';
  const u = $('#c-use');
  if (u) u.onclick = () => applyPantone(best);
  drawWheel();
}
export function drawWheel() {
  const c = $('#wheel'),
    g = c.getContext('2d'),
    W = c.width,
    R = W / 2 - 10,
    cx = W / 2,
    cy = W / 2,
    V = +$('#c-val').value / 100;
  const im = g.createImageData(W, W),
    d = im.data;
  for (let y = 0; y < W; y++)
    for (let x = 0; x < W; x++) {
      const dx = x - cx,
        dy = y - cy,
        r = Math.hypot(dx, dy),
        i = (y * W + x) * 4;
      if (r > R + 1) {
        d[i + 3] = 0;
        continue;
      }
      let h = Math.atan2(dy, dx) / (2 * Math.PI);
      if (h < 0) h += 1;
      const c3 = hsv2rgb(h, Math.min(1, r / R), V);
      d[i] = c3[0];
      d[i + 1] = c3[1];
      d[i + 2] = c3[2];
      d[i + 3] = r > R ? Math.round((R + 1 - r) * 255) : 255;
    }
  g.putImageData(im, 0, 0);
  wheelDots = [];
  for (const e of pantoneAll()) {
    const hs = rgb2hsv(...hx(e.hex)),
      x = cx + Math.cos(hs[0] * 2 * Math.PI) * hs[1] * R,
      y = cy + Math.sin(hs[0] * 2 * Math.PI) * hs[1] * R;
    wheelDots.push({ x, y, e });
    g.beginPath();
    g.arc(x, y, 9, 0, 7);
    g.fillStyle = e.hex;
    g.fill();
    g.lineWidth = 3;
    g.strokeStyle = '#fff';
    g.stroke();
    g.lineWidth = 1.5;
    g.strokeStyle = 'rgba(0,0,0,.55)';
    g.beginPath();
    g.arc(x, y, 11, 0, 7);
    g.stroke();
  }
  const m = curMat();
  if (m && isHex(m.hex)) {
    const hs = rgb2hsv(...hx(m.hex)),
      x = cx + Math.cos(hs[0] * 2 * Math.PI) * hs[1] * R,
      y = cy + Math.sin(hs[0] * 2 * Math.PI) * hs[1] * R;
    g.lineWidth = 4;
    g.strokeStyle = '#000';
    g.beginPath();
    g.arc(x, y, 15, 0, 7);
    g.stroke();
    g.lineWidth = 2;
    g.strokeStyle = '#fff';
    g.beginPath();
    g.arc(x, y, 15, 0, 7);
    g.stroke();
  }
}
export function wheelPos(e) {
  const c = $('#wheel'),
    r = c.getBoundingClientRect();
  return [((e.clientX - r.left) * c.width) / r.width, ((e.clientY - r.top) * c.height) / r.height];
}
export function pickFree(x, y) {
  const c = $('#wheel'),
    W = c.width,
    R = W / 2 - 10,
    dx = x - W / 2,
    dy = y - W / 2;
  let h = Math.atan2(dy, dx) / (2 * Math.PI);
  if (h < 0) h += 1;
  const s = Math.min(1, Math.hypot(dx, dy) / R),
    V = +$('#c-val').value / 100;
  const m = curMat();
  if (!m) return;
  m.hex = toHex(...hsv2rgb(h, s, V));
  renderSheet();
  syncColorFields();
  persist();
}
$('#wheel').addEventListener('pointerdown', (e) => {
  const [x, y] = wheelPos(e);
  const hit = wheelDots
    .slice()
    .reverse()
    .find((d) => Math.hypot(d.x - x, d.y - y) < 14);
  if (hit) {
    applyPantone(hit.e);
    return;
  }
  wheelDrag = true;
  try {
    e.target.setPointerCapture(e.pointerId);
  } catch (err) {}
  pickFree(x, y);
});
$('#wheel').addEventListener('pointermove', (e) => {
  if (!wheelDrag) return;
  const [x, y] = wheelPos(e);
  pickFree(x, y);
});
$('#wheel').addEventListener('pointerup', () => {
  wheelDrag = false;
});
$('#wheel').addEventListener('pointercancel', () => {
  wheelDrag = false;
});
export let valRaf = 0;
$('#c-val').addEventListener('input', () => {
  clearTimeout(valRaf);
  valRaf = setTimeout(() => {
    const m = curMat();
    if (m && isHex(m.hex)) {
      const hs = rgb2hsv(...hx(m.hex));
      m.hex = toHex(...hsv2rgb(hs[0], hs[1], +$('#c-val').value / 100));
      renderSheet();
      persist();
    }
    syncColorFields();
  }, 16);
});
export function applyPantone(x) {
  const m = curMat();
  if (!m || !x) return;
  m.code = fullCode(x);
  m.cname = x.name;
  m.hex = x.hex;
  $('#c-val').value = Math.round(rgb2hsv(...hx(x.hex))[2] * 100);
  renderSheet();
  syncColorFields();
  persist();
  toast(`已套用 ${fullCode(x)} ${x.name}`);
}
$('#c-mat').addEventListener('change', (e) => {
  set_curMatId(e.target.value);
  renderColorPane();
});
$('#c-hex').addEventListener('change', (e) => {
  let v = e.target.value.trim();
  if (v && v[0] !== '#') v = '#' + v;
  const m = curMat();
  if (m && isHex(v)) {
    m.hex = v.toUpperCase();
    $('#c-val').value = Math.round(rgb2hsv(...hx(v))[2] * 100);
    renderSheet();
    syncColorFields();
    persist();
  } else {
    toast('色碼格式是 # 加 6 碼，例如 #A47864');
    syncColorFields();
  }
});
$('#c-code').addEventListener('input', (e) => {
  const m = curMat();
  if (!m) return;
  m.code = e.target.value;
  const hit = findPantone(e.target.value);
  if (hit) {
    m.hex = hit.hex;
    m.cname = hit.name;
    $('#c-name').value = hit.name;
    $('#c-val').value = Math.round(rgb2hsv(...hx(hit.hex))[2] * 100);
  }
  renderSheet();
  syncColorFields();
  persist();
});
$('#c-name').addEventListener('input', (e) => {
  const m = curMat();
  if (!m) return;
  m.cname = e.target.value;
  renderSheet();
  persist();
});
$('#c-save').addEventListener('click', () => {
  const m = curMat();
  if (!m) return;
  const pc = parseCode(m.code || '');
  if (!pc) {
    toast('先填 Pantone 色號，格式像 18-1027 TPG');
    return;
  }
  const e2 = { code: pc.code, sfx: pc.sfx, name: (m.cname || '').trim(), hex: m.hex };
  const i = lib.pantone.findIndex((x) => x.code === pc.code && x.sfx === pc.sfx);
  if (i >= 0) lib.pantone[i] = e2;
  else lib.pantone.unshift(e2);
  saveLib();
  renderPLib();
  drawWheel();
  toast(`已存進色號庫：${fullCode(e2)}`);
});
export function renderPLib() {
  const q = $('#c-q').value.trim().toLowerCase();
  const list = pantoneAll().filter(
    (x) => !q || fullCode(x).toLowerCase().includes(q) || String(x.name).toLowerCase().includes(q),
  );
  $('#c-lib').innerHTML =
    list
      .map(
        (x, i) =>
          `<button class="pcard" data-pi="${pantoneAll().indexOf(x)}" title="${esc(fullCode(x) + ' ' + x.name)}"><i style="background:${x.hex}"></i><span>${esc(fullCode(x))}</span><em>${esc(x.name || '')}${x.seed ? ' · 年度色' : ''}</em>${x.seed ? '' : `<span class="x" data-pdel="${lib.pantone.indexOf(x)}" role="button" aria-label="從色號庫移除">×</span>`}</button>`,
      )
      .join('') || '<p class="muted">找不到符合的色號。</p>';
}
$('#c-q').addEventListener('input', renderPLib);
$('#c-lib').addEventListener('click', (e) => {
  const d = e.target.closest('[data-pdel]');
  if (d) {
    e.stopPropagation();
    lib.pantone.splice(+d.dataset.pdel, 1);
    saveLib();
    renderPLib();
    drawWheel();
    toast('已從色號庫移除');
    return;
  }
  const b = e.target.closest('[data-pi]');
  if (b) applyPantone(pantoneAll()[+b.dataset.pi]);
});
