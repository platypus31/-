// 3D 檢視：讀成品包的 shoe.glb，可以旋轉、縮放，零件可以一個一個藏起來。
// 只負責畫：形狀、位置、顏色都照檔案，不在這裡算。
import {
  Box3,
  Color,
  DirectionalLight,
  HemisphereLight,
  PerspectiveCamera,
  Scene,
  Vector3,
  WebGLRenderer,
} from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { owner } from './texts.js';

/**
 * 從哪一邊看：相機在鞋子的哪個方向。檔案裡 X 是鞋子的長度方向，Y 朝上（格式的規定）。
 *
 * @type {Readonly<Record<string, readonly [number, number, number]>>}
 */
const VIEWS = {
  start: [-0.45, 0.45, -1],
  lateral: [0, 0.05, -1],
  medial: [0, 0.05, 1],
  top: [0, 1, -0.001],
  bottom: [0, -1, -0.001],
  heel: [1, 0.15, 0],
};
/** 視角（度）。窄一點比較像拍產品照，邊緣不會變形 */
const FIELD_OF_VIEW = 24;
const ZOOM_STEP = 1.25;

/**
 * @typedef {object} Viewer
 * @property {(source: string, shown: boolean) => void} show 顯示或隱藏一個零件（設計檔裡的代號），連同做在它上面的車線、鞋眼這些細節
 * @property {(view: string) => void} look 換一邊看
 * @property {(closer: boolean) => void} zoom
 * @property {() => void} dispose
 */

/**
 * @param {HTMLElement} box 放畫面的地方
 * @param {Uint8Array<ArrayBuffer>} glb
 * @returns {Promise<Viewer>} 這台裝置不能畫 3D 時丟例外
 */
export async function openViewer(box, glb) {
  const renderer = new WebGLRenderer({ antialias: true });
  try {
    const { scene: shoe } = await new GLTFLoader().parseAsync(glb.buffer, '');
    /** @type {Map<string, import('three').Object3D[]>} */
    const parts = new Map();
    shoe.traverse((node) => {
      const source = owner(node.userData);
      if (source !== null) parts.set(source, [...(parts.get(source) ?? []), node]);
    });

    const scene = new Scene();
    scene.background = new Color('#ffffff');
    scene.add(shoe, new HemisphereLight('#ffffff', '#b9b4aa', 2));
    const camera = new PerspectiveCamera(FIELD_OF_VIEW, 1, 0.01, 20);
    // 主光跟著相機走，轉到哪一邊都看得清楚
    const key = new DirectionalLight('#ffffff', 1.8);
    key.position.set(-0.4, 0.8, 1);
    camera.add(key);
    scene.add(camera);

    const bounds = new Box3().setFromObject(shoe);
    const middle = bounds.getCenter(new Vector3());
    const radius = bounds.getSize(new Vector3()).length() / 2;

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.minDistance = radius * 0.5;
    controls.maxDistance = radius * 12;
    // 沒有在動就不畫，不讓筆電的風扇一直轉
    let waiting = 0;
    const draw = () => {
      waiting ||= requestAnimationFrame(() => {
        waiting = 0;
        renderer.render(scene, camera);
      });
    };
    controls.addEventListener('change', draw);

    /** 整隻鞋剛好放得下的距離；畫面比較窄的時候要退遠一點 */
    const fitting = () => {
      const half = (FIELD_OF_VIEW * Math.PI) / 360;
      return (radius * 0.94) / Math.sin(Math.min(half * Math.min(1.35, camera.aspect), Math.PI / 3));
    };
    /** @param {string} view */
    const look = (view) => {
      const [x, y, z] = VIEWS[view] ?? [0, 0, -1];
      controls.target.copy(middle);
      camera.position.set(x, y, z).setLength(fitting()).add(middle);
      controls.update();
      draw();
    };

    const fit = () => {
      const { clientWidth, clientHeight } = box;
      if (clientWidth === 0 || clientHeight === 0) return;
      renderer.setPixelRatio(Math.min(globalThis.devicePixelRatio, 2));
      renderer.setSize(clientWidth, clientHeight);
      camera.aspect = clientWidth / clientHeight;
      camera.updateProjectionMatrix();
      draw();
    };
    renderer.domElement.setAttribute('role', 'img');
    renderer.domElement.setAttribute('aria-label', '組好的鞋（一隻腳）的 3D 初稿');
    box.prepend(renderer.domElement);
    const resized = new ResizeObserver(fit);
    resized.observe(box);
    fit();
    look('start');

    return {
      show: (source, shown) => {
        for (const node of parts.get(source) ?? []) node.visible = shown;
        draw();
      },
      look,
      zoom: (closer) => {
        const away = camera.position.clone().sub(controls.target);
        const length = away.length() * (closer ? 1 / ZOOM_STEP : ZOOM_STEP);
        away.setLength(Math.min(controls.maxDistance, Math.max(controls.minDistance, length)));
        camera.position.copy(controls.target).add(away);
        controls.update();
        draw();
      },
      dispose: () => {
        resized.disconnect();
        cancelAnimationFrame(waiting);
        controls.dispose();
        renderer.domElement.remove();
        renderer.dispose();
      },
    };
  } catch (error) {
    renderer.dispose();
    throw error;
  }
}
