// 零件表與構造檢查：列出這雙鞋拆到零件層級的清單，並檢查組合合不合理
import { $ } from './dom.js';
import { esc } from '../core/util.js';
import { applyFixes, bomCSV, buildBOM, checkConstruction } from '../core/components.js';
import { S, persist } from '../library/storage.js';
import { renderSheet } from './sheet.js';
import { renderTunePane, syncParts } from './pane-tune.js';
import { saveFile } from '../render/export.js';
import { toast } from './modal.js';
import { openModal } from '../render/preview-3d.js';

const matOf = (part) => S.mats.find((m) => m.id === S.assign[part]);

function bomHTML() {
  const rows = buildBOM(S.style, matOf),
    issues = checkConstruction(S.style),
    fixable = issues.filter((i) => i.fix && i.level === 'fix').length;
  let h = '<div class="bom">';
  h += issues.length
    ? `<div class="bomchk"><b>構造檢查：${issues.length} 項要注意</b><ul>${issues.map((i) => `<li class="${i.level}">${esc(i.msg)}${i.fix && i.level === 'fix' ? '（可自動修正）' : ''}</li>`).join('')}</ul>${fixable ? `<button class="btn small" data-bom="fix">自動修正 ${fixable} 項</button>` : ''}</div>`
    : '<div class="bomchk ok"><b>構造檢查：沒有發現不合理的組合</b></div>';
  h += `<div class="row"><button class="btn small" data-bom="csv">下載零件表（CSV）</button><span class="muted">共 ${rows.length} 個零件，其中 ${rows.filter((r) => !r.assigned).length} 個還沒指定材料（顯示的是通用預設）</span></div>`;
  h +=
    '<table><thead><tr><th>#</th><th>系統</th><th>零件</th><th>Component</th><th>材料</th><th>顏色</th><th>爆炸圖</th></tr></thead><tbody>';
  let last = '';
  for (const r of rows) {
    h += `<tr${r.sys !== last ? ' class="first"' : ''}><td>${r.no}</td><td>${r.sys !== last ? esc(r.sys) : ''}</td><td>${esc(r.zh)}</td><td>${esc(r.en)}</td><td${r.assigned ? '' : ' class="muted"'}>${esc(r.material)}</td><td>${r.hex ? `<i style="background:${esc(r.hex)}"></i>` : ''}${esc(r.color)}</td><td>${r.in3d ? '有' : '—'}</td></tr>`;
    last = r.sys;
  }
  return (
    h +
    '</tbody></table><p class="muted">零件名稱和構造規則是依一般製程整理的草稿，請依實際做法調整。</p></div>'
  );
}

export function openBOM() {
  openModal('零件表與構造檢查', bomHTML());
  $('#modal .sheet-m').classList.add('wide');
  $('#m-body').onclick = (e) => {
    const b = e.target.closest('[data-bom]');
    if (!b) return;
    if (b.dataset.bom === 'csv')
      saveFile((S.header.code || '製鞋匠') + '_零件表.csv', bomCSV(buildBOM(S.style, matOf)));
    else {
      const n = applyFixes(S.style);
      syncParts(S);
      renderSheet();
      renderTunePane();
      persist();
      toast(`已修正 ${n} 項`);
      $('#m-body').innerHTML = bomHTML();
    }
  };
}
$('#b-bom').addEventListener('click', openBOM);
