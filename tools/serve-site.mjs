// 在自己的電腦上看打包好的網站：node tools/serve-site.mjs [連接埠]
//
// 「製成初稿」要用背景執行緒與 WebAssembly，直接點兩下檔案開不起來，一定要有網址。這支只送 dist/ 裡的檔，
// 並照 _headers 加上回應標頭，所以內容安全政策在本機就看得出對不對。只給自己的電腦連，不是正式的伺服器。
import { existsSync, readFileSync, statSync } from 'node:fs';
import { createServer } from 'node:http';
import { dirname, extname, join, normalize, sep } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const root = dirname(dirname(fileURLToPath(import.meta.url)));
/** @type {Readonly<Record<string, string>>} */
const TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.json': 'application/json',
  '.wasm': 'application/wasm',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
};

/**
 * 讀 _headers：一行路徑（結尾的 * 代表後面都算），下面縮排的是標頭。一個檔符合好幾段時全部都加。
 *
 * @param {string} text
 * @returns {(path: string) => Record<string, string>}
 */
export function headerRules(text) {
  /** @type {{ path: string, headers: [string, string][] }[]} */
  const rules = [];
  for (const line of text.split('\n').filter((each) => each.trim() !== '')) {
    if (!/^\s/.test(line)) rules.push({ path: line.trim(), headers: [] });
    else {
      const at = line.indexOf(':');
      rules.at(-1)?.headers.push([line.slice(0, at).trim(), line.slice(at + 1).trim()]);
    }
  }
  return (path) =>
    Object.fromEntries(
      rules
        .filter((rule) =>
          rule.path.endsWith('*') ? path.startsWith(rule.path.slice(0, -1)) : path === rule.path,
        )
        .flatMap((rule) => rule.headers),
    );
}

/**
 * @param {string} dir 網站的資料夾
 * @param {number} [port] 不給就由系統挑一個空的
 * @returns {Promise<{ origin: string, close: () => void }>}
 */
export async function serveSite(dir, port = 0) {
  const headers = existsSync(join(dir, '_headers'))
    ? headerRules(readFileSync(join(dir, '_headers'), 'utf8'))
    : () => ({});
  const server = createServer((request, response) => {
    const path = decodeURIComponent(new URL(request.url ?? '/', 'http://localhost').pathname);
    let file = normalize(join(dir, path));
    if (existsSync(file) && statSync(file).isDirectory()) file = join(file, 'index.html');
    if (!file.startsWith(dir + sep) || !existsSync(file) || file.endsWith('_headers')) {
      response.writeHead(404).end();
      return;
    }
    response.writeHead(200, {
      'content-type': TYPES[extname(file).toLowerCase()] ?? 'application/octet-stream',
      'cache-control': 'no-cache',
      ...Object.fromEntries(
        Object.entries(headers(path)).map(([name, value]) => [name.toLowerCase(), value]),
      ),
    });
    response.end(readFileSync(file));
  });
  await new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(port, '127.0.0.1', () => {
      resolve(undefined);
    });
  });
  const address = server.address();
  if (address === null || typeof address === 'string') throw new Error('伺服器沒有起來');
  return { origin: `http://127.0.0.1:${String(address.port)}`, close: () => server.close() };
}

if (process.argv[1] !== undefined && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const dir = join(root, 'dist');
  if (!existsSync(dir)) {
    console.error('找不到 dist/，請先打包：npm run build');
    process.exit(1);
  }
  const { origin } = await serveSite(dir, Number(process.argv[2] ?? 4173));
  console.log(`試看頁：${origin}/\n製成初稿：${origin}/making/\n按 Ctrl+C 結束`);
}
