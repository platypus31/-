// 零件目錄：把一雙鞋拆到零件層級，並記下每個零件屬於哪個系統、什麼情況下會有、材料跟著哪個部位。
// 也包含構造規則（哪些組合不合理）和零件表（給打樣用的清單）。
// 這是依一般製程整理的草稿，名稱與規則請由設計顧問確認後再調整。只有資料和計算，不碰網頁元素。

// 系統：由上到下、由外到內
export const SYSTEMS = [
  ['upper', '鞋面'],
  ['closure', '綁帶系統'],
  ['reinf', '補強'],
  ['lining', '內裡與填充'],
  ['bottom', '鞋底組'],
  ['finish', '標示與車線'],
];

const has = (k) => (st) => !!st.f[k];
const laced = (st) => st.f.lacing !== 'none';
const ALWAYS = () => true;
const STIFF = ['hike', 'boot', 'court', 'retro', 'train']; // 通常會放足弓支撐片的類別

// 每個零件：id、系統、中文名、英文名、材料跟著哪個部位（沒有就用 def 的通用材料）、什麼情況下有、
// v3：對應 3D 爆炸圖的哪一層（沒有就是還沒畫成獨立的一層）
export const COMPONENTS = [
  // ── 鞋面
  { id: 'vamp', sys: 'upper', zh: '前幫片', en: 'Vamp', part: 'upper', when: ALWAYS, v3: 'base' },
  { id: 'quarter', sys: 'upper', zh: '腰幫片', en: 'Quarter', part: 'upper', when: ALWAYS, v3: 'base' },
  {
    id: 'toetip',
    sys: 'upper',
    zh: '鞋頭片',
    en: 'Toe tip',
    part: 'toe',
    when: (st) => st.f.toe !== 'none',
    v3: 'toe',
  },
  { id: 'mudguard', sys: 'upper', zh: '圍條', en: 'Mudguard', part: 'mud', when: has('mud'), v3: 'mud' },
  {
    id: 'sidepanel',
    sys: 'upper',
    zh: '側飾片',
    en: 'Side overlay',
    part: 'side',
    when: (st) => st.f.side !== 'none',
    v3: 'side',
  },
  {
    id: 'saddle',
    sys: 'upper',
    zh: '中段飾片',
    en: 'Saddle',
    part: 'saddle',
    when: has('saddle'),
    v3: 'saddle',
  },
  {
    id: 'cage',
    sys: 'upper',
    zh: '支撐條',
    en: 'Midfoot cage',
    part: 'cage',
    when: (st) => st.f.cage > 0,
    v3: 'cage',
  },
  {
    id: 'heeloverlay',
    sys: 'upper',
    zh: '後跟片',
    en: 'Heel overlay',
    part: 'heel',
    when: (st) => st.f.heel !== 'none',
    v3: 'heel',
  },
  {
    id: 'collarpanel',
    sys: 'upper',
    zh: '領口片',
    en: 'Collar panel',
    part: 'collar',
    when: (st) => !!st.f.sock && !st.f.boot,
    v3: 'base',
  },
  {
    id: 'topline',
    v3: 'topline',
    sys: 'upper',
    zh: '鞋口滾邊',
    en: 'Top line binding',
    part: 'upper',
    def: '同鞋面材料滾邊',
    when: ALWAYS,
  },
  {
    id: 'gore',
    sys: 'upper',
    zh: '鬆緊帶',
    en: 'Elastic gore',
    part: 'gore',
    when: (st) => !laced(st),
    v3: 'gore',
  },
  {
    id: 'pulltab',
    sys: 'upper',
    zh: '後跟提環',
    en: 'Heel pull tab',
    part: 'tab',
    when: has('tab'),
    v3: 'tab',
  },
  // ── 綁帶系統
  { id: 'tongue', sys: 'closure', zh: '鞋舌面', en: 'Tongue', part: 'tongue', when: laced, v3: 'tongue' },
  {
    id: 'tonguefoam',
    sys: 'closure',
    zh: '鞋舌泡棉',
    en: 'Tongue foam',
    def: 'PU 泡棉',
    when: laced,
    v3: 'tonguefoam',
  },
  {
    id: 'tonguelining',
    v3: 'tonguelin',
    sys: 'closure',
    zh: '鞋舌內裡',
    en: 'Tongue lining',
    part: 'lining',
    def: '網布內裡',
    when: laced,
  },
  { id: 'eyestay', sys: 'closure', zh: '鞋眼片', en: 'Eyestay', part: 'eyestay', when: laced, v3: 'eyestay' },
  {
    id: 'eyerowreinf',
    v3: 'eyerow',
    sys: 'closure',
    zh: '鞋眼補強',
    en: 'Eyerow reinforcement',
    def: '不織布補強',
    when: laced,
  },
  {
    id: 'eyelet',
    v3: 'laces',
    sys: 'closure',
    zh: '鞋眼扣',
    en: 'Eyelet',
    def: '金屬鞋眼',
    when: (st) => laced(st) && !st.f.gillie,
  },
  { id: 'lace', sys: 'closure', zh: '鞋帶', en: 'Shoe lace', part: 'laces', when: laced, v3: 'laces' },
  {
    id: 'cables',
    sys: 'closure',
    zh: '側邊纜線',
    en: 'Cables',
    part: 'accent',
    when: has('cables'),
    v3: 'laces',
  },
  {
    id: 'strap',
    sys: 'closure',
    zh: '扣帶',
    en: 'Strap',
    part: 'strap',
    when: (st) => !!st.f.strap || !!st.f.monk,
    v3: 'strap',
  },
  // ── 補強
  {
    id: 'toepuff',
    sys: 'reinf',
    zh: '鞋頭硬襯',
    en: 'Internal toe puff',
    def: '熱熔膠片',
    when: ALWAYS,
    v3: 'puff',
  },
  {
    id: 'counter',
    sys: 'reinf',
    zh: '後踵硬襯',
    en: 'Internal heel counter',
    def: '熱塑片',
    when: ALWAYS,
    v3: 'counter',
  },
  {
    id: 'heelclip',
    sys: 'reinf',
    zh: '外部後跟穩定片',
    en: 'External heel counter',
    part: 'clip',
    when: has('clip'),
    v3: 'clip',
  },
  {
    id: 'shank',
    sys: 'reinf',
    zh: '足弓支撐片（鐵心）',
    en: 'Shank',
    def: 'TPU 或鋼片',
    when: (st) => !st.f.plate && STIFF.includes(st.cat),
    v3: 'shank',
  },
  {
    id: 'plate',
    sys: 'reinf',
    zh: '推進板',
    en: 'Plate',
    def: '碳纖維或 TPU 板',
    when: has('plate'),
    v3: 'plate',
  },
  // ── 內裡與填充
  {
    id: 'vamplining',
    sys: 'lining',
    zh: '前幫內裡',
    en: 'Vamp lining',
    part: 'lining',
    def: '網布內裡',
    when: ALWAYS,
    v3: 'lin',
  },
  {
    id: 'collarlining',
    sys: 'lining',
    zh: '領口內裡',
    en: 'Collar lining',
    part: 'lining',
    def: '網布內裡',
    when: ALWAYS,
    v3: 'lin',
  },
  {
    id: 'heellining',
    sys: 'lining',
    zh: '後踵內裡（防滑裡）',
    en: 'Heel lining',
    def: '防滑絨布',
    when: ALWAYS,
    v3: 'heellin',
  },
  {
    id: 'collarfoam',
    sys: 'lining',
    zh: '領口泡棉',
    en: 'Collar foam',
    def: 'PU 泡棉',
    when: ALWAYS,
    v3: 'collarfoam',
  },
  {
    id: 'footbedskin',
    sys: 'lining',
    zh: '鞋墊面布',
    en: 'Footbed skin',
    def: '網布',
    when: ALWAYS,
    v3: 'inskin',
  },
  { id: 'footbed', sys: 'lining', zh: '鞋墊', en: 'Footbed', def: 'EVA 模壓鞋墊', when: ALWAYS, v3: 'ins' },
  {
    id: 'strobel',
    sys: 'lining',
    zh: '中底布（結幫位）',
    en: 'Strobel / lasting board',
    def: '不織布中底板',
    when: ALWAYS,
    v3: 'strobel',
  },
  // ── 鞋底組
  {
    id: 'filler',
    sys: 'bottom',
    zh: '填腹',
    en: 'Bottom filler',
    def: '軟木填料',
    when: has('welt'),
    v3: 'filler',
  },
  {
    id: 'welt',
    v3: 'welt',
    sys: 'bottom',
    zh: '沿條',
    en: 'Welt',
    part: 'outsole',
    def: '皮沿條',
    when: has('welt'),
  },
  {
    id: 'midsole2',
    sys: 'bottom',
    zh: '中底上層',
    en: 'Midsole top wedge',
    part: 'midsole2',
    when: has('split'),
    v3: 'mid2',
  },
  { id: 'midsole', sys: 'bottom', zh: '中底', en: 'Midsole', part: 'midsole', when: ALWAYS, v3: 'mid' },
  {
    id: 'aircarrier',
    sys: 'bottom',
    zh: '氣墊承托框',
    en: 'Air unit carrier',
    def: 'TPU 框',
    when: has('airWin'),
    v3: 'carrier',
  },
  {
    id: 'airunit',
    sys: 'bottom',
    zh: '氣墊單元',
    en: 'Air unit',
    def: 'TPU 氣墊',
    when: has('airWin'),
    v3: 'air',
  },
  {
    id: 'rockshield',
    sys: 'bottom',
    zh: '防石墊',
    en: 'Rock shield',
    def: 'EVA 加織物',
    when: has('shield'),
    v3: 'shield',
  },
  {
    id: 'foxing',
    v3: 'foxing',
    sys: 'bottom',
    zh: '圍條膠邊',
    en: 'Foxing tape',
    part: 'outsole',
    def: '橡膠圍條',
    when: has('foxing'),
  },
  {
    id: 'heellift',
    v3: 'heellift',
    sys: 'bottom',
    zh: '疊積跟',
    en: 'Stacked heel lift',
    def: '層疊皮革',
    when: has('stack'),
  },
  {
    id: 'toppiece',
    v3: 'toppiece',
    sys: 'bottom',
    zh: '天皮',
    en: 'Top piece',
    def: '耐磨橡膠',
    when: has('stack'),
  },
  { id: 'outsole', sys: 'bottom', zh: '大底', en: 'Outsole', part: 'outsole', when: ALWAYS, v3: 'out' },
  // ── 標示與車線
  {
    id: 'accent',
    sys: 'finish',
    zh: '點綴織帶',
    en: 'Accent webbing',
    part: 'accent',
    when: has('stripes'),
    v3: 'trim',
  },
  {
    id: 'reflect',
    sys: 'finish',
    zh: '反光條',
    en: 'Reflective strip',
    def: '反光材',
    when: has('reflect'),
    v3: 'trim',
  },
  {
    id: 'tonguelabel',
    v3: 'tonguelabel',
    sys: 'finish',
    zh: '鞋舌標',
    en: 'Tongue label',
    def: '織標',
    when: laced,
  },
  { id: 'thread', sys: 'finish', zh: '車線', en: 'Upper thread', def: '尼龍邦迪線', when: ALWAYS },
  { id: 'cement', sys: 'finish', zh: '接著劑', en: 'Cement', def: '水性 PU 膠', when: ALWAYS },
];

// 這雙鞋實際有的零件，依系統順序
export function componentsOf(st) {
  const order = SYSTEMS.map((s) => s[0]);
  return COMPONENTS.filter((c) => c.when(st)).sort((a, b) => order.indexOf(a.sys) - order.indexOf(b.sys));
}

// 構造規則：檢查這雙鞋的組合合不合理。
// 回傳 [{ level: 'fix' | 'warn', msg, fix }]；fix 是可以自動套用的修正（改 f 或 p 的值）
export function checkConstruction(st) {
  const f = st.f,
    p = st.p,
    out = [],
    add = (level, msg, fix) => out.push({ level, msg, fix });
  if (f.plate && !f.split)
    add('fix', '推進板要夾在兩層中底之間，但這雙只有單層中底。', { f: { split: true } });
  if (f.airWin && f.bridge)
    add('fix', '氣墊單元和中底鏤空橋接搶同一個位置，只能擇一。', { f: { bridge: false } });
  if (f.airWin && p.sh < 30) add('fix', '後跟中底太薄，放不下氣墊單元。', { p: { sh: 30 } });
  if (f.stack && f.airWin) add('fix', '層疊皮革後跟是實心的，不能有氣墊窗。', { f: { airWin: false } });
  if (f.stack && !f.welt) add('warn', '層疊皮革後跟通常搭配沿條車線的做法。', { f: { welt: true } });
  if (f.welt && p.ot < 4) add('fix', '沿條要車在大底邊上，大底太薄車不住。', { p: { ot: 4 } });
  if (f.jute && p.lug > 3) add('fix', '繩編大底表面是編繩，做不出深的齒。', { p: { lug: 2 } });
  if (f.shield && !['trail', 'hike'].includes(st.cat))
    add('warn', '防石墊一般只用在越野和登山鞋，這個類別通常不需要。');
  if (f.lacing === 'none' && f.cables)
    add('fix', '沒有鞋帶時，側邊纜線沒有東西可以拉。', { f: { cables: false } });
  if (f.lacing === 'zip' && f.cage > 0) add('warn', '拉鍊開口和中段支撐條會互相干擾，請確認位置。');
  if (f.clip && f.heel === 'none') add('warn', '外部後跟穩定片通常會搭配後跟片，讓邊緣有東西收。');
  if (f.sock && f.foldTongue)
    add('fix', '襪套領口是一體的，沒有獨立的鞋舌可以外翻。', { f: { foldTongue: false } });
  if (f.pods && f.jute) add('fix', '分段中空大底和繩編大底是兩種不同的做法。', { f: { jute: false } });
  if (f.bridge && p.sh < 26) add('fix', '中底太薄，鏤空之後支撐不夠。', { p: { sh: 26 } });
  if (f.foxing && f.welt)
    add('fix', '圍條膠邊（硫化鞋）和沿條（車縫鞋）是兩種不同的結幫方式。', { f: { foxing: false } });
  if (f.foxing && f.airWin)
    add('fix', '硫化鞋要整雙進爐加熱，氣墊單元受不了高溫。', { f: { airWin: false } });
  if (f.stack && f.plate)
    add('fix', '層疊皮革後跟的鞋用鐵心支撐足弓，不會再放推進板。', { f: { plate: false } });
  if (f.sock && f.lacing === 'zip') add('warn', '襪套領口加拉鍊，領口的彈性會被拉鍊限制住，請確認穿脫。');
  if (f.wideToe && f.last === 'point') add('fix', '寬楦頭和尖頭楦互相矛盾。', { f: { last: 'round' } });
  if (f.perf && f.shield) add('warn', '鞋面沖孔會進水進砂，和越野用的防石墊訴求不一致。');
  if (p.lug > 6 && p.ot < 5) add('fix', '齒太深而大底太薄，齒根會撐不住。', { p: { ot: 5 } });
  if (f.cup && f.welt) add('warn', '杯狀中底是包住鞋面的做法，沿條則是鞋面外翻車縫，請確認要用哪一種。');
  return out;
}

// 把可以自動修正的項目套到款式上，回傳套用了幾項
export function applyFixes(st) {
  // 一次修一項再重新檢查：前一項的修正可能讓後面的項目不再成立
  let n = 0;
  for (let guard = 0; guard < 30; guard++) {
    const it = checkConstruction(st).find((x) => x.fix && x.level === 'fix');
    if (!it) break;
    Object.assign(st.f, it.fix.f || {});
    Object.assign(st.p, it.fix.p || {});
    n++;
  }
  return n;
}

// 零件表：每個零件一列。matOf(部位) 回傳這個部位目前指定的材料 { name, code, cname, hex }（沒有就回傳 undefined）
export function buildBOM(st, matOf) {
  const sysName = Object.fromEntries(SYSTEMS);
  return componentsOf(st).map((c, i) => {
    const m = (c.part && matOf && matOf(c.part)) || null;
    return {
      no: i + 1,
      sys: sysName[c.sys],
      zh: c.zh,
      en: c.en,
      material: m ? m.name || '未命名材料' : c.def || '未指定',
      color: m ? [m.code, m.cname].filter(Boolean).join(' ') : '',
      hex: m ? m.hex || '' : '',
      assigned: !!m, // false 表示材料是通用預設值，還沒有指定
      in3d: !!c.v3,
    };
  });
}

export function bomCSV(rows) {
  const q = (v) => '"' + String(v == null ? '' : v).replace(/"/g, '""') + '"';
  return (
    '﻿' +
    [['編號', '系統', '零件', 'Component', '材料', '顏色', '色碼', '材料已指定'].map(q).join(',')]
      .concat(
        rows.map((r) =>
          [r.no, r.sys, r.zh, r.en, r.material, r.color, r.hex, r.assigned ? '是' : '否'].map(q).join(','),
        ),
      )
      .join('\r\n')
  );
}
