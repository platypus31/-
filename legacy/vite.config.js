import { copyFileSync } from 'node:fs';
import { defineConfig } from 'vite';
import { viteSingleFile } from 'vite-plugin-singlefile';

// 打包成單一個 HTML 檔：dist/index.html（網站首頁）。
// 另外複製成 dist/製鞋匠.html（離線直接開）與 dist/artifact.html（品牌掃描用）。
export default defineConfig({
  json: { stringify: true },
  build: { target: 'es2022', chunkSizeWarningLimit: 4000 },
  plugins: [
    viteSingleFile(),
    {
      name: 'copy-outputs',
      closeBundle() {
        for (const name of ['製鞋匠.html', 'artifact.html']) copyFileSync('dist/index.html', 'dist/' + name);
      },
    },
  ],
});
