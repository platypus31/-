"""產生三次貝茲曲線的標準答案：``fixtures/curves/cubic.json``。

TypeScript（``packages/geom``）與 Python（``python/shoemaker/geom``）用同一套算法算曲線，
兩邊都拿這份答案對。答案由這支腳本用另一套算法算出來，不引用那兩邊的程式，
所以兩邊一起算錯時對得出來：

- 位置：直接代入伯恩斯坦多項式（那兩邊用的是逐層內插）。
- 長度：對速度的大小做數值積分（那兩邊用的是對半切到夠直）。

只用 Python 內建的模組。

用法：python3 fixtures/curves/make_reference.py            重新產生
      python3 fixtures/curves/make_reference.py --check    只檢查檔案是不是最新的
"""

import json
import math
import sys
from pathlib import Path

type Point = tuple[float, float]
type Curve = tuple[Point, Point, Point, Point]

OUTPUT = Path(__file__).with_name('cubic.json')

# 五點高斯－勒讓德積分在 [-1, 1] 上的節點與權重
_ROOT_A = math.sqrt(5 - 2 * math.sqrt(10 / 7)) / 3
_ROOT_B = math.sqrt(5 + 2 * math.sqrt(10 / 7)) / 3
_WEIGHT_A = (322 + 13 * math.sqrt(70)) / 900
_WEIGHT_B = (322 - 13 * math.sqrt(70)) / 900
GAUSS = (
    (0.0, 128 / 225),
    (-_ROOT_A, _WEIGHT_A),
    (_ROOT_A, _WEIGHT_A),
    (-_ROOT_B, _WEIGHT_B),
    (_ROOT_B, _WEIGHT_B),
)

PANELS = 16384
POINT_PARAMETERS = (0.0, 0.1, 0.25, 0.5, 0.75, 0.9, 1.0)
SAMPLE_COUNT = 64
DECIMALS = 9

HANDMADE: tuple[tuple[str, Curve], ...] = (
    ('直線，控制點在三分之一處', ((0, 0), (10, 0), (20, 0), (30, 0))),
    ('直線，控制點和端點重合', ((0, 0), (0, 0), (30, 40), (30, 40))),
    ('四分之一圓弧', ((100, 0), (100, 55.2285), (55.2285, 100), (0, 100))),
    ('S 形', ((0, 0), (50, 100), (100, -100), (150, 0))),
    ('自己打一個圈', ((0, 0), (200, 100), (-100, 100), (100, 0))),
    ('中間有尖點', ((0, 0), (100, 100), (0, 100), (100, 0))),
    ('起點和終點是同一點', ((0, 0), (100, 50), (-100, 50), (0, 0))),
    ('四個點都在同一處', ((5, 5), (5, 5), (5, 5), (5, 5))),
    ('鞋面尺度的弧線', ((12.345, 6.789), (80.5, 120.25), (210.125, 95.5), (287.3, 14.2))),
    ('不到一公釐的小弧', ((0, 0), (0.02, 0.05), (0.08, 0.05), (0.1, 0))),
    ('在同一條直線上來回', ((0, 0), (-20, 0), (50, 0), (30, 0))),
    ('只有一邊有控制點', ((0, 0), (0, 0), (60, 80), (120, 0))),
)
GENERATED = 8


def scattered_curves(count: int) -> list[tuple[str, Curve]]:
    """幾條控制點散在 300 公釐見方裡的曲線。用固定的算式產生，每次執行都一樣。"""
    state = 20270101
    curves: list[tuple[str, Curve]] = []

    def coordinate() -> float:
        nonlocal state
        state = (state * 1103515245 + 12345) % 2**31
        return round(state / 2**31 * 300, 3)

    for index in range(count):
        points = tuple((coordinate(), coordinate()) for _ in range(4))
        curves.append((f'散佈的控制點 {index + 1}', (points[0], points[1], points[2], points[3])))
    return curves


def position(curve: Curve, t: float) -> Point:
    s = 1 - t
    weights = (s**3, 3 * s**2 * t, 3 * s * t**2, t**3)
    return (
        math.fsum(w * p[0] for w, p in zip(weights, curve, strict=True)),
        math.fsum(w * p[1] for w, p in zip(weights, curve, strict=True)),
    )


def speed(curve: Curve, t: float) -> float:
    p0, p1, p2, p3 = curve
    s = 1 - t
    weights = (3 * s**2, 6 * s * t, 3 * t**2)
    legs = ((p1[0] - p0[0], p1[1] - p0[1]), (p2[0] - p1[0], p2[1] - p1[1]), (p3[0] - p2[0], p3[1] - p2[1]))
    return math.hypot(
        math.fsum(w * leg[0] for w, leg in zip(weights, legs, strict=True)),
        math.fsum(w * leg[1] for w, leg in zip(weights, legs, strict=True)),
    )


def arc_length(curve: Curve, panels: int) -> float:
    half = 0.5 / panels
    terms: list[float] = []
    for panel in range(panels):
        middle = (panel + 0.5) / panels
        terms.extend(weight * speed(curve, middle + half * node) for node, weight in GAUSS)
    return half * math.fsum(terms)


def rounded(value: float) -> float:
    return round(value, DECIMALS) + 0.0  # 加 0.0 把 -0.0 變成 0.0


def build() -> str:
    cases = []
    for name, raw in (*HANDMADE, *scattered_curves(GENERATED)):
        curve: Curve = tuple((float(x), float(y)) for x, y in raw)  # type: ignore[assignment]
        length = arc_length(curve, PANELS)
        finer = arc_length(curve, PANELS * 2)
        if abs(finer - length) > 1e-6:
            raise RuntimeError(f'「{name}」的長度還沒收斂：{length} 與 {finer}')
        cases.append(
            {
                'name': name,
                'curve': [list(point) for point in curve],
                'length': rounded(finer),
                'points': [
                    {'t': t, 'at': [rounded(v) for v in position(curve, t)]} for t in POINT_PARAMETERS
                ],
                'samples': [
                    [rounded(v) for v in position(curve, index / SAMPLE_COUNT)]
                    for index in range(SAMPLE_COUNT + 1)
                ],
            }
        )

    def line(value: object) -> str:
        return json.dumps(value, ensure_ascii=False, separators=(', ', ': '))

    out = [
        '{',
        '  "format": "shoemaker.fixture.curves",',
        '  "about": "三次貝茲曲線的標準答案。由 fixtures/curves/make_reference.py 產生，請勿手改。",',
        '  "units": "mm",',
        '  "cases": [',
    ]
    for index, case in enumerate(cases):
        out += [
            '    {',
            f'      "name": {line(case["name"])},',
            f'      "curve": {line(case["curve"])},',
            f'      "length": {line(case["length"])},',
            f'      "points": {line(case["points"])},',
            f'      "samples": {line(case["samples"])}',
            '    }' + (',' if index < len(cases) - 1 else ''),
        ]
    out += ['  ]', '}']
    return '\n'.join(out) + '\n'


def main() -> int:
    text = build()
    if '--check' in sys.argv[1:]:
        if not OUTPUT.is_file() or OUTPUT.read_text(encoding='utf-8') != text:
            print(f'{OUTPUT.name} 和腳本算出來的不一致，請重新執行這支腳本，並把結果一起提交。')
            return 1
        print(f'{OUTPUT.name} 是最新的')
        return 0
    OUTPUT.write_text(text, encoding='utf-8')
    print(f'已產生 {OUTPUT.name}（{len(HANDMADE) + GENERATED} 條曲線）')
    return 0


if __name__ == '__main__':
    sys.exit(main())
