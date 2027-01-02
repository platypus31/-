"""三次貝茲曲線。

專案裡的曲線只有這一種（``docs/spec/shoe-file.md``）。TypeScript 端有同一套算法
（``packages/geom/src/bezier.ts``），兩邊用 ``fixtures/curves/`` 的同一批標準答案檢查；
改這裡的算法時兩邊要一起改。
"""

import math

from shoemaker.shared import constants

type Vec2 = tuple[float, float]
"""平面上的點或向量，單位公釐。"""

type Cubic = tuple[Vec2, Vec2, Vec2, Vec2]
"""三次貝茲曲線的四個控制點：起點、兩個控制點、終點。"""


def distance(a: Vec2, b: Vec2) -> float:
    return math.hypot(b[0] - a[0], b[1] - a[1])


def lerp(a: Vec2, b: Vec2, t: float) -> Vec2:
    """a 與 b 之間的內插：t 是 0 得到 a，1 得到 b。"""
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def distance_to_segment(point: Vec2, start: Vec2, end: Vec2) -> float:
    """點到線段的距離。線段退化成一個點時，就是到那個點的距離。"""
    along = (end[0] - start[0], end[1] - start[1])
    length_squared = along[0] * along[0] + along[1] * along[1]
    if length_squared == 0:
        return distance(point, start)
    projected = ((point[0] - start[0]) * along[0] + (point[1] - start[1]) * along[1]) / length_squared
    return distance(point, lerp(start, end, min(1.0, max(0.0, projected))))


def split(curve: Cubic, t: float) -> tuple[Cubic, Cubic]:
    """在 t 把曲線切成兩段（de Casteljau）。t 在 0 與 1 之間。"""
    p0, p1, p2, p3 = curve
    a = lerp(p0, p1, t)
    b = lerp(p1, p2, t)
    c = lerp(p2, p3, t)
    ab = lerp(a, b, t)
    bc = lerp(b, c, t)
    middle = lerp(ab, bc, t)
    return (p0, a, ab, middle), (middle, bc, c, p3)


def point_at(curve: Cubic, t: float) -> Vec2:
    """曲線在 t 的位置。t 是 0 得到起點，1 得到終點。"""
    return split(curve, t)[0][3]


def _length(curve: Cubic, tolerance: float, depth: int, max_depth: int) -> float:
    chord = distance(curve[0], curve[3])
    polygon = distance(curve[0], curve[1]) + distance(curve[1], curve[2]) + distance(curve[2], curve[3])
    # 曲線的長度一定在弦長與控制多邊形長度之間；兩者夠接近時取平均
    if depth >= max_depth or polygon - chord <= tolerance:
        return (chord + polygon) / 2
    first, second = split(curve, 0.5)
    return _length(first, tolerance / 2, depth + 1, max_depth) + _length(
        second, tolerance / 2, depth + 1, max_depth
    )


def length(curve: Cubic, tolerance: float | None = None) -> float:
    """曲線的長度，誤差不超過 ``tolerance``。做法是對半切到每一小段都夠直為止。"""
    shared = constants()
    return _length(curve, shared.length_tolerance if tolerance is None else tolerance, 0, shared.max_depth)


def _flatten(curve: Cubic, tolerance: float, depth: int, max_depth: int, points: list[Vec2]) -> None:
    p0, p1, p2, p3 = curve
    flat = distance_to_segment(p1, p0, p3) <= tolerance and distance_to_segment(p2, p0, p3) <= tolerance
    if depth >= max_depth or flat:
        points.append(p3)
        return
    first, second = split(curve, 0.5)
    _flatten(first, tolerance, depth + 1, max_depth, points)
    _flatten(second, tolerance, depth + 1, max_depth, points)


def flatten(curve: Cubic, tolerance: float | None = None) -> list[Vec2]:
    """把曲線換成折線：回傳的點依序連起來，離曲線最遠不超過 ``tolerance``。

    第一個點是起點，最後一個點是終點。
    """
    shared = constants()
    points = [curve[0]]
    _flatten(curve, shared.flatten_chord if tolerance is None else tolerance, 0, shared.max_depth, points)
    return points
