// 3D 檢視：讀成品包的 shoe.glb，可以旋轉、縮放，零件可以一個一個藏起來，也可以拆開來看。
// 只負責畫：形狀、位置、顏色都照檔案，不在這裡算。拆開時每個零件往哪裡搬、搬多遠也是檔案裡的（名稱是
// explode 的那一段動畫，製成核心算的），這裡只是把它停在使用者拉到的地方。
import {
  AnimationMixer,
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
/** 檔案裡拆解圖那一段動畫的名稱（製成核心的 pack/glb.py 寫的） */
const EXPLODE = 'explode';
/** 動畫播到最後一刻會繞回開頭，所以最多停在這個比例：差的不到萬分之一，看不出來 */
const NEARLY_ALL = 0.9999;

/**
 * @typedef {object} Viewer
 * @property {(source: string, shown: boolean) => void} show 顯示或隱藏一個零件（設計檔裡的代號）
 * @property {(view: string) => void} look 換一邊看
 * @property {(closer: boolean) => void} zoom
 * @property {boolean} explodes 檔案裡有沒有拆解圖
 * @property {(amount: number) => void} explode 拆開多少：0 是組好的，1 是完全拆開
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
    const { scene: shoe, animations } = await new GLTFLoader().parseAsync(glb.buffer, '');
    /** @type {Map<string, import('three').Object3D>} */
    const parts = new Map();
    shoe.traverse((node) => {
      const source = node.userData['source'];
      if (typeof source === 'string') parts.set(source, node);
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

    /** 現在這個樣子的中心，與包得住它的球的半徑 */
    const measure = () => {
      const bounds = new Box3().setFromObject(shoe);
      return { middle: bounds.getCenter(new Vector3()), radius: bounds.getSize(new Vector3()).length() / 2 };
    };
    const together = measure();
    // 拆解圖：把那一段動畫停在某個時刻。先量完全拆開時有多大，拉開的時候鏡頭才知道要退多遠
    const clip = animations.find((each) => each.name === EXPLODE);
    const mixer = clip ? new AnimationMixer(shoe) : null;
    if (mixer && clip) mixer.clipAction(clip).play();
    /** @param {number} amount */
    const pose = (amount) => {
      mixer?.setTime(Math.min(Math.max(amount, 0), NEARLY_ALL) * (clip?.duration ?? 0));
      shoe.updateMatrixWorld(true);
    };
    pose(1);
    const apart = measure();
    pose(0);
    const middle = together.middle.clone();
    let radius = together.radius;

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.minDistance = together.radius * 0.5;
    controls.maxDistance = apart.radius * 12;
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
        const part = parts.get(source);
        if (part) part.visible = shown;
        draw();
      },
      look,
      explodes: mixer !== null,
      explode: (amount) => {
        pose(amount);
        // 鏡頭照原本的方向，跟著變大的範圍退後（或靠回來），整個拆開的樣子才留在畫面裡
        const before = radius;
        radius = together.radius + (apart.radius - together.radius) * amount;
        middle.lerpVectors(together.middle, apart.middle, amount);
        const away = camera.position
          .clone()
          .sub(controls.target)
          .multiplyScalar(radius / before);
        controls.target.copy(middle);
        camera.position.copy(middle).add(away);
        controls.update();
        draw();
      },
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
        mixer?.stopAllAction();
        renderer.domElement.remove();
        renderer.dispose();
      },
    };
  } catch (error) {
    renderer.dispose();
    throw error;
  }
}
