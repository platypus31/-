// 匯入流程：五段接起來。每一段只吃上一段交出來的資料。
//
//   讀檔（svg.ts、outline.ts，每種來源一個）→ 圖面資料（drawing.ts）
//   判讀（interpret.ts）+ 匯入設定（settings.ts）→ 每個視圖畫了什麼
//   對位（register.ts）→ 圖上的位置 ↔ 視圖上的位置
//   貼到楦面（place.ts）→ 楦面上的零件、車線、鞋眼
//   產出（emit.ts、report.ts）→ 操作、設計檔、匯入報告
//
// 這個函式從「圖面資料」開始，所以不管來源是哪一種格式，走的都是同一條路。
// 它是純函式：不讀檔、不碰網路，鞋楦、目錄、設定、空白的設計檔都由呼叫的人給。
import type { Catalog } from '@shoemaker/catalog';
import { diagnose, hasErrors, type Diagnostic, type Shoe } from '@shoemaker/model';
import type { Drawing } from './drawing';
import { emit, type Emitted } from './emit';
import { interpret, type Interpretation, type Note, type Resolve } from './interpret';
import type { LastViews, UpperView } from './last';
import { place, Placer, type Placement, type RegisteredView } from './place';
import { register } from './register';
import type { ImportSettings } from './settings';

export interface ImportContext {
  readonly last: LastViews;
  readonly settings: ImportSettings;
  readonly resolve: Resolve;
  readonly catalog: Catalog;
  /** 空白的設計檔：已經綁到鞋楦，而且有 `colorway` 這個配色方案 */
  readonly base: Shoe;
  readonly colorway: string;
  readonly seed: number;
}

export interface ImportResult {
  readonly drawing: Drawing;
  readonly settings: ImportSettings;
  readonly interpretation: Interpretation;
  readonly views: readonly RegisteredView[];
  readonly placement: Placement;
  readonly emitted: Emitted;
  readonly diagnostics: readonly Diagnostic[];
  readonly hasErrors: boolean;
  /** 各段說明的總和：沒處理的、沒認出來的、怎麼處理的 */
  readonly notes: readonly Note[];
  /** 每一段花的時間（毫秒） */
  readonly timings: Readonly<Record<'interpret' | 'register' | 'place' | 'emit', number>>;
}

const UPPER_VIEWS: readonly string[] = ['lateral', 'medial', 'top', 'back'] satisfies UpperView[];

export function importDrawing(drawing: Drawing, context: ImportContext): ImportResult {
  const { last, settings } = context;
  const clock = () => performance.now();
  const started = clock();
  const interpretation = interpret(drawing, settings, context.resolve);
  const interpreted = clock();

  const notes: Note[] = [];
  const views: RegisteredView[] = [];
  for (const drawn of interpretation.views) {
    if (!UPPER_VIEWS.includes(drawn.view)) continue;
    const view = drawn.view as UpperView;
    const mapping = register(drawn, last.target(view, settings.views.back.reach ?? 120), settings);
    if (mapping) views.push({ drawn, mapping });
    else
      notes.push({
        kind: 'view-unregistered',
        where: `/${drawn.layer}`,
        reason: '這個視圖對不上鞋楦（沒有對位記號，也沒有可以拿來對輪廓的零件）：沒有匯入',
      });
  }
  const registered = clock();

  const placement = place(views, last, settings, context.resolve);
  const placed = clock();

  const emitted = emit(placement, context.base, new Placer(last, settings), {
    seed: context.seed,
    colorway: context.colorway,
    locate: last.space.locate,
  });
  const diagnostics = diagnose(emitted.shoe, { catalog: context.catalog });
  const done = clock();

  return {
    drawing,
    settings,
    interpretation,
    views,
    placement,
    emitted,
    diagnostics,
    hasErrors: hasErrors(diagnostics) || emitted.rejections.length > 0,
    notes: [
      ...drawing.unhandled.map((item): Note => ({
        kind: `unhandled:${item.kind}`,
        where: item.where,
        reason: item.reason,
      })),
      ...interpretation.notes,
      ...notes,
      ...placement.notes,
      ...emitted.notes,
    ],
    timings: {
      interpret: interpreted - started,
      register: registered - interpreted,
      place: placed - registered,
      emit: done - placed,
    },
  };
}
