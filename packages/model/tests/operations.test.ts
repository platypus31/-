import { add, distance, pointAt, type Cubic, type Vec2 } from '@shoemaker/geom';
import { describe, expect, test } from 'vitest';
import {
  BATCH_LIMIT,
  FormatError,
  REJECTIONS,
  apply,
  applyPatch,
  describeRejection,
  diagnose,
  invertPatch,
  parseOperation,
  parseShoe,
  parseShoeText,
  perform,
  serializeShoe,
  startHistory,
  undo,
  type Locator,
  type Operation,
  type Outcome,
  type Patch,
  type Shoe,
  type SingleOperation,
} from '../src/index';
import { applyEdits, catalog, example, fixtureJson, validPath } from './fixtures';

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

describe('改控制桿', () => {
  test('兩支一起改，數字整理成檔案的精度；端點不動', () => {
    const { shoe: after, patch } = done(shoe, {
      op: 'set-handles',
      id: 'e_q1',
      h1: [16.00049, -4.5],
      h2: [-10, -6.0004],
    });
    expect(after.edges.e_q1).toEqual({
      on: 'lateral',
      from: 'p_q1',
      to: 'p_q2',
      h1: [16, -4.5],
      h2: [-10, -6],
      group: 'g_side',
    });
    expect(patch).toEqual([{ in: 'edges', id: 'e_q1', before: shoe.edges.e_q1, after: after.edges.e_q1 }]);
    expect(after.points).toEqual(shoe.points);
    expect(diagnose(after, { catalog })).toEqual([]);
  });

  test('只改一支，另一支不動；線的用途與群組都留著', () => {
    const { shoe: after } = done(shoe, { op: 'set-handles', id: 'e_bite', h2: [-50, 2] });
    expect(after.edges.e_bite).toEqual({
      on: 'lateral',
      from: 'p_b1',
      to: 'p_b2',
      h1: [55, 4],
      h2: [-50, 2],
      role: 'bite-line',
    });
    const first = done(shoe, { op: 'set-handles', id: 'e_q1', h1: [1, 1] });
    expect(first.shoe.edges.e_q1).toMatchObject({ h1: [1, 1], h2: [-12, -6], group: 'g_side' });
  });

  test.each([
    ['線不存在', { id: 'e_zz', h1: [0, 0] }, { code: 'edge-missing', about: 'e_zz' }],
    ['沿著基準線走的線沒有控制桿', { id: 'e_fc', h1: [1, 1] }, { code: 'not-a-curve', about: 'e_fc' }],
    ['內容沒有改變', { id: 'e_q1', h1: [15, -4], h2: [-12, -6] }, { code: 'no-change', about: 'e_q1' }],
    ['四捨五入之後沒有改變', { id: 'e_q1', h1: [15.0004, -4] }, { code: 'no-change', about: 'e_q1' }],
    ['兩支都沒寫', { id: 'e_q1' }, { code: 'no-change', about: 'e_q1' }],
  ] as const)('拒絕：%s', (_name, fields, expected) => {
    expect(rejected(shoe, { op: 'set-handles', ...fields })).toEqual([expected]);
  });

  test.each([
    ['控制桿只有一個數字', { op: 'set-handles', id: 'e_q1', h1: [1] }],
    ['控制桿超過座標的上限', { op: 'set-handles', id: 'e_q1', h1: [10001, 0] }],
    ['代號是點的', { op: 'set-handles', id: 'p_q1', h1: [1, 1] }],
  ])('形狀不對：%s', (_name, input) => {
    expect(() => parseOperation(input)).toThrow(FormatError);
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
      'details.d_bead',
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
      'details.d_punch',
      'details.d_st1',
      'details.d_st2',
    ]);
    expect(after.details.d_st1).toMatchObject({ edges: ['e_capl', 'e_capl2', 'e_capm'] });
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

  test('端點是往裡偏的點：問位置時把偏的距離一起給鞋楦', () => {
    const asked: (number | undefined)[] = [];
    const locate: Locator = (line, t, chart, inset) => {
      asked.push(inset);
      expect([line, chart]).toEqual(['front-center', 'lateral']);
      return [30 + t * 100, 60 - (inset ?? 0)];
    };
    const { shoe: after } = done(
      shoe,
      { op: 'split-edge', id: 'e_st1', t: 0.5, point: 'p_mid', edge: 'e_st1b' },
      locate,
    );
    expect(asked).toEqual([9, 9]);
    // p_s1 在 [64, 51]、p_s2 在 [84, 51]，控制桿是 [8, 1]、[-8, 1]：中點在 [74, 51.75]
    expect(after.points.p_mid).toEqual({ on: 'lateral', at: [74, 51.75] });
    expect(after.edges.e_st1).toMatchObject({ from: 'p_s1', to: 'p_mid' });
    expect(after.edges.e_st1b).toMatchObject({ from: 'p_mid', to: 'p_s2' });
    expect(after.parts.part_eyestay?.boundary).toEqual([
      { edge: 'e_st1', dir: 1 },
      { edge: 'e_st1b', dir: 1 },
      { edge: 'e_st2', dir: 1 },
    ]);
    // 鞋眼沿著的邊補上後半段，位置才不會變；沒指定邊的車線（整圈）不用動
    expect(after.details.d_eyes).toEqual({ ...shoe.details.d_eyes, edges: ['e_st1', 'e_st1b'] });
    expect(after.details.d_st3).toEqual(shoe.details.d_st3);
  });

  test('沿著這條線走的細節補上後半段，涵蓋的範圍和切之前一樣', () => {
    const { shoe: after, patch } = done(shoe, {
      op: 'split-edge',
      id: 'e_q1',
      t: 0.5,
      point: 'p_mid',
      edge: 'e_q1b',
    });
    expect(after.details.d_bead).toEqual({ ...shoe.details.d_bead, edges: ['e_q1', 'e_q1b', 'e_q2'] });
    expect(patch.filter((change) => change.in === 'details').map((change) => change.id)).toEqual(['d_bead']);
    expect(diagnose(after, { catalog })).toEqual([]);
  });

  test('要讓開這條線的花樣、沿著它的壓線也一起補', () => {
    const locate: Locator = (line, t) => (line === 'front-center' ? [30 + t * 100, 60] : [40 + t * 200, 0]);
    const { shoe: after, patch } = done(
      shoe,
      { op: 'split-edge', id: 'e_top', t: 0.4, point: 'p_mid', edge: 'e_top2' },
      locate,
    );
    const grid = shoe.details.d_grid;
    if (grid?.kind !== 'pattern') throw new Error('範例的 d_grid 應該是整片花樣');
    expect(after.details.d_grid).toEqual({ ...grid, clear: { ...grid.clear, edges: ['e_top', 'e_top2'] } });
    expect(after.details.d_emboss).toEqual({ ...shoe.details.d_emboss, edges: ['e_top', 'e_top2'] });
    expect(patch.filter((change) => change.in === 'details').map((change) => change.id)).toEqual([
      'd_emboss',
      'd_grid',
    ]);
    // 細節提到的線都還在零件的邊界上
    expect(diagnose(after, { catalog })).toEqual([]);
  });

  test('拒絕：端點是往裡偏的點，又沒有鞋楦可以問位置', () => {
    expect(rejected(shoe, { op: 'split-edge', id: 'e_st1', t: 0.5, point: 'p_mid', edge: 'e_st1b' })).toEqual(
      [{ code: 'cannot-locate', about: 'p_s1' }],
    );
  });

  test('沒偏的點不會多給鞋楦一個參數', () => {
    const counts: number[] = [];
    const locate: Locator = (...parameters) => {
      counts.push(parameters.length);
      const [line, t] = parameters;
      return line === 'front-center' ? [30 + t * 100, 60] : [40 + t * 200, 0];
    };
    done(shoe, { op: 'split-edge', id: 'e_capl', t: 0.5, point: 'p_mid', edge: 'e_capl2' }, locate);
    expect(counts).toEqual([3, 3]);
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
    expect(Object.keys(emptied.shoe.colorways.cw_a?.assign ?? {})).toEqual([
      'part_collar',
      'part_eyestay',
      'part_overlay',
      'part_quarter',
    ]);
    // 材料的規格留在設計檔裡：別的配色方案可能還在用，復原時也才找得回來
    expect(emptied.shoe.materials.m_synth).toEqual({ class: 'synthetic-leather', name: '合成皮 1.2 mm' });
  });

  test('指定色號；沒提到的材料與顏色不動', () => {
    const { shoe: after, patch } = done(shoe, {
      op: 'assign',
      colorway: 'cw_a',
      part: 'part_toecap',
      swatch: { code: 'K-120', system: '示範色卡' },
    });
    expect(after.colorways.cw_a?.assign.part_toecap).toEqual({
      material: 'm_synth',
      color: '#2b2b2b',
      swatch: { system: '示範色卡', code: 'K-120' },
    });
    expect(patch.map((change) => change.in)).toEqual(['colorways']);
    // 配色方案其他的部分（細節、鞋底、車線、鞋帶的顏色）不動
    expect({ ...after.colorways.cw_a, assign: {} }).toEqual({ ...shoe.colorways.cw_a, assign: {} });
  });

  test('色號寫 null 是清掉，近似色留著；沒寫就不動', () => {
    const cleared = done(shoe, { op: 'assign', colorway: 'cw_a', part: 'part_quarter', swatch: null });
    expect(cleared.shoe.colorways.cw_a?.assign.part_quarter).toEqual({
      material: 'm_mesh',
      color: '#e8e8e8',
    });
    const recolored = done(shoe, { op: 'assign', colorway: 'cw_a', part: 'part_quarter', color: '#101010' });
    expect(recolored.shoe.colorways.cw_a?.assign.part_quarter).toEqual({
      material: 'm_mesh',
      color: '#101010',
      swatch: { system: '示範色卡', code: 'N-210' },
    });
  });

  test('只有色號的零件：清掉色號就從配色方案裡消失', () => {
    const only = done(shoe, {
      op: 'assign',
      colorway: 'cw_b',
      part: 'part_collar',
      swatch: { system: '示範色卡', code: 'B-300' },
    });
    expect(only.shoe.colorways.cw_b?.assign.part_collar).toEqual({
      swatch: { system: '示範色卡', code: 'B-300' },
    });
    const emptied = done(only.shoe, { op: 'assign', colorway: 'cw_b', part: 'part_collar', swatch: null });
    expect(Object.keys(emptied.shoe.colorways.cw_b?.assign ?? {})).toEqual(['part_toecap']);
  });

  test.each([
    [
      '配色方案不存在',
      { colorway: 'cw_zz', part: 'part_toecap', color: '#000000' },
      { code: 'colorway-missing', about: 'cw_zz' },
    ],
    [
      '色號沒有改變',
      { colorway: 'cw_a', part: 'part_quarter', swatch: { system: '示範色卡', code: 'N-210' } },
      { code: 'no-change', about: 'part_quarter' },
    ],
    [
      '清掉本來就沒有的色號',
      { colorway: 'cw_a', part: 'part_toecap', swatch: null },
      { code: 'no-change', about: 'part_toecap' },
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

describe('刪除', () => {
  const ids = (patch: Patch) => patch.map((change) => `${change.in}.${change.id}`);

  test('刪一個細節：配色方案裡它的顏色一起清掉', () => {
    const { shoe: after, patch } = done(shoe, { op: 'remove', details: ['d_bead'] });
    expect(Object.hasOwn(after.details, 'd_bead')).toBe(false);
    expect(Object.keys(after.colorways.cw_a?.details ?? {})).toEqual(['d_eyes', 'd_print', 'd_st1']);
    expect(ids(patch)).toEqual(['colorways.cw_a', 'details.d_bead']);
    expect(diagnose(after, { catalog })).toEqual([]);
  });

  test('刪一個零件和它上面的細節：配色方案裡的材料與顏色一起清掉，線和點留著', () => {
    const { shoe: after, patch } = done(shoe, {
      op: 'remove',
      parts: ['part_eyestay'],
      details: ['d_tack', 'd_st3', 'd_eyes'],
    });
    expect(Object.keys(after.parts)).toEqual(['part_collar', 'part_overlay', 'part_quarter', 'part_toecap']);
    expect(Object.keys(after.colorways.cw_a?.assign ?? {})).toEqual([
      'part_collar',
      'part_overlay',
      'part_quarter',
      'part_toecap',
    ]);
    expect(Object.keys(after.colorways.cw_a?.details ?? {})).toEqual(['d_bead', 'd_print', 'd_st1']);
    // 沒有別的配色方案提到它們，就不會出現在差異裡
    expect(ids(patch)).toEqual([
      'colorways.cw_a',
      'details.d_eyes',
      'details.d_st3',
      'details.d_tack',
      'parts.part_eyestay',
    ]);
    expect(after.edges).toEqual(shoe.edges);
    expect(after.points).toEqual(shoe.points);
    expect(diagnose(after, { catalog })).toEqual([]);
  });

  test('連線和點一起刪：先拿掉用別人的，再拿掉被用的', () => {
    const { shoe: after, patch } = done(shoe, {
      op: 'remove',
      points: ['p_s2', 'p_s1'],
      edges: ['e_st1', 'e_st2'],
      parts: ['part_eyestay'],
      details: ['d_eyes', 'd_st3', 'd_tack'],
    });
    expect(ids(patch)).toEqual([
      'colorways.cw_a',
      'details.d_eyes',
      'details.d_st3',
      'details.d_tack',
      'parts.part_eyestay',
      'edges.e_st1',
      'edges.e_st2',
      'points.p_s1',
      'points.p_s2',
    ]);
    expect(diagnose(after, { catalog })).toEqual([]);
  });

  test('復原之後，配色方案裡被清掉的項目也回來', () => {
    const start = startHistory(shoe);
    const removed = perform(start, parseOperation({ op: 'remove', parts: ['part_collar'] }));
    if (!removed.ok) throw new Error('應該刪得掉');
    expect(removed.history.shoe.colorways.cw_a?.assign.part_collar).toBeUndefined();
    const back = undo(removed.history);
    expect(back?.shoe.colorways.cw_a?.assign.part_collar).toEqual({ material: 'm_mesh', color: '#3a3a3a' });
    expect(back && { ...back.shoe, revision: shoe.revision }).toEqual(shoe);
  });

  test('只刪線：沒人用的點留著，由診斷提醒', () => {
    const { shoe: after } = done(shoe, { op: 'remove', edges: ['e_bite'] });
    expect(diagnose(after, { catalog })).toEqual([
      { code: 'point-unused', at: 'points.p_b1' },
      { code: 'point-unused', at: 'points.p_b2' },
    ]);
  });

  test('刪一個沒有成員的群組', () => {
    const grouped = parseShoe(
      applyEdits(fixtureJson(validPath('toe-cap')), [{ set: '/groups/g_x', value: { name: '空的' } }]),
    );
    const { shoe: after, patch } = done(grouped, { op: 'remove', groups: ['g_x'] });
    expect(Object.keys(after.groups)).toEqual(['g_deco', 'g_side']);
    expect(ids(patch)).toEqual(['groups.g_x']);
  });

  test('同一個代號列了兩次，只刪一次', () => {
    const { patch } = done(shoe, { op: 'remove', details: ['d_st2', 'd_st2'] });
    expect(ids(patch)).toEqual(['details.d_st2']);
  });

  test('材料的規格留著：別的地方可能還在用，復原時也才找得回來', () => {
    const { shoe: after } = done(shoe, { op: 'remove', details: ['d_st1'] });
    expect(after.materials.m_thread).toEqual(shoe.materials.m_thread);
  });

  test.each([
    ['點不存在', { points: ['p_zz'] }, [{ code: 'point-missing', about: 'p_zz' }]],
    ['線不存在', { edges: ['e_zz'] }, [{ code: 'edge-missing', about: 'e_zz' }]],
    ['零件不存在', { parts: ['part_zz'] }, [{ code: 'part-missing', about: 'part_zz' }]],
    ['細節不存在', { details: ['d_zz'] }, [{ code: 'detail-missing', about: 'd_zz' }]],
    ['群組不存在', { groups: ['g_zz'] }, [{ code: 'group-missing', about: 'g_zz' }]],
    [
      '好幾個不存在的一次說完',
      { points: ['p_zz', 'p_q1'], details: ['d_zz'], groups: ['g_zz'] },
      [
        { code: 'point-missing', about: 'p_zz' },
        { code: 'detail-missing', about: 'd_zz' },
        { code: 'group-missing', about: 'g_zz' },
      ],
    ],
    [
      '點還有留下來的線在用',
      { points: ['p_q1'] },
      [
        { code: 'still-used', about: 'e_q1' },
        { code: 'still-used', about: 'e_q3' },
      ],
    ],
    ['線還有零件的挖空在用', { edges: ['e_h1'] }, [{ code: 'still-used', about: 'part_overlay' }]],
    [
      '線還有零件的邊界、沿著它走的細節、要讓開它的花樣在用',
      { edges: ['e_top'] },
      [
        { code: 'still-used', about: 'part_quarter' },
        { code: 'still-used', about: 'd_emboss' },
        { code: 'still-used', about: 'd_grid' },
      ],
    ],
    [
      '零件還有細節做在上面',
      { parts: ['part_toecap'] },
      [
        { code: 'still-used', about: 'd_perf' },
        { code: 'still-used', about: 'd_punch' },
        { code: 'still-used', about: 'd_st1' },
        { code: 'still-used', about: 'd_st2' },
      ],
    ],
    [
      '群組還有線、零件、細節在裡面',
      { groups: ['g_side'] },
      [
        { code: 'still-used', about: 'e_h1' },
        { code: 'still-used', about: 'e_h2' },
        { code: 'still-used', about: 'e_q1' },
        { code: 'still-used', about: 'e_q2' },
        { code: 'still-used', about: 'e_q3' },
        { code: 'still-used', about: 'part_overlay' },
        { code: 'still-used', about: 'd_bead' },
      ],
    ],
    [
      '零件和細節一起刪了，但細節用到的線還在別的零件上：只有線不能刪',
      { edges: ['e_capl'], parts: ['part_toecap'], details: ['d_perf', 'd_punch', 'd_st1', 'd_st2'] },
      [{ code: 'still-used', about: 'part_quarter' }],
    ],
    ['什麼都沒列', {}, [{ code: 'no-change', about: 'remove' }]],
  ] as const)('拒絕：%s', (_name, fields, expected) => {
    const text = serializeShoe(shoe);
    expect(rejected(shoe, { op: 'remove', ...fields })).toEqual(expected);
    expect(serializeShoe(shoe)).toBe(text);
  });

  test.each([
    ['清單是空的', { op: 'remove', points: [] }],
    ['清單裡的代號種類不對', { op: 'remove', points: ['e_q1'] }],
    ['不能刪配色方案與材料', { op: 'remove', materials: ['m_mesh'] }],
  ])('形狀不對：%s', (_name, input) => {
    expect(() => parseOperation(input)).toThrow(FormatError);
  });
});

describe('包成一步', () => {
  const steps: readonly SingleOperation[] = [
    {
      op: 'add-edge',
      id: 'e_n1',
      edge: { on: 'lateral', from: 'p_n1', to: 'p_n2', h1: [5, 5], h2: [-5, 5] },
      points: { p_n1: { on: 'lateral', at: [180, 20] }, p_n2: { on: 'lateral', at: [200, 20] } },
    },
    {
      op: 'add-edge',
      id: 'e_n2',
      edge: { on: 'lateral', from: 'p_n2', to: 'p_n1', h1: [-5, -5], h2: [5, -5] },
    },
    {
      op: 'create-part',
      id: 'part_n',
      part: {
        code: 'UP-013',
        layer: 6,
        boundary: [
          { edge: 'e_n1', dir: 1 },
          { edge: 'e_n2', dir: 1 },
        ],
      },
    },
    { op: 'assign', colorway: 'cw_a', part: 'part_n', material: 'm_tpu', color: '#ffcc00' },
    { op: 'assign', colorway: 'cw_b', part: 'part_n', color: '#00ccff' },
  ];

  test('依序套用：後面的步驟用得到前面剛建立的對象；結果和一個一個做一樣，修訂序號只加一', () => {
    const { shoe: after, patch } = done(shoe, { op: 'batch', name: '加一片飾片', ops: steps });
    let oneByOne = shoe;
    const patches: Patch[] = [];
    for (const step of steps) {
      const outcome = done(oneByOne, step);
      oneByOne = outcome.shoe;
      patches.push(outcome.patch);
    }
    expect(oneByOne.revision).toBe(shoe.revision + steps.length);
    expect({ ...after, revision: 0 }).toEqual({ ...oneByOne, revision: 0 });
    // 差異就是各步的差異依序接起來
    expect(patch).toEqual(patches.flat());
    expect(diagnose(after, { catalog })).toEqual([]);
  });

  test('同一個對象在一步裡改好幾次：差異記下每一次，復原一次全部回去', () => {
    const { shoe: after, patch } = done(shoe, {
      op: 'batch',
      ops: [
        { op: 'move-point', id: 'p_q1', to: { on: 'lateral', at: [121, 23] } },
        { op: 'move-point', id: 'p_q1', to: { on: 'lateral', at: [122, 24] } },
        { op: 'set-handles', id: 'e_q1', h1: [10, -3] },
        { op: 'split-edge', id: 'e_q1', t: 0.5, point: 'p_mid', edge: 'e_q1b' },
        { op: 'set-handles', id: 'e_q1', h2: [-2, -2] },
        { op: 'move-point', id: 'p_mid', to: { on: 'lateral', at: [143, 24] } },
        { op: 'assign', colorway: 'cw_a', part: 'part_overlay', color: '#123456' },
        { op: 'assign', colorway: 'cw_a', part: 'part_overlay', color: '#654321' },
      ],
    });
    expect(after.points.p_q1).toEqual({ on: 'lateral', at: [122, 24] });
    expect(after.points.p_mid).toEqual({ on: 'lateral', at: [143, 24] });
    expect(after.edges.e_q1).toMatchObject({ to: 'p_mid', h2: [-2, -2] });
    expect(after.colorways.cw_a?.assign.part_overlay).toEqual({ material: 'm_tpu', color: '#654321' });
    expect(patch.filter((change) => change.in === 'points' && change.id === 'p_q1')).toHaveLength(2);
    expect(patch.filter((change) => change.in === 'edges' && change.id === 'e_q1')).toHaveLength(3);
    expect(patch.filter((change) => change.in === 'colorways' && change.id === 'cw_a')).toHaveLength(2);
    expect(diagnose(after, { catalog })).toEqual([]);
  });

  test('一步裡先加再刪：對象不留下來，差異裡兩次都有', () => {
    const { shoe: after, patch } = done(shoe, {
      op: 'batch',
      ops: [
        {
          op: 'add-edge',
          id: 'e_tmp',
          edge: { on: 'lateral', from: 'p_q1', to: 'p_tmp', h1: [0, 0], h2: [0, 0] },
          points: { p_tmp: { on: 'lateral', at: [1, 1] } },
        },
        { op: 'remove', points: ['p_tmp'], edges: ['e_tmp'] },
        { op: 'move-point', id: 'p_q1', to: { on: 'lateral', at: [121, 23] } },
      ],
    });
    expect(Object.hasOwn(after.edges, 'e_tmp')).toBe(false);
    expect(Object.hasOwn(after.points, 'p_tmp')).toBe(false);
    expect(patch.map((change) => `${change.in}.${change.id}`)).toEqual([
      'points.p_tmp',
      'edges.e_tmp',
      'edges.e_tmp',
      'points.p_tmp',
      'points.p_q1',
    ]);
  });

  test('在歷程裡是一步，名稱留在操作裡', () => {
    const performed = perform(startHistory(shoe), parseOperation({ op: 'batch', name: '匯入', ops: steps }));
    if (!performed.ok) throw new Error('應該做得成');
    expect(performed.history.past).toHaveLength(1);
    expect(performed.history.past[0]?.operation).toMatchObject({ op: 'batch', name: '匯入' });
    const back = undo(performed.history);
    expect(back && { ...back.shoe, revision: shoe.revision }).toEqual(shoe);
    expect(back?.past).toEqual([]);
  });

  test('其中一個被拒絕就整個不做，並說明是第幾個', () => {
    const text = serializeShoe(shoe);
    const rejections = rejected(shoe, {
      op: 'batch',
      ops: [
        { op: 'move-point', id: 'p_q1', to: { on: 'lateral', at: [121, 23] } },
        { op: 'remove', points: ['p_q1', 'p_zz'], details: ['d_zz'] },
        { op: 'move-point', id: 'p_q2', to: { on: 'lateral', at: [1, 1] } },
      ],
    });
    expect(rejections).toEqual([
      { code: 'point-missing', about: 'p_zz', step: 1 },
      { code: 'detail-missing', about: 'd_zz', step: 1 },
    ]);
    expect(rejections.map(describeRejection)).toEqual([
      '第 2 個操作：找不到這個點（p_zz）',
      '第 2 個操作：找不到這個細節（d_zz）',
    ]);
    expect(serializeShoe(shoe)).toBe(text);
  });

  test('後面的步驟看得到前面的結果：同一個代號加兩次，第二次被拒絕', () => {
    const add: Operation = {
      op: 'add-edge',
      id: 'e_new',
      edge: { on: 'lateral', from: 'p_q1', to: 'p_h1', h1: [0, 0], h2: [0, 0] },
    };
    expect(rejected(shoe, { op: 'batch', ops: [add, add] })).toEqual([
      { code: 'id-in-use', about: 'e_new', step: 1 },
    ]);
  });

  test('拒絕：每一步都有改，但合起來改回原樣', () => {
    expect(
      rejected(shoe, {
        op: 'batch',
        ops: [
          { op: 'move-point', id: 'p_q1', to: { on: 'lateral', at: [121, 23] } },
          { op: 'move-point', id: 'p_q1', to: { on: 'lateral', at: [120, 22.5] } },
        ],
      }),
    ).toEqual([{ code: 'no-change', about: 'batch' }]);
  });

  test('需要鞋楦的步驟照樣問得到位置', () => {
    const locate: Locator = (line, t) => (line === 'front-center' ? [30 + t * 100, 60] : [40 + t * 200, 0]);
    const { shoe: after } = done(
      shoe,
      {
        op: 'batch',
        ops: [{ op: 'split-edge', id: 'e_capl', t: 0.5, point: 'p_mid', edge: 'e_capl2' }],
      },
      locate,
    );
    expect(Object.hasOwn(after.points, 'p_mid')).toBe(true);
    expect(
      rejected(shoe, {
        op: 'batch',
        ops: [{ op: 'split-edge', id: 'e_capl', t: 0.5, point: 'p_mid', edge: 'e_capl2' }],
      }),
    ).toEqual([{ code: 'cannot-locate', about: 'p_vamp', step: 0 }]);
  });

  /** 匯入一張設計圖大概的樣子：一大串「加線、圍成零件、上色」。 */
  function importLike(count: number): SingleOperation[] {
    const ops: SingleOperation[] = [];
    for (let index = 0; ops.length < count; index += 1) {
      const tag = index.toString(36);
      const x = 300 + (index % 40) * 12;
      const y = 100 + Math.floor(index / 40) * 12;
      ops.push(
        {
          op: 'add-edge',
          id: `e_ia${tag}`,
          edge: { on: 'lateral', from: `p_ia${tag}`, to: `p_ib${tag}`, h1: [2, 3], h2: [-2, 3] },
          points: {
            [`p_ia${tag}`]: { on: 'lateral', at: [x, y] },
            [`p_ib${tag}`]: { on: 'lateral', at: [x + 8, y] },
          },
        },
        {
          op: 'add-edge',
          id: `e_ib${tag}`,
          edge: { on: 'lateral', from: `p_ib${tag}`, to: `p_ia${tag}`, h1: [-2, -3], h2: [2, -3] },
        },
        {
          op: 'create-part',
          id: `part_i${tag}`,
          part: {
            code: 'UP-013',
            layer: 10,
            boundary: [
              { edge: `e_ia${tag}`, dir: 1 },
              { edge: `e_ib${tag}`, dir: 1 },
            ],
          },
        },
        { op: 'assign', colorway: 'cw_a', part: `part_i${tag}`, material: 'm_tpu', color: '#808080' },
      );
    }
    return ops.slice(0, count);
  }

  test(`上限是 ${String(BATCH_LIMIT)} 個操作：剛好 ${String(BATCH_LIMIT)} 個做得成，也復原得回來`, () => {
    expect(BATCH_LIMIT).toBe(1000);
    const ops = importLike(BATCH_LIMIT);
    expect(ops).toHaveLength(BATCH_LIMIT);
    const { shoe: after, patch } = done(shoe, { op: 'batch', name: '匯入設計圖', ops });
    expect(Object.keys(after.parts)).toHaveLength(Object.keys(shoe.parts).length + 250);
    expect(Object.keys(after.edges)).toHaveLength(Object.keys(shoe.edges).length + 500);
    expect(Object.keys(after.points)).toHaveLength(Object.keys(shoe.points).length + 500);
    // 同一個配色方案在這份差異裡被改了 250 次
    expect(patch.filter((change) => change.in === 'colorways' && change.id === 'cw_a')).toHaveLength(250);
    expect(Object.keys(after.colorways.cw_a?.assign ?? {})).toHaveLength(5 + 250);
    expect(diagnose(after, { catalog })).toEqual([]);
  });

  test.each([
    ['沒有任何操作', { op: 'batch', ops: [] }],
    ['超過上限', { op: 'batch', ops: importLike(BATCH_LIMIT + 1) }],
    ['裡面不能再包一層', { op: 'batch', ops: [{ op: 'batch', ops: [steps[0]] }] }],
    [
      '裡面的操作形狀不對',
      { op: 'batch', ops: [{ op: 'move-point', id: 'e_q1', to: { on: 'lateral', at: [0, 0] } }] },
    ],
    ['名稱是空白', { op: 'batch', name: ' ', ops: [steps[0]] }],
  ])('形狀不對：%s', (_name, input) => {
    expect(() => parseOperation(input)).toThrow(FormatError);
    const text = serializeShoe(shoe);
    expect(() => apply(shoe, input as unknown as Operation)).toThrow(FormatError);
    expect(serializeShoe(shoe)).toBe(text);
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
    expect(describeRejection({ code: 'still-used', about: 'e_q1', step: 0 })).toBe(
      '第 1 個操作：留下來的這個對象還在用要刪掉的東西，請一起刪掉或先改掉（e_q1）',
    );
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

  const at = (x: number, y: number) => ({ on: 'lateral', at: [x, y] }) as const;

  test('同一個對象在一份差異裡改好幾次：照順序一個一個套，反過來也套得回去', () => {
    const start = shoe.points.p_q1 ?? null;
    const patch: Patch = [
      { in: 'points', id: 'p_q1', before: start, after: at(1, 1) },
      { in: 'points', id: 'p_q1', before: at(1, 1), after: at(2, 2) },
      { in: 'points', id: 'p_q1', before: at(2, 2), after: at(3, 3) },
    ];
    const after = applyPatch(shoe, patch);
    expect(after.points.p_q1).toEqual(at(3, 3));
    expect(after.revision).toBe(shoe.revision + 1);
    const back = applyPatch(after, invertPatch(patch));
    expect({ ...back, revision: shoe.revision }).toEqual(shoe);
  });

  test('同一個對象先加、再改、再刪、再加回來', () => {
    const patch: Patch = [
      { in: 'points', id: 'p_new', before: null, after: at(1, 1) },
      { in: 'points', id: 'p_new', before: at(1, 1), after: at(2, 2) },
      { in: 'points', id: 'p_new', before: at(2, 2), after: null },
      { in: 'points', id: 'p_new', before: null, after: at(5, 5) },
    ];
    const after = applyPatch(shoe, patch);
    expect(after.points.p_new).toEqual(at(5, 5));
    const back = applyPatch(after, invertPatch(patch));
    expect(Object.hasOwn(back.points, 'p_new')).toBe(false);
    expect({ ...back, revision: shoe.revision }).toEqual(shoe);
    // 加了又刪掉的，結果裡沒有它
    const gone = applyPatch(shoe, patch.slice(0, 3));
    expect(gone.points).toEqual(shoe.points);
  });

  test('中間有一次對不上就整份不套，原來的文件不變', () => {
    const start = shoe.points.p_q1 ?? null;
    const text = serializeShoe(shoe);
    const broken: Patch = [
      { in: 'points', id: 'p_q1', before: start, after: at(1, 1) },
      // 這時候 p_q1 已經是 [1, 1] 了，before 還寫原來的內容
      { in: 'points', id: 'p_q1', before: start, after: at(2, 2) },
    ];
    expect(() => applyPatch(shoe, broken)).toThrow('points.p_q1 現在的內容和差異記錄的不一樣');
    expect(serializeShoe(shoe)).toBe(text);
    // 順序反了也對不上：反過來的差異一定要連順序一起反
    const moved: Patch = [
      { in: 'points', id: 'p_q1', before: start, after: at(1, 1) },
      { in: 'points', id: 'p_q1', before: at(1, 1), after: at(2, 2) },
    ];
    const swapped = moved.map((change) => ({ ...change, before: change.after, after: change.before }));
    expect(() => applyPatch(applyPatch(shoe, moved), swapped as Patch)).toThrow('points.p_q1');
  });

  test('細節也是差異認得的區塊', () => {
    const detail = shoe.details.d_tack ?? null;
    const after = applyPatch(shoe, [{ in: 'details', id: 'd_tack', before: detail, after: null }]);
    expect(Object.hasOwn(after.details, 'd_tack')).toBe(false);
  });

  test('反過來兩次就是原來的差異', () => {
    const { patch } = done(shoe, { op: 'split-edge', id: 'e_q1', t: 0.4, point: 'p_mid', edge: 'e_q1b' });
    expect(invertPatch(invertPatch(patch))).toEqual(patch);
  });
});
