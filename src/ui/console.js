// 操作台
import { $ } from './dom.js';
import { cl, esc, f1, uid } from '../core/util.js';
import { isHex, lum } from '../core/color.js';
import { AIFLAT, BENCH_TEX, swDefs, swOk } from '../render/swatches.js';
import { texDefs } from '../render/views.js';
import { VIEWS, codeColor, set_selPl } from '../render/sheet-layout.js';
import { S, persist, stk } from '../library/storage.js';
import { renderSheet } from './sheet.js';
import { gcImgs, readImage } from './panes-misc.js';
// 下面這些來自執行順序較後面的模組（循環相依），只能在函式裡使用
import { closeModal, openModal, toast } from '../main.js';

/* ---------- 操作台 ---------- */
export const BENCH_TEXN = {
  '': '純色（不加紋理）',
  knit: '針織',
  mesh: '網布',
  suede: '麂皮',
  nylon: '尼龍／帆布',
  wool: '羊毛氈',
  eva: '發泡',
  pellet: '顆粒發泡',
  jute: '繩編',
};
export const bnData = new Map(),
  bnTiles = new Map();
export let bnState = { mat: '', tex: '', tol: 48 };
export function bnLoad(id) {
  if (bnData.has(id)) return Promise.resolve(bnData.get(id));
  const url = S.imgs[id];
  if (!url) return Promise.reject(new Error('no img'));
  return new Promise((res, rej) => {
    const im = new Image();
    im.onload = () => {
      const c = document.createElement('canvas');
      c.width = im.width;
      c.height = im.height;
      const g = c.getContext('2d');
      g.fillStyle = '#fff';
      g.fillRect(0, 0, c.width, c.height);
      g.drawImage(im, 0, 0);
      const d = { w: c.width, h: c.height, data: g.getImageData(0, 0, c.width, c.height).data };
      bnData.clear();
      bnData.set(id, d);
      res(d);
    };
    im.onerror = rej;
    im.src = url;
  });
}
export function bnTile(tex, dark) {
  const k = tex + (dark ? 'l' : 'd');
  if (!tex) return Promise.resolve(null);
  if (bnTiles.has(k)) return Promise.resolve(bnTiles.get(k));
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="48" height="48"><defs>${texDefs('bt')}</defs><rect width="48" height="48" fill="url(#btx${tex}${dark ? 'l' : 'd'})"/></svg>`;
  return new Promise((res) => {
    const im = new Image();
    im.onload = () => {
      const c = document.createElement('canvas');
      c.width = 48;
      c.height = 48;
      c.getContext('2d').drawImage(im, 0, 0);
      const t = { w: 48, h: 48, data: c.getContext('2d').getImageData(0, 0, 48, 48).data };
      bnTiles.set(k, t);
      res(t);
    };
    im.onerror = () => res(null);
    im.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg);
  });
}
export const bnSw = new Map();
export function bnSwTile(id) {
  if (bnSw.has(id)) return Promise.resolve(bnSw.get(id));
  return new Promise((res) => {
    const im = new Image();
    im.onload = () => {
      const c = document.createElement('canvas');
      c.width = 64;
      c.height = 64;
      const g = c.getContext('2d'),
        k = Math.max(64 / im.width, 64 / im.height);
      g.drawImage(im, (64 - im.width * k) / 2, (64 - im.height * k) / 2, im.width * k, im.height * k);
      const t = { w: 64, h: 64, data: g.getImageData(0, 0, 64, 64).data };
      bnSw.set(id, t);
      res(t);
    };
    im.onerror = () => res(null);
    im.src = S.imgs[id];
  });
}
export function bnFlood(src, x0, y0, tol) {
  const { w, h, data } = src,
    m = new Uint8Array(w * h);
  if (x0 < 0 || y0 < 0 || x0 >= w || y0 >= h) return m;
  const p0 = (y0 * w + x0) * 4,
    r0 = data[p0],
    g0 = data[p0 + 1],
    b0 = data[p0 + 2],
    t2 = tol * tol * 3;
  const ok = (i) => {
    const p = i * 4,
      dr = data[p] - r0,
      dg = data[p + 1] - g0,
      db = data[p + 2] - b0;
    return dr * dr + dg * dg + db * db <= t2;
  };
  const st = [[x0, y0]];
  while (st.length) {
    let [x, y] = st.pop(),
      i = y * w + x;
    while (x >= 0 && !m[i] && ok(i)) {
      x--;
      i--;
    }
    x++;
    i++;
    let up = false,
      dn = false;
    while (x < w && !m[i] && ok(i)) {
      m[i] = 1;
      if (y > 0) {
        const j = i - w;
        if (!m[j] && ok(j)) {
          if (!up) {
            st.push([x, y - 1]);
            up = true;
          }
        } else up = false;
      }
      if (y < h - 1) {
        const j = i + w;
        if (!m[j] && ok(j)) {
          if (!dn) {
            st.push([x, y + 1]);
            dn = true;
          }
        } else dn = false;
      }
      x++;
      i++;
    }
  }
  const d = new Uint8Array(m);
  for (let y = 0; y < h; y++)
    for (let x = 0; x < w; x++) {
      const i = y * w + x;
      if (m[i]) continue;
      if ((x > 0 && m[i - 1]) || (x < w - 1 && m[i + 1]) || (y > 0 && m[i - w]) || (y < h - 1 && m[i + w]))
        d[i] = 1;
    }
  return d;
} // 外擴 1px 蓋掉反鋸齒白邊（正片疊底不會吃掉線條）
export async function bnCompose(fills) {
  const B = S.bench;
  fills = fills || B.fills;
  const src = await bnLoad(B.orig);
  const out = new Uint8ClampedArray(src.data);
  let big = false;
  for (const q of fills) {
    const mt = S.mats.find((z) => z.id === q.mat);
    if (!mt || !isHex(mt.hex)) continue;
    const c = [1, 3, 5].map((o) => parseInt(mt.hex.slice(o, o + 2), 16));
    const sw = swOk(S, mt) ? await bnSwTile(mt.sw) : null,
      tile = sw ? null : await bnTile(q.tex, lum(mt.hex) < 0.35);
    const m = bnFlood(src, Math.round(q.x), Math.round(q.y), q.tol);
    let n = 0;
    for (let i = 0; i < m.length; i++) {
      if (!m[i]) continue;
      n++;
      const p = i * 4;
      let r = (src.data[p] * c[0]) / 255,
        g = (src.data[p + 1] * c[1]) / 255,
        b = (src.data[p + 2] * c[2]) / 255;
      if (sw) {
        const x = i % src.w,
          y = (i / src.w) | 0,
          tp = ((y % sw.h) * sw.w + (x % sw.w)) * 4;
        r = (src.data[p] * sw.data[tp]) / 255;
        g = (src.data[p + 1] * sw.data[tp + 1]) / 255;
        b = (src.data[p + 2] * sw.data[tp + 2]) / 255;
      }
      if (tile) {
        const x = i % src.w,
          y = (i / src.w) | 0,
          tp = ((y % tile.h) * tile.w + (x % tile.w)) * 4,
          a = ((tile.data[tp + 3] / 255) * 0.8 * (src.data[p] + src.data[p + 1] + src.data[p + 2])) / 765;
        r = r * (1 - a) + tile.data[tp] * a;
        g = g * (1 - a) + tile.data[tp + 1] * a;
        b = b * (1 - a) + tile.data[tp + 2] * a;
      }
      out[p] = r;
      out[p + 1] = g;
      out[p + 2] = b;
    }
    if (n > m.length * 0.6) big = true;
  }
  const c = document.createElement('canvas');
  c.width = src.w;
  c.height = src.h;
  c.getContext('2d').putImageData(new ImageData(out, src.w, src.h), 0, 0);
  return { canvas: c, big };
}
export function bnTrace(m, w, h) {
  // 遮罩 → 向量路徑（圖片像素座標）；只掃遮罩外框範圍
  let x0 = w,
    y0 = h,
    x1 = -1,
    y1 = -1;
  for (let y = 0; y < h; y++) {
    const r = y * w;
    for (let x = 0; x < w; x++)
      if (m[r + x]) {
        if (x < x0) x0 = x;
        if (x > x1) x1 = x;
        if (y < y0) y0 = y;
        if (y > y1) y1 = y;
      }
  }
  if (x1 < 0) return '';
  const at = (x, y) => (x >= 0 && y >= 0 && x < w && y < h && m[y * w + x] ? 1 : 0),
    K = (a, b) => (a + 4) * 100003 + (b + 4),
    nb = new Map();
  const add = (a, b) => {
    let l = nb.get(a);
    if (!l) nb.set(a, (l = []));
    l.push(b);
    l = nb.get(b);
    if (!l) nb.set(b, (l = []));
    l.push(a);
  };
  for (let y = y0 - 1; y <= y1; y++)
    for (let x = x0 - 1; x <= x1; x++) {
      const c = (at(x, y) << 3) | (at(x + 1, y) << 2) | (at(x + 1, y + 1) << 1) | at(x, y + 1);
      if (c === 0 || c === 15) continue;
      const T = K(2 * x + 1, 2 * y),
        Rt = K(2 * x + 2, 2 * y + 1),
        B = K(2 * x + 1, 2 * y + 2),
        L = K(2 * x, 2 * y + 1);
      switch (c) {
        case 1:
        case 14:
          add(L, B);
          break;
        case 2:
        case 13:
          add(B, Rt);
          break;
        case 3:
        case 12:
          add(L, Rt);
          break;
        case 4:
        case 11:
          add(T, Rt);
          break;
        case 6:
        case 9:
          add(T, B);
          break;
        case 7:
        case 8:
          add(L, T);
          break;
        case 5:
          add(L, T);
          add(B, Rt);
          break;
        case 10:
          add(T, Rt);
          add(L, B);
          break;
      }
    }
  const dec = (k) => [Math.floor(k / 100003) - 4, (k % 100003) - 4].map((v) => v / 2),
    seen = new Set(),
    out = [];
  for (const st of nb.keys()) {
    if (seen.has(st)) continue;
    const loop = [st];
    seen.add(st);
    let prev = st,
      cur = nb.get(st)[0];
    while (cur !== undefined && cur !== st && !seen.has(cur)) {
      seen.add(cur);
      loop.push(cur);
      const n = nb.get(cur);
      const nx = n[0] === prev ? n[1] : n[0];
      prev = cur;
      cur = nx;
    }
    if (loop.length < 4) continue;
    const pts = loop.map(dec);
    let a = 0;
    for (let i = 0; i < pts.length; i++) {
      const p = pts[i],
        q = pts[(i + 1) % pts.length];
      a += p[0] * q[1] - q[0] * p[1];
    }
    if (Math.abs(a) / 2 < 30) continue;
    const sp = bnRdp(pts, 1.1);
    if (sp.length >= 3) out.push('M' + sp.map((p) => f1(p[0]) + ' ' + f1(p[1])).join('L') + 'Z');
  }
  return out.join('');
}
export function bnRdp(pts, eps) {
  // 封閉多邊形簡化：從離起點最遠處切兩段各自 RDP
  let far = 0,
    fd = -1;
  for (let i = 1; i < pts.length; i++) {
    const d = (pts[i][0] - pts[0][0]) ** 2 + (pts[i][1] - pts[0][1]) ** 2;
    if (d > fd) {
      fd = d;
      far = i;
    }
  }
  const seg = (arr) => {
    const keep = new Uint8Array(arr.length);
    keep[0] = keep[arr.length - 1] = 1;
    const st = [[0, arr.length - 1]];
    while (st.length) {
      const [i, j] = st.pop();
      const [ax, ay] = arr[i],
        [bx, by] = arr[j],
        dx = bx - ax,
        dy = by - ay,
        L = Math.hypot(dx, dy) || 1;
      let md = -1,
        mi = -1;
      for (let k = i + 1; k < j; k++) {
        const d = Math.abs(dy * arr[k][0] - dx * arr[k][1] + bx * ay - by * ax) / L;
        if (d > md) {
          md = d;
          mi = k;
        }
      }
      if (md > eps) {
        keep[mi] = 1;
        st.push([i, mi], [mi, j]);
      }
    }
    return arr.filter((_, k) => keep[k]);
  };
  const a = seg(pts.slice(0, far + 1)),
    b = seg(pts.slice(far).concat([pts[0]]));
  return a.concat(b.slice(1, -1));
}
export function bnMorph(a, w, h, dil) {
  const o = new Uint8ClampedArray(a.length);
  for (let y = 0; y < h; y++)
    for (let x = 0; x < w; x++) {
      let v = a[y * w + x];
      for (let dy = -1; dy <= 1; dy++) {
        const Y = y + dy;
        if (Y < 0 || Y >= h) continue;
        for (let dx = -1; dx <= 1; dx++) {
          const X = x + dx;
          if (X < 0 || X >= w) continue;
          const u = a[Y * w + X];
          if (dil ? u > v : u < v) v = u;
        }
      }
      o[y * w + x] = v;
    }
  return o;
}
export function bnLineLayer(src, hex, wt) {
  const { w, h, data } = src;
  let a = new Uint8ClampedArray(w * h);
  for (let i = 0; i < w * h; i++) {
    const p = i * 4,
      l = data[p] * 0.299 + data[p + 1] * 0.587 + data[p + 2] * 0.114;
    a[i] = l >= 238 ? 0 : Math.min(255, Math.round(((238 - l) * 255) / 238));
  }
  for (let k = 0; k < wt; k++) a = bnMorph(a, w, h, true);
  if (wt < 0) a = bnMorph(a, w, h, false);
  const c = [1, 3, 5].map((o) => parseInt(hex.slice(o, o + 2), 16)),
    out = new Uint8ClampedArray(w * h * 4);
  for (let i = 0; i < w * h; i++) {
    out[i * 4] = c[0];
    out[i * 4 + 1] = c[1];
    out[i * 4 + 2] = c[2];
    out[i * 4 + 3] = a[i];
  }
  const cv = document.createElement('canvas');
  cv.width = w;
  cv.height = h;
  cv.getContext('2d').putImageData(new ImageData(out, w, h), 0, 0);
  return cv.toDataURL('image/png');
}
export function benchFillsSVG(S, box, o) {
  const B = S.bench,
    [bx, by, bw, bh] = box,
    s = Math.min(bw / B.w, bh / B.h),
    ox = bx + (bw - B.w * s) / 2,
    oy = by + (bh - B.h * s) / 2;
  let body = '';
  const used = new Set();
  for (const q of B.fills) {
    if (!q.d) continue;
    const m = S.mats.find((z) => z.id === q.mat);
    if (!m || !isHex(m.hex)) continue;
    const hex = S.blockMode ? codeColor(S, m.id) : m.hex;
    body += `<path d="${q.d}" fill="${hex}" fill-rule="evenodd"/>`;
    if (!AIFLAT && !S.blockMode && swOk(S, m))
      body += `<path d="${q.d}" fill="url(#swbn_${m.id})" fill-rule="evenodd"/>`;
    else if (q.tex && !AIFLAT && !S.blockMode) {
      const v = lum(hex) < 0.35 ? 'l' : 'd';
      used.add(q.tex);
      body += `<path d="${q.d}" fill="url(#bnx${q.tex}${v})" fill-rule="evenodd"/>`;
    }
  }
  const swd = swDefs(S, o, s),
    defs =
      used.size || swd
        ? `<defs>${used.size ? texDefs('bn').replace(/patternUnits="userSpaceOnUse"/g, `patternUnits="userSpaceOnUse" patternTransform="scale(${(1 / s).toFixed(4)})"`) : ''}${swd}</defs>`
        : '';
  return `<g id="bench_fills" transform="translate(${f1(ox)} ${f1(oy)}) scale(${s.toFixed(5)})"><rect width="${B.w}" height="${B.h}" fill="#fff"/>${defs}${body}</g>`;
}
export function benchMarkers(S) {
  const B = S.bench;
  if (!B || !B.w) return [];
  const [bx, by, bw, bh] = VIEWS[B.view].box,
    s = Math.min(bw / B.w, bh / B.h),
    ox = bx + (bw - B.w * s) / 2,
    oy = by + (bh - B.h * s) / 2;
  const best = new Map();
  for (const q of B.fills) {
    if (!q.d || !S.mats.some((m) => m.id === q.mat)) continue;
    const n = q.d.match(/-?\d+(?:\.\d+)?/g);
    if (!n) continue;
    let x0 = 1e9,
      y0 = 1e9,
      x1 = -1e9,
      y1 = -1e9;
    for (let i = 0; i + 1 < n.length; i += 2) {
      const x = +n[i],
        y = +n[i + 1];
      if (x < x0) x0 = x;
      if (x > x1) x1 = x;
      if (y < y0) y0 = y;
      if (y > y1) y1 = y;
    }
    const a = (x1 - x0) * (y1 - y0),
      cur = best.get(q.mat);
    if (!cur || a > cur.a) best.set(q.mat, { a, x: q.x, y: q.y });
  }
  const items = [...best.entries()]
      .map(([mat, v]) => ({ mat, x: ox + v.x * s, y: oy + v.y * s }))
      .sort((a, b) => a.x - b.x),
    used = [],
    out = [];
  for (const it of items) {
    let lx = cl(it.x, bx + 20, bx + bw - 20),
      ly = cl(it.y - 70, by + 20, by + bh - 20);
    for (let k = 0; k < 40; k++) {
      if (used.every((u) => Math.hypot(u[0] - lx, u[1] - ly) > 36)) break;
      lx = cl(lx + (k % 2 ? -1 : 1) * (k + 1) * 19, bx + 20, bx + bw - 20);
    }
    used.push([lx, ly]);
    out.push({ id: uid(), kind: 'mat', mat: it.mat, x: it.x, y: it.y, lx, ly });
  }
  return out;
}
export const bnMigSeen = new WeakSet();
export function bnMigrate() {
  const B = S.bench;
  if (!B || bnMigSeen.has(B)) return;
  bnMigSeen.add(B);
  setTimeout(() => {
    bnApply().catch(() => toast('操作台的舊資料轉換失敗，請到「操作台」重新上傳稿'));
  }, 0);
} // v21 點陣合成 → 向量（每個操作台物件只試一次）
export async function bnApply() {
  const B = S.bench;
  if (!B) return;
  if (!S.imgs[B.orig]) {
    S.bench = null;
    toast('找不到操作台的底稿，請重新上傳');
    return;
  }
  let src;
  try {
    src = await bnLoad(B.orig);
  } catch (e) {
    toast('底稿讀不了，請重新上傳');
    return;
  }
  B.w = src.w;
  B.h = src.h;
  for (const q of B.fills)
    if (!q.d) q.d = bnTrace(bnFlood(src, Math.round(q.x), Math.round(q.y), q.tol), src.w, src.h);
  const key = B.orig + '|' + (B.lineC || '#000000') + '|' + (B.lineW || 0);
  if (B.lineKey !== key || !S.imgs[B.line]) {
    const id = 'img' + uid();
    S.imgs[id] = bnLineLayer(src, B.lineC || '#000000', B.lineW || 0);
    B.line = id;
    B.lineKey = key;
  }
  const V = S.views[B.view];
  V.img = B.line;
  V.block = false;
  V.show = true;
  gcImgs();
  renderSheet();
  persist();
}
export function renderBenchPane() {
  $('#bn-view').innerHTML = Object.keys(VIEWS)
    .map((k) => `<option value="${k}">${VIEWS[k].n}</option>`)
    .join('');
  $('#bn-view').value = (S.bench && S.bench.view) || 'lat';
  const B = S.bench;
  $('#bn-cur').innerHTML = B
    ? `<p class="muted">目前的稿在 <b>${VIEWS[B.view].n}</b>，已填 ${B.fills.length} 塊。<button class="btn small ghost" data-bn-reset>回到原稿</button> <button class="btn small ghost" data-bn-drop>移除這張稿</button> <button class="btn small" data-bn-mk>標號對到我的稿</button></p><div class="row" style="gap:10px;align-items:flex-end"><label class="field" style="width:110px">線條顏色<input type="color" id="bn-lc" value="${isHex(B.lineC) ? B.lineC : '#000000'}"></label><label class="field" style="width:130px">線條粗細<select id="bn-lw">${[
        [-1, '細一點'],
        [0, '原本'],
        [1, '粗一點'],
        [2, '更粗'],
      ]
        .map(([v, t]) => `<option value="${v}"${(B.lineW || 0) === v ? ' selected' : ''}>${t}</option>`)
        .join(
          '',
        )}</select></label></div><p class="muted">填色是向量路徑，會跟著「材料」和「Pantone 色」即時更新，輸出 SVG 時每塊都能在 Illustrator 裡單獨選取。適合黑線白底的線稿；已經上色的彩稿請用「原稿換色」。</p>`
    : '<p class="muted">還沒上傳。</p>';
  $('#bn-fill').innerHTML = B
    ? `<button class="btn primary" data-bn-open>開啟操作台填色</button>`
    : '<p class="muted">先上傳稿。</p>';
  renderBenchStk();
}
export async function renderBenchStk() {
  const list = (await stk.all().catch(() => [])).sort((a, b) => (b.ts || 0) - (a.ts || 0));
  $('#bn-stk').innerHTML = list.length
    ? list
        .map(
          (x) =>
            `<div class="pcard" style="cursor:default"><i style="height:56px;background:repeating-conic-gradient(#eee 0% 25%,#fff 0% 50%) 50%/12px 12px url('${x.url}') center/contain no-repeat"></i><span style="font-family:var(--ui)">${esc(x.name)}${x.shared ? ' <span class="tbadge">共用</span>' : ''}</span><div class="row" style="padding:0 6px 6px"><button class="btn small" data-bn-stk="${esc(x.id)}">貼上</button></div></div>`,
        )
        .join('')
    : '<p class="muted">元件庫是空的，可到「元件庫」分頁裁切或上傳。</p>';
  window.__bnStks = list;
}
export function bnModal() {
  const B = S.bench;
  if (!B) return;
  if (!S.mats.length) {
    toast('請先在「材料」分頁建立材料');
    return;
  }
  if (!S.mats.some((m) => m.id === bnState.mat)) bnState.mat = S.mats[0].id;
  openModal(
    '操作台：點區塊填色',
    `<div class="row" style="gap:8px;flex-wrap:wrap;align-items:flex-end">
    <label class="field">材料<select id="bn-mat">${S.mats.map((m, i) => `<option value="${esc(m.id)}">${i + 1}．${esc(m.name || '未命名')} ${esc(m.code || m.cname || '')}</option>`).join('')}</select></label>
    <label class="field">材質紋理<select id="bn-tex">${BENCH_TEX.map((t) => `<option value="${t}">${BENCH_TEXN[t]}</option>`).join('')}</select></label>
    <label class="field" style="width:170px">範圍容許度 <span class="mono" id="bn-tolv">${bnState.tol}</span><input type="range" id="bn-tol" min="8" max="140" value="${bnState.tol}"></label>
    <button class="btn small" id="bn-undo">復原一步</button><button class="btn small primary" id="bn-done">完成</button></div>
    <p class="muted" style="margin:6px 0">點稿上要填的區塊（被線圍起來的一塊）。填錯按「復原一步」；範圍太大就調低容許度。按「完成」才會存，按「關閉」＝這次的填色全部放棄。</p>
    <div style="max-height:70vh;overflow:auto;border:1px solid var(--line,#ddd);border-radius:8px"><canvas id="bn-cv" style="width:100%;display:block;cursor:crosshair"></canvas></div>`,
  );
  $('#bn-mat').value = bnState.mat;
  $('#bn-tex').value = bnState.tex;
  $('#bn-mat').onchange = (e) => (bnState.mat = e.target.value);
  $('#bn-tex').onchange = (e) => (bnState.tex = e.target.value);
  $('#bn-tol').oninput = (e) => {
    bnState.tol = +e.target.value;
    $('#bn-tolv').textContent = bnState.tol;
  };
  const draft = B.fills.map((q) => Object.assign({}, q)); // 草稿：按「完成」才寫回，按「關閉」＝放棄
  const draw = async () => {
    let r;
    try {
      r = await bnCompose(draft);
    } catch (e) {
      toast('底稿讀不了，請重新上傳');
      closeModal();
      return { big: false };
    }
    const cv = $('#bn-cv');
    if (!cv) return r;
    cv.width = r.canvas.width;
    cv.height = r.canvas.height;
    cv.getContext('2d').drawImage(r.canvas, 0, 0);
    return r;
  };
  draw();
  $('#bn-cv').onclick = async (e) => {
    const cv = e.currentTarget,
      rc = cv.getBoundingClientRect(),
      x = ((e.clientX - rc.left) * cv.width) / rc.width,
      y = ((e.clientY - rc.top) * cv.height) / rc.height;
    if (draft.length >= 150) {
      toast('這張稿已填 150 塊（上限），請先按「完成」或復原');
      return;
    }
    draft.push({ x: Math.round(x), y: Math.round(y), tol: bnState.tol, mat: bnState.mat, tex: bnState.tex });
    const r = await draw();
    if (r.big) toast('這一塊很大，可能點到背景；不對就按「復原一步」');
  };
  $('#bn-undo').onclick = async () => {
    draft.pop();
    await draw();
  };
  $('#bn-done').onclick = async () => {
    B.fills = draft.slice(0, 150);
    await bnApply();
    closeModal();
    renderBenchPane();
    toast(`已把填色結果放進 ${VIEWS[B.view].n}`);
  };
}
$('#bn-file').addEventListener('change', async (e) => {
  const f = e.target.files[0];
  e.target.value = '';
  if (!f) return;
  try {
    const d = await readImage(f, 1800, true);
    const id = 'img' + uid();
    S.imgs[id] = d;
    const k = $('#bn-view').value || 'lat';
    if (S.bench && S.bench.view !== k) S.views[S.bench.view].img = '';
    S.bench = { view: k, orig: id, fills: [] };
    await bnApply();
    renderBenchPane();
    toast(`已把你的稿放進 ${VIEWS[k].n}，接著點「開啟操作台填色」`);
  } catch (err) {
    toast('這個檔案讀不了，請換 PNG 或 JPG');
  }
});
$('#bn-view').addEventListener('change', async (e) => {
  const B = S.bench;
  if (!B) return;
  const k = e.target.value;
  if (k === B.view) return;
  S.views[B.view].img = '';
  B.view = k;
  await bnApply();
  renderBenchPane();
});
$('[data-pane="bench"]').addEventListener('change', async (e) => {
  const B = S.bench;
  if (!B) return;
  if (e.target.id === 'bn-lc' && isHex(e.target.value)) {
    B.lineC = e.target.value;
    await bnApply();
  } else if (e.target.id === 'bn-lw') {
    const v = +e.target.value;
    if ([-1, 0, 1, 2].includes(v)) {
      B.lineW = v;
      await bnApply();
    }
  }
});
$('[data-pane="bench"]').addEventListener('click', async (e) => {
  if (e.target.closest('[data-bn-open]')) {
    bnModal();
    return;
  }
  if (e.target.closest('[data-bn-mk]')) {
    const mk = benchMarkers(S);
    if (!mk.length) {
      toast('先填色，標號才知道要指到哪');
      return;
    }
    S.markers = [...S.markers.filter((m) => m.kind === 'text'), ...mk];
    renderSheet();
    persist();
    toast(`已把 ${mk.length} 個材料標號指到你的稿上，可以再拖曳微調`);
    return;
  }
  if (e.target.closest('[data-bn-reset]')) {
    S.bench.fills = [];
    await bnApply();
    renderBenchPane();
    return;
  }
  const dr = e.target.closest('[data-bn-drop]');
  if (dr) {
    if (!dr.dataset.armed) {
      dr.dataset.armed = '1';
      dr.textContent = '確定移除？';
      dr.classList.add('danger');
      return;
    }
    const B = S.bench;
    S.views[B.view].img = '';
    S.bench = null;
    gcImgs();
    renderSheet();
    persist();
    renderBenchPane();
    return;
  }
  const a = e.target.closest('[data-bn-stk]');
  if (a) {
    const x = (window.__bnStks || []).find((z) => z.id === a.dataset.bnStk);
    if (!x) return;
    const k = (S.bench && S.bench.view) || $('#bn-view').value || 'lat';
    const [bx, by, bw, bh] = VIEWS[k].box;
    const id = 'img' + uid();
    S.imgs[id] = x.orig || x.url;
    const w = Math.min(bw * 0.3, x.w),
      h = (w * x.h) / x.w;
    S.placed.push({
      id: uid(),
      img: id,
      name: x.name,
      x: bx + bw / 2,
      y: by + bh / 2,
      w,
      h,
      rot: 0,
      flip: false,
    });
    set_selPl(S.placed.length - 1);
    renderSheet();
    persist();
    toast(`已貼到 ${VIEWS[k].n}，直接在設計稿上拖曳`);
  }
});
