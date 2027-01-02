/**
 * 細節：做在零件上的工藝。車線、壓紋線、熱熔膠條、沖孔、透氣孔、整片的花樣、印刷、套結、鞋眼。
 *
 * 細節不改變零件的外形，所以不放在線網裡；但它決定一雙鞋看起來「做完了沒有」，
 * 也是版師要照著做的東西，所以和零件一樣各有代號，放在設計檔的 `details`。
 * 每個細節屬於一個零件（`part`），位置都用相對的方式記：沿著零件的哪幾條邊、離邊多遠，
 * 或沿著哪一條基準線、離線多遠。零件的外形改了，細節跟著走，不用重畫。
 *
 * 顏色不寫在這裡，寫在配色方案（`shoe.ts` 的 `colorwaySchema.details`）：外形與外觀分開。
 * 欄位的意義與怎麼算位置見 `docs/spec/shoe-file.md` 的「細節」一節。
 */
import { text } from '@shoemaker/catalog';
import { z } from 'zod';
import { CHARTS, DATUM_LINES } from './constants';
import { edgeId, groupId, materialId, partId } from './ids';
import { distanceSchema, lengthSchema, ratioSchema, vectorSchema } from './network';
import type { DeepReadonly } from './types';

/** 每種細節都有的欄位。 */
const common = {
  /** 做在哪一個零件上。 */
  part: partId,
  /** 自己取的名稱（例如「雙針」）。 */
  name: text.optional(),
  /** 屬於哪個群組；替換元素時整組一起換。 */
  group: groupId.optional(),
};

/**
 * 沿著邊走的細節共用的位置：`edges` 是零件邊界上的哪幾條線（不寫就是整圈外邊界），
 * `inset` 是離邊多遠（往零件裡面量）。
 */
const alongEdges = {
  edges: z.array(edgeId).min(1).optional(),
  inset: distanceSchema,
};

/** 車線的樣式。沒有寫的是直線車縫。 */
export const STITCH_STYLES = ['straight', 'zigzag'] as const;
/** 整片花樣的種類。 */
export const PATTERN_MOTIFS = ['diamond'] as const;
/** 印刷的種類。 */
export const PRINT_MOTIFS = ['halftone'] as const;
/** 套結的方向：垂直於基準線（`across`），或順著基準線（`along`）。 */
export const TACK_DIRECTIONS = ['across', 'along'] as const;
/** 角度（度）的範圍：-180（不含）到 180。 */
const angle = z.number().gt(-180).max(180);
const count = z.int().min(1).max(200);

/** 車線：一道。雙針是兩道離邊距離不同的車線。 */
const stitch = z.strictObject({
  kind: z.literal('stitch'),
  ...common,
  ...alongEdges,
  style: z.enum(STITCH_STYLES).optional(),
  /** 針距（公釐）。 */
  pitch: lengthSchema.optional(),
  /** 用哪一種線（設計檔裡內嵌的材料）。 */
  thread: materialId.optional(),
});

/** 壓紋線：沿邊壓出來的一道凹線。 */
const embossLine = z.strictObject({
  kind: z.literal('emboss-line'),
  ...common,
  ...alongEdges,
  width: lengthSchema,
});

/** 熱熔膠條：沿邊凸起的一道膠條。 */
const bead = z.strictObject({
  kind: z.literal('bead'),
  ...common,
  ...alongEdges,
  width: lengthSchema,
});

/** 沖孔：沿邊的一排雕花孔。`radii` 是孔的半徑，依序輪流（大、小、小）。 */
const punchRow = z.strictObject({
  kind: z.literal('punch-row'),
  ...common,
  ...alongEdges,
  /** 相鄰兩個孔的中心距離。 */
  step: lengthSchema,
  radii: z.array(lengthSchema).min(1).max(8),
});

/**
 * 鞋眼：沿著開口的邊排一排孔。`at` 是每個孔在這幾條邊上的位置（0 是起點、1 是終點，照弧長），
 * 孔的中心往零件裡面退 `inset`。
 */
const eyelets = z.strictObject({
  kind: z.literal('eyelets'),
  ...common,
  edges: z.array(edgeId).min(1),
  inset: distanceSchema,
  at: z.array(ratioSchema).min(1).max(40),
  radius: lengthSchema,
});

/**
 * 透氣孔：沿著一條基準線排成陣列。從比例 `from` 到 `to` 平均排 `count` 排，
 * 每一排在離基準線 `insets` 的每個距離各打一個孔；零件跨過中線的話兩側都打。
 */
const perforation = z.strictObject({
  kind: z.literal('perforation'),
  ...common,
  line: z.enum(DATUM_LINES),
  from: ratioSchema,
  to: ratioSchema,
  count,
  insets: z.array(lengthSchema).min(1).max(40),
  radius: lengthSchema,
});

/**
 * 整片的花樣：壓紋或絎縫的格線鋪滿零件。`margin` 是離零件的邊多遠不鋪；
 * `clear` 是另外要讓開的邊（例如已經有沖孔的那一側）；`frame` 是要不要沿著花樣的外緣加一圈框線。
 */
const pattern = z.strictObject({
  kind: z.literal('pattern'),
  ...common,
  motif: z.enum(PATTERN_MOTIFS),
  /** 格線的間距。 */
  pitch: lengthSchema,
  /** 格線的角度（度），相對於地圖的 x 軸。 */
  angle,
  margin: distanceSchema,
  clear: z.strictObject({ edges: z.array(edgeId).min(1), distance: lengthSchema }).optional(),
  frame: z.boolean().optional(),
  /** 線的寬度。 */
  width: lengthSchema,
});

/**
 * 印刷：印在零件表面的圖樣。`box` 是它在 `on` 那張地圖上的範圍（對角的兩個點）；
 * 網點的半徑從 `dots` 的第一個值漸變到第二個值。
 */
const print = z.strictObject({
  kind: z.literal('print'),
  ...common,
  on: z.enum(CHARTS),
  motif: z.enum(PRINT_MOTIFS),
  box: z.tuple([vectorSchema, vectorSchema]),
  /** 網點的間距。 */
  pitch: lengthSchema,
  dots: z.tuple([lengthSchema, lengthSchema]),
  margin: distanceSchema,
});

/**
 * 套結：受力的地方來回密車的一小段。位置和往裡偏的點同一種記法：
 * 基準線上比例 `t` 的地方往裡 `inset`；零件跨過中線的話兩側各一處。
 */
const tack = z.strictObject({
  kind: z.literal('tack'),
  ...common,
  line: z.enum(DATUM_LINES),
  t: ratioSchema,
  inset: distanceSchema,
  length: lengthSchema,
  width: lengthSchema,
  direction: z.enum(TACK_DIRECTIONS),
});

export const detailSchema = z.discriminatedUnion('kind', [
  stitch,
  embossLine,
  bead,
  punchRow,
  eyelets,
  perforation,
  pattern,
  print,
  tack,
]);

export type Detail = DeepReadonly<z.output<typeof detailSchema>>;
export type DetailKind = Detail['kind'];

/** 細節的種類與給人看的名稱。順序就是設計稿上「做法」清單的順序。 */
export const DETAIL_KINDS = {
  stitch: '車線',
  'emboss-line': '壓紋線',
  bead: '熱熔膠條',
  'punch-row': '沖孔',
  eyelets: '鞋眼',
  perforation: '透氣孔',
  pattern: '整片花樣',
  print: '印刷',
  tack: '套結',
} as const satisfies Record<DetailKind, string>;

/** 這個細節提到的線：沿著走的邊，以及花樣要讓開的邊。 */
export function detailEdges(detail: Detail): readonly string[] {
  switch (detail.kind) {
    case 'stitch':
    case 'emboss-line':
    case 'bead':
    case 'punch-row':
      return detail.edges ?? [];
    case 'eyelets':
      return detail.edges;
    case 'pattern':
      return detail.clear?.edges ?? [];
    case 'perforation':
    case 'print':
    case 'tack':
      return [];
  }
}
