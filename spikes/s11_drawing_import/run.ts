// 匯入一張設計圖：寫出設計檔、匯入報告與疊圖。給手上的圖（包括放在 private/ 的真實設計圖）試用。
//
//   npx tsx spikes/s11_drawing_import/run.ts <圖.svg 或 .outline.json> [輸出資料夾] [--settings 設定.json]
//
// 鞋楦固定是慢跑鞋型的示範鞋楦（data/lasts/demo-c）；設定檔只要寫和預設不一樣的地方。
// 輸出資料夾預設是這個驗證的 out/import/（不進版本庫）。真實的設計圖請把輸出也放在 private/ 底下。
import { mkdirSync, writeFileSync } from 'node:fs';
import { basename, join } from 'node:path';
import { context, OUT, readDrawing, readJson, readLast } from './load';
import { importDrawing } from './pipeline';
import { overlay, report } from './report';
import { withSettings, type ImportSettings, type Patch } from './settings';

const inputs = process.argv.slice(2);
const flag = inputs.indexOf('--settings');
const patch = flag >= 0 ? (readJson(inputs[flag + 1] ?? '') as Patch<ImportSettings>) : {};
const plain = flag >= 0 ? [...inputs.slice(0, flag), ...inputs.slice(flag + 2)] : inputs;
const [file, folder = join(OUT, 'import')] = plain;
if (file === undefined) {
  console.error(
    '用法：npx tsx spikes/s11_drawing_import/run.ts <圖.svg 或 .outline.json> [輸出資料夾] [--settings 設定.json]',
  );
  process.exit(2);
}

const last = readLast();
const started = performance.now();
const result = importDrawing(readDrawing(file), context(withSettings(patch)));
const elapsed = performance.now() - started;
const summary = report(result, last);
const name = basename(file).replace(/\.(svg|outline\.json)$/, '');
mkdirSync(folder, { recursive: true });
writeFileSync(join(folder, `${name}.shoe.json`), `${JSON.stringify(result.emitted.shoe, null, 1)}\n`);
writeFileSync(join(folder, `${name}.overlay.svg`), overlay(result, last, { title: name }));
const zones = summary.unfaithful.zones.map((zone) => ({
  part: zone.part,
  side: zone.side,
  kind: zone.kind,
  length: zone.length,
}));
writeFileSync(
  join(folder, `${name}.report.json`),
  `${JSON.stringify({ ...summary, unfaithful: { ...summary.unfaithful, zones } }, null, 1)}\n`,
);

console.log(`${name}：${elapsed.toFixed(0)} 毫秒`);
for (const view of summary.views) {
  console.log(
    `  ${view.layer}（${view.view}）：對位 ${view.method}，零件 ${String(view.parts)}、線 ${String(view.lines)}、鞋眼 ${String(view.eyelets)}`,
  );
}
console.log(
  `  零件 ${String(summary.recognised.length)} 個，細節 ${String(summary.details.written)} 個，不準的線占 ${(summary.unfaithful.share * 100).toFixed(0)}%`,
);
const kinds = new Map<string, number>();
for (const note of summary.notes) kinds.set(note.kind, (kinds.get(note.kind) ?? 0) + 1);
for (const [kind, count] of kinds) console.log(`  ${kind}：${String(count)}`);
console.log(result.hasErrors ? '  設計檔有「錯誤」等級的診斷，請看報告' : '  設計檔沒有「錯誤」等級的診斷');
console.log(`寫到 ${folder}`);
