import { spawnSync } from 'node:child_process';
import {
  existsSync,
  mkdirSync,
  mkdtempSync,
  readdirSync,
  readFileSync,
  rmSync,
  writeFileSync,
} from 'node:fs';
import { createServer, type Server } from 'node:http';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { afterAll, afterEach, beforeAll, describe, expect, test } from 'vitest';
import { layFiles } from '../making.mjs';
import {
  cachedPath,
  ensureFiles,
  readManifest,
  sha256,
  siteRuntimeFiles,
  type RuntimeFile,
  type RuntimeManifest,
} from '../runtime.mjs';

// 第三方檔案的取得與核對。用本機的小伺服器代替外面的網站，所以離線也跑得了。
const made: string[] = [];
function temporary(): string {
  const dir = mkdtempSync(join(tmpdir(), 'runtime-test-'));
  made.push(dir);
  return dir;
}

const served = new Map<string, Buffer>();
let asked: string[] = [];
let server: Server;
let origin = '';
beforeAll(async () => {
  server = createServer((request, response) => {
    const path = request.url ?? '';
    asked.push(path);
    const data = served.get(path);
    response.writeHead(data ? 200 : 404).end(data);
  });
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
  const address = server.address();
  if (address === null || typeof address === 'string') throw new Error('伺服器沒有起來');
  origin = `http://127.0.0.1:${String(address.port)}`;
});
afterAll(() => {
  server.close();
});
afterEach(() => {
  served.clear();
  asked = [];
  for (const dir of made.splice(0)) rmSync(dir, { recursive: true, force: true });
});

const GOOD = Buffer.from('對的內容');

/** 一個檔，單檔的網址與套件包兩個來源都有 */
function prepared(): { manifest: RuntimeManifest; file: RuntimeFile; cache: string } {
  const folder = temporary();
  mkdirSync(join(folder, 'package'));
  writeFileSync(join(folder, 'package', 'a.whl'), GOOD);
  expect(spawnSync('tar', ['-czf', 'pack.tgz', 'package/a.whl'], { cwd: folder }).status).toBe(0);
  const archive = readFileSync(join(folder, 'pack.tgz'));
  served.set('/a.whl', GOOD).set('/pack.tgz', archive);
  const file: RuntimeFile = {
    path: 'lib-1/a.whl',
    group: 'package',
    name: 'a',
    version: '1',
    bytes: GOOD.length,
    sha256: sha256(GOOD),
    url: `${origin}/a.whl`,
    archive: 'pack',
    member: 'package/a.whl',
  };
  const manifest: RuntimeManifest = {
    about: '',
    archives: { pack: { url: `${origin}/pack.tgz`, bytes: archive.length, sha256: sha256(archive) } },
    files: [file],
  };
  return { manifest, file, cache: temporary() };
}
const quiet = () => undefined;

describe('取得第三方檔案', () => {
  test('單檔的網址連得到就用它，第二次用快取、不再下載', async () => {
    const { manifest, file, cache } = prepared();
    await ensureFiles({ manifest, files: [file], cache, say: quiet });
    expect(readFileSync(cachedPath(file, cache))).toEqual(GOOD);
    expect(asked).toEqual(['/a.whl']);
    await ensureFiles({ manifest, files: [file], cache, say: quiet });
    expect(asked).toEqual(['/a.whl']);
  });

  test('單檔的網址連不到，改從完整的套件包取，套件包用完就刪', async () => {
    const { manifest, file, cache } = prepared();
    served.delete('/a.whl');
    await ensureFiles({ manifest, files: [file], cache, say: quiet });
    expect(readFileSync(cachedPath(file, cache))).toEqual(GOOD);
    expect(asked).toEqual(['/a.whl', '/pack.tgz']);
    expect(readdirSync(cache)).toEqual(['runtime']);
  });
});

describe('弄壞就會被擋下', () => {
  test('單檔與套件包裡的內容都和清單的指紋不同：不放進快取，說明兩邊各是什麼原因', async () => {
    const { manifest, file, cache } = prepared();
    const wrong = { ...file, sha256: '0'.repeat(64) };
    await expect(ensureFiles({ manifest, files: [wrong], cache, say: quiet })).rejects.toThrow(
      /lib-1\/a\.whl 的指紋不對.*pack\.tgz.*之前試過.*a\.whl/,
    );
    expect(existsSync(cachedPath(wrong, cache))).toBe(false);
  });

  test('單檔被換掉，但套件包是對的：用套件包的', async () => {
    const { manifest, file, cache } = prepared();
    served.set('/a.whl', Buffer.from('被換掉的內容'));
    await ensureFiles({ manifest, files: [file], cache, say: quiet });
    expect(readFileSync(cachedPath(file, cache))).toEqual(GOOD);
  });

  test('套件包本身被換掉', async () => {
    const { manifest, file, cache } = prepared();
    served.delete('/a.whl');
    served.set('/pack.tgz', Buffer.from('不是原本的套件包'));
    await expect(ensureFiles({ manifest, files: [file], cache, say: quiet })).rejects.toThrow(
      /pack\.tgz 的指紋不對/,
    );
  });

  test('快取裡的檔壞了：重新下載，不拿來用', async () => {
    const { manifest, file, cache } = prepared();
    await ensureFiles({ manifest, files: [file], cache, say: quiet });
    writeFileSync(cachedPath(file, cache), '壞掉的快取');
    await ensureFiles({ manifest, files: [file], cache, say: quiet });
    expect(readFileSync(cachedPath(file, cache))).toEqual(GOOD);
  });

  test('哪裡都拿不到', async () => {
    const { manifest, file, cache } = prepared();
    served.clear();
    await expect(ensureFiles({ manifest, files: [file], cache, say: quiet })).rejects.toThrow(
      /拿不到 lib-1\/a\.whl.*404/,
    );
  });

  test('放到網站之前又被改過', async () => {
    const { manifest, file, cache } = prepared();
    await ensureFiles({ manifest, files: [file], cache, say: quiet });
    const target = temporary();
    layFiles([file], target, cache);
    expect(readFileSync(join(target, 'lib-1', 'a.whl'))).toEqual(GOOD);
    writeFileSync(cachedPath(file, cache), '壞掉的快取');
    expect(() => {
      layFiles([file], target, cache);
    }).toThrow(/指紋不對/);
  });
});

describe('版本庫裡的清單', () => {
  const manifest = readManifest();

  test('每個檔都有指紋與至少一個來源，套件包都有登記', () => {
    for (const file of manifest.files) {
      expect(file.sha256, file.path).toMatch(/^[0-9a-f]{64}$/);
      expect(file.url ?? file.archive, `${file.path} 沒有來源`).toBeDefined();
      if (file.archive !== undefined) expect(Object.keys(manifest.archives)).toContain(file.archive);
    }
  });

  test('只在檢查時用的套件不放進網站', () => {
    const names = siteRuntimeFiles(manifest).map((file) => file.name);
    expect(names).toContain('scipy');
    expect(names).not.toContain('pytest');
  });
});
