// 材質花紋、繪製開關、代號格式
// 下面這些來自執行順序較後面的模組（循環相依），只能在函式裡使用
import { CATS, imgURL } from '../main.js';

export const swOk = (S, m) =>
  !!(m && typeof m.sw === 'string' && S.imgs && S.imgs[m.sw] && /^[A-Za-z0-9_-]{1,40}$/.test(m.id));
export function swDefs(S, o, sc) {
  if (AIFLAT || S.blockMode) return '';
  return S.mats
    .filter((m) => swOk(S, m))
    .map(
      (m) =>
        `<pattern id="sw${sc ? 'bn' : ''}_${m.id}" patternUnits="userSpaceOnUse" width="48" height="48"${sc ? ` patternTransform="scale(${(1 / sc).toFixed(4)})"` : ''}><image href="${imgURL(S, m.sw, o && o.embed)}" width="48" height="48" preserveAspectRatio="xMidYMid slice"/></pattern>`,
    )
    .join('');
}
export let V3DARK = false; // 點陣化給 3D 用時，中底鏤空先塗深色（組合狀態的貼圖）
export let AIFLAT = false; // 輸出 Illustrator 用 SVG 時暫時打開
export const BENCH_TEX = ['', 'knit', 'mesh', 'suede', 'nylon', 'wool', 'eva', 'pellet', 'jute']; // 操作台可用紋理（normalize 開頁就用到，放前面）
export const SH = {
  db: null,
  write: null,
  state: 'off',
  prunedE: false,
  prunedY: false,
  prunedS: false,
  nStk: 0,
  stkPend: 0,
  mats: new Map(),
};
export const STKRE = /^stk[A-Za-z0-9]{3,40}$/,
  DURE = /^data:image\/(png|jpeg|webp);base64,[A-Za-z0-9+/=]+$/;
export const UIDRE = /^u[\w-]{1,40}$/,
  YUIDRE = /^[a-z0-9]{1,12}$/;
export const isCat = (c) => typeof c === 'string' && Object.prototype.hasOwnProperty.call(CATS, c);

export function set_V3DARK(v) {
  return (V3DARK = v);
}

export function set_AIFLAT(v) {
  return (AIFLAT = v);
}
