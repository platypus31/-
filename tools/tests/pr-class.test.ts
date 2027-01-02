import { describe, expect, test } from 'vitest';
import { classify, kindOf, parseNameStatus, report, RULE } from '../pr-class.mjs';

/** 一個修改過的檔。 */
const edit = (path: string, added: string[] = [], removed: string[] = []) => ({
  path,
  status: 'M' as const,
  added,
  removed,
});
const add = (path: string, added: string[] = []) => ({ path, status: 'A' as const, added, removed: [] });

describe('PR 算不算小改動（tools/pr-class.mjs）', () => {
  test('只動一般文件算小改動', () => {
    const verdict = classify([edit('README.md'), edit('docs/ROADMAP.md'), add('docs/DEBUGGING.md')]);
    expect(verdict).toEqual({ small: true, reasons: [], docs: 3, tests: 0 });
  });

  test('只加測試、只改測試算小改動', () => {
    const verdict = classify([
      add('python/tests/test_new.py', ['def test_one():', '    assert 1 == 1']),
      edit('packages/geom/tests/bezier.test.ts', ["test('多一個案例', () => {", '});']),
      edit(
        'tools/tests/site.test.ts',
        ["  expect(pages).toContain('index.html');"],
        ['  expect(pages.length).toBe(1);'],
      ),
    ]);
    expect(verdict.small).toBe(true);
    expect(verdict.tests).toBe(3);
  });

  test.each([
    ['AGENTS.md', '規則本身'],
    ['CONTRIBUTING.md', '規則本身'],
    ['docs/spec/shoe-file.md', '格式規格'],
    ['docs/adr/0001-design-and-making.md', '決策紀錄'],
    ['docs/adr/README.md', '決策紀錄'],
    ['docs/LICENSING.md', '授權'],
    ['LICENSE', '授權'],
    ['docs/catalog-review.md', '產生出來的檔'],
    ['docs/library-overview.md', '產生出來的檔'],
    ['docs/picture.png', '文件以外的東西'],
    ['fixtures/shoe/valid/minimal.shoe.json', '共用的案例'],
    ['schema/shoe.schema.json', '格式定義'],
    ['.github/workflows/ci.yml', 'CI 與範本'],
    ['tools/pr-class.mjs', '專案工具'],
    ['data/catalog/components.json', '資料'],
    ['legacy/README.md', '舊版程式'],
    ['spikes/s3_flatten/README.md', '實驗程式'],
    ['python/shoemaker/flatten.py', '程式'],
    ['packages/model/src/shoe.ts', '程式'],
    ['apps/making/index.html', '程式'],
    ['package.json', '其他檔案'],
    ['pyproject.toml', '其他檔案'],
    ['python/tests/conftest.py', '測試的設定'],
  ])('動到 %s 要人同意（%s）', (path, area) => {
    const verdict = classify([edit(path)]);
    expect(verdict.small).toBe(false);
    expect(verdict.reasons).toHaveLength(1);
    expect(verdict.reasons[0]).toContain(area);
    expect(verdict.reasons[0]).toContain(path);
  });

  test('混在一起時只要有一個不在範圍內就要人同意，原因只列不在範圍內的', () => {
    const verdict = classify([
      edit('README.md'),
      edit('python/shoemaker/cli.py'),
      add('python/tests/test_cli.py'),
    ]);
    expect(verdict.small).toBe(false);
    expect(verdict.reasons).toEqual(['動到程式：python/shoemaker/cli.py']);
  });

  test('刪檔與改檔名要人同意，就算是文件或測試', () => {
    expect(classify([{ path: 'docs/ROADMAP.md', status: 'D' }]).reasons).toEqual(['刪掉了 docs/ROADMAP.md']);
    expect(classify([{ path: 'python/tests/test_old.py', status: 'D' }]).small).toBe(false);
    expect(classify([{ path: 'docs/b.md', status: 'R', from: 'docs/a.md' }]).reasons).toEqual([
      '改了檔名：docs/a.md → docs/b.md',
    ]);
  });

  test.each([
    ["test.skip('還沒修好', () => {"],
    ["describe.only('只跑這一組', () => {"],
    ["it.todo('之後再寫');"],
    ["xit('先關掉', () => {"],
    ["test.skipIf(slow)('很慢', () => {"],
    ['@pytest.mark.skip(reason="之後再修")'],
    ['@pytest.mark.skipif(sys.platform == "win32", reason="")'],
    ['@pytest.mark.xfail'],
    ['    pytest.skip("沒有資料")'],
    ['numpy = pytest.importorskip("numpy")'],
  ])('測試裡加了 %s 要人同意', (line) => {
    const path = line.includes('pytest') ? 'python/tests/test_a.py' : 'packages/geom/tests/a.test.ts';
    const verdict = classify([edit(path, [line])]);
    expect(verdict.small).toBe(false);
    expect(verdict.reasons[0]).toContain('不跑');
  });

  test('拿掉跳過的標記不擋', () => {
    expect(classify([edit('python/tests/test_a.py', [], ['@pytest.mark.skip'])]).small).toBe(true);
  });

  test('測試變少要人同意；改名（少一個、多一個）不算變少', () => {
    const fewer = classify([edit('python/tests/test_a.py', [], ['def test_gone():', '    assert False'])]);
    expect(fewer.small).toBe(false);
    expect(fewer.reasons[0]).toContain('少 1 個');
    const renamed = classify([
      edit('python/tests/test_a.py', ['def test_new_name():'], ['def test_old_name():']),
    ]);
    expect(renamed.small).toBe(true);
    const typescript = classify([
      edit('packages/geom/tests/a.test.ts', [], ["  test('拿掉的', () => {", "  it('也拿掉', () => {"]),
    ]);
    expect(typescript.reasons[0]).toContain('少 2 個');
  });

  test('沒有變更不算小改動', () => {
    expect(classify([])).toEqual({ small: false, reasons: ['沒有已經提交的變更'], docs: 0, tests: 0 });
  });

  test('沒列在表上的新資料夾落在「其他檔案」，也就是要人同意', () => {
    expect(kindOf('something-new/file.txt')).toEqual({ kind: 'other', area: '其他檔案' });
    expect(kindOf('docs/sub/page.md')).toEqual({ kind: 'doc' });
    expect(kindOf('apps/making/tests/page.test.ts')).toEqual({ kind: 'test' });
  });
});

describe('讀 git 的輸出', () => {
  test('新增、修改、刪除、改名', () => {
    const text = ['A\tdocs/new.md', 'M\tREADME.md', 'D\tdocs/old.md', 'R087\tdocs/a.md\tdocs/b.md', ''].join(
      '\n',
    );
    expect(parseNameStatus(text)).toEqual([
      { path: 'docs/new.md', status: 'A' },
      { path: 'README.md', status: 'M' },
      { path: 'docs/old.md', status: 'D' },
      { path: 'docs/b.md', status: 'R', from: 'docs/a.md' },
    ]);
  });

  test('複製與型別改變當成修改，用新的路徑判斷', () => {
    expect(parseNameStatus('C100\tdocs/a.md\tpython/shoemaker/a.py\nT\ttools/x.mjs\n')).toEqual([
      { path: 'python/shoemaker/a.py', status: 'M' },
      { path: 'tools/x.mjs', status: 'M' },
    ]);
  });
});

describe('給人看的結果', () => {
  test('小改動會提醒還要審，並指到規則', () => {
    const text = report(classify([edit('README.md')]));
    expect(text).toContain('小改動');
    expect(text).toContain('仍然要審');
    expect(text).toContain(RULE);
  });

  test('要人同意時列出原因，太多就只列前 20 項並說還有幾項', () => {
    const many = Array.from({ length: 25 }, (_, index) => edit(`python/shoemaker/m${String(index)}.py`));
    const text = report(classify(many));
    expect(text).toContain('要人同意');
    expect(text.split('\n').filter((line) => line.startsWith('- 動到'))).toHaveLength(20);
    expect(text).toContain('還有 5 項');
  });
});
