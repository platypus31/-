// 設計稿與素材的本機儲存
import { BUILTIN_STK } from './builtin-stickers.js';
import { VDEF, clone, uid } from '../core/util.js';
import { isHex } from '../core/color.js';
import { BENCH_TEX } from '../render/swatches.js';
import { CATS, genStyle } from '../core/data.js';
import { colorway, guessTex, lib, saveLib } from './libraries.js';
import { okProf } from '../core/geometry.js';
import { VIEWS, autoMarkers } from '../render/sheet-layout.js';
// 下面這些來自執行順序較後面的模組（循環相依），只能在函式裡使用
import { renderStatus, toast } from '../main.js';

/* ---------- persistence ---------- */
export const idb = {
  db: null,
  open() {
    return new Promise((res, rej) => {
      try {
        const r = indexedDB.open('shoe-sheet-bench', 2);
        r.onupgradeneeded = () => {
          const db = r.result;
          if (!db.objectStoreNames.contains('sheets')) db.createObjectStore('sheets', { keyPath: 'id' });
          if (!db.objectStoreNames.contains('stickers')) db.createObjectStore('stickers', { keyPath: 'id' });
        };
        r.onsuccess = () => {
          this.db = r.result;
          res(this.db);
        };
        r.onerror = () => rej(r.error);
      } catch (e) {
        rej(e);
      }
    });
  },
  req(mode, fn) {
    return new Promise((res, rej) => {
      try {
        const q = fn(this.db.transaction('sheets', mode).objectStore('sheets'));
        q.onsuccess = () => res(q.result);
        q.onerror = () => rej(q.error);
      } catch (e) {
        rej(e);
      }
    });
  },
  all() {
    return this.db ? this.req('readonly', (s) => s.getAll()) : Promise.resolve(Array.from(MEM.values()));
  },
  put(o) {
    if (!this.db) {
      MEM.set(o.id, clone(o));
      return Promise.resolve();
    }
    return this.req('readwrite', (s) => s.put(o));
  },
  del(id) {
    if (!this.db) {
      MEM.delete(id);
      return Promise.resolve();
    }
    return this.req('readwrite', (s) => s.delete(id));
  },
};
export const MEM = new Map(),
  MEMS = new Map();
export { BUILTIN_STK };
export async function seedStickers() {
  if (!BUILTIN_STK.ver || lib.stkVer === BUILTIN_STK.ver) return;
  const have = new Set((await stk.all().catch(() => [])).map((x) => x.id));
  for (const x of BUILTIN_STK.items)
    if (!have.has(x.id)) await stk.put(Object.assign({ ts: 0, builtin: true }, x)).catch(() => {});
  lib.stkVer = BUILTIN_STK.ver;
  saveLib();
}
export const stk = {
  req(mode, fn) {
    return new Promise((res, rej) => {
      try {
        const q = fn(idb.db.transaction('stickers', mode).objectStore('stickers'));
        q.onsuccess = () => res(q.result);
        q.onerror = () => rej(q.error);
      } catch (e) {
        rej(e);
      }
    });
  },
  all() {
    return idb.db ? this.req('readonly', (x) => x.getAll()) : Promise.resolve([...MEMS.values()]);
  },
  put(o) {
    if (!idb.db) {
      MEMS.set(o.id, o);
      return Promise.resolve();
    }
    return this.req('readwrite', (x) => x.put(o));
  },
  del(id) {
    if (!idb.db) {
      MEMS.delete(id);
      return Promise.resolve();
    }
    return this.req('readwrite', (x) => x.delete(id));
  },
};
export let S = null,
  saveT = null,
  savedAt = null;
export function lsGet(k) {
  try {
    return localStorage.getItem(k);
  } catch (e) {
    return null;
  }
}
export function lsSet(k, v) {
  try {
    localStorage.setItem(k, v);
  } catch (e) {}
}
export function persist() {
  clearTimeout(saveT);
  saveT = setTimeout(async () => {
    S.updated = Date.now();
    try {
      await idb.put(clone(S));
      savedAt = new Date();
      lsSet('shoe-sheet-cur', S.id);
    } catch (e) {
      toast('這個瀏覽器存不了設計稿，請用「備份專案檔」留存');
    }
    renderStatus();
  }, 400);
}
export function newSheet(cat) {
  const seed = 1000 + Math.floor(Math.random() * 9000),
    style = genStyle(cat || 'trail', seed),
    cw = colorway(style, seed);
  const s = {
    id: 's' + Date.now().toString(36) + uid(),
    updated: Date.now(),
    style,
    mats: cw.mats,
    assign: cw.assign,
    heelMM: style.heelMM,
    header: {
      season: 'SS27',
      code: '範例-001',
      last: 'L0000',
      sole: 'V-000',
      size: '#42',
      unit: '（工廠）',
      designer: '（設計師）',
      brand: 'LOGO',
      title: '',
      note: '',
      logo: '',
    },
    views: {
      lat: { show: true, img: '' },
      med: { show: true, img: '' },
      top: { show: true, img: '' },
      bot: { show: true, img: '' },
      heel: { show: true, img: '' },
    },
    imgs: {},
    markers: [],
    refImgs: [],
    block: { regions: [], tol: 40, view: 'lat', mode: 'render' },
    blockMode: false,
    layout: 'standard',
    opts: [],
    placed: [],
  };
  s.markers = autoMarkers(s);
  return s;
}
export function normalize(s) {
  if (!s || !s.style || !CATS[s.style.cat]) return null;
  s.bench =
    s.bench &&
    typeof s.bench.orig === 'string' &&
    Object.prototype.hasOwnProperty.call(VIEWS, s.bench.view) &&
    Array.isArray(s.bench.fills)
      ? {
          view: s.bench.view,
          orig: s.bench.orig,
          fills: s.bench.fills
            .filter(
              (q) => q && isFinite(q.x) && isFinite(q.y) && isFinite(q.tol) && typeof q.mat === 'string',
            )
            .slice(0, 150)
            .map((q) => ({
              x: +q.x,
              y: +q.y,
              tol: +q.tol,
              mat: q.mat,
              tex: BENCH_TEX.includes(q.tex) ? q.tex : '',
              d: typeof q.d === 'string' && q.d.length < 400000 && /^[MLZ0-9 .\-]*$/.test(q.d) ? q.d : '',
            })),
          line: typeof s.bench.line === 'string' ? s.bench.line : '',
          lineKey: String(s.bench.lineKey || ''),
          lineC: isHex(s.bench.lineC) ? s.bench.lineC : '#000000',
          lineW: [-1, 0, 1, 2].includes(+s.bench.lineW) ? +s.bench.lineW : 0,
          w: +s.bench.w || 0,
          h: +s.bench.h || 0,
        }
      : null;
  s.mats = Array.isArray(s.mats) ? s.mats : [];
  s.assign = s.assign || {};
  s.markers = Array.isArray(s.markers) ? s.markers : [];
  s.imgs = s.imgs || {};
  if (s.bench && !s.imgs[s.bench.orig]) s.bench = null; // 底稿圖遺失就丟掉操作台紀錄
  for (const m of s.mats)
    if (m && m.sw !== undefined && !(typeof m.sw === 'string' && s.imgs[m.sw])) delete m.sw; // 材質照片遺失就清掉引用
  s.refImgs = Array.isArray(s.refImgs) ? s.refImgs : [];
  if (s.ref && s.ref.brand) s.ref = null;
  s.layout = s.layout || 'standard';
  s.opts = Array.isArray(s.opts) ? s.opts : [];
  s.placed = Array.isArray(s.placed) ? s.placed : [];
  s.header = Object.assign(
    {
      season: '',
      code: '',
      last: '',
      sole: '',
      size: '',
      unit: '',
      designer: '',
      brand: '',
      title: '',
      note: '',
      logo: '',
    },
    s.header || {},
  );
  s.views = s.views || {};
  for (const k in VIEWS) s.views[k] = Object.assign({ show: true, img: '', block: false }, s.views[k] || {});
  s.block = Object.assign({ regions: [], tol: 40, view: 'lat', mode: 'render' }, s.block || {});
  s.blockMode = !!s.blockMode;
  if (!s.heelMM) s.heelMM = s.style.heelMM || 80;
  s.style.v = Object.assign({}, VDEF, s.style.v || {});
  if (s.style.prof && !okProf(s.style.prof)) delete s.style.prof;
  const gs = genStyle(s.style.cat, s.style.seed || 1);
  for (const k in gs.f) if (s.style.f[k] === undefined) s.style.f[k] = gs.f[k];
  for (const m of s.mats) if (!m.tex) m.tex = guessTex(m.name);
  if (!s.assign.accent) {
    const m = { id: uid(), name: '織帶', vendor: '', code: '', cname: '亮黃', hex: '#F2C300', tex: 'nylon' };
    s.mats.push(m);
    s.assign.accent = m.id;
  }
  return s;
}

export function set_S(v) {
  return (S = v);
}
