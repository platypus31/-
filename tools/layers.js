/**
 * 套件的依賴方向。這張表是唯一的來源：程式碼檢查（tools/eslint-plugin-layers.js）
 * 與測試（tools/tests/layers.test.ts）都讀它。
 *
 * 每個套件只能引用 `uses` 列出的內部套件與 `libs` 列出的外部函式庫。
 * 核心套件刻意列得很少：它們不碰網頁元素、不依賴畫布函式庫或 React，才能單獨測試、
 * 之後換介面也不用跟著改。新增套件或新增依賴時要先改這張表，審查的人才看得到。
 *
 * @typedef {object} Layer
 * @property {string} does 這個套件負責什麼
 * @property {readonly string[]} uses 可以引用的內部套件
 * @property {readonly string[]} libs 可以引用的外部函式庫
 * @property {readonly string[]} [data] 可以用相對路徑引用的專案資料夾
 */

/** @type {Readonly<Record<string, Layer>>} */
export const LAYERS = {
  geom: {
    does: '純數學：向量、貝茲曲線、折線、楦面地圖查表、視圖投影',
    uses: [],
    libs: [],
  },
  catalog: {
    does: '零件與材料目錄：型別、讀取與查詢',
    uses: [],
    libs: ['zod'],
    data: ['data/catalog'],
  },
  model: {
    does: '設計檔與鞋楦套件的格式、診斷、操作與復原、升級',
    uses: ['geom', 'catalog'],
    libs: ['zod'],
  },
  library: {
    does: '素材包的格式；元素的插入、替換與組合；換鞋楦',
    uses: ['model', 'geom', 'catalog'],
    libs: ['zod'],
  },
  draw: {
    does: '把文件畫成某個視圖的圖形清單與 SVG',
    uses: ['model', 'geom', 'catalog'],
    libs: [],
  },
};

/**
 * 應用程式：把套件接到畫面或指令列的最外層。可以用任何內部套件；外部函式庫要列在 `libs`。
 *
 * @typedef {object} App
 * @property {string} does 這個應用程式負責什麼
 * @property {'browser' | 'node'} runs 在哪裡執行。在瀏覽器執行的，程式（src/）不能用 Node 內建模組
 * @property {readonly string[]} libs 程式可以引用的外部函式庫
 */

/** @type {Readonly<Record<string, App>>} */
export const APPS = {
  design: {
    does: '設計工作區：畫面、滑鼠與鍵盤、存檔',
    runs: 'browser',
    libs: ['react', 'react-dom'],
  },
  making: {
    does: '製成初稿：在瀏覽器裡跑製成核心，看紙版、零件表與 3D',
    runs: 'browser',
    libs: ['three'],
  },
  cli: {
    does: '指令列：套用操作、產生組合',
    runs: 'node',
    libs: [],
  },
};

/** 內部套件在 npm 上的名稱前綴，例如 `@shoemaker/geom`。 */
export const SCOPE = '@shoemaker/';
