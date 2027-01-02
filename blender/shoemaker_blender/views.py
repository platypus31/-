"""從哪裡看：固定的幾個鏡位，以及相機要擺在哪裡才拍得到整隻鞋。

這個模組不載入 Blender，只做向量的算術。座標是鞋楦的座標：X 往鞋頭、Z 往上、Y 往左；
右腳的外側是 -Y，左腳的是 +Y。
"""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

__all__ = ['LENS', 'MARGIN', 'SENSOR', 'VIEWS', 'View', 'direction', 'frame', 'place', 'project']

Floats = NDArray[np.float64]

LENS = 85.0
"""鏡頭的焦距（公釐）。長一點，鞋子的比例不會被透視拉變形。"""

SENSOR = 36.0
"""感光元件的寬（公釐）；相機設定成寬度照這個算，高度照畫面的比例。"""

MARGIN = 1.1
"""鞋子在畫面裡留的邊：1.1 是四周各留大約一成的空。"""


@dataclass(frozen=True, slots=True)
class View:
    name: str
    """檔名與相機的名稱用它。"""
    zh: str
    side: str
    """眼睛在哪一側：``lateral``（外側）或 ``medial``（內側）。"""
    azimuth: float
    """從正側面往鞋頭轉多少度；負的是往後跟轉，90 是正前方。"""
    elevation: float
    """往上抬多少度；90 是從正上方看。"""


VIEWS: tuple[View, ...] = (
    View('hero', '外側前方', 'lateral', 35.0, 16.0),
    View('lateral', '外側', 'lateral', 0.0, 4.0),
    View('medial', '內側', 'medial', 0.0, 4.0),
    View('top', '俯視', 'lateral', 0.0, 90.0),
    View('heel', '後方', 'lateral', -78.0, 10.0),
)


def direction(view: View, foot: str) -> Floats:
    """從鞋子指向眼睛的單位向量。"""
    sign = (-1.0 if foot == 'right' else 1.0) * (1.0 if view.side == 'lateral' else -1.0)
    turn, lift = np.radians(view.azimuth), np.radians(view.elevation)
    found = np.array([np.sin(turn) * np.cos(lift), sign * np.cos(turn) * np.cos(lift), np.sin(lift)])
    return found / np.linalg.norm(found)


def frame(toward: Floats, foot: str) -> tuple[Floats, Floats, Floats]:
    """畫面的右、畫面的上、指向眼睛：三個互相垂直的單位向量。

    畫面的「上」盡量是真的上（Z）。從正上方看時沒有「上」可言，就讓這隻腳的內側朝上，鞋頭橫著。
    """
    toward = toward / np.linalg.norm(toward)
    hint = np.array([0.0, 0.0, 1.0])
    if abs(float(toward @ hint)) > 0.999:
        hint = np.array([0.0, 1.0 if foot == 'right' else -1.0, 0.0])
    right = np.cross(hint, toward)
    right /= np.linalg.norm(right)
    return right, np.cross(toward, right), toward


def place(
    points: Floats,
    toward: Floats,
    foot: str,
    *,
    aspect: float,
    lens: float = LENS,
    margin: float = MARGIN,
) -> Floats:
    """相機的位置：朝 ``-toward`` 看，``points`` 全部入鏡，四周留 ``margin`` 的邊。

    ``aspect`` 是畫面的寬除以高。離多遠是照每一個點算的（近的點在畫面上比較大），取最遠的那個要求。
    """
    right, up, toward = frame(toward, foot)
    across, along, depth = points @ right, points @ up, points @ toward
    middle = (across.max() + across.min()) / 2 * right + (along.max() + along.min()) / 2 * up
    across, along = across - (across.max() + across.min()) / 2, along - (along.max() + along.min()) / 2
    half_x = SENSOR / 2 / lens
    half_y = half_x / aspect
    away = float(np.max(depth + np.maximum(np.abs(across) / half_x, np.abs(along) / half_y) * margin))
    return np.asarray(middle + toward * away)


def project(
    points: Floats, eye: Floats, toward: Floats, foot: str, *, aspect: float, lens: float = LENS
) -> Floats:
    """每個點在畫面上的位置：橫的與直的都是 -1（左、下緣）到 1（右、上緣）。相機在 ``eye``。"""
    right, up, toward = frame(toward, foot)
    seen = points - eye
    deep = -(seen @ toward)
    half_x = SENSOR / 2 / lens
    return np.stack([seen @ right / deep / half_x, seen @ up / deep / (half_x / aspect)], axis=1)
