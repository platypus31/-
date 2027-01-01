"""驗證十用的設計：畫在示範鞋楦 A 上的一雙完整的公路慢跑鞋。

產生 `runner.shoe.json`（側邊元素甲）與 `runner-b.shoe.json`（把側邊元素換成乙，其他不動）。
兩份都是正常的設計檔（`docs/spec/shoe-file.md`），通過 `shoemaker shoe check`。

線與零件是照一般慢跑鞋的構成自己畫的，不參照任何一雙實際的鞋。
鞋帶、鞋眼、車線、鞋底不在檔裡：格式還沒有這些欄位，見 README 的「格式要補的」。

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
LAST = ROOT / 'data' / 'lasts' / 'demo-a'
SIDES = (('lateral', 'l'), ('medial', 'm'))
FEATHER = {'l': 'feather-lateral', 'm': 'feather-medial'}

Pair = tuple[float, float]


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
        middle = np.array([130.0, 35.0])  # 地圖的中間，用來判斷哪一邊是裡面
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
    tongue_c = sketch.on_line('p_tonguec', 'front-center', 0.965)  # 鞋舌的上緣
    counter_c = sketch.on_line('p_cntc', 'back-center', 0.52)  # 後跟外覆片的上緣
    tab_a = sketch.on_line('p_taba', 'back-center', 0.50)  # 後跟拉環
    tab_b = sketch.on_line('p_tabb', 'back-center', 0.79)
    collar_low = sketch.on_line('p_collarlow', 'back-center', 0.60)  # 鞋領泡棉的下緣
    collar_c = sketch.on_line('p_collarc', 'back-center', 0.80)  # 鞋口在後跟的高度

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
        dip = sketch.on_chart(f'p_dip{tag}', side, (36.0, 57.0))
        rise = sketch.on_chart(f'p_rise{tag}', side, (74.0, 60.0))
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
        pad1 = sketch.on_chart(f'p_pad1{tag}', side, (34.0, 41.0))
        pad2 = sketch.on_chart(f'p_pad2{tag}', side, (74.0, 45.0))
        made['pad'] = sketch.through(f'e_pad{tag}', side, [collar_low, pad1, pad2, stay_top], tension=0.28)
        sketch.edges[made['pad'][-1]]['h2'] = [-6.0, -12.0]

        # ── 鞋面與鞋身的接縫：由楦底線往前上方，走到鞋舌開口的邊（上面那一段被鞋眼片蓋住）
        made['seam'] = [
            sketch.curve(f'e_seam{tag}', side, seam_f, gap2, np.array([5.0, 22.0]), np.array([-9.0, -20.0]))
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
        counter1 = sketch.on_chart(f'p_cnt1{tag}', side, (26.0, 34.0))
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
        edges[tag] = made

    # ── 後中線、前中線上的邊
    back = [
        sketch.along('e_bc1', 'back-center', heel, tab_a),
        sketch.along('e_bc2', 'back-center', tab_a, counter_c),
        sketch.along('e_bc3', 'back-center', counter_c, collar_low),
        sketch.along('e_bc4', 'back-center', collar_low, tab_b),
        sketch.along('e_bc5', 'back-center', tab_b, collar_c),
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
        'layer': 4,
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
        'layer': 3,
        'boundary': loop(*forward(lat['counter']), *backward(med['counter']), ('e_f4m', 1), ('e_f4l', -1)),
    }
    parts['part_tab'] = {
        'code': 'TC-009',
        'name': '後跟拉環',
        'label': '10',
        'layer': 5,
        'boundary': loop(*forward(lat['tab']), *backward(med['tab'])),
    }

    for (side, tag), label in zip(SIDES, ('11', '12'), strict=True):
        corners = [(-5.0, 27.0), (15.0, 22.5), (17.0, 29.0), (-3.0, 33.5)]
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
            'layer': 4,
            'boundary': loop(*forward(ring)),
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
    }
    for part_id, part in parts.items():
        if part.get('group'):
            assign[part_id] = ('m_film', accent)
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
        'catalog': {'version': '0.2.0'},
        'points': rounded(dict(sorted(sketch.points.items()))),
        'edges': rounded(dict(sorted(sketch.edges.items()))),
        'parts': dict(sorted(parts.items())),
        'groups': groups,
        'colorways': {
            'cw_a': {
                'name': 'A',
                'assign': {
                    part_id: {'material': material, 'color': color}
                    for part_id, (material, color) in sorted(assign.items())
                },
            }
        },
        'materials': materials,
    }


def side_element(sketch: Sketch, parts: dict[str, Any], element: str) -> dict[str, Any]:
    """側邊的元素：兩側各一片疊在鞋身上的外覆片。甲是中足支撐片，乙是沿著鞋底的擋泥片。

    兩種都是常見的結構件，外形是自己畫的。側邊的條紋、弧線這類會讓人認出品牌的圖形不畫（素材規則）。
    元素只疊在鞋身上、不改底下的線，所以換元素不必動其他零件。
    """
    number = 13
    for side, tag in SIDES:
        feather = FEATHER[tag]
        group = f'g_side{tag}'
        if element == 'a':
            # 中足支撐片：下寬上窄，兩條側邊往裡收，上端伸到鞋眼片底下（被鞋眼片蓋住）
            a = sketch.on_line(f'p_sa{tag}', feather, 0.470)
            b = sketch.on_line(f'p_sb{tag}', feather, 0.700)
            c = sketch.beside(f'p_sc{tag}', side, 'front-center', 0.790, 20.0)
            d = sketch.beside(f'p_sd{tag}', side, 'front-center', 0.585, 19.0)
            across = (sketch.where(d, side) - sketch.where(c, side)) * 0.33
            outline = [
                sketch.along(f'e_sa{tag}', feather, a, b, group),
                sketch.curve(f'e_sb{tag}', side, b, c, np.array([22.0, 9.0]), np.array([-3.0, -26.0]), group),
                sketch.curve(f'e_sc{tag}', side, c, d, across, -across, group),
                sketch.curve(
                    f'e_sd{tag}', side, d, a, np.array([-2.0, -24.0]), np.array([-12.0, 12.0]), group
                ),
            ]
            code, name = 'UR-006', '中足支撐片'
        else:
            # 擋泥片：貼著楦底線的一條矮帶，從鞋頭防撞片後面到後跟外覆片前面，上緣是一條平緩的波浪
            a = sketch.on_line(f'p_sa{tag}', feather, 0.215)
            b = sketch.on_line(f'p_sb{tag}', feather, 0.790)
            tops = [
                sketch.beside(f'p_sc{index}{tag}', side, feather, t, depth)
                for index, (t, depth) in enumerate(
                    ((0.725, 20.0), (0.615, 13.5), (0.500, 17.5), (0.385, 13.0), (0.285, 19.0))
                )
            ]
            outline = [
                sketch.along(f'e_sa{tag}', feather, a, b, group),
                *sketch.through(
                    f'e_sb{tag}', side, [b, *tops, a], tension=0.3, square_ends=False, group=group
                ),
            ]
            code, name = 'UP-007', '擋泥片'
        parts[f'part_side{tag}'] = {
            'code': code,
            'name': name,
            'label': str(number),
            'layer': 3,
            'group': group,
            'boundary': loop(*forward(outline)),
        }
        number += 1
    label = '中足支撐片' if element == 'a' else '擋泥片'
    return {'g_sidel': {'name': f'{label}（外側）'}, 'g_sidem': {'name': f'{label}（內側）'}}


def main() -> None:
    for element, file in (('a', 'runner.shoe.json'), ('b', 'runner-b.shoe.json')):
        target = HERE / file
        target.write_text(json.dumps(build(element), ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(f'寫好了 {target.relative_to(ROOT)}')


if __name__ == '__main__':
    main()
