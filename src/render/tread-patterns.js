// 參數化大底紋路：用一個「場」描述紋路，再取等高線畫成線條。
// 同一套做法換不同的場和參數，就能生成鋸齒波、流線、同心圓、干涉波紋、格柵、顆粒等紋路。
// 座標是鞋底視圖自己的座標（x 40–260、y 20–580，鞋頭在上）。只做計算和字串，不碰網頁元素。
import { f1 } from '../core/util.js';
import { rng } from '../core/data.js';

export const TREAD_TYPES = [
  ['none', '基本紋路'],
  ['zigzag', '鋸齒波'],
  ['wave', '橫向波'],
  ['flow', '流線'],
  ['rings', '壓力同心圓'],
  ['ripple', '干涉波紋'],
  ['lattice', '流線格柵'],
  ['studs', '變徑顆粒'],
];
export const TREAD_DEFAULTS = {
  tpType: 'none',
  tpPitch: 12,
  tpAmp: 14,
  tpFreq: 0.07,
  tpWarp: 0.5,
  tpAngle: 0,
  tpSeed: 1,
  tpW: 3,
};
// 各參數的範圍：[最小, 最大, 間距]
export const TREAD_RANGE = {
  tpPitch: [6, 30, 0.5],
  tpAmp: [0, 40, 0.5],
  tpFreq: [0.02, 0.2, 0.005],
  tpWarp: [0, 1, 0.02],
  tpAngle: [-45, 45, 1],
  tpSeed: [1, 999, 1],
  tpW: [1, 6, 0.1],
};

const X0 = 36,
  X1 = 264,
  Y0 = 16,
  Y1 = 584,
  CX = 150,
  CY = 300,
  BALL = [150, 152], // 前掌著地中心
  HEEL = [150, 498]; // 後跟著地中心

const tri = (t) => (2 / Math.PI) * Math.asin(Math.sin(t)); // 三角波，-1 到 1
const num = (v, d) => (Number.isFinite(+v) ? +v : d);

export function treadParams(f) {
  const p = {};
  for (const k in TREAD_DEFAULTS) {
    if (k === 'tpType') p[k] = TREAD_TYPES.some((t) => t[0] === f[k]) ? f[k] : 'none';
    else {
      const [lo, hi] = TREAD_RANGE[k];
      p[k] = Math.max(lo, Math.min(hi, num(f[k], TREAD_DEFAULTS[k])));
    }
  }
  return p;
}

// 平滑的雜訊：幾個方向、頻率不同的正弦波相加，相位由種子決定
function noiseOf(seed) {
  const R = rng(seed * 7919 + 13),
    ws = [];
  for (let i = 0; i < 5; i++) {
    const a = R() * Math.PI * 2,
      k = 0.008 + R() * 0.022;
    ws.push([Math.cos(a) * k, Math.sin(a) * k, R() * Math.PI * 2, 0.5 + R() * 0.5]);
  }
  return (x, y, o) => {
    let s = 0;
    for (const w of ws) s += w[3] * Math.sin(x * w[0] + y * w[1] + w[2] + o);
    return s / 2.2;
  };
}

// 依參數建立場函式，回傳 { F: [主紋路, 間距], G: [次紋路, 間距]（只有格柵有） }
function fieldOf(p) {
  const n = noiseOf(p.tpSeed),
    a = (p.tpAngle * Math.PI) / 180,
    ca = Math.cos(a),
    sa = Math.sin(a),
    wp = p.tpWarp * 34,
    A = p.tpAmp,
    fq = p.tpFreq;
  // 先旋轉，再用雜訊把座標推歪（變形）
  const warp = (x, y) => {
    const dx = x - CX,
      dy = y - CY,
      rx = CX + dx * ca - dy * sa,
      ry = CY + dx * sa + dy * ca;
    return [rx + wp * n(rx, ry, 0), ry + wp * n(rx, ry, 1.9)];
  };
  const dist = (x, y, c) => Math.hypot(x - c[0], (y - c[1]) * 0.8);
  switch (p.tpType) {
    case 'zigzag':
      return { F: [(x, y) => ((q) => q[0] + A * tri(q[1] * fq * 2))(warp(x, y)), p.tpPitch] };
    case 'wave':
      return { F: [(x, y) => ((q) => q[1] + A * Math.sin(q[0] * fq * 1.4))(warp(x, y)), p.tpPitch] };
    case 'flow':
      return {
        F: [(x, y) => ((q) => q[0] + A * 2.4 * n(q[0] * 0.6, q[1] * 1.3, 4.1))(warp(x, y)), p.tpPitch],
      };
    case 'rings':
      return {
        F: [
          (x, y) => {
            const q = warp(x, y),
              d1 = dist(q[0], q[1], BALL),
              d2 = dist(q[0], q[1], HEEL);
            // 平滑地取兩個中心中較近的距離，讓兩組圓在足弓處接在一起
            return -Math.log(Math.exp(-d1 / 26) + Math.exp(-d2 / 26)) * 26 + A * 0.25 * Math.sin(d1 * fq);
          },
          p.tpPitch,
        ],
      };
    case 'ripple':
      return {
        F: [
          (x, y) => {
            const q = warp(x, y);
            return dist(q[0], q[1], BALL) + A * Math.sin(dist(q[0], q[1], HEEL) * fq * 1.6);
          },
          p.tpPitch,
        ],
      };
    case 'lattice': {
      const flow = (x, y) => ((q) => q[0] + A * 2.4 * n(q[0] * 0.6, q[1] * 1.3, 4.1))(warp(x, y));
      return {
        F: [flow, p.tpPitch],
        G: [(x, y) => ((q) => q[1] + A * 0.8 * n(q[0] * 1.2, q[1] * 0.5, 2.3))(warp(x, y)), p.tpPitch * 0.55],
      };
    }
    default:
      return null;
  }
}

// 等高線：在方格上找出場的值跨過各等級的位置，接成折線
function contours(F, pitch, h) {
  const nx = Math.ceil((X1 - X0) / h),
    ny = Math.ceil((Y1 - Y0) / h),
    W = nx + 1,
    v = new Float32Array(W * (ny + 1));
  for (let j = 0; j <= ny; j++)
    for (let i = 0; i <= nx; i++) v[j * W + i] = F(X0 + i * h, Y0 + j * h) / pitch;
  // 每條線段的兩端都落在格線的邊上；用「邊的編號＋等級」當鑰匙把線段接起來
  const pts = new Map(),
    nb = new Map();
  const edgePt = (i, j, horiz, L) => {
    const key = (horiz ? 0 : 1) + ':' + i + ':' + j + ':' + L;
    if (!pts.has(key)) {
      const a = v[j * W + i],
        b = horiz ? v[j * W + i + 1] : v[(j + 1) * W + i],
        t = (L - a) / (b - a || 1e-9);
      pts.set(key, horiz ? [X0 + (i + t) * h, Y0 + j * h] : [X0 + i * h, Y0 + (j + t) * h]);
    }
    return key;
  };
  const link = (a, b) => {
    (nb.get(a) || nb.set(a, []).get(a)).push(b);
    (nb.get(b) || nb.set(b, []).get(b)).push(a);
  };
  for (let j = 0; j < ny; j++)
    for (let i = 0; i < nx; i++) {
      const a = v[j * W + i],
        b = v[j * W + i + 1],
        c = v[(j + 1) * W + i + 1],
        d = v[(j + 1) * W + i],
        lo = Math.ceil(Math.min(a, b, c, d)),
        hi = Math.floor(Math.max(a, b, c, d));
      for (let L = lo; L <= hi; L++) {
        const e = [];
        if (a < L !== b < L) e.push(edgePt(i, j, true, L)); // 上邊
        if (b < L !== c < L) e.push(edgePt(i + 1, j, false, L)); // 右邊
        if (d < L !== c < L) e.push(edgePt(i, j + 1, true, L)); // 下邊
        if (a < L !== d < L) e.push(edgePt(i, j, false, L)); // 左邊
        if (e.length === 2) link(e[0], e[1]);
        else if (e.length === 4) {
          link(e[0], e[1]);
          link(e[2], e[3]);
        }
      }
    }
  // 從端點（只接一條線段的點）開始走，再處理封閉的圈
  const seen = new Set();
  let d = '';
  const walk = (start) => {
    let cur = start,
      prev = null,
      s = '';
    for (;;) {
      seen.add(cur);
      const q = pts.get(cur);
      s += (s ? 'L' : 'M') + f1(q[0]) + ' ' + f1(q[1]);
      const next = (nb.get(cur) || []).find((k) => k !== prev && !seen.has(k));
      if (!next) {
        // 回到起點就把圈封起來
        if (prev && (nb.get(cur) || []).includes(start) && cur !== start && nb.get(start).length === 2)
          s += 'Z';
        break;
      }
      prev = cur;
      cur = next;
    }
    d += s;
  };
  for (const [k, ns] of nb) if (ns.length === 1 && !seen.has(k)) walk(k);
  for (const k of nb.keys()) if (!seen.has(k)) walk(k);
  return d;
}

// 變徑顆粒：交錯排列的圓點，位置隨場變形，越靠近著地中心越大
function studs(p) {
  const n = noiseOf(p.tpSeed),
    a = (p.tpAngle * Math.PI) / 180,
    ca = Math.cos(a),
    sa = Math.sin(a),
    step = p.tpPitch * 1.25,
    wp = p.tpWarp * 16;
  let d = '';
  for (let row = -8, y = Y0 - 80; y < Y1 + 80; y += step * 0.866, row++)
    for (let x = X0 - 80 + (row & 1 ? step / 2 : 0); x < X1 + 80; x += step) {
      const dx = x - CX,
        dy = y - CY,
        px = CX + dx * ca - dy * sa + wp * n(x, y, 0),
        py = CY + dx * sa + dy * ca + wp * n(x, y, 1.9);
      if (px < X0 || px > X1 || py < Y0 || py > Y1) continue;
      const near = Math.min(
          Math.hypot(px - BALL[0], (py - BALL[1]) * 0.8),
          Math.hypot(px - HEEL[0], (py - HEEL[1]) * 0.8),
        ),
        k = Math.exp(-((near / (40 + p.tpAmp * 2.5)) ** 2)),
        r = step * (0.14 + 0.3 * k);
      d += `M${f1(px - r)} ${f1(py)}a${f1(r)} ${f1(r)} 0 1 0 ${f1(r * 2)} 0a${f1(r)} ${f1(r)} 0 1 0 ${f1(-r * 2)} 0Z`;
    }
  return d;
}

const cache = new Map();
// 回傳紋路的 SVG（還沒裁到鞋底外形內，由呼叫的地方裁切）；tpType 是 none 時回傳空字串
export function treadSVG(f, color) {
  const p = treadParams(f);
  if (p.tpType === 'none') return '';
  const key = JSON.stringify(p);
  let g = cache.get(key);
  if (!g) {
    if (p.tpType === 'studs') g = { dots: studs(p) };
    else {
      const fd = fieldOf(p);
      g = { main: contours(fd.F[0], fd.F[1], 4), sub: fd.G ? contours(fd.G[0], fd.G[1], 4) : '' };
    }
    if (cache.size > 40) cache.clear();
    cache.set(key, g);
  }
  if (g.dots) return `<path d="${g.dots}" fill="${color}"/>`;
  return (
    (g.sub
      ? `<path d="${g.sub}" fill="none" stroke="${color}" stroke-width="${f1(p.tpW * 0.45)}" stroke-linecap="round" opacity="0.8"/>`
      : '') +
    `<path d="${g.main}" fill="none" stroke="${color}" stroke-width="${f1(p.tpW)}" stroke-linecap="round" stroke-linejoin="round"/>`
  );
}

// 隨機產生一組紋路參數（R 是 0–1 的亂數函式）
export function randomTread(R, type) {
  const types = TREAD_TYPES.map((t) => t[0]).filter((t) => t !== 'none'),
    pick = (k) => {
      const [lo, hi, st] = TREAD_RANGE[k];
      return Math.round((lo + (hi - lo) * R()) / st) * st;
    };
  const t = type || types[Math.floor(R() * types.length)];
  return {
    tpType: t,
    tpPitch: +(8 + R() * 12).toFixed(1),
    tpAmp: +(6 + R() * 26).toFixed(1),
    tpFreq: +(0.04 + R() * 0.1).toFixed(3),
    tpWarp: +(0.15 + R() * 0.75).toFixed(2),
    tpAngle: Math.round((R() - 0.5) * 50),
    tpSeed: pick('tpSeed'),
    tpW: +(t === 'lattice' ? 2 + R() * 1.5 : 2.2 + R() * 2.6).toFixed(1),
  };
}
