import { seededRandom } from '@shoemaker/geom';
import { describe, expect, test } from 'vitest';
import {
  ID_PREFIXES,
  diagnose,
  newId,
  parseOperation,
  parseShoeText,
  perform,
  redo,
  serializeShoe,
  startHistory,
  undo,
  type History,
  type IdKind,
  type Operation,
  type Shoe,
} from '../src/index';
import { catalog, example } from './fixtures';

function must(history: History, operation: Operation): History {
  const result = perform(history, parseOperation(operation));
  if (!result.ok) throw new Error(`被拒絕了：${JSON.stringify(result.rejections)}`);
  return result.history;
}

/** 不看修訂序號的內容。 */
function content(shoe: Shoe): string {
  return serializeShoe({ ...shoe, revision: 0 });
}

const STEPS: readonly Operation[] = [
  {
    op: 'add-edge',
    id: 'e_s1',
    edge: { on: 'lateral', from: 'p_n1', to: 'p_n2', h1: [5, 5], h2: [-5, 5] },
    points: { p_n1: { on: 'lateral', at: [180, 20] }, p_n2: { on: 'lateral', at: [200, 20] } },
  },
  {
    op: 'add-edge',
    id: 'e_s2',
    edge: { on: 'lateral', from: 'p_n2', to: 'p_n1', h1: [-5, -5], h2: [5, -5] },
  },
  { op: 'split-edge', id: 'e_s1', t: 0.5, point: 'p_n3', edge: 'e_s3' },
  { op: 'move-point', id: 'p_n3', to: { on: 'lateral', at: [190, 26] } },
  {
    op: 'create-part',
    id: 'part_s',
    part: {
      code: 'UP-008',
      layer: 5,
      boundary: [
        { edge: 'e_s1', dir: 1 },
        { edge: 'e_s3', dir: 1 },
        { edge: 'e_s2', dir: 1 },
      ],
    },
  },
  { op: 'assign', colorway: 'cw_a', part: 'part_s', material: 'm_tpu', color: '#ffcc00' },
  { op: 'set-handles', id: 'e_s2', h1: [-6, -6] },
  {
    op: 'batch',
    name: '再加一片',
    ops: [
      {
        op: 'add-edge',
        id: 'e_s4',
        edge: { on: 'lateral', from: 'p_n4', to: 'p_n5', h1: [4, 4], h2: [-4, 4] },
        points: { p_n4: { on: 'lateral', at: [180, 40] }, p_n5: { on: 'lateral', at: [196, 40] } },
      },
      {
        op: 'add-edge',
        id: 'e_s5',
        edge: { on: 'lateral', from: 'p_n5', to: 'p_n4', h1: [-4, -4], h2: [4, -4] },
      },
      {
        op: 'create-part',
        id: 'part_t',
        part: {
          code: 'UP-013',
          layer: 6,
          boundary: [
            { edge: 'e_s4', dir: 1 },
            { edge: 'e_s5', dir: 1 },
          ],
        },
      },
      {
        op: 'assign',
        colorway: 'cw_a',
        part: 'part_t',
        color: '#00aa88',
        swatch: { system: '示範色卡', code: 'G-410' },
      },
      { op: 'move-point', id: 'p_n4', to: { on: 'lateral', at: [181, 41] } },
    ],
  },
  { op: 'remove', points: ['p_n4', 'p_n5'], edges: ['e_s4', 'e_s5'], parts: ['part_t'] },
];

describe('復原與重做', () => {
  const start = startHistory(example());
  const states = STEPS.reduce<History[]>((all, step) => [...all, must(all.at(-1) ?? start, step)], []);
  const end = states.at(-1) ?? start;

  test('一連串操作做完，設計沒有任何診斷問題', () => {
    expect(diagnose(end.shoe, { catalog })).toEqual([]);
    expect(end.past.map((step) => step.operation.op)).toEqual(STEPS.map((step) => step.op));
    expect(end.shoe.revision).toBe(start.shoe.revision + STEPS.length);
  });

  test('一步一步復原，每一步都回到當時的內容；再一步一步重做回來', () => {
    let history = end;
    for (let index = STEPS.length - 1; index >= 0; index -= 1) {
      const back = undo(history);
      if (!back) throw new Error('應該還有可以復原的');
      history = back;
      expect(content(history.shoe)).toBe(content((states[index - 1] ?? start).shoe));
    }
    expect(undo(history)).toBeNull();
    expect(history.future).toHaveLength(STEPS.length);

    for (const state of states) {
      const forward = redo(history);
      if (!forward) throw new Error('應該還有可以重做的');
      history = forward;
      expect(content(history.shoe)).toBe(content(state.shoe));
    }
    expect(redo(history)).toBeNull();
  });

  test('修訂序號只會變大：復原與重做也各加一', () => {
    const back = undo(end);
    const forward = back && redo(back);
    expect(back?.shoe.revision).toBe(end.shoe.revision + 1);
    expect(forward?.shoe.revision).toBe(end.shoe.revision + 2);
  });

  test('復原之後做新的操作，就不能再重做', () => {
    const back = undo(end);
    if (!back) throw new Error('應該可以復原');
    expect(back.future).toHaveLength(1);
    const branched = must(back, { op: 'move-point', id: 'p_n1', to: { on: 'lateral', at: [181, 20] } });
    expect(branched.future).toEqual([]);
    expect(redo(branched)).toBeNull();
  });

  test('被拒絕的操作不會進歷程', () => {
    const result = perform(
      end,
      parseOperation({ op: 'move-point', id: 'p_zz', to: { on: 'lateral', at: [0, 0] } }),
    );
    expect(result).toEqual({ ok: false, rejections: [{ code: 'point-missing', about: 'p_zz' }] });
  });

  test('每一步的文件存檔再讀回來都一樣', () => {
    for (const state of states) {
      expect(serializeShoe(parseShoeText(serializeShoe(state.shoe)))).toBe(serializeShoe(state.shoe));
    }
  });

  test('操作是資料：存成 JSON 再讀回來，重播得到同樣的設計', () => {
    const replayed = end.past
      .map((step) => parseOperation(JSON.parse(JSON.stringify(step.operation))))
      .reduce((history, operation) => must(history, operation), start);
    expect(serializeShoe(replayed.shoe)).toBe(serializeShoe(end.shoe));
  });
});

describe('代號', () => {
  const never = () => false;

  test('同一個種子產生同樣的代號', () => {
    const first = newId('point', seededRandom(7), never);
    expect(newId('point', seededRandom(7), never)).toBe(first);
    expect(newId('point', seededRandom(8), never)).not.toBe(first);
  });

  test.each(Object.keys(ID_PREFIXES) as IdKind[])('%s 的代號是前綴加八個字，只用不容易看錯的字元', (kind) => {
    const random = seededRandom(1);
    for (let count = 0; count < 200; count += 1) {
      expect(newId(kind, random, never)).toMatch(new RegExp(`^${ID_PREFIXES[kind]}_[0-9a-hjkmnp-tv-z]{8}$`));
    }
  });

  test('避開已經有人用的代號', () => {
    const taken = new Set([newId('edge', seededRandom(3), never)]);
    const next = newId('edge', seededRandom(3), (id) => taken.has(id));
    expect(taken.has(next)).toBe(false);
  });

  test('亂數壞掉（永遠給同一個數）時會說明，不會卡住', () => {
    expect(() =>
      newId(
        'edge',
        () => 0,
        () => true,
      ),
    ).toThrow('亂數的來源可能有問題');
    // 給到 1 也不會超出字元表
    expect(newId('edge', () => 1, never)).toBe('e_zzzzzzzz');
  });

  test('產生的代號可以直接用在操作裡', () => {
    const shoe = example();
    const random = seededRandom(42);
    const id = newId('edge', random, (candidate) => Object.hasOwn(shoe.edges, candidate));
    const history = must(startHistory(shoe), {
      op: 'add-edge',
      id,
      edge: { on: 'lateral', from: 'p_q1', to: 'p_h1', h1: [0, 0], h2: [0, 0] },
    });
    expect(Object.hasOwn(history.shoe.edges, id)).toBe(true);
  });
});
