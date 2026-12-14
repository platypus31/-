// 鞋型幾何：由款式參數算出側面輪廓與各部位位置
import { G, cl, f1, pt } from './util.js';

/* ---------- geometry ---------- */
export function cr(pts) {
  let d = '';
  for (let i = 0; i < pts.length - 1; i++) {
    const p0 = pts[i - 1] || pts[i],
      p1 = pts[i],
      p2 = pts[i + 1],
      p3 = pts[i + 2] || p2;
    d += `C${f1(p1[0] + (p2[0] - p0[0]) / 6)} ${f1(p1[1] + (p2[1] - p0[1]) / 6)} ${f1(p2[0] - (p3[0] - p1[0]) / 6)} ${f1(p2[1] - (p3[1] - p1[1]) / 6)} ${f1(p2[0])} ${f1(p2[1])}`;
  }
  return d;
}
export function okProf(o) {
  const ok = (a, n) =>
    Array.isArray(a) &&
    a.length >= n &&
    a.length <= 81 &&
    a.every((v) => typeof v === 'number' && v >= 0 && v <= 300);
  return (
    !!o &&
    typeof o.hx === 'number' &&
    o.hx >= 0 &&
    o.hx <= 56 &&
    ok(o.st, 5) &&
    ok(o.bt, 5) &&
    ok(o.top, 5) &&
    (o.w == null || ok(o.w, 5)) &&
    (o.sw == null || ok(o.sw, 5))
  );
}
export function geo(st) {
  const p = st.p,
    f = st.f,
    X0 = 58,
    X1 = 558;
  // 描輪廓：st.prof＝照片描出來的三條線（離地高度），有的話取代用數值算出來的鞋底上緣／下緣／鞋面上緣；hx＝鞋底往後跟外伸出多少
  const PF = st.prof && f.useProf !== false && okProf(st.prof) ? st.prof : null,
    XS = X0 - (PF ? PF.hx : 0);
  const ipP = (a, x, x0) => {
    const t = cl((x - x0) / (X1 - x0), 0, 1) * (a.length - 1),
      i = Math.min(a.length - 2, Math.floor(t));
    return G - (a[i] + (a[i + 1] - a[i]) * (t - i));
  };
  const PT = PF ? (x) => ipP(PF.top, x, X0) : null;
  const ST = PF
    ? (x) => ipP(PF.st, x, XS)
    : (x) => {
        const t = cl((x - X0) / (X1 - X0), 0, 1);
        return G - (p.sh * (1 - t) + p.sf * t) - p.ts * Math.pow(Math.max(0, (t - 0.68) / 0.32), 2);
      };
  const BT = PF
    ? (x) => ipP(PF.bt, x, XS)
    : (x) => {
        const t = cl((x - X0) / (X1 - X0), 0, 1);
        return (
          G -
          p.ts * 0.92 * Math.pow(Math.max(0, (t - 0.72) / 0.28), 2) -
          (p.hr || 0) * Math.pow(Math.max(0, (0.18 - t) / 0.18), 2)
        );
      };
  const OT = (x) => BT(x) - p.ot;
  const MS = (x) => ST(x) + (OT(x) - ST(x)) * 0.45;
  const xs = [];
  for (let x = X0; x < X1; x += 25) xs.push(x);
  xs.push(X1);
  const P = (fn) => xs.map((x) => [x, fn(x)]);
  const RP = (fn) =>
    xs
      .slice()
      .reverse()
      .map((x) => [x, fn(x)]);
  const xsS =
      PF && XS < X0 - 4
        ? (() => {
            const a = [];
            for (let x = XS; x < X0 - 4; x += 10) a.push(x);
            return a.concat(xs);
          })()
        : xs,
    PS = (fn) => xsS.map((x) => [x, fn(x)]),
    RPS = (fn) =>
      xsS
        .slice()
        .reverse()
        .map((x) => [x, fn(x)]);
  const soleD =
    `M${f1(XS)} ${f1(ST(XS))}` +
    cr(PS(ST)) +
    `Q${X1 + 14} ${f1((ST(X1) + BT(X1)) / 2)} ${X1} ${f1(BT(X1))}` +
    cr(RPS(BT)) +
    `Q${f1(XS - 12)} ${f1((ST(XS) + BT(XS)) / 2)} ${f1(XS)} ${f1(ST(XS))}Z`;
  const outD =
    `M${f1(XS)} ${f1(OT(XS))}` +
    cr(PS(OT)) +
    `Q${X1 + 10} ${f1((OT(X1) + BT(X1)) / 2)} ${X1} ${f1(BT(X1))}` +
    cr(RPS(BT)) +
    `Q${f1(XS - 10)} ${f1((OT(XS) + BT(XS)) / 2)} ${f1(XS)} ${f1(OT(XS))}Z`;
  const mid2D = f.split
    ? `M${f1(XS)} ${f1(ST(XS))}` +
      cr(PS(ST)) +
      `Q${X1 + 11} ${f1((ST(X1) + MS(X1)) / 2)} ${X1} ${f1(MS(X1))}` +
      cr(RPS(MS)) +
      `Q${f1(XS - 10)} ${f1((ST(XS) + MS(XS)) / 2)} ${f1(XS)} ${f1(ST(XS))}Z`
    : '';
  const CU = (x) => (ST(x) + OT(x)) / 2;
  const cupD = f.cup ? `M${f1(XS)} ${f1(CU(XS))}` + cr(PS(CU)) : '';
  const toeProf = () => {
    if (PT)
      return [
        [468, PT(468)],
        [518, PT(518)],
        [546, PT(546)],
        [X1 + 3, Math.min(PT(X1), ST(X1) - 3)],
        [X1, ST(X1)],
      ];
    const LT =
      f.last === 'square'
        ? [
            [468, 1.02],
            [522, 0.97],
            [552, 0.72],
            [X1 + 7, 0.3],
          ]
        : f.last === 'point'
          ? [
              [468, 0.9],
              [518, 0.62],
              [548, 0.3],
              [X1 + 9, 0.08],
            ]
          : f.last === 'round'
            ? [
                [468, 1],
                [520, 0.93],
                [549, 0.66],
                [X1 + 5, 0.14],
              ]
            : [
                [468, 1],
                [518, 0.84],
                [546, 0.5],
                [X1 + 4, null],
              ];
    return LT.map(([x, k]) => [x, k == null ? ST(X1) - 3 : ST(Math.min(x, X1)) - p.toeH * k]).concat([
      [X1, ST(X1)],
    ]);
  };
  const tx = 236,
    vx = 400,
    yTop = PT ? PT(84) : G - p.sh - p.H;
  const ty = PT ? PT(tx) : f.boot ? yTop + 6 : yTop - 2,
    vy = PT ? PT(vx) : ST(vx) - p.vampH;
  const collar = PT
    ? [
        [72, PT(72)],
        [110, PT(110)],
        [160, PT(160)],
        [205, PT(205)],
      ]
    : f.boot
      ? [
          [66, yTop],
          [140, yTop + 2],
          [200, yTop + 4],
        ]
      : [
          [66, yTop],
          [110, yTop + p.dip * 0.7],
          [160, yTop + p.dip],
          [205, yTop + p.dip * 0.55],
        ];
  const topPts = [
    ...collar,
    [tx, ty],
    ...(PT
      ? [
          [tx + 40, PT(tx + 40)],
          [tx + 82, PT(tx + 82)],
          [tx + 124, PT(tx + 124)],
        ]
      : f.lacing === 'none'
        ? [
            [tx + 56, ty + (vy - ty) * 0.32 - 7],
            [tx + 112, ty + (vy - ty) * 0.66 - 6],
          ]
        : []),
    [vx, vy],
    ...toeProf(),
  ];
  const upperD =
    (PT
      ? `M${X0} ${f1(ST(X0))}` + cr([[X0, ST(X0)], [61, PT(61)], [65, PT(65)], ...topPts])
      : `M${X0} ${f1(ST(X0))}Q48 ${f1((ST(X0) + yTop) / 2)} 66 ${f1(yTop)}` + cr(topPts)) +
    cr(RP(ST)) +
    'Z';
  const tongueD = `M${tx - 8} ${f1(ty + 16)}C${tx - 12} ${f1(ty - 8)} ${tx - 2} ${f1(ty - 24)} ${tx + 16} ${f1(ty - 27)}C${tx + 32} ${f1(ty - 28)} ${tx + 40} ${f1(ty - 12)} ${tx + 46} ${f1(ty + 18)}Z`;
  const tabD =
    f.heelTab === 'loop'
      ? `M56 ${f1(yTop + 12)}C42 ${f1(yTop - 46)} 100 ${f1(yTop - 46)} 88 ${f1(yTop + 12)}L80 ${f1(yTop + 12)}C88 ${f1(yTop - 32)} 52 ${f1(yTop - 32)} 64 ${f1(yTop + 12)}Z`
      : f.heelTab === 'fin'
        ? `M56 ${f1(yTop + 14)}L34 ${f1(yTop - 30)}Q48 ${f1(yTop - 36)} 92 ${f1(yTop + 4)}L88 ${f1(yTop + 14)}Z`
        : `M58 ${f1(yTop + 12)}C50 ${f1(yTop - 14)} 60 ${f1(yTop - 28)} 72 ${f1(yTop - 27)}C84 ${f1(yTop - 26)} 86 ${f1(yTop - 12)} 82 ${f1(yTop + 12)}Z`;
  const far = [
    [66, yTop],
    [120, yTop + p.dip * 0.28],
    [170, yTop + p.dip * 0.42],
    [tx, ty],
  ];
  const liningD =
    !f.boot && p.dip > 8
      ? `M66 ${f1(yTop)}` +
        cr(far) +
        `L${tx} ${f1(ty + 30)}L160 ${f1(yTop + p.dip + 12)}L66 ${f1(yTop + 20)}Z`
      : '';
  const dxl = vx - tx,
    dyl = vy - ty,
    ll = Math.hypot(dxl, dyl),
    nx = -dyl / ll,
    ny = dxl / ll,
    we = f.we;
  const laceY = (x) => ty + ((vy - ty) * (x - tx)) / (vx - tx);
  const ov = {},
    A = {};
  if (f.toe === 'cap') {
    const xc = f.xc,
      h = p.toeH * f.capH;
    ov.toe = `M${f1(xc)} 330L${f1(xc)} ${f1(ST(xc) + 1)}C${f1(xc - 6)} ${f1(ST(xc) - h * 0.6)} ${f1(xc + 24)} ${f1(ST(xc + 30) - h)} ${f1(xc + 70)} ${f1(ST(xc + 70) - h - 2)}L640 ${f1(ST(X1) - h - 20)}L640 330Z`;
    A.toe = [xc + 62, ST(xc + 62) - h * 0.45];
  }
  if (f.toe === 'wing') {
    const h = p.toeH;
    ov.toe = `M330 330L330 ${f1(ST(330) + 1)}C360 ${f1(ST(360) - 8)} 400 ${f1(ST(400) - h * 0.35)} 440 ${f1(ST(440) - h * 0.95)}C470 ${f1(ST(470) - h * 1.25)} 520 ${f1(ST(520) - h)} 640 ${f1(ST(X1) - h)}L640 330Z`;
    A.toe = [470, ST(470) - h * 0.5];
  }
  if (f.toe === 'bumper') {
    const xb = f.xb,
      h = f.bh;
    ov.toe = `M${f1(xb)} 330L${f1(xb)} ${f1(ST(xb))}C${f1(xb + 12)} ${f1(ST(xb) - h)} ${f1(xb + 40)} ${f1(ST(xb + 40) - h - 2)} ${f1(xb + 70)} ${f1(ST(xb + 70) - h - 3)}L640 ${f1(ST(X1) - h - 6)}L640 330Z`;
    A.toe = [536, ST(536) - h * 0.45];
  }
  if (f.mud) {
    const xs0 = f.mudR === 'front' ? 350 : X0 - 20,
      xe0 = f.mudR === 'rear' ? 250 : X1 + 40,
      part = f.mudR && f.mudR !== 'full',
      tp = (x) => (part ? cl((x - xs0) / 50, 0, 1) * cl((xe0 - x) / 50, 0, 1) : 1),
      pts = [];
    for (let x = xs0; x <= xe0; x += 20)
      pts.push([x, ST(x) - (f.m + f.mA * Math.sin(x / 70 + f.mPh)) * tp(x)]);
    ov.mud = `M${xs0} 330L${pt(pts[0])}` + cr(pts) + `L${xe0} 330Z`;
    const mx = f.mudR === 'front' ? 470 : f.mudR === 'rear' ? 150 : 300;
    A.mud = [mx, ST(mx) - (f.m + f.mA * Math.sin(mx / 70 + f.mPh)) * 0.5];
  }
  if (f.heel !== 'none') {
    const xh = f.xh;
    ov.heel =
      f.heel === 'high'
        ? `M-10 330L${f1(xh)} 330L${f1(xh)} ${f1(ST(xh))}C${f1(xh - 6)} ${f1(ST(xh) - p.H * 0.5)} ${f1(xh - 22)} ${f1(yTop + 14)} ${f1(xh - 56)} ${f1(yTop - 12)}L-10 ${f1(yTop - 12)}Z`
        : `M-10 330L${f1(xh)} 330L${f1(xh)} ${f1(ST(xh))}C${f1(xh - 4)} ${f1(ST(xh) - p.H * 0.35)} ${f1(xh - 30)} ${f1(yTop + p.H * 0.48)} 40 ${f1(yTop + p.H * 0.5)}L-10 ${f1(yTop + p.H * 0.5)}Z`;
    A.heel = [xh - 44, (ST(xh) + (f.heel === 'high' ? yTop + 20 : yTop + p.H * 0.5)) / 2];
  }
  const stripe = (x0, ex, w) => {
    const S = [x0, ST(x0) + 2],
      E = [ex, laceY(ex) + we + 4],
      c1 = [x0 + 40 + f.sk, S[1] - 40],
      c2 = [ex - 40, E[1] + 40 + f.sk];
    return `M${pt(S)}C${pt(c1)} ${pt(c2)} ${pt(E)}L${pt([E[0] + w, E[1] + 2])}C${pt([c2[0] + w, c2[1] + w * 0.4])} ${pt([c1[0] + w, c1[1] + w * 0.4])} ${pt([S[0] + w * 1.4, S[1]])}Z`;
  };
  if (f.side === 'stripe') {
    ov.side = stripe(f.sx, f.ex, f.sw);
    A.side = [(f.sx + f.ex) / 2 + f.sw * 0.7, (ST(f.sx) + laceY(f.ex) + we) / 2 + 4];
  }
  if (f.side === 'bands') {
    ov.side = stripe(f.sx, f.ex, 8) + stripe(f.sx + 26, f.ex + 26, 8);
    A.side = [(f.sx + f.ex) / 2 + 4, (ST(f.sx) + laceY(f.ex) + we) / 2 + 4];
  }
  if (f.side === 'swoop') {
    const S = [120, ST(120) - 6],
      C = [300, laceY(300) + we + 30],
      E = [470, ST(470) - 6],
      w = f.sw;
    ov.side = `M${pt(S)}Q${pt(C)} ${pt(E)}L${pt([E[0], E[1] + 10])}Q${pt([C[0], C[1] + w * 1.8])} ${pt([S[0], S[1] + 10])}Z`;
    A.side = [300, 0.25 * S[1] + 0.5 * C[1] + 0.25 * E[1] + w * 0.45];
  }
  ov.eyestay = `M${pt([tx - 10, ty - 6])}L${pt([vx + 10, vy - 6])}L${pt([vx + 10 + nx * we, vy - 6 + ny * we])}L${pt([tx - 10 + nx * we, ty - 6 + ny * we])}Z`;
  const eye = [],
    bars = [],
    n = f.eyelets;
  for (let i = 0; i < n; i++) {
    const t = 0.07 + (0.86 * i) / (n - 1),
      px = tx + dxl * t,
      py = ty + dyl * t,
      ex = px + nx * we * 0.55,
      ey = py + ny * we * 0.55;
    eye.push([ex, ey]);
    bars.push([ex, ey, px - nx * 3 - (dxl / ll) * 4, py - ny * 3 - (dyl / ll) * 4]);
  }
  const lugs = [];
  if (p.lug > 0.5)
    for (let x = X0 + 8; x < X1 - 30; x += 27) {
      const y = BT(x + 10),
        y2 = BT(x + 20);
      lugs.push(
        `M${f1(x)} ${f1(y - 1)}L${f1(x + 21)} ${f1(y2 - 1)}L${f1(x + 19)} ${f1(y2 + p.lug)}Q${f1(x + 10.5)} ${f1((y + y2) / 2 + p.lug + 1.5)} ${f1(x + 2)} ${f1(y + p.lug)}Z`,
      );
    }
  const ae = Math.floor(n / 2);
  A.upper = [180, yTop + (f.boot ? 44 : p.dip + 26)];
  A.tongue = [tx + 18, ty - 14];
  A.lining = [150, yTop + p.dip * 0.45 + 1];
  A.tab = [70, yTop - 14];
  A.eyestay = [(eye[ae][0] + eye[ae - 1][0]) / 2, (eye[ae][1] + eye[ae - 1][1]) / 2];
  A.laces = [(bars[1][0] + bars[1][2]) / 2, (bars[1][1] + bars[1][3]) / 2];
  if (f.split) {
    A.midsole = [300, (MS(300) + OT(300)) / 2];
    A.midsole2 = [300, (ST(300) + MS(300)) / 2];
  } else A.midsole = [300, (ST(300) + OT(300)) / 2];
  A.outsole = [360, BT(360) - p.ot / 2];
  const tl = [[X0, ST(X0)], ...topPts];
  const TL = (x) => {
    if (x <= tl[0][0]) return tl[0][1];
    for (let i = 0; i < tl.length - 1; i++) {
      const a = tl[i],
        b = tl[i + 1];
      if (x <= b[0]) {
        const t = (x - a[0]) / (b[0] - a[0] || 1);
        return a[1] + (b[1] - a[1]) * t;
      }
    }
    return tl[tl.length - 1][1];
  };
  if (f.lacing === 'none') A.upper = [330, (TL(330) + ST(330)) / 2];
  {
    const HH = (x, t) => ST(x) - (ST(x) - TL(x)) * t,
      W = f.sw,
      a1 = f.smA == null ? 0.5 : f.smA,
      a2 = f.smB == null ? 0.5 : f.smB;
    const band = (pts, w) => {
      const lo = pts.map((q) => [q[0], q[1] + w]).reverse();
      return `M${pt(pts[0])}` + cr(pts) + `L${pt(lo[0])}` + cr(lo) + 'Z';
    };
    const circ = (x, y, r) =>
      `M${f1(x - r)} ${f1(y)}a${f1(r)} ${f1(r)} 0 1 0 ${f1(2 * r)} 0a${f1(r)} ${f1(r)} 0 1 0 ${f1(-2 * r)} 0`;
    switch (f.side) {
      case 'bolt': {
        const q = [
          [110, HH(110, 0.22)],
          [215, HH(215, 0.62 + a1 * 0.1)],
          [245, HH(245, 0.36)],
          [395, HH(395, 0.72)],
        ];
        ov.side = `M${pt(q[0])}L${pt(q[1])}L${pt(q[2])}L${pt(q[3])}L${pt([q[3][0], q[3][1] + W])}L${pt([q[2][0] - 6, q[2][1] + W])}L${pt([q[1][0] - 6, q[1][1] + W])}L${pt([q[0][0], q[0][1] + W])}Z`;
        A.side = [q[1][0] - 3, q[1][1] + W / 2];
        break;
      }
      case 'chevron': {
        const xT = 330 + a1 * 80,
          yT = HH(xT, 0.45),
          xb = xT - 150,
          yu = HH(xb, 0.82),
          yl = HH(xb, 0.12),
          w = W * 1.3;
        ov.side = `M${pt([xT, yT])}L${pt([xb, yu])}L${pt([xb + w, yu])}L${pt([xT + w, yT])}L${pt([xb + w, yl])}L${pt([xb, yl])}Z`;
        A.side = [xT - 20, yT];
        break;
      }
      case 'wave':
      case 'dwave': {
        const ts = f.side === 'wave' ? [0.42] : [0.32, 0.56],
          w = f.side === 'wave' ? W : W * 0.45;
        let d = '';
        for (const t0 of ts) {
          const q = [];
          for (let x = 80; x <= 540; x += 20) q.push([x, HH(x, t0 + 0.1 * Math.sin(x / 45 + a1 * 6))]);
          d += band(q, w);
        }
        ov.side = d;
        A.side = [300, HH(300, ts[0] + 0.1 * Math.sin(300 / 45 + a1 * 6)) + w / 2];
        break;
      }
      case 'fan': {
        const Oo = [95, HH(95, 0.3)];
        let d = '';
        const n = 3 + Math.round(a2 * 2);
        for (let i = 0; i < n; i++) {
          const x = 270 + i * (160 / (n - 1)),
            P = [x, HH(x, 0.85 - i * (0.45 / (n - 1)))];
          d += `M${pt(Oo)}L${pt(P)}L${pt([P[0], P[1] + W * 0.55])}Z`;
        }
        ov.side = d;
        A.side = [250, HH(250, 0.62)];
        break;
      }
      case 'arc': {
        const S0 = [170, ST(170) + 4],
          C = [300, HH(300, 1.25)],
          E = [450, ST(450) + 4];
        ov.side = `M${pt(S0)}Q${pt(C)} ${pt(E)}L${pt([E[0] - W * 1.2, E[1]])}Q${pt([C[0], C[1] + W * 2])} ${pt([S0[0] + W * 1.2, S0[1]])}Z`;
        A.side = [300, 0.25 * S0[1] + 0.5 * C[1] + 0.25 * E[1] + W * 0.5];
        break;
      }
      case 'shard': {
        let d = '';
        [150, 235, 320].forEach((x, i) => {
          const s1 = Math.sin((i + 1) * 12.9898 * (a1 + 0.3)) * 0.5 + 0.5,
            s2 = Math.sin((i + 1) * 78.233 * (a2 + 0.3)) * 0.5 + 0.5;
          const q = [
            [x, HH(x, 0.18 + s1 * 0.2)],
            [x + 70, HH(x + 70, 0.3 + s2 * 0.35)],
            [x + 50, HH(x + 50, 0.62 + s1 * 0.2)],
            [x + 8, HH(x + 8, 0.5 + s2 * 0.15)],
          ];
          d += `M${q.map(pt).join('L')}Z`;
        });
        ov.side = d;
        A.side = [270, HH(270, 0.45)];
        break;
      }
      case 'lattice': {
        let d = '';
        for (let x = 150; x <= 360; x += 22) {
          d += `M${pt([x, HH(x, 0.12)])}L${pt([x + 70, HH(x + 70, 0.78)])}L${pt([x + 74, HH(x + 74, 0.78)])}L${pt([x + 4, HH(x + 4, 0.12)])}Z`;
          d += `M${pt([x + 70, HH(x + 70, 0.12)])}L${pt([x, HH(x, 0.78)])}L${pt([x + 4, HH(x + 4, 0.78)])}L${pt([x + 74, HH(x + 74, 0.12)])}Z`;
        }
        ov.side = d;
        A.side = [262, HH(262, 0.45)];
        break;
      }
      case 'window': {
        const x0 = 225 + a1 * 40,
          x1 = x0 + 90 + a2 * 40,
          r = 12,
          y00 = HH(x0, 0.66),
          y01 = HH(x1, 0.66),
          y10 = HH(x0, 0.3),
          y11 = HH(x1, 0.3);
        ov.side = `M${f1(x0 + r)} ${f1(y00)}L${f1(x1 - r)} ${f1(y01)}Q${f1(x1)} ${f1(y01)} ${f1(x1)} ${f1(y01 + r)}L${f1(x1)} ${f1(y11 - r)}Q${f1(x1)} ${f1(y11)} ${f1(x1 - r)} ${f1(y11)}L${f1(x0 + r)} ${f1(y10)}Q${f1(x0)} ${f1(y10)} ${f1(x0)} ${f1(y10 - r)}L${f1(x0)} ${f1(y00 + r)}Q${f1(x0)} ${f1(y00)} ${f1(x0 + r)} ${f1(y00)}Z`;
        A.side = [(x0 + x1) / 2, (y00 + y10) / 2];
        break;
      }
      case 'wing': {
        const E = [vx - 40 + nx * we, laceY(vx - 40) + ny * we - 2];
        ov.side = `M${pt(E)}C${pt([E[0] + 40, E[1] + 10])} ${pt([470, HH(470, 0.6)])} ${pt([488, ST(488) + 4])}L${pt([330, ST(330) + 4])}C${pt([350, HH(350, 0.4)])} ${pt([E[0] - 30, E[1] + 30])} ${pt([E[0] - 20, E[1]])}Z`;
        A.side = [410, HH(410, 0.35)];
        break;
      }
      case 'split': {
        const xa = 200 + a1 * 60,
          xb2 = xa + 140;
        ov.side = `M${f1(xa)} 330L${f1(xa)} ${f1(ST(xa))}L${f1(xb2)} ${f1(TL(xb2) - 10)}L640 -60L640 330Z`;
        A.side = [xb2 + 60, HH(xb2 + 60, 0.3)];
        break;
      }
      case 'dots': {
        let d = '';
        for (let x = 150; x <= 420; x += 9) {
          let k = 0;
          for (let t = 0.18; t < 0.72; t += 0.09, k++) {
            const r = 2.4 * (1 - (x - 150) / 300);
            if (r < 0.4) continue;
            d += circ(x + (k % 2 ? 4 : 0), HH(x, t), r);
          }
        }
        ov.side = d;
        A.side = [190, HH(190, 0.45)];
        break;
      }
      case 'heelwrap': {
        const up = [],
          lo = [];
        for (let x = X0 - 10; x <= 310; x += 20)
          up.push([x, HH(Math.max(x, X0), 0.55 - (0.2 * (x - X0)) / 250)]);
        for (let x = 310; x >= X0 - 10; x -= 20)
          lo.push([x, HH(Math.max(x, X0), 0.3 - (0.08 * (x - X0)) / 250)]);
        ov.side = `M${pt(up[0])}` + cr(up) + `L${pt(lo[0])}` + cr(lo) + 'Z';
        A.side = [150, HH(150, 0.42)];
        break;
      }
    }
  }
  const flows = [],
    bands = [],
    fl = [];
  for (let i = 0; i < (f.flow || 0); i++) {
    const t = f.flowT0 + i * f.flowGap;
    if (t >= 0.92) break;
    const pts = [],
      spts = [];
    for (let x = X0 - 6; x <= X1 + 14; x += 14) {
      const h = ST(x) - TL(x),
        w = f.flowA * Math.sin(x / 55 + f.flowPh + i * 0.9) * cl(h / 60, 0, 1),
        y = ST(x) - h * t + w;
      pts.push([x, y]);
      spts.push([x, y + 3.2]);
    }
    fl.push(pts);
    flows.push({ d: `M${pt(pts[0])}` + cr(pts), sd: `M${pt(spts[0])}` + cr(spts) });
  }
  for (let i = 0; i + 1 < fl.length; i += 2) {
    const a = fl[i],
      b = fl[i + 1].slice().reverse();
    bands.push(`M${pt(a[0])}` + cr(a) + `L${pt(b[0])}` + cr(b) + 'Z');
  }
  if (f.cage > 0) {
    let d = '';
    const n = Math.round(f.cage),
      w = f.cageW;
    for (let i = 0; i < n; i++) {
      const t = n === 1 ? 0.5 : i / (n - 1),
        xa = tx + 28 + (vx - tx - 40) * t,
        E = [xa + nx * we, laceY(xa) + ny * we - 3],
        xb = xa - 26 + t * 44 + f.cageSk,
        S0 = [xb, ST(xb) + 2],
        c1 = [E[0] + (S0[0] - E[0]) * 0.4 - 8, E[1] + (S0[1] - E[1]) * 0.5];
      d += `M${pt(E)}Q${pt(c1)} ${pt(S0)}L${pt([S0[0] + w * 1.6, S0[1]])}Q${pt([c1[0] + w, c1[1]])} ${pt([E[0] + w, E[1]])}Z`;
      if (i === Math.floor(n / 2)) A.cage = [(E[0] + S0[0]) / 2 + w * 0.5, (E[1] + S0[1]) / 2];
    }
    ov.cage = d;
  }
  if (f.saddle) {
    const a = f.sadX,
      b = a + f.sadW,
      Ea = [a + nx * we, laceY(a) + ny * we - 3],
      Eb = [b + nx * we, laceY(b) + ny * we - 3];
    ov.saddle = `M${pt(Ea)}C${pt([a - 6, (Ea[1] + ST(a - 14)) / 2])} ${pt([a - 14, ST(a - 14) - 10])} ${pt([a - 18, ST(a - 18) + 2])}L${pt([b + 18, ST(b + 18) + 2])}C${pt([b + 10, ST(b + 10) - 10])} ${pt([b + 4, (Eb[1] + ST(b + 10)) / 2])} ${pt(Eb)}Z`;
    A.saddle = [(a + b) / 2, (laceY((a + b) / 2) + ny * we + ST((a + b) / 2)) / 2];
  }
  if (f.clip) {
    const hc = ST(X0) - p.H * f.clipH;
    ov.clip = `M${X0 - 14} ${f1(ST(X0) + 4)}L${X0 - 14} ${f1(hc)}C${X0 + 30} ${f1(hc - 4)} ${f1(X0 + f.clipL * 0.6)} ${f1(hc + 10)} ${f1(X0 + f.clipL)} ${f1(ST(X0 + f.clipL) + 2)}Z`;
    A.clip = [X0 + 20, (ST(X0) + hc) / 2];
  }
  if (f.lacing === 'none') {
    const a = 176,
      b = 250,
      t1 = TL(a),
      t2 = TL(b),
      hh = ST(213) - Math.min(t1, t2);
    ov.gore = `M${a} ${f1(t1 - 6)}L${b} ${f1(t2 - 6)}C${b - 2} ${f1(t2 + hh * 0.45)} ${b - 18} ${f1(t2 + hh * 0.7)} ${(a + b) / 2} ${f1(Math.min(t1, t2) + hh * 0.78)}C${a + 18} ${f1(t1 + hh * 0.7)} ${a + 2} ${f1(t1 + hh * 0.45)} ${a} ${f1(t1 - 6)}Z`;
    A.gore = [(a + b) / 2, Math.min(t1, t2) + hh * 0.4];
  }
  const sy = yTop + (ST(120) - yTop) * 0.34;
  const stripes = f.stripes
    ? `M98 ${f1(sy)}L146 ${f1(sy - 7)}L147 ${f1(sy - 3)}L99 ${f1(sy + 4)}ZM100 ${f1(sy + 9)}L148 ${f1(sy + 2)}L149 ${f1(sy + 6)}L101 ${f1(sy + 13)}Z`
    : '';
  const padPts = f.boot
    ? [
        [70, yTop + 7],
        [tx - 6, ty + 9],
      ]
    : [[70, yTop + 7], ...collar.slice(1).map((q) => [q[0], q[1] + 7]), [tx - 6, ty + 10]];
  const pad = `M${pt(padPts[0])}` + cr(padPts);
  const hp = xs.filter((x) => x > X0 + 4 && x < X1 - 6).map((x) => [x, ST(x) + 3.2]);
  const hiD = `M${pt(hp[0])}` + cr(hp);
  const op = xs.filter((x) => x > X0 + 4 && x < X1 - 4).map((x) => [x, OT(x) + 1.6]);
  const otD = `M${pt(op[0])}` + cr(op);
  const scp = xs
    .filter((x) => x > X0 + 20 && x < X1 - 40)
    .map((x, i) => [x, ST(x) + (OT(x) - ST(x)) * (0.55 + 0.18 * Math.sin(x / 70 + (f.flowPh || 0)))]);
  const sculptD = !f.cup && !f.split && scp.length > 2 ? `M${pt(scp[0])}` + cr(scp) : '';
  let sockD = '';
  if (f.sock && !f.boot) {
    const sp = collar.map((q) => [q[0], q[1] - f.sockH]).concat([[tx + 4, ty - f.sockH * 0.6]]),
      bk = [
        [tx + 8, ty + 14],
        ...collar
          .slice()
          .reverse()
          .map((q) => [q[0], q[1] + 8]),
      ];
    sockD = `M${X0 - 2} ${f1(yTop + 14)}L${pt(sp[0])}` + cr(sp) + `L${pt(bk[0])}` + cr(bk) + 'Z';
    A.collar = [130, yTop + p.dip * 0.6 - f.sockH * 0.45];
  }
  const plateD = f.plate
    ? (() => {
        const q = xs.filter((x) => x > X0 + 70 && x < X1 - 40),
          a = q.map((x) => [x, ST(x) + (OT(x) - ST(x)) * 0.46]),
          b = q
            .slice()
            .reverse()
            .map((x) => [x, ST(x) + (OT(x) - ST(x)) * 0.46 + 3.2]);
        return `M${pt(a[0])}` + cr(a) + `L${pt(b[0])}` + cr(b) + 'Z';
      })()
    : '';
  const strapD = f.strap
    ? (() => {
        const x = f.strapX || 300,
          t = TL(x),
          b = t + (ST(x) - t) * 0.42;
        return `M${x - 14} ${f1(t - 6)}L${x + 14} ${f1(TL(x + 14) - 6)}L${x + 16} ${f1(b)}Q${x} ${f1(b + 10)} ${x - 16} ${f1(b)}Z`;
      })()
    : '';
  if (f.strap)
    A.strap = [f.strapX || 300, TL(f.strapX || 300) + (ST(f.strapX || 300) - TL(f.strapX || 300)) * 0.25];
  const perf = [];
  if (f.perf) {
    for (let x = 426; x < 532; x += 8)
      for (let y = ST(x) - 10; y > ST(x) - p.toeH * 0.8; y -= 8)
        perf.push([x + ((Math.round(y) / 8) % 2 ? 4 : 0), y]);
  }
  const airD = f.airWin
    ? (() => {
        const q = xs.filter((x) => x >= 83 && x <= 205),
          top = q.map((x) => [x, ST(x) + (OT(x) - ST(x)) * 0.2]),
          bot = q
            .slice()
            .reverse()
            .map((x) => [x, OT(x) - (OT(x) - ST(x)) * 0.16]);
        return (
          `M${pt(top[0])}` +
          cr(top) +
          `Q${f1(q[q.length - 1] + 8)} ${f1((top[top.length - 1][1] + bot[0][1]) / 2)} ${pt(bot[0])}` +
          cr(bot) +
          `Q${f1(q[0] - 8)} ${f1((bot[bot.length - 1][1] + top[0][1]) / 2)} ${pt(top[0])}Z`
        );
      })()
    : '';
  const airBars = f.airWin
    ? [110, 140, 170]
        .map((x) => `M${x} ${f1(ST(x) + (OT(x) - ST(x)) * 0.26)}V${f1(OT(x) - (OT(x) - ST(x)) * 0.22)}`)
        .join('')
    : '';
  const cableD = f.cables
    ? eye
        .map((e, i) => {
          const x = e[0] - 34 + i * 4;
          return `M${pt(e)}L${pt([x, ST(x) + 1])}`;
        })
        .join('')
    : '';
  const podsG = f.pods
    ? (() => {
        let d = '',
          holes = '';
        for (let x = X0 + 8; x < X1 - 30; x += 34) {
          const y0 = BT(x + 15) - p.ot - 7,
            y1 = BT(x + 15) + 5,
            w = 30,
            r = 7;
          d += `M${f1(x + r)} ${f1(y0)}H${f1(x + w - r)}Q${f1(x + w)} ${f1(y0)} ${f1(x + w)} ${f1(y0 + r)}V${f1(y1 - r)}Q${f1(x + w)} ${f1(y1)} ${f1(x + w - r)} ${f1(y1)}H${f1(x + r)}Q${f1(x)} ${f1(y1)} ${f1(x)} ${f1(y1 - r)}V${f1(y0 + r)}Q${f1(x)} ${f1(y0)} ${f1(x + r)} ${f1(y0)}Z`;
          const cy = (y0 + y1) / 2,
            ry = f1((y1 - y0) * 0.22);
          holes += `M${f1(x + 8)} ${f1(cy)}a7 ${ry} 0 1 0 14 0a7 ${ry} 0 1 0 -14 0`;
        }
        return { d, holes };
      })()
    : null;
  const swD = f.swallow
    ? `M${X0 + 14} ${f1(ST(X0 + 14) + 2)}L${X0 - 30} ${f1(BT(X0) - p.ot - 3)}L${X0 - 14} ${f1((BT(X0) + ST(X0)) / 2 + 4)}L${X0 - 26} ${f1(BT(X0) + 1)}L${X0 + 16} ${f1(BT(X0 + 16))}Z`
    : '';
  const wpD = f.wavePlate
    ? (() => {
        const a = [];
        for (let x = X0 + 14; x <= 330; x += 8)
          a.push([x, ST(x) + (OT(x) - ST(x)) * (0.45 + 0.22 * Math.sin((x - X0) / 26))]);
        const b = a
          .slice()
          .reverse()
          .map((z) => [z[0], z[1] + 3.6]);
        return `M${pt(a[0])}` + cr(a) + `L${pt(b[0])}` + cr(b) + 'Z';
      })()
    : '';
  const sawD = f.saw
    ? (() => {
        let d = '';
        const yb = (x) => OT(x) - (OT(x) - ST(x)) * 0.12,
          yt = (x) => ST(x) + (OT(x) - ST(x)) * 0.3;
        for (let x = X0 + 6; x < X1 - 24; x += 20)
          d += `M${f1(x)} ${f1(yb(x))}L${f1(x + 10)} ${f1(yt(x + 10))}L${f1(x + 20)} ${f1(yb(x + 20))}Z`;
        return d;
      })()
    : '';
  const foxD = f.foxing
    ? [0.58]
        .map((t) => {
          const a = xs.filter((x) => x > X0 + 4 && x < X1 - 4).map((x) => [x, ST(x) + (OT(x) - ST(x)) * t]),
            b = a
              .slice()
              .reverse()
              .map((z) => [z[0], z[1] + 2.6]);
          return `M${pt(a[0])}` + cr(a) + `L${pt(b[0])}` + cr(b) + 'Z';
        })
        .join('')
    : '';
  const reflD = f.reflect
    ? `M66 ${f1(yTop + 22)}l5 -1l3 ${f1(p.H * 0.35)}l-5 1ZM518 ${f1(ST(518) - p.toeH * 0.55)}l20 2l-1 4l-20 -2Z`
    : '';
  const crashD = f.crash
    ? (() => {
        let dd = '';
        for (let x = X0 + 2; x < 200; x += 22) {
          const y0 = OT(x) + 1,
            y1 = BT(x + 10) + 2;
          dd += `M${f1(x)} ${f1(y0)}H${f1(x + 19)}V${f1(y1 - 3)}Q${f1(x + 19)} ${f1(y1)} ${f1(x + 16)} ${f1(y1)}H${f1(x + 3)}Q${f1(x)} ${f1(y1)} ${f1(x)} ${f1(y1 - 3)}Z`;
        }
        return dd;
      })()
    : '';
  const pocketD = f.pocket
    ? `M${tx + 4} ${f1(ty - 18)}h26q3 0 3 3v10q0 3 -3 3h-26q-3 0 -3 -3v-10q0 -3 3 -3Z`
    : '';
  const H2 = (x, t) => ST(x) - (ST(x) - TL(x)) * t;
  const mocD = f.moc
    ? `M${f1(X1 - 8)} ${f1(ST(X1) - p.toeH * 0.5)}C520 ${f1(ST(520) - p.toeH * 0.98)} 470 ${f1(vy + 30)} ${f1(vx + 10)} ${f1(vy + 16)}`
    : '';
  const kD = f.kiltie
    ? (() => {
        const k = (vy - ty) / (vx - tx),
          x0 = tx - 6,
          x1 = tx + 82,
          y0 = ty - 4,
          yb = (x) => ty + 34 + k * (x - tx) * 0.95;
        let d = `M${f1(x0)} ${f1(y0)}L${f1(x1)} ${f1(y0 + k * (x1 - x0))}L${f1(x1 - 2)} ${f1(yb(x1))}`;
        for (let i = 1; i <= 10; i++) {
          const x = x1 - 2 - (i * (x1 - x0 - 4)) / 10;
          d += `L${f1(x + (x1 - x0) / 20)} ${f1(yb(x) + 7)}L${f1(x)} ${f1(yb(x))}`;
        }
        return d + 'Z';
      })()
    : '';
  const pennyD = f.penny
    ? `M${vx - 16} ${f1(TL(vx - 16) - 6)}L${vx + 38} ${f1(TL(vx + 38) - 6)}L${vx + 42} ${f1(H2(vx + 42, 0.55))}Q${vx + 13} ${f1(H2(vx + 13, 0.48))} ${vx - 20} ${f1(H2(vx - 20, 0.55))}Z`
    : '';
  const pennySlot = f.penny ? [vx + 12, H2(vx + 12, 0.78)] : null;
  const monkD = f.monk
    ? `M${tx + 34} ${f1(ty + 14)}L${tx + 58} ${f1(ty + 8)}L${vx - 6} ${f1(H2(vx - 6, 0.42))}L${vx - 30} ${f1(H2(vx - 30, 0.36))}Z`
    : '';
  const monkB = f.monk ? [vx - 18, H2(vx - 18, 0.42)] : null;
  const weltD = f.welt
    ? (() => {
        const q = xs.filter((x) => x >= X0 && x <= X1),
          a = q.map((x) => [x, ST(x) - 1.5]),
          b = q
            .slice()
            .reverse()
            .map((x) => [x, ST(x) + 4.5]);
        return `M${pt(a[0])}` + cr(a) + `L${pt(b[0])}` + cr(b) + 'Z';
      })()
    : '';
  const weltS = f.welt
    ? (() => {
        const q = xs.filter((x) => x >= X0 + 6 && x <= X1 - 6).map((x) => [x, ST(x) + 1.6]);
        return `M${pt(q[0])}` + cr(q);
      })()
    : '';
  const closD =
    f.closure === 'derby'
      ? (() => {
          const s0 = [vx + 10 + nx * we, laceY(vx + 10) + ny * we - 3];
          return `M${pt(s0)}C${pt([s0[0] + 22, s0[1] + 18])} ${pt([vx - 6, H2(vx - 6, 0.3)])} ${pt([320, ST(320) + 1])}`;
        })()
      : f.closure === 'oxford'
        ? `M${f1(vx + 6)} ${f1(vy - 3)}C${f1(vx - 8)} ${f1(vy + 24)} ${f1(vx - 70)} ${f1(H2(vx - 70, 0.38))} 250 ${f1(ST(250) + 1)}`
        : '';
  const oxT = f.closure === 'oxford' ? [vx + 2, vy + 3] : null;
  const juteL = f.jute
    ? [0.2, 0.4, 0.6, 0.8]
        .map((t) => {
          const q = xs.filter((x) => x > X0 + 2 && x < X1 - 2).map((x) => [x, ST(x) + (OT(x) - ST(x)) * t]);
          return `M${pt(q[0])}` + cr(q);
        })
        .join('')
    : '';
  const stackD = f.stack
    ? (() => {
        const q = xs.filter((x) => x >= X0 && x < 150),
          a = [...q.map((x) => [x, ST(x)]), [150, ST(150)]],
          b = [
            [150, BT(150)],
            ...q
              .slice()
              .reverse()
              .map((x) => [x, BT(x)]),
          ];
        return (
          `M${pt(a[0])}` +
          cr(a) +
          `L${pt(b[0])}` +
          cr(b) +
          `Q${X0 - 12} ${f1((ST(X0) + BT(X0)) / 2)} ${pt(a[0])}Z`
        );
      })()
    : '';
  const stackL = f.stack
    ? [0.22, 0.44, 0.66, 0.86]
        .map((t) => {
          const q = xs
            .filter((x) => x >= X0 && x < 150)
            .map((x) => [x, ST(x) + (BT(x) - ST(x)) * t])
            .concat([[150, ST(150) + (BT(150) - ST(150)) * t]]);
          return `M${f1(X0 - 8)} ${f1(q[0][1])}L${pt(q[0])}` + cr(q);
        })
        .join('')
    : '';
  // 中底鏤空橋接：足弓段上下兩層分開，中間是貫穿的空隙；bridgeFar＝從空隙看到的對側下層
  let bridgeD = '',
    bridgeFar = '';
  if (f.bridge) {
    const xa = 205,
      xb = 412,
      n = 14,
      up = [],
      lo = [],
      fr = [];
    for (let i = 0; i <= n; i++) {
      const x = xa + ((xb - xa) * i) / n,
        k = Math.pow(Math.sin((Math.PI * i) / n), 0.55),
        m = MS(x),
        a = m - (m - ST(x)) * 0.5 * k,
        b = m + (OT(x) - m) * 0.42 * k;
      up.push([x, a]);
      lo.push([x, b]);
      fr.push([x, b - (b - a) * 0.34 * k]);
    }
    const rl = lo.slice().reverse();
    bridgeD = `M${pt(up[0])}` + cr(up) + `L${pt(rl[0])}` + cr(rl) + 'Z';
    bridgeFar = `M${pt(fr[0])}` + cr(fr) + `L${pt(rl[0])}` + cr(rl) + 'Z';
  }
  const medal = f.brogue && (f.toe === 'cap' || f.toe === 'wing') ? [505, ST(505) - p.toeH * 0.55] : null;
  return {
    bridgeD,
    bridgeFar,
    closD,
    oxT,
    juteL,
    stackD,
    stackL,
    mocD,
    kD,
    pennyD,
    pennySlot,
    monkD,
    monkB,
    weltD,
    weltS,
    medal,
    padPts,
    crashD,
    podsG,
    swD,
    wpD,
    sawD,
    foxD,
    reflD,
    pocketD,
    airD,
    airBars,
    cableD,
    plateD,
    strapD,
    sockD,
    perf,
    soleD,
    outD,
    mid2D,
    cupD,
    upperD,
    tongueD,
    tabD,
    liningD,
    ov,
    eye,
    bars,
    lugs,
    A,
    yTop,
    tx,
    ty,
    flows,
    bands,
    stripes,
    pad,
    hiD,
    otD,
    sculptD,
    TL,
    ST,
    BT,
  };
}
