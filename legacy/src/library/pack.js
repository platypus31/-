// 素材包：把自己的元素和鞋款打包成一個檔案，可以備份、搬到別台電腦、或交給同事匯入。
// 這裡只負責格式（打包與檢查），不碰網頁元素；元素內容的清理由匯入的地方處理。
export const PACK_FORMAT = 'shoemaker-pack';
export const PACK_VERSION = 1;

export function buildPack(name, elements, shoes, now) {
  return {
    format: PACK_FORMAT,
    version: PACK_VERSION,
    name: String(name || '我的素材包').slice(0, 60),
    exported: now || new Date().toISOString(),
    elements: (elements || []).map((e) => ({
      id: e.id,
      name: e.name,
      desc: e.desc || '',
      kind: e.kind,
      era: e.era,
      shoe: e.shoe,
      recipe: e.recipe,
    })),
    shoes: (shoes || []).map((y) => ({
      uid: y.uid,
      code: y.code,
      year: y.year,
      cat: y.cat,
      thumb: y.thumb || '',
      els: y.els,
    })),
  };
}

// 檢查檔案內容是不是素材包。回傳 { ok, error, pack }
export function parsePack(text) {
  let o;
  try {
    o = typeof text === 'string' ? JSON.parse(text) : text;
  } catch (e) {
    return { ok: false, error: '這個檔案不是 JSON 格式' };
  }
  if (!o || o.format !== PACK_FORMAT) return { ok: false, error: '這個檔案不是製鞋匠的素材包' };
  if (typeof o.version !== 'number' || o.version > PACK_VERSION)
    return { ok: false, error: '這個素材包是比較新的版本做的，請先更新製鞋匠' };
  if (!Array.isArray(o.elements) || !Array.isArray(o.shoes))
    return { ok: false, error: '素材包的內容不完整' };
  if (o.elements.length > 2000 || o.shoes.length > 500) return { ok: false, error: '素材包太大了' };
  return { ok: true, pack: o };
}
