// 組出要部署的網站：dist/。
// 部署設定固定是「執行 npm run build，發布 dist/」，所以網站裡放什麼只在這裡與 tools/site.mjs 決定。
//
// 現在網站只有一頁設計師試看頁，放在根目錄；舊版程式不上架（決策紀錄 0025）。
// 新的設計工作區完成後，改成設計工作區放根目錄，試看頁拿掉。
//
// 託管服務只跑 npm run build，不跑 npm run check，所以組好之後當場檢查一次：
// 不完整、引用了外部網址、或混進了舊版的東西，就以 1 結束，不讓它上架。
import { rmSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { assembleSite, checkSite, siteFiles } from './site.mjs';

const root = dirname(dirname(fileURLToPath(import.meta.url)));
const target = join(root, 'dist');

rmSync(target, { recursive: true, force: true });
assembleSite(root, target);

const problems = checkSite(target);
if (problems.length > 0) {
  console.error(`dist/ 有 ${String(problems.length)} 個問題，不能上架：`);
  for (const problem of problems) console.error(`  ${problem}`);
  process.exit(1);
}
const files = siteFiles(target);
const megabytes = files.reduce((sum, { bytes }) => sum + bytes, 0) / 1e6;
console.log(`網站已組好：dist/（設計師試看頁，${String(files.length)} 個檔，${megabytes.toFixed(1)} MB）`);
