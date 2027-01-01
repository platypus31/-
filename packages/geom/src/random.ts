/**
 * 由種子產生的亂數：同一個種子永遠得到同一串數字，每個數字在 0（含）與 1（不含）之間。
 *
 * 核心套件不自己取亂數（同樣的輸入要得到同樣的結果），需要亂數的地方都由呼叫端傳進來。
 * 要能重現的情況（自動產生的組合、測試）就傳這個。算法是 mulberry32。
 */
export function seededRandom(seed: number): () => number {
  let state = seed >>> 0;
  return () => {
    state = (state + 0x6d2b79f5) >>> 0;
    let mixed = state;
    mixed = Math.imul(mixed ^ (mixed >>> 15), mixed | 1);
    mixed ^= mixed + Math.imul(mixed ^ (mixed >>> 7), mixed | 61);
    return ((mixed ^ (mixed >>> 14)) >>> 0) / 4294967296;
  };
}
