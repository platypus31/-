// 啟動
import { S, idb, lsGet, newSheet, normalize, persist, seedStickers, set_S } from '../library/storage.js';
import { REFS, applyRef, curRef, set_curRef } from '../library/inspiration.js';
import { set_curMatId } from './pane-materials.js';
import { renderAll } from '../render/preview-3d.js';

/* ---------- boot ---------- */
(async function boot() {
  set_S(newSheet('trail'));
  set_curMatId(S.mats[0].id);
  renderAll();
  try {
    await idb.open();
  } catch (e) {
    idb.db = null;
  }
  await seedStickers();
  try {
    const all = (await idb.all()).map(normalize).filter(Boolean);
    const want = lsGet('shoe-sheet-cur');
    const hit = all.find((s) => s.id === want) || all.sort((a, b) => b.updated - a.updated)[0];
    if (hit) {
      set_S(hit);
      set_curMatId(S.mats[0] && S.mats[0].id);
      renderAll();
    } else {
      const pool = REFS.filter((r) => r.cat === S.style.cat);
      if (pool.length) {
        set_curRef(pool[Math.floor(Math.random() * pool.length)]);
        applyRef(curRef);
      } else persist();
    }
  } catch (e) {}
})();
