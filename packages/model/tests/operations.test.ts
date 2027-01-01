import { add, distance, pointAt, type Cubic, type Vec2 } from '@shoemaker/geom';
import { describe, expect, test } from 'vitest';
import {
  FormatError,
  REJECTIONS,
  apply,
  applyPatch,
  describeRejection,
  diagnose,
  invertPatch,
  parseOperation,
  parseShoeText,
  serializeShoe,
  type Locator,
  type Operation,
  type Outcome,
  type Shoe,
} from '../src/index';
import { catalog, example } from './fixtures';

const shoe = example();

/** 套用之後一定要成功；順便確認每個成功的操作都守住的幾件事。 */
function done(before: Shoe, operation: Operation, locate?: Locator): Extract<Outcome, { ok: true }> {
  const text = serializeShoe(before);
  const outcome = apply(before, parseOperation(operation), locate ? { locate } : {});
  if (!outcome.ok) throw new Error(`被拒絕了：${outcome.rejections.map(describeRejection).join('、')}`);
  // 原來的文件不變
  expect(serializeShoe(before)).toBe(text);
  // 修訂序號加一，新的文件不能修改，而且是標準寫法
  expect(outcome.shoe.revision).toBe(before.revision + 1);
  expect(Object.isFrozen(outcome.shoe)).toBe(true);
  expect(serializeShoe(parseShoeText(serializeShoe(outcome.shoe)))).toBe(serializeShoe(outcome.shoe));
  // 復原回到原樣（修訂序號除外），重做等於做一次
  const undone = applyPatch(outcome.shoe, invertPatch(outcome.patch));
  expect({ ...undone, revision: before.revision }).toEqual(before);
  expect(undone.revision).toBe(before.revision + 2);
  const redone = applyPatch(undone, outcome.patch);
  expect({ ...redone, revision: outcome.shoe.revision }).toEqual(outcome.shoe);
  return outcome;
}

function rejected(before: Shoe, operation: Operation, locate?: Locator) {
  const outcome = apply(before, parseOperation(operation), locate ? { locate } : {});
  if (outcome.ok) throw new Error('預期會被拒絕，但是做成了');
  return outcome.rejections;
}

function curveOf(document: Shoe, id: string): Cubic {
  const edge = document.edges[id];
  if (!edge || !('h1' in edge)) throw new Error(`${id} 不是地圖上的線`);
  const from = document.points[edge.from];
  const to = document.points[edge.to];
  if (!from || !to || !('at' in from) || !('at' in to)) throw new Error(`${id} 的端點不在地圖上`);
  return [from.at, add(from.at, edge.h1), add(to.at, edge.h2), to.at];
}

const SAMPLES = [0, 0.1, 0.25, 0.5, 0.75, 0.9, 1];

describe('加一條線', () => {
  test('連到已經有的點', () => {
    const { shoe: after, patch } = done(shoe, {
      op: 'add-edge',
      id: 'e_new',
      edge: { on: 'lateral', from: 'p_q1', to: 'p_h1', h1: [1, 2], h2: [-1, -2] },
    });
    expect(after.edges.e_new).toEqual({
      on: 'lateral',
      from: 'p_q1',
      to: 'p_h1',
      h1: [1, 2],
      h2: [-1, -2],
    });
    expect(patch).toHaveLength(1);
    expect(diagnose(after, { catalog })).toEqual([]);
  });

  test('一併新增端點，數字整理成檔案的精度', () => {
    const { shoe: after, patch } = done(shoe, {
      op: 'add-edge',
      id: 'e_new',
      edge: { on: 'lateral', from: 'p_n2', to: 'p_n1', h1: [0.0004, 0], h2: [0, 0], group: 'g_side' },
      points: { p_n2: { on: 'lateral', at: [10.12345, 20] }, p_n1: { on: 'feather-lateral', t: 0.1234567 } },
    });
    expect(after.points.p_n2).toEqual({ on: 'lateral', at: [10.123, 20] });
    expect(after.points.p_n1).toEqual({ on: 'feather-lateral', t: 0.123457 });
    expect(after.edges.e_new).toMatchObject({ h1: [0, 0], group: 'g_side' });
    expect(patch.map((change) => `${change.in}.${change.id}`)).toEqual([
      'points.p_n1',
      'points.p_n2',
      'edges.e_new',
    ]);
    expect(diagnose(after, { catalog })).toEqual([]);
  });

  test('沿著基準線的線', () => {
    const { shoe: after } = done(shoe, {
      op: 'add-edge',
      id: 'e_new',
      edge: { on: 'feather-medial', from: 'p_fm1', to: 'p_heel' },
    });
    expect(after.edges.e_new).toEqual({ on: 'feather-medial', from: 'p_fm1', to: 'p_heel' });
    expect(diagnose(after, { catalog })).toEqual([]);
  });

  test('放錯地圖的線照樣加得進去，由診斷提醒', () => {
    const { shoe: after } = done(shoe, {
      op: 'add-edge',
      id: 'e_new',
      edge: { on: 'medial', from: 'p_q1', to: 'p_q2', h1: [0, 0], h2: [0, 0] },
    });
    expect(diagnose(after, { catalog }).map((found) => found.code)).toEqual([
      'edge-endpoint-off-chart',
      'edge-endpoint-off-chart',
    ]);
  });

  test.each([
    [
      '線的代號已經有人用',
      { id: 'e_q1', from: 'p_q1', to: 'p_q2' },
      {},
      { code: 'id-in-use', about: 'e_q1' },
    ],
    ['端點不存在', { id: 'e_new', from: 'p_q1', to: 'p_zz' }, {}, { code: 'point-missing', about: 'p_zz' }],
    [
      '新增的點的代號已經有人用',
      { id: 'e_new', from: 'p_q1', to: 'p_q2' },
      { points: { p_q2: { on: 'lateral', at: [0, 0] } } },
      { code: 'id-in-use', about: 'p_q2' },
    ],
    [
      '群組不存在',
      { id: 'e_new', from: 'p_q1', to: 'p_q2', group: 'g_zz' },
      {},
      { code: 'group-missing', about: 'g_zz' },
    ],
  ] as const)('拒絕：%s', (_name, { id, ...ends }, extra, expected) => {
    expect(
      rejected(shoe, {
        op: 'add-edge',
        id,
        edge: { on: 'lateral', h1: [0, 0], h2: [0, 0], ...ends },
        ...extra,
      }),
    ).toEqual([expected]);
  });
});

describe('移動節點', () => {
  test('在地圖上移動', () => {
    const { shoe: after, patch } = done(shoe, {
      op: 'move-point',
      id: 'p_q1',
      to: { on: 'lateral', at: [121.23456, 23] },
    });
    expect(after.points.p_q1).toEqual({ on: 'lateral', at: [121.235, 23] });
    expect(patch).toEqual([
      {
        in: 'points',
        id: 'p_q1',
        before: { on: 'lateral', at: [120, 22.5] },
        after: { on: 'lateral', at: [121.235, 23] },
      },
    ]);
  });

  test('控制點跟著節點走：線的資料不變', () => {
    const { shoe: after } = done(shoe, {
      op: 'move-point',
      id: 'p_q1',
      to: { on: 'lateral', at: [100, 10] },
    });
    expect(after.edges).toEqual(shoe.edges);
    expect(curveOf(after, 'e_q1')[1]).toEqual([115, 6]);
  });

  test('從地圖上改掛到基準線上', () => {
    const { shoe: after } = done(shoe, {
      op: 'move-point',
      id: 'p_b1',
      to: { on: 'feather-lateral', t: 0.2 },
    });
    expect(after.points.p_b1).toEqual({ on: 'feather-lateral', t: 0.2 });
    expect(diagnose(after, { catalog })).toEqual([]);
  });

  test('在基準線上滑動', () => {
    const { shoe: after } = done(shoe, {
      op: 'move-point',
      id: 'p_vamp',
      to: { on: 'front-center', t: 0.4 },
    });
    expect(after.points.p_vamp).toEqual({ on: 'front-center', t: 0.4 });
  });

  test('拒絕：點不存在', () => {
    expect(rejected(shoe, { op: 'move-point', id: 'p_zz', to: { on: 'lateral', at: [0, 0] } })).toEqual([
      { code: 'point-missing', about: 'p_zz' },
    ]);
  });

  test('拒絕：移到原地（包含四捨五入之後等於原地）', () => {
    expect(
      rejected(shoe, { op: 'move-point', id: 'p_q1', to: { on: 'lateral', at: [120.0004, 22.5] } }),
    ).toEqual([{ code: 'no-change', about: 'p_q1' }]);
  });
});

describe('切斷一條線', () => {
  const split: Operation = { op: 'split-edge', id: 'e_q1', t: 0.4, point: 'p_mid', edge: 'e_q1b' };

  test('兩段接起來還是原來那條曲線', () => {
    const original = curveOf(shoe, 'e_q1');
    const { shoe: after } = done(shoe, split);
    const first = curveOf(after, 'e_q1');
    const second = curveOf(after, 'e_q1b');
    for (const s of SAMPLES) {
      // 控制點存到 0.001 公釐，所以容許 0.002
      expect(distance(pointAt(first, s), pointAt(original, 0.4 * s))).toBeLessThan(0.002);
      expect(distance(pointAt(second, s), pointAt(original, 0.4 + 0.6 * s))).toBeLessThan(0.002);
    }
    const middle = after.points.p_mid;
    expect(middle && 'at' in middle ? distance(middle.at, pointAt(original, 0.4)) : 1).toBeLessThan(0.001);
  });

  test('原來的線留下前半段，新的線是後半段，兩段都留在原來的群組', () => {
    const { shoe: after, patch } = done(shoe, split);
    expect(after.edges.e_q1).toMatchObject({ from: 'p_q1', to: 'p_mid', group: 'g_side' });
    expect(after.edges.e_q1b).toMatchObject({ from: 'p_mid', to: 'p_q2', group: 'g_side' });
    expect(patch.map((change) => `${change.in}.${change.id}`)).toEqual([
      'points.p_mid',
      'edges.e_q1',
      'edges.e_q1b',
      'parts.part_overlay',
    ]);
  });

  test('線的用途也帶到兩段', () => {
    const { shoe: after } = done(shoe, {
      op: 'split-edge',
      id: 'e_bite',
      t: 0.5,
      point: 'p_mid',
      edge: 'e_bite2',
    });
    expect(after.edges.e_bite).toMatchObject({ role: 'bite-line' });
    expect(after.edges.e_bite2).toMatchObject({ role: 'bite-line' });
  });

  test('順著走的邊界：前半段在前', () => {
    const { shoe: after } = done(shoe, split);
    expect(after.parts.part_overlay?.boundary).toEqual([
      { edge: 'e_q1', dir: 1 },
      { edge: 'e_q1b', dir: 1 },
      { edge: 'e_q2', dir: 1 },
      { edge: 'e_q3', dir: 1 },
    ]);
    expect(diagnose(after, { catalog })).toEqual([]);
  });

  test('挖空的邊界也會跟著改', () => {
    const { shoe: after } = done(shoe, {
      op: 'split-edge',
      id: 'e_h2',
      t: 0.5,
      point: 'p_mid',
      edge: 'e_h2b',
    });
    expect(after.parts.part_overlay?.holes).toEqual([
      [
        { edge: 'e_h1', dir: 1 },
        { edge: 'e_h2', dir: 1 },
        { edge: 'e_h2b', dir: 1 },
      ],
    ]);
    expect(diagnose(after, { catalog })).toEqual([]);
  });

  test('沿基準線的線：接點在兩端比例的中間；倒著走的邊界後半段在前', () => {
    const { shoe: after } = done(shoe, {
      op: 'split-edge',
      id: 'e_fltoe',
      t: 0.5,
      point: 'p_mid',
      edge: 'e_fl2',
    });
    // 鞋頭點在外側楦底線上是 t = 0，另一端是 0.28
    expect(after.points.p_mid).toEqual({ on: 'feather-lateral', t: 0.14 });
    expect(after.edges.e_fltoe).toEqual({ on: 'feather-lateral', from: 'p_toe', to: 'p_mid' });
    expect(after.edges.e_fl2).toEqual({ on: 'feather-lateral', from: 'p_mid', to: 'p_fl1' });
    expect(after.parts.part_toecap?.boundary).toEqual([
      { edge: 'e_capl', dir: 1 },
      { edge: 'e_fl2', dir: -1 },
      { edge: 'e_fltoe', dir: -1 },
      { edge: 'e_fmtoe', dir: 1 },
      { edge: 'e_capm', dir: -1 },
    ]);
    expect(diagnose(after, { catalog })).toEqual([]);
  });

  test('兩個零件共用的線：兩邊的邊界都改，方向各自正確', () => {
    const locate: Locator = (line, t, chart) => {
      expect(chart).toBe('lateral');
      return line === 'front-center' ? [30 + t * 100, 60] : [40 + t * 200, 0];
    };
    const { shoe: after, patch } = done(
      shoe,
      { op: 'split-edge', id: 'e_capl', t: 0.5, point: 'p_mid', edge: 'e_capl2' },
      locate,
    );
    expect(patch.map((change) => `${change.in}.${change.id}`)).toEqual([
      'points.p_mid',
      'edges.e_capl',
      'edges.e_capl2',
      'parts.part_quarter',
      'parts.part_toecap',
    ]);
    expect(after.parts.part_quarter?.boundary.slice(0, 2)).toEqual([
      { edge: 'e_capl2', dir: -1 },
      { edge: 'e_capl', dir: -1 },
    ]);
    expect(after.parts.part_toecap?.boundary.slice(0, 2)).toEqual([
      { edge: 'e_capl', dir: 1 },
      { edge: 'e_capl2', dir: 1 },
    ]);
    expect(diagnose(after, { catalog })).toEqual([]);

    // 端點在基準線上：位置由鞋楦套件提供，這裡用假的位置確認曲線沒變
    const start: Vec2 = [62, 60];
    const end: Vec2 = [96, 0];
    const original: Cubic = [start, add(start, [-8.5, -12]), add(end, [4, 15.25]), end];
    const first = after.edges.e_capl;
    const middle = after.points.p_mid;
    if (!first || !('h1' in first) || !middle || !('at' in middle)) throw new Error('切出來的不是地圖上的線');
    const head: Cubic = [start, add(start, first.h1), add(middle.at, first.h2), middle.at];
    for (const s of SAMPLES) {
      expect(distance(pointAt(head, s), pointAt(original, 0.5 * s))).toBeLessThan(0.002);
    }
  });

  test('拒絕：端點在基準線上，又沒有鞋楦可以問位置', () => {
    expect(
      rejected(shoe, { op: 'split-edge', id: 'e_capl', t: 0.5, point: 'p_mid', edge: 'e_capl2' }),
    ).toEqual([{ code: 'cannot-locate', about: 'p_vamp' }]);
  });

  test('拒絕：鞋楦答不出位置', () => {
    const nowhere: Locator = () => null;
    expect(
      rejected(shoe, { op: 'split-edge', id: 'e_capl', t: 0.5, point: 'p_mid', edge: 'e_capl2' }, nowhere),
    ).toEqual([{ code: 'cannot-locate', about: 'p_vamp' }]);
  });

  test.each([
    ['線不存在', { id: 'e_zz', point: 'p_mid', edge: 'e_new' }, { code: 'edge-missing', about: 'e_zz' }],
    [
      '新的點的代號已經有人用',
      { id: 'e_q1', point: 'p_q3', edge: 'e_new' },
      { code: 'id-in-use', about: 'p_q3' },
    ],
    [
      '新的線的代號已經有人用',
      { id: 'e_q1', point: 'p_mid', edge: 'e_q2' },
      { code: 'id-in-use', about: 'e_q2' },
    ],
  ] as const)('拒絕：%s', (_name, ids, expected) => {
    expect(rejected(shoe, { op: 'split-edge', t: 0.5, ...ids })).toEqual([expected]);
  });

  test.each([0, 1, -0.1, 1.5])('切的位置要在兩端之間：%s 不行', (t) => {
    expect(() => parseOperation({ ...split, t })).toThrow(FormatError);
  });
});

describe('建立零件', () => {
  const boundary = [
    { edge: 'e_h1', dir: 1 },
    { edge: 'e_h2', dir: 1 },
  ] as const;

  test('用已經有的線圍出一個零件', () => {
    const { shoe: after } = done(shoe, {
      op: 'create-part',
      id: 'part_new',
      part: { code: 'UP-008', layer: 4, group: 'g_side', boundary },
    });
    expect(after.parts.part_new).toEqual({ code: 'UP-008', layer: 4, group: 'g_side', boundary });
    expect(diagnose(after, { catalog })).toEqual([]);
  });

  test('還沒封口、還沒指定種類的零件也建得起來，由診斷提醒', () => {
    const { shoe: after } = done(shoe, {
      op: 'create-part',
      id: 'part_new',
      part: { layer: 0, boundary: [{ edge: 'e_bite', dir: 1 }] },
    });
    expect(diagnose(after, { catalog })).toEqual([
      { code: 'part-code-missing', at: 'parts.part_new' },
      { code: 'part-boundary-open', at: 'parts.part_new', about: 'e_bite' },
    ]);
  });

  test.each([
    ['零件的代號已經有人用', 'part_toecap', {}, { code: 'id-in-use', about: 'part_toecap' }],
    [
      '邊界用到不存在的線',
      'part_new',
      { boundary: [{ edge: 'e_zz', dir: 1 }] },
      { code: 'edge-missing', about: 'e_zz' },
    ],
    [
      '挖空用到不存在的線',
      'part_new',
      { holes: [[{ edge: 'e_zy', dir: -1 }]] },
      { code: 'edge-missing', about: 'e_zy' },
    ],
    ['群組不存在', 'part_new', { group: 'g_zz' }, { code: 'group-missing', about: 'g_zz' }],
  ] as const)('拒絕：%s', (_name, id, extra, expected) => {
    expect(rejected(shoe, { op: 'create-part', id, part: { layer: 0, boundary, ...extra } })).toEqual([
      expected,
    ]);
  });
});

describe('指定材料與顏色', () => {
  test('只指定顏色', () => {
    const { shoe: after } = done(shoe, {
      op: 'assign',
      colorway: 'cw_b',
      part: 'part_quarter',
      color: '#112233',
    });
    expect(after.colorways.cw_b?.assign).toEqual({
      part_quarter: { color: '#112233' },
      part_toecap: { color: '#a03020' },
    });
  });

  test('用設計檔裡已經有的材料；沒提到的顏色不動', () => {
    const { shoe: after, patch } = done(shoe, {
      op: 'assign',
      colorway: 'cw_b',
      part: 'part_toecap',
      material: 'm_tpu',
    });
    expect(after.colorways.cw_b?.assign.part_toecap).toEqual({ material: 'm_tpu', color: '#a03020' });
    expect(patch.map((change) => change.in)).toEqual(['colorways']);
  });

  test('第一次用到的材料，規格一併內嵌到設計檔', () => {
    const { shoe: after, patch } = done(shoe, {
      op: 'assign',
      colorway: 'cw_a',
      part: 'part_toecap',
      material: 'm_knit',
      spec: { class: 'knit', name: '針織布' },
    });
    expect(after.materials.m_knit).toEqual({ class: 'knit', name: '針織布' });
    expect(after.colorways.cw_a?.assign.part_toecap).toEqual({ material: 'm_knit', color: '#2b2b2b' });
    expect(patch.map((change) => `${change.in}.${change.id}`)).toEqual([
      'materials.m_knit',
      'colorways.cw_a',
    ]);
    expect(diagnose(after, { catalog })).toEqual([]);
  });

  test('附上的規格和設計檔裡的一樣時，不重複內嵌', () => {
    const { patch } = done(shoe, {
      op: 'assign',
      colorway: 'cw_b',
      part: 'part_toecap',
      material: 'm_mesh',
      spec: { name: '工程網布', class: 'mesh' },
    });
    expect(patch.map((change) => change.in)).toEqual(['colorways']);
  });

  test('寫 null 是清掉；兩個都清掉時，這個零件從配色方案裡消失', () => {
    const cleared = done(shoe, { op: 'assign', colorway: 'cw_a', part: 'part_toecap', material: null });
    expect(cleared.shoe.colorways.cw_a?.assign.part_toecap).toEqual({ color: '#2b2b2b' });
    const emptied = done(cleared.shoe, { op: 'assign', colorway: 'cw_a', part: 'part_toecap', color: null });
    expect(Object.keys(emptied.shoe.colorways.cw_a?.assign ?? {})).toEqual(['part_overlay', 'part_quarter']);
    // 材料的規格留在設計檔裡：別的配色方案可能還在用，復原時也才找得回來
    expect(emptied.shoe.materials.m_synth).toEqual({ class: 'synthetic-leather', name: '合成皮 1.2 mm' });
  });

  test.each([
    [
      '配色方案不存在',
      { colorway: 'cw_zz', part: 'part_toecap', color: '#000000' },
      { code: 'colorway-missing', about: 'cw_zz' },
    ],
    [
      '零件不存在',
      { colorway: 'cw_a', part: 'part_zz', color: '#000000' },
      { code: 'part-missing', about: 'part_zz' },
    ],
    [
      '沒見過的材料又沒附規格',
      { colorway: 'cw_a', part: 'part_toecap', material: 'm_zz' },
      { code: 'material-missing', about: 'm_zz' },
    ],
    [
      '同一個代號、內容不同的材料',
      {
        colorway: 'cw_a',
        part: 'part_toecap',
        material: 'm_mesh',
        spec: { class: 'knit', name: '工程網布' },
      },
      { code: 'material-conflict', about: 'm_mesh' },
    ],
    [
      '內容沒有改變',
      { colorway: 'cw_a', part: 'part_toecap', material: 'm_synth', color: '#2b2b2b' },
      { code: 'no-change', about: 'part_toecap' },
    ],
    [
      '清掉本來就沒有的',
      { colorway: 'cw_b', part: 'part_overlay', material: null, color: null },
      { code: 'no-change', about: 'part_overlay' },
    ],
    ['什麼都沒指定', { colorway: 'cw_a', part: 'part_toecap' }, { code: 'no-change', about: 'part_toecap' }],
  ] as const)('拒絕：%s', (_name, fields, expected) => {
    expect(rejected(shoe, { op: 'assign', ...fields })).toEqual([expected]);
  });
});

describe('操作的形狀', () => {
  test('可以帶格式名稱，方便存成檔案', () => {
    expect(
      parseOperation({
        format: 'shoemaker.operation',
        op: 'move-point',
        id: 'p_q1',
        to: { on: 'lateral', at: [0, 0] },
      }),
    ).toMatchObject({ op: 'move-point' });
  });

  test.each([
    ['不認得的操作', { op: 'delete-everything' }],
    ['多了欄位', { op: 'move-point', id: 'p_q1', to: { on: 'lateral', at: [0, 0] }, force: true }],
    ['代號的前綴不對', { op: 'move-point', id: 'e_q1', to: { on: 'lateral', at: [0, 0] } }],
    ['少了參數', { op: 'create-part', id: 'part_new' }],
    ['顏色的格式不對', { op: 'assign', colorway: 'cw_a', part: 'part_toecap', color: 'red' }],
  ])('拒絕：%s', (_name, input) => {
    expect(() => parseOperation(input)).toThrow(FormatError);
    // 沒有先檢查就直接套用也過不了：操作層自己會再檢查一次，文件不會被形狀不對的操作改到
    const text = serializeShoe(shoe);
    expect(() => apply(shoe, input as unknown as Operation)).toThrow(FormatError);
    expect(serializeShoe(shoe)).toBe(text);
  });

  test('座標不是數字的操作，就算繞過型別也套用不了', () => {
    const broken = { op: 'move-point', id: 'p_q1', to: { on: 'lateral', at: [Number.NaN, 0] } };
    expect(() => apply(shoe, broken as unknown as Operation)).toThrow(FormatError);
  });

  test('每一種拒絕的原因都有說明', () => {
    for (const [code, zh] of Object.entries(REJECTIONS)) {
      expect(zh.length, code).toBeGreaterThan(0);
    }
    expect(describeRejection({ code: 'point-missing', about: 'p_zz' })).toBe('找不到這個點（p_zz）');
  });
});

describe('差異', () => {
  test('套在別的文件上會出錯，不會默默弄壞設計', () => {
    const moved = done(shoe, { op: 'move-point', id: 'p_q1', to: { on: 'lateral', at: [1, 1] } });
    expect(() => applyPatch(moved.shoe, moved.patch)).toThrow('points.p_q1 現在的內容和差異記錄的不一樣');
    const added = done(shoe, {
      op: 'add-edge',
      id: 'e_new',
      edge: { on: 'lateral', from: 'p_q1', to: 'p_q2', h1: [0, 0], h2: [0, 0] },
    });
    expect(() => applyPatch(added.shoe, added.patch)).toThrow('edges.e_new');
    expect(() => applyPatch(shoe, invertPatch(added.patch))).toThrow('edges.e_new');
  });

  test('反過來兩次就是原來的差異', () => {
    const { patch } = done(shoe, { op: 'split-edge', id: 'e_q1', t: 0.4, point: 'p_mid', edge: 'e_q1b' });
    expect(invertPatch(invertPatch(patch))).toEqual(patch);
  });
});
