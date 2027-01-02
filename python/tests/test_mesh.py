"""網格的基本工具：用答案算得出來的小形狀檢查。

每個函式至少有一個「弄壞就會被擋下」的案例：合併要真的比距離、邊界的起點要固定、
體積的正負號要對、封閉檢查要說出是哪條邊。
"""

import numpy as np
import pytest

from shoemaker.errors import CodedError
from shoemaker.mesh import (
    Floats,
    Ints,
    boundary_loops,
    check_triangles,
    check_vertices,
    closed_problems,
    signed_volume,
    triangle_areas,
    unique_edges,
    vertex_normals,
    weld,
)


def _ints(rows: list[list[int]]) -> Ints:
    return np.array(rows, dtype=np.int64).reshape(-1, 3)


def _box(width: float, depth: float, height: float) -> tuple[Floats, Ints]:
    """長方體，12 個三角形，從外面看都是逆時針。"""
    vertices = np.array(
        [[x, y, z] for z in (0.0, height) for y in (0.0, depth) for x in (0.0, width)], dtype=np.float64
    )
    triangles = _ints(
        [
            [0, 2, 3],
            [0, 3, 1],
            [4, 5, 7],
            [4, 7, 6],
            [0, 1, 5],
            [0, 5, 4],
            [2, 6, 7],
            [2, 7, 3],
            [0, 4, 6],
            [0, 6, 2],
            [1, 3, 7],
            [1, 7, 5],
        ]
    )
    return vertices, triangles


def _octahedron() -> tuple[Floats, Ints]:
    vertices = np.array(
        [[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]], dtype=np.float64
    )
    triangles = _ints(
        [[0, 2, 4], [2, 1, 4], [1, 3, 4], [3, 0, 4], [2, 0, 5], [1, 2, 5], [3, 1, 5], [0, 3, 5]]
    )
    return vertices, triangles


def _grid(columns: int, rows: int) -> tuple[Floats, Ints]:
    """平面上的格子，每格切成兩個逆時針的三角形。"""
    x, y = np.meshgrid(np.arange(columns + 1.0), np.arange(rows + 1.0), indexing='ij')
    index = np.arange((columns + 1) * (rows + 1), dtype=np.int64).reshape(columns + 1, rows + 1)
    a, b, c, d = index[:-1, :-1], index[1:, :-1], index[1:, 1:], index[:-1, 1:]
    triangles = np.concatenate(
        [np.stack([a, b, c], -1).reshape(-1, 3), np.stack([a, c, d], -1).reshape(-1, 3)]
    )
    return np.stack([x.ravel(), y.ravel(), np.zeros(x.size)], axis=1), triangles


def _soup(vertices: Floats, triangles: Ints) -> tuple[Floats, Ints]:
    """每個三角形各有自己的三個頂點，互不共用：零件的網格剛算出來時就是這個樣子。"""
    return vertices[triangles.reshape(-1)].copy(), np.arange(triangles.size, dtype=np.int64).reshape(-1, 3)


def _code(error: pytest.ExceptionInfo[CodedError]) -> str:
    return error.value.code


# ── 錯誤的寫法 ────────────────────────────────────────────────────────────────


def test_coded_error_carries_code_place_and_message() -> None:
    error = CodedError('mesh-shape', 'vertices', '頂點要是 n×3 的浮點數陣列')
    assert (error.code, error.at, error.message) == ('mesh-shape', 'vertices', '頂點要是 n×3 的浮點數陣列')
    assert str(error) == 'vertices：頂點要是 n×3 的浮點數陣列［mesh-shape］'
    # 指令列把 ValueError 印成「沒辦法執行：…」；有代號的錯誤要走同一條路
    assert isinstance(error, ValueError)


# ── 輸入的檢查 ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ('vertices', 'code'),
    [
        (np.zeros((3, 4)), 'mesh-shape'),
        (np.zeros(6), 'mesh-shape'),
        (np.zeros((3, 3), dtype=np.int64), 'mesh-shape'),
        (np.array([[0.0, 0.0, 0.0], [np.nan, 0.0, 0.0]]), 'mesh-not-finite'),
        (np.array([[0.0, 0.0, 0.0], [0.0, np.inf, 0.0]]), 'mesh-not-finite'),
    ],
)
def test_vertices_that_cannot_be_used_are_rejected(vertices: Floats, code: str) -> None:
    with pytest.raises(CodedError) as error:
        check_vertices(vertices)
    assert _code(error) == code


def test_bad_vertex_is_located() -> None:
    with pytest.raises(CodedError) as error:
        check_vertices(np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [np.nan, 0.0, 0.0]]), at='鞋楦的頂點')
    assert error.value.at == '鞋楦的頂點[2]'


@pytest.mark.parametrize(
    ('triangles', 'code'),
    [
        (np.zeros((2, 4), dtype=np.int64), 'mesh-shape'),
        (np.zeros((2, 3)), 'mesh-shape'),
        (np.array([[0, 1, 3]], dtype=np.int64), 'mesh-index-out-of-range'),
        (np.array([[0, 1, -1]], dtype=np.int64), 'mesh-index-out-of-range'),
    ],
)
def test_triangles_that_cannot_be_used_are_rejected(triangles: Ints, code: str) -> None:
    with pytest.raises(CodedError) as error:
        check_triangles(triangles, 3)
    assert _code(error) == code


def test_functions_do_not_raise_bare_index_errors() -> None:
    vertices, _ = _box(1, 1, 1)
    outside = _ints([[0, 1, 99]])
    for call in (
        lambda: weld(vertices, outside),
        lambda: signed_volume(vertices, outside),
        lambda: triangle_areas(vertices, outside),
        lambda: vertex_normals(vertices, outside),
    ):
        with pytest.raises(CodedError) as error:
            call()
        assert _code(error) == 'mesh-index-out-of-range'
        assert error.value.at == 'triangles[0]'


# ── 合併重合的頂點 ────────────────────────────────────────────────────────────


def test_weld_joins_a_triangle_soup_back_into_the_grid() -> None:
    vertices, triangles = _grid(4, 3)
    soup, separate = _soup(vertices, triangles)
    # 同一個位置的幾份差在浮點數的最後幾位
    soup += np.random.default_rng(3).uniform(-1e-12, 1e-12, soup.shape)

    welded = weld(soup, separate, tolerance=1e-9)

    assert len(welded.vertices) == len(vertices)
    assert len(welded.triangles) == len(triangles)
    assert closed_problems(welded.triangles) != []  # 一片格子有邊界
    assert len(boundary_loops(welded.triangles)) == 1
    # 原本的每個頂點都對得到合併後的位置
    assert np.abs(welded.vertices[welded.remap] - soup).max() < 1e-9


def test_weld_numbers_vertices_by_first_appearance() -> None:
    vertices = np.array([[5.0, 0, 0], [1.0, 0, 0], [5.0, 0, 0], [3.0, 0, 0], [1.0, 0, 0]])
    welded = weld(vertices, _ints([[0, 1, 3], [2, 4, 3]]))
    assert welded.vertices.tolist() == [[5.0, 0, 0], [1.0, 0, 0], [3.0, 0, 0]]
    assert welded.remap.tolist() == [0, 1, 0, 2, 1]
    assert welded.triangles.tolist() == [[0, 1, 2], [0, 1, 2]]


def test_weld_compares_distance_not_grid_cells() -> None:
    """量化到格子的做法會漏掉剛好落在格線兩側的兩個點；這裡要合併。"""
    step = 1e-6
    vertices = np.array(
        [[0.5 * step - 1e-12, 0, 0], [0.5 * step + 1e-12, 0, 0], [1.0, 0, 0], [0.0, 1.0, 0]], dtype=np.float64
    )
    assert np.rint(vertices[0, 0] / step) != np.rint(vertices[1, 0] / step)  # 量化後在不同的格子
    welded = weld(vertices, _ints([[0, 2, 3], [1, 3, 2]]), tolerance=step)
    assert len(welded.vertices) == 3
    assert welded.remap.tolist() == [0, 0, 1, 2]


def test_weld_merges_chains_and_keeps_the_lowest_numbered_position() -> None:
    vertices = np.array([[0.0, 0, 0], [0.8, 0, 0], [1.6, 0, 0], [10.0, 0, 0], [0.0, 10.0, 0]])
    welded = weld(vertices, _ints([[0, 3, 4], [2, 4, 3]]), tolerance=1.0)
    # 0 和 2 相距 1.6，但都靠近 1，三個算同一個；位置取編號最小的
    assert welded.remap.tolist() == [0, 0, 0, 1, 2]
    assert welded.vertices[0].tolist() == [0.0, 0, 0]


def test_weld_drops_triangles_that_collapse() -> None:
    vertices = np.array([[0.0, 0, 0], [1e-12, 0, 0], [1.0, 0, 0], [0.0, 1.0, 0]])
    welded = weld(vertices, _ints([[0, 1, 2], [0, 2, 3]]))
    assert welded.triangles.tolist() == [[0, 1, 2]]


def test_weld_leaves_the_input_alone() -> None:
    vertices, triangles = _soup(*_grid(2, 2))
    before = vertices.copy(), triangles.copy()
    weld(vertices, triangles)
    assert np.array_equal(vertices, before[0])
    assert np.array_equal(triangles, before[1])


@pytest.mark.parametrize('tolerance', [0.0, -1.0, float('nan'), float('inf')])
def test_weld_needs_a_positive_distance(tolerance: float) -> None:
    vertices, triangles = _grid(1, 1)
    with pytest.raises(CodedError) as error:
        weld(vertices, triangles, tolerance=tolerance)
    assert _code(error) == 'mesh-tolerance'


def test_weld_of_nothing_is_nothing() -> None:
    welded = weld(np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64))
    assert welded.vertices.shape == (0, 3)
    assert welded.triangles.shape == (0, 3)


# ── 邊界 ──────────────────────────────────────────────────────────────────────


def test_boundary_of_a_grid_is_one_loop_in_triangle_direction() -> None:
    vertices, triangles = _grid(3, 2)
    (loop,) = boundary_loops(triangles)
    assert len(loop) == len(set(loop)) == 2 * (3 + 2)
    # 從三角形順序裡第一條邊界邊的起點開始
    assert loop[0] == 0
    # 逆時針的格子，邊界也逆時針繞：圍出來的面積是正的
    ring = vertices[loop][:, :2]
    following = np.roll(ring, -1, axis=0)
    assert (ring[:, 0] * following[:, 1] - ring[:, 1] * following[:, 0]).sum() / 2 == pytest.approx(6.0)


def test_boundary_start_follows_triangle_order_not_vertex_numbers() -> None:
    _, triangles = _grid(3, 2)
    # 同一片格子，三角形換個順序：起點跟著第一條邊界邊走
    (loop,) = boundary_loops(triangles[::-1])
    (original,) = boundary_loops(triangles)
    assert sorted(loop) == sorted(original)
    assert loop[0] != original[0]
    assert boundary_loops(triangles[::-1]) == [loop]


def test_boundary_of_a_sheet_with_a_hole_is_two_loops() -> None:
    vertices, triangles = _grid(3, 3)
    center = vertices[triangles][:, :, :2].mean(axis=1)
    hole = (np.abs(center - 1.5) < 0.5).all(axis=1)
    loops = boundary_loops(triangles[~hole])
    assert sorted(len(loop) for loop in loops) == [4, 12]


def test_closed_mesh_has_no_boundary() -> None:
    assert boundary_loops(_box(2, 3, 4)[1]) == []
    assert boundary_loops(np.zeros((0, 3), dtype=np.int64)) == []


def test_boundary_that_branches_is_rejected() -> None:
    # 兩個三角形只在頂點 0 相接
    with pytest.raises(CodedError) as error:
        boundary_loops(_ints([[0, 1, 2], [0, 3, 4]]))
    assert _code(error) == 'mesh-boundary-branches'
    assert error.value.at == 'vertices[0]'


def test_boundary_with_inconsistent_direction_is_rejected() -> None:
    # 第二個三角形翻了面，共用的邊兩次都是 0 → 1，邊界接不成一圈
    with pytest.raises(CodedError) as error:
        boundary_loops(_ints([[0, 1, 2], [0, 1, 3]]))
    assert _code(error) in {'mesh-boundary-branches', 'mesh-boundary-open'}


# ── 封閉檢查與體積 ────────────────────────────────────────────────────────────


def test_box_is_closed_and_has_the_volume_you_expect() -> None:
    vertices, triangles = _box(2, 3, 4)
    assert closed_problems(triangles) == []
    assert signed_volume(vertices, triangles) == pytest.approx(24.0, abs=1e-12)
    # 原點放哪裡都一樣
    assert signed_volume(vertices + np.array([100.0, -50.0, 7.0]), triangles) == pytest.approx(24.0, abs=1e-9)


def test_volume_is_negative_when_triangles_face_inward() -> None:
    vertices, triangles = _box(2, 3, 4)
    assert signed_volume(vertices, triangles[:, ::-1]) == pytest.approx(-24.0, abs=1e-12)


def test_octahedron_volume() -> None:
    vertices, triangles = _octahedron()
    assert closed_problems(triangles) == []
    assert signed_volume(vertices, triangles) == pytest.approx(4 / 3, abs=1e-12)


def test_a_missing_triangle_is_reported_as_a_hole() -> None:
    _, triangles = _box(2, 3, 4)
    problems = closed_problems(triangles[1:])
    assert len(problems) == 1
    assert '3 條邊沒有對面的三角形' in problems[0]
    assert '第一條是頂點' in problems[0]


def test_a_flipped_triangle_is_reported() -> None:
    _, triangles = _box(2, 3, 4)
    flipped = triangles.copy()
    flipped[0] = flipped[0, ::-1]
    problems = closed_problems(flipped)
    assert any('重複使用' in problem for problem in problems)


def test_an_empty_mesh_is_not_closed() -> None:
    assert closed_problems(np.zeros((0, 3), dtype=np.int64)) == ['沒有任何三角形']


def test_volume_needs_3d_vertices() -> None:
    with pytest.raises(CodedError) as error:
        signed_volume(np.zeros((3, 2)), _ints([[0, 1, 2]]))
    assert _code(error) == 'mesh-shape'


# ── 面積、邊、法線 ────────────────────────────────────────────────────────────


def test_areas_are_signed_in_the_plane_and_positive_in_space() -> None:
    flat = np.array([[0.0, 0.0], [4.0, 0.0], [0.0, 3.0]])
    assert triangle_areas(flat, _ints([[0, 1, 2], [0, 2, 1]])).tolist() == [6.0, -6.0]
    space = np.column_stack([flat, [5.0, 5.0, 5.0]])
    assert triangle_areas(space, _ints([[0, 1, 2], [0, 2, 1]])).tolist() == [6.0, 6.0]


def test_edges_are_listed_once_in_order() -> None:
    assert unique_edges(_ints([[2, 1, 0], [1, 2, 3]])).tolist() == [[0, 1], [0, 2], [1, 2], [1, 3], [2, 3]]


def test_normals_point_out_of_a_solid_that_faces_outward() -> None:
    vertices, triangles = _octahedron()
    normals = vertex_normals(vertices, triangles)
    assert np.abs(normals - vertices).max() < 1e-12  # 正八面體的頂點方向就是法線方向
    assert np.abs(vertex_normals(vertices, triangles[:, ::-1]) + vertices).max() < 1e-12


def test_normals_are_weighted_by_area() -> None:
    # 頂點 0 旁邊一大一小兩個互相垂直的三角形：法線偏向大的那一個
    vertices = np.array([[0.0, 0, 0], [1.0, 0, 0], [0.0, 10.0, 0], [0.0, 0, 1.0]])
    normals = vertex_normals(vertices, _ints([[0, 1, 2], [0, 3, 1]]))
    assert normals[0] == pytest.approx(np.array([0.0, 1.0, 10.0]) / np.sqrt(101.0))


def test_a_vertex_nobody_uses_has_no_normal() -> None:
    vertices = np.array([[0.0, 0, 0], [1.0, 0, 0], [0.0, 1.0, 0], [9.0, 9.0, 9.0]])
    with pytest.raises(CodedError) as error:
        vertex_normals(vertices, _ints([[0, 1, 2]]))
    assert _code(error) == 'mesh-vertex-unused'
    assert error.value.at == 'vertices[3]'
