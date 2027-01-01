// 材料庫與公司材料表
import COMPANY from '../../data/company.json';
import { uid } from '../core/util.js';
import { hx, rgb2hsv } from '../core/color.js';
import { CATS, NAMES, NEUTRALS, PANTONE_SEED, ROLE, kindOf, partsOf, pick, rng } from '../core/data.js';

/* ---------- libraries ---------- */
export const LIBKEY = 'shoe-sheet-lib-v1';
export let lib = { pantone: [], mats: [], details: [] };
try {
  const v = JSON.parse(localStorage.getItem(LIBKEY));
  if (v && Array.isArray(v.pantone))
    lib = {
      pantone: v.pantone,
      mats: Array.isArray(v.mats) ? v.mats : [],
      details: Array.isArray(v.details) ? v.details : [],
      companyVer: v.companyVer || null,
      stkVer: v.stkVer || null,
      userEls: Array.isArray(v.userEls) ? v.userEls : [],
      yearShoes: Array.isArray(v.yearShoes) ? v.yearShoes : [],
    };
} catch (e) {}
export function saveLib() {
  try {
    localStorage.setItem(LIBKEY, JSON.stringify(lib));
  } catch (e) {}
}
export { COMPANY };
export function seedCompany() {
  if (!COMPANY || lib.companyVer === COMPANY.ver) return;
  for (const x of COMPANY.pantone || [])
    if (!lib.pantone.some((y) => y.code === x.code && y.sfx === x.sfx)) lib.pantone.push(x);
  for (const x of COMPANY.mats || [])
    if (!lib.mats.some((y) => y.name === x.name && y.vendor === x.vendor && y.code === x.code))
      lib.mats.push(x);
  for (const x of COMPANY.details || []) if (!lib.details.some((y) => y.name === x.name)) lib.details.push(x);
  lib.companyVer = COMPANY.ver;
  saveLib();
}
seedCompany();
export const pantoneAll = () => [...lib.pantone, ...PANTONE_SEED];
export const fullCode = (x) => (x.code + (x.sfx ? ' ' + x.sfx : '')).trim();
export function parseCode(s) {
  const m = String(s)
    .trim()
    .toUpperCase()
    .match(/^(\d{2}-\d{4})\s*([A-Z]{1,4})?$/);
  return m ? { code: m[1], sfx: m[2] || '' } : null;
}
export function findPantone(s) {
  const pc = parseCode(s);
  if (!pc) return null;
  return pantoneAll().find((x) => x.code === pc.code && (!pc.sfx || !x.sfx || x.sfx === pc.sfx)) || null;
}
export function guessTex(n) {
  n = String(n || '');
  if (/黃麻|麻繩|繩編|jute|rope/i.test(n)) return 'jute';
  if (/TPU|熱熔|膠片/i.test(n)) return 'tpu';
  if (/飛織|針織|knit/i.test(n)) return 'knit';
  if (/網布|網眼|mesh/i.test(n)) return 'mesh';
  if (/反毛|麂皮|suede|絨/i.test(n)) return 'suede';
  if (/尼龍|ripstop|帆布|織帶|鬆緊|nylon|canvas/i.test(n)) return 'nylon';
  if (/羊毛|毛氈|wool|felt/i.test(n)) return 'wool';
  if (/顆粒/.test(n)) return 'pellet';
  if (/EVA|發泡|foam/i.test(n)) return 'eva';
  if (/橡膠|生膠|rubber/i.test(n)) return 'rubber';
  return 'leather';
}
export const TEXN = {
  jute: '黃麻／繩編',
  wool: '羊毛／毛氈',
  pellet: '顆粒發泡',
  metal: '金屬／鍍膜',
  knit: '針織／飛織',
  mesh: '網布',
  suede: '反毛／麂皮',
  nylon: '尼龍／帆布／織帶',
  leather: '皮革／平滑',
  tpu: 'TPU 半透明',
  eva: '發泡',
  rubber: '橡膠',
};
export function palette(R) {
  const all = pantoneAll(),
    strat = pick(R, ['block', 'block', 'tonal', 'contrast', 'pop']);
  const pc = () => {
    const x = pick(R, all);
    return { code: fullCode(x), cname: x.name, hex: x.hex };
  };
  const nu = (i) => ({ code: '', cname: NEUTRALS[i].name, hex: NEUTRALS[i].hex });
  let base = R() < 0.4 ? nu(pick(R, [0, 1, 2, 3])) : pc();
  let accent = pc();
  for (let i = 0; i < 5 && accent.hex === base.hex; i++) accent = pc();
  let accent2 = R() < 0.5 ? pc() : nu(pick(R, [0, 1, 2, 3]));
  const vv = all.filter((x) => {
      const h = rgb2hsv(...hx(x.hex));
      return h[1] > 0.45 && h[2] > 0.5;
    }),
    vivid1 = () => {
      const x = pick(R, vv.length ? vv : all);
      return { code: fullCode(x), cname: x.name, hex: x.hex };
    };
  if (strat === 'tonal') {
    base = pc();
    const hb = rgb2hsv(...hx(base.hex))[0],
      near = all
        .filter((x) => x.hex !== base.hex)
        .map((x) => {
          const d = Math.abs(rgb2hsv(...hx(x.hex))[0] - hb);
          return [Math.min(d, 1 - d), x];
        })
        .sort((a, b) => a[0] - b[0])
        .slice(0, 3)
        .map((z) => ({ code: fullCode(z[1]), cname: z[1].name, hex: z[1].hex }));
    accent = near[0] || accent;
    accent2 = near[1] || accent2;
  }
  if (strat === 'contrast') {
    base = nu(pick(R, [0, 1]));
    accent = vivid1();
    accent2 = nu(2);
  }
  if (strat === 'pop') {
    base = nu(pick(R, [0, 1, 2, 3]));
    accent = nu(pick(R, [0, 1, 2, 3]));
    accent2 = base;
  }
  const sole = nu(pick(R, [0, 0, 3, 1]));
  const vivid = all.filter((x) => {
    const h = rgb2hsv(...hx(x.hex));
    return h[1] > 0.45 && h[2] > 0.55;
  });
  const pop =
    strat === 'tonal'
      ? accent2
      : vivid.length
        ? (() => {
            const x = pick(R, vivid);
            return { code: fullCode(x), cname: x.name, hex: x.hex };
          })()
        : accent;
  return {
    pop,
    base,
    accent,
    accent2,
    eye: R() < 0.5 ? base : accent,
    sole,
    outs: R() < 0.5 ? sole : nu(pick(R, [1, 4, 2])),
    lining: R() < 0.5 ? base : R() < 0.5 ? accent : nu(3),
    lace: R() < 0.5 ? base : sole,
  };
}
export function colorway(st, seed) {
  const R = rng(seed * 31 + 7),
    pal = palette(R),
    grp = CATS[st.cat].g,
    mats = [],
    assign = {};
  for (const p of partsOf(st)) {
    const c = pal[ROLE[p]],
      name = pick(R, NAMES[grp][kindOf(st, p)]);
    let m = mats.find((x) => x.name === name && x.hex === c.hex);
    if (!m) {
      m = { id: uid(), name, vendor: '', code: c.code, cname: c.cname, hex: c.hex, tex: guessTex(name) };
      mats.push(m);
    }
    assign[p] = m.id;
  }
  return { mats, assign };
}
