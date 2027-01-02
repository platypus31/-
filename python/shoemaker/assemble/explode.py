"""拆解圖：組好的鞋拆開來看時，每一樣東西往哪裡拉、拉多遠。

版師看拆解圖是要看「誰壓誰、夾層夾在哪兩層之間」。所以拉開的距離照疊合的深度，不照零件的大小或位置：
壓在越上面的拉得越遠，兩片之間隔幾層一眼看得出來。規則：

- **鞋面的零件**：方向是它朝外那一面整體朝向的那一個軸（往上、往內外側、往鞋頭或後跟），不取斜的：
  沿著軸拉，零件在另外兩個方向上還對著原本的位置，看得出它是從哪裡拿起來的。不往下拉（底下是鞋底）。
  距離是「深度」乘 ``STEP``；深度是它底下疊了幾層零件（``depths``），直接貼著楦面的是 1。
- **夾層的硬件**（後跟硬襯、鞋頭硬襯、中底布）：不動。鞋面拉開之後它們留在原位，正好看得到夾在哪裡。
- **鞋底的每一層**：往下拉，從最上面那一層開始，每一層多 ``SOLE_STEP``。

這裡算的是示意用的位置，不是尺寸：零件本身的形狀與大小都不變，只有整個搬動。
"""

from collections.abc import Mapping, Sequence

import numpy as np

from shoemaker.assemble.sheet import OUTSIDE, Solid
from shoemaker.assemble.stack import Assembly
from shoemaker.mesh import Floats

__all__ = ['SOLE_STEP', 'STEP', 'depths', 'facing', 'part_pull', 'sole_pulls']

STEP = 14.0
"""鞋面的零件每深一層，多拉開多遠（公釐）。比最厚的零件（含泡棉）厚，拉開之後兩層之間才有空隙。"""

SOLE_STEP = 24.0
"""鞋底的每一層多往下拉多遠（公釐）。鞋底比鞋面的零件厚得多，間隔也要大。"""

DECIMALS = 3
"""拉開的距離存到小數第幾位（公釐）。理由和紙版的座標一樣：不同機器算出來的最後幾位可能不同。"""

NEARLY = 1e-6
"""兩個方向的份量差在這個比例以內就算一樣大，照 ``AXES`` 的順序取，不讓結果跟著機器變。"""

AXES = ((0.0, 0.0, 1.0), (0.0, -1.0, 0.0), (0.0, 1.0, 0.0), (-1.0, 0.0, 0.0), (1.0, 0.0, 0.0))
"""可以拉的方向，照優先順序：往上、往兩側、往鞋頭與後跟。沒有往下。"""


def depths(assembly: Assembly) -> dict[str, int]:
    """每個零件疊在第幾層：底下沒有別的零件是 1，否則是底下最深的那一片再加 1。

    看的是實際有重疊的零件（``Assembly.beneath``），不是設計檔的 ``layer`` 那個數字：``layer`` 只決定
    兩片重疊時誰在上面，數字跳著寫、或兩片根本沒有碰到，都不代表中間真的隔了東西。
    """
    found: dict[str, int] = {}

    def depth(part_id: str) -> int:
        if part_id not in found:
            below = {
                other for chart in assembly.regions[part_id] for other in assembly.beneath(part_id, chart)
            }
            found[part_id] = 1 + max((depth(other) for other in below), default=0)
        return found[part_id]

    for part_id in sorted(assembly.parts):
        depth(part_id)
    return found


def facing(solid: Solid) -> Floats:
    """這一塊朝外的那一面整體朝向哪一個軸（``AXES`` 裡的一個，長度 1）。

    把朝外那一面的每個三角形照面積加起來（面積向量）：繞了半圈的零件，左右兩側互相抵消，剩下的就是它整體的朝向。
    """
    corners = solid.points[solid.triangles[solid.faces == OUTSIDE]]
    area = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]).sum(axis=0) / 2
    along = np.array(AXES) @ area
    best = float(along.max())
    tied = np.flatnonzero(along >= best - NEARLY * float(np.abs(area).sum() + 1))
    return np.array(AXES[int(tied[0])], dtype=np.float64)


def part_pull(solid: Solid, depth: int) -> tuple[float, float, float]:
    """鞋面的一個零件拆開時整個搬動多少（公釐，鞋楦的座標）。"""
    x, y, z = np.round(facing(solid) * depth * STEP, DECIMALS) + 0.0  # 加 0.0：不留下 -0.0
    return float(x), float(y), float(z)


def sole_pulls(layers: Mapping[str, Floats]) -> dict[str, tuple[float, float, float]]:
    """鞋底的每一層往下搬多少。``layers`` 是每一層的頂點（鍵是層的代號）。

    誰在上面看頂點的平均高度，不看套件裡寫的順序；一樣高的照代號排，結果才固定。
    """
    order: Sequence[str] = sorted(layers, key=lambda key: (-float(layers[key][:, 2].mean()), key))
    return {key: (0.0, 0.0, -round((index + 1) * SOLE_STEP, DECIMALS)) for index, key in enumerate(order)}
