import js from '@eslint/js';
import globals from 'globals';

export default [
  js.configs.recommended,
  {
    files: ['src/**/*.js'],
    languageOptions: { ecmaVersion: 2022, sourceType: 'module', globals: globals.browser },
    rules: {
      // 這幾條是既有程式碼的寫法，先關掉；用不到的變數先列為提醒，整理時逐步清掉
      'no-empty': 'off',
      'no-unused-vars': 'warn',
      'no-prototype-builtins': 'off',
      'no-useless-escape': 'off',
      'no-cond-assign': 'off',
      'no-sparse-arrays': 'off',
      'no-control-regex': 'off',
      'no-fallthrough': 'off',
      'no-inner-declarations': 'off',
      'no-irregular-whitespace': 'off',
      'no-constant-condition': 'off',
      'no-useless-assignment': 'off',
    },
  },
];
