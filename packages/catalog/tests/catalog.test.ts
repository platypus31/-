import { describe, expect, test } from 'vitest';
import {
  CATEGORY_KINDS,
  CatalogFormatError,
  DIMENSIONS,
  GEOMETRIES,
  LEVELS,
  MODULES,
  ROLES,
  SHELVES,
  SYSTEMS,
  VISIBILITIES,
  ZONES,
  createCatalog,
} from '../src/index';
import { builtinCatalog } from '../src/builtin';
import manifest from '../../../data/catalog/catalog.json';
import categories from '../../../data/catalog/categories.json';
import components from '../../../data/catalog/components.json';
import legacyAliases from '../../../data/catalog/legacy-aliases.json';
import library from '../../../data/catalog/library.json';
import materialClasses from '../../../data/catalog/material-classes.json';

const files = { manifest, components, materialClasses, legacyAliases, categories, library };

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
    expect(builtinCatalog.legacyCategories).toHaveLength(7);
    expect(builtinCatalog.categoryGroups).toHaveLength(9);
    expect(builtinCatalog.categories).toHaveLength(36);
    expect(builtinCatalog.categoryProfiles).toHaveLength(23);
    expect(builtinCatalog.materialNotes).toHaveLength(14);
    expect(builtinCatalog.tests).toHaveLength(14);
    expect(builtinCatalog.checklist.flatMap((group) => group.items)).toHaveLength(18);
    expect(builtinCatalog.productGroups).toHaveLength(12);
    expect(builtinCatalog.zones).toHaveLength(8);
    expect(builtinCatalog.shelves).toHaveLength(12);
    expect(builtinCatalog.systems).toHaveLength(9);
  });

  test('資料裡的分類詞彙，和程式裡的型別是同一組值、同樣順序', () => {
    const ids = (entries: readonly { id: string }[]) => entries.map((entry) => entry.id);
    expect(ids(builtinCatalog.vocab.role)).toEqual([...ROLES]);
    expect(ids(builtinCatalog.vocab.geometry)).toEqual([...GEOMETRIES]);
    expect(ids(builtinCatalog.vocab.visibility)).toEqual([...VISIBILITIES]);
  });

  test('鞋款的類型、矩陣的面向與程度，和程式裡的型別是同一組值、同樣順序', () => {
    const ids = (entries: readonly { id: string }[]) => entries.map((entry) => entry.id);
    expect(ids(builtinCatalog.categoryKinds)).toEqual([...CATEGORY_KINDS]);
    expect(ids(builtinCatalog.dimensions)).toEqual([...DIMENSIONS]);
    expect(ids(builtinCatalog.levels)).toEqual([...LEVELS]);
    for (const profile of builtinCatalog.categoryProfiles) {
      expect(Object.keys(profile.levels)).toEqual([...DIMENSIONS]);
    }
  });

  test('部位、庫別與結構系統，和程式裡的型別是同一組值、同樣順序', () => {
    const ids = (entries: readonly { id: string }[]) => entries.map((entry) => entry.id);
    expect(ids(builtinCatalog.zones)).toEqual([...ZONES]);
    expect(ids(builtinCatalog.shelves)).toEqual([...SHELVES]);
    expect(ids(builtinCatalog.systems)).toEqual([...SYSTEMS]);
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

  test('依代號查得到鞋款，查不到回傳 undefined', () => {
    const road = builtinCatalog.category('road-running');
    expect(road?.zh).toBe('公路慢跑鞋');
    expect(road?.kind).toBe('application');
    expect(road?.group).toBe('running');
    expect(builtinCatalog.category('flying')).toBeUndefined();
  });

  test('鞋款在差異矩陣的那一列：兩種鞋款共用一列時都查得到，沒列到的回傳 undefined', () => {
    expect(builtinCatalog.profileOf('road-running')?.levels.cushioning).toBe('primary');
    expect(builtinCatalog.profileOf('water-shoe')).toBe(builtinCatalog.profileOf('canyoning'));
    expect(builtinCatalog.profileOf('water-shoe')?.label).toBe('水鞋／溯溪鞋');
    expect(builtinCatalog.profileOf('boat-shoe')).toBeUndefined();
    expect(builtinCatalog.profileOf('flying')).toBeUndefined();
  });

  test('鞋款要考慮的測試項目：全部適用的、點名到的、依條件判斷的', () => {
    const ids = (categoryId: string) => builtinCatalog.testsFor(categoryId).map((test) => test.id);
    // 公路慢跑鞋：分組是 running，所以有彎折疲勞與中底壓縮；沒有防水、電阻、護趾
    expect(ids('road-running')).toEqual([
      'outsole-abrasion',
      'sole-flex-fatigue',
      'midsole-compression',
      'upper-tensile-tear',
      'bond-peel',
      'heel-attachment',
      'size-last-fit',
    ]);
    // 點名到單一鞋款的
    expect(ids('esd')).toContain('electrical-resistance');
    expect(ids('safety')).not.toContain('electrical-resistance');
    // 點名到分組的
    expect(ids('snow-boot')).toContain('cold-flex');
    expect(ids('flying')).toEqual([]);
  });

  test('依庫別、結構系統、部位列出零件種類，照目錄的順序', () => {
    const codes = (found: readonly { code: string }[]) => found.map((component) => component.code);
    expect(codes(builtinCatalog.componentsOn('plate'))).toEqual([
      'MD-009',
      'MD-010',
      'MD-011',
      'MD-012',
      'MD-013',
    ]);
    expect(codes(builtinCatalog.componentsIn('toe'))).toEqual([
      'UP-005',
      'UP-006',
      'UR-001',
      'UR-002',
      'AC-013',
    ]);
    expect(codes(builtinCatalog.componentsAt('collar'))).toEqual(['TC-006', 'TC-007', 'TC-008', 'TC-010']);
    // 鞋楦、範本、材料、配色這四個庫收的不是零件，所以一筆零件種類都沒有
    for (const shelf of ['last', 'template', 'material', 'colorway'] as const) {
      expect(builtinCatalog.componentsOn(shelf)).toEqual([]);
    }
  });

  test('每個零件種類剛好在一個庫、一個結構系統、一個部位', () => {
    const total = (groups: readonly (readonly unknown[])[]) =>
      groups.reduce((sum, group) => sum + group.length, 0);
    expect(total(SHELVES.map((shelf) => builtinCatalog.componentsOn(shelf)))).toBe(110);
    expect(total(SYSTEMS.map((system) => builtinCatalog.componentsIn(system)))).toBe(110);
    expect(total(ZONES.map((zone) => builtinCatalog.componentsAt(zone)))).toBe(110);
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

  test('零件的部位、庫別、結構系統：少了、或值不在清單裡，都會被拒絕', () => {
    const missing = issuesOf((broken) => {
      Reflect.deleteProperty(broken.components.components[0] ?? {}, 'shelf');
    });
    expect(missing).toHaveLength(1);
    expect(missing[0]).toContain('components.json components.0.shelf');

    const unknown = issuesOf((broken) => {
      const first = broken.components.components[0];
      if (first) first.zone = 'ankle';
    });
    expect(unknown).toHaveLength(1);
    expect(unknown[0]).toContain('components.json components.0.zone');
  });

  test('分類表：值不在清單裡、少了範圍說明，都會被拒絕', () => {
    const unknown = issuesOf((broken) => {
      const first = broken.library.shelves[0];
      if (first) first.id = 'garage';
    });
    expect(unknown).toHaveLength(1);
    expect(unknown[0]).toContain('library.json shelves.0.id');

    const missing = issuesOf((broken) => {
      Reflect.deleteProperty(broken.library.systems[0] ?? {}, 'scope');
    });
    expect(missing).toHaveLength(1);
    expect(missing[0]).toContain('library.json systems.0.scope');
  });

  test('鞋款分類：類型不在清單裡、矩陣少一個面向，都會被拒絕', () => {
    const kind = issuesOf((broken) => {
      const first = broken.categories.categories[0];
      if (first) first.kind = 'sport';
    });
    expect(kind).toHaveLength(1);
    expect(kind[0]).toContain('categories.json categories.0.kind');

    const dimension = issuesOf((broken) => {
      Reflect.deleteProperty(broken.categories.profiles[0]?.levels ?? {}, 'weather');
    });
    expect(dimension).toHaveLength(1);
    expect(dimension[0]).toContain('categories.json profiles.0.levels.weather');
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
