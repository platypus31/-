/// <reference lib="dom" />
// 設計師試看頁的腳本：把圖放大與拖曳、記住問卷的答案、把答案匯出成文字或檔案。
//
// 這一頁沒有後端。答案只放在這台裝置的 localStorage；匯出是在瀏覽器裡組出文字或檔案，
// 不送出任何資料，也不載入任何外部資源。
//
// 用傳統的腳本而不是模組：這一頁要能離線、直接用檔案開，而瀏覽器不讓這樣開的頁面載入模組。
// 整支包在一個函式裡，名字才不會漏到全域。
(function () {
  'use strict';

  /** 答案存在 localStorage 的哪個名字底下。題目大改、舊答案對不上的時候換一個名字 */
  const STORE_KEY = 'preview-feedback-v1';
  const SCALE = [1, 2, 3, 4, 5];
  /** 按一次放大鈕放大幾倍 */
  const ZOOM_STEP = 1.5;
  /** 圖最多放大到多寬（CSS 像素）。再大，瀏覽器要替向量圖準備的點陣圖會吃掉太多記憶體 */
  const MAX_IMAGE_WIDTH = 4800;

  /**
   * @template {Element} T
   * @param {ParentNode} scope
   * @param {string} selector
   * @param {new () => T} type
   * @returns {T}
   */
  function need(scope, selector, type) {
    const found = scope.querySelector(selector);
    if (!(found instanceof type)) throw new Error(`頁面上少了 ${selector}`);
    return found;
  }

  /**
   * @template {Element} T
   * @param {ParentNode} scope
   * @param {string} selector
   * @param {new () => T} type
   * @returns {T[]}
   */
  function all(scope, selector, type) {
    /** @type {T[]} */
    const found = [];
    for (const node of Array.from(scope.querySelectorAll(selector))) {
      if (node instanceof type) found.push(node);
    }
    return found;
  }

  /**
   * 讓一張圖可以放大與拖曳。
   *
   * 用瀏覽器自己的捲動來移動：放大是把圖變寬，圖比外框大就可以捲。這樣手機上用手指拖、
   * 鍵盤按方向鍵都不用另外處理，向量圖放大之後也會重新算過，保持清楚。
   *
   * @param {HTMLElement} viewer
   */
  function setUpViewer(viewer) {
    const stage = need(viewer, '[data-stage]', HTMLElement);
    const image = need(stage, 'img', HTMLImageElement);
    const scaleLabel = need(viewer, '[data-scale]', HTMLElement);
    const zoomIn = need(viewer, '[data-zoom="in"]', HTMLButtonElement);
    const zoomOut = need(viewer, '[data-zoom="out"]', HTMLButtonElement);
    const zoomFit = need(viewer, '[data-zoom="fit"]', HTMLButtonElement);

    // 長寬比讀標籤上寫的寬高：圖是延後載入的，這時候可能還沒下載
    const ratio = Number(image.getAttribute('height')) / Number(image.getAttribute('width'));
    if (!Number.isFinite(ratio) || ratio <= 0) return;

    /** 「看全圖」的時候，圖的寬度是外框的百分之幾 */
    let fit = 100;
    /** 現在是「看全圖」的幾倍 */
    let zoom = 1;

    /** 外框有高度上限（樣式裡的 max-height）。圖照外框的寬度放會超過上限的話，就縮到剛好放得下 */
    function measureFit() {
      const limit = Number.parseFloat(getComputedStyle(stage).maxHeight);
      const full = stage.offsetWidth * ratio;
      fit = Number.isFinite(limit) && full > limit ? ((limit - 1) / full) * 100 : 100;
    }

    function maxZoom() {
      const fitWidth = Math.max(1, (stage.offsetWidth * fit) / 100);
      return Math.max(2, Math.min(8, MAX_IMAGE_WIDTH / fitWidth));
    }

    function show() {
      image.style.width = `${String(fit * zoom)}%`;
      scaleLabel.textContent = `${String(Math.round(zoom * 100))}%`;
      // 到頭的按鈕只標成不能用、不真的關掉：真的關掉的話，用鍵盤按到頭時焦點會不見
      zoomOut.setAttribute('aria-disabled', String(zoom <= 1));
      zoomFit.setAttribute('aria-disabled', String(zoom <= 1));
      zoomIn.setAttribute('aria-disabled', String(zoom >= maxZoom() - 0.001));
      viewer.classList.toggle('can-pan', zoom > 1);
    }

    /**
     * @param {number} next 要變成幾倍
     * @param {number} [x] 放大前後要留在原地的那一點，離外框左邊多遠；不給就用外框的中心
     * @param {number} [y] 同一點離外框上面多遠
     */
    function zoomTo(next, x = stage.clientWidth / 2, y = stage.clientHeight / 2) {
      const target = Math.min(maxZoom(), Math.max(1, next));
      if (Math.abs(target - zoom) < 0.001) return;
      const box = stage.getBoundingClientRect();
      const before = image.getBoundingClientRect();
      zoom = target;
      show();
      if (before.width <= 0 || before.height <= 0) return;
      // 那一點在圖上的位置（0 到 1）不變，所以捲到讓它回到畫面上的同一個地方
      const alongX = (box.left + x - before.left) / before.width;
      const alongY = (box.top + y - before.top) / before.height;
      const after = image.getBoundingClientRect();
      stage.scrollLeft += after.left + alongX * after.width - (box.left + x);
      stage.scrollTop += after.top + alongY * after.height - (box.top + y);
    }

    zoomIn.addEventListener('click', () => {
      zoomTo(zoom * ZOOM_STEP);
    });
    zoomOut.addEventListener('click', () => {
      zoomTo(zoom / ZOOM_STEP);
    });
    zoomFit.addEventListener('click', () => {
      zoomTo(1);
    });

    stage.addEventListener('dblclick', (event) => {
      const box = stage.getBoundingClientRect();
      const atMax = zoom >= maxZoom() - 0.001;
      zoomTo(atMax ? 1 : zoom * 2, event.clientX - box.left, event.clientY - box.top);
    });

    // 按住 Ctrl 或 ⌘ 滾滾輪才放大（觸控板的兩指開合也是這個事件）；平常的滾輪留給捲動頁面
    stage.addEventListener(
      'wheel',
      (event) => {
        if (!event.ctrlKey && !event.metaKey) return;
        event.preventDefault();
        const box = stage.getBoundingClientRect();
        const delta = Math.max(-35, Math.min(35, event.deltaY));
        zoomTo(zoom * Math.exp(-delta * 0.01), event.clientX - box.left, event.clientY - box.top);
      },
      { passive: false },
    );

    stage.addEventListener('keydown', (event) => {
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      if (event.key === '+' || event.key === '=') zoomTo(zoom * ZOOM_STEP);
      else if (event.key === '-' || event.key === '_') zoomTo(zoom / ZOOM_STEP);
      else if (event.key === '0') zoomTo(1);
      else return;
      event.preventDefault();
    });

    // 滑鼠按住拖曳。手指不用處理：外框本來就可以用手指捲
    /** @type {{ pointer: number, x: number, y: number, left: number, top: number } | null} */
    let drag = null;
    stage.addEventListener('pointerdown', (event) => {
      if (event.pointerType !== 'mouse' || event.button !== 0 || zoom <= 1) return;
      drag = {
        pointer: event.pointerId,
        x: event.clientX,
        y: event.clientY,
        left: stage.scrollLeft,
        top: stage.scrollTop,
      };
      stage.setPointerCapture(event.pointerId);
      viewer.classList.add('is-dragging');
    });
    stage.addEventListener('pointermove', (event) => {
      const current = drag;
      if (current?.pointer !== event.pointerId) return;
      stage.scrollLeft = current.left - (event.clientX - current.x);
      stage.scrollTop = current.top - (event.clientY - current.y);
    });
    for (const type of /** @type {const} */ (['pointerup', 'pointercancel'])) {
      stage.addEventListener(type, () => {
        drag = null;
        viewer.classList.remove('is-dragging');
      });
    }

    // 視窗或外框的大小變了，「看全圖」的大小要重算；沒變就不動，免得把正在看的位置弄跑
    function refit() {
      const previous = fit;
      measureFit();
      if (fit !== previous) show();
    }
    window.addEventListener('resize', refit);
    if ('ResizeObserver' in window) new ResizeObserver(refit).observe(stage);

    measureFit();
    show();
  }

  /**
   * @typedef {object} Question
   * @property {string} id
   * @property {string} section 這一題在哪一區
   * @property {string} text 題目
   * @property {string} low 1 分代表什麼
   * @property {string} high 5 分代表什麼
   * @property {string} prompt 文字欄上面的追問
   * @property {HTMLInputElement[]} choices 五個評分的選項
   * @property {HTMLTextAreaElement} note
   */

  /**
   * @typedef {object} Answers
   * @property {string} role
   * @property {Record<string, number>} ratings 每一題的評分，沒評的不在裡面
   * @property {Record<string, string>} notes 每一題的文字，沒寫的不在裡面
   */

  /** @returns {Answers} */
  function noAnswers() {
    return { role: '', ratings: {}, notes: {} };
  }

  /** @param {Element} heading */
  function headingText(heading) {
    const number = heading.querySelector('.num')?.textContent.trim() ?? '';
    const title = Array.from(heading.childNodes)
      .filter((node) => node.nodeType === Node.TEXT_NODE)
      .map((node) => node.textContent ?? '')
      .join('')
      .trim();
    return number ? `${number} ${title}` : title;
  }

  /**
   * 題目與追問寫在頁面上；五個評分的選項在這裡產生，十四題才不必各抄一遍。
   *
   * @param {HTMLFieldSetElement} field
   * @returns {Question}
   */
  function setUpQuestion(field) {
    const id = field.dataset.question ?? '';
    const low = field.dataset.low ?? '';
    const high = field.dataset.high ?? '';
    const rate = need(field, '[data-rate]', HTMLElement);
    const heading = field.closest('section')?.querySelector('h2');

    const choices = SCALE.map((value) => {
      const label = document.createElement('label');
      const input = document.createElement('input');
      input.type = 'radio';
      input.name = id;
      input.value = String(value);
      if (value === 1) input.setAttribute('aria-label', `1，${low}`);
      if (value === 5) input.setAttribute('aria-label', `5，${high}`);
      const face = document.createElement('span');
      face.textContent = String(value);
      label.append(input, face);
      rate.append(label);
      return input;
    });
    const ends = document.createElement('div');
    ends.className = 'rate-ends';
    for (const text of [`1 = ${low}`, `5 = ${high}`]) {
      const end = document.createElement('span');
      end.textContent = text;
      ends.append(end);
    }
    rate.append(ends);

    return {
      id,
      section: heading ? headingText(heading) : '',
      text: need(field, 'legend', HTMLLegendElement).textContent.trim(),
      low,
      high,
      prompt: need(field, 'label[for]', HTMLLabelElement).textContent.trim(),
      choices,
      note: need(field, 'textarea', HTMLTextAreaElement),
    };
  }

  /** @param {number} value */
  function two(value) {
    return String(value).padStart(2, '0');
  }

  function setUpFeedback() {
    const questions = all(document, 'fieldset[data-question]', HTMLFieldSetElement).map(setUpQuestion);
    const roles = all(document, 'input[name="role"]', HTMLInputElement);
    const progress = need(document, '[data-progress]', HTMLElement);
    const status = need(document, '[data-status]', HTMLElement);
    const outputBox = need(document, '[data-output-box]', HTMLElement);
    const output = need(document, '[data-output]', HTMLTextAreaElement);
    let storageWarned = false;

    /**
     * @param {string} message
     * @param {boolean} [problem]
     */
    function say(message, problem = false) {
      status.textContent = message;
      status.classList.toggle('is-problem', problem);
    }

    /** @returns {Answers} */
    function stored() {
      const answers = noAnswers();
      /** @type {unknown} */
      let saved;
      try {
        saved = JSON.parse(localStorage.getItem(STORE_KEY) ?? 'null');
      } catch {
        // 讀不到（瀏覽器不讓這一頁存資料）或內容壞了，都當成還沒填過
        return answers;
      }
      if (typeof saved !== 'object' || saved === null) return answers;
      const { role, ratings, notes } = /** @type {Record<string, unknown>} */ (saved);
      if (typeof role === 'string') answers.role = role;
      if (typeof ratings === 'object' && ratings !== null) {
        for (const [id, value] of Object.entries(ratings)) {
          if (typeof value === 'number' && SCALE.includes(value)) answers.ratings[id] = value;
        }
      }
      if (typeof notes === 'object' && notes !== null) {
        for (const [id, value] of Object.entries(notes)) {
          if (typeof value === 'string') answers.notes[id] = value;
        }
      }
      return answers;
    }

    /** 畫面上現在填了什麼 @returns {Answers} */
    function filled() {
      const answers = noAnswers();
      answers.role = roles.find((input) => input.checked)?.value ?? '';
      for (const question of questions) {
        const picked = question.choices.find((input) => input.checked);
        if (picked) answers.ratings[question.id] = Number(picked.value);
        if (question.note.value.trim()) answers.notes[question.id] = question.note.value;
      }
      return answers;
    }

    /** @param {Answers} answers */
    function fill(answers) {
      for (const input of roles) input.checked = input.value === answers.role;
      for (const question of questions) {
        const rating = answers.ratings[question.id];
        for (const input of question.choices) input.checked = Number(input.value) === rating;
        question.note.value = answers.notes[question.id] ?? '';
      }
    }

    /** @param {Answers} answers */
    function isEmpty(answers) {
      return (
        !answers.role && Object.keys(answers.ratings).length === 0 && Object.keys(answers.notes).length === 0
      );
    }

    /** @param {Answers} answers */
    function showProgress(answers) {
      const rated = Object.keys(answers.ratings).length;
      const noted = Object.keys(answers.notes).length;
      progress.textContent = `已經評分 ${String(rated)} / ${String(questions.length)} 題，寫了 ${String(noted)} 則說明。答案會自動存在這台裝置上。`;
    }

    function save() {
      const answers = filled();
      showProgress(answers);
      try {
        localStorage.setItem(STORE_KEY, JSON.stringify(answers));
      } catch {
        if (storageWarned) return;
        storageWarned = true;
        say(
          '這個瀏覽器不讓這一頁存資料（例如無痕視窗）。答案還在畫面上，但關掉分頁就會不見，請填完就複製或下載。',
          true,
        );
      }
    }

    /**
     * 給人讀的純文字：貼到訊息裡就看得懂，不必對照題目。
     *
     * @param {Answers} answers
     * @param {Date} now
     */
    function reportText(answers, now) {
      const date = `${String(now.getFullYear())}-${two(now.getMonth() + 1)}-${two(now.getDate())}`;
      const lines = [
        '設計師試看頁的回饋',
        `填寫時間：${date} ${two(now.getHours())}:${two(now.getMinutes())}`,
        `角色：${answers.role || '（沒填）'}`,
      ];
      let section = '';
      for (const question of questions) {
        if (question.section !== section) {
          section = question.section;
          lines.push('', `【${section}】`);
        } else {
          lines.push('');
        }
        const rating = answers.ratings[question.id];
        const note = answers.notes[question.id]?.trim();
        lines.push(
          `問：${question.text}`,
          `評分：${rating === undefined ? '（沒填）' : `${String(rating)} / 5`}（1 = ${question.low}，5 = ${question.high}）`,
          question.prompt,
          `答：${note ?? '（沒填）'}`,
        );
      }
      return `${lines.join('\n')}\n`;
    }

    /**
     * 給程式讀的資料：之後要把好幾個人的回饋放在一起比，用這個比較方便。題目也寫在裡面，
     * 所以就算之後頁面上的題目改了，這個檔仍然看得懂當時問的是什麼。
     *
     * @param {Answers} answers
     * @param {Date} now
     */
    function reportData(answers, now) {
      return {
        kind: '設計師試看頁的回饋',
        version: 1,
        filledAt: now.toISOString(),
        role: answers.role || null,
        answers: questions.map((question) => ({
          id: question.id,
          section: question.section,
          question: question.text,
          rating: answers.ratings[question.id] ?? null,
          scale: { 1: question.low, 5: question.high },
          prompt: question.prompt,
          note: answers.notes[question.id]?.trim() ?? '',
        })),
      };
    }

    /** @param {Answers} answers */
    function summary(answers) {
      return `${String(Object.keys(answers.ratings).length)} 題評分、${String(Object.keys(answers.notes).length)} 則說明`;
    }

    async function copyReport() {
      const answers = filled();
      if (isEmpty(answers)) {
        say('還沒有任何答案。請先回答上面的問題，再按這個按鈕。', true);
        return;
      }
      const text = reportText(answers, new Date());
      output.value = text;
      outputBox.hidden = false;
      let copied;
      try {
        await navigator.clipboard.writeText(text);
        copied = true;
      } catch {
        // 有些情況瀏覽器不給用剪貼簿（不是安全連線、沒有得到同意）。退回「選起來再複製」的舊做法
        output.focus();
        output.select();
        try {
          copied = document.execCommand('copy');
        } catch {
          copied = false;
        }
      }
      if (copied) say(`已經複製（${summary(answers)}）。請貼到訊息裡，傳給把這個連結給你的人。`);
      else say('沒辦法自動複製。請在下面那一格裡全選、複製，再貼到訊息裡。', true);
    }

    function downloadReport() {
      const answers = filled();
      if (isEmpty(answers)) {
        say('還沒有任何答案。請先回答上面的問題，再按這個按鈕。', true);
        return;
      }
      const now = new Date();
      const name = `preview-feedback-${String(now.getFullYear())}${two(now.getMonth() + 1)}${two(now.getDate())}-${two(now.getHours())}${two(now.getMinutes())}.json`;
      const file = new Blob([`${JSON.stringify(reportData(answers, now), null, 2)}\n`], {
        type: 'application/json',
      });
      const address = URL.createObjectURL(file);
      const link = document.createElement('a');
      link.href = address;
      link.download = name;
      document.body.append(link);
      link.click();
      link.remove();
      window.setTimeout(() => {
        URL.revokeObjectURL(address);
      }, 2000);
      say(`已經下載 ${name}（${summary(answers)}）。請把這個檔案傳給把這個連結給你的人。`);
    }

    function clearAnswers() {
      if (!window.confirm('要清除這台裝置上的所有答案嗎？清掉之後救不回來。')) return;
      fill(noAnswers());
      output.value = '';
      outputBox.hidden = true;
      showProgress(noAnswers());
      try {
        localStorage.removeItem(STORE_KEY);
        say('答案已經清除。');
      } catch {
        say('畫面上的答案清掉了，但這個瀏覽器不讓這一頁動它存的資料。', true);
      }
    }

    fill(stored());
    showProgress(filled());
    document.addEventListener('input', save);
    document.addEventListener('change', save);
    need(document, '[data-action="copy"]', HTMLButtonElement).addEventListener('click', () => {
      void copyReport();
    });
    need(document, '[data-action="download"]', HTMLButtonElement).addEventListener('click', downloadReport);
    need(document, '[data-action="clear"]', HTMLButtonElement).addEventListener('click', clearAnswers);
  }

  for (const viewer of all(document, '[data-viewer]', HTMLElement)) setUpViewer(viewer);
  setUpFeedback();
})();
