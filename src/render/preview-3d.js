// 3D 預覽與爆炸圖
import { $ } from '../ui/dom.js';
import { cl, esc } from '../core/util.js';
import { shade } from '../core/color.js';
import { set_V3DARK, swDefs } from './swatches.js';
import { partName } from '../core/data.js';
import { geo, okProf } from '../core/geometry.js';
import { heelSVG } from './views.js';
import { colorFn, vbOf, viewInner } from './sheet-layout.js';
import { S, newSheet, persist, set_S } from '../library/storage.js';
import { addMode, renderSheet, renderStatus, setAdd } from '../ui/sheet.js';
import { renderPane } from '../ui/pane-style.js';
import { applyTrends } from '../ui/trends.js';
import { BRANDS } from '../ui/brand-elements.js';
import { set_curMatId } from '../ui/pane-materials.js';
import { fileBase, saveFile } from './export.js';
import { toast } from '../ui/modal.js';

/* ---------- 3D 預覽（p27）：五面圖輪廓拼出鞋型，各面圖投影貼回去；three.js 按下按鈕才從 cdnjs 載入 ---------- */
export const THREE_SRC = 'https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js',
  THREE_SRI =
    'sha512-dLxUelApnYxpLt6K2iomGngnHO83iUvZytA3YjDUCjT0HDOHKXnVYdf3hU4JjM8uEhxf9nD1/ey98U3t2vZ0qQ==';
export let threeP = null,
  v3run = 0,
  v3kill = null; // v3kill：目前這個 3D 視窗的清理函式，關視窗當下就呼叫（不等 rAF，背景分頁也會釋放）
export function loadThree() {
  if (window.THREE) return Promise.resolve(window.THREE);
  if (!threeP)
    threeP = new Promise((res, rej) => {
      const sc = document.createElement('script');
      sc.src = THREE_SRC;
      sc.integrity = THREE_SRI;
      sc.crossOrigin = 'anonymous';
      sc.onload = () => (window.THREE ? res(window.THREE) : rej(new Error('three')));
      sc.onerror = () => {
        threeP = null;
        sc.remove();
        rej(new Error('three'));
      };
      document.head.appendChild(sc);
    });
  return threeP;
}
// 爆炸圖分層：側視圖每個部位屬於哪一層（lace 鞋帶系統／over 補強與飾片／base 鞋面／mid 中底／out 大底）
export const V3CLS = {
  tongue: 'tongue',
  foldtongue: 'tongue',
  kiltie: 'tongue',
  laces: 'laces',
  cables: 'laces',
  eyestay: 'eyestay',
  monk: 'strap',
  strap: 'strap',
  penny: 'strap',
  toe: 'toe',
  mud: 'mud',
  heel: 'heel',
  clip: 'clip',
  side: 'side',
  saddle: 'saddle',
  cage: 'cage',
  gore: 'gore',
  stripes: 'trim',
  reflect: 'trim',
  tab: 'tab',
  upper: 'base',
  closure: 'base',
  collar: 'base',
  lining: 'base',
  midsole: 'mid',
  bridge: 'mid',
  air: 'mid',
  plate: 'mid',
  waveplate: 'mid',
  saw: 'mid',
  foxing: 'mid',
  welt: 'mid',
  swallow: 'mid',
  stack: 'mid',
  midsole2: 'mid2',
  outsole: 'out',
  pods: 'out',
  crashpad: 'out',
};
export const V3PCS = [
    'mud',
    'heel',
    'clip',
    'toe',
    'side',
    'saddle',
    'cage',
    'gore',
    'trim',
    'tab',
    'eyestay',
    'tongue',
    'laces',
    'strap',
  ],
  V3KEYS = ['out', 'mid', 'mid2', 'base', ...V3PCS]; // 鞋面上的零件，由下往上拆開的順序
export function v3Filter(inner, pre, keep) {
  // 只留 keep 那一層的部位；沒有 id 的元素跟著前一個有 id 的兄弟走，鞋面裁切群組裡沒 id 的一律算鞋面
  const doc = new DOMParser().parseFromString(
    `<svg xmlns="http://www.w3.org/2000/svg">${inner}</svg>`,
    'image/svg+xml',
  );
  if (doc.getElementsByTagName('parsererror').length) throw new Error('parse');
  let root = doc.documentElement;
  if (root.children.length === 1 && root.children[0].tagName === 'g' && !root.children[0].id)
    root = root.children[0];
  const sfx = (el) => (el.id && el.id.startsWith(pre + '_') ? el.id.slice(pre.length + 1) : '');
  const br0 = root.querySelector('[id="' + pre + '_bridge"]'),
    bp0 = br0 && br0.querySelector('path'),
    bd = bp0 ? bp0.getAttribute('d') : null;
  let cur = '';
  for (const el of Array.from(root.children)) {
    if (el.tagName === 'defs') continue;
    const s = sfx(el);
    if (s === 'panels') {
      cur = 'base';
      for (const ch of Array.from(el.children)) {
        const t = sfx(ch),
          c = t ? V3CLS[t] || 'base' : 'base';
        if (c !== keep) ch.remove();
      }
      if (!el.children.length) el.remove();
      continue;
    }
    if (s) cur = V3CLS[s] || '';
    if (cur !== keep) el.remove();
  }
  if (bd && (keep === 'mid' || keep === 'mid2')) {
    const br = root.querySelector('[id="' + pre + '_bridge"]');
    {
      const NS = 'http://www.w3.org/2000/svg',
        mk = doc.createElementNS(NS, 'mask'),
        rc = doc.createElementNS(NS, 'rect'),
        hp = doc.createElementNS(NS, 'path'),
        gw = doc.createElementNS(NS, 'g');
      mk.setAttribute('id', pre + 'bm');
      mk.setAttribute('maskUnits', 'userSpaceOnUse');
      mk.setAttribute('x', '-200');
      mk.setAttribute('y', '-200');
      mk.setAttribute('width', '1200');
      mk.setAttribute('height', '900');
      rc.setAttribute('x', '-200');
      rc.setAttribute('y', '-200');
      rc.setAttribute('width', '1200');
      rc.setAttribute('height', '900');
      rc.setAttribute('fill', '#fff');
      hp.setAttribute('d', bd);
      hp.setAttribute('fill', '#000');
      mk.appendChild(rc);
      mk.appendChild(hp);
      if (br) br.remove();
      gw.setAttribute('mask', 'url(#' + pre + 'bm)');
      for (const el of Array.from(root.children)) if (el.tagName !== 'defs') gw.appendChild(el);
      root.appendChild(mk);
      root.appendChild(gw);
    }
  }
  const xs = new XMLSerializer();
  return Array.from(doc.documentElement.childNodes)
    .map((n) => xs.serializeToString(n))
    .join('');
}
export async function v3Raster(S, k, sc, keep) {
  // 單一視圖點陣化，透明底；A(x,y)＝該點有畫到；keep＝只畫某一層的部位（爆炸圖用）
  const st = S.style,
    [vx, vy, vw, vh] = vbOf(k, st),
    w = Math.round(vw * sc),
    h = Math.round(vh * sc),
    col = colorFn(S),
    sd = swDefs(S, { embed: true });
  set_V3DARK(true);
  let inner;
  try {
    inner = k === 'heel' ? heelSVG(st, col, 'e3heel', false) : viewInner(k, S, col, 'e3' + k);
  } finally {
    set_V3DARK(false);
  }
  if (keep) inner = v3Filter(inner, 'e3' + k, keep);
  const img = new Image();
  img.src =
    'data:image/svg+xml;charset=utf-8,' +
    encodeURIComponent(
      `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${vx} ${vy} ${vw} ${vh}" width="${w}" height="${h}">${sd ? `<defs>${sd}</defs>` : ''}${inner}</svg>`,
    );
  await img.decode();
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  const g = c.getContext('2d');
  g.drawImage(img, 0, 0, w, h);
  const d = g.getImageData(0, 0, w, h).data;
  let n = 0,
    sy = 0;
  if (keep)
    for (let i = 3; i < d.length; i += 4)
      if (d[i] > 127) {
        n++;
        sy += Math.floor((i >> 2) / w);
      }
  return { c, w, h, n, cy: n ? sy / n : 0, A: (x, y) => d[(y * w + x) * 4 + 3] > 60 };
}
export function v3Ext(R, rows) {
  // rows=false：逐欄找上下緣；true：逐列找左右緣；中間缺的線性補、再平滑
  const n = rows ? R.h : R.w,
    m = rows ? R.w : R.h,
    a = new Float32Array(n).fill(NaN),
    b = new Float32Array(n).fill(NaN);
  for (let i = 0; i < n; i++) {
    let lo = -1,
      hi = -1;
    for (let j = 0; j < m; j++)
      if (rows ? R.A(j, i) : R.A(i, j)) {
        if (lo < 0) lo = j;
        hi = j;
      }
    if (lo >= 0) {
      a[i] = lo;
      b[i] = hi + 1;
    }
  }
  let i0 = 0;
  while (i0 < n && isNaN(a[i0])) i0++;
  let i1 = n - 1;
  while (i1 >= 0 && isNaN(a[i1])) i1--;
  if (i1 - i0 < 8) return null;
  const fix = (v) => {
    let last = i0;
    for (let i = i0 + 1; i <= i1; i++)
      if (!isNaN(v[i])) {
        for (let j = last + 1; j < i; j++) v[j] = v[last] + ((v[i] - v[last]) * (j - last)) / (i - last);
        last = i;
      }
    const r = Math.max(1, Math.round((i1 - i0) * 0.01)),
      o = v.slice();
    for (let i = i0; i <= i1; i++) {
      let t = 0,
        c = 0;
      for (let j = Math.max(i0, i - r); j <= Math.min(i1, i + r); j++) {
        t += o[j];
        c++;
      }
      v[i] = t / c;
    }
    return v;
  };
  fix(a);
  fix(b);
  const at = (v, x) => {
    x = cl(x, i0, i1);
    const k = Math.min(i1 - 1, Math.floor(x)),
      t = x - k;
    return v[k] + (v[k + 1] - v[k]) * t;
  };
  return { i0, i1: i1 + 1, len: i1 + 1 - i0, lo: (x) => at(a, x), hi: (x) => at(b, x), b, a };
}
// 匯出 glTF：一個零件一個節點（名稱＝零件名＋材料），顏色用該零件的底色；沿鞋殼切出來的片在這裡真的把三角形切掉。長度換成約 29 cm
// 紙版向量圖：把攤平圖裡每個零件的外形算成向量路徑，輸出 SVG（可以在繪圖軟體裡接著改）。
// 鞋面類：在攤開後的網格上找出看得到的範圍，取邊界再修圓；鞋底類：由每個斷面的寬度連成外形。
// 比例以鞋長 MM 毫米換算，是示意用的近似紙版，沒有縫份。
export function v3Pattern(built, title, MM) {
  MM = MM || 270;
  built.prepFlat();
  const f1 = (n) => Math.round(n * 100) / 100,
    esc = (t) =>
      String(t).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
  let x0 = 1e9,
    x1 = -1e9,
    y0 = 1e9,
    y1 = -1e9,
    body = '',
    count = 0;
  const grow = (x, y) => {
    x0 = Math.min(x0, x);
    x1 = Math.max(x1, x);
    y0 = Math.min(y0, y);
    y1 = Math.max(y1, y);
  };
  const smooth = (pts) => {
    // 切角修圓兩次（封閉曲線）
    for (let k = 0; k < 2; k++) {
      const o = [];
      for (let i = 0; i < pts.length; i++) {
        const a = pts[i],
          b = pts[(i + 1) % pts.length];
        o.push(
          [a[0] * 0.75 + b[0] * 0.25, a[1] * 0.75 + b[1] * 0.25],
          [a[0] * 0.25 + b[0] * 0.75, a[1] * 0.25 + b[1] * 0.75],
        );
      }
      pts = o;
    }
    return pts;
  };
  const toD = (loops, p) =>
    loops
      .map((lp) => {
        let d = '';
        for (const q of lp) {
          const X = (q[0] + p[0]) * MM,
            Y = -(q[1] + p[1]) * MM;
          grow(X, Y);
          d += (d ? 'L' : 'M') + f1(X) + ' ' + f1(Y);
        }
        return d + 'Z';
      })
      .join('');
  for (const l of built.layers) {
    if (!l.flat) continue;
    const ge = l.mesh.geometry,
      grid = ge && ge.userData.grid;
    let loops = [];
    if (grid && l.unfold) {
      const [N, RM] = grid,
        F = ge.attributes.fpos.array,
        P = ge.attributes.p0.array,
        A = ge.attributes.aw.array,
        inside = new Uint8Array((N + 1) * RM);
      for (let s = 0; s <= N; s++) {
        let ym = -1e9;
        for (let j = 0; j < RM; j++) ym = Math.max(ym, P[(s * RM + j) * 3 + 1]);
        for (let j = 0; j < RM; j++) {
          const i = (s * RM + j) * 3,
            x = P[i],
            y = P[i + 1],
            z = P[i + 2];
          let ok = !(l.rg && (x < l.rg[0] || x > l.rg[1])) && !(l.test && !l.test(x, y, z));
          if (ok && l.open) {
            // 鞋口：和畫面上同一個開口範圍
            const u = (x - l.open[0]) / (l.open[1] - l.open[0]),
              top = A[i + 2];
            if (u > 0 && u < 1 && y > top + (ym - top) * 0.45) {
              const lim =
                A[i + 1] * l.open[2] * Math.pow(Math.max(0, 1 - Math.pow(Math.abs(2 * u - 1), 2.4)), 0.42);
              if (Math.abs(z - A[i]) < lim) ok = false;
            }
          }
          inside[s * RM + j] = ok ? 1 : 0;
        }
      }
      const IN = (s, j) => (s < 0 || s > N || j < 0 || j >= RM ? 0 : inside[s * RM + j]),
        PT = (s, j) => {
          const i = (Math.max(0, Math.min(N, s)) * RM + Math.max(0, Math.min(RM - 1, j))) * 3;
          return [F[i], F[i + 1]];
        },
        mid = (a, b) => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2],
        segs = new Map(),
        link = (ka, pa, kb, pb) => {
          for (const [k, p, o] of [
            [ka, pa, kb],
            [kb, pb, ka],
          ]) {
            if (!segs.has(k)) segs.set(k, { p, n: [] });
            segs.get(k).n.push(o);
          }
        };
      // 在每一格的四個角找出內外交界，邊上取中點
      for (let s = -1; s <= N; s++)
        for (let j = -1; j < RM; j++) {
          const a = IN(s, j),
            b = IN(s + 1, j),
            c = IN(s + 1, j + 1),
            d = IN(s, j + 1),
            e = [];
          if (a !== b) e.push(['h' + s + ',' + j, mid(PT(s, j), PT(s + 1, j))]);
          if (b !== c) e.push(['v' + (s + 1) + ',' + j, mid(PT(s + 1, j), PT(s + 1, j + 1))]);
          if (d !== c) e.push(['h' + s + ',' + (j + 1), mid(PT(s, j + 1), PT(s + 1, j + 1))]);
          if (a !== d) e.push(['v' + s + ',' + j, mid(PT(s, j), PT(s, j + 1))]);
          if (e.length === 2) link(e[0][0], e[0][1], e[1][0], e[1][1]);
          else if (e.length === 4) {
            link(e[0][0], e[0][1], e[1][0], e[1][1]);
            link(e[2][0], e[2][1], e[3][0], e[3][1]);
          }
        }
      const seen = new Set();
      for (const k0 of segs.keys()) {
        if (seen.has(k0)) continue;
        const lp = [];
        let k = k0,
          prev = null;
        while (k && !seen.has(k)) {
          seen.add(k);
          const nd = segs.get(k);
          lp.push(nd.p);
          const nx = nd.n.find((q) => q !== prev && !seen.has(q));
          prev = k;
          k = nx;
        }
        if (lp.length >= 6) loops.push(smooth(lp));
      }
    } else if (grid) {
      // 鞋底類：每個斷面取最寬的地方，前後連成外形
      const [N, RM] = grid,
        Q = ge.attributes.position.array,
        P = ge.attributes.p0.array,
        A = ge.attributes.aw.array,
        up = [],
        dn = [];
      for (let s = 0; s <= N; s++) {
        const i0 = s * RM * 3;
        if (l.rg && (P[i0] < l.rg[0] || P[i0] > l.rg[1])) continue;
        let w = 0,
          ylo = 1e9,
          yhi = -1e9;
        for (let j = 0; j < RM; j++) {
          w = Math.max(w, Math.abs(Q[i0 + j * 3 + 2] - A[i0 + j * 3]));
          ylo = Math.min(ylo, Q[i0 + j * 3 + 1]);
          yhi = Math.max(yhi, Q[i0 + j * 3 + 1]);
        }
        const zc = A[i0];
        // 平放的零件看正面（寬度方向）；沒有轉的看側面（高度方向）
        if (l.flat.slab) {
          up.push([Q[i0], -(zc - w)]);
          dn.unshift([Q[i0], -(zc + w)]);
        } else {
          up.push([Q[i0], yhi]);
          dn.unshift([Q[i0], ylo]);
        }
      }
      if (up.length > 2) loops.push(up.concat(dn));
    }
    const lab = l.flat.lab,
      LX = lab[0] * MM,
      LY = -lab[1] * MM;
    grow(LX - 30, LY + 6);
    grow(LX + 30, LY - 6);
    if (loops.length) {
      body += `<path id="${esc(l.k || l.key || 'part')}" d="${toD(loops, l.flat.p)}" fill="${l.col || '#ddd'}" fill-rule="evenodd" stroke="#1d1d1d" stroke-width="0.5" stroke-linejoin="round"/>`;
      count++;
    } else {
      // 沒有外形資料的零件（例如鞋帶是一條條繩子）：用虛線框標出位置
      const [cx, cy] = l.flat.c,
        [w, h] = l.flat.s,
        X = (cx - w / 2) * MM,
        Y = -(cy + h / 2) * MM;
      grow(X, Y);
      grow(X + w * MM, Y + h * MM);
      body += `<rect x="${f1(X)}" y="${f1(Y)}" width="${f1(w * MM)}" height="${f1(h * MM)}" rx="3" fill="none" stroke="#888" stroke-width="0.4" stroke-dasharray="3 2"/>`;
    }
    body += `<text x="${f1(LX)}" y="${f1(LY)}" font-size="7" text-anchor="middle" fill="#222">${esc(l.name)}${l.sub ? `<tspan fill="#777" dx="4">${esc(l.sub)}</tspan>` : ''}</text>`;
  }
  const pad = 14,
    W = x1 - x0 + pad * 2,
    H = y1 - y0 + pad * 2 + 16;
  return {
    count,
    svg:
      `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${f1(x0 - pad)} ${f1(y0 - pad - 16)} ${f1(W)} ${f1(H)}" width="${f1(W)}mm" height="${f1(H)}mm" font-family="'Noto Sans TC','PingFang TC','Microsoft JhengHei',sans-serif">` +
      `<rect x="${f1(x0 - pad)}" y="${f1(y0 - pad - 16)}" width="${f1(W)}" height="${f1(H)}" fill="#fff"/>` +
      `<text x="${f1(x0)}" y="${f1(y0 - pad - 2)}" font-size="9" font-weight="700" fill="#111">${esc(title || '紙版')}</text>` +
      `<text x="${f1(x1)}" y="${f1(y0 - pad - 2)}" font-size="6" text-anchor="end" fill="#666">示意紙版・以鞋長 ${MM} mm 換算・不含縫份</text>` +
      body +
      '</svg>',
  };
}
export function v3Gltf(T, built, parts) {
  const bin = [],
    views = [],
    accs = [],
    meshes = [],
    mats = [],
    nodes = [],
    kids = [];
  let off = 0;
  const put = (arr, target) => {
    const b = new Uint8Array(arr.buffer, arr.byteOffset, arr.byteLength),
      pad = (4 - (b.length % 4)) % 4;
    views.push({ buffer: 0, byteOffset: off, byteLength: b.length, target });
    bin.push(b);
    if (pad) bin.push(new Uint8Array(pad));
    off += b.length + pad;
    return views.length - 1;
  };
  const add = (name, P, I, hex, ty) => {
    if (I.length < 3) return;
    const n = P.length / 3,
      Nn = new Float32Array(P.length),
      mn = [1e9, 1e9, 1e9],
      mx = [-1e9, -1e9, -1e9];
    for (let i = 0; i < I.length; i += 3) {
      const a = I[i] * 3,
        b = I[i + 1] * 3,
        c = I[i + 2] * 3,
        ux = P[b] - P[a],
        uy = P[b + 1] - P[a + 1],
        uz = P[b + 2] - P[a + 2],
        vx = P[c] - P[a],
        vy = P[c + 1] - P[a + 1],
        vz = P[c + 2] - P[a + 2],
        nx = uy * vz - uz * vy,
        ny = uz * vx - ux * vz,
        nz = ux * vy - uy * vx;
      for (const j of [a, b, c]) {
        Nn[j] += nx;
        Nn[j + 1] += ny;
        Nn[j + 2] += nz;
      }
    }
    for (let i = 0; i < n; i++) {
      const l = Math.hypot(Nn[i * 3], Nn[i * 3 + 1], Nn[i * 3 + 2]) || 1;
      Nn[i * 3] /= l;
      Nn[i * 3 + 1] /= l;
      Nn[i * 3 + 2] /= l;
      for (let k = 0; k < 3; k++) {
        mn[k] = Math.min(mn[k], P[i * 3 + k]);
        mx[k] = Math.max(mx[k], P[i * 3 + k]);
      }
    }
    const c = new T.Color(hex);
    accs.push(
      { bufferView: put(P, 34962), componentType: 5126, count: n, type: 'VEC3', min: mn, max: mx },
      { bufferView: put(Nn, 34962), componentType: 5126, count: n, type: 'VEC3' },
      { bufferView: put(I, 34963), componentType: 5125, count: I.length, type: 'SCALAR' },
    );
    mats.push({
      name,
      pbrMetallicRoughness: {
        baseColorFactor: [Math.pow(c.r, 2.2), Math.pow(c.g, 2.2), Math.pow(c.b, 2.2), 1],
        metallicFactor: 0,
        roughnessFactor: 0.85,
      },
      doubleSided: true,
    });
    meshes.push({
      name,
      primitives: [
        {
          attributes: { POSITION: accs.length - 3, NORMAL: accs.length - 2 },
          indices: accs.length - 1,
          material: mats.length - 1,
        },
      ],
    });
    nodes.push({ name, mesh: meshes.length - 1, translation: [0, ty, 0] });
    kids.push(nodes.length - 1);
  };
  const one = (l, o, ty, tag) => {
    const g = o.geometry,
      pa = g.attributes.position,
      p0 = g.attributes.p0,
      aw = g.attributes.aw,
      ix = g.index ? g.index.array : null,
      n = pa.count,
      P = new Float32Array(n * 3),
      v = new T.Vector3();
    o.updateMatrix();
    for (let i = 0; i < n; i++) {
      v.fromBufferAttribute(pa, i);
      if (o !== l.mesh || !o.isMesh || o.parent !== l.mesh.parent) v.applyMatrix4(o.matrix);
      P[i * 3] = v.x;
      P[i * 3 + 1] = v.y;
      P[i * 3 + 2] = v.z;
    }
    const tri = ix ? ix.length / 3 : n / 3,
      keep = [];
    for (let t = 0; t < tri; t++) {
      const a = ix ? ix[t * 3] : t * 3,
        b = ix ? ix[t * 3 + 1] : t * 3 + 1,
        c = ix ? ix[t * 3 + 2] : t * 3 + 2;
      let ok = true;
      if (p0 && aw) {
        const x = (p0.getX(a) + p0.getX(b) + p0.getX(c)) / 3,
          y = (p0.getY(a) + p0.getY(b) + p0.getY(c)) / 3,
          z = (p0.getZ(a) + p0.getZ(b) + p0.getZ(c)) / 3,
          zc = aw.getX(a),
          W = aw.getY(a),
          tp = aw.getZ(a);
        if (l.rg && (x < l.rg[0] || x > l.rg[1])) ok = false;
        if (ok && l.test && !l.test(x, y, z, zc)) ok = false;
        if (ok && l.open && y > tp + 0.02) {
          const u = (x - l.open[0]) / (l.open[1] - l.open[0]);
          if (
            u > 0 &&
            u < 1 &&
            Math.abs(z - zc) <
              W * l.open[2] * Math.pow(Math.max(0, 1 - Math.pow(Math.abs(2 * u - 1), 2.4)), 0.42)
          ) {
            const e1 = [P[b * 3] - P[a * 3], P[b * 3 + 1] - P[a * 3 + 1], P[b * 3 + 2] - P[a * 3 + 2]],
              e2 = [P[c * 3] - P[a * 3], P[c * 3 + 1] - P[a * 3 + 1], P[c * 3 + 2] - P[a * 3 + 2]],
              nx = e1[1] * e2[2] - e1[2] * e2[1],
              ny = e1[2] * e2[0] - e1[0] * e2[2],
              nz = e1[0] * e2[1] - e1[1] * e2[0];
            if (Math.abs(ny) / (Math.hypot(nx, ny, nz) || 1) > 0.3) ok = false;
          }
        }
      }
      if (ok) keep.push(a, b, c);
    }
    // 只留用得到的頂點
    const map = new Int32Array(n).fill(-1),
      P2 = [],
      I2 = new Uint32Array(keep.length);
    keep.forEach((vi, i) => {
      if (map[vi] < 0) {
        map[vi] = P2.length / 3;
        P2.push(P[vi * 3], P[vi * 3 + 1], P[vi * 3 + 2]);
      }
      I2[i] = map[vi];
    });
    add(
      l.name + (l.sub ? '｜' + l.sub : '') + (tag || ''),
      new Float32Array(P2),
      I2,
      o.material && o.material.uniforms && o.material.uniforms.col
        ? '#' + o.material.uniforms.col.value.getHexString()
        : l.col,
      ty,
    );
  };
  for (const l of built.layers) {
    const ty = parts ? l.mesh.position.y : 0;
    let i = 0;
    if (l.mesh.isMesh) one(l, l.mesh, ty, '');
    // 鞋帶的繩子、大底的齒這些小立體件，同一個零件的合成一個節點
    const MP = [],
      MI = [];
    let mc = null;
    const v = new T.Vector3();
    l.mesh.traverse((o) => {
      if (o === l.mesh || !o.isMesh || o.geometry.attributes.p0) return;
      o.updateMatrix();
      const pa = o.geometry.attributes.position,
        ix = o.geometry.index ? o.geometry.index.array : null,
        base = MP.length / 3;
      for (let j = 0; j < pa.count; j++) {
        v.fromBufferAttribute(pa, j).applyMatrix4(o.matrix);
        MP.push(v.x, v.y, v.z);
      }
      if (ix) for (let j = 0; j < ix.length; j++) MI.push(base + ix[j]);
      else for (let j = 0; j < pa.count; j++) MI.push(base + j);
      if (o.material && o.material.uniforms && o.material.uniforms.col)
        mc = '#' + o.material.uniforms.col.value.getHexString();
    });
    if (MI.length)
      add(
        l.name + (l.mesh.isMesh ? '的齒' : '') + (l.sub ? '｜' + l.sub : ''),
        new Float32Array(MP),
        new Uint32Array(MI),
        mc || l.col,
        ty,
      );
  }
  const tot = new Uint8Array(off);
  let q = 0;
  for (const b of bin) {
    tot.set(b, q);
    q += b.length;
  }
  let bs = '';
  for (let i = 0; i < tot.length; i += 0x8000)
    bs += String.fromCharCode.apply(null, tot.subarray(i, i + 0x8000));
  nodes.push({ name: 'shoe', children: kids, scale: [0.29, 0.29, 0.29] });
  const doc = {
    asset: { version: '2.0', generator: 'shoe-sheet-bench' },
    scene: 0,
    scenes: [{ nodes: [nodes.length - 1] }],
    nodes,
    meshes,
    materials: mats,
    accessors: accs,
    bufferViews: views,
    buffers: [{ byteLength: off, uri: 'data:application/octet-stream;base64,' + btoa(bs) }],
  };
  return new Blob([JSON.stringify(doc)], { type: 'model/gltf+json' });
}
export const geoOf = (st) => geo(st); // v3Build 裡有同名的區域變數 geo（BufferGeometry）
export function v3Build(T, S, R, RL) {
  const L = v3Ext(R.lat, false),
    M = v3Ext(R.med, false),
    Tp = v3Ext(R.top, true),
    B = v3Ext(R.bot, true),
    H = v3Ext(R.heel, false);
  if (!L || !Tp) throw new Error('outline');
  let gnd = 0;
  for (let i = L.i0; i < L.i1; i++) gnd = Math.max(gnd, L.b[i]);
  let tl = 1e9,
    tr = -1e9;
  for (let i = Tp.i0; i < Tp.i1; i++) {
    tl = Math.min(tl, Tp.a[i]);
    tr = Math.max(tr, Tp.b[i]);
  }
  const ctr = (tl + tr) / 2,
    soleRaw = ((S.style.p.sh || 20) * 2) / L.len; // p.sh 是側視圖單位，點陣化倍率 2
  const N = 160,
    K = 18,
    pos = [],
    rings = [],
    secs = [];
  let hHeel = 0;
  // 描輪廓有給俯視寬度時（w 鞋面半寬、sw 鞋底半寬，單位同側視圖），3D 的寬度照它，不用俯視圖推
  const PW = S.style.prof && S.style.f.useProf !== false && okProf(S.style.prof) ? S.style.prof : null,
    ipW = (a, lx) => {
      const x0 = 58 - PW.hx,
        t = cl((lx / 2 - x0) / (558 - x0), 0, 1) * (a.length - 1),
        i = Math.min(a.length - 2, Math.floor(t));
      return ((a[i] + (a[i + 1] - a[i]) * (t - i)) * 2) / L.len;
    };
  for (let s = 0; s <= N; s++) {
    const x = 0.002 + (0.996 * s) / N,
      lx = L.i0 + x * (L.len - 1),
      ty = Tp.i1 - 1 - x * (Tp.len - 1);
    const y0 = (gnd - L.hi(lx)) / L.len,
      y1 = Math.max(y0 + 0.004, (gnd - L.lo(lx)) / L.len);
    const W = Math.max(0.002, PW && PW.w ? ipW(PW.w, lx) : (Tp.hi(ty) - Tp.lo(ty)) / 2 / Tp.len),
      Ws = PW && PW.sw ? Math.max(W, ipW(PW.sw, lx)) : W,
      zc = ((Tp.hi(ty) + Tp.lo(ty)) / 2 - ctr) / Tp.len;
    const sole = Math.min(soleRaw, (y1 - y0) * 0.45),
      ring = [];
    if (x < 0.12) hHeel = Math.max(hHeel, y1);
    const wAt = (y) => {
      const hh = y - y0;
      if (hh <= sole) return Ws * (hh < sole * 0.25 ? 0.94 + (0.06 * hh) / (sole * 0.25 || 1) : 1);
      const u = Math.min(1, (hh - sole) / Math.max(1e-6, y1 - y0 - sole));
      return W * Math.pow(Math.max(0, 1 - Math.pow(u, 2.6)), 1 / 2.6);
    };
    const lv = [];
    for (let k = 0; k <= K; k++) lv.push(y0 + (y1 - y0) * (1 - Math.pow(1 - k / K, 1.35)));
    for (let k = 0; k <= K; k++) ring.push([x, lv[k], zc + wAt(lv[k])]);
    for (let k = K - 1; k >= 0; k--) ring.push([x, lv[k], zc - wAt(lv[k])]);
    rings.push(ring);
    secs.push({ x, y0, y1, W, Ws, zc });
  }
  const RM = rings[0].length,
    idx = [];
  for (const r of rings) for (const q of r) pos.push(q[0], q[1], q[2]);
  for (let s = 0; s < N; s++)
    for (let j = 0; j < RM; j++) {
      const a = s * RM + j,
        b = s * RM + ((j + 1) % RM),
        c = (s + 1) * RM + j,
        d = (s + 1) * RM + ((j + 1) % RM);
      idx.push(a, c, b, b, c, d);
    }
  for (const [s, flip] of [
    [0, true],
    [N, false],
  ]) {
    const r = rings[s];
    let cy = 0,
      cz = 0;
    for (const q of r) {
      cy += q[1];
      cz += q[2];
    }
    const ci = pos.length / 3;
    pos.push(r[0][0], cy / r.length, cz / r.length);
    for (let j = 0; j < RM; j++) {
      const a = s * RM + j,
        b = s * RM + ((j + 1) % RM);
      if (flip) idx.push(ci, b, a);
      else idx.push(ci, a, b);
    }
  }
  const geo = new T.BufferGeometry();
  geo.setAttribute('position', new T.Float32BufferAttribute(pos, 3));
  geo.setIndex(idx);
  geo.computeVertexNormals();
  {
    const nz = geo.attributes.normal.getZ(Math.round(N / 2) * RM + Math.round(K / 2));
    if (nz < 0) {
      for (let i = 0; i < idx.length; i += 3) {
        const t = idx[i + 1];
        idx[i + 1] = idx[i + 2];
        idx[i + 2] = t;
      }
      geo.setIndex(idx);
      geo.computeVertexNormals();
    }
  }
  const tex = (r) => {
    const t = new T.CanvasTexture(r.c);
    t.minFilter = T.LinearFilter;
    t.generateMipmaps = false;
    t.wrapS = t.wrapT = T.ClampToEdgeWrapping;
    return t;
  };
  // 各面投影：u＝(a + bx·x + bz·z)/寬，v＝1 −(c − y·k)/高（CanvasTexture flipY）
  let mg = 0;
  if (M) for (let i = M.i0; i < M.i1; i++) mg = Math.max(mg, M.b[i]);
  let hg = 0,
    ht = 1e9,
    hl = 1e9,
    hr = -1e9;
  if (H) {
    for (let i = H.i0; i < H.i1; i++) {
      hg = Math.max(hg, H.b[i]);
      ht = Math.min(ht, H.a[i]);
    }
    hl = H.i0;
    hr = H.i1;
  }
  const hs = H && hHeel > 0 ? (hg - ht) / hHeel : 1;
  const U = (o) => new T.Vector4(o[0], o[1], o[2], o[3]);
  const uni = {
    tLat: { value: tex(R.lat) },
    tMed: { value: tex(R.med) },
    tTop: { value: tex(R.top) },
    tBot: { value: tex(R.bot) },
    tHeel: { value: tex(R.heel) },
    // [a, bx, bz, 寬] 與 [c, ky, 0, 高]
    uLat: { value: U([L.i0, L.len - 1, 0, R.lat.w]) },
    vLat: { value: U([gnd, L.len, 0, R.lat.h]) },
    uMed: { value: U(M ? [M.i1 - 1, -(M.len - 1), 0, R.med.w] : [0, 0, 0, 1]) },
    vMed: { value: U(M ? [mg, M.len, 0, R.med.h] : [0, 0, 0, 1]) },
    uTop: { value: U([ctr, 0, Tp.len, R.top.w]) },
    vTop: { value: U([Tp.i1 - 1, Tp.len - 1, 0, R.top.h]) },
    // BOTTOM 與 TOP 同一個 viewBox、只水平鏡像（bottomSVG 的 scale(-1 1)），沿用 TOP 的對位比用大底輪廓（含齒紋凸出）更準
    uBot: { value: U([R.bot.w - ctr, 0, -Tp.len, R.bot.w]) },
    vBot: { value: U([Tp.i1 - 1, Tp.len - 1, 0, R.bot.h]) },
    uHeel: { value: U([(hl + hr) / 2, 0, hs, R.heel.w]) },
    vHeel: { value: U([hg, hs, 0, R.heel.h]) },
    hasMed: { value: M ? 1 : 0 },
    hasBot: { value: B ? 1 : 0 },
    hasHeel: { value: H ? 1 : 0 },
    base: { value: new T.Color((S.mats.find((m) => m.id === S.assign.upper) || {}).hex || '#D9D9D9') },
  };
  const mat = new T.ShaderMaterial({
    uniforms: uni,
    side: T.DoubleSide,
    vertexShader:
      'varying vec3 vP;varying vec3 vN;void main(){vP=position;vN=normal;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.0);}',
    fragmentShader: `uniform sampler2D tLat,tMed,tTop,tBot,tHeel;uniform vec4 uLat,vLat,uMed,vMed,uTop,vTop,uBot,vBot,uHeel,vHeel;uniform float hasMed,hasBot,hasHeel;uniform vec3 base;varying vec3 vP;varying vec3 vN;
vec2 pj(vec4 u,vec4 v){float x=clamp(vP.x,.012,.988);return vec2((u.x+u.y*x+u.z*vP.z)/u.w,1.0-(v.x-v.y*vP.y-v.z*x)/v.w);}
vec4 sm(sampler2D t,vec2 uv){if(uv.x<0.0||uv.x>1.0||uv.y<0.0||uv.y>1.0)return vec4(0.0);return texture2D(t,uv);}
void main(){vec3 n=normalize(vN);if(!gl_FrontFacing)n=-n;
float px=pow(max(n.x,0.0),3.0),wl=pow(max(n.z,0.0),3.0)+.5*px,wm=pow(max(-n.z,0.0),3.0)+.5*px,wt=pow(max(n.y,0.0),3.0),wb=pow(max(-n.y,0.0),3.0),wh=pow(max(-n.x,0.0),3.0);
float xc=clamp(vP.x,.012,.988);vec2 tUV=vec2((uTop.x+uTop.z*vP.z)/uTop.w,1.0-(vTop.x-vTop.y*xc)/vTop.w);vec2 bUV=vec2((uBot.x+uBot.z*vP.z)/uBot.w,1.0-(vBot.x-vBot.y*xc)/vBot.w);
vec4 cl=sm(tLat,pj(uLat,vLat)),cm=hasMed>.5?sm(tMed,pj(uMed,vMed)):cl,ct=sm(tTop,tUV),cb=hasBot>.5?sm(tBot,bUV):vec4(0.0),ch=hasHeel>.5?sm(tHeel,pj(uHeel,vHeel)):vec4(0.0);
if(hasMed<.5){wl+=wm;wm=0.0;}
wl*=smoothstep(.15,.7,cl.a);wm*=smoothstep(.15,.7,cm.a);wt*=smoothstep(.15,.7,ct.a);wb*=smoothstep(.15,.7,cb.a);wh*=smoothstep(.15,.7,ch.a);
float sw=wl+wm+wt+wb+wh;vec3 c=sw>1e-4?(cl.rgb*wl+cm.rgb*wm+ct.rgb*wt+cb.rgb*wb+ch.rgb*wh)/sw:base;
float sh=.74+.26*max(dot(n,normalize(vec3(.35,.9,.45))),0.0)+.06*max(dot(n,normalize(vec3(-.5,.2,-.6))),0.0);
gl_FragColor=vec4(c*sh,1.0);}`,
  });
  const g = new T.Group(),
    mesh = new T.Mesh(geo, mat);
  g.add(mesh);
  {
    const sc = document.createElement('canvas');
    sc.width = sc.height = 128;
    const x = sc.getContext('2d'),
      gr = x.createRadialGradient(64, 64, 4, 64, 64, 64);
    gr.addColorStop(0, 'rgba(0,0,0,.28)');
    gr.addColorStop(1, 'rgba(0,0,0,0)');
    x.fillStyle = gr;
    x.fillRect(0, 0, 128, 128);
    const sh = new T.Mesh(
      new T.PlaneGeometry(1.25, 0.5),
      new T.MeshBasicMaterial({ map: new T.CanvasTexture(sc), transparent: true, depthWrite: false }),
    );
    sh.rotation.x = -Math.PI / 2;
    sh.position.set(0.5, -0.002, 0);
    g.add(sh);
    g.userData.shadow = sh;
  }
  let ymax = 0;
  for (let i = 1; i < pos.length; i += 3) ymax = Math.max(ymax, pos[i]);
  g.position.set(-0.5, -ymax / 2, 0);
  // ---- 爆炸圖：同一組斷面切成幾層，各層只投影該層部位的內外側視圖；p0＝投影用的原始座標，position 可另外內縮／外擴
  const lg = new T.Group();
  lg.visible = false;
  g.add(lg);
  const layers = [];
  if (RL) {
    const P = S.style.p,
      kS = 2 / L.len,
      hexOf = (k) => (S.mats.find((m) => m.id === S.assign[k]) || {}).hex,
      nameOf = (k) => (S.mats.find((m) => m.id === S.assign[k]) || {}).name || '';
    // yb＝不含齒紋的底面：側視圖底緣含大底齒，取鄰近斷面的最高點再平滑，免得每一層都跟著齒紋起伏
    {
      const n = secs.length,
        mx = secs.map((q, i) => {
          let v = q.y0;
          if ((P.lug || 0) > 0.5)
            for (let j = Math.max(0, i - 5); j <= Math.min(n - 1, i + 5); j++) v = Math.max(v, secs[j].y0);
          return v;
        });
      secs.forEach((q, i) => {
        let t = 0,
          c = 0;
        for (let j = Math.max(0, i - 3); j <= Math.min(n - 1, i + 3); j++) {
          t += mx[j];
          c++;
        }
        q.yb = Math.min(t / c, q.y1 - 0.004);
      });
    }
    const G3 = geoOf(S.style);
    for (const q of secs) {
      const h = q.y1 - q.yb,
        xu = (L.i0 + q.x * (L.len - 1)) / 2;
      q.s = Math.min(h * 0.72, Math.max(0.004, (G3.BT(xu) - G3.ST(xu)) * kS));
      q.o = Math.min(q.s * 0.6, Math.max(0.003, (P.ot || 5) * kS));
    }
    // 鞋跟、鞋尖最末端的斷面是圓弧收尾，底緣會翹起或下垂；底部各層在兩端沿用往內一點的斷面高度
    {
      const n = secs.length,
        j0 = Math.round(n * 0.045),
        j1 = Math.round(n * 0.975);
      secs.forEach((q, i) => {
        const b = i < j0 ? secs[j0] : i > j1 ? secs[j1] : null;
        q.yL = q.y0;
        if (b) {
          q.yb = b.yb;
          q.s = b.s;
          q.o = b.o;
          q.yL = Math.min(q.yb - 0.001, b.y0);
        }
      });
    }
    const top = (q) => q.yb + q.s,
      wU = (q, y) => {
        const u = cl((y - top(q)) / Math.max(1e-6, q.y1 - top(q)), 0, 1);
        return q.W * Math.pow(Math.max(0, 1 - Math.pow(u, 2.6)), 1 / 2.6);
      };
    let Hup = 0,
      Hs = 0,
      Ho = 0;
    for (const q of secs) {
      Hup = Math.max(Hup, q.y1 - top(q));
      Hs = Math.max(Hs, q.s - q.o);
      Ho = Math.max(Ho, q.yb + q.o - q.yL);
    }
    const qm = secs[Math.round(secs.length * 0.45)],
      ym = (t) => top(qm) + (qm.y1 - top(qm)) * t;
    const loft = (d) => {
      const K = d.K,
        pos = [],
        p0 = [],
        aw = [],
        idx = [],
        fp = [], // 攤開成紙版後的位置
        unfold = !d.hard && !d.ring,
        sx = d.sx || 1,
        sz = d.sz || 1;
      let RM = 0;
      for (const q of secs) {
        const a = d.lo(q),
          b = Math.max(a + 0.0015, d.hi(q)),
          ring = [],
          put = (y, sg) => ring.push([q.x, y, q.zc + sg * d.w(q, y)]);
        const yk = (k) => a + (b - a) * (d.pw ? 1 - Math.pow(1 - k / K, d.pw) : k / K);
        if (d.hard) put(a, 1);
        for (let k = 0; k <= K; k++) put(yk(k), 1);
        if (d.hard) {
          put(b, 1);
          put(b, -1);
        }
        for (let k = K; k >= 0; k--) put(yk(k), -1);
        if (d.hard) put(a, -1);
        if (d.ring) {
          ring.length = 0;
          for (const [y, z] of d.ring(q, a, b)) ring.push([q.x, y, q.zc + z]);
        }
        RM = ring.length;
        // 紙版：沿斷面量弧長，以鞋背中線為中心攤開（外側在下、內側在上）
        const arc = [0];
        for (let j = 1; j < ring.length; j++)
          arc.push(arc[j - 1] + Math.hypot(ring[j][1] - ring[j - 1][1], (ring[j][2] - ring[j - 1][2]) * sz));
        const mid = (arc[Math.floor(RM / 2) - 1] + arc[Math.floor(RM / 2)]) / 2;
        ring.forEach((r, j) => {
          r[3] = arc[j] - mid;
        });
        for (const r of ring) {
          aw.push(q.zc, q.W, top(q));
          if (unfold) fp.push(0.5 + (r[0] - 0.5) * sx, r[3], 0);
          else fp.push(0.5 + (r[0] - 0.5) * sx, r[1], q.zc + (r[2] - q.zc) * sz);
          p0.push(r[0], r[1], r[2]);
          pos.push(0.5 + (r[0] - 0.5) * sx, r[1], q.zc + (r[2] - q.zc) * sz);
        }
      }
      for (let s = 0; s < N; s++)
        for (let j = 0; j < RM; j++) {
          const a = s * RM + j,
            b = s * RM + ((j + 1) % RM),
            c = (s + 1) * RM + j,
            e = (s + 1) * RM + ((j + 1) % RM);
          idx.push(a, c, b, b, c, e);
        }
      for (const [s, flip] of [
        [0, true],
        [N, false],
      ]) {
        let cy = 0,
          cz = 0,
          py = 0,
          pz = 0;
        for (let j = 0; j < RM; j++) {
          cy += pos[(s * RM + j) * 3 + 1];
          cz += pos[(s * RM + j) * 3 + 2];
          py += p0[(s * RM + j) * 3 + 1];
          pz += p0[(s * RM + j) * 3 + 2];
        }
        const ci = pos.length / 3;
        pos.push(pos[s * RM * 3], cy / RM, cz / RM);
        if (unfold) fp.push(pos[s * RM * 3], 0, 0);
        else fp.push(pos[s * RM * 3], cy / RM, cz / RM);
        p0.push(p0[s * RM * 3], py / RM, pz / RM);
        aw.push(secs[s].zc, secs[s].W, top(secs[s]));
        for (let j = 0; j < RM; j++) {
          const a = s * RM + j,
            b = s * RM + ((j + 1) % RM);
          if (flip) idx.push(ci, b, a);
          else idx.push(ci, a, b);
        }
      }
      const ge = new T.BufferGeometry();
      ge.setAttribute('position', new T.Float32BufferAttribute(pos, 3));
      ge.setAttribute('p0', new T.Float32BufferAttribute(p0, 3));
      ge.setAttribute('aw', new T.Float32BufferAttribute(aw, 3));
      ge.setAttribute('fpos', new T.Float32BufferAttribute(fp, 3));
      ge.userData.grid = [N, RM]; // 斷面數與每個斷面的點數，匯出紙版時要用
      ge.setIndex(idx);
      ge.computeVertexNormals();
      if (
        ge.attributes.normal.getZ(
          Math.round(N / 2) * RM + (d.ni != null ? d.ni : (d.hard ? 1 : 0) + Math.round(K / 2)),
        ) < 0
      ) {
        for (let i = 0; i < idx.length; i += 3) {
          const t = idx[i + 1];
          idx[i + 1] = idx[i + 2];
          idx[i + 2] = t;
        }
        ge.setIndex(idx);
        ge.computeVertexNormals();
      }
      return ge;
    };
    const ltex = (c) => {
      const t = new T.CanvasTexture(c);
      t.minFilter = T.LinearFilter;
      t.generateMipmaps = false;
      t.premultiplyAlpha = true;
      t.wrapS = t.wrapT = T.ClampToEdgeWrapping;
      return t;
    };
    const FS = `uniform float uFlat;uniform sampler2D tLat,tMed,tBot;uniform vec4 uLat,vLat,uMed,vMed,uBot,vBot;uniform float hasMed,useBot,cut,plain,flatTop,open,dots,useInner;uniform float hole;uniform vec2 hr,rg;uniform vec3 base,inner,oa;varying vec3 vP;varying vec3 vN;varying vec3 vW;
vec2 pj(vec4 u,vec4 v){float x=clamp(vP.x,.012,.988);return vec2((u.x+u.y*x+u.z*vP.z)/u.w,1.0-(v.x-v.y*vP.y-v.z*x)/v.w);}
vec4 sm(sampler2D t,vec2 uv){if(uv.x<0.0||uv.x>1.0||uv.y<0.0||uv.y>1.0)return vec4(0.0);return texture2D(t,uv);}
void main(){bool FF=gl_FrontFacing||uFlat>.5;vec3 nt=normalize(vN);if(uFlat>.5&&nt.y<-.6)discard;vec3 n=FF?nt:-nt;vec3 c=base;
if(vP.x<rg.x||vP.x>rg.y)discard;
if(open>.5&&nt.y>.3){float u=(vP.x-oa.x)/(oa.y-oa.x);if(u>0.0&&u<1.0&&abs(vP.z-vW.x)<vW.y*oa.z*pow(max(0.0,1.0-pow(abs(2.0*u-1.0),2.4)),.42))discard;}
if(plain<.5){vec4 a=sm(tLat,pj(uLat,vLat));vec4 b=hasMed>.5?sm(tMed,pj(uMed,vMed)):a;vec4 s=mix(b,a,smoothstep(-.15,.15,nt.z));
 if(hole>.5&&abs(nt.y)<.7&&vP.x>hr.x&&vP.x<hr.y&&vP.y<vW.z-.004&&s.a<.5)discard;
 if(cut>.5){if(s.a<.5)discard;c=s.rgb/s.a;if(!FF)c*=.62;}
 else{c=s.rgb+base*(1.0-s.a);c=mix(c,base,flatTop*smoothstep(.7,.95,abs(nt.y)));
  if(useBot>.5){float xc=clamp(vP.x,.012,.988);vec4 d=sm(tBot,vec2((uBot.x+uBot.z*vP.z)/uBot.w,1.0-(vBot.x-vBot.y*xc)/vBot.w));c=mix(c,d.rgb+base*(1.0-d.a),smoothstep(.6,.9,-nt.y));}}}
if(dots>.5&&dots<1.5&&nt.y>.6){vec2 g=fract(vec2(vP.x,vP.z)*46.0)-.5;c*=1.0-.26*step(length(g),.2)*step(.36,vP.x);float bd=step(.1,vP.x)*step(vP.x,.3)*step(abs(vP.z-vW.x),vW.y*.3);c=mix(c,c*.84,bd);}
if(dots>1.5&&dots<2.5&&abs(nt.y)<.8&&vP.x>.4&&vP.x<.92){vec2 g=fract(vec2(vP.x,vP.y)*58.0)-.5;c*=1.0-.34*step(length(g),.22);}
if(dots>2.5&&nt.y>.6){float e=abs(vP.z-vW.x)/max(vW.y*.9,1e-4);if(e>.8&&e<.9)c*=.55+.45*step(.5,fract(vP.x*44.0));}
if(useInner>.5&&!FF)c=inner*.82;
if(hole>.5&&!FF)c=base*.5;
float sh=.74+.26*max(dot(n,normalize(vec3(.35,.9,.45))),0.0)+.06*max(dot(n,normalize(vec3(-.5,.2,-.6))),0.0);
gl_FragColor=vec4(c*sh,1.0);}`;
    const DEF = [
      // up＝這一層往上到下一層要拉開多少（依這層的高度）
      {
        k: 'toppiece',
        n: '天皮',
        skip: !S.style.f.stack,
        lo: (q) => q.yL,
        hi: (q) => q.yL + 0.007,
        w: (q) => q.Ws * 0.97,
        hard: 1,
        K: 1,
        col: '#2B2B2B',
        rg: [-1, 0.27],
        up: 0.07,
      },
      {
        k: 'heellift',
        n: '疊積跟',
        skip: !S.style.f.stack,
        lo: (q) => q.yL + 0.007,
        hi: (q) => q.yL + Math.max(0.012, (q.yb + q.o - q.yL) * 0.9),
        w: (q) => q.Ws * 0.96,
        hard: 1,
        K: 3,
        col: '#8A5A36',
        rg: [-1, 0.27],
        up: 0.09,
      },
      {
        k: 'out',
        n: '大底',
        part: 'outsole',
        lo: (q) => q.yL,
        hi: (q) => q.yb + q.o,
        w: (q, y) => {
          const t = (y - q.yL) / Math.max(1e-6, q.yb + q.o - q.yL);
          return q.Ws * (t < 0.3 ? 0.95 + (0.05 * t) / 0.3 : 1);
        },
        hard: 1,
        K: 4,
        tex: 'out',
        bot: B ? 1 : 0,
        flat: 1,
        col: '#3A3A3A',
        up: Ho + 0.1,
      },
      {
        k: 'shield',
        n: '防石墊',
        skip: !S.style.f.shield,
        lo: (q) => q.yb + q.o,
        hi: (q) => q.yb + q.o + 0.008,
        w: (q) => q.Ws * 0.9,
        sx: 0.985,
        hard: 1,
        K: 1,
        col: '#8E8F86',
        rg: [0.4, 0.97],
        up: 0.075,
      },
      {
        k: 'air',
        n: '氣墊單元',
        skip: !S.style.f.airWin,
        lo: (q) => q.yb + q.o + (q.s - q.o) * 0.1,
        hi: (q) => q.yb + q.o + (q.s - q.o) * 0.5,
        w: (q) => q.Ws * 0.86,
        sx: 0.97,
        K: 4,
        col: hexOf('accent') || '#E9A15B',
        rg: [0.03, 0.5],
        up: 0.09,
      },
      {
        k: 'carrier',
        n: '氣墊承托框',
        skip: !S.style.f.airWin,
        lo: (q) => q.yb + q.o + (q.s - q.o) * 0.5,
        hi: (q) => q.yb + q.o + (q.s - q.o) * 0.5 + 0.005,
        w: (q) => q.Ws * 0.93,
        sx: 0.98,
        hard: 1,
        K: 1,
        col: '#CDD2D6',
        rg: [0.02, 0.56],
        up: 0.08,
      },
      {
        k: 'mid',
        n: '中底',
        part: 'midsole',
        lo: (q) => q.yb + q.o,
        hi: (q) => top(q) + Math.min(0.012, q.s * 0.2),
        w: (q) => q.Ws,
        K: 5,
        ni: 1,
        tex: 'mid',
        flat: 1,
        col: '#EDEDE8',
        up: Hs + 0.11,
        // 杯狀中底：側牆往上包一圈，中間凹下去放鞋墊
        ring: (q, a, b) => {
          const W = q.Ws,
            dp = Math.min((b - a) * 0.45, 0.026);
          return [
            [a, W],
            [a, W],
            [b, W],
            [b, W],
            [b, W * 0.9],
            [b - dp, W * 0.8],
            [b - dp, -W * 0.8],
            [b, -W * 0.9],
            [b, -W],
            [b, -W],
            [a, -W],
            [a, -W],
          ];
        },
      },
      {
        k: 'mid2',
        n: '中底上層',
        part: 'midsole2',
        lo: (q) => q.yb + q.o,
        hi: (q) => top(q) + Math.min(0.012, q.s * 0.2),
        w: (q) => q.Ws,
        hard: 1,
        K: 5,
        tex: 'mid2',
        cut: 1,
        col: '#EDEDE8',
        up: Hs * 0.6 + 0.09,
      },
      {
        k: 'plate',
        n: '推進板',
        skip: !S.style.f.plate,
        lo: (q) => q.yb + q.o + (q.s - q.o) * 0.55,
        hi: (q) => q.yb + q.o + (q.s - q.o) * 0.55 + 0.008,
        w: (q) => q.W * 0.84,
        sx: 0.97,
        hard: 1,
        K: 1,
        col: '#1E1F21',
        rg: [0.1, 0.95],
        up: 0.085,
      },
      {
        k: 'shank',
        n: '足弓支撐片（鐵心）',
        skip: !!S.style.f.plate || !['hike', 'boot', 'court', 'retro', 'train'].includes(S.style.cat),
        lo: (q) => q.yb + q.o + (q.s - q.o) * 0.72,
        hi: (q) => q.yb + q.o + (q.s - q.o) * 0.72 + 0.004,
        w: (q) => q.W * 0.34,
        hard: 1,
        K: 1,
        col: '#3B3F46',
        rg: [0.3, 0.62],
        up: 0.08,
      },
      {
        k: 'filler',
        n: '填腹',
        skip: !S.style.f.welt,
        lo: (q) => top(q) - 0.005,
        hi: top,
        w: (q) => q.W * 0.6,
        hard: 1,
        K: 1,
        col: '#B58A5A',
        rg: [0.32, 0.93],
        up: 0.08,
      },
      {
        k: 'welt',
        n: '沿條',
        skip: !S.style.f.welt,
        lo: (q) => top(q) - 0.004,
        hi: (q) => top(q) + 0.006,
        w: (q) => q.Ws * 1.04,
        K: 1,
        col: '#6B4A2E',
        up: 0.08,
        ring: (q, a, b) => {
          const W = q.Ws * 1.04,
            t = 0.016;
          return [
            [a, W],
            [b, W],
            [b, W - t],
            [a + t, W - t],
            [a + t, -(W - t)],
            [b, -(W - t)],
            [b, -W],
            [a, -W],
          ];
        },
      },
      {
        k: 'foxing',
        n: '圍條膠邊',
        skip: !S.style.f.foxing,
        lo: (q) => top(q) - 0.012,
        hi: (q) => top(q) + 0.03,
        w: (q) => q.Ws * 1.03,
        K: 1,
        col: hexOf('outsole') || '#E8E6DF',
        up: 0.09,
        ring: (q, a, b) => {
          const W = q.Ws * 1.03,
            t = 0.008;
          return [
            [a, W],
            [b, W],
            [b, W - t],
            [a + t, W - t],
            [a + t, -(W - t)],
            [b, -(W - t)],
            [b, -W],
            [a, -W],
          ];
        },
      },
      {
        k: 'strobel',
        n: '中底布',
        lo: top,
        hi: (q) => top(q) + 0.008,
        w: (q) => q.W * 0.88,
        sx: 0.965,
        hard: 1,
        K: 1,
        col: '#C9C7BE',
        dots: 3,
        up: 0.085,
      },
      {
        k: 'ins',
        n: '鞋墊（泡棉）',
        lo: top,
        hi: (q) => top(q) + 0.02,
        w: (q) => q.W * 0.86,
        sx: 0.955,
        hard: 1,
        K: 2,
        col: '#E4E3DD',
        dots: 1,
        up: 0.1,
      },
      {
        k: 'inskin',
        n: '鞋墊面布',
        lo: (q) => top(q) + 0.02,
        hi: (q) => top(q) + 0.024,
        w: (q) => q.W * 0.855,
        sx: 0.953,
        hard: 1,
        K: 1,
        col: hexOf('lining') || '#D7D5CC',
        dots: 1,
        up: 0.075,
      },
      {
        k: 'lin',
        n: '內裡',
        part: 'lining',
        lo: top,
        hi: (q) => top(q) + (q.y1 - top(q)) * 0.95,
        w: (q, y) => wU(q, top(q) + (y - top(q)) / 0.95) * 0.92,
        sx: 0.975,
        K: 14,
        pw: 1.35,
        col: '#DCDAD2',
        open: 1,
        dots: 2,
        up: Hup * 0.6 + 0.05,
      },
      {
        k: 'heellin',
        n: '後踵內裡（防滑裡）',
        lo: top,
        hi: (q) => top(q) + (q.y1 - top(q)) * 0.78,
        w: (q, y) => wU(q, y) * 0.94,
        sx: 0.98,
        K: 8,
        col: '#CFC8B8',
        open: 1,
        oa: [-1, 2, 2],
        rg: [-1, 0.2],
        up: 0.03,
      },
      {
        k: 'counter',
        n: '後踵硬襯（內部補強）',
        lo: top,
        hi: (q) => top(q) + (q.y1 - top(q)) * 0.52,
        w: (q, y) => wU(q, y) * 0.97,
        sx: 0.99,
        K: 8,
        col: '#B9B4A6',
        open: 1,
        oa: [-1, 2, 2],
        rg: [-1, 0.25],
        up: 0.0,
      },
      {
        k: 'puff',
        n: '鞋頭硬襯',
        lo: top,
        hi: (q) => top(q) + (q.y1 - top(q)) * 0.8,
        w: (q, y) => wU(q, y) * 0.97,
        sx: 0.99,
        K: 8,
        col: '#B9B4A6',
        open: 1,
        oa: [-1, 2, 2],
        rg: [0.8, 2],
        up: Hup * 0.45 + 0.05,
      },
      {
        k: 'collarfoam',
        n: '領口泡棉',
        thick: 0.035,
        lo: (q) => top(q) + (q.y1 - top(q)) * 0.6,
        hi: (q) => top(q) + (q.y1 - top(q)) * 0.96,
        w: (q, y) => wU(q, y) * 0.955,
        sx: 0.985,
        K: 6,
        col: '#E6DCA6',
        open: 1,
        oa: [-1, 2, 2],
        rg: [-1, 0.4],
        up: Hup * 0.18 + 0.04,
      },
      {
        k: 'tonguefoam',
        n: '鞋舌泡棉',
        skip: S.style.f.lacing === 'none',
        lo: (q) => q.y1 - 0.013,
        hi: (q) => q.y1 - 0.003,
        w: (q) => q.W * 0.3,
        hard: 1,
        K: 2,
        col: '#E6DCA6',
        rg: [0.42, 0.72],
        up: 0.06,
      },
      {
        k: 'eyerow',
        n: '鞋眼補強',
        skip: S.style.f.lacing === 'none',
        lo: (q) => top(q) + (q.y1 - top(q)) * 0.5,
        hi: (q) => top(q) + (q.y1 - top(q)) * 0.9,
        w: (q, y) => wU(q, y) * 0.985,
        sx: 0.995,
        K: 5,
        col: '#D8D4C8',
        open: 1,
        rg: [0.44, 0.76],
        up: 0.04,
      },
      {
        k: 'tonguelin',
        n: '鞋舌內裡',
        skip: S.style.f.lacing === 'none',
        lo: (q) => q.y1 - 0.02,
        hi: (q) => q.y1 - 0.016,
        w: (q) => q.W * 0.3,
        hard: 1,
        K: 1,
        col: hexOf('lining') || '#DCDAD2',
        rg: [0.42, 0.72],
        up: 0.05,
      },
      {
        k: 'base',
        n: '鞋面',
        part: 'upper',
        lo: top,
        hi: (q) => q.y1,
        w: wU,
        K: 16,
        pw: 1.35,
        tex: 'base',
        flat: 1,
        col: '#D9D9D9',
        open: 1,
        up: Hup * 0.5 + 0.05,
      },
      {
        k: 'topline',
        n: '鞋口滾邊',
        lo: (q) => top(q) + (q.y1 - top(q)) * 0.9,
        hi: (q) => q.y1,
        w: (q, y) => wU(q, y) * 1.012,
        sz: 1.012,
        K: 3,
        col: hexOf('upper') || '#CFCFCF',
        open: 1,
        rg: [-1, 0.44],
        up: 0.05,
      },
      {
        k: 'tonguelabel',
        n: '鞋舌標',
        skip: S.style.f.lacing === 'none',
        lo: (q) => q.y1 + 0.001,
        hi: (q) => q.y1 + 0.004,
        w: (q) => q.W * 0.12,
        hard: 1,
        K: 1,
        col: hexOf('accent') || '#C23B3B',
        rg: [0.5, 0.58],
        up: 0.05,
      },
      // 鞋面上每個有名字的部位各自一片：沿同一個鞋殼切出來，一片比一片外擴一點、往上多拉開一點
      ...V3PCS.map((k, i) => ({
        k,
        n: k === 'trim' ? '點綴織帶・反光條' : k === 'strap' ? '扣帶' : partName(S.style, k),
        part: k === 'trim' ? 'accent' : k === 'strap' ? (S.assign.strap ? 'strap' : 'saddle') : k,
        lo: top,
        hi: (q) => q.y1,
        w: wU,
        sz: 1.018 + 0.005 * i,
        K: 16,
        pw: 1.35,
        tex: k,
        cut: 1,
        up: k === 'tab' ? Hup * 0.12 + 0.05 : k === 'eyestay' || k === 'tongue' ? 0.075 : 0.055,
        ay: RL[k].lat.n ? (gnd - RL[k].lat.cy) / L.len : ym(0.5),
      })),
    ];
    // ---- 真的立體的零件：鞋帶是一條條繩子、大底齒是一顆顆凸塊（其餘零件仍是沿鞋殼切出來的片）
    const solid = (hex) =>
      new T.ShaderMaterial({
        uniforms: { col: { value: new T.Color(hex) } },
        side: T.DoubleSide,
        vertexShader:
          'varying vec3 vN;void main(){vN=normal;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.0);}',
        fragmentShader:
          'uniform vec3 col;varying vec3 vN;void main(){vec3 n=normalize(vN);if(!gl_FrontFacing)n=-n;float sh=.72+.28*max(dot(n,normalize(vec3(.35,.9,.45))),0.0)+.06*max(dot(n,normalize(vec3(-.5,.2,-.6))),0.0);gl_FragColor=vec4(col*sh,1.0);}',
      });
    const vy0 = vbOf('lat', S.style)[1],
      mx = (xs) => cl((2 * xs - L.i0) / (L.len - 1), 0, 1),
      my = (ys) => (gnd - (ys - vy0) * 2) / L.len,
      secAt = (x) => secs[cl(Math.round(x * N), 0, N)];
    if (['std', 'speed'].includes(S.style.f.lacing) && G3.eye && G3.eye.length > 1) {
      const dl = DEF.find((d) => d.k === 'laces');
      if (dl) {
        dl.cut = 0;
        dl.build = () => {
          const grp = new T.Group(),
            mat = solid(hexOf('laces') || '#EDEDE8'),
            r = Math.max(0.0045, 0.0019 * ((S.style.v && S.style.v.laceW) || 3.4)),
            E = G3.eye.map((e) => {
              const x = mx(e[0]),
                q = secAt(x),
                y = Math.min(my(e[1]), q.y1 - 0.006);
              return { x, y, q, w: wU(q, y) * 1.035 };
            });
          const tube = (a, b) => {
            const xm = (a.x + b.x) / 2,
              qm = secAt(xm),
              yt = Math.max(a.y, b.y) + 0.014,
              pts = [
                new T.Vector3(a.x, a.y, a.q.zc + a.w),
                new T.Vector3(a.x * 0.72 + b.x * 0.28, yt, a.q.zc + a.w * 0.5),
                new T.Vector3(xm, Math.max(yt, qm.y1 + 0.012), qm.zc),
                new T.Vector3(a.x * 0.28 + b.x * 0.72, yt, b.q.zc - b.w * 0.5),
                new T.Vector3(b.x, b.y, b.q.zc - b.w),
              ];
            grp.add(new T.Mesh(new T.TubeGeometry(new T.CatmullRomCurve3(pts), 18, r, 6, false), mat));
          };
          for (let i = 0; i < E.length; i++) {
            if (i === 0 || i === E.length - 1) tube(E[i], E[i]);
            if (i + 1 < E.length) {
              tube(E[i], E[i + 1]);
              tube(E[i + 1], E[i]);
            }
          }
          for (const e of E)
            for (const sg of [1, -1]) {
              const b = new T.Mesh(new T.TorusGeometry(r * 1.9, r * 0.7, 6, 12), mat);
              b.position.set(e.x, e.y, e.q.zc + sg * e.w);
              grp.add(b);
            }
          return grp;
        };
      }
    }
    if ((P.lug || 0) > 0.5) {
      const d0 = DEF[0],
        h = P.lug * kS;
      d0.lo = (q) => q.yb - 0.0006;
      d0.after = (m) => {
        const mat = solid(shade(hexOf('outsole') || '#3A3A3A', -0.18));
        for (let xs = 66; xs < 528; xs += 27) {
          const x0 = mx(xs),
            x1 = mx(xs + 19),
            q = secAt((x0 + x1) / 2);
          if (q.Ws < 0.02) continue;
          for (const zf of [-0.56, 0, 0.56]) {
            const b = new T.Mesh(new T.BoxGeometry(x1 - x0, h, q.Ws * 0.4), mat);
            b.position.set((x0 + x1) / 2, q.yb - h / 2, q.zc + zf * q.Ws);
            m.add(b);
          }
        }
      };
    }
    const qe = secs[secs.length - 1];
    let off = 0;
    for (const d of DEF) {
      if (d.skip) continue;
      if (d.cut && !(RL[d.tex].lat.n > 150)) continue; // 這雙沒有這一層（例如懶人鞋沒有鞋帶）
      const u = {
        uFlat: { value: 0 },
        tLat: { value: d.tex ? ltex(RL[d.tex].lat.c) : null },
        tMed: { value: d.tex ? ltex(RL[d.tex].med.c) : null },
        tBot: { value: d.bot ? ltex(R.bot.c) : null },
        uLat: uni.uLat,
        vLat: uni.vLat,
        uMed: uni.uMed,
        vMed: uni.vMed,
        uBot: uni.uBot,
        vBot: uni.vBot,
        hasMed: { value: M && d.tex ? 1 : 0 },
        useBot: { value: d.bot ? 1 : 0 },
        cut: { value: d.cut ? 1 : 0 },
        plain: { value: d.tex ? 0 : 1 },
        flatTop: { value: d.flat ? 1 : 0 },
        hole: { value: (d.k === 'mid' || d.k === 'mid2') && S.style.f.bridge ? 1 : 0 },
        hr: { value: new T.Vector2((195 * 2 - L.i0) / (L.len - 1), (422 * 2 - L.i0) / (L.len - 1)) },
        open: { value: d.open ? 1 : 0 },
        dots: { value: d.dots || 0 },
        useInner: { value: d.open ? 1 : 0 },
        inner: { value: new T.Color(d.k === 'lin' ? '#BDBAB0' : hexOf('lining') || '#DCDAD2') },
        oa: {
          value: d.oa
            ? new T.Vector3(d.oa[0], d.oa[1], d.oa[2])
            : new T.Vector3(0.07, S.style.f.boot ? 0.36 : 0.43, 0.62),
        },
        rg: { value: new T.Vector2(d.rg ? d.rg[0] : -1, d.rg ? d.rg[1] : 2) },
        base: { value: new T.Color((d.part && hexOf(d.part)) || d.col || '#D9D9D9') },
      };
      const m = d.build
        ? d.build()
        : new T.Mesh(
            loft(d),
            new T.ShaderMaterial({
              uniforms: u,
              side: T.DoubleSide,
              vertexShader:
                'attribute vec3 p0;attribute vec3 aw;attribute vec3 fpos;uniform float uFlat;varying vec3 vP;varying vec3 vN;varying vec3 vW;void main(){vP=p0;vN=normal;vW=aw;gl_Position=projectionMatrix*modelViewMatrix*vec4(mix(position,fpos,uFlat),1.0);}',
              fragmentShader: FS,
            }),
          );
      // 沿鞋殼切出來的片再加一層內壁，看起來有厚度
      // 厚度：鞋面類的每一層從外壁到內壁疊幾層殼，邊緣看起來是實心的（泡棉類比較厚、多疊幾層）
      if (!d.hard && !d.ring && !d.build) {
        const th = d.thick || 0.013,
          n = th > 0.02 ? 5 : 3;
        for (let i = 1; i <= n; i++)
          m.add(new T.Mesh(loft(Object.assign({}, d, { sz: (d.sz || 1) - (th * i) / n })), m.material));
      }
      if (d.after) d.after(m);
      lg.add(m);
      layers.push({
        key: d.k,
        rg: d.rg || null,
        open: d.open ? d.oa || [0.07, S.style.f.boot ? 0.36 : 0.43, 0.62] : null,
        col: '#' + u.base.value.getHexString(),
        test:
          d.cut && !d.build
            ? (x, y, z, zc) => {
                const lat = z >= zc || !M,
                  Rr = lat ? RL[d.tex].lat : RL[d.tex].med,
                  U = (lat ? uni.uLat : uni.uMed).value,
                  V = (lat ? uni.vLat : uni.vMed).value,
                  xx = cl(x, 0.012, 0.988),
                  px = Math.round(((U.x + U.y * xx + U.z * z) / U.w) * Rr.w),
                  py = Math.round(((V.x - V.y * y - V.z * xx) / V.w) * Rr.h);
                return px >= 0 && py >= 0 && px < Rr.w && py < Rr.h && Rr.A(px, py);
              }
            : null,
        k: d.k,
        unfold: !d.hard && !d.ring && !d.build,
        name: d.n,
        sub: d.part ? nameOf(d.part) : '',
        mesh: m,
        off,
        ax: [1, d.ay != null ? d.ay : (d.lo(qe) + d.hi(qe)) / 2, qe.zc],
      });
      off += d.up;
    }
  }
  // 攤平圖：把每個零件移到一格一格的位置平放。鞋底類的零件轉 90 度讓正面朝外側（看得到鞋墊、中底布的面），
  // 鞋面類的零件維持側面朝外。flat 是 0–1，和爆炸圖的拆開程度一起決定每個零件的位置
  const SLAB = new Set([
    'toppiece',
    'heellift',
    'welt',
    'foxing',
    'tonguelin',
    'tonguelabel',
    'out',
    'shield',
    'air',
    'carrier',
    'mid',
    'mid2',
    'plate',
    'shank',
    'filler',
    'strobel',
    'ins',
    'inskin',
  ]);
  let flatReady = false,
    flatH = 1,
    exNow = 0,
    flatNow = 0;
  const prepFlat = () => {
    flatReady = true;
    const box = new T.Box3(),
      c = new T.Vector3(),
      sz = new T.Vector3(),
      items = [];
    // 每個零件攤平後的範圍：鞋面類用攤開的紙版位置，只算看得到的部分；鞋底類轉 90 度後看正面
    layers
      .slice()
      .reverse()
      .forEach((l) => {
        const ge = l.mesh.geometry;
        if (l.unfold && ge && ge.attributes.fpos) {
          const F = ge.attributes.fpos.array,
            P = ge.attributes.p0.array;
          let x0 = 9,
            x1 = -9,
            y0 = 9,
            y1 = -9;
          for (let i = 0; i < F.length; i += 3) {
            if (l.rg && (P[i] < l.rg[0] || P[i] > l.rg[1])) continue;
            if (l.test && !l.test(P[i], P[i + 1], P[i + 2])) continue;
            x0 = Math.min(x0, F[i]);
            x1 = Math.max(x1, F[i]);
            y0 = Math.min(y0, F[i + 1]);
            y1 = Math.max(y1, F[i + 1]);
          }
          if (x1 < x0) [x0, x1, y0, y1] = [0, 1, -0.2, 0.2];
          items.push({ l, w: x1 - x0, h: y1 - y0, k: [(x0 + x1) / 2, (y0 + y1) / 2, 0], rx: 0 });
          return;
        }
        const py = l.mesh.position.y;
        l.mesh.position.set(0, 0, 0);
        l.mesh.rotation.x = 0;
        l.mesh.updateMatrixWorld(true);
        box.setFromObject(l.mesh);
        l.mesh.position.y = py;
        box.getCenter(c);
        box.getSize(sz);
        g.worldToLocal(c);
        let w = sz.x;
        if (l.rg) {
          const a = Math.max(0, l.rg[0]),
            b = Math.min(1, l.rg[1]);
          c.x = (a + b) / 2;
          w = b - a;
        }
        const slab = SLAB.has(l.k);
        // 轉 90 度之後，零件中心 (x, y, z) 會變成 (x, -z, y)
        items.push({
          l,
          w,
          h: slab ? sz.z : sz.y,
          k: slab ? [c.x, -c.z, c.y] : [c.x, c.y, c.z],
          rx: slab ? Math.PI / 2 : 0,
        });
      });
    // 小零件的格子至少留標籤的寬度，名稱才不會疊在一起
    for (const it of items) it.w = Math.max(it.w, 0.54);
    // 一排一排放，依實際大小，不縮放
    const pad = 0.1,
      lab = 0.09,
      area = items.reduce((a, it) => a + (it.w + pad) * (it.h + pad + lab), 0),
      maxW = Math.max(2.2, Math.sqrt(area * 1.75)),
      rows = [];
    let row = { w: 0, h: 0, its: [] };
    for (const it of items) {
      if (row.its.length && row.w + it.w + pad > maxW) {
        rows.push(row);
        row = { w: 0, h: 0, its: [] };
      }
      row.its.push(it);
      row.w += it.w + pad;
      row.h = Math.max(row.h, it.h + pad + lab);
    }
    rows.push(row);
    const H = rows.reduce((a, r) => a + r.h, 0),
      W = Math.max(...rows.map((r) => r.w));
    flatH = Math.max(H, W / 1.6);
    let y = ymax / 2 + H / 2;
    for (const r of rows) {
      let x = 0.5 - r.w / 2;
      for (const it of r.its) {
        const cx = x + (it.w + pad) / 2,
          cy = y - (r.h - lab) / 2;
        it.l.flat = {
          rx: it.rx,
          p: [cx - it.k[0], cy - it.k[1], -it.k[2]],
          lab: [cx, y - r.h + lab * 0.55, 0],
          c: [cx, cy],
          s: [it.w, it.h],
          slab: it.rx !== 0,
        };
        x += it.w + pad;
      }
      y -= r.h;
    }
  };
  const apply = () => {
    const n = layers.length,
      on = (exNow > 0.02 || flatNow > 0.02) && n > 1,
      f = flatNow;
    if (f > 0 && !flatReady) prepFlat();
    mesh.visible = !on;
    lg.visible = on;
    if (g.userData.shadow) g.userData.shadow.visible = f < 0.5;
    layers.forEach((l) => {
      const fp = l.flat ? l.flat.p : [0, 0, 0];
      l.mesh.position.set(fp[0] * f, l.off * exNow * (1 - f) + fp[1] * f, fp[2] * f);
      l.mesh.rotation.x = l.flat ? l.flat.rx * f : 0;
      if (l.unfold && l.mesh.material && l.mesh.material.uniforms && l.mesh.material.uniforms.uFlat)
        l.mesh.material.uniforms.uFlat.value = f;
    });
    const HtEx = ymax + (exNow > 0.02 && n > 1 ? layers[n - 1].off * exNow : 0);
    g.position.y = -(HtEx * (1 - f) + ymax * f) / 2;
    return HtEx * (1 - f) + flatH * 0.8 * f;
  };
  const setEx = (e) => {
    exNow = e;
    return apply();
  };
  const setFlat = (f) => {
    flatNow = f;
    return apply();
  };
  return {
    g,
    setEx,
    setFlat,
    prepFlat: () => {
      if (!flatReady) prepFlat();
    },
    layers,
    dispose: () => {
      g.traverse((o) => {
        if (o.geometry) o.geometry.dispose();
        if (o.material) {
          for (const k in o.material.uniforms || {}) {
            const v = o.material.uniforms[k].value;
            if (v && v.dispose) v.dispose();
          }
          if (o.material.map) o.material.map.dispose();
          o.material.dispose();
        }
      });
    },
  };
}
export async function open3D(autoEx) {
  const run = ++v3run,
    S0 = S; // 點陣化期間就算切換設計稿，五個面也都取自同一張
  const custom = ['lat', 'med', 'top', 'bot', 'heel'].some(
    (k) => S.views[k] && S.views[k].img && S.imgs && S.imgs[S.views[k].img],
  );
  openModal(
    '3D 預覽',
    `<div class="v3-wrap"><canvas id="v3-cv"></canvas><div class="v3-lab" id="v3-lab"></div><div class="v3-msg" id="v3-msg">正在把五面圖拼成 3D…</div></div>
<div class="v3-bar"><button class="btn small" data-v3="q">斜角</button><button class="btn small" data-v3="lat">外側</button><button class="btn small" data-v3="med">內側</button><button class="btn small" data-v3="heel">後跟</button><button class="btn small" data-v3="top">俯視</button><button class="btn small" data-v3="spin" aria-pressed="false">自動旋轉</button><button class="btn small" data-v3="ex" aria-pressed="false">爆炸圖</button><button class="btn small" data-v3="flat" aria-pressed="false">攤平圖</button><button class="btn small" data-v3="pat" title="把每個零件的外形畫成向量圖，可以下載 SVG 在繪圖軟體裡接著改">紙版向量圖</button><button class="btn small" data-v3="gltf" title="把目前畫面上的零件存成 .gltf，可以用 Blender、Rhino 8 或線上 glTF 檢視器打開">匯出 3D 檔</button><button class="btn small primary" data-v3="png">存成 PNG</button><label class="v3-ex">拆開程度<input type="range" id="v3-ex" min="0" max="100" value="0" aria-label="爆炸圖拆開程度"></label></div>
<p class="muted">拖曳旋轉、滾輪縮放。這是用五面圖輪廓推出來的示意模型，鞋帶、縫線只是貼在表面的圖，細節以平面稿為準。「爆炸圖」會把鞋子由下而上拆成零件：大底、中底（雙色中底會分上下兩層）、中底布、鞋墊、內裡、鞋面，再加上鞋面上每一個有名字的部位（圍條、後跟片、鞋頭片、側飾片、支撐條、鞋眼片、鞋舌、鞋帶等）各自一片，旁邊標出名稱和材料；鞋面和內裡之間另外拆出平常看不到的後跟杯與鞋頭內襯，有開啟的話還有前掌防石墊和推進板；鞋帶是一條條立體的繩子，有齒的大底會長出一顆顆凸塊；中底布、鞋墊和內裡是依鞋型推出來的示意層。${custom ? '你上傳的自己的稿不會套進 3D，這裡用的是打樣台生成的鞋型。' : ''}</p><div id="v3-out"></div>`,
  );
  $('#modal .sheet-m').classList.add('wide');
  const cv = $('#v3-cv'),
    msg = $('#v3-msg'),
    wrap = cv.parentNode;
  const fail = (t) => {
      if (run === v3run && msg && msg.isConnected) msg.textContent = t;
    },
    gone = () => run !== v3run || !cv.isConnected || $('#modal').hidden;
  let T;
  try {
    T = await loadThree();
  } catch (e) {
    fail('3D 元件載入失敗：需要連上網路（cdnjs），或下載的檔案沒通過完整性驗證。');
    return;
  }
  if (gone()) return;
  let R,
    RL = null;
  try {
    R = {};
    for (const k of ['lat', 'med', 'top', 'bot', 'heel']) R[k] = await v3Raster(S0, k, 2);
    try {
      const t = {};
      for (const c of V3KEYS)
        t[c] = { lat: await v3Raster(S0, 'lat', 2, c), med: await v3Raster(S0, 'med', 2, c) };
      RL = t;
    } catch (e) {
      RL = null;
    } // 分層失敗就只給一般 3D
  } catch (e) {
    fail(
      e && e.name === 'SecurityError'
        ? '這個瀏覽器（多半是 Safari）不讓網頁讀取設計稿的圖，請改用 Chrome 或 Edge 開 3D 預覽。'
        : '這個瀏覽器沒辦法把設計稿轉成 3D，請換 Chrome 或 Edge 試試。',
    );
    return;
  }
  if (gone()) return;
  let rd, built;
  const drop = () => {
    if (!rd) return;
    rd.dispose();
    try {
      rd.forceContextLoss();
    } catch (e) {}
  };
  try {
    rd = new T.WebGLRenderer({ canvas: cv, antialias: true, preserveDrawingBuffer: true });
  } catch (e) {
    fail('這台裝置不支援 3D 顯示（WebGL）。');
    return;
  }
  try {
    built = v3Build(T, S0, R, RL);
  } catch (e) {
    drop();
    fail(
      e.message === 'outline'
        ? '這張稿的鞋型輪廓抓不到，沒辦法轉 3D。'
        : '這張稿轉 3D 時出錯了，請重新生成一雙再試。',
    );
    return;
  }
  let alive = true,
    size = null,
    busy = false,
    pngUrl = '';
  const cleanup = () => {
    if (!alive) return;
    alive = false;
    if (pngUrl) URL.revokeObjectURL(pngUrl);
    if (v3kill === cleanup) {
      v3kill = null;
      $('#m-body').onclick = null;
    }
    if (size) window.removeEventListener('resize', size);
    built.dispose();
    drop();
  };
  v3kill = cleanup;
  try {
    msg.textContent = '';
    rd.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
    rd.setClearColor(0xf1f1ee, 1);
    const scene = new T.Scene();
    scene.add(built.g);
    const cam = new T.PerspectiveCamera(30, 1, 0.01, 50);
    const V = {
      q: [0.72, 1.2, 1.8],
      lat: [0, 1.42, 1.8],
      med: [Math.PI, 1.42, 1.8],
      heel: [-Math.PI / 2, 1.42, 1.5],
      top: [-Math.PI / 2, 0.06, 2.35],
    };
    let th = V.q[0],
      ph = V.q[1],
      rad = 1.8,
      spin = false,
      dirty = true,
      ex = 0,
      exT = autoEx ? 1 : 0,
      fl = 0,
      flT = 0,
      Ht = built.setEx(0);
    const canEx = built.layers.length > 1,
      exIn = $('#v3-ex'),
      exBtn = $('#m-body [data-v3="ex"]'),
      flBtn = $('#m-body [data-v3="flat"]'),
      labBox = $('#v3-lab'),
      tmp = new T.Vector3();
    if (!canEx) {
      exIn.disabled = true;
      exBtn.disabled = true;
      flBtn.disabled = true;
    }
    const labs = built.layers.map((l) => {
      const el = document.createElement('span');
      el.innerHTML = esc(l.name) + (l.sub ? `<small>${esc(l.sub)}</small>` : '');
      el.hidden = true;
      labBox.appendChild(el);
      return { l, el, x: 0, y: 0, left: false, on: false };
    });
    const setEx = (v) => {
      ex = cl(v, 0, 1);
      Ht = built.setEx(ex);
      exIn.value = Math.round(ex * 100);
      const on = ex > 0.5;
      exBtn.setAttribute('aria-pressed', on);
      exBtn.classList.toggle('primary', on);
      dirty = true;
    };
    exIn.addEventListener('input', () => {
      exT = exIn.value / 100;
      setEx(exT);
    });
    const placeLabs = () => {
      const w = cv.clientWidth,
        h = cv.clientHeight,
        flat = fl > 0.5,
        show = ex > 0.3 || flat;
      for (const o of labs) {
        o.on = show;
        o.el.hidden = !show;
        if (!show) continue;
        if (flat && o.l.flat) tmp.set(o.l.flat.lab[0], o.l.flat.lab[1], o.l.flat.lab[2]);
        else tmp.set(o.l.ax[0], o.l.ax[1] + o.l.mesh.position.y, o.l.ax[2]);
        tmp.applyMatrix4(built.g.matrixWorld).project(cam);
        o.x = (tmp.x * 0.5 + 0.5) * w;
        o.y = (-tmp.y * 0.5 + 0.5) * h;
        o.left = o.x < w / 2;
      }
      if (flat) {
        // 攤平圖：標籤直接放在每個零件正下方
        for (const o of labs) {
          if (!o.on) continue;
          o.el.style.left = o.x + 'px';
          o.el.style.top = o.y + 'px';
          o.el.style.transform = 'translate(-50%,-50%)';
        }
        return;
      }
      // 零件多時標籤會疊在一起：由上往下排開，至少隔一行
      const vis = labs.filter((o) => o.on).sort((a, b) => a.y - b.y);
      for (let i = 1; i < vis.length; i++) if (vis[i].y < vis[i - 1].y + 19) vis[i].y = vis[i - 1].y + 19;
      {
        const over = vis.length ? vis[vis.length - 1].y - (h - 12) : 0;
        if (over > 0) for (const o of vis) o.y -= over;
      }
      for (const o of vis) {
        o.el.style.left = o.x + 'px';
        o.el.style.top = o.y + 'px';
        o.el.style.transform = o.left ? 'translate(calc(-100% - 10px),-50%)' : 'translate(10px,-50%)';
      }
    };
    size = () => {
      const w = wrap.clientWidth || 600,
        h = Math.round(Math.min(640, Math.max(260, window.innerHeight * 0.6, w * 0.5)));
      rd.setSize(w, h, false);
      cv.style.height = h + 'px';
      cam.aspect = w / h;
      cam.updateProjectionMatrix();
      dirty = true;
    };
    size();
    const place = () => {
      const r = rad * Math.max(1, Ht * 1.32);
      cam.position.set(r * Math.sin(ph) * Math.sin(th), r * Math.cos(ph), r * Math.sin(ph) * Math.cos(th));
      cam.lookAt(0, 0, 0);
    };
    let drag = null;
    cv.addEventListener('pointerdown', (e) => {
      drag = [e.clientX, e.clientY];
      try {
        cv.setPointerCapture(e.pointerId);
      } catch (_) {}
    });
    cv.addEventListener('pointermove', (e) => {
      if (!drag) return;
      th -= (e.clientX - drag[0]) * 0.01;
      ph = cl(ph - (e.clientY - drag[1]) * 0.01, 0.06, Math.PI - 0.06);
      drag = [e.clientX, e.clientY];
      dirty = true;
    });
    const up = () => {
      drag = null;
    };
    cv.addEventListener('pointerup', up);
    cv.addEventListener('pointercancel', up);
    cv.addEventListener(
      'wheel',
      (e) => {
        e.preventDefault();
        rad = cl(rad * (1 + e.deltaY * 0.0012), 1.1, 6);
        dirty = true;
      },
      { passive: false },
    );
    window.addEventListener('resize', size);
    $('#m-body').onclick = async (e) => {
      const b = e.target.closest('[data-v3]');
      if (!b) return;
      const k = b.dataset.v3;
      if (V[k]) {
        [th, ph, rad] = V[k];
        dirty = true;
        return;
      }
      if (k === 'spin') {
        spin = !spin;
        b.setAttribute('aria-pressed', spin);
        b.classList.toggle('primary', spin);
        return;
      }
      if (k === 'ex') {
        if (canEx) {
          exT = exT > 0.5 ? 0 : 1;
          flT = 0;
        }
        return;
      }
      if (k === 'pat' || k === 'patdl') {
        if (!canEx) return;
        try {
          const r = v3Pattern(built, fileBase() + '　紙版');
          if (k === 'patdl') {
            if (!(await saveFile(fileBase() + '-紙版.svg', r.svg)) && alive) toast('存不了檔案');
            else toast('已匯出紙版（.svg）');
            return;
          }
          $('#v3-out').innerHTML =
            `<div class="row"><b>紙版向量圖</b><button class="btn small primary" data-v3="patdl">下載 SVG</button><span class="muted">共 ${r.count} 個零件的外形。這是向量圖，放大不會糊，可以在 Illustrator 等軟體打開修改。</span></div><div class="v3-pat">${r.svg}</div>`;
          $('#v3-out').scrollIntoView({ block: 'nearest' });
        } catch (e) {
          toast('產生紙版時出錯了');
        }
        return;
      }
      if (k === 'flat') {
        if (!canEx) return;
        flT = flT > 0.5 ? 0 : 1;
        if (flT) {
          // 攤平圖固定從外側正面看
          exT = 0;
          spin = false;
          [th, ph, rad] = [0, Math.PI / 2 - 0.001, 1.8];
        } else [th, ph, rad] = V.q;
        return;
      }
      if (k === 'gltf') {
        if (!alive || busy) return;
        busy = true;
        try {
          const blob = v3Gltf(T, built, ex > 0.02);
          if (!(await saveFile(fileBase() + (ex > 0.3 ? '-exploded' : '') + '.gltf', blob)) && alive)
            toast('存不了檔案');
          else toast('已匯出 3D 檔（.gltf）');
        } catch (e) {
          toast('匯出 3D 檔時出錯了');
        } finally {
          busy = false;
        }
        return;
      }
      if (k === 'png') {
        if (!alive || busy) return;
        busy = true;
        try {
          place();
          rd.render(scene, cam);
          placeLabs();
          let out = cv;
          if (labs.some((o) => o.on)) {
            out = document.createElement('canvas');
            out.width = cv.width;
            out.height = cv.height;
            const x = out.getContext('2d'),
              kk = cv.width / (cv.clientWidth || cv.width);
            x.drawImage(cv, 0, 0);
            x.textBaseline = 'middle';
            for (const o of labs) {
              if (!o.on) continue;
              const f1x = `500 ${12 * kk}px ${getComputedStyle(document.body).fontFamily}`,
                f2x = `${11 * kk}px ${getComputedStyle(document.body).fontFamily}`;
              x.font = f1x;
              const w1 = x.measureText(o.l.name).width;
              x.font = f2x;
              const w2 = o.l.sub ? x.measureText(o.l.sub).width + 6 * kk : 0,
                bw = w1 + w2 + 14 * kk,
                bh = 20 * kk,
                bx = o.left ? o.x * kk - 10 * kk - bw : o.x * kk + 10 * kk,
                by = o.y * kk - bh / 2;
              x.fillStyle = 'rgba(255,255,255,.86)';
              x.fillRect(bx, by, bw, bh);
              x.strokeStyle = 'rgba(0,0,0,.14)';
              x.lineWidth = kk;
              x.strokeRect(bx, by, bw, bh);
              x.font = f1x;
              x.fillStyle = '#1A1E1B';
              x.fillText(o.l.name, bx + 7 * kk, o.y * kk);
              if (o.l.sub) {
                x.font = f2x;
                x.fillStyle = '#5C645C';
                x.fillText(o.l.sub, bx + 7 * kk + w1 + 6 * kk, o.y * kk);
              }
            }
          }
          const blob = await new Promise((r) => out.toBlob(r, 'image/png'));
          if (!blob) {
            toast('存不了圖片，請改用截圖');
            return;
          }
          if (!(await saveFile(fileBase() + (ex > 0.3 ? '-3d-exploded.png' : '-3d.png'), blob)) && alive) {
            const o = $('#v3-out');
            if (pngUrl) URL.revokeObjectURL(pngUrl);
            const url = (pngUrl = URL.createObjectURL(blob));
            if (o)
              o.innerHTML = `<p class="muted">手機請長按圖片、電腦請按右鍵，選「儲存圖片」。</p><img class="outimg" src="${url}" alt="3D 預覽">`;
          }
        } finally {
          busy = false;
        }
      }
    };
    const loop = () => {
      if (!alive || gone()) {
        cleanup();
        return;
      }
      if (spin) {
        th += 0.008;
        dirty = true;
      }
      if (Math.abs(exT - ex) > 0.002) setEx(Math.abs(exT - ex) < 0.01 ? exT : ex + (exT - ex) * 0.14);
      if (Math.abs(flT - fl) > 0.002) {
        fl = Math.abs(flT - fl) < 0.01 ? flT : fl + (flT - fl) * 0.14;
        Ht = built.setFlat(fl);
        flBtn.setAttribute('aria-pressed', fl > 0.5);
        flBtn.classList.toggle('primary', fl > 0.5);
        dirty = true;
      }
      if (dirty) {
        place();
        rd.render(scene, cam);
        placeLabs();
        dirty = false;
      }
      requestAnimationFrame(loop);
    };
    requestAnimationFrame(loop);
  } catch (e) {
    cleanup();
    fail('3D 顯示初始化失敗，請關掉再開一次。');
  }
}
$('#b-3d').addEventListener('click', () => open3D());
/* 2027 參考鞋型快捷：開新稿→套整雙組合＋配色→開 3D 爆炸圖；網址結尾加 #p01／#p02／#p03 也會自動叫出 */
export const QUICK27 = [
  ['p01', '襪領越野競速鞋', '襪領等高線越野競速鞋', '白身亮紅漸入黑鞋頭配色'],
  ['p02', '鏤空中底長距離訓練鞋', '鏤空雙層中底長距離訓練鞋', '白身正紅下層中底配色'],
  ['p03', '厚底漸層日常慢跑鞋', '厚底網點漸層日常慢跑鞋', '白身薄荷綠中底配色'],
];
export function quick27(key) {
  const q = QUICK27.find((x) => x[0] === key);
  if (!q) return;
  const ids = [q[2], q[3]].map((n) => (BRANDS.find((b) => b.name === n) || {}).id).filter(Boolean);
  if (ids.length < 2) {
    toast('找不到這個鞋型的元素');
    return;
  }
  set_S(newSheet('run'));
  set_curMatId(S.mats[0].id);
  applyTrends(ids, true);
  renderAll();
  persist();
  toast('已叫出「' + q[1] + '」');
  open3D(true);
}
$('#q27').innerHTML = QUICK27.map(
  (q) => `<button class="btn small" data-q27="${q[0]}">${esc(q[1])}</button>`,
).join('');
$('#q27').addEventListener('click', (e) => {
  const b = e.target.closest('[data-q27]');
  if (b) quick27(b.dataset.q27);
});
{
  const h = String(location.hash || '')
    .slice(1)
    .toLowerCase();
  if (QUICK27.some((q) => q[0] === h)) setTimeout(() => quick27(h), 400);
}
export function openModal(title, html) {
  if (v3kill) v3kill();
  $('#modal .sheet-m').classList.remove('wide');
  $('#m-title').textContent = title;
  $('#m-body').onclick = null;
  $('#m-body').innerHTML = html;
  $('#modal').hidden = false;
  $('#m-close').focus();
}
export function closeModal() {
  $('#modal').hidden = true;
  if (v3kill) v3kill();
}
$('#m-close').addEventListener('click', closeModal);
$('#modal').addEventListener('click', (e) => {
  if (e.target.id === 'modal') closeModal();
});
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    if (!$('#modal').hidden) closeModal();
    else if (addMode) setAdd(false);
  }
});
export function renderAll() {
  renderSheet();
  renderStatus();
  renderPane();
}
