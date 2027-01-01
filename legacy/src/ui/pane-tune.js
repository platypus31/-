// 微調面板
import { $ } from './dom.js';
import { cl, uid } from '../core/util.js';
import { CATS, NAMES, PART_ORDER, ROLE, genStyle, kindOf, partsOf, rng } from '../core/data.js';
import { guessTex, palette } from '../library/libraries.js';
import { SIDEN, bottomSVG } from '../render/views.js';
import {
  SIDEWALL_TYPES,
  TREAD_DEFAULTS,
  TREAD_RANGE,
  TREAD_TYPES,
  TREAD_TYPES_B,
  randomSidewall,
  randomTread,
} from '../render/tread-patterns.js';
import { colorFn } from '../render/sheet-layout.js';
import { S, persist } from '../library/storage.js';
import { renderSheet } from './sheet.js';
// 下面這些來自執行順序較後面的模組（循環相依），只能在函式裡使用
import { toast } from '../main.js';

/* tune pane */
const TP_TITLE = '大底紋路（參數化）';
const MS_TITLE = '中底側牆紋路（參數化）';
let tpGal = []; // 目前列出來給人挑的幾組紋路
export const TUNE = [
  [
    '鞋型比例',
    [
      ['p', 'sh', '後跟鞋底厚度', 14, 70, 0.5],
      ['p', 'sf', '前掌鞋底厚度', 12, 60, 0.5],
      ['p', 'ts', '鞋頭翹度', 0, 34, 0.5],
      ['p', 'ot', '大底厚度', 0, 20, 0.5],
      ['p', 'lug', '大底齒深', 0, 12, 0.5],
      ['p', 'H', '鞋口高度', 60, 230, 1],
      ['p', 'dip', '鞋口弧度', 0, 40, 0.5],
      ['p', 'vampH', '鞋背高度', 44, 100, 0.5],
      ['p', 'toeH', '鞋頭高度', 28, 66, 0.5],
    ],
  ],
  [
    '鞋頭',
    [
      [
        'sel',
        'toe',
        '鞋頭樣式',
        [
          ['cap', '鞋頭片'],
          ['wing', '翼紋鞋頭'],
          ['bumper', '護趾'],
          ['none', '無'],
        ],
      ],
      [
        'sel',
        'last',
        '楦頭形狀',
        [
          ['std', '標準'],
          ['round', '圓頭'],
          ['square', '方頭'],
          ['point', '尖頭'],
        ],
      ],
      ['bool', 'brogue', '雕花沖孔'],
      ['bool', 'moc', '莫卡辛縫線'],
      ['bool', 'penny', '便士帶'],
      ['f', 'xc', '鞋頭片起點', 390, 510, 1],
      ['f', 'capH', '鞋頭片高度', 0.3, 1.3, 0.01],
      ['f', 'xb', '護趾起點', 440, 525, 1],
      ['f', 'bh', '護趾高度', 6, 36, 0.5],
    ],
  ],
  [
    '圍條與後跟',
    [
      ['bool', 'mud', '圍條'],
      ['f', 'm', '圍條高度', 4, 36, 0.5],
      ['f', 'mA', '圍條波浪', 0, 14, 0.5],
      ['f', 'mPh', '波浪位置', 0, 6.28, 0.02],
      [
        'sel',
        'heelTab',
        '後拉環樣式',
        [
          ['tab', '拉片'],
          ['loop', '織帶環'],
          ['fin', '尾翼'],
        ],
      ],
      [
        'sel',
        'heel',
        '後跟片',
        [
          ['low', '低'],
          ['high', '包到鞋口'],
          ['none', '無'],
        ],
      ],
      ['f', 'xh', '後跟片前緣', 95, 230, 1],
      ['bool', 'tab', '後拉環'],
    ],
  ],
  [
    '側飾與鞋眼',
    [
      ['sel', 'side', '側飾模組', Object.entries(SIDEN)],
      [
        'sel',
        'sideGrad',
        '側飾漸層',
        [
          ['none', '無'],
          ['fade', '淡出'],
          ['two', '雙色漸層'],
          ['dark', '深淺'],
        ],
      ],
      ['f', 'sideLayers', '側飾疊層數', 0, 4, 1],
      ['f', 'layerDx', '疊層位移 X', -12, 12, 0.5],
      ['f', 'layerDy', '疊層位移 Y', -12, 12, 0.5],
      ['bool', 'halftone', '網點漸層印刷'],
      ['f', 'sx', '側飾起點', 130, 270, 1],
      ['f', 'ex', '側飾終點', 260, 400, 1],
      ['f', 'sw', '側飾寬度', 4, 36, 0.5],
      ['f', 'sk', '側飾彎曲', -70, 70, 1],
      ['f', 'we', '鞋眼片寬度', 8, 30, 0.5],
      ['f', 'eyelets', '鞋眼數', 3, 11, 1],
    ],
  ],
  [
    '鞋底',
    [
      ['bool', 'split', '雙色中底'],
      ['bool', 'cup', '杯底車線'],
      [
        'sel',
        'tread',
        '大底紋路',
        [
          ['flex', '屈撓溝'],
          ['chevron', 'V 形齒'],
          ['block', '塊狀齒'],
          ['waffle', '格子'],
          ['herring', '人字紋'],
          ['hex', '六角'],
        ],
      ],
    ],
  ],
  [
    '造型變化',
    [
      ['f', 'cage', '支撐條數', 0, 6, 1],
      ['f', 'cageW', '支撐條寬', 3, 12, 0.5],
      ['f', 'cageSk', '支撐條斜度', -40, 40, 1],
      ['bool', 'saddle', '中段飾片'],
      ['f', 'sadX', '中段飾片位置', 230, 370, 1],
      ['f', 'sadW', '中段飾片寬度', 30, 110, 1],
      ['bool', 'clip', '後跟穩定片'],
      ['f', 'clipH', '穩定片高度', 0.15, 0.7, 0.01],
      ['f', 'clipL', '穩定片長度', 40, 170, 1],
      ['bool', 'sock', '襪套領口'],
      ['f', 'sockH', '領口高度', 8, 40, 0.5],
      ['bool', 'perf', '沖孔'],
      ['bool', 'plate', '碳板外露'],
      ['bool', 'welt', '沿條車線'],
      ['bool', 'jute', '繩編大底'],
      ['bool', 'stack', '層疊皮革後跟'],
      ['bool', 'pods', '分段中空大底'],
      ['bool', 'crash', '分段後跟大底'],
      ['bool', 'swallow', '燕尾後跟'],
      ['bool', 'wavePlate', '中底波浪片'],
      ['bool', 'saw', '鋸齒厚底'],
      ['bool', 'foxing', '圍條彩線'],
      ['bool', 'reflect', '反光條'],
      ['bool', 'pocket', '鞋舌收納袋'],
      ['bool', 'useProf', '使用描出的輪廓（關掉就回到數值鞋型）'],
      ['bool', 'airWin', '中底氣墊窗'],
      ['bool', 'bridge', '中底鏤空橋接'],
      ['bool', 'shield', '前掌防石墊（爆炸圖才看得到）'],
      [
        'sel',
        'midGrad',
        '中底漸層',
        [
          ['none', '無'],
          ['fade', '深淺淡出'],
          ['two', '點綴色漸層'],
          ['tri', '三段漸層（淺→點綴色→深）'],
        ],
      ],
      ['bool', 'midDots', '中底網點'],
      ['bool', 'cables', '細纜線綁帶'],
      ['bool', 'strap', '瑪莉珍扣帶'],
      ['f', 'strapX', '扣帶位置', 240, 380, 1],
      ['bool', 'tabi', '分趾鞋頭'],
      ['bool', 'wideToe', '寬楦頭'],
      [
        'sel',
        'mudR',
        '圍條範圍',
        [
          ['full', '整圈'],
          ['front', '前段'],
          ['rear', '後段'],
        ],
      ],
      ['p', 'hr', '搖椅後跟', 0, 24, 0.5],
    ],
  ],
  [
    '面板線與鞋帶',
    [
      ['f', 'flow', '面板線條數', 0, 5, 1],
      ['f', 'flowT0', '面板線起始高度', 0.05, 0.6, 0.01],
      ['f', 'flowGap', '面板線間距', 0.05, 0.3, 0.01],
      ['f', 'flowA', '面板線波浪', 0, 14, 0.5],
      ['f', 'flowPh', '面板波浪位置', 0, 6.28, 0.02],
      ['bool', 'tonal', '深淺分區'],
      [
        'sel',
        'lacing',
        '綁帶方式',
        [
          ['std', '一般鞋帶'],
          ['speed', '快速拉繩扣'],
          ['dial', '旋鈕鋼索'],
          ['zip', '拉鍊'],
          ['none', '無鞋帶（鬆緊帶）'],
        ],
      ],
      ['bool', 'foldTongue', '外翻鞋舌'],
      ['bool', 'kiltie', '流蘇鞋舌'],
      ['bool', 'monk', '孟克扣帶'],
      ['bool', 'dring', 'D 環鞋眼'],
      ['bool', 'boat360', '360° 環繞綁帶'],
      [
        'sel',
        'closure',
        '鞋耳結構',
        [
          ['none', '不標示'],
          ['derby', '德比・開放式'],
          ['oxford', '牛津・閉合式'],
        ],
      ],
      ['bool', 'gillie', '吉利式無鞋眼'],
      ['bool', 'laceFlat', '扁平鞋帶'],
      ['bool', 'stripes', '點綴織帶'],
      ['bool', 'facet', '大底幾何紋'],
    ],
  ],
  [
    TP_TITLE,
    [
      ['sel', 'tpType', '紋路類型', TREAD_TYPES],
      ['f', 'tpPitch', '線距（越小越密）', ...TREAD_RANGE.tpPitch],
      ['f', 'tpAmp', '起伏幅度', ...TREAD_RANGE.tpAmp],
      ['f', 'tpFreq', '起伏頻率', ...TREAD_RANGE.tpFreq],
      ['f', 'tpWarp', '變形強度', ...TREAD_RANGE.tpWarp],
      ['f', 'tpAngle', '方向（度）', ...TREAD_RANGE.tpAngle],
      ['f', 'tpSeed', '變形種子', ...TREAD_RANGE.tpSeed],
      ['f', 'tpW', '線條粗細', ...TREAD_RANGE.tpW],
      ['f', 'tpPress', '著地點加粗', ...TREAD_RANGE.tpPress],
      ['sel', 'tpTypeB', '後跟區紋路', TREAD_TYPES_B],
      ['f', 'tpSplit', '前後分界位置', ...TREAD_RANGE.tpSplit],
      ['f', 'tpPitchB', '後跟區線距', ...TREAD_RANGE.tpPitchB],
    ],
  ],
  [
    MS_TITLE,
    [
      ['sel', 'msTex', '紋路類型', SIDEWALL_TYPES],
      ['f', 'msPitch', '線距（越小越密）', ...TREAD_RANGE.msPitch],
      ['f', 'msAmp', '起伏幅度', ...TREAD_RANGE.msAmp],
      ['f', 'msFreq', '起伏頻率', ...TREAD_RANGE.msFreq],
      ['f', 'msW', '線條粗細', ...TREAD_RANGE.msW],
      ['f', 'msPress', '後跟加粗', ...TREAD_RANGE.msPress],
    ],
  ],
  [
    '線條',
    [
      ['v', 'lineW', '輪廓線粗細', 0, 4, 0.1],
      ['v', 'lineO', '輪廓線深淺', 0, 1, 0.05],
      ['v', 'stW', '車線粗細', 0, 3, 0.1],
      ['v', 'stDash', '車線針距', 1.5, 10, 0.5],
      ['v', 'laceW', '鞋帶粗細', 1, 7, 0.1],
    ],
  ],
];
export function tuneVal(k, key) {
  const st = S.style;
  return k === 'p' ? st.p[key] : k === 'v' ? st.v[key] : (st.f[key] ?? TREAD_DEFAULTS[key]);
}
export const fmtV = (v, step) => String(+(+v).toFixed(step >= 1 ? 0 : step >= 0.1 ? 1 : 2));
// 紋路群組底下的按鈕和縮圖：一次產生幾組紋路讓人挑
function tpExtra() {
  const col = colorFn(S);
  const thumbs = tpGal
    .map((t, i) => {
      const st = Object.assign({}, S.style, { f: Object.assign({}, S.style.f, t) });
      return `<button class="tpthumb" data-tp-pick="${i}" title="${TREAD_TYPES.find((x) => x[0] === t.tpType)[1]}"><svg viewBox="36 16 228 568" aria-hidden="true">${bottomSVG(st, col, 'tg' + i)}</svg><span>${TREAD_TYPES.find((x) => x[0] === t.tpType)[1]}</span></button>`;
    })
    .join('');
  return `<div class="row"><button class="btn small" data-tp="gal">產生 6 組紋路來挑</button><button class="btn small ghost" data-tp="same">同類型再變 6 組</button><button class="btn small ghost" data-tp="rand">隨機換一組</button></div>${thumbs ? `<div class="tpgal">${thumbs}</div>` : ''}<p class="muted">紋路會畫在 BOTTOM 圖，3D 預覽的鞋底也會跟著換。選「基本紋路」就回到原本的樣子。</p>`;
}
export function renderTunePane() {
  $('#tune').innerHTML = TUNE.map(
    ([title, rows]) =>
      `<div class="tgrp"><h3>${title}</h3>${rows
        .map((r) => {
          const [k, key, label] = r;
          if (k === 'sel')
            return `<div class="tsel"><span>${label}</span><div class="seg">${r[3].map(([v, t]) => `<button data-tsel="${key}" data-v="${v}" aria-pressed="${(S.style.f[key] ?? TREAD_DEFAULTS[key]) === v}">${t}</button>`).join('')}</div></div>`;
          if (k === 'bool')
            return `<div class="tsel"><span>${label}</span><div class="seg"><button data-tbool="${key}" data-v="1" aria-pressed="${!!S.style.f[key]}">有</button><button data-tbool="${key}" data-v="0" aria-pressed="${!S.style.f[key]}">無</button></div></div>`;
          const [, , , min, max, step] = r,
            v = tuneVal(k, key);
          return `<label class="trow"><span>${label}</span><input type="range" data-tk="${k}" data-key="${key}" min="${min}" max="${max}" step="${step}" value="${v}"><input type="number" data-tk="${k}" data-key="${key}" min="${min}" max="${max}" step="${step}" value="${fmtV(v, step)}" aria-label="${label}數值"></label>`;
        })
        .join(
          '',
        )}${title === TP_TITLE ? tpExtra() : title === MS_TITLE ? '<div class="row"><button class="btn small" data-tp="ms">隨機換一組側牆紋路</button></div><p class="muted">畫在側面圖的中底上，3D 預覽的中底也會跟著換。</p>' : ''}</div>`,
  ).join('');
}
export let tuneRaf = 0;
export function syncParts(Sx) {
  const st = Sx.style,
    grp = CATS[st.cat].g,
    ps = partsOf(st);
  for (const p of ps) {
    if (Sx.assign[p] && Sx.mats.some((m) => m.id === Sx.assign[p])) continue;
    const sib = ps.find((q) => q !== p && ROLE[q] === ROLE[p] && Sx.assign[q]);
    if (sib) {
      Sx.assign[p] = Sx.assign[sib];
      continue;
    }
    const nm = NAMES[grp][kindOf(st, p)][0],
      m = { id: uid(), name: nm, vendor: '', code: '', cname: '灰', hex: '#8B8D8F', tex: guessTex(nm) };
    Sx.mats.push(m);
    Sx.assign[p] = m.id;
  }
}
export function recolorSheet(Sx, seed) {
  const pal = palette(rng(seed));
  for (const m of Sx.mats) {
    const p = PART_ORDER.find((pp) => Sx.assign[pp] === m.id);
    if (!p) continue;
    const c = pal[ROLE[p]];
    if (c) {
      m.code = c.code;
      m.cname = c.cname;
      m.hex = c.hex;
    }
  }
}
export function afterShapeChange(structural) {
  if (structural) {
    syncParts(S);
  }
  if (false) {
    const st = S.style,
      grp = CATS[st.cat].g;
    for (const p of partsOf(st)) {
      if (S.assign[p] && S.mats.some((m) => m.id === S.assign[p])) continue;
      const sib = partsOf(st).find((q) => q !== p && ROLE[q] === ROLE[p] && S.assign[q]);
      if (sib) {
        S.assign[p] = S.assign[sib];
        continue;
      }
      const m = {
        id: uid(),
        name: NAMES[grp][kindOf(st, p)][0],
        vendor: '',
        code: '',
        cname: '灰',
        hex: '#8B8D8F',
      };
      S.mats.push(m);
      S.assign[p] = m.id;
    }
  }
  clearTimeout(tuneRaf);
  tuneRaf = setTimeout(() => {
    renderSheet();
    persist();
  }, 16);
}
$('#tune').addEventListener('input', (e) => {
  const el = e.target.closest('[data-tk]');
  if (!el) return;
  let v = parseFloat(el.value);
  if (!isFinite(v)) return;
  const min = +el.min,
    max = +el.max;
  v = cl(v, min, max);
  const k = el.dataset.tk,
    key = el.dataset.key,
    st = S.style;
  if (k === 'p') st.p[key] = v;
  else if (k === 'v') st.v[key] = v;
  else
    st.f[key] =
      key === 'eyelets' ||
      key === 'flow' ||
      key === 'sideLayers' ||
      key === 'cage' ||
      key === 'tpSeed' ||
      key === 'tpAngle'
        ? Math.round(v)
        : v;
  const twin =
    el.type === 'range'
      ? el.parentNode.querySelector('input[type=number]')
      : el.parentNode.querySelector('input[type=range]');
  if (twin) twin.value = el.type === 'range' ? fmtV(v, +el.step) : v;
  afterShapeChange(false);
});
$('#tune').addEventListener('click', (e) => {
  const b = e.target.closest('[data-tsel],[data-tbool]');
  if (!b) return;
  const st = S.style;
  if (b.dataset.tsel) st.f[b.dataset.tsel] = b.dataset.v;
  else st.f[b.dataset.tbool] = b.dataset.v === '1';
  renderTunePane();
  afterShapeChange(true);
});
$('#tune').addEventListener('click', (e) => {
  const b = e.target.closest('[data-tp],[data-tp-pick]');
  if (!b) return;
  const R = rng(Date.now() % 2147483647);
  if (b.dataset.tpPick) Object.assign(S.style.f, tpGal[+b.dataset.tpPick]);
  else if (b.dataset.tp === 'ms') Object.assign(S.style.f, randomSidewall(R));
  else if (b.dataset.tp === 'rand') Object.assign(S.style.f, randomTread(R));
  else {
    // 「同類型」沿用目前的類型，只變參數；否則六組盡量是不同類型
    const cur = S.style.f.tpType && S.style.f.tpType !== 'none' ? S.style.f.tpType : null,
      types = TREAD_TYPES.map((t) => t[0]).filter((t) => t !== 'none');
    for (let i = types.length - 1; i > 0; i--) {
      const k = Math.floor(R() * (i + 1));
      [types[i], types[k]] = [types[k], types[i]];
    }
    tpGal = [];
    for (let i = 0; i < 6; i++)
      tpGal.push(randomTread(R, b.dataset.tp === 'same' && cur ? cur : types[i % types.length]));
    renderTunePane();
    return;
  }
  renderTunePane();
  afterShapeChange(false);
});
$('#t-reset').addEventListener('click', () => {
  const g = genStyle(S.style.cat, S.style.seed);
  S.style.p = g.p;
  S.style.f = g.f;
  S.style.v = g.v;
  renderTunePane();
  afterShapeChange(true);
  toast('已還原成這次生成的數值');
});
