// 設計元素庫
import BRANDS from '../../data/elements.json';
import { $ } from './dom.js';
import { esc } from '../core/util.js';
import { lib } from '../library/libraries.js';
import {
  ERAN,
  TRECIPE,
  applyTrends,
  elAuto,
  elRatio,
  eraOf,
  eraOk,
  eraSel,
  isYear,
  saveEra,
  set_elAuto,
  set_elRatio,
} from './trends.js';
// 下面這些來自執行順序較後面的模組（循環相依），只能在函式裡使用
import { toast } from '../main.js';

/* brand design language */
export { BRANDS };
export const RED_ = { code: '19-1664 TCX', cname: 'True Red', hex: '#BF1932' },
  NAVY_ = { code: '19-4052 TCX', cname: 'Classic Blue', hex: '#0F4C81' },
  WHITE_ = { code: '', cname: '白', hex: '#F2F1EC' },
  GREY_ = { code: '', cname: '灰', hex: '#8B8D8F' };
Object.assign(TRECIPE, {
  el01: { f: { split: true, tread: 'flex' } },
  el02: { f: { sock: true, sockH: 30, boot: false }, tex: { collar: ['knit', '彈性針織領口'] } },
  el05: { tex: { upper: ['suede', '麂皮鞋面'] } },
  el08: { p: { sh: 46, sf: 38 }, f: { saw: true, split: false } },
  el09: { colors: { upper: WHITE_, side: RED_, heel: NAVY_, toe: NAVY_ } },
  el10: {
    f: { plate: true, rocker: true },
    p: { sh: (v) => v * 1.2, hr: 10 },
    tex: { midsole: ['eva', 'PEBA 超臨界發泡'] },
  },
  el11: { p: { lug: 5, ot: 10 }, f: { tread: 'block', toe: 'bumper' } },
  el12: {
    f: { side: 'none', stripes: false, flow: 0, sideGrad: 'none', halftone: false },
    fix: (S) => {
      const u = S.mats.find((m) => m.id === S.assign.upper);
      if (!u) return;
      for (const k of ['side', 'heel', 'toe', 'eyestay', 'tongue', 'cage', 'saddle']) {
        const m = S.mats.find((x) => x.id === S.assign[k]);
        if (m && m !== u) {
          m.hex = u.hex;
          m.code = u.code;
          m.cname = u.cname;
        }
      }
    },
  },
  el13: { p: { sh: (v) => v * 1.4, sf: (v) => v * 1.35 }, f: { rocker: true } },
  el14: { p: { hr: 14, ts: 24 }, f: { rocker: true }, generic: true },
  el15: { p: { sh: (v) => v * 1.2, sf: (v) => v * 1.15 }, tex: { midsole: ['eva', '外露式發泡中底'] } },
  el16: { f: { pods: true }, generic: true },
  el17: { f: { plate: true }, generic: true },
  el20: { f: { airWin: true }, generic: true },
  el22: { f: { saddle: true }, generic: true },
  el23: {
    tex: {
      upper: ['mesh', '網布'],
      toe: ['suede', '麂皮'],
      heel: ['suede', '麂皮'],
      side: ['suede', '麂皮'],
    },
    colors: { upper: GREY_ },
  },
  el34: { f: { sock: true, sockH: 22, boot: false }, tex: { collar: ['nylon', '氯丁橡膠內靴'] } },
  el35: { f: { airWin: true }, generic: true },
  el38: { tex: { midsole: ['pellet', '顆粒發泡中底'] }, generic: true },
  el39: { f: { lacing: 'speed', pocket: true }, generic: true },
  el40: { f: { saddle: true, sadW: 90, cage: 3 }, generic: true },
  el41: { p: { lug: 6, ot: 9 }, f: { tread: 'chevron', facet: true }, generic: true },
  el42: { f: { wavePlate: true }, generic: true },
  el43: { f: { wavePlate: true } },
  el44: { tex: { midsole: ['eva', 'PEBA 超臨界發泡'] }, p: { sh: (v) => v * 1.15 }, generic: true },
  el45: { f: { airWin: true }, generic: true },
  el46: { tex: { midsole: ['eva', '混合緩震發泡'] }, generic: true },
  el48: { f: { crash: true } },
  el49: {
    fix: (S) => {
      S.style.p.sh = S.style.p.sf;
      S.style.p.hr = 0;
    },
  },
  el50: { f: { wideToe: true }, p: { toeH: (v) => v + 6 } },
  el52: { p: { lug: 5 }, f: { tread: 'block' } },
  el53: {
    f: { toe: 'bumper', mud: true, mudR: 'front' },
    tex: { upper: ['mesh', '網布'], heel: ['suede', '麂皮'], side: ['suede', '麂皮'] },
  },
  el54: { f: { sock: true, sockH: 38, boot: false }, tex: { collar: ['nylon', '過踝防雪套'] } },
  el55: { p: { lug: 6, ot: 8 }, f: { tread: 'chevron' } },
  el56: { tex: { upper: ['knit', '生物基高強度纖維鞋面'] }, f: { side: 'none', flow: 0 } },
  el57: { p: { lug: 5 }, f: { tread: 'chevron', facet: true } },
  el59: {
    f: { mud: true, mudR: 'full', m: 18, mA: 2 },
    tex: { mud: ['rubber', '橡膠護緣'] },
    colors: { mud: { code: '', cname: '黑', hex: '#232323' } },
  },
  el61: {
    p: { sh: 20, sf: 16, ts: 5, hr: 0 },
    f: { toe: 'none', side: 'none', flow: 0, rocker: false },
    tex: { upper: ['leather', '皮革'] },
  },
  el63: {
    tex: { outsole: ['rubber', '天然野生橡膠大底'] },
    colors: { outsole: { code: '', cname: '生膠', hex: '#B8864B' } },
  },
  el64: { tex: { upper: ['knit', '尤加利纖維針織'] } },
  el65: { tex: { midsole: ['eva', '甘蔗基發泡'] } },
  el68: { p: { lug: 3 }, f: { tread: 'block' } },
  el69: {
    tex: {
      upper: ['nylon', '尼龍'],
      toe: ['suede', '麂皮'],
      heel: ['suede', '麂皮'],
      side: ['suede', '麂皮'],
    },
    colors: {
      upper: { code: '', cname: '白', hex: '#F2F1EC' },
      side: { code: '19-1664 TCX', cname: 'True Red', hex: '#BF1932' },
      heel: { code: '14-0848 TCX', cname: 'Mimosa', hex: '#F0C05A' },
    },
  },
  el74: { tex: { midsole: ['eva', '超臨界發泡中底'] }, p: { sh: (v) => v * 1.1 }, generic: true },
  el75: { tex: { midsole: ['eva', '氮氣超臨界發泡'] }, generic: true },
  el76: {
    f: { clip: true, clipH: 0.4, clipL: 150, mud: true, mudR: 'rear' },
    tex: { clip: ['tpu', 'TPU 外側框架'] },
    generic: true,
  },
  el77: { f: { plate: true, split: true }, generic: true },
  el78: { tex: { outsole: ['rubber', '高耐磨橡膠大底'] }, generic: true },
  el32: {
    f: { side: 'none', flow: 0, toe: 'none', cage: 0, saddle: false },
    p: { sh: 26, sf: 22 },
    tex: { upper: ['leather', '全粒面皮'] },
    colors: { upper: WHITE_ },
  },
});
for (const b of BRANDS) if (b.recipe && !TRECIPE[b.id]) TRECIPE[b.id] = b.recipe;
lib.userEls = Array.isArray(lib.userEls) ? lib.userEls : [];
lib.yearShoes = Array.isArray(lib.yearShoes) ? lib.yearShoes : [];
for (const e of lib.userEls) {
  if (!BRANDS.some((b) => b.id === e.id)) BRANDS.push(e);
  if (e.recipe) TRECIPE[e.id] = e.recipe;
}
export let brandSel = new Set();
export const KINDN = {
  silhouette: '鞋型',
  upper: '鞋面',
  toe: '鞋頭',
  heel: '後跟',
  lacing: '綁帶',
  sole: '鞋底',
  material: '材質',
  color: '配色',
};
$('#era-bar').addEventListener('click', (e) => {
  const b = e.target.closest('[data-era]');
  if (!b) return;
  const k = b.dataset.era;
  if (eraSel.has(k)) eraSel.delete(k);
  else eraSel.add(k);
  saveEra();
  renderBrands();
});
$('#era-bar').addEventListener('input', (e) => {
  if (e.target.id !== 'el-ratio') return;
  set_elRatio(+e.target.value);
  e.target.nextElementSibling.textContent = Math.round(elRatio * 100) + '%';
  saveEra();
});
$('#el-auto').addEventListener('change', (e) => {
  set_elAuto(e.target.checked);
  try {
    localStorage.setItem('shoe-el-auto', elAuto ? '1' : '0');
  } catch (err) {}
});
export function renderEraBar() {
  const eras = [...new Set(BRANDS.map(eraOf))].sort(
    (a, b) => isYear(a) - isYear(b) || String(a).localeCompare(String(b)),
  );
  {
    const n0 = eraSel.size;
    for (const e of [...eraSel]) if (!eras.includes(e)) eraSel.delete(e);
    if (eraSel.size !== n0) saveEra();
  }
  $('#era-bar').innerHTML =
    `<div class="seg">${eras.map((e) => `<button data-era="${esc(e)}" aria-pressed="${eraSel.has(e)}">${esc(ERAN(e))}（${BRANDS.filter((b) => eraOf(b) === e).length}）</button>`).join('')}</div><label class="trow"><span>年度流行比例</span><input type="range" id="el-ratio" min="0" max="1" step=".05" value="${elRatio}"><span class="mono">${Math.round(elRatio * 100)}%</span></label><p class="muted">不選年份＝全部都用；比例＝隨機抽元素時抽到年度流行元素的機率。</p>`;
}
export function renderBrands() {
  $('#el-auto').checked = elAuto;
  renderEraBar();
  const kinds = Object.keys(KINDN).filter((k) => BRANDS.some((b) => b.kind === k && eraOk(b)));
  $('#brand-note').textContent =
    `${BRANDS.length} 個通用設計元素（已去識別化），依部位分組；可套用的會直接改到這雙鞋。`;
  $('#brands').innerHTML = kinds
    .map(
      (k) =>
        `<details class="bgrp"><summary>${KINDN[k]}（${BRANDS.filter((b) => b.kind === k && eraOk(b)).length}）</summary>${BRANDS.filter(
          (b) => b.kind === k && eraOk(b),
        )
          .map((b) => {
            const can = !!TRECIPE[b.id];
            return `<div class="tcard"><label>${can ? `<input type="checkbox" data-brand="${esc(b.id)}"${brandSel.has(b.id) ? ' checked' : ''}>` : '<span style="width:13px"></span>'}<span><b>${esc(b.name)}</b><span class="tbadge">${esc(ERAN(eraOf(b)))}</span>${!can ? '<span class="tbadge">僅供參考</span>' : ''}<br>${esc(b.desc)}</span></label></div>`;
          })
          .join('')}</details>`,
    )
    .join('');
}
$('#brands').addEventListener('change', (e) => {
  const c = e.target.closest('[data-brand]');
  if (!c) return;
  if (c.checked) brandSel.add(c.dataset.brand);
  else brandSel.delete(c.dataset.brand);
});
$('#b-brand-apply').addEventListener('click', () => {
  if (!brandSel.size) {
    toast('先勾選設計元素');
    return;
  }
  applyTrends([...brandSel]);
});
