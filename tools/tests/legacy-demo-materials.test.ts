import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { expect, test } from 'vitest';

const root = dirname(dirname(dirname(fileURLToPath(import.meta.url))));

// 舊版程式內建的材料清單（legacy/data/company.json）原本是照一份公司的材料樣本整理的。
// 專案擁有者在 2027-01-02 決定把它換成去識別化的通用示範清單。這裡守住那個決定：
// 之後不管是誰把真實的材料表貼回來（廠商、料號、色號、庫存註記），都會被擋下。
// 自己公司的材料表用網頁的「匯入材質表」，只存在瀏覽器，或放在 private/。

interface Material {
  name: string;
  vendor: string;
  code: string;
  cname: string;
  hex: string;
  tex: string;
}

interface DemoList {
  ver: string;
  mats: Material[];
  pantone: unknown[];
  details: { name: string; desc: string }[];
}

/** 看得出是某一家公司自己的資訊的字眼：庫存註記、標誌、樣本的批號。 */
const TELLTALE = /庫存|logo|sample-/i;
/** 色彩系統的色號長相（兩碼、連字號、四碼），不管後面接什麼。 */
const SWATCH_CODE = /\d{2}-\d{4}/;

function problems(list: DemoList): string[] {
  const found: string[] = [];
  if (TELLTALE.test(list.ver)) found.push(`版本「${list.ver}」看得出是某一份樣本`);
  if (list.pantone.length > 0) found.push(`色號對照表有 ${String(list.pantone.length)} 筆，應該是空的`);
  const names = new Set<string>();
  for (const material of list.mats) {
    const where = `材料「${material.name}」`;
    if (material.vendor !== '') found.push(`${where}填了廠商`);
    if (material.code !== '') found.push(`${where}填了料號或色號`);
    for (const text of [material.name, material.cname]) {
      if (TELLTALE.test(text)) found.push(`${where}的「${text}」看得出是公司自己的資訊`);
      if (SWATCH_CODE.test(text)) found.push(`${where}的「${text}」含色號`);
    }
    // 舊版程式用名稱判斷重複，同名的第二筆會被悄悄丟掉。
    if (names.has(material.name)) found.push(`${where}重複`);
    names.add(material.name);
  }
  for (const detail of list.details) {
    for (const text of [detail.name, detail.desc]) {
      if (TELLTALE.test(text)) found.push(`做法「${detail.name}」的「${text}」看得出是公司自己的資訊`);
    }
  }
  return found;
}

function shipped(): DemoList {
  return JSON.parse(readFileSync(join(root, 'legacy', 'data', 'company.json'), 'utf8')) as DemoList;
}

test('舊版內建的材料清單是去識別化的通用示範清單', () => {
  const list = shipped();
  expect(problems(list)).toEqual([]);
  // 每一種質感都要有材料可以挑，否則舊版的「混搭」會有零件換不到材料。
  expect([...new Set(list.mats.map((material) => material.tex))].sort()).toEqual([
    'eva',
    'knit',
    'leather',
    'mesh',
    'nylon',
    'rubber',
    'suede',
    'tpu',
  ]);
});

test('把真實的材料表貼回去會被擋下', () => {
  const clean: Material = { name: '尼龍布', vendor: '', code: '', cname: '黑', hex: '#232323', tex: 'nylon' };
  const base: DemoList = { ver: 'demo-2027-01', mats: [clean], pantone: [], details: [] };
  expect(problems(base)).toEqual([]);

  expect(problems({ ...base, ver: 'sample-2026-12a' })).toHaveLength(1);
  expect(problems({ ...base, pantone: [{ code: '00-0000', name: '某個顏色' }] })).toHaveLength(1);
  expect(problems({ ...base, mats: [{ ...clean, vendor: '某某實業' }] })).toHaveLength(1);
  expect(problems({ ...base, mats: [{ ...clean, code: 'AB-1234' }] })).toHaveLength(1);
  expect(problems({ ...base, mats: [{ ...clean, cname: '庫存黑' }] })).toHaveLength(1);
  expect(problems({ ...base, mats: [{ ...clean, cname: '00-0000 某個顏色' }] })).toHaveLength(1);
  expect(problems({ ...base, mats: [{ ...clean, name: '10MM織帶 膠印LOGO' }] })).toHaveLength(1);
  expect(problems({ ...base, mats: [clean, clean] })).toHaveLength(1);
  expect(problems({ ...base, details: [{ name: 'logo電繡', desc: '圖案用電腦刺繡' }] })).toHaveLength(1);
});
