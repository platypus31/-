// 對話框與提示
import { $ } from './dom.js';

/* ---------- modal / toast ---------- */
export let toastT;
export function toast(msg) {
  const t = $('#toast');
  t.textContent = msg;
  t.classList.add('show');
  clearTimeout(toastT);
  toastT = setTimeout(() => t.classList.remove('show'), 2600);
}
