// 趨勢元素
import { checkConstruction } from '../core/components.js';
import TRENDS from '../../data/trends.json';
import { $ } from './dom.js';
import { clone, esc, f1, uid } from '../core/util.js';
import { isHex } from '../core/color.js';
import { CATS, genStyle } from '../core/data.js';
import { guessTex, lib } from '../library/libraries.js';
import { okProf } from '../core/geometry.js';
import { SIDEN, sideSVG } from '../render/views.js';
import { autoMarkers, colorFn, genOpts, vt } from '../render/sheet-layout.js';
import { S, idb, persist, set_S } from '../library/storage.js';
import { renderSheet } from './sheet.js';
import { regenerate, renderPane } from './pane-style.js';
import { slotAnchor } from './sticker-cutter.js';
// 下面這些來自執行順序較後面的模組（循環相依），只能在函式裡使用
import {
  BRANDS,
  KINDN,
  REFS,
  applyRef,
  closeModal,
  gcImgs,
  openModal,
  recolorSheet,
  set_curRef,
  syncParts,
  toast,
} from '../main.js';

/* trends */
export { TRENDS };
export const MOCHA = { code: '17-1230 TCX', cname: 'Mocha Mousse', hex: '#A47864' };
export const TRECIPE = {
  'max-cushion-super-shoe': {
    p: { sh: (v) => v * 1.35, sf: (v) => v * 1.3, hr: 14, ts: 24 },
    f: { rocker: true, split: true },
  },
  'zero-drop-barefoot': {
    p: { sh: 12, sf: 12, ts: 4, hr: 0, ot: 3, lug: 1 },
    f: { split: false, rocker: false, tread: 'hex' },
  },
  'foot-shaped-toebox': { p: { toeH: (v) => v + 7 }, f: { wideToe: true } },
  'carbon-plate-race': { f: { plate: true }, p: { sh: (v) => Math.max(v, 40) } },
  'pullcord-toggle': { f: { lacing: 'speed' } },
  'lug-trail-outsole': { p: { lug: 8, ot: 10 }, f: { tread: 'chevron', facet: true } },
  'weatherproof-membrane-material': { f: { mud: true }, tex: { upper: ['nylon', '防水透氣鞋面'] } },
  'peba-super-foam': {
    p: { sh: (v) => v * 1.15, sf: (v) => v * 1.1 },
    tex: { midsole: ['eva', 'PEBA 超臨界發泡'] },
  },
  'low-profile-racer': {
    p: { sh: 18, sf: 16, ts: 4, hr: 0, toeH: 34, vampH: 56, H: (v) => v * 0.86 },
    f: { toe: 'cap', rocker: false, split: false },
    tex: { toe: ['suede', '反毛皮 T 字鞋頭'], outsole: ['rubber', '生膠'] },
    color: { hex: '#B8864B', code: '', cname: '生膠' },
    colorParts: ['outsole'],
  },
  'chunky-dad-shoe': {
    p: { sh: 44, sf: 34 },
    f: { split: true, side: 'bands', flow: 3, heel: 'high' },
    tex: { upper: ['mesh', '三明治網布'], heel: ['suede', '反毛皮'], side: ['suede', '反毛皮'] },
  },
  'mary-jane-sneaker': { f: { strap: true, boot: false }, p: { H: (v) => Math.min(v, 90) } },
  'ballet-sneaker': {
    p: { H: (v) => v * 0.72, dip: 34, vampH: 44, toeH: 34, sh: 16, sf: 14 },
    f: { lacing: 'none', boot: false, sock: false },
    tex: { upper: ['leather', '緞面'] },
  },
  'tabi-split-toe': { f: { tabi: true } },
  'gorpcore-trail-lifestyle': {
    f: { mud: true, lacing: 'speed' },
    p: { lug: 5 },
    tex: { upper: ['nylon', '機能尼龍'] },
  },
  'metallic-chrome': {
    tex: { upper: ['metal', '金屬鍍膜皮'] },
    color: { hex: '#BFC3C8', code: '', cname: '金屬銀' },
  },
  'mocha-chocolate-brown': { tex: { upper: ['suede', '反毛皮'] }, color: MOCHA },
  'jelly-translucent-pvc': {
    tex: { upper: ['tpu', '透明 PVC'], side: ['tpu', '透明 PVC'], toe: ['tpu', '透明 PVC'] },
  },
  'recycled-biomaterial': {
    tex: {
      upper: ['knit', 'rPET 回收飛織'],
      midsole: ['eva', '甘蔗基發泡'],
      outsole: ['rubber', '回收橡膠'],
    },
  },
  'pantone-cloud-dancer': { color: 'trend', colorParts: ['upper', 'tongue'] },
};
export const TTYPE = { silhouette: '鞋型', detail: '細節', material: '材質', color: '配色' };
export let trendSel = new Set(),
  trendAuto = false;
try {
  trendAuto = localStorage.getItem('shoe-trend-auto') === '1';
} catch (e) {}
export function renderTrends() {
  $('#trend-note').textContent = TRENDS.length
    ? `${TRENDS.length} 個近期流行元素（已去識別化），勾選後可以套到目前這雙鞋。`
    : '流行元素資料整理中。';
  const g = CATS[S.style.cat].g;
  const list = TRENDS.slice().sort(
    (a, b) => (b.group === g || b.group === 'BOTH') - (a.group === g || a.group === 'BOTH'),
  );
  $('#trends').innerHTML = list
    .map(
      (t) =>
        `<div class="tcard"><label><input type="checkbox" data-trend="${esc(t.id)}"${trendSel.has(t.id) ? ' checked' : ''}><span><b>${esc(t.name)}</b><span class="tbadge">${TTYPE[t.type] || t.type}</span><span class="tbadge">${t.group === 'BOTH' ? '兩者皆可' : t.group === 'PERFORMANCE' ? 'Performance' : 'Lifestyle'}</span>${TRECIPE[t.id] ? '' : '<span class="tbadge">僅供參考</span>'}<br>${esc(t.desc)}</span></label></div>`,
    )
    .join('');
  $('#trend-auto').checked = trendAuto;
}
$('#trends').addEventListener('change', (e) => {
  const c = e.target.closest('[data-trend]');
  if (!c) return;
  if (c.checked) trendSel.add(c.dataset.trend);
  else trendSel.delete(c.dataset.trend);
});
$('#trend-auto').addEventListener('change', (e) => {
  trendAuto = e.target.checked;
  try {
    localStorage.setItem('shoe-trend-auto', trendAuto ? '1' : '0');
  } catch (err) {}
});
export function trendColor(t) {
  const p = (t.pantone || [])[0];
  if (!p || !isHex(p.hex)) return null;
  return { code: (p.code + (p.sfx ? ' ' + p.sfx : '')).trim(), cname: p.name, hex: p.hex.toUpperCase() };
}
export function applyTrend(t) {
  return applyRecipe(S, t);
}
export function applyRecipe(S, t) {
  const r = TRECIPE[t.id];
  if (!r) return false;
  const st = S.style;
  if (r.p) for (const k in r.p) st.p[k] = typeof r.p[k] === 'function' ? r.p[k](st.p[k], st) : r.p[k];
  if (r.f) for (const k in r.f) st.f[k] = r.f[k];
  if (r.v) for (const k in r.v) st.v[k] = r.v[k];
  if (r.prof && okProf(r.prof)) {
    st.prof = JSON.parse(JSON.stringify(r.prof));
    st.f.useProf = true;
  }
  syncParts(S);
  const matOf = (part) => S.mats.find((m) => m.id === S.assign[part]);
  if (r.tex)
    for (const part in r.tex) {
      const m = matOf(part);
      if (m) {
        m.tex = r.tex[part][0];
        if (r.tex[part][1]) m.name = r.tex[part][1];
      }
    }
  if (r.color) {
    const c = r.color === 'trend' ? trendColor(t) : r.color;
    if (c)
      for (const part of r.colorParts || ['upper']) {
        const m = matOf(part);
        if (m) {
          m.hex = c.hex;
          m.code = c.code || '';
          m.cname = c.cname || '';
        }
      }
  }
  if (r.colors)
    for (const part in r.colors) {
      let m = matOf(part);
      const c = r.colors[part];
      if (m && c) {
        // 這個材料如果還被別的部位共用，先拆成獨立一筆再上色，免得改一個部位連帶改到其他部位
        if (
          Object.keys(S.assign).some(
            (k) => k !== part && S.assign[k] === m.id && !(r.colors[k] && r.colors[k].hex === c.hex),
          )
        ) {
          m = Object.assign({}, m, { id: uid() });
          S.mats.push(m);
          S.assign[part] = m.id;
          for (const k in r.colors)
            if (
              k !== part &&
              r.colors[k] &&
              r.colors[k].hex === c.hex &&
              S.assign[k] === matOf(k).id &&
              matOf(k).name === m.name
            )
              S.assign[k] = m.id;
        }
        m.hex = c.hex;
        m.code = c.code || '';
        m.cname = c.cname || '';
      }
    }
  if (r.fix) r.fix(S);
  S.trends = Array.from(new Set([...(S.trends || []), t.id]));
  return true;
}
export function applyTrends(ids, quiet) {
  let n = 0;
  for (const id of ids) {
    const t =
      TRENDS.find((x) => x.id === id) || BRANDS.find((x) => x.id === id || (x.ids || []).includes(id));
    if (t && applyTrend(t)) n++;
  }
  S.markers = [...S.markers.filter((m) => m.kind === 'text'), ...autoMarkers(S)];
  if (S.layout === 'options') genOpts(S);
  renderSheet();
  renderPane();
  persist();
  // 套用完檢查構造：混搭出不合理的組合時提醒
  const bad = n ? checkConstruction(S.style).length : 0;
  if (!quiet)
    toast(
      n
        ? `已套用 ${n} 個流行元素` + (bad ? `；構造檢查有 ${bad} 項要注意，請按「零件表」查看` : '')
        : '勾選的元素沒有可以自動套用的設定',
    );
  return n;
}
$('#b-trend-apply').addEventListener('click', () => {
  if (!trendSel.size) {
    toast('先勾選流行元素');
    return;
  }
  applyTrends([...trendSel]);
});
export function companyMats(S) {
  if (!lib.mats.length) return 0;
  let n = 0;
  for (const m of S.mats) {
    const t = m.tex || guessTex(m.name),
      c = lib.mats.filter((x) => (x.tex || guessTex(x.name)) === t);
    if (!c.length) continue;
    const x = c[Math.floor(Math.random() * c.length)];
    m.name = x.name;
    m.vendor = x.vendor || '';
    m.code = x.code || '';
    m.cname = x.cname || '';
    if (isHex(x.hex) && x.hex.toUpperCase() !== '#CCCCCC') m.hex = x.hex;
    m.tex = t;
    n++;
  }
  return n;
}
export function mixGenerate() {
  const cat = S.style.cat,
    g = CATS[cat].g,
    pool = REFS.filter((r) => r.cat === cat);
  const was = trendAuto;
  trendAuto = false;
  applyRef.quiet = true;
  if (pool.length) {
    let r = pool[Math.floor(Math.random() * pool.length)];
    set_curRef(r);
    applyRef(r);
  } else regenerate(cat);
  applyRef.quiet = false;
  trendAuto = was;
  const nc = companyMats(S);
  const tp = TRENDS.filter((t) => TRECIPE[t.id] && (t.group === g || t.group === 'BOTH'));
  const chosen = [],
    types = new Set();
  for (let i = 0; i < 30 && chosen.length < 2; i++) {
    const t = tp[Math.floor(Math.random() * tp.length)];
    if (!t || chosen.includes(t.id) || types.has(t.type)) continue;
    chosen.push(t.id);
    types.add(t.type);
  }
  {
    const kinds = elementKinds(),
      used = new Set();
    for (let i = 0; i < 20 && used.size < 3; i++) {
      const k = kinds[Math.floor(Math.random() * kinds.length)];
      if (used.has(k)) continue;
      const el = pickElement([k]);
      if (el) {
        chosen.push(el.id);
        used.add(k);
      }
    }
  }
  if (chosen.length) applyTrends(chosen, true);
  else {
    renderSheet();
    persist();
  }
  S.mixNote = nc ? `材料取自素材庫 ${nc} 項` : '';
  renderSheet();
  persist();
  toast(
    `混搭：${S.ref ? [S.ref.brand, S.ref.model].filter(Boolean).join(' ') : '隨機鞋型'}＋${chosen.map((id) => (TRENDS.find((x) => x.id === id) || BRANDS.find((x) => x.id === id || (x.ids || []).includes(id))).name).join('＋') || '無流行元素'}${nc ? '＋素材庫材料' : ''}`,
  );
}
export const SLOTS = {
  prop: { n: '鞋型比例', p: ['sh', 'sf', 'ts', 'H', 'dip', 'ot', 'toeH', 'vampH', 'hr'], f: ['rocker'] },
  side: {
    n: '側飾',
    f: [
      'side',
      'sx',
      'ex',
      'sw',
      'sk',
      'smA',
      'smB',
      'sideGrad',
      'sideLayers',
      'layerDx',
      'layerDy',
      'halftone',
      'cage',
      'cageW',
      'cageSk',
      'saddle',
      'sadX',
      'sadW',
      'flow',
      'flowT0',
      'flowGap',
      'flowA',
      'flowPh',
      'tonal',
    ],
  },
  toe: { n: '鞋頭', f: ['toe', 'xc', 'capH', 'xb', 'bh', 'perf', 'brogue', 'moc', 'penny', 'last'] },
  heel: { n: '後跟', f: ['heel', 'xh', 'clip', 'clipH', 'clipL', 'tab', 'heelTab', 'stripes', 'reflect'] },
  sole: {
    n: '鞋底',
    p: ['lug'],
    f: [
      'tread',
      'split',
      'cup',
      'facet',
      'plate',
      'airWin',
      'pods',
      'crash',
      'welt',
      'jute',
      'stack',
      'swallow',
      'wavePlate',
      'saw',
      'foxing',
      'mud',
      'm',
      'mA',
      'mPh',
      'mudR',
    ],
  },
  lace: {
    n: '綁帶與領口',
    f: [
      'lacing',
      'eyelets',
      'we',
      'sock',
      'sockH',
      'strap',
      'cables',
      'pocket',
      'foldTongue',
      'kiltie',
      'monk',
      'dring',
      'boat360',
      'closure',
      'gillie',
      'laceFlat',
    ],
  },
  color: { n: '配色' },
};
export let batchLocks = new Set(['color']),
  batchVars = [],
  batchN = 9,
  batchTrend = false,
  batchStk = true,
  batchEl = true,
  stkCache = [];
export function makeVariant() {
  const seed = 1 + Math.floor(Math.random() * 1e9),
    g = genStyle(S.style.cat, seed),
    st = clone(S.style);
  for (const k in SLOTS) {
    if (batchLocks.has(k) || k === 'color') continue;
    const sl = SLOTS[k];
    for (const x of sl.p || []) st.p[x] = g.p[x];
    for (const x of sl.f || []) st.f[x] = g.f[x];
  }
  const v = { style: st, mats: clone(S.mats), assign: clone(S.assign), trends: (S.trends || []).slice() };
  syncParts(v);
  if (!batchLocks.has('color')) recolorSheet(v, seed);
  const stkPool = stkCache.filter((x) => (x.slot || 'free') !== 'free');
  if (batchStk && stkPool.length) {
    const n = 1 + (Math.random() < 0.5 ? 1 : 0),
      used = new Set();
    v.elems = [];
    for (let i = 0; i < 8 && v.elems.length < n; i++) {
      const x = stkPool[Math.floor(Math.random() * stkPool.length)],
        sl = x.slot || 'free';
      if (used.has(sl)) continue;
      used.add(sl);
      const a = slotAnchor(st, sl),
        w = a[2] * (0.85 + Math.random() * 0.3),
        h = (w * (x.h || 1)) / (x.w || 1);
      v.elems.push({ url: x.url, name: x.name, slot: sl, x: a[0], y: a[1], w, h });
    }
  }
  const lockedKeys = new Set();
  for (const k of batchLocks) {
    const sl = SLOTS[k];
    if (sl) for (const x of [...(sl.p || []), ...(sl.f || [])]) lockedKeys.add(x);
  }
  const ok = (r) =>
    !Object.keys(r.p || {})
      .concat(Object.keys(r.f || {}))
      .some((x) => lockedKeys.has(x)) && !(batchLocks.has('color') && (r.color || r.tex));
  if (batchEl) {
    for (const k in SLOTKIND) {
      if (batchLocks.has(k) || Math.random() < 0.4) continue;
      const el = pickElement(SLOTKIND[k], ok);
      if (el) applyRecipe(v, el);
    }
  }
  if (batchTrend) {
    const gg = CATS[st.cat].g,
      tp = TRENDS.filter(
        (t) => TRECIPE[t.id] && ok(TRECIPE[t.id]) && (t.group === gg || t.group === 'BOTH'),
      ).concat(BRANDS.filter((b) => TRECIPE[b.id] && ok(TRECIPE[b.id])));
    const t = tp[Math.floor(Math.random() * tp.length)];
    if (t) applyRecipe(v, t);
  }
  return v;
}
export function variantLabel(v) {
  const f = v.style.f,
    a = [`側飾：${SIDEN[f.side] || f.side}`];
  if (f.airWin) a.push('氣墊窗');
  if (f.cables) a.push('細纜線');
  if (f.pods) a.push('分段中空大底');
  if (f.crash) a.push('分段後跟');
  if (f.swallow) a.push('燕尾後跟');
  if (f.wavePlate) a.push('波浪片');
  if (f.saw) a.push('鋸齒厚底');
  if (f.foxing) a.push('圍條彩線');
  if (f.reflect) a.push('反光條');
  if (f.pocket) a.push('收納袋');
  if ((v.elems || []).length) a.push('元件：' + v.elems.map((e) => e.name).join('、'));
  if (f.cage > 0) a.push(`支撐條×${f.cage}`);
  if (f.saddle) a.push('中段飾片');
  a.push(`鞋頭：${f.toe === 'cap' ? '鞋頭片' : f.toe === 'bumper' ? '護趾' : '無'}`);
  a.push(`後跟：${{ tab: '拉片', loop: '織帶環', fin: '尾翼' }[f.heelTab || 'tab']}`);
  a.push({ speed: '快速拉繩', none: '無鞋帶', dial: '旋鈕鋼索', zip: '拉鍊' }[f.lacing] || '一般鞋帶');
  if (f.foldTongue) a.push('外翻鞋舌');
  if (f.brogue) a.push('雕花沖孔');
  if (f.moc) a.push('莫卡辛縫線');
  if (f.kiltie) a.push('流蘇');
  if (f.penny) a.push('便士帶');
  if (f.monk) a.push('孟克扣帶');
  if (f.dring) a.push('D 環');
  if (f.boat360) a.push('360° 綁帶');
  if (f.welt) a.push('沿條車線');
  if (f.last && f.last !== 'std')
    a.push({ round: '圓頭楦', square: '方頭楦', point: '尖頭楦' }[f.last] || '');
  if (f.closure === 'derby') a.push('德比鞋耳');
  if (f.closure === 'oxford') a.push('牛津鞋耳');
  if (f.gillie) a.push('吉利式綁帶');
  if (f.laceFlat) a.push('扁平鞋帶');
  if (f.jute) a.push('繩編大底');
  if (f.stack) a.push('層疊後跟');
  if (f.toe === 'wing') a.push('翼紋鞋頭');
  const tn = (v.trends || [])
    .map(
      (id) =>
        (
          TRENDS.find((x) => x.id === id) ||
          BRANDS.find((x) => x.id === id || (x.ids || []).includes(id)) ||
          {}
        ).name,
    )
    .filter(Boolean);
  if (tn.length) a.push('元素：' + tn.join('、'));
  return a.join('｜');
}
export function renderBatch() {
  const locks = Object.entries(SLOTS)
    .map(
      ([k, sl]) =>
        `<button data-lock="${k}" aria-pressed="${batchLocks.has(k)}">${batchLocks.has(k) ? '🔒 ' : ''}${sl.n}</button>`,
    )
    .join('');
  const grid = batchVars
    .map(
      (v, i) =>
        `<div class="sitem"><div class="th"><svg viewBox="0 -40 600 350">${sideSVG(v.style, colorFn(v), 'bv' + i, true)}${(v.elems || []).map((e) => `<image href="${e.url}" x="${f1(e.x - e.w / 2)}" y="${f1(e.y - e.h / 2)}" width="${f1(e.w)}" height="${f1(e.h)}" preserveAspectRatio="none"/>`).join('')}</svg></div><div class="b"><span class="muted">${esc(variantLabel(v))}</span></div><div class="a"><button class="btn small" data-bv-use="${i}">採用</button><button class="btn small ghost" data-bv-save="${i}">另存新稿</button></div></div>`,
    )
    .join('');
  $('#m-body').innerHTML =
    `<p class="muted">按下的部位（🔒）會保持跟目前這雙一樣，其他部位每款隨機換模組。</p><div class="seg" id="bt-locks">${locks}</div><div class="row" style="margin:10px 0"><select id="bt-n" aria-label="數量">${[6, 9, 12].map((n) => `<option${n === batchN ? ' selected' : ''}>${n}</option>`).join('')}</select><button class="btn primary" id="bt-go">生成 ${batchN} 款</button><label class="row" style="gap:6px;font-size:13px"><input type="checkbox" id="bt-el"${batchEl ? ' checked' : ''}> 依部位從元素庫抽元素</label><label class="row" style="gap:6px;font-size:13px"><input type="checkbox" id="bt-trend"${batchTrend ? ' checked' : ''}> 每款加 1 個流行元素</label><label class="row" style="gap:6px;font-size:13px"><input type="checkbox" id="bt-stk"${batchStk ? ' checked' : ''}> 從元件庫放元件（${stkCache.filter((x) => (x.slot || 'free') !== 'free').length} 個可用）</label>${batchVars.length ? '<button class="btn ghost" id="bt-saveall">全部另存為設計稿</button>' : ''}</div><div class="slist">${grid}</div>`;
}
export function elemsToPlaced(Sx, v) {
  Sx.placed = (Sx.placed || []).filter((q) => !q.auto);
  const T = vt('lat', v.style);
  for (const e of v.elems || []) {
    const id = 'img' + uid();
    Sx.imgs[id] = e.url;
    Sx.placed.push({
      id: uid(),
      img: id,
      name: e.name,
      x: T.ox + e.x * T.s,
      y: T.oy + e.y * T.s,
      w: e.w * T.s,
      h: e.h * T.s,
      rot: 0,
      flip: false,
      auto: true,
    });
  }
}
export function openBatch() {
  openModal('模組化批次生成', '');
  if (!batchVars.length) batchVars = Array.from({ length: batchN }, makeVariant);
  renderBatch();
  $('#m-body').onclick = async (e) => {
    const l = e.target.closest('[data-lock]');
    if (l) {
      const k = l.dataset.lock;
      if (batchLocks.has(k)) batchLocks.delete(k);
      else batchLocks.add(k);
      renderBatch();
      return;
    }
    if (e.target.id === 'bt-go') {
      batchN = +$('#bt-n').value;
      batchTrend = $('#bt-trend').checked;
      batchStk = $('#bt-stk').checked;
      batchEl = $('#bt-el').checked;
      batchVars = Array.from({ length: batchN }, makeVariant);
      renderBatch();
      return;
    }
    const u = e.target.closest('[data-bv-use]');
    if (u) {
      const v = batchVars[+u.dataset.bvUse];
      S.style = clone(v.style);
      S.mats = clone(v.mats);
      S.assign = clone(v.assign);
      S.trends = (v.trends || []).slice();
      S.heelMM = S.heelMM || v.style.heelMM;
      elemsToPlaced(S, v);
      gcImgs();
      S.markers = [...S.markers.filter((m) => m.kind === 'text'), ...autoMarkers(S)];
      if (S.layout === 'options') genOpts(S);
      closeModal();
      renderSheet();
      renderPane();
      persist();
      toast('已採用這款');
      return;
    }
    const sv = e.target.closest('[data-bv-save]');
    if (sv) {
      await saveVariant(batchVars[+sv.dataset.bvSave], +sv.dataset.bvSave);
      sv.textContent = '已另存';
      sv.disabled = true;
      return;
    }
    if (e.target.id === 'bt-saveall') {
      for (let i = 0; i < batchVars.length; i++) await saveVariant(batchVars[i], i);
      toast(`已另存 ${batchVars.length} 張設計稿，可在「我的設計稿」查看`);
      return;
    }
  };
  $('#m-body').onchange = (e) => {
    if (e.target.id === 'bt-n') {
      batchN = +e.target.value;
      renderBatch();
    }
    if (e.target.id === 'bt-trend') batchTrend = e.target.checked;
    if (e.target.id === 'bt-stk') batchStk = e.target.checked;
    if (e.target.id === 'bt-el') batchEl = e.target.checked;
  };
}
export async function saveVariant(v, i) {
  const c = clone(S);
  c.id = 's' + Date.now().toString(36) + uid();
  c.updated = Date.now();
  c.style = clone(v.style);
  c.mats = clone(v.mats);
  c.assign = clone(v.assign);
  c.imgs = Object.assign({}, S.imgs);
  elemsToPlaced(c, v);
  c.trends = (v.trends || []).slice();
  c.header.code = (S.header.code || '款') + '-' + String.fromCharCode(65 + (i % 26));
  const T = S;
  set_S(c);
  c.markers = [...c.markers.filter((m) => m.kind === 'text'), ...autoMarkers(c)];
  set_S(T);
  try {
    await idb.put(clone(c));
  } catch (e) {
    toast('存不進這個瀏覽器');
  }
}
export const SLOTKIND = {
  prop: ['silhouette'],
  side: ['upper'],
  toe: ['toe'],
  heel: ['heel'],
  sole: ['sole'],
  lace: ['lacing'],
  color: ['color', 'material'],
};
export let elAuto = true;
try {
  elAuto = localStorage.getItem('shoe-el-auto') !== '0';
} catch (e) {}
export const isYear = (e) => /^\d{4}$/.test(String(e || ''));
export let eraSel = new Set(),
  elRatio = 0.5;
try {
  const v = JSON.parse(localStorage.getItem('shoe-era') || 'null');
  if (v) {
    eraSel = new Set(v.sel || []);
    elRatio = v.ratio ?? 0.5;
  }
} catch (e) {}
export function saveEra() {
  try {
    localStorage.setItem('shoe-era', JSON.stringify({ sel: [...eraSel], ratio: elRatio }));
  } catch (e) {}
}
export const eraOf = (b) => b.era || 'brand';
export const ERAN = (e) =>
  e === 'classic' ? '經典' : e === 'brand' ? '品牌語彙' : isYear(e) ? e + ' 流行' : e;
export function eraOk(b) {
  return !eraSel.size || eraSel.has(eraOf(b));
}
export function pickElement(kinds, okFn) {
  const pool = BRANDS.filter(
    (b) => TRECIPE[b.id] && kinds.includes(b.kind) && eraOk(b) && (!okFn || okFn(TRECIPE[b.id])),
  );
  if (!pool.length) return null;
  const tp = pool.filter((b) => isYear(eraOf(b))),
    bp = pool.filter((b) => !isYear(eraOf(b)));
  const use = tp.length && bp.length ? (Math.random() < elRatio ? tp : bp) : pool;
  return use[Math.floor(Math.random() * use.length)];
}
export function elementKinds() {
  return Object.keys(KINDN).filter((k) => BRANDS.some((b) => b.kind === k && TRECIPE[b.id] && eraOk(b)));
}
export function partElements(Sx, n) {
  const kinds = elementKinds(),
    used = [];
  for (let i = 0; i < 20 && used.length < n; i++) {
    const k = kinds[Math.floor(Math.random() * kinds.length)];
    if (used.some((u) => u.kind === k)) continue;
    const el = pickElement([k]);
    if (el && applyRecipe(Sx, el)) used.push(el);
  }
  return used;
}
export function autoTrends() {
  if (!trendAuto) return;
  const g = CATS[S.style.cat].g;
  const pool = TRENDS.filter((t) => TRECIPE[t.id] && (t.group === g || t.group === 'BOTH'));
  if (!pool.length) return;
  const pickN = 1 + (Math.random() < 0.5 ? 1 : 0),
    chosen = [];
  const types = new Set();
  for (let i = 0; i < 20 && chosen.length < pickN; i++) {
    const t = pool[Math.floor(Math.random() * pool.length)];
    if (chosen.includes(t.id) || types.has(t.type)) continue;
    chosen.push(t.id);
    types.add(t.type);
  }
  applyTrends(chosen, true);
  toast('已加入流行元素：' + chosen.map((id) => TRENDS.find((x) => x.id === id).name).join('、'));
}

export function set_batchVars(v) {
  return (batchVars = v);
}

export function set_stkCache(v) {
  return (stkCache = v);
}

export function set_elAuto(v) {
  return (elAuto = v);
}

export function set_elRatio(v) {
  return (elRatio = v);
}
