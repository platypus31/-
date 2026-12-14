// 年度鞋款
import { okProf } from '../core/geometry.js';
import { SIDEWALL_TYPES, TREAD_RANGE, TREAD_TYPES, TREAD_TYPES_B } from '../render/tread-patterns.js';
import { $ } from './dom.js';
import { cl, clone, esc, uid } from '../core/util.js';
import { dE, isHex, toHex } from '../core/color.js';
import { SH, isCat } from '../render/swatches.js';
import { CATS, PART_ORDER, ROLE, genStyle } from '../core/data.js';
import { TEXN, colorway, fullCode, guessTex, lib, pantoneAll, saveLib } from '../library/libraries.js';
import { SIDEN } from '../render/views.js';
import { autoMarkers } from '../render/sheet-layout.js';
import { S, persist } from '../library/storage.js';
import { renderSheet, renderStatus } from './sheet.js';
import { regenerate } from './pane-style.js';
import { SLOTS, TRECIPE, applyRecipe, elAuto, set_elAuto } from './trends.js';
import { BRANDS, KINDN, renderBrands } from './brand-elements.js';
// 下面這些來自執行順序較後面的模組（循環相依），只能在函式裡使用
import { PUSHING, applyRef, renderSyncBar, shDelShoe, shPushShoe, toast } from '../main.js';

/* year shoes */
export const TREADN = {
  flex: '屈撓溝',
  chevron: 'V 形齒',
  block: '塊狀齒',
  waffle: '格子',
  herring: '人字紋',
  hex: '六角',
};
export let yr = { img: null, url: '', thumb: '', pal: [], cands: null };
export const curYear = () => {
  const v = parseInt($('#yr-year').value, 10);
  return v > 1999 && v < 2101 ? String(v) : String(new Date().getFullYear());
};
export function dominantColors(img) {
  const c = document.createElement('canvas'),
    k = Math.min(1, 90 / Math.max(img.width, img.height));
  c.width = Math.max(1, Math.round(img.width * k));
  c.height = Math.max(1, Math.round(img.height * k));
  const g = c.getContext('2d');
  g.drawImage(img, 0, 0, c.width, c.height);
  const d = g.getImageData(0, 0, c.width, c.height).data,
    px = [];
  const corner = [0, c.width - 1, (c.height - 1) * c.width, c.height * c.width - 1].map((i) => [
      d[i * 4],
      d[i * 4 + 1],
      d[i * 4 + 2],
    ]),
    bg = corner.reduce((a, b) => a.map((v, i) => v + b[i] / 4), [0, 0, 0]);
  for (let i = 0; i < d.length; i += 4) {
    const q = [d[i], d[i + 1], d[i + 2]];
    if (Math.hypot(q[0] - bg[0], q[1] - bg[1], q[2] - bg[2]) < 28) continue;
    px.push(q);
  }
  if (!px.length) return [];
  let cs = [];
  for (let i = 0; i < 5; i++) cs.push(px[Math.floor((i * px.length) / 5)].slice());
  for (let it = 0; it < 8; it++) {
    const sum = cs.map(() => [0, 0, 0, 0]);
    for (const q of px) {
      let bi = 0,
        bd = 1e9;
      cs.forEach((c, j) => {
        const dd = (q[0] - c[0]) ** 2 + (q[1] - c[1]) ** 2 + (q[2] - c[2]) ** 2;
        if (dd < bd) {
          bd = dd;
          bi = j;
        }
      });
      const s = sum[bi];
      s[0] += q[0];
      s[1] += q[1];
      s[2] += q[2];
      s[3]++;
    }
    cs = cs.map((c, j) =>
      sum[j][3]
        ? [sum[j][0] / sum[j][3], sum[j][1] / sum[j][3], sum[j][2] / sum[j][3], sum[j][3]]
        : [...c.slice(0, 3), 0],
    );
  }
  const out = cs.filter((c) => c[3] > px.length * 0.03).sort((a, b) => b[3] - a[3]);
  const uniq = [];
  for (const c of out) {
    if (uniq.some((u) => Math.hypot(u[0] - c[0], u[1] - c[1], u[2] - c[2]) < 30)) continue;
    uniq.push(c);
  }
  return uniq.slice(0, 5).map((c) => {
    const hex = toHex(c[0], c[1], c[2]);
    let best = null,
      bd = 1e9;
    for (const x of pantoneAll()) {
      const e = dE(hex, x.hex);
      if (e < bd) {
        bd = e;
        best = x;
      }
    }
    return { hex, share: c[3] / px.length, near: best, dE: bd };
  });
}
export function renderYearPane() {
  renderSyncBar();
  if (!$('#yr-year').value) $('#yr-year').value = new Date().getFullYear();
  const box = $('#yr-cur');
  if (!yr.url) {
    box.innerHTML = '<p class="muted">還沒放照片。</p>';
  } else {
    const aiOk = !!window.__sampleOk;
    box.innerHTML = `<div class="refc"><img src="${yr.url}" alt="年度鞋款照片" style="max-width:100%;max-height:220px;object-fit:contain;border-radius:8px;background:#fff">
      <div class="label">照片主色（點色塊複製色碼；「套用配色」會照面積排序分配到鞋面／飾片／中底／大底／點綴）</div>
      <div class="row">${yr.pal.map((c) => `<span title="${esc(c.hex)}" style="display:inline-flex;align-items:center;gap:6px;font-size:12px"><i style="width:22px;height:22px;border-radius:5px;background:${c.hex};box-shadow:inset 0 0 0 1px rgba(0,0,0,.2)"></i>${esc(c.hex)}${c.near ? `<span class="muted">≈ ${esc(fullCode(c.near))} ${esc(c.near.name)}（ΔE ${c.dE.toFixed(0)}）</span>` : ''}</span>`).join('')}</div>
      <div class="row"><select id="yr-cat" aria-label="類別">${Object.entries(CATS)
        .map(
          ([k, c]) =>
            `<option value="${k}"${k === S.style.cat ? ' selected' : ''}>${c.g === 'PERFORMANCE' ? 'Performance' : 'Lifestyle'}・${c.n}</option>`,
        )
        .join('')}</select>
      ${aiOk ? '<button class="btn small primary" id="yr-ai">AI 看圖起稿</button>' : ''}<button class="btn small" id="yr-start">用這個類別隨機起稿</button><button class="btn small" id="yr-pal">套用照片配色</button></div>
      <p class="muted">${aiOk ? '' : '（AI 看圖起稿只在 claude.ai 線上版、登入後可用。）'}起稿後到「細調」和「款式→設計元素庫」調到接近照片，再回來提取。</p>
      <div class="row"><button class="btn primary" id="yr-extract">把目前這雙拆成元素</button></div>
      <div id="yr-cands"></div></div>`;
  }
  renderYearCands();
  $('#yr-list').innerHTML = lib.yearShoes.length
    ? lib.yearShoes
        .slice()
        .reverse()
        .map(
          (y) =>
            `<div class="kitem"><span style="display:flex;gap:8px;align-items:center">${/^data:image\/(png|jpeg|webp);base64,[A-Za-z0-9+/=]+$/.test(y.thumb || '') ? `<img src="${y.thumb}" alt="" style="width:56px;height:40px;object-fit:contain;background:#fff;border-radius:4px">` : ''}<b>${esc(y.code)}</b>　${y.els.length} 個元素 · ${esc(CATS[y.cat] ? CATS[y.cat].n : '')}</span><button class="btn small ghost" data-yr-del="${esc(y.uid || y.code)}">刪除</button></div>`,
        )
        .join('')
    : '<p class="muted">還沒有。</p>';
}
export function renderYearCands() {
  const c = yr.cands;
  const box = $('#yr-cands');
  if (!box) return;
  if (!c) {
    box.innerHTML = '';
    return;
  }
  box.innerHTML = `<div class="label">提取結果（可改名、取消勾選不要的）：</div>${c.map((e, i) => `<label class="row" style="gap:6px;font-size:13px"><input type="checkbox" data-yc="${i}"${e.keep ? ' checked' : ''}><span class="tbadge">${KINDN[e.kind]}</span><input data-ycn="${i}" value="${esc(e.name)}" style="flex:1;min-width:0"></label>`).join('')}<div class="row"><button class="btn small primary" id="yr-save">加入元素庫（${esc(c[0] && c[0].era)}）</button><button class="btn small ghost" id="yr-cancel">取消</button></div>`;
}
export function pickKeys(obj, keys) {
  const o = {};
  for (const k of keys) if (obj[k] !== undefined) o[k] = obj[k];
  return o;
}
// 把提取出來的元素存進自己的素材庫，並記成一雙年度鞋款
export function saveExtracted(keep, code, year, thumb) {
  for (const x of keep) {
    const e2 = {
      id: x.id,
      ids: [x.id],
      name: x.name,
      desc: x.desc,
      kind: x.kind,
      era: x.era,
      recipe: x.recipe,
      shoe: x.shoe,
    };
    lib.userEls.push(e2);
    BRANDS.push(e2);
    TRECIPE[e2.id] = e2.recipe;
  }
  lib.yearShoes.push({
    uid: uid(),
    code,
    year,
    cat: S.style.cat,
    thumb: thumb || '',
    els: keep.map((x) => x.id),
  });
  saveLib();
  if (SH.db) shPushShoe(lib.yearShoes[lib.yearShoes.length - 1]);
}
export function nextShoeCode() {
  const year = curYear(),
    n =
      Math.max(
        0,
        ...lib.yearShoes.map((y) => {
          const m = String(y.code || '').match(/^(\d{4})-(\d+)$/);
          return m && m[1] === year ? +m[2] : 0;
        }),
      ) + 1;
  return `${year}-${String(n).padStart(2, '0')}`;
}
export function extractFromCurrent(code, year) {
  const st = S.style,
    f = st.f,
    p = st.p,
    out = [];
  const mk = (kind, name, recipe) =>
    out.push({
      id: 'u' + Date.now().toString(36) + uid(),
      kind,
      name: `${code} ${KINDN[kind]}：${name}`,
      desc: `從 ${code} 提取的${KINDN[kind]}設定`,
      era: year,
      recipe,
      keep: true,
      shoe: code,
    });
  const sh = p.sh > 44 ? '極厚底' : p.sh > 34 ? '厚底' : p.sh > 24 ? '中底' : '薄底';
  mk(
    'silhouette',
    `${CATS[st.cat].n}輪廓・${p.H > 140 ? '高筒' : p.H > 115 ? '中筒' : '低筒'}${sh}${f.rocker ? '搖椅' : ''}`,
    { p: pickKeys(p, SLOTS.prop.p), f: pickKeys(f, SLOTS.prop.f) },
  );
  mk(
    'upper',
    `側飾${SIDEN[f.side] || '無'}${f.cage > 0 ? '＋支撐條' : ''}${f.saddle ? '＋中段飾片' : ''}${f.sideGrad && f.sideGrad !== 'none' ? '＋漸層' : ''}`,
    { f: pickKeys(f, SLOTS.side.f) },
  );
  mk(
    'toe',
    `${{ cap: '鞋頭片', wing: '翼紋鞋頭', bumper: '護趾', none: '無鞋頭片' }[f.toe] || '鞋頭'}${f.brogue ? '＋雕花' : ''}${f.moc ? '＋莫卡辛縫線' : ''}${f.wideToe ? '＋寬楦' : ''}`,
    { f: pickKeys(f, SLOTS.toe.f.concat(['wideToe', 'tabi'])) },
  );
  mk(
    'heel',
    `${{ tab: '拉片', loop: '織帶環', fin: '尾翼' }[f.heelTab || 'tab']}${f.clip ? '＋穩定片' : ''}${f.heel !== 'none' ? '＋後跟片' : ''}`,
    { f: pickKeys(f, SLOTS.heel.f) },
  );
  mk(
    'sole',
    `${sh}${TREADN[f.tread] || ''}${p.lug > 5 ? '深齒' : ''}${f.plate ? '＋碳板' : ''}${f.airWin ? '＋氣墊窗' : ''}${f.pods ? '＋分段中空' : ''}${f.saw ? '＋鋸齒' : ''}${f.split ? '＋雙色中底' : ''}`,
    {
      p: pickKeys(p, ['sh', 'sf', 'ot', 'lug', 'hr', 'ts']),
      // 參數化的大底紋路與中底側牆紋路也一起帶走
      f: pickKeys(f, SLOTS.sole.f.concat(['rocker'], Object.keys(RV.fn), ['tpType', 'tpTypeB', 'msTex'])),
    },
  );
  mk(
    'lacing',
    `${{ std: '一般鞋帶', speed: '快速拉繩', dial: '旋鈕鋼索', zip: '拉鍊', none: '無鞋帶' }[f.lacing] || ''}${f.sock ? '＋襪套領口' : ''}${f.foldTongue ? '＋外翻鞋舌' : ''}`,
    { f: pickKeys(f, SLOTS.lace.f) },
  );
  const tex = {},
    cols = {};
  for (const part of ['upper', 'toe', 'side', 'heel', 'midsole', 'outsole', 'laces', 'accent']) {
    const m = S.mats.find((x) => x.id === S.assign[part]);
    if (!m) continue;
    tex[part] = [m.tex || guessTex(m.name), m.name];
    if (isHex(m.hex)) cols[part] = { code: m.code || '', cname: m.cname || '', hex: m.hex };
  }
  mk('material', `${(tex.upper || ['', ''])[1]}鞋面＋${(tex.midsole || ['', ''])[1]}中底`, { tex });
  mk(
    'color',
    `${Object.values(cols)
      .slice(0, 3)
      .map((c) => (!c.cname || c.cname === '照片取色' ? c.hex : c.cname))
      .join('／')}`,
    { colors: cols },
  );
  // 有描輪廓的話，輪廓另外存成一個元素，整雙組合也帶著
  const prof = st.prof && f.useProf !== false && okProf(st.prof) ? clone(st.prof) : null;
  if (prof) mk('silhouette', '描出來的側面輪廓', { prof });
  mk(
    'silhouette',
    `整雙組合`,
    Object.assign({ p: clone(p), f: clone(f), tex, colors: cols }, prof ? { prof } : {}),
  );
  out[out.length - 1].name = `${code} 整雙組合（${CATS[st.cat].n}）`;
  return out;
}
export function applyPhotoPalette() {
  const pl = yr.pal;
  if (!pl.length) {
    toast('照片沒有抓到主色');
    return;
  }
  const c = (i) => {
    const x = pl[Math.min(i, pl.length - 1)];
    return x.near && x.dE < 6
      ? { code: fullCode(x.near), cname: x.near.name, hex: x.near.hex }
      : { code: '', cname: '照片取色', hex: x.hex };
  };
  const role = {
    base: c(0),
    eye: c(0),
    lining: c(0),
    lace: c(0),
    accent: c(1),
    accent2: c(1),
    pop: c(4),
    sole: c(2),
    outs: c(3),
  };
  for (const m of S.mats) {
    const pp = PART_ORDER.find((q) => S.assign[q] === m.id);
    if (!pp) continue;
    const x = role[ROLE[pp]];
    if (x) {
      m.hex = x.hex;
      m.code = x.code;
      m.cname = x.cname;
    }
  }
  renderSheet();
  persist();
  toast('已套用照片配色');
}
export async function aiDraft() {
  const btn = $('#yr-ai');
  if (!btn || !yr.img) return;
  btn.disabled = true;
  btn.textContent = 'AI 看圖中…';
  try {
    const sample = await window.claude.use('sample');
    if (!sample) throw new Error('unavailable');
    const blob = await new Promise((r) => {
      const c = document.createElement('canvas'),
        k = Math.min(1, 1024 / Math.max(yr.img.width, yr.img.height));
      c.width = Math.round(yr.img.width * k);
      c.height = Math.round(yr.img.height * k);
      c.getContext('2d').drawImage(yr.img, 0, 0, c.width, c.height);
      c.toBlob(r, 'image/jpeg', 0.9);
    });
    const prompt = `你是鞋類設計助理。看這張鞋款照片，只輸出一個 JSON 物件（不要其他文字），描述如何用下列參數在設計工具裡畫出相似的鞋。只能使用列出的鍵與值，不確定就省略。
{"cat":"run|trail|hike|train|retro|court|boot",
 "p":{"sh":後跟鞋底厚度14-70,"sf":前掌鞋底厚度12-60,"ts":鞋頭翹度0-34,"H":鞋口高度60-230（低筒70-110、中筒130-170、靴170-230）,"dip":鞋口弧度0-40,"ot":大底厚度0-20,"lug":齒深0-12,"toeH":鞋頭高度28-66,"hr":搖椅後跟0-24},
 "f":{"toe":"cap|wing|bumper|none","heel":"low|high|none","heelTab":"tab|loop|fin","side":"stripe|bands|swoop|wave|dwave|bolt|chevron|fan|arc|shard|lattice|window|wing|split|dots|heelwrap|none","lacing":"std|speed|dial|zip|none","tread":"flex|chevron|block|waffle|herring|hex","mudR":"full|front|rear","last":"std|round|square|point","closure":"none|derby|oxford","布林值（true/false）":"mud,saddle,clip,sock,perf,plate,airWin,cables,pods,swallow,wavePlate,saw,foxing,reflect,pocket,crash,foldTongue,strap,tabi,wideToe,split,cup,facet,rocker,brogue,moc,penny,kiltie,monk,dring,boat360,welt,gillie,laceFlat,jute,stack","cage":支撐條數0-6},
 "tex":{"upper|toe|side|heel|midsole|outsole":["knit|mesh|suede|nylon|leather|tpu|eva|rubber|metal|pellet|wool|jute","繁中材料名"]}}
不要寫品牌或型號。`;
    const sid = S.id;
    const r = await sample.json(prompt, { images: [blob], modelTier: 'default' });
    if (S.id !== sid) {
      toast('AI 回來時你已換到別的設計稿，這次結果不套用');
      return;
    }
    const cat = isCat(r && r.cat) ? r.cat : $('#yr-cat').value;
    const clean = sanitizeRecipe(r || {});
    const seed = 1000 + Math.floor(Math.random() * 9000);
    S.style = genStyle(cat, seed);
    S.heelMM = S.style.heelMM;
    const cw = colorway(S.style, seed);
    S.mats = cw.mats;
    S.assign = cw.assign;
    S.trends = [];
    S.ref = null;
    TRECIPE.__ai = clean;
    applyRecipe(S, { id: '__ai' });
    S.trends = (S.trends || []).filter((x) => x !== '__ai');
    delete TRECIPE.__ai;
    applyPhotoPalette();
    S.markers = [...S.markers.filter((m) => m.kind === 'text'), ...autoMarkers(S)];
    renderSheet();
    renderStatus();
    persist();
    toast('AI 已依照片起稿，可以再用「細調」修正');
  } catch (e) {
    toast(e && e.code === 'not_granted' ? 'AI 功能未授權' : 'AI 看圖失敗，請改用手動起稿');
  } finally {
    const b = $('#yr-ai');
    if (b) {
      b.disabled = false;
      b.textContent = 'AI 看圖起稿';
    }
  }
}
export const RV = {
  p: {
    sh: [14, 70],
    sf: [12, 60],
    ts: [0, 34],
    H: [60, 230],
    dip: [0, 40],
    ot: [0, 20],
    lug: [0, 12],
    toeH: [28, 66],
    vampH: [44, 100],
    hr: [0, 24],
  },
  fe: {
    toe: ['cap', 'wing', 'bumper', 'none'],
    heel: ['low', 'high', 'none'],
    heelTab: ['tab', 'loop', 'fin'],
    side: Object.keys(SIDEN),
    lacing: ['std', 'speed', 'dial', 'zip', 'none'],
    tread: ['flex', 'chevron', 'block', 'waffle', 'herring', 'hex'],
    mudR: ['full', 'front', 'rear'],
    last: ['std', 'round', 'square', 'point'],
    closure: ['none', 'derby', 'oxford'],
    midGrad: ['none', 'fade', 'two', 'tri'],
    tpType: TREAD_TYPES.map((t) => t[0]),
    tpTypeB: TREAD_TYPES_B.map((t) => t[0]),
    msTex: SIDEWALL_TYPES.map((t) => t[0]),
  },
  fn: TREAD_RANGE, // 參數化紋路的數值範圍
  fb: [
    'shield',
    'bridge',
    'midDots',
    'mud',
    'saddle',
    'clip',
    'sock',
    'perf',
    'plate',
    'airWin',
    'cables',
    'pods',
    'swallow',
    'wavePlate',
    'saw',
    'foxing',
    'reflect',
    'pocket',
    'crash',
    'foldTongue',
    'strap',
    'tabi',
    'wideToe',
    'split',
    'cup',
    'facet',
    'rocker',
    'brogue',
    'moc',
    'penny',
    'kiltie',
    'monk',
    'dring',
    'boat360',
    'welt',
    'gillie',
    'laceFlat',
    'jute',
    'stack',
  ],
  tex: [
    'knit',
    'mesh',
    'suede',
    'nylon',
    'leather',
    'tpu',
    'eva',
    'rubber',
    'metal',
    'pellet',
    'wool',
    'jute',
  ],
  parts: ['upper', 'toe', 'side', 'heel', 'midsole', 'outsole'],
};
export function cleanUserEl(x) {
  if (
    !x ||
    typeof x.id !== 'string' ||
    !/^u[\w-]{1,40}$/.test(x.id) ||
    typeof x.name !== 'string' ||
    !Object.prototype.hasOwnProperty.call(KINDN, x.kind)
  )
    return null;
  const o = {
    id: x.id,
    ids: [x.id],
    name: x.name.slice(0, 60),
    desc: String(x.desc || '').slice(0, 400),
    kind: x.kind,
    era: String(x.era || 'brand').slice(0, 12),
  };
  if (typeof x.shoe === 'string') o.shoe = x.shoe.slice(0, 20);
  if (x.recipe && typeof x.recipe === 'object') {
    const r = sanitizeRecipe(x.recipe),
      cols = {};
    for (const [k, v] of Object.entries(x.recipe.colors || {}))
      if (/^[a-z]{2,10}$/.test(k) && v && isHex(v.hex))
        cols[k] = {
          code: String(v.code || '').slice(0, 20),
          cname: String(v.cname || '').slice(0, 30),
          hex: v.hex,
        };
    if (Object.keys(cols).length) r.colors = cols;
    o.recipe = r;
  }
  return o;
}
export function cleanYearShoe(y) {
  if (!y || typeof y.code !== 'string' || !Array.isArray(y.els)) return null;
  return {
    uid: typeof y.uid === 'string' && /^[a-z0-9]{1,12}$/.test(y.uid) ? y.uid : uid(),
    code: y.code.slice(0, 20),
    year: String(y.year || '').slice(0, 4),
    cat: isCat(y.cat) ? y.cat : 'run',
    thumb: /^data:image\/(png|jpeg|webp);base64,[A-Za-z0-9+/=]+$/.test(y.thumb || '') ? y.thumb : '',
    els: y.els.filter((e) => typeof e === 'string' && e.length <= 42).slice(0, 20),
  };
}
export function sanitizeRecipe(r) {
  const o = { p: {}, f: {}, tex: {} };
  for (const [k, [a, b]] of Object.entries(RV.p))
    if (typeof (r.p || {})[k] === 'number') o.p[k] = cl(r.p[k], a, b);
  for (const [k, vals] of Object.entries(RV.fe)) if (vals.includes((r.f || {})[k])) o.f[k] = r.f[k];
  for (const k of RV.fb) if (typeof (r.f || {})[k] === 'boolean') o.f[k] = r.f[k];
  for (const [k, [a, b]] of Object.entries(RV.fn))
    if (typeof (r.f || {})[k] === 'number') o.f[k] = cl(r.f[k], a, b);
  if (typeof (r.f || {}).cage === 'number') o.f.cage = Math.round(cl(r.f.cage, 0, 6));
  if (r.prof && okProf(r.prof)) o.prof = clone(r.prof);
  for (const part of RV.parts) {
    const v = (r.tex || {})[part];
    if (Array.isArray(v) && RV.tex.includes(v[0]))
      o.tex[part] = [v[0], String(v[1] || '').slice(0, 20) || TEXN[v[0]]];
  }
  return o;
}
$('#yr-photo').addEventListener('change', (e) => {
  const f = e.target.files[0];
  e.target.value = '';
  if (!f) return;
  const fr = new FileReader();
  fr.onload = () => {
    const im = new Image();
    im.onload = () => {
      yr.img = im;
      yr.url = fr.result;
      yr.pal = dominantColors(im);
      const c = document.createElement('canvas'),
        k = Math.min(1, 180 / Math.max(im.width, im.height));
      c.width = Math.round(im.width * k);
      c.height = Math.round(im.height * k);
      const g = c.getContext('2d');
      g.fillStyle = '#fff';
      g.fillRect(0, 0, c.width, c.height);
      g.drawImage(im, 0, 0, c.width, c.height);
      yr.thumb = c.toDataURL('image/jpeg', 0.8);
      yr.cands = null;
      renderYearPane();
    };
    im.src = fr.result;
  };
  fr.readAsDataURL(f);
});
$('[data-pane="year"]').addEventListener('click', (e) => {
  const t = e.target;
  if (t.id === 'yr-start') {
    const cat = $('#yr-cat').value;
    applyRef.quiet = true;
    const was = elAuto;
    set_elAuto(false);
    regenerate(cat);
    set_elAuto(was);
    applyRef.quiet = false;
    toast('已起稿，接著用「細調」調到接近照片');
    return;
  }
  if (t.id === 'yr-ai') {
    aiDraft();
    return;
  }
  if (t.id === 'yr-pal') {
    applyPhotoPalette();
    return;
  }
  if (t.id === 'yr-extract') {
    const year = curYear(),
      n =
        Math.max(
          0,
          ...lib.yearShoes.map((y) => {
            const m = String(y.code || '').match(/^(\d{4})-(\d+)$/);
            return m && m[1] === year ? +m[2] : 0;
          }),
        ) + 1,
      code = `${year}-${String(n).padStart(2, '0')}`;
    yr.cands = extractFromCurrent(code, year);
    yr.code = code;
    yr.year = year;
    renderYearCands();
    return;
  }
  if (t.id === 'yr-cancel') {
    yr.cands = null;
    renderYearCands();
    return;
  }
  if (t.id === 'yr-save') {
    const keep = yr.cands.filter((x) => x.keep);
    if (!keep.length) {
      toast('至少勾選一個');
      return;
    }
    saveExtracted(keep, yr.code, yr.year || curYear(), yr.thumb);
    yr.cands = null;
    renderYearPane();
    renderBrands && renderBrands();
    toast(`已加入 ${keep.length} 個 ${yr.year || curYear()} 年度元素，隨機生成會開始使用`);
    return;
  }
  const d = t.closest('[data-yr-del]');
  if (d) {
    if (!d.dataset.armed) {
      d.dataset.armed = '1';
      d.textContent = '確定刪除？';
      d.classList.add('danger');
      return;
    }
    const key = d.dataset.yrDel,
      y = lib.yearShoes.find((z) => z.uid === key) || lib.yearShoes.find((z) => !z.uid && z.code === key);
    if (!y) return;
    const code = y.code;
    if (PUSHING.has(y)) {
      toast('這雙還在上傳到共用元素庫，完成後再刪');
      renderYearPane();
      return;
    }
    if (y.shared && (!SH.db || SH.write === false || SH.state !== 'on')) {
      toast('這雙在共用元素庫裡，需要可編輯權限並連線後才能刪除');
      renderYearPane();
      return;
    }
    const localDel = () => {
      const ids = new Set(y.els);
      lib.userEls = lib.userEls.filter((x) => !ids.has(x.id));
      for (let i = BRANDS.length - 1; i >= 0; i--) if (ids.has(BRANDS[i].id)) BRANDS.splice(i, 1);
      for (const id of ids) delete TRECIPE[id];
      lib.yearShoes = lib.yearShoes.filter((z) => z !== y);
      saveLib();
      renderYearPane();
      toast(`已刪除 ${code} 與它的元素`);
    };
    if (y.shared) {
      d.disabled = true;
      d.textContent = '刪除中…';
      shDelShoe(y).then((ok) => {
        if (ok) localDel();
        else renderYearPane();
      });
      return;
    }
    localDel();
  }
});
$('[data-pane="year"]').addEventListener('change', (e) => {
  const c = e.target.closest('[data-yc]');
  if (c && yr.cands) {
    yr.cands[+c.dataset.yc].keep = c.checked;
  }
});
$('[data-pane="year"]').addEventListener('input', (e) => {
  const c = e.target.closest('[data-ycn]');
  if (c && yr.cands) {
    yr.cands[+c.dataset.ycn].name = c.value.slice(0, 40);
  }
});
