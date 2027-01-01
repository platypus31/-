// 小工具：數字、字串、陣列

export const esc = (s) =>
  String(s == null ? '' : s).replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
export const f1 = (n) => Math.round(n * 10) / 10;
export const pt = (a) => f1(a[0]) + ' ' + f1(a[1]);
export const cl = (v, a, b) => Math.max(a, Math.min(b, v));
export const uid = () => Math.random().toString(36).slice(2, 9);
export const clone = (o) => JSON.parse(JSON.stringify(o));
export const RED = '#E0261B';
export const G = 262;
export const VDEF = { lineW: 1.4, lineO: 0.8, stW: 1.1, stDash: 3.5, laceW: 3.4 };
export let O = '',
  OO = '',
  SV = VDEF;
export function useStyle(st) {
  SV = Object.assign({}, VDEF, st.v || {});
  SV.flat = !!(st.f && st.f.laceFlat);
  O = `stroke="#1d1d1d" stroke-opacity="${SV.lineO}" stroke-width="${f1(SV.lineW * 0.72)}" stroke-linejoin="round"`;
  OO = `stroke="#141414" stroke-opacity="${Math.min(1, SV.lineO + 0.15)}" stroke-width="${f1(SV.lineW * 1.5)}" stroke-linejoin="round"`;
}
