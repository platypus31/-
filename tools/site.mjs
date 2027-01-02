// 要部署的網站裡放什麼，以及怎麼確認它是完整的。
//
// 網站現在只有一頁「設計師試看頁」：頁面的原始檔在 spikes/preview/，它展示的圖是技術驗證十的產出
// （spikes/s10_realism/）。舊版程式不上架（決策紀錄 0025）。
//
// 打包（tools/build-site.mjs）、檢查（tools/check-site.mjs）與測試（tools/tests/site.test.ts）用的都是
// 這裡的兩個函式，所以「網站裡有什麼、什麼不可以有」只寫在這一個地方。
// 只用 Node 內建的模組：託管服務打包時不一定裝了專案的套件。
import { copyFileSync, existsSync, mkdirSync, readdirSync, readFileSync, statSync } from 'node:fs';
import { extname, join, posix, relative, sep } from 'node:path';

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
 */
export function assembleSite(root, target) {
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
}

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
 * 6. 沒有電子郵件地址（頁面上不放任何人的聯絡方式）。
 *
 * @param {string} dir 網站的資料夾
 * @returns {string[]}
 */
export function checkSite(dir) {
  if (!existsSync(join(dir, 'index.html'))) return [`${dir} 裡沒有 index.html`];
  const files = listFiles(dir);
  const present = new Set(files);
  /** @type {string[]} */
  const problems = [];

  /** @type {Map<string, string>} */
  const texts = new Map();
  for (const file of files) {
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
  const used = new Set(['index.html']);
  const queue = ['index.html'];
  for (let file = queue.shift(); file !== undefined; file = queue.shift()) {
    const text = texts.get(file);
    const type = extname(file).toLowerCase();
    if (text === undefined || (type !== '.html' && type !== '.css')) continue;
    for (const reference of referencesIn(file, text)) {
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
  for (const file of files) {
    if (!used.has(file)) problems.push(`${file}：沒有被首頁引用到，不該放進網站`);
  }

  const page = texts.get('index.html') ?? '';
  if (!/<meta\s+name="robots"\s+content="[^"]*noindex[^"]*"/i.test(page)) {
    problems.push('index.html：少了 <meta name="robots" content="noindex">');
  }
  for (const image of page.match(/<img\b[^>]*>/gi) ?? []) {
    const source = /\ssrc="([^"]*)"/.exec(image)?.[1] ?? image;
    if (!/\sloading="lazy"/.test(image)) problems.push(`index.html：${source} 這張圖沒有 loading="lazy"`);
    if (!/\salt="[^"]+"/.test(image)) problems.push(`index.html：${source} 這張圖沒有替代文字（alt）`);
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
