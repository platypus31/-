// 款式面板
import { $, $$ } from './dom.js';
import { CATS, PART_ORDER, ROLE, genStyle, rng } from '../core/data.js';
import { colorway, palette } from '../library/libraries.js';
import { autoMarkers, genOpts } from '../render/sheet-layout.js';
import { S, persist, stk } from '../library/storage.js';
import { renderSheet, renderStatus } from './sheet.js';
// 下面這些來自執行順序較後面的模組（循環相依），只能在函式裡使用
import {
  REFS,
  applyRef,
  curRef,
  mixGenerate,
  openBatch,
  renderBenchPane,
  renderBlockPane,
  renderBrands,
  renderColorPane,
  renderHeadPane,
  renderMarksPane,
  renderMatsPane,
  renderPartsPane,
  renderRef,
  renderTrends,
  renderTunePane,
  renderViewsPane,
  renderYearPane,
  set_batchVars,
  set_curMatId,
  set_curRef,
  set_stkCache,
  toast,
} from '../main.js';

/* ---------- UI: tabs ---------- */
export let tab = 'style';
$('#ptabs').addEventListener('click', (e) => {
  const b = e.target.closest('[data-tab]');
  if (!b) return;
  tab = b.dataset.tab;
  $$('#ptabs [data-tab]').forEach((x) => x.setAttribute('aria-selected', String(x === b)));
  $$('.pane').forEach((p) => (p.hidden = p.dataset.pane !== tab));
  renderPane();
});
export function renderPane() {
  ({
    bench: renderBenchPane,
    style: renderStylePane,
    year: renderYearPane,
    parts: renderPartsPane,
    block: renderBlockPane,
    tune: renderTunePane,
    mats: renderMatsPane,
    color: renderColorPane,
    marks: renderMarksPane,
    head: renderHeadPane,
    views: renderViewsPane,
  })[tab]();
}
/* style pane */
export function renderStylePane() {
  const chip = (k) => `<button data-cat="${k}" aria-pressed="${S.style.cat === k}">${CATS[k].n}</button>`;
  $('#cat-perf').innerHTML = Object.keys(CATS)
    .filter((k) => CATS[k].g === 'PERFORMANCE')
    .map(chip)
    .join('');
  $('#cat-life').innerHTML = Object.keys(CATS)
    .filter((k) => CATS[k].g === 'LIFESTYLE')
    .map(chip)
    .join('');
  $('#seedlabel').textContent = `${S.style.cat}-${S.style.seed}`;
  $('#heelmm').value = S.heelMM;
  $$('#layout-seg [data-layout]').forEach((b) =>
    b.setAttribute('aria-pressed', String((S.layout || 'standard') === b.dataset.layout)),
  );
  $('#opt-actions').hidden = S.layout !== 'options';
  renderRef();
  renderTrends();
  renderBrands();
}
export function regenerate(cat) {
  const pool = REFS.filter((r) => r.cat === cat);
  if (pool.length) {
    let r = curRef;
    for (let i = 0; i < 8 && (!r || r === curRef || r.cat !== cat); i++)
      r = pool[Math.floor(Math.random() * pool.length)];
    set_curRef(r);
    applyRef(r);
    return;
  }
  const seed = 1000 + Math.floor(Math.random() * 9000);
  S.style = genStyle(cat, seed);
  S.heelMM = S.style.heelMM;
  S.ref = null;
  const cw = colorway(S.style, seed);
  S.mats = cw.mats;
  S.assign = cw.assign;
  S.markers = [...S.markers.filter((m) => m.kind === 'text'), ...autoMarkers(S)];
  set_curMatId(S.mats[0] && S.mats[0].id);
  renderSheet();
  renderStatus();
  renderPane();
  persist();
}
$('[data-pane="style"]').addEventListener('click', (e) => {
  const c = e.target.closest('[data-cat]');
  if (c) regenerate(c.dataset.cat);
});
$('#b-gen').addEventListener('click', () => {
  const had = REFS.some((r) => r.cat === S.style.cat);
  regenerate(S.style.cat);
  if (!had) toast(`已生成新的${CATS[S.style.cat].n}款式`);
});
$('#layout-seg').addEventListener('click', (e) => {
  const b = e.target.closest('[data-layout]');
  if (!b) return;
  S.layout = b.dataset.layout;
  if (S.layout === 'options' && S.opts.length < 2) genOpts(S);
  renderSheet();
  renderStylePane();
  persist();
});
$('#b-opts').addEventListener('click', () => {
  genOpts(S);
  renderSheet();
  persist();
  toast('已重新產生 B、C 配色');
});
$('#opt-actions').addEventListener('click', (e) => {
  const b = e.target.closest('[data-promote]');
  if (!b) return;
  const i = +b.dataset.promote,
    op = S.opts[i];
  if (!op) return;
  const old = {};
  for (const m of S.mats) {
    old[m.id] = { hex: m.hex, code: m.code, cname: m.cname };
    if (op.cols[m.id]) Object.assign(m, op.cols[m.id]);
  }
  S.opts[i] = { cols: old };
  renderSheet();
  persist();
  toast(`已把 ${'BC'[i]} 設為主配色，原本的配色移到 ${'BC'[i]}`);
});
$('#b-mix').addEventListener('click', mixGenerate);
$('#b-batch').addEventListener('click', async () => {
  set_stkCache(await stk.all().catch(() => []));
  set_batchVars([]);
  openBatch();
});
$('#b-recolor').addEventListener('click', () => {
  const pal = palette(rng(Math.floor(Math.random() * 1e9)));
  for (const m of S.mats) {
    const p = PART_ORDER.find((pp) => S.assign[pp] === m.id);
    if (!p) continue;
    const c = pal[ROLE[p]];
    m.code = c.code;
    m.cname = c.cname;
    m.hex = c.hex;
  }
  renderSheet();
  persist();
  toast('已換配色，款式和材料名稱不變');
});
$('#heelmm').addEventListener('input', (e) => {
  const v = parseInt(e.target.value, 10);
  if (v > 0) {
    S.heelMM = v;
    renderSheet();
    persist();
  }
});
