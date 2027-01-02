"""示範鞋楦：用幾十個參數算出來的鞋楦外形。

這是專案自己建模的形狀，只供流程示範：不是掃描的，也不參照任何商業鞋楦，
比例只求「看起來像一支鞋楦」。用它做出來的紙版不能拿去打樣。

座標（公釐，右腳）：X 從後跟指向鞋頭，Y 指向左邊（右腳的內側），Z 向上。
後跟點在原點上方，楦底的著地點在 z = 0。

做法：沿著 X 切很多個斷面。每個斷面是一圈點：
外側楦底邊 → 外側的楦壁往上 → 楦頂面（只有後半段有） → 內側的楦壁往下 → 內側楦底邊 → 楦底。
後跟與鞋頭兩端的斷面會收成一條線或一個點，收起來的頂點最後合併掉。
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.interpolate import PchipInterpolator

from spikes.common.mesh import Floats, Ints, closed_problems, signed_volume, weld

REGIONS = ('lateral', 'top', 'medial', 'bottom')
# 輪廓曲線抹平的範圍（公釐）
SMOOTHING = 6.0


@dataclass(frozen=True)
class LastShape:
    """一支示範鞋楦的參數。長度的單位是公釐；`_at` 結尾的是楦長的比例（0 是後跟，1 是鞋頭）。"""

    length: float
    # 楦底的輪廓（從上面看）
    heel_half_width: float
    heel_round: float  # 後跟圓弧佔的長度
    waist_at: float
    waist_medial: float
    waist_lateral: float
    ball_medial_at: float
    ball_medial: float
    ball_lateral_at: float
    ball_lateral: float
    toe_medial: float  # 鞋頭圓弧開始的地方的半寬
    toe_lateral: float
    toe_round: float  # 鞋頭圓弧佔的長度
    toe_exponent: float  # 2 是橢圓；大一點比較方，小一點比較尖
    flare: float  # 鞋頭往內側偏多少
    # 側面
    heel_height: float
    toe_spring: float
    tread_at: float  # 楦底著地點
    back_height: float  # 後跟點到楦頂面後端的高度
    top_tilt: float  # 楦頂面往前每公釐升高多少
    top_front_at: float  # 楦頂面的前端
    top_half_width: float
    instep_at: float
    instep_z: float
    ball_z: float
    toe_height: float  # 鞋頭的厚度
    toe_side_round: float  # 側面看鞋頭圓弧佔的長度
    toe_side_exponent: float
    # 斷面
    wall_bulge_heel: float  # 楦壁比楦底邊往外凸多少
    wall_bulge_ball: float
    wall_lean: float  # 後半段楦壁到楦頂面時往內傾的角度（度）
    ridge_shift: float  # 背脊線在前掌往內側偏多少
    bottom_crown: float  # 楦底中間比邊緣低多少
    # 後跟曲線
    heel_bulge: float  # 後跟曲線比後跟點往後凸多少
    heel_lean: float  # 楦頂面後端比後跟點往前多少


@dataclass(frozen=True)
class LastMesh:
    """產生出來的網格，以及之後要用的特徵線（都是頂點編號的序列）。"""

    vertices: Floats
    triangles: Ints
    regions: Ints  # 每個三角形屬於哪一區，值是 REGIONS 的索引
    lines: dict[str, list[int]]  # 基準線與楦頂面的邊，方向見設計檔的規格
    landmarks: dict[str, int]  # 基準點
    measurements: dict[str, float]


def _cap(s: Floats, exponent: float) -> Floats:
    """圓弧收尾：s = 0 是尖端（寬度 0），s ≥ 1 之後是 1。"""
    clipped = np.clip(s, 0.0, 1.0)
    return (1.0 - (1.0 - clipped) ** exponent) ** (1.0 / exponent)


def _smoothstep(s: Floats) -> Floats:
    c = np.clip(s, 0.0, 1.0)
    return c * c * (3.0 - 2.0 * c)


def _stations(shape: LastShape, spacing: float) -> Floats:
    """斷面的位置。兩端用餘弦間距：收尾的地方表面幾乎垂直於 X，等距切會切得太稀。"""
    length = shape.length
    heel_zone = shape.heel_round
    toe_zone = max(shape.toe_round, shape.toe_side_round)

    def zone(size: float) -> Floats:
        count = max(6, round(size * np.pi / 2 / spacing))
        return size * (1.0 - np.cos(np.linspace(0.0, np.pi / 2, count + 1)))

    heel = zone(heel_zone)
    toe = length - zone(toe_zone)[::-1]
    top_front = shape.top_front_at * length
    first = np.linspace(heel_zone, top_front, max(2, round((top_front - heel_zone) / spacing)) + 1)
    second = np.linspace(
        top_front, length - toe_zone, max(2, round((length - toe_zone - top_front) / spacing)) + 1
    )
    return np.concatenate([heel, first[1:], second[1:], toe[1:]])


def _profiles(shape: LastShape, x: Floats) -> dict[str, Floats]:
    """每個斷面位置上的各種尺寸。"""
    length = shape.length
    s = x / length

    def curve(points: list[tuple[float, float]]) -> Floats:
        """通過幾個控制點的平滑曲線。先用不會過衝的內插，再抹平曲率的跳動。"""
        at, value = zip(*points, strict=True)
        pad = 4 * SMOOTHING
        fine = np.arange(-pad, length + pad + 0.5, 0.5)
        raw = PchipInterpolator(np.array(at) * length, np.array(value))(np.clip(fine, 0.0, length))
        reach = np.arange(-pad, pad + 0.5, 0.5)
        kernel = np.exp(-0.5 * (reach / SMOOTHING) ** 2)
        smooth = np.convolve(raw, kernel / kernel.sum(), mode='same')
        return np.asarray(np.interp(x, fine, smooth))

    heel_cap = _cap(x / shape.heel_round, 2.0)
    toe_cap = _cap((length - x) / shape.toe_round, shape.toe_exponent)
    toe_start = 1.0 - shape.toe_round / length
    half = shape.heel_half_width
    medial = curve(
        [
            (0.0, half),
            (0.16, half),
            (shape.waist_at, shape.waist_medial),
            (shape.ball_medial_at, shape.ball_medial),
            (toe_start, shape.toe_medial),
            (1.0, shape.toe_medial * 0.94),
        ]
    )
    lateral = curve(
        [
            (0.0, half),
            (0.16, half),
            (shape.waist_at, shape.waist_lateral),
            (shape.ball_lateral_at, shape.ball_lateral),
            (toe_start, shape.toe_lateral),
            (1.0, shape.toe_lateral * 0.94),
        ]
    )
    axis = shape.flare * s**2.2
    bottom = curve(
        [
            (0.0, shape.heel_height),
            (0.18, shape.heel_height * 0.98),
            (0.45, shape.heel_height * 0.42),
            (shape.tread_at, 0.0),
            (0.5 * (shape.tread_at + 1.0), shape.toe_spring * 0.28),
            (1.0, shape.toe_spring),
        ]
    )
    bottom = bottom - bottom.min()  # 抹平之後最低點不會剛好是 0，移回來
    top_back = shape.heel_height + shape.back_height
    top_front_z = top_back + shape.top_tilt * shape.top_front_at * length
    side_start = 1.0 - shape.toe_side_round / length
    body_top = curve(
        [
            (0.0, top_back),
            (shape.top_front_at, top_front_z),
            (shape.instep_at, shape.instep_z),
            (shape.tread_at, shape.ball_z),
            (side_start, float(np.interp(side_start * length, x, bottom)) + shape.toe_height),
            (1.0, shape.toe_spring + shape.toe_height * 0.9),
        ]
    )
    side_cap = _cap((length - x) / shape.toe_side_round, shape.toe_side_exponent)
    height = (body_top - bottom) * side_cap

    front_round = 0.09 * length
    top_front = shape.top_front_at * length
    top_half = (
        shape.top_half_width
        * _cap(x / (0.55 * shape.heel_round), 2.0)
        * _cap((top_front - x) / front_round, 2.0)
    )
    top_half = np.where(x >= top_front, 0.0, top_half)

    ridge = shape.ridge_shift * np.sin(
        np.pi * _smoothstep((s - shape.top_front_at) / (1 - shape.top_front_at))
    )
    # 0：後半段的楦壁；1：前掌的圓弧。從楦頂面前端稍微後面一點就開始轉，前端才不會出現一道折痕
    blend = _smoothstep((x - top_front + 0.05 * length) / (0.22 * length))
    bulge = shape.wall_bulge_heel + (shape.wall_bulge_ball - shape.wall_bulge_heel) * _smoothstep(
        (s - 0.2) / (shape.tread_at - 0.2)
    )
    return {
        'medial': medial * heel_cap * toe_cap,
        'lateral': lateral * heel_cap * toe_cap,
        'axis': axis,
        'bottom': bottom,
        'height': height,
        'top_half': top_half,
        'ridge': ridge,
        'blend': blend,
        'bulge': bulge * heel_cap * toe_cap,
        'squeeze': heel_cap,
    }


def _wall(
    shape: LastShape,
    bottom_half: Floats,
    top_half: Floats,
    height: Floats,
    blend: Floats,
    bulge: Floats,
    squeeze: Floats,
    count: int,
) -> tuple[Floats, Floats]:
    """一側的楦壁：每個斷面從楦底邊到頂端的曲線，照弧長等分成 count 段。

    回傳兩個陣列（斷面數 × count+1）：離中心往外的距離，與離楦底的高度。
    曲線是一條三次貝茲：從楦底邊往上往外出發，到頂端時後半段近乎垂直、前掌則是水平。
    `squeeze` 在後跟收尾的地方是 0：那裡兩側的楦壁要收成同一條後跟曲線，不能往外凸。
    """
    lean = np.radians(shape.wall_lean)
    angle = lean + (np.pi / 2 - lean) * blend  # 到頂端時的方向，從「向上」往「向內」轉
    reach = (0.36 * height) * (1 - blend) + (0.62 * bottom_half) * blend
    p0 = np.stack([bottom_half, np.zeros_like(height)], axis=-1)
    p1 = p0 + np.stack([bulge, 0.46 * height], axis=-1)
    p3 = np.stack([top_half, height], axis=-1)
    p2 = p3 + np.stack([reach * np.sin(angle) * squeeze, -reach * np.cos(angle)], axis=-1)

    fine = np.linspace(0.0, 1.0, 241)[None, :, None]
    a, b, c, d = (p[:, None, :] for p in (p0, p1, p2, p3))
    points = (1 - fine) ** 3 * a + 3 * (1 - fine) ** 2 * fine * b + 3 * (1 - fine) * fine**2 * c + fine**3 * d
    steps = np.linalg.norm(np.diff(points, axis=1), axis=2)
    travelled = np.concatenate([np.zeros((len(height), 1)), np.cumsum(steps, axis=1)], axis=1)
    out = np.empty((len(height), count + 1))
    up = np.empty((len(height), count + 1))
    for i in range(len(height)):
        total = travelled[i, -1]
        if total <= 0.0:  # 收成一個點的斷面
            out[i], up[i] = points[i, 0, 0], points[i, 0, 1]
            continue
        target = np.linspace(0.0, total, count + 1)
        out[i] = np.interp(target, travelled[i], points[i, :, 0])
        up[i] = np.interp(target, travelled[i], points[i, :, 1])
    return out, up


def build(
    shape: LastShape, *, spacing: float = 2.5, wall: int = 30, top: int = 4, bottom: int = 14
) -> LastMesh:
    """產生網格。`spacing` 是斷面的間距；`wall`、`top`、`bottom` 是一圈裡各段切成幾格。"""
    x = _stations(shape, spacing)
    p = _profiles(shape, x)
    center = p['axis'] + p['ridge']
    lateral_out, lateral_up = _wall(
        shape,
        p['lateral'] + p['ridge'],
        p['top_half'],
        p['height'],
        p['blend'],
        p['bulge'],
        p['squeeze'],
        wall,
    )
    medial_out, medial_up = _wall(
        shape,
        p['medial'] - p['ridge'],
        p['top_half'],
        p['height'],
        p['blend'],
        p['bulge'],
        p['squeeze'],
        wall,
    )

    ring = 2 * wall + top + bottom
    count = len(x)
    grid = np.empty((count, ring, 3))
    relative = np.empty((count, ring))  # 離楦底的相對高度，後跟曲線的變形要用
    for i in range(count):
        height = p['height'][i] if p['height'][i] > 0 else 1.0
        # 外側的楦壁，由下往上
        j = slice(0, wall + 1)
        grid[i, j, 0] = x[i]
        grid[i, j, 1] = center[i] - lateral_out[i]
        grid[i, j, 2] = p['bottom'][i] + lateral_up[i]
        relative[i, j] = lateral_up[i] / height
        # 楦頂面，由外側到內側（兩端就是兩側楦壁的頂點）
        across = np.linspace(-1.0, 1.0, top + 1)[1:-1]
        j = slice(wall + 1, wall + top)
        grid[i, j, 0] = x[i]
        grid[i, j, 1] = center[i] + across * p['top_half'][i]
        grid[i, j, 2] = p['bottom'][i] + p['height'][i]
        relative[i, j] = 1.0
        # 內側的楦壁，由上往下
        j = slice(wall + top, 2 * wall + top + 1)
        grid[i, j, 0] = x[i]
        grid[i, j, 1] = center[i] + medial_out[i][::-1]
        grid[i, j, 2] = p['bottom'][i] + medial_up[i][::-1]
        relative[i, j] = medial_up[i][::-1] / height
        # 楦底，由內側回到外側
        across = np.linspace(1.0, -1.0, bottom + 1)[1:-1]
        medial_edge = p['axis'][i] + p['medial'][i]
        lateral_edge = p['axis'][i] - p['lateral'][i]
        j = slice(2 * wall + top + 1, ring)
        grid[i, j, 0] = x[i]
        grid[i, j, 1] = 0.5 * (medial_edge + lateral_edge) + across * 0.5 * (medial_edge - lateral_edge)
        scale = min(1.0, 0.5 * (medial_edge - lateral_edge) / shape.heel_half_width)
        grid[i, j, 2] = p['bottom'][i] - shape.bottom_crown * scale * (1.0 - across**2)
        relative[i, j] = 0.0

    # 後跟曲線：離楦底一點點的地方往後凸，越往上越往前傾
    c2 = _heel_curve(shape)
    c1 = c2 - shape.heel_lean
    shift = c1 * relative - c2 * relative**2
    fade = 1.0 - _smoothstep(x / (0.26 * shape.length))
    grid[:, :, 0] -= shift * fade[:, None]

    index = np.arange(count * ring).reshape(count, ring)
    quads = []
    labels = []
    for j in range(ring):
        region = 0 if j < wall else 1 if j < wall + top else 2 if j < 2 * wall + top else 3
        k = (j + 1) % ring
        for i in range(count - 1):
            a, b, c, d = index[i, j], index[i + 1, j], index[i + 1, k], index[i, k]
            # 沿比較短的對角線切
            if np.linalg.norm(grid[i, j] - grid[i + 1, k]) <= np.linalg.norm(grid[i + 1, j] - grid[i, k]):
                quads += [(a, b, c), (a, c, d)]
            else:
                quads += [(a, b, d), (b, c, d)]
            labels += [region, region]
    triangles = np.array(quads, dtype=np.int64)
    regions = np.array(labels, dtype=np.int64)

    flat = grid.reshape(-1, 3)
    vertices, welded, remap = weld(flat, triangles, tolerance=1e-7)
    faces = remap[triangles]
    keep = (faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 0] != faces[:, 2])
    regions = regions[keep]
    triangles = welded
    if signed_volume(vertices, triangles) < 0:
        triangles = triangles[:, ::-1].copy()
    problems = closed_problems(triangles)
    if problems:
        raise ValueError('示範鞋楦的網格沒有封閉：' + '；'.join(problems))

    def chain(cells: list[tuple[int, int]]) -> list[int]:
        ids = [int(remap[index[i, j]]) for i, j in cells]
        return [v for n, v in enumerate(ids) if n == 0 or v != ids[n - 1]]

    top_front = int(np.argmin(np.abs(x - shape.top_front_at * shape.length)))
    medial_feather = 2 * wall + top
    lines = {
        # 方向照設計檔的規格：楦底線與前中線從鞋頭出發，後中線從後跟點往上
        'feather-lateral': chain([(i, 0) for i in range(count - 1, -1, -1)]),
        'feather-medial': chain([(i, medial_feather) for i in range(count - 1, -1, -1)]),
        'front-center': chain([(i, wall) for i in range(count - 1, top_front - 1, -1)]),
        'back-center': chain([(0, j) for j in range(wall + 1)]),
        # 楦頂面的邊，從後端到前端
        'top-lateral': chain([(i, wall) for i in range(top_front + 1)]),
        'top-medial': chain([(i, wall + top) for i in range(top_front + 1)]),
    }

    def station(at: float) -> int:
        return int(np.argmin(np.abs(x - at * shape.length)))

    landmarks = {
        'toe': lines['front-center'][0],
        'heel': lines['back-center'][0],
        'top-front': lines['front-center'][-1],
        'top-back': lines['back-center'][-1],
        'ball-medial': int(remap[index[station(shape.ball_medial_at), medial_feather]]),
        'ball-lateral': int(remap[index[station(shape.ball_lateral_at), 0]]),
        # 口門點與後踵點先放在固定的比例上，位置與叫法待版師確認
        'vamp': int(remap[index[station(0.5 * (shape.instep_at + shape.tread_at)), wall]]),
        'counter': int(remap[index[0, round(wall * 0.72)]]),
    }

    ball = station(0.5 * (shape.ball_medial_at + shape.ball_lateral_at))
    loop = np.vstack([grid[ball], grid[ball, :1]])
    measurements = {
        'length': float(vertices[:, 0].max() - vertices[:, 0].min()),
        'ball-width': float(p['medial'][ball] + p['lateral'][ball]),
        'ball-girth': float(np.linalg.norm(np.diff(loop, axis=0), axis=1).sum()),
        'heel-width': float(2 * shape.heel_half_width),
        'heel-height': float(shape.heel_height),
        'toe-spring': float(shape.toe_spring),
        'back-height': float(shape.back_height),
    }
    return LastMesh(vertices, triangles, regions, lines, landmarks, measurements)


def _heel_curve(shape: LastShape) -> float:
    """後跟曲線 x 方向的位移是 c1·r − c2·r²（r 是相對高度）。由「最多往後凸多少」與「頂端往前多少」解出 c2。"""
    # 最大值 c1²/(4·c2) = heel_bulge，且 c1 − c2 = −heel_lean
    lean, bulge = shape.heel_lean, shape.heel_bulge
    c1 = 2 * bulge + 2 * float(np.sqrt(bulge * bulge + bulge * lean))
    return c1 + lean


DEMO_A = LastShape(
    length=280.0,
    heel_half_width=31.0,
    heel_round=38.0,
    waist_at=0.42,
    waist_medial=26.0,
    waist_lateral=35.0,
    ball_medial_at=0.70,
    ball_medial=47.0,
    ball_lateral_at=0.62,
    ball_lateral=49.0,
    toe_medial=40.0,
    toe_lateral=40.0,
    toe_round=46.0,
    toe_exponent=2.4,
    flare=7.0,
    heel_height=10.0,
    toe_spring=16.0,
    tread_at=0.68,
    back_height=70.0,
    top_tilt=0.04,
    top_front_at=0.34,
    top_half_width=13.0,
    instep_at=0.52,
    instep_z=66.0,
    ball_z=43.0,
    toe_height=22.0,
    toe_side_round=30.0,
    toe_side_exponent=2.6,
    wall_bulge_heel=4.5,
    wall_bulge_ball=2.5,
    wall_lean=10.0,
    ridge_shift=4.0,
    bottom_crown=1.5,
    heel_bulge=3.5,
    heel_lean=9.0,
)

DEMO_B = LastShape(
    length=253.0,
    heel_half_width=28.0,
    heel_round=34.0,
    waist_at=0.43,
    waist_medial=22.0,
    waist_lateral=31.0,
    ball_medial_at=0.69,
    ball_medial=44.0,
    ball_lateral_at=0.61,
    ball_lateral=45.0,
    toe_medial=39.0,
    toe_lateral=38.0,
    toe_round=62.0,
    toe_exponent=1.8,
    flare=5.0,
    heel_height=20.0,
    toe_spring=8.0,
    tread_at=0.66,
    back_height=64.0,
    top_tilt=0.02,
    top_front_at=0.36,
    top_half_width=11.5,
    instep_at=0.53,
    instep_z=64.0,
    ball_z=38.0,
    toe_height=18.0,
    toe_side_round=34.0,
    toe_side_exponent=2.1,
    wall_bulge_heel=4.0,
    wall_bulge_ball=2.0,
    wall_lean=9.0,
    ridge_shift=3.0,
    bottom_crown=1.2,
    heel_bulge=3.0,
    heel_lean=7.0,
)

# 慢跑鞋型：楦背高、後跟有坡度、鞋頭翹、鞋頭厚。A 的楦背偏低，畫出來的鞋口像平底鞋（驗證十第二輪）。
DEMO_C = LastShape(
    length=282.0,
    heel_half_width=31.5,
    heel_round=39.0,
    waist_at=0.42,
    waist_medial=25.0,
    waist_lateral=35.0,
    ball_medial_at=0.70,
    ball_medial=47.5,
    ball_lateral_at=0.62,
    ball_lateral=49.5,
    toe_medial=41.0,
    toe_lateral=41.0,
    toe_round=50.0,
    toe_exponent=2.5,
    flare=7.0,
    heel_height=12.0,
    toe_spring=20.0,
    tread_at=0.68,
    back_height=76.0,
    top_tilt=0.23,
    top_front_at=0.33,
    top_half_width=13.5,
    instep_at=0.52,
    instep_z=78.0,
    ball_z=47.0,
    toe_height=25.0,
    toe_side_round=32.0,
    toe_side_exponent=2.5,
    wall_bulge_heel=4.5,
    wall_bulge_ball=2.5,
    wall_lean=10.0,
    ridge_shift=4.0,
    bottom_crown=1.5,
    heel_bulge=4.0,
    heel_lean=10.0,
)

DEMO_LASTS = {'demo-a': DEMO_A, 'demo-b': DEMO_B}
# 後來加的。驗證二、三照原來那兩支跑，結果才對得上已經提交的數字。
MORE_LASTS = {'demo-c': DEMO_C}
