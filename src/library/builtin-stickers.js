// 內建元件圖：assets/elements/manifest.json 列出的圖檔，打包時轉成 data URL 放進網頁
import manifest from '../../assets/elements/manifest.json';

const files = import.meta.glob('../../assets/elements/*.{png,jpg,jpeg,webp,svg}', {
  eager: true,
  query: '?inline',
  import: 'default',
});

export const BUILTIN_STK = {
  ver: manifest.ver,
  items: manifest.items.map((m) => ({
    id: m.id,
    name: m.name,
    slot: m.slot,
    w: m.w,
    h: m.h,
    url: files['../../assets/elements/' + m.file.split('/').pop()],
  })),
};
