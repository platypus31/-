// 渲染稿風格：把五面圖轉成手繪麥克筆渲染稿的樣子（方格紙、粗輪廓、色塊深淺、結構輔助線）。
// 只做字串處理，不碰網頁元素。
import { G, esc, f1 } from '../core/util.js';
import { shade } from '../core/color.js';
import { rng } from '../core/data.js';

const INK = '#241a1a';
const W = 1400,
  H = 990;

// 各視圖在渲染稿上的位置：[x, y, 寬, 高]；m: true 表示左右鏡射（另一腳）
export const RENDER_BOXES = [
  { k: 'lat', box: [40, 44, 830, 400] },
  { k: 'bot', box: [905, 30, 215, 440], m: true },
  { k: 'bot', box: [1140, 30, 215, 440] },
  { k: 'heel', box: [50, 560, 240, 330] },
  { k: 'top', box: [330, 505, 195, 440], m: true },
  { k: 'top', box: [540, 505, 195, 440] },
  { k: 'med', box: [770, 545, 600, 350] },
];

// 把純色填色換成由亮到暗的漸層，模擬麥克筆上色的深淺。純黑、純白不換（遮罩和留白會用到）。
export function markerFills(inner, pre) {
  const used = new Set();
  const body = inner.replace(/fill="#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})"/g, (m, h) => {
    if (h.length === 3) h = h.replace(/./g, '$&$&');
    h = h.toLowerCase();
    if (h === '000000' || h === 'ffffff') return m;
    used.add(h);
    return `fill="url(#${pre}mk${h})"`;
  });
  let defs = '';
  for (const h of used)
    defs += `<linearGradient id="${pre}mk${h}" x1="0.1" y1="0" x2="0.4" y2="1"><stop offset="0" stop-color="${shade('#' + h, 0.3)}"/><stop offset="0.45" stop-color="#${h}"/><stop offset="1" stop-color="${shade('#' + h, -0.3)}"/></linearGradient>`;
  return { defs, body };
}

// 手繪效果：線條輕微抖動，外圍加一圈粗輪廓
function sketchFilter(id, vb, seed) {
  const [x, y, w, h] = vb;
  return `<filter id="${id}" filterUnits="userSpaceOnUse" x="${x - 12}" y="${y - 12}" width="${w + 24}" height="${h + 24}" color-interpolation-filters="sRGB"><feTurbulence type="fractalNoise" baseFrequency="0.016" numOctaves="2" seed="${seed}" result="n"/><feDisplacementMap in="SourceGraphic" in2="n" scale="2.6" xChannelSelector="R" yChannelSelector="G" result="d"/><feMorphology in="d" operator="dilate" radius="1.5" result="fat"/><feColorMatrix in="fat" type="matrix" values="0 0 0 0 0.14  0 0 0 0 0.1  0 0 0 0 0.1  0 0 0 1 0" result="ol"/><feMerge><feMergeNode in="ol"/><feMergeNode in="d"/></feMerge></filter>`;
}

const line = (a, b, ext0, ext1) => {
  // 通過 a、b 兩點的直線，兩端各延伸 ext0、ext1
  const dx = b[0] - a[0],
    dy = b[1] - a[1],
    L = Math.hypot(dx, dy) || 1,
    ux = dx / L,
    uy = dy / L;
  return `M${f1(a[0] - ux * ext0)} ${f1(a[1] - uy * ext0)}L${f1(b[0] + ux * ext1)} ${f1(b[1] + uy * ext1)}`;
};

// 側面圖的結構輔助線和地面線（座標是側面圖自己的座標）
function sideGuides(g, seed) {
  const R = rng(seed),
    j = (n) => (R() - 0.5) * n,
    X0 = 58,
    X1 = 558;
  let d = '';
  if (g && typeof g.TL === 'function' && typeof g.BT === 'function') {
    const TL = (x) => [x, g.TL(x)],
      BT = (x) => [x, g.BT(x)];
    d += line(BT(X1 - 70), BT(X1 - 8), 16 + j(8), 78 + j(18)); // 鞋頭翹度
    d += line(TL(X1 - 62), TL(X1 - 14), 24 + j(8), 84 + j(18)); // 鞋頭上緣
    d += line(TL(X0 + 70), TL(X0 + 120), 88 + j(16), 30 + j(10)); // 鞋口
    d += line(TL(X0 + 8), TL(X0 + 40), 62 + j(12), 16 + j(8)); // 後跟上緣
    d += line([X0 - 4 + j(4), g.BT(X0 + 10)], [X0 + 4 + j(4), g.TL(X0 + 8)], 34 + j(8), 60 + j(12)); // 後跟垂線
    d += line(BT(X0 + 40), BT(X0 + 6), 6, 44 + j(12)); // 後跟翹度
    if (Number.isFinite(g.tx) && Number.isFinite(g.ty))
      d += line([g.tx + 46, g.TL(g.tx + 46)], [g.tx, g.ty], 20 + j(8), 74 + j(14)); // 鞋舌
  }
  const ground =
    `M${f1(96 + j(20))} ${G + 13}H${f1(330 + j(30))}` + `M${f1(372 + j(20))} ${G + 13}H${f1(540 + j(30))}`;
  return (
    `<ellipse cx="308" cy="${G + 3}" rx="258" ry="5" fill="#1c1414" opacity="0.2"/>` +
    `<path d="${d}" fill="none" stroke="${INK}" stroke-width="0.95" stroke-linecap="round" opacity="0.9"/>` +
    `<path d="${ground}" fill="none" stroke="${INK}" stroke-width="1.5" stroke-linecap="round"/>`
  );
}

// 俯視、鞋底、後跟圖的輔助線：中軸線和幾條外伸的短線
function axisGuides(vb, seed, short) {
  const R = rng(seed),
    j = (n) => (R() - 0.5) * n,
    [x, y, w, h] = vb,
    cx = x + w / 2;
  let d = `M${f1(cx + j(3))} ${f1(y + 2)}L${f1(cx + j(3))} ${f1(y + h - 2)}`;
  if (!short) {
    d += `M${f1(x + w * 0.16)} ${f1(y + h * 0.1)}l${f1(-20 + j(8))} ${f1(-22 + j(8))}`;
    d += `M${f1(x + w * 0.84)} ${f1(y + h * 0.1)}l${f1(20 + j(8))} ${f1(-22 + j(8))}`;
    d += `M${f1(x + w * 0.12)} ${f1(y + h * 0.62)}l${f1(-22 + j(8))} ${f1(10 + j(8))}`;
    d += `M${f1(x + w * 0.88)} ${f1(y + h * 0.62)}l${f1(22 + j(8))} ${f1(10 + j(8))}`;
  }
  return `<path d="${d}" fill="none" stroke="${INK}" stroke-width="0.9" stroke-linecap="round" opacity="0.8"/>`;
}

/**
 * 組出整張渲染稿。
 * o.inner(k, pre)：回傳某個視圖的 SVG 內容；o.vb(k)：該視圖的座標範圍 [x, y, 寬, 高]
 * o.shown(k)：這個視圖要不要畫；o.geo：側面幾何（畫輔助線用）；o.seed：款式種子
 * o.title、o.sub：左下角的標題與說明；o.chips：[{ hex, label }] 配色色票
 * o.extraDefs：材質花紋等額外定義；o.pre：id 前綴；o.w、o.h：輸出尺寸
 */
export function markerSheet(o) {
  const pre = o.pre || 'r';
  let defs =
    `<pattern id="${pre}grid" width="35" height="35" patternUnits="userSpaceOnUse"><path d="M35 0H0V35" fill="none" stroke="#d8d5ce" stroke-width="1"/></pattern>` +
    (o.extraDefs || '');
  let body = '';
  RENDER_BOXES.forEach((b, i) => {
    if (o.shown && !o.shown(b.k)) return;
    const vb = o.vb(b.k),
      [vx, vy, vw, vh] = vb,
      [bx, by, bw, bh] = b.box,
      s = Math.min(bw / vw, bh / vh),
      ox = bx + (bw - vw * s) / 2 - vx * s,
      oy = by + (bh - vh * s) / 2 - vy * s,
      id = `${pre}v${i}`,
      mk = markerFills(o.inner(b.k, id), id),
      side = b.k === 'lat' || b.k === 'med';
    defs += mk.defs + sketchFilter(id + 'f', vb, 3 + i * 7 + (o.seed % 50));
    const tf = b.m
      ? `translate(${f1(ox + (2 * vx + vw) * s)} ${f1(oy)}) scale(${(-s).toFixed(4)} ${s.toFixed(4)})`
      : `translate(${f1(ox)} ${f1(oy)}) scale(${s.toFixed(4)})`;
    // 內側圖本身已經左右翻過，輔助線跟著翻
    const guides = side
      ? b.k === 'med'
        ? `<g transform="translate(600 0) scale(-1 1)">${sideGuides(o.geo, o.seed + 11)}</g>`
        : sideGuides(o.geo, o.seed)
      : axisGuides(vb, o.seed + i, b.k === 'heel');
    body += `<g transform="${tf}">${guides}<g filter="url(#${id}f)">${mk.body}</g></g>`;
  });
  let cap = '';
  if (o.title)
    cap += `<text x="52" y="944" font-size="22" font-weight="700" font-style="italic" fill="${INK}">${esc(o.title)}</text>`;
  if (o.sub)
    cap += `<text x="52" y="968" font-size="13" fill="#6b625c" letter-spacing="1">${esc(o.sub)}</text>`;
  (o.chips || []).slice(0, 6).forEach((c, i) => {
    const x = 800 + i * 96;
    cap += `<rect x="${x}" y="920" width="84" height="30" rx="2" fill="${c.hex}" stroke="${INK}" stroke-width="1.2"/>`;
    if (c.label) cap += `<text x="${x}" y="966" font-size="11" fill="#4a423e">${esc(c.label)}</text>`;
  });
  return (
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${H}"${o.w ? ` width="${o.w}" height="${o.h}"` : ''} font-family="'Noto Sans TC','PingFang TC','Microsoft JhengHei',sans-serif">` +
    `<defs>${defs}</defs><rect width="${W}" height="${H}" fill="#f4f2ed"/><rect width="${W}" height="${H}" fill="url(#${pre}grid)"/>` +
    body +
    cap +
    '</svg>'
  );
}
