// 描輪廓：在側面圖上拖控制點改鞋型，可以墊一張照片當底圖照著描。
// 改的是鞋型本身，所以五面圖、3D、紙版都會跟著變。
import { $ } from './dom.js';
import { G, cl } from '../core/util.js';
import { geo } from '../core/geometry.js';
import { PROF_NODES, nodeXs, nodesFromGeo, nodesOf, profFromNodes } from '../core/profile.js';
import { sideSVG } from '../render/views.js';
import { colorFn } from '../render/sheet-layout.js';
import { S, persist } from '../library/storage.js';
import { renderSheet } from './sheet.js';
import { renderTunePane } from './pane-tune.js';
import { toast } from './modal.js';
import { openModal } from '../render/preview-3d.js';

const LINES = [
  ['top', '鞋面上緣', '#D61F69'],
  ['st', '鞋底上緣', '#1C64F2'],
  ['bt', '鞋底下緣', '#057A55'],
];
// 零件把手：拖方形把手改零件的大小或位置（對應到微調面板裡的數值）
// pos：把手畫在哪；drag：拖動時怎麼改款式（dx、dy 是側面圖座標的位移，往上是負的）
const lim = (v, a, b) => Math.max(a, Math.min(b, v));
const HANDLES = [
  {
    id: 'toeH',
    n: '鞋頭片高度',
    show: (st) => st.f.toe !== 'none',
    pos: (g) => [g.A.toe ? g.A.toe[0] - 26 : 510, g.A.toe ? g.A.toe[1] - 14 : 200],
    drag: (st, dx, dy) => (st.p.toeH = lim(st.p.toeH - dy * 0.6, 28, 66)),
  },
  {
    id: 'vampH',
    n: '前幫高度',
    show: () => true,
    pos: (g) => [410, g.TL(410) + 10],
    drag: (st, dx, dy) => (st.p.vampH = lim(st.p.vampH - dy * 0.6, 44, 100)),
  },
  {
    id: 'dip',
    n: '鞋口下凹',
    show: () => true,
    pos: (g) => [165, g.TL(165) + 10],
    drag: (st, dx, dy) => (st.p.dip = lim(st.p.dip + dy * 0.5, 0, 40)),
  },
  {
    id: 'sadX',
    n: '中段飾片位置／寬度',
    show: (st) => !!st.f.saddle,
    pos: (g, st) => [st.f.sadX || 300, (g.TL(st.f.sadX || 300) + g.ST(st.f.sadX || 300)) / 2],
    drag: (st, dx, dy) => {
      st.f.sadX = lim((st.f.sadX || 300) + dx, 230, 370);
      st.f.sadW = lim((st.f.sadW || 60) - dy * 0.8, 30, 110);
    },
  },
  {
    id: 'clip',
    n: '後跟穩定片高度／長度',
    show: (st) => !!st.f.clip,
    pos: (g, st) => [70 + (st.f.clipL || 90), g.ST(120) - 10 - (st.f.clipH || 0.4) * 60],
    drag: (st, dx, dy) => {
      st.f.clipL = lim((st.f.clipL || 90) + dx, 40, 170);
      st.f.clipH = lim((st.f.clipH || 0.4) - dy * 0.008, 0.15, 0.7);
    },
  },
  {
    id: 'sockH',
    n: '襪套領口高度',
    show: (st) => !!st.f.sock,
    pos: (g) => [118, g.TL(118) - 8],
    drag: (st, dx, dy) => (st.f.sockH = lim((st.f.sockH || 20) - dy * 0.5, 8, 40)),
  },
  {
    id: 'strapX',
    n: '扣帶位置',
    show: (st) => !!st.f.strap,
    pos: (g, st) => [st.f.strapX || 300, g.TL(st.f.strapX || 300) + 16],
    drag: (st, dx) => (st.f.strapX = lim((st.f.strapX || 300) + dx, 240, 380)),
  },
];
let nd = null, // 編輯中的控制點 { hx, top[], st[], bt[] }
  before = null, // 打開時的輪廓，按「取消」時還原
  photo = null, // 底圖 { url, x, y, w, op, flip }
  drag = null;

function startNodes() {
  const st = S.style,
    p = st.prof && st.f.useProf !== false ? st.prof : null;
  if (p)
    return {
      hx: p.hx,
      top: nodesOf(p.top, PROF_NODES),
      st: nodesOf(p.st, PROF_NODES),
      bt: nodesOf(p.bt, PROF_NODES),
    };
  return nodesFromGeo(geo(st), 0, PROF_NODES);
}
function commit() {
  S.style.prof = profFromNodes(nd, S.style.prof);
  S.style.f.useProf = true;
}
function draw() {
  const svg = $('#oe-svg');
  if (!svg) return;
  let s = '';
  if (photo)
    s += `<image href="${photo.url}" x="${photo.x}" y="${photo.y}" width="${photo.w}" opacity="${photo.op}" preserveAspectRatio="xMinYMin meet"${photo.flip ? ` transform="translate(${2 * photo.x + photo.w} 0) scale(-1 1)"` : ''}/>`;
  s += `<line x1="0" y1="${G}" x2="600" y2="${G}" stroke="#999" stroke-width="0.6" stroke-dasharray="4 3"/>`;
  s += `<g opacity="${photo ? 0.45 : 0.9}" pointer-events="none">${sideSVG(S.style, colorFn(S), 'oe', true)}</g>`;
  for (const [k, , c] of LINES) {
    const xs = nodeXs(k, nd.hx, PROF_NODES);
    s += `<polyline points="${xs.map((x, i) => x.toFixed(1) + ',' + (G - nd[k][i]).toFixed(1)).join(' ')}" fill="none" stroke="${c}" stroke-width="1" stroke-dasharray="3 2" pointer-events="none"/>`;
    xs.forEach((x, i) => {
      s += `<circle data-oe="${k}:${i}" cx="${x.toFixed(1)}" cy="${(G - nd[k][i]).toFixed(1)}" r="4.2" fill="#fff" stroke="${c}" stroke-width="1.8" style="cursor:ns-resize"/>`;
    });
  }
  // 零件把手（方形）
  const g = geo(S.style);
  for (const h of HANDLES) {
    if (!h.show(S.style)) continue;
    const [x, y] = h.pos(g, S.style);
    if (!Number.isFinite(x) || !Number.isFinite(y)) continue;
    s += `<g data-oh="${h.id}" style="cursor:move"><title>${h.n}</title><rect x="${(x - 5).toFixed(1)}" y="${(y - 5).toFixed(1)}" width="10" height="10" rx="2" fill="#F59E0B" stroke="#7a4b00" stroke-width="1.2"/></g>`;
  }
  svg.innerHTML = s;
}
const pt = (e) => {
  const svg = $('#oe-svg'),
    p = svg.createSVGPoint();
  p.x = e.clientX;
  p.y = e.clientY;
  return p.matrixTransform(svg.getScreenCTM().inverse());
};
function refresh() {
  commit();
  draw();
}
function done(keep) {
  if (!keep) {
    if (before.p) S.style.p = before.p;
    if (before.f) S.style.f = before.f;
    if (before.prof) S.style.prof = before.prof;
    else delete S.style.prof;
    S.style.f.useProf = before.use;
  }
  renderSheet();
  renderTunePane();
  persist();
  $('#modal').hidden = true;
}

export function openOutlineEditor() {
  before = {
    prof: S.style.prof ? JSON.parse(JSON.stringify(S.style.prof)) : null,
    use: S.style.f.useProf,
    p: JSON.parse(JSON.stringify(S.style.p)),
    f: JSON.parse(JSON.stringify(S.style.f)),
  };
  nd = startNodes();
  openModal(
    '描輪廓',
    `<div class="oe"><div class="row"><label class="btn small">放一張側面照片當底圖<input type="file" id="oe-file" accept="image/*" hidden></label><button class="btn small ghost" data-oe-act="flip">照片左右翻轉</button><button class="btn small ghost" data-oe-act="nophoto">拿掉照片</button></div>
<div class="row oe-ph" hidden><label>照片大小<input type="range" id="oe-w" min="150" max="900" value="520"></label><label>左右<input type="range" id="oe-x" min="-300" max="500" value="40"></label><label>上下<input type="range" id="oe-y" min="-300" max="300" value="-20"></label><label>透明度<input type="range" id="oe-op" min="10" max="100" value="70"></label></div>
<svg id="oe-svg" viewBox="0 -40 600 350" style="width:100%;background:#fafafa;border:1px solid #ddd;border-radius:6px;touch-action:none"></svg>
<div class="row"><label>後跟外伸<input type="range" id="oe-hx" min="0" max="56" step="0.5" value="${nd.hx}"></label><span class="muted"><b id="oe-tip"></b> 拖圓點上下移動，拖<b style="color:#B45309">橘色方塊</b>改零件的大小或位置（滑鼠停在上面會顯示是哪個零件）。<b style="color:#D61F69">紅</b>：鞋面上緣　<b style="color:#1C64F2">藍</b>：鞋底上緣　<b style="color:#057A55">綠</b>：鞋底下緣。鞋頭在右邊，虛線是地面。</span></div>
<div class="row"><button class="btn primary" data-oe-act="ok">完成</button><button class="btn" data-oe-act="cancel">取消</button><button class="btn ghost" data-oe-act="reset">不用描的輪廓，回到數值鞋型</button></div>
<p class="muted">改的是鞋型本身，完成後五面圖、3D 預覽、紙版都會跟著變。照片只是描的時候當底圖，不會存進設計稿。寬度（俯視方向）目前還不能在這裡描。</p></div>`,
  );
  $('#modal .sheet-m').classList.add('wide');
  commit();
  draw();
  const svg = $('#oe-svg');
  svg.addEventListener('pointerdown', (e) => {
    const hd = e.target.closest('[data-oh]');
    if (hd) {
      const q = pt(e);
      drag = { h: HANDLES.find((x) => x.id === hd.dataset.oh), x: q.x, y: q.y };
      svg.setPointerCapture(e.pointerId);
      $('#oe-tip').textContent = drag.h.n;
      return;
    }
    const t = e.target.closest('[data-oe]');
    if (!t) return;
    const [k, i] = t.dataset.oe.split(':');
    drag = { k, i: +i };
    svg.setPointerCapture(e.pointerId);
  });
  svg.addEventListener('pointermove', (e) => {
    if (!drag) return;
    if (drag.h) {
      const q = pt(e);
      drag.h.drag(S.style, q.x - drag.x, q.y - drag.y);
      drag.x = q.x;
      drag.y = q.y;
      draw();
      return;
    }
    const y = pt(e).y;
    let h = cl(G - y, 0, 300);
    // 三條線不能交叉：鞋底下緣 ≤ 鞋底上緣 ≤ 鞋面上緣
    if (drag.k === 'bt') h = Math.min(h, nd.st[drag.i] - 1);
    if (drag.k === 'st') h = cl(h, nd.bt[drag.i] + 1, nd.top[drag.i] - 1);
    if (drag.k === 'top') h = Math.max(h, nd.st[drag.i] + 1);
    nd[drag.k][drag.i] = h;
    refresh();
  });
  const up = () => {
    if (drag) {
      drag = null;
      renderSheet();
    }
  };
  svg.addEventListener('pointerup', up);
  svg.addEventListener('pointercancel', up);
  $('#oe-hx').addEventListener('input', (e) => {
    nd.hx = +e.target.value;
    refresh();
  });
  const ph = () => {
    $('.oe-ph').hidden = !photo;
    if (photo)
      Object.assign(photo, {
        w: +$('#oe-w').value,
        x: +$('#oe-x').value,
        y: +$('#oe-y').value,
        op: $('#oe-op').value / 100,
      });
    draw();
  };
  for (const id of ['oe-w', 'oe-x', 'oe-y', 'oe-op']) $('#' + id).addEventListener('input', ph);
  $('#oe-file').addEventListener('change', (e) => {
    const f = e.target.files && e.target.files[0];
    if (!f) return;
    const r = new FileReader();
    r.onload = () => {
      photo = { url: r.result, x: 40, y: -20, w: 520, op: 0.7, flip: false };
      ph();
    };
    r.readAsDataURL(f);
  });
  $('#m-body').onclick = (e) => {
    const b = e.target.closest('[data-oe-act]');
    if (!b) return;
    const a = b.dataset.oeAct;
    if (a === 'flip' && photo) {
      photo.flip = !photo.flip;
      draw();
    } else if (a === 'nophoto') {
      photo = null;
      ph();
    } else if (a === 'ok') {
      done(true);
      toast('輪廓已套用到這雙鞋');
    } else if (a === 'cancel') done(false);
    else if (a === 'reset') {
      S.style.f.useProf = false;
      before = { prof: S.style.prof, use: false };
      done(false);
      toast('已回到數值鞋型');
    }
  };
  $('#m-close').onclick = () => done(true);
}
$('#b-trace').addEventListener('click', openOutlineEditor);
