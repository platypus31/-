"""範例設計：畫在示範鞋楦 A 上的一雙運動鞋的鞋面分片。

產生 `example.shoe.json`。這個檔是一份正常的設計檔（`docs/spec/shoe-file.md`），
技術驗證二、七與之後的階段 1a 都拿它當範例。

執行：uv run --group spikes python -m spikes.s2_last_charts.example
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np

from spikes.common.charts import load
from spikes.common.design import LastSpace, unit

HERE = Path(__file__).parent
ROOT = HERE.parent.parent
LAST = ROOT / 'data' / 'lasts' / 'demo-a'


def smooth_loop(corners: list[tuple[float, float]], tension: float = 0.28) -> list[tuple[float, float]]:
    """一圈圓滑的封閉曲線上，每個點「往下一個點出發」的控制桿：方向是前一個點指向下一個點。"""
    points = np.array(corners)
    return [
        tuple(float(v) for v in tension * (points[(i + 1) % len(points)] - points[i - 1]))
        for i in range(len(points))
    ]


def build() -> dict[str, Any]:
    _, _, charts = load(LAST)
    space = LastSpace(charts)
    points: dict[str, Any] = {}
    edges: dict[str, Any] = {}

    def on_line(name: str, line: str, t: float) -> None:
        points[name] = {'on': line, 't': t}

    def on_chart(name: str, side: str, x: float, y: float) -> None:
        points[name] = {'on': side, 'at': [x, y]}

    def curve(
        name: str, side: str, start: str, end: str, h1: tuple[float, float], h2: tuple[float, float]
    ) -> None:
        edges[name] = {'on': side, 'from': start, 'to': end, 'h1': list(h1), 'h2': list(h2)}

    def along(name: str, line: str, start: str, end: str) -> None:
        edges[name] = {'on': line, 'from': start, 'to': end}

    def across(line: str, t: float, arriving: tuple[float, float], length: float) -> tuple[float, float]:
        """外側的線走到中線上之後，內側那一邊「順著走下去」的控制桿。"""
        direction = space.crossing(line, t, 'lateral', np.array(arriving))['direction']
        return tuple(float(v) for v in unit(direction) * length)

    on_line('p_toe', 'front-center', 0.0)
    on_line('p_heel', 'back-center', 0.0)

    # 鞋頭片：從外側楦底線往上，跨過前中線，到內側楦底線
    on_line('p_capl', 'feather-lateral', 0.20)
    on_line('p_capc', 'front-center', 0.24)
    on_line('p_capm', 'feather-medial', 0.16)
    arrive = (3.2, 12.6)
    curve('e_capl', 'lateral', 'p_capl', 'p_capc', (-3.0, 14.0), (-arrive[0], -arrive[1]))
    curve('e_capm', 'medial', 'p_capc', 'p_capm', across('front-center', 0.24, arrive, 13.0), (-3.0, 14.0))
    along('e_fltoe', 'feather-lateral', 'p_toe', 'p_capl')
    along('e_fmtoe', 'feather-medial', 'p_toe', 'p_capm')

    # 後跟片：從外側楦底線往上，跨過後中線，到內側楦底線
    on_line('p_cntl', 'feather-lateral', 0.80)
    on_line('p_cntc', 'back-center', 0.55)
    on_line('p_cntm', 'feather-medial', 0.78)
    arrive = (-14.0, 2.0)
    curve('e_cntl', 'lateral', 'p_cntl', 'p_cntc', (4.0, 16.0), (-arrive[0], -arrive[1]))
    curve('e_cntm', 'medial', 'p_cntc', 'p_cntm', across('back-center', 0.55, arrive, 14.0), (4.0, 16.0))
    along('e_flheel', 'feather-lateral', 'p_cntl', 'p_heel')
    along('e_fmheel', 'feather-medial', 'p_cntm', 'p_heel')

    # 鞋口線與鞋眼片的邊，兩側各一條，在後中線與前中線上相接
    on_line('p_colb', 'back-center', 0.86)
    on_line('p_throat', 'front-center', 0.46)
    for side, tag in (('lateral', 'l'), ('medial', 'm')):
        on_chart(f'p_col1{tag}', side, 50.0, 52.0)
        on_chart(f'p_col2{tag}', side, 104.0, 70.0)
        on_chart(f'p_eye{tag}', side, 176.0, 52.0)
    # 外側：從後中線出發往前
    leave_back = (18.0, -9.0)
    curve('e_col1l', 'lateral', 'p_colb', 'p_col1l', leave_back, (-18.0, 0.0))
    curve('e_col2l', 'lateral', 'p_col1l', 'p_col2l', (18.0, 0.0), (-14.0, -10.0))
    curve('e_eye1l', 'lateral', 'p_col2l', 'p_eyel', (24.0, -6.0), (-24.0, 6.0))
    arrive_front = (2.0, 9.0)
    curve('e_eye2l', 'lateral', 'p_eyel', 'p_throat', (8.0, -2.0), (-arrive_front[0], -arrive_front[1]))
    # 內側：同樣的線，在兩條中線上順著外側接過去
    back_in = across('back-center', 0.86, (-leave_back[0], -leave_back[1]), float(np.hypot(*leave_back)))
    curve('e_col1m', 'medial', 'p_colb', 'p_col1m', back_in, (-18.0, 0.0))
    curve('e_col2m', 'medial', 'p_col1m', 'p_col2m', (18.0, 0.0), (-14.0, -10.0))
    curve('e_eye1m', 'medial', 'p_col2m', 'p_eyem', (24.0, -6.0), (-24.0, 6.0))
    front_out = across('front-center', 0.46, arrive_front, float(np.hypot(*arrive_front)))
    curve('e_eye2m', 'medial', 'p_eyem', 'p_throat', (8.0, -2.0), (front_out[0], front_out[1]))

    # 鞋身與鞋面的接縫，兩側各一條
    on_line('p_ql', 'feather-lateral', 0.46)
    on_line('p_qm', 'feather-medial', 0.44)
    curve('e_seaml', 'lateral', 'p_ql', 'p_eyel', (2.0, 16.0), (-4.0, -14.0))
    curve('e_seamm', 'medial', 'p_qm', 'p_eyem', (2.0, 16.0), (-4.0, -14.0))
    along('e_flmid', 'feather-lateral', 'p_capl', 'p_ql')
    along('e_fmmid', 'feather-medial', 'p_capm', 'p_qm')
    along('e_flquarter', 'feather-lateral', 'p_ql', 'p_cntl')
    along('e_fmquarter', 'feather-medial', 'p_qm', 'p_cntm')
    along('e_bcquarter', 'back-center', 'p_cntc', 'p_colb')
    along('e_fcvamp', 'front-center', 'p_capc', 'p_throat')

    # 外側的飾片：一圈圓滑的封閉曲線
    corners = [(72.0, 24.0), (128.0, 13.0), (138.0, 38.0), (84.0, 46.0)]
    out = smooth_loop(corners)
    for index, (x, y) in enumerate(corners):
        on_chart(f'p_o{index + 1}', 'lateral', x, y)
    for index in range(4):
        following = (index + 1) % 4
        edges[f'e_o{index + 1}'] = {
            'on': 'lateral',
            'from': f'p_o{index + 1}',
            'to': f'p_o{following + 1}',
            'h1': list(out[index]),
            'h2': [-out[following][0], -out[following][1]],
            'group': 'g_side',
        }

    def loop(*segments: tuple[str, int]) -> list[dict[str, Any]]:
        return [{'edge': edge, 'dir': direction} for edge, direction in segments]

    parts = {
        'part_toecap': {
            'code': 'UP-005',
            'name': '鞋頭片',
            'label': '1',
            'layer': 2,
            'boundary': loop(('e_capl', 1), ('e_capm', 1), ('e_fmtoe', -1), ('e_fltoe', 1)),
        },
        'part_vamp': {
            'code': 'UP-001',
            'name': '鞋面',
            'label': '2',
            'layer': 1,
            'boundary': loop(
                ('e_capl', 1),
                ('e_capm', 1),
                ('e_fmmid', 1),
                ('e_seamm', 1),
                ('e_eye2m', 1),
                ('e_eye2l', -1),
                ('e_seaml', -1),
                ('e_flmid', -1),
            ),
        },
        'part_quarter': {
            'code': 'UP-004',
            'name': '外側鞋身',
            'label': '3',
            'layer': 1,
            'boundary': loop(
                ('e_seaml', 1),
                ('e_eye1l', -1),
                ('e_col2l', -1),
                ('e_col1l', -1),
                ('e_bcquarter', -1),
                ('e_cntl', -1),
                ('e_flquarter', -1),
            ),
        },
        'part_quarterm': {
            'code': 'UP-003',
            'name': '內側鞋身',
            'label': '4',
            'layer': 1,
            'boundary': loop(
                ('e_seamm', 1),
                ('e_eye1m', -1),
                ('e_col2m', -1),
                ('e_col1m', -1),
                ('e_bcquarter', -1),
                ('e_cntm', 1),
                ('e_fmquarter', -1),
            ),
        },
        'part_counter': {
            'code': 'UP-011',
            'name': '後跟片',
            'label': '5',
            'layer': 2,
            'boundary': loop(('e_cntl', 1), ('e_cntm', 1), ('e_fmheel', 1), ('e_flheel', -1)),
        },
        'part_overlay': {
            'code': 'UP-008',
            'name': '側邊飾片',
            'label': '6',
            'layer': 3,
            'group': 'g_side',
            'boundary': loop(('e_o1', 1), ('e_o2', 1), ('e_o3', 1), ('e_o4', 1)),
        },
    }

    def rounded(value: Any) -> Any:
        if isinstance(value, float):
            return round(value, 3) + 0.0
        if isinstance(value, list):
            return [rounded(v) for v in value]
        if isinstance(value, dict):
            return {key: rounded(v) for key, v in value.items()}
        return value

    last = json.loads((LAST / 'last.json').read_text(encoding='utf-8'))
    return {
        'format': 'shoemaker.shoe',
        'version': 0,
        'id': 'shoe_demoa1',
        'revision': 1,
        'name': '範例：畫在示範鞋楦 A 上的鞋面分片',
        'brief': {'category': 'road-running', 'season': {'year': 2027, 'half': 'SS'}},
        'last': {
            'id': last['id'],
            'hash': 'sha256:' + hashlib.sha256((LAST / 'last.json').read_bytes()).hexdigest(),
        },
        'catalog': {'version': '0.2.0'},
        'points': rounded(dict(sorted(points.items()))),
        'edges': rounded(dict(sorted(edges.items()))),
        'parts': dict(sorted(parts.items())),
        'groups': {'g_side': {'name': '側邊飾片'}},
        'colorways': {
            'cw_a': {
                'name': 'A',
                'assign': {
                    'part_counter': {'material': 'm_synth', 'color': '#2b2b2b'},
                    'part_overlay': {'material': 'm_tpu', 'color': '#c8402a'},
                    'part_quarter': {'material': 'm_mesh', 'color': '#e8e8e8'},
                    'part_quarterm': {'material': 'm_mesh', 'color': '#e8e8e8'},
                    'part_toecap': {'material': 'm_synth', 'color': '#2b2b2b'},
                    'part_vamp': {'material': 'm_mesh', 'color': '#e8e8e8'},
                },
            }
        },
        'materials': {
            'm_mesh': {'class': 'mesh', 'name': '工程網布'},
            'm_synth': {'class': 'synthetic-leather', 'name': '合成皮 1.2 mm'},
            'm_tpu': {'class': 'tpu-film', 'name': 'TPU 薄膜 0.5 mm'},
        },
    }


def main() -> None:
    target = HERE / 'example.shoe.json'
    target.write_text(json.dumps(build(), ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'寫好了 {target.relative_to(ROOT)}')


if __name__ == '__main__':
    main()
