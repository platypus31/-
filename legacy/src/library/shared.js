// 共用元素庫
import { uid } from '../core/util.js';
import { isHex } from '../core/color.js';
import { DURE, SH, STKRE, UIDRE, YUIDRE } from '../render/swatches.js';
import { COMPANY, TEXN, guessTex, lib, saveLib } from './libraries.js';
import { matLine } from '../render/sheet-layout.js';
import { stk } from './storage.js';
import { tab } from '../ui/pane-style.js';
import { SLOTN, renderStickers } from '../ui/sticker-cutter.js';
import { TRECIPE } from '../ui/trends.js';
import { BRANDS, renderBrands } from '../ui/brand-elements.js';
import { cleanUserEl, cleanYearShoe, renderYearPane } from '../ui/year-shoes.js';
// 下面這些來自執行順序較後面的模組（循環相依），只能在函式裡使用
import { renderMatsPane, toast } from '../main.js';

/* ---------- 共用元素庫（db：els / yearShoes） ---------- */
export function shEl(x) {
  return {
    name: x.name,
    desc: x.desc || '',
    kind: x.kind,
    era: x.era || 'brand',
    shoe: x.shoe || '',
    recipe: x.recipe || null,
    ts: Date.now(),
  };
}
export function shYs(y) {
  return {
    code: y.code,
    year: y.year || '',
    cat: y.cat,
    thumb: y.thumb || '',
    els: y.els.slice(0, 20),
    ts: Date.now(),
  };
}
export function upsertEl(x) {
  x.shared = true;
  const i = lib.userEls.findIndex((e) => e.id === x.id);
  if (i >= 0) lib.userEls[i] = x;
  else lib.userEls.push(x);
  const j = BRANDS.findIndex((b) => b.id === x.id);
  if (j >= 0) BRANDS[j] = x;
  else BRANDS.push(x);
  if (x.recipe) TRECIPE[x.id] = x.recipe;
  else delete TRECIPE[x.id];
}
export function dropEl(id) {
  if (!UIDRE.test(id)) return;
  lib.userEls = lib.userEls.filter((e) => e.id !== id);
  for (let i = BRANDS.length - 1; i >= 0; i--) if (BRANDS[i].id === id) BRANDS.splice(i, 1);
  delete TRECIPE[id];
}
export function upsertYs(y) {
  y.shared = true;
  const i = lib.yearShoes.findIndex((z) => z.uid === y.uid);
  if (i >= 0) lib.yearShoes[i] = y;
  else lib.yearShoes.push(y);
}
export function dropYs(u) {
  lib.yearShoes = lib.yearShoes.filter((z) => z.uid !== u);
}
export let shT = null;
export function shRefresh() {
  clearTimeout(shT);
  shT = setTimeout(() => {
    saveLib();
    renderSyncBar();
    if (tab === 'year') renderYearPane();
    try {
      renderBrands();
    } catch (e) {}
  }, 80);
}
export function shPending() {
  return { els: lib.userEls.filter((e) => !e.shared), ys: lib.yearShoes.filter((y) => !y.shared) };
}
export function renderSyncBar() {
  const bars = [...document.querySelectorAll('#sync-bar,.sync-bar')];
  if (!bars.length) return;
  const put = (h) => bars.forEach((b) => (b.innerHTML = h));
  if (SH.state === 'off') {
    put('共用元素庫：這個版本沒有開啟，元素與元件圖只存在這台裝置。');
    return;
  }
  if (SH.state === 'wait') {
    put('共用元素庫：連線中…');
    return;
  }
  if (SH.state === 'err') {
    put('共用元素庫：連線中斷，新增的東西先存在這台裝置，重新整理頁面後會再連線。');
    return;
  }
  const pd = shPending(),
    mp = matPending().length,
    n = pd.els.length + pd.ys.length + SH.stkPend + mp,
    ro = SH.write === false;
  put(
    `<b>共用元素庫已連線</b>：${lib.yearShoes.filter((y) => y.shared).length} 雙鞋款、${lib.userEls.filter((e) => e.shared).length} 個元素、${SH.nStk} 個元件圖、${SH.mats.size} 個材質（${[...SH.mats.values()].filter((m) => m.sw).length} 張照片），有權限的同事都看得到、會即時同步。` +
      (ro ? '<br>你目前是唯讀；要新增或刪除，請擁有者在分享設定把你設為可編輯。' : '') +
      (n && !ro
        ? `<br>這台裝置還有 ${n} 筆沒上傳（${pd.ys.length} 雙鞋款、${pd.els.length} 個元素、${SH.stkPend} 個元件圖、${mp} 個材質）　<button class="btn small" data-sh-up>上傳到共用庫</button>`
        : ''),
  );
}
export async function shWrite(fn) {
  if (!SH.db || SH.write === false) return false;
  try {
    await fn();
    return true;
  } catch (e) {
    const c = e && e.code;
    if (c === 'invalid_argument') {
      SH.write = false;
      renderSyncBar();
      toast('共用元素庫是唯讀，這次只存在這台裝置');
    } else if (c === 'quota_exceeded') toast('共用元素庫已滿，請先刪除舊的年度鞋款');
    else if (c === 'revoked') {
      SH.state = 'err';
      renderSyncBar();
    } else toast('共用元素庫暫時連不上，已先存在這台裝置');
    return false;
  }
}
export const PUSHING = new WeakMap();
export function shPushShoe(y) {
  if (PUSHING.has(y)) return PUSHING.get(y);
  if (!YUIDRE.test(y.uid || '')) y.uid = uid();
  const els = lib.userEls.filter((e) => y.els.includes(e.id) && UIDRE.test(e.id));
  const pr = shWrite(async () => {
    for (const e of els) await SH.db.collection('els').doc(e.id).set(shEl(e));
    await SH.db.collection('yearShoes').doc(y.uid).set(shYs(y));
  }).then((ok) => {
    if (ok) {
      y.shared = true;
      for (const e of els) e.shared = true;
      saveLib();
    }
    PUSHING.delete(y);
    return ok;
  });
  PUSHING.set(y, pr);
  return pr;
}
export async function shPushEl(e) {
  if (!UIDRE.test(e.id)) return false;
  return shWrite(() => SH.db.collection('els').doc(e.id).set(shEl(e)));
}
export async function shDelShoe(y) {
  return shWrite(async () => {
    for (const id of y.els) if (UIDRE.test(id)) await SH.db.collection('els').doc(id).delete();
    await SH.db.collection('yearShoes').doc(y.uid).delete();
  });
} // 先刪元素、最後刪鞋款：中途失敗時鞋款仍在，可再按刪除重試（delete 冪等）
export function shErr(e) {
  SH.state = 'err';
  renderSyncBar();
}
/* 元件圖共用（stk） */
export function cleanStk(id, d) {
  if (!STKRE.test(id) || !d || typeof d.url !== 'string' || d.url.length > 250000 || !DURE.test(d.url))
    return null;
  const w = +d.w,
    h = +d.h;
  if (!(w > 0 && h > 0 && w < 10000 && h < 10000)) return null;
  return {
    id,
    name: String(d.name || '元件').slice(0, 60),
    url: d.url,
    w,
    h,
    slot: Object.prototype.hasOwnProperty.call(SLOTN, d.slot) ? d.slot : 'free',
    ts: +d.ts || 0,
    shared: true,
  };
}
export async function fitStk(x) {
  if (DURE.test(x.url) && x.url.length <= 240000) return { url: x.url, w: x.w, h: x.h };
  const im = await new Promise((res, rej) => {
    const i = new Image();
    i.onload = () => res(i);
    i.onerror = rej;
    i.src = x.url;
  });
  const W = im.naturalWidth || x.w,
    H = im.naturalHeight || x.h;
  let k = Math.min(1, 900 / Math.max(W, H));
  for (let i = 0; i < 8; i++) {
    const c = document.createElement('canvas');
    c.width = Math.max(1, Math.round(W * k));
    c.height = Math.max(1, Math.round(H * k));
    const g = c.getContext('2d');
    g.drawImage(im, 0, 0, c.width, c.height);
    let op = true;
    try {
      const px = g.getImageData(0, 0, c.width, c.height).data;
      for (let j = 3; j < px.length; j += 4)
        if (px[j] < 255) {
          op = false;
          break;
        }
    } catch (e) {
      op = false;
    }
    const u = op ? c.toDataURL('image/jpeg', 0.85) : c.toDataURL('image/png');
    if (u.length <= 240000) return { url: u, w: c.width, h: c.height };
    k *= 0.75;
  }
  throw new Error('too big');
}
export async function updStkPend() {
  SH.stkPend = (await stk.all().catch(() => [])).filter(
    (z) => !z.builtin && !z.shared && STKRE.test(z.id),
  ).length;
  renderSyncBar();
}
export async function shPushStk(x) {
  if (x.builtin || !STKRE.test(x.id) || !SH.db || SH.write === false) return false;
  let f;
  try {
    f = await fitStk(x);
  } catch (e) {
    toast(`「${x.name}」太大，無法上傳到共用庫`);
    return false;
  }
  const ok = await shWrite(() =>
    SH.db
      .collection('stk')
      .doc(x.id)
      .set({ name: x.name, slot: x.slot || 'free', w: f.w, h: f.h, url: f.url, ts: x.ts || Date.now() }),
  );
  if (ok) {
    if (f.url !== x.url && !x.orig) {
      x.orig = x.url;
      if (/^data:image\/svg/.test(x.orig)) toast(`「${x.name}」以 PNG 分享給團隊，這台保留原始向量檔`);
    }
    Object.assign(x, { shared: true, url: f.url, w: f.w, h: f.h });
    await stk.put(x).catch(() => {});
  }
  return ok;
} // 本機原檔留在 orig（貼稿用），共用庫只放縮小／點陣版
export let stkQ = Promise.resolve();
export async function stkSnap(snap) {
  const all = await stk.all().catch(() => []),
    byId = new Map(all.map((z) => [z.id, z]));
  for (const ch of snap.docChanges()) {
    const id = ch.doc.id,
      cur = byId.get(id);
    if (ch.type === 'removed') {
      if (cur && cur.shared) await stk.del(id).catch(() => {});
      continue;
    }
    if (cur && !cur.shared) continue;
    const x = cleanStk(id, ch.doc.data());
    if (x) {
      if (cur && cur.orig) x.orig = cur.orig;
      await stk.put(x).catch(() => {});
    }
  }
  if (!SH.prunedS && !snap.metadata.fromCache) {
    SH.prunedS = true;
    const seen = new Set(snap.docs.map((d) => d.id));
    for (const z of await stk.all().catch(() => []))
      if (z.shared && !seen.has(z.id)) await stk.del(z.id).catch(() => {});
  }
  SH.nStk = snap.docs.filter((d) => STKRE.test(d.id)).length;
  await updStkPend();
  if (tab === 'parts') renderStickers();
}
/* 共用材質庫（mats） */
export function matKey(m) {
  return JSON.stringify([m.name, m.vendor, m.code].map((x) => String(x || '').trim()));
}
export function matDocId(m) {
  let h = 0x811c9dc5;
  const t = matKey(m);
  for (let i = 0; i < t.length; i++) {
    h ^= t.charCodeAt(i);
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  return 'mat' + h.toString(16).padStart(8, '0');
}
export function cleanShMat(id, d) {
  if (!/^mat[0-9a-f]{8}$/.test(id) || !d || typeof d.name !== 'string' || !d.name.trim()) return null;
  const S80 = (v) => String(v || '').slice(0, 80);
  const o = {
    id,
    name: S80(d.name),
    vendor: S80(d.vendor),
    code: S80(d.code),
    cname: S80(d.cname),
    hex: isHex(d.hex) ? d.hex : '#CCCCCC',
    tex: Object.prototype.hasOwnProperty.call(TEXN, d.tex) ? d.tex : guessTex(d.name),
    sw: '',
    ts: +d.ts || 0,
  };
  if (typeof d.sw === 'string' && d.sw.length <= 250000 && DURE.test(d.sw)) o.sw = d.sw;
  return o;
}
export const isCompanyMat = (m) => ((COMPANY && COMPANY.mats) || []).some((x) => matLine(x) === matLine(m));
export function matPending() {
  return lib.mats.filter((m) => m && m.name && !isCompanyMat(m) && !SH.mats.has(matDocId(m)));
}
export async function shPushMat(m, swURL) {
  if (!SH.db || SH.write === false || !m || !String(m.name || '').trim()) return false;
  const id = matDocId(m),
    cur = SH.mats.get(id);
  let sw = swURL === undefined ? (cur && cur.sw) || '' : swURL;
  let dropped = false;
  if (sw && !(DURE.test(sw) && sw.length <= 240000)) {
    try {
      sw = (await fitStk({ url: sw, w: 320, h: 320 })).url;
    } catch (e) {
      sw = '';
      dropped = true;
    }
  }
  const ok = await shWrite(() =>
    SH.db
      .collection('mats')
      .doc(id)
      .set({
        name: String(m.name).slice(0, 80),
        vendor: String(m.vendor || '').slice(0, 80),
        code: String(m.code || '').slice(0, 80),
        cname: String(m.cname || '').slice(0, 80),
        hex: isHex(m.hex) ? m.hex : '#CCCCCC',
        tex: m.tex || guessTex(m.name),
        sw,
        ts: Date.now(),
      }),
  );
  return ok && dropped ? 'nophoto' : ok;
} // 'nophoto'＝資料已同步但照片太大沒上傳
export function shListenMats() {
  SH.db.collection('mats').onSnapshot((snap) => {
    const mp = new Map();
    for (const d of snap.docs) {
      const x = cleanShMat(d.id, d.data());
      if (x) mp.set(x.id, x);
    }
    SH.mats = mp;
    renderSyncBar();
    if (tab === 'mats') renderMatsPane();
  }, shErr);
}
export function shListenStk() {
  SH.db.collection('stk').onSnapshot((snap) => {
    stkQ = stkQ.then(() => stkSnap(snap)).catch(() => {});
  }, shErr);
}
document.addEventListener('click', (e) => {
  const b = e.target.closest('[data-sh-up]');
  if (!b) return;
  b.disabled = true;
  (async () => {
    const pd = shPending();
    let ok = 0;
    for (const y of pd.ys) if (await shPushShoe(y)) ok++;
    for (const el of shPending().els.filter((el) => !lib.yearShoes.some((y) => y.els.includes(el.id))))
      if (await shPushEl(el)) ok++;
    for (const z of (await stk.all().catch(() => [])).filter(
      (z) => !z.builtin && !z.shared && STKRE.test(z.id),
    ))
      if (await shPushStk(z)) ok++;
    for (const m of matPending()) if (await shPushMat(m, '')) ok++;
    saveLib();
    await updStkPend();
    toast(`已上傳 ${ok} 筆到共用元素庫`);
    renderSyncBar();
    if (tab === 'parts') renderStickers();
  })();
});
export function shListen() {
  SH.db.collection('els').onSnapshot((snap) => {
    for (const ch of snap.docChanges()) {
      const id = ch.doc.id;
      if (!UIDRE.test(id)) continue;
      if (ch.type === 'removed') {
        dropEl(id);
        continue;
      }
      const x = cleanUserEl(Object.assign({}, ch.doc.data(), { id }));
      if (x) upsertEl(x);
    }
    if (!SH.prunedE && !snap.metadata.fromCache) {
      SH.prunedE = true;
      const seen = new Set(snap.docs.map((d) => d.id));
      for (const e of lib.userEls.slice()) if (e.shared && !seen.has(e.id)) dropEl(e.id);
    }
    shRefresh();
  }, shErr);
  SH.db.collection('yearShoes').onSnapshot((snap) => {
    for (const ch of snap.docChanges()) {
      const u = ch.doc.id;
      if (!YUIDRE.test(u)) continue;
      if (ch.type === 'removed') {
        dropYs(u);
        continue;
      }
      const y = cleanYearShoe(Object.assign({}, ch.doc.data(), { uid: u }));
      if (y) upsertYs(y);
    }
    if (!SH.prunedY && !snap.metadata.fromCache) {
      SH.prunedY = true;
      const seen = new Set(snap.docs.map((d) => d.id));
      for (const y of lib.yearShoes.slice()) if (y.shared && !seen.has(y.uid)) dropYs(y.uid);
    }
    shRefresh();
  }, shErr);
}
(async () => {
  try {
    if (!(window.claude && typeof window.claude.use === 'function')) return;
    SH.state = 'wait';
    renderSyncBar();
    const db = await window.claude.use('db').catch(() => null);
    if (!db) {
      SH.state = 'off';
      renderSyncBar();
      return;
    }
    SH.db = db;
    SH.state = 'on';
    const u = await window.claude.use('user').catch(() => null);
    if (u) {
      try {
        SH.write = await u.can('data.write');
      } catch (e) {}
    }
    shListen();
    shListenStk();
    shListenMats();
    updStkPend();
    renderSyncBar();
  } catch (e) {
    SH.state = 'off';
    renderSyncBar();
  }
})();
(async () => {
  try {
    if (window.claude && typeof window.claude.use === 'function') {
      const sm = await Promise.race([
        window.claude.use('sample'),
        new Promise((r) => setTimeout(() => r(null), 4000)),
      ]);
      if (sm) {
        const lim = await sm.limits().catch(() => null);
        window.__sampleOk = !!(lim && lim.images);
        if (tab === 'year') renderYearPane();
      }
    }
  } catch (e) {}
})();
