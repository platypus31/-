import { appendFileSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { afterEach, describe, expect, test } from 'vitest';
import { ASSET_FILES, PAGE_FILES, assembleSite, checkSite, siteFiles } from '../site.mjs';

// 要部署的網站只有一頁設計師試看頁。這裡從原始檔組一份到暫存資料夾來檢查，不依賴 dist/，
// 所以沒打包也跑得了；打包出來的 dist/ 由 npm run check 的 site 那一組用同一個 checkSite 再查一次。
const root = dirname(dirname(dirname(fileURLToPath(import.meta.url))));

const made: string[] = [];
afterEach(() => {
  for (const dir of made.splice(0)) rmSync(dir, { recursive: true, force: true });
});

function assembled(): string {
  const dir = mkdtempSync(join(tmpdir(), 'site-test-'));
  made.push(dir);
  assembleSite(root, dir);
  return dir;
}

function edit(file: string, change: (text: string) => string): void {
  writeFileSync(file, change(readFileSync(file, 'utf8')));
}

describe('要部署的網站', () => {
  test('從原始檔組出來的網站沒有問題', () => {
    expect(checkSite(assembled())).toEqual([]);
  });

  test('只有試看頁自己的檔與它用到的圖，首頁在根目錄', () => {
    const files = siteFiles(assembled()).map(({ file }) => file);
    expect(files).toContain('index.html');
    expect(files.sort()).toEqual([...PAGE_FILES, ...ASSET_FILES.map((name) => `assets/${name}`)].sort());
  });

  test('來源檔不見了，組的時候就報錯，不會組出缺圖的網站', () => {
    const emptyRoot = mkdtempSync(join(tmpdir(), 'site-test-'));
    made.push(emptyRoot);
    expect(() => {
      assembleSite(emptyRoot, join(emptyRoot, 'out'));
    }).toThrow(/找不到這些來源檔/);
  });
});

describe('弄壞就會被擋下', () => {
  test('沒有首頁', () => {
    const dir = assembled();
    rmSync(join(dir, 'index.html'));
    expect(checkSite(dir).join('\n')).toMatch(/沒有 index\.html/);
  });

  test('少一張圖', () => {
    const dir = assembled();
    rmSync(join(dir, 'assets', 'render-top.jpg'));
    expect(checkSite(dir).join('\n')).toMatch(/引用的 assets\/render-top\.jpg 不在網站裡/);
  });

  test.each([
    ['頁面', 'index.html', '<img src="https://example.com/a.png" alt="外面的圖" loading="lazy" />'],
    ['頁面（省略協定的寫法）', 'index.html', '<script src="//example.com/a.js"></script>'],
    ['樣式', 'preview.css', '@import url("https://example.com/font.css");'],
    ['腳本', 'preview.js', 'void fetch("https://example.com/collect");'],
  ])('%s引用了外部網址', (_where, file, addition) => {
    const dir = assembled();
    appendFileSync(join(dir, file), `\n${addition}\n`);
    expect(checkSite(dir).join('\n')).toMatch(new RegExp(`${file.replace('.', '\\.')}：引用了外部網址`));
  });

  test('用了從網站根目錄算起的路徑（直接用檔案開會找不到）', () => {
    const dir = assembled();
    edit(join(dir, 'index.html'), (text) => text.replace('href="preview.css"', 'href="/preview.css"'));
    expect(checkSite(dir).join('\n')).toMatch(/\/preview\.css 是從網站根目錄算起的路徑/);
  });

  test('多放了沒被首頁引用的檔', () => {
    const dir = assembled();
    writeFileSync(join(dir, 'assets', 'extra.png'), '');
    expect(checkSite(dir).join('\n')).toMatch(/assets\/extra\.png：沒有被首頁引用到/);
  });

  test('放了不該有的檔案類型', () => {
    const dir = assembled();
    writeFileSync(join(dir, 'notes.txt'), '');
    expect(checkSite(dir).join('\n')).toMatch(/notes\.txt：網站裡不該有這一種檔/);
  });

  test('拿掉「請搜尋引擎不要收錄」', () => {
    const dir = assembled();
    edit(join(dir, 'index.html'), (text) => text.replace(/<meta name="robots"[^>]*>/, ''));
    expect(checkSite(dir).join('\n')).toMatch(/少了 <meta name="robots"/);
  });

  test('圖沒有延後載入或沒有替代文字', () => {
    const dir = assembled();
    edit(join(dir, 'index.html'), (text) => text.replace(' loading="lazy"', '').replace(/ alt="[^"]*"/, ''));
    const problems = checkSite(dir).join('\n');
    expect(problems).toMatch(/沒有 loading="lazy"/);
    expect(problems).toMatch(/沒有替代文字/);
  });

  test('頁面用了帶協定、但不是連到網站的連結（例如寄信的連結）', () => {
    const dir = assembled();
    appendFileSync(join(dir, 'index.html'), '\n<a href="mailto:">寫信</a>\n');
    expect(checkSite(dir).join('\n')).toMatch(/index\.html：引用了帶協定的網址：mailto:/);
  });

  test('同一個問題只列一次', () => {
    const dir = assembled();
    rmSync(join(dir, 'assets', 'render-top.jpg'));
    expect(checkSite(dir)).toHaveLength(1);
  });

  test('頁面上出現電子郵件地址', () => {
    const dir = assembled();
    appendFileSync(join(dir, 'index.html'), '\n<p>someone@example.com</p>\n');
    expect(checkSite(dir).join('\n')).toMatch(/index\.html：內容裡有電子郵件地址/);
  });
});

describe('舊版程式不上架', () => {
  test('舊版打包出來的檔名', () => {
    const dir = assembled();
    writeFileSync(join(dir, '製鞋匠.html'), '<!doctype html><title>舊版</title>');
    const problems = checkSite(dir).join('\n');
    expect(problems).toMatch(/製鞋匠\.html：這是舊版程式打包出來的檔名/);
    expect(problems).toMatch(/製鞋匠\.html：沒有被首頁引用到/);
  });

  // 換一個檔名、而且被首頁引用到，內容照樣認得出來
  test.each([
    ['介面', '<div class="v3-lab" id="v3-lab"></div><div id="cat-perf"></div>', /舊版程式的介面/],
    [
      '材料清單',
      'var m={ver:`x`,mats:[{name:`a`,vendor:``,code:``,cname:`b`,hex:`#000000`}]}',
      /舊版的材料清單/,
    ],
    ['材料清單（JSON 的寫法）', '{"mats": [{"name": "a", "vendor": "", "cname": "b"}]}', /舊版的材料清單/],
  ])('內容裡有舊版的%s', (_what, content, expected) => {
    const dir = assembled();
    writeFileSync(join(dir, 'old.html'), `<!doctype html><script>${content}</script>`);
    appendFileSync(join(dir, 'index.html'), '\n<a href="old.html">舊版</a>\n');
    expect(checkSite(dir).join('\n')).toMatch(expected);
  });

  test('試看頁沒有連到舊版的連結', () => {
    const page = readFileSync(join(root, 'spikes', 'preview', 'index.html'), 'utf8');
    expect(page).not.toMatch(/legacy|製鞋匠\.html|artifact\.html|舊版/);
  });
});
