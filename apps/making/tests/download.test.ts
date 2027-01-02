import { createHash } from 'node:crypto';
import { beforeAll, describe, expect, test } from 'vitest';
import { downloadAll, DownloadError, type SiteFile } from '../src/download.js';

const BASE = 'http://localhost/making/';
const contents = new Map([
  ['a.wasm', Buffer.from('甲'.repeat(1000))],
  ['b.whl', Buffer.from('乙')],
]);
const files: SiteFile[] = [...contents].map(([path, data]) => ({
  path,
  bytes: data.length,
  sha256: createHash('sha256').update(data).digest('hex'),
  role: 'runtime',
}));
const get = (url: string) => {
  const data = contents.get(url.slice(BASE.length));
  return Promise.resolve(data ? new Response(new Uint8Array(data)) : new Response(null, { status: 404 }));
};
const wheel: SiteFile = {
  path: 'b.whl',
  bytes: 3,
  sha256: files[1]?.sha256 ?? '',
  role: 'wheel',
};
const quiet = () => undefined;

// 網頁在 https 與本機的網址上才核對指紋；Node 沒有這個旗標，當成有
beforeAll(() => {
  Object.defineProperty(globalThis, 'isSecureContext', { value: true, configurable: true });
});

test('全部下載，進度從 0 走到總數，由瀏覽器自己載入的不下載', async () => {
  const seen: number[] = [];
  const module: SiteFile = { path: 'c.mjs', bytes: 9, sha256: '', role: 'module' };
  const got = await downloadAll([...files, module], {
    base: BASE,
    get,
    report: (loaded, total) => {
      seen.push(loaded);
      expect(total).toBe(3003);
    },
  });
  expect([...got.keys()].sort()).toEqual([`${BASE}a.wasm`, `${BASE}b.whl`]);
  expect(Buffer.from(got.get(`${BASE}b.whl`) ?? [])).toEqual(contents.get('b.whl'));
  expect([seen[0], seen.at(-1)]).toEqual([0, 3003]);
});

describe('弄壞就會被擋下，而且說得出是哪個檔', () => {
  const attempt = (changed: Partial<SiteFile>, from = get) =>
    downloadAll([{ ...wheel, ...changed }], { base: BASE, get: from, report: quiet });

  test.each([
    ['指紋不同', { sha256: '0'.repeat(64) }, /b\.whl 和網站的清單對不上/],
    ['比清單的短', { bytes: 9 }, /b\.whl 和網站的清單對不上/],
    ['比清單的長', { bytes: 1 }, /b\.whl 和網站的清單對不上/],
    ['不在網站上', { path: 'gone.whl' }, /gone\.whl 下載不到（伺服器回應 404）/],
  ])('%s', async (_what, changed, said) => {
    await expect(attempt(changed)).rejects.toThrow(said);
  });

  test('網路斷了', async () => {
    const broken = () => Promise.reject(new TypeError('Failed to fetch'));
    await expect(attempt({}, broken)).rejects.toThrow(DownloadError);
    await expect(attempt({}, broken)).rejects.toThrow(/b\.whl 下載到一半中斷了/);
  });
});
