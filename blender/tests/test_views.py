"""鏡位：眼睛在對的那一邊，畫面是正的，整隻鞋拍得進去而且不留太多空。"""

import itertools

import numpy as np
import pytest

from shoemaker_blender.views import LENS, MARGIN, VIEWS, View, direction, frame, place, project

FEET = ('right', 'left')
BY_NAME = {view.name: view for view in VIEWS}


def test_the_views_on_offer() -> None:
    assert [view.name for view in VIEWS] == ['hero', 'lateral', 'medial', 'top', 'heel']
    assert len({view.zh for view in VIEWS}) == len(VIEWS)
    assert VIEWS[0].name == 'hero'  # 第一個是打開 Blender 檔時看到的鏡位


@pytest.mark.parametrize(('view', 'foot'), list(itertools.product(VIEWS, FEET)))
def test_direction_is_a_unit_vector_and_the_picture_is_upright(view: View, foot: str) -> None:
    toward = direction(view, foot)
    assert np.linalg.norm(toward) == pytest.approx(1)
    assert toward[2] == pytest.approx(np.sin(np.radians(view.elevation)))
    right, up, ahead = frame(toward, foot)
    basis = np.array([right, up, ahead])
    assert np.allclose(basis @ basis.T, np.eye(3), atol=1e-12)
    assert np.allclose(np.cross(right, up), ahead, atol=1e-12)
    assert np.allclose(ahead, toward)
    if view.elevation < 89:
        assert right[2] == pytest.approx(0)  # 地平線是平的
        assert up[2] > 0


def test_the_eye_is_on_the_outside_of_each_foot() -> None:
    """右腳的外側是 -Y，左腳的是 +Y。"""
    assert direction(BY_NAME['lateral'], 'right')[1] < -0.9
    assert direction(BY_NAME['lateral'], 'left')[1] > 0.9
    assert direction(BY_NAME['medial'], 'right')[1] > 0.9
    assert direction(BY_NAME['medial'], 'left')[1] < -0.9
    for foot in FEET:
        assert direction(BY_NAME['hero'], foot)[0] > 0.3  # 偏鞋頭
        assert direction(BY_NAME['heel'], foot)[0] < -0.9  # 從後面
        assert direction(BY_NAME['top'], foot)[2] == pytest.approx(1)
    assert direction(BY_NAME['hero'], 'right')[1] < 0 < direction(BY_NAME['hero'], 'left')[1]


def test_which_way_the_toe_points_in_the_picture() -> None:
    """從外側看右腳，鞋頭朝右；左腳是它的鏡像，朝左。俯視時鞋頭橫著、內側朝上。"""
    toe = np.array([1.0, 0.0, 0.0])
    for name in ('lateral', 'top'):
        assert frame(direction(BY_NAME[name], 'right'), 'right')[0] @ toe == pytest.approx(1)
        assert frame(direction(BY_NAME[name], 'left'), 'left')[0] @ toe == pytest.approx(-1)
    assert frame(direction(BY_NAME['medial'], 'right'), 'right')[0] @ toe == pytest.approx(-1)
    assert frame(direction(BY_NAME['top'], 'right'), 'right')[1] @ [0, 1, 0] == pytest.approx(1)
    assert frame(direction(BY_NAME['top'], 'left'), 'left')[1] @ [0, -1, 0] == pytest.approx(1)


def _shoe_like(seed: int) -> np.ndarray:
    """一堆散在鞋子那麼大的盒子裡的點（公尺）。"""
    random = np.random.default_rng(seed)
    return random.uniform([-0.01, -0.055, -0.02], [0.29, 0.058, 0.11], size=(200, 3))


@pytest.mark.parametrize(('view', 'foot', 'aspect'), list(itertools.product(VIEWS, FEET, (1.6, 1.0, 0.625))))
def test_everything_is_in_the_picture_with_the_margin(view: View, foot: str, aspect: float) -> None:
    points, toward = _shoe_like(7), direction(view, foot)
    eye = place(points, toward, foot, aspect=aspect)
    assert np.all((eye - points) @ toward > 0)  # 每個點都在相機前面
    seen = np.abs(project(points, eye, toward, foot, aspect=aspect))
    assert seen.max() <= 1 / MARGIN + 1e-9
    assert seen.max() == pytest.approx(1 / MARGIN, abs=1e-9)  # 貼著留的邊，沒有多退


def test_a_wide_thing_fills_the_width_and_a_tall_thing_the_height() -> None:
    toward = direction(BY_NAME['lateral'], 'right')
    wide = np.array([[0.0, 0, 0], [0.3, 0, 0], [0.15, 0, 0.01]])
    tall = np.array([[0.0, 0, 0], [0.01, 0, 0], [0.0, 0, 0.3]])
    for points, axis in ((wide, 0), (tall, 1)):
        eye = place(points, toward, 'right', aspect=1.6)
        seen = np.abs(project(points, eye, toward, 'right', aspect=1.6)).max(axis=0)
        assert seen[axis] == pytest.approx(1 / MARGIN, abs=1e-9)
        assert seen[1 - axis] < 0.5


def test_the_thing_is_centred() -> None:
    points, toward = _shoe_like(3), direction(BY_NAME['top'], 'right')
    eye = place(points, toward, 'right', aspect=1.6)
    right, up, _ = frame(toward, 'right')
    for axis in (right, up):
        assert eye @ axis == pytest.approx((points @ axis).max() / 2 + (points @ axis).min() / 2)


def test_a_longer_lens_stands_further_back() -> None:
    points, toward = _shoe_like(5), direction(BY_NAME['hero'], 'right')
    near = place(points, toward, 'right', aspect=1.6, lens=LENS)
    far = place(points, toward, 'right', aspect=1.6, lens=2 * LENS)
    assert far @ toward > 1.8 * (near @ toward)
    assert np.abs(project(points, far, toward, 'right', aspect=1.6, lens=2 * LENS)).max() == pytest.approx(
        1 / MARGIN
    )


def test_more_margin_stands_further_back() -> None:
    points, toward = _shoe_like(5), direction(BY_NAME['hero'], 'right')
    snug = place(points, toward, 'right', aspect=1.6, margin=1.0)
    roomy = place(points, toward, 'right', aspect=1.6, margin=1.5)
    assert roomy @ toward > snug @ toward
    assert np.abs(project(points, snug, toward, 'right', aspect=1.6)).max() == pytest.approx(1.0)
