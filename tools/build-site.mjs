// 組出要部署的網站：dist/。
// 部署設定固定是「執行 npm run build，發布 dist/」，所以網站裡放什麼只在這裡決定。
// 現在網站就是舊版程式；新的設計工作區完成後，改成新版放根目錄、舊版放 dist/legacy/。
import { cpSync, existsSync, rmSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = dirname(dirname(fileURLToPath(import.meta.url)));
const source = join(root, 'legacy', 'dist');
const target = join(root, 'dist');

if (!existsSync(join(source, 'index.html'))) {
  console.error('找不到 legacy/dist/index.html，請先打包舊版：npm run build --workspace @shoemaker/legacy');
  process.exit(1);
}
rmSync(target, { recursive: true, force: true });
cpSync(source, target, { recursive: true });
console.log('網站已組好：dist/（內容是舊版程式）');
