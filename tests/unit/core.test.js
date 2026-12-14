// 核心層的單元測試：不需要瀏覽器，直接在 Node 執行（npm test）
import { describe, expect, test } from 'vitest';
import { hsv2rgb, hx, isHex, lum, rgb2hsv, toHex } from '../../src/core/color.js';
import { CATS, genStyle } from '../../src/core/data.js';
import { geo, okProf } from '../../src/core/geometry.js';
import elements from '../../data/elements.json';

const cats = Object.keys(CATS);
const seeds = [1, 7, 42, 2027, 99999];

// 把幾何結果裡所有的數字和字串攤平，檢查沒有算壞的值
function badValues(v, path = '', out = []) {
  if (typeof v === 'number' && !Number.isFinite(v)) out.push(path);
  else if (typeof v === 'string' && /NaN|undefined|Infinity/.test(v)) out.push(path);
  else if (Array.isArray(v)) v.forEach((x, i) => badValues(x, `${path}[${i}]`, out));
  else if (v && typeof v === 'object') for (const k in v) badValues(v[k], `${path}.${k}`, out);
  return out;
}

describe('顏色換算', () => {
  test('色碼和 RGB 來回轉換不變', () => {
    for (const c of ['#000000', '#ffffff', '#c8102e', '#1a73e8', '#7f7f7f']) {
      expect(toHex(...hx(c)).toLowerCase()).toBe(c);
    }
  });
  test('RGB 和 HSV 來回轉換不變', () => {
    for (const rgb of [
      [200, 16, 46],
      [26, 115, 232],
      [127, 127, 127],
      [0, 0, 0],
      [255, 255, 255],
    ]) {
      const back = hsv2rgb(...rgb2hsv(...rgb));
      back.forEach((v, i) => expect(Math.abs(v - rgb[i])).toBeLessThanOrEqual(1));
    }
  });
  test('亮度：白色最亮、黑色最暗', () => {
    expect(lum('#ffffff')).toBeGreaterThan(lum('#808080'));
    expect(lum('#808080')).toBeGreaterThan(lum('#000000'));
  });
  test('色碼格式檢查', () => {
    expect(isHex('#a1b2c3')).toBe(true);
    expect(isHex('a1b2c3')).toBe(false);
    expect(isHex('#abc')).toBe(false);
  });
});

describe('款式生成', () => {
  test('有七個類別', () => {
    expect(cats).toEqual(['run', 'trail', 'hike', 'train', 'retro', 'court', 'boot']);
  });
  test('同一個類別和種子，生成的款式完全相同', () => {
    for (const cat of cats) expect(genStyle(cat, 42)).toEqual(genStyle(cat, 42));
  });
  test('不同種子生成不同款式', () => {
    for (const cat of cats) expect(genStyle(cat, 1)).not.toEqual(genStyle(cat, 2));
  });
});

describe('鞋型幾何', () => {
  test.each(cats)('%s：各種子都能算出幾何，沒有算壞的數值', (cat) => {
    for (const seed of seeds) {
      const g = geo(genStyle(cat, seed));
      expect(badValues(g)).toEqual([]);
    }
  });
  test('同一個款式算兩次，結果相同', () => {
    const st = genStyle('trail', 7);
    expect(JSON.stringify(geo(st))).toBe(JSON.stringify(geo(st)));
  });
});

describe('描出來的輪廓', () => {
  const traced = elements.filter((e) => e.recipe && e.recipe.prof);
  test('素材庫裡有描輪廓的參考鞋型', () => {
    expect(traced.length).toBeGreaterThanOrEqual(3);
  });
  test.each(traced.map((e) => [e.id, e]))('%s：輪廓格式正確，套用後能算出幾何', (_id, e) => {
    expect(okProf(e.recipe.prof)).toBeTruthy();
    const st = genStyle('run', 7);
    st.prof = e.recipe.prof;
    st.f.useProf = true;
    expect(badValues(geo(st))).toEqual([]);
  });
  test('格式不對的輪廓會被擋下', () => {
    expect(okProf(null)).toBeFalsy();
    expect(okProf({})).toBeFalsy();
    expect(okProf({ hx: 20, st: [1, 2], bt: [1], top: [] })).toBeFalsy();
  });
});

describe('渲染稿風格', () => {
  test('純色填色換成漸層，純黑純白和不填色不動', async () => {
    const { markerFills } = await import('../../src/render/marker-style.js');
    const r = markerFills(
      '<path fill="#C8102E"/><path fill="#fff"/><path fill="#000"/><path fill="none"/><rect fill="#abc"/>',
      'p',
    );
    expect(r.body).toContain('fill="url(#pmkc8102e)"');
    expect(r.body).toContain('fill="url(#pmkaabbcc)"');
    expect(r.body).toContain('fill="#fff"');
    expect(r.body).toContain('fill="#000"');
    expect(r.body).toContain('fill="none"');
    expect((r.defs.match(/<linearGradient/g) || []).length).toBe(2);
  });
  test('能組出整張渲染稿，沒有算壞的數值', async () => {
    const { markerSheet } = await import('../../src/render/marker-style.js');
    const st = genStyle('trail', 7);
    const svg = markerSheet({
      inner: () => '<rect x="10" y="10" width="50" height="50" fill="#336699"/>',
      vb: (k) => (k === 'lat' || k === 'med' ? [0, -40, 600, 350] : [0, 20, 300, 570]),
      geo: geo(st),
      seed: st.seed,
      title: '測試',
      chips: [{ hex: '#336699', label: 'A' }],
    });
    expect(svg.startsWith('<svg')).toBe(true);
    expect(svg).not.toMatch(/NaN|undefined|Infinity/);
    expect((svg.match(/<filter /g) || []).length).toBe(18); // 七個視圖各一個；側面圖各四個、俯視兩張和後跟各一個零件濾鏡
  });
  test('鞋帶拆成一段一段畫，交叉處才分得出上下', async () => {
    const { interlace } = await import('../../src/render/marker-style.js');
    const d = 'M0 0L10 10M10 0L0 10M0 10L10 20M10 10L0 20';
    const out = interlace(
      `<path d="${d}" fill="none" stroke="#000" stroke-opacity=".45" stroke-width="3"/><path d="${d}" fill="none" stroke="#fff" stroke-width="2"/>`,
    );
    expect((out.match(/<path /g) || []).length).toBe(8);
    expect(out.indexOf('M10 10L0 20')).toBeLessThan(out.indexOf('M0 10L10 20'));
  });
});

describe('參數化大底紋路', () => {
  test('每種類型都能生成，沒有算壞的數值，同樣的參數結果相同', async () => {
    const { TREAD_TYPES, randomTread, treadSVG } = await import('../../src/render/tread-patterns.js');
    const { rng } = await import('../../src/core/data.js');
    for (const [type] of TREAD_TYPES) {
      if (type === 'none') continue;
      const f = randomTread(rng(5), type);
      const svg = treadSVG(f, '#333333');
      expect(svg.length).toBeGreaterThan(500);
      expect(svg).not.toMatch(/NaN|undefined|Infinity/);
      expect(treadSVG({ ...f }, '#333333')).toBe(svg);
    }
  });
  test('沒設定或類型不認得時不畫參數化紋路', async () => {
    const { treadSVG } = await import('../../src/render/tread-patterns.js');
    expect(treadSVG({}, '#333333')).toBe('');
    expect(treadSVG({ tpType: 'nope' }, '#333333')).toBe('');
  });
  test('超出範圍的參數會被限制在範圍內', async () => {
    const { treadParams } = await import('../../src/render/tread-patterns.js');
    const p = treadParams({ tpType: 'wave', tpPitch: 0.001, tpW: 999, tpAmp: 'x' });
    expect(p.tpPitch).toBe(6);
    expect(p.tpW).toBe(8);
    expect(p.tpAmp).toBe(14);
  });
});

describe('零件目錄與構造規則', () => {
  test('每個類別都拆得出零件表，編號連續、每個零件都有名稱和材料', async () => {
    const { buildBOM, bomCSV } = await import('../../src/core/components.js');
    for (const cat of cats) {
      const rows = buildBOM(genStyle(cat, 7), () => undefined);
      expect(rows.length).toBeGreaterThanOrEqual(20);
      rows.forEach((r, i) => {
        expect(r.no).toBe(i + 1);
        expect(r.zh && r.en && r.material).toBeTruthy();
      });
      expect(bomCSV(rows).split('\r\n').length).toBe(rows.length + 1);
    }
  });
  test('零件 id 不重複', async () => {
    const { COMPONENTS } = await import('../../src/core/components.js');
    expect(new Set(COMPONENTS.map((c) => c.id)).size).toBe(COMPONENTS.length);
  });
  test('不合理的組合會被找出來，自動修正後就沒有可修正的項目', async () => {
    const { applyFixes, checkConstruction } = await import('../../src/core/components.js');
    const st = genStyle('run', 7);
    Object.assign(st.f, {
      plate: true,
      split: false,
      airWin: true,
      bridge: true,
      stack: false,
      welt: false,
      jute: false,
    });
    st.p.sh = 20;
    const issues = checkConstruction(st);
    expect(issues.length).toBeGreaterThanOrEqual(3);
    expect(applyFixes(st)).toBeGreaterThanOrEqual(3);
    expect(st.f.split).toBe(true);
    expect(st.f.bridge).toBe(false);
    expect(st.p.sh).toBeGreaterThanOrEqual(30);
    expect(checkConstruction(st).filter((i) => i.level === 'fix')).toEqual([]);
  });
  test('有指定材料的零件用指定的材料', async () => {
    const { buildBOM } = await import('../../src/core/components.js');
    const rows = buildBOM(genStyle('run', 7), (part) =>
      part === 'outsole' ? { name: '測試橡膠', code: 'X1', hex: '#111111' } : undefined,
    );
    const o = rows.find((r) => r.en === 'Outsole');
    expect(o.material).toBe('測試橡膠');
    expect(o.assigned).toBe(true);
  });
});

describe('描輪廓的控制點', () => {
  test('從鞋型取控制點再存回去，幾何算得出來而且外形接近原本', async () => {
    const { nodesFromGeo, profFromNodes, PROF_NODES } = await import('../../src/core/profile.js');
    const st = genStyle('run', 7),
      g0 = geo(st),
      nd = nodesFromGeo(g0, 0, PROF_NODES),
      prof = profFromNodes(nd);
    expect(okProf(prof)).toBe(true);
    st.prof = prof;
    st.f.useProf = true;
    const g1 = geo(st);
    expect(badValues(g1)).toEqual([]);
    for (const x of [100, 200, 300, 400, 500]) expect(Math.abs(g1.ST(x) - g0.ST(x))).toBeLessThan(4);
  });
  test('把一個控制點拉高，鞋面上緣在那個位置會變高', async () => {
    const { nodesFromGeo, profFromNodes, nodeXs, PROF_NODES } = await import('../../src/core/profile.js');
    const st = genStyle('run', 7),
      nd = nodesFromGeo(geo(st), 0, PROF_NODES),
      x = nodeXs('top', 0, PROF_NODES)[6];
    st.prof = profFromNodes(nd);
    st.f.useProf = true;
    const y0 = geo(st).TL(x);
    nd.top[6] += 30;
    st.prof = profFromNodes(nd);
    expect(geo(st).TL(x)).toBeLessThan(y0 - 15); // y 往上是變小
  });
  test('鞋底下緣不會高過上緣', async () => {
    const { profFromNodes } = await import('../../src/core/profile.js');
    const p = profFromNodes({
      hx: 0,
      top: Array(13).fill(120),
      st: Array(13).fill(30),
      bt: Array(13).fill(60),
    });
    p.bt.forEach((v, i) => expect(v).toBeLessThan(p.st[i]));
  });
});

describe('素材包', () => {
  test('打包再讀回來，內容相同', async () => {
    const { buildPack, parsePack } = await import('../../src/library/pack.js');
    const els = [
      {
        id: 'uabc',
        name: '測試元素',
        kind: 'sole',
        era: '2027',
        recipe: { f: { tread: 'hex' } },
        extra: 'x',
      },
    ];
    const pack = buildPack(
      '測試',
      els,
      [{ uid: 'a1', code: '2027-01', year: '2027', cat: 'run', els: ['uabc'] }],
      '2027-01-01T00:00:00Z',
    );
    const r = parsePack(JSON.stringify(pack));
    expect(r.ok).toBe(true);
    expect(r.pack.elements[0].recipe).toEqual({ f: { tread: 'hex' } });
    expect(r.pack.elements[0].extra).toBeUndefined();
    expect(r.pack.shoes[0].code).toBe('2027-01');
  });
  test('不是素材包的檔案會被擋下', async () => {
    const { parsePack } = await import('../../src/library/pack.js');
    expect(parsePack('not json').ok).toBe(false);
    expect(parsePack('{"a":1}').ok).toBe(false);
    expect(
      parsePack(JSON.stringify({ format: 'shoemaker-pack', version: 99, elements: [], shoes: [] })).ok,
    ).toBe(false);
    expect(
      parsePack(JSON.stringify({ format: 'shoemaker-pack', version: 1, elements: 'x', shoes: [] })).ok,
    ).toBe(false);
  });
});
