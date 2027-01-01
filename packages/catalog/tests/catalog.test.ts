import { describe, expect, test } from 'vitest';
import { CatalogFormatError, GEOMETRIES, MODULES, ROLES, VISIBILITIES, createCatalog } from '../src/index';
import { builtinCatalog } from '../src/builtin';
import manifest from '../../../data/catalog/catalog.json';
import components from '../../../data/catalog/components.json';
import legacyAliases from '../../../data/catalog/legacy-aliases.json';
import materialClasses from '../../../data/catalog/material-classes.json';

const files = { manifest, components, materialClasses, legacyAliases };

/** 複製一份可以改的資料，用來做「弄壞一個地方」的測試。 */
function copy<T>(value: T): T {
  return structuredClone(value);
}

describe('內建目錄', () => {
  test('讀得進來，筆數和規格文件寫的一樣', () => {
    expect(builtinCatalog.modules).toHaveLength(9);
    expect(builtinCatalog.components).toHaveLength(110);
    expect(builtinCatalog.materialGroups).toHaveLength(6);
    expect(builtinCatalog.materialClasses).toHaveLength(53);
    expect(builtinCatalog.legacyAliases).toHaveLength(49);
  });

  test('資料裡的分類詞彙，和程式裡的型別是同一組值、同樣順序', () => {
    const ids = (entries: readonly { id: string }[]) => entries.map((entry) => entry.id);
    expect(ids(builtinCatalog.vocab.role)).toEqual([...ROLES]);
    expect(ids(builtinCatalog.vocab.geometry)).toEqual([...GEOMETRIES]);
    expect(ids(builtinCatalog.vocab.visibility)).toEqual([...VISIBILITIES]);
  });

  test('九個模組與前綴，和程式裡的清單一致', () => {
    expect(builtinCatalog.modules.map(({ id, prefix }) => ({ id, prefix }))).toEqual([...MODULES]);
  });

  test('依編號與代號查得到，查不到回傳 undefined', () => {
    expect(builtinCatalog.component('UP-001')?.en).toBe('Vamp');
    expect(builtinCatalog.component('UP-999')).toBeUndefined();
    expect(builtinCatalog.materialClass('tpu-film')?.zh).toBe('TPU 膜');
    expect(builtinCatalog.materialClass('unobtainium')).toBeUndefined();
  });

  test('零件所屬的模組由編號前綴決定', () => {
    const outsole = builtinCatalog.component('OS-001');
    expect(outsole).toBeDefined();
    if (outsole) expect(builtinCatalog.moduleOf(outsole).zh).toBe('大底系統');
  });

  test('內容不能被修改', () => {
    const vamp = builtinCatalog.component('UP-001');
    expect(Object.isFrozen(builtinCatalog)).toBe(true);
    expect(Object.isFrozen(vamp)).toBe(true);
    expect(Object.isFrozen(vamp?.commonMaterials)).toBe(true);
  });
});

describe('形狀檢查', () => {
  function issuesOf(change: (broken: typeof files) => void): readonly string[] {
    const broken = copy(files);
    change(broken);
    try {
      createCatalog(broken);
    } catch (error) {
      if (error instanceof CatalogFormatError) return error.issues;
      throw error;
    }
    return [];
  }

  test('沒改過的資料沒有問題', () => {
    expect(issuesOf(() => undefined)).toEqual([]);
  });

  test('不認得的欄位會被拒絕', () => {
    const issues = issuesOf((broken) => {
      Object.assign(broken.components.components[0] ?? {}, { colour: 'red' });
    });
    expect(issues).toHaveLength(1);
    expect(issues[0]).toContain('components.json components.0');
    expect(issues[0]).toContain('colour');
  });

  test('編號格式不對會被拒絕，訊息指出位置', () => {
    const issues = issuesOf((broken) => {
      const second = broken.components.components[1];
      if (second) second.code = 'UP-2';
    });
    expect(issues).toEqual(['components.json components.1.code：編號要寫成 UP-001 的形式']);
  });

  test('編號後面多一個換行也不行（Python 那一邊有同一個案例，兩邊的判斷要一致）', () => {
    const issues = issuesOf((broken) => {
      const second = broken.components.components[1];
      if (second) second.code = 'UP-002\n';
    });
    expect(issues).toEqual(['components.json components.1.code：編號要寫成 UP-001 的形式']);
  });

  test('分類的值不在清單裡會被拒絕', () => {
    const issues = issuesOf((broken) => {
      const first = broken.components.components[0];
      if (first) first.role = 'thing';
    });
    expect(issues).toHaveLength(1);
    expect(issues[0]).toContain('components.json components.0.role');
  });

  test('少了必填欄位會被拒絕', () => {
    const issues = issuesOf((broken) => {
      Reflect.deleteProperty(broken.materialClasses.classes[0] ?? {}, 'uses');
    });
    expect(issues).toHaveLength(1);
    expect(issues[0]).toContain('material-classes.json classes.0.uses');
  });

  test('只有空白的名稱會被拒絕', () => {
    const issues = issuesOf((broken) => {
      const first = broken.legacyAliases.aliases[0];
      if (first) first.zh = '  ';
    });
    expect(issues).toEqual(['legacy-aliases.json aliases.0.zh：不能是空白']);
  });

  test('多個檔案都有問題時一次全部列出', () => {
    const issues = issuesOf((broken) => {
      broken.manifest.version = 'v1';
      broken.legacyAliases.format = 'x';
    });
    expect(issues).toHaveLength(2);
    expect(issues[0]).toBe('catalog.json version：版本要寫成 1.2.3 的形式');
    expect(issues[1]).toContain('legacy-aliases.json format');
  });
});
