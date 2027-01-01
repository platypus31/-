"""驗證十用的設計：畫在示範鞋楦 C（慢跑鞋型）上的一雙完整的公路慢跑鞋。

產生 `runner.shoe.json`（側邊元素甲）與 `runner-b.shoe.json`（把側邊元素換成乙，其他不動）。
兩份都是正常的設計檔（`docs/spec/shoe-file.md`），通過 `shoemaker shoe check`。
另外產生 `runner.extras.json`：設計檔的格式還放不進去的東西（厚度、泡棉、車線、鞋眼與鞋帶、
打孔、印刷、鞋底、夾在中間的硬件）。第一輪這些寫死在組裝的程式裡，第二輪改成一份資料，
當作「格式定版前要補哪些欄位」的草稿。

線與零件是照一般慢跑鞋的構成自己畫的，不參照任何一雙實際的鞋。

執行：uv run --group spikes python -m spikes.s10_realism.design
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np

from spikes.common.charts import load
from spikes.common.design import LastSpace
from spikes.common.mesh import Floats

HERE = Path(__file__).parent
ROOT = HERE.parent.parent
LAST = ROOT / 'data' / 'lasts' / 'demo-c'
SIDES = (('lateral', 'l'), ('medial', 'm'))
FEATHER = {'l': 'feather-lateral', 'm': 'feather-medial'}

Pair = tuple[float, float]
CATALOG_VERSION = json.loads((ROOT / 'data' / 'catalog' / 'catalog.json').read_text(encoding='utf-8'))[
    'version'
]


class Sketch:
    """畫線用的小工具：記下點與線，幫忙算控制桿。"""

    def __init__(self, space: LastSpace) -> None:
        self.space = space
        self.points: dict[str, dict[str, Any]] = {}
        self.edges: dict[str, dict[str, Any]] = {}

    def on_line(self, name: str, line: str, t: float) -> str:
        self.points[name] = {'on': line, 't': t}
        return name

    def on_chart(self, name: str, side: str, at: Pair) -> str:
        self.points[name] = {'on': side, 'at': [at[0], at[1]]}
        return name

    def where(self, name: str, side: str) -> Floats:
        return np.asarray(self.space.on_chart(self.points[name], side), dtype=float)

    def beside(self, name: str, side: str, line: str, t: float, depth: float) -> str:
        """離中線 `depth` 公釐的一個點：從中線上比例 t 的地方垂直往地圖裡面走。

        兩張地圖上中線的位置不一樣（鞋楦不對稱），用絕對座標的話兩側畫出來的會不對稱。
        """
        center = np.asarray(self.space.on_chart({'on': line, 't': t}, side), dtype=float)
        return self.on_chart(name, side, tuple(center + self.inward_at(line, t, side) * depth))

    def inward(self, name: str, side: str) -> Floats:
        """基準線上的一個點：在這張地圖上垂直於那條線、指向地圖裡面的方向。"""
        point = self.points[name]
        return self.inward_at(point['on'], point['t'], side)

    def inward_at(self, line: str, t: float, side: str) -> Floats:
        step = 0.004
        ahead = self.space.on_chart({'on': line, 't': min(1.0, t + step)}, side)
        behind = self.space.on_chart({'on': line, 't': max(0.0, t - step)}, side)
        along = np.asarray(ahead, dtype=float) - np.asarray(behind, dtype=float)
        normal = np.array([-along[1], along[0]]) / np.linalg.norm(along)
        middle = np.array([130.0, 45.0])  # 地圖的中間，用來判斷哪一邊是裡面
        here = np.asarray(self.space.on_chart({'on': line, 't': t}, side), dtype=float)
        return normal if float(normal @ (middle - here)) > 0 else -normal

    def curve(
        self, name: str, side: str, start: str, end: str, h1: Floats, h2: Floats, group: str | None = None
    ) -> str:
        edge: dict[str, Any] = {
            'on': side,
            'from': start,
            'to': end,
            'h1': [float(h1[0]), float(h1[1])],
            'h2': [float(h2[0]), float(h2[1])],
        }
        if group:
            edge['group'] = group
        self.edges[name] = edge
        return name

    def along(self, name: str, line: str, start: str, end: str, group: str | None = None) -> str:
        self.edges[name] = {'on': line, 'from': start, 'to': end}
        if group:
            self.edges[name]['group'] = group
        return name

    def through(
        self,
        prefix: str,
        side: str,
        names: list[str],
        *,
        tension: float = 0.3,
        square_ends: bool = True,
        group: str | None = None,
    ) -> list[str]:
        """一條依序通過幾個點的圓滑曲線，每兩個點之間是一條邊。

        中間的點：出發的方向是前一個點指向下一個點。
        頭尾落在基準線上時，垂直於那條線出發或到達（`square_ends`）：兩側對稱的線在中線上才接得順。
        """
        at = [self.where(name, side) for name in names]
        out: list[Floats] = []
        for index, name in enumerate(names):
            before = at[max(index - 1, 0)]
            after = at[min(index + 1, len(names) - 1)]
            tangent = (after - before) * tension
            is_end = index in (0, len(names) - 1)
            if is_end:
                tangent = (after - before) * tension * 1.15
                if square_ends and 't' in self.points[name]:
                    direction = self.inward(name, side)
                    tangent = direction * float(np.linalg.norm(tangent)) * (1 if index == 0 else -1)
            out.append(tangent)
        made = []
        for index in range(len(names) - 1):
            made.append(
                self.curve(
                    f'{prefix}{index + 1}',
                    side,
                    names[index],
                    names[index + 1],
                    out[index],
                    -out[index + 1],
                    group,
                )
            )
        return made


def loop(*segments: tuple[str, int]) -> list[dict[str, Any]]:
    return [{'edge': edge, 'dir': direction} for edge, direction in segments]


def forward(edges: list[str]) -> list[tuple[str, int]]:
    return [(edge, 1) for edge in edges]


def backward(edges: list[str]) -> list[tuple[str, int]]:
    return [(edge, -1) for edge in reversed(edges)]


def build(element: str = 'a') -> dict[str, Any]:
    _, _, charts = load(LAST)
    sketch = Sketch(LastSpace(charts))
    parts: dict[str, Any] = {}

    toe = sketch.on_line('p_toe', 'front-center', 0.0)
    heel = sketch.on_line('p_heel', 'back-center', 0.0)

    # ── 中線上的點
    bumper_c = sketch.on_line('p_bumpc', 'front-center', 0.085)  # 鞋頭防撞片的上緣
    stay_c = sketch.on_line('p_stayc', 'front-center', 0.345)  # 鞋眼片繞過鞋舌前端的地方
    throat = sketch.on_line('p_throat', 'front-center', 0.425)  # 鞋舌露出來的起點
    label_a = sketch.on_line('p_laba', 'front-center', 0.80)  # 鞋舌標
    label_b = sketch.on_line('p_labb', 'front-center', 0.91)
    tongue_c = sketch.on_line('p_tonguec', 'front-center', 0.975)  # 鞋舌的上緣
    strip_a = sketch.on_line('p_stripa', 'back-center', 0.13)  # 後跟中線片
    strip_b = sketch.on_line('p_stripb', 'back-center', 0.455)
    counter_c = sketch.on_line('p_cntc', 'back-center', 0.49)  # 後跟外覆片的上緣
    tab_a = sketch.on_line('p_taba', 'back-center', 0.53)  # 後跟拉環
    collar_low = sketch.on_line('p_collarlow', 'back-center', 0.63)  # 鞋領泡棉的下緣
    tab_b = sketch.on_line('p_tabb', 'back-center', 0.84)
    collar_c = sketch.on_line('p_collarc', 'back-center', 0.87)  # 鞋口在後跟的高度（比第一輪高）

    edges: dict[str, dict[str, list[str]]] = {}
    for side, tag in SIDES:
        feather = FEATHER[tag]
        made: dict[str, list[str]] = {}

        # ── 楦底線上的點，由鞋頭往後
        bumper_f = sketch.on_line(f'p_bump{tag}', feather, 0.245)
        seam_f = sketch.on_line(f'p_seam{tag}', feather, 0.455)
        counter_f = sketch.on_line(f'p_cnt{tag}', feather, 0.765)
        made['feather'] = [
            sketch.along(f'e_f1{tag}', feather, toe, bumper_f),
            sketch.along(f'e_f2{tag}', feather, bumper_f, seam_f),
            sketch.along(f'e_f3{tag}', feather, seam_f, counter_f),
            sketch.along(f'e_f4{tag}', feather, counter_f, heel),
        ]

        # ── 鞋口：由後中線往前，下凹到腳踝下方，再往上到最上面的鞋眼
        dip = sketch.on_chart(f'p_dip{tag}', side, (40.0, 62.5))
        rise = sketch.on_chart(f'p_rise{tag}', side, (80.0, 76.0))
        stay_top = sketch.beside(f'p_staytop{tag}', side, 'front-center', 0.925, 21.5)  # 鞋眼片的後上角
        top = sketch.beside(f'p_top{tag}', side, 'front-center', 0.885, 11.0)  # 鞋舌露出來的後上角
        made['topline'] = sketch.through(
            f'e_top{tag}', side, [collar_c, dip, rise, stay_top, top], tension=0.27
        )

        # ── 鞋舌露出來的邊：由最上面的鞋眼往前到鞋舌的起點
        gap1 = sketch.beside(f'p_gap1{tag}', side, 'front-center', 0.685, 10.5)
        gap2 = sketch.beside(f'p_gap2{tag}', side, 'front-center', 0.50, 8.0)
        made['gap'] = sketch.through(f'e_gap{tag}', side, [top, gap1, gap2, throat], tension=0.3)
        # 往前的那一段要順著鞋口線轉過來，不要在最上面的鞋眼折一個角
        sketch.edges[made['gap'][0]]['h1'] = [12.0, -0.5]

        # ── 鞋眼片的外緣：和上面那條邊大致平行，低 15 mm 左右，繞過鞋舌的前端
        stay1 = sketch.beside(f'p_stay1{tag}', side, 'front-center', 0.70, 25.0)
        stay2 = sketch.beside(f'p_stay2{tag}', side, 'front-center', 0.50, 23.5)
        made['stay'] = sketch.through(f'e_stay{tag}', side, [stay_top, stay1, stay2, stay_c], tension=0.3)
        sketch.edges[made['stay'][0]]['h1'] = [10.0, -7.0]

        # ── 鞋舌在鞋口上方的邊
        made['tongue'] = [
            sketch.curve(
                f'e_tongue{tag}',
                side,
                top,
                tongue_c,
                np.array([-9.0, 4.0]),
                sketch.inward('p_tonguec', side) * 7.0,
            )
        ]
        made['label'] = [
            sketch.curve(
                f'e_label{tag}',
                side,
                label_a,
                label_b,
                sketch.inward('p_laba', side) * 12.0 + np.array([-3.0, 0.5]),
                sketch.inward('p_labb', side) * 12.0 + np.array([3.0, -0.5]),
            )
        ]

        # ── 鞋領泡棉的下緣：由後中線往前，收在鞋眼片的後上角
        pad1 = sketch.on_chart(f'p_pad1{tag}', side, (36.0, 46.0))
        pad2 = sketch.on_chart(f'p_pad2{tag}', side, (79.0, 59.0))
        made['pad'] = sketch.through(f'e_pad{tag}', side, [collar_low, pad1, pad2, stay_top], tension=0.28)
        sketch.edges[made['pad'][-1]]['h2'] = [-6.0, -12.0]

        # ── 鞋面與鞋身的接縫：由楦底線往前上方，走到鞋舌開口的邊（上面那一段被鞋眼片蓋住）
        made['seam'] = [
            sketch.curve(f'e_seam{tag}', side, seam_f, gap2, np.array([6.0, 26.0]), np.array([-10.0, -24.0]))
        ]

        # ── 鞋頭防撞片的上緣
        made['bumper'] = [
            sketch.curve(
                f'e_bump{tag}',
                side,
                bumper_f,
                bumper_c,
                np.array([16.0, 10.0]),
                sketch.inward('p_bumpc', side) * 13.0,
            )
        ]

        # ── 後跟外覆片的上緣
        counter1 = sketch.on_chart(f'p_cnt1{tag}', side, (27.0, 40.0))
        made['counter'] = sketch.through(f'e_cnt{tag}', side, [counter_f, counter1, counter_c], tension=0.36)
        sketch.edges[made['counter'][0]]['h1'] = [-3.0, 13.0]

        # ── 後跟拉環：一片跨過後中線的葉形
        made['tab'] = [
            sketch.curve(
                f'e_tab{tag}',
                side,
                tab_a,
                tab_b,
                sketch.inward('p_taba', side) * 9.0 + np.array([0.5, 3.0]),
                sketch.inward('p_tabb', side) * 9.0 + np.array([-0.5, -3.0]),
            )
        ]

        # ── 後跟中線片：蓋住後中線接縫的一條窄片
        made['strip'] = [
            sketch.curve(
                f'e_strip{tag}',
                side,
                strip_a,
                strip_b,
                sketch.inward('p_stripa', side) * 7.0 + np.array([0.0, 4.0]),
                sketch.inward('p_stripb', side) * 7.0 + np.array([0.0, -4.0]),
            )
        ]

        # ── 擋泥片：貼著楦底線的一條矮帶，從鞋頭防撞片到後跟外覆片，上緣是平緩的波浪
        tops = [
            sketch.beside(f'p_mud{index}{tag}', side, feather, t, depth)
            for index, (t, depth) in enumerate(
                ((0.690, 15.0), (0.585, 10.0), (0.470, 14.5), (0.360, 10.5), (0.295, 13.5))
            )
        ]
        made['mud'] = sketch.through(
            f'e_mud{tag}', side, [counter_f, *tops, bumper_f], tension=0.3, square_ends=False
        )
        # ── 前掌側飾片：從鞋眼片前段底下往前下方掃到楦底線，蓋住鞋面前片與鞋身片的接縫。
        # 上緣藏在鞋眼片底下；往鞋頭鼓出去的前緣做雕花沖孔；後緣順著中足支撐片的前緣走、中間留一道網布，
        # 兩片不疊在一起（疊在一起的話，上面那片熱貼膜會被底下的邊頂出一條稜線，看起來像多一條飾條）
        wing_f1 = sketch.on_line(f'p_wingf1{tag}', feather, 0.285)
        wing_f2 = sketch.on_line(f'p_wingf2{tag}', feather, 0.452)
        wing_t1 = sketch.beside(f'p_wingt1{tag}', side, 'front-center', 0.555, 19.0)
        wing_t2 = sketch.beside(f'p_wingt2{tag}', side, 'front-center', 0.44, 9.0)
        top_edge = (sketch.where(wing_t2, side) - sketch.where(wing_t1, side)) * 0.33
        made['wing'] = [
            sketch.along(f'e_wingb{tag}', feather, wing_f1, wing_f2),
            sketch.curve(
                f'e_wingr{tag}', side, wing_f2, wing_t1, np.array([-13.0, 14.0]), np.array([-2.0, -30.0])
            ),
            sketch.curve(f'e_wingt{tag}', side, wing_t1, wing_t2, top_edge, -top_edge),
            sketch.curve(
                f'e_wingf{tag}', side, wing_t2, wing_f1, np.array([7.0, -22.0]), np.array([9.0, 24.0])
            ),
        ]
        edges[tag] = made

    # ── 後中線上的邊
    back = [
        sketch.along('e_bc1', 'back-center', heel, strip_a),
        sketch.along('e_bc2', 'back-center', strip_a, strip_b),
        sketch.along('e_bc3', 'back-center', strip_b, counter_c),
        sketch.along('e_bc4', 'back-center', counter_c, tab_a),
        sketch.along('e_bc5', 'back-center', tab_a, collar_low),
        sketch.along('e_bc6', 'back-center', collar_low, tab_b),
        sketch.along('e_bc7', 'back-center', tab_b, collar_c),
    ]
    lat, med = edges['l'], edges['m']

    parts['part_vamp'] = {
        'code': 'UP-001',
        'name': '鞋面前片',
        'label': '1',
        'layer': 1,
        'boundary': loop(
            *forward(lat['feather'][:2]),
            *forward(lat['seam']),
            *forward(lat['gap'][2:]),
            *backward(med['gap'][2:]),
            *backward(med['seam']),
            *backward(med['feather'][:2]),
        ),
    }
    for tag, code, name, label in (('l', 'UP-004', '鞋身外側片', '2'), ('m', 'UP-003', '鞋身內側片', '3')):
        side = edges[tag]
        parts[f'part_quarter{tag}'] = {
            'code': code,
            'name': name,
            'label': label,
            'layer': 1,
            'boundary': loop(
                *forward(side['seam']),
                *backward(side['gap'][:2]),
                *backward(side['topline']),
                *backward(back),
                *backward(side['feather'][2:]),
            ),
        }
    parts['part_tongue'] = {
        'code': 'TC-001',
        'name': '鞋舌主體',
        'label': '4',
        'layer': 2,
        'boundary': loop(
            *forward(lat['gap']), *backward(med['gap']), *forward(med['tongue']), *backward(lat['tongue'])
        ),
    }
    parts['part_label'] = {
        'code': 'TC-005',
        'name': '鞋舌標',
        'label': '5',
        'layer': 3,
        'boundary': loop(*forward(lat['label']), *backward(med['label'])),
    }
    parts['part_eyestay'] = {
        'code': 'UP-009',
        'name': '鞋眼片',
        'label': '6',
        'layer': 5,
        'boundary': loop(
            *forward(lat['stay']),
            *backward(med['stay']),
            ('e_topm4', 1),
            *forward(med['gap']),
            *backward(lat['gap']),
            ('e_topl4', -1),
        ),
    }
    parts['part_collar'] = {
        'code': 'TC-006',
        'name': '鞋口／鞋領',
        'label': '7',
        'layer': 2,
        'boundary': loop(
            *forward(lat['topline'][:3]),
            *backward(lat['pad']),
            *forward(med['pad']),
            *backward(med['topline'][:3]),
        ),
    }
    parts['part_bumper'] = {
        'code': 'UP-006',
        'name': '鞋頭防撞片',
        'label': '8',
        'layer': 3,
        'boundary': loop(*forward(lat['bumper']), *backward(med['bumper']), ('e_f1m', -1), ('e_f1l', 1)),
    }
    parts['part_counter'] = {
        'code': 'UP-011',
        'name': '後跟外覆片',
        'label': '9',
        'layer': 4,
        'boundary': loop(*forward(lat['counter']), *backward(med['counter']), ('e_f4m', 1), ('e_f4l', -1)),
    }
    parts['part_tab'] = {
        'code': 'TC-009',
        'name': '後跟拉環',
        'label': '10',
        'layer': 6,
        'boundary': loop(*forward(lat['tab']), *backward(med['tab'])),
    }

    for (side, tag), label in zip(SIDES, ('11', '12'), strict=True):
        corners = [(-4.0, 31.0), (16.0, 26.5), (18.0, 33.0), (-2.0, 37.5)]
        for index, corner in enumerate(corners, start=1):
            sketch.on_chart(f'p_r{index}{tag}', side, corner)
        ring = [
            sketch.curve(
                f'e_r{index}{tag}',
                side,
                f'p_r{index}{tag}',
                f'p_r{index % 4 + 1}{tag}',
                (np.array(corners[index % 4]) - np.array(corners[index - 1])) * 0.3,
                (np.array(corners[index - 1]) - np.array(corners[index % 4])) * 0.3,
            )
            for index in range(1, 5)
        ]
        parts[f'part_reflect{tag}'] = {
            'code': 'AC-010',
            'name': '反光片',
            'label': label,
            'layer': 5,
            'boundary': loop(*forward(ring)),
        }

    for (_side, tag), label in zip(SIDES, ('15', '16'), strict=True):
        parts[f'part_mud{tag}'] = {
            'code': 'UP-007',
            'name': '擋泥片',
            'label': label,
            'layer': 3,
            'boundary': loop(*forward(edges[tag]['feather'][1:3]), *forward(edges[tag]['mud'])),
        }
    parts['part_strip'] = {
        'code': 'UP-012',
        'name': '後跟中線片',
        'label': '17',
        'layer': 5,
        'boundary': loop(*forward(lat['strip']), *backward(med['strip'])),
    }

    for (_side, tag), label in zip(SIDES, ('18', '19'), strict=True):
        parts[f'part_wing{tag}'] = {
            'code': 'UP-008',
            'name': '前掌側飾片',
            'label': label,
            'layer': 2,
            'boundary': loop(*forward(edges[tag]['wing'])),
        }

    groups = side_element(sketch, parts, element)

    def rounded(value: Any) -> Any:
        if isinstance(value, float):
            return round(value, 3) + 0.0
        if isinstance(value, list):
            return [rounded(v) for v in value]
        if isinstance(value, dict):
            return {key: rounded(v) for key, v in value.items()}
        return value

    materials = {
        'm_mesh': {'class': 'mesh', 'name': '工程網布'},
        'm_knit': {'class': 'knit', 'name': '針織布（鞋舌、鞋領面布）'},
        'm_synth': {'class': 'synthetic-leather', 'name': '合成皮 1.2 mm'},
        'm_film': {'class': 'tpu-film', 'name': 'TPU 膜 0.5 mm（熱貼）'},
        'm_webbing': {'class': 'webbing', 'name': '織帶 12 mm'},
        'm_label': {'class': 'polyester', 'name': '織標'},
        'm_reflect': {'class': 'reflective', 'name': '反光膜 0.3 mm（熱貼）'},
        'm_clear': {'class': 'tpu-film', 'name': '半透明 TPU 膜 0.4 mm（熱貼）'},
        # 第二套配色用的：同一雙鞋換一批基本材料，看材料換了以後圖跟著換
        'm_knitbody': {'class': 'knit', 'name': '工程針織布（鞋身）'},
        'm_micro': {'class': 'microfiber', 'name': '超纖絨面 1.0 mm'},
        'm_leather': {'class': 'leather', 'name': '牛皮 1.3 mm'},
        'm_nylon': {'class': 'nylon', 'name': '尼龍平織布'},
    }
    white, ink, accent, gray = '#eeeeea', '#23262b', '#e4572e', '#9aa1a8'
    assign = {
        'part_vamp': ('m_mesh', white),
        'part_quarterl': ('m_mesh', white),
        'part_quarterm': ('m_mesh', white),
        'part_tongue': ('m_knit', gray),
        'part_label': ('m_label', ink),
        'part_eyestay': ('m_synth', ink),
        'part_collar': ('m_knit', gray),
        'part_bumper': ('m_film', ink),
        'part_counter': ('m_synth', ink),
        'part_tab': ('m_webbing', accent),
        'part_reflectl': ('m_reflect', '#c9ced3'),
        'part_reflectm': ('m_reflect', '#c9ced3'),
        'part_mudl': ('m_clear', '#b9c1c8'),
        'part_mudm': ('m_clear', '#b9c1c8'),
        'part_strip': ('m_reflect', '#c9ced3'),
        'part_wingl': ('m_micro', '#d3d0c6'),
        'part_wingm': ('m_micro', '#d3d0c6'),
    }
    navy, slate, cream, lime = '#2b3140', '#4a5266', '#ddd8cb', '#c8f03c'
    second = {
        'part_vamp': ('m_knitbody', navy),
        'part_quarterl': ('m_knitbody', navy),
        'part_quarterm': ('m_knitbody', navy),
        'part_tongue': ('m_nylon', slate),
        'part_label': ('m_label', cream),
        'part_eyestay': ('m_micro', slate),
        'part_collar': ('m_knit', '#3a4152'),
        'part_bumper': ('m_film', '#1b1e24'),
        'part_counter': ('m_leather', cream),
        'part_tab': ('m_webbing', lime),
        'part_reflectl': ('m_reflect', '#c9ced3'),
        'part_reflectm': ('m_reflect', '#c9ced3'),
        'part_mudl': ('m_micro', '#59617a'),
        'part_mudm': ('m_micro', '#59617a'),
        'part_strip': ('m_reflect', '#c9ced3'),
        'part_wingl': ('m_micro', '#59617a'),
        'part_wingm': ('m_micro', '#59617a'),
    }
    for part_id, part in parts.items():
        if part.get('group'):
            assign[part_id] = ('m_film', accent)
            second[part_id] = ('m_film', lime)
    last = json.loads((LAST / 'last.json').read_text(encoding='utf-8'))
    return {
        'format': 'shoemaker.shoe',
        'version': 0,
        'id': 'shoe_runnera' if element == 'a' else 'shoe_runnerb',
        'revision': 1,
        'name': f'驗證十：公路慢跑鞋（側邊元素{"甲" if element == "a" else "乙"}）',
        'brief': {'category': 'road-running', 'season': {'year': 2027, 'half': 'SS'}},
        'last': {
            'id': last['id'],
            'hash': 'sha256:' + hashlib.sha256((LAST / 'last.json').read_bytes()).hexdigest(),
        },
        'catalog': {'version': CATALOG_VERSION},
        'points': rounded(dict(sorted(sketch.points.items()))),
        'edges': rounded(dict(sorted(sketch.edges.items()))),
        'parts': dict(sorted(parts.items())),
        'groups': groups,
        'colorways': {
            'cw_a': {
                'name': 'A 白底橘',
                'assign': {
                    part_id: {'material': material, 'color': color}
                    for part_id, (material, color) in sorted(assign.items())
                },
            },
            'cw_b': {
                'name': 'B 深藍針織',
                'assign': {
                    part_id: {'material': material, 'color': color}
                    for part_id, (material, color) in sorted(second.items())
                },
            },
        },
        'materials': materials,
    }


def side_element(sketch: Sketch, parts: dict[str, Any], element: str) -> dict[str, Any]:
    """側邊的元素：兩側各一片疊在鞋身上的外覆片。甲是中足支撐片，乙是偏後的側向支撐片。

    兩種都是常見的結構件，外形是自己畫的。側邊的條紋、弧線這類會讓人認出品牌的圖形不畫（素材規則）。
    元素只疊在鞋身上、不改底下的線，所以換元素不必動其他零件。
    """
    number = 13
    for side, tag in SIDES:
        feather = FEATHER[tag]
        group = f'g_side{tag}'
        if element == 'a':
            # 中足支撐片：下面一整片貼著鞋底，往上分成兩支，各自伸到鞋眼片底下（被鞋眼片蓋住）。
            # 兩支之間露出底下的網布，拉鞋帶的時候力量分兩路傳到鞋底。
            a = sketch.on_line(f'p_sa{tag}', feather, 0.470)
            b = sketch.on_line(f'p_sb{tag}', feather, 0.700)
            c1 = sketch.beside(f'p_sc{tag}', side, 'front-center', 0.805, 20.0)
            c2 = sketch.beside(f'p_sc2{tag}', side, 'front-center', 0.740, 20.0)
            notch = sketch.beside(f'p_sn{tag}', side, 'front-center', 0.690, 47.0)
            d1 = sketch.beside(f'p_sd1{tag}', side, 'front-center', 0.645, 19.5)
            d2 = sketch.beside(f'p_sd{tag}', side, 'front-center', 0.580, 19.0)
            at = {name: sketch.where(name, side) for name in (c1, c2, notch, d1, d2)}
            turn = (at[d1] - at[c2]) / float(np.linalg.norm(at[d1] - at[c2])) * 6.0
            outline = [
                sketch.along(f'e_sa{tag}', feather, a, b, group),
                sketch.curve(
                    f'e_sb{tag}', side, b, c1, np.array([24.0, 11.0]), np.array([-3.0, -32.0]), group
                ),
                sketch.curve(
                    f'e_sc{tag}', side, c1, c2, (at[c2] - at[c1]) * 0.33, (at[c1] - at[c2]) * 0.33, group
                ),
                sketch.curve(f'e_sn1{tag}', side, c2, notch, (at[notch] - at[c2]) * 0.45, -turn, group),
                sketch.curve(f'e_sn2{tag}', side, notch, d1, turn, (at[notch] - at[d1]) * 0.45, group),
                sketch.curve(
                    f'e_sd1{tag}', side, d1, d2, (at[d2] - at[d1]) * 0.33, (at[d1] - at[d2]) * 0.33, group
                ),
                sketch.curve(
                    f'e_sd{tag}', side, d2, a, np.array([-2.0, -30.0]), np.array([-13.0, 14.0]), group
                ),
            ]
            code, name = 'UR-006', '中足支撐片'
        else:
            # 側向支撐片：位置偏後，往前上方斜，前緣往裡凹，上端收在鞋眼片後段底下
            a = sketch.on_line(f'p_sa{tag}', feather, 0.540)
            b = sketch.on_line(f'p_sb{tag}', feather, 0.745)
            c = sketch.beside(f'p_sc{tag}', side, 'front-center', 0.880, 19.0)
            d = sketch.beside(f'p_sd{tag}', side, 'front-center', 0.760, 19.5)
            across = (sketch.where(d, side) - sketch.where(c, side)) * 0.33
            outline = [
                sketch.along(f'e_sa{tag}', feather, a, b, group),
                sketch.curve(
                    f'e_sb{tag}', side, b, c, np.array([10.0, 26.0]), np.array([-16.0, -22.0]), group
                ),
                sketch.curve(f'e_sc{tag}', side, c, d, across, -across, group),
                sketch.curve(
                    f'e_sd{tag}', side, d, a, np.array([-20.0, -16.0]), np.array([4.0, 30.0]), group
                ),
            ]
            code, name = 'UR-005', '側向支撐片'
        parts[f'part_side{tag}'] = {
            'code': code,
            'name': name,
            'label': str(number),
            'layer': 4,
            'group': group,
            'boundary': loop(*forward(outline)),
        }
        number += 1
    label = '中足支撐片' if element == 'a' else '側向支撐片'
    return {'g_sidel': {'name': f'{label}（外側）'}, 'g_sidem': {'name': f'{label}（內側）'}}


# 大底：橡膠塊的外形、露出中底的窗、紋路，全部是資料。要換圖案就改這裡的數字，不必動程式。
#
# 位置用鞋底自己的座標：[沿鞋長的公釐（後跟在 0 附近，鞋頭約 285）, 橫向的比例（−1 外側邊、0 中線、+1 內側邊）]。
# 用比例是因為鞋底前寬後窄，寫「靠外側邊」比寫一個固定的公釐數更不會跑到鞋底外面。
#
# 做法參考的是市面上常見的三個手法，圖案是自己畫的，不照任何一雙鞋：
# 一、橡膠只放在會磨到的地方，外形是幾個橢圓融成的一塊，其餘露出中底（省重量，也讓鞋底好彎）。
# 二、紋路是一整片連續的流線，跨過每一塊橡膠，不是每一區各刻各的。
# 三、稜線是模子做出來的圓弧斷面，不是刀切的直角。
TREAD: dict[str, Any] = {
    'edge': 1.6,  # 橡膠塊離鞋底的邊多遠
    'flange': 1.4,  # 底片比橡膠塊多出來的一圈薄邊
    'depth': 1.8,  # 紋路的深度。橡膠塊本身是 sole.lug 那麼厚，所以溝底還是同一塊膠
    'shoulder': 0.9,  # 稜線肩部的圓弧半徑
    'pod_shoulder': 0.5,  # 橡膠塊邊緣的圓弧半徑
    'gap': 2.8,  # 兩塊橡膠之間的溝寬
    'melt': 11.0,  # 相鄰的橢圓之間融在一起的半徑：越大，中間的頸越粗、越圓滑
    'corner': 2.4,  # 橡膠塊的轉角半徑
    'smallest': 5.0,  # 刻完紋路以後，比這個面積小的碎塊不留（mm²）
    # 橡膠塊。blobs 的 size 是 [沿鞋長的半徑, 橫向的半徑]（mm），turn 是轉幾度。
    # 橢圓超出鞋底的部分會被切掉，所以橡膠貼著鞋底的邊，有機的外形只出現在朝裡面的那一側。
    'pods': [
        {
            'id': 'heel-strike',
            'name': '後跟外側著地區',
            'compound': 'wear',  # 著地的第一下在這裡，用耐磨橡膠
            'blobs': [
                {'at': [2.0, -0.25], 'size': [20.0, 24.0]},
                {'at': [30.0, -0.78], 'size': [30.0, 15.0], 'turn': -18.0},
                {'at': [64.0, -0.92], 'size': [26.0, 10.0]},
            ],
        },
        {
            'id': 'heel-medial',
            'name': '後跟內側',
            'blobs': [
                {'at': [20.0, 0.70], 'size': [28.0, 17.0], 'turn': 20.0},
                {'at': [56.0, 0.88], 'size': [28.0, 11.0]},
                {'at': [86.0, 0.95], 'size': [16.0, 7.0]},
            ],
        },
        {
            'id': 'forefoot',
            'name': '前掌到中足外側',
            'blobs': [
                {'at': [100.0, -0.90], 'size': [22.0, 10.0]},
                {'at': [132.0, -0.86], 'size': [26.0, 13.0]},
                {'at': [172.0, -0.66], 'size': [34.0, 26.0]},
                {'at': [188.0, 0.64], 'size': [34.0, 28.0]},
                {'at': [228.0, 0.0], 'size': [34.0, 56.0]},
                {'at': [152.0, 0.86], 'size': [18.0, 10.0], 'turn': 28.0},
            ],
        },
        {
            'id': 'toe',
            'name': '鞋頭',
            'compound': 'wear',  # 蹬地離開的最後一下在這裡
            'blobs': [{'at': [276.0, 0.0], 'size': [24.0, 50.0]}],
        },
    ],
    # 窗：從橡膠塊裡挖掉、露出中底的地方。前掌中間這一條讓前掌的內外兩半可以各自彎
    'windows': [
        {
            'id': 'forefoot-flex',
            'melt': 6.0,
            'blobs': [
                {'at': [170.0, 0.0], 'size': [22.0, 4.5]},
                {'at': [196.0, 0.04], 'size': [13.0, 7.5]},
            ],
        },
    ],
    # 紋路：一整片流線。每一條溝都從鞋底的外側邊走到內側邊，形狀沿鞋長慢慢變。
    'flow': {
        # 沿鞋長的幾個站，站與站之間平滑地變。
        # pitch：溝的間距；groove：溝寬；lean：內側比外側往前多少；bow：中間比兩邊往前多少（負的是往後）；
        # zig：小波浪的振幅（0 就是平滑的線）。
        # 後跟的線往後彎、跟著後跟的圓走（煞車）；中足是斜的平滑線；前掌波浪最大（抓地）；鞋頭往前彎（蹬地）。
        'stations': [
            {'at': -12.0, 'pitch': 5.6, 'groove': 2.2, 'lean': 0.0, 'bow': -12.0, 'zig': 0.4},
            {'at': 45.0, 'pitch': 5.6, 'groove': 2.2, 'lean': -3.0, 'bow': -8.0, 'zig': 1.5},
            {'at': 110.0, 'pitch': 4.2, 'groove': 1.8, 'lean': 16.0, 'bow': 0.0, 'zig': 0.0},
            {'at': 160.0, 'pitch': 4.8, 'groove': 2.0, 'lean': 13.0, 'bow': 3.0, 'zig': 1.6},
            {'at': 205.0, 'pitch': 5.2, 'groove': 2.1, 'lean': 8.0, 'bow': 6.0, 'zig': 2.2},
            {'at': 250.0, 'pitch': 4.4, 'groove': 1.8, 'lean': 4.0, 'bow': 10.0, 'zig': 0.9},
            {'at': 292.0, 'pitch': 4.2, 'groove': 1.8, 'lean': 2.0, 'bow': 14.0, 'zig': 0.0},
        ],
        # 小波浪：length 是一個波多寬；drift 是每往前多少公釐波就錯開一整個（讓相鄰的線不是一模一樣地疊著）；
        # sharp 是波峰多尖（1 是鋸齒，0 附近是正弦）；fade 是靠近鞋底兩邊時振幅收掉多少
        'wave': {'length': 13.0, 'drift': 80.0, 'sharp': 0.80, 'fade': 0.5},
        # 大波浪：整條線再慢慢地左右擺一次，線才有「流」的感覺
        'meander': {'length': 84.0, 'drift': 150.0, 'swing': 3.4},
        # 壓力中心：線在這裡被推開，稜線變寬（受力大的地方橡膠多一點），周圍的線跟著繞過去
        'swells': [
            {'at': [194.0, 0.42], 'reach': 22.0, 'push': 0.38},  # 大拇趾球
            {'at': [176.0, -0.50], 'reach': 18.0, 'push': 0.30},  # 小趾球
            {'at': [30.0, 0.0], 'reach': 22.0, 'push': 0.34},  # 後跟中心
        ],
        # 彎曲溝：最靠近這幾個位置的溝加寬
        'flex': {'at': [166.0, 192.0, 220.0], 'groove': 3.0},
    },
}


def extras() -> dict[str, Any]:
    """設計檔還放不進去的東西。每一塊對應一組格式定版前要補的欄位（README 的表）。

    數字是照一般慢跑鞋的做法填的示範值，不是哪一家工廠的規格；版師訂的搭接量、針距要換成他們的。
    """
    accent, ink = '#e4572e', '#23262b'
    return {
        'note': '驗證十的草稿：設計檔格式還沒有這些欄位，先放在旁邊的檔裡。單位 mm。',
        # 材料的厚度與密度：厚度決定 3D 的層次，密度用來估重量（g/cm³，一般值）
        'materials': {
            'm_mesh': {'thickness': 1.2, 'density': 0.32},
            'm_knit': {'thickness': 1.4, 'density': 0.30},
            'm_synth': {'thickness': 1.2, 'density': 0.75},
            'm_film': {'thickness': 0.5, 'density': 1.15},
            'm_clear': {'thickness': 0.4, 'density': 1.15},
            'm_webbing': {'thickness': 1.1, 'density': 0.70},
            'm_label': {'thickness': 0.6, 'density': 0.60},
            'm_reflect': {'thickness': 0.3, 'density': 1.10},
            'm_knitbody': {'thickness': 1.5, 'density': 0.34},
            'm_micro': {'thickness': 1.0, 'density': 0.55},
            'm_leather': {'thickness': 1.3, 'density': 0.90},
            'm_nylon': {'thickness': 0.5, 'density': 0.55},
        },
        # 設計檔的配色只管鞋面零件；鞋帶、印刷、鞋底的顏色跟著配色換，先寫在這裡
        'colorways': {
            'cw_b': {
                'lace': {'color': '#ddd8cb', 'tip': '#1b1e24'},
                'eyelets': {'color': '#1b1e24'},
                'prints': {'color': '#c8f03c'},
                'tacks': {'color': '#c8f03c'},
                'stitching': {'rows': {'part_mudl': {'color': '#c8f03c'}, 'part_mudm': {'color': '#c8f03c'}}},
                'sole': {
                    'colors': {
                        'upper': '#ddd8cb',
                        'lower': '#4a5266',
                        'outsole': '#1b1e24',
                        'wear': '#c8f03c',
                        'shank': '#c8f03c',
                        'insole': '#c8f03c',
                    }
                },
            }
        },
        # 泡棉：最厚處、從邊緣到最厚處的距離
        'padding': {
            'part_tongue': {'peak': 3.6, 'reach': 7.0, 'density': 0.045},
            'part_collar': {'peak': 3.4, 'reach': 7.0, 'density': 0.055},
        },
        # 車線：哪個零件沿著邊車幾道、離邊多少、哪一種針法
        'stitching': {
            'thread': {'length': 2.6, 'gap': 0.8, 'radius': 0.28, 'name': '聚酯縫線'},
            'rows': {
                'part_eyestay': [{'inset': 2.0, 'style': 'straight'}, {'inset': 4.4, 'style': 'straight'}],
                # 後跟外覆片：邊上雙針，裡面四道順著外形走的壓紋
                'part_counter': [
                    {'inset': 2.0, 'style': 'straight'},
                    {'inset': 4.4, 'style': 'straight'},
                    *({'inset': inset, 'style': 'emboss', 'width': 1.0} for inset in (8.5, 12.0, 15.5, 19.0)),
                ],
                'part_collar': [{'inset': 2.2, 'style': 'straight'}],
                'part_label': [{'inset': 1.4, 'style': 'straight'}],
                'part_tab': [{'inset': 1.6, 'style': 'straight'}],
                'part_quarterl': [{'inset': 2.2, 'style': 'straight'}],
                'part_quarterm': [{'inset': 2.2, 'style': 'straight'}],
                'part_strip': [{'inset': 2.4, 'style': 'zigzag'}],
                # 前掌側飾片：邊上一道車線，前緣再往裡一道飾線，兩道之間是雕花沖孔
                **{
                    f'part_wing{tag}': [
                        {'inset': 2.0, 'style': 'straight'},
                        {'inset': 8.6, 'style': 'straight', 'edges': [f'e_wingf{tag}']},
                    ]
                    for _, tag in SIDES
                },
                # 擋泥片的上緣：一條凸起來的熱熔膠條，順著波浪走
                **{
                    f'part_mud{tag}': [
                        {
                            'inset': 0.9,
                            'style': 'bead',
                            'width': 1.3,
                            'color': accent,
                            'edges': [f'e_mud{tag}{k}' for k in range(1, 7)],
                        }
                    ]
                    for _, tag in SIDES
                },
            },
        },
        # 壓紋花樣：前掌側飾片上一塊同色的菱格（像絎縫的格子）。
        # 格子外面壓一圈框，每一條格線都收在框上。第三輪只畫了格線、沒有框，離邊又留得太遠，
        # 剩下中間幾條長短不一的斜線，看起來像一堆叉叉，看不出是什麼。
        'patterns': [
            {
                'part': f'part_wing{tag}',
                'kind': 'diamond',
                'pitch': 4.2,  # 格線的間距
                'angle': 52.0,
                'keep_off': 3.8,  # 離零件自己的邊、蓋住它的片多遠（邊上還有一道車線）
                # 前緣那一帶是雕花與飾線，花樣要讓開
                'clear': {'edges': [f'e_wingf{tag}'], 'distance': 11.2},
                'frame': True,
                'width': 0.6,
            }
            for _, tag in SIDES
        ],
        # 套結：受力的地方來回密車的一小段，用對比色的線
        'tacks': {
            'length': 7.0,
            'width': 1.7,
            'color': accent,
            # 鞋眼片的後上角放不下：頂端的鞋眼離後緣只有 6.5 mm，中間還有兩道車線。
            # 拉環跨過後跟中線，左右各車半段，合起來是橫過織帶的一道
            'at': [
                {'part': 'part_eyestay', 'line': 'front-center', 't': 0.385, 'depth': 4.0},  # 鞋舌口
                {
                    'part': 'part_tab',
                    'line': 'back-center',
                    't': 0.625,
                    'depth': 2.7,
                    'length': 4.6,
                },  # 拉環下端
                {
                    'part': 'part_tab',
                    'line': 'back-center',
                    't': 0.75,
                    'depth': 2.7,
                    'length': 4.6,
                },  # 拉環上端
            ],
        },
        # 色號：設計檔的顏色只有色值；色卡（色彩系統、色號、名字、近似色值）是旁邊的一份 CSV。
        # tolerance 是色差 ΔE 的上限，超過就不寫色號。專案裡只有自己編的示範色卡，見 colors.py
        'colors': {'card': 'swatches.example.csv', 'tolerance': 2.0},
        # 做法：零件怎麼固定在下面那一層
        'joining': {
            'part_bumper': '熱貼',
            'part_mudl': '熱貼',
            'part_mudm': '熱貼',
            'part_sidel': '熱貼',
            'part_sidem': '熱貼',
            'part_reflectl': '熱貼',
            'part_reflectm': '熱貼',
        },
        'eyelets': {
            'along': [0.06, 0.215, 0.37, 0.525, 0.68, 0.835],  # 沿著鞋舌開口的邊，由上往前
            'inset': 6.5,
            'radius': 1.9,
            'color': '#3a3d42',
        },
        'lace': {'width': 5.2, 'thick': 1.5, 'color': '#f4f2ec', 'bow': True, 'tip': ink},
        # 打孔：鞋頭上方的透氣孔，沿著前中線兩側排
        'perforations': [
            {
                'part': 'part_vamp',
                'line': 'front-center',
                'from': 0.125,
                'to': 0.325,
                'step': 0.025,
                'depths': [6.0, 12.5, 19.0, 25.5],
                'radius': 0.95,
            },
            # 雕花：前掌側飾片的前緣，一大兩小輪流
            *(
                {
                    'part': f'part_wing{tag}',
                    'edge': f'e_wingf{tag}',
                    'inset': 5.3,
                    'step': 2.9,
                    'radius': [1.0, 0.5, 0.5],
                }
                for _, tag in SIDES
            ),
        ],
        # 印刷：鞋身後段的漸層網點，從中足往後跟變小
        'prints': [
            {
                'part': f'part_quarter{tag}',
                'side': side,
                'kind': 'halftone',
                'box': [26.0, 22.0, 108.0, 66.0],
                'pitch': 4.3,
                'radius': [0.35, 1.5],
                'color': accent,
                'keep_off': 3.0,
            }
            for side, tag in SIDES
        ],
        # 鞋底：還沒有鞋底套件，外形由這幾個數字決定
        'sole': {
            'forefoot': 22.0,  # 前掌的總厚度（含大底）
            'outsole': 4.2,  # 大底的總厚度（底片加橡膠塊）
            'lug': 3.0,  # 橡膠塊的厚度（紋路刻在上面，深度在 tread.depth）
            'rocker_from': 178.0,  # 從這裡往鞋頭開始翹
            'rocker': 26.0,
            'bevel_from': 46.0,  # 後跟的斜切
            'bevel': 12.0,
            'split': 0.46,  # 中底上層與下層的分界在側牆的哪個高度（0 是上緣）
            'colors': {
                'upper': '#f6f5f1',
                'lower': '#c2c8ce',
                'outsole': '#2a2c30',
                'wear': accent,
                'shank': accent,
                'insole': '#3b4048',
            },
            'tread': TREAD,
        },
        # 夾在中間、從外面看不到的硬件
        'inner': {
            'heel_stiffener': {'code': 'UR-003', 'thickness': 1.0, 'reach': 64.0, 'height': 46.0},
            'toe_puff': {'code': 'UR-001', 'thickness': 0.6, 'reach': 52.0},
            'strobel': {'code': 'IN-002', 'thickness': 1.0},
            # 中足抗扭片：外形也是幾個橢圓融成的，位置的寫法和大底的橡膠塊一樣
            'shank': {
                'code': 'MD-009',
                'thickness': 1.6,
                'melt': 16.0,
                # 從內側足弓斜斜地伸向前掌中間：腳往內倒的時候，中足不會跟著扭
                'blobs': [
                    {'at': [102.0, 0.52], 'size': [15.0, 8.0], 'turn': -18.0},
                    {'at': [125.0, 0.28], 'size': [19.0, 9.5], 'turn': -21.0},
                    {'at': [148.0, 0.05], 'size': [14.0, 7.5], 'turn': -16.0},
                ],
            },
        },
    }


def main() -> None:
    for element, file in (('a', 'runner.shoe.json'), ('b', 'runner-b.shoe.json')):
        target = HERE / file
        target.write_text(json.dumps(build(element), ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(f'寫好了 {target.relative_to(ROOT)}')
    target = HERE / 'runner.extras.json'
    target.write_text(json.dumps(extras(), ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'寫好了 {target.relative_to(ROOT)}')


if __name__ == '__main__':
    main()
