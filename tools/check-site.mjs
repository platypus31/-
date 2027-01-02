// 檢查打包好的網站：node tools/check-site.mjs [資料夾]
//
// 不給資料夾就檢查 dist/。檢查的內容寫在 tools/site.mjs 的 checkSite：只有設計師試看頁
// 與製成初稿、引用的檔都在、不引用外部網址、第三方檔案的指紋都對、沒有舊版程式與它的材料清單。
// 有問題就列出來並以 1 結束；沒有就列出網站裡有哪些檔。
import { existsSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { checkSite, siteFiles } from './site.mjs';

const root = dirname(dirname(fileURLToPath(import.meta.url)));
const dir = resolve(process.argv[2] ?? join(root, 'dist'));

if (!existsSync(dir)) {
  console.error(`找不到 ${dir}，請先打包：npm run build`);
  process.exit(1);
}
const problems = checkSite(dir);
if (problems.length > 0) {
  console.error(`網站有 ${String(problems.length)} 個問題：`);
  for (const problem of problems) console.error(`  ${problem}`);
  process.exit(1);
}
const files = siteFiles(dir);
for (const { file, bytes } of files) console.log(`  ${(bytes / 1024).toFixed(0).padStart(6)} KB  ${file}`);
const total = files.reduce((sum, { bytes }) => sum + bytes, 0);
console.log(`網站沒有問題：${String(files.length)} 個檔，共 ${(total / 1e6).toFixed(1)} MB。`);
