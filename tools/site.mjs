// 要部署的網站裡放什麼，以及怎麼確認它是完整的。
//
// 網站有兩頁：根目錄是「設計師試看頁」，原始檔在 spikes/preview/，它展示的圖是技術驗證十的產出
// （spikes/s10_realism/）；making/ 是「製成初稿」，原始檔在 apps/making/，連同在瀏覽器裡跑製成核心要的
// 第三方檔案（決策紀錄 0035）。舊版程式不上架（決策紀錄 0025）。
//
// 打包（tools/build-site.mjs）、檢查（tools/check-site.mjs）與測試（tools/tests/site.test.ts）用的都是
// 這裡的兩個函式，所以「網站裡有什麼、什麼不可以有」只寫在這一個地方。
// 只用 Node 內建的模組：託管服務打包時不一定裝了專案的套件。
import { copyFileSync, existsSync, mkdirSync, readdirSync, readFileSync, statSync } from 'node:fs';
import { extname, join, posix, relative, sep } from 'node:path';
import { assembleMaking, CORE_FOLDERS, PAGE, pageHeaders, VENDOR } from './making.mjs';
import { readManifest, sha256, siteRuntimeFiles } from './runtime.mjs';
import { readZip } from './zip.mjs';

/** 試看頁自己的檔案，在 spikes/preview/，放在網站的根目錄 */
export const PAGE_FILES = ['index.html', 'preview.css', 'preview.js'];

/** 試看頁用到的圖與資料，在 spikes/s10_realism/，放在網站的 assets/ */
export const ASSET_FILES = [
  'sheet.svg',
  'sheet.png',
  'sheet-cw.png',
  'render-hero.jpg',
  'render-hero-b.jpg',
  'render-hero-cw.jpg',
  'render-medial.jpg',
  'render-top.jpg',
  'render-bottom.jpg',
  'render-exploded.jpg',
  'teardown.jpg',
  'teardown.json',
  'materials.jpg',
  'swap.png',
];

/**
 * 把網站組到 target。target 原本有什麼由呼叫的人決定（打包時會先清空）。
 *
 * @param {string} root 專案的根目錄
 * @param {string} target 網站要放的資料夾
 * @param {{ manifest?: import('./runtime.mjs').RuntimeManifest, cache?: string }} [runtime] 第三方檔案的清單與快取；
 *   不給就用版本庫裡的清單與平常的快取
 */
export function assembleSite(root, target, { manifest = readManifest(), cache } = {}) {
  const copies = [
    ...PAGE_FILES.map((name) => ({ from: join(root, 'spikes', 'preview', name), to: join(target, name) })),
    ...ASSET_FILES.map((name) => ({
      from: join(root, 'spikes', 's10_realism', name),
      to: join(target, 'assets', name),
    })),
  ];
  const missing = copies.filter(({ from }) => !existsSync(from)).map(({ from }) => relative(root, from));
  if (missing.length > 0) throw new Error(`組不出網站，找不到這些來源檔：${missing.join('、')}`);
  mkdirSync(join(target, 'assets'), { recursive: true });
  for (const { from, to } of copies) copyFileSync(from, to);
  assembleMaking(root, target, { manifest, cache });
}

/** 託管服務的上限（docs/DEPLOY.md）：單一檔案 25 MiB、免費方案 20,000 個檔 */
const LARGEST_FILE = 25 * 1024 * 1024;
const MOST_FILES = 20_000;
/** 託管服務讀的回應標頭設定，不是給瀏覽器的檔 */
const HEADERS = '_headers';
const CORE_NAME = new RegExp(`^${PAGE}/core-([0-9a-f]{12})\\.zip$`);

/** 會被當成文字讀進來檢查的檔 */
const TEXT_TYPES = new Set(['.html', '.css', '.js', '.json', '.svg']);
const IMAGE_TYPES = new Set(['.png', '.jpg']);

/** 舊版打包出來的檔名（legacy/vite.config.js） */
const LEGACY_FILE_NAMES = new Set(['製鞋匠.html', 'artifact.html']);

/**
 * 舊版程式的特徵。舊版不上架，尤其是它內建的那份材料清單（legacy/data/company.json），
 * 所以網站裡只要出現這些字樣就擋下來。舊版已經凍結，這些字樣不會再變。
 *
 * @type {readonly { what: string, pattern: RegExp }[]}
 */
const LEGACY_MARKS = [
  { what: '舊版程式的介面（它的元件代號）', pattern: /\b(?:cat-perf|v3-lab|data-q27)\b/ },
  {
    what: '舊版的材料清單（它的欄位名稱）',
    pattern: /\b(?:cname|vendor)["'`]?\s*:|\bmats["'`]?\s*:\s*\[/,
  },
];

/** 任何帶協定的網址，例如 https: 開頭的。頁面要能離線用，也不該讓看的人的瀏覽器連到別的地方 */
const ABSOLUTE_URL = /\b[a-z][a-z0-9+.-]*:\/\/[^\s"'`<>)]+/gi;
/** 省略協定的寫法（兩條斜線開頭），放在引號、括號或等號後面 */
const SCHEMELESS_URL = /["'`(=]\s*\/\/[a-z0-9][^\s"'`<>)]*/gi;
const HAS_SCHEME = /^[a-z][a-z0-9+.-]*:/i;
const EMAIL = /[\w.+-]+@[\w-]+(?:\.[\w-]+)+/;

/**
 * @param {string} dir
 * @returns {string[]} 資料夾裡所有的檔，寫成相對路徑，一律用 / 分隔
 */
function listFiles(dir) {
  return readdirSync(dir, { recursive: true, withFileTypes: true })
    .filter((entry) => entry.isFile())
    .map((entry) => relative(dir, join(entry.parentPath, entry.name)).split(sep).join('/'))
    .sort();
}

/**
 * @param {string} text
 * @param {RegExp} pattern 要有 g 旗標；每個比對結果取第一個有內容的群組
 * @returns {string[]}
 */
function captures(text, pattern) {
  return Array.from(
    text.matchAll(pattern),
    (match) => match.slice(1).find((group) => group !== undefined) ?? '',
  );
}

/**
 * 一個 HTML 或 CSS 檔引用了哪些別的檔。
 *
 * @param {string} file
 * @param {string} text
 * @returns {string[]}
 */
function referencesIn(file, text) {
  // 樣式裡的 url(…) 與 @import；HTML 裡的 <style> 與 style 屬性也可能寫
  const found = [
    ...captures(text, /url\(\s*(?:"([^"]*)"|'([^']*)'|([^)\s]*))\s*\)/gi),
    ...captures(text, /@import\s+(?:"([^"]*)"|'([^']*)')/gi),
  ];
  if (extname(file) === '.html') {
    found.push(
      ...captures(text, /\s(?:src|href|poster|action|data)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))/gi),
    );
    // srcset 是「網址 加上寬度或倍率」用逗號隔開的清單
    for (const list of captures(text, /\ssrcset\s*=\s*(?:"([^"]*)"|'([^']*)')/gi)) {
      found.push(...list.split(',').map((item) => item.trim().split(/\s+/)[0] ?? ''));
    }
  }
  return found.map((reference) => reference.trim()).filter((reference) => reference !== '');
}

/**
 * 腳本引用了哪些別的檔：import 與「相對於這個腳本的網址」。`three` 這種名稱由頁面的 importmap 對到檔案，
 * 另外檢查。
 *
 * @param {string} text
 */
function scriptReferences(text) {
  return [
    ...captures(text, /\b(?:from|import)\s*\(?\s*['"](\.[^'"]*)['"]/g),
    ...captures(text, /new URL\(\s*['"]([^'"]+)['"]\s*,\s*import\.meta\.url/g),
  ].filter((reference) => !reference.endsWith('/'));
}

/** @param {string} page 一頁的 importmap 對到哪些檔（結尾是斜線的是整個資料夾） */
function importMapTargets(page) {
  const inline = /<script type="importmap">([\s\S]*?)<\/script>/.exec(page)?.[1];
  if (inline === undefined) return [];
  /** @type {{ imports?: Record<string, string> }} */
  const map = JSON.parse(inline);
  return Object.values(map.imports ?? {});
}

/**
 * 第三方檔案照清單核對：每一個都在、指紋都對、沒有多出來的。它們的內容不是我們寫的，裡面本來就有網址（說明、
 * 授權、命名空間），所以不掃內容；能放過這一關的只有清單上的那幾個檔、那一份內容。
 *
 * @param {string} dir
 * @param {ReadonlySet<string>} present
 * @param {import('./runtime.mjs').RuntimeManifest} manifest
 */
function vendorProblems(dir, present, manifest) {
  const wanted = new Map(siteRuntimeFiles(manifest).map((file) => [VENDOR + file.path, file]));
  const problems = [];
  for (const [path, file] of wanted) {
    if (!present.has(path)) problems.push(`${path}：清單上的第三方檔案不在網站裡`);
    else if (sha256(readFileSync(join(dir, path))) !== file.sha256) {
      problems.push(`${path}：指紋和清單（apps/making/runtime.json）不同`);
    }
  }
  for (const path of present) {
    if (path.startsWith(VENDOR) && !wanted.has(path)) problems.push(`${path}：不在第三方檔案的清單上`);
  }
  return problems;
}

const UTF8 = new TextDecoder('utf-8', { fatal: true });

/**
 * 一個檔的文字；二進位檔回傳 null。
 *
 * 認欄位名稱與電子郵件的規則只看文字檔。二進位檔（字型的字形資料、網格）裡幾個位元組湊巧排成
 * a@b.c 的樣子並不少見，那不是誰的聯絡方式；報出來只會讓人學會不理這項檢查。
 * 看的是內容，不是副檔名：有 NUL、或不是合法的 UTF-8 才算二進位，文字檔改個檔名躲不掉。
 *
 * @param {Uint8Array} data
 * @returns {string | null}
 */
function textOf(data) {
  if (data.includes(0)) return null;
  try {
    return UTF8.decode(data);
  } catch {
    return null;
  }
}

/**
 * 製成核心的那一包：檔名的指紋對得上內容，只有該帶的資料夾，沒有舊版的東西。
 * 「只有該帶的資料夾」每個檔都看；認內容的兩條規則只看文字檔，原因見 textOf。
 *
 * @param {string} name 檔名裡的指紋
 * @param {Buffer} data
 */
function coreProblems(name, data) {
  const problems = sha256(data).startsWith(name) ? [] : ['檔名的指紋和內容不同'];
  for (const entry of readZip(data)) {
    if (!CORE_FOLDERS.some((folder) => entry.name.startsWith(`${folder}/`))) {
      problems.push(`裡面有不該帶的 ${entry.name}`);
    }
    const text = textOf(entry.data);
    if (text === null) continue;
    // 格式定義列的是欄位的名稱（素材包也有叫 vendor 的欄位），不是資料，認欄位名稱的規則在那裡不適用
    for (const { what, pattern } of entry.name.startsWith('schema/') ? [] : LEGACY_MARKS) {
      if (pattern.test(text)) problems.push(`裡面的 ${entry.name} 有${what}，舊版不上架`);
    }
    if (EMAIL.test(text)) problems.push(`裡面的 ${entry.name} 有電子郵件地址`);
  }
  return problems;
}

/**
 * 向量圖裡會讓瀏覽器去抓別的檔、或執行程式的寫法。命名空間與 DOCTYPE 的宣告、說明用的
 * <metadata> 雖然長得像網址，瀏覽器不會去抓，所以不算。
 *
 * @param {string} text
 * @returns {string[]}
 */
function svgProblems(text) {
  const problems = [];
  const links = captures(text, /\s(?:xlink:href|href|src)\s*=\s*(?:"([^"]*)"|'([^']*)')/gi);
  const urls = captures(text, /url\(\s*(?:"([^"]*)"|'([^']*)'|([^)\s]*))\s*\)/gi);
  const outside = [...links, ...urls].filter((reference) => !reference.startsWith('#'));
  if (outside.length > 0) problems.push(`引用了自己以外的東西：${outside.slice(0, 3).join('、')}`);
  if (/@import/i.test(text)) problems.push('用了 @import');
  if (/<(?:script|foreignObject|iframe)\b/i.test(text)) problems.push('內含程式或內嵌的網頁');
  return problems;
}

/**
 * 檢查一個組好的網站。回傳問題的清單；空的就是沒有問題。
 *
 * 檢查的是：
 * 1. 首頁在，而且請搜尋引擎不要收錄；每張圖都延後載入、都有替代文字。
 * 2. 頁面、樣式、腳本不引用任何外部網址，所以離線可以用，看的人的瀏覽器也不會連到別的地方。
 * 3. 引用的每一個檔都在網站裡，而且用相對路徑（直接用檔案開也找得到）。
 * 4. 網站裡沒有用不到的檔。沒被首頁引用的東西一律不上架，這樣不會不小心多放。
 * 5. 沒有舊版程式，也沒有它的材料清單。
 * 6. 沒有電子郵件地址（頁面上不放任何人的聯絡方式）。製成核心那一包裡的二進位檔不看這一條，原因見 textOf。
 * 7. 第三方檔案（making/vendor/）就是清單上的那幾個，逐檔核對指紋。自己寫的檔照上面全部檢查，不放寬。
 * 8. 製成核心的那一包只有該帶的東西；回應標頭和頁面對得上；檔案大小與數量在託管服務的上限內。
 *
 * @param {string} dir 網站的資料夾
 * @param {{ manifest?: import('./runtime.mjs').RuntimeManifest }} [options] 第三方檔案的清單，不給就用版本庫裡的
 * @returns {string[]}
 */
export function checkSite(dir, { manifest = readManifest() } = {}) {
  if (!existsSync(join(dir, 'index.html'))) return [`${dir} 裡沒有 index.html`];
  const files = listFiles(dir);
  const present = new Set(files);
  /** @type {string[]} */
  const problems = vendorProblems(dir, present, manifest);
  if (files.length > MOST_FILES) problems.push(`網站有 ${String(files.length)} 個檔，超過託管服務的上限`);
  for (const { file, bytes } of siteFiles(dir)) {
    if (bytes > LARGEST_FILE) problems.push(`${file}：${(bytes / 1e6).toFixed(1)} MB，超過單一檔案的上限`);
  }

  /** @type {Map<string, string>} */
  const texts = new Map();
  /** 不必從頁面引用也該在網站裡的檔 @type {Set<string>} */
  const used = new Set(['index.html', HEADERS]);
  for (const file of files) {
    if (file.startsWith(VENDOR)) {
      used.add(file);
      continue;
    }
    const core = CORE_NAME.exec(file)?.[1];
    if (core !== undefined) {
      problems.push(...coreProblems(core, readFileSync(join(dir, file))).map((each) => `${file}：${each}`));
      continue;
    }
    if (file === HEADERS) continue;
    const type = extname(file).toLowerCase();
    if (LEGACY_FILE_NAMES.has(posix.basename(file)))
      problems.push(`${file}：這是舊版程式打包出來的檔名，舊版不上架`);
    if (TEXT_TYPES.has(type)) texts.set(file, readFileSync(join(dir, file), 'utf8'));
    else if (!IMAGE_TYPES.has(type)) problems.push(`${file}：網站裡不該有這一種檔`);
  }

  for (const [file, text] of texts) {
    const type = extname(file).toLowerCase();
    for (const { what, pattern } of LEGACY_MARKS) {
      if (pattern.test(text)) problems.push(`${file}：內容裡有${what}，舊版不上架`);
    }
    if (type === '.svg') {
      problems.push(...svgProblems(text).map((problem) => `${file}：${problem}`));
      continue;
    }
    const urls = [...(text.match(ABSOLUTE_URL) ?? []), ...(text.match(SCHEMELESS_URL) ?? [])];
    if (urls.length > 0) problems.push(`${file}：引用了外部網址：${urls.slice(0, 3).join('、')}`);
    if (type !== '.json' && EMAIL.test(text)) problems.push(`${file}：內容裡有電子郵件地址`);
  }

  // 從首頁開始，一路找出被引用到的檔
  const queue = ['index.html'];
  for (let file = queue.shift(); file !== undefined; file = queue.shift()) {
    const text = texts.get(file);
    const type = extname(file).toLowerCase();
    if (text === undefined || !['.html', '.css', '.js'].includes(type)) continue;
    const references = type === '.js' ? scriptReferences(text) : referencesIn(file, text);
    for (const target of type === '.html' ? importMapTargets(text) : []) {
      const path = posix.normalize(posix.join(posix.dirname(file), target));
      const found = path.endsWith('/') ? files.some((each) => each.startsWith(path)) : present.has(path);
      if (!found) problems.push(`${file}：importmap 指到的 ${target} 不在網站裡`);
    }
    for (const reference of references) {
      if (reference.startsWith('#')) continue;
      if (HAS_SCHEME.test(reference) || reference.startsWith('//')) {
        // 兩條斜線的網址上面已經列過了；這裡補上沒有斜線的那幾種（mailto:、data:、javascript: 之類）
        if (!/^(?:[a-z][a-z0-9+.-]*:)?\/\//i.test(reference)) {
          problems.push(`${file}：引用了帶協定的網址：${reference}`);
        }
        continue;
      }
      if (reference.startsWith('/')) {
        problems.push(
          `${file}：${reference} 是從網站根目錄算起的路徑，直接用檔案開的時候會找不到，請用相對路徑`,
        );
        continue;
      }
      const path = reference.replace(/[?#].*$/, '');
      const target = posix.normalize(posix.join(posix.dirname(file), path));
      if (target === '..' || target.startsWith('../')) {
        problems.push(`${file}：${reference} 指到網站的資料夾外面`);
      } else if (!present.has(target)) {
        problems.push(`${file}：引用的 ${reference} 不在網站裡`);
      } else if (!used.has(target)) {
        used.add(target);
        queue.push(target);
      }
    }
  }
  // 背景執行緒照 files.json 下載，所以它列的每一個檔也算被用到；列錯了，頁面會卡在載入
  const list = `${PAGE}/files.json`;
  if (used.has(list)) {
    /** @type {{ files: import('../apps/making/src/download.js').SiteFile[] }} */
    const listed = JSON.parse(texts.get(list) ?? '{"files":[]}');
    for (const { path, bytes, sha256: wanted } of listed.files) {
      const target = `${PAGE}/${path}`;
      used.add(target);
      if (!present.has(target)) {
        problems.push(`${list}：列的 ${path} 不在網站裡`);
        continue;
      }
      const data = readFileSync(join(dir, target));
      if (data.length !== bytes || sha256(data) !== wanted)
        problems.push(`${list}：${path} 的大小或指紋不對`);
    }
  }
  for (const file of files) {
    if (!used.has(file)) problems.push(`${file}：沒有被首頁引用到，不該放進網站`);
  }

  const making = texts.get(`${PAGE}/index.html`);
  const headers = present.has(HEADERS) ? readFileSync(join(dir, HEADERS), 'utf8') : '';
  if (making !== undefined && headers !== pageHeaders(making)) {
    problems.push(`${HEADERS}：和 ${PAGE}/index.html 對不上，瀏覽器會擋下這一頁的程式或少了保護`);
  }
  for (const [file, page] of texts) {
    if (extname(file).toLowerCase() !== '.html') continue;
    if (!/<meta\s+name="robots"\s+content="[^"]*noindex[^"]*"/i.test(page)) {
      problems.push(`${file}：少了 <meta name="robots" content="noindex">`);
    }
    for (const image of page.match(/<img\b[^>]*>/gi) ?? []) {
      const source = /\ssrc="([^"]*)"/.exec(image)?.[1] ?? image;
      if (!/\sloading="lazy"/.test(image)) problems.push(`${file}：${source} 這張圖沒有 loading="lazy"`);
      if (!/\salt="[^"]+"/.test(image)) problems.push(`${file}：${source} 這張圖沒有替代文字（alt）`);
    }
  }
  // 同一個檔被引用好幾次（例如圖與包著它的連結）時，同一個問題只列一次
  return Array.from(new Set(problems));
}

/**
 * @param {string} dir
 * @returns {{ file: string, bytes: number }[]} 網站裡每一個檔與它的大小
 */
export function siteFiles(dir) {
  return listFiles(dir).map((file) => ({ file, bytes: statSync(join(dir, file)).size }));
}
