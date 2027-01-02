// 參考款式
import REFS from '../../data/refs.json';
import { $ } from '../ui/dom.js';
import { esc } from '../core/util.js';
import { isCat } from '../render/swatches.js';
import { genStyle } from '../core/data.js';
import { colorway } from './libraries.js';
import { autoMarkers, genOpts } from '../render/sheet-layout.js';
import { S, persist } from './storage.js';
import { renderSheet, renderStatus } from '../ui/sheet.js';
import { renderPane } from '../ui/pane-style.js';
import { autoTrends, elAuto, partElements } from '../ui/trends.js';
// 下面這些來自執行順序較後面的模組（循環相依），只能在函式裡使用
import { set_curMatId, toast } from '../main.js';

/* inspiration */
export { REFS };
export let curRef = null;
export const refName = (r) => (r ? r.code || [r.brand, r.model].filter(Boolean).join(' ') : '');
export function renderRef() {
  const r = curRef;
  if (!r) {
    $('#refcard').innerHTML =
      `<p class="muted">${REFS.length} 個鞋款樣本（已去識別化），會依目前選的類別抽，當發想起點。</p>`;
    return;
  }
  $('#refcard').innerHTML =
    `<div class="refc"><div><strong>${esc(refName(r))}</strong></div><ul>${(r.traits || []).map((t) => `<li>${esc(t)}</li>`).join('')}</ul><div class="row"><button class="btn small primary" id="b-useref">照這個樣本的特徵生成</button></div></div>`;
}
$('#b-ref').addEventListener('click', () => {
  const pool = REFS.filter((r) => r.cat === S.style.cat),
    src = pool.length ? pool : REFS;
  if (!src.length) {
    toast('參考庫是空的');
    return;
  }
  let r = curRef;
  for (let i = 0; i < 6 && r === curRef; i++) r = src[Math.floor(Math.random() * src.length)];
  curRef = r;
  renderRef();
});
$('#refcard').addEventListener('click', (e) => {
  if (e.target.id === 'b-useref') applyRef(curRef);
});
export function applyRef(r) {
  if (!r || !isCat(r.cat)) return;
  const seed = 1000 + Math.floor(Math.random() * 9000),
    st = genStyle(r.cat, seed),
    h = r.hints || {};
  if (h.lacing) st.f.lacing = h.lacing;
  if (/鬆緊|一腳蹬|套入|slip-on|chelsea/i.test((r.traits || []).join(' ') + ' ' + r.model))
    st.f.lacing = 'none';
  if (h.toe) st.f.toe = h.toe;
  if (typeof h.mud === 'boolean') st.f.mud = h.mud;
  if (h.heel) st.f.heel = h.heel;
  if (h.side) st.f.side = h.side;
  if (typeof h.split === 'boolean') st.f.split = h.split;
  if (h.tread) st.f.tread = h.tread;
  if (h.stack) {
    const k = { low: 0.78, mid: 1, high: 1.32 }[h.stack] || 1;
    st.p.sh *= k;
    st.p.sf *= k;
  }
  if (h.lug && h.lug in { none: 1, low: 1, mid: 1, deep: 1 })
    st.p.lug = { none: 0, low: 2, mid: 5, deep: 8 }[h.lug];
  S.style = st;
  S.heelMM = st.heelMM;
  const cw = colorway(st, seed);
  S.mats = cw.mats;
  S.assign = cw.assign;
  S.trends = [];
  S.mixNote = '';
  if (h.tex) {
    const m = S.mats.find((x) => x.id === S.assign.upper);
    if (m) {
      m.tex = h.tex;
      m.name =
        { knit: '飛織鞋面', mesh: '工程網布', suede: '反毛皮', nylon: '尼龍布', leather: '光面皮' }[h.tex] ||
        m.name;
    }
  }
  S.ref = { brand: '', model: refName(r), url: '' };
  S.markers = [...S.markers.filter((m) => m.kind === 'text'), ...autoMarkers(S)];
  set_curMatId(S.mats[0] && S.mats[0].id);
  if (S.layout === 'options') genOpts(S);
  renderSheet();
  renderStatus();
  renderPane();
  persist();
  toast(`已照 ${refName(r)} 的特徵生成`);
  autoTrends();
  if (elAuto && !applyRef.quiet) {
    const u = partElements(S, 2);
    if (u.length) {
      S.markers = [...S.markers.filter((m) => m.kind === 'text'), ...autoMarkers(S)];
      renderSheet();
      renderPane();
      persist();
      toast('依部位加入元素：' + u.map((x) => x.name).join('、'));
    }
  }
}

export function set_curRef(v) {
  return (curRef = v);
}
