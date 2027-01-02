/**
 * 產生範例設計檔 data/examples/runner.shoe.json。
 *
 * 範例不是另外手寫的設計，是技術驗證十那雙公路慢跑鞋：線與零件在 `runner.shoe.json`（第 0 版），
 * 材料厚度、車線、鞋眼這些當時格式還放不下的東西在旁邊的 `runner.extras.json`。
 * 設計檔凍結為第 1 版之後都有欄位了，這支工具把兩份合成一份：先照升級的路讀進來，補上細節，
 * 再過一次形狀檢查與診斷，用標準寫法寫出去。
 *
 * 細節、夾層、鞋帶、鞋底的引用現在沒有「寫入」的操作（階段 1b 才加），所以這幾塊直接組成物件。
 *
 * 用法：npm run example          重新產生
 *       npm run example:check    只檢查是不是最新的（CI 用）
 */
import { createHash } from 'node:crypto';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createCatalog } from '@shoemaker/catalog';
import {
  describeDiagnostic,
  diagnose,
  parseShoe,
  parseSole,
  serializeShoe,
  type Shoe,
} from '@shoemaker/model';

const root = dirname(dirname(fileURLToPath(import.meta.url)));
const source = join(root, 'spikes', 's10_realism');
const output = join(root, 'data', 'examples', 'runner.shoe.json');

const soleFile = join(root, 'data', 'soles', 'demo-c-road', 'sole.json');

const json = (path: string): unknown => JSON.parse(readFileSync(path, 'utf8'));

interface Row {
  inset: number;
  style: 'straight' | 'zigzag' | 'emboss' | 'bead';
  width?: number;
  edges?: string[];
}
interface Extras {
  materials: Record<string, { thickness: number; density: number }>;
  colorways: {
    cw_b: {
      lace: { color: string; tip: string };
      eyelets: { color: string };
      prints: { color: string };
      tacks: { color: string };
      stitching: { rows: Record<string, { color: string }> };
      sole: { colors: Record<string, string> };
    };
  };
  padding: Record<string, { peak: number; reach: number; density: number }>;
  stitching: {
    thread: { length: number; gap: number; radius: number; name: string };
    rows: Record<string, Row[]>;
  };
  patterns: {
    part: string;
    pitch: number;
    angle: number;
    keep_off: number;
    clear: { edges: string[]; distance: number };
    frame: boolean;
    width: number;
  }[];
  tacks: {
    length: number;
    width: number;
    color: string;
    at: { part: string; line: string; t: number; depth: number; length?: number }[];
  };
  eyelets: { along: number[]; inset: number; radius: number; color: string };
  lace: { width: number; thick: number; color: string; bow: boolean; tip: string };
  perforations: (
    | { part: string; line: string; from: number; to: number; step: number; depths: number[]; radius: number }
    | { part: string; edge: string; inset: number; step: number; radius: number[] }
  )[];
  prints: {
    part: string;
    side: string;
    box: [number, number, number, number];
    pitch: number;
    radius: [number, number];
    color: string;
    keep_off: number;
  }[];
  sole: { colors: Record<string, string> };
  inner: Record<'heel_stiffener' | 'toe_puff' | 'strobel', { thickness: number } & Record<string, unknown>>;
}

/** 車縫線的顏色：實驗程式是寫死的，不在設定檔裡。 */
const THREAD_COLOR = '#f2f0e8';
const THREAD = 'm_thread';
/**
 * 夾層的示範材料。設定檔只寫了厚度，沒有密度，成品包就估不出它們的重量。
 *
 * 密度是這幾類材料常見的大約數值，**只供示範**，不是任何一種實際材料的規格，所以名稱裡寫明「示範值」。
 * 厚度不在這裡寫：夾層自己的厚度才是製成用的那一個，材料的厚度照抄它，兩邊不會不一樣。
 */
const INNER_MATERIALS = {
  'IN-002': { spec: 'strobel', id: 'm_strobel', class: 'nonwoven', name: '不織布中底布', density: 0.3 },
  'UR-001': {
    spec: 'toe_puff',
    id: 'm_toepuff',
    class: 'thermoplastic-sheet',
    name: '熱塑性片材（鞋頭硬襯）',
    density: 1.05,
  },
  'UR-003': {
    spec: 'heel_stiffener',
    id: 'm_counter',
    class: 'thermoplastic-sheet',
    name: '熱塑性片材（後跟硬襯）',
    density: 1.05,
  },
} as const;
/** 設定檔寫的是中文的做法；格式用代號。沒有列在設定檔裡的是車縫。 */
const isBonded = (part: string): boolean => /^part_(bumper|mud[lm]|side[lm]|reflect[lm])$/.test(part);

function build(): Shoe {
  const extras = json(join(source, 'runner.extras.json')) as Extras;
  const base = parseShoe(json(join(source, 'runner.shoe.json')));
  const other = extras.colorways.cw_b;
  const details: Record<string, unknown> = {};
  /** 每個配色方案裡每個細節的顏色。沒有列的用配色方案的車線顏色，或沒有顏色（孔）。 */
  const colors: Record<'cw_a' | 'cw_b', Record<string, { color: string }>> = { cw_a: {}, cw_b: {} };
  const paint = (id: string, a: string, b: string): void => {
    colors.cw_a[id] = { color: a };
    colors.cw_b[id] = { color: b };
  };
  const short = (part: string): string => part.replace('part_', '');

  const { thread, rows } = extras.stitching;
  const pitch = thread.length + thread.gap;
  for (const [part, list] of Object.entries(rows)) {
    list.forEach((row, index) => {
      const place = { part, ...(row.edges ? { edges: row.edges } : {}), inset: row.inset };
      if (row.style === 'emboss') {
        details[`d_${short(part)}e${String(index)}`] = { kind: 'emboss-line', ...place, width: row.width };
      } else if (row.style === 'bead') {
        const id = `d_${short(part)}b${String(index)}`;
        details[id] = { kind: 'bead', ...place, width: row.width };
        paint(id, (row as Row & { color: string }).color, other.stitching.rows[part]?.color ?? THREAD_COLOR);
      } else {
        details[`d_${short(part)}s${String(index)}`] = {
          kind: 'stitch',
          ...place,
          style: row.style,
          pitch,
          thread: THREAD,
        };
      }
    });
  }
  for (const spec of extras.patterns) {
    details[`d_${short(spec.part)}p`] = {
      kind: 'pattern',
      part: spec.part,
      motif: 'diamond',
      pitch: spec.pitch,
      angle: spec.angle,
      width: spec.width,
      margin: spec.keep_off,
      clear: spec.clear,
      frame: spec.frame,
    };
  }
  extras.tacks.at.forEach((spec, index) => {
    const id = `d_tack${String(index + 1)}`;
    details[id] = {
      kind: 'tack',
      part: spec.part,
      line: spec.line,
      t: spec.t,
      inset: spec.depth,
      length: spec.length ?? extras.tacks.length,
      width: extras.tacks.width,
      direction: 'across',
    };
    paint(id, extras.tacks.color, other.tacks.color);
  });
  for (const spec of extras.perforations) {
    if ('edge' in spec) {
      details[`d_${short(spec.part)}h`] = {
        kind: 'punch-row',
        part: spec.part,
        edges: [spec.edge],
        inset: spec.inset,
        step: spec.step,
        radii: spec.radius,
      };
    } else {
      // 設定檔寫「每隔多少、不含終點」，格式寫「一共幾排、含終點」
      const count = Math.round((spec.to - spec.from) / spec.step);
      details[`d_${short(spec.part)}h`] = {
        kind: 'perforation',
        part: spec.part,
        line: spec.line,
        from: spec.from,
        to: spec.from + spec.step * (count - 1),
        count,
        insets: spec.depths,
        radius: spec.radius,
      };
    }
  }
  for (const spec of extras.prints) {
    const id = `d_${short(spec.part)}i`;
    const [x0, y0, x1, y1] = spec.box;
    details[id] = {
      kind: 'print',
      part: spec.part,
      on: spec.side,
      box: [
        [x0, y0],
        [x1, y1],
      ],
      motif: 'halftone',
      pitch: spec.pitch,
      dots: spec.radius,
      margin: spec.keep_off,
    };
    paint(id, spec.color, other.prints.color);
  }
  // 鞋眼：設定檔的比例從上面往前量。鞋眼片的邊界在外側是從前往上走、在內側是從上往前走，
  // 所以兩側的比例差一個「1 減」；兩側都從最前面那一孔開始寫
  const fromTop = [...extras.eyelets.along].reverse();
  for (const [side, at] of [
    ['l', fromTop.map((along) => 1 - along)],
    ['m', fromTop],
  ] as const) {
    const id = `d_eyes${side}`;
    details[id] = {
      kind: 'eyelets',
      part: 'part_eyestay',
      edges: [1, 2, 3].map((index) => `e_gap${side}${String(index)}`),
      inset: extras.eyelets.inset,
      at,
      radius: extras.eyelets.radius,
    };
    paint(id, extras.eyelets.color, other.eyelets.color);
  }

  const parts = Object.fromEntries(
    Object.entries(base.parts).map(([id, part]) => {
      const pad = extras.padding[id];
      return [
        id,
        {
          ...part,
          ...(isBonded(id) ? { join: 'bonded' } : part.layer > 1 ? { join: 'stitched' } : {}),
          ...(pad ? { padding: { thickness: pad.peak, reach: pad.reach, density: pad.density } } : {}),
        },
      ];
    }),
  );
  const materials = {
    ...Object.fromEntries(
      Object.entries(base.materials).map(([id, material]) => [id, { ...material, ...extras.materials[id] }]),
    ),
    [THREAD]: { class: 'thread', name: thread.name, thickness: 2 * thread.radius },
    ...Object.fromEntries(
      Object.values(INNER_MATERIALS).map((material) => [
        material.id,
        {
          class: material.class,
          name: `${material.name}，密度為示範值`,
          thickness: extras.inner[material.spec].thickness,
          density: material.density,
        },
      ]),
    ),
  };
  const colorway = (id: 'cw_a' | 'cw_b', lace: { color: string; tip: string }): Record<string, unknown> => ({
    ...base.colorways[id],
    details: colors[id],
    sole: painted({ ...extras.sole.colors, ...(id === 'cw_b' ? other.sole.colors : {}) }),
    thread: { color: THREAD_COLOR },
    lace: { color: lace.color },
    laceTip: { color: lace.tip },
  });
  // 鞋底套件有自己的層；設定檔裡還寫了抗扭片的顏色，示範套件沒有那一層，不帶過來
  const sole = parseSole(json(soleFile));
  const painted = (colorsOf: Record<string, string>): Record<string, { color: string | undefined }> =>
    Object.fromEntries(Object.keys(sole.layers).map((layer) => [layer, { color: colorsOf[layer] }]));
  const hardware = (spec: Record<string, unknown>): Record<string, unknown> =>
    Object.fromEntries(Object.entries(spec).filter(([key]) => key !== 'code'));

  return parseShoe({
    ...base,
    id: 'shoe_runner',
    name: '範例：公路慢跑鞋',
    sole: {
      id: sole.id,
      hash: `sha256:${createHash('sha256').update(readFileSync(soleFile)).digest('hex')}`,
    },
    catalog: { version: catalogFile('catalog').version },
    parts,
    details,
    inner: Object.fromEntries(
      Object.entries(INNER_MATERIALS).map(([code, material]) => [
        code,
        { ...hardware(extras.inner[material.spec]), material: material.id },
      ]),
    ),
    lace: { width: extras.lace.width, thickness: extras.lace.thick, bow: extras.lace.bow },
    colorways: { cw_a: colorway('cw_a', extras.lace), cw_b: colorway('cw_b', other.lace) },
    materials,
  });
}

function catalogFile(name: string): { version: string } {
  return json(join(root, 'data', 'catalog', `${name}.json`)) as { version: string };
}

const shoe = build();
const catalog = createCatalog({
  manifest: catalogFile('catalog'),
  components: catalogFile('components'),
  materialClasses: catalogFile('material-classes'),
  legacyAliases: catalogFile('legacy-aliases'),
  categories: catalogFile('categories'),
  library: catalogFile('library'),
});
const problems = diagnose(shoe, { catalog });
if (problems.length > 0) {
  // 範例要乾乾淨淨：使用者拿它當起點，一打開就有警告會以為是自己弄壞的
  for (const problem of problems) console.error(describeDiagnostic(problem));
  process.exit(1);
}
const text = serializeShoe(shoe);
if (process.argv.includes('--check')) {
  if (existsSync(output) && readFileSync(output, 'utf8') === text) {
    console.log('data/examples/ 是最新的');
  } else {
    console.error('data/examples/runner.shoe.json 和它的來源不一致，請執行 npm run example 重新產生。');
    process.exitCode = 1;
  }
} else {
  mkdirSync(dirname(output), { recursive: true });
  writeFileSync(output, text);
  console.log(`已產生 data/examples/runner.shoe.json（${String(Object.keys(shoe.details).length)} 個細節）`);
}
