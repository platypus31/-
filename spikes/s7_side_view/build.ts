// 技術驗證七：把編輯頁打包成一個可以直接用瀏覽器開的 HTML 檔（程式與鞋楦資料都放在裡面）。
//
// 執行：先跑 photo.py 產生示範照片，再 npx tsx spikes/s7_side_view/build.ts [鞋楦套件的資料夾]
// 產出：spikes/s7_side_view/out/index.html
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { build } from 'esbuild';

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, '..', '..');
const last = process.argv[2] ?? join(root, 'data', 'lasts', 'demo-a');
const out = join(here, 'out');
const readJson = (path: string): unknown => JSON.parse(readFileSync(path, 'utf8'));

// 放進頁面的示範照片：兩個側面，各一張沒有透視的與一張鏡頭在 1.5 公尺的
interface Recorded {
  file: string;
  width: number;
  height: number;
  anchors: unknown;
  lines: unknown;
}
const recorded = (readJson(join(out, 'photos', 'photos.json')) as { photos: Record<string, Recorded> })
  .photos;
const photos: Record<string, unknown> = {};
for (const name of ['lateral-ortho', 'medial-ortho', 'lateral-1500', 'medial-1500']) {
  const photo = recorded[name];
  if (!photo) throw new Error(`沒有 ${name} 這張照片，先跑 photo.py`);
  const bytes = readFileSync(join(out, 'photos', photo.file));
  photos[name] = {
    url: `data:image/png;base64,${bytes.toString('base64')}`,
    width: photo.width,
    height: photo.height,
    anchors: photo.anchors,
    lines: photo.lines,
  };
}
const data = {
  surface: readJson(join(last, 'surface.json')),
  charts: readJson(join(last, 'charts.json')),
  shoe: readJson(join(root, 'spikes', 's2_last_charts', 'example.shoe.json')),
  photos,
};

const bundle = await build({
  entryPoints: [join(here, 'page.ts')],
  bundle: true,
  format: 'iife',
  target: 'es2022',
  minify: true,
  write: false,
  logLevel: 'warning',
});
const script = bundle.outputFiles[0]?.text;
if (script === undefined) throw new Error('打包沒有產出');
// 放進 <script> 的內容不能出現 </script>
const safe = (text: string) => text.replaceAll('</script', '<\\/script');
const html = readFileSync(join(here, 'page.html'), 'utf8')
  .replace('/*DATA*/ null', () => safe(JSON.stringify(data)))
  .replace('/*SCRIPT*/', () => safe(script));
mkdirSync(out, { recursive: true });
writeFileSync(join(out, 'index.html'), html);
console.log(
  `寫了 out/index.html（${(html.length / 1e6).toFixed(1)} MB，其中程式 ${(script.length / 1e3).toFixed(0)} KB）`,
);
