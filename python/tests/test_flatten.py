"""攤平與誤差報告：用有解析解的形狀檢查。

這些形狀來自技術驗證三（``spikes/s3_flatten_check/``），那裡用它們決定了要採用哪一種攤平；
搬成測試之後，攤平的程式被改壞、或誤差報告少算了，每次檢查都會被擋下。

- 平面、圓柱、圓錐攤得平：攤平後每條邊的長度不變，位置和手算的展開圖一致。
  圓柱與圓錐的格子沿著直紋切，相鄰兩條直紋之間是一片平的四邊形，所以折面本身就攤得平，
  答案是精確的（不是「格子夠密才接近」）。
- 球面攤不平：誤差一定有，而且落在算得出來的範圍裡。
- 誤差報告：把平面拉長、球冠照等距方位投影攤開，報告的數字要等於手算的。
"""

import hashlib
import math
import os
import subprocess
import sys

import numpy as np
import pytest
from scipy.spatial import Delaunay

from shoemaker.errors import CodedError
from shoemaker.flatten import SETTLED, conformal, distortion, flatten, length_change
from shoemaker.mesh import Floats, Ints, boundary_loops, triangle_areas, unique_edges, weld

ZERO_STRAIN = 1e-9
"""攤得平的形狀，邊長的相對變化要小於這個數字。實測是 1e-13 上下，留了很大的餘裕給不同的機器。"""

ZERO_POSITION = 1e-7
"""攤得平的形狀，位置和手算的展開圖最多差這麼多公釐。實測是 1e-11 上下。"""


# ── 形狀 ──────────────────────────────────────────────────────────────────────


def _grid(columns: int, rows: int) -> tuple[Floats, Ints]:
    """參數平面上的格子（兩個方向都是 0 到 1），每格切成兩個逆時針的三角形。"""
    u, v = np.meshgrid(np.linspace(0, 1, columns + 1), np.linspace(0, 1, rows + 1), indexing='ij')
    index = np.arange((columns + 1) * (rows + 1), dtype=np.int64).reshape(columns + 1, rows + 1)
    a, b, c, d = index[:-1, :-1], index[1:, :-1], index[1:, 1:], index[:-1, 1:]
    triangles = np.concatenate(
        [np.stack([a, b, c], -1).reshape(-1, 3), np.stack([a, c, d], -1).reshape(-1, 3)]
    )
    return np.stack([u.ravel(), v.ravel()], axis=1), triangles


COLUMNS, ROWS = 16, 12


def _tilted_plane() -> tuple[Floats, Ints, Floats]:
    """斜放在空間裡的一片平面，格子裡面的點故意挪動過，三角形大小不一。"""
    uv, triangles = _grid(COLUMNS, ROWS)
    flat = uv * [120.0, 80.0]
    inner = ((uv > 0) & (uv < 1)).all(axis=1)
    moved = np.random.default_rng(7).uniform(-0.3, 0.3, (int(inner.sum()), 2))
    flat[inner] += moved * [120.0 / COLUMNS, 80.0 / ROWS]
    axis = np.array([1.0, 2.0, 3.0]) / math.sqrt(14.0)
    cross = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    rotation = np.eye(3) + math.sin(0.7) * cross + (1 - math.cos(0.7)) * cross @ cross
    vertices = np.column_stack([flat, np.zeros(len(flat))]) @ rotation.T + [5.0, -3.0, 11.0]
    return vertices, triangles, flat


def _cylinder() -> tuple[Floats, Ints, Floats]:
    """半徑 40、高 100 的半圈圓柱。展開圖的橫向是一格一格的弦長，不是弧長。"""
    uv, triangles = _grid(COLUMNS, ROWS)
    radius, height = 40.0, 100.0
    angle = uv[:, 0] * math.pi
    vertices = np.stack([radius * np.cos(angle), radius * np.sin(angle), uv[:, 1] * height], axis=1)
    chord = 2 * radius * math.sin(math.pi / COLUMNS / 2)
    return vertices, triangles, np.stack([uv[:, 0] * COLUMNS * chord, uv[:, 1] * height], axis=1)


def _cone() -> tuple[Floats, Ints, Floats]:
    """半頂角 25 度的圓錐，斜高 60 到 160，繞 200 度。展開圖是一片扇形。"""
    uv, triangles = _grid(COLUMNS, ROWS)
    half_angle, turn = math.radians(25), math.radians(200)
    slant = 60 + 100 * uv[:, 1]
    around = uv[:, 0] * turn
    vertices = np.stack(
        [
            slant * math.sin(half_angle) * np.cos(around),
            slant * math.sin(half_angle) * np.sin(around),
            slant * math.cos(half_angle),
        ],
        axis=1,
    )
    # 相鄰兩條直紋在展開圖上的夾角，就是它們在空間裡的夾角
    between = math.acos(math.sin(half_angle) ** 2 * math.cos(turn / COLUMNS) + math.cos(half_angle) ** 2)
    fan = uv[:, 0] * COLUMNS * between
    return vertices, triangles, np.stack([slant * np.cos(fan), -slant * np.sin(fan)], axis=1)


CAP_RADIUS = 50.0
CAP_ANGLE = math.pi / 3


def _cap(rings: int = 10) -> tuple[Floats, Ints, Floats]:
    """半徑 50 的球冠，從頂點往下 60 度。第三個回傳值是等距方位投影（經線不變長的攤法）。"""
    disc = [(0.0, 0.0)]
    for ring in range(1, rings + 1):
        for step in range(6 * ring):
            around = 2 * math.pi * step / (6 * ring)
            disc.append((ring / rings * math.cos(around), ring / rings * math.sin(around)))
    points = np.array(disc)
    triangles = np.asarray(Delaunay(points).simplices, dtype=np.int64)
    clockwise = triangle_areas(points, triangles) < 0
    triangles[clockwise] = triangles[clockwise][:, ::-1]
    polar = np.linalg.norm(points, axis=1) * CAP_ANGLE
    around_axis = np.arctan2(points[:, 1], points[:, 0])
    direction = np.stack([np.cos(around_axis), np.sin(around_axis)], axis=1)
    vertices = CAP_RADIUS * np.column_stack([np.sin(polar)[:, None] * direction, np.cos(polar)])
    return vertices, triangles, CAP_RADIUS * polar[:, None] * direction


def _far_pins(vertices: Floats, triangles: Ints) -> tuple[int, int]:
    """外圍上離得最遠的兩個頂點。"""
    loop = np.array(boundary_loops(triangles)[0])
    apart = np.linalg.norm(vertices[loop][:, None] - vertices[loop][None], axis=2)
    first, second = np.unravel_index(int(np.argmax(apart)), apart.shape)
    return int(loop[first]), int(loop[second])


def _misfit(positions: Floats, expected: Floats) -> float:
    """整片旋轉、平移到最接近 ``expected`` 之後，最遠的一個點還差多少（不准鏡射）。"""
    a = positions - positions.mean(axis=0)
    b = expected - expected.mean(axis=0)
    angle = math.atan2(float((a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]).sum()), float((a * b).sum()))
    cos, sin = math.cos(angle), math.sin(angle)
    return float(np.linalg.norm(a @ np.array([[cos, sin], [-sin, cos]]) - b, axis=1).max())


def _code(error: pytest.ExceptionInfo[CodedError]) -> str:
    return error.value.code


SHAPES = {'斜放的平面': _tilted_plane, '圓柱': _cylinder, '圓錐': _cone}


# ── 攤得平的形狀：零誤差 ──────────────────────────────────────────────────────


@pytest.mark.parametrize('name', list(SHAPES))
def test_developable_surfaces_flatten_without_error(name: str) -> None:
    vertices, triangles, expected = SHAPES[name]()
    assert (triangle_areas(expected, triangles) > 0).all()  # 手算的展開圖沒有翻面

    result = flatten(vertices, triangles, _far_pins(vertices, triangles))
    report = distortion(vertices, triangles, result.positions)
    summary = report.summary()

    assert result.converged
    assert summary.edge_strain_max < ZERO_STRAIN
    assert abs(summary.area_total_ratio - 1) < ZERO_STRAIN
    assert abs(summary.stretch_max - 1) < ZERO_STRAIN
    assert abs(summary.stretch_min - 1) < ZERO_STRAIN
    assert summary.flipped == 0
    assert _misfit(result.positions, expected) < ZERO_POSITION


@pytest.mark.parametrize('name', ['圓柱', '圓錐'])
def test_conformal_start_alone_does_not_keep_lengths(name: str) -> None:
    """為什麼不直接用保角攤平：在這種粗的格子上它連攤得平的形狀都會差到兩三成。

    「盡量剛性」從同一個起點出發，把長度修回來；這個測試釘住的是「修正那一步真的有做事」。
    """
    vertices, triangles, expected = SHAPES[name]()
    pins = _far_pins(vertices, triangles)
    start = conformal(vertices, triangles, pins)
    assert distortion(vertices, triangles, start).summary().edge_strain_max > 0.1
    assert _misfit(flatten(vertices, triangles, pins).positions, expected) < ZERO_POSITION


def test_result_does_not_depend_on_which_vertices_are_pinned() -> None:
    vertices, triangles, expected = _cone()
    for pins in ((0, len(vertices) - 1), (5, 40), _far_pins(vertices, triangles)):
        assert _misfit(flatten(vertices, triangles, pins).positions, expected) < ZERO_POSITION


def test_outline_keeps_its_length_on_a_developable_surface() -> None:
    vertices, triangles, _ = _cylinder()
    (outline,) = boundary_loops(triangles)
    result = flatten(vertices, triangles, _far_pins(vertices, triangles))
    change = length_change(vertices, result.positions, outline, closed=True)
    chord = 2 * 40.0 * math.sin(math.pi / COLUMNS / 2)
    assert change.before == pytest.approx(2 * (COLUMNS * chord + 100.0), abs=1e-9)
    assert abs(change.difference) < 1e-7
    # 不接回起點就少掉最後一段
    assert length_change(vertices, result.positions, outline).before < change.before


# ── 攤不平的形狀：誤差在已知的範圍裡 ──────────────────────────────────────────


def test_sphere_cap_error_is_within_the_range_geometry_allows() -> None:
    """球冠一定攤不平，最大的伸縮量有算得出來的上下限。

    下限：任何攤法只要每個方向的伸縮都不超過 ε，邊緣那一圈在平面上就得圍住半徑 (1−ε)·Rθ 的圓，
    而它自己最長只有 (1+ε)·2πR·sin θ，所以 ε ≥ (θ − sin θ) / (θ + sin θ)，60 度的球冠是 9.5%。
    上限：經線不變長的攤法（等距方位投影）把誤差全堆在邊緣那一圈，是 θ / sin θ − 1 = 20.9%；
    把誤差攤開的做法應該比它好。
    """
    vertices, triangles, _ = _cap()
    result = flatten(vertices, triangles, _far_pins(vertices, triangles))
    summary = distortion(vertices, triangles, result.positions).summary()
    worst = max(summary.stretch_max - 1, 1 - summary.stretch_min)

    lowest = (CAP_ANGLE - math.sin(CAP_ANGLE)) / (CAP_ANGLE + math.sin(CAP_ANGLE))
    highest = CAP_ANGLE / math.sin(CAP_ANGLE) - 1
    assert result.converged
    assert lowest < worst < highest
    assert summary.flipped == 0
    # 實測是 15.2%；釘住它，攤平的做法被換掉時會有人注意到
    assert worst == pytest.approx(0.152, abs=0.003)
    assert summary.edge_strain_max == pytest.approx(0.152, abs=0.003)
    # 「盡量剛性」守住的是長度，整片的面積因此幾乎不變；保角攤平會縮掉四分之一
    assert summary.area_total_ratio == pytest.approx(1.0, abs=0.01)
    start = conformal(vertices, triangles, _far_pins(vertices, triangles))
    assert distortion(vertices, triangles, start).summary().area_total_ratio < 0.8


def test_flatten_reports_when_it_ran_out_of_rounds() -> None:
    vertices, triangles, _ = _cap(6)
    pins = _far_pins(vertices, triangles)
    cut_short = flatten(vertices, triangles, pins, max_iterations=3)
    finished = flatten(vertices, triangles, pins)
    assert (cut_short.iterations, cut_short.converged) == (3, False)
    assert cut_short.moved > SETTLED >= finished.moved
    assert finished.converged
    assert 3 < finished.iterations < 100
    assert finished.energy < cut_short.energy


def _bent_strip() -> tuple[Floats, Ints]:
    """繞在球面上的一條細長的帶子：半徑 50，寬 4，沿著緯度 40 度的圈走 300 度。像鞋口片、鞋眼片。"""
    uv, triangles = _grid(120, 2)
    around, polar = math.radians(300) * uv[:, 0], math.radians(50) + 4 / 50 * uv[:, 1]
    ring = np.stack([np.sin(polar) * np.cos(around), np.sin(polar) * np.sin(around), np.cos(polar)], axis=1)
    return 50 * ring, triangles


def test_long_thin_piece_runs_until_it_stops_moving() -> None:
    """細長的一片慢慢彎過去時能量幾乎不變。回報穩定，就要是真的不再移動。"""
    vertices, triangles = _bent_strip()
    pins = _far_pins(vertices, triangles)
    result = flatten(vertices, triangles, pins)
    assert result.converged
    assert result.moved <= SETTLED
    assert result.iterations < 20
    # 再多走五輪，一動也不動
    further = flatten(vertices, triangles, pins, tolerance=0.0, max_iterations=result.iterations + 5)
    assert np.abs(further.positions - result.positions).max() < 1e-7
    # 從別的起點（釘住別的點）也走到同一個地方
    elsewhere = flatten(vertices, triangles, (0, 50))
    assert elsewhere.converged
    assert _misfit(elsewhere.positions, result.positions) < 1e-6


def test_result_is_a_lowest_point_of_the_energy() -> None:
    """不靠程式自己回報的數字：把穩定後的每個頂點各往四個方向推一點，能量都只會變高。

    能量在這裡用定義重算：每個三角形的變形矩陣離最接近的旋轉多遠，照面積加權。
    """
    vertices, triangles, _ = _cap(4)
    positions = flatten(vertices, triangles, _far_pins(vertices, triangles)).positions

    def energy(flat: Floats) -> float:
        report = distortion(vertices, triangles, flat)
        return float((report.area * ((report.stretch_max - 1) ** 2 + (report.stretch_min - 1) ** 2)).sum())

    lowest = energy(positions)
    for vertex in range(len(positions)):
        for push in ((1e-3, 0), (-1e-3, 0), (0, 1e-3), (0, -1e-3)):
            moved = positions.copy()
            moved[vertex] += push
            assert energy(moved) > lowest


# ── 誤差報告的數字 ────────────────────────────────────────────────────────────


def test_report_matches_a_stretch_worked_out_by_hand() -> None:
    """平面往 x 拉長 5%、往 y 縮短 3%：每個數字都手算得出來。"""
    vertices, triangles, flat = _tilted_plane()
    stretched = flat * [1.05, 0.97]
    report = distortion(vertices, triangles, stretched)

    assert np.abs(report.stretch_max - 1.05).max() < 1e-12
    assert np.abs(report.stretch_min - 0.97).max() < 1e-12
    assert np.abs(report.area_ratio - 1.05 * 0.97).max() < 1e-12
    assert report.area.sum() == pytest.approx(120.0 * 80.0, rel=1e-12)
    assert report.flipped == 0

    ends = unique_edges(triangles)
    before = np.linalg.norm(flat[ends[:, 0]] - flat[ends[:, 1]], axis=1)
    after = np.linalg.norm(stretched[ends[:, 0]] - stretched[ends[:, 1]], axis=1)
    assert np.abs(report.edge_ratio - after / before).max() < 1e-12

    summary = report.summary()
    assert summary.edges == len(ends)
    assert summary.stretch_max == pytest.approx(1.05, abs=1e-12)
    assert summary.stretch_min == pytest.approx(0.97, abs=1e-12)
    assert summary.area_total_ratio == pytest.approx(1.0185, abs=1e-12)
    assert summary.angle_distortion_max == pytest.approx(1.05 / 0.97, abs=1e-12)
    assert summary.edge_strain_max == pytest.approx(0.05, abs=1e-3)  # 最偏的邊幾乎沿著 x


def test_report_matches_the_known_projection_of_a_sphere_cap() -> None:
    """等距方位投影：經線方向不變（伸縮 1），緯線方向在邊緣拉長到 θ / sin θ。"""
    expected = CAP_ANGLE / math.sin(CAP_ANGLE)
    coarse = distortion(*_cap(6)[:2], _cap(6)[2]).summary()
    fine = distortion(*_cap(12)[:2], _cap(12)[2]).summary()
    assert fine.flipped == 0
    assert abs(fine.stretch_max - expected) < 5e-4
    # 折面和球面的差隨格子變密而縮小
    assert abs(fine.stretch_max - expected) < abs(coarse.stretch_max - expected)
    # 經線方向是折線代替弧線，比 1 略小，不會比 1 大
    assert 0.99 < fine.stretch_min <= 1.0 + 1e-12


def test_report_counts_flipped_triangles() -> None:
    vertices, triangles, flat = _tilted_plane()
    assert distortion(vertices, triangles, flat * [-1.0, 1.0]).flipped == len(triangles)
    folded = flat.copy()
    folded[0] = flat[0] + [30.0, 30.0]  # 把一個角摺進去
    assert 0 < distortion(vertices, triangles, folded).flipped < 4


# ── 不能用的輸入 ──────────────────────────────────────────────────────────────


def _two_triangles() -> tuple[Floats, Ints]:
    vertices = np.array([[0.0, 0, 0], [1.0, 0, 0], [1.0, 1.0, 0], [0.0, 1.0, 0]])
    return vertices, np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int64)


def test_flatten_rejects_pins_it_cannot_use() -> None:
    vertices, triangles = _two_triangles()
    for pins in ((0, 0), (0, 9), (-1, 2)):
        with pytest.raises(CodedError) as error:
            flatten(vertices, triangles, pins)
        assert _code(error) == 'flatten-pins'


def test_flatten_rejects_an_empty_mesh() -> None:
    with pytest.raises(CodedError) as error:
        flatten(np.zeros((3, 3)), np.zeros((0, 3), dtype=np.int64), (0, 1))
    assert _code(error) == 'flatten-empty'


def test_flatten_rejects_a_vertex_nobody_uses() -> None:
    vertices, triangles = _two_triangles()
    with pytest.raises(CodedError) as error:
        flatten(np.vstack([vertices, [[5.0, 5.0, 5.0]]]), triangles, (0, 2))
    assert _code(error) == 'flatten-unused-vertex'
    assert error.value.at == 'vertices[4]'


def test_flatten_rejects_a_triangle_without_area() -> None:
    # 前三個頂點在同一條直線上
    vertices = np.array([[0.0, 0, 0], [1.0, 0, 0], [2.0, 0, 0], [0.0, 1.0, 0]])
    with pytest.raises(CodedError) as error:
        flatten(vertices, np.array([[0, 1, 2], [1, 0, 3]], dtype=np.int64), (0, 3))
    assert _code(error) == 'flatten-degenerate-triangle'
    assert error.value.at == 'triangles[0]'


def test_flatten_says_when_the_equations_cannot_be_solved() -> None:
    """三角形薄到面積算得出來、算式卻已經溢位：要說解不出來，不能交出 NaN 的座標。"""
    vertices = np.array([[0.0, 0, 0], [1.0, 0, 0], [0.5, 1e-160, 0], [0.0, 1.0, 0]])
    with pytest.raises(CodedError) as error:
        flatten(vertices, np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int64), (0, 1))
    assert _code(error) == 'flatten-singular'


def test_flatten_rejects_inconsistent_direction() -> None:
    vertices, triangles = _two_triangles()
    flipped = triangles.copy()
    flipped[1] = flipped[1, ::-1]
    with pytest.raises(CodedError) as error:
        flatten(vertices, flipped, (0, 2))
    assert _code(error) == 'flatten-not-manifold'


def test_flatten_rejects_two_separate_pieces() -> None:
    vertices, triangles = _two_triangles()
    both = np.vstack([vertices, vertices + np.array([10.0, 0, 0])])
    with pytest.raises(CodedError) as error:
        flatten(both, np.vstack([triangles, triangles + 4]), (0, 2))
    assert _code(error) == 'flatten-not-one-piece'


def test_flatten_rejects_a_closed_surface() -> None:
    vertices = np.array([[0.0, 0, 0], [1.0, 0, 0], [0.0, 1.0, 0], [0.0, 0, 1.0]])
    triangles = np.array([[0, 2, 1], [0, 1, 3], [1, 2, 3], [0, 3, 2]], dtype=np.int64)
    with pytest.raises(CodedError) as error:
        flatten(vertices, triangles, (0, 1))
    assert _code(error) == 'flatten-closed'


def test_report_rejects_positions_that_do_not_match_the_mesh() -> None:
    vertices, triangles = _two_triangles()
    with pytest.raises(CodedError) as error:
        distortion(vertices, triangles, np.zeros((3, 2)))
    assert _code(error) == 'flatten-shape'
    with pytest.raises(CodedError) as error:
        length_change(vertices, vertices[:, :2].copy(), [0, 1, 7])
    assert _code(error) == 'flatten-shape'


# ── 結果要能重現 ──────────────────────────────────────────────────────────────

_REPRODUCE = """
import hashlib, math
import numpy as np
from shoemaker.flatten import distortion, flatten
from shoemaker.mesh import boundary_loops, weld

u, v = np.meshgrid(np.linspace(0, 1, 9), np.linspace(0, 1, 7), indexing='ij')
index = np.arange(63).reshape(9, 7)
a, b, c, d = index[:-1, :-1], index[1:, :-1], index[1:, 1:], index[:-1, 1:]
triangles = np.concatenate([np.stack([a, b, c], -1).reshape(-1, 3), np.stack([a, c, d], -1).reshape(-1, 3)])
polar, around = 0.2 + u.ravel(), 1.5 * v.ravel()
grid = 50 * np.stack([np.sin(polar) * np.cos(around), np.sin(polar) * np.sin(around), np.cos(polar)], 1)
soup = grid[triangles.reshape(-1)]
welded = weld(soup, np.arange(len(soup)).reshape(-1, 3), tolerance=1e-6)
loops = boundary_loops(welded.triangles)
flat = flatten(welded.vertices, welded.triangles, (loops[0][0], loops[0][len(loops[0]) // 2]))
report = distortion(welded.vertices, welded.triangles, flat.positions)
digest = hashlib.sha256()
for part in (welded.vertices, welded.triangles, welded.remap, np.array(loops), flat.positions, report.edge_ratio):
    digest.update(np.ascontiguousarray(part).tobytes())
print(digest.hexdigest(), flat.iterations)
"""


def test_same_input_gives_the_same_bytes_in_another_process() -> None:
    """同樣的輸入在別的程序、別的雜湊種子下，輸出逐位元組相同。

    頂點或邊界的順序如果靠集合或字典的走訪順序決定，換一個 ``PYTHONHASHSEED`` 就會變；
    紙版的檔案比對不起來，而且是偶爾才出現的那種錯。
    """
    outputs = set()
    for seed in ('0', '1', '4242'):
        environment = {**os.environ, 'PYTHONHASHSEED': seed}
        done = subprocess.run(
            [sys.executable, '-c', _REPRODUCE], capture_output=True, text=True, check=True, env=environment
        )
        outputs.add(done.stdout.strip())
    assert len(outputs) == 1, outputs
    digest, iterations = outputs.pop().split()
    assert len(digest) == hashlib.sha256().digest_size * 2
    assert int(iterations) > 1


def test_weld_then_flatten_matches_flattening_the_original_mesh() -> None:
    """零件的網格是一堆互不相干的三角形；焊起來再攤平，要和直接攤平原本的網格一樣。"""
    vertices, triangles, expected = _cone()
    soup = vertices[triangles.reshape(-1)]
    welded = weld(soup, np.arange(len(soup), dtype=np.int64).reshape(-1, 3), tolerance=1e-6)
    assert len(welded.vertices) == len(vertices)
    result = flatten(welded.vertices, welded.triangles, _far_pins(welded.vertices, welded.triangles))
    # 焊接後的頂點順序是「第一次出現的先後」，和原本的格子不同；用位置對回去
    back = np.array([int(np.argmin(np.linalg.norm(vertices - point, axis=1))) for point in welded.vertices])
    assert sorted(back.tolist()) == list(range(len(vertices)))
    assert _misfit(result.positions, expected[back]) < ZERO_POSITION
