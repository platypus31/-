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

// 手繪效果：線條輕微抖動；依整個外形算出明暗（邊緣朝光的一側亮、背光的一側暗），讓形體有體積；
// 外圍加一圈粗輪廓，右下側再加重一點，線條才有輕重
function sketchFilter(id, vb, seed) {
  const [x, y, w, h] = vb;
  return (
    `<filter id="${id}" filterUnits="userSpaceOnUse" x="${x - 12}" y="${y - 12}" width="${w + 24}" height="${h + 24}" color-interpolation-filters="sRGB">` +
    `<feTurbulence type="fractalNoise" baseFrequency="0.016" numOctaves="2" seed="${seed}" result="n"/>` +
    `<feDisplacementMap in="SourceGraphic" in2="n" scale="2.6" xChannelSelector="R" yChannelSelector="G" result="d"/>` +
    `<feGaussianBlur in="d" stdDeviation="7" result="hb"/>` +
    `<feDiffuseLighting in="hb" surfaceScale="9" diffuseConstant="1.24" lighting-color="#fff" result="lt"><feDistantLight azimuth="235" elevation="54"/></feDiffuseLighting>` +
    `<feComposite in="d" in2="lt" operator="arithmetic" k1="1" k2="0" k3="0" k4="0" result="lit"/>` +
    `<feMorphology in="d" operator="dilate" radius="1.3" result="fat"/>` +
    `<feOffset in="fat" dx="0.7" dy="1.1" result="fat2"/>` +
    `<feMerge result="fm"><feMergeNode in="fat"/><feMergeNode in="fat2"/></feMerge>` +
    `<feColorMatrix in="fm" type="matrix" values="0 0 0 0 0.14  0 0 0 0 0.1  0 0 0 0 0.1  0 0 0 1 0" result="ol"/>` +
    `<feMerge><feMergeNode in="ol"/><feMergeNode in="lit"/></feMerge></filter>`
  );
}

// 單一零件的效果：依零件自己的外形算明暗（看得出每一片鼓起來），下方加投影（看得出誰壓在誰上面）
// kind：gloss 光滑材質（多一道銳利反光）、fabric 織物（表面加細顆粒）、其他只有明暗
function partFilter(id, vb, blur, lift, kind) {
  // 用位移和模糊做明暗（不用打光濾鏡：左右翻轉的視圖裡打光會失效）
  const [x, y, w, h] = vb,
    edge = (src, dx, dy, color, op, name) =>
      `<feOffset in="${src}" dx="${dx}" dy="${dy}" result="${name}o"/><feComposite in="SourceAlpha" in2="${name}o" operator="out" result="${name}e"/>` +
      `<feFlood flood-color="${color}" flood-opacity="${op}" result="${name}c"/><feComposite in="${name}c" in2="${name}e" operator="in" result="${name}"/>`;
  let extra = '',
    nodes = '';
  if (kind === 'gloss') {
    extra =
      `<feGaussianBlur in="SourceAlpha" stdDeviation="0.7" result="b2"/>` +
      edge('b2', 1.5, 1.5, '#ffffff', 0.85, 'sp');
    nodes = '<feMergeNode in="sp"/>';
  } else if (kind === 'fabric') {
    extra =
      `<feTurbulence type="fractalNoise" baseFrequency="1.05" numOctaves="1" seed="4" result="gn"/>` +
      `<feColorMatrix in="gn" type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 -1.1 0.56" result="ga"/>` +
      `<feComposite in="ga" in2="SourceAlpha" operator="in" result="gr"/>`;
    nodes = '<feMergeNode in="gr"/>';
  }
  return (
    `<filter id="${id}" filterUnits="userSpaceOnUse" x="${x - 12}" y="${y - 12}" width="${w + 24}" height="${h + 24}" color-interpolation-filters="sRGB">` +
    `<feGaussianBlur in="SourceAlpha" stdDeviation="${blur}" result="b"/>` +
    edge('b', -lift, -lift, '#120a0a', 0.42, 'dk') + // 右下邊緣壓暗
    edge('b', lift, lift, '#ffffff', kind === 'gloss' ? 0.6 : 0.45, 'lt') + // 左上邊緣提亮
    extra +
    `<feGaussianBlur in="SourceAlpha" stdDeviation="1" result="sb"/><feOffset in="sb" dx="0.8" dy="1.6" result="so"/>` +
    `<feComponentTransfer in="so" result="sh"><feFuncA type="linear" slope="0.36"/></feComponentTransfer>` +
    `<feMerge><feMergeNode in="sh"/><feMergeNode in="SourceGraphic"/>${nodes}<feMergeNode in="dk"/><feMergeNode in="lt"/></feMerge></filter>`
  );
}
const GLOSS = new Set(['tpu', 'leather', 'rubber', 'metal']);
const FABRIC = new Set(['knit', 'mesh', 'nylon', 'wool', 'suede', 'jute']);
const kindOfTex = (t) => (GLOSS.has(t) ? 'g' : FABRIC.has(t) ? 'f' : 'p');
// 一張視圖要用到的幾個零件濾鏡：一般、光滑、織物、繩類
const partFilters = (id, vb) =>
  partFilter(id + 'pp', vb, 2.2, 2.2) +
  partFilter(id + 'pg', vb, 2.2, 2.2, 'gloss') +
  partFilter(id + 'pf', vb, 2.2, 2.2, 'fabric') +
  partFilter(id + 'pl', vb, 0.7, 0.8);

// 側面圖的零件各自套上零件效果。鞋帶和纜線用較強的一組，看起來是圓的、浮在鞋面上
const NO_FX = new Set(['bridge', 'air', 'lining', 'panels', 'closure', 'reflect']);
const ROPE = new Set(['laces', 'cables']);
// texOf(零件名)：回傳該零件的材質代號，用來決定是光滑還是織物
export function markerParts(body, id, texOf) {
  return body.replace(new RegExp(`<(g|path) id="${id}_([A-Za-z0-9]+)"`, 'g'), (m, tag, part) => {
    if (NO_FX.has(part)) return m;
    const k = ROPE.has(part) ? 'l' : texOf ? kindOfTex(texOf(part)) : 'p';
    return `${m} filter="url(#${id}p${k})"`;
  });
}
// 俯視、後跟圖的零件沒有各自的名稱，改成每一塊上了色的面都套零件效果
export function markerPanels(body, id) {
  return body.replace(
    new RegExp(`<path ((?:(?!/>)[^>])*?fill="url\\(#${id}mk[0-9a-f]{6}\\)")`, 'g'),
    (m, rest) => (rest.includes('filter=') ? m : `<path filter="url(#${id}pp)" ${rest}`),
  );
}
// 鞋帶上下交錯：原本整組鞋帶是「先畫全部的深色底、再畫全部的鞋帶」，交叉處分不出上下。
// 改成一段一段畫（每段自己帶深色底），後畫的就會壓在先畫的上面；每一排交換順序，左右輪流在上
export function interlace(body) {
  return body.replace(
    /<path d="([^"]+)"( fill="none" stroke="#000" stroke-opacity="\.45"[^>]*)\/><path d="\1"([^>]*)\/>(?:<path d="\1"([^>]*)\/>)?/g,
    (m, d, under, over, pop) => {
      const subs = d.split(/(?=M)/).filter(Boolean);
      if (subs.length < 2) return m;
      const casing = under.replace('stroke-opacity=".45"', 'stroke-opacity=".8"');
      for (let i = 2; i + 1 < subs.length; i += 4) [subs[i], subs[i + 1]] = [subs[i + 1], subs[i]];
      return subs
        .map(
          (sd) => `<path d="${sd}"${casing}/><path d="${sd}"${over}/>${pop ? `<path d="${sd}"${pop}/>` : ''}`,
        )
        .join('');
    },
  );
}

// 側面圖的亮部：中底鼓起來的稜線留白、下半部壓暗，鞋面上緣留白（座標是側面圖自己的座標）
function sideHighlights(g, id, eyelets) {
  if (!g || typeof g.ST !== 'function' || typeof g.BT !== 'function' || !g.soleD)
    return { defs: '', body: '' };
  const band = (t0, t1, xa, xb) => {
    let up = '',
      dn = '';
    for (let x = xa; x <= xb; x += 6) {
      const a = g.ST(x),
        b = g.BT(x);
      up += (up ? 'L' : 'M') + f1(x) + ' ' + f1(a + (b - a) * t0);
      dn = 'L' + f1(x) + ' ' + f1(a + (b - a) * t1) + dn;
    }
    return up + dn + 'Z';
  };
  const ridge = (t, xa, xb) => {
    let d = '';
    for (let x = xa; x <= xb; x += 6)
      d += (d ? 'L' : 'M') + f1(x) + ' ' + f1(g.ST(x) + (g.BT(x) - g.ST(x)) * t);
    return d;
  };
  let body =
    `<g clip-path="url(#${id}hs)">` +
    `<path d="${band(0.62, 1.05, 50, 566)}" fill="#1a1010" opacity="0.2"/>` +
    `<path d="${band(0.16, 0.36, 50, 566)}" fill="#fff" opacity="0.2"/>` +
    `<path d="${ridge(0.27, 96, 300)}M${f1(330)} ${f1(g.ST(330) + (g.BT(330) - g.ST(330)) * 0.27)}${ridge(0.27, 330, 500).replace(/^M[^L]*/, '')}" fill="none" stroke="#fff" stroke-width="2.4" stroke-linecap="round" opacity="0.62"/>` +
    '</g>';
  let defs = `<clipPath id="${id}hs"><path d="${g.soleD}"/></clipPath>`;
  if (g.upperD && typeof g.TL === 'function') {
    // 鞋面：沿上緣往下一點的留白筆觸
    let d = '';
    for (let x = 330; x <= 500; x += 8) d += (d ? 'L' : 'M') + f1(x) + ' ' + f1(g.TL(x) + 9);
    defs += `<clipPath id="${id}hu"><path d="${g.upperD}"/></clipPath>`;
    body += `<g clip-path="url(#${id}hu)"><path d="${d}" fill="none" stroke="#fff" stroke-width="3.2" stroke-linecap="round" opacity="0.5"/></g>`;
  }
  // 金屬鞋眼：深色外圈、亮色環、中間的孔、一點反光
  if (eyelets && Array.isArray(g.eye))
    for (const e of g.eye) {
      if (!Array.isArray(e) || !Number.isFinite(e[0]) || !Number.isFinite(e[1])) continue;
      const [x, y] = e;
      body += `<circle cx="${f1(x)}" cy="${f1(y)}" r="3.3" fill="#241a1a"/><circle cx="${f1(x)}" cy="${f1(y)}" r="2.5" fill="#d9d6d0"/><circle cx="${f1(x)}" cy="${f1(y)}" r="1.25" fill="#2e2424"/><circle cx="${f1(x - 0.9)}" cy="${f1(y - 0.9)}" r="0.7" fill="#fff"/>`;
    }
  return { defs, body };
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
 * o.texOf(零件名)：零件的材質代號；o.eyelets：要不要畫金屬鞋眼；o.sole：{ outline, color } 鞋底外形與大底色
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
      mk = markerFills(interlace(o.inner(b.k, id)), id),
      side = b.k === 'lat' || b.k === 'med',
      hl = side ? sideHighlights(o.geo, id, o.eyelets) : { defs: '', body: '' };
    defs += mk.defs + hl.defs + sketchFilter(id + 'f', vb, 3 + i * 7 + (o.seed % 50));
    if (side) {
      defs += partFilters(id, vb);
      mk.body = markerParts(mk.body, id, o.texOf);
    } else if (b.k === 'top' || b.k === 'heel') {
      defs += partFilter(id + 'pp', vb, 2.2, 2.2);
      mk.body = markerPanels(mk.body, id);
    } else if (b.k === 'bot' && o.sole && o.sole.outline) {
      // 鞋底邊緣的一圈齒：把外形放大一點，用粗虛線畫
      mk.body =
        `<g transform="translate(300 0) scale(-1 1)"><path d="${o.sole.outline}" transform="translate(150 300) scale(1.1 1.045) translate(-150 -300)" fill="none" stroke="${o.sole.color || INK}" stroke-width="11" stroke-dasharray="10 5"/></g>` +
        mk.body;
    }
    // 內側圖本身已經左右翻過，亮部跟著翻
    const hlBody =
      hl.body && b.k === 'med' ? `<g transform="translate(600 0) scale(-1 1)">${hl.body}</g>` : hl.body;
    // 左右鏡射放在濾鏡裡面做，濾鏡本身不翻（翻了打光會失效）
    const tf = `translate(${f1(ox)} ${f1(oy)}) scale(${s.toFixed(4)})`,
      flip = b.m ? ` transform="translate(${f1(2 * vx + vw)} 0) scale(-1 1)"` : '';
    // 內側圖本身已經左右翻過，輔助線跟著翻
    const guides = side
      ? b.k === 'med'
        ? `<g transform="translate(600 0) scale(-1 1)">${sideGuides(o.geo, o.seed + 11)}</g>`
        : sideGuides(o.geo, o.seed)
      : axisGuides(vb, o.seed + i, b.k === 'heel');
    body += `<g transform="${tf}">${guides}<g filter="url(#${id}f)"><g${flip}>${mk.body}${hlBody}</g></g></g>`;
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
