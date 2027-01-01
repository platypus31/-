// 色塊換色
import { $ } from './dom.js';
import { cl, esc, uid } from '../core/util.js';
import { dE, hsv2rgb, hx, isHex, rgb2hsv, toHex } from '../core/color.js';
import { guessTex } from '../library/libraries.js';
import { VIEWS, codeColor } from '../render/sheet-layout.js';
import { S, persist } from '../library/storage.js';
import { renderMarkers, renderSheet } from './sheet.js';
import { tab } from './pane-style.js';
// 下面這些來自執行順序較後面的模組（循環相依），只能在函式裡使用
import { gcImgs, readImage, toast } from '../main.js';

/* color-blocked source recolor */
export const srcCache = new Map(),
  recolorCache = new Map();
export function ensureSrc(S, id) {
  if (srcCache.has(id)) return srcCache.get(id);
  if (!srcCache.has(id + ':ld') && S.imgs[id]) {
    srcCache.set(id + ':ld', 1);
    const im = new Image();
    im.onload = () => {
      const c = document.createElement('canvas');
      c.width = im.width;
      c.height = im.height;
      const g = c.getContext('2d');
      g.fillStyle = '#fff';
      g.fillRect(0, 0, c.width, c.height);
      g.drawImage(im, 0, 0);
      srcCache.set(id, { w: im.width, h: im.height, data: g.getImageData(0, 0, im.width, im.height).data });
      renderSheet();
      if (tab === 'block') renderBlockPane();
    };
    im.src = S.imgs[id];
  }
  return null;
}
export function texMod(tex, x, y) {
  switch (tex) {
    case 'mesh': {
      const dx = (x % 6) - 3,
        dy = (y % 5) - 2.5;
      return dx * dx + dy * dy < 2.4 ? 0.72 : 1;
    }
    case 'knit':
      return y % 3 === 0 ? 0.86 : (x + (y % 6 < 3 ? 0 : 2)) % 4 === 0 ? 0.93 : 1;
    case 'nylon':
      return x % 12 === 0 || y % 12 === 0 ? 0.84 : x % 4 === 0 || y % 4 === 0 ? 0.94 : 1;
    case 'suede': {
      const n = ((x * 73856093) ^ (y * 19349663)) >>> 0;
      return 0.9 + 0.1 * ((n % 255) / 255);
    }
    case 'eva': {
      const n = ((x * 83492791) ^ (y * 2971215073)) >>> 0;
      return n % 37 === 0 ? 0.9 : 1;
    }
    default:
      return 1;
  }
}
export function regionTargets(S) {
  return S.block.regions
    .map((r) => {
      const m = S.mats.find((x) => x.id === r.mat);
      if (!m) return null;
      const hex = S.blockMode ? codeColor(S, m.id) : isHex(m.hex) ? m.hex : null;
      if (!hex) return null;
      return { c: hx(r.src), t: hx(hex), tex: S.blockMode ? 'flat' : m.tex || guessTex(m.name) };
    })
    .filter(Boolean);
}
export function recolored(S, k, embed) {
  const V = S.views[k];
  if (!V || !V.img || !V.block) return null;
  const src = ensureSrc(S, V.img);
  if (!src) return null;
  const regs = regionTargets(S);
  if (!regs.length) return null;
  const key =
    V.img +
    '|' +
    (S.block.mode || 'render') +
    '|' +
    S.block.tol +
    '|' +
    regs.map((r) => r.c.join(',') + '>' + r.t.join(',') + r.tex).join(';');
  if (recolorCache.has(key)) return recolorCache.get(key);
  if ((S.block.mode || 'render') === 'render') {
    const { w, h, data } = src,
      out = new Uint8ClampedArray(data),
      HT = (S.block.tol * 0.5) / 360;
    const rs = regs.map((R) => {
      const a = rgb2hsv(R.c[0], R.c[1], R.c[2]),
        b = rgb2hsv(R.t[0], R.t[1], R.t[2]);
      return { h: a[0], s: Math.max(a[1], 0.05), v: Math.max(a[2], 0.05), th: b[0], ts: b[1], tv: b[2] };
    });
    for (let i = 0; i < data.length; i += 4) {
      const r = data[i],
        g = data[i + 1],
        b = data[i + 2],
        hsv = rgb2hsv(r, g, b);
      if (hsv[1] < 0.09 || hsv[2] < 0.07) continue;
      let best = null,
        bd = 1;
      for (const q of rs) {
        const x = Math.abs(hsv[0] - q.h),
          d = Math.min(x, 1 - x) + 0.3 * Math.abs(hsv[1] - q.s);
        if (d < bd) {
          bd = d;
          best = q;
        }
      }
      if (!best || bd >= HT) continue;
      let wgt = bd < HT * 0.6 ? 1 : 1 - (bd - HT * 0.6) / (HT * 0.4);
      wgt *= Math.min(1, (hsv[1] - 0.09) / 0.12);
      const nc = hsv2rgb(
        best.th,
        Math.min(1, (hsv[1] * best.ts) / best.s),
        Math.min(1, (hsv[2] * best.tv) / best.v),
      );
      out[i] = r + (nc[0] - r) * wgt;
      out[i + 1] = g + (nc[1] - g) * wgt;
      out[i + 2] = b + (nc[2] - b) * wgt;
    }
    const c = document.createElement('canvas');
    c.width = w;
    c.height = h;
    c.getContext('2d').putImageData(new ImageData(out, w, h), 0, 0);
    const url = c.toDataURL('image/jpeg', 0.92);
    recolorCache.set(key, url);
    if (recolorCache.size > 24) recolorCache.delete(recolorCache.keys().next().value);
    return url;
  }
  const { w, h, data } = src,
    out = new Uint8ClampedArray(data),
    tol2 = S.block.tol * S.block.tol,
    bases = [
      [26, 26, 26],
      [255, 255, 255],
    ],
    core = new Int8Array(w * h).fill(-1);
  for (let p = 0, i = 0; p < w * h; p++, i += 4) {
    const r = data[i],
      g = data[i + 1],
      b = data[i + 2];
    let best = -1,
      bd = 1e9;
    for (let j = 0; j < regs.length; j++) {
      const c = regs[j].c,
        d = (r - c[0]) * (r - c[0]) + (g - c[1]) * (g - c[1]) + (b - c[2]) * (b - c[2]);
      if (d < bd) {
        bd = d;
        best = j;
      }
    }
    if (bd < tol2) {
      core[p] = best;
      const R = regs[best],
        c = R.c,
        x = p % w,
        y = (p - x) / w,
        k2 = Math.max(0.82, Math.min(1.15, (r + g + b + 3) / (c[0] + c[1] + c[2] + 3))) * texMod(R.tex, x, y);
      out[i] = R.t[0] * k2;
      out[i + 1] = R.t[1] * k2;
      out[i + 2] = R.t[2] * k2;
    }
  }
  for (let y = 0; y < h; y++)
    for (let x = 0; x < w; x++) {
      const p = y * w + x;
      if (core[p] >= 0) continue;
      let ri = -1;
      for (let dy = -2; dy <= 2 && ri < 0; dy++)
        for (let dx = -2; dx <= 2; dx++) {
          const yy = y + dy,
            xx = x + dx;
          if (yy < 0 || yy >= h || xx < 0 || xx >= w) continue;
          const q = core[yy * w + xx];
          if (q >= 0) {
            ri = q;
            break;
          }
        }
      if (ri < 0) continue;
      const i = p * 4,
        r = data[i],
        g = data[i + 1],
        b = data[i + 2],
        R = regs[ri];
      let pick = null,
        pr = tol2 * 0.6;
      for (const B of bases) {
        const cx = R.c[0] - B[0],
          cy = R.c[1] - B[1],
          cz = R.c[2] - B[2],
          L = cx * cx + cy * cy + cz * cz;
        if (L < 400) continue;
        const a = ((r - B[0]) * cx + (g - B[1]) * cy + (b - B[2]) * cz) / L;
        if (a < 0.08 || a > 1.1) continue;
        const ex = r - (B[0] + a * cx),
          ey = g - (B[1] + a * cy),
          ez = b - (B[2] + a * cz),
          res = ex * ex + ey * ey + ez * ez;
        if (res < pr) {
          pr = res;
          pick = [B, a];
        }
      }
      if (pick) {
        const [B, a] = pick;
        out[i] = B[0] + a * (R.t[0] - B[0]);
        out[i + 1] = B[1] + a * (R.t[1] - B[1]);
        out[i + 2] = B[2] + a * (R.t[2] - B[2]);
      }
    }
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  c.getContext('2d').putImageData(new ImageData(out, w, h), 0, 0);
  const url = c.toDataURL('image/jpeg', 0.92);
  recolorCache.set(key, url);
  if (recolorCache.size > 24) recolorCache.delete(recolorCache.keys().next().value);
  return url;
}
export function autoRegions(src, mode) {
  const { w, h, data } = src,
    bins = new Map();
  let total = 0;
  for (let y = 0; y < h; y += 2)
    for (let x = 0; x < w; x += 2) {
      const i = (y * w + x) * 4,
        r = data[i],
        g = data[i + 1],
        b = data[i + 2],
        mx = Math.max(r, g, b),
        mn = Math.min(r, g, b);
      total++;
      if (mn > 238 || mx < 60 || mx - mn < 38) continue;
      const k = ((r >> 4) << 8) | ((g >> 4) << 4) | (b >> 4);
      const e = bins.get(k) || [0, 0, 0, 0];
      e[0]++;
      e[1] += r;
      e[2] += g;
      e[3] += b;
      bins.set(k, e);
    }
  const list = [...bins.values()]
    .filter((e) => e[0] > total * 0.0006)
    .sort((a, b) => b[0] - a[0])
    .map((e) => [e[1] / e[0], e[2] / e[0], e[3] / e[0], e[0]]);
  const hd = (a, b) => {
      const x = Math.abs(a - b);
      return Math.min(x, 1 - x);
    },
    hueOf = (c) => rgb2hsv(c[0], c[1], c[2]);
  const out = [];
  for (const c of list) {
    if (Math.hypot(c[0] - 225, c[1] - 34, c[2] - 27) < 45) continue;
    if (out.some((o) => Math.hypot(o[0] - c[0], o[1] - c[1], o[2] - c[2]) < 56)) continue;
    if (
      mode === 'render' &&
      out.some((o) => {
        const a = hueOf(o),
          b = hueOf(c);
        return a[1] > 0.12 && b[1] > 0.12 && hd(a[0], b[0]) < 0.045 && Math.abs(a[1] - b[1]) < 0.22;
      })
    )
      continue;
    out.push(c);
    if (out.length >= 12) break;
  }
  return out.map((c) => toHex(c[0], c[1], c[2]));
}
export function regionAnchor(src, hex, tol, mode) {
  const { w, h, data } = src,
    c = hx(hex),
    t2 = tol * tol,
    hc = rgb2hsv(c[0], c[1], c[2]),
    HT = (tol * 0.5) / 360,
    K = 2,
    W2 = Math.ceil(w / K),
    H2 = Math.ceil(h / K),
    m = new Uint8Array(W2 * H2),
    seen = new Uint8Array(W2 * H2);
  for (let y = 0; y < H2; y++)
    for (let x = 0; x < W2; x++) {
      const i = (y * K * w + x * K) * 4;
      if (mode === 'render') {
        const q = rgb2hsv(data[i], data[i + 1], data[i + 2]),
          dd = Math.abs(q[0] - hc[0]);
        if (q[1] > 0.12 && q[2] > 0.08 && Math.min(dd, 1 - dd) + 0.3 * Math.abs(q[1] - hc[1]) < HT)
          m[y * W2 + x] = 1;
      } else {
        const d = (data[i] - c[0]) ** 2 + (data[i + 1] - c[1]) ** 2 + (data[i + 2] - c[2]) ** 2;
        if (d < t2) m[y * W2 + x] = 1;
      }
    }
  let best = null,
    bestScore = 0;
  const stack = [];
  for (let s0 = 0; s0 < m.length; s0++) {
    if (!m[s0] || seen[s0]) continue;
    const pix = [];
    stack.length = 0;
    stack.push(s0);
    seen[s0] = 1;
    let x0 = 1e9,
      x1 = -1,
      y0 = 1e9,
      y1 = -1,
      sx = 0,
      sy = 0;
    while (stack.length) {
      const q = stack.pop(),
        x = q % W2,
        y = (q - x) / W2;
      pix.push(q);
      sx += x;
      sy += y;
      if (x < x0) x0 = x;
      if (x > x1) x1 = x;
      if (y < y0) y0 = y;
      if (y > y1) y1 = y;
      if (x > 0 && m[q - 1] && !seen[q - 1]) {
        seen[q - 1] = 1;
        stack.push(q - 1);
      }
      if (x < W2 - 1 && m[q + 1] && !seen[q + 1]) {
        seen[q + 1] = 1;
        stack.push(q + 1);
      }
      if (y > 0 && m[q - W2] && !seen[q - W2]) {
        seen[q - W2] = 1;
        stack.push(q - W2);
      }
      if (y < H2 - 1 && m[q + W2] && !seen[q + W2]) {
        seen[q + W2] = 1;
        stack.push(q + W2);
      }
    }
    if (pix.length < 6) continue;
    const bw = x1 - x0 + 1,
      bh = y1 - y0 + 1,
      fill = pix.length / (bw * bh),
      legend = fill > 0.8 && (bw / bh > 2.6 || bh / bw > 2.6);
    const score = pix.length * (legend ? 0.03 : 1);
    if (score > bestScore) {
      bestScore = score;
      best = { pix, cx: sx / pix.length, cy: sy / pix.length };
    }
  }
  if (!best) return null;
  let bq = best.pix[0],
    bd = 1e18;
  for (const q of best.pix) {
    const x = q % W2,
      y = (q - x) / W2,
      d = (x - best.cx) ** 2 + (y - best.cy) ** 2;
    if (d < bd) {
      bd = d;
      bq = q;
    }
  }
  const x = bq % W2;
  return [x * K, ((bq - x) / W2) * K];
}
export function blockMarkers(S, k) {
  const V = S.views[k],
    src = V && V.img && ensureSrc(S, V.img);
  if (!src) return [];
  const [bx, by, bw, bh] = VIEWS[k].box,
    sc = Math.min(bw / src.w, bh / src.h),
    ox = bx + (bw - src.w * sc) / 2,
    oy = by + (bh - src.h * sc) / 2,
    used = [],
    out = [];
  for (const r of S.block.regions) {
    if (!r.mat || !S.mats.some((m) => m.id === r.mat)) continue;
    const a = regionAnchor(src, r.src, S.block.tol, S.block.mode);
    if (!a) continue;
    const x = ox + a[0] * sc,
      y = oy + a[1] * sc;
    let lx = x,
      ly = cl(y - 70, by + 14, by + bh - 14);
    for (let q = 0; q < 40; q++) {
      if (used.every((u) => Math.hypot(u[0] - lx, u[1] - ly) > 36)) break;
      lx += (q % 2 ? -1 : 1) * (q + 1) * 19;
    }
    lx = cl(lx, bx + 14, bx + bw - 14);
    used.push([lx, ly]);
    out.push({ id: uid(), kind: 'mat', mat: r.mat, x, y, lx, ly });
  }
  return out;
}
export function renderBlockPane() {
  const k = S.block.view || 'lat';
  $('#b-view').innerHTML = Object.keys(VIEWS)
    .map((v) => `<option value="${v}">${VIEWS[v].n}${S.views[v].block ? '（有原稿）' : ''}</option>`)
    .join('');
  $('#b-view').value = k;
  $('#b-tol').value = S.block.tol;
  $('#b-mode').checked = !!S.blockMode;
  $('#b-kind').value = S.block.mode || 'render';
  const V = S.views[k],
    cv = $('#b-prev');
  if (V.img && V.block) {
    const src = ensureSrc(S, V.img);
    if (src) {
      cv.style.display = 'block';
      cv.width = Math.min(900, src.w);
      cv.height = Math.round((cv.width * src.h) / src.w);
      const tmp = document.createElement('canvas');
      tmp.width = src.w;
      tmp.height = src.h;
      tmp.getContext('2d').putImageData(new ImageData(new Uint8ClampedArray(src.data), src.w, src.h), 0, 0);
      cv.getContext('2d').drawImage(tmp, 0, 0, cv.width, cv.height);
      $('#b-hint').textContent = '點原稿上的色塊可以新增一個分區；每個分區在下面指定材料。';
    } else {
      cv.style.display = 'none';
      $('#b-hint').textContent = '讀取原稿中…';
    }
  } else {
    cv.style.display = 'none';
    $('#b-hint').textContent = '這一面還沒有原稿。';
  }
  const opts =
    `<option value="">（不換色）</option>` +
    S.mats.map((m, i) => `<option value="${m.id}">${i + 1}．${esc(m.name || '未命名')}</option>`).join('');
  $('#b-regions').innerHTML = S.block.regions.length
    ? S.block.regions
        .map(
          (r, i) =>
            `<tr data-ri="${i}"><td><span style="display:inline-block;width:26px;height:18px;border-radius:4px;background:${r.src};box-shadow:inset 0 0 0 1px rgba(0,0,0,.2);vertical-align:middle"></span> <span class="mono">${r.src}</span></td><td><select data-rmat="${i}" aria-label="色塊 ${i + 1} 的材料">${opts}</select></td><td><button class="btn small ghost" data-rdel="${i}">刪除</button></td></tr>`,
        )
        .join('')
    : '<tr><td class="muted">還沒有色塊。上傳原稿後按「自動抓色塊」，或直接點原稿上的色塊。</td></tr>';
  S.block.regions.forEach((r, i) => {
    const el = $(`#b-regions select[data-rmat="${i}"]`);
    if (el) el.value = r.mat || '';
  });
}
export function addRegions(hexes) {
  for (const h of hexes) {
    if (S.block.regions.some((r) => dE(r.src, h) < 8)) continue;
    const used = new Set(S.block.regions.map((r) => r.mat));
    const free = S.mats.find((m) => !used.has(m.id));
    S.block.regions.push({ id: uid(), src: h, mat: free ? free.id : null });
  }
}
$('#b-view').addEventListener('change', (e) => {
  S.block.view = e.target.value;
  renderBlockPane();
  persist();
});
$('#f-block').addEventListener('change', async (e) => {
  const f = e.target.files[0];
  e.target.value = '';
  if (!f) return;
  const k = S.block.view || 'lat';
  try {
    const d = await readImage(f, 1800, true);
    const id = 'img' + uid();
    S.imgs[id] = d;
    S.views[k].img = id;
    S.views[k].block = true;
    S.views[k].show = true;
    gcImgs();
    renderSheet();
    persist();
    toast('已上傳原稿，正在抓色塊…');
    const wait = () => {
      const src = ensureSrc(S, id);
      if (!src) {
        setTimeout(wait, 120);
        return;
      }
      if (!S.block.regions.length) addRegions(autoRegions(src, S.block.mode));
      S.markers = [...S.markers.filter((m) => m.kind === 'text'), ...blockMarkers(S, k)];
      renderSheet();
      renderBlockPane();
      persist();
      toast(`抓到 ${S.block.regions.length} 個色塊，請確認每塊對應的材料`);
    };
    wait();
  } catch (err) {
    toast('這個檔案讀不了，請換 PNG 或 JPG');
  }
});
$('#b-auto').addEventListener('click', () => {
  const V = S.views[S.block.view || 'lat'],
    src = V.img && ensureSrc(S, V.img);
  if (!src) {
    toast('先上傳色塊分區圖');
    return;
  }
  const before = S.block.regions.length;
  addRegions(autoRegions(src, S.block.mode));
  renderSheet();
  renderBlockPane();
  persist();
  toast(`新增 ${S.block.regions.length - before} 個色塊`);
});
$('#b-mk').addEventListener('click', () => {
  const k = S.block.view || 'lat';
  const mk = blockMarkers(S, k);
  if (!mk.length) {
    toast('這一面沒有已指定材料的色塊');
    return;
  }
  S.markers = [...S.markers.filter((m) => m.kind === 'text'), ...mk];
  renderMarkers();
  persist();
  toast('已依色塊重新標註');
});
$('#b-clear').addEventListener('click', () => {
  const k = S.block.view || 'lat';
  S.views[k].img = '';
  S.views[k].block = false;
  gcImgs();
  renderSheet();
  renderBlockPane();
  persist();
});
$('#b-kind').addEventListener('change', (e) => {
  S.block.mode = e.target.value;
  const V = S.views[S.block.view || 'lat'],
    src = V.img && ensureSrc(S, V.img);
  if (src && e.target.value === 'render') {
    const keep = S.block.regions.map((r) => r.mat);
    S.block.regions = [];
    addRegions(autoRegions(src, 'render'));
    S.block.regions.forEach((r, i) => {
      if (keep[i]) r.mat = keep[i];
    });
  }
  renderSheet();
  renderBlockPane();
  persist();
});
$('#b-tol').addEventListener('change', (e) => {
  S.block.tol = +e.target.value;
  renderSheet();
  persist();
});
$('#b-mode').addEventListener('change', (e) => {
  S.blockMode = e.target.checked;
  renderSheet();
  persist();
});
$('#b-prev').addEventListener('click', (e) => {
  const V = S.views[S.block.view || 'lat'],
    src = V.img && ensureSrc(S, V.img);
  if (!src) return;
  const cv = e.currentTarget,
    rc = cv.getBoundingClientRect(),
    x = Math.floor(((e.clientX - rc.left) / rc.width) * src.w),
    y = Math.floor(((e.clientY - rc.top) / rc.height) * src.h),
    i = (y * src.w + x) * 4,
    h = toHex(src.data[i], src.data[i + 1], src.data[i + 2]);
  if (S.block.regions.some((r) => dE(r.src, h) < 8)) {
    toast('這個顏色已經是分區了');
    return;
  }
  addRegions([h]);
  renderSheet();
  renderBlockPane();
  persist();
  toast(`新增色塊 ${h}`);
});
$('#b-regions').addEventListener('change', (e) => {
  const sl = e.target.closest('[data-rmat]');
  if (!sl) return;
  S.block.regions[+sl.dataset.rmat].mat = sl.value || null;
  renderSheet();
  persist();
});
$('#b-regions').addEventListener('click', (e) => {
  const b = e.target.closest('[data-rdel]');
  if (!b) return;
  S.block.regions.splice(+b.dataset.rdel, 1);
  renderSheet();
  renderBlockPane();
  persist();
});
