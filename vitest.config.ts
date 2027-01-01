import { defineConfig } from 'vitest/config';

// 新架構的測試。舊版程式有自己的測試，用 npm test --workspace @shoemaker/legacy 執行。
export default defineConfig({
  test: {
    include: ['packages/*/tests/**/*.test.ts', 'apps/*/tests/**/*.test.ts', 'tools/tests/**/*.test.ts'],
  },
});
