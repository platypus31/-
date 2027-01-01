// 五面圖繪製（輸出 SVG 字串）
import { G, O, OO, RED, SV, esc, f1, pt, useStyle } from '../core/util.js';
import { lum, shade } from '../core/color.js';
import { AIFLAT, V3DARK } from './swatches.js';
import { CATS, partsOf } from '../core/data.js';
import { geo } from '../core/geometry.js';
import { sidewallMask, sidewallSVG, treadSVG } from './tread-patterns.js';

/* ---------- view renderers ---------- */
export const TEXP = ['knit', 'mesh', 'suede', 'nylon', 'eva', 'pellet', 'wool', 'jute'];
export const SIDEN = {
  stripe: '斜條',
  bands: '雙條',
  swoop: '弧線',
  wave: '波浪帶',
  dwave: '雙波浪',
  bolt: '閃電',
  chevron: 'V 形箭頭',
  fan: '放射線',
  arc: '大弧帶',
  shard: '幾何碎片',
  lattice: '格柵',
  window: '透視窗',
  wing: '翼片',
  split: '斜向分色',
  dots: '漸層沖孔',
  heelwrap: '後跟包覆帶',
  none: '無',
};
export const NOSTITCH = ['dots', 'lattice', 'fan', 'dwave'];
export function texDefs(pre) {
  const mk = (id, w, h, inner) =>
    AIFLAT
      ? ''
      : ['d', 'l']
          .map(
            (v) =>
              `<pattern id="${pre}x${id}${v}" width="${w}" height="${h}" patternUnits="userSpaceOnUse">${inner(v === 'd' ? '#000' : '#fff', v === 'd' ? 1 : 0.8)}</pattern>`,
          )
          .join('');
  return (
    mk(
      'knit',
      4,
      3,
      (c, k) =>
        `<path d="M0 0L2 2.2L4 0" fill="none" stroke="${c}" stroke-opacity="${f1(0.22 * k * 100) / 100}" stroke-width=".7"/>`,
    ) +
    mk(
      'mesh',
      6,
      5,
      (c, k) =>
        `<circle cx="1.5" cy="1.25" r="1.1" fill="${c}" fill-opacity="${f1(0.3 * k * 100) / 100}"/><circle cx="4.5" cy="3.75" r="1.1" fill="${c}" fill-opacity="${f1(0.3 * k * 100) / 100}"/>`,
    ) +
    mk(
      'suede',
      9,
      9,
      (c, k) =>
        `<g fill="${c}" fill-opacity="${f1(0.2 * k * 100) / 100}"><circle cx="1" cy="2" r=".55"/><circle cx="5.5" cy="1" r=".45"/><circle cx="3.5" cy="5" r=".55"/><circle cx="7.5" cy="6.5" r=".45"/><circle cx="1.5" cy="8" r=".4"/><circle cx="6" cy="4" r=".35"/></g>`,
    ) +
    mk(
      'nylon',
      12,
      12,
      (c, k) =>
        `<path d="M0 .5H12M.5 0V12" fill="none" stroke="${c}" stroke-opacity="${f1(0.17 * k * 100) / 100}" stroke-width=".7"/><path d="M0 4.5H12M0 8.5H12M4.5 0V12M8.5 0V12" fill="none" stroke="${c}" stroke-opacity="${f1(0.07 * k * 100) / 100}" stroke-width=".5"/>`,
    ) +
    mk(
      'eva',
      10,
      10,
      (c, k) =>
        `<g fill="${c}" fill-opacity="${f1(0.1 * k * 100) / 100}"><circle cx="2" cy="3" r=".6"/><circle cx="7" cy="2" r=".5"/><circle cx="5" cy="7" r=".6"/><circle cx="9" cy="8" r=".4"/></g>`,
    ) +
    mk(
      'pellet',
      9,
      8,
      (c, k) =>
        `<g fill="none" stroke="${c}" stroke-opacity="${f1(0.22 * k * 100) / 100}" stroke-width=".6"><circle cx="2.3" cy="2.2" r="1.9"/><circle cx="6.8" cy="2.4" r="1.7"/><circle cx="4.5" cy="6" r="1.9"/><circle cx="8.9" cy="6.2" r="1.5"/><circle cx="0" cy="6.2" r="1.5"/></g>`,
    ) +
    mk(
      'wool',
      9,
      10,
      (c, k) =>
        `<path d="M1 3q1.5-2 3 0M5 7q1.5-2 3 0M2 8.5q1-1.5 2 0M6 2q1-1.3 2 0" fill="none" stroke="${c}" stroke-opacity="${f1(0.2 * k * 100) / 100}" stroke-width=".7"/>`,
    ) +
    mk(
      'jute',
      8,
      6,
      (c, k) =>
        `<path d="M0 6L4 0M4 6L8 0M-2 3L0 0M8 9L10 6" fill="none" stroke="${c}" stroke-opacity="${f1(0.3 * k * 100) / 100}" stroke-width="1.1"/><path d="M0 3H8" fill="none" stroke="${c}" stroke-opacity="${f1(0.1 * k * 100) / 100}" stroke-width=".6"/>`,
    ) +
    mk(
      'facet',
      28,
      16,
      (c, k) =>
        `<path d="M0 16L7 0L14 16L21 0L28 16M0 8H28" fill="none" stroke="${c}" stroke-opacity="${f1(0.22 * k * 100) / 100}" stroke-width=".8"/>`,
    ) +
    `<linearGradient id="${pre}gm" x1="0" y1="0" x2=".35" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".85"/><stop offset=".22" stop-color="#fff" stop-opacity=".05"/><stop offset=".38" stop-color="#fff" stop-opacity=".7"/><stop offset=".5" stop-color="#000" stop-opacity=".05"/><stop offset=".8" stop-color="#000" stop-opacity=".25"/><stop offset="1" stop-color="#fff" stop-opacity=".35"/></linearGradient>` +
    `<linearGradient id="${pre}gl" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".4"/><stop offset=".45" stop-color="#fff" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity=".08"/></linearGradient>`
  );
}
export function texOver(d, c, tex, pre) {
  if (AIFLAT) return '';
  if (typeof tex === 'string' && tex.startsWith('sw:'))
    return `<path d="${d}" fill="url(#sw_${tex.slice(3)})"/>`;
  if (tex === 'metal') return `<path d="${d}" fill="url(#${pre}gm)"/>`;
  if (tex === 'tpu' || tex === 'leather')
    return `<path d="${d}" fill="url(#${pre}gl)"${tex === 'leather' ? ' fill-opacity=".55"' : ''}/>`;
  if (!TEXP.includes(tex)) return '';
  return `<path d="${d}" fill="url(#${pre}x${tex}${lum(c) < 0.2 ? 'l' : 'd'})"/>`;
}
export function partFill(d, c, tex, pre) {
  return (
    (tex === 'tpu'
      ? `<path d="${d}" fill="${shade(c, -0.12)}" fill-opacity=".88"/>`
      : `<path d="${d}" fill="${c}"/>`) + texOver(d, c, tex, pre)
  );
}
export function ovSVG(k, d, c, tex, pre, stitch) {
  const base = tex === 'tpu' ? shade(c, -0.12) : c;
  let s =
    tex === 'tpu' ? `<path d="${d}" fill="${base}" fill-opacity=".88"/>` : `<path d="${d}" fill="${c}"/>`;
  if (stitch && SV.stW > 0) {
    const light = lum(c) > 0.45;
    s += `<clipPath id="${pre}c${k}"><path d="${d}"/></clipPath><g clip-path="url(#${pre}c${k})" fill="none"><path d="${d}" stroke="${light ? '#000' : '#fff'}" stroke-opacity="${light ? 0.55 : 0.7}" stroke-width="${f1(6 + 2 * SV.stW)}" stroke-dasharray="${SV.stDash} ${f1(SV.stDash * 0.8)}"/><path d="${d}" stroke="${base}" stroke-width="6"/></g>`;
  }
  return s + texOver(d, c, tex, pre) + `<path d="${d}" fill="none" ${O}/>`;
}
export function sideFx(d, c, tex, pre, f, pop) {
  let s = '';
  const n = Math.round(f.sideLayers || 0);
  for (let i = n; i >= 1; i--)
    s += `<path d="${d}" transform="translate(${f1(i * (f.layerDx || 0))} ${f1(i * (f.layerDy || 0))})" fill="${shade(c, Math.min(0.7, 0.2 * i))}" fill-opacity="${f1(Math.max(0.25, 0.8 - 0.15 * i) * 100) / 100}" ${O}/>`;
  const gm = f.sideGrad || 'none';
  const stch = !NOSTITCH.includes(f.side);
  if (gm === 'none') {
    s += ovSVG('side', d, c, tex, pre, stch);
  } else {
    const st =
      gm === 'fade'
        ? [
            [c, 1],
            [c, 0.12],
          ]
        : gm === 'two'
          ? [
              [c, 1],
              [pop, 1],
            ]
          : [
              [shade(c, 0.35), 1],
              [shade(c, -0.4), 1],
            ];
    s += `<linearGradient id="${pre}sg" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="${st[0][0]}" stop-opacity="${st[0][1]}"/><stop offset="1" stop-color="${st[1][0]}" stop-opacity="${st[1][1]}"/></linearGradient>`;
    s += `<path d="${d}" fill="url(#${pre}sg)"/>`;
    if (stch && SV.stW > 0) {
      const light = lum(c) > 0.45;
      s += `<clipPath id="${pre}csd"><path d="${d}"/></clipPath><g clip-path="url(#${pre}csd)" fill="none"><path d="${d}" stroke="${light ? '#000' : '#fff'}" stroke-opacity="${light ? 0.55 : 0.7}" stroke-width="${f1(6 + 2 * SV.stW)}" stroke-dasharray="${SV.stDash} ${f1(SV.stDash * 0.8)}"/><path d="${d}" stroke="url(#${pre}sg)" stroke-width="6"/></g>`;
    }
    s += texOver(d, c, tex, pre) + `<path d="${d}" fill="none" ${O}/>`;
  }
  if (f.halftone) {
    const dc = lum(c) > 0.45 ? shade(c, -0.45) : shade(c, 0.55);
    s += `<pattern id="${pre}ht" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(30)"><circle cx="3.5" cy="3.5" r="1.9" fill="${dc}"/></pattern><linearGradient id="${pre}hg" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#fff"/><stop offset=".85" stop-color="#000"/></linearGradient><mask id="${pre}hm"><path d="${d}" fill="url(#${pre}hg)"/></mask><path d="${d}" fill="url(#${pre}ht)" mask="url(#${pre}hm)"/>`;
  }
  return s;
}
// 中底側牆紋路：裁到中底外形內，顏色取中底色的深淺色
export function sidewall(f, g, c, pre) {
  const tex = sidewallSVG(f, g.ST, g.BT, lum(c) > 0.45 ? shade(c, -0.38) : shade(c, 0.45));
  if (!tex) return '';
  return `<defs><clipPath id="${pre}mw"><path d="${g.soleD}"/></clipPath>${sidewallMask(pre + 'mwm')}</defs><g clip-path="url(#${pre}mw)">${tex.replace('url(#MSMASK)', `url(#${pre}mwm)`)}</g>`;
}
export function midFx(d, c, pop, f, pre) {
  // 中底漸層與網點：後跟帶點綴色、往前掌淡出；網點疏密跟著漸層走
  if (AIFLAT) return '';
  const gm = f.midGrad || 'none';
  let s = '';
  if (gm === 'tri') {
    s += `<linearGradient id="${pre}mg" gradientUnits="userSpaceOnUse" x1="58" y1="0" x2="558" y2="0"><stop offset=".2" stop-color="${pop}" stop-opacity="0"/><stop offset=".4" stop-color="${pop}" stop-opacity=".95"/><stop offset=".62" stop-color="${pop}"/><stop offset=".86" stop-color="#232323"/><stop offset="1" stop-color="#232323"/></linearGradient><path d="${d}" fill="url(#${pre}mg)"/>`;
  } else if (gm !== 'none') {
    const gc = gm === 'two' ? pop : lum(c) > 0.5 ? shade(c, -0.28) : shade(c, 0.4);
    s += `<linearGradient id="${pre}mg" gradientUnits="userSpaceOnUse" x1="58" y1="0" x2="${gm === 'two' ? 400 : 470}" y2="0"><stop offset="0" stop-color="${gc}" stop-opacity=".95"/><stop offset=".45" stop-color="${gc}" stop-opacity=".5"/><stop offset="1" stop-color="${gc}" stop-opacity="0"/></linearGradient><path d="${d}" fill="url(#${pre}mg)"/>`;
  }
  if (f.midDots) {
    const dc = gm === 'two' ? shade(pop, -0.12) : lum(c) > 0.45 ? shade(c, -0.4) : shade(c, 0.5);
    s += `<pattern id="${pre}md" width="6" height="5" patternUnits="userSpaceOnUse"><circle cx="1.5" cy="1.25" r="1.05" fill="${dc}"/><circle cx="4.5" cy="3.75" r="1.05" fill="${dc}"/></pattern><linearGradient id="${pre}mdg" gradientUnits="userSpaceOnUse" x1="58" y1="0" x2="470" y2="0"><stop offset="0" stop-color="#fff" stop-opacity=".2"/><stop offset=".3" stop-color="#fff"/><stop offset="1" stop-color="#000"/></linearGradient><mask id="${pre}mdm"><path d="${d}" fill="url(#${pre}mdg)"/></mask><path d="${d}" fill="url(#${pre}md)" mask="url(#${pre}mdm)"/>`;
  }
  return s;
}
export function laceStroke(d, lc, pop, w) {
  if (SV.flat) {
    const fw = w * 1.55;
    return (
      `<path d="${d}" fill="none" stroke="#000" stroke-opacity=".45" stroke-width="${f1(fw + 1.4)}" stroke-linecap="butt" stroke-linejoin="round"/><path d="${d}" fill="none" stroke="${lc}" stroke-width="${f1(fw)}" stroke-linecap="butt" stroke-linejoin="round"/><path d="${d}" fill="none" stroke="${shade(lc, lum(lc) > 0.45 ? -0.35 : 0.35)}" stroke-opacity=".7" stroke-width=".5"/>` +
      (pop
        ? `<path d="${d}" fill="none" stroke="${pop}" stroke-width="${f1(w * 0.5)}" stroke-dasharray="2.2 3.2"/>`
        : '')
    );
  }
  return (
    `<path d="${d}" fill="none" stroke="#000" stroke-opacity=".45" stroke-width="${f1(w + 1.6)}" stroke-linecap="round" stroke-linejoin="round"/><path d="${d}" fill="none" stroke="${lc}" stroke-width="${f1(w)}" stroke-linecap="round" stroke-linejoin="round"/>` +
    (pop
      ? `<path d="${d}" fill="none" stroke="${pop}" stroke-width="${f1(w * 0.5)}" stroke-dasharray="2.2 3.2" stroke-linecap="round"/>`
      : '')
  );
}
export function lacesSide(g, f, col, bow) {
  const lc = col('laces'),
    pop = col('accent'),
    w = SV.laceW,
    E = g.eye,
    B = g.bars;
  let s = '';
  if (f.lacing !== 'zip' && f.gillie) {
    const lpc = col('eyestay');
    E.forEach((e) => {
      const d = `M${f1(e[0] - 5)} ${f1(e[1] - 4)}C${f1(e[0] - 6)} ${f1(e[1] + 6)} ${f1(e[0] + 6)} ${f1(e[1] + 6)} ${f1(e[0] + 5)} ${f1(e[1] - 4)}`;
      s += `<path d="${d}" fill="none" stroke="#1d1d1d" stroke-opacity=".6" stroke-width="5"/><path d="${d}" fill="none" stroke="${lpc}" stroke-width="3.4"/>`;
    });
  }
  if (f.lacing !== 'zip' && !f.gillie && f.dring)
    E.forEach((e, i) => {
      s += `<path d="M${f1(e[0] - 3)} ${f1(e[1] - 4.5)}h2.5a4.5 4.5 0 0 1 0 9h-2.5z" fill="none" stroke="#B9BDBF" stroke-width="2"/><path d="M${f1(e[0] - 3)} ${f1(e[1] - 4.5)}h2.5a4.5 4.5 0 0 1 0 9h-2.5z" fill="none" stroke="#333" stroke-width=".6"/>`;
    });
  if (f.lacing !== 'zip' && !f.gillie && !f.dring)
    E.forEach((e, i) => {
      const hook = f.hooks && i < 2;
      s += `<circle cx="${f1(e[0])}" cy="${f1(e[1])}" r="${hook ? 4.4 : 3}" fill="${hook ? '#B9BDBF' : '#1a1a1a'}" stroke="${hook ? '#333' : '#fff'}" stroke-opacity=".75" stroke-width=".9"/>`;
    });
  if (f.lacing === 'dial') {
    let d = `M${pt(E[E.length - 1])}`;
    for (let i = E.length - 1; i > 0; i--) d += `L${f1(B[i][2])} ${f1(B[i][3])}L${pt(E[i - 1])}`;
    const D = [g.tx + 20, g.ty - 8];
    d += `L${pt(D)}`;
    s += `<path d="${d}" fill="none" stroke="#000" stroke-opacity=".35" stroke-width="2.2" stroke-linejoin="round"/><path d="${d}" fill="none" stroke="#A7ADB2" stroke-width="1.2" stroke-linejoin="round"/>`;
    s += `<circle cx="${f1(D[0])}" cy="${f1(D[1])}" r="12" fill="#1f1f1f" stroke="#000" stroke-width="1"/><circle cx="${f1(D[0])}" cy="${f1(D[1])}" r="10" fill="none" stroke="#6b6f73" stroke-width="2.4" stroke-dasharray="1.6 1.4"/><circle cx="${f1(D[0])}" cy="${f1(D[1])}" r="4.2" fill="${pop}"/>`;
  } else if (f.lacing === 'zip') {
    const a = E[0],
      b = E[E.length - 1],
      dz = `M${f1(a[0] - 2)} ${f1(a[1] - 5)}L${f1(b[0] + 2)} ${f1(b[1] - 5)}`;
    s += `<path d="${dz}" stroke="${lc}" stroke-width="7" stroke-linecap="round"/><path d="${dz}" stroke="#2a2a2a" stroke-width="3.2" stroke-dasharray="1.4 1.2"/><path d="${dz}" stroke="#000" stroke-opacity=".35" stroke-width="7" fill="none" stroke-linecap="round" style="mix-blend-mode:multiply" opacity=".25"/>`;
    s += `<g transform="rotate(-20 ${f1(a[0] - 4)} ${f1(a[1] - 4)})"><rect x="${f1(a[0] - 9)}" y="${f1(a[1] - 7)}" width="10" height="16" rx="3" fill="#B9BDBF" stroke="#333" stroke-width=".9"/><rect x="${f1(a[0] - 6.5)}" y="${f1(a[1] - 3)}" width="5" height="7" rx="1.5" fill="#fff" fill-opacity=".6"/></g>`;
    return s;
  } else if (f.lacing === 'speed') {
    let d = `M${pt(E[E.length - 1])}`;
    for (let i = E.length - 1; i > 0; i--) d += `L${f1(B[i][2])} ${f1(B[i][3])}L${pt(E[i - 1])}`;
    const T = [g.tx - 14, g.ty - 20];
    d += `L${pt(T)}`;
    s += laceStroke(d, lc, pop, w * 0.62);
    s += laceStroke(
      `M${pt(T)}C${f1(T[0] - 30)} ${f1(T[1] - 26)} ${f1(T[0] - 84)} ${f1(T[1] - 6)} ${f1(T[0] - 78)} ${f1(T[1] + 14)}C${f1(T[0] - 72)} ${f1(T[1] + 30)} ${f1(T[0] - 40)} ${f1(T[1] + 12)} ${pt(T)}`,
      lc,
      pop,
      w * 0.62,
    );
    s += `<g transform="rotate(-28 ${pt(T)})"><rect x="${f1(T[0] - 10)}" y="${f1(T[1] - 5.5)}" width="20" height="11" rx="4" fill="#202020" stroke="#000" stroke-width=".8"/><rect x="${f1(T[0] - 5)}" y="${f1(T[1] - 2)}" width="10" height="4" rx="2" fill="#5a5a5a"/></g>`;
  } else {
    for (const b of B) s += laceStroke(`M${f1(b[0])} ${f1(b[1])}L${f1(b[2])} ${f1(b[3])}`, lc, null, w);
    if (bow && !f.boot) {
      const c = [B[0][2], B[0][3] - 2];
      const loops = `<ellipse cx="${f1(c[0] - 14)}" cy="${f1(c[1] - 8)}" rx="14" ry="6.5" transform="rotate(-24 ${f1(c[0] - 14)} ${f1(c[1] - 8)})"/><ellipse cx="${f1(c[0] + 12)}" cy="${f1(c[1] - 12)}" rx="13" ry="6" transform="rotate(18 ${f1(c[0] + 12)} ${f1(c[1] - 12)})"/><path d="M${f1(c[0])} ${f1(c[1])}C${f1(c[0] - 8)} ${f1(c[1] + 14)} ${f1(c[0] - 14)} ${f1(c[1] + 26)} ${f1(c[0] - 20)} ${f1(c[1] + 38)}"/><path d="M${f1(c[0] + 2)} ${f1(c[1])}C${f1(c[0] + 8)} ${f1(c[1] + 15)} ${f1(c[0] + 13)} ${f1(c[1] + 27)} ${f1(c[0] + 20)} ${f1(c[1] + 40)}"/>`;
      s += `<g fill="none" stroke="#000" stroke-opacity=".45" stroke-width="${f1(w + 1.6)}" stroke-linecap="round">${loops}</g><g fill="none" stroke="${lc}" stroke-width="${f1(w)}" stroke-linecap="round">${loops}</g>`;
    }
  }
  if (f.stripes || f.lacing === 'speed') {
    const e = E[Math.min(2, E.length - 1)],
      d = `M${f1(e[0] - 6)} ${f1(e[1] - 11)}Q${f1(e[0])} ${f1(e[1] + 9)} ${f1(e[0] + 6)} ${f1(e[1] - 11)}`;
    s += `<path d="${d}" fill="none" stroke="#000" stroke-opacity=".5" stroke-width="4.4" stroke-linecap="round"/><path d="${d}" fill="none" stroke="${pop}" stroke-width="3" stroke-linecap="round"/>`;
  }
  return s;
}
export function sideSVG(st, col, pre, bow) {
  useStyle(st);
  const g = geo(st),
    f = st.f,
    T = col.tex || (() => 'leather'),
    L = [],
    pop = col('accent');
  L.push(
    `<defs>${texDefs(pre)}<clipPath id="${pre}u"><path d="${g.upperD}"/></clipPath><linearGradient id="${pre}sh" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".16"/><stop offset=".6" stop-color="#fff" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity=".2"/></linearGradient></defs>`,
  );
  L.push(`<ellipse cx="310" cy="${f1(G + st.p.lug + 3)}" rx="268" ry="6" fill="#000" fill-opacity=".16"/>`);
  if (f.tab) L.push(`<g id="${pre}_tab">` + ovSVG('tab', g.tabD, col('tab'), T('tab'), pre, true) + '</g>');
  if (g.liningD)
    L.push(
      `<g id="${pre}_lining">` +
        partFill(g.liningD, col('lining'), T('lining'), pre) +
        `<path d="${g.liningD}" fill="none" ${O}/></g>`,
    );
  if (g.sockD)
    L.push(
      `<g id="${pre}_collar">` +
        partFill(g.sockD, col('collar'), T('collar'), pre) +
        `<path d="${g.sockD}" fill="none" ${O}/></g>`,
    );
  const NL = f.lacing === 'none';
  if (!NL)
    L.push(
      `<g id="${pre}_tongue">` +
        partFill(g.tongueD, col('tongue'), T('tongue'), pre) +
        `<path d="${g.tongueD}" fill="none" ${O}/></g>`,
    );
  if (!NL && g.pocketD)
    L.push(
      `<path d="${g.pocketD}" fill="${shade(col('tongue'), -0.15)}" ${O}/><path d="${g.pocketD}" fill="none" stroke="${lum(col('tongue')) > 0.45 ? '#000' : '#fff'}" stroke-opacity=".55" stroke-width=".8" stroke-dasharray="2.5 2" transform="translate(0 0)"/>`,
    );
  L.push(
    `<g id="${pre}_upper">${partFill(g.upperD, col('upper'), T('upper'), pre)}</g><g id="${pre}_panels" clip-path="url(#${pre}u)">`,
  );
  if (f.tonal) for (const b of g.bands) L.push(`<path d="${b}" fill="#000" fill-opacity=".07"/>`);
  const ul = lum(col('upper')) > 0.45 ? '#000' : '#fff';
  for (const fl of g.flows)
    L.push(
      `<path d="${fl.d}" fill="none" ${O}/><path d="${fl.sd}" fill="none" stroke="${ul}" stroke-opacity=".5" stroke-width="${f1(Math.max(0.5, SV.stW * 0.8))}" stroke-dasharray="${SV.stDash} ${f1(SV.stDash * 0.8)}"/>`,
    );
  for (const k of ['mud', 'heel', 'clip', 'side', 'saddle', 'cage', 'toe', 'gore'])
    if (g.ov[k])
      L.push(
        `<g id="${pre}_${k}">` +
          (k === 'side'
            ? sideFx(g.ov.side, col('side'), T('side'), pre, f, pop)
            : ovSVG(k, g.ov[k], col(k), T(k), pre, !(k === 'toe' && f.toe === 'bumper'))) +
          '</g>',
      );
  if (f.brogue)
    for (const k of ['toe', 'heel', 'side', 'saddle'])
      if (g.ov[k] && !(k === 'toe' && f.toe === 'bumper'))
        L.push(
          `<path d="${g.ov[k]}" fill="none" stroke="${shade(col(k), -0.55)}" stroke-width="2.4" stroke-dasharray="0 5.6" stroke-linecap="round" transform="translate(0 0)"/>`,
        );
  if (g.medal) {
    const [mx, my] = g.medal,
      mc = shade(col('toe'), -0.55);
    let dd = '';
    for (let i = 0; i < 8; i++) {
      const a = (i * Math.PI) / 4;
      dd += `<circle cx="${f1(mx + Math.cos(a) * 7)}" cy="${f1(my + Math.sin(a) * 4.5)}" r="1.2"/>`;
    }
    L.push(`<g fill="${mc}">${dd}<circle cx="${mx}" cy="${f1(my)}" r="1.6"/></g>`);
  }
  if (g.mocD)
    L.push(
      `<path d="${g.mocD}" fill="none" stroke="#1d1d1d" stroke-opacity="${SV.lineO}" stroke-width="${f1(SV.lineW * 1.2)}" stroke-linejoin="round"/><path d="${g.mocD}" fill="none" stroke="${lum(col('upper')) > 0.45 ? '#000' : '#fff'}" stroke-opacity=".55" stroke-width="1.1" stroke-dasharray="2.2 2" transform="translate(0 4)"/>`,
    );
  if (g.perf.length) {
    const pc = shade(col(g.ov.toe && f.toe === 'cap' ? 'toe' : 'upper'), -0.45);
    L.push(
      `<g fill="${pc}" fill-opacity=".75">` +
        g.perf.map((q) => `<circle cx="${f1(q[0])}" cy="${f1(q[1])}" r="1.5"/>`).join('') +
        '</g>',
    );
  }
  if (g.closD) {
    const lc = lum(col('upper')) > 0.45 ? '#000' : '#fff';
    L.push(
      `<g id="${pre}_closure"><path d="${g.closD}" fill="none" ${O}/><path d="${g.closD}" fill="none" stroke="${lc}" stroke-opacity=".55" stroke-width="${f1(Math.max(0.6, SV.stW * 0.8))}" stroke-dasharray="${SV.stDash} ${f1(SV.stDash * 0.8)}" transform="translate(-4 1)"/>` +
        (g.oxT
          ? `<path d="M${f1(g.oxT[0] - 5)} ${f1(g.oxT[1])}h10" stroke="${lc}" stroke-opacity=".7" stroke-width="2.2"/>`
          : '') +
        '</g>',
    );
  }
  if (g.stripes) L.push(`<path id="${pre}_stripes" d="${g.stripes}" fill="${pop}" ${O}/>`);
  if (g.cableD && !NL)
    L.push(
      `<path id="${pre}_cables" d="${g.cableD}" fill="none" stroke="#000" stroke-opacity=".35" stroke-width="2.6" stroke-linecap="round"/><path d="${g.cableD}" fill="none" stroke="${col('laces')}" stroke-width="1.4" stroke-linecap="round"/>`,
    );
  if (!NL && !f.gillie)
    L.push(
      `<g id="${pre}_eyestay">` +
        ovSVG('eyestay', g.ov.eyestay, col('eyestay'), T('eyestay'), pre, true) +
        '</g>',
    );
  L.push(
    `<path d="${g.pad}" fill="none" ${O}/>${AIFLAT ? '' : `<path d="${g.upperD}" fill="url(#${pre}sh)"/>`}</g><path d="${g.upperD}" fill="none" ${OO}/>`,
  );
  if (g.pennyD) {
    L.push(
      `<g id="${pre}_penny">` +
        ovSVG(
          'penny',
          g.pennyD,
          partsOf(st).includes('saddle') ? col('saddle') : shade(col('upper'), -0.12),
          T('upper'),
          pre,
          true,
        ) +
        `<ellipse cx="${f1(g.pennySlot[0])}" cy="${f1(g.pennySlot[1])}" rx="14" ry="3.4" fill="#000" fill-opacity=".55"/></g>`,
    );
  }
  if (g.monkD) {
    L.push(
      `<g id="${pre}_monk">` +
        ovSVG(
          'monk',
          g.monkD,
          partsOf(st).includes('strap') ? col('strap') : col('accent'),
          T('upper'),
          pre,
          true,
        ) +
        `<rect x="${f1(g.monkB[0] - 7)}" y="${f1(g.monkB[1] - 9)}" width="14" height="18" rx="2" fill="none" stroke="#B9BDBF" stroke-width="2.6"/><rect x="${f1(g.monkB[0] - 7)}" y="${f1(g.monkB[1] - 9)}" width="14" height="18" rx="2" fill="none" stroke="#333" stroke-width=".7"/></g>`,
    );
  }
  if (g.reflD)
    L.push(
      `<path id="${pre}_reflect" d="${g.reflD}" fill="#C9CED3"${AIFLAT ? ` ${O}` : ''}/>${AIFLAT ? '' : `<path d="${g.reflD}" fill="url(#${pre}gm)" ${O}/>`}`,
    );
  if (g.strapD) {
    L.push(`<g id="${pre}_strap">` + ovSVG('strap', g.strapD, col('strap'), T('strap'), pre, true) + '</g>');
    const sx = st.f.strapX || 300,
      sy = g.TL(sx) + (g.ST(sx) - g.TL(sx)) * 0.3;
    L.push(
      `<rect x="${sx - 7}" y="${f1(sy - 5)}" width="14" height="10" rx="2" fill="none" stroke="#9aa0a3" stroke-width="2.2"/>`,
    );
  }
  L.push(
    `<g id="${pre}_midsole">${partFill(g.soleD, col('midsole'), f.jute ? 'jute' : T('midsole'), pre)}${g.juteL ? `<path d="${g.juteL}" fill="none" stroke="${shade(col('midsole'), -0.4)}" stroke-opacity=".55" stroke-width=".9"/>` : ''}${midFx(g.soleD, col('midsole'), pop, f, pre)}${sidewall(f, g, col('midsole'), pre)}<path d="${g.soleD}" fill="none" ${OO}/></g>`,
  );
  if (g.weltD)
    L.push(
      `<path id="${pre}_welt" d="${g.weltD}" fill="${shade(col('outsole'), lum(col('outsole')) < 0.2 ? 0.25 : -0.18)}" ${O}/><path d="${g.weltS}" fill="none" stroke="${lum(col('outsole')) < 0.3 ? '#F0E332' : '#3a2a1f'}" stroke-opacity=".8" stroke-width="1" stroke-dasharray="2.4 1.8"/>`,
    );
  if (g.swD) L.push(`<path id="${pre}_swallow" d="${g.swD}" fill="${col('midsole')}" ${OO}/>`);
  if (g.mid2D)
    L.push(
      `<g id="${pre}_midsole2">` +
        partFill(g.mid2D, col('midsole2'), T('midsole2'), pre) +
        `<path d="${g.mid2D}" fill="none" ${O}/></g>`,
    );
  if (!AIFLAT) L.push(`<path d="${g.hiD}" fill="none" stroke="#fff" stroke-opacity=".55" stroke-width="1"/>`);
  if (g.sawD) L.push(`<path id="${pre}_saw" d="${g.sawD}" fill="${shade(col('midsole'), -0.12)}" ${O}/>`);
  if (g.wpD) L.push(`<path id="${pre}_waveplate" d="${g.wpD}" fill="${col('accent')}" ${O}/>`);
  if (g.foxD) L.push(`<path id="${pre}_foxing" d="${g.foxD}" fill="${col('accent')}"/>`);
  if (g.airD)
    L.push(
      `<g id="${pre}_air"><path d="${g.airD}" fill="#EAF4FA" fill-opacity=".92" ${O}/>${AIFLAT ? '' : `<path d="${g.airD}" fill="url(#${pre}gl)"/>`}<path d="${g.airBars}" stroke="#9DB3C2" stroke-width="2" stroke-linecap="round"/></g>`,
    );
  if (g.bridgeD) {
    const mc = col('midsole');
    L.push(
      `<g id="${pre}_bridge"><path d="${g.bridgeD}" fill="${V3DARK ? '#17191A' : '#FFFFFF'}"/><path d="${g.bridgeFar}" fill="${shade(mc, -0.42)}"${V3DARK ? '' : ' fill-opacity=".55"'}/>${V3DARK ? '' : `<path d="${g.bridgeD}" fill="none" stroke="#000" stroke-opacity=".22" stroke-width="5" transform="translate(0 2.5)" clip-path="url(#${pre}bc)"/><clipPath id="${pre}bc"><path d="${g.bridgeD}"/></clipPath>`}<path d="${g.bridgeD}" fill="none" ${OO}/></g>`,
    );
  }
  if (g.plateD)
    L.push(
      `<path id="${pre}_plate" d="${g.plateD}" fill="#1b1b1b"/>${AIFLAT ? '' : `<path d="${g.plateD}" fill="url(#${pre}gm)" fill-opacity=".6"/>`}`,
    );
  if (g.sculptD && CATS[st.cat].g === 'PERFORMANCE' && !g.plateD && !g.airD && !g.sawD && !g.wpD && !g.foxD)
    L.push(
      `<path d="${g.sculptD}" fill="none" ${O}/>` +
        (AIFLAT
          ? ''
          : `<path d="${g.sculptD}" fill="none" stroke="#fff" stroke-opacity=".5" stroke-width=".8" transform="translate(0 1.4)"/>`),
    );
  if (g.cupD)
    L.push(
      `<path d="${g.cupD}" fill="none" stroke="#1d1d1d" stroke-opacity=".6" stroke-width="${f1(Math.max(0.6, SV.stW * 0.8))}" stroke-dasharray="${SV.stDash} ${f1(SV.stDash * 0.8)}"/>`,
    );
  const oc = col('outsole');
  L.push(
    `<g id="${pre}_outsole"><path d="${g.outD}" fill="${oc}"/>${f.facet && !AIFLAT ? `<path d="${g.outD}" fill="url(#${pre}xfacet${lum(oc) < 0.2 ? 'l' : 'd'})"/>` : ''}${AIFLAT ? '' : `<path d="${g.otD}" fill="none" stroke="#fff" stroke-opacity="${lum(oc) < 0.2 ? 0.25 : 0.45}" stroke-width=".9"/>`}<path d="${g.outD}" fill="none" ${OO}/></g>`,
  );
  if (g.crashD) L.push(`<path id="${pre}_crashpad" d="${g.crashD}" fill="${oc}" ${O}/>`);
  if (g.podsG) {
    L.push(
      `<g id="${pre}_pods"><path d="${g.podsG.d}" fill="${oc}" ${O}/><path d="${g.podsG.holes}" fill="${shade(oc, lum(oc) < 0.2 ? 0.35 : -0.35)}" ${O}/></g>`,
    );
  } else for (const d of g.lugs) L.push(`<path d="${d}" fill="${oc}" ${O}/>`);
  if (g.stackD) {
    const sc = shade(col('midsole'), lum(col('midsole')) > 0.6 ? -0.35 : -0.12);
    L.push(
      `<g id="${pre}_stack"><path d="${g.stackD}" fill="${sc}"/>${AIFLAT ? '' : `<path d="${g.stackD}" fill="url(#${pre}gl)" fill-opacity=".5"/>`}<path d="${g.stackL}" fill="none" stroke="${shade(sc, -0.45)}" stroke-opacity=".7" stroke-width=".9"/><path d="${g.stackD}" fill="none" ${OO}/></g>`,
    );
  }
  if (!NL)
    L.push(
      `<g id="${pre}_laces">` + lacesSide(g, f, col, f.lacing === 'std' && !f.foldTongue && bow) + '</g>',
    );
  if (!NL && g.kD)
    L.push(`<g id="${pre}_kiltie">` + ovSVG('kiltie', g.kD, col('tongue'), T('tongue'), pre, false) + '</g>');
  if (f.boat360 && !NL) {
    const q = g.padPts;
    L.push(
      `<path d="${g.pad}" fill="none" stroke="#000" stroke-opacity=".4" stroke-width="${f1(SV.laceW + 1.4)}"/><path d="${g.pad}" fill="none" stroke="${col('laces')}" stroke-width="${f1(SV.laceW)}"/>` +
        q
          .slice(1)
          .map((z) => `<circle cx="${f1(z[0])}" cy="${f1(z[1])}" r="2.3" fill="#1a1a1a"/>`)
          .join(''),
    );
  }
  if (!NL && f.foldTongue) {
    const t = g.tx,
      y = g.ty,
      k = (g.eye[g.eye.length - 1][1] - g.eye[0][1]) / (g.eye[g.eye.length - 1][0] - g.eye[0][0]),
      fd = `M${f1(t - 8)} ${f1(y - 6)}L${f1(t + 72)} ${f1(y - 6 + k * 80)}L${f1(t + 66)} ${f1(y + 22 + k * 74)}Q${f1(t + 30)} ${f1(y + 30 + k * 38)} ${f1(t - 4)} ${f1(y + 22)}Z`;
    L.push(`<g id="${pre}_foldtongue">` + ovSVG('fold', fd, col('tongue'), T('tongue'), pre, true) + '</g>');
  }
  return L.join('');
}
export const OUTL =
  'M140 32C182 30 238 60 247 130C255 190 244 240 226 290C210 336 214 392 218 440C222 492 214 540 188 560C170 574 130 574 112 560C86 540 80 492 82 440C84 392 88 336 74 290C58 240 46 190 54 132C62 64 100 34 140 32Z';
export function outlOf(st) {
  const l = st.f.last,
    M =
      'C255 190 244 240 226 290C210 336 214 392 218 440C222 492 214 540 188 560C170 574 130 574 112 560C86 540 80 492 82 440C84 392 88 336 74 290C58 240 46 190 54 132';
  if (l === 'round') return 'M140 30C198 30 246 72 247 130' + M + 'C56 72 88 30 140 30Z';
  if (l === 'square')
    return (
      'M140 40C178 40 222 40 234 56C244 72 247 100 247 130' + M + 'C54 100 58 74 66 58C76 42 104 40 140 40Z'
    );
  if (l === 'point') return 'M136 28C158 40 232 76 247 130' + M + 'C60 86 108 44 136 28Z';
  return OUTL;
}
export const RIM = 'translate(150 300) scale(1.07 1.03) translate(-150 -300)';
export const ARCH =
  'M112 300C130 280 176 280 190 300C200 340 196 390 186 420C170 440 130 440 116 420C104 390 100 340 112 300Z';
export function topSVG(st, col, pre) {
  useStyle(st);
  if (st.f.wideToe)
    return (
      `<g transform="translate(150 300) scale(1.08 1) translate(-150 -300)">` +
      topInner(st, col, pre) +
      '</g>'
    );
  return topInner(st, col, pre);
}
export function topInner(st, col, pre) {
  const OUTL = outlOf(st);
  const f = st.f,
    parts = partsOf(st),
    has = (k) => parts.includes(k),
    T = col.tex || (() => 'leather'),
    pop = col('accent');
  const sc = (a, b) => `translate(150 300) scale(${a} ${b}) translate(-150 -300)`;
  let s = `<defs>${texDefs(pre)}<clipPath id="${pre}t"><path d="${OUTL}"/></clipPath></defs>`;
  s += `<path d="${OUTL}" transform="${RIM}" fill="${col('midsole')}" ${OO}/>`;
  if (has('tab'))
    s += ovSVG('tab', 'M140 556h20v24a4 4 0 0 1-4 4h-12a4 4 0 0 1-4-4z', col('tab'), T('tab'), pre, true);
  s += partFill(OUTL, col('upper'), T('upper'), pre) + `<g clip-path="url(#${pre}t)">`;
  const ul = lum(col('upper')) > 0.45 ? '#000' : '#fff';
  for (let i = 0; i < Math.min(3, f.flow || 0); i++) {
    const a = 0.9 - i * 0.09,
      b = 0.95 - i * 0.05;
    s += `<path d="${OUTL}" transform="${sc(a, b)}" fill="none" ${O}/><path d="${OUTL}" transform="${sc(f1((a - 0.025) * 1000) / 1000, f1((b - 0.013) * 1000) / 1000)}" fill="none" stroke="${ul}" stroke-opacity=".5" stroke-width="${f1(Math.max(0.5, SV.stW * 0.8))}" stroke-dasharray="${SV.stDash} ${f1(SV.stDash * 0.8)}"/>`;
  }
  if (has('mud'))
    s += `<path d="${OUTL}" fill="none" stroke="${col('mud')}" stroke-width="24"/><path d="${OUTL}" transform="${sc(0.93, 0.965)}" fill="none" ${O}/>`;
  if (has('toe')) {
    const b = f.toe === 'bumper',
      y = b ? 80 : 112,
      d = b ? 12 : 24;
    s += ovSVG('toe', `M0 0H300V${y}C220 ${y + d} 80 ${y + d} 0 ${y}Z`, col('toe'), T('toe'), pre, !b);
  }
  if (has('heel')) {
    const y = f.heel === 'high' ? 440 : 478;
    s += ovSVG(
      'heel',
      `M0 600V${y}C90 ${y - 16} 210 ${y - 16} 300 ${y}V600Z`,
      col('heel'),
      T('heel'),
      pre,
      true,
    );
  }
  if (has('side'))
    s += ovSVG(
      'side',
      'M266 372C244 330 230 290 216 240L232 236C246 284 260 322 286 362Z',
      col('side'),
      T('side'),
      pre,
      true,
    );
  const NL = f.lacing === 'none';
  if (NL && has('gore'))
    s += ovSVG(
      'gore',
      'M78 300C90 330 96 360 100 392L112 392C108 360 102 330 92 300ZM222 300C210 330 204 360 200 392L188 392C192 360 198 330 208 300Z',
      col('gore'),
      T('gore'),
      pre,
      true,
    );
  const TG = 'M124 178C124 166 176 166 176 178L174 364L126 364Z';
  if (!NL) s += partFill(TG, col('tongue'), T('tongue'), pre) + `<path d="${TG}" fill="none" ${O}/>`;
  if (!NL && !f.gillie)
    s +=
      ovSVG('eyl', 'M106 196L126 194L128 356L108 356Z', col('eyestay'), T('eyestay'), pre, true) +
      ovSVG('eyr', 'M174 194L194 196L192 356L172 356Z', col('eyestay'), T('eyestay'), pre, true);
  const inner = has('lining') ? col('lining') : shade(col('upper'), -0.55);
  s += f.boot
    ? `<path d="M150 372C180 372 192 408 192 452C192 500 180 522 150 522C120 522 108 500 108 452C108 408 120 372 150 372Z" fill="${inner}" stroke="${col('upper')}" stroke-width="10"/><path d="M150 372C180 372 192 408 192 452C192 500 180 522 150 522C120 522 108 500 108 452C108 408 120 372 150 372Z" fill="none" ${O}/>`
    : `<path d="M150 360C182 360 196 400 196 450C196 510 182 536 150 536C118 536 104 510 104 450C104 400 118 360 150 360Z" fill="${inner}" ${O}/><path d="M150 368C176 368 188 404 188 450C188 502 176 526 150 526C124 526 112 502 112 450C112 404 124 368 150 368Z" fill="none" ${O}/>`;
  const n = f.eyelets,
    lc = col('laces'),
    speed = f.lacing === 'speed',
    w = speed ? SV.laceW * 0.62 : SV.laceW,
    ys = [];
  for (let i = 0; i < n; i++) ys.push(206 + i * (140 / (n - 1)));
  let d = '';
  for (let i = 0; i < n - 1; i++)
    d += `M117 ${f1(ys[i])}L183 ${f1(ys[i + 1])}M183 ${f1(ys[i])}L117 ${f1(ys[i + 1])}`;
  d += speed ? `M117 ${f1(ys[0])}L150 192M183 ${f1(ys[0])}L150 192` : `M117 ${f1(ys[0])}H183`;
  if (!NL && f.lacing === 'zip') {
    s += `<path d="M150 196V356" stroke="${lc}" stroke-width="8"/><path d="M150 196V356" stroke="#2a2a2a" stroke-width="3.4" stroke-dasharray="1.4 1.2"/><rect x="144" y="188" width="12" height="18" rx="3" fill="#B9BDBF" stroke="#333"/>`;
  } else if (!NL && f.lacing === 'dial') {
    s +=
      laceStroke(d, '#A7ADB2', null, 1.2) +
      `<circle cx="150" cy="190" r="13" fill="#1f1f1f"/><circle cx="150" cy="190" r="11" fill="none" stroke="#6b6f73" stroke-width="2.4" stroke-dasharray="1.6 1.4"/><circle cx="150" cy="190" r="4.5" fill="${pop}"/>`;
  } else if (!NL) {
    s += laceStroke(d, lc, speed ? pop : null, w);
    if (f.gillie)
      for (const y of ys)
        s += `<path d="M113 ${f1(y - 4)}q-7 4 0 8M187 ${f1(y - 4)}q7 4 0 8" fill="none" stroke="#1d1d1d" stroke-opacity=".6" stroke-width="5"/><path d="M113 ${f1(y - 4)}q-7 4 0 8M187 ${f1(y - 4)}q7 4 0 8" fill="none" stroke="${col('eyestay')}" stroke-width="3.4"/>`;
    else
      for (const y of ys)
        s += `<circle cx="117" cy="${f1(y)}" r="2.8" fill="#1a1a1a" stroke="#fff" stroke-opacity=".7" stroke-width=".8"/><circle cx="183" cy="${f1(y)}" r="2.8" fill="#1a1a1a" stroke="#fff" stroke-opacity=".7" stroke-width=".8"/>`;
  }
  if (!NL && f.closure === 'oxford')
    s += `<path d="M104 198C120 180 180 180 196 198M104 198C92 212 82 226 64 240M196 198C208 212 218 226 236 240" fill="none" ${O}/>`;
  if (!NL && f.closure === 'derby')
    s += `<path d="M106 196C98 186 84 200 66 238M194 196C202 186 216 200 234 238" fill="none" ${O}/>`;
  if (speed && !NL)
    s +=
      laceStroke('M150 192C146 170 170 160 178 176', lc, pop, w) +
      `<rect x="140" y="184" width="20" height="11" rx="4" fill="#202020" stroke="#000" stroke-width=".8"/><rect x="145" y="188" width="10" height="3.5" rx="1.7" fill="#5a5a5a"/>`;
  if ((f.stripes || speed) && !NL)
    s += `<path d="M104 190l8 -12M196 190l-8 -12" stroke="#000" stroke-opacity=".5" stroke-width="4.6" stroke-linecap="round"/><path d="M104 190l8 -12M196 190l-8 -12" stroke="${pop}" stroke-width="3.2" stroke-linecap="round"/>`;
  s += `${AIFLAT ? '' : `<path d="${OUTL}" fill="url(#${pre}gl)" fill-opacity=".4"/>`}</g><path d="${OUTL}" fill="none" ${OO}/>`;
  if (f.tabi)
    s += `<path d="M110 22L124 22L119 116Q117 120 115 116Z" fill="#fff" stroke="#141414" stroke-width="${f1(SV.lineW * 1.2)}" stroke-linejoin="round"/>`;
  return s;
}
export function treadDefs(pre, t, c) {
  const s = `stroke="${c}"`;
  switch (t) {
    case 'chevron':
      return `<pattern id="${pre}tp" width="24" height="16" patternUnits="userSpaceOnUse"><path d="M3 13L12 5L21 13" fill="none" ${s} stroke-width="4.5" stroke-linecap="round" stroke-linejoin="round"/></pattern>`;
    case 'block':
      return `<pattern id="${pre}tp" width="30" height="26" patternUnits="userSpaceOnUse"><rect x="3" y="3" width="23" height="19" rx="3" fill="${c}"/></pattern>`;
    case 'waffle':
      return `<pattern id="${pre}tp" width="12" height="12" patternUnits="userSpaceOnUse"><rect x="1.5" y="1.5" width="8" height="8" rx="1" fill="${c}"/></pattern>`;
    case 'herring':
      return `<pattern id="${pre}tp" width="10" height="10" patternUnits="userSpaceOnUse"><path d="M0 10L10 0M-2 2L2 -2M8 12L12 8" ${s} stroke-width="2"/></pattern>`;
    case 'hex':
      return `<pattern id="${pre}tp" width="18" height="15.6" patternUnits="userSpaceOnUse"><path d="M4.5 .5L13.5 .5L18 7.8L13.5 15.1L4.5 15.1L0 7.8Z" fill="none" ${s} stroke-width="1.8"/></pattern>`;
    default:
      return `<pattern id="${pre}tp" width="300" height="22" patternUnits="userSpaceOnUse"><path d="M0 11H300" ${s} stroke-width="3"/></pattern>`;
  }
}
export function bottomSVG(st, col, pre) {
  useStyle(st);
  const OUTL = outlOf(st);
  const f = st.f,
    oc = col('outsole'),
    tc = lum(oc) > 0.4 ? shade(oc, -0.28) : shade(oc, 0.28);
  const arch = ['run', 'trail', 'hike', 'train'].includes(st.cat);
  const tp = treadSVG(f, tc, pre); // 參數化紋路；沒設定就用基本紋路
  return `<defs>${tp ? `<clipPath id="${pre}tc"><path d="${OUTL}"/></clipPath>` : treadDefs(pre, f.tread, tc)}</defs><g transform="translate(300 0) scale(-1 1)"><path d="${OUTL}" transform="${RIM}" fill="${col('midsole')}" ${OO}/><path d="${OUTL}" fill="${oc}" ${O}/>${tp ? `<g clip-path="url(#${pre}tc)">${tp}</g>` : `<path d="${OUTL}" fill="url(#${pre}tp)"/>`}${arch ? `<path d="${ARCH}" fill="${col('midsole')}" ${O}/>` : ''}${f.tabi ? `<path d="M110 22L124 22L119 116Q117 120 115 116Z" fill="#fff" stroke="#141414" stroke-width="1.6"/>` : ''}${f.tread === 'herring' ? `<circle cx="138" cy="150" r="28" fill="none" stroke="${tc}" stroke-width="3"/><circle cx="138" cy="150" r="15" fill="none" stroke="${tc}" stroke-width="3"/>` : ''}<path d="${OUTL}" fill="none" ${O}/></g>`;
}
export function heelGeo(st) {
  const p = st.p,
    Gd = 392,
    lug = p.lug,
    sT = Gd - lug - p.sh,
    top = Math.max(40, sT - p.H * 1.05);
  return { Gd, lug, sT, oT: Gd - lug - p.ot, top };
}
export function heelSVG(st, col, pre, mm, noDim) {
  useStyle(st);
  const p = st.p,
    f = st.f,
    parts = partsOf(st),
    has = (k) => parts.includes(k),
    T = col.tex || (() => 'leather'),
    h = heelGeo(st),
    { Gd, lug, sT, oT, top } = h,
    dip = f.boot ? 3 : 10;
  const U = `M68 ${f1(sT + 2)}C58 ${f1(sT - 40)} 66 ${f1(top + 40)} 96 ${f1(top)}C124 ${f1(top + dip)} 176 ${f1(top + dip)} 204 ${f1(top)}C234 ${f1(top + 40)} 242 ${f1(sT - 40)} 232 ${f1(sT + 2)}Z`;
  let s = `<defs>${texDefs(pre)}<clipPath id="${pre}h"><path d="${U}"/></clipPath></defs><ellipse cx="150" cy="${Gd + 2}" rx="104" ry="6" fill="#000" fill-opacity=".14"/>`;
  if (has('tab')) s += ovSVG('tab', `M139 ${f1(top - 24)}h22v46h-22z`, col('tab'), T('tab'), pre, true);
  s += partFill(U, col('upper'), T('upper'), pre) + `<g clip-path="url(#${pre}h)">`;
  if (has('mud'))
    s += ovSVG(
      'mud',
      `M30 ${f1(sT + 4)}L30 ${f1(sT - 14)}C100 ${f1(sT - 20)} 200 ${f1(sT - 20)} 270 ${f1(sT - 14)}L270 ${f1(sT + 4)}Z`,
      col('mud'),
      T('mud'),
      pre,
      true,
    );
  if (has('heel')) {
    const hh = f.heel === 'high' ? top + 16 : sT - p.H * 0.55;
    s += ovSVG(
      'heel',
      `M30 ${f1(sT + 4)}C50 ${f1(hh)} 250 ${f1(hh)} 270 ${f1(sT + 4)}Z`,
      col('heel'),
      T('heel'),
      pre,
      true,
    );
  }
  if (has('clip')) {
    const hc = sT - p.H * f.clipH;
    s += ovSVG(
      'clip',
      `M40 ${f1(sT + 4)}L40 ${f1(hc + 8)}C80 ${f1(hc - 6)} 220 ${f1(hc - 6)} 260 ${f1(hc + 8)}L260 ${f1(sT + 4)}Z`,
      col('clip'),
      T('clip'),
      pre,
      true,
    );
  }
  if (f.stripes) {
    const y = f1(top + (sT - top) * 0.3);
    s += `<path d="M112 ${y}h76v4h-76zM112 ${f1(+y + 8)}h76v4h-76z" fill="${col('accent')}" ${O}/>`;
  }
  s += `<path d="M150 ${f1(top + 10)}V${f1(sT)}" stroke="#1d1d1d" stroke-opacity=".5" stroke-width="${f1(Math.max(0.5, SV.stW * 0.8))}" stroke-dasharray="${SV.stDash} ${f1(SV.stDash * 0.8)}"/></g><path d="${U}" fill="none" ${OO}/>`;
  s += `<ellipse cx="150" cy="${f1(top + 4)}" rx="52" ry="${f.boot ? 5 : 7}" fill="${has('lining') ? col('lining') : shade(col('upper'), -0.55)}" ${O}/>`;
  const MD = `M60 ${f1(sT)}C56 ${f1((sT + Gd) / 2)} 64 ${f1(Gd - lug)} 80 ${f1(Gd - lug)}H220C236 ${f1(Gd - lug)} 244 ${f1((sT + Gd) / 2)} 240 ${f1(sT)}Z`;
  s += partFill(MD, col('midsole'), f.jute ? 'jute' : T('midsole'), pre);
  if (f.jute || f.stack) {
    let dd = '';
    for (const t of f.stack ? [0.22, 0.44, 0.66, 0.86] : [0.25, 0.5, 0.75]) {
      const y = f1(sT + (Gd - lug - sT) * t);
      dd += `M62 ${y}H238`;
    }
    s += `<clipPath id="${pre}hjm"><path d="${MD}"/></clipPath><path d="${dd}" clip-path="url(#${pre}hjm)" fill="none" stroke="${shade(col('midsole'), -0.45)}" stroke-opacity=".6" stroke-width=".9"/>`;
  }
  s += `<path d="${MD}" fill="none" ${OO}/>`;
  const OD = `M62 ${f1(oT)}C62 ${f1(Gd - lug - 2)} 68 ${f1(Gd - lug)} 80 ${f1(Gd - lug)}H220C232 ${f1(Gd - lug)} 238 ${f1(Gd - lug - 2)} 238 ${f1(oT)}Z`,
    oc = col('outsole');
  s += `<path d="${OD}" fill="${oc}"/>${f.facet && !AIFLAT ? `<path d="${OD}" fill="url(#${pre}xfacet${lum(oc) < 0.2 ? 'l' : 'd'})"/>` : ''}<path d="${OD}" fill="none" ${OO}/>`;
  if (lug > 0.5)
    for (let x = 76; x < 220; x += 20)
      s += `<rect x="${x}" y="${f1(Gd - lug)}" width="12" height="${f1(lug)}" fill="${oc}" ${O}/>`;
  if (noDim) return s; // 渲染稿不標後跟高度
  s += `<g stroke="${RED}" stroke-width="2"><line x1="268" y1="${Gd}" x2="268" y2="${f1(top)}"/><line x1="258" y1="${Gd}" x2="278" y2="${Gd}"/><line x1="258" y1="${f1(top)}" x2="278" y2="${f1(top)}"/></g><path d="M262 ${f1(top + 11)}L268 ${f1(top)}L274 ${f1(top + 11)}ZM262 ${Gd - 11}L268 ${Gd}L274 ${Gd - 11}Z" fill="${RED}"/><text transform="translate(292 ${f1((top + Gd) / 2)}) rotate(90)" text-anchor="middle" font-size="22" font-weight="700" fill="${RED}">${esc(mm)}mm</text>`;
  return s;
}
