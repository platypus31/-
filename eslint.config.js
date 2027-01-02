// 新架構的程式碼檢查。舊版程式（legacy/）有自己的設定，這裡不管它。
import js from '@eslint/js';
import globals from 'globals';
import tseslint from 'typescript-eslint';
import layers from './tools/eslint-plugin-layers.js';

/** 核心套件不能碰的環境：網頁的、Node 的，以及任何對外連線。 */
const HOST_GLOBALS = [
  ...['window', 'document', 'navigator', 'location', 'localStorage', 'sessionStorage', 'indexedDB'],
  ...['process', 'Buffer', 'global', '__dirname', '__filename', 'require', 'module'],
  ...['fetch', 'XMLHttpRequest', 'WebSocket'],
];

export default tseslint.config(
  {
    ignores: [
      'legacy/**',
      'dist/**',
      'schema/**',
      'python/**',
      'blender/**',
      '**/node_modules/**',
      '.venv/**',
      // 代理工具的工作目錄：裡面是同一個專案的其他工作複本，各自檢查
      '.claude/worktrees/**',
    ],
  },

  js.configs.recommended,
  ...tseslint.configs.strictTypeChecked,
  ...tseslint.configs.stylisticTypeChecked,
  {
    languageOptions: {
      parserOptions: { projectService: true, tsconfigRootDir: import.meta.dirname },
    },
    plugins: { layers },
    rules: {
      'layers/imports': 'error',
      eqeqeq: ['error', 'always'],
      // 不准吞掉錯誤：catch 不能是空的，也不能留著沒用到的錯誤變數當作處理過
      'no-empty': ['error', { allowEmptyCatch: false }],
      '@typescript-eslint/consistent-type-imports': ['error', { fixStyle: 'inline-type-imports' }],
      '@typescript-eslint/no-unused-vars': ['error', { argsIgnorePattern: '^_', caughtErrors: 'all' }],
    },
  },

  {
    // 核心套件：純資料進、純資料出。不碰環境，也不自己取亂數或時間（由呼叫端給），
    // 同樣的輸入才永遠得到同樣的結果，復原／重做與測試才靠得住。
    files: ['packages/*/src/**/*.ts'],
    rules: {
      'no-console': 'error',
      'no-restricted-globals': [
        'error',
        ...HOST_GLOBALS.map((name) => ({ name, message: '核心套件不碰網頁或 Node 的環境。' })),
      ],
      'no-restricted-properties': [
        'error',
        { object: 'Math', property: 'random', message: '核心套件不自己取亂數，由呼叫端提供。' },
        { object: 'Date', property: 'now', message: '核心套件不自己取時間，由呼叫端提供。' },
        { object: 'crypto', property: 'randomUUID', message: '核心套件不自己取亂數，由呼叫端提供。' },
      ],
      'no-restricted-syntax': [
        'error',
        {
          selector: "NewExpression[callee.name='Date'][arguments.length=0]",
          message: '核心套件不自己取時間，由呼叫端提供。',
        },
      ],
    },
  },

  {
    // 專案工具、技術驗證的程式與設定檔在 Node 執行；.js 檔用 JSDoc 標型別，由 tsc 檢查，這裡不做需要型別的檢查
    files: ['tools/**', 'spikes/**', '*.config.js', '*.config.ts'],
    languageOptions: { globals: globals.node },
  },
  {
    // 設計師試看頁的腳本在瀏覽器執行，不是 Node
    files: ['spikes/preview/**/*.js'],
    languageOptions: { globals: globals.browser },
  },
  {
    // 製成初稿那一頁在瀏覽器執行，包括它的背景執行緒
    files: ['apps/making/src/**/*.js'],
    languageOptions: { globals: globals.browser },
  },
  { files: ['**/*.js', '**/*.mjs'], extends: [tseslint.configs.disableTypeChecked] },
);
