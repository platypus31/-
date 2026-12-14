// 設計稿版面
import { G, RED, cl, esc, f1, uid } from '../core/util.js';
import { isHex } from '../core/color.js';
import { AIFLAT, swDefs, swOk } from './swatches.js';
import { CATS, PART_ORDER, ROLE, partsOf, rng } from '../core/data.js';
import { guessTex, palette } from '../library/libraries.js';
import { geo } from '../core/geometry.js';
import { bottomSVG, heelGeo, heelSVG, outlOf, sideSVG, topSVG } from './views.js';
import { markerSheet } from './marker-style.js';
// 下面這些來自執行順序較後面的模組（循環相依），只能在函式裡使用
import { BRANDS, S, TRENDS, benchFillsSVG, bnMigrate, recolored, renderSheet, sheetEl } from '../main.js';

/* ---------- sheet layout ---------- */
export const VIEWS = {
  lat: { n: 'LATERAL', box: [520, 120, 860, 470] },
  med: { n: 'MEDIAL', box: [520, 600, 460, 250] },
  top: { n: 'TOP VIEW', box: [995, 600, 185, 370] },
  bot: { n: 'BOTTOM', box: [1195, 600, 185, 370] },
  heel: { n: 'HEEL', box: [20, 660, 270, 290] },
};
export function vbOf(k, st) {
  if (k === 'lat' || k === 'med') return [0, -40, 600, 350];
  if (k === 'heel') {
    const h = heelGeo(st);
    return [20, h.top - 40, 290, h.Gd + 14 - (h.top - 40)];
  }
  return [0, 20, 300, 570];
}
export function vt(k, st) {
  const [bx, by, bw, bh] = VIEWS[k].box,
    [vx, vy, vw, vh] = vbOf(k, st),
    s = Math.min(bw / vw, bh / vh);
  return { s, ox: bx + (bw - vw * s) / 2 - vx * s, oy: by + (bh - vh * s) / 2 - vy * s };
}
export function viewInner(k, S, col, pre) {
  const st = S.style;
  if (k === 'lat') return sideSVG(st, col, pre, true);
  if (k === 'med') return `<g transform="translate(600 0) scale(-1 1)">${sideSVG(st, col, pre, false)}</g>`;
  if (k === 'top') return topSVG(st, col, pre);
  if (k === 'bot') return bottomSVG(st, col, pre);
  return heelSVG(st, col, pre, S.heelMM);
}
export const CODE = [
  '#E6197A',
  '#CBBB9A',
  '#8DBBF5',
  '#D4F51E',
  '#7A0BB3',
  '#219A38',
  '#1432B0',
  '#F28C28',
  '#00B3B3',
  '#8B5A2B',
  '#FF69B4',
  '#6E6E6E',
];
export const codeColor = (S, id) => {
  const i = S.mats.findIndex((m) => m.id === id);
  return i < 0 ? '#D9D9D9' : CODE[i % CODE.length];
};
export const colorFn = (S) => {
  const g = (p) => {
    const m = S.mats.find((x) => x.id === S.assign[p]);
    if (S.blockMode) return m ? codeColor(S, m.id) : '#D9D9D9';
    return m && isHex(m.hex) ? m.hex : '#D9D9D9';
  };
  g.tex = (p) => {
    if (S.blockMode) return 'flat';
    const m = S.mats.find((x) => x.id === S.assign[p]);
    if (m && !AIFLAT && swOk(S, m)) return 'sw:' + m.id;
    return m ? m.tex || guessTex(m.name) : 'leather';
  };
  return g;
};
export const matNo = (S, id) => {
  const i = S.mats.findIndex((m) => m.id === id);
  return i < 0 ? 0 : i + 1;
};
export function matLine(m) {
  const a = [m.name, m.vendor, m.code || m.cname].map((x) => String(x || '').trim()).filter(Boolean);
  return a.join(' / ') || '（未命名材料）';
}
export function textW(s) {
  let w = 0;
  for (const ch of s) w += /[\u0000-ÿ]/.test(ch) ? 0.56 : 1;
  return w;
}
export const imgCache = new Map();
export function imgURL(S, id, embed) {
  const data = S.imgs && S.imgs[id];
  if (!data) return '';
  if (embed) return data;
  if (!imgCache.has(data)) {
    try {
      const b = dataToBlob(data);
      imgCache.set(data, URL.createObjectURL(b));
    } catch (e) {
      imgCache.set(data, data);
    }
  }
  return imgCache.get(data);
}
export function dataToBlob(d) {
  const [h, b] = d.split(',');
  const mime = (h.match(/data:([^;]+)/) || [])[1] || 'image/png';
  const bin = atob(b);
  const u = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i);
  return new Blob([u], { type: mime });
}
export function genOpts(S) {
  S.opts = [0, 1].map(() => {
    const pal = palette(rng(Math.floor(Math.random() * 1e9))),
      cols = {};
    for (const m of S.mats) {
      const p = PART_ORDER.find((pp) => S.assign[pp] === m.id);
      if (!p) continue;
      const c = pal[ROLE[p]];
      if (c) cols[m.id] = { hex: c.hex, code: c.code, cname: c.cname };
    }
    return { cols };
  });
}
export function optSheet(S, i) {
  if (i === 0) return S;
  const op = S.opts[i - 1];
  return Object.assign({}, S, { mats: S.mats.map((m) => Object.assign({}, m, (op && op.cols[m.id]) || {})) });
}
export function buildOptions(S, o) {
  if (S.opts.length < 2) genOpts(S);
  let s = '';
  for (let i = 0; i < 3; i++) {
    const S2 = optSheet(S, i),
      col = colorFn(S2),
      x0 = 20 + i * 460,
      pre = (o.embed ? 'e' : 'i') + 'op' + i;
    s += `<text x="${x0}" y="152" font-size="24" font-weight="700" font-style="italic" fill="#222" letter-spacing="1">OPTION ${'ABC'[i]}</text>`;
    s += `<g transform="translate(${x0} ${f1(160 + 40 * 0.73)}) scale(.73)">${sideSVG(S2.style, col, pre, true)}</g>`;
    s += `<g transform="translate(${x0 + 300} 420) scale(.3)">${topSVG(S2.style, col, pre + 't')}</g>`;
    S2.mats.forEach((m, j) => {
      const y = 455 + j * 30;
      if (y > 960) return;
      const t = `${j + 1}. ${[m.name, m.code || m.cname].filter(Boolean).join(' / ')}`;
      s += `<rect x="${x0}" y="${y - 14}" width="20" height="20" rx="3" fill="${isHex(m.hex) ? m.hex : '#ddd'}" stroke="#bbb"/><text x="${x0 + 28}" y="${y + 1}" font-size="${textW(t) > 17 ? 13 : 15}" fill="#333">${esc(t)}</text>`;
    });
  }
  return s;
}
// 渲染稿版型：同一雙鞋用手繪麥克筆風格呈現（給提案用；不放編號標註和材料表）
function buildRender(S, o, col, P) {
  const H = S.header,
    C = CATS[S.style.cat],
    chips = [];
  for (const m of S.mats)
    if (isHex(m.hex) && !chips.some((c) => c.hex === m.hex)) chips.push({ hex: m.hex, label: m.code || '' });
  return markerSheet({
    pre: P + 'r',
    w: o.w,
    h: o.h,
    extraDefs: swDefs(S, o),
    inner: (k, pre) => (k === 'heel' ? heelSVG(S.style, col, pre, 0, true) : viewInner(k, S, col, pre)), // 渲染稿不標後跟高度
    vb: (k) => vbOf(k, S.style),
    shown: (k) => !(S.views[k] && S.views[k].show === false),
    geo: geo(S.style),
    texOf: (part) => (S.mats.find((m) => m.id === S.assign[part]) || {}).tex,
    eyelets: !S.style.f.lacing || S.style.f.lacing === 'std',
    sole: { outline: outlOf(S.style), color: col('outsole') },
    seed: S.style.seed || 1,
    title: H.title || H.code || C.n,
    sub: [C.g + ' · ' + C.n, H.season, H.designer].filter(Boolean).join('　'),
    chips,
  });
}
export function buildSheet(S, o) {
  o = o || {};
  const H = S.header,
    col = colorFn(S),
    P = o.embed ? 'e' : 'i';
  if (S.layout === 'render') return buildRender(S, o, col, P);
  let s = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1400 990"${o.w ? ` width="${o.w}" height="${o.h}"` : ''} font-family="'Noto Sans TC','PingFang TC','Microsoft JhengHei',sans-serif"><rect width="1400" height="990" fill="#fff"/>`;
  {
    const sd = swDefs(S, o);
    if (sd) s += `<defs>${sd}</defs>`;
  }
  s += `<g stroke="#111" stroke-width="1.6" fill="none"><rect x="20" y="18" width="1360" height="92"/><line x1="20" y1="64" x2="1240" y2="64"/><line x1="300" y1="18" x2="300" y2="110"/><line x1="660" y1="18" x2="660" y2="110"/><line x1="990" y1="18" x2="990" y2="110"/><line x1="1240" y1="18" x2="1240" y2="110"/></g>`;
  const cell = (x, y, t, anchor) =>
    `<text x="${x}" y="${y}" font-size="23" fill="#111" text-anchor="${anchor || 'middle'}">${esc(t)}</text>`;
  s +=
    cell(38, 50, '季節 : ' + (H.season || ''), 'start') +
    cell(480, 50, '編號： ' + (H.code || '')) +
    cell(825, 50, '楦頭： ' + (H.last || '')) +
    cell(1115, 50, '大底： ' + (H.sole || ''));
  s +=
    cell(38, 96, '樣品尺寸：' + (H.size || ''), 'start') +
    cell(480, 96, '單位：' + (H.unit || '')) +
    cell(825, 96, '設計師：' + (H.designer || ''));
  const C = CATS[S.style.cat];
  s += `<text x="1115" y="94" font-size="17" fill="#666" text-anchor="middle" letter-spacing="1">${C.g} · ${esc(C.n)}</text>`;
  if (S.header.logo && S.imgs && S.imgs[S.header.logo])
    s += `<image href="${imgURL(S, S.header.logo, o.embed)}" x="1250" y="24" width="120" height="80" preserveAspectRatio="xMidYMid meet"/>`;
  else if (H.brand)
    s += `<text x="1310" y="74" font-size="${textW(H.brand) > 6 ? 16 : 24}" font-weight="700" fill="#111" text-anchor="middle">${esc(H.brand)}</text>`;
  if (S.layout === 'options') {
    s += buildOptions(S, o);
    const tn2 = (S.trends || [])
      .map(
        (id) =>
          (
            TRENDS.find((x) => x.id === id) ||
            BRANDS.find((x) => x.id === id || (x.ids || []).includes(id)) ||
            {}
          ).name,
      )
      .filter(Boolean);
    if ((S.ref && S.ref.model) || tn2.length)
      s += `<text x="20" y="978" font-size="14" fill="#888">${S.ref && S.ref.model ? '發想樣本：' + esc([S.ref.brand, S.ref.model].filter(Boolean).join(' ')) + '　' : ''}${tn2.length ? '流行元素：' + esc(tn2.join('、')) : ''}</text>`;
    return s + '</svg>';
  }
  let y0 = 160,
    yT = 156;
  const refs = (S.refImgs || []).filter((id) => S.imgs && S.imgs[id]).slice(0, 5);
  if (refs.length) {
    refs.forEach((id, i) => {
      s += `<image href="${imgURL(S, id, o.embed)}" x="${20 + i * 97}" y="122" width="92" height="112" preserveAspectRatio="xMidYMid meet"/>`;
    });
    y0 += 126;
    yT += 126;
  }
  if (S.ref && S.ref.model)
    s += `<text x="530" y="914" font-size="14" fill="#888">發想樣本：${esc([S.ref.brand, S.ref.model].filter(Boolean).join(' '))}</text>`;
  const tn = (S.trends || [])
    .map(
      (id) =>
        (
          TRENDS.find((x) => x.id === id) ||
          BRANDS.find((x) => x.id === id || (x.ids || []).includes(id)) ||
          {}
        ).name,
    )
    .filter(Boolean);
  if (tn.length || S.mixNote)
    s += `<text x="530" y="896" font-size="14" fill="#888">${tn.length ? '流行元素：' + esc(tn.join('、')) : ''}${S.mixNote ? '　' + esc(S.mixNote) : ''}</text>`;
  if (H.title) {
    s += `<text x="30" y="${yT}" font-size="27" font-weight="700" fill="${RED}">${esc(H.title)}</text>`;
    y0 += 38;
  }
  const n = S.mats.length,
    rowH = n ? Math.min(40, (640 - y0) / n) : 40;
  S.mats.forEach((m, i) => {
    const y = y0 + i * rowH,
      t = matLine(m),
      w = textW(t),
      fs = w > 21 ? Math.max(14, Math.floor((21 * 21) / w)) : 21;
    if (S.blockMode)
      s += `<rect x="${f1(textW(t) * fs + 74)}" y="${f1(y - 15)}" width="38" height="14" fill="${codeColor(S, m.id)}" stroke="#222" stroke-width="1"/>`;
    s += `<circle cx="44" cy="${f1(y - 7)}" r="14" fill="${RED}"/><text x="44" y="${f1(y - 1)}" font-size="16" font-weight="700" fill="#fff" text-anchor="middle">${i + 1}</text><text x="68" y="${f1(y)}" font-size="${fs}" fill="#222">${esc(t)}</text>`;
  });
  const sw = [];
  for (const m of S.mats) {
    if (m.code && isHex(m.hex) && !sw.some((x) => x.code === m.code)) sw.push(m);
  }
  sw.slice(0, 4).forEach((m, i) => {
    const x = 300 + (i % 2) * 104,
      y = 662 + Math.floor(i / 2) * 146;
    s += `<rect x="${x}" y="${y}" width="94" height="134" fill="#fff" stroke="#ddd"/><rect x="${x}" y="${y}" width="94" height="86" fill="${m.hex}"/><text x="${x + 6}" y="${y + 101}" font-size="9" fill="#333">PANTONE</text><text x="${x + 6}" y="${y + 114}" font-size="10" fill="#333">${esc(m.code)}</text><text x="${x + 6}" y="${y + 127}" font-size="10" fill="#333">${esc(m.cname || '')}</text><text x="${x + 84}" y="${y + 112}" font-size="14" fill="#999" text-anchor="middle">+</text>`;
  });
  for (const k of ['lat', 'med', 'top', 'bot', 'heel']) {
    const V = S.views[k];
    if (!V || !V.show) continue;
    const [bx, by, bw, bh] = VIEWS[k].box;
    if (V.img && S.imgs && S.imgs[V.img] && S.bench && S.bench.view === k) {
      if (S.bench.line && V.img === S.bench.line && S.bench.w) s += benchFillsSVG(S, [bx, by, bw, bh], o);
      else bnMigrate();
    }
    if (V.img && S.imgs && S.imgs[V.img])
      s += `<image href="${(V.block && recolored(S, k, o.embed)) || imgURL(S, V.img, o.embed)}" x="${bx}" y="${by}" width="${bw}" height="${bh}" preserveAspectRatio="xMidYMid meet"/>`;
    else {
      const T = vt(k, S.style);
      s += `<g id="${VIEWS[k].n.replace(' ', '_')}" transform="translate(${f1(T.ox)} ${f1(T.oy)}) scale(${T.s.toFixed(4)})">${viewInner(k, S, col, P + k)}</g>`;
    }
    const lab = {
      lat: [530, 146, 'start'],
      med: [530, 872, 'start'],
      top: [1087, 984, 'middle'],
      bot: [1287, 984, 'middle'],
      heel: [155, 980, 'middle'],
    }[k];
    s += `<text x="${lab[0]}" y="${lab[1]}" font-size="21" font-weight="700" font-style="italic" fill="#3a3a3a" text-anchor="${lab[2]}" letter-spacing="1">${VIEWS[k].n}</text>`;
  }
  if (H.note) {
    String(H.note)
      .split('\n')
      .slice(0, 3)
      .forEach((l, i) => {
        s += `<text x="530" y="${938 + i * 22}" font-size="16" fill="#333">${esc(l)}</text>`;
      });
  }
  s += `<g id="${o.interactive ? 'plLayer' : 'parts'}">${placedSVG(S, o)}</g>`;
  s += `<g id="${o.interactive ? 'mkLayer' : 'callouts'}">${markersSVG(S, o.interactive)}</g></svg>`;
  return s;
}
export let selPl = -1;
export function placedSVG(S, o) {
  return (S.placed || [])
    .map((q, i) => {
      const url = imgURL(S, q.img, o.embed);
      if (!url) return '';
      return `<g data-pl="${i}" transform="translate(${f1(q.x)} ${f1(q.y)}) rotate(${f1(q.rot || 0)}) scale(${q.flip ? -1 : 1} 1)"><image href="${url}" x="${f1(-q.w / 2)}" y="${f1(-q.h / 2)}" width="${f1(q.w)}" height="${f1(q.h)}" preserveAspectRatio="none"${o.interactive ? ' data-h="pl"' : ''}/>${o.interactive && i === selPl ? `<rect x="${f1(-q.w / 2 - 3)}" y="${f1(-q.h / 2 - 3)}" width="${f1(q.w + 6)}" height="${f1(q.h + 6)}" fill="none" stroke="#2446D8" stroke-width="1.5" stroke-dasharray="5 4" pointer-events="none"/>` : ''}</g>`;
    })
    .join('');
}
export function renderPlaced() {
  const l = sheetEl.querySelector('#plLayer');
  if (l) l.innerHTML = placedSVG(S, { interactive: true });
  else renderSheet();
}
export function markersSVG(S, interactive) {
  return S.markers
    .map((m, i) => {
      const num = m.kind === 'mat' ? matNo(S, m.mat) : 0;
      if (m.kind === 'mat' && !num) return '';
      let s = `<g data-mk="${i}"><line x1="${f1(m.lx)}" y1="${f1(m.ly)}" x2="${f1(m.x)}" y2="${f1(m.y)}" stroke="${RED}" stroke-width="2"/><circle cx="${f1(m.x)}" cy="${f1(m.y)}" r="3.5" fill="${RED}"/>`;
      if (interactive)
        s += `<circle data-h="pt" cx="${f1(m.x)}" cy="${f1(m.y)}" r="12" fill="#000" fill-opacity="0"/>`;
      if (num)
        s += `<g data-h="lb"><circle cx="${f1(m.lx)}" cy="${f1(m.ly)}" r="15" fill="${RED}"/><text x="${f1(m.lx)}" y="${f1(m.ly + 6)}" font-size="17" font-weight="700" fill="#fff" text-anchor="middle">${num}</text></g>`;
      else {
        const end = m.x >= m.lx;
        s += `<text data-h="lb" x="${f1(m.lx + (end ? -6 : 6))}" y="${f1(m.ly + 7)}" font-size="20" fill="#222" text-anchor="${end ? 'end' : 'start'}">${esc(m.text)}</text>`;
      }
      return s + '</g>';
    })
    .join('');
}
export function autoMarkers(S) {
  const st = S.style,
    g = geo(st),
    T = vt('lat', st),
    parts = partsOf(st),
    out = [],
    used = [];
  if (!S.views.lat.show || S.views.lat.img) return [];
  const lugB = G + st.p.lug;
  const items = [];
  S.mats.forEach((m) => {
    const part = parts.find((p) => S.assign[p] === m.id && g.A[p]);
    if (!part) return;
    items.push({ m, part, a: g.A[part] });
  });
  items.sort((a, b) => a.a[0] - b.a[0]);
  for (const it of items) {
    const [ax, ay] = it.a,
      sole = ['midsole', 'midsole2', 'outsole'].includes(it.part);
    const vx = ax,
      vy = sole ? lugB + 30 : Math.min(g.TL(ax), ay) - 34;
    let lx = T.ox + vx * T.s,
      ly = cl(T.oy + vy * T.s, 138, 588);
    for (let k = 0; k < 40; k++) {
      if (used.every((u) => Math.hypot(u[0] - lx, u[1] - ly) > 36)) break;
      lx += (k % 2 ? -1 : 1) * (k + 1) * 19;
      ly = sole ? ly : cl(ly - (k % 3 === 2 ? 16 : 0), 138, 588);
    }
    lx = cl(lx, 548, 1368);
    used.push([lx, ly]);
    out.push({ id: uid(), kind: 'mat', mat: it.m.id, x: T.ox + ax * T.s, y: T.oy + ay * T.s, lx, ly });
  }
  return out;
}

export function set_selPl(v) {
  return (selPl = v);
}
