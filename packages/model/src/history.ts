/**
 * 復原與重做。
 *
 * 歷程記的是每一步的操作與差異。復原是套用反過來的差異，重做是再套一次原來的差異，
 * 所以每個操作不用另外寫復原的程式。歷程本身也不可修改，每個函式回傳新的歷程。
 * 包成一個 `batch` 的好幾個操作是歷程裡的一步：復原一次全部回去。
 *
 * 修訂序號只會變大：復原之後內容回到從前，但序號照樣加一，因為它代表「這份文件變過幾次」，
 * 印在輸出上才分得出先後。
 */
import { apply, type Operation, type OperationContext, type Rejection } from './operations';
import { applyPatch, invertPatch, type Patch } from './patch';
import type { Shoe } from './shoe';

/** 歷程裡的一步。 */
export interface Step {
  readonly operation: Operation;
  readonly patch: Patch;
}

export interface History {
  readonly shoe: Shoe;
  /** 做過的步驟，最近的在最後；復原時從最後一個開始。 */
  readonly past: readonly Step[];
  /** 復原掉、還可以重做的步驟，下一個要重做的在最後。 */
  readonly future: readonly Step[];
}

export function startHistory(shoe: Shoe): History {
  return { shoe, past: [], future: [] };
}

export type Performed =
  | { readonly ok: true; readonly history: History }
  | { readonly ok: false; readonly rejections: readonly Rejection[] };

/** 做一個操作。做得到就記進歷程，並清掉可以重做的步驟；做不到時歷程不變。 */
export function perform(history: History, operation: Operation, context: OperationContext = {}): Performed {
  const outcome = apply(history.shoe, operation, context);
  if (!outcome.ok) return outcome;
  return {
    ok: true,
    history: {
      shoe: outcome.shoe,
      past: [...history.past, { operation, patch: outcome.patch }],
      future: [],
    },
  };
}

/** 復原最近的一步；沒有可以復原的回傳 `null`。 */
export function undo(history: History): History | null {
  const step = history.past.at(-1);
  if (!step) return null;
  return {
    shoe: applyPatch(history.shoe, invertPatch(step.patch)),
    past: history.past.slice(0, -1),
    future: [...history.future, step],
  };
}

/** 重做剛剛復原的那一步；沒有可以重做的回傳 `null`。 */
export function redo(history: History): History | null {
  const step = history.future.at(-1);
  if (!step) return null;
  return {
    shoe: applyPatch(history.shoe, step.patch),
    past: [...history.past, step],
    future: history.future.slice(0, -1),
  };
}
