// 存成元素：把目前這雙鞋拆成幾個元素（鞋型、鞋面、鞋頭、後跟、鞋底、綁帶、材質、配色、整雙），存進自己的素材庫
import { $ } from './dom.js';
import { esc } from '../core/util.js';
import { S } from '../library/storage.js';
import { renderBrands } from './brand-elements.js';
import { curYear, extractFromCurrent, nextShoeCode, renderYearPane, saveExtracted } from './year-shoes.js';
import { toast } from './modal.js';
import { openModal } from '../render/preview-3d.js';

export function openSaveElements() {
  const code = nextShoeCode(),
    year = curYear();
  let cands = extractFromCurrent(code, year);
  const list = () =>
    cands
      .map(
        (c, i) =>
          `<label class="row"><input type="checkbox" data-se="${i}"${c.keep ? ' checked' : ''}><span>${esc(c.name.replace(code + ' ', ''))}</span></label>`,
      )
      .join('');
  openModal(
    '存成元素',
    `<div class="se"><p>把這雙鞋拆成下面幾個元素存進你的素材庫。之後在「設計元素」裡可以勾選套用到別雙，混搭生成也會用到。</p>
<label class="field">鞋款代號（會放在每個元素名稱前面）<input id="se-code" value="${esc(code)}" maxlength="20" autocomplete="off"></label>
<div id="se-list">${list()}</div>
<div class="row"><button class="btn primary" data-se-act="save">存進素材庫</button><button class="btn" data-se-act="cancel">取消</button></div>
<p class="muted">元素存在這台電腦的瀏覽器裡。有描輪廓的話，輪廓會另外存成一個元素；參數化的大底和中底側牆紋路會跟著「鞋底」元素一起存。</p></div>`,
  );
  $('#m-body').onclick = (e) => {
    const c = e.target.closest('[data-se]');
    if (c) {
      cands[+c.dataset.se].keep = c.checked;
      return;
    }
    const b = e.target.closest('[data-se-act]');
    if (!b) return;
    if (b.dataset.seAct === 'cancel') {
      $('#modal').hidden = true;
      return;
    }
    const keepIdx = cands.map((c, i) => (c.keep ? i : -1)).filter((i) => i >= 0);
    if (!keepIdx.length) {
      toast('至少勾選一個');
      return;
    }
    // 代號有改的話重新產生名稱
    const cd = ($('#se-code').value || code).trim().slice(0, 20) || code;
    if (cd !== code) {
      const fresh = extractFromCurrent(cd, year);
      cands = fresh.map((c, i) => Object.assign(c, { keep: keepIdx.includes(i) }));
    }
    const keep = cands.filter((c) => c.keep);
    saveExtracted(keep, cd, year, '');
    renderYearPane();
    renderBrands();
    $('#modal').hidden = true;
    toast(`已把 ${keep.length} 個元素存進素材庫（${cd}）`);
  };
}
$('#b-save-el').addEventListener('click', openSaveElements);
