// 把 SVG 轉成 PNG，給人（與寫這份驗證的助手）逐張看。
//
// 執行：npx tsx spikes/s11_drawing_import/shots.ts <輸出資料夾> <檔案.svg>...
// 需要這台機器上另外裝好的 Playwright 與 Chromium（專案本身不依賴它們）。
import { mkdirSync, readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { basename, join } from 'node:path';

interface Page {
  setContent(html: string): Promise<void>;
  screenshot(options: { path: string; fullPage: boolean }): Promise<unknown>;
}
interface Browser {
  newPage(options: { viewport: { width: number; height: number }; deviceScaleFactor: number }): Promise<Page>;
  close(): Promise<void>;
}
const { chromium } = createRequire(import.meta.url)('playwright') as {
  chromium: { launch(): Promise<Browser> };
};

/** 圖最寬畫成幾個像素。 */
const WIDTH = 1800;

export async function shoot(files: readonly string[], folder: string): Promise<string[]> {
  mkdirSync(folder, { recursive: true });
  const browser = await chromium.launch();
  const made: string[] = [];
  try {
    for (const file of files) {
      const text = readFileSync(file, 'utf8');
      const box = /viewBox="([^"]+)"/
        .exec(text)?.[1]
        ?.split(/[\s,]+/)
        .map(Number) ?? [0, 0, 1000, 700];
      const ratio = (box[3] ?? 700) / (box[2] ?? 1000);
      const height = Math.round(WIDTH * ratio);
      const page = await browser.newPage({ viewport: { width: WIDTH, height }, deviceScaleFactor: 1 });
      const start = text.indexOf('<svg');
      // 只留 <svg> 之後的內容；寬高改成填滿畫面
      const body = text.slice(start).replace(/<svg([^>]*)>/, (_whole, rest: string) => {
        const kept = rest.replace(/\s(width|height|x|y)="[^"]*"/g, '').replace(/&[a-z_]+;/g, '');
        return `<svg${kept} width="${String(WIDTH)}" height="${String(height)}">`;
      });
      await page.setContent(`<html><body style="margin:0;background:#ffffff">${body}</body></html>`);
      const path = join(folder, basename(file).replace(/\.svg$/, '.png'));
      await page.screenshot({ path, fullPage: false });
      made.push(path);
    }
  } finally {
    await browser.close();
  }
  return made;
}

if (process.argv[1]?.endsWith('shots.ts')) {
  const [folder, ...files] = process.argv.slice(2);
  if (folder === undefined || files.length === 0)
    throw new Error('用法：shots.ts <輸出資料夾> <檔案.svg>...');
  for (const path of await shoot(files, folder)) console.log(path);
}
