// 描出來的側面輪廓：三條線（鞋面上緣、鞋底上緣、鞋底下緣），每條線存成一串「離地高度」。
// 編輯時只拖少數幾個控制點，存檔時再補成平滑的一串。只有計算，不碰網頁元素。
import { G } from './util.js';

const X0 = 58,
  X1 = 558;
export const PROF_NODES = 13; // 每條線的控制點數
const clampH = (v) => Math.max(0, Math.min(300, v));

// 把控制點補成 m 個平滑的取樣（Catmull-Rom 曲線）
export function smoothSamples(nodes, m) {
  const n = nodes.length,
    out = [];
  for (let i = 0; i < m; i++) {
    const t = (i / (m - 1)) * (n - 1),
      k = Math.min(n - 2, Math.floor(t)),
      u = t - k,
      p0 = nodes[Math.max(0, k - 1)],
      p1 = nodes[k],
      p2 = nodes[k + 1],
      p3 = nodes[Math.min(n - 1, k + 2)];
    out.push(
      clampH(
        0.5 *
          (2 * p1 +
            (p2 - p0) * u +
            (2 * p0 - 5 * p1 + 4 * p2 - p3) * u * u +
            (3 * p1 - p0 - 3 * p2 + p3) * u * u * u),
      ),
    );
  }
  return out.map((v) => Math.round(v * 10) / 10);
}

// 從一串取樣取出 n 個控制點（等距）
export function nodesOf(arr, n) {
  const out = [];
  for (let i = 0; i < n; i++) {
    const t = (i / (n - 1)) * (arr.length - 1),
      k = Math.min(arr.length - 2, Math.floor(t));
    out.push(arr[k] + (arr[k + 1] - arr[k]) * (t - k));
  }
  return out;
}

// 控制點在側面圖上的 x 位置。鞋面上緣從後跟到鞋頭；鞋底兩條線從後跟外伸處（hx）開始
export function nodeXs(kind, hx, n) {
  const a = kind === 'top' ? X0 : X0 - hx,
    out = [];
  for (let i = 0; i < n; i++) out.push(a + ((X1 - a) * i) / (n - 1));
  return out;
}

// 從目前的鞋型取出三條線的控制點（還沒描過輪廓時當起點）
export function nodesFromGeo(g, hx, n) {
  n = n || PROF_NODES;
  const h = (fn, kind) => nodeXs(kind, hx, n).map((x) => clampH(G - fn(x)));
  return { hx, top: h(g.TL, 'top'), st: h(g.ST, 'st'), bt: h(g.BT, 'bt') };
}

// 控制點 → 存進款式的輪廓資料（保留原本的寬度資料）
export function profFromNodes(nd, old) {
  const p = {
    hx: Math.max(0, Math.min(56, nd.hx)),
    st: smoothSamples(nd.st, 33),
    bt: smoothSamples(nd.bt, 33),
    top: smoothSamples(nd.top, 49),
  };
  // 鞋底下緣不能高過上緣
  p.bt = p.bt.map((v, i) => Math.min(v, p.st[i] - 1 < 0 ? 0 : p.st[i] - 1));
  if (old && old.w) p.w = old.w;
  if (old && old.sw) p.sw = old.sw;
  return p;
}
