// 一個指令跑完專案的檢查：npm run check
//
// 檢查的清單只寫在這裡。CI（.github/workflows/ci.yml）也是呼叫這支工具，
// 所以本機跑的和 CI 跑的是同一份，不會一邊加了另一邊忘記。
//
// 用法：npm run check                 跑預設的幾組（new、python、browser、legacy、site）
//       npm run check -- new python   只跑指定的組
//       npm run check -- --list       列出每一組有哪些檢查
//
// 一項沒過不會停下來，全部跑完後列出結果；有任何一項沒過就以 1 結束。
import { spawnSync } from 'node:child_process';
import { dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = dirname(dirname(fileURLToPath(import.meta.url)));
const legacy = ['--workspace', '@shoemaker/legacy'];
const exampleShoes = ['minimal', 'toe-cap'].map((name) => `fixtures/shoe/valid/${name}.shoe.json`);
const demoLast = 'data/lasts/demo-a';
const runnerLast = 'data/lasts/demo-c';
const lastPackages = ['fixtures/lasts/fixture', demoLast, 'data/lasts/demo-b', runnerLast];
const solePackages = ['fixtures/soles/box', 'data/soles/demo-c-road'];
const demoShoe = 'spikes/s2_last_charts/example.shoe.json';
// 範例設計檔與它的來源（技術驗證十的兩份設計檔）畫在慢跑鞋型的示範鞋楦上。
// 算圖不在 CI 裡，但設計檔本身要一直通過檢查
const runnerShoes = [
  'data/examples/runner.shoe.json',
  ...['runner', 'runner-b'].map((name) => `spikes/s10_realism/${name}.shoe.json`),
];

/**
 * @typedef {object} Group
 * @property {string} about 這一組檢查什麼
 * @property {boolean} [optional] 不在預設的清單裡，要指名才跑
 * @property {readonly (readonly [title: string, command: string, ...args: string[]])[]} steps 每一項：[名稱, 指令, ...參數]
 */

/** @type {Readonly<Record<string, Group>>} */
const GROUPS = {
  new: {
    about: '新架構的 TypeScript：apps/、packages/、tools/',
    steps: [
      ['排版', 'npm', 'run', 'format:check'],
      ['程式碼檢查（含依賴方向）', 'npm', 'run', 'lint'],
      ['型別檢查', 'npm', 'run', 'typecheck'],
      ['測試', 'npm', 'test'],
      ['格式定義沒有漂移', 'npm', 'run', 'schema:check'],
      ['範例設計檔和它的來源一致', 'npm', 'run', 'example:check'],
      ['決策紀錄的清單是最新的', 'npm', 'run', 'adr:check'],
    ],
  },
  python: {
    about: '製成核心：python/，以及零件與材料目錄',
    steps: [
      ['環境與鎖定檔一致', 'uv', 'sync', '--locked'],
      ['程式碼檢查', 'uv', 'run', 'ruff', 'check'],
      ['排版', 'uv', 'run', 'ruff', 'format', '--check'],
      ['型別檢查', 'uv', 'run', 'mypy'],
      ['核心的匯入規則（不載入 Blender、不引用 spikes）', 'uv', 'run', 'lint-imports'],
      ['測試', 'uv', 'run', 'pytest', '-q'],
      ['網頁要帶的套件和核心的依賴一致', 'uv', 'run', 'python', 'tools/pin_runtime.py', '--check'],
      ['目錄資料', 'uv', 'run', 'shoemaker', 'catalog', 'check'],
      ['目錄審核清單是最新的', 'uv', 'run', 'shoemaker', 'catalog', 'review', '--check'],
      ['起始素材包', 'uv', 'run', 'shoemaker', 'library', 'check', 'data/library/starter'],
      ['素材庫總覽是最新的', 'uv', 'run', 'shoemaker', 'library', 'overview', '--check'],
      ['曲線的標準答案是最新的', 'uv', 'run', 'python', 'fixtures/curves/make_reference.py', '--check'],
      ['範例設計檔', 'uv', 'run', 'shoemaker', 'shoe', 'check', ...exampleShoes],
      ['鞋楦套件', 'uv', 'run', 'shoemaker', 'last', 'check', ...lastPackages],
      ['鞋底套件', 'uv', 'run', 'shoemaker', 'sole', 'check', ...solePackages],
      ['示範設計檔綁定示範鞋楦', 'uv', 'run', 'shoemaker', 'shoe', 'check', '--last', demoLast, demoShoe],
      [
        '慢跑鞋的設計檔綁定慢跑鞋型鞋楦',
        'uv',
        'run',
        'shoemaker',
        'shoe',
        'check',
        '--last',
        runnerLast,
        ...runnerShoes,
      ],
    ],
  },
  browser: {
    about:
      '製成核心在瀏覽器的 Python（Pyodide）裡：網頁上算得出來，而且和本機一樣（第一次要下載，見 CONTRIBUTING.md）',
    steps: [
      ['第三方檔案在快取裡、指紋都對', 'node', 'tools/runtime.mjs', '--tests'],
      ['範例的成品包和本機的一致（門檻 1e-6 公釐）', 'node', 'tools/core-in-browser.mjs', 'pack'],
      ['核心的測試', 'node', 'tools/core-in-browser.mjs', 'tests'],
    ],
  },
  legacy: {
    about: '舊版程式：legacy/（已凍結，只確認沒被弄壞）',
    steps: [
      ['程式碼檢查', 'npm', 'run', 'lint', ...legacy],
      ['排版', 'npm', 'run', 'format:check', ...legacy],
      ['測試', 'npm', 'test', ...legacy],
      ['資料檢查', 'python3', 'legacy/tests/check_data.py'],
      // 舊版不上架之後，打包網站不再順便打包它；能不能打包改在這裡確認，smoke 也用這裡的產出
      ['打包', 'npm', 'run', 'build', ...legacy],
    ],
  },
  site: {
    about: '要部署的網站：dist/（設計師試看頁與製成初稿）',
    steps: [
      ['打包', 'npm', 'run', 'build'],
      ['不引用外部網址、第三方檔案的指紋都對、沒有舊版的內容', 'node', 'tools/check-site.mjs'],
      ['品牌名掃描', 'python3', 'tools/brand_scan.py', '--require-dist'],
    ],
  },
  blender: {
    about:
      'Blender 那一層：blender/（會安裝 Blender 的 Python 模組，約 400 MB；每一項都帶 --group blender，因為別組的檢查會把它移除）',
    optional: true,
    steps: [
      // 先確認模組載入得了：要 Blender 的測試在載入不了時是跳過，不是失敗
      ['Blender 的模組裝得起來、載入得了', 'uv', 'run', '--group', 'blender', 'python', '-c', 'import bpy'],
      ['測試（含算圖與存檔）', 'uv', 'run', '--group', 'blender', 'pytest', '-q', 'blender/tests'],
    ],
  },
  smoke: {
    about: '用瀏覽器實際操作打包好的舊版程式（要先跑 legacy 把它打包出來，並安裝 Python 的 playwright）',
    optional: true,
    steps: [['端到端測試', 'python3', 'legacy/tests/smoke.py']],
  },
};

const args = process.argv.slice(2);
if (args.includes('--list')) {
  for (const [name, group] of Object.entries(GROUPS)) {
    console.log(`${name}${group.optional ? '（要指名才跑）' : ''}：${group.about}`);
    for (const [title, ...command] of group.steps) console.log(`  ${title}  ${command.join(' ')}`);
  }
  process.exit(0);
}

const unknown = args.filter((name) => !Object.hasOwn(GROUPS, name));
if (unknown.length > 0) {
  console.error(`沒有這一組檢查：${unknown.join('、')}。可以用的有：${Object.keys(GROUPS).join('、')}`);
  process.exit(2);
}
const selected = args.length > 0 ? args : Object.keys(GROUPS).filter((name) => !GROUPS[name]?.optional);
const inCi = process.env.GITHUB_ACTIONS === 'true';

/** @type {{ label: string, ok: boolean, seconds: number, note: string }[]} */
const results = [];
for (const name of selected) {
  for (const [title, command, ...commandArgs] of GROUPS[name]?.steps ?? []) {
    const label = `${name}：${title}`;
    console.log(inCi ? `::group::${label}` : `\n── ${label}  ${[command, ...commandArgs].join(' ')}`);
    const started = performance.now();
    // Windows 上 npm 是批次檔，要透過命令列殼層才找得到
    const run = spawnSync(command, commandArgs, {
      cwd: root,
      stdio: 'inherit',
      shell: process.platform === 'win32',
    });
    const seconds = (performance.now() - started) / 1000;
    if (inCi) console.log('::endgroup::');
    const missing = run.error && 'code' in run.error && run.error.code === 'ENOENT';
    const note = missing
      ? `找不到 ${command} 這個指令，安裝方式見 CONTRIBUTING.md`
      : (run.error?.message ?? '');
    if (note) console.error(note);
    results.push({ label, ok: run.status === 0, seconds, note });
  }
}

const failed = results.filter((result) => !result.ok);
console.log('\n結果');
for (const { label, ok, seconds, note } of results) {
  console.log(`  ${ok ? '通過' : '沒過'}  ${label}（${seconds.toFixed(1)} 秒）${note ? `  ${note}` : ''}`);
}
console.log(
  failed.length === 0
    ? `\n${String(results.length)} 項檢查全部通過。`
    : `\n${String(results.length)} 項檢查裡有 ${String(failed.length)} 項沒過：${failed.map((result) => result.label).join('、')}`,
);
process.exit(failed.length === 0 ? 0 : 1);
