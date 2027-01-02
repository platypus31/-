import {
  appendFileSync,
  mkdirSync,
  mkdtempSync,
  readdirSync,
  readFileSync,
  rmSync,
  truncateSync,
  writeFileSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { afterAll, afterEach, describe, expect, test } from 'vitest';
import { cachedPath, readManifest, sha256, siteRuntimeFiles } from '../runtime.mjs';
import { ASSET_FILES, PAGE_FILES, assembleSite, checkSite as check, siteFiles } from '../site.mjs';
import { readZip, writeZip } from '../zip.mjs';

// 要部署的網站是設計師試看頁與製成初稿（making/）。這裡從原始檔組一份到暫存資料夾來檢查，不依賴 dist/，
// 所以沒打包也跑得了；打包出來的 dist/ 由 npm run check 的 site 那一組用同一個 checkSite 再查一次。
const root = dirname(dirname(dirname(fileURLToPath(import.meta.url))));

// 第三方檔案用同名的小檔代替：要測的是「照清單核對」這件事，不必真的下載三十幾 MB。內容刻意放了網址與電子郵件，
// 真的檔裡本來就有，不該因此被擋
const cache = mkdtempSync(join(tmpdir(), 'site-test-cache-'));
afterAll(() => {
  rmSync(cache, { recursive: true, force: true });
});
const real = readManifest();
const manifest = {
  ...real,
  files: siteRuntimeFiles(real).map((file) => {
    const data = Buffer.from(`/* ${file.path}：見 https://example.com/，someone@example.com */`);
    const fake = { ...file, bytes: data.length, sha256: sha256(data) };
    mkdirSync(dirname(cachedPath(fake, cache)), { recursive: true });
    writeFileSync(cachedPath(fake, cache), data);
    return fake;
  }),
};
const checkSite = (dir: string) => check(dir, { manifest });
const SCIPY = `making/vendor/${manifest.files.find((file) => file.name === 'scipy')?.path ?? ''}`;

const made: string[] = [];
afterEach(() => {
  for (const dir of made.splice(0)) rmSync(dir, { recursive: true, force: true });
});

function assembled(): string {
  const dir = mkdtempSync(join(tmpdir(), 'site-test-'));
  made.push(dir);
  assembleSite(root, dir, { manifest, cache });
  return dir;
}

function edit(file: string, change: (text: string) => string): void {
  writeFileSync(file, change(readFileSync(file, 'utf8')));
}

describe('要部署的網站', () => {
  test('從原始檔組出來的網站沒有問題', () => {
    expect(checkSite(assembled())).toEqual([]);
  });

  test('製成初稿以外，只有試看頁自己的檔與它用到的圖，首頁在根目錄', () => {
    const files = siteFiles(assembled())
      .map(({ file }) => file)
      .filter((file) => !file.startsWith('making/') && file !== '_headers');
    expect(files).toContain('index.html');
    expect(files.sort()).toEqual([...PAGE_FILES, ...ASSET_FILES.map((name) => `assets/${name}`)].sort());
  });

  test('來源檔不見了，組的時候就報錯，不會組出缺圖的網站', () => {
    const emptyRoot = mkdtempSync(join(tmpdir(), 'site-test-'));
    made.push(emptyRoot);
    expect(() => {
      assembleSite(emptyRoot, join(emptyRoot, 'out'), { manifest, cache });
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

describe('製成初稿：自己寫的檔照樣全部檢查', () => {
  test.each([
    ['頁面', 'making/index.html', '<script src="https://example.com/a.js"></script>'],
    ['樣式', 'making/making.css', '@import url("https://example.com/font.css");'],
    ['背景執行緒', 'making/src/worker.js', 'void fetch("https://example.com/collect");'],
  ])('%s引用了外部網址', (_where, file, addition) => {
    const dir = assembled();
    appendFileSync(join(dir, file), `\n${addition}\n`);
    expect(checkSite(dir).join('\n')).toContain(`${file}：引用了外部網址`);
  });

  test('腳本引用的檔不見了；沒有被任何腳本引用的檔也不放', () => {
    const dir = assembled();
    rmSync(join(dir, 'making/src/texts.js'));
    writeFileSync(join(dir, 'making/src/extra.js'), '');
    const problems = checkSite(dir).join('\n');
    expect(problems).toContain('making/src/page.js：引用的 ./texts.js 不在網站裡');
    expect(problems).toContain('making/src/extra.js：沒有被首頁引用到');
  });

  test('importmap 寫的版本和帶的版本不同', () => {
    const dir = assembled();
    edit(join(dir, 'making/index.html'), (text) => text.replaceAll('three-', 'three-9.'));
    expect(checkSite(dir).join('\n')).toMatch(/importmap 指到的 .*three\.module\.js 不在網站裡/);
  });

  test('改了 importmap 但回應標頭沒有跟著改：瀏覽器會擋下整頁的程式', () => {
    const dir = assembled();
    edit(join(dir, 'making/index.html'), (text) => text.replace('"imports": {', '"imports":  {'));
    expect(checkSite(dir).join('\n')).toContain('_headers：和 making/index.html 對不上');
  });

  test('回應標頭放寬了對外連線，或整個不見', () => {
    const dir = assembled();
    edit(join(dir, '_headers'), (text) => text.replace("connect-src 'self'", 'connect-src *'));
    expect(checkSite(dir).join('\n')).toContain('_headers：和 making/index.html 對不上');
    rmSync(join(dir, '_headers'));
    expect(checkSite(dir).join('\n')).toContain('_headers：和 making/index.html 對不上');
  });

  test('拿掉「請搜尋引擎不要收錄」', () => {
    const dir = assembled();
    edit(join(dir, 'making/index.html'), (text) => text.replace(/<meta name="robots"[^>]*>/, ''));
    expect(checkSite(dir).join('\n')).toContain('making/index.html：少了 <meta name="robots"');
  });
});

describe('製成初稿：第三方檔案照清單核對', () => {
  test('內容被改過', () => {
    const dir = assembled();
    appendFileSync(join(dir, SCIPY), ' ');
    expect(checkSite(dir).join('\n')).toContain(`${SCIPY}：指紋和清單（apps/making/runtime.json）不同`);
  });

  test('少了一個', () => {
    const dir = assembled();
    rmSync(join(dir, SCIPY));
    expect(checkSite(dir).join('\n')).toContain(`${SCIPY}：清單上的第三方檔案不在網站裡`);
  });

  test('多放了一個：那個資料夾不是什麼都能放', () => {
    const dir = assembled();
    writeFileSync(join(dir, 'making/vendor/sneaky.js'), 'void fetch("https://example.com/");');
    expect(checkSite(dir).join('\n')).toContain('making/vendor/sneaky.js：不在第三方檔案的清單上');
  });

  test('只在檢查時用的套件不會上架', () => {
    const files = siteFiles(assembled()).map(({ file }) => file);
    expect(files.filter((file) => file.includes('pytest'))).toEqual([]);
  });

  test('清單列的大小或指紋和檔案不同：頁面會卡在載入', () => {
    const dir = assembled();
    edit(join(dir, 'making/files.json'), (text) => text.replace(/"bytes": \d+/, '"bytes": 1'));
    expect(checkSite(dir).join('\n')).toMatch(/files\.json：.* 的大小或指紋不對/);
  });
});

describe('製成初稿：核心的那一包', () => {
  function repack(dir: string, name: string, data: string | Buffer): void {
    const file = readdirSync(join(dir, 'making')).find((each) => each.startsWith('core-')) ?? '';
    const entries = [...readZip(readFileSync(join(dir, 'making', file))), { name, data: Buffer.from(data) }];
    const packed = writeZip(entries);
    rmSync(join(dir, 'making', file));
    writeFileSync(join(dir, 'making', `core-${sha256(packed).slice(0, 12)}.zip`), packed);
  }

  test.each([
    ['private/last.json', '{}', /裡面有不該帶的 private\/last\.json/],
    ['data/lasts/x.json', '{"mats": [{"cname": "b"}]}', /data\/lasts\/x\.json 有舊版的材料清單/],
    ['data/lasts/y.json', '"someone@example.com"', /data\/lasts\/y\.json 有電子郵件地址/],
  ])('混進了 %s', (name, data, expected) => {
    const dir = assembled();
    repack(dir, name, data);
    expect(checkSite(dir).join('\n')).toMatch(expected);
  });

  test('二進位檔裡湊巧排成電子郵件樣子的位元組不算：那不是誰的聯絡方式', () => {
    const noise = Buffer.concat([
      Buffer.from([0x00, 0xff, 0x8e]),
      Buffer.from('a@b.cd'),
      Buffer.from([0xfe, 0x00]),
    ]);
    // 有 NUL 的；以及沒有 NUL、但不是合法 UTF-8 的
    for (const data of [noise, noise.subarray(1, -1)]) {
      const dir = assembled();
      repack(dir, 'data/fonts/z.otf', data);
      // 重新打包會換檔名，所以清單對不上的問題一定有；要看的是沒有多一條電子郵件
      expect(checkSite(dir).join('\n')).not.toMatch(/電子郵件/);
    }
  });

  test('文字檔取了二進位檔的副檔名，照樣看內容', () => {
    const dir = assembled();
    repack(dir, 'data/fonts/x.otf', '聯絡 someone@example.com');
    expect(checkSite(dir).join('\n')).toMatch(/data\/fonts\/x\.otf 有電子郵件地址/);
  });

  test('二進位檔放在不該帶的資料夾，一樣擋', () => {
    const dir = assembled();
    repack(dir, 'private/last.stl', Buffer.from([0x00, 0x01, 0x02]));
    expect(checkSite(dir).join('\n')).toMatch(/裡面有不該帶的 private\/last\.stl/);
  });

  test('換了內容但沒有換檔名：瀏覽器會一直用舊的', () => {
    const dir = assembled();
    const file = readdirSync(join(dir, 'making')).find((each) => each.startsWith('core-')) ?? '';
    writeFileSync(join(dir, 'making', file), writeZip([]));
    expect(checkSite(dir).join('\n')).toContain('檔名的指紋和內容不同');
  });
});

test('單一檔案超過託管服務的上限', () => {
  const dir = assembled();
  truncateSync(join(dir, 'assets', 'sheet.png'), 25 * 1024 * 1024 + 1);
  expect(checkSite(dir).join('\n')).toMatch(/assets\/sheet\.png：26\.2 MB，超過單一檔案的上限/);
});
